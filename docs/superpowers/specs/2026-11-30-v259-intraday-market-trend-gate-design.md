# v259 — Intraday market trend gate (SPY 15-minute trend, defer entries against it)

**Version:** ui 1.51.1 · bot 2.20.3
**Bump:** bot minor · ui minor
**Edge:** expectancy
**Screen:** exempt (post-signal)
**Panel:** quant-researcher, quant-engineer, veteran-trader

## Why

The bear-regime engine (v239) labels the market once per session from SPY and
^VIX **daily** bars. The trend inside a session can turn several times, and
nothing the scan decides with knows which way the market is moving *right
now*, although the live scan already runs every `SCAN_INTERVAL_MINUTES` (5)
and fills at minute resolution.

*Anecdote, not evidence* (production book query, 2026-11-30 session; one day,
N = 9, inside the 2026 holdout): on 2026-11-27 the engine read "correction
under stress, would skip longs" all day while SPY rallied (+1.7% close to
close, 716.70 on 11-25 → 728.68 on 11-27); the nine longs it would have
skipped closed 8 of 9 winners.

This spec adds one market-wide **intraday trend** read from SPY 15-minute bars,
updated every closed bar, and uses it only to **hold back new entries that run
against it**: a long while SPY is intraday Down, a short while SPY is intraday
Up. Open trades and already-issued alerts are never touched. It ships in
shadow first; turning it on needs a passed, pre-registered shot on an intraday
replay that this spec also specifies.

**Prediction (`Edge: expectancy`).** The held-back population has lower ExpR
than the retained one, so removing it raises pooled ExpR; win rate is
predicted non-decreasing (the v72 gate's objective, clause 1) with geometry
unchanged (clause 3). A miss is amended in the closing commit, not
reinterpreted.

Not in scope: per-ticker intraday trend, breadth, ^VIX intraday, acting on open
trades, and using a flip as an entry trigger. Each was considered and left out
in the 2026-11-30 brainstorm.

## Screen ruling (partner, 2026-11-30)

The rule acts on the bot's own plans between "the setup qualified" and "the
alert is issued", at 15-minute resolution. The idea screen races events on
daily bars with no bot plan beneath them, so it cannot measure it — the same
reason v192 created the `exempt (post-signal)` class. The v192 text excludes a
regime known at the alert; the partner extended the exemption to **intraday
deferral of the bot's own plans by SPY's intraday trend** on 2026-11-30. The
conditions of the exemption are unchanged: Stage −1 reachability on the bot's
own replay before any shot, then the funnel's clauses unchanged (§ 4.3 lists
every stage). This ruling covers this spec only; Plan B records it in
`backtest-methodology.md` § Stage −2 beside the v192 exemption, not
generalised.

## Section 1 — The intraday trend reader

New pure module `swingbot/core/market/intraday_trend.py`. It opens no network,
store or wall clock; everything arrives as arguments, so the live scan and the
replay call the same function.

```
classify(bars_15m: pd.DataFrame, *, now_et: datetime, session: SessionHours) -> IntradayTrend
```

- `bars_15m`: SPY 15-minute bars, index = **naive America/New_York** bar
  start (the v162 store convention), columns Open/High/Low/Close/Volume. A
  tz-aware index or a tz-aware `now_et` raises `ValueError` (the live adapter
  converts; see below).
- `session`: a `SessionHours(open, close)` frozen dataclass defined in
  `intraday_trend.py`, built by a helper from `session.session_close` /
  `session.is_early_close` (`swingbot/core/market/session.py`; early closes on
  Thanksgiving Friday, Dec 24 and Jul 3 close at 13:00 ET), or None when today
  is not a session. `history_store._regular_hours` ignores early closes, so the
  reader trims by `SessionHours`, never by that helper.
