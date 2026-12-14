# v266 — One 23/5 session clock, RTH-only daily bars

**Version:** ui 1.53.0 · bot 2.20.4
**Bump:** bot patch, ui patch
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

The bot's clock (`swingbot/core/market/session.py`) knows three states
(regular / extended / closed) and treats 20:00-04:00 New York as closed. Two
risks follow from the first night session:

1. **Ops mislabel a live session.** The refresher (`swingbot/refresher/loop.py:121-197`)
   and the admin market status run their closed cadence and staleness through
   a live market.
2. **Overnight prints leak into daily bars.** Alpaca daily bars come from the
   SIP feed (`alpaca_provider.py:106-113`). Once the SIP carries overnight
   prints, a daily bar's O/H/L/C/V may include them, and `to_yf_daily`
   (`providers/base.py:46-50`) dates bars by the New York calendar day, not the
   trade date. Every level, signal and backtest in this repo is measured on
   RTH (09:30-16:00) bars; a leak moves levels, gets persisted to
   `market_data/daily_alpaca`, and splits live from replay silently
   (`docs/claude/known-traps.md`, the two OHLCV caches).

Partner decisions (brainstorm 2026-12-04): the bot trades the whole 23h day
apart from the maintenance pause; the pause is anchored to **New York
20:00-21:00** all year (not Berlin/UTC, which drift an hour during the 2-3
DST-mismatch weeks); **signals stay on completed RTH daily bars**.

**This spec changes no fill, no stop, no plan timing and no day-bucketing of
plan events.** Those are v267's subject. It is therefore strictly **additive**
on the clock: every existing helper keeps its exact meaning.

## What changes

### 1. Additive session API in `session.py`

Existing functions are **unchanged**: `session_state` (still
`regular|extended|closed`, still the admin/frontend contract),
`is_tape_open` (still 04:00-20:00, holiday-aware), `is_regular_session`,
`is_nyse_regular_session`, `last_regular_close`, `session_date`,
`market_today`. Their callers (notably `plan_manager.py:799-815`, whose
2026-09-14 comment documents the gap-fill defect a wider tape would revive,
`market_open.py:104`, and the ~35 `session_date`/`market_today` call sites
in `plan_manager.py` and `core/market/events.py`) are untouched here; v267
migrates the planning callers deliberately.

New:

- `session_phase(ts)` → `overnight | premarket | regular | afterhours | pause | closed`:

  | Phase | New York, weekdays | Trade date |
  |---|---|---|
  | `overnight` | 21:00 → 04:00 | the next trading date |
  | `premarket` | 04:00 → 09:30 | today |
  | `regular` | 09:30 → 16:00 (13:00 on early-close days) | today |
  | `afterhours` | 16:00 → 20:00 | today |
  | `pause` | 20:00 → 21:00 | none |
  | `closed` | weekend, holidays, rules below | none |

  - The week opens **Sunday 21:00** with an `overnight` phase dated Monday and
    closes **Friday 20:00**.
  - `overnight` exists only when its trade date is a trading day: the evening
    before a holiday or a weekend is `closed` from 20:00.
  - Early-close days keep after-hours to 20:00 in this table (today's
    behaviour, `session.py:27`). Whether exchanges end it at 17:00 is checked
    at the first early close (2026-12-24) and is a one-row table change.
- `trade_date(ts)` → `date | None`: the trade date per the table; `None` in
  `pause` and `closed`. No existing caller switches to it in this spec.
- `is_market_live(ts)` → phase in {overnight, premarket, regular, afterhours}.
- The hours live in one table (`SESSION_WINDOWS`), not in conditionals.
- `SESSION_MODEL=rth|23x5` (`swingbot/config.py`) selects the window table and
  is read **per call**, never frozen at import. Under `rth`, `session_phase`
  never returns `overnight`, and `pause` covers 20:00-04:00 as `closed`, so
  every new function maps 1:1 onto today's `session_state`. Default `23x5`.
  Each container picks the flag up through its own reload path: the bot on
  SIGHUP, the admin in its before-request hook (`swingbot/admin/app.py:26-33`),
  the refresher by its `.env` signature poll (`refresher/loop.py:152-159`).

### 2. Ops cadence on the new phases

