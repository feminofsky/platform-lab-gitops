"""Small HTTP starter for the platform lab."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os


def response(path):
    if path == '/':
        return 200, {'service': '__NAME__', 'revision': os.getenv('REVISION', 'dev')}
    if path in ('/healthz', '/readyz'):
        return 200, {'status': 'ok'}
    return 404, {'error': 'not found'}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self):
        status, data = response(self.path.partition('?')[0])
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