- `IntradayTrend` is a frozen dataclass: `state`, `since` (bar-close time the
  current state was confirmed, or None), `last_bar_close`, `vwap`,
  `ema_fast`, `ema_slow`, `raw_state` (this bar's unconfirmed reading),
  `reason` (None, or why the state is UNKNOWN / OFF_HOURS).

**States:** `UP`, `DOWN`, `NEUTRAL`, `UNKNOWN`, `OFF_HOURS`.

**Frozen constants** (pinned by a test; changing any is not a new idea — see
§ 4.4):

| Constant | Value |
|---|---|
| `INTERVAL` | 15 minutes |
| `EMA_FAST`, `EMA_SLOW` | 9, 21 (on 15-minute closes) |
| `CONFIRM_BARS` | 2 |
| `OPENING_BARS` | 2 (first 30 minutes of the session) |
| `STALE_MINUTES` | 30 |
| `HISTORY_SESSIONS` | 10 (trailing sessions the EMAs see) |

**Rules:**

1. **Closed bars only.** A bar with start `t` is usable at `now_et` only when
   `t + 15 min <= now_et`. Unclosed bars are dropped before anything is
   computed. This is the no-lookahead boundary; a test feeds a frame whose
   last bar is still open and asserts it changes nothing.
2. **Session hours only** feed the reader: bars outside each session's
   open–close (from `session.py`, early closes included) are dropped.
3. **Fixed history.** The frame is trimmed inside `classify` to the last
   `HISTORY_SESSIONS` sessions before anything is computed, so live (which
   fetches ~10 sessions) and the replay (which may pass years) compute
   identical EMAs. A test feeds 10 and 200 sessions and expects equal output.
4. **VWAP** is session-anchored at the open: cumulative
   `typical_price × volume / cumulative volume`, typical price
   `(H + L + C) / 3`, reset each session. Zero cumulative volume leaves VWAP
   None (→ `NEUTRAL` raw state).
5. **EMAs** run over the trimmed session 15-minute closes (`adjust=False`).
   Fewer than `EMA_SLOW × 3` closed bars → `UNKNOWN`, reason `short_history`.
6. **Raw state per closed bar:** `UP` when close > VWAP and EMA_fast >
   EMA_slow; `DOWN` when close < VWAP and EMA_fast < EMA_slow; otherwise
   `NEUTRAL`. The first `OPENING_BARS` bars of each session are `NEUTRAL`
   regardless.
7. **Confirmation:** the confirmed state becomes a raw state once that raw
   state holds on `CONFIRM_BARS` consecutive closed bars of the session. It
   starts each session as `NEUTRAL`. The earliest UP/DOWN is the close of the
   session's fourth bar (10:30 ET on a normal day).
8. **Off hours:** `session` None, or `now_et` before the open or at/after the
   close → `OFF_HOURS` (reason `off_hours`). At 16:00 ET (13:00 on an early
   close) the gate stops acting.
9. **Stale:** inside the session, newest closed bar's close more than
   `STALE_MINUTES` before `now_et`, or no bar for today once the opening
   window has passed → `UNKNOWN`, reason `stale`.

`flips(bars_15m, session) -> list[Flip]` walks one session bar by bar and
returns every confirmed change (time, from, to, close, vwap, ema_fast,
ema_slow). The live store and the replay both use it.

**Known lag on gap days** (no parameter added): EMAs carry yesterday's slope
while VWAP restarts, so a gap against yesterday's trend reads `NEUTRAL` until
the EMAs cross. Plan B reports a gap-day stratum (§ 4.3).

### Live input

The router serves only `1h` through Alpaca
(`marketdata/providers/router.py`, "Only 1h is served by Alpaca"), so live SPY
15-minute bars are **Yahoo** bars, while the evidence replay reads Alpaca SIP
bars from the v162 store. Alpaca's 15-minute SIP delay
(`alpaca_provider.py`) plus the bar length would exceed `STALE_MINUTES`, so
adding an Alpaca 15-minute path is not done.

A thin adapter in `swingbot/core/marketdata/` fetches SPY 15-minute bars for
the last ~10 sessions through the yfinance path, **bypassing** the 4-hour
intraday cache staleness gate:

- **Timezone:** converts the tz-aware Yahoo index to naive America/New_York
  before calling `classify`; `now_et` is passed naive NY.
- **Memo:** keyed by the newest bar *actually returned*, not the clock's
  expected bar, so a provider one minute late is re-asked on the next scan.
- **Failure:** returns None → the reader reports `UNKNOWN` (`stale`). One
  bounded call with the provider's normal timeout; it never blocks a scan.
- **Revisions:** a flip row is written the first time it is observed and
  never rewritten if Yahoo later revises a bar.
- **Vendor agreement check (Plan A):** a script classifies the overlapping
  ~55 sessions on Yahoo and on the v162 store and reports bar-level state
  agreement. Shadow stamps count as monitoring evidence only once agreement
  is ≥ 95%; below that the gap is recorded and the shadow readback says so.

## Section 2 — The gate

**One decision function, every plan-building call site.** The decision is a pure helper
`intraday_gate.decide(direction, trend, mode, long_on, short_on) -> Decision`
(`HOLD` / `PASS`, `would_hold`). It is called from both places that build
plans:

1. `swingbot/core/scanning/qualify.py` `qualify_short_item` — the live SHORT
   lane (`short_run.py`), `outlook_run.py`, and every lane of `scan_replay`.
2. The live **base (long) lane** in `swingbot/core/scanning/scan_run.py`,
   which does its own confirm, `attach_plan_v2` and requote loop and never
   calls `qualify` — including `_rebuild_item` / requote.
3. The short lane's requote rebuild (`short_run._rebuild_fn` →
   `qualify._attach_plan`), which bypasses `qualify_short_item`.
4. `swingbot/core/scanning/strategy_pass.py`, which builds strategy plans.

`_sync_run_scan` is already far over the complexity limit, so the base-lane
call is a single line delegating to a new helper; no branch is added to it
(`code-complexity.md`).

A parity test runs one recorded scan through the live base lane and through
`scan_replay`'s base lane with the same frames, trend and mode and asserts the
same held/passed set (known-traps § live/replay gate parity).

**Order:** after the plan is attached and before the one-open-trade-per-ticker
rule, on both paths:

| Direction | Intraday state | Mode `on`, direction enabled | Mode `shadow` (or `on`, direction not enabled) |
|---|---|---|---|
| bullish | `DOWN` | hold, reason `intraday_trend_down` | accept; stamp `would_hold=True` |
| bearish | `UP` | hold, reason `intraday_trend_up` | accept; stamp `would_hold=True` |
| any | `NEUTRAL`, `UNKNOWN`, `OFF_HOURS`, or `None` | accept | accept |

**Defer without a queue, by revoking the confirmation.** `confirm_or_update`
(`infra/state.py`) returns True only on the scan where a value newly becomes
confirmed; afterwards the same value returns False. So a held setup must give
its confirmation back or it can never issue. A hold therefore calls the
a new hold wrapper around `state.revoke_confirmation` (restore the previous
confirmed value) — not `_revoke` / `_skip_rejected_plan`, which log "plan
rejected" — and, at requote time where cluster siblings exist (they are empty
before dedup), revokes the siblings the same way. The setup then
re-confirms through `SIGNAL_CONFIRMATION_SCANS` on later scans and issues once
SPY's confirmed state is no longer against it. Consequence, accepted: after a
release the setup needs the normal confirmation scans again (with the default
setting, minutes, not hours). A test pins "held, then SPY turns NEUTRAL, then
the setup issues on the next confirming scan".

