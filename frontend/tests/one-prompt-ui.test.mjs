import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createJiti } from 'jiti';
import { createElement } from 'react';
import { act, create } from 'react-test-renderer';

// Render the real pages, session gate, HTTP client and polling hook without a browser.
const router = { push() {} };
const load = createJiti(import.meta.url, {
  jsx: { runtime: 'automatic' },
  alias: { '@': fileURLToPath(new URL('../app', import.meta.url)) },
  virtualModules: {
    'next/link': 'a',
    'next/navigation': {
      useRouter: () => router,
      useSearchParams: () => new URL(router.push.mock.calls[0].arguments[0], 'http://test').searchParams,
    },
  },
});
const { default: Home } = load('../app/page.tsx');
const { default: Projects } = load('../app/projects/page.tsx');
const { useSession } = load('../app/store/session.ts');
const idea = '  Лисёнок ищет светлячков.\nЗажги маяк!  ';
const start = '/api/v1/generation/start-prompt';

function openHome(t, ...responses) {
  const calls = [];
  t.mock.method(router, 'push');
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ url, ...init });
    assert.ok(responses.length, 'unexpected request: ' + url);
    return responses.shift();
  });
  useSession.setState({ token: 'owner', ready: true, expired: false });
  let page;
  act(() => { page = create(createElement(Home)); });
  t.after(() => act(() => page.unmount()));
  const field = () => page.root.findByType('textarea').props;
  const button = () => page.root.findByType('button').props;
  const fill = value => act(() => field().onChange({ target: { value } }));
  const submit = () => page.root.findByType('form').props.onSubmit({ preventDefault() {} });
  return { page, calls, field, button, fill, submit };
}

test('one description and a double submit start once and open only the returned project', async t => {
  const { page, calls, field, button, fill, submit } = openHome(t,
    Response.json({ project_id: 'chosen' }),
    Response.json({ projects: [{ id: 'other', name: 'Old game' }, { id: 'chosen', name: 'Маяк' }] }),
    Response.json({ status: 'running', progress: 37, current_agent: 'coder', attempt_number: 1 }));
  assert.equal(page.root.findAllByType('input').length, 0);
  assert.equal(field().maxLength, 4000);
  assert.ok(page.root.findByProps({ href: '/wizard' }).children.includes('Расширенный режим'));
  fill(idea);
  assert.equal(button().disabled, false);
  // Both submits reach the same handler before React can disable the button.
  await act(async () => { await Promise.all([submit(), submit()]); });
  assert.equal(button().disabled, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, start);
  assert.equal(calls[0].method, 'POST');
  assert.equal(calls[0].headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(calls[0].body), { text_description: idea });
  assert.deepEqual(router.push.mock.calls.map(call => call.arguments), [['/projects?project=chosen']]);
  await act(async () => page.update(createElement(Projects)));
  assert.deepEqual(calls.map(call => call.url), [start, '/api/v1/auth/me?include_projects=true',
    '/api/v1/generation/status/chosen?include_thumbnail=true']);
  for (const call of calls) assert.equal(call.headers.Authorization, 'Bearer owner');
  assert.equal(page.root.findByType('h2').children[0], 'Маяк');
  assert.equal(page.root.findByProps({ role: 'progressbar' }).props['aria-valuenow'], 37);
});

test('a 3D plan keeps the original text and never navigates to a missing project', async t => {
  const text = '  3D: стойка в кафе.\n';
  const plan = { zones: ['cafe'] };
  const { page, calls, field, button, fill, submit } = openHome(t,
    Response.json({ detail: { code: 'UNSUPPORTED_3D_MECHANIC', unsupported: ['flight'] } }, { status: 422 }),
    Response.json({ status: 'planned', text_description: text, plan, game_ir: { schema_version: 3 } }));
  fill(text + 'Полёты.');
  await act(submit);
  assert.match(page.root.findByProps({ role: 'alert' }).children[0], /flight/);
  fill(text);
  await act(submit);
  assert.deepEqual(JSON.parse(page.root.findByType('pre').children[0]), plan);
  assert.equal(field().value, text);
  assert.equal(button().disabled, false);
  assert.equal(calls.length, 2);
  assert.equal(router.push.mock.callCount(), 0);
  fill(idea);
  assert.equal(page.root.findAllByType('pre').length, 0);
});

test('empty and whitespace-only input cannot start generation', async t => {
  const { calls, button, fill, submit } = openHome(t);
  for (const text of ['', ' \t\n ']) {
    fill(text);
    assert.equal(button().disabled, true);
    await act(submit);
  }
  assert.equal(calls.length, 0);
  assert.equal(router.push.mock.callCount(), 0);
});

const offer = {
  code: 'NO_GENERATION_TOKEN', message: 'No generation token available. An additional token costs $6.',
  addon: { kind: 'generation_addon', price_cents: 600, currency: 'USD' },
};
for (const [status, response, message] of [
  [402, Response.json({ detail: offer }, { status: 402 }), 'Нет доступных токенов генерации. Дополнительный токен стоит 6,00 $.'],
  [500, new Response('Internal Server Error', { status: 500 }), 'Ошибка сервера (500). Повторите попытку.'],
]) {
  test(status + ' shows the error, keeps the full text and allows a manual retry', async t => {
    const { page, calls, field, button, fill, submit } = openHome(t, response, Response.json({ project_id: 'retry' }));
    fill(idea);
    await act(submit);
    assert.equal(page.root.findByProps({ role: 'alert' }).children[0], message);
    assert.equal(field().value, idea);
    assert.equal(button().disabled, false);
    assert.equal(calls.length, 1);
    assert.equal(router.push.mock.callCount(), 0);
    await act(submit);
    assert.deepEqual(calls.map(call => call.url), [start, start]);
    assert.equal(calls[1].body, calls[0].body);
    assert.deepEqual(router.push.mock.calls[0].arguments, ['/projects?project=retry']);
  });
}

test('401 goes back through the session gate without opening a project', async t => {
  const { page, fill, submit } = openHome(t, new Response(null, { status: 401 }));
  fill(idea);
  await act(submit);
  assert.equal(useSession.getState().token, null);
  assert.equal(page.root.findByType('h2').children[0], 'Вход в студию');
  assert.equal(router.push.mock.callCount(), 0);
});

test('a playable 3D request opens its project and shows only the worker pipeline', async t => {
  const { page, fill, submit } = openHome(t,
    Response.json({ project_id: 'two-rooms', run_id: 'two-rooms' }),
    Response.json({ projects: [{ id: 'two-rooms', name: 'Кафе' }] }),
    Response.json({ is_3d: true, status: 'running', progress: 35, current_agent: 'playtest', attempt_number: 1 }));
  fill('3D. В кафе получи жетон, сходи на склад и вернись.');
  await act(submit);
  assert.equal(router.push.mock.calls[0].arguments[0], '/projects?project=two-rooms');
  await act(async () => page.update(createElement(Projects)));
  const steps = page.root.findByType('ol').findAllByType('li');
  assert.deepEqual(steps.map(li => li.children[0]), ['Сборка 3D', 'Проверка маршрута', 'Сохранение']);
  assert.equal(steps[1].props['aria-current'], 'step');
});
