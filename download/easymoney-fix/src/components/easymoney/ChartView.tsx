"use client";
// Market Chart — candlesticks + structure/liquidity/signal price lines.
// TradingView Lightweight Charts (touch pinch-zoom + pan built in).
import { useEffect, useMemo, useRef, useState } from "react";
import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/easymoney/api";
import { useUi } from "@/lib/easymoney/store";
import type { Candle, Signal } from "@/lib/easymoney/types";

const TFS = ["1m", "5m", "15m", "1h", "4h", "1d"] as const;

// engine timeframe -> TradingView interval code
const TV_INTERVAL: Record<string, string> = { "1m": "1", "5m": "5", "15m": "15", "1h": "60", "4h": "240", "1d": "D" };

export function ChartView() {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const settingsTf = useUi((s) => s.settings?.timeframe);
  // derived timeframe: user selection wins over the settings default
  const [tfOverride, setTfOverride] = useState<string | null>(null);
  const tf = tfOverride ?? settingsTf ?? "15m";
  // chart source: the engine's own chart (with signal overlays) or the official
  // TradingView live widget streaming BYBIT:XAUUSDT.P client-side
  const [source, setSource] = useState<"engine" | "tv">("engine");

  const klines = useQuery({
    queryKey: ["klines", tf],
    queryFn: () => api.klines(tf, 300),
    refetchInterval: 30000,
  });
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api.signals(20), refetchInterval: 30000 });
  const analysis = useQuery({ queryKey: ["analysis"], queryFn: api.analysis, refetchInterval: 30000 });

  // chart init (once)
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = createChart(el, {
      layout: { background: { type: ColorType.Solid, color: "#09090b" }, textColor: "#a1a1aa", fontSize: 11 },
      grid: { vertLines: { color: "#18181b" }, horzLines: { color: "#18181b" } },
      rightPriceScale: { borderColor: "#27272a" },
      timeScale: { borderColor: "#27272a", timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
      autoSize: true,
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: true },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: "#10b981",
      downColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
      borderVisible: false,
    });
    chartRef.current = chart;
    seriesRef.current = series;
    markersRef.current = createSeriesMarkers(series, []);
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, []);

  // data feed
  useEffect(() => {
    const series = seriesRef.current;
    const chart = chartRef.current;
    if (!series || !chart) return;
    const data = (klines.data?.candles ?? [])
      .filter((c: Candle) => c.closed)
      .map((c: Candle) => ({
        time: (c.t / 1000) as Time,
        open: c.o,
        high: c.h,
        low: c.l,
        close: c.c,
      }));
    series.setData(data);
    chart.timeScale().fitContent();
  }, [klines.data, tf]);

  // price lines for the most relevant ACTIVE signal + key liquidity
  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;

    const active: Signal | undefined = (signals.data?.signals ?? []).find((s) =>
      ["ENTRY_READY", "SIGNAL_ACTIVE", "TARGET_1_HIT", "MSS_CONFIRMED", "WATCH"].includes(s.status),
    );
    const lines: { price: number; color: string; title: string; style: LineStyle }[] = [];
    if (active) {
      const long = active.direction === "LONG";
      if (active.entry_high !== null) lines.push({ price: active.entry_high, color: "#60a5fa", title: "Entry▲", style: LineStyle.Solid });
      if (active.entry_low !== null) lines.push({ price: active.entry_low, color: "#60a5fa", title: "Entry▼", style: LineStyle.Solid });
      if (active.stop_loss !== null) lines.push({ price: active.stop_loss, color: "#f87171", title: "SL", style: LineStyle.Dashed });
      if (active.tp1 !== null) lines.push({ price: active.tp1, color: "#34d399", title: "TP1", style: LineStyle.Dashed });
      if (active.tp2 !== null) lines.push({ price: active.tp2, color: "#34d399", title: "TP2", style: LineStyle.Dotted });
      void long;
    }
    const liq = analysis.data?.liquidity;
    if (liq?.prev_day_high) lines.push({ price: liq.prev_day_high, color: "#a78bfa", title: "PDH", style: LineStyle.LargeDashed });
    if (liq?.prev_day_low) lines.push({ price: liq.prev_day_low, color: "#a78bfa", title: "PDL", style: LineStyle.LargeDashed });

    const created = lines.map((l) =>
      series.createPriceLine({ price: l.price, color: l.color, lineWidth: 1, lineStyle: l.style, title: l.title }),
    );

    // structure event markers on the recent window
    const events = analysis.data?.structure?.events ?? [];
    const candles = klines.data?.candles ?? [];
    const timeByIndex = new Map<number, number>();
    candles.forEach((c, i) => timeByIndex.set(i, c.t));
    const markers: SeriesMarker<Time>[] = [];
    for (const e of events) {
      const t = timeByIndex.get(e.index);
      if (!t) continue;
      markers.push({
        time: (t / 1000) as Time,
        position: e.direction === "bullish" ? "belowBar" : "aboveBar",
        color: e.direction === "bullish" ? "#10b981" : "#ef4444",
        shape: e.direction === "bullish" ? "arrowUp" : "arrowDown",
        text: e.is_mss ? "MSS" : e.kind,
      });
    }
    markersRef.current?.setMarkers(markers);

    return () => {
      created.forEach((pl) => {
        try { series.removePriceLine(pl); } catch { /* noop */ }
      });
    };
  }, [signals.data, analysis.data, klines.data, tf]);

  const last = useMemo(() => {
    const cs = klines.data?.candles ?? [];
    return cs.length ? cs[cs.length - 1] : null;
  }, [klines.data]);

  // official Advanced Chart widget embed — TradingView streams the Bybit
  // perpetual contract straight to the browser (unaffected by server-side
  // network blocks on the exchange itself)
  const tvUrl = useMemo(() => {
    const params = new URLSearchParams({
      symbol: "BYBIT:XAUUSDT.P",
      interval: TV_INTERVAL[tf] ?? "15",
      theme: "dark",
      style: "1",
      timezone: "Etc/UTC",
      locale: "en",
      toolbarbg: "09090b",
      withdateranges: "1",
      hideideas: "1",
      hidesidetoolbar: "0",
      utm_source: "easymoney-pro",
    });
    return `https://s.tradingview.com/widgetembed/?${params.toString()}`;
  }, [tf]);

  return (
    <div className="space-y-3">
      <div className="flex gap-1.5">
        <button
          onClick={() => setSource("engine")}
          className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
            source === "engine" ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/50" : "bg-zinc-900 text-zinc-400"
          }`}
        >
          Engine signals
        </button>
        <button
          onClick={() => setSource("tv")}
          className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
            source === "tv" ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/50" : "bg-zinc-900 text-zinc-400"
          }`}
        >
          TradingView live
        </button>
      </div>

      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {TFS.map((t) => (
          <button
            key={t}
            onClick={() => setTfOverride(t)}
            className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-bold ${
              tf === t ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/50" : "bg-zinc-900 text-zinc-400"
            }`}
          >
            {t.toUpperCase()}
          </button>
        ))}
      </div>

      {/*
        Both panes stay MOUNTED and are toggled via CSS only. Unmounting the
        engine chart's container while the chart-init effect ([] deps) does not
        re-run leaves lightweight-charts painting into a detached element and
        throws "Object is disposed" (fancy-canvas) — hiding instead keeps the
        chart lifecycle intact. Side benefit: the TV widget keeps its state.
      */}
      <div className={source === "engine" ? "rounded-2xl border border-zinc-800 bg-zinc-950 p-1" : "hidden"}>
        <div ref={containerRef} className="h-[380px] w-full" data-testid="chart-container" />
      </div>
      <div className={source === "tv" ? "rounded-2xl border border-zinc-800 bg-zinc-950 p-1" : "hidden"}>
        <iframe
          key={tvUrl}
          title="TradingView — BYBIT:XAUUSDT.P live chart"
          src={tvUrl}
          className="h-[380px] w-full rounded-xl"
          style={{ border: 0 }}
          allowFullScreen
          data-testid="tv-widget"
        />
        <p className="px-2 py-1.5 text-[10px] text-zinc-500">
          Live chart rendered by TradingView (BYBIT:XAUUSDT.P — Bybit perpetual) in your browser.
          Engine signals keep using the engine&apos;s own verified feed.
        </p>
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 px-1 text-[10px] text-zinc-500">
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-sky-400" />Entry zone</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-red-400" />Stop loss</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-emerald-400" />Take profit</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-violet-400" />Prev day H/L</span>
        <span>▲▼ arrows = BOS / CHoCH / MSS events</span>
        {last ? <span className="text-zinc-400">last close {last.c.toLocaleString("en-US")}</span> : null}
      </div>
    </div>
  );
}
