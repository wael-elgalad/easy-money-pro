# Easy Money Pro — API Design

Base URL (sandbox): same origin, engine routed via `?XTransformPort=3010`.
Direct deployment: `http://<engine-host>:3010`. Interactive docs: `/docs` (OpenAPI).

Auth: optional `X-API-Key` header on mutating endpoints when `API_KEY` is set.

## Health & instrument

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | status, provider, symbol, ws_connected, data_age, live price |
| GET | `/api/instrument` | verified specs: tick size, qty step, min/max qty, min notional, product type, trading status, fee rates + source |

## Market

| Method | Path | Description |
|---|---|---|
| GET | `/api/market/state` | provider, price, bid/ask, change24h, ws_connected, stale flag |
| GET | `/api/market/klines?tf=15m&limit=200` | closed candles (time-ordered) |

## Analysis

| Method | Path | Description |
|---|---|---|
| GET | `/api/analysis` | regime (ADX/ATR/percentile + notes), structure (trend, BOS/CHoCH/MSS events, swings), liquidity (levels, sweeps, PDH/PDL), HTF trend, rejected scenarios, live reversal scenarios |

## Signals

| Method | Path | Description |
|---|---|---|
| GET | `/api/signals?status=&limit=60` | full signal rows incl. score breakdown, gates, reasons, lifecycle |
| GET | `/api/signals/latest` | most recent non-invalidated signal |
| POST | `/api/signals/{id}/notes` | `{notes}` — user notes |
| POST | `/api/signals/{id}/outcome` | `{outcome: taken|skipped|closed_manual, notes?}` — explicit user decision (never trades) |

## Journal & analytics

| Method | Path | Description |
|---|---|---|
| GET | `/api/journal` | all tracked scenarios with P/L and user fields |
| GET | `/api/analytics` | performance metrics computed from tracked signals (same metric set as backtest) |

## Backtesting

| Method | Path | Description |
|---|---|---|
| POST | `/api/backtest/run` | body: `{timeframe, bars≤5000, equity, risk_percent, min_rr, min_score, taker_fee_rate, slippage_ticks}` → full report + walk-forward; runs in a worker thread; persisted to `backtest_runs` |
| GET | `/api/backtest/runs` | previous runs (summary) |
| GET | `/api/backtest/runs/{id}` | full report of one run |

## Settings

| Method | Path | Description |
|---|---|---|
| GET | `/api/settings` | timeframe, risk_percent, equity, min_rr, min_score, alerts, strategies, display, demo_mode |
| PUT | `/api/settings` | partial update (validated: risk% ≤ 5) |

## Notifications

| Method | Path | Description |
|---|---|---|
| GET | `/api/notifications?limit=50` | latest alerts |
| POST | `/api/notifications/mark-read` | `{ids: []}` or empty = all |

## WebSocket

`WS /ws` — one-way push; client may send `"ping"` frames.

Message types:
- `hello` — initial snapshot `{state: MarketState}`
- `ticker` — `{price, bid, ask, change_pct_24h, ts}` (live quote updates)
- `candle_closed` — `{symbol, timeframe, candle, trend, regime}` on every closed bar
- `notification` — alert object (same shape as REST)

The frontend hook (`src/lib/easymoney/ws.ts`) falls back to REST polling automatically if the socket cannot connect, and the UI labels the mode honestly (`live` vs `polling` vs `offline`). Stale data is never presented as live.
