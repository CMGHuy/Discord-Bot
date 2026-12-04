# v267 — 23h plan lifecycle: activate on issue, liquidity guard, RTH counterfactual

**Version:** ui 1.53.0 · bot 2.20.4
**Bump:** bot minor, ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** veteran-trader, risk-manager, quant-engineer

Spec 2 of 2 for US 24/5 trading. **Depends on v266** (five-state session
clock, `trade_date`, RTH-only bars); no task here starts before v266 merges.

## Why

From 2026-12-06 US equities trade 23/5 (v266 § Why). The partner's decision
(brainstorm 2026-12-04): the bot issues and manages trades through the whole
23h day, pausing only 20:00-21:00 New York. Today it cannot:

- The PlanManager sleeps 23:00-08:00 Berlin (`session.is_quiet_hours`,
  `plan_manager.py:727-760`) — 17:00-02:00 New York, the heart of the new
  session. An overnight print through a stop is only seen at the next poll and
  handled by the gap-fill rules.
- Entries are decided at the first 09:30 open after issue
  (`market_open.py:1-104`, `gap_reclaim.decide_at_open`); a plan issued after
  the close cannot fill before the morning.
- One-session plans expire at the 16:00 close (`plan_manager.py:1131-1142`,
  `admin/api_v1/live.py:91-105`).

**Why `Edge: none (integrity)` and not `expectancy`.** This spec does not claim
a profit mechanism. It adapts execution to a market-structure change the
partner chose to trade, and it **measures** the effect: every plan carries its
regular-hours counterfactual, and a pre-registered rule (§ 4) pulls entries
back to regular hours if 23h execution is shown to cost expectancy. Overnight
liquidity at launch will be thin and spreads wide, so the prior is that
unguarded overnight entries would hurt; the guard (§ 2) and the counterfactual
exist because of that prior.

Signals are unchanged: computed on completed RTH daily bars (v266 § 4). Only
**when** a plan is issued, filled, stopped and targeted changes.

## What changes

### 1. Activation and monitoring

- A plan is **live from issue** in any v266 state except `pause` and
  `closed`. A plan issued after the 16:00 close may fill in `afterhours` or
  `overnight`.
- The open decision becomes an **activation decision**: on the first
  **liquid** print after `issued_at` (§ 2), the same rules `decide_at_open`
  applies today, in the same order — price through the stop → cancel; past the
  entry but short of the stop → rest for a reclaim; outside the 2 % dollar-risk
  cap → cancel; otherwise fill at that print.
  `market_open.py`'s phases collapse to WAITING (no liquid print yet) /
  DECIDED; `PREMARKET_STOP_CONFIRM_POLLS` keeps its role as the confirm count
  for a print through the stop.
- Turtle Soup next-open orders (`next_open_entry.py`): the replay still fills
  at `Open[t+1]` (RTH). Live, the order is placed at issue and fills on the
  first liquid print, like every other entry; the difference is recorded by
  the counterfactual.
- The PlanManager runs in every live state; `is_quiet_hours` is replaced by
  the v266 clock (`state in {pause, closed}` → idle). Near-stop alerts
  (`plan_manager.py:289-291`) arm in every live state.
- Scan and outlook timing: `session_scan` keeps running on completed RTH bars;
  its Berlin window (`bot_core.in_session`) is re-expressed in New York time
  and may run after the close. `next_session_scan` (23:30 Berlin) keeps its
  slot: its plans now activate immediately instead of at 09:30.

### 2. Liquidity guard (asymmetric)

Outside `regular`, an **entry or target** counts only on a print that passes:

- quoted spread ≤ `EXT_MAX_SPREAD_R` × plan risk R (default 0.10), and
- at least `EXT_MIN_VOLUME` shares traded in the last 15 minutes
  (default set from the first week's measured overnight volumes; until then
  1 000).

No quote or volume data → the guard fails → nothing fills outside regular
hours and the plan behaves exactly as today. **Stops trigger on any print**,
liquid or not: a real resting stop fires on a thin overnight print, and
guarding it would flatter expectancy. Every fill and exit records its
session.

### 3. Expiry and time exit

