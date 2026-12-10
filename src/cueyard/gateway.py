import json
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .office import ACTIONS, cabinet, operation


class Gateway(BaseHTTPRequestHandler):
    def __init__(self, *args, db, **kwargs):
        self.db = db
        super().__init__(*args, **kwargs)

    def answer(self, status, row):
        data = json.dumps(row, ensure_ascii=False, allow_nan=False).encode('utf8')
        self.send_response(status)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/healthz':
            with cabinet(self.db) as conn:
                conn.execute('PRAGMA schema_version').fetchone()
            self.answer(HTTPStatus.OK, {'status': 'up'})
        elif path == '/routes':
            self.answer(HTTPStatus.OK, {'post': sorted('/action/' + item for item in ACTIONS)})
        else:
            self.answer(HTTPStatus.NOT_FOUND, {'error': 'route unavailable'})

    def do_POST(self):
        path = urlparse(self.path).path
        action = path.removeprefix('/action/')
        if not path.startswith('/action/') or action not in ACTIONS:
            self.answer(HTTPStatus.NOT_FOUND, {'error': 'invalid action'})
            return
        try:
            width = int(self.headers.get('Content-Length', '0'))
            if not 0 < width <= 16 * 1024 * 1024:
                raise ValueError('body length exceeds request capacity')
            data = json.loads(self.rfile.read(width))
            output = operation(self.db, action, data)
        except (KeyError, ValueError, TypeError, RecursionError) as error:
            self.answer(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        else:
            self.answer(HTTPStatus.OK, output)


def serve(path, bind, port):
    with ThreadingHTTPServer((bind, port), partial(Gateway, db=path)) as server:
        server.serve_forever()
