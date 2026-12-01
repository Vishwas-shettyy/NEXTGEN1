"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import type { SessionOut, UserOut } from "@/types/api";

interface AuthState {
  /** undefined = still checking, null = logged out */
  user: UserOut | null | undefined;
  setUser: (user: UserOut | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserOut | null | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;
    // /auth/session always answers 200 ({user: null} when logged out), so a logged-out visitor
    // doesn't produce a 401 in the browser console on every page.
    api<SessionOut>("/auth/session")
      .then((s) => !cancelled && setUser(s.user))
      .catch(() => {
        // Server unreachable: treat as logged out rather than break the page.
        if (!cancelled) setUser(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const logout = useCallback(async () => {
    await api<{ ok: boolean }>("/auth/logout", { method: "POST" }).catch(() => undefined);
    setUser(null);
  }, []);

  return <AuthContext value={{ user, setUser, logout }}>{children}</AuthContext>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
