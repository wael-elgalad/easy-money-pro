"use client";
// Dashboard — price, direction, regime, latest signal, connection, freshness.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { fmtPct, fmtPrice, timeAgo, useUi } from "@/lib/easymoney/store";
import { DirectionBadge, MetricCard, Section, Skeleton, StatusChip } from "./bits";
import type { LiveTicker } from "@/lib/easymoney/ws";
import type { ConnState } from "@/lib/easymoney/ws";

function ConnDot({ conn }: { conn: ConnState }) {
  const cls = {
    live: "bg-emerald-400",
    polling: "bg-amber-400",
    connecting: "bg-zinc-500",
    offline: "bg-red-500",
  }[conn];
  const label = { live: "Live (WebSocket)", polling: "Live (polling)", connecting: "Connecting…", offline: "Offline" }[conn];
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] text-zinc-400">
      <span className={`h-2 w-2 rounded-full ${cls} ${conn === "live" ? "animate-pulse" : ""}`} />
      {label}
    </span>
  );
}

export function DashboardView({ conn, live }: { conn: ConnState; live: LiveTicker | null }) {
  const setView = useUi((s) => s.setView);
  const analysis = useQuery({ queryKey: ["analysis"], queryFn: api.analysis, refetchInterval: 30000 });
  const latest = useQuery({ queryKey: ["latest-signal"], queryFn: api.latestSignal, refetchInterval: 15000 });
  const instrument = useQuery({ queryKey: ["instrument"], queryFn: api.instrument, staleTime: 600000 });

  const price = live?.price ?? null;
  const change = live?.change_pct_24h ?? null;
  const regime = analysis.data?.regime;
  const sig = latest.data?.signal ?? null;

  return (
    <div className="space-y-3">
      {/* Price hero */}
      <div className="rounded-2xl border border-zinc-800 bg-gradient-to-b from-zinc-900 to-zinc-950 p-4">
        <div className="flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 text-sm text-zinc-400">
              <span className="font-bold text-zinc-200">{live?.symbol ?? instrument.data?.symbol ?? "—"}</span>
              <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] uppercase">{live?.provider ?? "…"}</span>
              <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] uppercase">{instrument.data?.product_type ?? ""}</span>
            </div>
            <div className="mt-1 text-3xl font-black tabular-nums text-white" data-testid="price">
              {fmtPrice(price, 2)}
            </div>
            <div className={`text-sm font-semibold tabular-nums ${(change ?? 0) >= 0 ? "text-emerald-400" : "text-red-400"}`}>
              {fmtPct(change)} <span className="text-zinc-600">24h</span>
            </div>
          </div>
          <div className="text-right">
            <ConnDot conn={conn} />
            <div className="mt-1 text-[11px] text-zinc-500">
              {live?.stale ? "data stale" : `updated ${live?.data_age_sec !== undefined && live.data_age_sec !== null ? `${Math.max(0, Math.round(live.data_age_sec))}s ago` : "—"}`}
            </div>
            <div className="text-[11px] text-zinc-600">status: {live?.trading_status ?? "—"}</div>
          </div>
        </div>
        {live?.provider_note ? (
          <p className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/10 px-2.5 py-1.5 text-[10px] leading-relaxed text-amber-300/90">
            {live.provider_note}
          </p>
        ) : null}
      </div>

      {/* Market state */}
      <div className="grid grid-cols-2 gap-3">
        <MetricCard
          label="Market Direction"
          value={(analysis.data?.structure?.trend ?? "…").toUpperCase()}
          sub={`HTF: ${(analysis.data?.htf_trend ?? "…").toUpperCase()}`}
          tone={analysis.data?.structure?.trend === "up" ? "good" : analysis.data?.structure?.trend === "down" ? "bad" : "default"}
        />
        <MetricCard
          label="Market Regime"
          value={(regime?.regime ?? "…").replaceAll("_", " ")}
          sub={`ADX ${regime?.adx?.toFixed(1) ?? "—"} · ATR% ${regime?.atr_pct?.toFixed(2) ?? "—"} · vol pct ${regime?.atr_percentile?.toFixed(0) ?? "—"}`}
        />
        <MetricCard label="Last Update" value={timeAgo(latest.data?.signal?.created_at ?? null)} sub="latest signal created" />
        <MetricCard label="Bars Analysed" value={String(analysis.data?.bars_processed ?? "—")} sub={`ATR ${analysis.data?.atr?.toFixed(2) ?? "—"}`} />
      </div>

      {/* Latest signal */}
      <Section
        title="Last Signal"
        right={
          <button className="text-[11px] font-semibold text-emerald-400" onClick={() => setView("signals")}>
            Signal Center →
          </button>
        }
      >
        {latest.isLoading ? (
          <Skeleton className="h-20 w-full" />
        ) : sig ? (
          <button className="w-full text-left" onClick={() => setView("signals")} data-testid="latest-signal-card">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <DirectionBadge direction={sig.direction} />
                <StatusChip status={sig.status} />
              </div>
              <span className="text-xs font-bold tabular-nums text-zinc-300">{sig.score.toFixed(0)}/100</span>
            </div>
            <div className="mt-2 grid grid-cols-4 gap-2 text-center text-[11px]">
              <div className="rounded bg-zinc-900 py-1.5">
                <div className="text-zinc-500">Entry</div>
                <div className="font-semibold tabular-nums text-zinc-200">{fmtPrice(sig.entry_low, 1)}–{fmtPrice(sig.entry_high, 1)}</div>
              </div>
              <div className="rounded bg-zinc-900 py-1.5">
                <div className="text-zinc-500">SL</div>
                <div className="font-semibold tabular-nums text-red-400">{fmtPrice(sig.stop_loss, 1)}</div>
              </div>
              <div className="rounded bg-zinc-900 py-1.5">
                <div className="text-zinc-500">TP1</div>
                <div className="font-semibold tabular-nums text-emerald-400">{fmtPrice(sig.tp1, 1)}</div>
              </div>
              <div className="rounded bg-zinc-900 py-1.5">
                <div className="text-zinc-500">R:R</div>
                <div className="font-semibold tabular-nums text-zinc-200">{sig.risk_reward?.toFixed(2) ?? "—"}</div>
              </div>
            </div>
          </button>
        ) : (
          <p className="py-6 text-center text-sm text-zinc-500">
            No signal yet — the engines are monitoring the market.
          </p>
        )}
      </Section>

      {/* Regime notes */}
      {regime?.notes?.length ? (
        <Section title="Regime Notes">
          <ul className="space-y-1.5">
            {regime.notes.map((n, i) => (
              <li key={i} className="text-xs leading-relaxed text-zinc-400">• {n}</li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}
