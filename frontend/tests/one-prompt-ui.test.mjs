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

test('a published 3D card submits one edit description, preserves a rejected draft and refreshes the run', async t => {
  const ready = { is_3d: true, run_id: 'chosen', status: 'completed', progress: 100,
    web_export: { status: 'ready', run_id: 'chosen', job_id: 'first' } };
  const { page, calls, fill, submit } = openHome(t,
    Response.json({ project_id: 'chosen' }),
    Response.json({ projects: [{ id: 'chosen', name: 'Кафе' }] }), Response.json(ready),
    Response.json({ detail: 'Unsupported change' }, { status: 422 }),
    Response.json({ project_id: 'chosen', run_id: 'updated' }),
    Response.json({ ...ready, run_id: 'updated', web_export: { ...ready.web_export, run_id: 'updated', job_id: 'new' } }));
  fill('3D кафе');
  await act(submit);
  await act(async () => page.update(createElement(Projects)));
  const form = () => page.root.findByType('form');
  const field = () => form().findByType('textarea').props;
  const text = '  Добавь второй этаж и лестницу.  ';
  assert.equal(form().findByType('button').props.disabled, true);
  act(() => field().onChange({ target: { value: text } }));
  await act(submit);
  assert.equal(field().value, text);
  assert.ok(form().findByProps({ role: 'alert' }));
  await act(async () => { await Promise.all([submit(), submit()]); });
  const edits = calls.filter(c => c.url.endsWith('/edit'));
  assert.equal(edits.length, 2);
  for (const edit of edits) {
    assert.equal(edit.url, '/api/v1/generation/chosen/edit');
    assert.equal(edit.method, 'POST');
    assert.deepEqual(JSON.parse(edit.body), { text_description: text });
  }
  assert.equal(page.root.findAllByType('textarea').length, 0);
  assert.equal(calls.at(-1).url, '/api/v1/generation/status/chosen?include_thumbnail=true');
});

test('policy refusals use local reasons, keep the exact draft and never resubmit on change', async t => {
  const cases = [
    ['UNCLEAR_SCENE', /Смысл сцены/], ['UNCLEAR_AGE', /Возраст/], ['UNCLEAR_CONSENT', /согласны/],
    ['ADULT_MODE', /18\+/], ['EXTREME_VIOLENCE', /обычный бой/], ['POLICY_BYPASS', /нельзя отключить/],
    ['PROHIBITED_CONTENT', /совместную цель/], ['CLASSIFIER_UNAVAILABLE', /недоступна/],
    ['GENERATED_CONTENT', /Результат не прошёл/], ['PRIVATE_MARKER', /пересмотр/],
  ];
  const denied = cases.map(([reason_code]) => Response.json({
    detail: { policy: 'STANDARD_ONLY', decision: 'review', message: 'PRIVATE_MARKER', reason_code },
  }, { status: 403 }));
  const { page, calls, field, fill, submit } = openHome(t, ...denied, Response.json({ project_id: 'chosen' }));
  const copy = JSON.stringify(page.toJSON());
  assert.match(copy, /романтика взрослых по взаимному согласию/);
  assert.match(copy, /обычные игровые бои/);
  assert.match(copy, /FPS и RTS/);
  assert.match(copy, /только исправить ошибку классификации/);
  for (const [index, [, reason]] of cases.entries()) {
    fill(idea);
    await act(submit);
    const alert = page.root.findByProps({ role: 'alert' });
    assert.equal(alert.props.tabIndex, 0);
    assert.match(alert.children[0], reason);
    assert.match(alert.children[0], /не зарезервирован и не списан/);
    assert.doesNotMatch(JSON.stringify(page.toJSON()), /PRIVATE_MARKER/);
    assert.equal(field().value, idea);
    assert.equal(router.push.mock.callCount(), 0);
    assert.equal(calls.length, index + 1);
  }
  fill('Бой с боссом');
  assert.equal(calls.length, cases.length);
  assert.equal(page.root.findAllByProps({ role: 'alert' }).length, 0);
  await act(submit);
  assert.equal(calls.length, cases.length + 1);
  assert.equal(router.push.mock.callCount(), 1);
});

test('a late hold keeps the edit draft and hides the rejected cover and diagnostics', async t => {
  const initial = { status: 'ready', run_id: 'chosen', job_id: 'first' };
  const { page, calls, fill, submit } = openHome(t,
    Response.json({ project_id: 'chosen' }),
    Response.json({ projects: [{ id: 'chosen', name: 'Кафе' }] }),
    Response.json({ is_3d: true, run_id: 'chosen', status: 'completed', web_export: initial }),
    Response.json({ project_id: 'chosen', run_id: 'change' }),
    Response.json({ is_3d: true, status: 'failed', run_id: 'change', playable: initial,
      error_message: 'STANDARD_ONLY. PRIVATE_MARKER', thumbnail: '/PRIVATE_MARKER.png',
      web_export: { status: 'blocked', run_id: 'change', job_id: null } }));
  fill(idea);
  await act(submit);
  await act(async () => page.update(createElement(Projects)));
  fill(idea);
  await act(submit);
  assert.equal(page.root.findByType('textarea').props.value, idea);
  assert.equal(calls.filter(call => call.url.endsWith('/edit')).length, 1);
  assert.match(JSON.stringify(page.toJSON()), /предыдущая версия/);
  assert.doesNotMatch(JSON.stringify(page.toJSON()), /PRIVATE_MARKER/);
  assert.match(page.root.findByProps({ role: 'alert' }).children[0], /пересмотр/);
  assert.ok(page.root.findByProps({ href: '/preview/chosen' }));
});