- Session counts (`DEFAULT_EXPIRY_BARS`, `LIMIT_EXPIRY_BARS`,
  `views._sessions_left`, `lifecycle.pending_expired`) count **trade dates**.
- A one-session plan with `valid_session = D` expires at **20:00 New York on
  D**, the end of D's trade date, not at the 16:00 close
  (`_expire_window`, `session_expiry.py`, `api_v1/live.py`).
- The 10-session time exit (`time_exit.py`) keeps its 15:30 notice and its
  closing-auction price: the auction is the most liquid exit of the day.

### 4. RTH counterfactual and the decision rule

- When a plan closes, the existing replay (`exit_sim_v2`, gap-aware fills
  from `backtesting/instrument/fills.py`) re-runs it over the plan's completed
  RTH daily bars under today's model (fill at `Open[t+1]`, open-gap rules,
  RTH expiry). Stored per plan: `rth_cf_filled`, `rth_cf_outcome`,
  `rth_cf_r`. Also new: `activated_at`, `fill_session`, `exit_session`. One
  Alembic revision (`docs/claude/schema-evolution.md`), no read-time
  upcasting; closed plans before the revision keep NULL.
- **Pre-registered comparison** (one shot, `backtest-methodology.md`): at
  **N = 100** closed plans with at least one entry, exit or stop event outside
  regular hours, compute paired R (live 23h R − `rth_cf_r`, unfilled = 0R) and
  a bootstrap 95 % CI. CI wholly below zero → set `EXT_ENTRIES=off`: entries
  and targets revert to regular hours, **stop monitoring stays 23h**.
  Otherwise 23h stays. No re-run, no shrinking N; the verdict is written to a
  ledger row and this spec's `## Results`.
- `EXT_ENTRIES=on|off` (config, hot-reloaded) is also the manual kill switch.

### 5. Overnight quotes from providers

- First plan task, first trading day after launch: check whether the Alpaca
  account's feed serves overnight trades and quotes (SIP, or a separate
  overnight feed on the same plan). Record the answer in `## Results`.
- If yes: live quotes, spread and volume outside regular hours come from
  Alpaca. If no: the guard sees no quote, nothing fills outside regular hours,
  stops still trigger on any print the bot sees, and ops status says
  "overnight quotes unavailable".
- yfinance stays the RTH daily-bar source; it carries no overnight data.
- **No paid data feed is proposed or added** (`working-conventions.md`
  § Paid usage).

### 6. Discord and admin UI

- Fill and exit embeds show their session: "filled · overnight 02:14 ET".
  Plan cards and the trade drawer show the activation time, not "at the
  open".
- New panel "23h vs RTH" (Insights): pooled ExpR, win rate and N for the live
  book against its RTH counterfactual on the same plans, split by fill
  session, plus a row "stopped only outside regular hours". Designed for
  mobile, tablet and desktop (`docs/claude/ui-design.md`); empty state until
  the first counterfactual closes.

## Out of scope

Using overnight moves as a plan filter (needs a screen on several weeks of
real overnight data); eToro demo routing (`etoro-roadmap.md`); changing
signal bars.

## Tests

- Activation: a plan issued at 16:30 fills on a liquid after-hours print; an
  illiquid print (wide spread, low volume) does not fill; a print through the
  stop before activation cancels it; a print during `pause` is ignored.
- Stops: a thin overnight print through the stop closes the plan with
  `exit_session = overnight`.
- Expiry: a one-session plan expires at 20:00 New York, and a plan issued
  Friday 19:30 is still live Sunday 21:00.
- No-quote fallback: with no quote data, every entry waits for `regular`
  — byte-identical to today's path.
- `EXT_ENTRIES=off`: entries and targets wait for `regular`; stops still
  trigger overnight.
- Counterfactual: a plan filled overnight gets an `rth_cf_r` equal to the
  replay of the same plan through `exit_sim_v2`; unfilled-in-RTH → 0R.
- Frontend: the panel at three widths, empty state, one-row state.

## Rollout

Behind `EXT_ENTRIES` (default `on` per the partner's decision) and v266's
`SESSION_MODEL`. Deploy after v266 has run at least one trading day with the
guard and the provider check recorded.
