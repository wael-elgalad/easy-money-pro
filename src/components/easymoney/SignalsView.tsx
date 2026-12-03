"use client";
// Signal Center — active setups, full signal details, scoring transparency.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { fmtPrice, timeAgo, useUi } from "@/lib/easymoney/store";
import { DirectionBadge, MetricCard, Section, Skeleton, StatusChip } from "./bits";
import type { Signal } from "@/lib/easymoney/types";

function StatusStepper({ signal }: { signal: Signal }) {
  const steps = ["SETUP_DETECTED", "WATCH", "MSS_CONFIRMED", "WAITING_FOR_RETEST", "ENTRY_READY", "SIGNAL_ACTIVE", "TARGET_1_HIT", "TARGET_2_HIT"];
  const terminal = ["STOP_LOSS_HIT", "SETUP_EXPIRED", "SETUP_INVALIDATED", "TARGET_1_HIT_CLOSED"];
  if (terminal.includes(signal.status)) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2 text-xs text-zinc-400">
        Terminal state: <span className="font-bold text-zinc-300">{signal.status.replaceAll("_", " ")}</span>
      </div>
    );
  }
  const idx = steps.indexOf(signal.status);
  return (
    <div className="flex items-center gap-1 overflow-x-auto pb-1">
      {steps.map((s, i) => (
        <div key={s} className="flex items-center gap-1">
          <div
            className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[9px] font-semibold ${
              i <= idx ? "bg-emerald-500/20 text-emerald-300" : "bg-zinc-800 text-zinc-500"
            }`}
          >
            {s.replaceAll("_", " ")}
          </div>
          {i < steps.length - 1 && <div className={`h-px w-2 ${i < idx ? "bg-emerald-500/50" : "bg-zinc-700"}`} />}
        </div>
      ))}
    </div>
  );
}

function SignalCard({ sig }: { sig: Signal }) {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const notes = useMutation({
    mutationFn: (notes: string) => api.setNotes(sig.id, notes),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["signals"] }),
  });
  const outcome = useMutation({
    mutationFn: (o: string) => api.setOutcome(sig.id, o),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["signals"] }),
  });
  const plan = sig.score_breakdown?.risk_plan;
  const [noteDraft, setNoteDraft] = useState(sig.user_notes ?? "");

  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/50 p-3" data-testid="signal-card">
      <button className="w-full text-left" onClick={() => setOpen((v) => !v)}>
        <div className="flex items-center justify-between">
          <div className="flex flex-wrap items-center gap-1.5">
            <DirectionBadge direction={sig.direction} />
            <StatusChip status={sig.status} />
            <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] font-semibold text-zinc-300">
              {sig.setup_type}
            </span>
            <span className="text-[10px] text-zinc-500">{sig.timeframe}</span>
          </div>
          <div className="text-right">
            <div className="text-sm font-bold tabular-nums text-zinc-200">{sig.score.toFixed(0)}<span className="text-[10px] text-zinc-500">/100</span></div>
            <div className="text-[10px] text-zinc-500">{timeAgo(sig.created_at)}</div>
          </div>
        </div>
        <div className="mt-2 grid grid-cols-5 gap-1.5 text-center text-[11px]">
          <div className="rounded bg-zinc-950 py-1.5">
            <div className="text-zinc-500">Zone</div>
            <div className="font-semibold tabular-nums text-zinc-200">{fmtPrice(sig.entry_low, 1)}–{fmtPrice(sig.entry_high, 1)}</div>
          </div>
          <div className="rounded bg-zinc-950 py-1.5">
            <div className="text-zinc-500">SL</div>
            <div className="font-semibold tabular-nums text-red-400">{fmtPrice(sig.stop_loss, 1)}</div>
          </div>
          <div className="rounded bg-zinc-950 py-1.5">
            <div className="text-zinc-500">TP1</div>
            <div className="font-semibold tabular-nums text-emerald-400">{fmtPrice(sig.tp1, 1)}</div>
          </div>
          <div className="rounded bg-zinc-950 py-1.5">
            <div className="text-zinc-500">TP2</div>
            <div className="font-semibold tabular-nums text-emerald-300">{fmtPrice(sig.tp2, 1)}</div>
          </div>
          <div className="rounded bg-zinc-950 py-1.5">
            <div className="text-zinc-500">R:R</div>
            <div className="font-semibold tabular-nums text-zinc-200">{sig.risk_reward?.toFixed(2) ?? "—"}</div>
          </div>
        </div>
      </button>

      {open && (
        <div className="mt-3 space-y-3 border-t border-zinc-800 pt-3">
          {/* lifecycle */}
          <div>
            <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Scenario lifecycle</div>
            <StatusStepper signal={sig} />
          </div>

          {/* reasons */}
          {sig.reasons?.length ? (
            <div>
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-emerald-500">Accept reasons</div>
              <ul className="space-y-1">
                {sig.reasons.map((r, i) => (
                  <li key={i} className="text-[11px] leading-relaxed text-zinc-300">✓ {r}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {sig.rejection_reasons?.length ? (
            <div>
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-red-500">Reject reasons</div>
              <ul className="space-y-1">
                {sig.rejection_reasons.map((r, i) => (
                  <li key={i} className="text-[11px] leading-relaxed text-zinc-400">✗ {r}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {/* gates */}
          {sig.gates?.length ? (
            <div>
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Mandatory gates</div>
              <div className="grid grid-cols-1 gap-1">
                {sig.gates.map((g, i) => (
                  <div key={i} className={`rounded border px-2 py-1 text-[10px] ${g.passed ? "border-emerald-500/30 text-emerald-300" : "border-red-500/30 text-red-300"}`}>
                    {g.passed ? "PASS" : "FAIL"} · {g.name} — {g.detail}
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {/* score components */}
          {sig.score_breakdown?.components?.length ? (
            <div>
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Score breakdown</div>
              <div className="space-y-1.5">
                {sig.score_breakdown.components.map((c) => {
                  const pct = c.weight ? (c.score / c.weight) * 100 : 0;
                  return (
                    <div key={c.key}>
                      <div className="flex items-center justify-between text-[10px]">
                        <span className="text-zinc-300">{c.label}</span>
                        <span className="tabular-nums text-zinc-500">{c.score.toFixed(0)}/{c.weight}</span>
                      </div>
                      <div className="h-1.5 w-full rounded bg-zinc-800">
                        <div className="h-1.5 rounded bg-sky-500/70" style={{ width: `${Math.min(100, pct)}%` }} />
                      </div>
                      <div className="mt-0.5 text-[9px] text-zinc-600">{c.note}</div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          {/* risk plan */}
          {plan ? (
            <div>
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Risk plan ({plan.valid ? "executable" : "blocked"})</div>
              <div className="grid grid-cols-2 gap-2 text-[11px]">
                <div className="rounded bg-zinc-950 px-2 py-1.5">Size: <b className="tabular-nums">{plan.position_size ?? "—"}</b></div>
                <div className="rounded bg-zinc-950 px-2 py-1.5">Notional: <b className="tabular-nums">{plan.notional !== null ? fmtPrice(plan.notional, 0) : "—"}</b></div>
                <div className="rounded bg-zinc-950 px-2 py-1.5">Risk: <b className="tabular-nums">{plan.risk_amount !== null ? fmtPrice(plan.risk_amount, 2) : "—"}</b></div>
                <div className="rounded bg-zinc-950 px-2 py-1.5">Fees est: <b className="tabular-nums">{plan.estimated_fees !== null ? plan.estimated_fees.toFixed(2) : "—"}</b></div>
                <div className="rounded bg-zinc-950 px-2 py-1.5">Net R @TP1: <b className="text-emerald-400 tabular-nums">{plan.net_r_tp1?.toFixed(2)}</b></div>
                <div className="rounded bg-zinc-950 px-2 py-1.5">Net R @SL: <b className="text-red-400 tabular-nums">{plan.net_r_sl?.toFixed(2)}</b></div>
              </div>
              {plan.partial_plan?.length ? (
                <ul className="mt-1.5 space-y-0.5">
                  {plan.partial_plan.map((p, i) => (
                    <li key={i} className="text-[10px] text-zinc-500">• {p}</li>
                  ))}
                </ul>
              ) : null}
              {plan.problems?.length ? (
                <div className="mt-1.5 rounded border border-red-500/30 bg-red-500/10 px-2 py-1 text-[10px] text-red-300">
                  {plan.problems.join(" · ")}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* user actions */}
          <div>
            <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-zinc-500">Your decision (paper tracking)</div>
            <div className="flex gap-2">
              <button
                className={`flex-1 rounded-lg border px-3 py-2 text-xs font-semibold ${sig.user_outcome === "taken" ? "border-emerald-500 bg-emerald-500/20 text-emerald-300" : "border-zinc-700 text-zinc-300"}`}
                onClick={() => outcome.mutate("taken")}
              >
                Taken
              </button>
              <button
                className={`flex-1 rounded-lg border px-3 py-2 text-xs font-semibold ${sig.user_outcome === "skipped" ? "border-amber-500 bg-amber-500/20 text-amber-300" : "border-zinc-700 text-zinc-300"}`}
                onClick={() => outcome.mutate("skipped")}
              >
                Skipped
              </button>
            </div>
            <div className="mt-2 flex gap-2">
              <input
                className="flex-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-200 outline-none focus:border-emerald-500/60"
                placeholder="Trade notes…"
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
              />
              <button
                className="rounded-lg bg-zinc-800 px-3 py-2 text-xs font-semibold text-zinc-200"
                onClick={() => notes.mutate(noteDraft)}
              >
                Save
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function SignalsView() {
  const settingsTf = useUi((s) => s.settings?.timeframe);
  const [filter, setFilter] = useState<string>("active");
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api.signals(60), refetchInterval: 20000 });

  const all = signals.data?.signals ?? [];
  const filtered = all.filter((s) => {
    if (filter === "active") return !["SETUP_INVALIDATED", "SETUP_EXPIRED", "STOP_LOSS_HIT", "TARGET_1_HIT_CLOSED", "TARGET_2_HIT"].includes(s.status);
    if (filter === "closed") return ["STOP_LOSS_HIT", "TARGET_1_HIT_CLOSED", "TARGET_2_HIT", "SETUP_EXPIRED", "SETUP_INVALIDATED"].includes(s.status);
    return true;
  });

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        {(["active", "closed", "all"] as const).map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={`rounded-lg border px-3 py-2 text-xs font-semibold capitalize ${
              filter === f ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-300" : "border-zinc-800 text-zinc-400"
            }`}
          >
            {f}
          </button>
        ))}
      </div>

      {signals.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : filtered.length === 0 ? (
        <Section title="Signal Center">
          <p className="py-8 text-center text-sm text-zinc-500">
            No {filter} signals on {settingsTf ?? "15m"} — engines require score ≥ {useUi.getState().settings?.min_score ?? 60} and all mandatory gates.
          </p>
        </Section>
      ) : (
        <div className="space-y-3">
          {filtered.map((s) => (
            <SignalCard key={s.id} sig={s} />
          ))}
        </div>
      )}

      <Section title="How scoring works">
        <p className="text-[11px] leading-relaxed text-zinc-400">
          Every scenario is graded on 10 weighted factors (trend alignment, structure, liquidity, sweep, MSS,
          displacement, retest quality, R:R, regime, data quality) totalling 100 points. Mandatory gates — minimum
          R:R, valid geometry, fresh data, sweep+MSS for reversals, HTF alignment for trend setups — can reject a
          scenario regardless of its score.
        </p>
      </Section>
    </div>
  );
}
