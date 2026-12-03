"use client";
// Client state: active view (mobile tab) + user settings mirror.
import { create } from "zustand";
import type { AppSettings } from "./types";

export type ViewKey = "dashboard" | "signals" | "chart" | "journal" | "analytics" | "settings";

interface UiState {
  view: ViewKey;
  setView: (v: ViewKey) => void;
  settings: AppSettings | null;
  setSettings: (s: AppSettings) => void;
}

export const useUi = create<UiState>((set) => ({
  view: "dashboard",
  setView: (v) => set({ view: v }),
  settings: null,
  setSettings: (s) => set({ settings: s }),
}));

export function fmtPrice(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function fmtR(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}R`;
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  const diff = Math.max(0, Date.now() - then) / 1000;
  if (diff < 60) return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export const SIGNAL_STATE_STEPS = [
  "SETUP_DETECTED",
  "WATCH",
  "MSS_CONFIRMED",
  "WAITING_FOR_RETEST",
  "ENTRY_READY",
  "SIGNAL_ACTIVE",
  "TARGET_1_HIT",
  "TARGET_2_HIT",
];

export const TERMINAL_LABELS: Record<string, string> = {
  STOP_LOSS_HIT: "Stop Loss Hit",
  SETUP_EXPIRED: "Expired",
  SETUP_INVALIDATED: "Invalidated",
};