- `swingbot/core/marketdata/shared/admin_refresh.py:26-58,77-81`:
  `cadence_s` / `stale_after_s` (and `snapshot_cadence_s`, called at
  `snapshot_job.py:300`) are keyed on the six phases (every key
  present; an unknown phase falls back to the `closed` values instead of
  raising `ValueError`). Callers switch from `session_state` to
  `session_phase`: `refresher/loop.py:121-122`,
  `admin/api_v1/market_updates.py:155-161`, `admin/market_values.py:91,132,202,227`.
- `config.py:962-1019`: cadence, staleness and the `ADMIN_SNAPSHOT_*` /
  `ADMIN_STALE_SNAPSHOT_*` tables gain `premarket`, `afterhours`,
  `overnight` and `pause` entries; `premarket`/`afterhours` default to
  today's `extended` values so nothing changes outside the new night window.
- `alpaca_provider._tape_is_live` / `_price_verdict` (`:78-83`, `:160-174`)
  judge freshness with `is_market_live`, so an overnight print is live.
- Admin API: `market_updates.py:162` keeps `session` (old values) and adds
  `phase`. Frontend: `MarketStatus` (`frontend/src/app/api/models.ts:66`)
  gains an **optional** `phase` (five spec files build `MarketStatus`
  literals); `test_admin_refresh_contract.py:37-41`, which pins `ValueError`
  for an unknown state, flips to the closed-values fallback; `age-hint.ts:50` labels `overnight` and `pause` from `phase`
  instead of guessing from the ET hour. Checked at mobile, tablet and desktop
  widths (`docs/claude/ui-design.md`).
- **Deferred to v267**, listed so they are not forgotten:
  `data.py:990 is_us_market_active` and its callers
  (`admin/api_v1/session.py:127`, `admin/freshness.py:133`,
  `admin/watchlist_rows.py:221,233,279`, `commands/scanning/loops.py:1363`
  `tape_feed`, which would poll all night under a wider clock),
  `plan_manager._session_label`, its copy `planning/rebuild.py:50-56`,
  `daily_delta.py:91 _today_ny`, `bot_core.in_session`,
  `session.is_quiet_hours`, `analytics/admin_snapshots.py:116-120`
  (`expected_bar_date`). `scripts/ops/heartbeat_watch.sh` reads the
  heartbeat's `market_open` flag, not a session state, and needs no change.

### 3. Daily bars stay RTH-only

**Guard.** New `swingbot/core/marketdata/rth_guard.py`:

- Rebuilds a day's RTH bar from **30-minute** bars over 09:30-16:00
  **including the 16:00-stamped closing cross** (not from `to_yf_hourly`,
  whose `between_time("09:30","15:59")`, `providers/base.py:53-62`, drops
  the cross where ETFs often set their extreme).
- **The guard's question is attribution, not reconstruction:** *did prints
  from outside the field's baseline window reach the daily bar?* SIP daily
  bars cannot be rebuilt exactly from 30-minute bins (control runs
  2026-12-04, `## Results`): the Open is the official opening print, the
  Close the official close, and Volume runs 2-4 % above the bins on some
  tickers (prints the bins exclude). So a field is **held** only when its
  discrepancy is explained by the outside window, and is otherwise logged as
  `unexplained` and counted, never held:
  - **High / Low:** held when the daily High exceeds the RTH bins' high (Low:
    falls below the low) beyond tolerance **and** a bin outside 04:00-20:00
    reaches that value: either the trade-date span (20:00 the evening before
    → 04:00) or the calendar day's own 20:00-24:00. Alpaca's bucketing is
    unmeasured, so both are attributed. Volume attribution uses the same two
    spans.
  - **Open:** must lie inside the 09:30 bin's low-high range (an official
    opening print does). Held when outside it **and** an overnight or
    premarket bin explains it.
  - **Close:** must lie inside the RTH bins' low-high range. Held when outside
    it **and** a bin after 20:00 explains it (a calendar-day late print).
  - **Volume:** held when the surplus over the 04:00-20:00 sum exceeds
    `max(5 %, half of the 20:00-04:00 bins' volume)` **and** the 20:00-04:00
    bins carry at least that surplus.
  - Before launch there are no 20:00-04:00 prints, so nothing can be held. A
    clean control run therefore shows only that the guard does not
    false-alarm; the first post-launch run is the real test. Price tolerance
    `max(1 tick, 0.05 % of price)`.
