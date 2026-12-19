'use client';

import { useState } from 'react';
import { useWizardStore } from '@/store/wizardStore';
import { Modal } from '@/components/GameActions';
import { LoreLibrary } from '@/lore/LoreLibrary';
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Book, Plus } from 'lucide-react';

const loreOptions = [
  { id: 'cyberpunk', name: 'Cyberpunk City', description: 'High-tech dystopian future' },
  { id: 'fantasy', name: 'Fantasy Kingdom', description: 'Medieval world with magic' },
  { id: 'scifi_station', name: 'Space Station', description: 'Orbital research facility' },
  { id: 'post_apoc', name: 'Post-Apocalyptic', description: 'Survival in wasteland' },
  { id: 'horror_mansion', name: 'Haunted Mansion', description: 'Gothic horror setting' },
];

export function LoreStep() {
  const { lore: selected, setLore } = useWizardStore();
  const [choosing, setChoosing] = useState(false);

  return (
    <div className="space-y-4">
      <CardHeader>
        <CardTitle>Select or Create Lore</CardTitle>
        <CardDescription>
          Choose a story template or use a collection from your Lore Library.
        </CardDescription>
      </CardHeader>
      
      <CardContent className="space-y-6">
        <div className="grid grid-cols-1 gap-4">
          {loreOptions.map((lore) => (
            <Button
              key={lore.id}
              aria-pressed={selected?.id === lore.id}
              variant={selected?.id === lore.id ? 'default' : 'outline'}
              className={`h-auto py-4 px-6 flex flex-col items-start gap-2 ${
                selected?.id === lore.id ? 'ring-2 ring-primary' : ''
              }`}
              onClick={() => setLore({ kind: 'template', id: lore.id, name: lore.name })}
            >
              <div className="flex items-center gap-3">
                <Book className="w-5 h-5" />
                <span className="font-semibold">{lore.name}</span>
              </div>
              <span className="text-xs text-left ml-8">
                {lore.description}
              </span>
            </Button>
          ))}
        </div>

        <div className="grid gap-3 border-t pt-4">
          {selected?.kind === 'collection' && <div role="status" className="flex items-center justify-between gap-2 rounded-md bg-secondary p-3">
            <span className="min-w-0 break-words">Selected collection <strong>{selected.name} (#{selected.id})</strong></span>
            <Button variant="ghost" onClick={() => setLore(null)}>Clear</Button>
          </div>}
          <Button variant="outline" className="w-full gap-2" aria-haspopup="dialog" onClick={() => setChoosing(true)}>
            <Plus className="w-4 h-4" />
            Create Custom Lore Universe
          </Button>
          <p className="text-xs text-muted-foreground text-center">
            Create a collection or select an existing one.
          </p>
          {choosing && <Modal title="Lore Library" close={() => setChoosing(false)}>
            <div className="[&_.signin-panel]:block [&_.signin-art]:hidden">
              <LoreLibrary onSelect={({ id, name }) => {
                setLore({ kind: 'collection', id, name });
                setChoosing(false);
              }} />
            </div>
            <Button className="mt-2 w-full" variant="ghost" onClick={() => setChoosing(false)}>Cancel</Button>
          </Modal>}
        </div>
      </CardContent>
    </div>
  );
}
