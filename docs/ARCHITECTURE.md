# Easy Money Pro — Architecture

## 1. Overview

```
┌───────────────────────────── Browser (PWA) ─────────────────────────────┐
│  Next.js 16 app (React 19 + TS + Tailwind 4 + Zustand + TanStack Query) │
│  Mobile-first shell: Dashboard · Signals · Chart · Journal · Analytics  │
│  lightweight-charts candlestick view + live WebSocket hook              │
└───────────────▲───────────────────────────────────▲─────────────────────┘
                │ REST /api/* + WS /ws               │
                │ via gateway (XTransformPort=3010)  │
┌───────────────┴───────────────────────────────────┴─────────────────────┐
│                 FastAPI Trading Engine (port 3010)                      │
│                                                                         │
│  Providers (pluggable)      Market layer            Orchestrator       │
│  ├─ BybitProvider ◄──────── MarketFeed ──────────► Signal Orchestrator  │
│  │   v5 REST + WS           (REST backfill,         state machine,     │
│  └─ OkxProvider             WS upstream,            persistence,       │
│      (gold fallback)        reconnect,              notifications      │
│                             gap repair,             │                  │
│                             staleness)              ▼                  │
│  Engines (pure python, incremental, no-lookahead): SQLAlchemy models    │
│  indicators → regime → structure → liquidity → trend/reversal           │
│  → scoring → risk → backtest → analytics            signals / notes /   │
│                                                     backtest_runs       │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │
                          PostgreSQL 16 (prod) / SQLite (dev)
                          + upstream exchange WS/REST (public data)
```

## 2. Market data pipeline

1. **Provider resolution** (`providers/manager.py`): `MARKET_DATA_PROVIDER=auto` probes Bybit `/v5/market/time`; on failure falls back to OKX (XAUT-USDT spot — 1 token = 1 troy oz gold). The active provider + a human-readable note are surfaced to the UI; the app never pretends it is using Bybit when it is not.
2. **Instrument verification**: specs (tick size, qty step, min qty, max qty, min notional, product type, trading status) are fetched from the exchange API at startup and exposed via `GET /api/instrument`. Nothing is assumed.
3. **CandleStore** (`market/store.py`): per `(symbol, timeframe)` deques; upsert dedup by open-time; gap detection between consecutive closed candles; only **closed** candles are delivered to engines (one notification per closed bar — no repainting).
4. **MarketFeed** (`market/feed.py`): REST backfill (300 bars/timeframe), upstream WebSocket with exponential-backoff reconnect, provider keep-alive pings, REST gap repair after reconnect, 60s ticker refresh, and a REST polling fallback mode when WS is disabled.

## 3. Engine definitions (mathematical)

All engines are **incremental** — they consume one closed candle at a time, so backtest and live see identical behavior.

### Regime (`engines/regime.py`)
- ADX/DI: Wilder (period 14). ATR% = ATR/price. Volatility percentile over last 100 ATR values.
- Labels: `HIGH_VOLATILITY` (ATR pctl ≥ 90) › `LOW_VOLATILITY` (pctl ≤ 10 ∧ ADX < 25) › `TRENDING` (ADX ≥ 25) › `RANGING` (ADX < 20) › `TRANSITION`.

### Structure (`engines/structure.py`)
- **Pivot high at i**: `high[i] > highs[i-2..i-1]` and `> highs[i+1..i+2]`. **Known only at index i+2** (lookahead-proof; enforced by a pivot cursor that never reads `t+1`).
- Labels: consecutive same-kind pivots compared strictly → HH/HL/LH/LL.
- **Break**: `close[t]` beyond the last confirmed swing level (wick-only touches never break).
- **BOS**: break in current trend direction (continuation). **CHoCH**: first break against the current trend (trend flips).
- **MSS**: break backed by displacement — candle body ≥ 1.0×ATR AND close clears the level by ≥ 0.1×ATR. Only a strong break flips `range → up/down`.

### Liquidity (`engines/liquidity.py`)
- EQH/EQL: two confirmed swing extremes within `max(3×tick, 0.05%×price)`.
- Levels: EQH/EQL clusters, prominent swing high/low, PDH/PDL (UTC days), session highs/lows (Asia 00-07, London 07-12, NY 12-21 UTC).
- **Sweep of a buy-side level** at t: `high[t] > level ∧ close[t] < level` (bearish implication); sell-side mirror (bullish implication).

### Trend engine (`engines/trend.py`)
HTF structure trend (map: 15m→4h, 1h→1d…) must agree → displacement-backed BOS/CHoCH on LTF after a confirmed pullback swing → entry zone = broken level ±0.25 ATR; SL beyond pullback swing ±0.3 ATR; TP 1.5R/2.5R; requires RR ≥ min.

### Reversal engine (`engines/reversal.py`) — the product's 10 steps
1. Key liquidity level from the ladder.
2. Sweep event recorded.
3. Reclaim close (close back beyond the level).
4. `WATCH` scenario created (dedup: same direction within 0.1×ATR merges).
5. MSS/CHoCH in the reversal direction.
6. Displacement must back the MSS.
7. Retest zone = swept level ±0.25 ATR.
8. Entry confirmation: candle touches the zone and closes with rejection.
9. Levels: SL beyond sweep extreme ∓0.3 ATR; TP 1.5R/2.5R; zone RR must stay ≥ min.
10. Invalidation: close beyond sweep extreme · opposite MSS · timeout (24 bars) · price reached TP2 without retesting.

