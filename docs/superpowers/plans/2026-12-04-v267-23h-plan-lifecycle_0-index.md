# v267 — 23h plan lifecycle: resting-order model, print filter, RTH counterfactual (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor, ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)
**Brief:** `.superpowers/briefs/2026-12-04-v267-23h-plan-lifecycle.md`
**Depends on:** v266 (`2026-12-04-v266-23x5-session-clock_0-index.md`), merged before any task here starts.

## Goal

From Sunday 2026-12-06 US equities trade 23 hours a day, and the partner's
broker rests entry, stop and target orders through the night session. The
bot still lives in the old day. Its PlanManager sleeps from 17:00 to 02:00 New
York, entries are decided at the 09:30 open, one-session plans die at the
16:00 close, and a stop crossing is booked *at the stop* whenever the
previous poll was on the safe side. So once the night session trades, the
bot's book drifts from the partner's real one: an overnight gap through a
stop that the broker filled 3 ATR lower shows up as a clean −1R, a limit
order that filled at 02:14 is still "waiting", and nothing says whether
trading the night pays or costs.

Once this plan ships, every plan is modelled as the orders the broker
actually holds. Outside regular hours each poll reads the 1-minute bars
since the last poll (Alpaca, when the account serves them), passes every
print through a filter (inside the widened NBBO, or confirmed on two polls
when no quote exists), and books fills where the broker would: a limit at
the limit or at a better print after a gap, a stop at the stop or at the
bar open that gapped through it, with the true R. Continuity is keyed by the
v266 `trade_date`, so a Friday print never makes Sunday 21:00 "continuous".
Heat at issue counts every resting plan at full planned risk, and a plan
that would breach the portfolio or correlated cap is not issued. A run of
`EXT_LOSS_STREAK` overnight stop-outs sets a DB brake that turns
extended-hours entries off for new plans. Every alert carries an order line
the partner can place as is, with a cancel-by time at 20:00 New York.

The plan also measures whether the night is worth it. Every plan is replayed
on completed RTH daily bars under today's model (`exit_sim_v2`, net of the
same frictions), written once its walk terminates, and paired with the live
arm. At N = 100 non-sampled pairs a pre-registered, week-clustered bootstrap
decides once: CI of paired net R wholly below zero turns `EXT_ENTRIES` off;
otherwise 23h stays. An Insights tab shows both arms side by side meanwhile.

What it leaves alone: signals and levels (still completed RTH daily bars,
v266), share counts (fixed at issue), stop-entry plans and v192 waiting
market plans (their entry stage keeps today's RTH-only behaviour, see
Handoff 8), the time exit, and every behaviour inside regular hours under
`SESSION_MODEL=rth`, which stays byte-identical. There is no daily or weekly
loss throttle and none is built (Handoff 1).

Success is: the provider check recorded in the spec's `## Results`; every
spec test green; the counterfactual table filling after each close; and the
one-shot verdict row in the pre-registration ledger at N = 100.

## Architecture

- **Feed and switches** (V267-1, V267-2): Alpaca gains a 1-minute timeframe
  and `router.minute_bars_since`; four config keys (`EXT_ENTRIES`,
  `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK`).
- **Storage** (V267-3, V267-4): eight new `TradePlanV2` doc fields
  (`activated_at` among them, written by `record_transition`), table
  `plan_rth_cf` (Alembic `v267_001`), and the brake as a second row
  (`key = "ext_brake"`) of the existing `killswitch` table.
- **Print model** (V267-5..V267-7): half-tick tolerance shared with the
  replay in `backtesting/instrument/fills.py`; pure `planning/ext_prints.py`
  (print filter, `PrintObs`, minute-bar observations, fill prices).
- **PlanManager** (V267-8..V267-16): live gate on `is_market_live`, watched
  print and continuity on `trade_date`, exit and entry booking through
  `_stop_hit`/`_stop_fill`/`_target_hit`/`_target_fill` with the observation
  being fed in `self._obs`, the outside-regular feeder in a mixin
  (`planning/ext_feed.py`), Turtle Soup at the 09:30 auction, 20:00 expiry,
  net R booked once, brake bookkeeping and flip notices.
- **Issue and risk** (V267-17..V267-19): `edge/issue_gate.py` rejects on
  heat including resting plans at every issue path and stamps
  `ext_eligible`; the admin risk view shows the same heat and clears the
  brake.
- **Callers, alerts** (V267-20..V267-23): v266's deferred callers, the order
  line (`presentation/order_line.py`), session and print in fill and exit
  embeds.
- **Counterfactual** (V267-24..V267-27): `analytics/rth_counterfactual.py`,
  a refresher step after the close, `analytics/rth_pairs.py` with the
  verdict script, and an analytics route.
- **Frontend** (V267-28..V267-31), docs and release (V267-32, V267-33).

**Tech stack:** Python 3.11, pandas, SQLAlchemy/Alembic on Postgres, discord.py,
alpaca-py, pytest; Angular (standalone components, signals) with Jasmine/Karma specs.

## Global Constraints

- **v266 merged first.** Every task consumes v266's `session_phase`, `trade_date`, `is_market_live`, `session_model`, `PHASE_*`, `LIVE_PHASES` (`swingbot/core/market/session.py`), `config.SESSION_MODEL`, Alembic head `v266_001`, frontend `MarketStatus.phase`. Before the first task: `git grep -n "def session_phase" swingbot/core/market/session.py` must hit; if not, stop.
- **Byte-identical under `SESSION_MODEL=rth`:** every migrated caller (spec § 5) and every booking path keeps today's behaviour inside regular hours and in the rth model; each migrating task carries a test that sets `config.SESSION_MODEL = "rth"` and pins the old result.
- **Two predicates decide the new model, nowhere else:** `plan_manager.ext_phase(now) -> bool` = `session_model() == "23x5" and session_phase(now) in LIVE_PHASES - {PHASE_REGULAR}`; `plan_manager.resting_model(plan) -> bool` = `session_model() == "23x5" and plan.ext_eligible is True`. Plans with `ext_eligible` None (issued before v267) behave as `EXT_ENTRIES=off`.
- **Leg rules outside regular (`ext_phase`):** the stop of every ACTIVE/PARTIAL plan is evaluated (all plans, stops rest 23h); entry limit and target legs only when `resting_model(plan)`; stop-entry entry stage and v192 waiting-market plans keep today's rules (Handoff 8).
- **Print filter:** band = `max(tick_size(price), EXT_PRINT_BAND_R × R)` around `[bid, ask]`, quote age ≤ `EXT_QUOTE_MAX_AGE_S`; no fresh quote → `PREMARKET_STOP_CONFIRM_POLLS` (2) consecutive polls beyond the level. Tick: $0.01 at or above $1, $0.0001 below. Every comparison against a level uses half a tick; the strict limit rule is one function shared with the replay (`fills.limit_through`).
- **Fill prices outside regular:** limit (entry, target): the level, or the bar open / first print after a gap when already better; stop: the stop when the crossing minute bar opened on the safe side, its open when it opened beyond, the observed print when only a sampled or confirmed poll price exists. Same minute bar touching stop and target books the stop.
- **R:** denominator `planned_risk(plan) = abs(plan.trigger_price - plan.stop_loss)`; numerator from actual fills over all legs; frictions once via `frictions.net_r_legs` (half-spread replaces model slippage on legs booked from a quoted print). Keep the `risk > 0` guard. Existing per-leg `r` values stay as booked today.
- **Shares fixed at issue:** `record_plan_fill` keeps the placeholder's `shares`; only `entry` and `position_value` move.
- **No `.env` writes from the bot.** The brake is the DB row `killswitch.key = "ext_brake"`; effective extended-hours entries = `config.EXT_ENTRIES == "on"` and brake off. Flips apply to plans issued afterwards; resting plans keep `ext_eligible` as stamped.
- **Heat at issue** = open trades (as `heat.open_heat` counts them today) + every PENDING plan without an open trade row at `account_cfg["risk_pct"]`; a PENDING plan with a placeholder trade counts once. Breach → not stored, not posted, log `plan rejected (<reason>)`, reason `portfolio heat` or `correlated heat`. No re-check at fill.
- **One-session expiry** = `session_expiry.trade_date_end(D)`: 20:00 New York on D under `23x5`, `session_close(D)` under `rth`.
- **Schema:** one Alembic revision `v267_001`, `down_revision = "v266_001"`, `ROLLBACK_SAFE` string; new plan fields are doc fields in `_OMIT_WHEN_NONE` (no upcasting, old plans keep NULL); `PROMOTION_REASONS` ≤ 100 chars each.
- **Config:** each new Field is `hot_reloadable`, `live_only` in `_SEARCH_CLASSES`, listed in `.env.example`; `EXT_ENTRIES` also in `_MODE_VALUES`/`_MODE_FALLBACK` (fallback `"on"`).
- **Counterfactual** uses completed RTH bars only (`strategy_pass.completed_frame(df, now)`), instrument `resolve("v2")` (net), writes once on termination, never rewrites. The decisive comparison is one shot: N = 100 non-sampled pairs, `week_cluster_bootstrap_sums`, seed 42, 10,000 resamples; no re-run, no smaller N.
- **Complexity:** `PlanManager.poll` (19) and `PlanManager._step_active` (21) never get worse; new rules live in named helpers. Every other changed function stays < 15.
- **No paid data feed.** Tests live in existing directories (suites per brief § 1). Per-task verification is `python scripts/dev/testrun.py file <test>`; no task runs the full suite. A task that runs DB tests runs `/replicate-prod-db` first. Do not commit from a writer; the implementer commits per task.
- **UI:** every screen change at mobile, tablet and desktop (`docs/claude/ui-design.md`), empty and one-row states.

