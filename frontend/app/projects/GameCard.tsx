'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Image from 'next/image';
import { Gamepad2, ImageOff, Play, Trash2 } from 'lucide-react';
import { Game, GameClient, GenerationStatus, heldResult, isContentHold, messageOf } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';
import { DownloadButton, Modal, WebBuildAction } from '@/components/GameActions';
import { ContentRules } from '@/components/ContentRules';
import { Notice } from '@/components/Notice';
import { RunHistory } from '@/components/RunHistory';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { Progress } from '@/components/ui/progress';

const stages3D = ['Сборка 3D', 'Проверка маршрута', 'Сохранение'];
const stageIndex3D: Record<string, number> = { integrate_godot: 0, playtest: 1, commit: 2 };
const stages2D = ['Дизайнер', 'Архитектор', 'Кодер', 'QA', 'Playtest'];
const stageIndex: Record<string, number> = {
  designer: 0, architect: 1, quest_designer: 1, dialogue_writer: 1, level_generator: 1, art_director: 1,
  coder: 2, persist_files: 2, ir_assembler: 2, qa: 3, playtest: 4, localization: 4, commit: 4,
};
const labels = { pending: 'В очереди', running: 'Генерация', completed: 'Генерация завершена', failed: 'Сбой генерации' };
const generatingGame = (value: GenerationStatus) => value.status === 'pending' || value.status === 'running';

const active = (value: GenerationStatus) => generatingGame(value)
  || value.web_export?.status === 'waiting' || value.web_export?.status === 'exporting';

function remainingTime(seconds: GenerationStatus['estimated_time_seconds']) {
  if (seconds == null || seconds <= 0) return 'Оценка времени пока недоступна';
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  const duration = [minutes && `${minutes} мин`, rest && `${rest} с`].filter(Boolean).join(' ');
  return `До готовности примерно ${duration}`;
}

function Pipeline({ status }: { status: GenerationStatus }) {
  const stages = status.is_3d ? stages3D : stages2D;
  const step = (status.is_3d ? stageIndex3D : stageIndex)[status.current_agent ?? ''] ?? -1;
  return <div className="grid gap-2">
    <div className="flex items-center justify-between text-xs font-medium">
      <span>{status.attempt_number > 1 ? `Попытка ${status.attempt_number}` : 'Ход генерации'}</span>
      <span className="tabular-nums">{status.progress}%</span>
    </div>
    <Progress value={status.progress} role="progressbar" aria-label="Генерация игры"
      aria-valuenow={status.progress} aria-valuemin={0} aria-valuemax={100} />
    <ol className="flex flex-wrap gap-x-2 gap-y-1 text-xs">{stages.map((label, index) =>
      <li key={label} aria-current={index === step ? 'step' : undefined}
        className={index === step ? 'font-bold text-primary' : 'text-muted-foreground'}>{label}</li>)}</ol>
  </div>;
}

