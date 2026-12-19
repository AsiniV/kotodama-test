'use client';

import { useWizardStore } from '@/store/wizardStore';
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { TokenTerms } from '@/components/BillingTerms';

export function ConfirmationStep() {
  const { 
    genre, perspective, artStyle, setting, scale, controls,
    savingEnabled, monetization, questComplexity, dialogueDepth,
    lore, description
  } = useWizardStore();

  const summary = [
    { label: 'Genre', value: genre },
    { label: 'Perspective', value: perspective },
    { label: 'Art Style', value: artStyle },
    { label: 'Setting', value: setting },
    { label: 'Scale', value: scale },
    { label: 'Controls', value: controls },
    { label: 'Save System', value: savingEnabled ? 'Enabled' : 'Disabled' },
    { label: 'Monetization', value: monetization },
    { label: 'Quest Complexity', value: questComplexity },
    { label: 'Dialogue Depth', value: dialogueDepth },
    { label: 'Lore', value: lore?.kind === 'collection' ? `${lore.name} (#${lore.id})` : lore?.name || 'None' },
  ];

  return (
    <div className="space-y-4">
      <CardHeader>
        <CardTitle>Review & Confirm</CardTitle>
        <CardDescription>
          Review your game configuration before generation
        </CardDescription>
      </CardHeader>
      
      <CardContent className="space-y-6">
        <div className="space-y-3">
          <h4 className="font-semibold">Configuration Summary:</h4>
          <div className="grid grid-cols-2 gap-3">
            {summary.map((item) => (
              <div key={item.label} className="flex justify-between items-center p-2 bg-muted rounded">
                <span className="text-sm text-muted-foreground">{item.label}</span>
                <Badge className="min-w-0 break-all" variant="secondary">{item.value || 'Not set'}</Badge>
              </div>
            ))}
          </div>
        </div>

        {description && (
          <div className="space-y-2">
            <h4 className="font-semibold">Your Description:</h4>
            <p className="text-sm text-muted-foreground bg-muted p-3 rounded">
              {description.length > 200 ? `${description.substring(0, 200)}...` : description}
            </p>
          </div>
        )}

        <div className="border-t pt-4 space-y-3">
          <h4 className="font-semibold">Стоимость запуска</h4>
          <TokenTerms />
        </div>
      </CardContent>
    </div>
  );
}
