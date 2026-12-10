from pathlib import Path
from tempfile import TemporaryDirectory

from cueyard.office import cabinet, execute
from cueyard.wire.service import binary, text
from support import CueCase, EDIT, PAYLOAD, RAW_ID, READER


class TestIncrementalScan(CueCase):
    def upload(self, spool, parts):
        header = {**PAYLOAD, 'spool': spool}
        self.ask('new-upload', header)
        offset = 0
        for part in parts:
            offset = self.ask('append', {**header, 'offset': offset, 'base64': text(part)})['next_offset']
        return header

    def cuts(self):
        points = {1, 8, 9, 10, len(self.raw) - 1}
        multibyte = self.raw.index('開場'.encode())
        points.update(range(multibyte - 1, multibyte + 8))
        newline = self.raw.index(b'\n')
        points.update({newline - 1, newline, newline + 1})
        return sorted(point for point in points if 0 < point < len(self.raw))

    def test_every_legal_split_reaches_the_same_scan(self):
        self.ask('new-upload', PAYLOAD)
        self.ask('append', {**PAYLOAD, 'offset': 0, 'base64': text(self.raw)})
        canonical = self.ask('inspect', RAW_ID)
        self.assertEqual(canonical['prefix_boundary'], len(self.raw))
        variants = [
            ('whole', [self.raw]),
            ('bytes', [self.raw[index:index + 1] for index in range(len(self.raw))]),
            ('utf8', [self.raw[index:end] for index, end in zip([0, *self.cuts()], [*self.cuts(), len(self.raw)])]),
            ('mixed', [self.raw[index:end] for index, end in zip(
                [0, 5, 6, 18, 19, 30, 57, 200], [5, 6, 18, 19, 30, 57, 200, len(self.raw)])]),
        ]
        for name, parts in variants:
            with self.subTest(layout=name):
                observed = self.ask('inspect', self.upload(f'split-{name}', parts))
                self.assertEqual(observed, {**canonical, 'spool': f'split-{name}'})

    def test_consistent_overlap_only_appends_the_new_tail(self):
        header = self.upload('overlap', [self.raw[:200]])
        before = self.ask('inspect', header)
        self.assertEqual(before['prefix_boundary'], self.raw.rfind(b'\n', 0, 200) + 1)
        result = self.ask('append', {**header, 'offset': 150, 'base64': text(self.raw[150:])})
        self.assertEqual(result['accepted_from'], 200)
        self.assertEqual(result['next_offset'], len(self.raw))
        self.assertEqual(result['appended'], len(self.raw) - 200)
        self.assertTrue(result['overlapped'])
        after = self.ask('inspect', header)
        self.assertEqual(after['checksum'], self.packet['sha256'])
        self.assertEqual(after['prefix_boundary'], len(self.raw))
        self.assertEqual(after['ready'], ['dry', 'ref'])
        self.assertEqual(after['complete'], True)

    def test_full_replay_adds_no_bytes_and_unfinished_pack_keeps_pending_tail(self):
        header = self.upload('replay', [self.raw])
        replay = self.ask('append', {**header, 'offset': 0, 'base64': text(self.raw)})
        self.assertEqual((replay['next_offset'], replay['appended']), (len(self.raw), 0))
        self.assertFalse(self.ask('upload-status', header)['sealed'])

        tail = self.upload('truncated', [self.raw[:-2]])
        pending = self.ask('inspect', tail)
        boundary = self.raw.rfind(b'\n', 0, len(self.raw) - 1) + 1
        self.assertEqual(pending['damage'][0]['cause'], 'incomplete_frame')
        self.assertEqual(pending['pending_from'], boundary)
        self.assertEqual(pending['pending_bytes'], len(self.raw) - 2 - boundary)
        self.assertEqual(pending['damage'][0]['end'], len(self.raw) - 2)
        self.assertEqual(pending['prefix_boundary'], boundary)
        status = self.ask('append', {**tail, 'offset': len(self.raw) - 2,
                                     'base64': text(self.raw[-2:])})
        self.assertEqual(status['next_offset'], len(self.raw))
        self.assertTrue(self.ask('inspect', tail)['complete'])

    def test_overlap_mismatch_and_gap_keep_progress(self):
        header = self.upload('guard', [self.raw[:200]])
        with self.assertRaises(ValueError):
            self.ask('append', {**header, 'offset': 100, 'base64': text(b'\x00' * 300)})
        with self.assertRaises(ValueError):
            self.ask('append', {**header, 'offset': 201, 'base64': text(self.raw[201:])})
        with self.assertRaises(ValueError):
            self.ask('append', {**header, 'offset': 0, 'base64': text(self.raw[:100])})
        self.expect('upload-status', {**header, 'owner': 'crew'}, bytes=200)
        self.ask('append', {**header, 'offset': 200, 'base64': text(self.raw[200:])})
        self.assertTrue(self.ask('inspect', header)['complete'])

    def test_truncated_tail_publishes_closed_track_and_holds_dependent(self):
        header = self.upload('partial', [self.raw[:-2]])
        report = self.ask('inspect', header)
        self.assertEqual(report['ready'], ['dry'])
        self.assertEqual(report['unsupported'], ['ref'])
        self.assertEqual(report['tracks'][0]['final_byte'], report['prefix_boundary'])

        dropped = self.sequence[:-2] + [self.sequence[-1]]
        content = binary(self.ask('wire-encode', {'frames': dropped})['base64'])
        other = self.upload('dropped', [content])
        detail = self.ask('inspect', other)
        self.assertEqual(detail['ready'], [])
        self.assertEqual(detail['blocked'], {'ref': ['dry']})
        self.assertIsNotNone(detail['tracks'][1]['final_byte'])
        self.assertIsNone(detail['tracks'][0]['final_byte'])
        self.expect('publish', {**EDIT, 'spool': 'dropped'}, status='waiting', claimable=False,
                    ready=[], blocked={'ref': ['dry']})

    def test_damaged_frame_is_recorded_then_scan_continues(self):
        first = self.raw.index(b'\n') + 1
        mark = self.raw.index(b'|') + 2
        broken = self.raw[:mark] + bytes([self.raw[mark] ^ 1]) + self.raw[mark + 1:]
        header = self.upload('damaged', [broken])
        report = self.ask('inspect', header)
        self.assertEqual(report['damage'][0]['cause'], 'bad_crc')
        self.assertEqual((report['damage'][0]['start'], report['damage'][0]['end']), (0, first))
        self.assertEqual(report['tracks'][1]['opened_byte'], first)


