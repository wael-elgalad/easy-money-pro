"use client";
// Easy Money Pro — mobile-first app shell (dark trading interface).
import { useState } from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Bell, CandlestickChart, Home, ListOrdered, Settings as SettingsIcon, Zap } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/easymoney/api";
import { useLiveMarket } from "@/lib/easymoney/ws";
import { useUi, type ViewKey } from "@/lib/easymoney/store";
import { DashboardView } from "./DashboardView";
import { SignalsView } from "./SignalsView";
import { ChartView } from "./ChartView";
import { JournalView } from "./JournalView";
import { AnalyticsView } from "./AnalyticsView";
import { SettingsView } from "./SettingsView";
import type { Notification } from "@/lib/easymoney/types";

const NAV: { key: ViewKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "dashboard", label: "Home", icon: Home },
  { key: "signals", label: "Signals", icon: Zap },
  { key: "chart", label: "Chart", icon: CandlestickChart },
  { key: "journal", label: "Journal", icon: ListOrdered },
  { key: "analytics", label: "Analytics", icon: BarChart3 },
];

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const notifQuery = useQuery({
    queryKey: ["notifications"],
    queryFn: api.notifications,
    refetchInterval: 15000,
  });
  const items: Notification[] = (notifQuery.data?.notifications ?? []).slice(0, 30);
  const unread = items.filter((n) => !n.read).length;
  const markAll = () =>
    api
      .markNotificationsRead()
      .then(() => qc.invalidateQueries({ queryKey: ["notifications"] }))
      .catch(() => {});
  const sevCls: Record<string, string> = {
    info: "border-sky-500/40 text-sky-300",
    success: "border-emerald-500/40 text-emerald-300",
    warning: "border-amber-500/40 text-amber-300",
    danger: "border-red-500/40 text-red-300",
  };
  return (
    <div className="relative">
      <button
        aria-label="Notifications"
        className="relative grid h-9 w-9 place-items-center rounded-lg bg-zinc-900 text-zinc-300"
        onClick={() => setOpen((v) => !v)}
        data-testid="notification-bell"
      >
        <Bell className="h-4.5 w-4.5" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-emerald-500 px-1 text-[9px] font-bold text-zinc-950">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 top-11 z-50 max-h-[420px] w-[320px] overflow-y-auto rounded-xl border border-zinc-800 bg-zinc-950 shadow-2xl">
          <div className="flex items-center justify-between border-b border-zinc-800 px-3 py-2">
            <span className="text-xs font-bold text-zinc-300">Alerts</span>
            <button className="text-[10px] font-semibold text-emerald-400" onClick={markAll}>Mark all read</button>
          </div>
          {items.length === 0 ? (
            <p className="px-3 py-6 text-center text-xs text-zinc-500">No alerts yet.</p>
          ) : (
            items.map((n) => (
              <div key={n.id} className={cn("border-b border-zinc-900 px-3 py-2", !n.read && "bg-zinc-900/60")}>
                <div className={cn("rounded-md border px-2 py-1.5", sevCls[n.severity] ?? "border-zinc-700 text-zinc-300")}>
                  <div className="text-[11px] font-bold">{n.title}</div>
                  <div className="text-[10px] opacity-80">{n.body}</div>
                  <div className="mt-0.5 text-[9px] opacity-60">{new Date(n.created_at).toLocaleTimeString()}</div>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function Shell() {
  const view = useUi((s) => s.view);
  const setView = useUi((s) => s.setView);
  const { conn, state } = useLiveMarket();

  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-lg flex-col bg-zinc-950 text-zinc-100">
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-zinc-800 bg-zinc-950/95 px-4 py-3 backdrop-blur">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="grid h-8 w-8 place-items-center rounded-lg bg-emerald-500 text-zinc-950">
              <Zap className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-sm font-black leading-tight tracking-tight">EASY MONEY PRO</h1>
              <p className="text-[10px] leading-tight text-zinc-500">
                AI Trading Signals · {state?.symbol ?? "…"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "rounded-full px-2 py-1 text-[9px] font-bold uppercase",
                conn === "live" ? "bg-emerald-500/15 text-emerald-400" : conn === "polling" ? "bg-amber-500/15 text-amber-400" : conn === "offline" ? "bg-red-500/15 text-red-400" : "bg-zinc-800 text-zinc-400",
              )}
              data-testid="conn-state"
            >
              {conn}
            </span>
            <NotificationBell />
            <button
              aria-label="Settings"
              onClick={() => setView("settings")}
              className={cn(
                "grid h-9 w-9 place-items-center rounded-lg",
                view === "settings" ? "bg-emerald-500/20 text-emerald-300" : "bg-zinc-900 text-zinc-300",
              )}
            >
              <SettingsIcon className="h-4.5 w-4.5" />
            </button>
          </div>
        </div>
      </header>

      {/* Views */}
      <main className="flex-1 px-3 pb-24 pt-3">
        {view === "dashboard" && <DashboardView conn={conn} live={state} />}
        {view === "signals" && <SignalsView />}
        {view === "chart" && <ChartView />}
        {view === "journal" && <JournalView />}
        {view === "analytics" && <AnalyticsView />}
        {view === "settings" && <SettingsView />}
      </main>

      {/* Bottom navigation (mobile-first, safe-area aware) */}
      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-0 z-40 mx-auto w-full max-w-lg border-t border-zinc-800 bg-zinc-950/95 backdrop-blur"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      >
        <div className="grid grid-cols-5">
          {NAV.map((item) => {
            const Icon = item.icon;
            const active = view === item.key;
            return (
              <button
                key={item.key}
                onClick={() => setView(item.key)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex min-h-[56px] flex-col items-center justify-center gap-0.5 py-1.5",
                  active ? "text-emerald-400" : "text-zinc-500",
                )}
                data-testid={`nav-${item.key}`}
              >
                <Icon className={cn("h-5 w-5", active && "drop-shadow-[0_0_6px_rgba(52,211,153,0.5)]")} />
                <span className="text-[9px] font-bold uppercase tracking-wide">{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}

export function EasyMoneyApp() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 10000 } },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <Shell />
    </QueryClientProvider>
  );
}
