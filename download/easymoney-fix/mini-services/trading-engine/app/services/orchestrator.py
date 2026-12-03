"""Signal Orchestrator — runs the engines on every CLOSED candle and drives the
signal state machine end-to-end.

State machine:
  NO_SETUP → SETUP_DETECTED → WATCH → MSS_CONFIRMED → WAITING_FOR_RETEST
           → ENTRY_READY → SIGNAL_ACTIVE → TARGET_1_HIT → TARGET_2_HIT
                                        → STOP_LOSS_HIT | TARGET_1_HIT_CLOSED
  any pre-active state → SETUP_EXPIRED | SETUP_INVALIDATED

Guarantees:
  - exactly one evaluation per closed bar (no repainting);
  - dedup: one row per scenario_key (DB unique constraint);
  - every transition is appended to status_history and persisted;
  - notifications fire on user-relevant transitions;
  - nothing places real orders — v1 is analysis-only.
"""
from __future__ import annotations

import asyncio
import logging
import math
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.engines.liquidity import LiquidityState
from app.engines.regime import analyze_regime
from app.engines.reversal import ReversalEngine
from app.engines.risk import compute_plan
from app.engines.scoring import score_candidate
from app.engines.structure import StructureState
from app.engines.trend import detect_trend_setup
from app.market.store import CandleStore
from app.models import Signal
from app.providers.manager import manager
from app.services.notifications import notifications
from app.schemas import Candle, LiquiditySnapshot, SetupCandidate, StructureSnapshot

log = logging.getLogger("emp.orchestrator")

ACTIVE_STATES = {"SETUP_DETECTED", "WATCH", "MSS_CONFIRMED", "WAITING_FOR_RETEST", "ENTRY_READY"}
TRACKING_STATES = {"SIGNAL_ACTIVE", "TARGET_1_HIT"}


