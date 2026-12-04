# v267 — 23h plan lifecycle: resting-order model, print filter, RTH counterfactual

**Version:** ui 1.53.0 · bot 2.20.4
**Bump:** bot minor, ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** veteran-trader, risk-manager, quant-engineer

Spec 2 of 2 for US 24/5 trading. **Depends on v266** (additive
`session_phase` / `trade_date` / `is_market_live`, RTH-only bars, the
`SESSION_MODEL` and `RTH_BAR_SOURCE` switches); no task here starts before
v266 merges.

## Why

From 2026-12-06 US equities trade 23/5 (v266 § Why). Partner decisions
(brainstorm 2026-12-04):

- The bot issues and manages trades through the whole 23h day, pausing only
  20:00-21:00 New York.
- Signals stay on completed RTH daily bars (v266).
- Rollout: live, with every plan's RTH counterfactual recorded and a
  pre-registered rule that can pull entries back to RTH.
- **The partner's broker rests entry, stop and target orders through the
  overnight session.** The bot must therefore model *those resting orders*,
  not an idealised fill, or its positions and R drift from the real book.
- Every event posts to Discord live, day or night; no digest, no night mute.

Today the bot cannot do this: the PlanManager sleeps 23:00-08:00 Berlin
(`session.is_quiet_hours`, `plan_manager.py:727-760`), i.e. 17:00-02:00 New
York; entries are decided at the first 09:30 open (`market_open.py:1-104`,
`gap_reclaim.decide_at_open`); one-session plans expire at the 16:00 close
(`plan_manager.py:1131-1142`, `admin/api_v1/live.py:91-105`).

**Why `Edge: none (integrity)`.** The spec claims no profit mechanism. It
adapts the bot to a market-structure change the partner chose to trade and
**measures** the effect with a paired counterfactual and a one-shot rule
(§ 6). The prior is that thin early overnight books cost expectancy; the
print filter, the frictions on both arms and the loss brake exist because of
that prior.

## What changes

### 1. Resting-order model (all three legs live 23h)

A plan's orders are **resting from issue** in every live v266 phase
(`overnight`, `premarket`, `regular`, `afterhours`); in `pause` and `closed`
no prints occur, so nothing fills, and the first valid print afterwards (the
21:00 reopen, the Sunday 21:00 open) is handled as a gap.

- **Entry limit** fills when a valid print (§ 2) trades *through* the limit
  (buy: print < limit; sell: print > limit). Fill price = the limit, or the
  print when the first valid print after a gap is already better than the
  limit (a gap-down open below a buy limit fills at the print).
- **Target limit** fills the same way.
- **Stop** fills at the **valid crossing print**, not at the stop level. A
  gap through the stop books the actual loss in R (below −1R when the print is
  beyond the stop).
- **Bracket honesty.** Price can gap through both entry and stop (a weekend
  gap, a post-earnings print). The broker would fill the entry and trigger the
  stop on the same or next print. The bot books exactly that. Today's
  open-decision rules in `gap_reclaim.decide_at_open` (open through stop →
  cancel, rest for a reclaim) assume the partner acts at the open; under
  resting 23h orders they no longer describe reality and apply only in
  `EXT_ENTRIES=off` mode and in the counterfactual (§ 6). The difference is
  what the counterfactual measures.
- **Market-on-open entries** (Turtle Soup, `next_open_entry.py`) stay
  market-on-open orders filled at the 09:30 opening auction: an auction order
  is the orderable form, and the live fill keeps matching the replay's
  `Open[t+1]`. Their stop and target then rest 23h like any other plan's.
- Signals, levels and share counts are unchanged: shares are fixed at issue
  from the planned entry-to-stop distance (§ 3).

### 2. Print filter (replaces the earlier liquidity guard)

A real resting order fires on a real trade, not on a bad tick. Outside
`regular`, a print counts for **any leg** only when:

- with quote data: it sits inside the current NBBO widened by
  `max(1 tick, EXT_PRINT_BAND_R × R)` (default 0.10R), and the quote is no
  older than `EXT_QUOTE_MAX_AGE_S` (default 60 s);
