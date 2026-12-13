'use client';

import { ReactNode, useCallback, useState } from 'react';
import { AccountGate } from '@/components/AccountGate';
import { RunHistory } from '@/components/RunHistory';
import { Button } from '@/components/ui/button';
import { AdminClient, AdminUser, GameClient } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';
import { Feedback } from './Feedback';
import { UserActions } from './UserActions';

const views = { users: 'Пользователи', plans: 'Тарифы', generations: 'Генерации' } as const;
type View = keyof typeof views;
const price = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'USD' });

function Table({ title, columns, children }: { title: string; columns: string[]; children: ReactNode }) {
  return <div className="w-full overflow-x-auto rounded-lg border">
    <table aria-label={title} className="w-full text-left text-sm [&_td]:border-t [&_td]:px-4 [&_td]:py-3">
      <thead className="bg-muted"><tr>{columns.map(column =>
        <th key={column} scope="col" className="px-4 py-3">{column}</th>)}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>;
}

function PagedTable<T>({ read, page, setPage, title, columns, row }: {
  read: (page: number, signal: AbortSignal) => Promise<{ rows: T[]; hasNext: boolean }>;
  page: number; setPage: (page: number) => void; title: string; columns: string[]; row: (item: T) => ReactNode;
}) {
  const readPage = useCallback((signal: AbortSignal) => read(page, signal), [page, read]);
  const { data, error, retry } = usePolling(readPage);
  if (!data || error) return <Feedback error={error} retry={retry} />;
  return <>
    <Table title={title} columns={columns}>{data.rows.length ? data.rows.map(row) :
      <tr><td colSpan={columns.length}>Записей нет.</td></tr>}</Table>
    {(page > 0 || data.hasNext) && <nav aria-label="Страницы таблицы" className="flex items-center gap-3">
      <Button variant="outline" disabled={!page} onClick={() => setPage(page - 1)}>Назад</Button>
      <span>Страница {page + 1}</span>
      <Button variant="outline" disabled={!data.hasNext} onClick={() => setPage(page + 1)}>Далее</Button>
    </nav>}
  </>;
}

function Dashboard({ admin }: { admin: AdminClient }) {
  const [view, setView] = useState<View>('users');
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState('');
  const plans = usePolling(admin.plans);

  function switchView(view: View) {
    setView(view);
    setPage(0);
    setNotice('');
  }

  return <section className="panel">
    <nav aria-label="Разделы панели" className="flex flex-wrap gap-2">
      {(Object.keys(views) as View[]).map(name =>
        <Button key={name} variant={view === name ? 'default' : 'outline'} aria-pressed={view === name}
          onClick={() => switchView(name)}>{views[name]}</Button>)}
    </nav>
    <h2>{views[view]}</h2>
    {Boolean(plans.error) && <Feedback error={plans.error} retry={plans.retry} />}
    {notice && <p role="status">{notice}</p>}
    {view === 'users' && <PagedTable key={page + '-' + revision} title={views.users}
      read={admin.users} page={page} setPage={setPage} columns={['ID', 'Пользователь', 'Роль', 'Доступ', 'Действия']}
      row={user => <tr key={user.id}>
        <td>{user.id}</td><td><strong>{user.username}</strong><br />{user.email}</td>
        <td>{user.is_superuser ? 'Администратор' : 'Пользователь'}</td>
        <td>{user.is_active ? 'Активен' : 'Заблокирован'}</td>
        <td><Button size="sm" variant="outline" aria-label={`Управлять аккаунтом ${user.email}`}
          onClick={() => { setNotice(''); setEditing(user); }}>Управлять</Button></td>
      </tr>} />}
    {view === 'plans' && !plans.error && (plans.data ? <Table title={views.plans}
      columns={['Тариф', 'Цена в месяц', 'Генерации', 'Редактирования', 'Статус']}>
      {plans.data.length ? plans.data.map(plan => <tr key={plan.code}>
        <td>{plan.code}</td><td>{price.format(plan.price_cents / 100)}</td><td>{plan.monthly_grants.generation}</td>
        <td>{plan.monthly_grants.edit}</td><td>{plan.is_active ? 'Доступен' : 'Отключён'}</td>
      </tr>) : <tr><td colSpan={5}>Тарифов нет.</td></tr>}
    </Table> : <Feedback error={plans.error} retry={plans.retry} />)}
    {view === 'generations' && <PagedTable key={page} title={views.generations}
      read={admin.generations} page={page} setPage={setPage} columns={['Проект', 'ID владельца', 'Статус', 'Операция', 'Запуски']}
      row={run => <tr key={run.project_id}>
        <td><strong>{run.name}</strong><br />{run.project_id}</td><td>{run.user_id ?? '—'}</td>
        <td>{run.project_status ?? '—'}</td><td>{run.token_type ?? '—'}{run.operation_id && <><br />{run.operation_id}</>}</td>
        <td><RunHistory client={admin} id={run.project_id} name={run.name} /></td>
      </tr>} />}
    {editing && <UserActions admin={admin} user={editing} plans={plans.data ?? []}
      close={() => setEditing(null)} onDisabled={() => {
        setNotice(`Аккаунт ${editing.email} заблокирован.`);
        setEditing(null);
        setRevision(n => n + 1);
      }} />}
  </section>;
}

function AdminGate({ client }: { client: GameClient }) {
  const { data, error, retry } = usePolling(client.openAdmin);
  if (!data || error) return <Feedback error={error} retry={retry} />;
  return <Dashboard admin={data} />;
}

export default function AdminPage() {
  return <main className="shell pb-16">
    <div className="page-heading"><h1>Панель администратора</h1></div>
    <AccountGate signInHint="Войдите под аккаунтом администратора.">{client => <AdminGate client={client} />}</AccountGate>
  </main>;
}
