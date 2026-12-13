import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createJiti } from 'jiti';
import { createElement } from 'react';
import { act, create } from 'react-test-renderer';

const load = createJiti(import.meta.url, {
  jsx: { runtime: 'automatic' },
  alias: { '@': fileURLToPath(new URL('../app', import.meta.url)) },
  virtualModules: { 'next/image': 'img' },
});
const { GameCard } = load('../app/projects/GameCard.tsx');
const { gameClient } = load('../app/lib/api.ts');

test('status polls show missing, warm and export estimates until ready', async t => {
  const timers = [];
  const original = globalThis.setTimeout;
  t.mock.method(globalThis, 'setTimeout', (fn, delay, ...args) =>
    delay === 2500 ? timers.push(fn) : original(fn, delay, ...args));
  const unknown = 'Оценка времени пока недоступна';
  const steps = [
    ['pending', 'waiting', undefined, unknown],
    ['running', 'waiting', null, unknown],
    ['running', 'waiting', 62, 'До готовности примерно 1 мин 2 с'],
    ['completed', 'waiting', 60, 'До готовности примерно 1 мин'],
    ['completed', 'exporting', 7, 'До готовности примерно 7 с'],
    ['completed', 'ready', 0, null],
  ];
  let index = 0;
  t.mock.method(globalThis, 'fetch', async url => {
    assert.equal(url, '/api/v1/generation/status/game?include_thumbnail=true');
    const [status, web, estimated_time_seconds] = steps[index];
    return Response.json({ status, web_export: { status: web }, estimated_time_seconds });
  });
  const client = gameClient('owner', () => assert.fail());
  let card;
  t.after(() => act(() => card.unmount()));
  for (const [, , , expected] of steps) {
    await act(async () => {
      if (!card) card = create(createElement(GameCard, { client, game: { id: 'game', name: 'Forest' } }));
      else await timers.shift()();
    });
    const text = card.root.findAllByType('p').map(p => p.children.join(''));
    assert.deepEqual(text.filter(line => /До готовности|Оценка времени/.test(line)), expected ? [expected] : []);
    index++;
  }
  assert.equal(timers.length, 0);
});
