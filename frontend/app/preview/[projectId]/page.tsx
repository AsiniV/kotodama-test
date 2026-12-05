'use client';

import { FormEvent, useState } from 'react';
import { useParams } from 'next/navigation';
import { Button } from '@/components/ui/button';

type Preview = {
  preview_url: string;
  download_action: { type: 'paywall'; url: string | null } | { type: 'download'; url: string };
};

async function checked(response: Response) {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`);
  }
  return response;
}

function Player({ projectId }: { projectId: string }) {
  const [session, setSession] = useState<{ token: string; preview: Preview } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [paywall, setPaywall] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError('');
    setBusy(true);
    try {
      const login = await checked(await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: form.get('email'), password: form.get('password') }),
      }));
      const { access_token: token } = await login.json();
      const result = await checked(await fetch(`/api/v1/generation/${encodeURIComponent(projectId)}/preview`, {
        method: 'POST', headers: { Authorization: `Bearer ${token}` },
      }));
      setSession({ token, preview: await result.json() });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not open game');
    } finally {
      setBusy(false);
    }
  }

  async function download() {
    if (!session) return;
    const action = session.preview.download_action;
    if (action.type === 'paywall') {
      setPaywall(true);
      return;
    }
    setError('');
    setBusy(true);
    try {
      const response = await checked(await fetch(action.url, { headers: { Authorization: `Bearer ${session.token}` } }));
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `${projectId}_source.zip`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Download failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl space-y-4 p-6">
      <h1 className="text-2xl font-semibold">Game preview</h1>
      {session ? (
        <>
          <iframe title="Game" src={session.preview.preview_url}
            sandbox="allow-scripts allow-same-origin allow-pointer-lock"
            allow="cross-origin-isolated; autoplay" referrerPolicy="no-referrer"
            className="aspect-video w-full rounded-md bg-black" />
          <Button onClick={download} disabled={busy}>Download project</Button>
          {paywall && session.preview.download_action.type === 'paywall' && (
            <section aria-label="Download options" className="space-y-2 rounded-md border p-4">
              <h2 className="font-semibold">Downloads require a paid plan</h2>
              {session.preview.download_action.url
                ? <Button asChild><a href={session.preview.download_action.url}>Continue to payment</a></Button>
                : <p>Checkout is unavailable on this installation.</p>}
            </section>
          )}
        </>
      ) : (
        <form onSubmit={signIn} className="grid max-w-sm gap-3">
          <p>Sign in with the account that owns this project.</p>
          <label>Email<input className="block w-full rounded border p-2" name="email" type="email" autoComplete="username" required /></label>
          <label>Password<input className="block w-full rounded border p-2" name="password" type="password" autoComplete="current-password" required /></label>
          <Button type="submit" disabled={busy}>{busy ? 'Opening game…' : 'Play game'}</Button>
        </form>
      )}
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </main>
  );
}

export default function PreviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  return <Player key={projectId} projectId={projectId} />;
}
