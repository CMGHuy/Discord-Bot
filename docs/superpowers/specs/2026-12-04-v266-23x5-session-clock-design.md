# v266 — One 23/5 session clock, RTH-only daily bars

**Version:** ui 1.53.0 · bot 2.20.4
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer

Spec 1 of 2 for US 24/5 trading. Spec 2 (v267) builds the 23h plan lifecycle
on this clock and cannot start before it.

## Why

US equities gain an overnight session. DTCC's NSCC has cleared 24x5 since late
June 2026; Nasdaq (SEC-approved 2026-04-10), NYSE Arca, Cboe EDGX, 24X and MEMX
target **Sunday 2026-12-06** for their night sessions, conditional on SIP
readiness. Nasdaq's shape is 23/5: a day session 04:00-20:00 New York and a
night session 21:00-04:00, with a one-hour maintenance gap 20:00-21:00. A
trade after the 20:00 cut carries the **next** trading day's trade date.
Settlement stays T+1.

The bot has one clock (`swingbot/core/market/session.py`) that knows three
states (regular / extended / closed), treats 20:00-04:00 New York as closed,
and dates everything by the calendar day. Beside it sit duplicate clocks
(`swingbot/core/marketdata/data.py:990 is_us_market_active`, Berlin-hour
gates in `bot_core.in_session` and `session.is_quiet_hours`). From the first
night session, prices move while every one of these says "closed":

- `is_tape_open` / `session_state` mislabel overnight prints; the refresher
  (`swingbot/refresher/loop.py:121-197`) runs its closed cadence through a
  live session; `alpaca_provider._price_verdict` and the stale-snapshot
  checks judge a fresh overnight print as stale.
- `session_date` / `market_today` give a 22:00 print today's date where the
  market gives it tomorrow's.
- Alpaca daily bars come from the SIP feed (`alpaca_provider.py:111-126`).
  Once the SIP carries overnight prints, a daily bar's High/Low may start to
  include them. Every level, signal and backtest in this repo is measured on
  regular-hours (09:30-16:00) bars; an overnight High leaking into a stored
  bar moves levels and breaks live/replay parity silently
  (`docs/claude/known-traps.md`, the two OHLCV caches).

Partner decisions (brainstorm 2026-12-04): the bot trades the whole 23h day
apart from the maintenance pause; the pause is anchored to **New York
20:00-21:00** all year (not Berlin/UTC, which drift an hour during the 2-3
DST-mismatch weeks); **signals stay on completed RTH daily bars**. This spec
delivers only the clock and the bar guarantee; it changes no fill, no stop and
no alert timing (v267).

## What changes

### 1. Five-state session model in `session.py`

`session_state(ts)` returns one of:

| State | New York, weekdays | Trade date |
|---|---|---|
| `overnight` | 21:00 → 04:00 | the next trading date |
| `premarket` | 04:00 → 09:30 | today |
| `regular` | 09:30 → 16:00 (13:00 on early-close days) | today |
| `afterhours` | 16:00 → 20:00 (early-close days: 13:00 → 17:00) | today |
| `pause` | 20:00 → 21:00 | none |
| `closed` | weekend, holidays, gaps listed below | none |

Rules the table does not show:

- The week opens **Sunday 21:00** with an `overnight` session dated Monday and
  closes **Friday 20:00**.
- An `overnight` session exists only when its trade date is a trading day: the
  evening before a holiday (or before a Saturday) is `closed` from 20:00.
- The hours live in one table (`SESSION_WINDOWS`), not in conditionals, so the
  exchanges moving a boundary is a one-line change. The early-close
  after-hours end (17:00) is an assumption to confirm against the first early
  close (2026-12-24); it sits in the same table.
- `SESSION_MODEL=rth|23x5` (`swingbot/config.py`, hot-reloaded) selects the
  window table. `rth` reproduces today's tape exactly (04:00-20:00, no
  overnight): the fallback if the 2026-12-06 launch slips or the SIP is not
  ready. Default `23x5`.
- Existing helpers keep their names and meaning: `is_regular_session`,
  `is_nyse_regular_session` and `last_regular_close` are unchanged;
  `is_tape_open` becomes "state in {overnight, premarket, regular,
  afterhours}". Callers wanting the old three-way answer get it from one
  mapping function, not by re-deriving it.

### 2. Trade date

