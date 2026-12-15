# v271 — Plan data freshness: no plan on old daily bars, score at the plan's own price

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
   (`daily_delta.py` docstring); `fetch._warn_if_stale` (`fetch.py:596-608`)
   only logs. `universe.data_quality_issues` (`universe.py:270`) checks frozen
   feeds, split jumps, non-positive prices and calendar holes, never whether
   the last bar is recent. Scan telemetry already *counts* such frames
   (`stale_symbols`, `telemetry.py:97-157`, shown in the admin provider-health
   panel and `ops_health.py:43`) but nothing acts on it.
2. **An empty provider reply makes the legacy cache look fresh.**
   `data_refresh._apply_incremental` (`data_refresh.py:296-311`) touches the
   file's mtime when the reply is empty; `is_stale` (`:132`) and the scan's
   legacy cache gate (`fetch.py:669-691`) judge freshness by mtime alone.
3. **The plan's quality score measures trigger distance from the frame's
   last close** (`analyze.py:317,336`) -- the 16-min-delayed forming SIP bar
   in session, yesterday's close before the open -- while the plan's own
   entry/stop/target use the scan's live price (`analyze.py:1074`). That score
   (`quality.score_plan`) is shown on the alert (`q72 -- 1.2% from trigger`,
   `alerts.py:171`) and ranks alerts when no follow score exists
   (`alerts.py:103-106`); it does **not** feed the confidence level or the
   posting gate (`score_confidence` at `analyze.py:1239` is not given
   `trigger_distance_pct`; `confidence.py:606` is the legacy scorer's own,
   separate quality score; `recap.py:75-78`). `_check_near_close`
   (`analyze.py:662`) also uses the frame close.

Overnight prints in daily bars and the pre-04:00 after-hours quote are **not**
here: v266 and v267 own them (planned, unimplemented).

## Goals

- No new signal on the live scan from a daily frame that misses a session it
  should contain (one-session tolerance, below); the ticker is skipped for that
  scan and an ops notice fires when many are.
- The hourly refresh no longer treats an empty reply as proof of freshness for
  daily files.
- The plan's quality score, its "from trigger" line and the near-close
  warning are measured at the same price the plan is built on; the bar-close
  distance is stored beside it so the change stays measurable.

## Non-goals

- No refetch inside the scan for a stale ticker (partner rejected it,
  2026-12-11: extra fetches land exactly when a provider is struggling).
- No change to which plans post from § 3: the score it changes does not gate
  posting (Why 3).
- No change to open-trade monitoring of a stale ticker (the monitor runs
  before the data-quality screen, `analyze.py:1077` vs `:1103`; keep that
  order).
- No change to replay, outlook or backtest behaviour, v266/v267 scope, the
  requote/rebuild price choice (`freshness.py`; `rebuild.py` has no scoring
  code, so nothing to change there), or the live quote providers.
- Weekly, monthly and hourly cache files keep today's mtime-only rule.

## Anti-goals (a failure even if it runs)

- A weekend, NYSE holiday or a non-US exchange's own holiday marks a healthy
  ticker stale.
- The guard reads the wall clock on a replay/outlook/backtest path and skips
  every historical frame.
- A permanently old ticker (delisted, halted, frozen alias) is refetched every
  few minutes forever.
- An admin page view triggers network fetches because of the date rule.

## Approaches considered

1. **Age check at scan time, skip + alert (chosen by partner, 2026-12-11).**
2. Same plus one immediate refetch per stale ticker (rejected: adds load when
   a provider is already failing).
3. Alert only, keep issuing plans (rejected: a plan on old levels is the error
   this spec exists to stop).

Trigger distance (partner, 2026-12-11): **score at the live price, store the
bar-close distance beside it.** (The panel's first reading that this score
gates posting was wrong -- the code brief showed it does not -- and the
partner re-confirmed the switch on the corrected facts.)

## What changes

### 0. One staleness helper

