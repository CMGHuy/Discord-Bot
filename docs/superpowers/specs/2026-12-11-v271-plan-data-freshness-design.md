# v271 — Plan data freshness: no plan on old daily bars, no score on a stale price

**Version:** ui 1.60.0 · bot 2.22.1
**Bump:** patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer

## Why

Partner asked (2026-12-11) whether every trade plan is issued on the correct
data. A code read plus a production check (6 recent plans, no visible error)
found three places where a plan can be built or scored on old data with
nothing said:

1. **A daily frame of any age is used for new signals.** On the delta crawl a
   window miss serves the cached frame "with no age limit"
   (`daily_delta.py` docstring); `fetch._warn_if_stale` (`fetch.py:602`) only
   logs. `universe.data_quality_issues` (`universe.py:270`) checks frozen
   feeds, split jumps, non-positive prices and calendar holes, never whether
   the last bar is recent. Levels, entry, stop and target then come from a
   frame that may end sessions ago.
2. **An empty provider reply makes the legacy cache look fresh.**
   `data_refresh._apply_incremental` (`data_refresh.py:296-311`) touches the
   file's mtime when the reply is empty; `is_stale` (`:132`) and the scan's
   legacy cache gate (`SCAN_CACHE_MAX_AGE_HOURS`, `fetch.py:669-691`) judge
   freshness by mtime. A provider that keeps answering nothing keeps an old
   file "fresh" indefinitely.
3. **Quality scoring and near-close use the frame's last close, not the live
   price.** `_build_quality_inputs` (`analyze.py:317`) sets
   `trigger_distance_pct` from `df["Close"].iloc[-1]` -- the 16-min-delayed
   forming SIP bar in session, yesterday's close before the open -- while the
   plan's own entry/stop/target use the scan's `current_price` (live quote,
   frame close only as fallback, `analyze.py:1073`). `_check_near_close`
   (`:662`) does the same for open trades.

Overnight prints in daily bars and the pre-04:00 after-hours quote are **not**
here: v266 and v267 own them (planned, unimplemented).

## Goals

- No new signal is generated from a daily frame whose last bar is older than
  the session it should contain; the ticker is skipped for that scan, counted,
  and an ops notice fires when many are.
- No cache freshness decision rests on mtime alone: the last bar's date must
  also be current.
- A plan's quality score and the near-close warning are measured at the same
  price the plan is built on.

## Non-goals

- No refetch inside the scan for a stale ticker (partner rejected it,
  2026-12-11: extra fetches land exactly when a provider is struggling).
- No change to open-trade monitoring: a stale ticker's trades are still
  monitored every scan (the monitor runs before the data-quality screen,
  `analyze.py:1077` vs `:1103`; keep that order).
- No change to v266/v267 scope, the requote/rebuild price choice
  (`freshness.py`), or the live quote providers.

## Anti-goals (a failure even if it runs)

- A holiday, weekend or a non-US exchange's own holiday marks a healthy
  ticker stale (false skips silently cut alert volume).
- The guard reads the clock in backtest/replay: the replay path must see the
  verdict it would have had live (NO-LOOKAHEAD: `as_of` is the scan's time,
  passed in, never `now()` inside the check).
- The scoring switch changes plan selection without a record of how much.

## Approaches considered

1. **Age check at scan time, skip + alert (chosen by partner, 2026-12-11).**
   Freshness by last bar date against the trading calendar; stale tickers
   skip new signals, are counted, and raise an ops notice.
2. Same plus one immediate refetch per stale ticker (rejected: adds load when
   a provider is already failing; more hot-path code).
3. Alert only, keep issuing plans (rejected: a plan on last week's levels is
   the error this spec exists to stop).

Trigger distance (partner, 2026-12-11): **score at the live price and log the
bar-close distance next to it**, so the effect on score bands is measurable.
Near-close at the live price is the author's call (a monitor, not selection).

## What changes

### 1. Stale frame guard

