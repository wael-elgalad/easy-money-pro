"""Backtesting Engine — event-driven, incremental, no lookahead.

Anti-bias rules enforced by design:
  - engines are fed candles one-by-one; a signal at bar t can only use data ≤ t
    (swings confirm 2 bars later — exactly like live);
  - HTF trend at bar t uses only HTF candles already closed at t;
  - indicators (ATR/ADX) are causal Wilder series indexed at t;
  - repainting is impossible: closed candles only.

Fill & exit model:
  - candidates are scored with the SAME engine as live (score_candidate):
    mandatory gates G1/G2/G3/G5/G6 plus the window's min_score — G4 (R:R)
    is enforced by the window's own min_rr so the grid can explore it;
  - entry is a limit inside the entry zone → filled when price trades into the
    zone (long: low ≤ zone_high), entry price = zone mid ± slippage;
  - pending orders expire after `expiry_bars`;
  - same-bar SL & TP ambiguity → 1m sub-candles used when provided, otherwise
    the CONSERVATIVE outcome (stop first) — per product spec;
  - fees: taker on entry/stop/trail exits (+slippage), maker on TP limits;
  - partial management: 50% at TP1 → stop to break-even → ATR-trail or TP2.

Walk-forward / out-of-sample:
  - bars are split into sequential folds (IS → OS);
  - a tiny 2×2 grid (min_score, min_rr) is evaluated on IS by expectancy;
  - the chosen combo is applied to the following OS window;
  - OS trades are aggregated into the honest "walk_forward" report section.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from app.config import settings
from app.engines.indicators import adx_series, atr_series, percentile_rank
from app.engines.liquidity import LiquidityState
from app.engines.reversal import ReversalEngine
from app.engines.scoring import score_candidate
from app.engines.structure import StructureState
from app.engines.trend import detect_trend_setup
from app.schemas import Candle, InstrumentSpec, LiquiditySnapshot, RegimeSnapshot, SetupCandidate, StructureSnapshot

TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


@dataclass
class BTParams:
    equity: float = 10000.0
    risk_percent: float = 0.5
    min_rr: float = 1.5
    min_score: float = 55.0
    taker_fee_rate: float = 0.00055
    maker_fee_rate: float = 0.0002
    slippage_ticks: int = 1
    expiry_bars: int = 24


@dataclass
class PendingOrder:
    cand: SetupCandidate
    created_index: int
    entry: float
    sl: float
    tp1: float
    tp2: float
    qty: float
    risk_amount: float


@dataclass
class Position:
    direction: str
    setup_type: str
    entry_time: int
    entry: float
    stop: float
    tp1: float
    tp2: float
    qty: float
    risk_amount: float
    tp1_done: bool = False
    remaining: float = 0.0
    realized_quote: float = 0.0
    fees: float = 0.0
    mfe_r: float = 0.0
    trail: float = 0.0


@dataclass
class Trade:
    direction: str
    setup_type: str
    entry_time: int
    entry: float
    exit_time: int
    exit_price: float
    exit_reason: str
    qty: float
    risk_amount: float
    pnl_quote: float
    pnl_r: float
    fees: float
    mfe_r: float
    bars_held: int


class BacktestEngine:
    def __init__(self, spec: InstrumentSpec, ltf: Sequence[Candle], htf: Sequence[Candle],
                 timeframe: str, params: BTParams):
        self.spec = spec
        self.ltf = list(ltf)
        self.htf = list(htf)
        self.tf = timeframe
        self.p = params
        self.tf_ms = TF_MS[timeframe]
        self.htf_ms = TF_MS.get({"1m": "15m", "5m": "1h", "15m": "4h", "1h": "1d", "4h": "1d", "1d": "1d"}.get(timeframe, "1d"), TF_MS["1d"])

        # causal indicator series (indexed at t; no future data leaks)
        self.atr_s = atr_series(self.ltf, 14)
        self.ltf_di_p, self.ltf_di_m, self.ltf_adx = adx_series(self.ltf, 14)

        # M5: HTF trend is replayed ONCE causally and indexed per LTF bar.
        # The old code rebuilt the HTF structure from scratch on every bar
        # (O(n·n_htf) — 5000 bars were impractically slow).
        self.htf_trends: List[str] = []
        htf_state = StructureState()
        h_a = atr_series(self.htf, 14)
        j = 0
        for c in self.ltf:
            cutoff = c.t + self.tf_ms
            while j < len(self.htf) and self.htf[j].t + self.htf_ms <= cutoff:
                atr_v = h_a[j] if j < len(h_a) and not math.isnan(h_a[j]) else 0.0
                htf_state.process(self.htf, j, atr_v)
                j += 1
            self.htf_trends.append(htf_state.trend)

        # M5: O(1) entry-time → index lookup (was a linear scan per closed trade)
        self._time_idx = {c.t: i for i, c in enumerate(self.ltf)}

    # ------------------------------------------------------------ helpers
    def _regime_at(self, t: int) -> RegimeSnapshot:
        """Causal regime snapshot at bar t from the precomputed series —
        identical math to analyze_regime() but O(1) per bar (M5)."""
        a_s = self.atr_s
        last_atr = a_s[t] if t < len(a_s) and not math.isnan(a_s[t]) else 0.0
        price = self.ltf[t].c
        atr_pct = (last_atr / price * 100) if price else 0.0
        if t + 1 < 33:  # mirrors analyze_regime's insufficient-history branch
            return RegimeSnapshot(
                regime="TRANSITION", adx=0.0, plus_di=0.0, minus_di=0.0, atr=last_atr,
                atr_pct=round(atr_pct, 3), atr_percentile=50.0, trend_direction="none",
                notes=["insufficient history for full regime — treating as transition"],
            )
        hist = [v for v in a_s[max(0, t - 99): t + 1] if not math.isnan(v)]
        atr_percentile = percentile_rank(hist, last_atr) if hist else 50.0
        adx = self.ltf_adx[t] if t < len(self.ltf_adx) and not math.isnan(self.ltf_adx[t]) else 0.0
        p_di = self.ltf_di_p[t] if t < len(self.ltf_di_p) and not math.isnan(self.ltf_di_p[t]) else 0.0
        m_di = self.ltf_di_m[t] if t < len(self.ltf_di_m) and not math.isnan(self.ltf_di_m[t]) else 0.0
        di_dir = "up" if p_di > m_di else ("down" if m_di > p_di else "none")

        if atr_percentile >= 90:
            regime = "HIGH_VOLATILITY"
        elif atr_percentile <= 10 and adx < 25:
            regime = "LOW_VOLATILITY"
        elif adx >= 25:
            regime = "TRENDING"
        elif adx < 20:
            regime = "RANGING"
        else:
            regime = "TRANSITION"
        return RegimeSnapshot(
            regime=regime, adx=round(adx, 2), plus_di=round(p_di, 2), minus_di=round(m_di, 2),
            atr=last_atr, atr_pct=round(atr_pct, 3), atr_percentile=round(atr_percentile, 1),
            trend_direction=di_dir, notes=[],
        )

    def _score_at(self, t: int, cand: SetupCandidate, structure: StructureState,
                  liquidity: LiquidityState, htf_trend: str):
        """H5: score candidates with the SAME engine as live (score_candidate),
        using only information available at bar t."""
        return score_candidate(
            cand, self.ltf[: t + 1], self.htf, htf_trend, self._regime_at(t),
            StructureSnapshot(trend=structure.trend, swings=structure.swings[-10:],
                              events=structure.events[-12:],
                              last_swing_high=structure.last_swing_high,
                              last_swing_low=structure.last_swing_low),
            LiquiditySnapshot(levels=liquidity.levels, sweeps=liquidity.sweeps[-8:]),
            self.spec.tick_size or 0.01, None, tf_seconds=self.tf_ms // 1000,
        )

    def _size_position(self, entry: float, sl: float) -> Optional[tuple]:
        risk_amount = self.p.equity * self.p.risk_percent / 100.0
        dist = abs(entry - sl)
        if dist <= 0:
            return None
        qty = risk_amount / dist
        step = self.spec.qty_step or 0.001
        qty = math.floor(qty / step + 1e-12) * step
        # notional cap: spot cannot exceed equity; perps default 3x (conservative)
        leverage_cap = 1.0 if (self.spec.product_type or "").lower().startswith("spot") else 3.0
        max_notional = self.p.equity * leverage_cap
        if qty * entry > max_notional:
            qty = math.floor(max_notional / entry / step + 1e-12) * step
        if qty < (self.spec.min_qty or 0) or qty <= 0:
            return None
        notional = qty * entry
        if self.spec.min_notional and notional < self.spec.min_notional:
            return None
        # R-metrics must reflect the ACTUAL risked capital when the notional cap
        # trimmed the size below the risk budget
        effective_risk = qty * dist
        return qty, effective_risk

    # ------------------------------------------------------------ one window
    def run_window(self, start: int, end: int, min_rr: float, min_score: float,
                   sub_candles: Optional[Sequence[Candle]] = None) -> List[Trade]:
        p = self.p
        structure = StructureState()
        liquidity = LiquidityState(tick_size=self.spec.tick_size or 0.01)
        reversal = ReversalEngine(self.tf, tick_size=self.spec.tick_size or 0.01)
        pending: List[PendingOrder] = []
        position: Optional[Position] = None
        seen_keys: set = set()
        traded_keys: set = set()  # a scenario is traded at most once per window
        trades: List[Trade] = []

        slip = p.slippage_ticks * (self.spec.tick_size or 0.01)

        for t in range(start, end):
            c = self.ltf[t]
            atr_val = self.atr_s[t] if not math.isnan(self.atr_s[t]) else 0.0
            structure.process(self.ltf, t, atr_val)
            if t % 10 == 0:
                liquidity.rebuild_static_levels(self.ltf[max(0, t - 150): t + 1], atr_val)
            liquidity.detect_sweeps(self.ltf, t)
            htf_trend = self.htf_trends[t]
            reversal.process_bar(self.ltf, t, structure, liquidity, htf_trend, atr_val)

            # ----- new candidates -----
            candidates: List[SetupCandidate] = []
            ev_at_t = [e for e in structure.events if e.index == t]
            if ev_at_t:
                cand = detect_trend_setup(self.ltf[: t + 1], htf_trend, structure, atr_val,
                                          self.spec.tick_size or 0.01, c.t, self.tf)
                if cand and cand.scenario_key not in seen_keys and cand.risk_reward >= min_rr:
                    seen_keys.add(cand.scenario_key)
                    candidates.append(cand)
            candidates.extend(reversal.export_candidates(now_ms=c.t))

            if position is None:
                for cand in candidates:
                    if cand.scenario_key in traded_keys:
                        continue
                    if cand.status == "WATCH":
                        continue  # wait for MSS/entry readiness
                    if cand.risk_reward < min_rr:
                        continue
                    # H5: apply the live scoring engine — mandatory gates
                    # (G1/G2/G3/G5/G6) plus the window's min_score. G4 (R:R)
                    # is enforced above by the window's own min_rr so the
                    # walk-forward grid can explore it.
                    score = self._score_at(t, cand, structure, liquidity, htf_trend)
                    if not all(g.passed for g in score.gates if not g.name.startswith("G4")):
                        continue
                    if score.total < min_score:
                        continue
                    sized = self._size_position((cand.entry_low + cand.entry_high) / 2, cand.stop_loss)
                    if not sized:
                        continue
                    traded_keys.add(cand.scenario_key)
                    pending.append(PendingOrder(cand, t, (cand.entry_low + cand.entry_high) / 2,
                                                cand.stop_loss, cand.tp1, cand.tp2, sized[0], sized[1]))
                    if len(pending) > 5:
                        pending.pop(0)

            # ----- pending fill -----
            if position is None and pending:
                for po in list(pending):
                    if t - po.created_index > p.expiry_bars:
                        pending.remove(po)
                        continue
                    long_ = po.cand.direction == "LONG"
                    touched = c.l <= po.entry <= c.h
                    if touched:
                        pending.remove(po)
                        entry_px = po.entry
                        fees = po.qty * entry_px * p.taker_fee_rate
                        position = Position(
                            direction=po.cand.direction, setup_type=po.cand.setup_type,
                            entry_time=c.t, entry=entry_px, stop=po.sl, tp1=po.tp1, tp2=po.tp2,
                            qty=po.qty, risk_amount=po.risk_amount, remaining=po.qty, fees=fees,
                            trail=(entry_px - 2 * atr_val) if long_ else (entry_px + 2 * atr_val),
                        )

            # ----- manage position -----
            if position is not None:
                pos = position
                long_ = pos.direction == "LONG"
                # MFE in R
                fav = (c.h - pos.entry) if long_ else (pos.entry - c.l)
                pos.mfe_r = max(pos.mfe_r, fav / pos.risk_amount if pos.risk_amount else 0)

                # same-bar SL & TP ambiguity → use 1m sub-candles when given, else conservative
                sl_hit_raw = c.l <= pos.stop if long_ else c.h >= pos.stop
                tp_zone_hit_raw = c.h >= pos.tp1 if long_ else c.l <= pos.tp1

                def exit_price_stop():
                    return pos.stop - slip if long_ else pos.stop + slip

                def close_rest(px: float, reason: str, taker: bool, time_ms: int):
                    nonlocal position
                    fee_rate = p.taker_fee_rate if taker else p.maker_fee_rate
                    qty_px = pos.remaining * px
                    pnl = qty_px - pos.remaining * pos.entry if long_ else pos.remaining * pos.entry - qty_px
                    fee = qty_px * fee_rate
                    pos.realized_quote += pnl - fee
                    pos.fees += fee
                    trades.append(Trade(
                        direction=pos.direction, setup_type=pos.setup_type,
                        entry_time=pos.entry_time, entry=pos.entry, exit_time=time_ms,
                        exit_price=px, exit_reason=reason, qty=pos.qty,
                        risk_amount=pos.risk_amount, pnl_quote=pos.realized_quote,
                        pnl_r=pos.realized_quote / pos.risk_amount if pos.risk_amount else 0,
                        fees=pos.fees, mfe_r=pos.mfe_r, bars_held=t - self._idx_of_time(pos.entry_time),
                    ))
                    position = None

                if sub_candles:
                    resolved = self._resolve_with_sub(pos, sub_candles, c, p)
                    if resolved:
                        close_rest(resolved[0], resolved[1], resolved[2], resolved[3])
                        continue

                if sl_hit_raw:  # conservative: stop first
                    close_rest(exit_price_stop(), "STOP_LOSS", taker=True, time_ms=c.t)
                    continue
                if tp_zone_hit_raw and not pos.tp1_done:
                    px = pos.tp1  # limit → no slippage, maker fee
                    qty_px = pos.remaining * 0.5 * px
                    pnl = qty_px - pos.remaining * 0.5 * pos.entry if long_ else pos.remaining * 0.5 * pos.entry - qty_px
                    fee = qty_px * p.maker_fee_rate
                    pos.realized_quote += pnl - fee
                    pos.fees += fee
                    pos.remaining *= 0.5
                    pos.tp1_done = True
                    pos.stop = pos.entry + (2 * slip) if long_ else pos.entry - (2 * slip)  # break-even + fees
                    if pos.remaining < self.spec.qty_step:
                        close_rest(px, "TP1_FULL", taker=False, time_ms=c.t)
                        continue
                if pos.tp1_done:
                    if (c.h >= pos.tp2 if long_ else c.l <= pos.tp2):
                        close_rest(pos.tp2, "TP2", taker=False, time_ms=c.t)
                        continue
                    pos.trail = max(pos.trail, c.h - 2 * atr_val) if long_ else min(pos.trail, c.l + 2 * atr_val)
                    if (c.l <= pos.trail if long_ else c.h >= pos.trail) and (
                        pos.trail > pos.stop if long_ else pos.trail < pos.stop
                    ):
                        px = pos.trail - slip if long_ else pos.trail + slip
                        close_rest(px, "TRAIL", taker=True, time_ms=c.t)
                        continue

        return trades

    def _idx_of_time(self, ts: int) -> int:
        return self._time_idx.get(ts, 0)

    def _resolve_with_sub(self, pos: Position, sub: Sequence[Candle], parent: Candle, p: BTParams):
        """Resolve same-bar SL/TP ordering using 1m candles of the parent bar."""
        subs = [s for s in sub if pos.entry_time <= s.t <= parent.t + self.tf_ms]
        if not subs:
            return None
        for s in subs:
            sl_hit = s.l <= pos.stop if pos.direction == "LONG" else s.h >= pos.stop
            tp_hit = s.h >= pos.tp1 if pos.direction == "LONG" else s.l <= pos.tp1
            if sl_hit:
                px = pos.stop + (-p.slippage_ticks * self.spec.tick_size if pos.direction == "LONG"
                                 else p.slippage_ticks * self.spec.tick_size)
                return px, "STOP_LOSS", True, s.t
            if tp_hit and not pos.tp1_done:
                return pos.tp1, "TP1", False, s.t
        return None

    # ------------------------------------------------------------ full run
    def run(self) -> dict:
        p = self.p
        trades = self.run_window(60, len(self.ltf), p.min_rr, p.min_score)
        report = summarize(trades, p.equity)
        report["params"] = {
            "timeframe": self.tf, "bars": len(self.ltf), "equity": p.equity,
            "risk_percent": p.risk_percent, "min_rr": p.min_rr, "min_score": p.min_score,
            "taker_fee_rate": p.taker_fee_rate, "slippage_ticks": p.slippage_ticks,
        }
        report["no_lookahead"] = {
            "swing_confirmation": "2 bars (pivots known only after right window closes)",
            "htf_trend": "only HTF candles fully closed at signal time",
            "same_bar_sl_tp": "conservative stop-first (1m sub-candles when provided)",
            "candle_state": "closed candles only — no repainting",
        }
        wf = None
        if p.min_rr and len(self.ltf) > 800:
            wf = self.walk_forward()
            report["walk_forward"] = wf
        return report

    def walk_forward(self, folds: int = 3) -> dict:
        """Sequential walk-forward: choose (min_rr, min_score) on IS by expectancy,
        validate on OS. Aggregated OS trades are the out-of-sample result."""
        n = len(self.ltf)
        usable_start, usable_end = 60, n
        total = usable_end - usable_start
        is_len = int(total * 0.6 / folds)
        os_len = total // folds - is_len
        if os_len < 100 or is_len < 200:
            return {"skipped": "not enough bars for walk-forward"}
        grid = [(1.5, 55), (1.5, 65), (2.0, 55), (2.0, 65)]
        os_trades: List[Trade] = []
        fold_reports = []
        for f in range(folds):
            is_start = usable_start + f * (is_len + os_len)
            is_end = is_start + is_len
            os_start, os_end = is_end, min(is_end + os_len, usable_end)
            if os_end - os_start < 50:
                break
            best, best_exp = None, -1e9
            for rr, sc in grid:
                tr = self.run_window(is_start, is_end, rr, sc)
                m = summarize(tr, self.p.equity)
                exp = m["expectancy_r"]
                if exp > best_exp:
                    best_exp, best = exp, (rr, sc)
            chosen = best or (self.p.min_rr, self.p.min_score)
            tr_os = self.run_window(os_start, os_end, chosen[0], chosen[1])
            m_os = summarize(tr_os, self.p.equity)
            fold_reports.append({
                "fold": f + 1,
                "is_range": [self.ltf[is_start].t, self.ltf[is_end - 1].t],
                "os_range": [self.ltf[os_start].t, self.ltf[os_end - 1].t],
                "chosen_params": {"min_rr": chosen[0], "min_score": chosen[1]},
                "is_expectancy_r": round(best_exp, 3),
                "os": m_os,
            })
            os_trades.extend(tr_os)
        agg = summarize(os_trades, self.p.equity)
        return {"folds": fold_reports, "out_of_sample": agg,
                "note": "parameters selected in-sample by expectancy; results below are out-of-sample only"}


# ------------------------------------------------------------------ metrics
def summarize(trades: List[Trade], equity: float) -> dict:
    from app.engines.analytics import performance_metrics
    return performance_metrics(
        [
            {
                "direction": t.direction,
                "setup_type": t.setup_type,
                "pnl_r": t.pnl_r,
                "pnl_quote": t.pnl_quote,
                "entry_time": t.entry_time,
                "exit_time": t.exit_time,
                "exit_reason": t.exit_reason,
                "mfe_r": t.mfe_r,
            }
            for t in trades
        ],
        equity,
    )
