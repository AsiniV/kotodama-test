'use client';

import { useEffect, useState } from 'react';

// Schedule the next read only after the previous one resolves. Abort on navigation,
// account changes and manual refresh so stale responses cannot replace current data.
export function usePolling<T>(read: (signal: AbortSignal) => Promise<T>, keepPolling?: (value: T) => boolean) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    setError(null);
    async function poll() {
      try {
        const value = await read(controller.signal);
        if (controller.signal.aborted) return;
        setData(value);
        if (keepPolling?.(value)) timer = setTimeout(poll, 2500);
      } catch (reason) {
        if (!controller.signal.aborted) setError(reason);
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [read, keepPolling, revision]);
  return { data, error, retry: () => { setData(null); setError(null); setRevision(n => n + 1); } };
}