`telemetry.py` already has the right definition: `_previous_session` and the
tz-aware `_last_bar_date` (New York date, `telemetry.py:97-127`). Move them to
one shared helper in `swingbot/core/marketdata/` (e.g. `freshness_dates.py`):
`expected_session(as_of) -> date | None` and `last_bar_date(df) -> date | None`,
plus `frame_is_stale(df, as_of, *, us_listed) -> bool`. Telemetry
`stale_symbols`, `fetch._warn_if_stale` (`fetch.py:596`), the § 1 guard and the
§ 2 date test all call it, so they can never disagree. `benchmarks.py:55`'s
copy may move too (builder's call). Never `.date()` a tz-aware index directly.

- `expected` = the last NYSE session strictly before `as_of`'s New York date.
  This deliberately tolerates a frame missing the session that closed earlier
  the same day (after-close or weekend scans): the forming/just-closed bar is
  the delta crawl's in-memory bar, and false skips are the larger risk.
- US-listed (`providers/base.is_alpaca_eligible`): stale when
  `last_bar_date < expected`.
- Everything else (non-US listings, FX, spot metals): stale when
  `last_bar_date` is more than **3 NYSE sessions** before `expected` (own
  holidays differ; author's call).

### 1. Stale frame guard (live scan lane only)

- `_scan_one(..., now=None)` (`analyze.py:961`): the guard runs **only when
  `now` is given**; `now=None` means guard off, never `datetime.now()`. Only the
  live scan passes `now` (`scan_run.py:422`); replay (`scan_replay.py:299`),
  outlook (`outlook_run.py:114`), the extra-candidate lane (`analyze.py:1403`)
  and `scripts/perf/profile_analysis.py:136` pass none and are unaffected.
- Placement: right after the E16 data-quality screen (`analyze.py:1103`). On a
  stale frame: log `"%s: skipping new-signal scan -- stale daily frame (last
  bar %s, expected %s)"`, set `stats["stale_frame"] = True`, advance
  `progress.done` as the quality screen does (`:1107-1110`), return.
- Stale skips do **not** set `data_quality_failed`, so they do not feed the
  E47 `data_fail_frac` kill switch (`scan_run.py:934,1052-1058`); the § 1 ops
  notice is the one alarm for them (author's call: one alarm per cause).
- Telemetry: `stale_symbols` stays an int count (now from the shared helper);
  add `stale_frame_tickers` (sorted list) and `stale_skipped` (tickers the
  guard actually skipped; empty in `log`/`off`).
- Ops notice (`ops_watch.py`): a `stale_frame_verdict(rows, pct, alert_active)`
  beside `provider_verdict` (`:88`), reading the newest **two** telemetry rows
  (`telemetry.recent_scan_telemetry(2)`) and the alert flag stored the way the
  provider alert stores its own. Alert once when both rows have
  `stale_symbols / tickers > STALE_FRAME_ALERT_PCT/100`; recover once when
  the newest row is back under; rows without the field neither alert nor
  recover. The notice names up to 10 tickers from `stale_frame_tickers`.
- Config (all in the `swingbot/config.py` schema, hot-reloaded on SIGHUP):
  `STALE_FRAME_GUARD` = `on` | `log` | `off` (default `on`; `off` = no check), `STALE_FRAME_ALERT_PCT`
  (default 10).

### 2. Freshness by data date in the hourly refresh (daily files only)

- `data_refresh.is_stale(..., *, as_of=None, date_check=False)`: with
  `date_check=True` and timeframe `daily`, also True when the file's last bar
  is stale by § 0 (New York `as_of`, never `date.today()`) **and** the mtime is
  older than `EMPTY_REPLY_RETRY_MINUTES` (default 30).
- Backoff: consecutive empty replies on a date-stale file are counted in the
  existing per-pair state record; after 3, the retry interval escalates to
  the daily refresh window `REFRESH_HOURS["daily"]` (12 h; `FAILED_RETRY_HOURS`
  is 0.5 h and would not back off -- plan writer's call), reset by the first reply
  that adds rows. A permanently old ticker costs a few calls a day, not one
  per 30 min.
- Callers: the refresher loop (`data_refresh.py:260,395`) and the scan's
  legacy cache gate (`fetch.py:683-686`) pass `date_check=True`. The admin
  watchlist (`watchlist_rows.py:151`) keeps `date_check=False`: no tail read
  and no page-view refetch.
- Tail read: the last line of `market_data/daily/<SYM>.csv` only (a seek from
  the end), never a full CSV load. `daily_alpaca` frames are covered by the
  § 1 guard on the frame itself, not by `is_stale`.
- Config: `FRESHNESS_BY_DATE` = `on` | `off` (default `on`; `off` makes every
  caller behave as `date_check=False`) and `EMPTY_REPLY_RETRY_MINUTES`, both
  in the schema, hot-reloaded.

### 3. Trigger distance and near-close at the plan's own price

- "The plan's own price" is the scan's `current_price` (`analyze.py:1074`):
  the live quote, else the frame close. Scoring at exactly that price, with no
  separate quote-quality rule, keeps score and plan consistent and needs no
  source-label plumbing (labels never reach `_scan_one`; the brief, § 0).
  Guard: a non-finite or <= 0 price falls back to the frame close.
- `attach_plan_v2(..., price=None)` (`analyze.py:548`) forwards it to
  `_build_quality_inputs(..., price=None)`: `trigger_distance_pct` uses
  `price` when given, else the frame close (today's behaviour). The bar-close
  distance rides along as `trigger_distance_bar_pct`, popped where
  `confidence_level` is popped (`planning/params.py:176`) before
  `score_plan()`, and stored as an additive optional key in the serialized
  plan document (`plan_types.py:273-274`; `docs/claude/schema-evolution.md`;
  no column, absent on old plans).
- Callers: the live scan (`scan_run.py:520`) passes the item's
  `current_price`; the replay lane (`qualify.py:100`) passes none, so replay
  and backtest are unchanged. Existing calls without the argument stay
  byte-identical (`tests/scanning/test_engine_v2_plans.py:102,107,123,132`,
  `tests/tracking/test_log_trade_confidence_points.py:213`).
- The unified-confidence factor (`factors.factor_trigger_distance`) is not
  wired on the live path today (not passed at `analyze.py:1239`) and stays
  untouched.
- Lanes that are intentionally different: the FVG diagnostic
  (`backtesting/fvg_diagnostic.py:146,159`) keeps the bar close (backtest
  basis); the recap (`commands/scanning/recap.py:78-86,125`) recomputes a
  display distance at the live price.
- Near-close: `_check_near_close(ticker, df, current_price=None)`; None keeps
  the frame close. `_live_monitor_scan` (`analyze.py:795`) passes the scan's
  `current_price`; `monitor_open_only` (`analyze.py:1426`) passes its
  `live_price`. The facade re-export (`engine.py:25,44`) keeps working (the
  argument is optional); the test spy `_spy_check_near_close`
  (`test_engine_v2_plans.py:455`) gains the optional argument.

## Tests

- Helper: fresh frame; one session behind (stale, US); weekend and NYSE
  holiday (not stale); after-close same-day tolerance; non-US within and
  beyond 3 sessions; tz-aware UTC-midnight index gives the New York date.
- Truncation (no-lookahead): the verdict for a frame truncated at day D with
  `as_of` = D equals the verdict for the same frame with later bars appended
  and the same `as_of`.
- Guard: `now=None` never skips (replay/outlook lanes); a stale ticker with a
  `now` is skipped for new signals, its open trade still monitored,
  `progress.done` advances, `data_quality_failed` stays False; `log` mode
  logs and does not skip; telemetry carries `stale_symbols`/`stale_skipped`.
- Ops: no alert on one breaching row; alert on two; one recover; nothing for
  rows without the field.
- `is_stale`: touched-but-old daily file stale after 30 min, not before;
  current file not stale; weekly/monthly/hourly unchanged; backoff escalates
  after 3 empty replies and resets on rows; `date_check=False` and
  `FRESHNESS_BY_DATE=off` give today's behaviour; legacy gate treats a
  touched-but-old file as cold.
- § 3 pins: (a) `attach_plan_v2` with no price is byte-identical to today
  (key set at `test_engine_v2_plans.py:107` gains only
  `trigger_distance_bar_pct`); (b) a price equal to the close gives equal
  distances; (c) a live price gives `trigger_distance_pct` from it and
  `trigger_distance_bar_pct` from the close, stored on the plan; (d) NaN or
  <= 0 falls back to the close; (e) near-close with `current_price=None`
  equals today's output and fires on the live price when given; (f) the
  replay lane (`qualify.py`) output is unchanged.
- Fixtures: about 39 test files drive `_sync_run_scan` with old-dated
  `make_ohlcv` frames; the live lane passes `now`, so the guard would skip
  them all. A suite-level autouse fixture sets `STALE_FRAME_GUARD=off` for
  those tests (a third value, test-only use, also a production escape hatch),
  and the guard's own tests turn it on explicitly. The `_scan_one` golden
  (`tests/fixtures/scanning/v245_scan_one_golden.json`) stays unchanged:
  `stale_frame` is only set when the guard fires.

## Rollout

Deploy with `STALE_FRAME_GUARD=on`, `FRESHNESS_BY_DATE=on`. Rollback without a
redeploy: `STALE_FRAME_GUARD=log` and/or `FRESHNESS_BY_DATE=off` via
`env_set.py` (mirror-prod). § 3 changes nothing that posts (only the shown score
and the rank fallback), so it needs no switch.

## Results (to fill after a week live)

- Stale skips per day and which tickers; any false skip; ops notices fired.
- Refresher calls spent on date-stale files (backoff working).
- Known accepted cost (final review, 2026-12-11): the scan's legacy cache gate
  (`fetch._load_cached_daily`) has no state, so a date-stale aliased ticker,
  sector ETF or the regime benchmark is cold-fetched about every scan after
  30 min (was about half the time). Watch the cold-fetch count; pass the
  refresher state to that gate if it shows.
- § 3: distribution of `trigger_distance_pct - trigger_distance_bar_pct`
  and the share of plans whose quality band (A/B/C) moved.

## Left to the builder

The shared helper's module name, the state-record field for the empty-reply
count, how the ops alert flag is stored (mirror the provider alert), and
whether `benchmarks.py`'s copy moves.

## Panel review

staff-engineer and quant-engineer, 2026-12-11, on df2e23ca9.

- quant-engineer 1 / staff-engineer 2 (BLOCKING): guard's `as_of` undefined on
  replay/outlook, wall-clock fallback would skip everything -- applied (§ 1:
  guard only when `now` is given).
- quant-engineer 2 (BLOCKING): live-price scoring changes the alert gate --
  rejected: the code brief showed this score never reaches the confidence
  level (`analyze.py:1239`, `confidence.py:606` is a separate score); partner
  re-confirmed the switch on the corrected facts.
- quant-engineer 3 (BLOCKING): `_build_quality_inputs` is reached via
  `attach_plan_v2`, which has no live price; callers unnamed -- applied
  (§ 3 callers, default None, byte-identical pins).
- staff-engineer 1 / quant-engineer 4: `stale_symbols` already counts stale
  frames; three copies of previous-session logic; tz-unsafe `.date()` --
  applied (§ 0 one helper from telemetry's tz-aware code).
- quant-engineer 5: `expected` tolerates a just-closed missing session --
  applied (stated as intended, goal reworded).
- staff-engineer 3: permanent refetch of old tickers -- applied (§ 2 backoff).
- staff-engineer 4: admin watchlist `is_stale` cost -- applied
  (`date_check=False` there).
- staff-engineer 5 / quant-engineer 6: weekly/monthly/hourly, clock source,
  which cache -- applied (daily only, New York `as_of`, `market_data/daily`
  tail; `daily_alpaca` via § 1).
- staff-engineer 6: config schema for all settings -- applied.
- staff-engineer 7 / quant-engineer 10: ops two-row state, kill switch overlap,
  progress -- applied (§ 1).
- staff-engineer 8: rollback for § 2/§ 3 -- applied (`FRESHNESS_BY_DATE`; § 3
  changes nothing that posts).
- staff-engineer 9: `_check_near_close` callers and facade -- applied (§ 3).
- staff-engineer 10 / quant-engineer 8: pop location, fvg_diagnostic and recap
  lanes -- applied (§ 3).
- staff-engineer 11: plan field storage -- applied (document key, no column).
- staff-engineer 12: rebuild has no scoring -- applied (non-goals).
- quant-engineer 7: stale or bad live quote, divide-by-zero -- applied (usable
  live quote rule, None otherwise).
- quant-engineer 9: specific parity and truncation tests -- applied (Tests).

### Code brief corrections (2026-12-11)

- `stale_symbols` is an int, not a list -- applied (`stale_frame_tickers`).
- Quote source labels never reach `_scan_one` -- applied (score at the plan's
  own `current_price`, no label rule).
- Line drift: `current_price` is `analyze.py:1074`; "no age limit" is in
  `fetch._warn_if_stale`'s docstring (`fetch.py:603`); `data_refresh.py:260`
  is `refresh_symbol`, `:395` is `_due_pairs` -- noted; cite by symbol.
- `_scan_one` E(35) and `_sync_run_scan` F(90) are over the complexity limit:
  every addition goes into new helpers, neither function gets worse.
- Test blast radius of the guard on old-dated fixtures -- applied (Tests).
- The legacy cache gate calls `is_stale` without `state`, so the § 2 backoff
  (state-based) does not apply there; the gate only needs the date test.

## Close-out panel (2026-12-15, merge 72187bf4e)

No BLOCKING finding. staff-engineer and quant-engineer, advisories carried:

- staff-engineer: `refresh_symbol` date check also reaches the FX callers (`fx.py:317`, no `state`, so no backoff) -- carried, rare (3-session tolerance).
- staff-engineer: two ticker lists per scan row in the unbounded `data/scan_telemetry.jsonl` (`telemetry.py:130`, `scan_run.py:1516`) -- carried, watch file size.
- staff-engineer: kill switches missing from `docs/deploy/DEPLOY_HETZNER.md` -- carried; rollback is in known-traps and `.env.example`.
- quant-engineer: live scores trigger distance at the quote, replay/backtest at the frame close (`analyze.py:325-358`, `scan_replay.py:299-303`) -- accepted by design; `trigger_distance_bar_pct` keeps it measurable.
- quant-engineer: `_tail_bar_date` reads a tz-aware legacy tail as the previous NY day (`data_refresh.py:190-209`) -- carried, daily files are naive today.
- quant-engineer: halted US names re-fetched until backoff (`freshness_dates.py:70-83`) -- bounded, noted.