- Both sides come from **the same fetch pass with the same adjustment**
  (`daily_bars_between` takes `adjustment`, `alpaca_provider.py:120-127`),
  so a dividend or split never false-alarms.
- Runs **before `write_daily`** on every new bar, not after it as a log. A
  failing bar is not persisted; it is logged `rth_guard mismatch <ticker>
  <date> <fields>` and counted in a new `rth_guard_mismatches` column on
  `refresher_heartbeat` (today: key, beat_at, cadence_s, session, cycle_ms,
  last_error), added by an Alembic revision (`schema-evolution.md`) and shown
  in the admin market status.
- Cost: one 30-minute fetch per ticker per new bar, run in the refresher after
  the close. Alpaca has no budget tier (`BudgetDeferred` is raised only by
  the yfinance tiers, `shared/budget.py:42`), so the guard paces itself under
  Alpaca's rate limit, and a failed fetch leaves the bar unwritten until the
  next cycle. The guard reaches back only as far as
  `INTRADAY_DAYS` (`alpaca_provider.py:129-135`); older bars are not
  checkable and the spec claims nothing about them.

**Persist rule.** The writer (`daily_delta.py:30`, "write only bars dated
before today") persists bar D only after D's 16:00 close (early close
included) plus `SIP_DELAY`, by `session.py`'s regular-close function, not
"before the calendar today". `write_daily` takes `today: date`; it gains a
keyword `now: datetime` (callers `_apply_delta`, `_write_full`,
`delta_update`, `full_refetch` pass it; `today=` keeps working for tests
and derives the old rule). `SIP_DELAY` (`alpaca_provider.py:20`) moves to a
shared constant both modules import. A calendar-dated bar holding partial evening
prints therefore never reaches the cache.

**Amended at close-out (2026-12-13):** D persists only after D's extended tape closes (20:00 New York) plus `SIP_DELAY`, not the regular close. Alpaca's daily Volume runs to 20:00 (see `## Results`), so a 16:16 write stayed partial for all of D+1.

**Dating.** Daily rows dated on a non-trading day (a Sunday bar from the
21:00 open) are dropped in the Alpaca provider, **not** in `to_yf_daily`,
which the v162 training store also uses (`scripts/data/alpaca_history/fetch.py:29`)
and which must not change under it. How Alpaca buckets overnight prints
(calendar day vs trade date) is measured, not assumed (below).

**Bar-side kill switch, ready before launch.** `RTH_BAR_SOURCE=provider|rebuild`
(config, read per call). `rebuild` makes the Alpaca provider build daily
OHLCV in today's measured basis: open, high and low from the RTH bins,
volume from the 04:00-20:00 bins, close = the provider's daily close when it
passes the in-range check, else the 16:00 bin's open, flagged `close_approx`.
All of it is written under a **new basis name `alpaca-rth`**, so
`daily_delta`'s overlap check (`daily_delta.py:24-29,70`) treats the switch as
a new basis and refetches once, instead of a storm of overlap mismatches
against old `alpaca-all` bars. The new basis needs `daily_delta`'s
`cache_file` (`:105`, which today sends any non-`alpaca-all` basis to the
yfinance path), `_SOURCES`, `basis_for` and `_cold_reason`. Default `provider`. `SESSION_MODEL` does not
touch bars; this switch is the bars' rollback.

**`completed_frame`** (`strategy_pass.py:33-39`) changes. Today it drops a
today-dated bar only while `is_regular_session(now)`. But `daily_delta._with_forming`
(`:401`) attaches, in memory, every provider bar dated on or after the NY
calendar today, and under 23/5 that includes a D+1-dated bar of partial
overnight prints from 00:00 ET. Between 00:00 and 09:30 that bar would
survive and reach the strategies: **lookahead into the next session**. New
predicate: drop every trailing bar whose date is later than the last
completed trade date, i.e. dated `>= trade_date(now)` while `now` is before
that trade date's regular close (early close included), or dated after
`trade_date(now)` at all. Under `SESSION_MODEL=rth` the predicate reproduces
today's behaviour for every RTH timestamp. Truncation parity tests pin it at
22:00 on D, 02:00 and 08:00 on D+1 (premarket), and at an early close.

