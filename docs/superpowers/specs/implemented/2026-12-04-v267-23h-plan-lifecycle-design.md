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
- **Stop** fills per the bar model of § 2: at the stop (plus frictions) when
  the minute bar that crossed it opened on the safe side, at that bar's open
  when it opened beyond the stop (a gap), and at the sampled print when only
  a sampled price exists. A gap through the stop books the actual loss in R
  (below −1R). Outside `regular`, today's at-stop shortcut
  (`poll_stop_fill`, `plan_manager.py:61-62`, and the `_continuous` path at
  `:1086-1090,1445`, which books the stop whenever the previous poll was on the
  safe side) is replaced by this rule. A poll above the stop at 02:13 and a
  print 3 ATR below at 02:14 is a gap, not continuity.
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

### 2. What the bot sees between polls, and the print filter

**Intra-poll high and low.** A ~60 s poll samples one price, while the
broker's resting order and the replay's touch rules (`fills.py:43,58`) act on
every trade. Outside `regular`, each poll therefore also reads the **1-minute
bars since the last poll** (Alpaca, when § 7's check finds overnight bars)
and evaluates every leg against their High/Low in time order. The same
minute bar touching both stop and target books the stop (the replay's
stop-first rule). When no minute bars exist, the plan runs on sampled prices
and every fill and exit it books is flagged `sampled`. The live arm is then
an approximation, and § 6 reports the sampled share and excludes sampled
pairs from the decisive CI.

**Print filter.** A real resting order fires on a real trade, not on a bad
tick. Outside `regular`, a print or minute bar counts for **any leg** only
when:

- with quote data: it sits inside the current NBBO widened by
  `max(1 tick, EXT_PRINT_BAND_R × R)` (default 0.10R), and the quote is no
  older than `EXT_QUOTE_MAX_AGE_S` (default 60 s);
- without quote data: the same side of the level is seen on
  `PREMARKET_STOP_CONFIRM_POLLS` consecutive polls (today 2), the existing
  confirm count, now applied to every leg outside `regular`.

With poll confirmation the fill price is the **second** confirming print
(the first the bot could have acted on). A tick is $0.01 at or above $1 and
$0.0001 below (Reg NMS). Every price comparison against a level uses a
tolerance of half a tick, and the live "through" rule is pinned to the
replay's `limit_strict_fill` (`exit_sim_v2.py:337`), so a live and a
counterfactual fill at the same level cannot disagree through float
comparison.

Rejected prints are logged with the reason. The **accepted** print or bar
(price, timestamp, source, quote age, `sampled` flag) is persisted on the
fill or exit event, so an audit can reproduce the outcome. Inside `regular`
the PlanManager behaves as today.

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
- `_last_seen` / `first_seen_price` (`plan_manager.py:585,801-819`) move to
  `trade_date` keys: one bucket per 23h trade date. Across the pause and the
  weekend, a last-seen print from an earlier trade date never makes the first
  print of the next one "continuous"; it is a gap. `_last_seen` lives in
  memory only, so after a restart continuity is unknown and the next crossing
  is booked as a gap (pessimistic, never flattering).
- `session_scan` keeps running on completed RTH bars; `next_session_scan`
  (23:30 Berlin) keeps its slot, and its plans rest immediately instead of
  waiting for 09:30.

### 6. RTH counterfactual and the decision rule

- **When it is written.** The counterfactual (`exit_sim_v2`, gap-aware fills
  from `backtesting/instrument/fills.py`) replays the plan on completed RTH
  daily bars under today's model (`Open[t+1]`, open-gap rules, RTH expiry,
  breakeven, chandelier, giveback and time exit, `exit_sim_v2.py:154-245`).
  Its walk can outlive the live plan, e.g. live stopped overnight on t+1 while
  the RTH arm would still be open. So a daily job (refresher, after the close)
  re-runs every pending counterfactual on the bars available and writes it
  **only once its walk terminates** (filled-and-exited, or expired unfilled).
  Until then it is pending and the pair does not count.
