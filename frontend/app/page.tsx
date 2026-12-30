'use client';

import { FormEvent, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Play, SlidersHorizontal } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { ContentRules } from '@/components/ContentRules';
import { Notice } from '@/components/Notice';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { GameClient, messageOf } from '@/lib/api';

function PromptForm({ client }: { client: GameClient }) {
  const router = useRouter();
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [plan, setPlan] = useState<object | null>(null);
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current || !text.trim()) return;
    // Lock before the next render and keep the lock until navigation on success.
    submitting.current = true;
    setBusy(true);
    setError('');
    setPlan(null);
    try {
      const result = await client.startPrompt(text);
      if ('project_id' in result) {
        router.push('/projects?project=' + encodeURIComponent(result.project_id));
        return;
      }
      setPlan(result.plan);
    } catch (reason) {
      setError(messageOf(reason));
    }
    submitting.current = false;
    setBusy(false);
  }

  return <form className="grid gap-5 rounded-xl border bg-card p-5 shadow-sm sm:p-8" onSubmit={submit}>
    <label className="field">Описание игры
      <Textarea name="text_description" required maxLength={4000} rows={6} readOnly={busy}
        className="resize-y p-4 text-base font-normal" value={text}
        onChange={event => { setText(event.target.value); setPlan(null); setError(''); }}
        placeholder="Например, лисёнок собирает светлячков в ночном лесу, чтобы зажечь маяк до рассвета." />
    </label>
    <p className="text-sm text-muted-foreground">Для 3D-прототипа опишите две комнаты с жетоном или кафе с подземельем. Укажите цену напитка и оружия, противника и добычу для нового рецепта. Для комнаты с моделями опишите стол, переносимый молоток и награду. Можно указать ширину стола в метрах. Другие 3D-планы можно посмотреть без сборки.</p>
    {error && <Notice message={error} focus />}
    {plan && <details className="min-w-0 text-sm">
      <summary className="cursor-pointer">План 3D готов. Сборка игры не запускалась, токен сохранён.</summary>
      <pre className="mt-2 overflow-auto">{JSON.stringify(plan, null, 2)}</pre>
    </details>}
    <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
      <p className="max-w-sm text-sm text-muted-foreground">Нужна активная подписка. Один токен генерации спишется после успешного плейтеста. Веб-экспорт бесплатный.</p>
      <Button type="submit" size="lg" disabled={busy || !text.trim()}>
        <Play />{busy ? 'Готовим план…' : 'Создать игру'}
      </Button>
    </div>
  </form>;
}

export default function Home() {
  return <main className="shell max-w-4xl pb-16">
    <div className="page-heading">
      <h1>Новая игра</h1>
      <Link href="/wizard" className="flex items-center gap-2 text-sm font-medium text-primary hover:underline">
        <SlidersHorizontal size={16} />Расширенный режим
      </Link>
    </div>
    <div className="mb-5"><ContentRules /></div>
    <AccountGate signInHint="Войдите, чтобы создать игру по описанию.">
      {client => <PromptForm client={client} />}
    </AccountGate>
  </main>;
}
