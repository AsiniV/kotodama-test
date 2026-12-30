import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createJiti } from 'jiti';
import { createElement } from 'react';
import { act, create } from 'react-test-renderer';

const router = { push() {} };
const load = createJiti(import.meta.url, {
  jsx: { runtime: 'automatic' },
  alias: { '@': fileURLToPath(new URL('../app', import.meta.url)) },
  virtualModules: { 'next/navigation': { useRouter: () => router } },
});
const { default: Wizard } = load('../app/wizard/page.tsx');
const { default: Library } = load('../app/lore/page.tsx');
const { useSession } = load('../app/store/session.ts');
const { useWizardStore } = load('../app/store/wizardStore.ts');

const collections = '/api/v1/lore/collections';
const start = '/api/v1/generation/start';
const custom = 'Create Custom Lore Universe';
const draft = '  Find the beacon.\nReturn at dawn.  ';
const text = node => typeof node === 'string' ? node : node.children.map(text).join('');
const saved = { id: 713, name: 'Islands' };

async function render(t, component, ...replies) {
  const calls = [];
  t.mock.method(router, 'push');
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ url, ...init });
    return replies.shift();
  });
  useSession.setState({ token: 'owner', ready: true, expired: false });
  useWizardStore.getState().reset();
  let view;
  await act(async () => {
    view = create(createElement(component), {
      createNodeMock: element => element.type === 'dialog' ? { showModal() {}, close() {} } : null,
    });
  });
  t.after(() => act(() => view.unmount()));
  const page = view.root;
  const click = label => act(async () => {
    const button = page.findAllByType('button').find(b => (b.props['aria-label'] || text(b)).startsWith(label));
    assert.ok(button && !button.props.disabled, 'Expected enabled button: ' + label);
    button.props.onClick();
  });
  const fill = (type, value) => act(() => page.findByType(type).props.onChange({ target: { value } }));
  const submit = () => page.findByType('form').props.onSubmit({ preventDefault() {} });
  if (component === Wizard) {
    for (const choice of ['Puzzle', 'Top Down', 'Pixel Art', 'Fantasy', 'Small Scale', 'Keyboard Only',
      'Enable Save/Load', 'Premium', 'Epic', 'Full RPG']) {
      await click(choice);
      await click('Next');
    }
    assert.equal(calls.length, 0);
  }
  return { page, calls, click, fill, submit };
}

async function launch({ page, click, fill, submit, calls }, { savedTitle = false } = {}) {
  await click('Next');
  if (savedTitle) assert.equal(page.findByType('input').props.value, 'Beacon');
  else fill('input', 'Beacon');
  await act(submit);
  assert.deepEqual(router.push.mock.calls.map(call => call.arguments), [['/projects']]);
  assert.equal(calls.at(-1).url, start);
  assert.equal(calls.at(-1).method, 'POST');
  for (const call of calls) assert.equal(call.headers.Authorization, 'Bearer owner');
  return JSON.parse(calls.at(-1).body);
}

