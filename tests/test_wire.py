from hashlib import sha256
from zlib import crc32

from cueyard.wire.service import binary, text
from support import CueCase


class TestWire(CueCase):
    def test_crc_covers_only_track_and_utf8_payload(self):
        head = self.raw.splitlines(keepends=True)[0]
        prefix, message = head[:-1].split(b'|', 1)
        self.assertEqual(int(prefix, 16), crc32(message))
        self.assertTrue(message.startswith(b'dry:'))
        self.assertEqual(self.packet['sha256'], sha256(self.raw).hexdigest())

    def test_offsets_slice_stored_utf8_and_newline(self):
        result = self.expect('wire-inspect', self.packet, bytes=len(self.raw), next_byte=len(self.raw))
        self.assertEqual(result['counts'], {'cue': 6, 'open': 2, 'end': 2})
        non_ascii = result['frames'][2]
        raw_frame = self.raw[non_ascii['start']:non_ascii['end']]
        self.assertIn('開場'.encode(), raw_frame)
        self.assertEqual(non_ascii['end'] - non_ascii['start'], len(raw_frame))
        self.assertTrue(raw_frame.endswith(b'\n'))

    def test_bad_checksum_recovers_next_frame(self):
        replaced = b'ffffffff' + self.raw[8:]
        report = self.ask('wire-inspect', {'base64': text(replaced)})
        event = report['frames'][0]
        self.assertEqual(event['cause'], 'bad_crc')
        self.assertEqual((event['start'], event['end']), (0, self.raw.index(b'\n')+1))
        self.assertEqual(report['frames'][1]['track'], 'ref')
        self.assertEqual(report['counts']['cue'], 6)

    def test_torn_utf8_is_pending_without_synthetic_record(self):
        cutoff = self.raw.index('開場'.encode()) + 1
        value = self.ask('wire-inspect', {'base64': text(self.raw[:cutoff])})
        last = value['frames'][-1]
        self.assertEqual(last['cause'], 'incomplete_frame')
        self.assertTrue(last['eof'])
        self.assertEqual(last['end'], cutoff)
        self.assertEqual(value['counts']['open'], 2)

    def test_find_enclosing_frame_preserves_the_exact_slice(self):
        index = self.raw.index('開場'.encode()) + 2
        position = self.ask('wire-floor', {**self.packet, 'offset': index})
        self.assertFalse(position['is_boundary'])
        view = self.ask('wire-at', {**self.packet, 'start': index})
        self.assertEqual(binary(view['base64']), self.raw[position['floor']:position['through']])
        self.assertEqual(view['frame']['payload']['text'], '開場')

    def test_unsupported_payload_and_corrupt_magic_are_distinct(self):
        malformed = b'dry:{"event":"stamp"}'
        packed = f'{crc32(malformed):08x}'.encode() + b'|' + malformed + b'\n'
        value = self.ask('wire-inspect', {'base64': text(b'wrong|extra\n'+packed)})
        self.assertEqual(value['counts'], {'bad_header': 1, 'bad_event': 1})
        self.assertEqual(value['frames'][1]['start'], len(b'wrong|extra\n'))

    def test_hashes_and_limited_boundary_inventory(self):
        metadata = self.ask('wire-hashes', self.packet)
        self.assertEqual(metadata['hash'], self.packet['sha256'])
        self.assertTrue(all(row['valid'] for row in metadata['frames']))
        limits = self.expect('wire-boundaries', {**self.packet, 'limit': 2}, more=True)
        self.assertEqual(limits['ends'], [row['end'] for row in metadata['frames'][:2]])
