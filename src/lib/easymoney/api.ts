// REST client for the Easy Money Pro trading engine (FastAPI mini service).
// The sandbox gateway routes requests to the service port via XTransformPort.
// All paths are RELATIVE (gateway requirement) — never absolute URLs.
import type {
  AnalysisSnapshot,
  AppSettings,
  BacktestReport,
  Candle,
  InstrumentSpec,
  MarketState,
  Notification,
  Signal,
} from "./types";

export const ENGINE_PORT = 3010;

// Production: when NEXT_PUBLIC_ENGINE_URL is set at build time (engine hosted
// separately, e.g. on Render), the browser calls the engine DIRECTLY and CORS
// does the routing — required on Vercel, where rewrites proxy REST fine but
// cannot upgrade WebSocket connections.
// Empty (sandbox/local dev): relative paths + gateway XTransformPort as before.
const ENGINE_BASE = (process.env.NEXT_PUBLIC_ENGINE_URL || "").replace(/\/+$/, "");

// M2: when the engine has an API key configured, the frontend sends it on
// every request (set NEXT_PUBLIC_API_KEY at build/dev time). Reading env here
// is safe — only NEXT_PUBLIC_* values reach the client bundle.
const API_KEY = process.env.NEXT_PUBLIC_API_KEY || "";

function url(path: string): string {
  if (ENGINE_BASE) return ENGINE_BASE + path;
  return `${path}${path.includes("?") ? "&" : "?"}XTransformPort=${ENGINE_PORT}`;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url(path), {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(API_KEY ? { "X-API-Key": API_KEY } : {}),
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText} — ${text.slice(0, 200)}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<Record<string, unknown>>("/api/health"),
  marketState: () => req<MarketState>("/api/market/state"),
  instrument: () => req<InstrumentSpec>("/api/instrument"),
  klines: (tf: string, limit = 300) =>
    req<{ symbol: string; timeframe: string; candles: Candle[] }>(
      `/api/market/klines?tf=${tf}&limit=${limit}`,
    ),
  analysis: () => req<AnalysisSnapshot>("/api/analysis"),
  signals: (limit = 60) => req<{ signals: Signal[] }>(`/api/signals?limit=${limit}`),
  latestSignal: () => req<{ signal: Signal | null }>("/api/signals/latest"),
  journal: () => req<{ journal: Signal[] }>("/api/journal"),
  analytics: () => req<Record<string, number | string | object>>("/api/analytics"),
  notifications: () => req<{ notifications: Notification[] }>("/api/notifications"),
  markNotificationsRead: (ids?: string[]) =>
    req<{ ok: boolean }>("/api/notifications/mark-read", {
      method: "POST",
      body: JSON.stringify({ ids: ids ?? [] }),
    }),
  setNotes: (id: string, notes: string) =>
    req<{ ok: boolean }>(`/api/signals/${id}/notes`, {
      method: "POST",
      body: JSON.stringify({ notes }),
    }),
  setOutcome: (id: string, outcome: string, notes?: string) =>
    req<{ ok: boolean }>(`/api/signals/${id}/outcome`, {
      method: "POST",
      body: JSON.stringify({ outcome, notes }),
    }),
  settings: () => req<AppSettings>("/api/settings"),
  saveSettings: (patch: Partial<AppSettings>) =>
    req<AppSettings>("/api/settings", { method: "PUT", body: JSON.stringify(patch) }),
  runBacktest: (params: Record<string, unknown>) =>
    req<{ run_id: string; report: BacktestReport }>("/api/backtest/run", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  backtestRuns: () =>
    req<{ runs: { id: string; timeframe: string; bars: number; created_at: string; summary: Record<string, number | null> }[] }>(
      "/api/backtest/runs",
    ),
};