- **Where it lives.** A new table `plan_rth_cf` (plan id, `rth_cf_filled`,
  `rth_cf_outcome`, `rth_cf_net_r`, terminated_at, replay version). On the
  plan: `fill_session` and `exit_session`, stored copies of the v266 phase at
  fill/exit time so a later boundary change never rewrites history;
  `net_r_total` (all legs, net of frictions); `exit_print_r`. `activated_at`
  is already read as a plan attribute (`plan_manager.py:2220-2222`): the
  plan's first task checks whether it is stored and either promotes it or adds
  it, per `docs/claude/schema-evolution.md`. One Alembic revision, no
  read-time upcasting; earlier plans keep NULL.
- **R and frictions, booked once.** R's denominator is the planned risk
  (`|planned entry − initial stop|`, shares fixed at issue); the numerator
  uses the actual fills, all legs (TP1 partial and runner) summed in
  `net_r_total`. Keep the existing `risk > 0` guard (`plan_manager.py:1442`).
  Frictions are applied **once**, through `costs.book` / `net_r_legs`
  (`swingbot/core/edge/frictions.py:71`), on both arms. Today the live arm
  books gross R (`plan_manager.py:1445-1450`) and the replay books net
  (`exit_sim_v2.py:88-106`); the live arm moves onto the same booking point.
  On legs outside `regular` the measured half-spread replaces the model
  slippage when a quote exists. Never both.
- **Pairing and population.** A plan unfilled in one arm scores 0R in that
  arm. The population is the **union**: plans whose live arm *or*
  counterfactual had any entry, exit or stop event that differs by session
  from the other arm, or any live event outside regular hours. That way the
  filter is not conditioned on the live arm alone. Pairs flagged `sampled`
  (§ 2) are reported but excluded from the decisive CI.
- **Pre-registered comparison** (one shot, `backtest-methodology.md`): at
  **N = 100** terminated, non-sampled pairs in that population, compute
  paired net R (live − counterfactual) with the seeded
  `week_cluster_bootstrap` (`backtesting/instrument/stats.py:26,58`). Sunday
  gaps and earnings hit many plans at once, so pairs are not i.i.d. The
  window and the seed are recorded in the ledger row, giving a 95 % CI. CI wholly below zero → `EXT_ENTRIES=off` (entries and targets in
  regular hours only; stops stay 23h). Otherwise 23h stays. No re-run, no
  shrinking N; verdict to a ledger row and this spec's `## Results`.
  Reported beside it, not deciding: dollars at fixed risk, worst single loss
  in R, and max drawdown by arm (`risk_metrics.py`).

### 7. Overnight quotes from providers

