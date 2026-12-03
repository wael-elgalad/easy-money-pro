"""CandleStore — per (symbol, timeframe) ordered candle windows.

Rules enforced here:
  - only closed candles are handed to engines (no repainting);
  - duplicate candles (same open time) are upserted, never duplicated;
  - gaps are detected and reported so the feed can REST-repair them;
  - the newest candle may be open (for price display) but flagged closed=False.
"""
from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Tuple

from app.providers.base import SUPPORTED_TIMEFRAMES
from app.schemas import Candle


class CandleStore:
    def __init__(self, maxlen: int = 600):
        self.maxlen = maxlen
        self._series: Dict[Tuple[str, str], deque] = {}
        self.closed_listeners = []  # callables(symbol, tf, closed_candle)

    def key(self, symbol: str, tf: str) -> Tuple[str, str]:
        return (symbol, tf)

    def series(self, symbol: str, tf: str) -> deque:
        return self._series.setdefault(self.key(symbol, tf), deque(maxlen=self.maxlen))

    def seed(self, symbol: str, tf: str, candles: List[Candle]) -> None:
        dq = self.series(symbol, tf)
        dq.clear()
        for c in sorted(candles, key=lambda x: x.t):
            dq.append(c)

    def upsert(self, symbol: str, tf: str, candle: Candle) -> Optional[Candle]:
        """Insert/update a candle. Returns the candle if it was a *new closed* candle
        (engines are notified exactly once per closed bar)."""
        dq = self.series(symbol, tf)
        tf_ms = SUPPORTED_TIMEFRAMES[tf]
        # ignore buckets that don't align with the timeframe grid
        if candle.t % tf_ms != 0:
            return None
        if dq and candle.t < dq[-1].t - tf_ms * 40:
            return None  # far-past duplicate after reconnect
        for i in range(len(dq) - 1, max(-1, len(dq) - 5), -1):
            if dq[i].t == candle.t:
                was_closed = dq[i].closed
                dq[i] = candle
                if candle.closed and not was_closed:
                    self._notify_closed(symbol, tf, candle)
                    return candle
                return None
        if dq and candle.t == dq[-1].t:
            # covered above, but keep for empty-deq safety
            return None
        if dq and candle.t < dq[-1].t:
            return None  # out-of-order late frame
        dq.append(candle)
        if candle.closed:
            self._notify_closed(symbol, tf, candle)
            return candle
        return None

    def _notify_closed(self, symbol: str, tf: str, candle: Candle) -> None:
        for cb in list(self.closed_listeners):
            try:
                cb(symbol, tf, candle)
            except Exception:  # engine bugs must never kill the feed
                import logging

                logging.getLogger("emp.store").exception("closed-candle listener failed")

    def closed_candles(self, symbol: str, tf: str, limit: Optional[int] = None) -> List[Candle]:
        dq = self.series(symbol, tf)
        closed = [c for c in dq if c.closed]
        return list(closed[-limit:]) if limit else list(closed)

    def last_closed(self, symbol: str, tf: str) -> Optional[Candle]:
        closed = self.closed_candles(symbol, tf)
        return closed[-1] if closed else None

    def last_price(self, symbol: str) -> Optional[float]:
        best: Optional[Candle] = None
        for (sym, _tf), dq in self._series.items():
            if sym != symbol or not dq:
                continue
            c = dq[-1]
            if best is None or c.t > best.t:
                best = c
        return best.c if best else None

    def find_gaps(self, symbol: str, tf: str) -> List[Tuple[int, int]]:
        """Return [(gap_start_ms, gap_end_ms)] between consecutive closed candles."""
        dq = [c for c in self.series(symbol, tf) if c.closed]
        tf_ms = SUPPORTED_TIMEFRAMES[tf]
        gaps = []
        for a, b in zip(dq, dq[1:]):
            if b.t - a.t > tf_ms:
                gaps.append((a.t + tf_ms, b.t - tf_ms))
        return gaps

    def is_stale(self, symbol: str, tf: str, max_age_multiple: float = 5.0) -> bool:
        last = self.last_closed(symbol, tf)
        if last is None:
            return True
        import time

        age = time.time() * 1000 - (last.t + SUPPORTED_TIMEFRAMES[tf])
        return age > max_age_multiple * SUPPORTED_TIMEFRAMES[tf]