- without quote data: the same side of the level is seen on
  `PREMARKET_STOP_CONFIRM_POLLS` consecutive polls (today 2), the existing
  confirm count, now applied to every leg outside `regular`.

Rejected prints are logged with the reason. Inside `regular` the PlanManager
behaves as today.

### 3. Risk: the 2 % cap, heat and the loss brake

- **2 % dollar-risk cap.** A limit entry fills at the limit or better, so the
  realised entry-to-stop distance is never larger than planned and the cap
  holds at fill. A gap through the stop is not an entry over the cap; it is a
  loss booked at its true R (§ 1). Market-on-open entries keep today's
  open-gap cap check.
- **Portfolio and correlated heat count resting plans.** Under resting
  orders every issued plan can fill without the bot acting, including all of
  them at once at a 16:00 or Sunday 21:00 reopen. So at **issue** the heat
  check (`PORTFOLIO_HEAT_CAP_PCT`, `CORRELATED_HEAT_CAP_PCT`) counts every
  open position at its current stop **plus every unfilled resting plan at its
  full planned risk**. A plan that would breach either cap is not issued and
  logs `plan rejected (<reason>)`. No re-check at fill: the order is already
  at the broker and the bot cannot withdraw it.
- **Loss brake.** The existing daily and weekly loss throttle gates issuance
  in every phase, not only RTH. In addition, `EXT_LOSS_STREAK` (default 4)
  consecutive stop-outs whose crossing print came outside `regular` flips
  `EXT_ENTRIES=off` automatically and posts a Discord notice. This is a safety
  brake, not a reading of the pre-registration (§ 6).
- **Admin risk view** (`risk_payload.py`, `api_v1/risk.py`) shows the same
  heat the issuer enforces, resting plans included.

### 4. Validity and what the alert tells the partner

- Session counts (`DEFAULT_EXPIRY_BARS`, `LIMIT_EXPIRY_BARS`,
  `views._sessions_left`, `lifecycle.pending_expired`) count **trade dates**
  (v266 `trade_date`).
- A one-session plan with `valid_session = D` expires at **20:00 New York on
  D**, the end of D's trade date (`_expire_window`, `session_expiry.py`,
  `api_v1/live.py`).
- Every alert carries an **order line** the partner can place without
  re-deriving anything: entry limit, stop, target, "extended-hours / 23h
  eligible", and **"cancel by <weekday> 20:00 ET <date>"** (or the
  market-on-open note for Turtle Soup). In `EXT_ENTRIES=off` mode the line
  says "regular hours only".
