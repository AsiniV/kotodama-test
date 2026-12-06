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

for (const format of ['web', 'source']) {
  test('download fetches the authenticated ' + format + ' archive', async t => {
    const calls = transport(t, new Response('PK'));
    const file = format === 'web' ? await client.download('p') : await client.download('p', format);
    assert.equal(file.filename, 'p_' + format + '.zip');
    assert.equal(await file.blob.text(), 'PK');
    assert.equal(calls[0].url, '/api/v1/generation/p/download?format=' + format);
    assert.equal(calls[0].headers.Authorization, 'Bearer ' + token);
  });
}

test('token errors expose the server add-on offer', async t => {
  const message = 'An additional generation token costs $6.';
  transport(t, Response.json({ detail: { code: 'NO_GENERATION_TOKEN', message } }, { status: 402 }));
  await assert.rejects(client.start({}), { status: 402, message });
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
