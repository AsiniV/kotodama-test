'use client';

import { useWizardStore, type WizardState } from '@/store/wizardStore';
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

const complexityLevels = [
  { id: 'none', name: 'None', description: 'No quests, pure exploration' },
  { id: 'simple', name: 'Simple', description: '1-2 linear quests' },
  { id: 'branching', name: 'Branching', description: '2-3 quests with choices' },
  { id: 'epic', name: 'Epic', description: '4-6 quests with dependencies and multiple endings' },
];

export function QuestComplexityStep() {
  const { questComplexity, setQuestComplexity } = useWizardStore();

  return (
    <div className="space-y-4">
      <CardHeader>
        <CardTitle>Quest Complexity</CardTitle>
        <CardDescription>
          Define the depth and number of quests in your game
        </CardDescription>
      </CardHeader>
      
      <CardContent>
        <div className="space-y-3">
          {complexityLevels.map((level) => (
            <Button
              key={level.id}
              variant={questComplexity === level.id ? 'default' : 'outline'}
              className={`w-full h-auto py-4 px-4 flex flex-col items-start gap-2 ${
                questComplexity === level.id ? 'ring-2 ring-primary' : ''
              }`}
              onClick={() => setQuestComplexity(level.id as WizardState['questComplexity'])}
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