## Review Focus

1. **A print with no timestamp at 02:00 ET** (yfinance `prepost=True` returns yesterday's after-hours close): never live, never continuous, never a fill (V267-9 test `test_untimed_print_in_overnight_is_not_live`).
2. **Minute bars that lag** (the free SIP feed is 15 min delayed): bars whose newest minute is older than 120 s mean "no bars", and the poll is booked `sampled`, never as a bar fill on stale data (V267-1 `test_lagging_bars_read_as_uncovered`, V267-11 `test_uncovered_bars_fall_back_to_sampled`).
3. **Quote present but crossed or zero-width** (bid ≥ ask, bid 0): treated as no quote, confirm path (V267-6 `test_crossed_or_empty_quote_needs_confirmation`).
4. **Restart mid-night**: `_last_seen`, the confirm counts and the poll clock are memory only; the first crossing after a restart is a gap and a single unconfirmed poll never fills (V267-9 `test_restart_makes_the_next_crossing_a_gap`, V267-11 `test_restart_resets_confirmation`).
5. **The brake row read fails** (DB down): extended-hours entries read as off for new plans, never on; the poll itself does not raise (V267-4 `test_brake_read_failure_fails_closed`).

## Parallelisation

At most 2 implementers at once (session rule). Disjoint files and no
contract dependency may run together; every sequential edge names its reason.

- V267-1, V267-2, V267-3, V267-5 are independent of each other (disjoint files, no shared contract).
- V267-4 needs V267-2 (`EXT_ENTRIES`, `EXT_LOSS_STREAK`).
- V267-6 needs V267-2 (`EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`) and V267-5 (`tick_size`, `half_tick`). V267-7 needs V267-6 (same file `ext_prints.py`, `PrintObs`).
- V267-8 → V267-9 → V267-9b → V267-10 → V267-11 → V267-12 → V267-14 → V267-15 → V267-16: all edit `plan_manager.py` (file); V267-10 also needs V267-3 (`exit_print`), V267-5 (`stop_reached`, `limit_through`) and V267-7 (fill prices); V267-11 needs V267-1 (`minute_bars_since`) and V267-6 (`quote_verdict`, `confirm_step`); V267-12 needs V267-11 (same file `ext_feed.py`).
- V267-13 needs V267-8 (phase gate) and edits `builders.py`, `gap_reclaim.py` only: may run beside V267-10/V267-11.
- V267-16 needs V267-4 (`record_exit`, `ext_entries_effective`) and V267-15 (`exit_session`); it edits `loops.py`, as V267-20 does (file): V267-20 after V267-16.
- V267-17 needs V267-3 (`ext_eligible`) and V267-4 (`ext_entries_effective`); V267-18 needs V267-17 (`issue_rejection`, `stamp_issue`). V267-19 needs V267-4 and V267-17 (`resting_rows`). V267-17 may run beside the PlanManager chain (disjoint files).
- V267-20 needs V267-11 (`overnight_feed_status`) and V267-16 (same file `loops.py`). V267-21 needs V267-8 (v266 clock imports settled) and shares no file with V267-20: parallel pair. V267-22 needs V267-14 (`trade_date_end`) and V267-17 (`ext_eligible` stamped). V267-23 needs V267-15 (`detail["phase"]`, `detail["print"]`).
- V267-24 needs V267-3 (repo) and V267-15 (`net_r_total`). V267-25 needs V267-24. V267-26 needs V267-24. V267-27 needs V267-26.
- V267-28 needs v266's `MarketStatus.phase` only (independent of the backend chain). V267-29 needs V267-22 (`order_line` row shape). V267-30 needs V267-27 (route). V267-31 needs V267-19 (risk payload, brake route). V267-28..V267-31 all touch `frontend/src/app/api/models.ts` (file): run them in order.
- V267-32 after V267-1..V267-31 (documents their names). V267-33 last.
- **Parallel pairs:** {V267-1, V267-2}, {V267-3, V267-5}, {V267-13, V267-10}, {V267-17, V267-11}, {V267-20, V267-21}, {V267-24, V267-22}.
- **Cross-plan:** v266 must be merged; any other plan touching `plan_manager.py`, `scan_run.py` or `config.py` rebases onto whichever lands first.

## Task ledger

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V267-1 | Overnight feed: 1-minute Alpaca bars and the provider check | 1 | sonnet | M `marketdata/providers/alpaca_provider.py`, M `marketdata/providers/router.py`, C `scripts/ops/overnight_feed_check.py`, C `tests/marketdata/test_minute_bars.py`, M spec `## Results` | `HISTORY_TIMEFRAMES["1min"] = TimeFrame.Minute`; `AlpacaProvider.minute_bars(self, ticker: str, start: datetime, end: datetime) -> pd.DataFrame \| None` (lowercase open..volume, tz-aware UTC index, no SIP clamp); `router.MINUTE_BARS_MAX_LAG = timedelta(seconds=120)`; `router.minute_bars_since(ticker: str, since: datetime, now: datetime) -> pd.DataFrame \| None` (rows with index in `(since, now]`; None when Alpaca is not the active provider, on error, when empty, or when the newest bar starts before `now - MINUTE_BARS_MAX_LAG`) |
| V267-2 | Config keys `EXT_ENTRIES`, `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK` | 1 | haiku | M `swingbot/config.py`, M `.env.example`, C `tests/test_config_v267_keys.py` | Fields: `EXT_ENTRIES` select `["on","off"]` default `"on"`; `EXT_PRINT_BAND_R` float 0.10 (0..1, step 0.01); `EXT_QUOTE_MAX_AGE_S` int 60 (5..600); `EXT_LOSS_STREAK` int 4 (1..20); section `"Plan Engine v2"` |
| V267-3 | Plan fields, `activated_at` writer, table `plan_rth_cf` (Alembic `v267_001`) | 1 | opus | M `planning/plan_types.py`, M `db/schema.py`, C `db/migrations/versions/v267_001_plan_rth_cf.py`, C `db/repositories/plan_rth_cf.py`, C `tests/db/test_v267_plan_rth_cf_schema.py`, C `tests/db/test_plan_rth_cf_repository.py`, C `tests/planning/test_v267_plan_fields.py` | `TradePlanV2` fields (all default None, all in `_OMIT_WHEN_NONE`): `activated_at: str \| None`, `ext_eligible: bool \| None`, `fill_session: str \| None`, `exit_session: str \| None`, `net_r_total: float \| None`, `exit_print_r: float \| None`, `fill_print: dict \| None`, `exit_print: dict \| None`; `record_transition` sets `activated_at = at` on the first ACTIVE; table `plan_rth_cf` (`plan_id` text unique, `rth_cf_filled` bool, `rth_cf_outcome` text, `rth_cf_net_r` float, `terminated_at` timestamptz, `replay_version` text, all NOT NULL); `plan_rth_cf_repo() -> PlanRthCfRepository` with `write_once(row: dict) -> bool`, `get(plan_id: str) -> dict \| None`, `rows() -> list[dict]`, `plan_ids() -> set[str]` |
| V267-4 | Extended-hours brake state on the kill-switch table | 1 | sonnet | C `swingbot/core/edge/ext_brake.py`, C `tests/edge/test_ext_brake.py` | `BRAKE_KEY = "ext_brake"`; `brake_state() -> dict` (`on: bool, reason: str\|None, at: str\|None, streak: int`); `record_exit(*, outside_regular_stop: bool) -> dict` (state + `tripped: bool`, True only on the off→on transition); `clear_brake() -> dict`; `ext_entries_effective() -> bool` (False on a read failure) |
| V267-5 | Half-tick tolerance shared by live and replay | 2 | opus | M `backtesting/instrument/fills.py`, M `planning/lifecycle.py`, M `planning/gap_reclaim.py`, C `tests/planning/test_ext_tolerance.py` | `fills.tick_size(price: float) -> float`; `fills.half_tick(price: float) -> float`; `fills.limit_through(price: float, level: float, side: str) -> bool` (`side` `"buy"`/`"sell"`); `fills.stop_reached(price: float, stop: float, direction: str) -> bool`; `gap_reclaim.tick_for` delegates to `tick_size` |
| V267-6 | Print filter, `PrintObs`, confirmation step | 2 | opus | C `swingbot/core/planning/ext_prints.py`, C `tests/planning/test_ext_prints.py` | `PrintObs` frozen dataclass (`price: float, at: str, source: str, sampled: bool, bar_open: float \| None = None, quote_age_s: float \| None = None, half_spread: float \| None = None`, `.to_doc() -> dict` keys price, at, source, sampled, quote_age_s, half_spread); `ACCEPT = "accept"`, `CONFIRM = "confirm"`, `REJECT_NBBO = "outside_nbbo"`; `band(price: float, r_dollars: float) -> float`; `quote_verdict(price: float, quote, now: datetime, r_dollars: float) -> str`; `confirm_step(count: int, beyond: bool) -> tuple[int, bool]` |
| V267-7 | Minute-bar observations and resting fill prices | 2 | opus | M `swingbot/core/planning/ext_prints.py`, C `tests/planning/test_ext_fills.py` | `bar_observations(bars: pd.DataFrame, direction: str) -> list[PrintObs]` (per bar: adverse extreme then favourable); `poll_observation(price: float, at: str, quote, now: datetime) -> PrintObs` (`sampled=True`); `stop_fill_price(obs: PrintObs, stop: float, direction: str) -> float`; `limit_fill_price(obs: PrintObs, level: float, side: str, continuous: bool) -> float` |
| V267-8 | PlanManager live gate, near-stop arms, one session label | 3 | opus | M `planning/plan_manager.py`, M `market/session.py`, M `planning/rebuild.py`, M `tests/planning/test_plan_manager_poll_window.py`, M `tests/planning/test_trade_monitor_wiring.py`, M `tests/planning/test_near_stop_event.py`, C `tests/planning/test_plan_manager_live_gate.py` | `session.session_label(now=None) -> str` (23x5: `session_phase(now)`; rth: today's `"regular"\|"closed"\|"pre-market"\|"after-hours"`); `plan_manager.ext_phase(now=None) -> bool`; `plan_manager.resting_model(plan) -> bool`; plan_manager imports `is_market_live`, `session_phase`, `trade_date`, `session_model` by name |
| V267-9 | Watched print, continuity and day buckets on `trade_date` | 3 | opus | M `planning/plan_manager.py`, M `planning/market_open.py`, C `tests/planning/test_plan_manager_continuity.py`, M `tests/planning/test_plan_manager_poll_window.py` | `plan_manager.live_print(now, trade_at: str \| None) -> bool`; `plan_manager.bucket_day(now=None) -> str` (`(trade_date(now) or market_today(now)).isoformat()`); `PlanManager._last_seen: dict[str, tuple[str, float]]` keyed by `bucket_day` |
| V267-9b | Day stamps onto `bucket_day`; `market_open` EXTENDED/BEFORE on the one clock | 3 | sonnet | M `planning/plan_manager.py`, M `planning/market_open.py`, M `tests/planning/test_plan_manager_continuity.py` | no new public names: the six remaining `session_date` day stamps call `bucket_day`; the `session_date` import is dropped; `market_phase` reads the v266 clock |
| V267-10 | Stop and target booking outside regular | 4 | opus | M `planning/plan_manager.py`, M `tests/planning/test_plan_manager_fills.py`, C `tests/planning/test_plan_manager_ext_exits.py` | `PlanManager._obs: PrintObs \| None`; `PlanManager._stop_hit(plan, price, stop, now=None) -> bool`; `_stop_fill(plan, price, stop, now=None) -> float`; `_target_hit(plan, price, level, now=None) -> bool`; `_target_fill(plan, price, level) -> float`; exit events carry `detail["print"] = obs.to_doc()` when `_obs` is set; legs booked from a quoted obs carry `"half_spread"`; plan `exit_print` written on CLOSED |
| V267-11 | Outside-regular feeder: minute bars, filter, confirmation | 4 | opus | C `swingbot/core/planning/ext_feed.py`, M `planning/plan_manager.py`, C `tests/planning/test_plan_manager_ext_feed.py` | `class ExtFeedMixin` (`_feed_ext(self, plan, price, now) -> list[PlanEvent] \| None`, `_ext_observations(plan, price, now) -> list[PrintObs]`, `_crossed_legs(plan, price, now) -> set[str]`); `PlanManager.__init__(..., minute_bars_fn=None)`; `PlanManager._ext_hits: dict[tuple[str, str], int]`; `PlanManager._last_poll_at: dict[str, datetime]`; `plan_manager.overnight_feed_status() -> dict` (`quotes: bool\|None, minute_bars: bool\|None, at: str\|None`) |
| V267-12 | Entry legs outside regular: resting limit, gap fill, bracket | 4 | opus | M `planning/plan_manager.py`, M `swingbot/core/planning/ext_feed.py`, C `tests/planning/test_plan_manager_ext_entries.py` | `PlanManager._fill_pending(plan, fill, price, reason, *, cap_check: bool = True)`; filled events carry `detail["print"]`; plan `fill_print` written on fill; feeder re-steps the same obs after a PENDING→ACTIVE transition |
| V267-13 | Turtle Soup fills at the 09:30 auction | 4 | opus | M `planning/builders.py`, M `planning/gap_reclaim.py`, C `tests/planning/test_turtle_soup_auction.py` | Turtle Soup market plans built PENDING with `waits_next_open=True`; `gap_reclaim.waits_for_open(plan)` True for them; `decide_at_open` never returns `RECLAIM_WAIT` for them |
| V267-14 | Validity: trade-date sessions and 20:00 expiry | 5 | sonnet | M `planning/session_expiry.py`, M `planning/plan_manager.py`, M `admin/api_v1/live.py`, M `commands/views.py`, C `tests/planning/test_v267_validity.py` | `session_expiry.trade_date_end(day: dt.date) -> datetime` (aware, NY tz) |
| V267-15 | Net R booked once, sessions stamped, shares fixed at issue | 5 | opus | M `edge/frictions.py`, M `tracking/performance.py`, C `swingbot/core/planning/net_r.py`, M `planning/plan_manager.py`, M `tests/tracking/test_record_plan_fill.py`, C `tests/planning/test_v267_net_r.py`, C `tests/edge/test_net_r_legs_fill_entry.py` | `net_r_legs(..., *, days, fill_entry: float \| None = None, entry_slippage_bps: float \| None = None)`, leg key `"slippage_bps"`; `net_r.planned_risk(plan) -> float`; `net_r.net_r_total(plan, *, days: float) -> float \| None`; `net_r.exit_print_r(plan, exit_price: float) -> float \| None`; `filled`/`closed` events carry `detail["phase"]`; plan `fill_session`, `exit_session`, `net_r_total`, `exit_print_r` written |
| V267-16 | Brake bookkeeping and flip notices | 5 | sonnet | M `planning/plan_manager.py`, M `commands/scanning/loops.py`, C `tests/planning/test_plan_manager_ext_brake.py`, C `tests/commands/test_ext_notices_post.py` | `PlanManager.take_ext_notices() -> list[str]`; `plan_manager.drain_ext_notices() -> list[str]`; `loops._post_ext_notices(notices: list[str]) -> None` |
| V267-17 | Issue gate: heat with resting plans, rejection, `ext_eligible` stamp | 6 | opus | C `swingbot/core/edge/issue_gate.py`, M `scanning/scan_run.py`, M `scanning/short_run.py`, M `scanning/outlook_run.py`, C `tests/edge/test_issue_gate.py`, C `tests/scanning/test_v267_issue_rejection.py` | `resting_rows(open_trades: list[dict], plans: list, risk_pct: float) -> list[dict]`; `issue_rejection(ticker: str, frames: dict, account_cfg: dict, *, open_trades: list[dict], plans: list) -> str \| None` (`"portfolio heat"`, `"correlated heat"`); `stamp_issue(plan) -> None`; `log_rejection(ticker: str, reason: str) -> None` |
| V267-18 | Strategy pass gains the issue gate | 6 | sonnet | M `scanning/strategy_pass.py`, C `tests/scanning/test_strategy_pass_heat.py` | `result.heat_rejected: int` on the strategy pass result |
| V267-19 | Admin risk view: resting heat and the brake | 6 | sonnet | M `analytics/risk_payload.py`, M `admin/api_v1/risk.py`, C `tests/admin_snapshots/test_risk_resting_heat.py`, C `tests/admin/test_api_ext_brake.py` | risk payload keys `resting_heat` (pct), `issue_heat` (pct), `ext_brake` (brake_state); `GET /api/v1/risk/ext-brake`, `POST /api/v1/risk/ext-brake` body `{"on": false}` |
| V267-20 | Deferred callers: market activity, tape feed, snapshots, feed status | 7 | opus | M `marketdata/data.py`, M `commands/scanning/loops.py`, M `analytics/admin_snapshots.py`, M `admin/api_v1/market_updates.py`, C `tests/marketdata/test_v267_market_active.py`, C `tests/commands/test_tape_feed_overnight.py`, C `tests/admin_market/test_status_overnight_feed.py` | `status_block()` key `overnight_feed` (`overnight_feed_status()` + `note: "overnight quotes unavailable" \| None`) |
| V267-21 | Deferred callers: `in_session` and `_today_ny` | 7 | sonnet | M `swingbot/bot_core.py`, M `marketdata/daily_delta.py`, C `tests/commands/test_in_session_v267.py`, C `tests/marketdata/test_today_trade_date.py` | none |
| V267-22 | Order line, cancel-by and earnings warning | 7 | sonnet | C `swingbot/core/presentation/order_line.py`, M `presentation/instructions.py`, M `scanning/execution_embeds.py`, M `admin/queries.py`, C `tests/presentation/test_order_line.py`, M `tests/presentation/test_instructions.py` | `cancel_by(plan, now=None) -> datetime \| None`; `order_mode(plan) -> str` (`"ext"\|"rth"\|"moo"`); `order_lines(plan, *, earnings_reports=()) -> list[str]`; `earnings_note(plan, reports, cancel_at, now=None) -> str \| None`; `order_line_doc(plan, *, earnings_reports=()) -> dict` (`entry, stop, target, mode, cancel_by, earnings_note`); plan rows key `order_line` |
| V267-23 | Fill and exit embeds show session and print | 7 | sonnet | M `scanning/lifecycle_embeds.py`, C `tests/scanning/test_lifecycle_session_print.py` | `lifecycle_embeds.session_print_line(transition: str, detail: dict) -> str \| None` |
| V267-24 | RTH counterfactual replay, written on termination | 8 | opus | C `swingbot/core/analytics/rth_counterfactual.py`, C `tests/analytics/test_rth_counterfactual.py` | `REPLAY_VERSION = "v267-1"`; `signal_index(df, plan) -> int \| None`; `replay(plan, df) -> ExitResult`; `cf_terminated(result, n_bars: int, signal_index: int, plan) -> bool`; `cf_row(plan, df, now) -> dict \| None`; `run_pending(now: datetime, *, frame_fn=None, store=None, repo=None) -> int` |
| V267-25 | Refresher step: counterfactuals after the close | 8 | sonnet | C `swingbot/refresher/rth_cf.py`, M `swingbot/refresher/loop.py`, C `tests/refresher/test_rth_cf_step.py` | `rth_cf_step(ctx: CycleContext) -> None` |
| V267-26 | Pairing, union population, decisive CI and verdict script | 8 | opus | C `swingbot/core/analytics/rth_pairs.py`, C `scripts/reports/rth_cf_verdict.py`, C `tests/analytics/test_rth_pairs.py`, C `tests/scripts/test_rth_cf_verdict.py` | `Pair` dataclass; `build_pairs(plans: list, cf_rows: list[dict]) -> list[Pair]`; `in_population(pair: Pair) -> bool`; `arm_summary(pairs: list[Pair]) -> dict`; `decisive(pairs: list[Pair], *, seed: int = 42, n_required: int = 100) -> dict` (`n, mean_diff, ci_low, ci_high, verdict: "pending"\|"off"\|"stay"`); `FIXED_RISK_DOLLARS = 100.0` |
| V267-27 | Analytics route `/analytics/rth-cf` | 8 | sonnet | M `admin/api_v1/analytics.py`, C `tests/admin/test_api_rth_cf.py` | `GET /api/v1/analytics/rth-cf` → `{summary, decisive, pending, sampled}` |
| V267-28 | MarketChip and `marketClosed` on the phase | 9 | sonnet | M `frontend/src/app/ui/attention/market-chip.ts`, M `market-chip.spec.ts`, M `ui/attention/attention.ts` (+ its spec) | chip labels per phase; `marketClosed(status)` true only for phase `closed`/`pause` when `phase` is present |
| V267-29 | Plan card and trade detail show the order line | 9 | sonnet | M `frontend/src/app/api/models.ts`, M `workspaces/trades/plan-card.ts` (+ spec), M `workspaces/trades/trade-detail.ts` (+ spec), M `workspaces/trades/trade-figures.ts` (+ spec) | `interface OrderLine { entry: number; stop: number; target: number; mode: 'ext' \| 'rth' \| 'moo'; cancel_by: string \| null; earnings_note: string \| null }`; `orderLineRows(line: OrderLine): string[]` |
| V267-30 | Insights tab "23h vs RTH" | 9 | sonnet | C `frontend/src/app/workspaces/analytics/tabs/rth-cf.ts` (+ spec, fixture), M `workspaces/analytics/analytics.ts`, M `analytics.spec.ts`, M `api/api-client.ts`, M `stores/analytics.store.ts`, M `api/models.ts`, M `shell/palette/palette-items.ts` | tab id `'rth-cf'`, label `23h vs RTH`; `ApiClient.rthCf()`; `RthCfPayload` model |
| V267-31 | Risk page: resting heat and brake clear | 9 | sonnet | M `frontend/src/app/workspaces/risk/risk.ts` (+ spec), M `stores/risk.store.ts` (+ spec), M `api/api-client.ts`, M `api/models.ts` | `ApiClient.clearExtBrake()`; `RiskStore.clearExtBrake()` |
| V267-32 | Docs, traps and Codex mirror | 10 | haiku | M `docs/claude/known-traps.md`, M `docs/claude/architecture.md`, M `AGENTS.md`, M `.claude/skills/alert-surface/SKILL.md` | none |
| V267-33 | Release: version bump and the pre-registration row | 10 | haiku | M `VERSION.json`, M `docs/superpowers/results/preregistration-ledger.jsonl`, M spec `## Results` | ledger id `v267-23h-vs-rth` (verdict `OPEN`) |

## Context refs

```text
V267-1 | part: 1 | code: swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.history_bars, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.intraday_bars, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider._quote_sides, swingbot/core/marketdata/providers/router.py::_active_provider, swingbot/core/marketdata/providers/router.py::_attempt, swingbot/core/marketdata/providers/alpaca_provider.py::+AlpacaProvider.minute_bars, swingbot/core/marketdata/providers/router.py::+minute_bars_since, +scripts/ops/overnight_feed_check.py, tests/marketdata/test_alpaca_provider.py, +tests/marketdata/test_minute_bars.py | spec: 2. What the bot sees between polls, and the print filter; 7. Overnight quotes from providers | needs: -
V267-2 | part: 1 | code: swingbot/config.py::Field, .env.example, tests/planning/test_v183_config_switches.py, +tests/test_config_v267_keys.py | spec: 2. What the bot sees between polls, and the print filter; 3. Risk: the 2 % cap, heat and the loss brake; Rollout | needs: -
V267-3 | part: 1 | code: swingbot/core/planning/plan_types.py::TradePlanV2, swingbot/core/planning/plan_types.py::record_transition, swingbot/core/planning/plan_types.py::plan_from_dict, swingbot/core/db/schema.py::register, swingbot/core/db/migrations/versions/v239_001_market_regime.py, swingbot/core/db/repositories/market_regime.py, tests/db/test_v239_market_regime_schema.py, +swingbot/core/db/migrations/versions/v267_001_plan_rth_cf.py, +swingbot/core/db/repositories/plan_rth_cf.py, +tests/db/test_v267_plan_rth_cf_schema.py, +tests/db/test_plan_rth_cf_repository.py, +tests/planning/test_v267_plan_fields.py | spec: 6. RTH counterfactual and the decision rule | needs: -
V267-4 | part: 1 | code: swingbot/core/db/repositories/killswitch.py::KillswitchRepository, swingbot/core/edge/throttle.py::set_kill, swingbot/core/edge/throttle.py::kill_state, +swingbot/core/edge/ext_brake.py, +tests/edge/test_ext_brake.py | spec: 3. Risk: the 2 % cap, heat and the loss brake; 4. Validity and what the alert tells the partner | needs: V267-2
V267-5 | part: 2 | code: swingbot/core/backtesting/instrument/fills.py::entry_touched, swingbot/core/planning/lifecycle.py::limit_hit, swingbot/core/planning/lifecycle.py::at_or_beyond_stop, swingbot/core/planning/gap_reclaim.py::tick_for, swingbot/core/planning/exit_sim_v2.py::_limit_entry_v2, swingbot/core/backtesting/instrument/fills.py::+limit_through, swingbot/core/backtesting/instrument/fills.py::+stop_reached, swingbot/core/backtesting/instrument/fills.py::+tick_size, +tests/planning/test_ext_tolerance.py | spec: 2. What the bot sees between polls, and the print filter; Tests | needs: -
V267-6 | part: 2 | code: swingbot/core/marketdata/shared/kinds.py::QuoteDetail, swingbot/core/planning/market_open.py, swingbot/core/planning/plan_manager.py::quote_stamp, +swingbot/core/planning/ext_prints.py, +tests/planning/test_ext_prints.py | spec: 2. What the bot sees between polls, and the print filter | needs: V267-2, V267-5
V267-7 | part: 2 | code: swingbot/core/planning/ext_prints.py, swingbot/core/planning/plan_manager.py::gap_stop_fill, swingbot/core/backtesting/instrument/fills.py::exit_fill, swingbot/core/planning/ext_prints.py::+bar_observations, swingbot/core/planning/ext_prints.py::+stop_fill_price, swingbot/core/planning/ext_prints.py::+limit_fill_price, +tests/planning/test_ext_fills.py | spec: 1. Resting-order model (all three legs live 23h); 2. What the bot sees between polls, and the print filter | needs: V267-6
V267-8 | part: 3 | code: swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::_arms_near_stop, swingbot/core/planning/plan_manager.py::_session_label, swingbot/core/planning/plan_manager.py::quote_stamp, swingbot/core/planning/rebuild.py, swingbot/core/market/session.py, swingbot/core/market/session.py::+session_label, swingbot/core/planning/plan_manager.py::+ext_phase, swingbot/core/planning/plan_manager.py::+resting_model, tests/planning/test_plan_manager_poll_window.py, tests/planning/test_trade_monitor_wiring.py, tests/planning/test_near_stop_event.py, +tests/planning/test_plan_manager_live_gate.py | spec: 5. Monitoring and the callers v266 deferred; Tests | needs: -
V267-9 | part: 3 | code: swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::PlanManager._continuous, swingbot/core/planning/plan_manager.py::entry_bar_position, swingbot/core/planning/plan_manager.py::PlanManager._feed_bookkeeping, swingbot/core/planning/plan_manager.py::PlanManager._rest_for_reclaim, swingbot/core/planning/market_open.py::market_phase, swingbot/core/planning/plan_manager.py::+live_print, swingbot/core/planning/plan_manager.py::+bucket_day, +tests/planning/test_plan_manager_continuity.py, tests/planning/test_plan_manager_poll_window.py | spec: 5. Monitoring and the callers v266 deferred; Tests | needs: V267-8
V267-9b | part: 3 | code: swingbot/core/planning/plan_manager.py::bucket_day, swingbot/core/planning/market_open.py::market_phase, tests/planning/test_plan_manager_continuity.py | spec: 5. Monitoring and the callers v266 deferred; Tests | needs: V267-9
V267-10 | part: 4 | code: swingbot/core/planning/plan_manager.py::PlanManager._step_active, swingbot/core/planning/plan_manager.py::PlanManager._step_partial, swingbot/core/planning/plan_manager.py::PlanManager._close_runner, swingbot/core/planning/plan_manager.py::PlanManager._active_stop, swingbot/core/planning/plan_manager.py::poll_stop_fill, swingbot/core/planning/plan_manager.py::PlanManager._persist_terminal, swingbot/core/planning/ext_prints.py, swingbot/core/planning/plan_manager.py::+PlanManager._stop_hit, swingbot/core/planning/plan_manager.py::+PlanManager._stop_fill, swingbot/core/planning/plan_manager.py::+PlanManager._target_hit, swingbot/core/planning/plan_manager.py::+PlanManager._target_fill, tests/planning/test_plan_manager_fills.py, tests/planning/test_plan_manager_active.py, +tests/planning/test_plan_manager_ext_exits.py | spec: 1. Resting-order model (all three legs live 23h); 2. What the bot sees between polls, and the print filter; Tests | needs: V267-3, V267-5, V267-7, V267-9, V267-9b
V267-11 | part: 4 | code: swingbot/core/planning/plan_manager.py::PlanManager.__init__, swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::PlanManager._step_safely, swingbot/core/planning/plan_manager.py::_manager, swingbot/core/planning/plan_manager.py::QuotePrices, swingbot/core/planning/ext_prints.py, swingbot/core/marketdata/providers/router.py, +swingbot/core/planning/ext_feed.py, swingbot/core/planning/plan_manager.py::+overnight_feed_status, +tests/planning/test_plan_manager_ext_feed.py | spec: 2. What the bot sees between polls, and the print filter; 7. Overnight quotes from providers; Tests | needs: V267-1, V267-6, V267-10
V267-12 | part: 4 | code: swingbot/core/planning/plan_manager.py::PlanManager._step_limit, swingbot/core/planning/plan_manager.py::PlanManager._fill_pending, swingbot/core/planning/plan_manager.py::PlanManager._step_pending, swingbot/core/planning/plan_manager.py::PlanManager._cancel_risk_cap, swingbot/core/planning/ext_feed.py, swingbot/core/planning/lifecycle.py::limit_hit, +tests/planning/test_plan_manager_ext_entries.py | spec: 1. Resting-order model (all three legs live 23h); 3. Risk: the 2 % cap, heat and the loss brake; Tests | needs: V267-11
V267-13 | part: 4 | code: swingbot/core/planning/builders.py::_settle_market_entry, swingbot/core/planning/gap_reclaim.py::waits_for_open, swingbot/core/planning/gap_reclaim.py::decide_at_open, swingbot/core/planning/gap_reclaim.py::next_open_applies, swingbot/core/planning/next_open_entry.py::next_open_exit, swingbot/core/planning/plan_manager.py::PlanManager._step_market_open, swingbot/core/planning/plan_manager.py::PlanManager._fill_at_open, tests/planning/test_plan_manager_market_open.py, tests/planning/test_gap_reclaim.py, +tests/planning/test_turtle_soup_auction.py | spec: 1. Resting-order model (all three legs live 23h); Tests | needs: V267-8
V267-14 | part: 5 | code: swingbot/core/planning/session_expiry.py, swingbot/core/planning/plan_manager.py::PlanManager._session_window, swingbot/core/planning/plan_manager.py::PlanManager._expire_window, swingbot/admin/api_v1/live.py::_session_expiry, swingbot/admin/api_v1/live.py::_next_expiry, swingbot/commands/views.py::_sessions_left, swingbot/core/planning/session_expiry.py::+trade_date_end, tests/planning/test_session_expiry.py, +tests/planning/test_v267_validity.py | spec: 4. Validity and what the alert tells the partner; Tests | needs: V267-12
V267-15 | part: 5 | code: swingbot/core/edge/frictions.py::net_r_legs, swingbot/core/tracking/performance.py::TradeLog.record_plan_fill, swingbot/core/planning/plan_manager.py::PlanManager._feed_bookkeeping, swingbot/core/planning/plan_manager.py::PlanManager._fill_pending, swingbot/core/planning/plan_manager.py::PlanManager._fill_at_open, +swingbot/core/planning/net_r.py, tests/tracking/test_record_plan_fill.py, +tests/planning/test_v267_net_r.py, +tests/edge/test_net_r_legs_fill_entry.py | spec: 6. RTH counterfactual and the decision rule; 1. Resting-order model (all three legs live 23h); Tests | needs: V267-3, V267-10, V267-12, V267-14
V267-16 | part: 5 | code: swingbot/core/planning/plan_manager.py::PlanManager._feed_bookkeeping, swingbot/core/planning/plan_manager.py::PlanManager.take_exit_failures, swingbot/core/planning/plan_manager.py::drain_exit_failures, swingbot/commands/scanning/loops.py::_post_exit_failures, swingbot/commands/scanning/loops.py::trade_monitor, swingbot/core/edge/ext_brake.py, swingbot/core/planning/plan_manager.py::+drain_ext_notices, swingbot/commands/scanning/loops.py::+_post_ext_notices, +tests/planning/test_plan_manager_ext_brake.py, +tests/commands/test_ext_notices_post.py | spec: 3. Risk: the 2 % cap, heat and the loss brake; 4. Validity and what the alert tells the partner; Tests | needs: V267-4, V267-15
V267-17 | part: 6 | code: swingbot/core/edge/heat.py::heat_check, swingbot/core/edge/correlation.py::cluster_exposure, swingbot/core/edge/correlation.py::cluster_check, swingbot/core/scanning/scan_run.py::_persist_plan_v2, swingbot/core/scanning/short_run.py::_alert_for, swingbot/core/scanning/short_run.py::_stamp_risk_flags, swingbot/core/scanning/outlook_run.py::_issue, swingbot/core/planning/plan_store.py::PlanStore.open_plans, +swingbot/core/edge/issue_gate.py, +tests/edge/test_issue_gate.py, +tests/scanning/test_v267_issue_rejection.py | spec: 3. Risk: the 2 % cap, heat and the loss brake; 4. Validity and what the alert tells the partner; Tests | needs: V267-3, V267-4
V267-18 | part: 6 | code: swingbot/core/scanning/strategy_pass.py::_open_trade, swingbot/core/scanning/strategy_pass.py::_stamp_issued_for_open, swingbot/core/edge/issue_gate.py, tests/scanning/test_strategy_pass_emit.py, +tests/scanning/test_strategy_pass_heat.py | spec: 3. Risk: the 2 % cap, heat and the loss brake | needs: V267-17
V267-19 | part: 6 | code: swingbot/core/analytics/risk_payload.py::market_body, swingbot/admin/api_v1/risk.py::set_killswitch, swingbot/core/edge/issue_gate.py, swingbot/core/edge/ext_brake.py, tests/admin_snapshots/test_risk_payload.py, tests/admin_snapshots/test_risk_route.py, +tests/admin_snapshots/test_risk_resting_heat.py, +tests/admin/test_api_ext_brake.py | spec: 3. Risk: the 2 % cap, heat and the loss brake | needs: V267-4, V267-17
V267-20 | part: 7 | code: swingbot/core/marketdata/data.py::is_us_market_active, swingbot/commands/scanning/loops.py::tape_feed, swingbot/core/analytics/admin_snapshots.py::expected_bar_date, swingbot/admin/api_v1/market_updates.py::status_block, swingbot/admin/api_v1/session.py, swingbot/admin/freshness.py, swingbot/admin/watchlist_rows.py, +tests/marketdata/test_v267_market_active.py, +tests/commands/test_tape_feed_overnight.py, +tests/admin_market/test_status_overnight_feed.py | spec: 5. Monitoring and the callers v266 deferred; 7. Overnight quotes from providers; Tests | needs: V267-11, V267-16
V267-21 | part: 7 | code: swingbot/bot_core.py::in_session, swingbot/core/marketdata/daily_delta.py::_today_ny, swingbot/core/scanning/fetch.py, +tests/commands/test_in_session_v267.py, +tests/marketdata/test_today_trade_date.py | spec: 5. Monitoring and the callers v266 deferred; Tests | needs: V267-8
V267-22 | part: 7 | code: swingbot/core/presentation/instructions.py::ticket_for, swingbot/core/presentation/instructions.py::market_on_open_lines, swingbot/core/scanning/execution_embeds.py::build_ticket_embed, swingbot/admin/queries.py::_plan_rows, swingbot/core/market/events.py::earnings_snapshot, swingbot/commands/views.py::_sessions_left, +swingbot/core/presentation/order_line.py, +tests/presentation/test_order_line.py, tests/presentation/test_instructions.py | spec: 4. Validity and what the alert tells the partner; 8. Discord and admin UI | needs: V267-14, V267-17
V267-23 | part: 7 | code: swingbot/core/scanning/lifecycle_embeds.py::_filled_fields, swingbot/core/scanning/lifecycle_embeds.py::_closed_fields, swingbot/core/scanning/lifecycle_embeds.py::+session_print_line, +tests/scanning/test_lifecycle_session_print.py | spec: 8. Discord and admin UI | needs: V267-15
V267-24 | part: 8 | code: swingbot/core/planning/exit_sim_v2.py::simulate_exit_v2, swingbot/core/planning/exit_sim.py::ExitResult, swingbot/core/backtesting/instrument/contract.py::resolve, swingbot/core/scanning/strategy_pass.py::completed_frame, scripts/reports/reconcile/layer1.py, swingbot/core/db/repositories/plan_rth_cf.py, +swingbot/core/analytics/rth_counterfactual.py, +tests/analytics/test_rth_counterfactual.py | spec: 6. RTH counterfactual and the decision rule; Tests | needs: V267-3, V267-15
V267-25 | part: 8 | code: swingbot/refresher/loop.py::CycleContext, swingbot/refresher/benchmarks.py::benchmarks_step, tests/refresher/test_benchmarks_step.py, swingbot/core/analytics/rth_counterfactual.py, +swingbot/refresher/rth_cf.py, +tests/refresher/test_rth_cf_step.py | spec: 6. RTH counterfactual and the decision rule | needs: V267-24
V267-26 | part: 8 | code: swingbot/core/backtesting/instrument/stats.py::week_cluster_bootstrap_sums, swingbot/core/backtesting/instrument/stats.py::week_sums, swingbot/core/analytics/risk_metrics.py::max_drawdown_r, scripts/reports/preregistration_ledger.py, +swingbot/core/analytics/rth_pairs.py, +scripts/reports/rth_cf_verdict.py, +tests/analytics/test_rth_pairs.py, +tests/scripts/test_rth_cf_verdict.py | spec: 6. RTH counterfactual and the decision rule; Tests | needs: V267-24
V267-27 | part: 8 | code: swingbot/admin/api_v1/analytics.py::analytics_partials, swingbot/core/analytics/rth_pairs.py, tests/admin/test_api_analytics.py, +tests/admin/test_api_rth_cf.py | spec: 6. RTH counterfactual and the decision rule; 8. Discord and admin UI | needs: V267-26
V267-28 | part: 9 | code: frontend/src/app/ui/attention/market-chip.ts, frontend/src/app/ui/attention/market-chip.spec.ts, frontend/src/app/ui/attention/attention.ts, frontend/src/app/api/models.ts | spec: 8. Discord and admin UI | needs: -
V267-29 | part: 9 | code: frontend/src/app/workspaces/trades/plan-card.ts, frontend/src/app/workspaces/trades/plan-card.spec.ts, frontend/src/app/workspaces/trades/trade-detail.ts, frontend/src/app/workspaces/trades/trade-figures.ts, frontend/src/app/api/models.ts | spec: 4. Validity and what the alert tells the partner; 8. Discord and admin UI | needs: V267-22
V267-30 | part: 9 | code: frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/workspaces/analytics/analytics.spec.ts, frontend/src/app/workspaces/analytics/tabs/partials.ts, frontend/src/app/stores/analytics.store.ts, frontend/src/app/api/api-client.ts, frontend/src/app/shell/palette/palette-items.ts, +frontend/src/app/workspaces/analytics/tabs/rth-cf.ts, +frontend/src/app/workspaces/analytics/tabs/rth-cf.spec.ts | spec: 8. Discord and admin UI | needs: V267-27
V267-31 | part: 9 | code: frontend/src/app/workspaces/risk/risk.ts, frontend/src/app/stores/risk.store.ts, frontend/src/app/shell/killswitch-chip.ts, frontend/src/app/api/api-client.ts | spec: 3. Risk: the 2 % cap, heat and the loss brake | needs: V267-19
V267-32 | part: 10 | code: docs/claude/known-traps.md, docs/claude/architecture.md, AGENTS.md, .claude/skills/alert-surface/SKILL.md | spec: Rollout | needs: V267-31
V267-33 | part: 10 | code: VERSION.json, scripts/reports/preregistration_ledger.py, docs/superpowers/results/preregistration-ledger.jsonl | spec: 6. RTH counterfactual and the decision rule; Rollout | needs: V267-32
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-04-v267-23h-plan-lifecycle_1-foundations.md` | V267-1..V267-4 | minute bars and provider check, config keys, plan fields and `plan_rth_cf`, brake state |
| 2 | `2026-12-04-v267-23h-plan-lifecycle_2-print-model.md` | V267-5..V267-7 | half-tick tolerance shared with replay, print filter, minute-bar observations and fill prices |
| 3 | `2026-12-04-v267-23h-plan-lifecycle_3-clock.md` | V267-8, V267-9, V267-9b | live gate, session label, watched print, continuity and day buckets on `trade_date` |
| 4 | `2026-12-04-v267-23h-plan-lifecycle_4-resting-orders.md` | V267-10..V267-13 | stop/target booking, outside-regular feeder, entry legs and bracket, Turtle Soup auction |
| 5 | `2026-12-04-v267-23h-plan-lifecycle_5-validity-booking-brake.md` | V267-14..V267-16 | 20:00 expiry, net R once and fixed shares, brake bookkeeping and notices |
| 6 | `2026-12-04-v267-23h-plan-lifecycle_6-issue-risk.md` | V267-17..V267-19 | issue gate on every path, admin risk view and brake clear |
| 7 | `2026-12-04-v267-23h-plan-lifecycle_7-callers-alerts.md` | V267-20..V267-23 | v266 deferred callers, order line, session and print in embeds |
| 8 | `2026-12-04-v267-23h-plan-lifecycle_8-counterfactual.md` | V267-24..V267-27 | RTH replay, refresher step, pairing and verdict, analytics route |
| 9 | `2026-12-04-v267-23h-plan-lifecycle_9-frontend.md` | V267-28..V267-31 | MarketChip phase, order line UI, Insights tab, risk page |
| 10 | `2026-12-04-v267-23h-plan-lifecycle_10-docs-release.md` | V267-32, V267-33 | docs, Codex mirror, release, pre-registration row |

## Spec coverage

| Spec item | Tasks |
|---|---|
| § 1 resting legs in every live phase; pause/closed → gap | V267-10, V267-11, V267-12 |
| § 1 entry limit through, better print after gap | V267-5, V267-7, V267-12 |
| § 1 stop bar model, no at-stop shortcut outside regular | V267-7, V267-10 |
| § 1 bracket honesty; `decide_at_open` only for off mode / CF | V267-12, V267-24 |
| § 1 Turtle Soup at the 09:30 auction, stop rests 23h | V267-13, V267-10 |
| § 1 shares fixed at issue | V267-15 |
| § 2 minute bars, stop-first, `sampled` | V267-1, V267-7, V267-11 |
| § 2 print filter, confirmation, half-tick, persisted print | V267-5, V267-6, V267-10, V267-11, V267-12 |
| § 3 2 % cap at fill, MOO open-gap check | V267-12 (cap bypass only for the bracket), V267-13 |
| § 3 heat counts resting plans, rejection | V267-17, V267-18 |
| § 3 loss brake (Handoff 1, 2) | V267-4, V267-16 |
| § 3 admin risk view | V267-19, V267-31 |
| § 4 trade-date sessions, 20:00 expiry | V267-9, V267-14 |
| § 4 order line, cancel-by, earnings warning | V267-22, V267-29 |
| § 4 flips apply to new plans, notice | V267-16, V267-17 |
| § 5 PlanManager in every live phase, near-stop arms | V267-8 |
| § 5 migrated callers | V267-8, V267-9, V267-9b, V267-20, V267-21 |
| § 5 `_last_seen` by trade date, restart = gap | V267-9 |
| § 5 `next_session_scan` plans rest immediately | Handoff 8 (stop-entry: not resting); V267-14 (window opens at issue for resting-model plans) |
| § 6 CF on termination, `plan_rth_cf`, plan fields, `activated_at` | V267-3, V267-24, V267-25 |
| § 6 R and frictions once | V267-15, V267-24 |
| § 6 pairing, union population, decisive CI, ledger | V267-26, V267-33 |
| § 7 provider check, no-quote path, ops status | V267-1, V267-11, V267-20 |
| § 8 embeds, MarketChip, Insights panel, order line UI | V267-23, V267-28, V267-29, V267-30 |
| Rollout `EXT_ENTRIES` default on | V267-2 |

## Handoff

Decisions fixed before the parts are written (controller and partner,
2026-12-06). Part writers build on them; none is reopened in a task.

1. **Loss brake (partner decision 2026-12-06).** There is no daily or weekly loss throttle in code. Do not build one. "Loss brake" means: the existing drawdown ladder (`DD_LADDER`), the streak damper (`STREAK_TRIGGER`) and the kill switch in `swingbot/core/edge/throttle.py` apply in every v266 phase (not only RTH), plus the new `EXT_LOSS_STREAK` auto-flip. None of the three reads the session today, so "every phase" needs no code beyond keeping it that way; V267-17's test pins that the kill switch still labels a plan issued in the overnight phase. A daily or weekly cap is out of scope.
2. **`EXT_LOSS_STREAK` auto-flip (controller decision).** The bot never rewrites `.env`. The brake is a DB-backed flag modelled on the kill switch: a second row, `key = "ext_brake"`, of the existing `killswitch` table (no new table). Effective extended-hours entries = `config.EXT_ENTRIES == "on"` AND brake not set. The admin clears it (V267-19 route, V267-31 button). On trip the bot posts a Discord notice (V267-16). Flips apply only to plans issued afterwards (spec § 4): `ext_eligible` is stamped at issue (V267-17, V267-18) and never rewritten.
3. **Heat double count (controller decision).** When heat counts resting plans at full planned risk at issue, a PENDING plan that already has a placeholder trade-log row (`performance.py` `record_plan_fill` docstring, ~1010) is counted once, through its trade row, not twice. Pinned by `test_pending_plan_with_placeholder_counts_once` (V267-17). Open positions keep today's `open_heat` measure (original risk); the spec's "at its current stop" is read conservatively, since original risk is never below current-stop risk.
4. **Heat is a real rejection (spec § 3).** A plan breaching portfolio or correlated heat is not stored and not posted, and logs `plan rejected (<reason>)`. Every issue path is covered: `scan_run` (confluence), `short_run`, `outlook_run` (V267-17) and `strategy_pass` (V267-18, which has no heat check today). The flag-only `heat_blocked`/`cluster_blocked` stamps stay as they are (they no longer fire for a plan the gate passed, except in a race).
5. **Shares fixed at issue, better print after a gap** are deliberate spec changes to `TradeLog.record_plan_fill` (V267-15) and `PlanManager._step_limit` (V267-12). Existing tests pinning the old behaviour are updated, not deleted.
6. **1-minute bars.** A `1Min` timeframe joins the Alpaca provider for the intra-poll read (V267-1). With none available (other provider, error, empty, or lagging past 120 s), the fill or exit is flagged `sampled` (spec § 2).
7. **`activated_at`** is added as a stored `TradePlanV2` doc field, written by `record_transition` on the first ACTIVE, per `docs/claude/schema-evolution.md` (a doc field needs no DDL; the one Alembic revision `v267_001`, `down_revision = "v266_001"`, creates `plan_rth_cf`). `recycle_candidates` (the only reader, with the dead `p.risk_per_share` read) has no caller anywhere and no task touches it, so it stays as is.
8. **Turtle Soup and the plans the spec is silent on.** Live market-on-open waits for the 09:30 auction (V267-13) instead of going ACTIVE at build. **Spec gap:** stop-entry plans and v192 waiting-market plans are not addressed by spec § 1; they keep today's RTH-only behaviour and gain no overnight resting: under `23x5` a stop-entry plan's entry stage steps only in `regular` (V267-12), and v192 plans keep their `market_phase` machinery, with overnight reading as BEFORE (V267-9). Once ACTIVE, every plan's stop rests 23h like any other (Global Constraints). **Partner decision 2026-12-06 (outlook plans):** spec § 5 wins for `next_session_scan` (outlook) plans: their stop entries **rest from issue in every live phase**, under the same print filter, half-tick rule, heat-at-issue and `EXT_ENTRIES`/brake gating as limit plans, and their validity window opens at issue (V267-14). The exemption is keyed on the plan's outlook origin, not on stop entries in general: every other stop-entry plan and v192 waiting-market plans stay RTH-only. V267-12 (entry stage) and V267-14 (window) carry this; V267-17's `ext_eligible` stamp marks outlook stop entries eligible.
9. **Bump:** level only (bot minor, ui minor). `VERSION.json` (ui 1.54.0 / bot 2.20.6 at brief time) is ahead of the spec's version line; V267-33 bumps from whatever `VERSION.json` says then.
10. **Breaking tests** listed by the brief (the poll-window quiet-hours tests, the monkeypatches of `plan_manager.is_quiet_hours` / `plan_manager.is_regular_session` in `test_trade_monitor_wiring.py` and `test_near_stop_event.py`, the `analytics.spec.ts` tab list) are updated in the task that migrates their caller: V267-8 (poll window, monkeypatches), V267-9 (the 2026-09-14 regression test stays, re-anchored), V267-30 (tab list).

Interpretations the part writers apply (not partner decisions; flagged for `/panel`):

- **Minute bars and the filter.** A minute bar's extreme is checked against the poll's quote when that quote is fresh; without a fresh quote, bars fall to the confirmation rule like polls (consecutive observations beyond the level).
- **Confirmation fill price** ("the second confirming print") applies to stops; limit legs under confirmation keep limit-or-better (the level, or the confirming print after a gap).
- **Counterfactual R** is the replay's own `r_total` (spec test: equals the `exit_sim_v2` replay); the live arm's `net_r_total` uses planned risk. For limit plans the two denominators coincide.
- **Union population:** a pair is in it when the live arm has a fill or exit session other than `regular`, or the arms disagree on whether the plan filled.
- **`bot_core.in_session`:** the configured hour window is unchanged; its weekend guard becomes "the v266 phase is not `closed`" under `23x5` (holidays and Sunday night handled by the calendar); under `rth` the old Berlin weekday rule stays.
