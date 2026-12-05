'use client';

import { ReactNode, useEffect, useId, useRef, useState } from 'react';
import { Download, ExternalLink, LockKeyhole, X } from 'lucide-react';
import { GameClient, messageOf } from '@/lib/api';
import { Button } from './ui/button';

export function Modal({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const element = ref.current!;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={ref} aria-labelledby={titleId} onCancel={event => { event.preventDefault(); close(); }} className="modal">
    <div className="mb-4 flex items-start justify-between gap-4">
      <h2 id={titleId} className="text-xl font-semibold">{title}</h2>
      <Button size="icon" variant="ghost" autoFocus aria-label="Закрыть" onClick={close}><X /></Button>
    </div>
    {children}
  </dialog>;
}

export function DownloadButton({ client, id }: { client: GameClient; id: string }) {
  const [busy, setBusy] = useState(false);
  const [paywall, setPaywall] = useState<{ url: string | null } | null>(null);
  const [error, setError] = useState('');
  async function download() {
    setBusy(true);
    try {
      const result = await client.download(id);
      if (result.type === 'paywall') { setPaywall(result); return; }
      const url = URL.createObjectURL(result.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${id}_source.zip`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { setError(messageOf(reason)); }
    finally { setBusy(false); }
  }
  return <>
    <Button variant="outline" disabled={busy} onClick={download}><Download />{busy ? 'Готовим…' : 'Скачать'}</Button>
    {paywall && <Modal title="Скачивание проекта" close={() => setPaywall(null)}>
      <LockKeyhole className="mb-4 text-primary" />
      <p className="mb-5 text-muted-foreground">На бесплатном тарифе можно играть в браузере. Для скачивания исходников Godot нужен платный тариф.</p>
      {paywall.url ? <Button asChild><a href={paywall.url}>Перейти к оплате <ExternalLink /></a></Button> : <p>Оплата пока не настроена владельцем студии.</p>}
    </Modal>}
    {error && <Modal title="Не удалось скачать игру" close={() => setError('')}><p role="alert">{error}</p></Modal>}
  </>;
}
