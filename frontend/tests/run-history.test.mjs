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
    'next/image': 'img', 'next/link': 'a',
    'next/navigation': { useRouter: () => ({}), useSearchParams: () => new URLSearchParams() },
  },
});
const { default: Projects } = load('../app/projects/page.tsx');
const { default: Admin } = load('../app/admin/page.tsx');
const { useSession } = load('../app/store/session.ts');

for (const admin of [false, true]) {
  test((admin ? 'admin' : 'owner') + ' opens a saved edit and a legacy snapshot from the project', async t => {
    const base = (admin ? '/api/v1/admin/generations' : '/api/v1/generation') + '/game/runs';
    const edit = { run_id: 'new', operation: 'edit', status: 'completed', progress: 100, attempt_number: 1 };
    const legacy = { ...edit, run_id: 'legacy', operation: null, legacy: true, attempt_number: 2 };
    const calls = [];
    const replies = {
      '/api/v1/auth/me': { is_superuser: true },
      '/api/v1/admin/plans': [],
      '/api/v1/admin/generations?limit=26&offset=0': [{ project_id: 'game', name: 'Forest' }],
      '/api/v1/auth/me?include_projects=true': { projects: [{ id: 'game', name: 'Forest' }] },
      '/api/v1/generation/status/game?include_thumbnail=true': { ...edit, web_export: { status: 'ready' } },
      [base + '?limit=26&offset=0']: [edit, legacy],
      [base + '/new']: { ...edit, events: [{ stage: 'coder', message: 'Saved event', progress_pct: 50 }] },
      [base + '/legacy']: { ...legacy, events: [] },
    };
    t.mock.method(globalThis, 'fetch', async (url, init) => {
      assert.equal(init.headers.Authorization, 'Bearer signed-in');
      assert.ok(replies[url], url);
      calls.push(url);
      return Response.json(replies[url]);
    });
    useSession.setState({ token: 'signed-in', ready: true });
    let page;
    await act(async () => {
      page = create(createElement(admin ? Admin : Projects), {
        createNodeMock: element => element.type === 'dialog' ? { showModal() {}, close() {} } : null,
      });
    });
    t.after(() => act(() => page.unmount()));
    const click = async label => act(async () => {
      page.root.findAllByType('button').find(b => b.children.includes(label)).props.onClick();
    });
    if (admin) await click('Генерации');
    assert.ok(!calls.some(url => url.includes('/runs')));
    await click('История запусков');
    const rows = () => page.root.findByType('ol').findAllByType('button');
    assert.equal(rows().length, 2);
    await act(async () => rows()[0].props.onClick());
    assert.match(JSON.stringify(page.toJSON()), /Saved event/);
    await click('Все запуски');
    await act(async () => rows()[1].props.onClick());
    const html = JSON.stringify(page.toJSON());
    assert.match(html, /Архивная запись/);
    assert.match(html, /Нет сохранённых событий/);
    assert.doesNotMatch(html, /Saved event/);
    assert.deepEqual(calls.filter(url => url.startsWith(base + '/')), [base + '/new', base + '/legacy']);
  });
}

test('a held history item suppresses even earlier event text and result details', async t => {
  const { RunHistory } = load('../app/components/RunHistory.tsx');
  const held = { run_id: 'held', status: 'failed', progress: 90, attempt_number: 1 };
  const client = {
    runs: async () => ({ rows: [held] }),
    run: async () => ({ ...held, error_message: 'STANDARD_ONLY. PRIVATE_MARKER',
      events: [{ stage: 'commit', message: 'PRIVATE_MARKER' }], result: { rooms_visited: ['PRIVATE_MARKER'] } }),
  };
  let page;
  await act(async () => {
    page = create(createElement(RunHistory, { client, id: 'game', name: 'Forest' }), {
      createNodeMock: element => element.type === 'dialog' ? { showModal() {}, close() {} } : null,
    });
  });
  t.after(() => act(() => page.unmount()));
  await act(async () => page.root.findByType('button').props.onClick());
  await act(async () => page.root.findByType('ol').findByType('button').props.onClick());
  assert.doesNotMatch(JSON.stringify(page.toJSON()), /PRIVATE_MARKER/);
  assert.match(page.root.findByProps({ role: 'alert' }).children[0], /пересмотр/);
});