**Measurement, run on the VM** (`working-conventions.md` § Scheduling):

1. **Control, before 2026-12-06:** run the guard over the watchlist's last
   `INTRADAY_DAYS` Alpaca and yfinance daily bars. Expected: clean. If SIP
   daily bars already include extended-hours prints, that is today's basis,
   recorded, and the guard's comparison window is adjusted before launch so a
   post-launch mismatch is attributable to overnight prints.
2. **First trading day after launch:** run it over the first overnight-era
   dates and record Alpaca's bucketing. Any mismatch → set
   `RTH_BAR_SOURCE=rebuild` on the VM (mirrored to the repo). yfinance
   mismatches → route daily bars for the affected tickers through the Alpaca
   `rebuild` path (`providers/router.py`).

Both results go in this spec's `## Results`.

## Out of scope (v267 or later)

Plan activation, fills, stop monitoring, expiry, day-bucketing of plan
events, the liquidity guard, the RTH counterfactual, overnight quotes, scan
and outlook timing, the deferred callers in § 2, Discord wording. Using
overnight moves as a signal filter needs its own screen on several weeks of
real overnight data.

## Tests

- `session_phase` / `trade_date` table over every boundary minute: Sunday
  20:59/21:00, Monday 03:59/04:00, 09:29/09:30, 15:59/16:00, 19:59/20:00,
  20:59/21:00, Friday 20:00/21:00, the evening before a holiday, an early
  close, both US DST transitions and one EU-only DST week. Every case also
  under `SESSION_MODEL=rth`, asserting the 1:1 map onto today's
  `session_state`.
- Existing `session_state`, `is_tape_open`, `session_date` tests unchanged
  and green (proves additivity).
- `admin_refresh`: every phase has a cadence and staleness; an unknown phase
  returns the closed values; the refresher cycle at 02:00 ET under `23x5`
  does not raise.
- `rth_guard`: flags an injected overnight High and an injected evening
  Close; passes a clean bar whose extreme sits in the 16:00 closing cross;
  passes across a dividend (same-pass adjustment); passes the 09:30
  half-hour bin.
- Persist rule: `write_daily` refuses bar D at 22:00 on D-1 and at 15:00 on
  D, accepts it after D's close plus `SIP_DELAY`; early close.
- `to_yf_daily` drops a Sunday-dated row and keeps Friday's.
- `RTH_BAR_SOURCE=rebuild` writes basis `alpaca-rth` and the overlap check
  refetches once.
- Truncation parity: scans at 22:00 on D, 02:00 and 08:00 on D+1, and after
  an early close, each with a D+1-dated partial bar injected by
  `_with_forming`, return the same signals as a replay of the frame cut at D
  (`no-lookahead`).
- `write_daily(now=...)` and `today=` paths agree for RTH timestamps; the
  training-store `to_yf_daily` output is unchanged.
- Config: `SESSION_MODEL` and `RTH_BAR_SOURCE` are in `_MODE_VALUES` and
  `_MODE_FALLBACK` (`config.py:1857`), so a bad value falls back to the
  default, not to `off`; both are in `.env.example`.
- Frontend: `phase` labels at three widths.

## Rollout

Ships before 2026-12-06 if possible, with `SESSION_MODEL=23x5` and
`RTH_BAR_SOURCE=provider`; the control measurement runs before launch. If the
exchanges slip, set `SESSION_MODEL=rth`; if bars leak, `RTH_BAR_SOURCE=rebuild`
(VM `.env`, mirrored per `working-conventions.md`). Code rollback:
`scripts/ops/rollback_to.sh` per `docs/deploy/DEPLOY_HETZNER.md`.

## Results

**Control run, 2026-12-04** (plan writer, local run with `.env` Alpaca keys,
SPY/AAPL/QQQ, 2026-11-13..12-03, 42 ticker-days): SIP daily Open, High and
Low matched the RTH 30-minute bins on every day; Volume matched the
04:00-20:00 window, not RTH, on 42/42; Close is the official close and
missed the 16:00 bin's open on 8/42 (up to 1.62, AAPL 2026-11-30). The guard's
per-field windows above follow this baseline. V266-10's full watchlist run
confirms or amends it.

