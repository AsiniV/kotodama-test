import assert from 'node:assert/strict';
import test from 'node:test';
import { gameClient } from './client-fixture.mjs';

function session(t, role = true) {
  const calls = [];
  const replies = [];
  let expired = 0;
  t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(init.headers.Authorization, 'Bearer signed-in');
    assert.equal(init.cache, 'no-store');
    calls.push({ path, method: init.method ?? 'GET', body: init.body && JSON.parse(init.body), signal: init.signal });
    if (path === '/api/v1/auth/me') return Response.json({ id: 3, is_superuser: role });
    assert.ok(replies.length, 'unexpected request: ' + path);
    const reply = replies.shift();
    if (reply instanceof Error) throw reply;
    return reply instanceof Response ? reply : Response.json(reply);
  });
  return { client: gameClient('signed-in', () => expired++), calls, replies, expired: () => expired };
}

test('a regular account cannot open the panel or request an admin table', async t => {
  const { client, calls } = session(t, false);
  await assert.rejects(client.openAdmin(), { status: 403 });
  assert.deepEqual(calls.map(c => c.path), ['/api/v1/auth/me']);
});

test('admin tables page users and generations without omitting the lookahead row', async t => {
  const { client, calls, replies } = session(t);
  const admin = await client.openAdmin();
  const signal = new AbortController().signal;
  const rows = Array.from({ length: 26 }, (_, i) => ({ id: i + 1 }));
  const plan = { code: 'premium', price_cents: 2500 };
  replies.push(rows, rows.slice(25), [plan], []);
  assert.deepEqual(await admin.users(0, signal), { rows: rows.slice(0, 25), hasNext: true });
  assert.deepEqual(await admin.users(1, signal), { rows: [{ id: 26 }], hasNext: false });
  assert.deepEqual(await admin.plans(signal), [plan]);
  assert.deepEqual(await admin.generations(2, signal), { rows: [], hasNext: false });
  assert.deepEqual(calls.slice(1).map(c => [c.method, c.path, c.signal]), [
    ['GET', '/api/v1/admin/users?limit=26&offset=0', signal],
    ['GET', '/api/v1/admin/users?limit=26&offset=25', signal],
    ['GET', '/api/v1/admin/plans', signal],
    ['GET', '/api/v1/admin/generations?limit=26&offset=50', signal],
  ]);
});

test('credit and plan retries reuse the original key, then a new grant gets a fresh key', async t => {
  const { client, calls, replies } = session(t);
  const admin = await client.openAdmin();
  for (const delta of [0, NaN, 1.5, 2 ** 31, -(2 ** 31) - 1]) {
    assert.throws(() => admin.adjustCredits(1, 'edit', delta), { status: 422 });
  }
  const actions = [
    { run: () => admin.adjustCredits(1, 'edit', -2), body: { token_type: 'edit', delta: -2 },
      path: 'credits/adjust', receipt: { ledger_id: 17, delta: -2, token_type: 'edit' } },
    { run: () => admin.changePlan(1, 'diamond'), body: { plan_code: 'diamond' },
      path: 'subscription', receipt: { purchase_id: 23, plan_code: 'diamond' } },
  ];
  for (const { run, body, path, receipt } of actions) {
    replies.push(new TypeError('response lost'), receipt, receipt);
    await assert.rejects(run(), /response lost/);
    assert.deepEqual(await run(), receipt);
    await run();
    const [original, retry, next] = calls.slice(-3);
    const key = original.body.idempotency_key;
    assert.ok(typeof key === 'string' && key.length > 0);
    assert.deepEqual(original, { method: 'POST', path: '/api/v1/admin/users/1/' + path,
      body: { ...body, idempotency_key: key }, signal: undefined });
    assert.deepEqual(retry, original);
    assert.notEqual(next.body.idempotency_key, key);
  }
  assert.equal(calls.length, 7);
});

test('disable targets the selected account and permission changes reach the guard', async t => {
  const { client, calls, replies, expired } = session(t);
  const admin = await client.openAdmin();
  replies.push({ id: 2, is_active: false }, new Response(null, { status: 403 }), new Response(null, { status: 401 }));
  assert.equal((await admin.disableUser(2)).is_active, false);
  assert.deepEqual(calls.at(-1), { path: '/api/v1/admin/users/2', method: 'PATCH',
    body: { is_active: false }, signal: undefined });
  await assert.rejects(admin.changePlan(2, 'diamond'), { status: 403 });
  assert.equal(expired(), 0);
  await assert.rejects(admin.users(0, new AbortController().signal), { status: 401 });
  assert.equal(expired(), 1);
});