**Re-issue on current prices.** The released plan is rebuilt from current
prices and passes every normal plan check (R:R floor, stop rules, the 2%
dollar-risk cap) like any new plan; a setup that ran past entry or broke its
stop no longer qualifies. The alert shows the price it first qualified at
next to the new entry ("first qualified 11:20 at 142.10, now 143.05").
**Expiry and horizon run from the issue time**, not the first-qualified time,
and the embed says so.

**Funnel.** An `intraday_trend` funnel row is recorded **only when a verdict
is a hold or a would-hold**, never for ordinary accepted items, so mode `off`
stays byte-identical. Both stage lists learn it: `short_funnel.STAGES`
(validated in `ShortFunnel.record`, pinned in `tests/scanning/test_short_funnel.py`)
and `qualify._FUNNEL_STAGES`. Holds are **not** written to `gate_rejections`
(`rejection_recorder.py`): that table is day-unique and feeds the
counterfactual resolver, so holds go to their own table (§ 3).

**Mode switch.** `.env` `INTRADAY_TREND_MODE = off | shadow | on`, default
`off`, plus `INTRADAY_TREND_LONG` and `INTRADAY_TREND_SHORT` (default false),
in `swingbot/config.py` (section "Scanning & Session", hot-reloaded by SIGHUP).
In `on`, a direction whose boolean is false behaves as `shadow`. `off`: the
reader is not called, nothing stamped, behaviour byte-identical to today
(pinned by a recorded-scan test on both call sites). `shadow` and `on` stamp
every attached plan:

```
plan.entry_context["intraday_trend"] = {"state": ..., "since": ..., "would_hold": bool,
                                        "vwap": ..., "ema_fast": ..., "ema_slow": ...}
```

next to the existing `bear_regime` stamp (`planning/params.py`). A new key in
a JSON field, not a table shape change.

**Longs and shorts are independent.** The short rule is a separate branch of
`decide` and a separate replay arm; a byte-identical long regression test runs
with the short rule toggled.

**Off-hours alerts are not gated.** The bot issues alerts pre-market and
after-hours (e.g. 03:09 ET), and their resting orders fill at or soon after
the open, inside the ungated opening window. The gate acts only on alerts
issued during the session after 10:30 ET (normal day). Plan A's shadow
readback reports the share of live alerts issued in that window.

## Section 3 — What the partner sees

**Flips table.** New Postgres table `intraday_trend_flips` via an Alembic
revision (`schema-evolution.md`): `session_date` (date), `flipped_at`
(timestamptz, the confirming bar's close), `from_state`, `to_state`,
`spy_close`, `vwap`, `ema_fast`, `ema_slow`, `computed_at`, standard columns;
primary key (`session_date`, `flipped_at`). Write-once rows, idempotent on the
key; `off` writes nothing.

**Held-back record.** New table `intraday_trend_holds` (same Alembic
discipline): one row per hold (or would-hold in shadow) with session date,
held_at, ticker, direction, strategy, horizon, reason, mode, sector and the
first-qualified entry/stop; primary key (`session_date`, `ticker`,
`direction`, `strategy`, `horizon`, `held_at`). The site lists holds and marks
whether the same ticker+direction+strategy issued later that session; the
alert reads "first qualified at" from it.

**Site (bomeo-capital.com), phone, tablet and desktop together
(`ui-design.md`):**

- **Intraday segment in the regime banner** (`sb-regime-banner`, the
  full-width strip under the tape that shows the daily regime): "Intraday:
  Down since 11:15 ET". Grey for Neutral / Off hours / No data. Phone: a
  compact pill beside `sb-shock-pill` in the top bar — arrow + time, full
  text on tap (44 px touch target).
- **Today's flips** timeline card on the dashboard (10:30 Up → 11:15 Down →
  14:30 Up); stacked list on phone; empty states "No flips yet today" and
  "Market closed".
- **Held back today** list: ticker, side, sector, held at, issued later at
  (with first-qualified vs issued entry) or "not issued"; in shadow labelled
  "would have held back". Paged per the per-page defaults; empty state stated.
- API: one read endpoint under `swingbot/admin/api_v1/` returning the current
  state, today's flips and today's holds.

**Alert embeds.** When mode is not `off`, every alert carries one line:
"Intraday market: Up since 10:45 ET". An alert issued after a hold of the same
ticker+direction+strategy that session adds "held back 11:20–14:35 while the
market trend was down · first qualified at 142.10 · expiry counts from now".

**Discord flip notices** to the **simple channel** only
(`DISCORD_CHANNEL_TRADES_SIMPLE_ID`), through the v197 notify queue. Unlike
`regime_notices` / `shock_notices` (which target the ops or trades channel),
the new event sets its own `target_channel_id`; never the main alert channel.
A new lifecycle kind joins `KINDS` with its payload validator, and the two
tests that pin the tuple (`test_lifecycle_events_market_shock.py`,
`test_lifecycle_events_bear_regime.py`) are updated in the same task.
Each says what does *not* change:

- "Market turned DOWN 11:15 ET — new long alerts on hold. Alerts already sent
  and your resting orders are unchanged."
