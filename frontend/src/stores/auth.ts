import { create } from "zustand";

import type { AuthTokenPayload } from "@/types/api";

const AUTH_STORAGE_KEY = "dataagent.frontend.auth";

export interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  username: string | null;
  role: string | null;
  userId: string | null;
  sessionId: string | null;
  setSession: (payload: AuthTokenPayload) => void;
  clearSession: () => void;
}

function readPersistedState(): Omit<AuthState, "setSession" | "clearSession"> {
  if (typeof window === "undefined") {
    return {
      accessToken: null,
      refreshToken: null,
      username: null,
      role: null,
      userId: null,
      sessionId: null
    };
  }
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) {
      return {
      accessToken: null,
      refreshToken: null,
      username: null,
      role: null,
      userId: null,
      sessionId: null
    };
    }
    const parsed = JSON.parse(raw) as Record<string, string | null>;
    return {
      accessToken: parsed.accessToken ?? null,
      refreshToken: parsed.refreshToken ?? null,
      username: parsed.username ?? null,
      role: parsed.role ?? null,
      userId: parsed.userId ?? null,
      sessionId: parsed.sessionId ?? null
    };
  } catch {
    return {
      accessToken: null,
      refreshToken: null,
      username: null,
      role: null,
      userId: null,
      sessionId: null
    };
  }
}

function persistState(state: Omit<AuthState, "setSession" | "clearSession">): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(
    AUTH_STORAGE_KEY,
    JSON.stringify({
      accessToken: state.accessToken,
      refreshToken: state.refreshToken,
      username: state.username,
      role: state.role,
      userId: state.userId,
      sessionId: state.sessionId
    })
  );
}

function clearPersistedState(): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.removeItem(AUTH_STORAGE_KEY);
}

const initialState = readPersistedState();

export const useAuthStore = create<AuthState>((set) => ({
  ...initialState,
  setSession: (payload) =>
    set(() => {
      const nextState = {
      accessToken: payload.access_token,
      refreshToken: payload.refresh_token,
      username: payload.username,
      role: payload.role,
      userId: payload.user_id ?? null,
      sessionId: payload.session_id ?? null
    };
      persistState(nextState);
      return nextState;
    }),
  clearSession: () =>
    set(() => {
      clearPersistedState();
      return {
        accessToken: null,
        refreshToken: null,
        username: null,
        role: null,
        userId: null,
        sessionId: null
      };
    })
}));
