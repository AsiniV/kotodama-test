'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import { Book, Plus } from 'lucide-react';
import { AccountGate } from '@/components/AccountGate';
import { ContentRules } from '@/components/ContentRules';
import { Notice } from '@/components/Notice';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { GameClient, LoreCollection, messageOf } from '@/lib/api';
import { usePolling } from '@/lib/usePolling';

type LibraryProps = { onSelect?: (collection: LoreCollection) => void };

export function LoreLibrary({ onSelect }: LibraryProps) {
  return <AccountGate signInHint="Войдите, чтобы создать или выбрать коллекцию лора.">
    {client => <Collections client={client} onSelect={onSelect} />}
  </AccountGate>;
}

function Collections({ client, onSelect }: LibraryProps & { client: GameClient }) {
  const { data, error, retry } = usePolling(client.loreCollections);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState('');
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (pending.current || !name.trim()) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setCreateError('');
    try {
      const row = await client.createLoreCollection(name.trim(), description.trim(), controller.signal);
      // A late response after Cancel or logout must not change the wizard.
      if (controller.signal.aborted) return;
      if (onSelect) onSelect(row);
      else {
        setName('');
        setDescription('');
        retry();
      }
    } catch (reason) {
      if (!controller.signal.aborted) setCreateError(messageOf(reason));
    } finally {
      pending.current = null;
      setBusy(false);
    }
  }

  return <div className="grid gap-6">
    <section className="grid gap-3">
      <h3 className="flex items-center gap-2 font-semibold"><Book size={18} /> Your collections</h3>
      {error ? <div className="flex items-center justify-between gap-2">
        <p className="error" role="alert">{messageOf(error)}</p>
        <Button variant="outline" onClick={retry}>Retry</Button>
      </div> : !data ? <p role="status">Loading collections…</p>
        : data.length === 0 ? <p className="text-sm text-muted-foreground">No collections yet. Create your first one below.</p>
        : <ul className="grid max-h-60 gap-2 overflow-auto">
          {data.map(row => <li key={row.id} className="flex items-center justify-between gap-3 rounded-lg border p-3">
            <div className="min-w-0 break-words">
              <strong>{row.name}</strong> <span className="text-sm text-muted-foreground">#{row.id}</span>
              {row.description && <p className="line-clamp-2 text-sm text-muted-foreground">{row.description}</p>}
            </div>
            {onSelect && <Button variant="outline" disabled={busy} onClick={() => onSelect(row)}
              aria-label={`Select ${row.name} #${row.id}`}>Select</Button>}
          </li>)}
        </ul>}
    </section>
    <form className="grid gap-4 border-t pt-5" onSubmit={create}>
      <h3 className="font-semibold">New collection</h3>
      <ContentRules />
      <label className="field">Collection name
        <input required maxLength={255} readOnly={busy} value={name} onChange={event => { setName(event.target.value); setCreateError(''); }} />
      </label>
      <label className="field">Description (optional)
        <Textarea readOnly={busy} value={description} onChange={event => { setDescription(event.target.value); setCreateError(''); }} />
      </label>
      {createError && <Notice message={createError} focus />}
      <Button type="submit" disabled={busy || !name.trim()}>
        <Plus />{busy ? 'Creating…' : onSelect ? 'Create and select' : 'Create collection'}
      </Button>
    </form>
  </div>;
}
