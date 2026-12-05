import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import type { Tokens } from "../types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";
export const API_PREFIX = "/api/v1";

export const api = axios.create({ baseURL: `${BASE}${API_PREFIX}` });

// ---- token storage -------------------------------------------------------
// localStorage keeps the session across reloads. Trade-off: readable by any script on the page
// (XSS). For higher security, move the refresh token to an httpOnly cookie.
export const TOKEN_KEY = "taskapp.tokens";
const KEY = TOKEN_KEY;

export const tokenStore = {
  get(): Tokens | null {
    try {
      const raw = localStorage.getItem(KEY);
      return raw ? (JSON.parse(raw) as Tokens) : null;
    } catch {
      return null;
    }
  },
  set(t: Tokens) {
    localStorage.setItem(KEY, JSON.stringify(t));
  },
  clear() {
    localStorage.removeItem(KEY);
  },
};

let onAuthLost: (() => void) | null = null;
export function setAuthLostHandler(fn: () => void) {
  onAuthLost = fn;
}

// ---- refresh (single-flight: concurrent 401s share one refresh call) -----
let refreshing: Promise<string> | null = null;

export function refreshTokens(): Promise<string> {
  if (!refreshing) {
    refreshing = (async () => {
      const current = tokenStore.get();
      if (!current) throw new Error("No session");
      try {
        // plain axios: must bypass our own interceptors
        const { data } = await axios.post<Tokens>(`${BASE}${API_PREFIX}/auth/refresh`, {
          refresh_token: current.refresh_token,
        });
        tokenStore.set(data);
        return data.access_token;
      } catch (e) {
        tokenStore.clear();
        onAuthLost?.();
        throw e;
      }
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

function secondsLeft(jwt: string): number {
  try {
    const payload = JSON.parse(atob(jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload.exp - Date.now() / 1000;
  } catch {
    return 0;
  }
}

/** Returns an access token that is valid for at least 30s, refreshing if needed. */
export async function getValidAccessToken(): Promise<string | null> {
  const t = tokenStore.get();
  if (!t) return null;
  return secondsLeft(t.access_token) > 30 ? t.access_token : refreshTokens();
}

// ---- interceptors --------------------------------------------------------
api.interceptors.request.use((config) => {
  const t = tokenStore.get();
  if (t) config.headers.Authorization = `Bearer ${t.access_token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const config = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    const isAuthCall = config?.url?.startsWith("/auth/");
    // 401 with no tokens left (e.g. we logged out in another tab): end the session cleanly
    if (error.response?.status === 401 && !isAuthCall && !tokenStore.get()) {
      onAuthLost?.();
      return Promise.reject(error);
    }
    if (error.response?.status === 401 && config && !config._retry && !isAuthCall && tokenStore.get()) {
      config._retry = true;
      try {
        config.headers.Authorization = `Bearer ${await refreshTokens()}`;
        return api(config);
      } catch {
        return Promise.reject(error);
      }
    }
    return Promise.reject(error);
  },
);

export const OFFLINE_MESSAGE = "You seem to be offline, or the server can't be reached. Please go online and try again.";

/**
 * True when the server could not be reached at all: a network error, a gateway error
 * (502/503/504), or the empty-bodied 500 that the Vite dev proxy returns when the backend is down.
 * A real API error always carries a JSON body with `detail`, so those are not matched here.
 */
export function isServerUnreachable(e: unknown): boolean {
  if (!axios.isAxiosError(e)) return false;
  if (!e.response) return true;
  const { status, data } = e.response;
  if ([502, 503, 504].includes(status)) return true;
  return status === 500 && (data === "" || data == null);
}

/** Turn any thrown error into a human-readable message (handles FastAPI's detail formats). */
export function apiError(e: unknown): string {
  if (isServerUnreachable(e)) return OFFLINE_MESSAGE;
  if (axios.isAxiosError(e)) {
    const detail = e.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: (string | number)[]; msg?: string }) => {
          const msg = (d.msg ?? "").replace(/^Value error,\s*/, ""); // drop pydantic's prefix
          const field = d.loc?.slice(1).join(".");
          return field ? `${field}: ${msg}` : msg;
        })
        .join("; ");
    }
  }
  return e instanceof Error ? e.message : "Something went wrong";
}
