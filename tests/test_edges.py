from random import Random
from zlib import crc32

from cueyard.wire.contracts import MAX_LINE
from cueyard.wire.service import text
from support import CueCase, EDIT, PAYLOAD, RAW_ID


class TestWireEdges(CueCase):
    def test_oversize_line_does_not_hide_next_valid_header(self):
        width = MAX_LINE + 30
        invalid = b'x' * width + b'\n'
        lookup = self.ask('wire-inspect', {'base64':text(invalid + self.raw)})
        self.assertEqual(lookup['frames'][0], {'start':0, 'end':width+1, 'cause':'frame_too_long', 'eof':False})
        self.assertEqual(lookup['frames'][1]['start'], width + 1)
        self.assertEqual(lookup['frames'][1]['event'], 'open')
        self.assertEqual(lookup['frames'][-1]['event'], 'end')

    def test_invalid_utf8_with_valid_checksum_is_classified(self):
        malformed = b'dry:{"event":"cue","payload":{"text":"\xff"}}'
        content = f'{crc32(malformed):08x}'.encode() + b'|' + malformed + b'\n'
        result = self.ask('wire-inspect', {'base64': text(content + self.raw)})
        self.assertEqual(result['frames'][0]['cause'], 'bad_payload')
        self.assertEqual(result['frames'][0]['end'], len(content))
        self.assertEqual(result['frames'][1]['start'], len(content))
        self.assertEqual(result['counts']['open'], 2)
        self.assertEqual(result['counts']['bad_payload'], 1)

    def test_pagination_only_begins_after_complete_frame(self):
        report = self.ask('wire-inspect', {**self.packet, 'limit': 2})
        offset = report['next_byte']
        self.assertEqual(self.raw[offset-1:offset], b'\n')
        with self.assertRaises(ValueError):
            self.ask('wire-inspect', {**self.packet,'start':offset-2})
        tail = self.ask('wire-inspect', {**self.packet,'start':offset})
        self.assertEqual(tail['frames'][0]['event'], 'cue')
        self.assertEqual(tail['frames'][0]['start'], offset)
        self.assertEqual(tail['next_byte'], self.packet['bytes'])

    def test_chunking_separates_checksum_and_multibyte_text(self):
        offsets = {1, 8, 9, 10, len(self.raw)-1}
        multibyte = self.raw.index('開場'.encode())
        offsets.update(range(multibyte - 1, multibyte + 7))
        order = sorted(offsets)
        for number, end in enumerate(order):
            with self.subTest(cut=end):
                header = {**PAYLOAD,'spool':f'split-{number}'}
                self.ask('new-upload', header)
                self.ask('append', {**header,'offset':0,'base64':text(self.raw[:end])})
                latest = self.ask('upload-status', header)
                self.assertEqual(latest['bytes'], end)
                self.ask('append', {**header,'offset':end,'base64':text(self.raw[end:])})
                report = self.ask('inspect', header)
                self.assertTrue(report['complete'])
                self.assertEqual(report['prefix_boundary'], len(self.raw))
                self.assertEqual(report['checksum'], self.packet['sha256'])
                self.assertEqual(report['ready'], ['dry','ref'])

    def test_random_bookmarks_never_move_behind_start(self):
        random = Random(11)
        report = self.ask('wire-inspect', self.packet)
        expected = report['frames']
        for _ in range(12):
            offset = random.randrange(len(self.raw))
            target = next(item for item in expected if item['start'] <= offset < item['end'])
            final = self.ask('wire-floor', {**self.packet,'offset':offset})
            self.assertEqual(final['floor'], target['start'])
            self.assertEqual(final['through'], target['end'])
            self.assertEqual(final['is_boundary'],offset == target['start'])

    def test_bad_frame_after_closed_tracks_keeps_positioned_good_frames(self):
        self.spool(self.raw + b'strange line\n')
        report = self.expect('inspect', RAW_ID, ready=['dry','ref'], complete=False, prefix_boundary=len(self.raw))
        self.assertEqual(report['bytes'], len(self.raw) + len(b'strange line\n'))
        self.assertEqual(report['damage'], [{'cause':'bad_header','eof':False,'start':len(self.raw),'end':report['bytes']}])
        held = self.expect('publish', EDIT, status='waiting')
        self.assertEqual(held['ready'], ['dry','ref'])

    def test_unexpected_track_is_visible_and_blocks_bundle(self):
        sequence = [{**row, 'track':'guide'} if row['track']=='ref' else row for row in self.sequence]
        from cueyard.wire.service import binary

        updated = binary(self.ask('wire-encode',{'frames':sequence})['base64'])
        self.spool(updated)
        report = self.expect('inspect',RAW_ID,complete=False,missing=['ref'],extra=['guide'],unsupported=['ref'])
        self.assertEqual(report['prefix_boundary'], len(updated))
        self.expect('publish', EDIT, status='waiting', missing=['ref'])
