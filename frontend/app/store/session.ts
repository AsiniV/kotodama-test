import { create } from 'zustand';

const storageKey = 'kotodama.session';
type Session = {
  token: string | null;
  ready: boolean;
  expired: boolean;
  restore: () => void;
  setToken: (token: string | null, expired?: boolean) => void;
};

export const useSession = create<Session>((set) => ({
  token: null, ready: false, expired: false,
  restore() {
    let token = null;
    try { token = sessionStorage.getItem(storageKey); } catch { /* Memory-only session. */ }
    set({ token, ready: true });
  },
  setToken(token, expired = false) {
    try {
      if (token) sessionStorage.setItem(storageKey, token);
      else sessionStorage.removeItem(storageKey);
    } catch { /* Storage can be unavailable in private browsing. */ }
    set({ token, expired });
  },
}));
