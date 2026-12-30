'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import { ArrowLeft, Expand, Gamepad2, Keyboard, LoaderCircle, Minimize, RotateCw } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { DownloadButton, Modal, WebBuildAction } from '@/components/GameActions';
import { Notice } from '@/components/Notice';
import { Button } from '@/components/ui/button';
import { ApiError, GameClient, messageOf, Preview, WebExport } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';

const waiting = (state: Preview | WebExport) =>
  'status' in state && (state.status === 'waiting' || state.status === 'exporting');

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
  const [controls, setControls] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const read = useCallback(async (signal: AbortSignal) => {
    try { return await client.preview(id, signal); }
    catch (error) {
      if (error instanceof ApiError && error.status === 501 && error.webExport) return error.webExport;
      throw error;
    }
  }, [client, id]);
  const { data, error, retry } = usePolling(read, waiting);
  const preview = data && !('status' in data) && data.preview_url ? data : null;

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
  function reopen() { setAttempt(n => n + 1); retry(); }
  return <section ref={root} className={'player ' + (expanded ? 'player-expanded' : '')}>
    <div className="player-bar">
      <a href="/projects" className="flex items-center gap-2 text-sm font-medium hover:underline"><ArrowLeft size={17} />Мои игры</a>
      <h1 className="flex items-center gap-2 text-sm font-semibold"><Gamepad2 size={18} />Игровой плеер</h1>
    </div>
    <div className="player-screen">
      {error ? <div className="player-overlay">
        <Gamepad2 size={36} /><h2>Не удалось открыть игру</h2>
        <Notice message={messageOf(error)} />
        <Button variant="secondary" onClick={reopen}>Проверить снова</Button>
      </div> : preview ? <GameFrame key={attempt} url={preview.preview_url} />
        : data && 'status' in data && !waiting(data) ? <div className="player-overlay">
          <Notice message={data.status === 'blocked'
            ? 'Эта версия недоступна. Если решение ошибочно, запросите пересмотр по действующим правилам.'
            : 'Веб-версия недоступна. Если доступ приостановлен по ошибке, запросите пересмотр.'} />
          <WebBuildAction client={client} id={id} web={data} refresh={reopen} />
          <Button variant="secondary" onClick={reopen}>Проверить снова</Button>
        </div> : <div role="status" className="player-overlay"><LoaderCircle className="motion-safe:animate-spin" />
          {data && 'status' in data ? data.status === 'waiting' ? 'Ожидаем завершения генерации…' : 'Идёт веб-экспорт…'
            : 'Открываем сборку…'}
        </div>}
    </div>
    <div className="player-bar justify-start">
      <Button variant="ghost" onClick={() => setControls(true)}><Keyboard />Управление</Button>
      <Button variant="ghost" onClick={reopen}><RotateCw />Перезапустить</Button>
      <DownloadButton client={client} id={id} disabled={!preview} />
      {preview?.source_download_action && <DownloadButton client={client} id={id} format="source" />}
      <Button variant="outline" className="sm:ml-auto" onClick={toggleFull}>
        {fullscreen || expanded ? <><Minimize />Свернуть</> : <><Expand />На весь экран</>}
      </Button>
    </div>
    {controls && <Modal title="Управление игрой" close={() => setControls(false)}>
      <p>Нажмите на игровое поле, чтобы передать ввод игре. Клавиши, геймпад и сенсорный ввод зависят от настроек проекта.</p>
      <p className="mt-3">В режиме от первого лица щёлкните по игре для обзора мышью. Esc освобождает курсор. После смены вкладки щёлкните по игре ещё раз.</p>
      <p className="mt-3 text-muted-foreground">Чтобы выйти из полноэкранного режима, нажмите Esc или «Свернуть».</p>
    </Modal>}
  </section>;
}

export default function PreviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  return <main className="shell py-4 sm:py-7"><AccountGate>{client => <Player key={projectId} id={projectId} client={client} />}</AccountGate></main>;
}
