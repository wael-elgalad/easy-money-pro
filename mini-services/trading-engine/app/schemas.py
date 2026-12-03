"""Pydantic v2 API schemas (response/request contracts)."""
from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class InstrumentSpec(BaseModel):
    provider: str
    symbol: str
    product_type: str  # LinearPerp / Spot ...
    trading_status: str  # Trading / Closed ...
    base_asset: str
    quote_asset: str
    tick_size: float
    qty_step: float
    min_qty: float
    max_qty: float
    min_notional: float
    contract_multiplier: float = 1.0  # quote-ccy value of 1 qty unit
    taker_fee_rate: float
    maker_fee_rate: float
    fee_source: str = "provider-default (public tier 1)"
    verified_at: datetime


class Candle(BaseModel):
    t: int  # open time ms (UTC)
    o: float
    h: float
    l: float
    c: float
    v: float
    closed: bool = True


class MarketState(BaseModel):
    provider: str
    symbol: str
    price: Optional[float] = None
    change_pct_24h: Optional[float] = None
    best_bid: Optional[float] = None
    best_ask: Optional[float] = None
    ws_connected: bool = False
    last_update_ts: Optional[int] = None
    data_age_sec: Optional[float] = None
    stale: bool = True


class Level(BaseModel):
    price: float
    kind: str  # EQH | EQL | PDH | PDL | SESSION_HIGH | SESSION_LOW | SWING_HIGH | SWING_LOW
    side: str  # buy | sell (where resting liquidity sits)
    strength: float = 0.0
    touched_at: Optional[int] = None


class StructureEvent(BaseModel):
    index: int
    kind: str  # BOS | CHOCH | MSS
    direction: str  # bullish | bearish
    level: float
    is_mss: bool = False
    displacement: bool = False
    at_time: int


class SwingPoint(BaseModel):
    index: int
    price: float
    kind: str  # H | L
    label: Optional[str] = None  # HH | HL | LH | LL
    at_time: int


class StructureSnapshot(BaseModel):
    trend: str  # up | down | range
    swings: List[SwingPoint] = []
    events: List[StructureEvent] = []
    last_swing_high: Optional[float] = None
    last_swing_low: Optional[float] = None


class SweepEvent(BaseModel):
    level: float
    side: str  # buyside | sellside
    level_kind: str
    index: int
    at_time: int
    extreme: float  # the wick extreme that ran the level
    direction_hint: str  # bullish (sellside swept) | bearish (buyside swept)


class LiquiditySnapshot(BaseModel):
    levels: List[Level] = []
    sweeps: List[SweepEvent] = []
    equal_highs: List[float] = []
    equal_lows: List[float] = []
    prev_day_high: Optional[float] = None
    prev_day_low: Optional[float] = None
    session_highs: dict = {}
    session_lows: dict = {}


class RegimeSnapshot(BaseModel):
    regime: str  # TRENDING | RANGING | HIGH_VOLATILITY | LOW_VOLATILITY | TRANSITION
    adx: float
    plus_di: float
    minus_di: float
    atr: float
    atr_pct: float
    atr_percentile: float
    trend_direction: str  # up | down | none (from DI dominance)
    notes: List[str] = []


class ScoreComponent(BaseModel):
    key: str
    label: str
    score: float
    weight: float
    note: str


class GateCheck(BaseModel):
    name: str
    passed: bool
    detail: str
    mandatory: bool = True


class SignalScore(BaseModel):
    total: float
    components: List[ScoreComponent]
    gates: List[GateCheck]
    accepted: bool
    accept_reasons: List[str] = []
    reject_reasons: List[str] = []


class RiskPlan(BaseModel):
    valid: bool
    problems: List[str] = []
    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    tp1: Optional[float] = None
    tp2: Optional[float] = None
    risk_amount: Optional[float] = None
    position_size: Optional[float] = None
    notional: Optional[float] = None
    stop_distance: Optional[float] = None
    estimated_fees: Optional[float] = None
    net_r_tp1: Optional[float] = None
    net_r_tp2: Optional[float] = None
    net_r_sl: Optional[float] = None
    partial_plan: List[str] = []
    computations: List[str] = []


