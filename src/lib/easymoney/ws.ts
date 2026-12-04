"use client";
// Live market connection: native WebSocket through the gateway
// (wss://host/ws?XTransformPort=3010) with automatic polling fallback,
// so stale data is never presented as live.
import { useEffect, useRef, useState } from "react";
import { api, ENGINE_PORT } from "./api";
import type { MarketState } from "./types";

export type ConnState = "connecting" | "live" | "polling" | "offline";

// If the WebSocket handshake neither opens nor fails within this window
// (e.g. the engine is down and the dev server never answers the upgrade),
// force-close it so the polling fallback kicks in instead of hanging on
// "connecting" forever.
const OPEN_TIMEOUT_MS = 4000;

export interface LiveTicker extends MarketState {
  server_time: number;
}

export function useLiveMarket(pollMs = 4000) {
  const [conn, setConn] = useState<ConnState>("connecting");
  const [state, setState] = useState<LiveTicker | null>(null);
  const [lastPush, setLastPush] = useState<{ kind: string; data: unknown } | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const closedRef = useRef(false);

  useEffect(() => {
    closedRef.current = false;

    const startPolling = () => {
      if (pollRef.current) return;
      setConn((c) => (c === "live" ? c : "polling"));
      const tick = async () => {
        try {
          const s = await api.marketState();
          if (closedRef.current) return;
          setState({ ...s, server_time: Date.now() });
          setConn("polling");
        } catch {
          if (!closedRef.current) setConn("offline");
        }
      };
      tick();
      pollRef.current = setInterval(tick, pollMs);
    };

    const stopPolling = () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };

    const connect = () => {
      if (closedRef.current) return;
      let ws: WebSocket;
      try {
        // Production (NEXT_PUBLIC_ENGINE_URL set at build time): connect
        // straight to the hosted engine — Vercel cannot proxy WS upgrades.
        const engineBase = (process.env.NEXT_PUBLIC_ENGINE_URL || "").replace(/\/+$/, "");
        if (engineBase) {
          ws = new WebSocket(`${engineBase.replace(/^http/, "ws")}/ws`);
        } else {
          const proto = window.location.protocol === "https:" ? "wss" : "ws";
          ws = new WebSocket(`${proto}://${window.location.host}/ws?XTransformPort=${ENGINE_PORT}`);
        }
      } catch {
        startPolling();
        return;
      }
      wsRef.current = ws;
      let hardTimer: ReturnType<typeof setTimeout> | null = null;
      const openTimer = setTimeout(() => {
        if (ws.readyState !== WebSocket.OPEN) {
          try { ws.close(); } catch { /* noop */ }
          // Some proxies hold the upgrade open without ever completing it,
          // and mobile browsers throttle timers in background tabs, so the
          // close event may never arrive. Guarantee the polling fallback
          // ourselves instead of hanging on "connecting".
          hardTimer = setTimeout(() => {
            if (!closedRef.current && wsRef.current === ws && ws.readyState !== WebSocket.OPEN) {
              wsRef.current = null;
              startPolling();
              // keep retrying the WS periodically; onopen stops polling
              reconnectRef.current = setTimeout(connect, 8000);
            }
          }, 2000);
        }
      }, OPEN_TIMEOUT_MS);
      const heartbeat = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send("ping");
      }, 25000);

      ws.onopen = () => {
        clearTimeout(openTimer);
        if (hardTimer) clearTimeout(hardTimer);
        if (closedRef.current || wsRef.current !== ws) return ws.close();
        setConn("live");
        stopPolling();
        // initial REST snapshot so the UI paints with data immediately
        api
          .marketState()
          .then((s) => setState({ ...s, server_time: Date.now() }))
          .catch(() => {});
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string);
          if (msg.type === "hello" && msg.state) {
            setState({ ...msg.state, server_time: Date.now() });
          } else if (msg.type === "ticker") {
            setState((prev) =>
              prev
                ? { ...prev, price: msg.price, bid: msg.bid, ask: msg.ask, change_pct_24h: msg.change_pct_24h, ws_connected: true, data_age_sec: 0, stale: false, server_time: Date.now() }
                : prev,
            );
          } else if (msg.type === "candle_closed" || msg.type === "notification" || msg.type === "signal") {
            setLastPush({ kind: msg.type, data: msg });
          }
        } catch {
          /* ignore non-JSON frames */
        }
      };
      ws.onclose = () => {
        clearTimeout(openTimer);
        if (hardTimer) clearTimeout(hardTimer);
        clearInterval(heartbeat);
        // ignore events from orphaned sockets (StrictMode double-mount /
        // replaced connections) — only the tracked socket drives state
        if (closedRef.current || wsRef.current !== ws) return;
        startPolling();
        if (reconnectRef.current) clearTimeout(reconnectRef.current);
        reconnectRef.current = setTimeout(connect, 5000);
      };
      ws.onerror = () => {
        try { ws.close(); } catch { /* noop */ }
      };
    };

    connect();
    return () => {
      closedRef.current = true;
      stopPolling();
      if (reconnectRef.current) clearTimeout(reconnectRef.current);
      if (wsRef.current) {
        try { wsRef.current.close(); } catch { /* noop */ }
        wsRef.current = null;
      }
    };
  }, [pollMs]);

  return { conn, state, lastPush };
}