- "Market turned UP 14:30 ET — new short alerts on hold. Alerts already sent
  and your resting orders are unchanged."
- "Market NEUTRAL 15:00 ET — no hold. Held setups may be re-issued at new
  prices if they still qualify."

Shadow mode words it "would hold". **Cap:** at most 3 flip notices per
session; a 4th flip posts one line "Choppy session: N flips so far — details
on the site" and later flips that session post nothing. Deduplicated by the
flips table key, so a restart does not repost.

## Section 4 — Evidence: the intraday replay and the shot

Turning the gate `on` for a direction requires all of the following, in order.
Shadow mode may ship before any of it.

### 4.1 Intraday replay mode

`scan_replay` today runs one scan per completed daily bar, so a gate acting
during the session is unreachable in it by construction. This spec adds a
**cadence** to `ReplaySpec`: `daily` (default, unchanged, byte-identical) or
`hourly`.

- **Scan times:** the close of each hourly bar the v162 store holds for that
  session whose close is **strictly before** `session_hours(D).close` (the
  store's 09:30-anchored grid is not truncated on half days and holds
  post-close bars, § 4.5 item 1). Normal day: 10:30, 11:30, 12:30, 13:30, 14:30, 15:30
  ET (6 scans); early-close day: 10:30, 11:30, 12:30.
- **Every as-of input is taken at the scan time, not at day D's close.** The
  stock, SPY, every sector ETF and the reference panel each get today's
  partial daily bar rebuilt from the 15-minute store up to the scan time —
  open of the first session bar, max high, min low, last close, summed
  volume — appended to their bars dated < D. Regime (`get_regime`),
  `regime2.regime_series`, breadth, sector frames, `rs_cache`, the opex tier,
  `decision_now`, `issued_at` and the plan clock are all computed from those
  partial frames and the scan time. The scenario's current price is the last
  closed 15-minute close.
- **Truncation test:** deleting every 15-minute bar after the scan time, for
  every symbol, leaves that scan's output unchanged.
- **Volume convention** (recorded in the pre-registration): the partial bar's
  volume is session-only 15-minute volume; volume-ratio gates compare it with
  full-day averages exactly as live does with the provider's partial row. A
  reconciliation test compares the rebuilt partial bar with the live
  provider's partial daily row on a recorded day and reports the gap.