**Second smoke, 2026-12-04** (plan writer, 8 tickers SPY/AAPL/QQQ/MSFT/NVDA/
IWM/TSLA/GLD, 2026-11-13..12-03, 112 ticker-days, per-field windows): SPY and
QQQ clean. 19 days still mismatched: Open on 9 days (MSFT, TSLA; the official
opening print, up to 0.66 from the 09:30 bin's open, always inside that bin's
range); Volume on 10 days (AAPL, MSFT, IWM, GLD; 2.1-4.4 % above the
04:00-20:00 sum, always a surplus); High on 1 day (NVDA 2026-11-17, 157.94 vs
157.21). No 20:00-04:00 prints existed, so none of these can be overnight
leakage. Controller decision: the guard switched from reconstruction to
attribution (§ 3).

### Control run, post-launch (V266-10 run late, 2026-12-12 UTC)

V266-10 was meant to run before the first overnight session (2026-12-07 02:00
UTC); it ran on 2026-12-12 instead, so it is a post-launch read, not a
pre-launch control. `scripts/ops/rth_guard_check.py --days 20` over the 92
production watchlist tickers, window 2026-11-21..2026-12-11 (overnight era
from 2026-12-07), 1260 days checked per source, 2 tickers not Alpaca-eligible.

| Source | Pairs | Days checked | Held days | Unexplained days (Volume / High / Low / Close) |
|---|---|---|---|---|
| alpaca | 92 | 1260 | 0 | 370 (363 / 3 / 9 / 1) |
| yfinance | 92 | 1260 | 1 (MSTR 2026-12-07, Volume, `trade_date` window) | 370 (363 / 3 / 9 / 1) |

Reading: Alpaca daily bars, the only source the write-path guard screens, show
no held day across the overnight era, so no overnight print reached an Alpaca
daily field and `RTH_BAR_SOURCE` stays `provider`. The one yfinance held day
(MSTR Volume on the first trade date of the night session) is a router
question for V266-22 and the partner. Unexplained counts are the expected
volume and official-price differences and change nothing.

### Release (V266-21, 2026-12-13 09:53 UTC)

Deployed through CI run 49042086839 (image `sha-ac4ed1163f33`, commit
`ac4ed1163f33`), live on the VM at 09:52 UTC, **after** the first overnight
session (2026-12-07 02:00 UTC): the deadline was missed, so the first week ran
the old code. `alembic current`: `v266_001 (head)`. VM `.env` pinned
`SESSION_MODEL=23x5`, `RTH_BAR_SOURCE=provider` (mirror-prod; defaults, now
explicit). Probe inside the bot container: Sunday 21:30 `overnight`
(trade date 2026-12-07), Monday 03:00 `overnight`, Monday 20:30 `pause`,
Friday 20:30 `closed`; heartbeat counters 0 held, 0 unexplained.
CI re-runs or fixes: the merge run 49040494733 failed in `dev-setup`
(fixed by `ac4ed1163`, the suite split); run 49042086839 failed in
`analysis-cache` on a runner port-bind error before any test ran, and passed on
`gh run rerun --failed`. Version bump left to `/close-out`.

### Post-launch (V266-22, 2026-12-13 09:55 UTC)

