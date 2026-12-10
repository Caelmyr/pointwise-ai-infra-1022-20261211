from cueyard.wire.service import text
from support import CueCase, EDIT, PAYLOAD, RAW_ID


class TestSpool(CueCase):
    def test_declaration_is_idempotent_and_scoped(self):
        self.expect('new-upload', PAYLOAD, created=True, bytes=0)
        self.expect('new-upload', {**PAYLOAD, 'tracks': ['ref', 'dry']}, created=False, tracks=['dry', 'ref'])
        with self.assertRaises(ValueError):
            self.ask('new-upload', {**PAYLOAD, 'tracks': ['dry']})
        with self.assertRaises(ValueError):
            self.ask('upload-status', {**RAW_ID, 'owner': 'other'})

    def test_acknowledged_ranges_follow_fragment_bytes(self):
        self.spool(width=37)
        report = self.expect('upload-status', RAW_ID, bytes=len(self.raw))
        self.assertEqual(report['parts'][1]['start'], 37)
        self.assertEqual(report['parts'][-1]['end'], len(self.raw))
        self.expect('upload-check', RAW_ID, continuous=True, sha256=self.packet['sha256'], damaged_offsets=[])

    def test_sparse_offsets_are_rejected_without_committing(self):
        self.ask('new-upload', PAYLOAD)
        with self.assertRaises(ValueError):
            self.ask('append', {**RAW_ID, 'offset': 2, 'base64': text(b'x')})
        self.expect('upload-status', RAW_ID, bytes=0, parts=[])

    def test_publish_seals_raw_bytes_after_complete_read(self):
        self.default_edition()
        self.expect('upload-status', RAW_ID, sealed=True, bytes=len(self.raw))
        with self.assertRaises(ValueError):
            self.ask('append', {**RAW_ID, 'offset': len(self.raw), 'base64': text(b'!')})
        self.expect('edition', {'edition': 'first'}, checksum=self.packet['sha256'])

    def test_preview_and_page_read_exact_wire_intervals(self):
        self.spool(width=29)
        before = self.expect('upload-page', {**RAW_ID, 'limit': 2}, next=58)
        self.assertEqual([row['offset'] for row in before['fragments']], [0, 29])
        self.expect('upload-preview', {**RAW_ID, 'start': 20, 'end': 50}, base64=text(self.raw[20:50]), start=20, end=50)

    def test_comparison_ignores_storage_chunk_layout(self):
        self.spool(width=14)
        remote = {**PAYLOAD, 'spool': 'other'}
        self.spool(width=103, header=remote)
        self.expect('upload-diff', {'owner':'crew','left':'rack','right':'other'}, identical=True, prefix_bytes=len(self.raw))
        last = self.raw[:100] + bytes([self.raw[100] ^ 1]) + self.raw[101:]
        self.spool(last, header={**PAYLOAD, 'spool':'third'})
        self.expect('upload-diff', {'owner':'crew','left':'rack','right':'third'}, identical=False, prefix_bytes=100)

    def test_unpublished_source_integrity_is_available_without_owner_writes(self):
        self.ask('new-upload', PAYLOAD)
        before = self.expect('upload-check', RAW_ID, continuous=True, bytes_seen=0, damaged_offsets=[])
        self.assertEqual(len(before['sha256']), 64)
        self.expect('upload-list', {'owner':'another'}, spools=[])
        self.expect('upload-status', RAW_ID, sealed=False, parts=[])