- New pure helper (in `swingbot/core/marketdata/universe.py`, beside
  `data_quality_issues`): `stale_frame_issue(df, symbol, as_of, *, us_listed)
  -> str | None`.
  - `expected` = the last NYSE session strictly before `as_of`'s New York
    date (`session.nyse_calendar()`, as `fetch._previous_session` does --
    reuse it, moved to a shared spot if needed).
  - US-listed symbols: stale when `df.index[-1].date() < expected`.
  - Everything else (non-US listings, FX, spot metals): stale when the last
    bar is more than **3 NYSE sessions** older than `expected` (their own
    holidays differ; the tolerance is the author's call -- correct in review).
  - Returns a message in the `data_quality_issues` style, else None.
  - "US-listed" comes from the router's existing Alpaca eligibility test, not
    a new list.
- `analyze.py`, right beside the E16 data-quality screen (`:1103`): call it
  with the scan's `as_of`; on an issue log `"%s: skipping new-signal scan --
  stale daily frame: %s"`, set `stats["stale_frame"] = True`, return as the
  quality screen does.
- Config, hot-reloadable (`swingbot/config.py` schema): `STALE_FRAME_GUARD`
  = `on` | `log` (log = count and log, never skip), default `on`.
- Telemetry: the scan telemetry row (`telemetry.py`) gains `stale_frames`
  (sorted ticker list) and `stale_frame_rate` (stale / tickers analysed).
  Distinct from the existing `stale_symbols` (quotes).
- Ops notice (`ops_watch.py`, same pattern as `provider_verdict` `:88`): alert
  once when `stale_frame_rate > STALE_FRAME_ALERT_PCT/100` (default 10) on two
  consecutive scan rows; recover once when a row is back under it. The notice
  names the first 10 tickers.
- `fetch._warn_if_stale` stays (it says *why*: the window fetch missed).

### 2. Freshness by data date, not only mtime

- `data_refresh.is_stale`: also True when the cached daily file's last bar is
  older than `expected` (same definition and US/non-US tolerance as § 1) and
  the file's mtime is older than `EMPTY_REPLY_RETRY_MINUTES` (default 30).
  The mtime touch on an empty reply stays, but now only throttles retries to
  once per 30 min instead of hiding the gap for the whole refresh window.
- The scan's legacy cache gate (`fetch.py:669-691`): a file inside
  `SCAN_CACHE_MAX_AGE_HOURS` whose last bar fails the same date test is
  treated as cold.
- Reading the last bar must not load the whole CSV on every check (tail read
  or existing metadata -- builder's call). Hourly files: daily rule only,
  unless the builder confirms they carry RTH-only bars (then the expected bar
  is the last completed RTH hour); say which in Results.

### 3. Trigger distance and near-close at the live price

- `_build_quality_inputs(...)` takes `current_price` (the scan's, as built at
  `analyze.py:1073`) and computes `trigger_distance_pct` from it. The
  bar-close distance rides along as `trigger_distance_bar_pct`, popped before
  `score_plan()` like `confidence_level` (`analyze.py:339-343`), and stored
  on the plan beside its quality components (additive optional field: follow
  `docs/claude/schema-evolution.md`).
- The confidence factor (`factors.factor_trigger_distance`) reads the same
  live-price value (one number, one meaning).
- `_check_near_close(...)` takes `current_price` instead of the frame close.
- If `rebuild.py` re-scores a plan at the alert-time price, it uses that
  price for the trigger distance (builder checks; if it does not re-score,
  nothing changes there).
- Backtests and replay are unaffected by construction: there the scan price
  is the bar close, so both distances are equal. A test pins that.

## Tests

- `stale_frame_issue`: fresh frame; one session behind (stale, US); across a
  weekend and an NYSE holiday (not stale); non-US within and beyond the
  3-session tolerance; empty/short frame defers to `data_quality_issues`.
- Scan: a stale ticker is skipped for new signals but its open trade is still
  monitored; `STALE_FRAME_GUARD=log` logs and does not skip; telemetry carries
  `stale_frames`/`stale_frame_rate`.
- Ops: alert on two consecutive breaching rows, not one; one recover; none
  for old rows without the field.
- `is_stale`: touched-but-old file is stale after 30 min, not before; a
  current file is not stale.
- Legacy cache gate: touched-but-old file is cold.
- Quality: live price differs from close -> `trigger_distance_pct` uses live,
  `trigger_distance_bar_pct` uses close; no live price -> both equal; stored
  field present on the plan; near-close fires on the live price.
- Replay parity: with scan price == bar close, scores are byte-identical to
  before.

## Rollout

Deploy with `STALE_FRAME_GUARD=on`. If the first sessions show false skips,
set `log` via `env_set.py` (mirror-prod) and fix the tolerance.

## Results (to fill after a week live)

- Stale skips per day and which tickers; any false skip found.
- Share of plans whose quality band differs between `trigger_distance_pct`
  and `trigger_distance_bar_pct`, and the score shift distribution.

## Left to the builder

Where `expected` lives (shared helper), the tail-read mechanism, the exact
telemetry/ops field plumbing, and the hourly-file RTH check in § 2.
