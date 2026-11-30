# v259 — Intraday market trend gate (SPY 15-minute trend, defer entries against it)

**Version:** ui 1.51.1 · bot 2.20.3
**Bump:** bot minor · ui minor
**Edge:** expectancy
**Screen:** exempt (post-signal)
**Panel:** quant-researcher, quant-engineer, veteran-trader

## Why

The bear-regime engine (v239) labels the market once per session from SPY and
^VIX **daily** bars. The trend inside a session can turn several times — on
2026-11-27 the engine read "correction under stress, would skip longs" all day
while SPY rallied (+1.7% close to close); the nine longs it would have skipped
closed 8 of 9 winners. The live scan already runs every
`SCAN_INTERVAL_MINUTES` (5) and fills at minute resolution, but nothing it
decides with knows which way the market is moving *right now*.

This spec adds one market-wide **intraday trend** read from SPY 15-minute bars,
updated every closed bar, and uses it only to **hold back new entries that run
against it**: a long while SPY is intraday Down, a short while SPY is intraday
Up. Open trades are never touched. It ships in shadow first; turning it on
needs a passed, pre-registered shot on an intraday replay that this spec also
specifies.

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
own replay before any shot, then the funnel's clauses unchanged. This ruling
covers this spec only; it is recorded in `backtest-methodology.md` § Stage −2
beside the v192 exemption (Plan B task), not generalised.

## Section 1 — The intraday trend reader

New pure module `swingbot/core/market/intraday_trend.py`. It opens no network,
store or wall clock; everything arrives as arguments, so the live scan and the
replay call the same function.

```
classify(bars_15m: pd.DataFrame, *, now_et: datetime) -> IntradayTrend
```

`bars_15m` is SPY 15-minute bars, index = naive America/New_York bar start
(the v162 store convention), columns Open/High/Low/Close/Volume, any sessions.
`IntradayTrend` is a frozen dataclass: `state`, `since` (bar-close time the
current state was confirmed, or None), `last_bar_close`, `vwap`, `ema_fast`,
`ema_slow`, `raw_state` (this bar's unconfirmed reading), `reason` (None, or
why the state is UNKNOWN / OFF_HOURS).

**States:** `UP`, `DOWN`, `NEUTRAL`, `UNKNOWN`, `OFF_HOURS`.

**Frozen constants** (pinned by a test; changing any is a new idea):

| Constant | Value |
|---|---|
| `INTERVAL` | 15 minutes |
| `EMA_FAST`, `EMA_SLOW` | 9, 21 (on 15-minute closes) |
| `CONFIRM_BARS` | 2 |
| `OPENING_BARS` | 2 (09:30–10:00 ET) |
| `STALE_MINUTES` | 30 |
| `RTH` | 09:30–16:00 ET |

**Rules:**

1. **Closed bars only.** A bar with start `t` is usable at `now_et` only when
   `t + 15 min <= now_et`. Unclosed bars are dropped before anything is
   computed. This is the no-lookahead boundary; a test feeds a frame whose
   last bar is still open and asserts it changes nothing.
2. **Regular hours only** feed the reader: bars outside 09:30–16:00 ET are
   dropped.
3. **VWAP** is session-anchored at 09:30 ET: cumulative
   `typical_price × volume / cumulative volume`, typical price
   `(H + L + C) / 3`, reset each session. A session whose cumulative volume
   is zero leaves VWAP None (→ `NEUTRAL` raw state).
4. **EMAs** run over the RTH 15-minute closes across sessions (standard
   `adjust=False` EMA), so the first bars of a day are warmed up by prior
   sessions. Fewer than `EMA_SLOW × 3` closed RTH bars in the frame →
   `UNKNOWN`, reason `short_history`.
5. **Raw state per closed bar:** `UP` when close > VWAP and EMA_fast >
   EMA_slow; `DOWN` when close < VWAP and EMA_fast < EMA_slow; otherwise
   `NEUTRAL`. The first `OPENING_BARS` bars of each session are `NEUTRAL`
   regardless.
