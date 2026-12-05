import type { Metadata } from 'next';
import { Header } from '@/components/Header';
import { Providers } from './providers';
import './globals.css';

export const metadata: Metadata = {
  title: 'Kotodama · Игровая студия',
  description: 'Создавайте игры и играйте в них в браузере.',
};

const theme = `try { const stored = localStorage.getItem('kotodama.theme'); document.documentElement.classList.toggle('dark', stored ? stored === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches); } catch {}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="ru" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: theme }} /></head>
    <body><Providers><Header />{children}</Providers></body></html>;
}
