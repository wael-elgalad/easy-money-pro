# Easy Money Pro — Database Schema

Production: PostgreSQL 16 (see `docker-compose.yml`). Development: SQLite via the same SQLAlchemy models. Migrations: Alembic (`mini-services/trading-engine/alembic/versions/0001_initial.py`).

## ER overview

```
app_settings (key PK)          backtest_runs (id PK)
                                   │ params / report JSON
signals (id PK, scenario_key UQ)   │
   │ 1                          │
   └────*── notifications (id PK, signal_id FK-ish index)
```

## signals

The heart of the platform — every detected scenario becomes a row.

| Column | Type | Notes |
|---|---|---|
| id | STRING(36) PK | uuid4 hex |
| scenario_key | STRING(160) UNIQUE | dedup key: `TYPE\|tf\|direction\|anchor\|time` |
| symbol, timeframe | STRING | instrument working context |
| direction | STRING(8) | LONG / SHORT |
| setup_type | STRING(16) | TREND / REVERSAL |
| status | STRING(32) INDEX | state machine (see ARCHITECTURE §4) |
| entry_low, entry_high | FLOAT | entry zone |
| stop_loss, tp1, tp2 | FLOAT | plan levels (tick-rounded) |
| risk_reward | FLOAT | plan RR |
| invalidation_level | FLOAT | structural invalidation (sweep extreme) |
| score | FLOAT | 0-100 |
| score_breakdown | JSON | 10 components + gates + risk_plan (size/notional/fees/net R) |
| gates | JSON | mandatory gate results at creation |
| reasons | JSON | accept reasons + transition notes |
| rejection_reasons | JSON | why a scenario was rejected/invalidated |
| status_history | JSON | `[{status, time, note}]` — full lifecycle |
| sweep_level, mss_level | FLOAT | reversal anchors |
| created_at / updated_at / expiry_at | TIMESTAMPTZ | TTL = expiry_bars |
| tp1_hit_at / sl_hit_at / closed_at | TIMESTAMPTZ | tracking milestones |
| pnl_r, pnl_quote | FLOAT | realised R / P&L (partial-exit aware) |
| max_favorable_r | FLOAT | reserved for MFE tracking |
| user_notes | TEXT | user journal notes |
| user_outcome | STRING(24) | taken / skipped / closed_manual (explicit user action) |

Indexes: `status`, `(symbol, timeframe)`; unique on `scenario_key`.

## notifications

| Column | Type |
|---|---|
| id | STRING(36) PK |
| kind | STRING(40) — REVERSAL_WATCH, MSS_CONFIRMED, ENTRY_READY, TARGET_1_HIT, TARGET_2_HIT, STOP_LOSS_HIT, SIGNAL_INVALIDATED, SETUP_EXPIRED… |
| severity | STRING(12) — info / success / warning / danger |
| title, body | STRING/TEXT |
| signal_id | STRING(36) INDEX |
| symbol | STRING(32) |
| read | BOOLEAN |
| created_at | TIMESTAMPTZ |

## app_settings

Single-row-per-key JSON store: `key="user"` holds timeframe, risk_percent, account_equity, min_rr, min_score, alerts{}, strategies{}, display{}, demo_mode.

## backtest_runs

| Column | Type |
|---|---|
| id | STRING(36) PK |
| symbol, timeframe | STRING |
| params | JSON (bars, equity, risk%, min_rr, fees…) |
| report | JSON (full metrics + walk-forward + no_lookahead guarantees) |
| bars | INTEGER |
| created_at | TIMESTAMPTZ |

## Migration notes

- Engine startup also runs `Base.metadata.create_all` as a safety net; Alembic is the canonical path (`alembic upgrade head`).
- Switching dev→prod is a single env var: `EMP_DATABASE_URL=postgresql+psycopg://…` (named `EMP_DATABASE_URL` to avoid colliding with the Next.js template's `DATABASE_URL` in shared environments).