- **Fills — one walker across two resolutions.** The plan enters by the
  bot's normal pending-entry rule, evaluated on 15-minute bars starting with
  the first bar *after* the scan time. The exit walk runs over one
  concatenated series: the remaining 15-minute bars of D, then daily bars
  from D+1 (never D's final daily bar). Stop, TP1/scale-out and trailing state
  carry across the switch because it is one walk. Same-bar ordering keeps the
  existing conservative rule (stop before target). `max_holding_days` counts
  sessions from D (the issue session). Frictions are applied once per fill.
- **Open-ticker rule is intraday:** `_Lane.open_on` uses the exit time, so a
  ticker stopped out at 11:00 may qualify again at a later scan the same day.
- **Instrument conventions** recorded in the pre-registration:
  `SIGNAL_CONFIRMATION_SCANS` counts hourly scans (live counts 5-minute
  scans); no price beyond the last closed 15-minute bar; a setup held at one
  scan and found again later is a new decision on that later scan's prices.
- **Checkpointing with carried state:** each finished year persists its rows
  **and** the lane state that spans years (confirmation store, `open_until`,
  prior-open set). A restart restores that state and skips finished years. A
  test compares a run resumed after year 1 with an uninterrupted run and
  expects identical rows. Runs over a few minutes print a percent.
- **Determinism:** with `INTRADAY_TREND_MODE=off`, a fixed fixture replays
  identically twice, and `daily` cadence output stays byte-identical to
  today's.

### 4.2 Universe, data and instrument

- **Data:** the PIT Alpaca store root `data/market_data_pit/`
  (`history_store.store_root`), 15-minute, hourly and daily, warm-up from
  2016-01-04. The pre-registration records the root, the manifest SHA-256s
  (`pit_integrity` `manifest_sha256`) and the universe rule.
- **Universe and horizons:** the full point-in-time universe the store covers
  on each date × all 10 horizons (the methodology's sample width for stages
  2–3).
- **Instrument:** the hourly cadence is not `measure_arms.py`'s standard
  producer, so the arms are submitted to `validate_component.py` with
  `--bespoke-instrument` and the reason "hourly intraday cadence (v259)".

### 4.3 The funnel, stage by stage

The pre-registration is written to
`docs/superpowers/results/preregistration-ledger.jsonl` **before any TRAIN row
is read**, with the § 1 constants, the § 2 rule, the § 4.1 conventions and the
§ 4.2 data block. Two arms, long and short, each a separate ledger row; a
short result never changes the long decision. The **short arm pools every
SHORT-direction plan the live gate touches**: bearish base-lane items and the
`short_universe` extra lane (partner, 2026-12-02). **Looks:** 2 (2 arms × 1 cell);
both rows record a BH q-value via `ledger_qvalues`
(`swingbot/core/backtesting/instrument/stats.py`).

| Stage | Window | What it decides |
|---|---|---|
| −1 reachability | the methodology's pilot (2018-06..2020-12, 10 tickers), hourly cadence | refused (`refused:zero-diff`) if the gate changes zero outcomes; reports removed / delayed (held then issued at a later scan, any price) / unchanged counts |
| 0 MDE precheck | the methodology's fold-train 2018-06-01..2022-12-31 (`arms/windows.py`) | the TRAIN effect clears the methodology's MDE for the arm's N |
| 1 plateau | fold-train, as Stage 0 | no selection (one frozen cell). `plateau_report()` is satisfied by **disclosed neighbours** — EMA 8/21, 9/26 and `CONFIRM_BARS` 1 and 3 — run and reported, never selectable; an isolated peak on 9/21/2 fails the stage |
| 2 walk-forward | fold-test years 2021, 2022, 2023 | the methodology's rule (≥ 2 of 3 folds improving, no fold worse than −1.0pp, ≥ 30 trades per fold) |
| 3 validation | VALIDATION 2024-01-01..2025-12-31 | the one budgeted run; v72 acceptance gate |

**Acceptance gate (v72) as written**, plus three pre-registered specifics:

- **Clause 6 (mechanism)** is evaluated on the **removed** trades only
  (held and never issued). Delayed trades are reported separately as a paired
  re-pricing (ΔR per pair), not as a subset.
- **Session clustering.** The gate holds every candidate in a direction at the
  same time, so treatment is assigned per session. Beside clauses 1 and 2 the
  results report a `week_cluster_bootstrap` interval (non-gating), and the
  clause 5 permutation shuffles **SPY intraday-state labels across sessions**,
  not labels across trades.
- **Reported strata (non-gating):** gap days (|open − prior close| above the
  ticker's 20-day median gap) vs other days; sector / beta bucket of held
  trades vs retained, so a pass resting on index-like names while hurting
  sector leaders is visible.

### 4.4 Outcome

A passing arm licenses the partner to set `INTRADAY_TREND_MODE=on` with that
direction's boolean true. A failed arm is **closed**: reopening it needs a
mechanism other than "defer new entries while SPY's 15-minute VWAP and EMA
trend is confirmed against the direction" — a different grid, window,
threshold or name is not a new mechanism (`backtest-methodology.md`
§ Closed pre-registrations).

**Live-book readback** (monitoring, licenses nothing): Plan A ships a report
over shadow stamps — would-hold count per direction, outcomes of would-hold
trades vs the rest, share of alerts issued inside the gated window, vendor
agreement — printed next to the replay result so the backtest claim carries
its live-book gap.

### 4.5 Corrections against the Plan B code brief (2026-12-02)

The Plan B brief (`.superpowers/briefs/2026-11-30-v259-intraday-replay-shot.md`
§ 0) checked § 4 against the code. Where this list and the text above
disagree, this list wins.

1. **Half days.** The PIT hourly store keeps a 09:30 grid with post-close
   bars on early-close days, and `history_store.load(session="rth")` does not
   know early closes. Scan times use "bar close strictly before
   `session_hours(D).close`". The partial-bar builder trims 15-minute bars by
   `session_hours`, the same way Plan A's `usable_bars` does.
2. **One walk across two resolutions has to be designed.** Every walker counts
   rows as sessions: the hold cap, pending `expiry_bars`, ATR(14), the runner
   structure and `_hold_cap_bars`. Plan B defines the switch:
   - ATR, pivots and structure come from daily history as of D.
   - Caps and expiry count sessions, not rows.
   - A test carries TP1 and trailing state across the switch.
   - The seam is `exit_sim.simulate_exit_from_fill`.
3. **Frictions follow the methodology.** Replay applies no costs today. The
   shot books every row as R net of frictions through `frictions.net_r_legs`:
   - entry and exits slipped against the trade, one round-trip commission;
   - shorts pay `frictions.borrow_r`;
   - the producer stamps `provenance["r_basis"] = "net"`;
   - 2 × slippage is printed beside the result and never gates.
4. **Pairing key carries the issue time.** `ArmTrade.key` is day-granular, and
   `index_by_key` raises on a duplicate. Under the hourly cadence the
   producer's key adds the scan timestamp. Removed and delayed are found by a
   baseline-versus-gated join on (ticker, strategy, horizon, direction, D):
   - **removed** means the trade is in the baseline only;
   - **delayed** means the gated run issued it at a later scan, at any price
     (clarified 2026-12-03 while writing Plan B: a limit at an S/R level is
     usually re-issued at the same price, and such a trade is not "in the
     baseline only", so it never reaches clause 6 as removed).
5. **Windows** are the methodology's, as the funnel table above now states.
6. **Stage −1 token** is `refused:zero-diff`.
7. **Bespoke producer enforces the stamp checks itself.** `--bespoke-instrument`
   turns off `validate_component`'s `check_stamp`, so the producer refuses on
   its own:
   - window contact, engine hash, universe and horizon width;
   - a pre-registration file that is not tracked and clean in git.

   The precedent is `measure_confluence_limit.py`. The producer uses neither
   `measure_arms` routing nor a reachability reclassification, so Plan A's
   `excluded` search class stands.
8. **Pre-registration form.** The frozen block is a committed results doc
   (`docs/superpowers/results/<date>-v259-preregistration.md`, v212 form),
   committed before any TRAIN row is read:
   - Each arm gets an `OPEN` ledger row (`p: null`) at freeze time.
   - The BH q-values come at verdict time.
   - The ledger `instrument` value is the closest existing enum value, with
     the bespoke reason in the doc. No new enum value is added.
9. **Replay passes `intraday=` explicitly.** Plan B flips Plan A's
   `test_replay_and_outlook_contexts_carry_no_intraday` for `scan_replay`
   (outlook stays pinned) and adds a positive pin. Replay stamps carry no
   `first_held_at`; re-issue lineage exists only through the `MemoryState`
   confirmation revoke.
10. **"Exactly as live" means per lane, as live does it.** Live drops the
    forming daily bar in `scan_run._short_reference`, in
    `short_reference.align_completed` and in `strategy_pass.completed_frame`
    during regular trading hours. The replay copies what live does for each
    input: the partial bar where live keeps the provider's partial row, and
    the completed frame where live drops it. A test pins the choice per input.
11. **Open-ticker rule uses timestamps.** `open_until` holds exit timestamps,
    and a scan is blocked only while it falls before the exit time.
    `ReplayAlert` gains an exit timestamp, and `daily` output stays
    byte-identical.
12. **Hold cap** counts sessions from the fill session, as every walker does
    today, not from D. For a same-session market fill the two are the same.
13. **Replay entry points** gain a cadence and a 15-minute source on
    `ReplaySpec`. `_asof` for hourly scans excludes D's completed daily bar
    (reusing it would be lookahead).
14. **Scale.** The PIT 15-minute store is 3.1 GB. The producer:
    - loads it per ticker and year;
    - checkpoints each finished ticker-year with the carried lane state
      (§ 4.1 checkpointing);
    - prints a percent.

    Scans start at or after 2018-06, inside the session calendar, which
    starts 2018-01-01.
15. **Closed neighbours.** The methodology note records the v192 exemption
    ruling. It also states that this is not the closed `REGIME_ALLOW` (v17 P2a)
    or any other closed daily regime gate: those were daily regime gates, and
    this is an intraday SPY VWAP/EMA deferral. (Corrected 2026-12-03: an
    earlier draft cited a "v139 regime veto"; v139 closed two confluence
    stop rules, arms S and D, not a regime gate.)

## Build order — two plans from this spec

- **Plan A — reader, gate, shadow, surfaces.** `intraday_trend.py`, the live
  SPY adapter and vendor agreement check, `intraday_gate.decide` and both call
  sites (qualify.py and the scan_run.py base lane) with the parity test, the
  config fields, the entry-context stamp, the flips table and writer, the
  hold record, the API endpoint, the header chip, flips timeline and
  held-back list, the alert lines, the capped simple-channel flip notices,
  the shadow readback report. Production then runs mode `shadow` (a `.env`
  change through `mirror-prod`).
- **Plan B — intraday replay and the shot.** The `hourly` cadence in
  `scan_replay` with scan-time as-of inputs, the partial-bar builder, the
  one-walker fill, intraday open-ticker rule, carried-state checkpoints, the
  frozen pre-registration, stages −1 to 3, the results doc, the methodology
  note recording the exemption ruling. Depends on Plan A's
  `intraday_trend.py` and `intraday_gate.decide`; nothing else.

## Testing

Every task updates the tests it affects and adds new ones, edge and empty
cases included:

- **Reader:** VWAP arithmetic and session reset; EMA over the fixed 10-session
  window (10 vs 200 sessions equal); raw state table; 2-bar confirmation
  including a 1-bar spike that must not flip; opening window; early close
  (13:00) and holiday; off hours and weekend; stale feed; zero volume; short
  history; tz-aware input raises; an unclosed last bar changes nothing;
  `flips()` on a recorded choppy session.
- **Adapter:** tz conversion; memo keyed by returned bar; fetch failure →
  UNKNOWN; flips write-once under a revised bar.
- **Gate:** long/DOWN held, short/UP held, NEUTRAL/UNKNOWN/OFF_HOURS/None
  pass; shadow stamps without holding; `on` with a direction disabled acts as
  shadow; `off` byte-identical on both call sites; hold revokes the
  confirmation and its cluster siblings, and the setup issues after release;
  funnel row only on hold; live base lane vs replay base lane parity; long
  decisions byte-identical with the short rule toggled.
- **Storage and notices:** Alembic upgrade/downgrade, idempotent flip write,
  notice dedup across restart, shadow wording, the 3-notice cap and the
  "choppy session" line.
- **Frontend:** chip, timeline and held-back list at phone, tablet and
  desktop widths; empty, off-hours and early-close states.
- **Replay:** partial-bar builder against hand-computed bars for stock, SPY
  and a sector ETF; truncation test; fill walk across the 15-minute → daily
  switch with TP1 carried; daily cadence byte-identical; resumed vs
  uninterrupted checkpoint parity; early-close scan list; intraday
  open-ticker rule.

## Risks

- **Whipsaw on choppy days.** Two-bar confirmation and the opening window
  limit it; the flips table measures it live; notices are capped. Constants
  are frozen before evidence.
- **Lost short-lived setups and re-confirmation delay.** No queue; a released
  setup re-confirms through the normal scans. Stage −1 reports removed vs
  delayed; a queue is a follow-on spec only if removed dominates.
- **Gap-day lag.** EMAs lag VWAP after a gap; reported as a stratum, not
  tuned.
- **SPY vs sector decoupling.** A semis/AI leader can be held on an SPY-Down
  read; reported by sector/beta bucket, not gated by sector.
- **Live/replay gap.** Live scans every 5 minutes on Yahoo bars; the replay
  every hour on Alpaca SIP bars. The replay can only under-count holds and
  releases; vendor agreement is measured, not assumed.
- **Off-hours alerts are ungated**, and they are a real share of live
  alerts; the readback measures the share.
- **Partner's resting orders.** The gate holds the alert itself, so no order
  exists for a held setup; an already-issued alert is never withdrawn. A
  re-issued alert can come late in the session when the partner is offline;
  its expiry counts from its issue time.

## Panel review

Spec review 2026-11-30, three seats, serial. All findings applied unless
marked otherwise.

- quant-engineer [BLOCKING]: the live long lane builds plans in `scan_run.py`
  and never calls `qualify.py`, so a gate there is a no-op for live longs --
  applied: one `intraday_gate.decide`, two call sites, parity test (§ 2).
- quant-engineer [BLOCKING]: `confirm_or_update` returns True only on the
  confirming scan, so a held setup that keeps its confirmation never issues --
  applied: hold revokes the confirmation and cluster siblings; release test
  (§ 2).
- quant-engineer [BLOCKING]: hourly replay built SPY/sector/regime/breadth/RS/
  clock from day D's completed bar (lookahead) -- applied: every as-of input
  at scan time, truncation test (§ 4.1).
- quant-engineer [BLOCKING]: per-year checkpoint dropped lane state spanning
  years -- applied: state persisted with each year, resume parity test
  (§ 4.1).
- quant-engineer [BLOCKING]: live 15-minute bars are Yahoo, not Alpaca --
  applied: stated, Alpaca 15-min path rejected for its delay, vendor
  agreement check gates the shadow evidence (§ 1 Live input).
- quant-engineer: new funnel stage would add rows for accepted items in mode
  `off` -- applied: row only on hold; rejection_recorder learns the stage.
- quant-engineer: EMA seed depends on frame length -- applied: fixed
  10-session window inside `classify`, equality test.
- quant-engineer: adapter memo key, timezone, revisions -- applied (§ 1 Live
  input).
- quant-engineer: partial-bar volume vs full-day averages -- applied: volume
  convention pre-registered, reconciliation test.
- quant-engineer: 15-minute → daily fill walk unspecified -- applied: one
  walker, entry from the bar after the scan, D+1 daily, holding days from D,
  frictions once.
- quant-engineer: fixed scan times break on early closes; 16:00 boundary;
  day-granular open-ticker rule -- applied: scan times from stored bars,
  close bar excluded as OFF_HOURS, exit-time open rule.
- quant-engineer: `data_source` root and hashes unnamed -- applied: PIT root,
  manifest SHA-256s, universe rule in the frozen block.
- quant-researcher: shot skipped Stages 1 and 2 -- applied: § 4.3 lists −1
  to 3 with windows.
- quant-researcher: Stage −1 rule mixed counts with the MDE and used the wrong
  window -- applied: methodology pilot window and zero-change rule; power left
  to Stage 0.
- quant-researcher: clause 6 on a deferral is not a subset -- applied:
  removed trades only; delayed reported as paired re-pricing.
- quant-researcher: per-session treatment, ticker-cluster resampling --
  applied: non-gating `week_cluster_bootstrap`, permutation over session
  labels.
- quant-researcher: plateau stage with one frozen cell -- applied: disclosed
  neighbours, never selectable.
- quant-researcher: "under this name" implied a rename reopens it -- applied:
  closed-mechanism wording (§ 4.4).
- quant-researcher: looks and BH family not counted -- applied: 2 looks,
  `ledger_qvalues`.
- quant-researcher: universe/horizons/instrument not tied to the methodology
  -- applied: full PIT universe × 10 horizons, `--bespoke-instrument` (§ 4.2).
- quant-researcher: no stated prediction; anecdote unsourced -- applied:
  Prediction paragraph; anecdote labelled and sourced.
- quant-researcher: no live-book readback pre-registered -- applied (§ 4.4).
- quant-researcher: lookahead/parity questions belong to quant-engineer --
  noted; covered by that seat's findings.
- veteran-trader: off-hours alerts are ungated and their fills land in the
  ungated opening window -- applied: stated in § 2 and Risks; readback
  measures the share.
- veteran-trader: flip notices silent on issued alerts and resting orders --
  applied: wording says what does not change; NEUTRAL line explains
  re-issue.
- veteran-trader: re-issued alert hides the price move -- applied: normal plan
  checks on current prices, "first qualified at" shown.
- veteran-trader: hard-coded 09:30-16:00 and early closes -- applied: session
  hours from `session.py`, early-close tests and replay scan list.
- veteran-trader: gap-day lag -- applied: documented, gap-day stratum
  reported.
- veteran-trader: SPY vs sector decoupling -- applied: sector/beta stratum
  reported, sector stored on holds.
- veteran-trader: flip notice volume -- applied: 3-notice cap plus one
  "choppy session" line. Per-hold lines in the simple channel during shadow --
  rejected: adds the noise the cap removes; holds are on the site.
- veteran-trader: late re-issue expiry -- applied: expiry from issue time,
  stated in the embed.

Plan A brief (2026-11-30) corrected the spec against the code: `SessionHours`
defined; early closes known in `session.py`; short-lane requote and
`strategy_pass.py` also gated; hold uses its own revoke wrapper; holds get
their own table, not `gate_rejections`; both funnel stage lists named; the
chip lives in `sb-regime-banner`; flip notices set the simple channel
explicitly; lifecycle `KINDS` pin tests named.

### Pre-close-out panel, Plan A (2026-12-07)

Parked at the final whole-branch review (not panel): API groups holds by (ticker, direction, strategy, horizon) while the gate/alert key by (ticker, direction, strategy), so a release on a different horizon shows as not issued in the Held back panel; dashboard intraday cards show an error state after one failed fetch under mode off; no recorded-scan ARMS byte-identical run of the base lane under off.

Seats: quant-researcher (opus), quant-engineer, veteran-trader.

quant-researcher:

1. BLOCKING: readback prints WR/ExpR/sumR with no window or distinct-session count and the stamp carries no mode -- applied (the readback now prints first/last ET session and distinct sessions per row, plus a no-mode caveat).
2. ADVISORY: the 'Alerts inside the gated window' line counts would_hold stamps, not the share of alerts issued after 10:30 ET whatever the trend (suggest share of stamps whose state is not OFF_HOURS/UNKNOWN) -- carried: to the Plan B/readback follow-up.
3. ADVISORY: stamp records no mode and the report never splits by first_held_at (survivorship after a direction goes on) -- carried: caveat line added, the split needs a stamp change.
4. ADVISORY: would_hold flag reflects only the scan where the item was issued, so 'would-hold vs rest' undercounts the affected group (holds table could classify trades) -- carried: needs the holds table join.
5. ADVISORY: 'rest' mixes off-hours, UNKNOWN, NEUTRAL and trend-agreeing alerts, confounding time of issue with trading against the trend; fair comparison is gated-window alerts agreeing with the trend -- carried: readback redesign follow-up.
6. ADVISORY: MIN_N=30 counts trades not sessions and no interval is printed (use sessions/weeks or week_cluster_bootstrap) -- carried: distinct sessions are now printed, the interval is a follow-up.
7. ADVISORY: vendor agreement is bar-level, not chance-corrected; first 3 bars NEUTRAL by construction; add UP/DOWN-only agreement or Cohen's kappa and flip-time difference -- carried: Plan B evidence design.
8. ADVISORY: period=60d gives ~41 sessions, ~32 after warm-up, not the spec's ~55; _passes has no minimum session count -- carried: follow-up on the agreement script.
9. ADVISORY: report reads floor from the JSON (doc.get('floor') or AGREEMENT_FLOOR) and does not check computed_at or window coverage; use the code constant -- carried: follow-up on the agreement script.
10. ADVISORY: INTRADAY_TREND_MODE/LONG/SHORT `on` has no code guard for a passing Plan B ledger row (discipline only) -- carried: partner to decide on a guard.
11. ADVISORY: shadow outcomes from 2026-12 fall inside the shared 2026 holdout; Plan B's pre-registration must record these readbacks were seen -- carried: to Plan B.
12. ADVISORY: Plan B Stage 3 uses VALIDATION 2024-2025 on the PIT v3 store, which the methodology treats as tainted -- carried: to Plan B, settle before its pre-registration freezes.

quant-engineer (no BLOCKING):

1. ADVISORY: spy_intraday memo can freeze a provisional just-closed bar and the write-once flip store keeps a flip confirmed on it (suggest short post-close grace or one forced refetch per bar) -- carried: follow-up hardening.
2. ADVISORY: vendor-agreement JSON does not record its inputs (Yahoo range, store path/last bar, per-session shares, compared days) -- carried: follow-up on the agreement script.
3. ADVISORY: _load_store reads 15min/SPY.csv directly, bypassing history_store's reader -- carried: follow-up.
4. ADVISORY: adapter drops rows only where Close is NaN; NaN High/Low biases VWAP (drop rows with NaN in High, Low or Close) -- carried: follow-up.
5. ADVISORY: fetch_spy_15m raises ValueError on a tz-aware clock though the docstring says never raises (caller catches) -- carried: docstring/behaviour alignment follow-up.
6. ADVISORY: the base-lane live/replay parity test stubs the reader so end-to-end reader parity is a Plan B item -- carried: stated before close-out, Plan B item.
7. ADVISORY: live fetch is 15 calendar days vs reader's 10 sessions; EMA seed effect tiny -- carried: negligible effect.

veteran-trader (no red flag; all ADVISORY):

1. shadow NEUTRAL notice appends the 'Held setups may be re-issued' sentence though shadow holds nothing -- carried: notice wording is spec-verbatim, a wording change is a follow-up decision.
2. in shadow a long alert shows 'Intraday market: Down since 11:15 ET' with no hint it would have been held (suggest '(shadow: would have been held)') -- carried: follow-up.
3. re-issue line shows first qualified price but not new entry/stop delta; first_stop stored but not shown -- carried: follow-up.
4. a hold running into the close is released by the clock (OFF_HOURS passes), so the held line implies recovery -- carried: say 'released at the close' or keep hold across the close, follow-up.
5. choppy line count freezes at 4 and says nothing about current hold state or shadow -- carried: follow-up.
6. banner segment and phone pill show state but no shadow/on mode or side effect -- carried: follow-up.
7. first two bars forced NEUTRAL and 2-bar confirmation mean earliest flip is the 10:30 ET close; surfaces should say 'no reading before 10:30 ET' -- carried: follow-up.
8. OFF_HOURS/UNKNOWN stamps still add an 'Intraday market: Off hours/No data' alert line to most pre-open alerts (suppress) -- carried: follow-up.
9. a hold revokes the confirmation so a never-reconfirming setup is never announced on Discord; check entry slippage on re-issues in the shadow readout -- carried: follow-up.
10. 'Alerts already sent and your resting orders are unchanged' is on notices but not on the re-issue line/banner -- carried: follow-up.
11. notices are ET only; partner works in Berlin (add Berlin time) -- carried: follow-up.
12. Held back today 'Then' column cannot say whether an alert was actually sent (add an alert-sent flag) -- carried: follow-up.
