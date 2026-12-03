"use client";
// Settings — timeframe, risk, alerts, strategies, display, demo mode.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { useUi } from "@/lib/easymoney/store";
import { Section, Skeleton } from "./bits";
import type { AppSettings } from "@/lib/easymoney/types";

const TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h", "1d"];

const ALERT_LABELS: Record<string, string> = {
  reversal_watch: "Reversal Watch created",
  mss_confirmed: "MSS confirmed",
  retest: "Retest detected",
  entry_ready: "Entry ready",
  invalidated: "Scenario invalidated",
  target_hit: "Target hit",
  stop_hit: "Stop loss hit",
};

export function SettingsView() {
  const qc = useQueryClient();
  const setSettings = useUi((s) => s.setSettings);
  const query = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  // derive the editable draft from server data; local edits live in `override`
  const [override, setOverride] = useState<AppSettings | null>(null);
  const [saved, setSaved] = useState(false);

  const draft = override ?? query.data ?? null;

  useEffect(() => {
    // sync zustand (external store) when server data changes
    if (query.data) setSettings(query.data);
  }, [query.data, setSettings]);

  const save = useMutation({
    mutationFn: (patchSettings: AppSettings) => api.saveSettings(patchSettings),
    onSuccess: (s) => {
      setOverride(s);
      setSettings(s);
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["settings"] });
      setTimeout(() => setSaved(false), 2500);
    },
  });

  if (query.isLoading || !draft) return <Skeleton className="h-64 w-full" />;

  const patch = (p: Partial<AppSettings>) => setOverride({ ...draft, ...p });

  return (
    <div className="space-y-4">
      {saved && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs font-semibold text-emerald-300" data-testid="settings-saved">
          Settings saved
        </div>
      )}

      <Section title="Trading">
        <div className="space-y-3">
          <div>
            <div className="mb-1 text-xs text-zinc-400">Working timeframe</div>
            <div className="flex flex-wrap gap-1.5">
              {TIMEFRAMES.map((t) => (
                <button
                  key={t}
                  onClick={() => patch({ timeframe: t })}
                  className={`rounded-lg px-3 py-2 text-xs font-bold ${
                    draft.timeframe === t ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/50" : "bg-zinc-900 text-zinc-400"
                  }`}
                >
                  {t.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
          <label className="block">
            <span className="text-xs text-zinc-400">Risk per trade: <b className="tabular-nums text-emerald-400">{draft.risk_percent}%</b> (conservative default 0.5%)</span>
            <input
              type="range" min={0.1} max={3} step={0.1} value={draft.risk_percent}
              onChange={(e) => patch({ risk_percent: Number(e.target.value) })}
              className="mt-1 w-full accent-emerald-500"
            />
          </label>
          <label className="block">
            <span className="text-xs text-zinc-400">Account equity (USDT)</span>
            <input
              type="number" min={100} step={100} value={draft.account_equity}
              onChange={(e) => patch({ account_equity: Number(e.target.value) })}
              className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-sm tabular-nums text-zinc-200"
            />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-xs text-zinc-400">Min R:R</span>
              <input
                type="number" min={0.5} max={5} step={0.1} value={draft.min_rr}
                onChange={(e) => patch({ min_rr: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-sm tabular-nums text-zinc-200"
              />
            </label>
            <label className="block">
              <span className="text-zinc-400 text-xs">Min score</span>
              <input
                type="number" min={0} max={100} step={5} value={draft.min_score}
                onChange={(e) => patch({ min_score: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-sm tabular-nums text-zinc-200"
              />
            </label>
          </div>
        </div>
      </Section>

      <Section title="Strategies">
        <div className="space-y-2">
          {[
            ["trend_following", "Trend Following engine"],
            ["reversal", "Early Reversal engine (sweep → MSS → retest)"],
          ].map(([key, label]) => (
            <label key={key} className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5">
              <span className="text-xs text-zinc-300">{label}</span>
              <input
                type="checkbox"
                className="h-5 w-5 accent-emerald-500"
                checked={draft.strategies?.[key] ?? true}
                onChange={(e) => patch({ strategies: { ...draft.strategies, [key]: e.target.checked } })}
              />
            </label>
          ))}
        </div>
      </Section>

      <Section title="Alerts">
        <div className="space-y-2">
          {Object.entries(ALERT_LABELS).map(([key, label]) => (
            <label key={key} className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5">
              <span className="text-xs text-zinc-300">{label}</span>
              <input
                type="checkbox"
                className="h-5 w-5 accent-emerald-500"
                checked={draft.alerts?.[key] ?? true}
                onChange={(e) => patch({ alerts: { ...draft.alerts, [key]: e.target.checked } })}
              />
            </label>
          ))}
        </div>
        <p className="mt-2 text-[10px] leading-relaxed text-zinc-500">
          In-app + WebSocket alerts work out of the box. Server-side Web Push (alerts when the app is closed)
          activates once VAPID keys are configured on your server — see docs/ANDROID_BUILD.md.
        </p>
      </Section>

      <Section title="Display">
        <div className="space-y-2">
          {[
            ["show_liquidity", "Show liquidity levels on chart"],
            ["show_structure", "Show structure events on chart"],
          ].map(([key, label]) => (
            <label key={key} className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5">
              <span className="text-xs text-zinc-300">{label}</span>
              <input
                type="checkbox"
                className="h-5 w-5 accent-emerald-500"
                checked={Boolean(draft.display?.[key] ?? true)}
                onChange={(e) => patch({ display: { ...draft.display, [key]: e.target.checked } })}
              />
            </label>
          ))}
        </div>
      </Section>

      <Section title="Mode">
        <label className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5">
          <span className="text-xs text-zinc-300">
            Demo (paper) mode
            <span className="block text-[10px] text-zinc-500">v1 never places real orders — tracking is paper-only</span>
          </span>
          <input
            type="checkbox"
            className="h-5 w-5 accent-emerald-500"
            checked={draft.demo_mode}
            onChange={(e) => patch({ demo_mode: e.target.checked })}
          />
        </label>
      </Section>

      <button
        className="w-full rounded-xl bg-emerald-500 py-3.5 text-sm font-bold text-zinc-950 disabled:opacity-60"
        onClick={() => save.mutate(draft)}
        disabled={save.isPending}
        data-testid="save-settings"
      >
        {save.isPending ? "Saving…" : "Save Settings"}
      </button>
    </div>
  );
}
