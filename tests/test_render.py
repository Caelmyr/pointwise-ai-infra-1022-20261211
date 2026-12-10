from support import CueCase

BASE = {'edition':'first','track':'dry'}


class TestRender(CueCase):
    def setUp(self):
        super().setUp()
        self.default_edition()

    def test_vtt_uses_text_and_timestamp_shift(self):
        result = self.expect('export', {**BASE,'begin_ms':50,'stop_ms':200,'shift_ms':30}, cues=2, format='vtt')
        self.assertIn('00:00:00.030 --> 00:00:00.050', result['content'])
        self.assertIn('00:00:00.130 --> 00:00:00.180', result['content'])
        self.assertIn('開場', result['content'])
        self.assertNotIn('cue-2', result['content'])

    def test_plain_text_export_preserves_utf8(self):
        result = self.expect('export', {**BASE,'track':'ref','format':'text','stop_ms':100}, format='text', cues=1)
        self.assertEqual(result['content'], '[00:00:00.000 - 00:00:00.070] préparation\n')
        self.expect('export-check', {**BASE,'track':'ref','format':'text','stop_ms':100,'sha256':result['sha256']}, same=True)

    def test_silence_calculates_tail_and_internal_gaps(self):
        self.expect('silence', {**BASE,'stop_ms':400}, duration_ms=400, silence_ms=190, speech_ms=210,
                    gaps=[[70,150],[220,300],[370,400]])

    def test_time_bucket_denominator_uses_actual_tail(self):
        buckets = self.ask('occupancy', {**BASE,'stop_ms':360,'width_ms':100})['buckets']
        self.assertEqual([item['occupancy'] for item in buckets], ['7/10','1/2','1/5','1'])
        self.assertEqual(buckets[-1]['stop_ms']-buckets[-1]['start_ms'], 60)

    def test_time_queries_use_half_open_ranges(self):
        self.expect('at-time', {**BASE,'time_ms':69}, matched=[{'cue':'cue-0','text':'開場','starts_ms':0,'ends_ms':70}])
        self.expect('at-time', {**BASE,'time_ms':70}, matched=[])
        self.expect('at-time', {**BASE,'time_ms':150}, matched=[{'cue':'cue-1','text':'開場','starts_ms':150,'ends_ms':220}])

    def test_character_search_offsets_and_byte_offsets_stay_distinct(self):
        matches = self.ask('phrase', {**BASE,'phrase':'場'})['hits']
        self.assertEqual([row['start_char'] for row in matches], [1,1,1])
        self.assertLess(matches[0]['origin_byte'],matches[1]['origin_byte'])
        self.assertGreater(matches[2]['origin_byte'],matches[1]['origin_byte'])

    def test_normalized_lines_keep_original_cue_byte_ranges(self):
        summary = self.expect('normalized-lines', {**BASE,'begin_ms':50,'stop_ms':180}, window=[50,180])
        self.assertEqual([row['length_ms'] for row in summary['lines']], [20,30])
        for clip in summary['lines']:
            start, stop = clip['source_range']
            self.assertIn(clip['text'].encode(),self.raw[start:stop])
            self.assertEqual(self.raw[stop-1:stop],b'\n')

    def test_export_outline_keeps_source_identity_when_clipped(self):
        report = self.expect('export-outline', {**BASE,'begin_ms':50,'stop_ms':100}, covered_ms=20)
        self.assertEqual(report['reference_sha256'],self.packet['sha256'])
        self.assertEqual(report['checksum_scope'], ['dry','ref'])
        self.assertEqual(report['range_ms'], [50,100])
        self.assertGreater(report['last_byte'], report['first_byte'])
