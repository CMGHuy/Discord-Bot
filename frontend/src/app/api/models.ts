/* The /api/v1 contract, in TypeScript.
 *
 * Spec `2026-08-08-v11-admin-rest-api-design.md` Decision 6: **there is no
 * OpenAPI document and no code generation.** These interfaces are written by
 * hand, and what keeps them honest is `tests/admin/api_v1_contract.py` plus
 * the per-endpoint contract tests -- those assert types rather than mere key
 * presence, and fail on an undeclared key as loudly as on a missing one. So
 * a field renamed, retyped or added on the Python side breaks a Python test,
 * and that test is the reminder to come and edit this file.
 *
 * That means one rule when editing here: **mirror the contract test, not the
 * endpoint's current output.** The two agree today; when they disagree, the
 * test is the contract and the endpoint has a bug.
 *
 * `number | null` appears everywhere because most of this data is derived
 * from trades that may not have closed, priced, or been sized yet. It is
 * NULLABLE_NUMBER in the Python contract, and collapsing it to `number` here
 * would push a runtime `null` into arithmetic that TypeScript said was safe.
 */

/* -- envelopes ---------------------------------------------------------- */

/** The one collection envelope. `total` is the count after filtering but
 *  BEFORE slicing -- it is the pager's denominator, not `items.length`. */
export interface Collection<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
}
/* -- v201: live market values ------------------------------------------ */

/** The per-response summary of how fresh a payload's prices are. */
export interface MarketMeta {
  as_of: string | null;
  refreshing: boolean;
  stale_count: number;
  missing_count: number;
  incomplete: boolean;
  computed_at?: string | null;
  stale_inputs?: boolean;
  source: 'request' | 'snapshot';
  error: string | null;
}

/** One symbol's latest price from `GET /market/updates`. */
export interface QuoteUpdate {
  symbol: string;
  price: number | null;
  as_of: string | null;
  refreshing: boolean;
  error: string | null;
  /** v248: when the error was recorded (ISO UTC), null when none; compared with the price's as_of. */
  error_at: string | null;
}

export interface SnapshotUpdate {
  key: string;
  computed_at: string | null;
  stale_inputs: boolean;
  refreshing: boolean;
  error: string | null;
}

/** v266: the server's 23/5 clock (`session.session_phase`, New York time). */
export type MarketPhase = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'pause' | 'closed';

export interface MarketStatus {
  /** The three-state contract; under 23/5 the 20:00-04:00 night still reads `closed`. */
  session: 'regular' | 'extended' | 'closed';
  /** v266: absent from an older server. */
  phase?: MarketPhase;
  last_close_at: string | null;
  stale_price_s: number | null;
  stale_snapshot_s?: number | null;
  heartbeat: {
    beat_at: string | null;
    cadence_s: number;
    stalled: boolean;
    /** v266: cumulative count of daily bars the RTH guard held out of the cache. */
    rth_guard_mismatches?: number;
    /** v266: cumulative count of bars with a discrepancy nothing outside 04:00-20:00 explains (logged, never held). */
    rth_guard_unexplained?: number;
  };
}

export interface MarketUpdates {
  cursor: string;
  quotes: QuoteUpdate[];
  snapshots?: SnapshotUpdate[];
  status: MarketStatus;
}

/** v248: prev_close = a held row priced from the last daily close (no live trade yet); absent means live. */
export type PriceKind = 'live' | 'prev_close';

/** The price fields a row carries. All optional so an older server and every
 *  existing literal still type-check. */
export interface RowQuoteFields {
  current_price?: number | null;
  price_as_of?: string | null;
  price_age_s?: number | null;
  price_refreshing?: boolean;
  price_error?: string | null;
  /** v248: when `price_error` was recorded. */
  price_error_at?: string | null;
  /** v248: sent on held door rows only. */
  price_kind?: PriceKind;
  /** Sent only while `current_price` is null: the last cached daily close and its
   *  bar date (YYYY-MM-DD). Shown greyed as a close, never as a live price. */
  last_close?: number | null;
  last_close_date?: string | null;
}

export interface TradeCollection extends Collection<TradeRow> { prices_as_of?: string | null; market_meta?: MarketMeta; }

/** The one error body. `code` is stable and may be branched on; `message` is
 *  for humans and may change freely. */
/* -- session ------------------------------------------------------------ */

export type Role = 'admin' | 'viewer';

export interface Identity {
  authenticated: boolean;
  username: string | null;
  /** v207: who the session is; null when anonymous, and when an older server omits it, so the SPA shows the viewer layout. */
  role: Role | null;
}

/** One viewer account as every `/api/v1/users` endpoint returns it (V207-6).
 *  The server never sends the password hash or `credential_version`, so
 *  neither exists here. */
