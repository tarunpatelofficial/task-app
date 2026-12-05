import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { API_PREFIX, getValidAccessToken, refreshTokens } from "../api/client";
import { taskKeys } from "./useTasks";

export type RealtimeStatus = "connecting" | "live" | "offline";

function wsUrl(): string {
  const base = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
  return `${base.replace(/^http/, "ws")}${API_PREFIX}/ws`;
}

/**
 * Keeps one authenticated WebSocket open while `enabled`.
 * Any task event invalidates the task queries, so every list refetches with its own
 * filters/sorting/pagination applied by the server (always consistent, no manual merging).
 * Reconnects with exponential backoff and refreshes the token when needed.
 */
export function useRealtime(enabled: boolean): RealtimeStatus {
  const qc = useQueryClient();
  const [status, setStatus] = useState<RealtimeStatus>("offline");

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let retry = 0;
    let forceRefresh = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let pingTimer: ReturnType<typeof setInterval> | undefined;

    const connect = async () => {
      if (stopped) return;
      setStatus("connecting");
      let token: string | null = null;
      try {
        token = forceRefresh ? await refreshTokens() : await getValidAccessToken();
        forceRefresh = false;
      } catch {
        token = null; // session is gone; the auth handler will log the user out
      }
      if (stopped || !token) return;

      const socket = new WebSocket(wsUrl());
      ws = socket;
      socket.onopen = () => socket.send(JSON.stringify({ type: "auth", token }));
      socket.onmessage = (ev) => {
        let msg: { type?: string };
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        if (msg.type === "auth.ok") {
          retry = 0;
          setStatus("live");
          qc.invalidateQueries({ queryKey: taskKeys.all }); // catch up on anything missed while offline
          pingTimer = setInterval(() => socket.send(JSON.stringify({ type: "ping" })), 25_000);
        } else if (msg.type?.startsWith("task.")) {
          qc.invalidateQueries({ queryKey: taskKeys.all });
        }
      };
      socket.onclose = (ev) => {
        clearInterval(pingTimer);
        if (stopped) return;
        setStatus("offline");
        if (ev.code === 4401) forceRefresh = true; // rejected token: get a fresh one next time
        reconnectTimer = setTimeout(connect, Math.min(1000 * 2 ** retry++, 15_000));
      };
    };

    connect();
    return () => {
      stopped = true;
      clearTimeout(reconnectTimer);
      clearInterval(pingTimer);
      ws?.close();
      setStatus("offline");
    };
  }, [enabled, qc]);

  return status;
}
