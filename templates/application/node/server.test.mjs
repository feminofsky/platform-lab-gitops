import test from 'node:test';
import assert from 'node:assert/strict';
import { response } from './server.mjs';

test('reports service and revision', () => {
  process.env.REVISION = 'test';
  assert.deepEqual(response('/'), [200, { service: '__NAME__', revision: 'test' }]);
});
test('health and readiness', () => {
  for (const path of ['/healthz', '/readyz']) {
    assert.deepEqual(response(path), [200, { status: 'ok' }]);
  }
});
test('unknown route', () => assert.equal(response('/missing')[0], 404));
