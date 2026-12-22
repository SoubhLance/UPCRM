import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { loginRequest } from "@/lib/api/auth";
import {
  clearSession,
  endSession,
  forgetExpired,
  readSession,
  saveSession,
  SESSION_ENDED_EVENT,
  type AuthUser,
} from "@/lib/session";

interface AuthContextValue {
  user: AuthUser | null;
  /** Throws if the backend refuses the login. */
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<AuthUser | null>(readSession);

  useEffect(() => {
    // Also forget loaded customer data, so the next person cannot see it
    const onEnd = () => {
      setUser(null);
      queryClient.clear();
    };
    window.addEventListener(SESSION_ENDED_EVENT, onEnd);
    return () => window.removeEventListener(SESSION_ENDED_EVENT, onEnd);
  }, [queryClient]);

  useEffect(() => {
    if (!user) return;
    // setTimeout cannot wait longer than about 24 days
    const wait = Math.min(user.expiresAt - Date.now(), 2 ** 31 - 1);
    const timer = window.setTimeout(endSession, wait);
    return () => window.clearTimeout(timer);
  }, [user]);

  const login = async (email: string, password: string) => {
    const res = await loginRequest(email, password);
    const next: AuthUser = {
      email: res.email,
      role: res.role,
      token: res.access_token,
      expiresAt: Date.now() + res.expires_in * 1000,
    };
    forgetExpired();
    saveSession(next);
    setUser(next);
  };

  const logout = () => {
    forgetExpired();
    clearSession();
    setUser(null);
    queryClient.clear();
  };

  return <AuthContext.Provider value={{ user, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