class TestReleaseScope(CueCase):
    def upload(self, spool, raw):
        header = {**PAYLOAD, 'spool': spool}
        self.ask('new-upload', header)
        self.ask('append', {**header, 'offset': 0, 'base64': text(raw)})
        return header

    def test_whole_policy_holds_incomplete_upload_and_is_not_claimable(self):
        header = self.upload('late', self.raw[:-2])
        held = self.expect('publish', {**EDIT, 'spool': 'late'}, status='waiting', policy='whole',
                           claimable=False, ready=['dry'], blocked={})
        self.assertEqual(held['range']['through'], self.raw.rfind(b'\n', 0, len(self.raw) - 1) + 1)
        with self.assertRaises(KeyError):
            self.ask('edition', {'edition': 'first'})
        with self.assertRaises(KeyError):
            self.ask('register-reader', {**READER, 'edition': 'first'})

        self.ask('append', {**header, 'offset': len(self.raw) - 2, 'base64': text(self.raw[-2:])})
        full = self.expect('publish', {**EDIT, 'spool': 'late'}, status='published',
                           tracks=['dry', 'ref'], checksum=self.packet['sha256'])
        self.assertEqual(full['policy'], 'whole')
        self.assertEqual(full['range']['through'], len(self.raw))

    def test_closed_policy_publishes_only_the_closed_track(self):
        header = self.upload('cut', self.raw[:-2])
        edition = self.expect('publish', {**EDIT, 'spool': 'cut', 'policy': 'closed'},
                              status='published', policy='closed', tracks=['dry'])
        self.assertEqual(edition['range']['through'], edition['track_boundaries']['dry'])
        self.assertEqual(edition['source_checksum'], edition['checksum'])
        self.assertFalse(self.ask('upload-status', header)['sealed'])

        self.ask('register-reader', {**READER, 'tracks': ['dry']})
        self.expect('take', {'reader': 'studio', 'request': 'a', 'limit': 10}, scope=['dry'])
        with self.assertRaises(ValueError):
            self.ask('register-reader', READER)
        with self.assertRaises(ValueError):
            self.ask('export', {'edition': 'first', 'track': 'ref'})

        # The unpublished track must never be pulled into the sealed edition.
        self.ask('append', {**header, 'offset': len(self.raw) - 2, 'base64': text(self.raw[-2:])})
        self.expect('edition', {'edition': 'first'}, tracks=['dry'], checksum=edition['checksum'])
        with self.assertRaises(ValueError):
            self.ask('export', {'edition': 'first', 'track': 'ref'})

        later = self.expect('publish', {**PAYLOAD, 'spool': 'cut', 'edition': 'second'},
                            status='published', tracks=['dry', 'ref'])
        self.assertEqual(later['checksum'], self.packet['sha256'])
        self.expect('export', {'edition': 'second', 'track': 'ref'}, cues=3)

    def test_closed_policy_waits_when_nothing_closed(self):
        dropped = self.sequence[:-2] + [self.sequence[-1]]
        content = binary(self.ask('wire-encode', {'frames': dropped})['base64'])
        self.upload('none', content)
        self.expect('publish', {**EDIT, 'spool': 'none', 'policy': 'closed'},
                    status='waiting', claimable=False)


