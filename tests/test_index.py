from support import CueCase, PAYLOAD, RAW_ID


class TestIndex(CueCase):
    def test_same_prefix_reaches_same_scan_across_chunk_layouts(self):
        self.spool(width=13)
        remote = {**PAYLOAD, 'spool':'alternate'}
        self.spool(width=47, header=remote)
        left = self.ask('inspect', RAW_ID)
        right = self.ask('inspect', remote)
        self.assertEqual(left, {**right, 'spool':'rack'})
        self.assertEqual(left['prefix_boundary'], len(self.raw))

    def test_torn_tail_does_not_erase_earlier_track_end(self):
        self.spool(self.raw[:-2], width=17)
        info = self.expect('inspect', RAW_ID, ready=['dry'], unsupported=['ref'], complete=False)
        self.assertEqual(info['prefix_boundary'], self.raw.rfind(b'\n', 0, len(self.raw)-1)+1)
        self.assertEqual(info['damage'][0]['cause'], 'incomplete_frame')
        self.assertEqual(info['tracks'][0]['final_byte'], info['prefix_boundary'])

    def test_checksum_failure_does_not_shift_offsets(self):
        position = self.raw.index(b'\n')+1
        broken = self.raw[:11] + b'x' + self.raw[12:]
        self.spool(broken)
        report = self.expect('inspect', RAW_ID, prefix_boundary=0)
        self.assertEqual(report['damage'][0]['end'], position)
        self.assertEqual(report['tracks'][1]['opened_byte'], position)

    def test_query_for_half_cue_can_find_its_wire_span(self):
        self.spool()
        first = self.ask('cue-page', {**RAW_ID,'limit':1})['cues'][0]
        part = first['byte_start']+3
        window = self.ask('cue-bytes', {**RAW_ID,'track':'dry','first':part,'through':part+1})
        self.assertTrue(window['ready'])
        self.assertEqual(window['cues'], [{key:value for key,value in first.items() if key!='track'}])

    def test_page_has_forward_bookmark(self):
        self.spool()
        first = self.ask('cue-page', {**RAW_ID,'limit':3})
        second = self.ask('cue-page', {**RAW_ID,'limit':3,'after':first['next']})
        self.assertIsNone(second['next'])
        self.assertEqual([row['track'] for row in first['cues']+second['cues']], ['dry','ref']*3)
        self.assertGreater(second['cues'][0]['byte_start'],first['cues'][-1]['byte_start'])

    def test_manifest_delta_compares_observed_track_support(self):
        self.spool(self.raw[:-1])
        self.spool(header={**PAYLOAD,'spool':'full'})
        self.expect('scan-diff', {'owner':'crew','left':'rack','right':'full'},
                    newly_usable=['ref'], lost=[], stable=['dry'], byte_change=1)
