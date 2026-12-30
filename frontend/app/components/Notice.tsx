'use client';

import { useEffect, useRef } from 'react';

// Move focus after a user action only. Background polling must not interrupt typing.
export function Notice({ message, focus = false }: { message: string; focus?: boolean }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (focus) ref.current?.focus();
  }, [focus, message]);

  return <p ref={ref} tabIndex={0} role="alert" aria-atomic="true"
    className="rounded-md border border-current p-3 text-sm leading-relaxed">{message}</p>;
}
