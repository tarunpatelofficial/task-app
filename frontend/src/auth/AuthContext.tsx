import { useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { fetchMe, loginRequest, registerUser } from "../api/endpoints";
import { setAuthLostHandler, TOKEN_KEY, tokenStore } from "../api/client";
import type { User } from "../types";

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (data: { email: string; username: string; password: string }) => Promise<void>;
  logout: () => void;
  setUser: (u: User) => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(() => tokenStore.get() !== null);

  useEffect(() => {
    // fired when a refresh fails: session is over everywhere in the app
    setAuthLostHandler(() => {
      setUser(null);
      qc.clear();
    });
    if (!tokenStore.get()) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    fetchMe()
      .then((u) => !cancelled && setUser(u))
      .catch((e) => {
        if (axios.isAxiosError(e) && e.response?.status === 401) tokenStore.clear();
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [qc]);

  // Tokens live in localStorage, which all tabs share, but this React state does not.
  // The `storage` event fires in the OTHER tabs when tokens change, so keep them in sync:
  // logout in one tab logs out all tabs; login in one tab signs in the others.
  const userIdRef = useRef<number | null>(null);
  useEffect(() => {
    userIdRef.current = user?.id ?? null;
  }, [user]);

  useEffect(() => {
    let cancelled = false;
    const onStorage = (e: StorageEvent) => {
      if (e.key !== null && e.key !== TOKEN_KEY) return; // key === null means localStorage.clear()
      if (!tokenStore.get()) {
        setUser(null);
        qc.clear();
        return;
      }
      fetchMe()
        .then((u) => {
          if (cancelled) return;
          if (userIdRef.current !== u.id) qc.clear(); // a different account signed in
          setUser(u);
        })
        .catch(() => {});
    };
    window.addEventListener("storage", onStorage);
    return () => {
      cancelled = true;
      window.removeEventListener("storage", onStorage);
    };
  }, [qc]);

  const login = useCallback(async (username: string, password: string) => {
    tokenStore.set(await loginRequest(username, password));
    setUser(await fetchMe());
  }, []);

  const register = useCallback(
    async (data: { email: string; username: string; password: string }) => {
      await registerUser(data);
      await login(data.username, data.password);
    },
    [login],
  );

  const logout = useCallback(() => {
    tokenStore.clear();
    setUser(null);
    qc.clear();
  }, [qc]);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, setUser }),
    [user, loading, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