class SetupCandidate(BaseModel):
    """Output of Trend/Reversal engines before scoring & risk checks."""
    direction: Literal["LONG", "SHORT"]
    setup_type: Literal["TREND", "REVERSAL"]
    entry_low: float
    entry_high: float
    stop_loss: float
    tp1: float
    tp2: float
    risk_reward: float
    invalidation_level: float
    sweep_level: Optional[float] = None
    mss_level: Optional[float] = None
    reasons: List[str] = []
    scenario_key: str
    expires_at_ms: int
    created_at_ms: int
    status: str = "SETUP_DETECTED"  # SETUP_DETECTED | WATCH | MSS_CONFIRMED | WAITING_FOR_RETEST | ENTRY_READY


class SignalOut(BaseModel):
    id: str
    symbol: str
    timeframe: str
    direction: str
    setup_type: str
    status: str
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    stop_loss: Optional[float] = None
    tp1: Optional[float] = None
    tp2: Optional[float] = None
    risk_reward: Optional[float] = None
    invalidation_level: Optional[float] = None
    score: float = 0.0
    score_breakdown: dict = {}
    gates: list = []
    reasons: list = []
    rejection_reasons: list = []
    status_history: list = []
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    expiry_at: Optional[datetime] = None
    last_price: Optional[float] = None
    pnl_r: Optional[float] = None
    pnl_quote: Optional[float] = None
    user_notes: str = ""
    user_outcome: Optional[str] = None

    class Config:
        from_attributes = True


class NotificationOut(BaseModel):
    id: str
    kind: str
    severity: str
    title: str
    body: str
    signal_id: Optional[str] = None
    symbol: str = ""
    read: bool = False
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AnalyticsSummary(BaseModel):
    trades: int
    wins: int
    losses: int
    breakeven: int
    win_rate: float
    profit_factor: Optional[float]
    net_r: float
    net_quote: float
    max_drawdown_r: float
    average_r: float
    expectancy_r: float
    avg_win_r: float
    avg_loss_r: float
    max_consecutive_losses: int
    long_perf: dict = {}
    short_perf: dict = {}
    trend_perf: dict = {}
    reversal_perf: dict = {}
    per_timeframe: dict = {}
    monthly: List[dict] = []


class BacktestParams(BaseModel):
    timeframe: str = Field(default="15m")
    bars: int = Field(default=1500, ge=200, le=5000)
    equity: float = Field(default=10000, gt=0)
    risk_percent: float = Field(default=0.5, gt=0, le=5)
    min_rr: float = Field(default=1.5, ge=0.5)
    min_score: float = Field(default=55, ge=0, le=100)
    taker_fee_rate: float = Field(default=0.00055, ge=0)
    slippage_ticks: int = Field(default=1, ge=0)
    walk_forward_folds: int = Field(default=3, ge=1, le=6)
    allow_walk_forward: bool = True


class SettingsOut(BaseModel):
    timeframe: str
    risk_percent: float
    account_equity: float
    min_rr: float
    min_score: float
    alerts: dict
    strategies: dict
    display: dict
    demo_mode: bool


class SettingsIn(BaseModel):
    timeframe: Optional[str] = None
    risk_percent: Optional[float] = Field(default=None, gt=0, le=5)
    account_equity: Optional[float] = Field(default=None, gt=0)
    min_rr: Optional[float] = Field(default=None, ge=0.5, le=10)
    min_score: Optional[float] = Field(default=None, ge=0, le=100)
    alerts: Optional[dict] = None
    strategies: Optional[dict] = None
    display: Optional[dict] = None
    demo_mode: Optional[bool] = None