**Late-entry policy (per spec):** price far from the sweep point does NOT auto-reject the scenario — it stays alive waiting for a valid retest. Only when no valid entry can remain (price hit TP2 without any retest) is it invalidated.

### Scoring (`engines/scoring.py`) — 100 points, configurable
| Factor | Weight |
|---|---|
| Trend alignment | 12 |
| Market structure | 13 |
| Liquidity | 8 |
| Sweep | 13 |
| MSS | 13 |
| Displacement | 9 |
| Retest quality | 9 |
| Risk/Reward | 12 |
| Market regime | 5 |
| Data quality | 6 |

**Mandatory gates (hard rejects regardless of score):** G1 data sufficiency (≥60 LTF / ≥30 HTF candles) · G2 freshness (age ≤ 5×tf) · G3 valid geometry (stop ≥ max(0.2×ATR, 3×tick), correct sides) · G4 RR ≥ min · G5 reversal needs sweep+MSS · G6 trend needs HTF alignment.
Accept = all gates ∧ score ≥ min_score (60 default). Accept reasons, reject reasons, and per-factor notes are stored and shown in the UI.

### Risk engine (`engines/risk.py`)
```
Risk Amount   = Equity × Risk%            (default 0.5% — conservative)
Loss per Unit = |Entry − SL| × ContractMultiplier   (verified from API specs)
Position Size = Risk Amount ÷ Loss per Unit         → rounded DOWN to qty step
```
Validations: SL side/distance, qty ≥ min, notional ≥ min notional, notional ≤ equity×leverage cap (1× spot / 3× perp default). Fees estimated on entry + weighted exits (taker), slippage in ticks; **net R uses the effective risked capital** (when the notional cap trims size). Partial plan: 50% at TP1 → SL to break-even (+fee buffer) → 50% at TP2 or 2×ATR trail.

### Backtester (`engines/backtest.py`)
- Incremental replay, one closed candle at a time; HTF trend at bar t uses only HTF candles closed by t; pivots confirm with their 2-bar delay — identical to live.
- Pending entry = limit in the zone (expiry 24 bars). Fill when price trades into the zone.
- **Same-bar SL & TP ambiguity** → 1m sub-candles resolve ordering when provided; otherwise conservative **stop-first** (product spec).
- Fees: taker entry/stop/trail exits (+slippage), maker TP exits. Partial TP / break-even / ATR-trail supported.
- Metrics: net R & quote, PF, win rate, max DD on cumulative-R curve, avg R, expectancy, consecutive losses, long/short, trend/reversal, monthly.
- **Walk-forward**: sequential folds; a tiny 2×2 grid (min_rr, min_score) is selected on IS by expectancy and validated on OS; OS trades aggregate into the honest out-of-sample section.

## 4. Signal state machine

```
NO_SETUP (implicit)
   │ candidate passes gates + score
   ▼
SETUP_DETECTED ──► WATCH ──► MSS_CONFIRMED ──► WAITING_FOR_RETEST ──► ENTRY_READY
   (reversal: watch created at sweep+reclaim)                              │
                                                                           │ price touches zone
                                                                           ▼
TARGET_2_HIT ◄── TARGET_1_HIT ◄── SIGNAL_ACTIVE
   (50% booked, SL→BE)        │
                              ▼
                        STOP_LOSS_HIT

any pre-active state ──► SETUP_EXPIRED (TTL) ── or ── SETUP_INVALIDATED (engine rules)
```
- Every transition appends to `status_history` and persists.
- Dedup: unique `scenario_key` (DB constraint + in-memory map) — one row per scenario, mirrored as the engine evolves it.
- Tracking (SIGNAL_ACTIVE → terminal) books partial exits exactly like the backtest's plan, so Journal/Analytics match simulation semantics.

## 5. Notifications

- Persisted (`notifications` table) + broadcast over `/ws` + optional webhook.
- Kinds: REVERSAL_WATCH · MSS_CONFIRMED · RETEST · ENTRY_READY · SIGNAL_ACTIVE · TARGET_1_HIT · TARGET_2_HIT · STOP_LOSS_HIT · SIGNAL_INVALIDATED · SETUP_EXPIRED.
- **Server-side push while the app is closed** requires VAPID keys (Web Push) — scaffolding included; must be tested on real Android/iOS before claiming support (see docs/ANDROID_BUILD.md). The engine never depends on an open browser tab.

## 6. Security model

- Public market data only — no trading credentials anywhere in v1.
- Frontend never receives secrets; engine secrets come from env only; nothing sensitive is logged.
- Mutating endpoints guarded by optional `X-API-Key`.
- Order placement does not exist in v1 — risk computations are labeled as estimates in the UI.

## 7. Deployment shapes

| Shape | What runs | Notes |
|---|---|---|
| Sandbox (this session) | Next.js :3000 via gateway; engine :3010 via `XTransformPort` | `bun run dev` auto-starts both |
| Single server | reverse proxy → `:3000` (UI) + `:3010` (engine) | any Caddy/Nginx |
| Docker | `docker-compose.yml`: PostgreSQL 16 + engine | UI built & served by your proxy |
