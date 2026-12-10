from pathlib import Path
from tempfile import TemporaryDirectory

from cueyard.office import cabinet, execute
from cueyard.wire.service import text
from support import CueCase, EDIT, PAYLOAD, RAW_ID, READER


class TestReader(CueCase):
    def test_steady_delivery_tracks_progress_and_next_rows(self):
        self.reader()
        first = self.expect('take', {'reader':'studio','request':'one','limit':2}, scope=['dry','ref'], more=True)
        self.assertEqual([row['track'] for row in first['cues']], ['dry','ref'])
        planned = self.expect('reader-next', {'reader':'studio','limit':1}, acknowledged=first['next_offset'], has_next_page=True)
        self.assertEqual(planned['remaining_page'][0]['cue'], 'cue-1')
        second = self.ask('take', {'reader':'studio','request':'two','limit':10,'offset':first['next_offset']})
        self.assertEqual(len(second['cues']), 4)
        self.assertFalse(second['more'])

    def test_track_scope_is_immutable_for_reader(self):
        self.default_edition()
        dry = {**READER,'tracks':['dry']}
        self.expect('register-reader', dry, created=True, scope=['dry'])
        self.expect('register-reader', dry, created=False)
        with self.assertRaises(ValueError):
            self.ask('register-reader', READER)
        found = self.expect('take', {'reader':'studio','request':'r'}, scope=['dry'], more=False)
        self.assertTrue(all(row['track']=='dry' for row in found['cues']))

    def test_reader_cannot_register_absent_track(self):
        self.default_edition()
        with self.assertRaises(ValueError):
            self.ask('register-reader', {**READER,'tracks':['guide']})
        self.expect('reader-list', {'edition':'first'}, readers=[])

    def test_fresh_file_connection_can_continue_at_confirmed_offset(self):
        location = self.enterContext(TemporaryDirectory())
        database = Path(location)/'editions.sqlite'
        with cabinet(database) as conn:
            execute(conn, 'new-upload', PAYLOAD)
            execute(conn, 'append', {**RAW_ID,'base64':text(self.raw),'offset':0})
            execute(conn, 'publish', EDIT)
            execute(conn, 'register-reader', READER)
            first = execute(conn, 'take', {'reader':'studio','request':'a','limit':1})
        with cabinet(database) as conn:
            confirmed = execute(conn, 'reader-position', {'reader':'studio'})['acknowledged']
            self.assertEqual(confirmed, first['next_offset'])
            nxt = execute(conn, 'take', {'reader':'studio','request':'b','offset':confirmed,'limit':1})
            self.assertEqual(nxt['cues'][0]['track'], 'ref')
        self.assertEqual(first['cues'][0]['track'], 'dry')

    def test_delivery_statistics_reads_actual_ledger(self):
        self.reader()
        newly = self.ask('take', {'reader':'studio','request':'receive','limit':3})
        self.expect('reader-stat', {'reader':'studio'}, delivery_calls=1, distinct_requests=1, delivery_count=3)
        view = self.ask('reader-request', {'reader':'studio','request':'receive'})
        self.assertEqual(view['deliveries'], [{'offset':0, 'next':newly['next_offset'], 'count':3}])
        self.expect('reader-audit', {'reader':'studio'}, historical_rewinds=[], advancing_calls=1)

    def test_no_cues_available_at_end(self):
        self.reader()
        tail = self.packet['bytes']
        self.expect('take', {'reader':'studio','request':'none','offset':tail}, next_offset=tail, cues=[], more=False)
        self.expect('reader-tracks', {'reader':'studio'}, next_by_track=[])
