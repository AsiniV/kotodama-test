'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { AudioLines, LogOut, Moon, Sun } from 'lucide-react';
import { Button } from './ui/button';
import { useSession } from '@/store/session';

const pages = [['/projects', 'Мои игры'], ['/wizard', 'Мастер'], ['/lore', 'Лор'], ['/profile', 'Профиль']];

export function Header() {
  const path = usePathname();
  const { token, setToken } = useSession();
  function toggleTheme() {
    const dark = document.documentElement.classList.toggle('dark');
    try { localStorage.setItem('kotodama.theme', dark ? 'dark' : 'light'); } catch { /* Use current theme. */ }
  }
  return <header className="border-b bg-card">
    <div className="shell flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3">
      <Link href="/projects" className="flex items-center gap-2 text-xl font-bold tracking-tight">
        <span className="brand-mark"><AudioLines size={21} /></span>Kotodama
      </Link>
      <nav aria-label="Студия" className="order-last flex w-full flex-wrap gap-1 sm:order-none sm:w-auto">
        {pages.map(([href, label]) => <Link key={href} href={href} aria-current={path === href ? 'page' : undefined}
          className="nav-link">{label}</Link>)}
      </nav>
      <div className="flex gap-1">
        <Button size="icon" variant="ghost" aria-label="Переключить тему" title="Переключить тему" onClick={toggleTheme}>
          <Moon className="dark:hidden" /><Sun className="hidden dark:block" />
        </Button>
        {token && <Button size="icon" variant="ghost" title="Выйти из аккаунта" aria-label="Выйти из аккаунта" onClick={() => setToken(null)}><LogOut /></Button>}
      </div>
    </div>
  </header>;
}