6. **Confirmation:** the confirmed state becomes a raw state once that raw
   state holds on `CONFIRM_BARS` consecutive closed bars of the session. It
   starts each session as `NEUTRAL`. So the earliest UP/DOWN is the 10:30 ET
   bar close.
7. **Off hours:** `now_et` outside RTH → `OFF_HOURS` (reason `off_hours`).
   Weekends and holidays fall here because no session bar exists for today.
8. **Stale:** during RTH, newest closed bar's close more than `STALE_MINUTES`
   before `now_et`, or no bar for today after 10:00 ET → `UNKNOWN`, reason
   `stale`.

`flips(bars_15m, session_date) -> list[Flip]` walks one session bar by bar and
returns every confirmed change (time, from, to, close, vwap, ema_fast,
ema_slow). The live store and the replay both use it.

**Live input.** A thin adapter in `swingbot/core/marketdata/` fetches SPY
15-minute bars for the last ~10 sessions through the existing intraday
provider choice (`data_store._intraday_provider`: Alpaca when enabled, else
Yahoo), **bypassing** the 4-hour intraday cache staleness gate, at most once
per closed 15-minute bar (memoised by the newest closed bar time). A fetch
failure returns None and the reader reports `UNKNOWN` (`stale`). It never
blocks a scan: one bounded call with the provider's normal timeout.

## Section 2 — The gate

**Where:** `swingbot/core/scanning/qualify.py`, the pure post-scoring gate the
live lanes and `scan_replay` both run. `QualifyContext` gains
`intraday_trend: IntradayTrend | None = None` beside `regime_day`.

**Order:** a new step in `qualify_short_item` after the plan is attached
(`_attach_plan` succeeded) and before the one-open-trade-per-ticker rule:

| Direction | Intraday state | Mode `on` | Mode `shadow` |
|---|---|---|---|
| bullish | `DOWN` | `Rejected(item, "intraday_trend", "intraday_trend_down")` | accept; stamp `would_hold=True` |
| bearish | `UP` | `Rejected(item, "intraday_trend", "intraday_trend_up")` | accept; stamp `would_hold=True` |
| any | `NEUTRAL`, `UNKNOWN`, `OFF_HOURS`, or `None` | accept | accept |

**Defer without a queue.** A held-back setup is not stored. The scan reruns
every 5 minutes; once SPY's confirmed state is no longer against the
direction, the next scan that finds the setup issues it with a plan rebuilt
from current prices. A setup that has run past entry or broken its stop no
longer qualifies and is not issued. At 16:00 ET the state becomes
`OFF_HOURS` and the gate stops acting.

**Confirmation progress is kept.** `_confirmed` has already counted the scan
before the gate runs; the hold path never calls `_revoke`, so a held setup
does not restart `SIGNAL_CONFIRMATION_SCANS`. A test pins this.

**Funnel.** `"intraday_trend"` joins `_FUNNEL_STAGES` so the scan funnel and
replay record held-back counts.

**Mode switch.** `.env` `INTRADAY_TREND_MODE = off | shadow | on`, default
`off`, in `swingbot/config.py` (section "Scanning & Session", hot-reloaded by
SIGHUP like every field). Two direction booleans, `INTRADAY_TREND_LONG` and `INTRADAY_TREND_SHORT`
(default false), say which directions mode `on` actually holds; in `on` a
direction whose boolean is false behaves as `shadow`. `off`: the reader is not called, nothing stamped,
behaviour byte-identical to today (pinned by a test over a recorded scan).
`shadow` and `on` stamp every attached plan:

```
plan.entry_context["intraday_trend"] = {"state": ..., "since": ..., "would_hold": bool,
                                        "vwap": ..., "ema_fast": ..., "ema_slow": ...}
```

next to the existing `bear_regime` stamp (`planning/params.py`). The stamp is
a new key in a JSON field, not a table shape change.

**Longs and shorts are independent.** The short rule is a separate code path
and a separate replay arm; nothing in the short path can change a long
decision. A byte-identical long regression test runs with the short rule
toggled.

## Section 3 — What the partner sees

