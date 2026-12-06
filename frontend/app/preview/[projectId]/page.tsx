'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import { ArrowLeft, Expand, Gamepad2, Keyboard, LoaderCircle, Minimize, RotateCw } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { DownloadButton, Modal } from '@/components/GameActions';
import { Button } from '@/components/ui/button';
import { ApiError, GameClient, messageOf } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';

type ExportState = Awaited<ReturnType<GameClient['exportStatus']>>;
const exporting = (state: ExportState) => state.status === 'pending' || state.status === 'running';

function ExportProgress({ job, client, done, reset }: {
  job: string; client: GameClient; done: () => void; reset: () => void;
}) {
  const read = useCallback((signal: AbortSignal) => client.exportStatus(job, signal), [client, job]);
  const { data, error, retry } = usePolling(read, exporting);
  useEffect(() => { if (data?.status === 'completed') done(); }, [data?.status, done]);
  if (error) return <><p role="alert">{messageOf(error)}</p><Button variant="outline" onClick={retry}>Проверить сборку</Button>
    <Button variant="ghost" onClick={reset}>Вернуться в плеер</Button></>;
  if (data?.status === 'failed') return <><h2>Ошибка веб-экспорта</h2><p role="alert">{data.error_message || 'Godot не смог собрать игру.'}</p>
    <Button variant="outline" onClick={reset}>Вернуться в плеер</Button></>;
  return <><LoaderCircle className="motion-safe:animate-spin" /><h2 role="status">Собираем веб-версию…</h2></>;
}

function GameFrame({ url }: { url: string }) {
  const [loaded, setLoaded] = useState(false);
  const [problem, setProblem] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    if (loaded) return;
    const timeout = setTimeout(() => setProblem(true), 45000);
    return () => clearTimeout(timeout);
  }, [loaded]);
  return <>
    <iframe title="Игра Godot" ref={frame} src={url} allow="cross-origin-isolated; autoplay; fullscreen; gamepad"
      allowFullScreen referrerPolicy="no-referrer" sandbox="allow-scripts allow-same-origin allow-pointer-lock"
      className="absolute inset-0 h-full w-full border-0" onLoad={() => {
        setLoaded(true); setProblem(false); frame.current?.focus();
      }} onError={() => setProblem(true)} />
    {(!loaded || problem) && <div role="status" className="player-overlay">
      {problem ? <p>Плеер не отвечает. Нажмите «Перезапустить», чтобы подключиться снова.</p> :
        <><LoaderCircle className="motion-safe:animate-spin" /><p>Загружаем игру…</p></>}
    </div>}
  </>;
}

function Player({ id, client }: { id: string; client: GameClient }) {
  const root = useRef<HTMLElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [job, setJob] = useState('');
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState('');
  const [controls, setControls] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const read = useCallback((signal: AbortSignal) => client.preview(id, signal), [client, id]);
  const { data, error, retry } = usePolling(read);
  const isMissing = error instanceof ApiError && error.status === 501;

  useEffect(() => {
    function changed() { setFullscreen(document.fullscreenElement === root.current); }
    function key(event: KeyboardEvent) { if (event.key === 'Escape') setExpanded(false); }
    document.addEventListener('fullscreenchange', changed);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('fullscreenchange', changed); document.removeEventListener('keydown', key); };
  }, []);
  async function toggleFull() {
    try {
      if (fullscreen) await document.exitFullscreen();
      else if (expanded) setExpanded(false);
      else if (document.fullscreenEnabled) await root.current?.requestFullscreen();
      else setExpanded(true);
    } catch { setExpanded(true); }
  }
  async function build() {
    setIssue(''); setBusy(true);
    try { setJob((await client.exportWeb(id)).job_id); }
    catch (reason) { setIssue(messageOf(reason)); }
    finally { setBusy(false); }
  }
  function reopen() { setIssue(''); setJob(''); setAttempt(n => n + 1); retry(); }
  return <section ref={root} className={'player ' + (expanded ? 'player-expanded' : '')}>
    <div className="player-bar">
      <a href="/projects" className="flex items-center gap-2 text-sm font-medium hover:underline"><ArrowLeft size={17} />Мои игры</a>
      <h1 className="flex items-center gap-2 text-sm font-semibold"><Gamepad2 size={18} />Игровой плеер</h1>
    </div>
    <div className="player-screen">
      {job ? <div className="player-overlay"><ExportProgress client={client} job={job} done={reopen} reset={reopen} /></div>
        : error ? <div className="player-overlay">
          <Gamepad2 size={36} /><h2>{isMissing ? 'Игра ещё не собрана для браузера' : 'Не удалось открыть игру'}</h2>
          <p role="alert">{isMissing ? 'Соберите веб-версию из файлов проекта. Игра откроется после завершения экспорта.' : messageOf(error)}</p>
          {issue && <p role="alert">{issue}</p>}
          <div className="flex flex-wrap justify-center gap-2">
            {isMissing && <Button disabled={busy} onClick={build}>{busy ? 'Запускаем…' : 'Собрать веб-версию'}</Button>}
            <Button variant="secondary" disabled={busy} onClick={reopen}>Проверить снова</Button>
          </div>
        </div> : data ? <GameFrame key={attempt} url={data.preview_url} /> :
          <div role="status" className="player-overlay"><LoaderCircle className="motion-safe:animate-spin" />Открываем сборку…</div>}
    </div>
    <div className="player-bar justify-start">
      <Button variant="ghost" onClick={() => setControls(true)}><Keyboard />Управление</Button>
      <Button variant="ghost" onClick={reopen} disabled={!!job || busy}><RotateCw />Перезапустить</Button>
      <DownloadButton client={client} id={id} />
      {data?.source_download_action && <DownloadButton client={client} id={id} format="source" />}
      <Button variant="outline" className="sm:ml-auto" onClick={toggleFull}>
        {fullscreen || expanded ? <><Minimize />Свернуть</> : <><Expand />На весь экран</>}
      </Button>
    </div>
    {controls && <Modal title="Управление игрой" close={() => setControls(false)}>
      <p>Нажмите на игровое поле, чтобы передать ввод игре. Клавиши, геймпад и сенсорный ввод зависят от настроек проекта.</p>
      <p className="mt-3 text-muted-foreground">Чтобы выйти из полноэкранного режима, нажмите Esc или «Свернуть».</p>
    </Modal>}
  </section>;
}

export default function PreviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  return <main className="shell py-4 sm:py-7"><AccountGate>{client => <Player key={projectId} id={projectId} client={client} />}</AccountGate></main>;
}
