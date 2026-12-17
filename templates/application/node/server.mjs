import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';

export function response(path) {
  if (path === '/') {
    return [200, { service: '__NAME__', revision: process.env.REVISION ?? 'dev' }];
  }
  if (path === '/healthz' || path === '/readyz') return [200, { status: 'ok' }];
  return [404, { error: 'not found' }];
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  createServer((req, res) => {
    const [status, body] = req.method === 'GET'
      ? response(req.url.split('?')[0])
      : [405, { error: 'method not allowed' }];
    res.writeHead(status, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(body));
  }).listen(8080, '0.0.0.0');
}
