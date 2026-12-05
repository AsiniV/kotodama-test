import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

// Run the production client on every supported Node version, including Node 20.
const source = await readFile(new URL('../app/lib/api.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { gameClient, login } = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'));

function transport(t, ...replies) {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ url, ...init });
    assert.ok(replies.length, 'unexpected request: ' + url);
    return replies.shift();
  });
  return calls;
}
const token = 'session-token';
const client = gameClient(token, () => assert.fail('unexpected expiry'));

test('login and authenticated library, generation, polling, preview, export and deletion requests', async t => {
  const calls = transport(t, Response.json({ access_token: token }), ...Array.from({ length: 7 }, () => Response.json({})));
  const input = { project_name: 'Lantern', genre: 'rpg', controls: { move: 'arrows' } };
  const signal = new AbortController().signal;
  assert.equal(await login('owner@example.org', 'pass'), token);
  await client.library(signal);
  await client.start(input);
  await client.status('p', signal);
  await client.preview('p', signal);
  await client.exportWeb('p');
  await client.exportStatus('job', signal);
  await client.remove('p');
  assert.deepEqual(calls.map(c => [c.method ?? 'GET', c.url]), [
    ['POST', '/api/v1/auth/login'], ['GET', '/api/v1/auth/me?include_projects=true'],
    ['POST', '/api/v1/generation/start'], ['GET', '/api/v1/generation/status/p?include_thumbnail=true'],
    ['POST', '/api/v1/generation/p/preview'], ['POST', '/api/v1/export/request'],
    ['GET', '/api/v1/export/status/job'], ['DELETE', '/api/v1/generation/p'],
  ]);
  assert.deepEqual(JSON.parse(calls[0].body), { email: 'owner@example.org', password: 'pass' });
  assert.deepEqual(JSON.parse(calls[2].body), input);
  assert.deepEqual(JSON.parse(calls[5].body), { project_id: 'p', platform: 'web' });
  for (const call of calls.slice(1)) assert.equal(call.headers.Authorization, 'Bearer ' + token);
  assert.equal(calls[3].signal, signal);
  assert.equal(calls[4].credentials, 'same-origin');
});

test('Free download stops at the paywall without fetching source', async t => {
  const action = { type: 'paywall', url: null };
  const calls = transport(t, Response.json({ download_action: action }));
  assert.deepEqual(await client.download('p'), action);
  assert.deepEqual(calls.map(c => [c.method, c.url]), [['POST', '/api/v1/generation/p/preview?download_only=true']]);
});

test('paid download follows the authorized source action and preserves binary bytes', async t => {
  const url = '/api/v1/generation/p/download?format=source';
  const calls = transport(t, Response.json({ download_action: { type: 'download', url } }), new Response('PK'));
  const file = await client.download('p');
  assert.equal(file.type, 'file');
  assert.equal(await file.blob.text(), 'PK');
  assert.equal(calls[1].url, url);
  assert.equal(calls[1].headers.Authorization, 'Bearer ' + token);
});

test('unbuilt export is recoverable, expired session signals sign-in', async t => {
  transport(t, new Response(null, { status: 501 }), new Response(null, { status: 401 }));
  let expired = 0;
  const session = gameClient(token, () => expired++);
  await assert.rejects(session.preview('p'), { status: 501 });
  assert.equal(expired, 0);
  await assert.rejects(session.status('p'), { status: 401 });
  assert.equal(expired, 1);
});