- **Earnings warning, not a veto.** If the ticker reports after the close or
  before the open while the entry order is resting, the alert says so ("entry
  order rests through earnings <date> after close"). A veto would be a
  fill-timing filter needing Stage −1 reachability first (v192); out of
  scope.
- The 10-session time exit (`time_exit.py`) keeps its 15:30 notice and
  closing-auction price.
- `EXT_ENTRIES` flips (manual or by the brake) apply to plans issued after
  the flip. Plans already resting keep the order line they were issued with,
  and the bot keeps modelling them that way. Every flip posts a Discord notice.

### 5. Monitoring and the callers v266 deferred

- The PlanManager runs in every live phase; `is_quiet_hours` gives way to
  `is_market_live`. Near-stop alerts (`plan_manager.py:289-291`) arm in every
  live phase. All events post live (partner decision).
- Migrated onto the v266 clock, each deliberately and with its own test:
  `plan_manager.py:799-815` (the watched-print rule: a print counts as live
  when `is_market_live` *and* it was printed in the current phase, which
  keeps the 2026-09-14 fix: yesterday's after-hours print is never a live
  overnight print), `market_open.py:104`, `plan_manager._session_label` and
  its copy `planning/rebuild.py:50-56` (one function), the
  `session_date`/`market_today` day-bucketing in `plan_manager.py`
  (`:480,690,1349,1467,1504,1523`) onto `trade_date` (None never reaches
  them: they run only in live phases), `daily_delta.py:91 _today_ny`,
  `bot_core.in_session` (re-expressed in New York time on `session_phase`),
  `data.py:990 is_us_market_active` and its callers
  (`admin/api_v1/session.py:127`, `admin/freshness.py:133`,
  `admin/watchlist_rows.py:221,233,279`), `tape_feed`
  (`commands/scanning/loops.py:1355-1366`: polls overnight only while a plan
  is resting or open, closed cadence otherwise),
  `analytics/admin_snapshots.py:116-120`. `core/market/events.py`
  earnings `days_away` stays on the calendar date (not a session concept).
- `session_scan` keeps running on completed RTH bars; `next_session_scan`
  (23:30 Berlin) keeps its slot, and its plans rest immediately instead of
  waiting for 09:30.

### 6. RTH counterfactual and the decision rule

- When a plan closes, the existing replay (`exit_sim_v2`, gap-aware fills from
  `backtesting/instrument/fills.py`) re-runs it on completed RTH daily bars
  under today's model (`Open[t+1]`, open-gap rules, RTH expiry). Stored per
  plan: `rth_cf_filled`, `rth_cf_outcome`, `rth_cf_r`; also `activated_at`,
  `fill_session`, `exit_session`, `exit_print_r` (the realised R at the
  crossing print). One Alembic revision (`docs/claude/schema-evolution.md`),
  no read-time upcasting; earlier plans keep NULL.
- **Frictions on both arms** (`swingbot/core/edge/frictions.py`): the live
  arm pays the measured half-spread at each fill outside `regular` where a
  quote exists (else the frictions model's extended-hours cost), the
  counterfactual pays the model's RTH cost. Neither arm is booked at a
  frictionless print.
- **Pairing:** a plan unfilled in one arm scores 0R in that arm; the pair is
  kept.
- **Pre-registered comparison** (one shot, `backtest-methodology.md`): at
  **N = 100** closed plans with at least one entry, exit or stop event outside
  regular hours, compute paired R (live − counterfactual) with a bootstrap
  95 % CI. CI wholly below zero → `EXT_ENTRIES=off` (entries and targets in
  regular hours only; stops stay 23h). Otherwise 23h stays. No re-run, no
  shrinking N; verdict to a ledger row and this spec's `## Results`.
  Reported beside it, not deciding: dollars at fixed risk, worst single loss
  in R, and max drawdown by arm (`risk_metrics.py`).

### 7. Overnight quotes from providers

- First plan task, first trading day after launch, run on the VM: check
  whether the Alpaca account serves overnight trades and quotes (SIP, or an
  overnight feed on the same plan). Result in `## Results`.
- If yes: quotes for the print filter and the half-spread come from Alpaca.
  If no: the filter uses poll confirmation (§ 2), the live arm uses the model
  cost, and ops status says "overnight quotes unavailable".
- **Sunday 2026-12-06 before the check:** if v267 is already deployed, the
  no-quote path is in force: all legs need poll confirmation outside
  `regular`, stops included.
- yfinance carries no overnight data and stays the RTH daily-bar source.
- **No paid data feed is proposed or added** (`working-conventions.md`
  § Paid usage).

### 8. Discord and admin UI

- Fill and exit embeds show their session and print: "stopped · overnight
  02:14 ET at 41.20 (−1.35R)". Plan cards and the trade drawer show the
  order line and the cancel-by time instead of "at the open".
- New Insights panel "23h vs RTH": ExpR, win rate, N, dollars at fixed risk
  and worst loss in R for the live book against its counterfactual on the
  same plans, split by fill and exit session. Mobile, tablet and desktop
  (`docs/claude/ui-design.md`); empty state until the first counterfactual
  closes.

## Out of scope

Using overnight moves as a plan filter or an earnings veto (each needs its
own screen or Stage −1 reachability); eToro demo routing
(`etoro-roadmap.md`); changing signal bars; stop-distance retuning for 23h
gap risk (a harvest question for the counterfactual's data, not a guess now).

## Tests

- Entry limit fills on a valid print through it, not on a touch at it; fills
  at the print after a gap that opens beyond the limit.
- Stop: a valid print 3 ATR through the stop records R < −1; a bad print
  outside the widened NBBO is ignored; without quotes, one poll beyond the stop
  does not fill, two do.
- Bracket gap: a Sunday 21:00 first print through both entry and stop fills
  then stops, with the realised R; the same plan under `EXT_ENTRIES=off`
  follows today's cancel rule.
- Pause: no fills 20:00-21:00; the 21:00 print through the stop is booked as
  a gap exit.
- Turtle Soup fills at the 09:30 auction; its stop rests overnight.
- Heat: a plan whose planned risk plus resting plans' risk breaches the heat
  or correlated cap is not issued and logs `plan rejected (`.
- Brake: `EXT_LOSS_STREAK` overnight stop-outs flip `EXT_ENTRIES=off` and
  post a notice; resting plans keep their order line.
- Expiry: one-session plan ends 20:00 New York on D; a Friday 19:30 plan is
  still resting at Sunday 21:00.
- Watched print: at 02:00 ET yesterday's after-hours print is not live
  (2026-09-14 regression).
- Counterfactual: `rth_cf_r` equals the `exit_sim_v2` replay with frictions;
  unfilled → 0R in that arm.
- Each migrated caller in § 5 keeps byte-identical RTH behaviour under
  `SESSION_MODEL=rth`.
- Frontend: order line, session labels and the panel at three widths, empty
  and one-row states.

## Rollout

Behind `EXT_ENTRIES` (default `on`, the partner's decision) and v266's
`SESSION_MODEL`. Deploy after v266 has run at least one trading day with its
bar measurement recorded. Code rollback: `scripts/ops/rollback_to.sh`.

## Panel review

veteran-trader (2026-12-04):

1. BLOCKING — stop on any print: no bad-print filter, no stated fill price, broker overnight stop eligibility -- applied: § 2 print filter on every leg, stop fills at the crossing print (§ 1); partner confirmed all legs rest 23h at the broker.
2. BLOCKING — activation as a market fill at first liquid print vs resting orders; no order form in the alert -- applied: § 1 resting-order model, § 4 order line.
3. BLOCKING — liquidity-guarded entries diverge from a limit that fills on any touch; expiry vs broker DAY orders -- applied: guard replaced by the print filter, cancel-by time in the alert.
4. BLOCKING — no frictions, comparison biased toward 23h -- applied: § 6 frictions on both arms.
5. ADVISORY — flat volume threshold not size-scaled -- applied: volume threshold removed with the guard; the print filter is quote-based.
6. ADVISORY — activation into an after-close earnings print -- applied: alert warning (§ 4); veto out of scope (needs Stage −1).
7. ADVISORY — weekend and pause gaps -- applied: § 1 gap handling, tests.
8. ADVISORY — night alerts -- rejected: partner chose to post everything live, no digest or mute.
9. ADVISORY — `EXT_ENTRIES=off` transition undefined -- applied: § 4, flips apply to new plans and post a notice.
10. ADVISORY — Turtle Soup divergence -- applied: stays a market-on-open auction order, so it matches the replay.
11. ADVISORY — Sunday night before the provider check -- applied: § 7.

risk-manager (2026-12-04):

1. BLOCKING — 2 % cap anchor at a print fill -- applied: limit entries fill at limit or better, so the cap holds; market-on-open keeps today's check (§ 3).
2. BLOCKING — no heat or correlated re-check when many plans activate -- applied: heat at issue counts every resting plan at full planned risk (orders cannot be withdrawn at fill).
3. BLOCKING — loss at a thin print not booked as real R -- applied: `exit_print_r`, test at 3 ATR.
4. ADVISORY — no interim brake, no drawdown statement -- applied: loss throttle in every phase, `EXT_LOSS_STREAK` auto-flip, drawdown reported by arm.
5. ADVISORY — R-only view -- applied: dollars at fixed risk and worst loss in the panel and the report.
6. ADVISORY — pause-hour exposure -- applied: § 1, the first print after the pause is a gap exit.
7. ADVISORY — admin risk view and rejection log -- applied: § 3.
