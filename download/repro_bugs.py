"""Repro of suspected orchestrator bugs in Easy Money Pro.

A) Rejected-but-alive reversal scenario re-persisted every bar ->
   IntegrityError (uq_signals_scenario_key) that aborts steps 9-11
   of _process (tracking/expiry/analysis) for that bar.
B) Break-even close in TARGET_1_HIT never reaches a terminal status ->
   pnl_r accumulates on every subsequent candle below BE.
C) (by code inspection) HTF structure state is never updated after init.
Run:  python /home/z/my-project/scripts/repro_bugs.py
"""
import os
import sys

DB = "/tmp/emp_repro.db"
os.environ["EMP_DATABASE_URL"] = f"sqlite:///{DB}"
if os.path.exists(DB):
    os.remove(DB)

sys.path.insert(0, "/home/z/my-project/review_extracted/mini-services/trading-engine")

from app.config import settings  # noqa: E402

settings.min_score = 250.0  # force every candidate to be REJECTED by score
settings.min_rr = 1.5

from app.db import Base, engine, SessionLocal  # noqa: E402
from app.models import Signal  # noqa: E402  (register tables BEFORE create_all)
print("DEBUG engine.url =", engine.url)
Base.metadata.create_all(bind=engine)
from sqlalchemy import inspect  # noqa: E402
print("DEBUG tables after create_all =", inspect(engine).get_table_names())

from app.market.store import CandleStore  # noqa: E402
from app.services.orchestrator import Orchestrator  # noqa: E402
from app.schemas import Candle, SetupCandidate, RegimeSnapshot  # noqa: E402
from app.models import Signal  # noqa: E402

orch = Orchestrator(CandleStore())

regime = RegimeSnapshot(regime="RANGING", adx=18.0, plus_di=10.0, minus_di=12.0,
                        atr=1.0, atr_pct=1.0, atr_percentile=50.0,
                        trend_direction="none", notes=[])

def mk_candles(n, base=100.0):
    out = []
    for i in range(n):
        p = base + 0.1 * (i % 5)
        out.append(Candle(t=1_700_000_000_000 + i * 900_000, o=p, h=p + 0.3,
                          l=p - 0.3, c=p + 0.05, v=10.0, closed=True))
    return out

ltf = mk_candles(120)
htf = mk_candles(40)

# Candidate that passes ALL gates (G1..G5) but will fail min_score=250
cand = SetupCandidate(
    direction="LONG", setup_type="REVERSAL",
    entry_low=99.0, entry_high=101.0, stop_loss=95.0, tp1=104.0, tp2=107.0,
    risk_reward=2.0, invalidation_level=94.5,
    sweep_level=101.2, mss_level=102.0,
    reasons=["synthetic"], scenario_key="REVERSAL|LONG|EQL|101.2|1700000000000",
    expires_at_ms=9_999_999_999_999, created_at_ms=1_700_000_000_000,
    status="ENTRY_READY",
)

st = type("S", (), {"trend": "range", "swings": [], "events": [],
                    "last_swing_high": None, "last_swing_low": None})()

print("=" * 70)
print("BUG A: repeated persistence of a score-rejected live scenario")
for attempt in (1, 2):
    try:
        orch._evaluate(cand, ltf, htf, "range", regime, st, None)
        print(f"  call #{attempt}: OK (no exception)")
    except Exception as e:
        print(f"  call #{attempt}: EXCEPTION -> {type(e).__name__}")
        msg = str(e).splitlines()[0][:120]
        print(f"            {msg}")

db = SessionLocal()
n_rows = db.query(Signal).count()
print(f"  rows in signals table: {n_rows}")

print("=" * 70)
print("BUG B: break-even close never terminal -> repeated pnl accumulation")
row = Signal(id="t1", scenario_key="SK2", symbol="XAUUSDT", timeframe="15m",
             direction="LONG", setup_type="REVERSAL", status="TARGET_1_HIT",
             entry_low=100.0, entry_high=101.0, stop_loss=100.5,  # BE stop = 100.5
             tp1=103.0, tp2=106.0, risk_reward=2.0, score=70.0, pnl_r=0.45)
db.add(row)
db.commit()

for bar in range(3):
    c = Candle(t=1_700_100_000_000 + bar * 900_000, o=100.8, h=101.0,
               l=100.3, c=100.4, v=10.0, closed=True)
    orch._track_trade(db, row, c)
    db.commit()
    print(f"  bar {bar + 1}: status={row.status} pnl_r={row.pnl_r} "
          f"closed_at={'set' if row.closed_at else 'None'}")
print("  -> each candle below BE adds pnl again (double counting)")
db.close()
