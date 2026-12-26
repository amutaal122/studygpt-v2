"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api, SIGNED_OUT } from "./api";

export type Session = { user: { id: string; email: string | null } };

type AuthState = {
  session: Session | null;
  loading: boolean;
  /** The server could not be asked. Not the same as signed out. */
  unreachable: boolean;
  retry: () => void;
  signedIn: (session: Session) => void;
  signOut: () => Promise<void>;
};

const Ctx = createContext<AuthState>({ session: null, loading: true, unreachable: false, retry: () => {}, signedIn: () => {}, signOut: async () => {} });

/** Who is signed in. The tokens live in HttpOnly cookies the page cannot read, so the server is asked, once. */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [unreachable, setUnreachable] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    try {
      // Tokens the earlier sign-in kept in browser storage are no longer used.
      Object.keys(localStorage).filter((k) => /^sb-.*-auth-token/.test(k)).forEach((k) => localStorage.removeItem(k));
    } catch {}
    api<{ user: Session["user"] | null }>("/auth/session")
      .then((r) => {
        if (!alive) return;
        setSession(r.user ? { user: r.user } : null);
        setUnreachable(false);
      })
      .catch(() => alive && setUnreachable(true))
      .finally(() => alive && setLoading(false));
    const out = () => setSession(null);
    window.addEventListener(SIGNED_OUT, out);
    return () => { alive = false; window.removeEventListener(SIGNED_OUT, out); };
  }, [attempt]);

  const retry = () => { setLoading(true); setAttempt((n) => n + 1); };

  const signOut = async () => {
    try {
      await api("/auth/logout", { method: "POST" });
      setSession(null);
    } catch {
      // Still signed in: the cookies could not be cleared, so do not pretend otherwise.
      window.alert("Could not sign out. Check your connection and try again.");
    }
  };

  return <Ctx.Provider value={{ session, loading, unreachable, retry, signedIn: setSession, signOut }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
