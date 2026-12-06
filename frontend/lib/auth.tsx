"use client";

import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";

import { api, refreshSession, setAccessToken } from "@/lib/api/client";
import type { TokenResponse, User } from "@/types/api";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: Status;
  user: User | null;
  login: (email: string, password: string) => Promise<User>;
  register: (email: string, password: string, fullName?: string) => Promise<User>;
  logout: () => Promise<void>;
  deleteAccount: (password: string) => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const [status, setStatus] = React.useState<Status>("loading");
  const [user, setUser] = React.useState<User | null>(null);

  // Restore the session from the httpOnly refresh cookie on first load.
  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      const ok = await refreshSession();
      if (!ok) {
        if (!cancelled) setStatus("anonymous");
        return;
      }
      try {
        const me = await api<User>("/auth/me");
        if (!cancelled) {
          setUser(me);
          setStatus("authenticated");
        }
      } catch {
        if (!cancelled) setStatus("anonymous");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = React.useCallback(async (email: string, password: string) => {
    const tokens = await api<TokenResponse>("/auth/login", { method: "POST", body: { email, password }, auth: false });
    setAccessToken(tokens.access_token);
    const me = await api<User>("/auth/me");
    setUser(me);
    setStatus("authenticated");
    return me;
  }, []);

  const register = React.useCallback(
    async (email: string, password: string, fullName?: string) => {
      await api<User>("/auth/register", {
        method: "POST",
        body: { email, password, full_name: fullName || null },
        auth: false,
      });
      return login(email, password);
    },
    [login],
  );

  const logout = React.useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST", auth: false });
    } finally {
      setAccessToken(null);
      setUser(null);
      setStatus("anonymous");
      qc.clear();
    }
  }, [qc]);

  const deleteAccount = React.useCallback(
    async (password: string) => {
      await api("/auth/me", { method: "DELETE", body: { password } });
      setAccessToken(null);
      setUser(null);
      setStatus("anonymous");
      qc.clear();
    },
    [qc],
  );

  const value = React.useMemo(
    () => ({ status, user, login, register, logout, deleteAccount }),
    [status, user, login, register, logout, deleteAccount],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