**Flips table.** New Postgres table `intraday_trend_flips` via an Alembic
revision (`schema-evolution.md`): `session_date` (date), `flipped_at`
(timestamptz, the confirming bar's close), `from_state`, `to_state`,
`spy_close`, `vwap`, `ema_fast`, `ema_slow`, `computed_at`, standard columns;
primary key (`session_date`, `flipped_at`). Write-once rows. The scan writes a
flip the first time it observes it (idempotent on the key); `off` writes
nothing.

**Held-back record.** Each hold (mode `on`) or would-hold (mode `shadow`) is
recorded through the existing scan funnel/rejection path with ticker,
direction, strategy, time and reason, so the site can list them and mark
whether the same ticker+direction+strategy was issued later the same session.
No new table for holds unless the plan's briefing shows the funnel path cannot
carry these fields; if it cannot, the plan adds one write-once table
`intraday_trend_holds` with the same Alembic discipline.

**Site (bomeo-capital.com), phone, tablet and desktop together
(`ui-design.md`):**

- **Header chip** beside the daily regime chip: "Intraday: Down since 11:15 ET".
  Grey for Neutral / Off hours / No data. Phone: arrow + time, full text on
  tap (44 px touch target).
- **Today's flips** timeline card on the dashboard (10:30 Up → 11:15 Down →
  14:30 Up); stacked list on phone; empty state "No flips yet today" and
  "Market closed" off hours.