test('create returns to step 11, preserves the complete draft and sends the returned integer', async t => {
  const ui = await render(t, Wizard, Response.json([]), Response.json({ success: true, collection_id: 902 }),
    Response.json({ project_id: 'game' }));
  const { page, click, fill, submit, calls } = ui;
  await click('Fantasy Kingdom');
  await click('Next');
  fill('textarea', draft);
  await click('Next');
  await click('Next');
  fill('input', 'Beacon');
  for (let i = 0; i < 3; i++) await click('Previous');
  await click(custom);
  assert.match(text(page.findByType('dialog')), /No collections yet/);
  fill('input', '  Harbor  ');
  fill('textarea', 'Salt and mist');
  await act(async () => { await Promise.all([submit(), submit()]); });
  assert.equal(page.findAllByType('dialog').length, 0);
  assert.match(text(page), /Step 11 of 14.*Harbor \(#902\)/);
  assert.deepEqual(calls.map(c => [c.method ?? 'GET', c.url]), [['GET', collections], ['POST', collections]]);
  assert.deepEqual(JSON.parse(calls[1].body), { name: 'Harbor', description: 'Salt and mist' });
  await click('Next');
  assert.equal(page.findByType('textarea').props.value, draft);
  await click('Next');
  assert.match(text(page), /Harbor \(#902\)/);
  assert.deepEqual(await launch(ui, { savedTitle: true }), {
    genre: 'puzzle', perspective: 'top_down', art_style: 'pixel_art', setting: 'fantasy', scale: 'small',
    controls: { move: 'WASD / arrows', interact: 'E' }, has_saving: true, monetization: 'premium',
    quest_complexity: 'epic', dialogue_depth: 'full_rpg', text_description: draft,
    project_name: 'Beacon', lore_collection_id: 902,
  });
  assert.match(text(page), /Step 1 of 14/);
});

test('choose by ID, then cancel a second visit without replacing the selection', async t => {
  const ui = await render(t, Wizard, Response.json([{ ...saved, id: 3 }, saved]), Response.json([saved]),
    Response.json({ project_id: 'game' }));
  const { page, click, fill, calls } = ui;
  await click(custom);
  await click('Select Islands #713');
  await click('Next');
  fill('textarea', draft);
  await click('Previous');
  await click(custom);
  fill('input', 'Discard this');
  await click('Cancel');
  assert.match(text(page), /Step 11 of 14.*Islands \(#713\)/);
  await click('Next');
  assert.equal(page.findByType('textarea').props.value, draft);
  await click('Next');
  assert.equal((await launch(ui)).lore_collection_id, 713);
  assert.deepEqual(calls.map(c => c.url), [collections, collections, start]);
});

test('replacing a collection with a template sends only description context', async t => {
  const ui = await render(t, Wizard, Response.json([saved]), Response.json({ project_id: 'game' }));
  const { click, fill } = ui;
  await click(custom);
  await click('Select Islands #713');
  await click('Space Station');
  await click('Next');
  fill('textarea', draft);
  await click('Next');
  const input = await launch(ui);
  assert.equal(input.text_description, draft + '\nLore template: scifi_station');
  assert.ok(!('lore_collection_id' in input));
});

test('creation errors and malformed IDs keep the form open for a retry', async t => {
  const { page, click, fill, submit } = await render(t, Wizard, Response.json([]),
    Response.json({ detail: 'Name taken' }, { status: 409 }), Response.json({ success: true, collection_id: '12' }),
    Response.json({ success: true, collection_id: 58 }));
  await click(custom);
  fill('input', 'Harbor');
  for (const message of [/Name taken/, /номер коллекции/]) {
    await act(submit);
    assert.match(text(page.findByProps({ role: 'alert' })), message);
    assert.equal(page.findByType('input').props.value, 'Harbor');
    assert.equal(page.findByProps({ type: 'submit' }).props.disabled, false);
  }
  await act(submit);
  assert.match(text(page), /Harbor \(#58\)/);
});

test('cancelling while POST is in flight ignores a late creation response', async t => {
  let reply;
  const pending = new Promise(resolve => { reply = resolve; });
  const { page, click, fill, submit } = await render(t, Wizard, Response.json([]), pending);
  await click('Fantasy Kingdom');
  await click(custom);
  fill('input', 'Late');
  let done;
  act(() => { done = submit(); });
  await click('Cancel');
  await act(async () => { reply(Response.json({ success: true, collection_id: 52 })); await done; });
  assert.match(text(page), /Step 11 of 14/);
  assert.match(text(page.findByProps({ 'aria-pressed': true })), /Fantasy Kingdom/);
  assert.doesNotMatch(text(page), /Late/);
});

test('switching accounts drops the private selection and reloads the authorized list', async t => {
  const { page, click, calls } = await render(t, Wizard, Response.json([saved]), Response.json([]));
  await click(custom);
  await click('Select Islands #713');
  act(() => useSession.getState().setToken(null));
  await click(custom);
  assert.match(text(page), /Вход в студию/);
  assert.doesNotMatch(text(page), /Islands/);
  await act(async () => useSession.getState().setToken('other'));
  assert.equal(calls.length, 2);
  assert.equal(calls[1].headers.Authorization, 'Bearer other');
  assert.match(text(page), /No collections yet/);
  assert.doesNotMatch(text(page), /Islands/);
});

test('standalone Lore Library uses the same creation endpoint and refreshes the list', async t => {
  const { page, calls, fill, submit } = await render(t, Library, Response.json([]),
    Response.json({ success: true, collection_id: 713 }), Response.json([saved]));
  fill('input', 'Islands');
  await act(submit);
  assert.deepEqual(calls.map(c => [c.method ?? 'GET', c.url]),
    [['GET', collections], ['POST', collections], ['GET', collections]]);
  assert.match(text(page), /Islands #713/);
  assert.equal(page.findByType('input').props.value, '');
});

test('a held wizard returns to the intact description without another start', async t => {
  const { page, click, fill, calls, submit } = await render(t, Wizard,
    Response.json({ detail: { policy: 'STANDARD_ONLY', decision: 'deny', reason_code: 'ADULT_MODE',
      message: 'PRIVATE_MARKER' } }, { status: 403 }));
  await click('Next');
  fill('textarea', draft);
  await click('Next');
  await click('Next');
  fill('input', 'Beacon');
  await act(async () => { await Promise.all([submit(), submit()]); });
  assert.doesNotMatch(text(page), /PRIVATE_MARKER/);
  assert.match(text(page.findByProps({ role: 'alert' })), /не списан/);
  await click('Уточнить описание');
  assert.equal(page.findByType('textarea').props.value, draft);
  assert.equal(useWizardStore.getState().projectName, 'Beacon');
  assert.equal(calls.length, 1);
});
