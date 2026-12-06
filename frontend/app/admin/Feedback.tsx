import { redirect } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { ApiError, messageOf } from '@/lib/api';

export function Feedback({ error, retry }: { error: unknown; retry?: () => void }) {
  if (error instanceof ApiError && error.status === 403) redirect('/projects');
  if (!error) return <p role="status">Загрузка…</p>;
  return <div role="alert" className="space-y-2">
    <p className="error">{messageOf(error)}</p>
    {retry && <Button variant="outline" onClick={retry}>Повторить загрузку</Button>}
  </div>;
}
