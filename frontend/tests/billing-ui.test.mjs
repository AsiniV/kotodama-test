import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createJiti } from 'jiti';
import { createElement } from 'react';
import { act, create } from 'react-test-renderer';

const catalog = JSON.parse(await readFile(new URL('../../backend/core/billing_plans.json', import.meta.url)));
const load = createJiti(import.meta.url, {
  jsx: { runtime: 'automatic' },
  alias: { '@': fileURLToPath(new URL('../app', import.meta.url)) },
  virtualModules: { 'next/navigation': { useRouter: () => ({ push: assert.fail }) } },
});
const { default: Wizard } = load('../app/wizard/page.tsx');
const { default: Profile } = load('../app/profile/page.tsx');
const { useSession } = load('../app/store/session.ts');
const { gameClient, messageOf } = load('../app/lib/api.ts');

function render(t, component) {
  let page;
  act(() => { page = create(createElement(component)); });
  t.after(() => act(() => page.unmount()));
  return page.root;
}

const text = node => typeof node === 'string' ? node : node.children.map(text).join('');
const denied = (code, addon) => Response.json({
  detail: { code, addon, message: 'Old quote: $99' },
}, { status: 402 });

function checkTokens(copy) {
  assert.match(copy, /активная подписка и 1 токен генерации/);
  assert.match(copy, /1 токен редактирования/);
  assert.match(copy, /после окончания подписки/);
  assert.match(copy, /резервируем токен/);
  assert.match(copy, /с первой или второй попытки.*один раз/);
  assert.match(copy, /запуск завершился неудачей.*без списания/);
  assert.doesNotMatch(copy, /credits?|кредит|\$|USD|charged even if it fails/i);
}

function checkAccess(copy) {
  assert.match(copy, /Только владелец.*предпросмотр.*скачать/);
  assert.match(copy, /Без активной подписки.*водяным знаком/);
  assert.match(copy, /веб-сборку или APK.*после окончания подписки/);
  assert.match(copy, /исходники.*тариф.*экспорт.*Diamond/i);
}

test('profile explains separate tokens and owner rights without assuming a plan or balance', t => {
  const copy = text(render(t, Profile));
  checkTokens(copy);
  checkAccess(copy);
  assert.match(copy, /Premium/);
  assert.match(copy, /покупки дополнительных токенов нужна активная подписка/);
  assert.doesNotMatch(copy, /plan: free|role: user/i);
});

test('wizard from feature selection to a rejected start shows the actual charge and keeps the form', async t => {
  useSession.setState({ token: 'owner', ready: true });
  const calls = [];
  const replies = [
    denied('SUBSCRIPTION_REQUIRED'),
    denied('NO_GENERATION_TOKEN', { kind: 'generation_addon', price_cents: 725, currency: 'USD' }),
    denied('NO_GENERATION_TOKEN'),
  ];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ url, ...init });
    return replies.shift();
  });
  const page = render(t, Wizard);
  const click = label => act(() => page.findAllByType('button').find(b => text(b).startsWith(label)).props.onClick());
  for (const choice of ['Puzzle', 'Top Down', 'Pixel Art', 'Fantasy', 'Small Scale', 'Keyboard Only',
    null, null, 'Epic', 'Full RPG', null, null]) {
    assert.doesNotMatch(text(page), /credits?|кредит|\+\d+\s*(tokens?|токен)/i);
    if (choice) click(choice);
    click('Next');
  }
  checkTokens(text(page));
  assert.match(text(page), /Сложность квестов и диалогов не влияет на стоимость/);
  click('Next');
  checkAccess(text(page));
  assert.match(text(page), /1 токен генерации/);
  assert.match(text(page), /Веб-экспорт не расходует токены/);
  assert.doesNotMatch(text(page), /credits?|кредит|\$|USD/i);
  act(() => page.findByType('input').props.onChange({ target: { value: 'Маяк' } }));
  for (const message of [
    'Для генерации нужна активная подписка.',
    'Нет доступных токенов генерации. Дополнительный токен стоит 7,25 $.',
    'Нет доступных токенов генерации.',
  ]) {
    await act(() => page.findByType('form').props.onSubmit({ preventDefault() {} }));
    assert.equal(text(page.findByProps({ role: 'alert' })), message);
    assert.equal(page.findByType('input').props.value, 'Маяк');
  }
  assert.equal(calls.length, 3);
  for (const call of calls) {
    assert.equal(call.url, '/api/v1/generation/start');
    assert.equal(call.method, 'POST');
    assert.equal(call.headers.Authorization, 'Bearer owner');
    const input = JSON.parse(call.body);
    assert.equal(input.quest_complexity, 'epic');
    assert.equal(input.dialogue_depth, 'full_rpg');
  }
});

for (const [operation, label] of [['generation', 'генерации'], ['edit', 'редактирования']]) {
  test(operation + ' keeps estimated_credits and quotes only the matching catalog add-on', async t => {
    const client = gameClient('owner', assert.fail);
    const input = { project_name: 'Маяк' };
    const start = () => operation === 'edit' ? client.edit('game', input) : client.start(input);
    const path = operation === 'edit' ? 'game/edit' : 'start';
    const kind = operation + '_addon';
    const code = 'NO_' + operation.toUpperCase() + '_TOKEN';
    const cents = catalog.premium.addon_prices[kind];
    const addon = { kind, price_cents: cents, currency: 'USD' };
    const empty = 'Нет доступных токенов ' + label + '.';
    const price = (cents / 100).toLocaleString('ru-RU', { style: 'currency', currency: 'USD' });
    const cases = [
      [addon, empty + ' Дополнительный токен стоит ' + price + '.'],
      [{ ...addon, price_cents: 452 }, empty + ' Дополнительный токен стоит 4,52 $.'],
      [undefined, empty],
      [{ ...addon, kind: operation === 'edit' ? 'generation_addon' : 'edit_addon' }, empty],
      [{ ...addon, currency: undefined }, empty],
      [{ ...addon, currency: 'EUR' }, empty],
      [{ ...addon, price_cents: null }, empty],
      [{ ...addon, price_cents: 0 }, empty],
      [{ ...addon, price_cents: -1 }, empty],
      [{ ...addon, price_cents: 1.5 }, empty],
    ];
    let response = Response.json({ project_id: 'game', run_id: 'run', estimated_credits: 1 });
    t.mock.method(globalThis, 'fetch', async (url, init) => {
      assert.equal(url, '/api/v1/generation/' + path);
      assert.equal(init.method, 'POST');
      assert.equal(init.headers.Authorization, 'Bearer owner');
      assert.deepEqual(JSON.parse(init.body), input);
      return response;
    });
    assert.equal((await start()).estimated_credits, 1);
    for (const [quote, expected] of cases) {
      response = denied(code, quote);
      await assert.rejects(start(), error => {
        assert.equal(error.status, 402);
        assert.equal(messageOf(error), expected);
        return true;
      });
    }
  });
}
