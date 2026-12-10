import json
from contextlib import redirect_stdout
from functools import partial
from http.server import ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from cueyard.__main__ import main
from cueyard.gateway import Gateway
from support import CueCase, PAYLOAD


class TestEntrypoints(CueCase):
    def run_line(self, *args, body=None):
        out = StringIO()
        with patch('sys.stdin', StringIO(json.dumps(body))), redirect_stdout(out):
            status = main(args)
        self.assertEqual(status, 0)
        return json.loads(out.getvalue())

    def test_cli_demo_stream_delivers_utf8_cues(self):
        response = self.run_line('demo')
        self.assertEqual(response['edition']['status'], 'published')
        self.assertEqual(response['scan']['ready'], ['dry','ref'])
        self.assertEqual(response['delivery']['scope'], ['dry'])
        self.assertEqual([row['text'] for row in response['delivery']['cues']], ['開場','開場'])
        self.assertEqual(response['reader']['edition'], response['edition']['edition'])

    def test_cli_file_state_is_read_by_second_call(self):
        home = self.enterContext(TemporaryDirectory())
        filename = str(Path(home)/'state.sqlite')
        created = self.run_line('--db', filename, 'run', 'new-upload', body=PAYLOAD)
        self.assertTrue(created['created'])
        appended = self.run_line('--db', filename, 'run', 'append', body={**PAYLOAD,'offset':0,'base64':self.packet['base64']})
        self.assertEqual(appended['next_offset'], len(self.raw))
        report = self.run_line('--db', filename, 'run', 'inspect', body=PAYLOAD)
        self.assertEqual(report['checksum'],self.packet['sha256'])
        self.assertEqual(report['missing'], [])
        self.assertTrue(report['complete'])

    def test_benchmark_and_fault_replay_have_observable_results(self):
        stats = self.run_line('bench','--cues','3','--rounds','3')
        self.assertEqual(stats['frames'], 10)
        self.assertEqual(stats['bytes'], self.packet['bytes'])
        self.assertGreater(stats['frames_per_second'], 0)
        self.assertGreater(stats['p95_ms'], 0)
        self.assertGreater(stats['peak_bytes'], 0)
        faults = self.run_line('fuzz','--rounds','3','--seed','3')
        self.assertEqual(faults['rounds'], 3)
        self.assertEqual(faults['seed'], 3)
        self.assertGreater(faults['tested_bytes'], stats['bytes']*3)

    def test_http_round_trip_to_publication_and_invalid_offset(self):
        home = self.enterContext(TemporaryDirectory())
        filename = Path(home)/'server.sqlite'

        class Quiet(Gateway):
            def log_message(self, *_):
                return

        server = self.enterContext(ThreadingHTTPServer(('127.0.0.1',0), partial(Quiet,db=filename)))
        async_server = Thread(target=server.serve_forever,kwargs={'poll_interval':0.01})
        async_server.start()
        self.addCleanup(async_server.join)
        self.addCleanup(server.shutdown)
        host = f'http://127.0.0.1:{server.server_port}'

        def fetch(route, body=None):
            payload = json.dumps(body).encode() if body is not None else None
            ask = Request(host+route,payload,headers={'Content-Type':'application/json'})
            with urlopen(ask,timeout=2) as response:
                self.assertEqual(response.headers.get_content_type(),'application/json')
                return json.load(response)

        self.assertEqual(fetch('/healthz'), {'status':'up'})
        self.assertIn('/action/publish', fetch('/routes')['post'])
        self.assertTrue(fetch('/action/new-upload', PAYLOAD)['created'])
        with self.assertRaises(HTTPError) as caught:
            fetch('/action/append', {**PAYLOAD,'offset':9,'base64':self.packet['base64']})
        with caught.exception as problem:
            self.assertEqual(problem.code, 400)
            self.assertIn('skips',json.load(problem)['error'])
        self.assertEqual(fetch('/action/append', {**PAYLOAD,'offset':0,'base64':self.packet['base64']})['next_offset'],len(self.raw))
        response = fetch('/action/publish', {**PAYLOAD,'edition':'launch'})
        self.assertEqual(response['status'],'published')
        self.assertEqual(response['checksum'],self.packet['sha256'])