- **Held back today** list: ticker, side, held at, issued later at (or "not
  issued"); in shadow labelled "would have held back". Paged per the per-page
  defaults; empty state stated.
- API: one read endpoint under `swingbot/admin/api_v1/` returning the current
  state, today's flips and today's holds.

**Alert embeds.** One line in every alert when mode is not `off`:
"Intraday market: Up since 10:45 ET". In mode `on`, an alert issued after a
hold of the same ticker+direction+strategy that session adds "held back
11:20–14:35 while the market trend was down".

**Discord flip notices.** Each confirmed flip posts one line to the **simple
channel** through the v197 notify queue (same route as `regime_notices`):
"Market turned DOWN 11:15 ET — new longs on hold" / "Market turned UP 14:30
ET — new shorts on hold" / "Market NEUTRAL 15:00 ET — no hold". Never the main
alert channel. Shadow mode words it "would hold". Deduplicated by the flips
table key, so a restart does not repost.

## Section 4 — Evidence: the intraday replay and the shot

Turning the gate `on` requires all of the following, in order. Shadow mode may
ship before any of it.

### 4.1 Intraday replay mode

`scan_replay` today runs one scan per completed daily bar, so a gate acting
during the session is unreachable in it by construction. This spec adds a
**cadence** to `ReplaySpec`: `daily` (default, unchanged, byte-identical) or
`hourly`.

- **Scan times:** each hourly bar close of the session, 7 per day (10:30,
  11:30, 12:30, 13:30, 14:30, 15:30, 16:00 ET — the v162 hourly store is
  09:30-anchored and its last bar is a half hour).
- **Partial daily bar:** for each ticker, today's bar is rebuilt from the v162
  15-minute store up to the scan time — open of the first RTH bar, max high,
  min low, last close, summed volume — and appended to the as-of daily frame
  (bars dated < today). The scenario's current price is the last closed
  15-minute close.
- **Intraday trend:** `classify` over SPY 15-minute bars closed by the scan
  time.
- **Fills:** `simulate_exit` starts from the alert time: 15-minute bars for
  the rest of the alert session, then daily bars.
- **Instrument conventions** recorded in the pre-registration:
  `SIGNAL_CONFIRMATION_SCANS` counts hourly scans (live counts 5-minute scans);
  the universe is tickers the v162 store covers on each date; no live price
  beyond the last closed 15-minute bar; a setup held at one scan and found
  again at a later one is a new decision on that later scan's prices.
- **Checkpointing:** each finished year is persisted as it completes; a
  restart skips finished years (`working-conventions.md` § Long runs must
  checkpoint). Runs over a few minutes print a percent.
- **Parity check:** with `INTRADAY_TREND_MODE=off`, a fixed small fixture
  replays identically twice (determinism), and `daily` cadence output stays
  byte-identical to today's.

### 4.2 Stage −1 reachability

On TRAIN (2020-01-01..2023-12-31), hourly cadence, gate off vs gate on, per
arm (long, short): count trades removed, delayed (held then issued later on a
different price) and unchanged. The arm is reachable only if removed +
delayed ≥ the Stage 0 MDE precheck's minimum for that arm
(`backtest-methodology.md` § Funnel stages). An unreachable arm is closed
(`refused:unreachable`) and takes no shot.

### 4.3 The shot

One pre-registered shot per reachable arm, frozen block written to
`docs/superpowers/results/preregistration-ledger.jsonl` **before TRAIN is
read**: the Section 1 constants, the Section 2 rule, cadence `hourly`,
`data_source` = the v162 Alpaca store, warm-up from 2016-01-04, TRAIN
2020-01-01..2023-12-31 for reachability and the Stage 0 precheck only (no
parameter is tuned: every constant is frozen above), VALIDATION
2024-01-01..2025-12-31 as the one budgeted run. The funnel and the v72
acceptance gate (`backtest-methodology.md` § Acceptance gate) apply
unchanged, with clause 6 (mechanism) evaluated on the held-back population.
Long and short are separate ledger rows; a short result never changes the
long decision.

**Outcome.** A failed arm is closed and never re-run with changed constants
under this name. A passing arm licenses the partner to set
`INTRADAY_TREND_MODE=on` with that direction's boolean
(`INTRADAY_TREND_LONG` / `INTRADAY_TREND_SHORT`, Section 2) true. The live shadow stamps are
monitoring only and never license the gate.

## Build order — two plans from this spec

- **Plan A — reader, gate, shadow, surfaces.** `intraday_trend.py`, the live
  SPY adapter, the `qualify.py` gate and config, the entry-context stamp, the
  flips table and writer, the API endpoint, the header chip, flips timeline
  and held-back list, the alert line, the simple-channel flip notices. Ships
  with mode `shadow` recommended on production after merge (a `.env` change
  through `mirror-prod`).
- **Plan B — intraday replay and the shot.** The `hourly` cadence in
  `scan_replay`, the partial-bar builder, the intraday fill walk, Stage −1
  reachability, the frozen pre-registration, the validation shot, the
  results doc, the methodology note recording the exemption ruling. Depends
  on Plan A's `intraday_trend.py` and the gate in `qualify.py`; nothing else.

## Testing

Every task updates the tests it affects and adds new ones, edge and empty
cases included:

- **Reader:** VWAP arithmetic and session reset; EMA warm-up across sessions;
  raw state table; 2-bar confirmation including a 1-bar spike that must not
  flip; opening window; off hours, weekend, holiday; stale feed; zero volume;
  short history; an unclosed last bar changes nothing; `flips()` on a
  recorded choppy session.
- **Gate:** long/DOWN held, short/UP held, NEUTRAL/UNKNOWN/OFF_HOURS/None
  pass, shadow stamps without holding, `off` byte-identical, confirmation not
  revoked on hold, funnel stage counted, long decisions byte-identical with
  the short rule toggled.
- **Storage and notices:** Alembic upgrade/downgrade, idempotent flip write,
  notice dedup across restart, shadow wording.
- **Frontend:** chip, timeline and held-back list at phone, tablet and
  desktop widths; empty and off-hours states.
- **Replay:** partial-bar builder against hand-computed bars; fill walk
  switches from 15-minute to daily bars; daily cadence byte-identical;
  checkpoint resume skips finished years.

## Risks

- **Whipsaw on choppy days.** Two-bar confirmation and the opening window
  limit it; the flips table measures it live. Not tuned: constants are frozen
  before evidence.
- **Lost short-lived setups.** No queue means a setup that existed only while
  SPY was against it is gone. Plan B's reachability counts removed vs delayed;
  a queue is a follow-on spec only if removed dominates.
- **Live/replay gap.** Live scans every 5 minutes, the replay every hour; the
  replay can only under-count holds and releases. Recorded as an instrument
  convention, not corrected.
- **Partner's resting orders.** The gate holds the alert itself, so the
  partner never places an order for a held setup; an already-issued alert is
  never withdrawn.