class TestReplayAcrossRestart(CueCase):
    def database(self):
        home = self.enterContext(TemporaryDirectory())
        return Path(home) / 'ledger.sqlite'

    def publish(self, database, spool='rack'):
        with cabinet(database) as conn:
            execute(conn, 'new-upload', PAYLOAD)
            execute(conn, 'append', {**RAW_ID, 'offset': 0, 'base64': self.packet['base64']})
            execute(conn, 'publish', EDIT)
            execute(conn, 'register-reader', READER)

    def test_same_request_after_restart_returns_same_page_without_double_charge(self):
        database = self.database()
        self.publish(database)
        with cabinet(database) as conn:
            first = execute(conn, 'take', {'reader': 'studio', 'request': 'page-1', 'limit': 1})
            snapshot = execute(conn, 'reader-stat', {'reader': 'studio'})
        self.assertEqual(first['cues'][0]['track'], 'dry')
        with cabinet(database) as conn:
            again = execute(conn, 'take', {'reader': 'studio', 'request': 'page-1', 'limit': 1})
            after = execute(conn, 'reader-stat', {'reader': 'studio'})
            log = execute(conn, 'reader-request', {'reader': 'studio', 'request': 'page-1'})
            page = execute(conn, 'take', {'reader': 'studio', 'request': 'page-2',
                                          'offset': first['next_offset'], 'limit': 1})
            exported = execute(conn, 'export', {'edition': 'first', 'track': 'dry'})
        self.assertTrue(again['replayed'])
        self.assertEqual(again['cues'], first['cues'])
        self.assertEqual(again['next_offset'], first['next_offset'])
        self.assertEqual(after['delivery_calls'], snapshot['delivery_calls'])
        self.assertEqual(len(log['deliveries']), 1)
        self.assertEqual(page['cues'][0]['track'], 'ref')
        self.assertEqual(exported['content'].count('cue-0'), 1)

    def test_reused_request_with_another_shape_is_rejected(self):
        database = self.database()
        self.publish(database)
        with cabinet(database) as conn:
            first = execute(conn, 'take', {'reader': 'studio', 'request': 'one', 'limit': 1})
        with cabinet(database) as conn:
            for change in ({'offset': 1}, {'limit': 2}, {'tracks': ['dry']}):
                with self.subTest(change=change):
                    with self.assertRaises(ValueError):
                        execute(conn, 'take', {'reader': 'studio', 'request': 'one', 'limit': 1, **change})
            self.assertEqual(execute(conn, 'reader-stat', {'reader': 'studio'})['delivery_calls'], 1)
        self.assertEqual(first['cues'][0]['cue'], 'cue-0')

    def test_new_request_behind_confirmed_offset_is_refused(self):
        database = self.database()
        self.publish(database)
        with cabinet(database) as conn:
            first = execute(conn, 'take', {'reader': 'studio', 'request': 'one', 'limit': 2})
        with cabinet(database) as conn:
            with self.assertRaises(ValueError) as caught:
                execute(conn, 'take', {'reader': 'studio', 'request': 'two', 'offset': 0, 'limit': 1})
            self.assertIn(str(first['next_offset']), str(caught.exception))
            latest = execute(conn, 'take', {'reader': 'studio', 'request': 'three',
                                            'offset': first['next_offset'], 'limit': 1})
        self.assertEqual(latest['cues'][0]['cue'], 'cue-1')

    def test_scan_state_survives_a_fresh_connection(self):
        database = self.database()
        with cabinet(database) as conn:
            execute(conn, 'new-upload', PAYLOAD)
            execute(conn, 'append', {**RAW_ID, 'offset': 0, 'base64': text(self.raw[:17])})
            before = execute(conn, 'inspect', RAW_ID)
        with cabinet(database) as conn:
            execute(conn, 'append', {**RAW_ID, 'offset': 17, 'base64': text(self.raw[17:])})
            after = execute(conn, 'inspect', RAW_ID)
        self.assertEqual(before['bytes'], 17)
        self.assertTrue(after['complete'])
        self.assertEqual(after['prefix_boundary'], len(self.raw))
        self.assertEqual(after['checksum'], self.packet['sha256'])
