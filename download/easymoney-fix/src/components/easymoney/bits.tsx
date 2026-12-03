"use client";
import { cn } from "@/lib/utils";

export function StatusChip({ status, className }: { status: string; className?: string }) {
  const map: Record<string, string> = {
    SETUP_DETECTED: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    WATCH: "bg-sky-500/15 text-sky-400 border-sky-500/30",
    MSS_CONFIRMED: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
    WAITING_FOR_RETEST: "bg-violet-500/15 text-violet-300 border-violet-500/30",
    ENTRY_READY: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
    SIGNAL_ACTIVE: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
    TARGET_1_HIT: "bg-emerald-500/25 text-emerald-300 border-emerald-500/50",
    TARGET_2_HIT: "bg-emerald-500/35 text-emerald-200 border-emerald-400/60",
    STOP_LOSS_HIT: "bg-red-500/15 text-red-400 border-red-500/30",
    TARGET_1_HIT_CLOSED: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    SETUP_EXPIRED: "bg-zinc-500/15 text-zinc-400 border-zinc-500/30",
    SETUP_INVALIDATED: "bg-zinc-600/20 text-zinc-400 border-zinc-600/40",
  };
  const label = status.replaceAll("_", " ");
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold tracking-wide",
        map[status] ?? "bg-zinc-500/15 text-zinc-300 border-zinc-500/30",
        className,
      )}
    >
      {label}
    </span>
  );
}

export function DirectionBadge({ direction, className }: { direction: string; className?: string }) {
  const long = direction === "LONG";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-bold",
        long ? "bg-emerald-500/15 text-emerald-400" : "bg-red-500/15 text-red-400",
        className,
      )}
    >
      {long ? "▲ BUY / LONG" : "▼ SELL / SHORT"}
    </span>
  );
}

export function MetricCard({
  label,
  value,
  sub,
  tone = "default",
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "good" | "bad" | "warn";
}) {
  const toneCls = {
    default: "text-zinc-100",
    good: "text-emerald-400",
    bad: "text-red-400",
    warn: "text-amber-400",
  }[tone];
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">{label}</div>
      <div className={cn("mt-1 text-lg font-bold tabular-nums", toneCls)}>{value}</div>
      {sub ? <div className="mt-0.5 text-[10px] text-zinc-500">{sub}</div> : null}
    </div>
  );
}

export function ScoreRing({ score, size = 64 }: { score: number; size?: number }) {
  const pct = Math.max(0, Math.min(100, score));
  const color = pct >= 70 ? "#34d399" : pct >= 55 ? "#fbbf24" : "#f87171";
  return (
    <div
      className="relative grid place-items-center rounded-full"
      style={{
        width: size,
        height: size,
        background: `conic-gradient(${color} ${pct * 3.6}deg, #27272a 0deg)`,
      }}
    >
      <div
        className="grid place-items-center rounded-full bg-zinc-950"
        style={{ width: size - 10, height: size - 10 }}
      >
        <span className="text-sm font-bold tabular-nums" style={{ color }}>
          {Math.round(pct)}
        </span>
      </div>
    </div>
  );
}

export function Section({ title, right, children, className }: { title: string; right?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-2xl border border-zinc-800 bg-zinc-950/80", className)}>
      <header className="flex items-center justify-between border-b border-zinc-800/80 px-4 py-2.5">
        <h2 className="text-xs font-bold uppercase tracking-wider text-zinc-400">{title}</h2>
        {right}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-zinc-800/60", className)} />;
}
