from support import CueCase, EDIT, PAYLOAD, RAW_ID


class TestEdition(CueCase):
    def test_complete_upload_produces_one_sealed_asset(self):
        ready = self.default_edition()
        self.assertEqual(ready['edition'], 'first')
        found = self.expect('edition-list', {'owner':'crew'}, owner='crew')
        self.assertEqual(found['editions'], [{key:value for key,value in ready.items() if key!='status'}])
        self.expect('publish', {**EDIT,'checksum':self.packet['sha256']}, status='existing')

    def test_reuse_of_edition_name_from_wrong_spool_is_rejected(self):
        self.default_edition()
        self.spool(header={**PAYLOAD,'spool':'other'})
        with self.assertRaises(ValueError):
            self.ask('publish', {**EDIT,'spool':'other'})
        self.expect('edition', {'edition':'first'}, spool='rack')

    def test_incomplete_spool_does_not_get_an_edition(self):
        self.spool(self.raw[:-1])
        result = self.expect('publish', EDIT, status='waiting', ready=['dry'], missing=['ref'])
        self.assertGreater(result['damage'][0]['end'],result['damage'][0]['start'])
        with self.assertRaises(KeyError):
            self.ask('edition', {'edition':'first'})
        self.expect('upload-status', RAW_ID, sealed=False)

    def test_stale_checksum_rejects_publication_atomically(self):
        self.spool()
        with self.assertRaises(ValueError):
            self.ask('publish', {**EDIT,'checksum':'0'*64})
        self.expect('edition-list', {'owner':'crew'}, editions=[])
        self.expect('upload-status', RAW_ID, sealed=False)
        self.expect('publish', EDIT, status='published')

    def test_sealed_cue_reference_maps_to_original_bytes(self):
        self.default_edition()
        entry = self.ask('cue', {'edition':'first','track':'ref','cue':'cue-2'})
        self.assertIn('préparation'.encode(),self.raw[entry['byte_start']:entry['byte_end']])
        self.expect('cue-position', {'edition':'first','offset':entry['byte_start']+1}, inside_cue=True, cue='cue-2')
        self.expect('cue-position', {'edition':'first','offset':len(self.raw)}, inside_cue=False)

    def test_edition_coverage_matches_published_track_counts(self):
        self.default_edition()
        metrics = self.ask('coverage', {'edition':'first'})
        self.assertEqual(metrics['checksum'], self.packet['sha256'])
        self.assertEqual([row['count'] for row in metrics['coverage']], [3, 3])
        self.assertEqual([row['speech_ms'] for row in metrics['coverage']], [210, 210])
        self.assertEqual([row['last_ms'] for row in metrics['coverage']], [370, 370])

    def test_two_editions_keep_their_own_final_byte_and_checksum(self):
        first = self.default_edition()
        from cueyard.wire.service import binary

        alternate = self.sequence.copy()
        alternate[2] = {**alternate[2], 'payload': {**alternate[2]['payload'], 'text': 'welcome with a longer cue'}}
        content = self.ask('wire-encode', {'frames':alternate})
        other = {**PAYLOAD,'spool':'other'}
        self.spool(binary(content['base64']), header=other)
        second = self.expect('publish', {**other,'edition':'second'}, status='published', checksum=content['sha256'])
        self.assertNotEqual(first['checksum'], second['checksum'])
        self.expect('edition',{'edition':'first'}, bytes=len(self.raw), checksum=self.packet['sha256'])
        change = self.expect('edition-diff',{'old':'first','new':'second'},same_source=False, new_tracks=[], dropped_tracks=[])
        self.assertEqual([row['track'] for row in change['changed']],['dry','ref'])
        self.assertTrue(all(row['new'] > row['old'] for row in change['changed']))
