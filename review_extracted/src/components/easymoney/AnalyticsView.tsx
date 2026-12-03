"use client";
// Analytics — live journal performance + backtesting engine UI (incl. walk-forward).
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { fmtR } from "@/lib/easymoney/store";
import { MetricCard, Section, Skeleton } from "./bits";
import type { BacktestReport } from "@/lib/easymoney/types";

function tone(v: number): "good" | "bad" | "default" {
  return v > 0 ? "good" : v < 0 ? "bad" : "default";
}

export function AnalyticsView() {
  const live = useQuery({ queryKey: ["analytics"], queryFn: api.analytics, refetchInterval: 30000 });
  const runs = useQuery({ queryKey: ["backtest-runs"], queryFn: api.backtestRuns });
  const [params, setParams] = useState({ timeframe: "15m", bars: 1500, risk_percent: 0.5, min_rr: 1.5, min_score: 55, allow_walk_forward: true });
  const [lastReport, setLastReport] = useState<BacktestReport | null>(null);
  const run = useMutation({
    mutationFn: () => api.runBacktest(params),
    onSuccess: (d) => setLastReport(d.report),
  });
  const report = lastReport;
  const r = report ?? null;

  return (
    <div className="space-y-4">
      {/* ---- live journal performance ---- */}
      <Section title="Live Journal Performance">
        {live.isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <div className="grid grid-cols-3 gap-2">
            <MetricCard label="Trades" value={String(live.data?.trades ?? 0)} />
            <MetricCard label="Win Rate" value={`${live.data?.win_rate ?? 0}%`} />
            <MetricCard label="Net R" value={fmtR(Number(live.data?.net_r ?? 0))} tone={tone(Number(live.data?.net_r ?? 0))} />
            <MetricCard label="Profit Factor" value={live.data?.profit_factor != null ? String(live.data.profit_factor) : "—"} />
            <MetricCard label="Max DD" value={`${live.data?.max_drawdown_r ?? 0}R`} tone="warn" />
            <MetricCard label="Expectancy" value={`${live.data?.expectancy_r ?? 0}R`} tone={tone(Number(live.data?.expectancy_r ?? 0))} />
          </div>
        )}
        {Number(live.data?.trades ?? 0) === 0 && (
          <p className="mt-3 text-[11px] text-zinc-500">
            Metrics populate as tracked signals reach terminal states (TP/SL). Everything below runs on the
            historical backtester right now.
          </p>
        )}
      </Section>

      {/* ---- backtest controls ---- */}
      <Section title="Backtester">
        <div className="grid grid-cols-2 gap-2 text-xs">
          <label className="space-y-1">
            <span className="text-zinc-500">Timeframe</span>
            <select
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 text-zinc-200"
              value={params.timeframe}
              onChange={(e) => setParams({ ...params, timeframe: e.target.value })}
            >
              {["15m", "1h", "4h", "1d"].map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-zinc-500">Bars (max 5000)</span>
            <input
              type="number" min={200} max={5000} step={100}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 tabular-nums text-zinc-200"
              value={params.bars}
              onChange={(e) => setParams({ ...params, bars: Number(e.target.value) })}
            />
          </label>
          <label className="space-y-1">
            <span className="text-zinc-500">Risk %</span>
            <input
              type="number" min={0.1} max={5} step={0.1}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 tabular-nums text-zinc-200"
              value={params.risk_percent}
              onChange={(e) => setParams({ ...params, risk_percent: Number(e.target.value) })}
            />
          </label>
          <label className="space-y-1">
            <span className="text-zinc-500">Min R:R</span>
            <input
              type="number" min={0.5} max={5} step={0.1}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 tabular-nums text-zinc-200"
              value={params.min_rr}
              onChange={(e) => setParams({ ...params, min_rr: Number(e.target.value) })}
            />
          </label>
        </div>
        <label className="mt-2 flex items-center gap-2 text-xs text-zinc-300">
          <input
            type="checkbox"
            checked={params.allow_walk_forward}
            onChange={(e) => setParams({ ...params, allow_walk_forward: e.target.checked })}
            className="h-4 w-4 accent-emerald-500"
          />
          Walk-forward / out-of-sample validation
        </label>
        <button
          className="mt-3 w-full rounded-xl bg-emerald-500/20 py-3 text-sm font-bold text-emerald-300 ring-1 ring-emerald-500/40 disabled:opacity-50"
          onClick={() => run.mutate()}
          disabled={run.isPending}
          data-testid="run-backtest"
        >
          {run.isPending ? "Running simulation…" : "Run Backtest on live market history"}
        </button>
        {run.isError ? (
          <p className="mt-2 rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            {(run.error as Error).message}
          </p>
        ) : null}
      </Section>

      {/* ---- backtest report ---- */}
      {r && (
        <Section title={`Backtest Report · ${String(r.params?.timeframe ?? "")} · ${String(r.params?.bars ?? "")} bars`}>
          <div className="grid grid-cols-3 gap-2">
            <MetricCard label="Trades" value={String(r.trades)} />
            <MetricCard label="Win Rate" value={`${r.win_rate}%`} />
            <MetricCard label="Net" value={`${r.net_quote >= 0 ? "+" : ""}${r.net_quote.toFixed(2)} USDT`} tone={tone(r.net_quote)} sub={fmtR(r.net_r)} />
            <MetricCard label="Profit Factor" value={r.profit_factor != null ? String(r.profit_factor) : "—"} tone={r.profit_factor != null && r.profit_factor >= 1 ? "good" : "bad"} />
            <MetricCard label="Max Drawdown" value={`${r.max_drawdown_r}R`} tone="warn" />
            <MetricCard label="Expectancy" value={`${r.expectancy_r}R`} tone={tone(r.expectancy_r)} />
            <MetricCard label="Avg Win / Loss" value={`${r.avg_win_r} / ${r.avg_loss_r}R`} />
            <MetricCard label="Consec. Losses" value={String(r.max_consecutive_losses)} tone="warn" />
            <MetricCard label="Long / Short" value={`${r.long_perf.trades} / ${r.short_perf.trades}`} />
          </div>

          <div className="mt-3 grid grid-cols-2 gap-2 text-[11px]">
            {[
              ["Trend setups", r.trend_perf],
              ["Reversal setups", r.reversal_perf],
              ["Long", r.long_perf],
              ["Short", r.short_perf],
            ].map(([label, p]) => {
              const perf = p as { trades: number; win_rate: number; net_r: number };
              return (
                <div key={String(label)} className="rounded-lg border border-zinc-800 bg-zinc-900/60 px-2.5 py-2">
                  <div className="font-semibold text-zinc-300">{String(label)}</div>
                  <div className="tabular-nums text-zinc-500">
                    {perf.trades} trades · WR {perf.win_rate}% · {fmtR(perf.net_r)}
                  </div>
                </div>
              );
            })}
          </div>

          {r.monthly?.length ? (
            <div className="mt-3">
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Monthly performance</div>
              <div className="space-y-1">
                {r.monthly.map((m) => (
                  <div key={m.month} className="flex items-center gap-2 text-[11px]">
                    <span className="w-14 text-zinc-400">{m.month}</span>
                    <div className="h-2 flex-1 rounded bg-zinc-800">
                      <div
                        className={`h-2 rounded ${m.net_quote >= 0 ? "bg-emerald-500/70" : "bg-red-500/70"}`}
                        style={{ width: `${Math.min(100, Math.abs(m.net_quote) / Math.max(1, Math.max(...r.monthly.map((x) => Math.abs(x.net_quote)))) * 100)}%` }}
                      />
                    </div>
                    <span className={`w-24 text-right tabular-nums ${m.net_quote >= 0 ? "text-emerald-400" : "text-red-400"}`}>
                      {m.net_quote >= 0 ? "+" : ""}{m.net_quote.toFixed(1)} · {m.trades}t
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {r.walk_forward && "out_of_sample" in r.walk_forward ? (
            <div className="mt-3 rounded-xl border border-sky-500/25 bg-sky-500/5 p-3">
              <div className="text-[10px] font-bold uppercase tracking-wider text-sky-400">
                Walk-forward · out-of-sample
              </div>
              <div className="mt-1 text-[11px] tabular-nums text-zinc-300">
                {r.walk_forward.folds.length} folds · OOS: {r.walk_forward.out_of_sample.trades} trades ·
                WR {r.walk_forward.out_of_sample.win_rate}% · net {fmtR(r.walk_forward.out_of_sample.net_r)} ·
                expectancy {r.walk_forward.out_of_sample.expectancy_r}R
              </div>
              <p className="mt-1 text-[10px] leading-relaxed text-zinc-500">{r.walk_forward.note}</p>
            </div>
          ) : r.walk_forward && "skipped" in r.walk_forward ? (
            <div className="mt-3 text-[10px] text-zinc-500">Walk-forward skipped: {r.walk_forward.skipped}</div>
          ) : null}

          <details className="mt-3">
            <summary className="cursor-pointer text-[11px] font-semibold text-zinc-400">Anti-bias guarantees</summary>
            <ul className="mt-1 space-y-1">
              {Object.entries(r.no_lookahead ?? {}).map(([k, v]) => (
                <li key={k} className="text-[10px] text-zinc-500"><b className="text-zinc-400">{k}</b>: {v}</li>
              ))}
            </ul>
          </details>
        </Section>
      )}

      {/* ---- previous runs ---- */}
      {runs.data?.runs?.length ? (
        <Section title="Previous Runs">
          <div className="space-y-1.5">
            {runs.data.runs.slice(0, 8).map((run) => (
              <div key={run.id} className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/60 px-2.5 py-2 text-[11px]">
                <span className="text-zinc-300">{run.timeframe} · {run.bars} bars · {new Date(run.created_at).toLocaleString()}</span>
                <span className="tabular-nums text-zinc-400">
                  {run.summary.trades ?? 0}t · WR {run.summary.win_rate ?? 0}% · {fmtR(Number(run.summary.net_r ?? 0))}
                </span>
              </div>
            ))}
          </div>
        </Section>
      ) : null}
    </div>
  );
}
