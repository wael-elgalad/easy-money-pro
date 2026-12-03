"use client";
// Trade Journal — every tracked scenario with outcome, P/L and notes.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { fmtPrice, fmtR, timeAgo } from "@/lib/easymoney/store";
import { DirectionBadge, Section, Skeleton, StatusChip } from "./bits";

export function JournalView() {
  const journal = useQuery({ queryKey: ["journal"], queryFn: api.journal, refetchInterval: 20000 });
  const rows = journal.data?.journal ?? [];
  const closed = rows.filter((r) => r.pnl_r !== null);

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        {[
          { label: "Tracked", value: rows.length },
          { label: "Closed", value: closed.length },
          { label: "Net R", value: fmtR(closed.reduce((a, r) => a + (r.pnl_r ?? 0), 0)) },
        ].map((m) => (
          <div key={m.label} className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3 text-center">
            <div className="text-[10px] uppercase tracking-wider text-zinc-500">{m.label}</div>
            <div className="mt-1 text-base font-bold tabular-nums text-zinc-100">{m.value}</div>
          </div>
        ))}
      </div>

      {journal.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : rows.length === 0 ? (
        <Section title="Trade Journal">
          <p className="py-8 text-center text-sm text-zinc-500">
            Journal is empty — scenarios appear here as soon as the engines detect them.
          </p>
        </Section>
      ) : (
        <div className="space-y-2" data-testid="journal-list">
          {rows.map((r) => (
            <div key={r.id} className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-3">
              <div className="flex items-center justify-between">
                <div className="flex flex-wrap items-center gap-1.5">
                  <DirectionBadge direction={r.direction} />
                  <StatusChip status={r.status} />
                  <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] font-semibold text-zinc-300">{r.setup_type}</span>
                  <span className="text-[10px] text-zinc-500">{r.timeframe} · {timeAgo(r.created_at)}</span>
                </div>
                <div className="text-right">
                  <div className={`text-sm font-bold tabular-nums ${(r.pnl_r ?? 0) > 0 ? "text-emerald-400" : (r.pnl_r ?? 0) < 0 ? "text-red-400" : "text-zinc-300"}`}>
                    {r.pnl_r !== null ? fmtR(r.pnl_r) : "—"}
                  </div>
                  {r.pnl_quote !== null && (
                    <div className="text-[10px] tabular-nums text-zinc-500">{r.pnl_quote >= 0 ? "+" : ""}{r.pnl_quote.toFixed(2)} USDT</div>
                  )}
                </div>
              </div>
              <div className="mt-2 grid grid-cols-4 gap-1.5 text-center text-[10px]">
                <div className="rounded bg-zinc-950 py-1">
                  <span className="text-zinc-500">Zone </span>
                  <span className="tabular-nums text-zinc-300">{fmtPrice(r.entry_low, 1)}–{fmtPrice(r.entry_high, 1)}</span>
                </div>
                <div className="rounded bg-zinc-950 py-1">
                  <span className="text-zinc-500">SL </span>
                  <span className="tabular-nums text-red-400">{fmtPrice(r.stop_loss, 1)}</span>
                </div>
                <div className="rounded bg-zinc-950 py-1">
                  <span className="text-zinc-500">Score </span>
                  <span className="tabular-nums text-zinc-300">{r.score.toFixed(0)}</span>
                </div>
                <div className="rounded bg-zinc-950 py-1">
                  <span className="text-zinc-500">R:R </span>
                  <span className="tabular-nums text-zinc-300">{r.risk_reward?.toFixed(2) ?? "—"}</span>
                </div>
              </div>
              {r.user_notes ? (
                <p className="mt-2 rounded bg-zinc-950 px-2 py-1.5 text-[11px] italic text-zinc-400">📝 {r.user_notes}</p>
              ) : null}
              {r.user_outcome ? (
                <div className="mt-1.5 text-[10px] text-zinc-500">Your decision: <b className={r.user_outcome === "taken" ? "text-emerald-400" : "text-amber-400"}>{r.user_outcome.toUpperCase()}</b></div>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