export function GameCard({ game, client, removed }: { game: Game; client: GameClient; removed: () => void }) {
  const read = useCallback((signal: AbortSignal) => client.status(game.id, signal), [client, game.id]);
  const { data: status, error, retry } = usePolling(read, active);
  const [description, setDescription] = useState('');
  const [editError, setEditError] = useState('');
  const [submittedRun, setSubmittedRun] = useState<string>();
  const [editing, setEditing] = useState(false);
  const submitting = useRef(false);
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const generating = status && generatingGame(status);
  const held = isContentHold(status?.error_message);
  const blocked = held || status?.status === 'failed' || status?.web_export?.status === 'blocked';
  const web = status?.status === 'completed' && !blocked && !error ? status.web_export : null;
  const current = web?.status === 'ready';
  // Only a separately approved release may survive a rejected edit.
  const prior = status?.playable;
  const previous = prior?.run_id && prior.job_id && (status?.run_id || status?.web_export?.run_id)
    && prior.run_id !== status?.run_id && prior.run_id !== status?.web_export?.run_id;
  const playable = !error && prior?.status === 'ready' && (!blocked || previous) ? prior : null;
  const ready = current || !!playable;
  const exporting = web?.status === 'exporting';
  const badge = held ? 'Проверка не пройдена' : current ? 'Готова к игре'
    : exporting ? 'Идёт веб-экспорт' : web?.status === 'failed' ? 'Сбой экспорта' : null;
  const color = current ? 'completed' : web?.status === 'failed' ? 'failed' : web ? 'running' : status?.status;
  // Admission alone does not mean that the revision passed review.
  useEffect(() => {
    if (submittedRun && current && web.run_id === submittedRun) {
      setDescription('');
      setSubmittedRun(undefined);
    }
  }, [submittedRun, current, web?.run_id]);

  async function edit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting.current || !description.trim()) return;
    submitting.current = true;
    setEditing(true);
    setEditError('');
    try {
      const save = playable && await client.saveCopy(game.id);
      const run = await client.edit(game.id, { text_description: description, save_copy: save ?? undefined });
      setSubmittedRun(run.run_id);
      retry();
    } catch (reason) {
      setEditError(messageOf(reason));
    } finally {
      submitting.current = false;
      setEditing(false);
    }
  }

  async function remove() {
    setDeleting(true);
    try { await client.remove(game.id); removed(); }
    catch (reason) { setDeleteError(messageOf(reason)); setDeleting(false); }
  }

  return <article className="game-card">
    <div className="game-cover dot-grid">
      {current && status?.thumbnail
        ? <Image fill unoptimized sizes="(max-width: 640px) 100vw, 400px" className="object-cover" src={status.thumbnail} alt={`Кадр из игры «${game.name}»`} />
        : <div className="grid justify-items-center gap-2 text-sm"><Gamepad2 size={40} strokeWidth={1.4} /><span>{status ? 'Нет доступного кадра' : 'Превью игры'}</span></div>}
      {status && !error && <span role="status" className={'status-pill ' + color}><i />{badge ?? labels[status.status]}</span>}
    </div>
    <div className="flex flex-1 flex-col gap-4 p-5">
      <div><p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        {game.genre?.replaceAll('_', ' ') || 'Жанр не указан'}</p>
        <h2 className="break-words text-xl font-bold tracking-tight">{game.name}</h2>
      </div>
      {!status && !error && <div role="status" aria-label="Загружаем статус" className="skeleton h-6" />}
      {status && generating && <Pipeline status={status} />}
      {exporting && <p className="text-sm text-muted-foreground">Генерация завершена. Собираем игру для браузера…</p>}
      {status && !error && active(status) &&
        <p className="text-sm font-medium tabular-nums">{remainingTime(status.estimated_time_seconds)}</p>}
      {playable && !current && <p className="text-sm">Доступна предыдущая версия игры с её сохранением.</p>}
      {web && <WebBuildAction id={game.id} client={client} web={web} refresh={retry} />}
      {held ? <Notice message={heldResult} /> : blocked &&
        <Notice message="Не удалось подготовить эту версию. Если отказ кажется ошибочным, запросите пересмотр." />}
      {Boolean(error) && <div role="alert" className="text-sm"><p className="flex items-center gap-2"><ImageOff size={16} />Статус недоступен.</p>
        <p className="text-muted-foreground">{messageOf(error)}</p><Button variant="link" className="px-0" onClick={retry}>Обновить статус</Button></div>}
      {ready && status?.is_3d && !active(status) && ((playable?.run_id ?? status.run_id) === game.id || status.next_extension) && <form onSubmit={edit} className="grid gap-2">
        <ContentRules />
        <label className="grid gap-2 text-sm font-medium">Описание изменения
          <Textarea required maxLength={4000} value={description} disabled={editing} rows={3}
            placeholder={status.next_extension === 'recipe' ? 'Опишите рецепт кулона из заготовки на прессе'
              : status.next_extension === 'workshop' ? 'Опишите мастерскую с прессом на втором этаже'
              : 'Опишите второй этаж и лестницу'}
            onChange={event => { setDescription(event.target.value); setEditError(''); }} />
        </label>
        {editError && <Notice message={editError} focus />}
        <Button type="submit" className="h-auto whitespace-normal" variant="outline" disabled={editing || !description.trim()}>
          {editing ? 'Планируем изменение…' : 'Изменить игру · 1 токен редактирования'}
        </Button>
      </form>}
      <div className="mt-auto"><RunHistory client={client} id={game.id} name={game.name} /></div>
      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        {!ready ? <Button disabled><Play />Играть</Button> :
          <Button asChild><a href={'/preview/' + encodeURIComponent(game.id)}><Play />Играть</a></Button>}
        <DownloadButton id={game.id} client={client} disabled={!ready} />
        <Button size="icon" variant="ghost" className="ml-auto" title="Удалить" aria-label={`Удалить «${game.name}»`}
          disabled={editing || (!!status && active(status))} onClick={() => { setDeleteError(''); setConfirm(true); }}><Trash2 /></Button>
      </div>
    </div>
    {confirm && <Modal title="Удалить игру?" close={() => { if (!deleting) setConfirm(false); }}>
      <p className="break-words text-muted-foreground">Проект «{game.name}» и его рабочие файлы будут удалены. Восстановить их из студии нельзя.</p>
      {deleteError && <p role="alert" className="error">{deleteError}</p>}
      <div className="mt-5 flex justify-end gap-2"><Button variant="outline" disabled={deleting} onClick={() => setConfirm(false)}>Отмена</Button>
        <Button variant="destructive" disabled={deleting} onClick={remove}>{deleting ? 'Удаляем…' : 'Удалить игру'}</Button></div>
    </Modal>}
  </article>;
}
