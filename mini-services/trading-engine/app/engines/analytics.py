"""Performance Analytics — shared metric set for the backtester and the live journal.

Metrics: net R / net quote, win rate, profit factor, max drawdown (on the
cumulative-R curve), average R, expectancy, avg win / avg loss, consecutive
losses, long/short split, trend/reversal split, per-timeframe split, monthly
performance.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional


def _split_metrics(trades: List[dict]) -> dict:
    wins = [t for t in trades if (t["pnl_r"] or 0) > 0.02]
    losses = [t for t in trades if (t["pnl_r"] or 0) < -0.02]
    gross_win = sum(t["pnl_r"] for t in wins)
    gross_loss = abs(sum(t["pnl_r"] for t in losses))
    return {
        "trades": len(trades),
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else 0.0,
        "net_r": round(sum(t["pnl_r"] or 0 for t in trades), 2),
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else (None if not wins else 99.0),
    }


def performance_metrics(trades: List[dict], equity: float) -> dict:
    """trades: [{direction, setup_type, pnl_r, pnl_quote, exit_time, entry_time, exit_reason, mfe_r}]"""
    closed = [t for t in trades if t.get("pnl_r") is not None]
    wins = [t for t in closed if t["pnl_r"] > 0.02]
    losses = [t for t in closed if t["pnl_r"] < -0.02]
    breakeven = len(closed) - len(wins) - len(losses)

    net_r = sum(t["pnl_r"] for t in closed)
    net_quote = sum(t.get("pnl_quote") or 0 for t in closed)
    gross_win = sum(t["pnl_r"] for t in wins)
    gross_loss = abs(sum(t["pnl_r"] for t in losses))
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if wins else None)

    win_rate = len(wins) / len(closed) * 100 if closed else 0.0
    avg_win = gross_win / len(wins) if wins else 0.0
    avg_loss = gross_loss / len(losses) if losses else 0.0
    loss_rate = len(losses) / len(closed) if closed else 0.0
    expectancy = win_rate / 100 * avg_win - loss_rate * avg_loss

    # equity / drawdown on cumulative R
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in sorted(closed, key=lambda x: x.get("exit_time") or x.get("entry_time") or 0):
        cum += t["pnl_r"]
        peak = max(peak, cum)
        max_dd = max(max_dd, peak - cum)

    # consecutive losses (sorted by exit time)
    consec = 0
    max_consec = 0
    for t in sorted(closed, key=lambda x: x.get("exit_time") or 0):
        if t["pnl_r"] < 0:
            consec += 1
            max_consec = max(max_consec, consec)
        else:
            consec = 0

    long_perf = _split_metrics([t for t in closed if t.get("direction") == "LONG"])
    short_perf = _split_metrics([t for t in closed if t.get("direction") == "SHORT"])
    trend_perf = _split_metrics([t for t in closed if t.get("setup_type") == "TREND"])
    reversal_perf = _split_metrics([t for t in closed if t.get("setup_type") == "REVERSAL"])

    by_tf: Dict[str, List[dict]] = defaultdict(list)
    for t in closed:
        if t.get("timeframe"):
            by_tf[t["timeframe"]].append(t)
    per_tf = {tf: _split_metrics(v) for tf, v in by_tf.items()}

    monthly: Dict[str, dict] = defaultdict(lambda: {"trades": 0, "net_quote": 0.0, "wins": 0})
    for t in closed:
        ts = t.get("exit_time") or t.get("entry_time") or 0
        month = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m") if ts else "unknown"
        monthly[month]["trades"] += 1
        monthly[month]["net_quote"] += t.get("pnl_quote") or 0
        monthly[month]["wins"] += 1 if t["pnl_r"] > 0.02 else 0
    monthly_list = [
        {"month": m, "trades": v["trades"], "net_quote": round(v["net_quote"], 2),
         "win_rate": round(v["wins"] / v["trades"] * 100, 1) if v["trades"] else 0.0}
        for m, v in sorted(monthly.items())
    ]

    return {
        "trades": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": breakeven,
        "win_rate": round(win_rate, 1),
        "profit_factor": profit_factor,
        "net_r": round(net_r, 2),
        "net_quote": round(net_quote, 2),
        "max_drawdown_r": round(max_dd, 2),
        "average_r": round(net_r / len(closed), 3) if closed else 0.0,
        "expectancy_r": round(expectancy, 3),
        "avg_win_r": round(avg_win, 3),
        "avg_loss_r": round(avg_loss, 3),
        "max_consecutive_losses": max_consec,
        "long_perf": long_perf,
        "short_perf": short_perf,
        "trend_perf": trend_perf,
        "reversal_perf": reversal_perf,
        "per_timeframe": per_tf,
        "monthly": monthly_list,
        "equity_assumed": equity,
    }
