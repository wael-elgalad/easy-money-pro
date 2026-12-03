// Easy Money Pro — shared frontend types (mirror of backend schemas)
export interface Candle {
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
  closed: boolean;
}

export interface InstrumentSpec {
  provider: string;
  symbol: string;
  product_type: string;
  trading_status: string;
  base_asset: string;
  quote_asset: string;
  tick_size: number;
  qty_step: number;
  min_qty: number;
  max_qty: number;
  min_notional: number;
  taker_fee_rate: number;
  maker_fee_rate: number;
  fee_source: string;
}

export interface MarketState {
  provider: string | null;
  provider_note: string;
  symbol: string;
  price: number | null;
  change_pct_24h: number | null;
  bid: number | null;
  ask: number | null;
  ws_connected: boolean;
  data_age_sec: number | null;
  stale: boolean;
  tick_size: number | null;
  trading_status: string | null;
}

export interface ScoreComponent {
  key: string;
  label: string;
  score: number;
  weight: number;
  note: string;
}

export interface GateCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface RiskPlan {
  valid: boolean;
  problems: string[];
  entry: number | null;
  position_size: number | null;
  notional: number | null;
  risk_amount: number | null;
  estimated_fees: number | null;
  net_r_tp1: number | null;
  net_r_tp2: number | null;
  net_r_sl: number | null;
  partial_plan: string[];
  computations: string[];
}

export interface Signal {
  id: string;
  scenario_key?: string;
  symbol: string;
  timeframe: string;
  direction: "LONG" | "SHORT" | string;
  setup_type: "TREND" | "REVERSAL" | string;
  status: string;
  entry_low: number | null;
  entry_high: number | null;
  stop_loss: number | null;
  tp1: number | null;
  tp2: number | null;
  risk_reward: number | null;
  invalidation_level: number | null;
  score: number;
  score_breakdown: { components?: ScoreComponent[]; gates?: GateCheck[]; risk_plan?: RiskPlan };
  gates: GateCheck[];
  reasons: string[];
  rejection_reasons: string[];
  status_history: { status: string; time: number; note: string }[];
  created_at: string | null;
  updated_at: string | null;
  expiry_at: string | null;
  last_price: number | null;
  pnl_r: number | null;
  pnl_quote: number | null;
  user_notes: string;
  user_outcome: string | null;
}

export interface RegimeSnapshot {
  regime: string;
  adx: number;
  plus_di: number;
  minus_di: number;
  atr: number;
  atr_pct: number;
  atr_percentile: number;
  trend_direction: string;
  notes: string[];
}

export interface AnalysisSnapshot {
  ready: boolean;
  regime?: RegimeSnapshot;
  structure?: {
    trend: string;
    events: { index: number; kind: string; direction: string; level: number; is_mss: boolean; displacement: boolean; at_time: number }[];
    swings: { index: number; price: number; kind: string; label: string | null; at_time: number }[];
    last_swing_high: number | null;
    last_swing_low: number | null;
  };
  liquidity?: {
    levels: { price: number; kind: string; side: string; strength: number }[];
    sweeps: { level: number; side: string; level_kind: string; at_time: number; extreme: number; direction_hint: string }[];
    prev_day_high: number | null;
    prev_day_low: number | null;
  };
  htf_trend?: string;
  atr?: number;
  bars_processed?: number;
  rejected_recently?: { direction: string; setup_type: string; score: number; reject_reasons: string[] }[];
  reversal_scenarios?: {
    direction: string;
    status: string;
    entry_low: number | null;
    entry_high: number | null;
    stop_loss: number | null;
    tp1: number | null;
    tp2: number | null;
    rr: number | null;
    reasons: string[];
  }[];
}

export interface Notification {
  id: string;
  kind: string;
  severity: string;
  title: string;
  body: string;
  signal_id: string | null;
  symbol: string;
  read: boolean;
  created_at: string;
}

export interface AppSettings {
  timeframe: string;
  risk_percent: number;
  account_equity: number;
  min_rr: number;
  min_score: number;
  alerts: Record<string, boolean>;
  strategies: Record<string, boolean>;
  display: Record<string, boolean | string>;
  demo_mode: boolean;
}

export interface SplitPerf {
  trades: number;
  win_rate: number;
  net_r: number;
  profit_factor: number | null;
}

export interface BacktestSummary {
  trades: number;
  win_rate: number;
  profit_factor: number | null;
  net_r: number;
  max_drawdown_r: number;
  expectancy_r: number;
}

export interface BacktestReport extends BacktestSummary {
  wins: number;
  losses: number;
  breakeven: number;
  net_quote: number;
  average_r: number;
  avg_win_r: number;
  avg_loss_r: number;
  max_consecutive_losses: number;
  long_perf: SplitPerf;
  short_perf: SplitPerf;
  trend_perf: SplitPerf;
  reversal_perf: SplitPerf;
  per_timeframe: Record<string, SplitPerf>;
  monthly: { month: string; trades: number; net_quote: number; win_rate: number }[];
  params: Record<string, unknown>;
  no_lookahead: Record<string, string>;
  walk_forward?: {
    folds: { fold: number; chosen_params: Record<string, number>; is_expectancy_r: number; os: BacktestSummary }[];
    out_of_sample: BacktestSummary;
    note: string;
  } | { skipped: string };
}

export type AnalyticsData = BacktestReport;
