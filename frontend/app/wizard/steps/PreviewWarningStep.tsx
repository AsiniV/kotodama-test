'use client';

import { FormEvent, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Play } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { BuildAccess } from '@/components/BillingTerms';
import { ContentRules } from '@/components/ContentRules';
import { Notice } from '@/components/Notice';
import { Button } from '@/components/ui/button';
import { GameClient, messageOf } from '@/lib/api';
import { useWizardStore } from '@/store/wizardStore';

const bindings: Record<string, Record<string, string>> = {
  keyboard: { move: 'WASD / arrows', interact: 'E' },
  controller: { move: 'Left stick', interact: 'A' },
  touch: { move: 'Swipe', interact: 'Tap' },
  hybrid: { move: 'WASD / left stick / swipe', interact: 'E / A / tap' },
};

function StartGame({ client }: { client: GameClient }) {
  const wizard = useWizardStore();
  const router = useRouter();
  const { projectName: name, setProjectName: setName, lore } = wizard;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    const { genre, perspective, artStyle, setting, scale, controls } = wizard;
    if (!name.trim() || !genre || !perspective || !artStyle || !setting || !scale || !controls) {
      setError('Укажите название и заполните первые шесть шагов мастера.');
      return;
    }
    submitting.current = true;
    setBusy(true); setError('');
    try {
      const description = [wizard.description, lore?.kind === 'template' && `Lore template: ${lore.id}`]
        .filter(Boolean).join('\n');
      await client.start({ project_name: name.trim(), genre, perspective, art_style: artStyle, setting, scale,
        lore_collection_id: lore?.kind === 'collection' ? lore.id : undefined,
        controls: bindings[controls], has_saving: wizard.savingEnabled, monetization: wizard.monetization || 'none',
        quest_complexity: wizard.questComplexity, dialogue_depth: wizard.dialogueDepth, text_description: description });
      router.push('/projects');
      wizard.reset();
    } catch (reason) {
      submitting.current = false;
      setError(messageOf(reason));
      setBusy(false);
    }
  }
  return <form className="grid gap-5 p-4" onSubmit={submit}>
    <h2 className="text-xl font-semibold">Запуск генерации</h2>
    <p>Нужна активная подписка. После успешного плейтеста спишется <strong>1 токен генерации</strong>.
      Веб-экспорт не расходует токены.</p>
    <p className="text-muted-foreground">Следите за ходом генерации в «Моих играх». Когда игра будет готова, нажмите «Играть».</p>
    <ContentRules />
    <BuildAccess />
    <label className="field">Название игры
      <input required maxLength={255} readOnly={busy} value={name}
        onChange={e => { setName(e.target.value); setError(''); }} />
    </label>
    {error && <>
      <Notice message={error} focus />
      <Button type="button" variant="outline" onClick={() => wizard.setStep(12)}>Уточнить описание</Button>
    </>}
    <Button className="justify-self-start" disabled={busy}><Play />{busy ? 'Запускаем…' : 'Создать игру'}</Button>
  </form>;
}

export function PreviewWarningStep() {
  return <AccountGate>{client => <StartGame client={client} />}</AccountGate>;
}
