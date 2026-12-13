'use client';

import { useWizardStore, type WizardState } from '@/store/wizardStore';
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

const depthLevels = [
  { id: 'none', name: 'None', description: 'Silent game, no dialogues' },
  { id: 'linear', name: 'Linear', description: 'Simple NPC interactions, text boxes only' },
  { id: 'branching', name: 'Branching', description: 'Player choices affect dialogue flow (2-3 choices)' },
  { id: 'full_rpg', name: 'Full RPG', description: 'Complex dialogues with conditions, flags, quest triggers' },
];

export function DialogueDepthStep() {
  const { dialogueDepth, setDialogueDepth } = useWizardStore();

  return (
    <div className="space-y-4">
      <CardHeader>
        <CardTitle>Dialogue Depth</CardTitle>
        <CardDescription>
          Define the complexity of NPC interactions and conversations
        </CardDescription>
      </CardHeader>
      
      <CardContent>
        <div className="space-y-3">
          {depthLevels.map((level) => (
            <Button
              key={level.id}
              variant={dialogueDepth === level.id ? 'default' : 'outline'}
              className={`w-full h-auto py-4 px-4 flex flex-col items-start gap-2 ${
                dialogueDepth === level.id ? 'ring-2 ring-primary' : ''
              }`}
              onClick={() => setDialogueDepth(level.id as WizardState['dialogueDepth'])}
            >
              <span className="font-semibold">{level.name}</span>
              <span className="text-xs text-muted-foreground text-left">
                {level.description}
              </span>
            </Button>
          ))}
        </div>
      </CardContent>
    </div>
  );
}