New `trade_date(ts)` returns the trade date per the table (overnight → next
trading date). `session_date` / `market_today` become aliases of it.
`plans.valid_session` (`swingbot/core/db/schema.py:103`) already stores "an
ISO date of one NYSE session" and keeps that meaning; no schema change.

### 3. One clock, no copies

Every caller from the brainstorm map moves onto `session.py`:

- `data.py:990 is_us_market_active` → deleted, callers use `is_tape_open`.
- refresher cadence (`refresher/loop.py`, `config.py:962-1019`): adds an
  `overnight` cadence and staleness value; `pause` uses the closed cadence.
- `alpaca_provider._tape_is_live` / `_price_verdict`: judge staleness
  against the current state, so an overnight print is live, a print from
  before the pause is stale after it.
- `admin/market_values.py:143-147` (market day starts 04:00) → starts at the
  trade date's first session (21:00 the evening before under `23x5`).
- `admin_snapshots.py:116-120`, `ops_watch.py:148-150,437`,
  `benchmark_view.py:63`, `plan_manager._session_label`,
  `scripts/ops/heartbeat_watch.sh:18-56`: read the five states; labels gain
  "overnight" and "pause".
- `bot_core.in_session` (Berlin scan window) and `session.is_quiet_hours`
  (Berlin PlanManager quiet hours) are **not** changed here: they gate when
  the bot acts, which is v267's subject. This spec only stops them from
  being the source of truth for "is the market open".

### 4. Daily bars stay RTH-only

- `completed_frame` (`strategy_pass.py:33-39`) and the forming-bar rule in
  `daily_delta.py:30-39` key on `trade_date`, not the calendar date: an
  overnight session never counts as a new completed bar, and the forming bar
  of trade date D is dropped from 21:00 on D-1 until D's 16:00 close.
- New `swingbot/core/marketdata/rth_guard.py`: rebuilds a day's RTH High/Low
  from hourly bars inside 09:30-16:00 (hourly bars already exist,
  `providers/base.py:51`) and compares them to the stored daily bar. A
  mismatch above tolerance (one tick, or 0.05 % of price) logs
  `rth_guard mismatch <ticker> <date>` and counts it in ops status.
- Measurement task, the first trading day after the launch: run the guard
  over the watchlist's Alpaca daily bars for the first overnight session
  dates. **If overnight prints leaked into the SIP daily bars**, the Alpaca
  provider rebuilds daily OHLC from RTH-filtered intraday bars (open = first
  09:30 print, close = official close as today). If not, the guard stays as a
  standing check. Either way the result is written to this spec's
  `## Results`.
- yfinance daily bars (`data.py:62,128`, no `prepost`) are RTH-only and need
  no change; the guard checks them too.

## Out of scope (v267 or later)

Plan activation, fills, stop monitoring, expiry, liquidity guard, the RTH
counterfactual, overnight quotes from providers, scan/outlook timing, Discord
and UI wording for overnight fills. Using overnight moves as a signal filter
needs its own screen on several weeks of real overnight data.

## Tests

- Table-driven `session_state` / `trade_date` over every boundary minute:
  Sunday 20:59/21:00, Monday 03:59/04:00, 09:29/09:30, 15:59/16:00,
  19:59/20:00, 20:59/21:00, Friday 20:00, Friday 21:00 (closed), the evening
  before a holiday, an early close (13:00/17:00), both US DST transitions and
  one EU-only DST week (proves New York anchoring). Each case also asserted
  under `SESSION_MODEL=rth` against today's behaviour.
- `completed_frame` with an overnight timestamp keeps D-1's bar as the last
  completed one.
- `rth_guard` flags an injected overnight High and passes a clean bar.
- Each migrated caller keeps a test proving its old regular-hours behaviour
  is byte-identical under `SESSION_MODEL=rth`.

## Rollout

Ships before or within days of 2026-12-06 with `SESSION_MODEL=23x5`. If the
exchanges slip, set `rth` in the VM `.env` (SIGHUP reload, mirrored to the repo
per `working-conventions.md`).

## Sources

- DTCC, "The shift to 24x5 trading":
  https://www.dtcc.com/-/media/Files/Downloads/Transformation/theshiftto24x5trading.pdf
- NSCC 24x5 clearing go-live:
  https://liquidityfinder.com/news/dtccs-nscc-goes-live-with-24x5-clearing-opening-us-equities-markets-around-the-clock
- December 6 overnight-session targets (Nasdaq, NYSE Arca, others):
  https://tradesatnight.com/nasdaq-23-hour-trading-december-6/
