from unittest import TestCase

from cueyard.diagnose import frames
from cueyard.office import cabinet, execute
from cueyard.wire.service import binary, text

RAW_ID = {'spool': 'rack', 'owner': 'crew'}
PAYLOAD = {**RAW_ID, 'tracks': ['dry', 'ref']}
EDIT = {**RAW_ID, 'edition': 'first'}
READER = {'reader': 'studio', 'edition': 'first', 'tracks': ['dry', 'ref']}


class CueCase(TestCase):
    def setUp(self):
        self.conn = self.enterContext(cabinet(':memory:'))
        self.sequence = frames(3)
        self.packet = self.ask('wire-encode', {'frames': self.sequence})
        self.raw = binary(self.packet['base64'])

    def ask(self, action, body):
        return execute(self.conn, action, body)

    def expect(self, action, body, **assertions):
        result = self.ask(action, body)
        for name, expected in assertions.items():
            with self.subTest(action=action, property=name):
                self.assertEqual(result[name], expected)
        return result

    def spool(self, raw=None, width=None, header=PAYLOAD):
        raw = self.raw if raw is None else raw
        self.ask('new-upload', header)
        width = width or max(1, len(raw))
        for start in range(0, len(raw), width):
            part = raw[start:start+width]
            actual = self.ask('append', {**header, 'offset': start, 'base64': text(part)})
            self.assertEqual(actual['next_offset'], start + len(part))
        return header

    def default_edition(self):
        self.spool()
        return self.expect('publish', EDIT, status='published', tracks=['dry', 'ref'], checksum=self.packet['sha256'])

    def reader(self):
        self.default_edition()
        return self.expect('register-reader', READER, acknowledged=0, created=True)
