'use client';

import { useEffect } from 'react';
import { useSession } from '@/store/session';

export function Providers({ children }: { children: React.ReactNode }) {
  useEffect(() => { useSession.getState().restore(); }, []);
  return <>{children}</>;
}