class Orchestrator:
    def __init__(self, store: CandleStore):
        self.store = store
        self.working_tf = settings.default_timeframe
        self.structure: Dict[str, StructureState] = {}
        self.liquidity = LiquidityState(tick_size=0.01)
        self.reversal: Optional[ReversalEngine] = None
        self.bar_count = 0
        self.last_analysis: dict = {}
        self.rejected_recently: List[dict] = []
        self._signal_map: Dict[str, str] = {}  # scenario_key -> signal id
        self._seq = 0
        store.closed_listeners.append(self._on_closed_candle)

    # ------------------------------------------------------------ lifecycle
    def rebuild(self) -> None:
        """(Re)seed engine state by replaying all closed candles in the store."""
        self.structure = {}
        self.liquidity = LiquidityState(tick_size=(manager.spec.tick_size if manager.spec else 0.01))
        self.reversal = ReversalEngine(self.working_tf, tick_size=(manager.spec.tick_size if manager.spec else 0.01))
        self.bar_count = 0
        self._signal_map = {}
        self._load_map()
        for tf in ["15m", "1h", "4h", "1d"]:
            candles = self.store.closed_candles(manager.symbol, tf)
            if not candles:
                continue
            st = StructureState()
            from app.engines.indicators import atr_series
            a_s = atr_series(candles, 14)
            for t, c in enumerate(candles):
                atr_v = a_s[t] if t < len(a_s) and not math.isnan(a_s[t]) else 0.0
                st.process(candles, t, atr_v)
            self.structure[tf] = st
            if tf == self.working_tf:
                for t in range(max(0, len(candles) - 150), len(candles)):
                    self.liquidity.rebuild_static_levels(candles[: t + 1], a_s[t] if t < len(a_s) and not math.isnan(a_s[t]) else 0.0)
                    self.liquidity.detect_sweeps(candles, t)
                    self.reversal.process_bar(candles, t, st, self.liquidity, self.structure.get(self._htf(tf), StructureState()).trend,
                                              a_s[t] if t < len(a_s) and not math.isnan(a_s[t]) else 0.0)
                    self.bar_count += 1
        log.info("orchestrator state rebuilt: %d working-tf bars replayed", self.bar_count)

    def _htf(self, tf: str) -> str:
        return {"1m": "15m", "5m": "1h", "15m": "4h", "1h": "1d", "4h": "1d", "1d": "1d"}.get(tf, "4h")

    def _update_htf_structure(self, symbol: str, tf: str) -> None:
        """Keep a non-working timeframe's structure state current (H3 fix).

        Replays history the first time the timeframe is seen, then advances
        incrementally with each newly closed bar."""
        candles = self.store.closed_candles(symbol, tf)
        if len(candles) < 20:
            return
        from app.engines.indicators import atr_series
        a_s = atr_series(candles, 14)
        atr_val = a_s[-1] if not math.isnan(a_s[-1]) else 0.0
        st = self.structure.get(tf)
        if st is None:
            st = StructureState()
            for t in range(len(candles)):
                st.process(candles, t, a_s[t] if t < len(a_s) and not math.isnan(a_s[t]) else 0.0)
            self.structure[tf] = st
        else:
            st.process(candles, len(candles) - 1, atr_val)

    def _load_map(self) -> None:
        db = SessionLocal()
        try:
            for s in db.query(Signal).filter(Signal.status.in_(list(ACTIVE_STATES) + list(TRACKING_STATES))).all():
                self._signal_map[s.scenario_key] = s.id
        finally:
            db.close()

    # ------------------------------------------------------------ events
    def _on_closed_candle(self, symbol: str, tf: str, candle: Candle) -> None:
        if symbol != manager.symbol:
            return
        if tf not in ("15m", "1h", "4h", "1d"):
            return
        try:
            self._process(symbol, tf, candle)
        except Exception:
            log.exception("processing failed for %s %s", symbol, tf)

    def _process(self, symbol: str, tf: str, candle: Candle) -> None:
        if tf != self.working_tf:
            # H3: HTF structure must stay live — update it on each closed HTF
            # bar, otherwise the higher-timeframe trend freezes at boot values.
            self._update_htf_structure(symbol, tf)
            return
        candles = self.store.closed_candles(symbol, tf)
        if len(candles) < 40:
            return
        from app.engines.indicators import atr_series
        a_s = atr_series(candles, 14)
        atr_val = a_s[-1] if not math.isnan(a_s[-1]) else 0.0

        # 1) update structure incrementally (already replayed; continue on new bar)
        st = self.structure.setdefault(tf, StructureState())
        st.process(candles, len(candles) - 1, atr_val)
        self.bar_count += 1

        # 2) liquidity: refresh ladder periodically, detect sweeps every bar
        if self.bar_count % 10 == 1 or not self.liquidity.levels:
            self.liquidity.tick_size = manager.spec.tick_size if manager.spec else 0.01
            self.liquidity.rebuild_static_levels(candles[-150:], atr_val)
        self.liquidity.detect_sweeps(candles, len(candles) - 1)

        # 3) HTF trend
        htf = self._htf(tf)
        if htf not in self.structure:
            htf_state = StructureState()
            htf_candles = self.store.closed_candles(symbol, htf)
            h_a = atr_series(htf_candles, 14) if htf_candles else []
            for t in range(len(htf_candles)):
                htf_state.process(htf_candles, t, h_a[t] if t < len(h_a) and not math.isnan(h_a[t]) else 0.0)
            self.structure[htf] = htf_state
        htf_trend = self.structure[htf].trend

        # 4) reversal engine step
        self.reversal.process_bar(candles, len(candles) - 1, st, self.liquidity, htf_trend, atr_val)

        # 5) regime snapshot
        regime = analyze_regime(candles)

        # 6) trend candidate on this bar (only if a structure event happened NOW)
        now_ms = int(candle.t + {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}[tf])
        fresh_candidates: List[SetupCandidate] = []
        if any(e.index == len(candles) - 1 for e in st.events):
            cand = detect_trend_setup(candles, htf_trend, st, atr_val,
                                      manager.spec.tick_size if manager.spec else 0.01, now_ms, tf)
            if cand:
                fresh_candidates.append(cand)

        # 7) mirror live reversal scenarios (including newly invalidated)
        self._mirror_reversal_states()
        fresh_candidates.extend(self.reversal.export_candidates(now_ms=now_ms))

        # 8) score, gate, persist
        htf_candles = self.store.closed_candles(symbol, htf)
        data_age = None
        try:
            from app.market.feed import feed
            data_age = feed.data_age_sec()
        except Exception:
            pass
        for cand in fresh_candidates:
            self._evaluate(cand, candles, htf_candles, htf_trend, regime, st, data_age)

        # 9) track active signals against this closed candle
        self._track_signals(candle, candles)

        # 10) expire stale pre-active rows
        self._expire_rows(now_ms)

        # 11) cache analysis snapshot for the API
        self.last_analysis = {
            "time": now_ms,
            "regime": regime.model_dump(),
            "structure": {"trend": st.trend,
                          "events": [e.model_dump() for e in st.events[-8:]],
                          "swings": [s.model_dump() for s in st.swings[-8:]],
                          "last_swing_high": st.last_swing_high,
                          "last_swing_low": st.last_swing_low},
            "liquidity": {"levels": [l.model_dump() for l in self.liquidity.levels[:14]],
                          "sweeps": [s.model_dump() for s in self.liquidity.sweeps[-6:]],
                          "prev_day_high": next((l.price for l in self.liquidity.levels if l.kind == "PDH"), None),
                          "prev_day_low": next((l.price for l in self.liquidity.levels if l.kind == "PDL"), None)},
            "htf_trend": htf_trend,
            "atr": atr_val,
            "bars_processed": self.bar_count,
        }

        # broadcast a light analysis update
        asyncio.get_event_loop().create_task(self._broadcast_analysis(candle))

    def build_snapshot(self) -> dict:
        """Full analysis snapshot computed on demand from closed candles.
        Cheap enough to call per API request (~300 candles)."""
        candles = self.store.closed_candles(manager.symbol, self.working_tf)
        if len(candles) < 40:
            return {"ready": False, "note": "waiting for enough closed candles"}
        from app.engines.indicators import atr_series
        a_s = atr_series(candles, 14)
        atr_val = a_s[-1] if not math.isnan(a_s[-1]) else 0.0
        st = self.structure.get(self.working_tf)
        if st is None:
            self.rebuild()
            st = self.structure.get(self.working_tf)
        htf = self._htf(self.working_tf)
        if htf not in self.structure:
            htf_state = StructureState()
            htf_candles = self.store.closed_candles(manager.symbol, htf)
            h_a = atr_series(htf_candles, 14) if htf_candles else []
            for t in range(len(htf_candles)):
                htf_state.process(htf_candles, t, h_a[t] if t < len(h_a) and not math.isnan(h_a[t]) else 0.0)
            self.structure[htf] = htf_state
        regime = analyze_regime(candles)
        return {
            "ready": True,
            "time": candles[-1].t,
            "regime": regime.model_dump(),
            "structure": {
                "trend": st.trend if st else "range",
                "events": [e.model_dump() for e in (st.events[-8:] if st else [])],
                "swings": [s.model_dump() for s in (st.swings[-8:] if st else [])],
                "last_swing_high": st.last_swing_high if st else None,
                "last_swing_low": st.last_swing_low if st else None,
            },
            "liquidity": {
                "levels": [l.model_dump() for l in self.liquidity.levels[:14]],
                "sweeps": [s.model_dump() for s in self.liquidity.sweeps[-6:]],
                "prev_day_high": next((l.price for l in self.liquidity.levels if l.kind == "PDH"), None),
                "prev_day_low": next((l.price for l in self.liquidity.levels if l.kind == "PDL"), None),
            },
            "htf_trend": self.structure.get(htf).trend if htf in self.structure else "range",
            "atr": atr_val,
            "bars_processed": self.bar_count,
        }

    # ---------------------------------------------------------- evaluation
    def _evaluate(self, cand: SetupCandidate, ltf_candles, htf_candles, htf_trend, regime, st, data_age) -> None:
        score = score_candidate(
            cand, ltf_candles, htf_candles, htf_trend, regime,
            StructureSnapshot(
                trend=st.trend, swings=st.swings[-10:], events=st.events[-12:],
                last_swing_high=st.last_swing_high, last_swing_low=st.last_swing_low),
            LiquiditySnapshot(levels=self.liquidity.levels, sweeps=self.liquidity.sweeps[-8:]),
            manager.spec.tick_size if manager.spec else 0.01,
            data_age,
            tf_seconds={"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}[self.working_tf],
        )

        risk = compute_plan(
            cand.direction, cand.entry_low, cand.entry_high, cand.stop_loss,
            cand.tp1, cand.tp2, settings.account_equity, settings.risk_percent,
            manager.spec, regime.atr,
        ) if manager.spec else None

        existing_id = self._signal_map.get(cand.scenario_key)
        db = SessionLocal()
        try:
            if existing_id:
                row = db.get(Signal, existing_id)
                if row and row.status in ACTIVE_STATES:
                    if row.status != cand.status and cand.status in ("MSS_CONFIRMED", "WAITING_FOR_RETEST", "ENTRY_READY"):
                        self._transition(db, row, cand.status, extra_reason=cand.reasons[-1] if cand.reasons else "")
                    row.score = score.total
                    row.score_breakdown = self._breakdown(score, risk)
                    db.commit()
                return

            if not score.accepted:
                self.rejected_recently = [r for r in self.rejected_recently[-9:]]
                self.rejected_recently.append({
                    "scenario_key": cand.scenario_key, "direction": cand.direction,
                    "setup_type": cand.setup_type, "score": score.total,
                    "reject_reasons": score.reject_reasons,
                    "time": cand.created_at_ms,
                })
                # persist as invalidated so the UI can show why a scenario was
                # rejected — but never re-insert (H1): scenario_key is unique
                # and a duplicate INSERT aborts the whole candle pipeline.
                existing = db.query(Signal).filter(Signal.scenario_key == cand.scenario_key).first()
                if existing is None:
                    row = self._make_row(cand, score, risk)
                    row.status = "SETUP_INVALIDATED"
                    row.rejection_reasons = score.reject_reasons
                    db.add(row)
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        log.warning("rejected scenario raced on insert: %s", cand.scenario_key)
                elif existing.status == "SETUP_INVALIDATED":
                    existing.score = score.total
                    existing.score_breakdown = self._breakdown(score, risk)
                    existing.rejection_reasons = score.reject_reasons
                    db.commit()
                return

            row = self._make_row(cand, score, risk)
            db.add(row)
            try:
                db.commit()
                db.refresh(row)
            except IntegrityError:
                db.rollback()
                log.warning("accepted scenario raced on insert: %s", cand.scenario_key)
                raced = db.query(Signal).filter(Signal.scenario_key == cand.scenario_key).first()
                if raced:
                    self._signal_map[cand.scenario_key] = raced.id
                return
            self._signal_map[cand.scenario_key] = row.id
            asyncio.get_event_loop().create_task(notifications.emit(
                "REVERSAL_WATCH" if cand.setup_type == "REVERSAL" else "SETUP_DETECTED",
                f"{cand.direction} {cand.setup_type} scenario · score {score.total:.0f}",
                f"zone {cand.entry_low:.2f}–{cand.entry_high:.2f} · SL {cand.stop_loss:.2f} · RR {cand.risk_reward:.2f}",
                signal_id=row.id, symbol=manager.symbol,
            ))
        finally:
            db.close()

    def _breakdown(self, score, risk) -> dict:
        """Score breakdown enriched with the risk plan (H4 fix): the plan used
        to be computed and then dropped, leaving the UI field always empty."""
        breakdown = score.model_dump()
        if risk is not None:
            breakdown["risk_plan"] = risk.model_dump()
        return breakdown

    def _make_row(self, cand: SetupCandidate, score, risk) -> Signal:
        return Signal(
            id=uuid.uuid4().hex,
            scenario_key=cand.scenario_key,
            symbol=manager.symbol,
            timeframe=self.working_tf,
            direction=cand.direction,
            setup_type=cand.setup_type,
            status=cand.status,
            entry_low=cand.entry_low,
            entry_high=cand.entry_high,
            stop_loss=cand.stop_loss,
            tp1=cand.tp1,
            tp2=cand.tp2,
            risk_reward=cand.risk_reward,
            invalidation_level=cand.invalidation_level,
            score=score.total,
            score_breakdown=self._breakdown(score, risk),
            gates=[g.model_dump() for g in score.gates],
            reasons=cand.reasons,
            rejection_reasons=score.reject_reasons,
            status_history=[{"status": cand.status, "time": cand.created_at_ms, "note": ""}],
            sweep_level=cand.sweep_level,
            mss_level=cand.mss_level,
            expiry_at=datetime.fromtimestamp(cand.expires_at_ms / 1000, tz=timezone.utc),
            last_price=(self.store.last_price(manager.symbol)),
        )

    # ---------------------------------------------------------- mirroring
    def _mirror_reversal_states(self) -> None:
        """Apply engine-side invalidations to pre-active rows."""
        if not self.reversal:
            return
        db = SessionLocal()
        try:
            for key, (reason, when) in self.reversal.invalidated_log.items():
                sid = self._signal_map.get(key)
                if not sid:
                    continue
                row = db.get(Signal, sid)
                if row and row.status in ACTIVE_STATES:
                    self._transition(db, row, "SETUP_INVALIDATED", extra_reason=reason)
                    asyncio.get_event_loop().create_task(notifications.emit(
                        "SIGNAL_INVALIDATED", f"Scenario invalidated — {row.direction}",
                        reason, signal_id=row.id, symbol=row.symbol))
        finally:
            db.close()

    # ---------------------------------------------------------- tracking
    def _track_signals(self, candle: Candle, candles) -> None:
        db = SessionLocal()
        try:
            rows = db.query(Signal).filter(
                Signal.symbol == manager.symbol,
                Signal.status.in_(list(ACTIVE_STATES) + list(TRACKING_STATES)),
            ).all()
            for row in rows:
                if row.status in ACTIVE_STATES:
                    # expiry by wall clock
                    if row.expiry_at and candle.t / 1000 > row.expiry_at.timestamp():
                        self._transition(db, row, "SETUP_EXPIRED", extra_reason="expiry reached before entry")
                        asyncio.get_event_loop().create_task(notifications.emit(
                            "SETUP_EXPIRED", "Scenario expired", row.scenario_key,
                            signal_id=row.id, symbol=row.symbol))
                        continue
                    # entry zone touched → SIGNAL_ACTIVE
                    if candle.l <= row.entry_high and candle.h >= row.entry_low:
                        self._transition(db, row, "SIGNAL_ACTIVE", extra_reason="price entered the entry zone")
                        row.last_price = candle.c
                        asyncio.get_event_loop().create_task(notifications.emit(
                            "SIGNAL_ACTIVE", f"Signal active — {row.direction} {row.symbol}",
                            f"entry zone {row.entry_low:.2f}–{row.entry_high:.2f}",
                            signal_id=row.id, symbol=row.symbol))
                        continue
                if row.status in TRACKING_STATES:
                    self._track_trade(db, row, candle)
            db.commit()
        finally:
            db.close()

    def _track_trade(self, db: Session, row: Signal, candle: Candle) -> None:
        if row.closed_at:
            return  # already final — never re-account a closed trade (H2)
        long_ = row.direction == "LONG"
        plan = (row.score_breakdown or {}).get("risk_plan") or {}
        risk_amount = plan.get("risk_amount") or settings.account_equity * settings.risk_percent / 100.0

        def pnl_r(price: float, qty_frac: float) -> float:
            gross = (price - row.entry_low) if long_ else (row.entry_low - price)
            fees_est = risk_amount * 0.02  # ~2% of risk consumed by fees
            return (gross * qty_frac - fees_est * qty_frac) / risk_amount if risk_amount else 0

        stop_now = row.stop_loss or row.invalidation_level
        if row.status == "SIGNAL_ACTIVE":
            # stop hit before TP1 → full loss
            if (candle.l <= stop_now if long_ else candle.h >= stop_now):
                row.sl_hit_at = datetime.fromtimestamp(candle.t / 1000, tz=timezone.utc)
                row.pnl_r = round(-1.0 - 0.02, 2)
                row.pnl_quote = round(-risk_amount * 1.02, 2)
                row.closed_at = row.sl_hit_at
                self._transition(db, row, "STOP_LOSS_HIT", extra_reason=f"stop {stop_now:.2f} hit")
                asyncio.get_event_loop().create_task(notifications.emit(
                    "STOP_LOSS_HIT", f"Stop loss hit — {row.direction}",
                    f"at {stop_now:.2f} · R −1.0", signal_id=row.id, symbol=row.symbol))
                return
            # TP1 hit → partial booked, stop to BE
            if (candle.h >= row.tp1 if long_ else candle.l <= row.tp1):
                row.tp1_hit_at = datetime.fromtimestamp(candle.t / 1000, tz=timezone.utc)
                row.pnl_r = round(pnl_r(row.tp1, 0.5), 2)
                row.pnl_quote = round(risk_amount * row.pnl_r, 2)
                be = row.entry_low if long_ else row.entry_high
                row.stop_loss = be
                self._transition(db, row, "TARGET_1_HIT", extra_reason=f"TP1 {row.tp1:.2f} hit · stop → break-even")
                asyncio.get_event_loop().create_task(notifications.emit(
                    "TARGET_1_HIT", f"TP1 hit — {row.direction}",
                    f"at {row.tp1:.2f} · 50% booked · stop moved to break-even",
                    signal_id=row.id, symbol=row.symbol))
        elif row.status == "TARGET_1_HIT":
            stop_now = row.stop_loss
            tp2 = row.tp2
            if (candle.l <= stop_now if long_ else candle.h >= stop_now):
                # remaining 50% exits at break-even → terminal state (H2 fix);
                # the old code re-entered TARGET_1_HIT so pnl accumulated
                # again on every subsequent candle.
                be = row.entry_low if long_ else row.entry_high
                row.pnl_r = round((row.pnl_r or 0) + pnl_r(be, 0.5), 2)
                row.pnl_quote = round(risk_amount * row.pnl_r, 2)
                self._transition(db, row, "TARGET_1_HIT_CLOSED", extra_reason="remaining 50% closed at break-even")
                row.closed_at = datetime.fromtimestamp(candle.t / 1000, tz=timezone.utc)
                asyncio.get_event_loop().create_task(notifications.emit(
                    "SIGNAL_CLOSED", f"Break-even close — {row.direction}",
                    f"remaining 50% closed at BE {be:.2f} · net R {row.pnl_r}",
                    signal_id=row.id, symbol=row.symbol))
                return
            if (candle.h >= tp2 if long_ else candle.l <= tp2):
                row.pnl_r = round((row.pnl_r or 0) + pnl_r(tp2, 0.5), 2)
                row.pnl_quote = round(risk_amount * row.pnl_r, 2)
                row.closed_at = datetime.fromtimestamp(candle.t / 1000, tz=timezone.utc)
                self._transition(db, row, "TARGET_2_HIT", extra_reason=f"TP2 {tp2:.2f} hit — full target")
                asyncio.get_event_loop().create_task(notifications.emit(
                    "TARGET_2_HIT", f"TP2 hit — {row.direction}",
                    f"at {tp2:.2f} · net R {row.pnl_r}", signal_id=row.id, symbol=row.symbol))

    def _expire_rows(self, now_ms: int) -> None:
        db = SessionLocal()
        try:
            rows = db.query(Signal).filter(Signal.status.in_(list(ACTIVE_STATES))).all()
            for row in rows:
                if row.expiry_at and now_ms / 1000 > row.expiry_at.timestamp():
                    self._transition(db, row, "SETUP_EXPIRED", extra_reason="expiry reached")
        finally:
            db.close()

    # ---------------------------------------------------------- helpers
    def _transition(self, db: Session, row: Signal, new_status: str, extra_reason: str = "") -> None:
        hist = list(row.status_history or [])
        hist.append({"status": new_status, "time": int(datetime.now(timezone.utc).timestamp() * 1000),
                     "note": extra_reason})
        row.status_history = hist
        row.status = new_status
        if extra_reason and extra_reason not in (row.reasons or []):
            row.reasons = list(row.reasons or []) + [extra_reason]
        db.add(row)

    async def _broadcast_analysis(self, candle: Candle) -> None:
        from app.services.notifications import hub
        await hub.broadcast({
            "type": "candle_closed",
            "symbol": manager.symbol,
            "timeframe": self.working_tf,
            "candle": candle.model_dump(),
            "trend": self.last_analysis.get("structure", {}).get("trend"),
            "regime": self.last_analysis.get("regime", {}).get("regime"),
        })


orchestrator = None  # initialised in main.py with the store


def init_orchestrator(store: CandleStore) -> Orchestrator:
    global orchestrator
    orchestrator = Orchestrator(store)
    orchestrator.rebuild()
    return orchestrator