Run locally with `.env`'s Alpaca keys (loaded in the script, never printed),
over the production watchlist (92 symbols), `--since 2026-12-06` to
2026-12-11 New York, judged as the guard judges (`rth_guard.attribute_bar`).
Baseline: the V266-10 control table only (that run was itself post-launch, and
the worktree's per-ticker rows file holds 6 rows, not the full run).

**Night prints in the SIP feed** (30-minute bins with volume, five names):

```
SPY {'2026-12-06 evening': 6, '2026-12-07 evening': 6, '2026-12-07 night': 8, '2026-12-08 evening': 6, '2026-12-08 night': 8, '2026-12-09 evening': 6, '2026-12-09 night': 8, '2026-12-10 evening': 6, '2026-12-10 night': 8, '2026-12-11 night': 8}
QQQ {'2026-12-06 evening': 6, '2026-12-07 evening': 6, '2026-12-07 night': 8, '2026-12-08 evening': 6, '2026-12-08 night': 8, '2026-12-09 evening': 6, '2026-12-09 night': 8, '2026-12-10 evening': 6, '2026-12-10 night': 8, '2026-12-11 night': 8}
AAPL {'2026-12-06 evening': 6, '2026-12-07 evening': 6, '2026-12-07 night': 8, '2026-12-08 evening': 6, '2026-12-08 night': 8, '2026-12-09 evening': 6, '2026-12-09 night': 8, '2026-12-10 evening': 6, '2026-12-10 night': 8, '2026-12-11 night': 8}
NVDA {'2026-12-06 evening': 6, '2026-12-07 evening': 6, '2026-12-07 night': 8, '2026-12-08 evening': 6, '2026-12-08 night': 8, '2026-12-09 evening': 6, '2026-12-09 night': 8, '2026-12-10 evening': 6, '2026-12-10 night': 8, '2026-12-11 night': 8}
TSLA {'2026-12-06 evening': 6, '2026-12-07 evening': 6, '2026-12-07 night': 8, '2026-12-08 evening': 6, '2026-12-08 night': 8, '2026-12-09 evening': 6, '2026-12-09 night': 8, '2026-12-10 evening': 6, '2026-12-10 night': 8, '2026-12-11 night': 8}
```

**Alpaca bucketing: mixed.** Evidence: 0 Sunday-dated daily rows; alpaca field
windows Volume `calendar` 34, Volume `trade_date` 3, Volume unexplained 126,
Low unexplained 5. All are unexplained (under the Volume hold threshold), so no
field is held, but some night volume does appear in daily bars.

| Source | Pairs | Days checked | Held days | Held fields | Unexplained days | Unexplained fields | Non-trading rows |
|---|---|---|---|---|---|---|---|
| alpaca | 92 | 450 | 0 | - | 165 | Low 5, Volume 163 | 0 |
| yfinance | 92 | 450 | 1 | Volume 1 | 168 | Low 5, Volume 166 | 0 |

Held: MSTR yfinance 2026-12-07, Volume (`trade_date` window). No other held field.

**Production guard since the deploy:** 0 `rth_guard mismatch` lines; heartbeat
counters 0 / 0. The deploy was on a Sunday, so no new bar has been screened yet.

**yfinance:** 1 day held on MSTR; 168/450
unexplained, fields Volume and Low.

**Decision (case C, partner 2026-12-13): keep `RTH_BAR_SOURCE=provider`.** This
deviates from the decision table's `rebuild`: production serves daily bars from
Alpaca (the current logs hold no `yfinance-fallback` line), Alpaca has no held
day, and the flip would refetch every symbol at an unmeasured rate-limit cost.

**Follow-ups (do not block close-out):**
- V266-23: the early-close after-hours check, on or after 2026-12-24 (plan part 9).
- v267: the admin `MarketChip` still reads the three-state `session` and shows
  MARKET CLOSED during the overnight session; it should read `phase`.
- Per-ticker yfinance routing in `providers/router.py` (MSTR), a new spec.
- Read the guard counters after the first trading week on the new code.

## Pre-close-out panel

staff-engineer (2026-12-13), no blocking finding:

1. ADVISORY: a fetch-failed hold is not counted on the heartbeat, so 0 / 0 can hide a stalled cache -- carried.
2. ADVISORY: guard bin fetches share the Alpaca breaker; an open breaker also disables the screen -- carried.
3. ADVISORY: a held rewrite has no documented way out -- carried.
4. ADVISORY: one bin fetch per symbol, serially, on the scan and stop-monitor paths -- carried.
5. ADVISORY: no removal condition for the unused `rebuild` path and the new switches -- carried.

quant-engineer (2026-12-13):

1. BLOCKING: bar D persisted from 16:16 with partial Volume and was read for all of D+1 -- applied (partner 2026-12-13): `last_persistable` waits for the 20:00 tape close plus `SIP_DELAY`. Measured 0-4 % of volume missing on average, 12 % worst case, ten tickers 2026-12-07..11. No bar was written this way on production (deployed on a Sunday).
2. ADVISORY: the async client skips the non-trading-day drop and the `rebuild` path -- carried; fix before the async switch is turned on.
3. ADVISORY: a held bar leaves a hole between D-1 and the forming bar, unseen by the stale warning -- carried.
4. ADVISORY: the post-launch runs do not record the universe and per-ticker rows -- carried.

## Sources

- DTCC, "The shift to 24x5 trading":
  https://www.dtcc.com/-/media/Files/Downloads/Transformation/theshiftto24x5trading.pdf
- NSCC 24x5 clearing go-live:
  https://liquidityfinder.com/news/dtccs-nscc-goes-live-with-24x5-clearing-opening-us-equities-markets-around-the-clock
- December 6 overnight-session targets (Nasdaq, NYSE Arca, others):
  https://tradesatnight.com/nasdaq-23-hour-trading-december-6/

## Panel review

staff-engineer (2026-12-04):

1. BLOCKING — new phases make `admin_refresh.cadence_s`/`stale_after_s` raise; refresher, admin status and market values crash -- applied: § 2 keys every phase, unknown → closed values, callers named.
2. BLOCKING — widening `is_tape_open` revives the 2026-09-14 gap-fill-at-stop defect in `plan_manager.py:799-815` and flips `market_open.py:104` -- applied: § 1 made additive, existing helpers unchanged; planning callers moved to v267.
3. BLOCKING — aliasing `session_date`/`market_today` to a `trade_date` that returns None crashes ~35 call sites and re-buckets stop/breakeven days -- applied: aliases dropped; `trade_date` is new and unused here.
4. BLOCKING — "`rth` reproduces today exactly" unsupported (string `extended`, 17:00 early close, ungated changes, no code rollback) -- applied: existing helpers untouched, early-close after-hours kept at 20:00, rollback script named.
5. ADVISORY — `MarketStatus.session` type and `age-hint.ts` blast radius -- applied: `phase` field added, `session` kept; ui patch bump.
6. ADVISORY — missing callers in the one-clock list -- applied: listed as deferred to v267 in § 2.
7. ADVISORY — `is_us_market_active` → `is_tape_open` changes holiday behaviour -- applied: replacement deferred to v267.
8. ADVISORY — citation fixes -- applied: paths corrected, `heartbeat_watch.sh` and `ops_watch` dropped.
9. ADVISORY — guard store, cadence, cost, VM run -- applied: § 3 names heartbeat doc, refresher, budget, VM.
10. ADVISORY — per-container reload, read per call -- applied: § 1.
11. ADVISORY — overnight bar dating is quant-engineer's -- applied via quant-engineer 2.

quant-engineer (2026-12-04):

1. BLOCKING — no bar-side switch before launch; `SESSION_MODEL` does not cover bars -- applied: `RTH_BAR_SOURCE` kill switch.
2. BLOCKING — dating rule unspecified, guard checks only H/L -- applied: Sunday rows dropped, bucketing measured, guard on O/H/L/C/V.
3. BLOCKING — persist rule keyed on calendar date, guard after write -- applied: writer waits for D's close plus `SIP_DELAY`; guard runs before `write_daily`.
4. ADVISORY — hourly rebuild drops the 16:00 closing cross -- applied: 30-minute bars including the cross.
5. ADVISORY — adjustment drift; tolerance min/max ambiguous -- applied: same-pass, same adjustment; `max(1 tick, 0.05 %)`.
6. ADVISORY — no pre-launch baseline -- applied: control run before 2026-12-06.
7. ADVISORY — yfinance asserted clean without evidence -- applied: guard measures it, router fallback.
8. ADVISORY — rebuild creates a basis break -- applied: new basis `alpaca-rth`, `INTRADAY_DAYS` reach stated, budget stated.
9. ADVISORY — `completed_frame` predicate untested -- applied: kept unchanged (persist rule carries the guarantee) with a truncation parity test.
10. ADVISORY — tests miss the cache and bar path -- applied: Tests section extended.

plan-briefer code check (2026-12-04), applied before the plan: `_with_forming` + `completed_frame` let a D+1 overnight bar through 00:00-09:30 (lookahead) -> new predicate and tests; `write_daily` takes a date -> `now=` keyword, shared `SIP_DELAY`; `to_yf_daily` shared with the v162 store -> Sunday drop moved to the provider; `alpaca-rth` basis plumbing named; config mode lists; `snapshot_cadence_s`; contract test flip; heartbeat counter column; Alpaca has no budget tier.
