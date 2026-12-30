'use client';

import { useCallback, useState } from 'react';
import { ArrowLeft, ChevronRight, History } from 'lucide-react';
import { GameClient, heldResult, isContentHold, RunSummary } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';
import { Feedback } from '@/admin/Feedback';
import { Modal } from './GameActions';
import { Notice } from './Notice';
import { Button } from './ui/button';

type Source = { client: Pick<GameClient, 'runs' | 'run'>; id: string };
const labels = { pending: 'В очереди', running: 'В работе', completed: 'Завершено', failed: 'Ошибка' };
const active = (run: RunSummary) => run.status === 'pending' || run.status === 'running';
const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'medium' });

function localTime(value: string) {
  return Number.isFinite(Date.parse(value)) ? date.format(new Date(value)) : value;
}

function Summary({ run, detail = false }: { run: RunSummary; detail?: boolean }) {
  const time = run.started_at ?? run.finished_at ?? run.updated_at;
  return <span className="grid min-w-0 gap-1">
    <strong>{run.legacy ? 'Архивная запись' : run.operation === 'edit' ? 'Редактирование' : 'Генерация'}</strong>
    <span className="text-xs text-muted-foreground">
      {time && <time dateTime={time}>{localTime(time)}</time>}
      {!detail && run.run_id !== 'legacy' && (time ? ' · ' : '') + run.run_id.slice(0, 8)}
    </span>
    <span className={run.status === 'failed' ? 'error' : 'text-primary'}>
      {labels[run.status] ?? run.status} · {run.progress}% · Попытка {run.attempt_number}
    </span>
  </span>;
}

function Details({ client, id, runId }: Source & { runId: string }) {
  const read = useCallback((signal: AbortSignal) => client.run(id, runId, signal), [client, id, runId]);
  const { data: run, error, retry } = usePolling(read, active);
  if (!run || error) return <Feedback error={error} retry={retry} />;
  if (isContentHold(run.error_message) || run.events.some(event =>
    isContentHold(event.message) || isContentHold(event.error_message))) {
    return <div className="grid gap-3 text-sm"><Summary run={run} detail /><Notice message={heldResult} /></div>;
  }
  return <div className="grid min-w-0 gap-3 break-words text-sm">
    <Summary run={run} detail />
    {run.run_id !== 'legacy' && <code className="break-all text-xs">{run.run_id}</code>}
    {run.current_agent && <span>Этап · {run.current_agent}</span>}
    {run.result?.rooms_visited && <span>Проверенный маршрут · {run.result.rooms_visited.join(' → ')}</span>}
    {run.result?.stability_score != null && <span>Стабильность · {run.result.stability_score}/100</span>}
    {run.error_message && <span className="error">{run.error_message}</span>}
    <h3 className="border-t pt-3 font-semibold">События · {run.events.length}</h3>
    {!run.events.length && <span className="text-muted-foreground">Нет сохранённых событий.</span>}
    <ol className="max-h-[36vh] space-y-3 overflow-y-auto">
      {run.events.map((event, index) => <li key={index} className="border-l-2 pl-3">
        <strong>{event.stage} · {event.progress_pct}%</strong>
        {event.attempt_number != null &&
          <span className="ml-2 text-xs text-muted-foreground">Попытка {event.attempt_number}</span>}
        {event.timestamp && <time className="block text-xs text-muted-foreground" dateTime={event.timestamp}>
          {localTime(event.timestamp)}
        </time>}
        {event.message && <p>{event.message}</p>}
        {event.error_message && <span className="error">{event.error_message}</span>}
      </li>)}
    </ol>
  </div>;
}

function RunList({ client, id, page, setPage, select }: Source & {
  page: number; setPage: (page: number) => void; select: (run: string) => void;
}) {
  const read = useCallback((signal: AbortSignal) => client.runs(id, page, signal), [client, id, page]);
  const { data, error, retry } = usePolling(read);
  if (!data || error) return <Feedback error={error} retry={retry} />;
  return <>
    {!data.rows.length && <p>Нет сохранённых запусков.</p>}
    <ol className="divide-y">
      {data.rows.map(run => <li key={run.run_id}>
        <button className="flex w-full items-center justify-between gap-2 rounded-md p-3 text-left text-sm hover:bg-accent"
          onClick={() => select(run.run_id)}>
          <Summary run={run} /><ChevronRight aria-hidden size={18} />
        </button>
      </li>)}
    </ol>
    {(page > 0 || data.hasNext) && <nav aria-label="Страницы истории" className="mt-4 flex justify-between">
      <Button variant="outline" disabled={!page} onClick={() => setPage(page - 1)}>Назад</Button>
      <Button variant="outline" disabled={!data.hasNext} onClick={() => setPage(page + 1)}>Далее</Button>
    </nav>}
  </>;
}

export function RunHistory({ client, id, name }: Source & { name: string }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [runId, select] = useState<string | null>(null);
  return <>
    <Button size="sm" variant="link" className="px-0" onClick={() => { setPage(0); select(null); setOpen(true); }}>
      <History />История запусков
    </Button>
    {open && <Modal title="История запусков" close={() => setOpen(false)}>
      <p className="mb-3 break-words border-b pb-3 text-sm text-muted-foreground">{name}</p>
      {runId ? <>
        <Button size="sm" variant="ghost" className="mb-2" onClick={() => select(null)}><ArrowLeft />Все запуски</Button>
        <Details client={client} id={id} runId={runId} />
      </> : <RunList key={page} client={client} id={id} page={page} setPage={setPage} select={select} />}
    </Modal>}
  </>;
}
