import { create } from "zustand";
import type { User } from "@/shared/types/api";

const STORAGE_KEY = "edubot_auth_state_v1";

interface PersistedAuth {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
}

function loadInitial(): PersistedAuth {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { accessToken: null, refreshToken: null, user: null };
    const parsed = JSON.parse(raw) as Partial<PersistedAuth>;
    return {
      accessToken: parsed.accessToken ?? null,
      refreshToken: parsed.refreshToken ?? null,
      user: parsed.user ?? null,
    };
  } catch {
    return { accessToken: null, refreshToken: null, user: null };
  }
}

function persistState(state: PersistedAuth): void {
  try {
    if (!state.accessToken) {
      localStorage.removeItem(STORAGE_KEY);
    } else {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    }
  } catch {
    // ignore quota errors
  }
}

interface AuthStore extends PersistedAuth {
  setAuth: (accessToken: string, refreshToken: string, user: User) => void;
  setUser: (user: User) => void;
  clearAuth: () => void;
}

const initial = loadInitial();

export const useAuthStore = create<AuthStore>((set) => ({
  ...initial,
  setAuth: (accessToken, refreshToken, user) => {
    const next = { accessToken, refreshToken, user };
    persistState(next);
    set(next);
  },
  setUser: (user) =>
    set((prev) => {
      const next = { accessToken: prev.accessToken, refreshToken: prev.refreshToken, user };
      persistState(next);
      return next;
    }),
  clearAuth: () => {
    const empty = { accessToken: null, refreshToken: null, user: null };
    persistState(empty);
    set(empty);
  },
}));
