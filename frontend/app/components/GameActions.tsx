'use client';

import { ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react';
import { Download, X } from 'lucide-react';
import { ApiError, GameClient, messageOf, WebExport } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';
import { Notice } from './Notice';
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

export function DownloadButton({ client, id, format = 'web', disabled }: {
  client: GameClient; id: string; format?: 'web' | 'source'; disabled?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function download() {
    setBusy(true);
    try {
      const result = await client.download(id, format);
      const url = URL.createObjectURL(result.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = result.filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { setError(messageOf(reason)); }
    finally { setBusy(false); }
  }
  return <>
    <Button variant="outline" disabled={disabled || busy} onClick={download}><Download />{busy ? 'Готовим…' : format === 'source' ? 'Исходники' : 'Скачать игру'}</Button>
    {error && <Modal title="Не удалось скачать игру" close={() => setError('')}><Notice message={error} /></Modal>}
  </>;
}

const inQueue = (job: Awaited<ReturnType<GameClient['exportStatus']>>) =>
  job.status === 'pending' || job.status === 'running';

// Older projects have no run record. Follow the manual job until its bundle exists.
function LegacyExport({ client, job, refresh }: { client: GameClient; job: string; refresh: () => void }) {
  const read = useCallback((signal: AbortSignal) => client.exportStatus(job, signal), [client, job]);
  const { data, error, retry } = usePolling(read, inQueue);
  useEffect(() => { if (data?.status === 'completed') refresh(); }, [data, refresh]);
  if (error) return <><Notice message={messageOf(error)} /><Button onClick={retry}>Проверить сборку</Button></>;
  if (data?.status === 'failed') return <><p role="alert">Ошибка веб-экспорта.</p>
    <Button onClick={refresh}>Вернуться к проекту</Button></>;
  return <p role="status">Идёт веб-экспорт…</p>;
}

export function WebBuildAction({ client, id, web, refresh }: {
  client: GameClient; id: string; web: WebExport; refresh: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [legacyJob, setLegacyJob] = useState('');
  async function build() {
    setBusy(true);
    setError('');
    try {
      const job = await client.exportWeb(id, web.run_id);
      if (web.run_id) refresh();
      else setLegacyJob(job.job_id);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) refresh();
      else setError(messageOf(reason));
    } finally { setBusy(false); }
  }
  if (legacyJob) return <LegacyExport client={client} job={legacyJob} refresh={refresh} />;
  if (web.status !== 'failed' && web.status !== 'missing') return null;
  return <div className="grid gap-2 text-sm">
    {web.status === 'failed' && <p role="alert">Не удалось собрать игру для браузера. Повторный экспорт не расходует токены.</p>}
    {error && <Notice message={error} focus />}
    <Button variant="outline" disabled={busy} onClick={build}>
      {busy ? 'Запускаем…' : web.status === 'failed' ? 'Повторить экспорт' : 'Собрать веб-версию'}
    </Button>
  </div>;
}
