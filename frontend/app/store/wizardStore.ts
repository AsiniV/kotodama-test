import { create } from 'zustand';
import { useSession } from './session';

type LoreChoice =
  | { kind: 'template'; id: string; name: string }
  | { kind: 'collection'; id: number; name: string };

export interface WizardState {
  currentStep: number;
  genre: string | null;
  perspective: string | null;
  artStyle: string | null;
  setting: string | null;
  scale: string | null;
  controls: string | null;
  savingEnabled: boolean;
  monetization: string | null;
  questComplexity: 'none' | 'simple' | 'branching' | 'epic';
  dialogueDepth: 'none' | 'linear' | 'branching' | 'full_rpg';
  lore: LoreChoice | null;
  description: string;
  projectName: string;
  
  setStep: (step: number) => void;
  nextStep: () => void;
  prevStep: () => void;
  setGenre: (genre: string) => void;
  setPerspective: (perspective: string) => void;
  setArtStyle: (artStyle: string) => void;
  setSetting: (setting: string) => void;
  setScale: (scale: string) => void;
  setControls: (controls: string) => void;
  setSavingEnabled: (enabled: boolean) => void;
  setMonetization: (monetization: string) => void;
  setQuestComplexity: (complexity: 'none' | 'simple' | 'branching' | 'epic') => void;
  setDialogueDepth: (depth: 'none' | 'linear' | 'branching' | 'full_rpg') => void;
  setLore: (lore: LoreChoice | null) => void;
  setDescription: (description: string) => void;
  setProjectName: (projectName: string) => void;
  reset: () => void;
}

type WizardSetters = Pick<
  WizardState,
  | 'setStep'
  | 'nextStep'
  | 'prevStep'
  | 'setGenre'
  | 'setPerspective'
  | 'setArtStyle'
  | 'setSetting'
  | 'setScale'
  | 'setControls'
  | 'setSavingEnabled'
  | 'setMonetization'
  | 'setQuestComplexity'
  | 'setDialogueDepth'
  | 'setLore'
  | 'setDescription'
  | 'setProjectName'
  | 'reset'
>;

const initialState: Omit<WizardState, keyof WizardSetters> = {
  currentStep: 1,
  genre: null,
  perspective: null,
  artStyle: null,
  setting: null,
  scale: null,
  controls: null,
  savingEnabled: false,
  monetization: null,
  questComplexity: 'none',
  dialogueDepth: 'none',
  lore: null,
  description: '',
  projectName: '',
};

export const useWizardStore = create<WizardState>((set, get) => ({
  ...initialState,
  
  setStep: (step) => set({ currentStep: step }),
  
  nextStep: () => {
    const { currentStep } = get();
    if (currentStep < 14) {
      set({ currentStep: currentStep + 1 });
    }
  },
  
  prevStep: () => {
    const { currentStep } = get();
    if (currentStep > 1) {
      set({ currentStep: currentStep - 1 });
    }
  },
  
  setGenre: (genre) => set({ genre }),
  setPerspective: (perspective) => set({ perspective }),
  setArtStyle: (artStyle) => set({ artStyle }),
  setSetting: (setting) => set({ setting }),
  setScale: (scale) => set({ scale }),
  setControls: (controls) => set({ controls }),
  setSavingEnabled: (enabled) => set({ savingEnabled: enabled }),
  setMonetization: (monetization) => set({ monetization }),
  setQuestComplexity: (complexity) => set({ questComplexity: complexity }),
  setDialogueDepth: (depth) => set({ dialogueDepth: depth }),
  setLore: (lore) => set({ lore }),
  setDescription: (description) => set({ description }),
  setProjectName: (projectName) => set({ projectName }),
  
  reset: () => set(initialState),
}));

// Keep the draft, but never carry a private collection into another session.
useSession.subscribe((session, previous) => {
  const wizard = useWizardStore.getState();
  if (session.token !== previous.token && wizard.lore?.kind === 'collection') wizard.setLore(null);
});