- First plan task, first trading day after launch, run on the VM: check
  whether the Alpaca account serves overnight trades, quotes and 1-minute bars (SIP, or an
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
- The header `MarketChip` reads `session`, so it shows MARKET CLOSED during
  the overnight session (noted by the v266 plan, part 8). It moves to v266's
  `phase` and shows OVERNIGHT / PAUSE at all three widths.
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
- Counterfactual: `rth_cf_net_r` equals the `exit_sim_v2` replay; unfilled
  → 0R in that arm; a counterfactual still open when the live plan closes
  stays pending and is not counted; frictions booked once per arm (live net R
  = gross R − `costs.book`, never twice).
- Stop at-stop shortcut: polls above the stop, then a print 3 ATR below,
  book the print or bar open, not the stop (`poll_stop_fill` regression).
- Intra-poll bars: a minute bar dipping through the entry and recovering
  between two polls fills the entry; one bar touching stop and target books
  the stop; with no minute bars the fill is flagged `sampled`.
- Continuity: a Friday last-seen print does not make Sunday 21:00's first
  print continuous; after a restart the next crossing is a gap.
- Tolerance: a live and a counterfactual fill at the same level agree under
  float noise (half-tick tolerance, `limit_strict_fill`).
- Each migrated caller in § 5 keeps byte-identical RTH behaviour under
  `SESSION_MODEL=rth`.
- Frontend: order line, session labels and the panel at three widths, empty
  and one-row states.

## Rollout

Behind `EXT_ENTRIES` (default `on`, the partner's decision) and v266's
`SESSION_MODEL`. Deploy after v266 has run at least one trading day with its
bar measurement recorded. Code rollback: `scripts/ops/rollback_to.sh`.

## Results

### Overnight feed check (V267-1)

Pending: run at the first overnight session after deploy (script exit 2 here).

**Pre-registration frozen (2026-12-15, V267-33).** Ledger row `v267-23h-vs-rth`
(verdict `OPEN`, instrument `v2`, data source `alpaca`) fixes the one-shot
comparison of § 6 before any pair is read: N = 100 terminated, non-sampled
pairs in the union population; paired net R (live − RTH counterfactual) with
`week_cluster_bootstrap_sums`, seed 42, 10,000 resamples; CI wholly below zero
→ `EXT_ENTRIES=off`, otherwise 23h stays. The counterfactual table
`plan_rth_cf` fills after each close (refresher `rth_cf_step`); the Insights
tab "23h vs RTH" shows the arms meanwhile. At N = 100,
`python scripts/reports/rth_cf_verdict.py --append` writes the verdict as the
second row `v267-23h-vs-rth-verdict`; its figures (mean paired net R, CI,
dollars at fixed risk, worst single loss in R, max drawdown by arm) are added
here then. No re-run, no smaller N.

**Whole-branch review (2026-12-15, before merge).** One blocking finding and
three bias findings were fixed with tests: the order line said "23h eligible"
for a confluence stop entry the bot fills only in regular hours (now one shared
`entry_rests_outside` predicate); the minute-bar cursor moved before the step
and lost bars on a skipped poll; a limit confirmed after a held first print
booked the better confirming print (now booked at the limit, for entries
and for target exits alike); delayed bars
could replay behind a later stepped print. Carried, not fixed:

- **Unfiltered overnight prints (Handoff 15, partner's call).** A sampled poll
  print that crosses no leg is stepped without the print filter
  (`ext_feed.py`), so one bad overnight tick can cancel a PENDING plan or arm
  breakeven.
- **`SESSION_MODEL=rth` is not a full rollback of issuance.** The heat
  rejection at issue ignores the session model; rth keeps it.
- A UTC-midnight aware stamp is read as date-only in
  `session_expiry.py` (small while `created_at` is a bar date).
- `heat_rejected` is still left out of the scan summary (Handoff 15).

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

quant-engineer (2026-12-04):

1. BLOCKING — `poll_stop_fill` books the stop whenever the previous poll was safe, a frictionless −1R overnight -- applied: § 1 replaces the shortcut outside `regular`; regression test.
2. BLOCKING — 60 s polls miss prints through a level between polls -- applied: § 2 reads 1-minute bars since the last poll; else `sampled`, excluded from the decisive CI; fill price under poll confirmation stated.
3. BLOCKING — counterfactual may still be open when the live plan closes -- applied: § 6 deferred write on walk termination, pending pairs not counted.
4. BLOCKING — frictions booking point unnamed (live gross vs replay net) -- applied: § 6 single booking via `costs.book`/`net_r_legs` on both arms.
5. ADVISORY — R denominator and multi-leg R -- applied: planned risk, `net_r_total` over all legs.
6. ADVISORY — tick and float tolerance -- applied: Reg NMS tick, half-tick tolerance, pinned to `limit_strict_fill`.
7. ADVISORY — population conditioned on the live arm; i.i.d. bootstrap -- applied: union population, seeded `week_cluster_bootstrap`, seed in the ledger row.
8. ADVISORY — `_last_seen` across pause, weekend, restart -- applied: § 5, gaps after either; tests.
9. ADVISORY — `activated_at` existing vs new; stored vs derived sessions; CF table -- applied: § 6.
10. ADVISORY — accepted prints not reproducible -- applied: § 2 persists the accepted print on each event.

Pre-merge panel 2026-12-15 (staff-engineer, whole branch):

- staff-engineer (BLOCKING): the deploy note claimed older images carry the v267 plan fields through a re-save; they strip them -- applied: DEPLOY_HETZNER.md now states the stripping, the rollback-window exclusion rule and why no `INCOMPATIBLE_BOUNDARIES` row is added
- staff-engineer: no dump before `alembic downgrade v266_001` drops `plan_rth_cf` -- applied: `pg_dump -t plan_rth_cf` step in the runbook
- staff-engineer: runbook said `SESSION_MODEL=rth` restores the old model in full, but the heat rejection ignores it -- applied: runbook corrected
- staff-engineer: `rth_cf_verdict.py --append` run inside the container loses its one-shot guard on restart -- applied: runbook says where it runs and that the row is committed
- staff-engineer: one `minute_bars` call per fed plan per poll, not per ticker, against the shared 150/min bucket, while the feed check is still pending (`ext_feed.py`, `router.py`) -- carried: re-measure the bucket on the first overnight session, then batch per ticker
- staff-engineer: `rth_cf_step` has no deadline, no terminal state for an unreplayable pending pair, and no removal point after the verdict row exists (`refresher/rth_cf.py`) -- carried
- staff-engineer: new imports `analytics` -> `scanning.strategy_pass`, refresher -> `rth_cf`, `presentation/order_line.py` -> private `plan_manager` names -- carried
- staff-engineer: the `killswitch` promotion reason still says singleton and `parity_report`'s killswitch spec compares the brake row (`schema.py:684-688`, `parity_report.py:268`) -- carried

## Pre-close-out panel

2026-12-16 (veteran-trader, risk-manager, quant-engineer; static reading, no tests run).
**Status: closed for close-out (2026-12-20). Six of the nine BLOCKING findings are fixed; the other three were carried by the partner's decision, the freeze kept.**

Fixed: order line wording (a regular-hours plan says its stop rests 23h, `mode_text` on the trades row); runner `stop_moved` told in every live phase for a resting plan; bar-count plans expire on the clock at their last entry session's 20:00 ET (`session_expiry.last_entry_session`, holiday calendar, also the order line's cancel-by); a poll print outside the widened NBBO is held even when it crosses no leg; the short lane's issue gate loads frames for open and resting base-watchlist tickers; the minute bar holding the last stepped print is read once it completes.

Carried (partner, 2026-12-20: keep the freeze, no change to `sampled`, frictions or the bar rule): (1) `sampled` poll observations drop pairs from the decisive N=100 set and (2) live and counterfactual arms pay different commission, stop slippage and borrow against ledger row `v267-23h-vs-rth` -- both change the pre-registered comparison after the 2026-12-15 freeze; (3) a minute-bar dip through a level that recovers is judged against the poll's later quote and needs two consecutive beyond-level observations, so it is often not booked -- how much to trust a bar extreme is a design call.

- veteran-trader (BLOCKING): the order line prints "regular hours only" from the entry's mode, while stops (and eligible targets) still work outside regular (`order_line.py:17-26`, `plan_manager.py:1329`)
- veteran-trader (BLOCKING): the runner stop tightens outside regular but `stop_moved` is sent only in regular (`plan_manager.py:884`, `:1969`)
- veteran-trader (BLOCKING): a bar-count plan expires only once a later daily bar exists, past the stated "cancel by 20:00 ET" (`plan_manager.py:1505`, `:2598`)
- veteran-trader (BLOCKING): a sampled print crossing no leg skips the bad-print filter and can tighten the runner stop for good (`ext_feed.py:166`); consequence not in the carried note
- risk-manager (BLOCKING): the short lane's issue gate gets only short-universe frames, so base-watchlist plans count 0 in correlated heat (`short_run.py:310`, `:505`)
- quant-engineer (BLOCKING): every poll observation is `sampled=True` and `decisive` drops sampled pairs, so extended-hours bookings mostly leave the N=100 set (`ext_prints.py:112`, `rth_pairs.py:189`)
- quant-engineer (BLOCKING): `_unstepped` drops the minute bar containing the previous poll and the cursor passes it (`ext_feed.py:106`)
- quant-engineer (BLOCKING), risk-manager (ADVISORY): a minute-bar dip through a level that recovers is often not booked (`ext_feed.py:160-197`, `ext_prints.py:81`)
- quant-engineer (BLOCKING): live and counterfactual arms pay different commission, stop slippage and borrow, against ledger row `v267-23h-vs-rth` (`net_r.py:61`, `costs.py:41`)
- risk-manager: the loss brake ignores a breakeven stop gapped through overnight (`plan_manager.py:431`) -- open
- risk-manager: unposted shadow strategy plans take resting heat (`strategy_pass.py:369`) -- open
- risk-manager: the gate counts open trades at original risk, spec § 3 says current stop (`issue_gate.py:3`) -- open
- veteran-trader: overnight monitoring is blind unless the pending feed check shows data (`data.py:1125`) -- open
- veteran-trader: the "cancel by" date ignores market holidays (`instructions.py:199`) -- open
- quant-engineer: the counterfactual row records no provider or adjustment basis (`rth_counterfactual.py:101`) -- open

The one-shot comparison has not been read. Any change to what counts as `sampled` or to frictions
after the 2026-12-15 freeze is the partner's decision and is recorded here or in the ledger.
