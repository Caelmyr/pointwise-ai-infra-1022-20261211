from support import CueCase, PAYLOAD, RAW_ID


class TestTracks(CueCase):
    def encoded(self, sequence):
        from cueyard.wire.service import binary
        return binary(self.ask('wire-encode', {'frames': sequence})['base64'])

    def test_dependency_is_topologically_available(self):
        self.spool()
        result = self.expect('inspect', RAW_ID, complete=True, ready=['dry', 'ref'], blocked={})
        self.assertEqual(result['tracks'][0]['cue_count'], 3)
        self.assertEqual(result['tracks'][1]['depends'], ['dry'])
        self.expect('dependency-chain', {**RAW_ID, 'track': 'ref'}, transitive=['dry'], missing=[], cycle_through_root=False)

    def test_dependent_closed_track_waits_for_missing_close(self):
        dropped = self.sequence[:-2] + [self.sequence[-1]]
        self.spool(self.encoded(dropped))
        detail = self.expect('inspect', RAW_ID, complete=False, ready=[], blocked={'ref': ['dry']})
        self.assertIsNotNone(detail['tracks'][1]['final_byte'])
        self.assertIsNone(detail['tracks'][0]['final_byte'])
        self.expect('dependents', {**RAW_ID, 'track': 'dry'}, quoted_by=['ref'], is_observed=True)

    def test_cycle_does_not_publish_apparently_closed_tracks(self):
        cycle = self.sequence.copy()
        cycle[0] = {**cycle[0], 'payload': {'depends': ['ref']}}
        self.spool(self.encoded(cycle))
        self.expect('dependency-chain', {**RAW_ID, 'track': 'dry'}, cycle_through_root=True, transitive=['dry', 'ref'])
        self.expect('inspect', RAW_ID, ready=[], blocked={'dry': ['ref'], 'ref': ['dry']})

    def test_second_open_cannot_replace_dependencies(self):
        frames = self.sequence[:1] + [self.sequence[0]] + self.sequence[1:]
        self.spool(self.encoded(frames))
        report = self.expect('inspect', RAW_ID, ready=[], unsupported=['dry', 'ref'])
        self.assertEqual(report['tracks'][0]['problems'][0]['reason'], 'duplicate_open')
        self.assertEqual(report['tracks'][0]['depends'], [])

    def test_track_ledger_rejects_rewinding_time_and_duplicate_identity(self):
        frames = self.sequence[:3] + [self.sequence[2], self.sequence[2] | {'payload': {'cue': 'bad', 'text': 'x', 'start_ms': 30, 'end_ms': 40}}] + self.sequence[3:]
        self.spool(self.encoded(frames))
        details = self.ask('inspect', RAW_ID)['tracks'][0]
        self.assertEqual(details['cue_count'], 3)
        self.assertEqual([item['reason'] for item in details['problems']], ['duplicate_cue', 'cue_time_rewind'])
        self.assertIsNotNone(details['final_byte'])

    def test_track_timeline_exposes_playback_holes(self):
        self.spool()
        dry = self.expect('timeline', {**RAW_ID, 'track': 'dry'}, duration_ms=370, time_gaps=[[70,150],[220,300]])
        self.assertEqual([cue['cue'] for cue in dry['lines']], ['cue-0', 'cue-1', 'cue-2'])
        overlay = self.expect('overlap', {**RAW_ID, 'left': 'dry', 'right': 'ref'}, overlap_ms=210)
        self.assertEqual(overlay['simultaneous'][2]['start_ms'], 300)
