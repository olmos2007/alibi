// Step 20: every way a request can fail ends as a named reason, never as an empty or stale result.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fetchJson, type HttpPolicy, type HttpResponse } from '../src/adapters/http';
import { needsConsent } from '../src/forge/consent';
import { FAST, response } from './support/site';

function client(...answers: (HttpResponse | Error | 'hang')[]) {
  const pauses: number[] = [];
  let calls = 0;
  const policy: HttpPolicy = { ...FAST, attemptTimeoutMs: 20, totalTimeoutMs: 18_000, mustPropagate: needsConsent, sleep: async (ms) => void pauses.push(ms) };
  const send = async () => {
    const answer = answers[Math.min(calls, answers.length - 1)]!;
    calls += 1;
    if (answer === 'hang') return new Promise<HttpResponse>(() => {});
    if (answer instanceof Error) throw answer;
    return answer;
  };
  return { run: () => fetchJson(send, policy), pauses, calls: () => calls };
}

test('401, 403 and 404 are one and the same answer, given at once', async () => {
  for (const status of [401, 403, 404]) {
    const c = client(response(status, {}));
    assert.deepEqual(await c.run(), { ok: false, failure: { kind: 'NO_ACCESS', retryAfterSeconds: null } });
    assert.equal(c.calls(), 1);
  }
});

test('429 waits as long as asked, then succeeds', async () => {
  const c = client(response(429, {}, { 'Retry-After': '2' }), response(200, { id: '1' }));
  assert.deepEqual(await c.run(), { ok: true, value: { id: '1' } });
  assert.deepEqual(c.pauses, [2000]);
});

test('429 with a long wait is reported instead of blocking the panel', async () => {
  const c = client(response(429, {}, { 'Retry-After': '120' }));
  assert.deepEqual(await c.run(), { ok: false, failure: { kind: 'RATE_LIMITED', retryAfterSeconds: 120 } });
  assert.deepEqual([c.calls(), c.pauses], [1, []]);
});

test('retries are limited', async () => {
  const limited = client(response(429, {}, { 'Retry-After': '1' }));
  assert.equal(((await limited.run()) as { failure: { kind: string } }).failure.kind, 'RATE_LIMITED');
  assert.equal(limited.calls(), 3);
  const broken = client(response(503, {}));
  assert.equal(((await broken.run()) as { failure: { kind: string } }).failure.kind, 'PRODUCT_ERROR');
  assert.equal(broken.calls(), 3);
});

test('the time for all attempts together is limited', async () => {
  let now = 0;
  let calls = 0;
  const policy: HttpPolicy = { ...FAST, totalTimeoutMs: 5_000, now: () => now, sleep: async (ms) => void (now += ms) };
  const send = async () => {
    calls += 1;
    now += 3_000;
    return response(503, {});
  };
  assert.equal((await fetchJson(send, policy)).ok, false);
  assert.equal(calls, 2);
});

test('a server error followed by an answer succeeds', async () => {
  assert.equal((await client(response(502, {}), response(200, {})).run()).ok, true);
});

test('a request that never answers ends as TIMEOUT', async () => {
  const c = client('hang');
  assert.deepEqual(await c.run(), { ok: false, failure: { kind: 'TIMEOUT', retryAfterSeconds: null } });
});

test('a broken body ends as BAD_RESPONSE and other client errors are not retried', async () => {
  assert.deepEqual(await client(response(200, '{')).run(), { ok: false, failure: { kind: 'BAD_RESPONSE', retryAfterSeconds: null } });
  const c = client(response(400, {}));
  assert.equal(((await c.run()) as { failure: { kind: string } }).failure.kind, 'PRODUCT_ERROR');
  assert.equal(c.calls(), 1);
});

test('the consent error reaches the platform; other platform errors become failures', async () => {
  const consent = Object.assign(new Error('Authentication Required'), { name: 'NEEDS_AUTHENTICATION_ERR', status: 401 });
  await assert.rejects(client(consent).run(), { name: 'NEEDS_AUTHENTICATION_ERR' });
  const refused = Object.assign(new Error('proxy'), { name: 'PROXY_ERR', status: 403 });
  assert.deepEqual(await client(refused).run(), { ok: false, failure: { kind: 'NO_ACCESS', retryAfterSeconds: null } });
});
