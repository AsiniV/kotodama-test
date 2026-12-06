'use client';

import { FormEvent, ReactNode, useMemo, useState } from 'react';
import { ArrowRight, KeyRound } from 'lucide-react';
import { gameClient, GameClient, login, messageOf } from '@/lib/api';
import { useSession } from '@/store/session';
import { Button } from './ui/button';

export function AccountGate({ children, signInHint = 'Войдите под аккаунтом владельца игры.' }: {
  children: (client: GameClient) => ReactNode; signInHint?: string;
}) {
  const { token, ready, expired, setToken } = useSession();
  const client = useMemo(() => token ? gameClient(token, () => {
    if (useSession.getState().token === token) setToken(null, true);
  }) : null, [token, setToken]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      setToken(await login(String(form.get('email')), String(form.get('password'))));
    } catch (reason) { setError(messageOf(reason)); }
    finally { setBusy(false); }
  }

  if (!ready) return <div role="status" className="skeleton h-64" aria-label="Загружаем аккаунт" />;
  if (client) return <div key={token}>{children(client)}</div>;
  return <section className="signin-panel">
    <div className="signin-art dot-grid" aria-hidden="true">
      <div className="cartridge"><div className="cartridge-label">言霊</div><i /></div>
    </div>
    <form onSubmit={signIn} className="grid gap-5 p-6 sm:p-10">
      <KeyRound size={22} className="text-primary" />
      <h2 className="text-2xl font-semibold">Вход в студию</h2>
      <p className="text-sm text-muted-foreground">{expired ? 'Сеанс истёк. Войдите снова, чтобы продолжить.' : signInHint}</p>
      <label className="field">Электронная почта<input type="email" name="email" autoComplete="username" required /></label>
      <label className="field">Пароль<input type="password" name="password" autoComplete="current-password" required /></label>
      {error && <p role="alert" className="error">{error}</p>}
      <Button disabled={busy}>{busy ? 'Входим…' : 'Войти'} <ArrowRight /></Button>
    </form>
  </section>;
}