export interface AdminUser {
  id: number;
  username: string;
  role: 'viewer';
  disabled: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface Health {
  ok: boolean;
  versions: Versions;
  /** SR58 — whether the US market is open right now.
   *
   *  On `/health` rather than `/dashboard` because "are these prices live"
   *  is a global fact: the indicator sits beside the connection status in
   *  the shell, which must not depend on a workspace being open. */
  market_active: boolean;
  /** The account's currency symbol — `CURRENCY_SYMBOL`, which defaults to
   *  `€`. Here for the same reason `market_active` is: it applies to every
   *  account-level figure the SPA renders, so a workspace endpoint would be
   *  the wrong owner. NOT per-ticker — `ChartResponse.currency` is that, and
   *  it can legitimately differ per instrument. */
  currency: string;
}

export interface Versions {
  ui: string;
  bot: string;
  last_updated: string | null;
}

/* -- trades ------------------------------------------------------------- */

/** v267 spec § 4: how the entry order rests (`swingbot/core/presentation/order_line.py::order_mode`). */
export type OrderMode = 'ext' | 'rth' | 'moo';

/** v267 V267-22: the order line of a plan row (`order_line_doc`). `cancel_by`
 *  is an ISO instant (20:00 New York under the 23x5 model), null when the
 *  entry is not resting; `earnings_note` is always null on page loads (the row
 *  never fetches earnings; the Discord alert carries it). */
export interface OrderLine {
  entry: number;
  stop: number;
  target: number;
  mode: OrderMode;
  /** The server's wording for the mode (it knows the session model); optional for older rows. */
  mode_text?: string;
  cancel_by: string | null;
  earnings_note: string | null;
}

/** A row in the trades list. The union of plan-backed and legacy positions:
 *  `origin` says which, and every field either side lacks is null. */
export interface TradeRow extends RowQuoteFields {
  id: string;
  origin: string;
  status: string;
  ticker: string;
  direction: string;
  strategy: string | null;
  horizon: string | null;
  tier: string | null;
  badge: string | null;
  /** v86 -- the cohort risk verdict: `COHORT_POOR` / `COHORT_STRONG` /
   *  `COHORT_TYPICAL` / `COHORT_UNKNOWN`. Never null -- a pre-v86 record or
   *  an unstamped plan reports `COHORT_UNKNOWN` server-side rather than a
   *  field every caller would have to null-check separately from `badge`.
   *  Optional here (not on every existing fixture) so a spec written before
   *  this field existed is not forced to grow it. */
  cohort_label?: string;
  /** The numbers behind `cohort_label` -- `regime2_state`, `win_rate`,
   *  `expectancy_r`, `n_live`, `n_backtest`, `run_date`. `{}` only for a plan
   *  issued before the cohort registry existed, or whose risk-feature
   *  stamping otherwise never ran. A `COHORT_UNKNOWN` plan issued against a
   *  real registry is still stamped with the full dict (it just fell below
   *  the registry's N floor) -- `n_live`/`n_backtest` can be 0 there, and a
   *  reader must treat that as "not enough data", not compute a WR/ExpR line
   *  off the zeroed stats. Untyped like `TradeDetailFields`'s other stat
   *  bags (`badge_stats`, `confidence_breakdown`) -- the shape varies by
   *  which cohort branch stamped it. */
  cohort_stats?: Record<string, unknown>;
  confidence_level: number | null;
  confidence_score: number | null;
  quality_score: number | null;
  entry: number | null;
  stop_loss: number | null;
  /** v166 -- the plan's ORIGINAL risk stop. `stop_loss` is the working
   *  (trailing) stop once a plan is PARTIAL; this is the stop the position
   *  was sized against, so risk per share and "$ at risk" read it first.
   *  The API always sends it (null on a row with no stop). Optional here,
   *  like `cohort_label`, so a typed fixture written before this field
   *  existed is not forced to grow it. */
  risk_stop?: number | null;
  target: number | null;
  /** TP1 as planned, in every status. `target` is the live target (TP2 once a
   *  PARTIAL runner has banked TP1), so a "Target 1" label reads this. Optional
   *  like `risk_stop`; readers fall back to `target`. */
  target1?: number | null;
  target2: number | null;
  /** The TP1 leg's own fraction/fill-price/R once a PARTIAL plan has banked
   *  it. All three null until then; a legacy trade never scale-outs so
   *  always null. */
  banked_fraction: number | null;
  banked_exit_price: number | null;
  banked_r: number | null;
  /** v189 B3: the banked legs' share of the TRADE's R -- sum of fraction x
   *  leg R (+1.00R for TP1 +2.00R on 50%). `banked_r` keeps its meaning, the
   *  TP1 leg's own R. Optional so pre-v189 fixtures stay valid. */
  banked_contribution_r?: number | null;
  risk_reward: number | null;
  shares: number | null;
  /** v189 B1: the ORIGINAL position size, before any leg closed. `shares`
   *  is the remaining count on a priced open PARTIAL, so a banked-leg dollar
   *  figure multiplies this, never `shares`. Optional like `risk_stop`. */
  entry_shares?: number | null;
  /** The share count still exposed to price movement right now -- `entry_shares`
   *  is the ORIGINAL size at open; a live P&L dollar figure has to scale by this
   *  instead. Equal to `shares` until a leg has realized. */
  open_shares: number | null;
  position_value: number | null;
  current_price: number | null;
  /** True when `current_price` did not come from a live intraday tick this
   *  request -- yfinance's fast_info fallback, or a last-known-good cache
   *  entry served past its TTL (`admin/api_v1/trades.py::_attach_current_
   *  prices`). The MRNA incident (2026-09-18): a fallback echoed yesterday's
   *  close during premarket and the status bar read "Near stop-loss" for a
   *  position that never actually touched it. Always present, never null --
   *  false when there is no price at all. */
  current_price_stale: boolean;
  /** v171 D2: seconds since `current_price` was fetched, from the shared
   *  cache; null when unknown (pre-v171 server, layer off). */
  price_age_s?: number | null;
  /** ISO-8601 UTC instant of that fetch. */
  price_as_of?: string | null;
  exit_price: number | null;
  realized_pnl_amount: number | null;
  /** v194 B7: no exchange rate for the exit date; `realized_pnl_amount` is then null. */
  fx_missing?: boolean;
  pnl_pct: number | null;
  r_multiple: number | null;
  held_hours: number | null;
  opened_at: string | null;
  closed_at: string | null;
  has_note: boolean;
  /** Whether this row's CURRENT status was entered today (Europe/Berlin
   *  calendar day). See the `today` query param on `TradeQuery` below. */
  today: boolean;
  /* SR53 — the plan's own numbers, so a row that has not filled is not mostly
     nulls. `opened_at` and `held_hours` describe an execution; these describe
     the plan. Null on a legacy row, which never had a plan. */
  created_at: string | null;
  trigger_price: number | null;
  /** v267: the order line (Handoff 13). Null on a legacy row; absent from an
   *  older server, so optional. */
  order_line?: OrderLine | null;
  follow_score: number | null;
  /* SR7 — the status bar, computed server-side so the cell draws rather than
     calculates, and so the arithmetic lives next to the bot's own near-close
     alerts instead of being reimplemented here. `progress_band` names which
     pair of tokens to interpolate between; no colour crosses the wire. */
  progress_pct: number | null;
  entry_pct: number | null;
  progress_band: 'toward_stop' | 'neutral' | 'toward_target' | null;
  blink_seconds: number | null;
  status_label: string;
  target_is_banked_tp1: boolean;
  stop_kind: 'risk' | 'trailing' | 'derived_floor';
  bar_kind: 'progress' | 'approach' | 'trailing' | 'none';
  /** Best price since TP1 -- the 100% end of a trailing runner's bar (0% is
   *  the trailing stop). Server-side input to `progress_pct`; null until the
   *  runner has recorded one and on every row that is not a runner. */
  runner_best?: number | null;
  /** Trailing runner only: P&L % vs the original fill if the trailing stop
   *  is hit (bar 0%) and at the best price since TP1 (bar 100%). */
  stop_pnl_pct?: number | null;
  best_pnl_pct?: number | null;
  /** v177 -- the plan's ORIGINAL TP1, on a PARTIAL trailing-runner row only
   *  (the Plan cell's line 1); null everywhere else, leg rows included. */
  tp1?: number | null;
  /** v177 -- a CLOSED plan that banked TP1 and then closed its runner: the
   *  runner's actual exit price and what closed it (the runner leg's reason,
   *  `giveback`, or `manual`). Null on every other row. */
  runner_exit_price?: number | null;
  runner_exit_reason?: string | null;
  floor_r: number | null;
  price_r: number | null;
  headroom_r: number | null;
  distance_to_trigger_r: number | null;
  bars_to_expiry: number | null;
  /** Which row this is out of how many, when a scaled-out position has
   *  been split into one row per leg (v79). 0/1 for every row that
   *  isn't split. */
  leg_index: number;
  leg_total: number;
  /** v194 B3: what closed this leg (the stored leg's `reason`, `giveback`
   *  for a v176 give-back stop); null on a row that is not a leg, or a leg
   *  with no recorded reason. Optional: older payloads omit it. */
  leg_exit_reason?: string | null;
  /** v253: why a CLOSED or CANCELLED plan row ended -- the stored reason of
   *  the plan's last status transition (`loss`, `scratch`, `tp1_runner_be`,
   *  `tp1_runner_trail`, `win`, `tp1_runner_tp2`, `expired`, `invalidated`,
   *  `gap_through_stop`, `manual`, ...; unknown strings pass through). Null
   *  on every other status and on legacy rows. Optional: older payloads omit
   *  it. Read by the attention cues (`ui/attention/attention.ts`). */
  close_reason?: string | null;
  /** v255: set on a CLOSED plan row only, leg rows included; null elsewhere
   *  and on legacy rows. Optional: older payloads omit it. */
  closed_fills?: ClosedFills | null;
}

/** v255: the chart's fill markers on a closed trade, where `banked_*` is null. */
export interface ClosedFills {
  /** The TP1 fill of a trade that scaled out; null when it never did. */
  tp1: { exit_price: number | null; r: number | null; fraction: number } | null;
  /** The whole trade's blended R (a leg row's `r_multiple` is the leg's). */
  trade_r: number | null;
  /** The stop in force at the close: the working stop, else the original. */
  stop: number | null;
}

export type GateKey = 'rs' | 'regime' | 'earnings';

export interface GatePart {
  label: string;
  value: number | string | null;
}

export interface GateRow {
  key: GateKey;
  label: string;
  value: number | string | null;
  threshold: number | null;
  margin: number | null;
  applies: boolean;
  parts: GatePart[];
  note: string | null;
}

export interface CalendarRow {
  date: string;
  kind: 'opex_monthly';
  label: string;
}

/** The heavy half of a trade, fetched only for the detail view.
 *
 *  One shape for both origins on purpose: the server fills the plan-only
 *  fields with null for legacy records rather than returning two shapes, so
 *  the Plan tab is one component instead of a component and a branch. */
/** v171 D2: the quote a posted plan was built from (V171-17 plan fields,
 *  V171-18 trade `quote`). `age_s` is fetch-to-persist, the D5 5 s clock.
 *  Absent (null on `detail.quote`) before v171: the page reads n/a. */
export interface QuoteStamp {
  at: string | null;
  kind: string | null;
  age_s: number | null;
  session: string | null;
  confirmed: boolean | null;
  /** v262: the server's freshness line (`freshness.label_line`): still-stale
   *  age, last close or delayed feed; null when there is nothing to say,
   *  absent before v262. */
  label?: string | null;
}

/** v183: a stamped short's order-block sizing (`_gap_sizing_detail`,
 *  swingbot/admin/api_v1/trades.py). `line` is the alert's own gap-risk
 *  wording; null for a rule-stop short. */
export interface GapSizingDetail {
  rule: string;
  up_gap_p99_pct: number | null;
  shares: number | null;
  risk_amount: number | null;
  gap_risk_amount: number | null;
  gap_sized: boolean;
  line: string | null;
}

export interface TradeDetailFields {
  /** The underlying trade record's id. The plan id is the public identity,
   *  but close/cancel/delete act on this one. Null when no trade was ever
   *  opened for the plan. */
  trade_id: string | null;
  /** The journal note's TEXT, for the Notes tab to render and edit.
   *
   *  The row's `has_note` only answers whether one exists. Without this the
   *  tab could write through `PUT /trades/{id}/note` and never read back what
   *  it wrote. Null both when there is no note and when the position has no
   *  journal entry at all -- entries are written at close, so an open trade
   *  usually has none, and the tab renders that as a state rather than an
   *  error. */
  note: string | null;
  created_at: string | null;
  plan_source: string | null;
  entry_type: string | null;
  trigger_price: number | null;
  expiry_bars: number | null;
  tp1_fraction: number | null;
  breakeven_trigger_fraction: number | null;
  trail_atr_mult: number | null;
  working_stop: number | null;
  runner_high_close: number | null;
  stop_mult_applied: number | null;
  quality_breakdown: unknown[];
  badge_stats: Record<string, unknown>;
  status_history: unknown[];
  legs_realized: unknown[];
  legs: unknown[];
  confidence_breakdown: unknown;
  explanation: string | null;
  confirmed_by: string[];
  target_sources: string[];
  stop_sources: string[];
  target2_sources: string[];
  sizing_mode: string | null;
  account_balance_after: number | null;
  entry_context: Record<string, unknown>;
  risk_features: Record<string, unknown>;
  cohort_label: string | null;
  confidence_points: Record<string, number> | null;
  confidence_unevaluated: string[];
  gates: GateRow[];
  sessions_since_created: number | null;
  expires_on: string | null;
  time_exit_on: string | null;
  calendar: CalendarRow[];
  hold_cap_bars: number | null;
  acceptance_level: number | null;
  /** v171 D2: the quote the plan was built from; null before v171. */
  quote?: QuoteStamp | null;
  /** v183: the alert's squeeze/earnings/ex-div lines, from the snapshot saved
   *  when it went out; null for longs and pre-v183 plans. Optional so older
   *  fixtures stay valid. */
  risk_notice_lines?: string[] | null;
  /** v183: see GapSizingDetail; null for longs and unstamped shorts. */
  gap_sizing?: GapSizingDetail | null;
}

/** `GET /trades/:id` -- a list row plus the heavy fields. */
export interface TradeDetail extends TradeRow {
  detail: TradeDetailFields;
  market_meta?: MarketMeta;
}

export interface TradeNote {
  id: string;
  note: string;
}

/** Filters the list endpoint accepts. A parameter it does not know is a 400,
 *  not a silent no-op -- a silently ignored filter is how a filter that has
 *  stopped working survives to production. */
/** One plan a delete ended (v189 A7): a waiting plan cancelled, or a held
 *  position closed with no P&L. */
export interface EndedPlanRow {
  plan_id: string;
  ticker: string;
  status_before: string;
  status_after: string;
}

/** `POST /trades/clear-open`. The count is what the confirmation reports --
 *  "cleared" without a number cannot be told from "there was nothing to
 *  clear". v189 A7: `ended` lists the plans the delete ended and `notice`
 *  says what that means ("" when nothing ended). Both optional so a reply
 *  from a pre-v189 server still reads. */
export interface ClearResult {
  removed: number;
  ended?: EndedPlanRow[];
  notice?: string;
}

/** `POST /trades/clear-history` since v189 A6: an archived full reset.
 *  `archive` is a file NAME on the server's data volume, never a path. */
export interface ClearHistoryResult {
  removed: number;
  removed_plans: number;
  archive: string;
  throttle: { multiplier: number; paused: boolean };
  kill_switch: boolean;
  notice: string;
}

/** What POST /trades/close-open reports. `failed` is separate from `closed`
 *  on purpose: a partial success has to be able to say so. */
export interface CloseOpenResult {
  closed: number;
  failed: number;
  tickers: string[];
}

/** `?scope=` on POST /trades/close-open -- which of the two closeable
 *  statuses (ACTIVE, PARTIAL) a bulk close actually closes. Omitted (the
 *  default) matches 'open_partial': both. */
export type CloseScope = 'open' | 'partial' | 'open_partial';

export interface TradeQuery {
  page?: number;
  per_page?: number;
  /** `field` or `-field` for descending. Closed set -- see SORTABLE. */
  sort?: string;
  status?: string;
  /** How it ended: win | loss | open | closed. `status` normalises win and
   *  loss to CLOSED, so this is the only way to separate them. */
  outcome?: string;
  ticker?: string;
  strategy?: string;
  horizon?: string;
  direction?: string;
  tier?: string;
  origin?: string;
  has_note?: boolean;
  /** SR52. VALIDATED or WEAK, compared case-insensitively server-side. */
  badge?: string;
  /** SR52. The 1-5 level. Named `confidence` in the URL and stored as
   *  `confidence_level` on the row; `_FILTER_KEYS` bridges the two. */
  confidence?: string;
  /** Whether this row's CURRENT status was entered today (Europe/Berlin
   *  calendar day). The Dashboard lifecycle strip's date scope, sent
   *  alongside `status` from a card click so Today/Today+open narrows all
   *  five statuses the same way the strip's own counts do -- not just
   *  CLOSED/CANCELLED. Tri-state like `has_note`: absent means unfiltered. */
  today?: boolean;
  /** v85 D32. The opened-at range -- inclusive on both ends, `YYYY-MM-DD`,
   *  camelCase here because this is the store's own query slice; `ApiClient`
   *  maps the pair to `opened_from`/`opened_to` on the wire. A `null` bound
   *  drops that parameter entirely rather than sending it empty, the same
   *  convention every other filter in this interface follows. */
  openedFrom?: string | null;
  openedTo?: string | null;
  /** Closed-tab half-open window of aware ISO instants; both or neither.
   *  ApiClient maps these to closed_from/closed_to, omitting null bounds. */
  closedFrom?: string | null;
  closedTo?: string | null;
}

export const TRADE_SORTABLE = [
  'opened_at', 'closed_at', 'ticker', 'status', 'pnl_pct', 'r_multiple',
  'entry', 'exit_price', 'held_hours', 'realized_pnl_amount',
  // SR53. A ranking is a column nobody wants unsorted, and `created_at` is the
  // only time an unfilled plan has to sort by.
  'created_at', 'follow_score',
] as const;

/* -- dashboard ------------------------------------------------------------ */

export interface EquitySeries {
  points: unknown[];
  change_pct: number | null;
  /** v204: `source: "snapshot"`, or null/absent when the series build failed. */
  market_meta?: MarketMeta | null;
}

export interface Dashboard {
  market_meta?: MarketMeta;
  account_balance: number | null;
  open_pnl_pct: number | null;
  /** Sum of shares x (price - entry) over open positions; null when none has a share count. */
  open_pnl_amount: number | null;
  /** v194 B7: closes and positions left out of the money figures for want of a rate (main ledger). */
  fx_missing_count?: number;
  /** v189 B4: `heat.open_heat` -- the figure the scanner gates new alerts on
   *  (was `risk_used_pct`). */
  heat_enforced_pct: number | null;
  /** v189 B4: what fills at the current working stops would still lose below
   *  entry, filled positions only, floored at 0 per position. Display only;
   *  never a gauge against `risk_cap_pct`. Null when unknown. */
  risk_of_loss_pct: number | null;
  risk_of_loss_amount: number | null;
  risk_cap_pct: number | null;
  open_trades: number;
  avg_confidence: number | null;
  win_rate: number | null;
  win_rate_n: number;
  expectancy_r: number | null;
  expectancy_n: number;
  payoff_ratio: number | null;
  equity_30d: EquitySeries;
  position_premium: Record<string, unknown>;
  /** SR53 — the five plan-lifecycle counts, keyed by status. Loosely typed
   *  like `position_premium`: the statuses come from `PlanStatus` on the Python
   *  side, and an empty object is what a failed collector returns. */
  lifecycle: Record<string, unknown>;
  /** Applied scope; range bounds are echoed as UTC ISO instants, null otherwise. */
  scope: { mode: DashboardScope; from?: string | null; to?: string | null };
  /** SR58 — realised P&L over the scoped closes. Amounts are null, never 0,
   *  when nothing closed: "nothing closed today" and "closed exactly flat"
   *  are different facts. */
  realized: {
    amount: number | null;
    pct: number | null;
    n: number;
    wins: number;
    losses: number;
    fx_missing_count?: number;
  };
  /** The plan-lifecycle diagram's "Expires" definition names this number --
   *  projected from the server's own DEFAULT_EXPIRY_BARS constant rather
   *  than the SPA hardcoding a second copy that could drift from it. */
  default_expiry_bars: number;
  /** v217 (v205 P3-a): today's figures inside a wider-scope response (modes
   *  `all` and `range` only), so the SPA needs no second `mode=today` call.
   *  Missing on modes `active`/`today` and on a backend older than v217. */
  today?: DashboardToday;
}

/** v217: `Dashboard.today` -- the same two blocks `GET /dashboard?mode=today`
 *  answers, computed from the same trades. A day with no closes is a
 *  measured zero (`n: 0`, amounts null), never a missing block. */
export interface DashboardToday {
  realized: Dashboard['realized'];
  lifecycle: Dashboard['lifecycle'];
}

/** Date scopes: active is today plus open positions, today is the Berlin
 *  day, all is every day, range carries a half-open window of aware instants. */
export type DashboardScope = 'active' | 'today' | 'all' | 'range';

/* -- analytics ---------------------------------------------------------- */

/**
 * `GET /analytics/snapshot` — the pre-built analytics blob, forwarded verbatim
 * (`api_v1/analytics.py:44-48`).
 *
 * **This name used to describe something else entirely.** Until SR50 it held
 * the six relocated Dashboard metrics — `wins`, `losses`, `avg_realized_pct`
 * and so on — which are the `relocated` block of `/analytics/performance`, not
 * this endpoint's response at all. `analyticsSnapshot()` declared that type
 * and would have mis-shaped every field it returned; the mistype never bit
 * because no store ever called the method. That is the same fact the parity
 * audit recorded from the other side.
 *
 * Loosely typed on purpose, for the reason the Dashboard's two loose fields
 * give: `swingbot/core/analytics` owns these shapes, and pinning an interface
 * to them would make every backend tweak a compile error in the client. The
 * narrowing happens once, in `AnalyticsStore`.
 *
 * `by` is keyed by the ten dimensions in `aggregate.py:DIMENSIONS` — strategy,
 * horizon, tier, badge, confidence, direction, dow, month, ticker, source —
 * each holding one `StatRow` per group.
 */
export interface AnalyticsSnapshot {
  market_meta?: MarketMeta;
  built_at: string | null;
  overall: Record<string, unknown>;
  equity_curve: { points?: unknown[]; skipped_n?: number } | null;
  drawdown: unknown[];
  rolling_wr: unknown[];
  by: Record<string, unknown[]>;
  calibration: Record<string, unknown>;
  r_multiples: unknown[];
}

/** A histogram bucket. Empty interior buckets are present with `count: 0` —
 *  dropping them would let the chart silently redraw its own x-axis. */
export interface HistogramBucket {
  lo: number;
  hi: number;
  count: number;
}

/** One holding-period band. `win_rate` is null (never 0) for an empty band. */
export interface HoldingBucket {
  bucket: string;
  n: number;
  win_rate: number | null;
  avg_return_pct: number | null;
}

/**
 * SR54 — every figure `stats.html` used to derive in browser JS.
 *
 * All of it is `number | null`, and null means "not enough data", never zero.
 * The workspace must render null as an em dash rather than coercing: a fresh
 * account showing "Calmar 0.00" reads as a measured result, not an empty one.
 *
 * `win_rate` and `expectancy_r` appear BOTH here and at the top level of
 * `AnalyticsPerformance`. That is deliberate, not duplication: the top-level
 * pair is the account's all-time record, and this pair is scoped by the
 * selected date range.
 */
export interface AnalyticsDerived {
  avg_win_pct: number | null;
  avg_loss_pct: number | null;
  total_return_pct: number | null;
  annualised_return_pct: number | null;
  calmar: number | null;
  volatility_ann_pct: number | null;
  trades_per_month: number | null;
  pct_in_market: number | null;
  sharpe_ann: number | null;
  sortino_ann: number | null;
  win_rate: number | null;
  expectancy_r: number | null;
  /** v94 T1 additions below. Every real response carries all four -- they
   *  are optional here (rather than widening `EMPTY_DERIVED` and every
   *  existing `AnalyticsDerived` test fixture across the codebase, which
   *  T1's brief keeps out of scope) so a fixture that predates them still
   *  type-checks; `overview.ts` reads each with `?? null`, which already
   *  treats "absent" and "null" the same way a fixture gap should. */
  /** Gross realised win / |gross realised loss|, unitless like
   *  `sharpe_ann`/`sortino_ann` beside it (`metrics.profit_factor`, scoped). */
  profit_factor?: number | null;
  /** The Outcome panel's Avg win/Avg loss/Payoff rows. R-based (mean of the
   *  R-multiples on each side), not the P&L-percent `avg_win_pct`/
   *  `avg_loss_pct` above -- those answer a different question. `payoff_r`
   *  is `avg_win_r / |avg_loss_r|` over that SAME R-multiples list
   *  (`metrics.payoff_ratio`), never re-derived. */
  avg_win_r?: number | null;
  avg_loss_r?: number | null;
  payoff_r?: number | null;
}

/** One closed trade, cumulative in R (v85 D39, R9-01). `drawdown_r` is
 *  peak-to-current, non-negative. Ordered by close date, not calendar day --
 *  a day with no closes is a missing observation, not a flat one. */
export interface EquityCurvePoint {
  date: string;
  cum_r: number;
  drawdown_r: number;
  cum_pnl: number;
  cum_pct: number | null;
}

export type LedgerScope = 'main' | 'weak' | 'both';
export type AnalyticsUnit = 'r' | 'pct' | 'money';
export interface BookScope { from: string | null; to: string | null; ledger: LedgerScope; strategy: string | null; horizon: string | null; direction: string | null; }
export interface Scoped { scope: BookScope; n: number; }

export interface AnalyticsEquityCurve extends Scoped {
  market_meta?: MarketMeta;
  points: EquityCurvePoint[];
  points_n: number;
  as_of: string | null;
  /** v194 B7: rows left out of the money figures (no exchange rate for the exit date). */
  fx_missing_count?: number;
}

/** v255 -- one bin of `GET /analytics/r-histogram`: half-open [lo, hi) in R.
 *  `lo` null is the open bin below −2R, `hi` null the open bin at +4R and
 *  above. Fourteen bins whenever `n > 0`, none when the scope is empty. */
export interface RHistogramBin { lo: number | null; hi: number | null; n: number; }

/** v255 -- realised R of the scope's closed trades. `n` counts trades with a
 *  computable R (the bins sum to it); `skipped_n` the closed trades without
 *  one, never folded in as 0R. `mean_r_ex_top` drops the single best trade;
 *  null below two trades. */
export interface AnalyticsRHistogram extends Scoped {
  bins: RHistogramBin[];
  mean_r: number | null;
  median_r: number | null;
  mean_r_ex_top: number | null;
  skipped_n: number;
  as_of: string | null;
}

export interface DailyRTrade { trade_id: string; ticker: string; strategy: string; r: number; }

/** One close day (UTC, `pnl_calendar.day_of`): summed trade R and its trades. */
export interface DailyRDay { date: string; r: number; n: number; trades: DailyRTrade[]; }

/** v255 -- `GET /analytics/daily-r`, days ascending. `closing_days` drives
 *  the heatmap's colour-cap rule (P95 only at 20 days or more). */
export interface AnalyticsDailyR extends Scoped {
  days: DailyRDay[];
  closing_days: number;
  skipped_n: number;
  as_of: string | null;
}

/* -- v208: the Benchmark tab. Percentages (1.02 = +1.02 %), never fractions. -- */
export type BenchmarkRange = '1W' | '1M' | '3M' | 'YTD' | '1Y' | 'All';
export type BenchmarkIndexKey = 'SPY' | 'QQQ' | '^IXIC' | '^DJI';
export type BenchmarkKey = 'bot_account' | 'bot_deployed' | BenchmarkIndexKey;
/** `reason` is shown verbatim when `value` is null ("needs ≥ 20 sessions", "no variance", ...). */
export interface BenchmarkStat { value: number | null; n: number; reason: string | null; }
export interface BenchmarkEstimate extends BenchmarkStat { se?: number | null; t?: number | null; headline?: boolean; }
export interface BenchmarkPoint {
  date: string; cum_pct: number | null; day_pct: number | null; span: number;
  missing: boolean; proxy: boolean; approx: boolean; clipped: boolean;
}
export interface BenchmarkSeries {
  key: BenchmarkKey; label: string; kind: 'bot' | 'index'; total_return: boolean; points: BenchmarkPoint[];
}
export interface BenchmarkTodayLine { pct: number | null; final: boolean; }
export interface BenchmarkToday { session: string | null; final: boolean; as_of: string | null; lines: Partial<Record<BenchmarkKey, BenchmarkTodayLine>>; }
export interface BenchmarkSeriesStats {
  total_pct: BenchmarkStat; max_dd_pct: BenchmarkStat; sharpe: BenchmarkStat;
  money_dd?: BenchmarkStat; losing_streak?: number; approx_share?: number | null;
}
export interface BenchmarkVs { lead_pp: BenchmarkStat; beta: BenchmarkEstimate; alpha: BenchmarkEstimate; }
export interface BenchmarkCapture {
  index: BenchmarkIndexKey; up_pct: BenchmarkStat; down_pct: BenchmarkStat; ratio: BenchmarkStat;
  up_n: number; down_n: number;
  beat: { up_days: number; up_beat: number; down_days: number; down_beat: number };
}
export interface BenchmarkDailyRow {
  date: string; lines: Partial<Record<BenchmarkKey, number | null>>; exposure_pct: number | null;
  open_n: number | null; beat: boolean | null; span: number; missing: boolean;
}
export interface BenchmarkExposure { date: string; pct: number | null; open_n: number | null; approx: boolean; }
export interface AnalyticsBenchmark {
  range: { from: string | null; to: string | null; live_since: string | null; sessions_n: number; clamped: boolean; is_all: boolean };
  as_of: string; session_state: 'pre' | 'open' | 'closed';
  account_currency: string; mixed_tickers: string[];
  benchmarks_status: 'ok' | 'stale' | 'empty'; benchmarks_last_session: string | null;
  today: BenchmarkToday | null;
  series: BenchmarkSeries[]; markers: { date: string; kind: 'base_balance' }[]; exposure: BenchmarkExposure[];
  stats: Partial<Record<BenchmarkKey, BenchmarkSeriesStats>>; vs: Partial<Record<BenchmarkIndexKey, BenchmarkVs>>;
  capture: BenchmarkCapture; daily: BenchmarkDailyRow[]; daily_has_more: boolean;
}

/** One strategy or horizon's aggregate (v85 D40, R9-02). `total_r` is a
 *  true sum, never `exp_r * n` -- a trade `r_multiple()` cannot compute is
 *  skipped from both, and deriving one from the other would print a number
 *  nobody actually computed. `badge` is present only for `dim=strategy`. */
export interface AnalyticsByDimensionRow {
  key: string;
  exp_r: number | null;
  total_r: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  max_drawdown_r: number | null;
  n: number;
  wins: number; losses: number; avg_win_r: number | null; avg_loss_r: number | null; total_pnl: number;
  badge?: string;
  soak?: unknown;
}

export interface AnalyticsByDimension extends Scoped {
  rows: AnalyticsByDimensionRow[];
  as_of: string | null;
  min_cell_n: number;
  /** v194 B7: rows left out of the money figures (no exchange rate for the exit date). */
  fx_missing_count?: number;
}

/** v249: one dimension that failed inside a `dims=` response, in place of its body. */
export interface AnalyticsDimensionError {
  error: { code: string; message: string };
}

/** v249: `/analytics/by-dimension?dims=a,b,…` -- one block per requested
 *  dimension, in request order, each identical to that `?dim=` body or an
 *  error block. */
export interface AnalyticsByDimensions {
  blocks: Record<string, AnalyticsByDimension | AnalyticsDimensionError>;
}

export function isDimensionError(block: AnalyticsByDimension | AnalyticsDimensionError): block is AnalyticsDimensionError {
  return 'error' in block;
}

export interface AnalyticsPerformance extends Scoped {
  market_meta?: MarketMeta;
  totals: Record<string, unknown>;
  relocated: Record<string, unknown>;
  win_rate: number | null;
  win_rate_n: number;
  /** v189 D6: closes the win rate leaves out -- scaled-out closes inside
   *  +-0.01R (`scratch`) and closes whose net R could not be computed
   *  (`unscored`). Optional so pre-v189 fixtures stay valid. */
  scratch_n?: number;
  unscored_n?: number;
  /** v189 D6: ISO date from which scaled-out trades are labelled by net R
   *  (`metrics.LABEL_BASIS_SINCE`); null before the release sets it. */
  label_basis_since?: string | null;
  expectancy_r: number | null;
  expectancy_n: number;
  by_confidence: Record<string, unknown>;
  range: {
    from: string | null;
    to: string | null;
    span_years: number | null;
    n: number;
  };
  derived: AnalyticsDerived;
  distributions: { returns: HistogramBucket[]; r_multiples: HistogramBucket[] };
  rolling_returns: { date: string; return_pct: number }[];
  holding_period_split: HoldingBucket[];
  risk_reward_split: HoldingBucket[];
  calendar: { month: string; return_pct: number | null; pnl?: number; n: number }[];
  cumulative_by_strategy: Record<string, { date: string; cum_pct: number }[]>;
  benchmark: { spy_cum: Record<string, number> };
  rolling_wr: { date: string; win_rate: number }[];
  rolling_exp_r: { date: string; exp_r: number }[];
  /** v94 T1 -- the Overview tab's Streaks row (`metrics.streaks`, scoped
   *  like every other block here). `current`/`current_kind` describe the
   *  streak still running as of the scope's last close; `current_kind` is
   *  null only when `current` is 0 (no win/loss trade closes the scope). */
  streaks: {
    current: number;
    current_kind: 'win' | 'loss' | null;
    best_win_streak: number;
    worst_loss_streak: number;
  };
  /** v194 B7: rows left out of the money figures (no exchange rate for the exit date). */
  fx_missing_count?: number;
}

/**
 * SR55 — one position's journal entry.
 *
 * Every excursion figure is nullable because `build_entry` degrades to null
 * when the ticker's bars were unavailable at close, rather than raising. A
 * missing MFE means "we could not measure it", never "it did not move".
 */
export interface JournalEntry {
  trade_id: string;
  ticker: string;
  strategy: string;
  horizon_key: string;
  direction: string;
  tier: string | null;
  badge: string | null;
  quality_score: number | null;
  outcome: string;
  r_realized: number | null;
  /** Maximum favourable excursion, in R. */
  mfe_r: number | null;
  /** Maximum adverse excursion, in R. */
  mae_r: number | null;
  /** Share of the favourable move actually captured, 0–1. */
  exit_efficiency: number | null;
  holding_days: number | null;
  /** v228 -- the bars the excursion was measured on: '5min', '15min',
   *  'hourly' or 'daily'; null when no bars covered the trade. Absent on a
   *  server older than v228. A 'daily' figure on a hold under two days is
   *  an estimate (ui/excursion-estimate.ts). */
  excursion_source?: string | null;
  /** v255 -- the prices behind `mfe_r`/`mae_r`, computed by the server from
   *  the same entry and stop (mfe_mae.excursion_prices) so a chart box can
   *  never be mis-scaled in the browser. Null whenever the R is null; absent
   *  on a server older than v255 (every stored row is backfilled by v255_001). */
  mfe_price?: number | null;
  mae_price?: number | null;
  tags: string[];
  auto_lesson: string | null;
  note: string;
  opened_at: string | null;
  closed_at: string | null;
  created_at: string | null;
}

/**
 * `GET /trades/:id/journal`.
 *
 * `journaled: false` is a 200, not a 404 — entries are written at close, so
 * an open position having none is the normal case and must be readable as a
 * state rather than caught as an error.
 */
export interface TradeJournal {
  journaled: boolean;
  entry: JournalEntry | null;
}

/** `GET /analytics/journal` — the trailing-week digest and recurring lessons. */
export interface AnalyticsJournal extends Scoped {
  digest: string[];
  lessons: string[];
  /** Entries behind both lists, so a digest from three is not read like one
   *  drawn from three hundred. */
  entries_n: number;
}

export interface AnalyticsStrategies extends Scoped {
  strategies: unknown[];
  /** Legacy matrix retained until the v94 Attribution heat grid fully
   * replaces the existing Strategies workspace. */
  heatmap?: { strategies: string[]; horizons: string[]; cells: unknown[] };
  registry_scope: 'all-time';
  contribution: { strategy: string; total_r: number | null; n: number }[];
  cumulative: Record<string, { date: string; cum_r: number }[]>;
}

/** v164: one row of the pre-registered live loss watch (spec D2), as
 *  `calibration.live_loss_watch` emits it. `alert` means live ExpR for this
 *  row is below zero with ~90% one-sided confidence; the `registry_*` fields
 *  are backtest context only, never comparable with the live figures. */
export interface LiveLossRow {
  source: string;
  strategy: string;
  /** `null` is the pooled row of its `(source, strategy)`. */
  horizon: string | null;
  live_n: number;
  /** 0–100 over wins and losses only; `null` when there is neither. */
  live_wr: number | null;
  live_expr: number | null;
  /** 90th percentile of the week-clustered bootstrap of mean R. */
  bound_upper: number | null;
  alert: boolean;
  registry_status: string | null;
  registry_window_kind: 'TRAIN' | 'VALIDATION' | null;
  registry_run_date: string | null;
  registry_expr: number | null;
}

/** Rows already ordered by the server (alerts first, then confluence by
 *  horizon with the pooled row last, then strategies by name). */
export interface LiveLossWatch {
  rows: LiveLossRow[];
  counts: Record<string, number>;
}

export interface AnalyticsCalibration {
  deciles: unknown[];
  levels: unknown[];
  drift: unknown[];
  /** Absent on a snapshot cached before v164; the API then sends the empty
   *  shape, but the client tolerates the key missing as well. */
  live_loss_watch?: LiveLossWatch;
  scope: 'all-time';
}

/** `GET /analytics/exit-quality`: all-time journal exit diagnostics. */
export interface AnalyticsExitQuality extends Scoped {
  exit_reasons: unknown[];
  unmapped_reasons: { status: string; text: string; n: number }[];
  hold_by_outcome: unknown;
  hold_points: { outcome: string; days: number }[];
  efficiency: { bins: unknown[]; n: number; median: number | null };
  mae: { bins: unknown[]; n: number; median: number | null };
  scatter: unknown[];
  coverage: Record<string, { non_null: number; total: number; pct: number }>;
  min_cell_n: number;
  /** v228 -- how many scoped entries the trust rule kept (`included`:
   *  intraday source or held two days or more) and dropped (`excluded`:
   *  short holds measured on daily bars). `total` is every scoped entry;
   *  the remainder carry no figures. Absent on a server older than v228. */
  excursion?: { sources: Record<string, number>; included: number; excluded: number; total: number };
}

/** v142 — `GET /analytics/partials` (`swingbot/core/analytics/partials.py`).
 *  Rates are percentages 0-100; every R is on the plan's initial risk. The
 *  scope's date range filters on FILL date and `n` is the filled plans. */
export interface PartialsKpis {
  tp1_rate: number | null; tp1_rate_n: number | null;
  tp1_tp2_rate: number | null; tp1_tp2_n: number;
  beat_all_out: number | null; beat_all_out_n: number;
  mean_runner_delta_r: number | null;
  median_tp1_exit_sessions: number | null; tp1_exit_n: number;
}
export type PartialsStage = 'filled' | 'tp1' | 'runner_closed' | 'tp2';
export type PartialsDimension = 'strategy' | 'horizon' | 'side' | 'month';
export type PartialsHoldStage = 'entry_tp1' | 'tp1_exit' | 'entry_exit';
export interface PartialsHold { p25: number | null; median: number | null; p75: number | null; points: number[]; }
export interface PartialsBreakdownRow extends PartialsKpis { key: string; n: number; thin: boolean; }
export interface PartialsLadderRow { level_r: number; touch_rate: number | null; cf_exp_r: number | null; n: number; }
export interface PartialsSplitRow { fraction: number; exp_r: number | null; n: number; }
/** v219 — `runner_endings` (`partials.py::runner_endings`): how closed runners
 *  ended. Shares are percentages 0-100 (1 dp) with Wilson 95% bounds `lo`/`hi`;
 *  all three are null when `denominator` is 0. Giveback's denominator is the
 *  decidable runners, the four endings' is `n`. R figures are runner R on the
 *  plan's initial risk; `progress` is % of the TP1→TP2 distance (0-100). */
export type PartialsEnding = 'tp2' | 'trail' | 'floor' | 'other' | 'giveback';
export interface PartialsShare {
  n: number; denominator: number; share: number | null; lo: number | null; hi: number | null; thin: boolean;
}
export interface PartialsEndingCard extends PartialsShare { ending: 'tp2' | 'floor' | 'giveback' | 'trail'; }
export interface PartialsEndingRow extends PartialsShare {
  ending: PartialsEnding;
  r_n: number; avg_r: number | null; median_r: number | null; total_r: number | null; vs_all_out: number | null;
  path_n: number; best_r: number | null; progress: number | null; gave_back: number | null; sessions: number | null;
}
export interface PartialsOddsSegment {
  ending: Exclude<PartialsEnding, 'giveback'>; n: number; share: number | null; lo: number | null; hi: number | null;
}
export interface PartialsOddsBar { level: number; n: number; thin: boolean; split: PartialsOddsSegment[]; }
export interface PartialsRunnerEndings {
  n: number; decidable: number;
  cards: PartialsEndingCard[]; rows: PartialsEndingRow[]; odds: PartialsOddsBar[];
  excluded: { no_tp2: number; runner_r_unavailable: number; manual_close: number; unpathed: number; no_tp2_distance: number };
}
export interface AnalyticsPartials extends Scoped {
  kpis: PartialsKpis;
  funnel: { stage: PartialsStage; n: number }[];
  runner_endings: PartialsRunnerEndings;
  counterfactuals: {
    actual_exp_r: number | null; all_out_exp_r: number | null; giveback: number[];
    ladder: PartialsLadderRow[]; split: PartialsSplitRow[];
    path_unavailable: number; runner_r_unavailable: number; giveback_excluded: number;
  };
  holds: Record<PartialsHoldStage, PartialsHold>;
  breakdowns: Record<PartialsDimension, PartialsBreakdownRow[]>;
  thin_n: number;
  population: { filled: number; partial: number; unreadable: number };
}
/* -- v267: the live book against its RTH counterfactual ---------------- */

/** One arm over a set of pairs (`swingbot/core/analytics/rth_pairs.py::arm_summary`).
 *  `win_rate` is a fraction of filled pairs; `dollars` the sum of R at $100
 *  per R; `max_dd_r` a positive depth. `win_rate` and `worst_r` are null when
 *  nothing is filled; `exp_r` and `max_dd_r` are null only when `n` is 0. */
export interface RthCfArm {
  n: number; filled: number; exp_r: number | null; win_rate: number | null;
  dollars: number | null; worst_r: number | null; max_dd_r: number | null;
}
export interface RthCfGroup { n: number; live: RthCfArm; cf: RthCfArm }
export type RthCfSession = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'unfilled';
export interface RthCfSummary {
  n: number; unpriced: number; live: RthCfArm; cf: RthCfArm; population: RthCfGroup;
  by_fill_session: Partial<Record<RthCfSession, RthCfGroup>>;
  by_exit_session: Partial<Record<RthCfSession, RthCfGroup>>;
}
/** The pre-registered one-shot comparison (spec § 6): `pending` until
 *  `n_required` eligible pairs exist; `off` when the CI's upper end is below 0. */
export interface RthCfDecisive {
  n: number; n_required: number; eligible: number; seed: number; resamples: number;
  mean_diff: number | null; ci_low: number | null; ci_high: number | null; weeks: number | null;
  window: { first: string; last: string } | null; verdict: 'pending' | 'off' | 'stay';
}
export interface RthCfPayload { summary: RthCfSummary; decisive: RthCfDecisive; pending: number; sampled: number }
/** v175 — `GET /analytics/variance-band`: the whole closed book's losing-run
 *  band (`swingbot/core/analytics/variance_band.py`). Not `Scoped`: the band
 *  never follows the Analytics scope bar, and says so in `scope`. */
export type BandZone = 'normal' | 'rough' | 'outside';
/** p80/p95 of one statistic across the simulated paths, plus p95's own
 *  10–90% range across the outer resamples of the week set. Integers for the
 *  run (close days), R rounded to 2 dp for the drawdown. */
export interface BandQuantiles { p80: number; p95: number; p95_lo: number; p95_hi: number; }
export interface BandHorizon {
  /** Simulated length in close days (20 or 50). */
  horizon: number;
  /** `horizon` close days expressed in weeks at this book's pace, 1 dp. */
  weeks_span: number;
  run: BandQuantiles;
  drawdown: BandQuantiles;
}
export interface BandCurrent {
  /** Losing close days in a row at the latest close day (scratch days skipped). */
  run: number;
  /** Inclusive calendar days from the run's first loss day; null when `run` is 0. */
  run_age_days: number | null;
  /** Peak-to-now drawdown inside the last 50 close days, in R (>= 0). */
  drawdown: number;
  /** Inclusive calendar days since the window's peak; null when `drawdown` is 0. */
  drawdown_age_days: number | null;
  run_zone: BandZone;
  drawdown_zone: BandZone;
  /** The worse of the two. */
  zone: BandZone;
}
export interface BandExpR {
  value: number | null;
  n: number;
  /** First and last NYSE close date of the pool, ISO. */
  start: string | null;
  end: string | null;
  /** 2.5–97.5% week-cluster bootstrap interval; null when it has no draws. */
  ci: [number, number] | null;
  not_positive: boolean;
}
export interface BandDollars { median_risk: number; drawdown_usd: number; }
export interface VarianceBandInsufficient {
  status: 'insufficient';
  scope: 'whole_book';
  days: number;
  weeks: number;
}
export interface VarianceBandOk {
  status: 'ok';
  scope: 'whole_book';
  asof: string;
  days: number;
  weeks: number;
  pool: 'v2' | 'all';
  composition: { days_by_era: { v2: number; legacy: number }; trades_by_horizon: Record<string, number> };
  /** One entry per simulated horizon, in order (20, then 50). */
  horizons: BandHorizon[];
  current: BandCurrent;
  expr: BandExpR;
  /** Omitted (never null) when no pool trade carries shares and a stop distance. */
  dollars?: BandDollars;
}
export type AnalyticsVarianceBand = VarianceBandOk | VarianceBandInsufficient;

/* v173 — manual overrides vs the engine (GET /analytics/override-fidelity).
 * Every figure is computed server-side (`swingbot/core/analytics/
 * override_fidelity.py`, `override_verdict.py`); R and dollars are net of
 * modelled costs and pre-tax, dollars at the plan's modelled position size.
 * Global, never scoped. */
export type OverrideStatus =
  | 'resolved' | 'open' | 'unstamped' | 'stale' | 'ambiguous' | 'parity_mismatch'
  | 'split_affected' | 'unreplayable';
export type OverrideVerdictState = 'WAITING' | 'COST' | 'SAVED' | 'INCONCLUSIVE';
/** The verdict floors still failing, in this order. */
export type OverrideWaitingOn = 'count' | 'weeks' | 'open' | 'excluded';
export type OverrideOutcome = 'helped' | 'hurt' | 'neutral';
export interface OverrideRowDto {
  plan_id: string; ticker: string; horizon: string; direction: string;
  state_at_close: 'ACTIVE' | 'PARTIAL';
  /** ISO session date of the manual close, or null when it could not be assigned. */
  close_date: string | null;
  /** A bulk-clear close: shown, never counted. */
  bulk: boolean;
  /** Estimated exit (no stamp, or a bar-close stamp older than the close session). Shown, never counted. */
  approx: boolean;
  price_source: string;
  status: OverrideStatus;
  actual_r: number | null; engine_r: number | null; delta_r: number | null;
  /** The same delta before modelled costs: descriptive only, never in the verdict. */
  delta_r_gross: number | null;
  /** Null when the plan has no linked trade with shares: the row shows R only. */
  actual_usd: number | null; engine_usd: number | null; delta_usd: number | null;
  engine_exit_reason: string | null;
  outcome: OverrideOutcome | null;
  source: string;
}
export interface OverrideSplit { n: number; sum_delta_r: number; sum_delta_usd: number; }
export interface OverrideSummary {
  /** Eligible (individual, not estimated) rows only; bulk and approx rows are counted apart. */
  n_by_status: Record<OverrideStatus, number>;
  bulk_n: number;
  /** ISO date -> closes in that bulk clear, sorted by date. */
  bulk_dates: Record<string, number>;
  approx_n: number;
  counted_n: number;
  sum_delta_r: number; sum_delta_r_gross: number; sum_delta_usd: number; usd_missing_n: number;
  helped: number; hurt: number; neutral: number;
  splits: Record<'state_at_close' | 'horizon' | 'direction', Record<string, OverrideSplit>>;
}
export interface OverrideVerdict {
  /** WAITING until a verdict is stored, even when `evaluable` is true. */
  state: OverrideVerdictState;
  /** Recorded figures once `recorded`; live counts before. */
  n: number; needed: number; weeks: number; week_floor: number;
  /** Always live. */
  open_n: number; excluded_share: number; evaluable: boolean; waiting_on: OverrideWaitingOn[];
  recorded: boolean; recorded_on: string | null;
  /** Null until recorded. */
  mean_delta_r: number | null; mean_delta_r_gross: number | null; ci: [number, number] | null;
  sum_delta_r: number | null; sum_delta_usd: number | null;
  /** Counted overrides priced from a bar close, not a quote. */
  bar_close_n: number;
}
export interface OverrideFidelity {
  rows: OverrideRowDto[];
  summary: OverrideSummary;
  verdict: OverrideVerdict;
  engine_flags: { stall_exit_enabled: boolean; runner_structure_exit: string };
  asof: string;
  currency_symbol: string;
}

export interface AnalyticsPlans {
  funnel: { posted: number; filled: number; hit_tp1: number; closed: number };
  in_flight: number;
  fill_rate: {
    resolved_n: number;
    fill_rate_pct: number | null;
    median_days_to_fill: number | null;
  };
  badges: Record<string, number>;
  tiers: Record<string, number>;
  scope: 'all-time';
}

export interface AnalyticsHeatGrid extends Scoped {
  rows: string[]; cols: string[];
  cells: { r: number; c: number; n: number; exp_r: number | null; win_rate: number | null }[];
  folded: { n_strategies: number; cells: { c: number; n: number; exp_r: number | null; win_rate: number | null }[] };
  min_cell_n: number;
}

/** One row of `_registry_rows()`: the committed out-of-sample badge for a
 *  strategy, joined against how that strategy is actually doing live. */
export interface StrategyRow {
  strategy: string;
  /** `VALIDATED` or `WEAK` — whether it cleared its one-shot OOS bar. */
  status: string;
  /** OOS sample and result, from the committed validation registry. */
  n: number;
  win_rate: number;
  expectancy_r: number;
  window: string | null;
  run_date: string | null;
  /** Live counterparts. Null until there are closed trades to measure. */
  live_n: number | null;
  live_wr: number | null;
  delta_vs_oos: number | null;
  /** Pre-registered decay rule: live_n >= 20 and live_wr < oos_wr - 10. */
  decayed: boolean;
  /** Age of the evidence itself, derived server-side from `run_date` at read
   *  time and never stored: `fresh` | `aging` | `stale` | `unknown`. A
   *  different fact from `decayed` above, which is live-vs-OOS win-rate drift.
   *  Display only — nothing is gated on it. */
  evidence_decay: string;
  gate_description: string | null;
  /** Rolling 10-trade win rate, oldest first. Carries nulls for windows the
   *  server could not compute, which the sparkline cannot plot. */
  win_rate_series: (number | null)[];
}

/** `GET /analytics/registry`.
 *
 *  It really is this one key. The `{strategies, horizons, cells}` shape this
 *  interface used to declare belongs to the HEATMAP nested inside
 *  `/analytics/strategies` -- pinned by `test_strategies_ships_series_not_svg`
 *  -- and describing the registry with it meant the first caller would have
 *  read three keys the endpoint has never sent. Same failure as the `ohlcv`
 *  envelope: it type-checks and returns `undefined`. */
export interface AnalyticsRegistry {
  registry: StrategyRow[];
}

/* -- research (v150) ---------------------------------------------------- */

/** Which docs folder a ledger row's `record` points into. */
export type LedgerRecordKind = 'results' | 'specs' | 'plans' | 'other';

/** One pre-registration: the nine fields the ledger stores, plus three the
 *  endpoint derives. `n`, `exp_r` and `p` are null on most historical rows —
 *  a null is "not recorded", never zero. */
export interface LedgerRow {
  id: string;
  /** `YYYY-MM-DD`. */
  date: string;
  hypothesis: string;
  instrument: string;
  n: number | null;
  exp_r: number | null;
  p: number | null;
  verdict: string;
  /** Repo-relative path of the results doc, spec or plan that records it. */
  record: string;
  /** BH q-value across every ledger row with a p-value. Reported, never
   *  gating; null when `p` is null. Filters do not change it. */
  q: number | null;
  /** Whether `record` resolves in the deployed build. */
  record_exists: boolean;
  record_kind: LedgerRecordKind;
}

/** `GET /research/ledger`. The vocabularies come from the server so a
 *  verdict added to the ledger later appears as a filter without a release. */
export interface ResearchLedger {
  rows: LedgerRow[];
  /** How many rows have a p-value: the BH family size behind every `q`. */
  q_family_m: number;
  verdicts: string[];
  instruments: string[];
}

/* -- guide (v235) ---------------------------------------------------------- */

/** One `##`/`###` heading of a guide chapter. `anchor` is computed on the
 *  server (the browser never derives one) and is the heading's deep link. */
export interface GuideHeading {
  level: number;
  text: string;
  anchor: string;
}

/** A chapter as the index lists it: enough for the table of contents and
 *  heading search before its body is fetched. */
export interface GuideChapterSummary {
  slug: string;
  title: string;
  order: number;
  /** The bot version the chapter was last reviewed for ("2.19.2"). */
  reviewed_for: string;
  headings: GuideHeading[];
}

/** `GET /api/v1/guide`, chapters already in reading order. */
export interface GuideIndex {
  chapters: GuideChapterSummary[];
}

/** `GET /api/v1/guide/<slug>`: the chapter's Markdown with every
 *  `{{placeholder}}` already resolved to its live value. */
export interface GuideChapter {
  slug: string;
  title: string;
  reviewed_for: string;
  markdown: string;
}

/* -- reports (v150) ----------------------------------------------------- */

/** The envelope both `GET /reports/*` endpoints return. `not_run` is a
 *  state the page renders ("Not yet run"), not an error. */
export interface ReportEnvelope<T> {
  status: 'ok' | 'not_run';
  generated_at: string | null;
  result: T | null;
}

/* Field names below are v146's and v147's, pinned 2026-10-15 from the
 * builders' own output (`report-fixtures.spec.ts` holds the key lists). Units
 * differ between the two reports: v146 `win_rate` is a PERCENT (0-100), v147
 * `*_win_rate` and `fill_rate` are FRACTIONS (0-1). */

/** The verdict that counts: fixed at the first qualifying run and carried
 *  forward unchanged by every later one. */
export interface VerdictOfRecord {
  verdict: string;
  /** `YYYY-MM-DD` of the run that fixed it. */
  date: string;
  /** v146: rows that entered the verdict, live + TRAIN. v147: the cell's
   *  distinct filled blocked setups at that run. */
  n: number;
}

/** p25 / median / p75 of the planned risk:reward ratio; all null when no
 *  row carried one. */
export interface AttributionQuartiles {
  p25: number | null;
  median: number | null;
  p75: number | null;
}

/** v146: does confidence order R? Spearman rho plus the top-minus-bottom
 *  tercile ExpR with its week-clustered 95% interval. The interval and p are
 *  null when a tercile is under v146's floor. */
export interface AttributionMonotonicity {
  /** Rows with a confidence score. */
  n: number;
  spearman_rho: number | null;
  tercile_spread: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p: number | null;
  /** The interval lies wholly below zero. Reported inside NOT PREDICTIVE. */
  inverted: boolean;
  /** Rows per tercile: [bottom, middle, top]. */
  tercile_n: number[];
  /** R:R quartiles per tercile, same order as `tercile_n`. */
  rr_by_tercile: AttributionQuartiles[];
}

/** v146: ExpR where a confidence factor scored > 0, minus where it scored 0.
 *  `key` is the factor's display name (e.g. `MACD momentum`). */
export interface AttributionFactor {
  key: string;
  /** `n_pos + n_zero`. */
  n: number;
  n_pos: number;
  n_zero: number;
  delta: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p: number | null;
  /** BH q over every look on the report. */
  q: number | null;
}

export interface AttributionBucket {
  label: string;
  n: number;
  /** PERCENT (0-100); a win is net `r > 0`. */
  win_rate: number | null;
  /** Net of frictions. */
  exp_r: number | null;
  exp_r_gross: number | null;
  /** v146 sets this on every bucket below its floor. The page never tests N. */
  thin: boolean;
  /** This bucket's ExpR minus the rest of its grouping's, with its interval
   *  and p (null on a thin bucket or a thin rest). */
  delta: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p: number | null;
  q: number | null;
  /** `confidence_decile` buckets only. */
  unevaluated_n?: number;
  /** `confidence_decile` buckets only. */
  rr?: AttributionQuartiles;
}

/** ISO Mondays of the first and last entry week in the population. */
export interface AttributionWindow {
  first_week: string;
  last_week: string;
}

export interface AttributionPopulation {
  window: AttributionWindow;
  n: number;
  monotonicity: AttributionMonotonicity;
  factors: AttributionFactor[];
  /** Grouping -> its buckets, in the report's own order. Groupings:
   *  confidence_decile, confidence_level, confluence, regime2_state,
   *  rs_quintile, direction, horizon, earnings, earnings_in_hold. */
  buckets: Record<string, AttributionBucket[]>;
  /** The monotonicity table again per direction (`bullish` / `bearish`) and
   *  per horizon key (`2w`, `3m`, ...). */
  splits: {
    direction: Record<string, AttributionMonotonicity>;
    horizon: Record<string, AttributionMonotonicity>;
  };
  /** Fixed caveats for this population, in order. */
  notes: string[];
}

/** `load_latest()` of `swingbot/core/infra/expectancy_attribution_store.py`. */
export interface ExpectancyAttribution {
  generated_at: string;
  /** The latest run's reading. Descriptive once a verdict of record exists. */
  verdict: string;
  verdict_of_record: VerdictOfRecord;
  /** The BH family size behind every q on this report. */
  looks: number;
  seed: number;
  /** Earnings file set, TRAIN input, frictions, resamples. Shown as-is. */
  provenance: Record<string, unknown>;
  /** Never pooled. Either side may be absent from a run. */
  populations: {
    live: AttributionPopulation | null;
    train: AttributionPopulation | null;
  };
}

/** v147: one verdict cell, gate x population. Five verdict cells, then three
 *  note cells (`rs`/train, `no_qualifying_target`/live and /train). */
export interface GateCell {
  /** `rs`, `risk_cap`, `compression` or `no_qualifying_target`. */
  gate: string;
  population: 'live' | 'train';
  /** The latest reading: GATE EARNS | GATE COSTS | INCONCLUSIVE | WAITING.
   *  Always WAITING when `note` is set. */
  verdict: string;
  /** Distinct filled blocked setups. v147 counts it; the page never does. */
  n: number;
  /** Distinct filled setups in the taken arm. */
  taken_n: number;
  /** Null until the first reading at or above v147's floor. */
  verdict_of_record: VerdictOfRecord | null;
  /** Blocked ExpR minus taken ExpR, its interval, p and BH q over the five
   *  verdict cells. Null when the cell had no eligible reading. */
  latest: { difference: number; ci_low: number; ci_high: number; q: number; p: number } | null;
  in_sample: boolean;
  /** A fixed non-verdict state persisted by v147: "no TRAIN population",
   *  "no verdict — no-plan", "no TRAIN taken arm — no as-of earnings
   *  archive", or "taken arm below the floor (...)". */
  note: string | null;
}

/** v147: one detail row, gate x reason x population. */
export interface GateCounterfactualRow {
  gate: string;
  reason: string;
  population: 'live' | 'train';
  blocked_n: number;
  no_plan_n: number;
  /** FRACTION (0-1) of tried blocked setups that filled. */
  fill_rate: number | null;
  blocked_exp_r: number | null;
  /** FRACTION (0-1). */
  blocked_win_rate: number | null;
  /** Filled setups in the taken arm. */
  taken_n: number;
  taken_exp_r: number | null;
  /** FRACTION (0-1). */
  taken_win_rate: number | null;
  /** The taken arm's booked R, beside the re-walk; never the taken ExpR. */
  taken_realised_exp_r: number | null;
  near_miss_n: number | null;
  near_miss_exp_r: number | null;
  rest_n: number | null;
  rest_exp_r: number | null;
  /** `risk_cap` rows only: the fixed-dollar-risk figure beside R. */
  dollar_risk: number | null;
  over_cap: boolean;
  in_sample: boolean;
}

/** `load_report()` of `swingbot/core/infra/gate_counterfactual_store.py`. */
export interface GateCounterfactual {
  generated_at: string;
  live_window: string | null;
  /** The BH family size: the five verdict cells. */
  bh_family: number;
  seed: number;
  /** Fixed caveats, in order. */
  limitations: string[];
  cells: GateCell[];
  rows: GateCounterfactualRow[];
}

/* -- jobs and tuning ---------------------------------------------------- */

export interface JobList {
  jobs: unknown[];
}

export interface Job {
  id: string;
  state: string;
  log_tail: string;
}

/** What `POST /jobs/tune` answers: the new job's id and nothing else.
 *
 *  NOT a `Job` -- the handler returns `{"job_id": ...}` and never the job
 *  itself, so a caller that read `.state` off this got `undefined`. Fetch the
 *  job with `job(id)`, or wait for the `jobs` event. */
export interface JobStarted {
  job_id: string;
}

/** `GET /jobs/:id/result` — a finished tuning job's grid.
 *
 *  `strategy` is null and `grid` empty while the job is still running: the
 *  endpoint answers 200 with the same keys either way, so nothing here has to
 *  branch on which shape arrived (SR51). `data_source` (v162) is the training
 *  data the grid ran on: `"yfinance"` for a result written before v162, null
 *  while there is no result yet. */
export interface JobResult {
  job_id: string;
  strategy: string | null;
  grid: unknown[];
  data_source: string | null;
}

/** `GET /jobs/tune/defaults` (v162) — the launcher's training-data picker:
 *  the server's TRAINING_DATA_SOURCE and every value it accepts. */
export interface TuneDefaults {
  data_source: string;
  choices: string[];
}

export interface ProposalList {
  proposals: unknown[];
}

export interface Proposal {
  filename: string;
  proposal: Record<string, unknown>;
}

/* -- watchlist ----------------------------------------------------------- */

/** The Watchlist's Signal column (v85 D34) -- the bot's own opinion, read off
 *  the live plan set rather than derived from price. `score`/`horizon`/
 *  `strategy` are null together with `state: 'none'` -- there is no partial
 *  signal, only "the scanner has an opinion" or "it does not". */
export interface TickerSignal {
  state: 'none' | 'pending' | 'active';
  score: number | null;
  horizon: string | null;
  strategy: string | null;
}

export interface Ticker extends RowQuoteFields {
  symbol: string;
  company_name: string | null;
  open_trades: number;
  closed_trades: number;
  /** ISO date (`YYYY-MM-DD`), or null when Yahoo has no calendar data for
   *  this symbol (or it's an ETF, which never reports earnings). */
  next_earnings_date: string | null;
  /** Full ISO-8601 UTC timestamp for the same event, or null under the same
   *  conditions as next_earnings_date -- always UTC regardless of the
   *  reporting company's own exchange timezone, so the client can render
   *  any local time (e.g. Europe/Berlin) from one consistent source. Never
   *  confirmed by the company for a future date; treat as an estimate. */
  next_earnings_datetime: string | null;
  /** v85 D33 -- batched market data (`swingbot/admin/watchlist_rows.py`,
   *  `build_market_rows`). `price` prefers a live intraday quote over the
   *  last close, when the US market is open; all fields are null together
   *  when the cache has nothing for this symbol yet. */
  price: number | null;
  /** v106 -- which provider served `price` when it is the live overlay;
   *  null when `price` is the cached close. Only the yfinance answers for an
   *  Alpaca-eligible symbol are flagged in the table: `yfinance-fallback`
   *  (Alpaca missed) and, from v223, `yfinance-old-print` (Alpaca's last IEX
   *  trade was too old outside regular hours). */
  price_source?: 'alpaca' | 'yfinance' | 'yfinance-fallback' | 'yfinance-old-print' | null;
  /** v171 D2: seconds since `price` was fetched; null when unknown. */
  price_age_s?: number | null;
  /** ISO-8601 UTC instant of that fetch. */
  price_as_of?: string | null;
  /** The date of the bar `price`/the change columns/`spark` were computed
   *  from -- NOT when the request was served. A page reading "as of now"
   *  over Friday's close on a Sunday is the failure this field guards
   *  against, and a symbol whose `as_of` lags the rest of the table is
   *  flagged rather than shown silently beside fresher rows. */
  as_of: string | null;
  change_1d_pct: number | null;
  change_1w_pct: number | null;
  change_1m_pct: number | null;
  /** Up to 30 daily closes, oldest first. Empty (never a single flat point)
   *  when there is no history to draw. */
  spark: number[];
  signal: TickerSignal;
}

/** `GET /watchlist/tickers`. A plain list, NOT a `Collection` — the watchlist
 *  is not paginated and the endpoint ships no envelope. This was typed
 *  `Collection<Ticker>`, which compiled and would have handed the store
 *  `undefined` at runtime; `tests/admin/test_api_v1_watchlist.py` asserts
 *  `body["tickers"]`, the same trap `OhlcvResponse` records. */
export interface TickerList {
  tickers: Ticker[];
}

/** `POST /watchlist/tickers`. One endpoint for single and bulk add, which is
 *  why the result is per-symbol: pasting thirty symbols with one typo adds
 *  twenty-nine and names the one, rather than failing the batch. */
export interface TickerAddResult {
  added: string[];
  already_present: string[];
  invalid: string[];
  /** Well-formed symbols the market-data provider has no price bars for. */
  not_found: string[];
  /** What the bot found out about each added symbol. */
  details: { symbol: string; company_name: string | null; bars: number }[];
  /** The watchlist size after the add. */
  total: number;
}

export interface TickerRemoveResult {
  removed: string;
  total: number;
}

/** One `GET /watchlist/suggest` hit. `name` here, not `company_name` — it
 *  comes from the ticker directory rather than from the watchlist row. */
export interface TickerSuggestion {
  symbol: string;
  name: string;
}

export interface TickerSuggestions {
  results: TickerSuggestion[];
}

/* -- risk --------------------------------------------------------------- */

export interface RiskHeat {
  open_pct: number | null;
  cap_pct: number | null;
  utilisation_pct: number | null;
  /** v183. The server always sends both. They are optional here only so
   *  pre-v183 fixtures stay valid. Null = no open short has a figure;
   *  `gap_risk_unknown` counts the shorts without one. */
  gap_risk_amount?: number | null;
  gap_risk_unknown?: number;
}

export interface RiskPosition {
  trade_id: string;
  ticker: string;
  strategy: string | null;
  shares: number | null;
  entry: number | null;
  stop_loss: number | null;
  risk_pct: number | null;
  /** v189 B4: risk of loss to the working stop for this row; null for a
   *  PENDING placeholder. `risk_pct` still sums to `heat.open_pct`.
   *  Optional so pre-v189 fixtures stay valid. */
  risk_of_loss_amount?: number | null;
  risk_of_loss_pct?: number | null;
}

export interface SectorHeat {
  sector: string;
  heat_pct: number | null;
}

export interface DomainAvailability {
  state: 'ok' | 'partial' | 'unavailable';
  checked_at: string;
  reason: string | null;
}

export interface RiskAvailability {
  positions: DomainAvailability;
  heat: DomainAvailability;
  sector_heat: DomainAvailability;
  clusters: DomainAvailability;
  throttle: DomainAvailability;
  killswitch: DomainAvailability;
  distribution_metrics?: DomainAvailability;
  drawdown_r?: DomainAvailability;
  drawdown_amount?: DomainAvailability;
  beta_spy?: DomainAvailability | 'zero_variance';
}

export interface LastKnownKillswitch {
  on: boolean;
  reason: string | null;
  at: string | null;
  checked_at: string;
}

export interface Throttle {
  multiplier: number | null;
  paused: boolean | null;
}

export interface Killswitch {
  on: boolean | null;
  reason: string | null;
  at: string | null;
  availability: DomainAvailability;
  last_known?: LastKnownKillswitch;
}

/** v267 Handoff 2: the extended-hours brake (killswitch row `ext_brake`) with
 *  the `EXT_ENTRIES` switch beside it. `on` null = unreadable (the bot then
 *  treats extended-hours entries as off). */
export interface ExtBrake { on: boolean | null; reason: string | null; at: string | null; streak: number | null; entries: string }
export interface ExtBrakeResult { ext_brake: ExtBrake }

/** v106 -- the live data provider and how often Alpaca misses.
 *  `fallback_rate` is yfinance-fallback over everything Alpaca was asked for
 *  across the last `scans` scans that logged it; null when none did. From
 *  v223 on, old IEX prints outside regular hours are excluded. */
export interface DataSourcesHealth {
  enabled: boolean;
  feed: string;
  breaker_open: boolean;
  fallback_rate: number | null;
  scans: number;
}

export interface ScanHealth {
  durations_s: number[];
  latest_s: number | null;
  slowdown: boolean;
  data_sources?: DataSourcesHealth | null;
}

/** `POST /risk/killswitch`'s body. The toggle deliberately does NOT return
 *  the whole risk resource — see `ApiClient.setKillswitch`. */
export interface KillswitchResult {
  killswitch: Killswitch;
}

/** One institutional metric (v85 D37) — `value` is `null`, never `0`, when
 *  `risk_metrics.py` can't justify a number; `n` is always the sample size
 *  actually attempted, which is what lets the tile say "N=3" instead of
 *  rendering a bare dash with no way to tell why. */
export interface RiskMetric {
  value: number | null;
  n: number;
  excluded_count?: number;
  invalid_date_count?: number;
  invalid_outcome_count?: number;
}

export interface RiskMetrics {
  var_95: RiskMetric;
  expected_shortfall_95: RiskMetric;
  annualised_vol: RiskMetric;
  beta_spy: RiskMetric;
  sharpe_r: RiskMetric;
  max_drawdown_r: RiskMetric;
  /** v194 B8: the largest peak-to-trough fall of cumulative realised P&L
   *  over every closed main-ledger trade, oldest close first, in the account
   *  currency (a positive magnitude). `fx_missing_count` trades had no FX
   *  rate for their exit day and are left out of it. Optional: older
   *  payloads and spec fixtures omit it. */
  max_drawdown_amount?: RiskMetric & { fx_missing_count: number };
  as_of: string | null;
  /** The ticker `beta_spy` was actually computed against --
   *  `config.MARKET_REGIME_TICKER`, which an operator can change away from
   *  "SPY". The payload key stays `beta_spy` (a rename is a bigger, riskier
   *  change); this is what lets the tile label stay honest instead of
   *  hardcoding "SPY". */
  benchmark_symbol: string;
}

/** Pairwise Pearson correlation of daily returns (v85 D38). `values[i][j]`
 *  is `null`, never `0`, for a pair with too little overlap to correlate —
 *  zero correlation is a finding, no data is not. */
export interface Correlation {
  labels: string[];
  values: (number | null)[][] | null;
  reason?: string | null;
}

export interface RiskBarsMeta {
  per_symbol: Record<string, string>;
  oldest: string | null;
  newest: string | null;
  stale_inputs: boolean;
  missing: { symbol: string; reason: string }[];
}

export interface RiskFxMeta {
  as_of: string | null;
  missing: string[];
}

export interface RiskAccount {
  balance: number | null;
  currency: string;
}

export interface Risk {
  market_meta?: MarketMeta;
  computed_at?: string | null;
  bars_meta?: RiskBarsMeta;
  fx_meta?: RiskFxMeta;
  lower_bound?: string[];
  account?: RiskAccount;
  availability: RiskAvailability;
  heat: RiskHeat;
  positions: RiskPosition[] | null;
  sector_heat: SectorHeat[] | null;
  /** v194 B6: open positions with no sector in the scan universe's map, so
   *  absent from `sector_heat`. Above zero, an empty `sector_heat` means "no
   *  sector data", not "no exposure". Optional: specs build full `Risk`
   *  literals, and an older server omits it. */
  unmapped_count?: number;
  clusters: unknown[] | null;
  throttle: Throttle;
  killswitch: Killswitch;
  /** v267 (V267-19): the issuer's heat, resting plans included, % of balance.
   *  Optional: specs build full `Risk` literals and an older server omits them. */
  resting_heat?: number | null;
  issue_heat?: number | null;
  ext_brake?: ExtBrake;
  scan_health: ScanHealth;
  metrics: RiskMetrics;
  correlation: Correlation;
}

/* -- system ------------------------------------------------------------- */

export interface SettingField {
  key: string;
  label: string;
  type: string;
  /** Typed `object` in the Python contract: the value's type follows the
   *  field's `type`, so it is genuinely heterogeneous. */
  value: unknown;
  default: string;
  help: string;
  min: number | null;
  max: number | null;
  step: number | null;
  options: unknown[];
  sensitive: boolean;
  hot_reloadable: boolean;
}

export interface SettingSection {
  name: string;
  icon: string;
  description: string;
  fields: SettingField[];
}

export interface Settings {
  sections: SettingSection[];
  audit: unknown[];
  restart_available: boolean;
}

/** One changed setting, as both the preview and the save report it — the
 *  server builds them from the same `settings_diff`, so what was approved
 *  and what was written cannot disagree. `old`/`new` are already `•••` on
 *  both sides for a sensitive field. */
export interface SettingsDiffRow {
  key: string;
  label: string;
  old: string;
  new: string;
  sensitive: boolean;
}

export interface SettingsPreview {
  diff: SettingsDiffRow[];
  /** LABELS, not keys, of changed fields the bot cannot pick up on SIGHUP.
   *  Empty is the normal case. */
  restart_required: string[];
}

export interface SettingsSaveResult extends SettingsPreview {
  /** The write succeeded even when this did not: `ok: false` means only
   *  that the signal telling the bot to re-read `.env` failed, which is
   *  routine outside Docker. */
  hot_reload: { ok: boolean; message: string };
}

/** `applied` is a COUNT of recognised keys. Import is lenient where PUT is
 *  strict — the body is a pasted file, possibly from an older build. */
export interface SettingsImportResult {
  applied: number;
  unknown_keys: string[];
}

export interface Logs {
  source: string;
  lines: number;
  path: string;
  content: string;
}

export interface LogClearResult {
  source: string;
  /** False with a reason when there was no file to clear. Not a failure:
   *  there was nothing to delete and nothing went wrong. */
  ok: boolean;
  message: string;
}

export interface BotRestartResult {
  ok: boolean;
  message: string;
}

/** A running scan's published progress, or absent when none is running.
 *
 *  `pct` is a **whole-scan** figure the bot derives, not the ratio of the
 *  `done`/`total` beside it: a scan runs three phases and resets its counters
 *  at each one, so those two numbers describe the *current phase* only.
 *  Deriving a bar from them would run 0->100 three times per scan. See
 *  `swingbot/core/scanning/progress_store.py` for the phase bands.
 *
 *  `at` is what makes a stalled scan visible. A bot that dies mid-scan leaves
 *  its running flag set and this record frozen; without the timestamp the UI
 *  would show a live-looking bar that will never move again. */
export interface ScanProgressRecord {
  /** ISO 8601, UTC. When the bot last published -- not when the scan began. */
  at: string;
  /** 0-100 across the whole scan. */
  pct: number;
  /** The bot's own phase name: `starting`, `crawling data`, `analyzing`,
   *  `building alerts`. Mapped to display text in the SPA, not by the bot. */
  stage: string;
  current_ticker: string | null;
  /** Progress within `stage`, whose unit changes with it: tickers while
   *  crawling, ticker x horizon checks while analysing, alerts while
   *  building. */
  done: number;
  total: number;
  qualifying_found: number;
}

export interface ScanStatus {
  pending: boolean;
  triggered_at: string | null;
  paused: boolean;
  paused_at: string | null;
  running: boolean;
  bot_alive: boolean;
  bot_last_seen: string | null;
  /** Null when the bot has never completed a tick -- unknown, not failing. */
  bot_healthy: boolean | null;
  bot_last_success: string | null;
  bot_consecutive_failures: number;
  /** Null when the bot has never reported -- distinct from false. */
  bot_session_active: boolean | null;
  bot_scan_paused: boolean | null;
  /** Null whenever no scan is publishing. Render that as "no bar", never as
   *  0% -- "a scan has started and achieved nothing" is a different claim. */
  progress: ScanProgressRecord | null;
}

/** v206 P1-c: the payload a `scan` SSE frame carries -- the two fields of
 *  `ScanStatus` the progress strip reads. Absent (never null) on the wire
 *  when the server's read failed; `parseScanEventProgress` turns absent or
 *  malformed into `null`. */
export interface ScanEventProgress {
  running: boolean;
  progress: ScanProgressRecord | null;
}

export interface ScanCommandResult {
  ok: boolean;
  message: string;
  scan: ScanStatus;
}

/* -- system health (v148) ------------------------------------------------ */

/** One scheduled scan's provider figures, from `GET /system/health`.
 *  Rates are fractions (0.05 = 5%). The figures are null on a row written
 *  before v148 (`old_print_rate`: before v223) -- render "—", never 0. */
export interface ProviderHealthRow {
  at: string;
  tickers: number;
  /** yfinance-fallback / (alpaca + yfinance-fallback), daily frames and live
   *  prices pooled; null when Alpaca was asked for nothing. From v223 on,
   *  old IEX prints outside regular hours are excluded. */
  provider_fallback_rate: number | null;
  /** v223: old IEX prints re-asked from yfinance, as a share of live-price
   *  asks only (not the fallback rate's wider pool). Display only: no alert
   *  reads it. Optional: older rows and fixtures do not carry it. */
  old_print_rate?: number | null;
  /** Frames whose last bar is before the previous NYSE session. Display
   *  only: no alert reads it. */
  stale_symbols: number | null;
  empty_symbols: number | null;
  empty_rate: number | null;
}

/** Errors a process caught and carried on from, per call-site tag. */
export interface SwallowedRow {
  process: 'bot' | 'admin';
  tag: string;
  count: number;
  first_at: string | null;
  last_at: string | null;
  /** `Type: message`, at most 200 characters; no traceback. */
  last_error: string | null;
}

export interface NotificationHealth {
  pending_count: number;
  oldest_pending_age_seconds: number | null;
  blocked_count: number;
}

export interface SystemHealth {
  /** Newest first, at most 20. */
  providers: ProviderHealthRow[];
  /** Percent (1-100): the levels the ops-channel alert fires above. */
  thresholds: { fallback_pct: number; empty_pct: number };
  /** Highest count first. */
  swallowed: SwallowedRow[];
  /** When the bot's counts began (its process start); null when the bot has
   *  not yet written them. */
  bot_counts_since: string | null;
  /** Lifecycle notification backlog; null when the queue could not be read
   *  (unknown, never a healthy zero). */
  notifications: NotificationHealth | null;
}

/* -- system: event-file summary (v261) -- */

export interface EventProviderRow {
  provider: string; kind: string; calls: number;
  latency_ms_p50: number | null; latency_ms_p95: number | null;
  /** Outcome → count; only outcomes that occurred are present. */
  outcomes: Partial<Record<'ok' | 'empty' | 'error' | 'timeout' | 'ratelimited', number>>;
}
export interface EventRateLimitRow { service: string; endpoint: string; hits: number; }
export interface EventBudgetRow { operation: string; count: number; }
export interface EventLatencyStat { n: number; p50: number | null; p90: number | null; }
export interface EventErrorRow {
  exc_type: string; logger: string; message: string; count: number;
  first_seen: string | null; last_seen: string | null;
}
export interface EventsSummary {
  /** NY trading dates read, newest first. */
  files: string[];
  files_failed: string[];
  lines_skipped: number;
  providers: EventProviderRow[];
  ratelimits: EventRateLimitRow[];
  budget_failed_open: EventBudgetRow[];
  freshness: { scans: number; age_s_p50: number | null; age_s_p95: number | null;
               by_source: Record<string, number>; missing: number };
  scan: { scans: number; duration_s_p50: number | null; duration_s_p90: number | null;
          phases: { phase: string; p50: number | null; p90: number | null }[] };
  latency: { signal_to_post_s: EventLatencyStat; touch_to_detect_s: EventLatencyStat };
  errors: EventErrorRow[];
}

/* -- market: the interactive chart (SR33, v25) -------------------------- */

/** A bar in `GET /market/chart/:ticker`.
 *
 *  Note `t` -- an int Unix epoch in SECONDS, not a `YYYY-MM-DD` string. One
 *  time type across this whole payload: the overlay
 *  shapes below carry epochs too, and lightweight-charts converts both
 *  through the same `timeToCoordinate`. Mixing the two representations in
 *  one chart is how an overlay lands a year away from its candle, which
 *  renders perfectly happily and is wrong. */
export interface ChartBar {
  /** Unix epoch, SECONDS. */
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

/** A point on an overlay shape: `[epochSeconds, price]`.
 *
 *  The price is nullable because a rolling window's warm-up bars have no
 *  value (a Donchian channel shifts a 20-bar window). The server carries
 *  those as `null` rather than NaN -- `JSON.parse` rejects a bare `NaN`
 *  token outright, which would fail the entire chart load. */
export type ChartPoint = [number, number | null];

/** An indicator line, computed over the full loaded frame and then sliced to
 *  the visible window -- so its last value does not move when the window
 *  changes. `null` is a warm-up bar with no value, not zero. */
export type ChartSeries = (number | null)[];

/** The indicator panes. **Every key is optional**: an indicator the frame is
 *  too short for is omitted from the object entirely rather than sent as a
 *  list of nulls, and the client omits the pane in turn (spec Decision 10's
 *  third degraded state). An empty pane with an axis and no line would read
 *  as "this indicator is flat" instead of "there is not enough history". */
export interface ChartIndicators {
  macd?: {
    line: ChartSeries;
    signal: ChartSeries;
    /** MACD minus signal. */
    hist: ChartSeries;
  };
  rsi?: ChartSeries;
  /** Keltner envelope. The middle band is the 20-EMA the price pane can
   *  already draw as an overlay, so only the envelope is carried. */
  kc?: {
    upper: ChartSeries;
    lower: ChartSeries;
  };
}

/** One bin of the horizontal volume histogram. `price` is the bin's CENTRE,
 *  not an edge. Empty when there is not enough history -- unlike an
 *  indicator this is an overlay on the price pane, so there is no pane to
 *  omit. */
export interface VolumeProfileBin {
  price: number;
  volume: number;
}

/** The plan lines. Decision 10's names, NOT `TradeLevels`' `tp1`/`tp2`:
 *  these feed price lines whose axis tags read "target 1", and
 *  `working_stop` (the live breakeven/trail floor) has no equivalent there
 *  at all. A missing level is `null` and must stay undrawn -- rendering it
 *  at 0 rescales the whole price axis and reads as a real level. */
export interface ChartLevels {
  entry: number | null;
  stop: number | null;
  target1: number | null;
  target2: number | null;
  working_stop: number | null;
}

/* The overlay's geometry, mirroring `swingbot/core/charts/chart_geometry.py`
 * shape by shape. That module is the ONE implementation, shared with the PNG
 * the bot posts to Discord, so the browser and the image cannot disagree
 * about where a level sits -- these types describe its output and must never
 * grow a field the Python does not emit. */

/** An indicator line: an EMA, VWAP, a Bollinger or Donchian band. */
export interface CurveShape {
  kind: 'curve';
  label: string;
  points: ChartPoint[];
}

/** A Fibonacci retracement fan. The whole fan is drawn faintly with the
 *  matching member bolder, because a lone horizontal line at 61.8% says
 *  nothing about the swing it was measured from.
 *
 *  `ratios` is `[ratio, price, isMatch]`. `matched` may name a ratio label
 *  (`"Fib 61.8%"`), an anchor (`"Swing high"`/`"Swing low"`), or be null for
 *  a Fib label matching no ratio at all -- the fan is still drawn. */
export interface FibFanShape {
  kind: 'fib_fan';
  /** The 0% anchor: `[epochSeconds, price]`. */
  origin: ChartPoint;
  /** The 100% anchor: `[epochSeconds, price]`. */
  anchor: ChartPoint;
  ratios: [number, number | null, boolean][];
  matched: string | null;
  matched_price: number | null;
}

/** An unfilled fair value gap, as a rectangle running from the third candle
 *  of the 3-bar pattern that opened it to the right edge -- an unfilled gap
 *  is still unfilled today, which is the point of drawing it. */
export interface FvgZoneShape {
  kind: 'fvg_zone';
  t_from: number;
  t_to: number;
  price_low: number | null;
  price_high: number | null;
  mid: number | null;
  label: string;
}

/** A price level. `full_width` false means a BOUNDED segment: a rolling S/R
 *  level is only meaningful over the bars it was measured across, so drawing
 *  it as a full-width line would claim history it never described. */
export interface HorizontalShape {
  kind: 'horizontal';
  price: number;
  t_from: number;
  t_to: number;
  label: string;
  full_width: boolean;
}

/** A zigzag pivot: one point in time, drawn as a lone diamond. Its own kind
 *  rather than a zero-length `horizontal`, which would lose that it is not a
 *  level extending anywhere. */
export interface MarkerShape {
  kind: 'marker';
  t: number;
  price: number;
  label: string;
  pivot_kind: 'high' | 'low';
}

/** A diagonal support/resistance line, with the pivots it was fitted
 *  through.
 *
 *  `p1`/`p2` are the segment's ENDS -- two extrapolated positions at the fit
 *  window's edges, which no candle need ever have visited. `pivots` are the
 *  bars that actually touched the line and earned it the `Nx` in its label,
 *  so there are `strength` of them and not two. Drawing the ends as the
 *  diamonds is a bug the PNG renderer has already had once.
 *
 *  The line is never fitted at request time -- it is read off the trade,
 *  which is what makes this line and the PNG's line the same line. */
export interface TrendlineShape {
  kind: 'trendline';
  p1: ChartPoint;
  p2: ChartPoint;
  pivots: ChartPoint[];
  label: string;
}

/** Discriminated on `kind`, so a `switch` over it is exhaustive and adding a
 *  shape on the Python side becomes a compile error here rather than a
 *  silently undrawn overlay. */
export type ChartShape =
  | CurveShape
  | FibFanShape
  | FvgZoneShape
  | HorizontalShape
  | MarkerShape
  | TrendlineShape;

/** One confirming method drawn for one side of the trade. Both sides are
 *  returned when both have something drawable, target first -- the method
 *  that confirmed the target and the one holding the stop are different
 *  methods, and one overlay could only ever tell half of it. The list is
 *  empty when neither side has anything to draw (an older trade with no
 *  recorded sources, or one confirmed only by a candlestick pattern). */
export interface ChartOverlay {
  side: 'target' | 'stop';
  /** The confirming-method label the legend prints, e.g. `"EMA20"`. */
  source: string;
  shape: ChartShape;
}

/** `GET /market/chart/:ticker?trade_id=<id>&window=<bars>`.
 *
 *  Everything the interactive chart draws, in one request, computed by the
 *  same Python that draws the PNG posted to Discord (spec Decision 10).
 *
 *  Keyed by TICKER, with the trade optional: the subject of a chart is the
 *  instrument, and a plan is an annotation on top of it. Keyed by trade there
 *  was no way to chart a watchlist ticker at all, which is what forced the
 *  second, thinner chart component this type replaced.
 *
 *  `window` defaults to 120 and must be 20-500 -- out of range is a 400, NOT
 *  a clamp, so a caller asking for 5000 bars finds out rather than silently
 *  receiving a chart it did not ask for. */
export interface ChartResponse {
  ticker: string;
  ohlcv: ChartBar[];
  indicators: ChartIndicators;
  volume_profile: VolumeProfileBin[];
  /** Null without a `trade_id` -- no plan, no lines. Not an object of nulls:
   *  "there is no plan here" and "the plan has no target" are different
   *  answers and the chart draws them differently. */
  levels: ChartLevels | null;
  /** Empty, never null. Both sides when both are drawable, target first. */
  overlays: ChartOverlay[];
  /** The legend's fit notes, verbatim from the same helpers the PNG prints:
   *  the dates and prices a line was fitted between. Empty without a trade,
   *  because there is then no fit to explain. */
  notes: string[];
  /** The symbol this ticker actually trades in (`$`, `€`, ...). */
  currency: string;
}

/* -- preferences -------------------------------------------------------- */

/** Per-user UI state. Opaque to the server on purpose -- it is UI state, and
 *  a server that validated its shape would need editing every time the SPA
 *  remembered one more thing. Typed here, where it is actually used. */
export interface Preferences {
  /** Visible column ids, per table id. Absent means "the table's default".
   *
   *  Pre-SR12 shape, kept because it is already in people's saved
   *  preferences. SR12's per-density keys are flat and dotted
   *  (`tables.trades.compact.columns`) and live alongside it. */
  tables?: Record<string, string[]>;
  /** Symbol -> tag names, for the watchlist's view-only grouping/labeling
   *  (v85 R7-03, spec D35). `data/watchlist.json` is read by the bot on every
   *  scan; a tag is a pure UI concern that must never reach it, so it lives
   *  here instead -- one flat key, since there is no per-table axis to it.
   *  Read/written via `ui/watchlist-prefs.ts`, consumed by R7-05. */
  watchlistTags?: Record<string, string[]>;
  /** v85 D40 (R9-05) -- which measure the Performance tab's strategy table
   *  and horizon bars are sorted/sized by. ExpR by default: "which is
   *  better per shot" is the question this app's edge priorities rank
   *  first (CLAUDE.md), and a fresh session should open on that answer. */
  analyticsMeasure?: 'exp_r' | 'total_r' | 'win_rate';
  /** v85 D41 (R9-06) -- whether the Performance tab's Breakdowns band is
   *  expanded. Collapsed (absent/false) by default: the first screen is
   *  the KPI row and equity curve, not the histograms below it. */
  analyticsBreakdownsOpen?: boolean;
  analyticsUnit?: AnalyticsUnit;
  analyticsScope?: Partial<BookScope>;
  /** SR12 onward: flat dotted keys, so a new preference is a new key rather
   *  than a schema migration. Values are whatever that key stores, and every
   *  reader validates — see `ui/table-prefs.ts` for why that tolerance is
   *  what makes a stale preference degrade instead of break. */
  [key: string]: unknown;
}

/* -- versions ----------------------------------------------------------- */

/** One release: a distinct tuple of component versions, with the commit that
 *  introduced it. `versions` is keyed by component name and carries `null` for
 *  a component that did not exist yet — which is a different fact from a
 *  component that did not change, and the strip draws the two differently. */
export interface Release {
  date: string;
  /** The last date this exact tuple was still current. Equal to `date` for a
   *  tuple superseded the same day. */
  last_seen: string;
  commit: string;
  subject: string;
  versions: Record<string, string | null>;
  /** Components whose value differs from the previous release. Derived by the
   *  generator, never here — see the note in `build_version_matrix.py`. */
  changed: string[];
  /** Provenance is nullable where the deployed container has no Git range. */
  provenance?: {
    commit_range: string | null;
    commits: number | null;
    spec: string | null;
    changelog: string[];
  };
  telemetry?: {
    uptime_pct: number | null;
    error_rate: number | null;
    median_scan_sec: number | null;
    n_days: number | null;
    source: 'marker' | 'backfill';
  };
}

export interface VersionHistory {
  /** When the frozen file was generated; null if it was never generated. */
  generated_at: string | null;
  /** The server's own sentence about what the data does and does not claim.
   *  Rendered verbatim rather than restated, so the page cannot drift into
   *  promising "tested" where the API says "shipped". */
  basis: string | null;
  /** Read from VERSION.json per request, so it always matches the sidebar. */
  live: Record<string, string>;
  /** VERSION.json has moved on since the frozen file was generated. */
  stale: boolean;
  /** Lane and chip order: first-appearance, so adding a component appends. */
  components: string[];
  current: Record<string, string>;
  /** Oldest first on the wire. The store reverses exactly once. */
  releases: Release[];
}

/** A selected `{component, version}` pair, or null for "no filter". */
export type VersionFilter = { component: string; version: string } | null;

/* -- calendar ----------------------------------------------------------- */

/** One day cell. `net_pnl_amount` and `net_r` are null when nothing on that
 *  day had a computable figure -- which is NOT the same as a flat $0 day,
 *  and the grid must render the two differently. */
export interface CalendarDay {
  date: string;
  net_pnl_amount: number | null;
  net_r: number | null;
  trade_count: number;
  win_rate: number | null;
}

/** The visible month's pooled figures. Same fields as a day, minus the
 *  date -- a month total carrying a `date` invites reading it as a day. */
export interface CalendarTotals {
  net_pnl_amount: number | null;
  net_r: number | null;
  trade_count: number;
  win_rate: number | null;
}

export interface CalendarWeekday {
  weekday: string;
  avg_pnl_amount: number | null;
  avg_r: number | null;
  win_rate: number | null;
  trade_count: number;
}

export interface CalendarStreak {
  direction: string | null;
  days: number;
}

export interface CalendarFilters {
  strategies: string[];
  horizons: string[];
}

/** One row in the day drawer: the trade record joined with its journal
 *  entry. The journal half (`mfe_r`, `mae_r`, `exit_efficiency`, `tags`,
 *  `auto_lesson`) is absent for an unjournaled trade. */
export interface CalendarTrade {
  trade_id: string;
  /** Present for plan-backed trades; the Trades detail route keys on it. */
  plan_id: string | null;
  opened_at: string | null;
  ticker: string;
  strategy: string;
  horizon: string | null;
  direction: string | null;
  day: string;
  closed_at: string | null;
  outcome: string | null;
  pnl_amount: number | null;
  r_multiple: number | null;
  mfe_r: number | null;
  mae_r: number | null;
  exit_efficiency: number | null;
  /** v228 -- see JournalEntry.excursion_source; null for an unjournaled
   *  trade. With `held_hours` it decides the day card's estimate marker. */
  excursion_source?: string | null;
  tags: string[];
  auto_lesson: string | null;
  /** A scaled-out position is one row per realized leg, each on the day
   *  that leg closed -- the same split the Trades table makes (v79), so a
   *  banked TP1 partial counts on its own day. 0/1 for an unsplit trade.
   *  `leg_total` includes a runner that is still open. A leg is counted
   *  as an individual trade: its `outcome` and `r_multiple` are the leg's
   *  own, and the legs' `pnl_amount` sum to the trade's realized total. */
  leg_index: number;
  leg_total: number;
  /** v165 D1 -- read from the leg part itself, never re-derived. Every
   *  figure is null when its input is missing (never 0). */
  entry_price: number | null;
  /** The leg's own exit for a leg row, the trade exit for a whole trade. */
  exit_price: number | null;
  /** The final recorded stop (a trailed or break-even runner's stop moved). */
  stop_price: number | null;
  tp1: number | null;
  tp2: number | null;
  /** Leg-scaled for a leg row. */
  shares: number | null;
  /** Null when either stamp is missing or the close precedes the open. */
  held_hours: number | null;
  /** Signed by direction: a short that fell is positive. Null on a missing or zero entry. */
  return_pct: number | null;
  /** One of metrics `EXIT_REASONS` (tp1, runner_tp2, runner_trail, runner_be,
   *  stop, scratch, timeout, reversed, other). */
  exit_reason: string;
}

/** `days`/`totals` are the requested month; `day_of_week`, `best_day`,
 *  `worst_day` and `streak` are all of history under the same filter --
 *  a weekday average drawn from one month would be 4-5 observations. */
/** The trade held longest among the month's closes (null: none measurable). */
export interface CalendarLongestHold {
  ticker: string | null;
  trade_id: string;
  plan_id: string | null;
  opened_at: string;
  closed_at: string;
  held_hours: number;
}

export interface PnlCalendar {
  market_meta?: MarketMeta;
  /** Instant the server composed this filtered calendar response. */
  as_of: string;
  month: string;
  days: CalendarDay[];
  totals: CalendarTotals;
  longest_hold: CalendarLongestHold | null;
  day_of_week: CalendarWeekday[];
  /** The same weekday breakdown, restricted to `month`. */
  month_day_of_week: CalendarWeekday[];
  best_day: CalendarDay | null;
  worst_day: CalendarDay | null;
  streak: CalendarStreak;
  filters: CalendarFilters;
  /** v194 B7: rows left out of the money figures (no exchange rate for the exit date). */
  fx_missing_count?: number;
}

export interface CalendarDayTrades {
  /** Instant the server composed this selected-day drill-down. */
  as_of: string;
  date: string;
  trades: CalendarTrade[];
  /** Summary fields are composed from exactly the same filtered rows as
   *  `trades`, so the pane cannot disagree with its drill-down list. */
  trade_count: number;
  winners: number;
  losers: number;
  total_r: number | null;
  total_ccy: number | null;
  win_rate: number | null;
  avg_trade_r: number | null;
  worst_drawdown_r: number | null;
  contributors: Array<{ ticker: string | null; pnl: number | null; r: number | null }>;
  detractors: Array<{ ticker: string | null; pnl: number | null; r: number | null }>;
  /** v165 D2 -- this day against the OTHER trading days under the filter. */
  context: DayContext;
  /** v165 D3 -- exactly the rows in `trades`, grouped four ways. */
  breakdown: DayBreakdown;
  /** v194 B7: rows left out of the money figures (no exchange rate for the exit date). */
  fx_missing_count?: number;
  /** v217 (v205 P3-b): the nearest trading days before and after `date`
   *  under the same strategy/horizon filter, across all history. `null` is
   *  measured: no trading day on that side. Missing (`undefined`) only from
   *  a backend older than v217: the store then looks up the adjacent month
   *  itself. */
  prev_day?: string | null;
  next_day?: string | null;
}

/** A difference from a reference day. Null when either side has no figure. */
export interface DayDelta {
  pnl_amount: number | null;
  r: number | null;
}

/** v165 D2. `percentile` is null below 20 other trading days (the page
 *  says why with `history_days`); the day is never in its own reference set. */
export interface DayContext {
  percentile: number | null;
  /** Other trading days with a non-null net P&L. */
  history_days: number;
  vs_avg_day: DayDelta;
  vs_weekday_avg: DayDelta;
}

/** One group of a day's rows. `win_rate` is 0-100 and null for a group with
 *  no decided rows; a null key arrives as `"unknown"`. */
export interface DayBreakdownRow {
  key: string;
  n: number;
  pnl_amount: number | null;
  r: number | null;
  win_rate: number | null;
}

export type DayBreakdownDimension = 'strategy' | 'horizon' | 'direction' | 'exit_reason';

/** Each dimension sorted by P&L descending, nulls last. */
export type DayBreakdown = Record<DayBreakdownDimension, DayBreakdownRow[]>;

export interface SparkClose {
  date: string;
  close: number;
}

/** v165 D4. Daily closes from 3 bars before entry to at most 3 bars after
 *  the exit bar (`exit_bar` indexes `closes`; later bars are context, drawn
 *  dimmed). Ticks are the recorded prices -- all null when entry no longer
 *  sits on the bars. `stale`: the cache ends before the exit day. */
export interface SparkSeries {
  closes: SparkClose[];
  exit_bar: number;
  last_bar: string;
  stale: boolean;
  entry: number | null;
  stop: number | null;
  tp1: number | null;
  tp2: number | null;
  exit: number | null;
  exit_date: string;
}

/** Keyed `"<trade_id>:<leg_index>"`. A null value: no cached bars (or a
 *  spot metal); a missing key: the row was past the 50-row cap. */
export interface CalendarDaySparklines {
  as_of: string;
  date: string;
  truncated: boolean;
  series: Record<string, SparkSeries | null>;
}

/* -- live tape ---------------------------------------------------------- */

/** One Lane B tile. `price`/`change_pct` are null when the feed had no answer
 *  for this symbol — a different fact from a flat move, and rendered
 *  differently, so a flagged name never silently vanishes from the tape. */
export interface TapeRow extends RowQuoteFields {
  symbol: string;
  price: number | null;
  change_pct: number | null;
  /** Exactly one context, or null. A position outranks a plan, which outranks
   *  an earnings date — the server resolves the precedence. */
  context_kind: 'position' | 'plan' | 'earnings' | null;
  context_label: string | null;
  /** 0 position, 1 plan, 2 neither. The client sorts on this so the ordering
   *  rule lives in one place. */
  sort_rank: number;
  /** v171 D7: true when Yahoo came back blank and the tape shows an Alpaca
   *  ETF proxy instead. A proxy row has `price` null and `change_pct` set:
   *  an ETF price must never be read as an index level. Absent when the
   *  server's TAPE_SHARED_ENABLED is off. */
  is_proxy?: boolean;
  /** The proxy's own symbol (SPY, QQQ, DIA, VIXY, SLV), shown as its label. */
  proxy_symbol?: string | null;
  /** Seconds since the value was fetched, from the shared copy. */
  age_s?: number | null;
}

/** v210: the market-shock detector's state, shown beside the tape. */
export type ShockLabel = 'NORMAL' | 'SHOCK' | 'RECOVERY';

export interface TapeShock {
  label: ShockLabel;
  since: string | null;
  /** The last reading's instant; null before any reading. */
  as_of: string | null;
  breadth_pct: number | null;
  sectors_down: number | null;
  sectors_total: number | null;
  spy_atr_move: number | null;
  qqq_atr_move: number | null;
  vix_level: number | null;
  vix_chg_pct: number | null;
  vix_missing: boolean;
}

export interface TapeResponse {
  /** ISO-8601 UTC instant the server composed this answer at. Rendered in the
   *  pinned end-cap; never inside the moving track. */
  as_of: string;
  rows: TapeRow[];
  /** v210: null under MARKET_SHOCK_MODE=off or before the first stepped pass. */
  shock?: TapeShock | null;
}

/* -- bear regime (v239) --------------------------------------------------- */

/** v239: `GET /market/regime`; shadow only, labels come from the server's
 *  `regime_text`. */
export type RegimeState = 'BEAR' | 'CORRECTION' | 'NORMAL' | 'UNKNOWN';

export type RegimeAction = 'would_veto' | 'caution' | 'pullback_watch' | 'aligned' | 'none';

/** Server-composed words for one day (`regime_text.display`). */
export interface RegimeDisplay {
  label: string;
  words: string;
  numbers: string | null;
}

/** One stored regime day: the `bear_regime.ROW_COLUMNS` plus `computed_at`
 *  and the server's `display`. Dates are ISO strings. */
export interface RegimeDay {
  session_date: string;
  last_bar_date: string | null;
  state: RegimeState;
  stress: boolean | null;
  pullback_trigger: boolean;
  pullback_reason: string | null;
  spy_close: number | null;
  sma50: number | null;
  sma200: number | null;
  sma50_lag5: number | null;
  sma200_lag20: number | null;
  spy_high_prev: number | null;
  vix_close: number | null;
  vix_max5: number | null;
  spy_provider: string | null;
  vix_provider: string | null;
  computed_at: string | null;
  display: RegimeDisplay;
}

/** The confirmed episode the latest day belongs to. */
export interface RegimeEpisode {
  label: string;
  since_sessions: number;
}

export interface RegimeResponse {
  mode: 'off' | 'shadow' | 'live';
  /** The stored row for the coming session D; null when none exists. */
  today: RegimeDay | null;
  /** Up to 60 stored sessions. */
  history: RegimeDay[];
  episode: RegimeEpisode | null;
}

/** v259: SPY's 15-minute intraday trend (`GET /api/v1/market/intraday`). */
export type IntradayStateName = 'UP' | 'DOWN' | 'NEUTRAL' | 'OFF_HOURS';

export interface IntradaySession {
  date: string;
  /** UTC ISO. */
  open: string;
  /** UTC ISO; 13:00 New York on an early close. */
  close: string;
  early_close: boolean;
}

export interface IntradayState {
  state: IntradayStateName;
  /** UTC ISO of the confirming bar's close; null for NEUTRAL and OFF_HOURS. */
  since: string | null;
}

export interface IntradayFlip {
  flipped_at: string;
  from_state: string;
  to_state: string;
  spy_close: number;
  vwap: number | null;
  ema_fast: number;
  ema_slow: number;
}

/** One held setup today: all hold rows of one (ticker, direction, strategy,
 *  horizon), first-hold order. `released_*` mean the setup came free on a
 *  later pass, not that an alert was sent. */
export interface IntradayHold {
  ticker: string;
  direction: 'bullish' | 'bearish';
  strategy: string;
  horizon: string;
  sector: string | null;
  mode: 'shadow' | 'on';
  reason: string;
  first_held_at: string;
  last_held_at: string;
  first_entry: number;
  first_stop: number;
  released_at: string | null;
  released_entry: number | null;
}

export interface IntradayResponse {
  mode: 'off' | 'shadow' | 'on';
  /** Null on a non-session day, when off, and when the store is unreadable. */
  session: IntradaySession | null;
  /** Null when off, and when the store is unreadable (mode not off: "No data"). */
  state: IntradayState | null;
  flips: IntradayFlip[];
  holds: IntradayHold[];
}

/* -- equity candles (v172) ------------------------------------------------ */

/** Candle width. Buckets are Berlin wall clock, weekdays 08:00-22:00: 4H starts at
 *  08/12/16/20, 1W on Monday. */
export type EquityTimeframe = '1H' | '4H' | '1D' | '1W';

/** `mtm` = realized balance + open positions' unrealized P&L ("Open +
 *  closed"); `realized` = closed legs only ("Closed trades only"). */
export type EquityBasis = 'mtm' | 'realized';

/** One equity candle — mirrors `tests/admin/test_api_v1_equity.py`.
 *
 *  `t` is the bucket start: `YYYY-MM-DD` for 1D/1W, an ISO datetime with the
 *  New York offset for 1H/4H. `change`/`change_pct` are measured against the
 *  previous candle's close (the first candle against its own open);
 *  `change_pct` is null when that base is 0. `approx` marks a candle built
 *  from backfilled daily bars, whose high/low are outer bounds. `skipped` is
 *  the most open positions any sample in the bucket left unpriced. */
export interface EquityCandle {
  t: string;
  o: number;
  h: number;
  l: number;
  c: number;
  change: number;
  change_pct: number | null;
  samples: number;
  skipped: number;
  approx: boolean;
}

/** `GET /api/v1/equity/candles`. `recording_since` is the first live sample
 *  (ISO UTC) or null before the monitor has recorded one. The SPA shows the
 *  currency from `ConnectionStore.currency()`; `currency_symbol` is the same
 *  config value, carried for API consumers. `has_more` (v181) is true when
 *  older candles exist beyond this page; page them with `before`. */
export interface EquityCandlesResponse {
  tf: EquityTimeframe;
  basis: EquityBasis;
  currency_symbol: string;
  candles: EquityCandle[];
  has_more: boolean;
  recording_since: string | null;
  as_of: string;
}

/* v188 -- cancelled-plan precision (`GET /api/v1/cancel-precision`).
 * A hypothetical replay of every bot-cancelled plan; the server computes
 * every figure and the SPA only formats and filters. Fractions are 0..1,
 * R values 2 dp. */

/** The four replay outcomes. Frozen names: never `never_triggered`, which
 *  is an existing session_expiry reason code. */
export type CancelOutcome = 'right' | 'wrong' | 'unresolved' | 'untriggered_after_cancel';

/** One group's figure. `n` = right + wrong (the precision N); `total`
 *  counts every row of the group, excluded ones included. */
export interface CancelFigure {
  n: number;
  total: number;
  excluded: number;
  precision: number | null;
  precision_ci: [number, number] | null;
  r_avoided: number;
  r_missed: number;
  net_r: number;
  net_r_ci: [number, number] | null;
  counts: Record<CancelOutcome, number>;
  unresolved_r: number;
  ties: number;
  small_n: boolean;
}

/** One replayed cancel. A `risk_cap` plan yields two rows with the same
 *  `plan_id`: `entry_model` 'trigger' and 'cancel_fill'. `outcome`, `r`
 *  and `exit_date` are null on an excluded row. */
export interface CancelPlanRow {
  plan_id: string;
  ticker: string;
  strategy: string;
  horizon_key: string;
  direction: 'long' | 'short';
  origin: 'regular' | 'next_session';
  reason: 'risk_cap' | 'invalidated' | 'expired' | 'other';
  raw_reason: string | null;
  cancel_date: string;
  entry_model: 'trigger' | 'cancel_fill';
  entry_source: 'estimated' | 'recorded' | null;
  entry: number | null;
  stop: number | null;
  tp1: number | null;
  badge: string | null;
  stop_ceiling_pct: number | null;
  cap_size_pct: number | null;
  outcome: CancelOutcome | null;
  r: number | null;
  tie: boolean;
  exit_date: string | null;
  excluded: string | null;
}

/** The whole payload. A split key is present only when it has a row. */
export interface CancelPrecision {
  generated_at: string;
  data_as_of: string | null;
  caption: string;
  risk_cap_label: string;
  tp1_note: string;
  small_n_threshold: number;
  window: { first: string | null; last: string | null };
  rule_changes: { date: string; label: string }[];
  out_of_scope: { manual: number };
  headline: { all: CancelFigure; without_risk_cap: CancelFigure };
  baseline: CancelFigure;
  cards: {
    risk_cap: CancelFigure;
    risk_cap_fill: CancelFigure;
    invalidated: CancelFigure;
    expired: CancelFigure;
    other: CancelFigure;
  };
  splits: {
    origin: Partial<Record<'regular' | 'next_session', CancelFigure>>;
    direction: Partial<Record<'long' | 'short', CancelFigure>>;
    horizon: Record<string, CancelFigure>;
  };
  rows: CancelPlanRow[];
}

/* -- v203: GET /api/v1/live, the dock's one read (spec v202 §5) ---------- */

/** Per section. `partial` only on events: heat and awaiting are all or nothing. */
export type LiveAvailability = 'ok' | 'partial' | 'unavailable';

/** Every section's envelope. A failed section keeps its keys with null
 *  values, `availability: 'unavailable'` and a short `reason`. */
interface LiveSectionBase { availability: LiveAvailability; as_of: string; reason: string | null; }

/** Open heat against the cap: the Risk page's own definition (v202
 *  `open_heat_state`), counting resting orders. `utilisation_pct` is
 *  unclamped; `headroom_*` goes negative over the cap. */
export interface LiveHeat extends LiveSectionBase {
  open_pct: number | null; cap_pct: number | null; utilisation_pct: number | null;
  open_amount: number | null; cap_amount: number | null; headroom_pct: number | null; headroom_amount: number | null;
  balance: number | null; includes_resting: boolean;
}

/** PENDING plans. `next_expiry` only among plans with a `valid_session`. */
export interface LiveAwaiting extends LiveSectionBase {
  count: number | null; next_expiry: string | null;
  /** v253: the PENDING plans' ids (null while unavailable); optional: older payloads omit it. */
  plan_ids?: string[] | null;
}

/** The current killswitch row. `since` is set only while engaged. */
export interface LiveKillswitch extends LiveSectionBase { engaged: boolean | null; since: string | null; detail: string | null; }

export type LiveEventKind = 'plan_alerted' | 'paper_filled' | 'tp1_hit' | 'trade_closed' | 'killswitch';
export type LiveTone = 'info' | 'positive' | 'negative' | 'warning' | 'neutral';

/** One activity row. `text` carries no P&L; `pnl.amount` may be null. */
export interface LiveEvent {
  at: string; kind: LiveEventKind; text: string; tone: LiveTone; ref: string | null;
  pnl: { r: number; amount: number | null } | null;
}

/** `missing` names the kinds whose source failed. */
export interface LiveEventsMeta { availability: LiveAvailability; as_of: string; missing: LiveEventKind[]; }

export interface LiveSnapshot {
  heat: LiveHeat; awaiting: LiveAwaiting; killswitch: LiveKillswitch;
  events: LiveEvent[]; events_meta: LiveEventsMeta;
}

/* -- v227: simple-channel posts the admin speaks ------------------------- */

/** One recorded simple-channel post. `family` is null for a kind this
 *  server's registry no longer knows. */
export interface FeedPost {
  id: number;
  posted_at: string;
  kind: string;
  family: string | null;
  ticker: string | null;
  headline: string;
}

/** A page after a cursor, oldest first; `latest_id` is read before the page. */
export interface FeedPostsPage {
  items: FeedPost[];
  latest_id: number;
}

/** A toggleable kind: Discord label, the spoken phrase and a sample headline. */
export interface FeedKind {
  kind: string;
  label: string;
  phrase: string;
  sample: string;
}

/** One family of kinds, in the server's order. */
export interface FeedKindFamily {
  family: string;
  label: string;
  default_on: boolean;
  kinds: FeedKind[];
}

/* -- v275: the Credit page (spec v274 Part B) ------------------------------ */

/** One contact link. The server accepted the URL only as `https://`; the
 *  page re-checks it before binding an href. */
export interface CreditLink {
  label: string;
  url: string;
}

/** What the page knows about the CV without fetching the file. */
export interface CreditCvMeta {
  has_cv: boolean;
  uploaded_at: string | null;
  size_bytes: number | null;
}

/** The profile as the admin edits it: `PUT /api/v1/credit` replaces it whole.
 *  Every text field is optional; an empty one is stored and served as null. */
export interface CreditProfileInput {
  name: string | null;
  headline: string | null;
  location: string | null;
  bio: string | null;
  email: string | null;
  phone: string | null;
  links: CreditLink[];
}

/** `GET` and `PUT /api/v1/credit`. Empty tables answer all-null, `links: []`
 *  and `has_cv: false`: a measured "not filled in", never an error. */
export type Credit = CreditProfileInput & { updated_at: string | null; cv: CreditCvMeta };

/** `ApiClient.uploadCv`'s stream: progress while the body goes up, then the
 *  new metadata once the server has stored the file. */
export type CvUploadEvent =
  | { kind: 'progress'; percent: number }
  | { kind: 'done'; cv: CreditCvMeta };

/** The CV served inline (preview iframe, "Open in new tab"). A URL, not a
 *  request: the browser fetches it, so it never goes through ApiClient. */
export const CREDIT_CV_URL = '/api/v1/credit/cv';
/** The same file as an attachment ("Download CV"). */
export const CREDIT_CV_DOWNLOAD_URL = '/api/v1/credit/cv?download=1';
/** 1.9 MiB, the server's own cap (`credit_rules.CV_MAX_BYTES`), under the admin's
 *  2 MB request-body limit so a borderline file gets the CV message, not a 413. */
export const CV_MAX_BYTES = 1992294;
