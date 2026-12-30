import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createJiti } from 'jiti';
import { createElement } from 'react';
import { act, create } from 'react-test-renderer';

const load = createJiti(import.meta.url, {
  jsx: { runtime: 'automatic' },
  alias: { '@': fileURLToPath(new URL('../app', import.meta.url)) },
  virtualModules: {
    'next/link': 'a', 'next/image': 'img',
    'next/navigation': { useParams: () => ({ projectId: 'game' }), useSearchParams: () => new URLSearchParams(), useRouter: () => ({}) },
  },
});
const { default: Projects } = load('../app/projects/page.tsx');
const { default: Preview } = load('../app/preview/[projectId]/page.tsx');
const { useSession } = load('../app/store/session.ts');
const web = status => ({ status, run_id: 'edit', job_id: 'build' });
const state = (phase, status = 'completed') => Response.json({ status, web_export: web(phase) });
const list = () => Response.json({ projects: [{ id: 'game', name: 'Forest' }] });

async function open(t, component, ...responses) {
  const calls = [];
  const timers = [];
  const original = globalThis.setTimeout;
  t.mock.method(globalThis, 'setTimeout', (fn, delay, ...args) => {
    if (delay === 2500) return timers.push(fn);
    return original(fn, delay, ...args);
  });
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ url, ...init });
    return responses.shift();
  });
  useSession.setState({ token: 'owner', ready: true, expired: false });
  let page;
  await act(async () => { page = create(createElement(component)); });
  t.after(() => act(() => page.unmount()));
  return {
    calls, page, timers,
    tick: async () => act(async () => { await timers.shift()(); }),
    button: text => page.root.findAllByType('button').find(b => b.children.includes(text)),
    play: () => page.root.findAllByType('a').filter(a => a.props.href === '/preview/game'),
  };
}

test('library keeps polling through generation completion and enables Play only for ready', async t => {
  const ui = await open(t, Projects, list(), state('waiting', 'running'), state('waiting'), state('exporting'), state('ready'));
  for (const label of ['Генерация', 'Генерация завершена', 'Идёт веб-экспорт']) {
    assert.equal(ui.play().length, 0);
    assert.ok(ui.button('Играть').props.disabled);
    assert.ok(ui.page.root.findByProps({ role: 'status' }).children.includes(label));
    await ui.tick();
  }
  assert.equal(ui.play().length, 1);
  assert.equal(ui.timers.length, 0);
  assert.ok(ui.calls.every(call => !call.method));
});

test('an interrupted 3D edit keeps Play during polling and allows retry after failure', async t => {
  const snapshot = (status, build) => Response.json({
    is_3d: true, run_id: 'edit', status, web_export: web(build),
    playable: { status: 'ready', run_id: 'game', job_id: 'original' },
  });
  const ui = await open(t, Projects, list(), snapshot('running', 'waiting'), snapshot('failed', 'blocked'));
  assert.equal(ui.play().length, 1);
  assert.equal(ui.page.root.findAllByType('textarea').length, 0);
  await ui.tick();
  assert.equal(ui.play().length, 1);
  assert.equal(ui.page.root.findAllByType('textarea').length, 1);
  assert.equal(ui.timers.length, 0);
});

test('export retry targets the failed edit without starting generation', async t => {
  const ui = await open(t, Projects, list(), state('failed'), Response.json({ job_id: 'retry' }), state('ready'));
  assert.ok(ui.button('Играть').props.disabled);
  await act(ui.button('Повторить экспорт').props.onClick);
  const posts = ui.calls.filter(call => call.method === 'POST');
  assert.deepEqual(posts.map(call => call.url), ['/api/v1/export/request']);
  assert.deepEqual(JSON.parse(posts[0].body), { project_id: 'game', run_id: 'edit', platform: 'web' });
  assert.equal(ui.play().length, 1);
});

for (const [label, response] of [
  ['failed generation', state('blocked', 'failed')],
  ['unknown status', new Response(null, { status: 500 })],
  ['missing evidence', Response.json({ status: 'completed' })],
]) {
  test(label + ' offers no playable URL', async t => {
    const ui = await open(t, Projects, list(), response);
    assert.equal(ui.play().length, 0);
    assert.ok(ui.button('Играть').props.disabled);
    assert.equal(ui.button('Повторить экспорт'), undefined);
  });
}

test('opening preview during export waits for the server URL without a manual job', async t => {
  globalThis.document = { addEventListener() {}, removeEventListener() {} };
  const url = 'http://localhost:8084/games/game/build/game_web.html';
  const ui = await open(t, Preview, Response.json({ detail: { web_export: web('exporting') } }, { status: 501 }),
    Response.json({ preview_url: url }));
  assert.equal(ui.page.root.findAllByType('iframe').length, 0);
  assert.equal(ui.button('Собрать веб-версию'), undefined);
  await ui.tick();
  assert.equal(ui.page.root.findByType('iframe').props.src, url);
  assert.deepEqual(ui.calls.map(call => call.url), Array(2).fill('/api/v1/generation/game/preview'));
  assert.equal(ui.timers.length, 0);
  t.after(() => { delete globalThis.document; });
});

test('published module edits offer the next attachment until the recipe is installed', async t => {
  for (const [next, hint] of [['workshop', /мастерскую/], ['recipe', /рецепт/], [null, null]]) {
    await t.test(next ?? 'complete', async t => {
      const ui = await open(t, Projects, list(), Response.json({
        is_3d: true, run_id: 'edit', status: 'completed', web_export: web('ready'),
        playable: web('ready'), next_extension: next,
      }));
      assert.equal(ui.play().length, 1);
      const fields = ui.page.root.findAllByType('textarea');
      assert.equal(fields.length, next ? 1 : 0);
      if (hint) assert.match(fields[0].props.placeholder, hint);
    });
  }
});

test('a blocked run cannot be its own fallback or a source for a cover', async t => {
  const ui = await open(t, Projects, list(), Response.json({
    status: 'failed', run_id: 'edit', playable: web('ready'), web_export: web('blocked'),
    thumbnail: '/PRIVATE_MARKER.png', error_message: 'PRIVATE_MARKER',
  }));
  assert.equal(ui.page.root.findAllByType('img').length, 0);
  assert.doesNotMatch(JSON.stringify(ui.page.toJSON()), /PRIVATE_MARKER/);
  assert.equal(ui.play().length, 0);
  assert.ok(ui.button('Скачать игру').props.disabled);
  assert.equal(ui.timers.length, 0);
});

test('a blocked preview waits for a new action without creating a job', async t => {
  globalThis.document = { addEventListener() {}, removeEventListener() {} };
  t.after(() => { delete globalThis.document; });
  const denied = () => Response.json({ detail: { web_export: web('blocked') } }, { status: 501 });
  const ui = await open(t, Preview, denied(), denied());
  assert.equal(ui.page.root.findAllByType('iframe').length, 0);
  assert.ok(ui.button('Скачать игру').props.disabled);
  assert.equal(ui.timers.length, 0);
  assert.equal(ui.calls.length, 1);
  await act(async () => ui.button('Проверить снова').props.onClick());
  assert.deepEqual(ui.calls.map(call => call.url), Array(2).fill('/api/v1/generation/game/preview'));
});
