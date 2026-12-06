'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Gamepad2, Plus } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { Button } from '@/components/ui/button';
import { GameClient, messageOf } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';
import { GameCard } from './GameCard';

function Library({ client }: { client: GameClient }) {
  const { data, error, retry } = usePolling(client.library);
  const [removed, setRemoved] = useState<string[]>([]);
  if (error) return <section role="alert" className="panel"><h2>Не удалось открыть библиотеку</h2>
    <p>{messageOf(error)}</p><Button variant="outline" onClick={retry}>Попробовать снова</Button></section>;
  if (!data) return <div className="library-grid" role="status" aria-label="Загружаем игры">
    {[0, 1, 2].map(n => <div key={n} className="skeleton h-72" />)}</div>;
  const games = data.projects.filter(game => !removed.includes(game.id));
  return <>
    {data.is_superuser && <Link className="mb-4 inline-block text-sm font-medium text-primary underline" href="/admin">
      Панель администратора
    </Link>}
    {!games.length ? <div className="panel items-center py-16 text-center">
      <Gamepad2 size={48} strokeWidth={1.4} className="text-primary" /><h2>Здесь появится ваша первая игра</h2>
      <p>Выберите жанр и опишите идею в мастере создания.</p>
      <Button asChild><Link href="/wizard"><Plus />Создать игру</Link></Button>
    </div> : <div className="library-grid">{games.map(game => <GameCard key={game.id} game={game} client={client}
    removed={() => setRemoved(ids => [...ids, game.id])} />)}</div>}
  </>;
}

export default function ProjectsPage() {
  return <main className="shell pb-16">
    <div className="page-heading"><div><h1>Мои игры</h1><p>Ваша библиотека игр и текущие генерации.</p></div>
      <Button asChild><Link href="/wizard"><Plus />Новая игра</Link></Button>
    </div>
    <AccountGate>{client => <Library client={client} />}</AccountGate>
  </main>;
}
