# v271 — Plan data freshness: no plan on old daily bars, score at the plan's own price (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-11-v271-plan-data-freshness-design.md](../specs/2026-12-11-v271-plan-data-freshness-design.md)
**Brief:** `.superpowers/briefs/2026-12-11-v271-plan-data-freshness.md` (written before the spec's last revision: the spec's "Code brief corrections" and its § 3 win)

## Goal

**Why.** The partner asked (2026-12-11) whether every trade plan is issued on
the right data. Reading the code found three gaps where a plan can be built or
scored on old data and nothing says so. First, the live scan uses a daily
frame of any age for new signals: on a delta-crawl window miss the cached
frame is served "with no age limit" (`fetch._warn_if_stale` only logs), and
the E16 data-quality screen never checks whether the last bar is recent.
Telemetry already counts such frames (`stale_symbols`), but nothing acts on
the count. Second, the hourly refresher touches a daily file's mtime when the
provider sends back nothing, so the file looks fresh to every mtime-only check
(`data_refresh.is_stale` and the scan's legacy cache gate). Third, the plan's
quality score and its "x% from trigger" line measure distance from the
frame's last close, while the plan itself is built at the scan's live price.

**What changes.** On the live scan, a ticker whose daily frame misses a
session it should contain is skipped for new signals. Its open trades are
still monitored. The scan's telemetry row lists the stale tickers and the
ones skipped, and an ops-channel notice fires when more than
`STALE_FRAME_ALERT_PCT` % of the universe is stale on two scans in a row.
The refresher no longer treats an empty reply as proof that a daily file is
fresh: a file missing a session is retried after 30 minutes, and after three
empty replies in a row it backs off to the normal daily cadence. The quality
score, the "from trigger" line and the near-close warning use the price the
plan is built at. The bar-close distance is stored on the plan beside it
(`trigger_distance_bar_pct`).

**How.** One helper module, `swingbot/core/marketdata/freshness_dates.py`,
holds the only definition of "stale": the expected session is the last NYSE
session strictly before the New York date of `as_of`. A US-listed frame is
stale when its last bar is older than that session. Any other frame gets a
3-session tolerance. Telemetry, the crawl warning, the scan guard and the
refresher all call it, so they cannot disagree. The guard runs only when
`_scan_one` gets a `now`, which only the live lane passes. Replay, outlook,
backtest and the extra-candidate lane therefore never read the wall clock and
never skip. Three switches, `STALE_FRAME_GUARD` (`on`/`log`/`off`),
`FRESHNESS_BY_DATE` (`on`/`off`) and `EMPTY_REPLY_RETRY_MINUTES`, are
hot-reloaded and give a rollback without a redeploy.

**What it leaves alone.** There is no refetch inside the scan, and open-trade
monitoring keeps its place before the screens. Replay, outlook and backtest
results are unchanged, and so are the requote price choice and the live quote
providers. Weekly, monthly and hourly files keep today's mtime rule. The admin
watchlist never reads a file tail and never fetches. The confidence level and
the posting gate are untouched: the quality score never fed them
(`analyze.py:1239`).

**How we know it worked.** The unit tests pin weekends, NYSE holidays, the
after-close tolerance, non-US tolerance, tz-aware indexes and truncation
invariance. Further tests pin the guard (lane, mode and monitoring), the ops
verdict truth table, the refresher's date rule and backoff, and § 3's
byte-identity when no price is given. After a week live, the spec's Results
section is filled in: stale skips per day, false skips, refresher calls spent,
and the distribution of `trigger_distance_pct - trigger_distance_bar_pct`.

## Architecture

- **`swingbot/core/marketdata/freshness_dates.py`** (new, V271-2): pure date
  functions over the frozen NYSE calendar (`session.nyse_calendar()`). It
  takes `as_of` as a `date` (already a New York market date) or an aware
  `datetime` (converted with `session.market_today`). The module never reads
  the wall clock. The name avoids `swingbot/core/planning/freshness.py`
  (quote freshness), which is unrelated.
- **Live scan guard** (V271-4): `_scan_one` folds its liquidity screen,
  E16 data-quality screen and the new stale-frame screen into one helper
  `_skip_new_signals`. That replaces two inline `if`s with one, so
  `_scan_one`'s complexity goes down. `scan_run` gains `_stale_skipped`,
  read inside the telemetry row literal, so `_sync_run_scan` gains no branch.
- **Telemetry + ops** (V271-3, V271-5): `provider_health` adds
  `stale_frame_tickers`; the row gains `stale_skipped`. `ops_watch` gets
  `stale_frame_verdict` and `check_stale_frames`, which mirror the provider
  alert. The alert flag lives in the scan heartbeat doc under
  `stale_frame_alert_active`. `loops._session_scan_tick` calls the check on
  the line **before** `await ops_watch.check_provider_health()`, because
  `test_book_status_latch` pins the line after it.
- **Refresher** (V271-6, V271-7): `is_stale(..., *, as_of=None,
  date_check=False)` reads one CSV tail line (seek from the end) for daily
  files only. `_record` keeps an `empty_replies` counter per pair.
- **§ 3** (V271-8, V271-9): `analyze._price_or_close(price, df)` is the one
  fallback rule (finite and > 0, else the frame close). `attach_plan_v2` and
  `_check_near_close` get an optional price. `scan_run._attach_item_plan`
  passes `item.scan_price` from the merge loop and the rebuild price from
  `_rebuild_item`. Replay (`qualify._attach_plan`) passes none.
- **Tech stack:** Python 3.11, pandas, pytest. No new dependency, no
  migration: `trigger_distance_bar_pct` is an additive key in the plan
  document, dropped when None.

## Global Constraints

- **Clock:** the guard uses only `now` passed by the live lane
  (`scan_run._AnalysisCtx.scan_now`, aware UTC). `now=None` means guard off,
  never `datetime.now()`. The refresher and the legacy cache gate run live and
  may use `datetime.now(timezone.utc)` when `as_of` is None. Nothing uses
  `date.today()`.
- **tz:** never `.date()` a tz-aware index. Convert it to `America/New_York`
  first (`freshness_dates.bar_date`).
- **Definitions (spec § 0, verbatim values):** expected = last NYSE session
  strictly before `as_of`'s New York date. US-listed
  (`providers.base.is_alpaca_eligible`) means stale when
  `last_bar_date < expected`. Other tickers are stale when the last bar is more
  than **3** NYSE sessions before `expected`. Outside the frozen calendar,
  nothing is stale.
- **Config keys** (`swingbot/config.py` schema, section "Data Sources",
  hot-reloaded; read `config.<ATTR>` at call time): `STALE_FRAME_GUARD`
  select `on`/`log`/`off` default `on`; `STALE_FRAME_ALERT_PCT` number default
  `10`; `FRESHNESS_BY_DATE` select `on`/`off` default `on`;
  `EMPTY_REPLY_RETRY_MINUTES` number default `30`. Each is documented in
  `.env.example`.
- **Tests run with both switches off:** `tests/conftest.py::_pin_dotenv_settings`
  pins `STALE_FRAME_GUARD="off"` and `FRESHNESS_BY_DATE="off"` for every test
  (V271-1). The guard and refresher tests switch them on with
  `monkeypatch.setattr`.
- **Telemetry types:** `stale_symbols` stays `int | None`. New keys are
  `stale_frame_tickers: list[str]` (sorted) and `stale_skipped: list[str]`
  (sorted, empty in `log`/`off`).
- **Kill switch:** a stale skip never sets `data_quality_failed`.
- **Golden:** `tests/fixtures/scanning/v245_scan_one_golden.json` is not
  regenerated. `stale_frame` is set on the stats dict only when the guard
  fires.
- **Complexity < 15** for every new or changed function
  (`python scripts/dev/complexity_gate.py`). `_scan_one` (E35) and
  `_sync_run_scan` (F90) must not get worse. Additions go in helpers.
- **Verification:** each task runs `python scripts/dev/testrun.py file <test>`
  on its own test files and the existing files it touches. No task runs the full
  suite; CI does.
- **Commits:** one scoped single-line commit per task in the plan's worktree
  (`.claude/worktrees/v271-plan-data-freshness`), author
  `caominhgiahuy@gmail.com`.

## Review Focus

1. **A tz-aware UTC-midnight daily index** (a provider frame stamped
   `2026-01-16 00:00+00:00`, which is the 15th in New York). It must read
   the New York date and must not be called fresh or stale on the UTC date.
   Owned by V271-2.
2. **A scan on a weekend, an NYSE holiday, or after the close before the
   day's bar exists.** No healthy ticker is stale. Owned by V271-2 (helper)
   and V271-4 (guard with a Saturday `now`).
3. **Non-US and non-equity tickers** (`SAP.DE`, `EURUSD=X`, `GC=F`) whose
   own holidays differ. They are not stale within 3 sessions and are stale
   beyond. Owned by V271-2 and V271-3 (telemetry counts them by the same rule).
4. **A broken CSV tail** (header only, a trailing blank line, an unparsable
   date). `is_stale` never raises and falls back to the mtime rule. Owned by
   V271-6.
5. **A live price of NaN, 0 or negative.** The score and near-close fall back
   to the frame close and never divide by zero. Owned by V271-8 and V271-9.

## Parallelisation

At most 2 implementers at once (session rule). Pairs need disjoint files and
no contract dependency.

- **{V271-1, V271-2} first, in parallel:** config keys and the conftest pin
  (`tests/conftest.py`, `swingbot/config.py`, `.env.example`) vs the new
  helper module. They share no files and neither has a contract dependency.
- **{V271-3, V271-4}:** both need V271-2 (`freshness_dates.stale_dates`).
  V271-4 also needs V271-1, because the guard reads `config.STALE_FRAME_GUARD`
  and the other scan tests depend on the conftest pin. Their files are
  disjoint: telemetry.py/fetch.py vs analyze.py/scan_run.py.
- **{V271-5, V271-6}:** V271-5 needs V271-1 (`STALE_FRAME_ALERT_PCT`) and
  V271-3 (the `stale_frame_tickers` row field). V271-6 needs V271-1 and
  V271-2, and runs after V271-3 because both edit `fetch.py`. Their files
  are disjoint.
- **{V271-7, V271-8}:** V271-7 needs V271-6 (same file `data_refresh.py`,
  `_tail_bar_date`). V271-8 runs after V271-4, because both edit `analyze.py`
  and `scan_run.py`. Their files are disjoint (data_refresh vs
  analyze/scan_run/planning).
- **V271-9** needs V271-8: same file `analyze.py`, and it consumes
  `_price_or_close`.
- **V271-10** (docs) runs last, after every behaviour it documents is merged.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-11-v271-plan-data-freshness_1-detection.md` | V271-1..V271-5 | Config keys and test pin, the shared helper, telemetry, the live scan guard, the ops notice |
| 2 | `2026-12-11-v271-plan-data-freshness_2-refresh-and-price.md` | V271-6..V271-10 | Refresher date rule and backoff, trigger distance and near-close at the plan's price, docs |

## Handoff

- 2026-12-11, plan writer (author's calls, check in review):
  - § 2 backoff escalates to `REFRESH_HOURS["daily"]` (12 h), not
    `FAILED_RETRY_HOURS`: that constant is 0.5 h, the same as the 30-minute
    retry, so the literal reading would not back off at all (V271-6).
  - `empty_replies` counts only empty replies on a date-stale daily file. An
    empty weekend reply on a current file resets it (V271-7).
  - Both selects fall back to `"on"` on a typo (`_MODE_FALLBACK`), and the
    test-session pin also sets `FRESHNESS_BY_DATE="off"` (V271-1).
  - The rebuild path scores at the rebuild price (`price.price`). The merge
    loop scores at `item.scan_price` (V271-8).
  - The guard ignores bars dated after `as_of` (the truncation test).

## Task ledger

Paths: `FD` = `swingbot/core/marketdata/freshness_dates.py`, `AN` = `swingbot/core/scanning/analyze.py`,
`SR` = `swingbot/core/scanning/scan_run.py`, `DR` = `swingbot/core/marketdata/data_refresh.py`,
`OW` = `swingbot/commands/scanning/ops_watch.py`.

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V271-1 | Config keys and the test-session pin | 1 | sonnet | M `swingbot/config.py`, M `.env.example`, M `tests/conftest.py`, C `tests/test_config_v271_keys.py` | `config.STALE_FRAME_GUARD: str` (`"on"`/`"log"`/`"off"`), `config.STALE_FRAME_ALERT_PCT: int`, `config.FRESHNESS_BY_DATE: str` (`"on"`/`"off"`), `config.EMPTY_REPLY_RETRY_MINUTES: int`; tests run with both selects `"off"` |
| V271-2 | Shared staleness helper (`freshness_dates`) | 1 | opus | C `FD`, C `tests/marketdata/test_freshness_dates.py` | `NON_US_TOLERANCE_SESSIONS = 3`; `as_of_date(as_of: date \| datetime) -> date`; `expected_session(as_of: date \| datetime) -> date \| None`; `bar_date(ts: pd.Timestamp) -> date`; `last_bar_date(df) -> date \| None` (None for None/empty/non-DatetimeIndex); `date_is_stale(last: date, as_of, *, us_listed: bool) -> bool`; `frame_is_stale(df, as_of, *, us_listed: bool) -> bool`; `stale_dates(ticker: str, df, as_of) -> tuple[date, date] \| None` ((last, expected) when stale; us_listed from `is_alpaca_eligible(ticker)`) |
| V271-3 | Telemetry and the crawl warning on the shared helper | 1 | sonnet | M `swingbot/core/scanning/telemetry.py`, M `swingbot/core/scanning/fetch.py`, M `tests/scanning/test_provider_health.py`, C `tests/scanning/test_stale_crawl_warning.py` | `telemetry.provider_health(...)` row gains `"stale_frame_tickers": list[str]` (sorted; `[]` when the calendar cannot say); `stale_symbols` = its length or None; `telemetry._previous_session`/`_last_bar_date`/`_is_stale`/`_stale_count` and `fetch._previous_session` removed |
| V271-4 | Stale frame guard on the live scan lane | 1 | opus | M `AN`, M `SR`, C `tests/scanning/test_stale_frame_guard.py` | `analyze._stale_frame(ticker, df, now) -> tuple[date, date] \| None` (None when `now` is None or mode `off`); `analyze._skip_new_signals(ticker, df, horizons_to_scan, progress, stats, now) -> bool`; per-ticker stats key `"stale_frame": True` only when skipped; `scan_run._stale_skipped(tickers: list, per_ticker_results: list) -> list[str]`; telemetry row key `"stale_skipped"` |
| V271-5 | Stale-frame ops notice | 1 | sonnet | M `OW`, M `swingbot/commands/scanning/runstate.py`, M `swingbot/commands/scanning/notices.py`, M `swingbot/commands/scanning/loops.py`, M `tests/scanning/test_ops_watch.py`, M `tests/commands/test_presence_off_loop.py`, M `tests/infra/test_silent_alerts_channel.py` | `ops_watch.stale_frame_verdict(rows: list[dict], *, pct: float, alert_active: bool) -> str \| None`; `async ops_watch.check_stale_frames(rows: list[dict] \| None = None) -> str \| None`; `runstate.get_stale_frame_alert_active() -> bool` / `set_stale_frame_alert_active(active: bool) -> None` (heartbeat key `stale_frame_alert_active`); `notices.stale_frames_embed(row: dict, pct: float)`, `notices.stale_frames_recovered_embed(row: dict)` |
| V271-6 | `is_stale` date check for daily files, and its callers | 2 | opus | M `DR`, M `swingbot/core/scanning/fetch.py`, C `tests/marketdata/test_data_refresh_date_check.py`, C `tests/scanning/test_stale_cache_gate.py` | `data_refresh.is_stale(symbol, timeframe, base_dir=DATA_DIR, max_age_hours=None, state=None, *, as_of=None, date_check=False) -> bool`; `data_refresh._tail_bar_date(path: str) -> date \| None`; `data_refresh._date_stale(symbol: str, path: str, state: dict \| None, as_of) -> bool`; `data_refresh._date_retry_hours(state: dict \| None, symbol: str) -> float`; `EMPTY_REPLY_BACKOFF_AFTER = 3`; state field `empty_replies` read here |
| V271-7 | Empty-reply backoff counter in the refresh state | 2 | sonnet | M `DR`, C `tests/marketdata/test_data_refresh_backoff.py` | `data_refresh._note_empty_reply(rec: dict, symbol: str, tf: str, r: dict, base_dir: str) -> None` (writes `rec["empty_replies"]`) |
| V271-8 | Trigger distance at the plan's own price | 2 | opus | M `AN`, M `SR`, M `swingbot/core/planning/params.py`, M `swingbot/core/planning/plan_types.py`, M `tests/scanning/test_engine_v2_plans.py`, C `tests/scanning/test_trigger_distance_price.py` | `analyze._price_or_close(price: float \| None, df) -> float`; `_build_quality_inputs(..., price=None)` always returns `"trigger_distance_bar_pct"`; `attach_plan_v2(..., price=None)`; `scan_run._attach_item_plan(..., price=None)`; `TradePlanV2.trigger_distance_bar_pct: float \| None = None` (in `_OMIT_WHEN_NONE`) |
| V271-9 | Near-close warning at the plan's own price | 2 | sonnet | M `AN`, M `tests/scanning/test_engine_v2_plans.py`, C `tests/scanning/test_near_close_price.py` | `analyze._check_near_close(ticker: str, df, current_price: float \| None = None) -> list` |
| V271-10 | Known-traps entry and Codex mirror | 2 | haiku | M `docs/claude/known-traps.md`, M `AGENTS.md` | - |

## Context refs

```text
V271-1 | part: 1 | code: swingbot/config.py::Field, swingbot/config.py::_MODE_VALUES, swingbot/config.py::_MODE_FALLBACK, .env.example, tests/conftest.py::_pin_dotenv_settings, tests/test_config_v209_keys.py, +tests/test_config_v271_keys.py | spec: 1. Stale frame guard (live scan lane only); 2. Freshness by data date in the hourly refresh (daily files only); Tests; Rollout | needs: -
V271-2 | part: 1 | code: +swingbot/core/marketdata/freshness_dates.py, +tests/marketdata/test_freshness_dates.py, swingbot/core/scanning/telemetry.py::_previous_session, swingbot/core/scanning/telemetry.py::_last_bar_date, swingbot/core/market/session.py::market_today, swingbot/core/market/session.py::nyse_calendar, swingbot/core/marketdata/providers/base.py::is_alpaca_eligible | spec: 0. One staleness helper; Anti-goals (a failure even if it runs); Tests | needs: -
V271-3 | part: 1 | code: swingbot/core/scanning/telemetry.py::provider_health, swingbot/core/scanning/telemetry.py::_stale_count, swingbot/core/scanning/fetch.py::_delta_chunk, swingbot/core/scanning/fetch.py::_warn_if_stale, tests/scanning/test_provider_health.py, +tests/scanning/test_stale_crawl_warning.py | spec: 0. One staleness helper; 1. Stale frame guard (live scan lane only) | needs: V271-2
V271-4 | part: 1 | code: swingbot/core/scanning/analyze.py::_scan_one, swingbot/core/scanning/analyze.py::+_stale_frame, swingbot/core/scanning/analyze.py::+_skip_new_signals, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::+_stale_skipped, tests/scanning/test_engine_v2_plans.py, +tests/scanning/test_stale_frame_guard.py | spec: 1. Stale frame guard (live scan lane only); Non-goals; Anti-goals (a failure even if it runs); Tests | needs: V271-1, V271-2
V271-5 | part: 1 | code: swingbot/commands/scanning/ops_watch.py::provider_verdict, swingbot/commands/scanning/ops_watch.py::_provider_check, swingbot/commands/scanning/ops_watch.py::+stale_frame_verdict, swingbot/commands/scanning/ops_watch.py::+check_stale_frames, swingbot/commands/scanning/runstate.py::set_provider_alert_active, swingbot/commands/scanning/notices.py::provider_degraded_embed, swingbot/commands/scanning/loops.py::_session_scan_tick, tests/scanning/test_ops_watch.py, tests/commands/test_presence_off_loop.py, tests/infra/test_silent_alerts_channel.py, tests/commands/test_book_status_latch.py | spec: 1. Stale frame guard (live scan lane only); Tests | needs: V271-1, V271-3
V271-6 | part: 2 | code: swingbot/core/marketdata/data_refresh.py::is_stale, swingbot/core/marketdata/data_refresh.py::refresh_symbol, swingbot/core/marketdata/data_refresh.py::_due_pairs, swingbot/core/marketdata/data_refresh.py::+_tail_bar_date, swingbot/core/marketdata/data_refresh.py::+_date_stale, swingbot/core/scanning/fetch.py::_load_cached_daily, swingbot/admin/watchlist_rows.py, tests/marketdata/test_data_refresh.py, +tests/marketdata/test_data_refresh_date_check.py, +tests/scanning/test_stale_cache_gate.py | spec: 2. Freshness by data date in the hourly refresh (daily files only); Anti-goals (a failure even if it runs); Tests | needs: V271-1, V271-2
V271-7 | part: 2 | code: swingbot/core/marketdata/data_refresh.py::_record, swingbot/core/marketdata/data_refresh.py::_apply_incremental, swingbot/core/marketdata/data_refresh.py::+_note_empty_reply, +tests/marketdata/test_data_refresh_backoff.py | spec: 2. Freshness by data date in the hourly refresh (daily files only); Tests | needs: V271-6
V271-8 | part: 2 | code: swingbot/core/scanning/analyze.py::_build_quality_inputs, swingbot/core/scanning/analyze.py::attach_plan_v2, swingbot/core/scanning/analyze.py::+_price_or_close, swingbot/core/scanning/scan_run.py::_attach_item_plan, swingbot/core/scanning/scan_run.py::_rebuild_item, swingbot/core/planning/params.py::_apply_quality, swingbot/core/planning/plan_types.py::TradePlanV2, swingbot/core/scanning/qualify.py::_attach_plan, tests/scanning/test_engine_v2_plans.py, +tests/scanning/test_trigger_distance_price.py | spec: 3. Trigger distance and near-close at the plan's own price; Tests | needs: V271-4
V271-9 | part: 2 | code: swingbot/core/scanning/analyze.py::_check_near_close, swingbot/core/scanning/analyze.py::_live_monitor_scan, swingbot/core/scanning/analyze.py::monitor_open_only, swingbot/core/scanning/engine.py, tests/scanning/test_engine_v2_plans.py, +tests/scanning/test_near_close_price.py | spec: 3. Trigger distance and near-close at the plan's own price; Tests | needs: V271-8
V271-10 | part: 2 | code: docs/claude/known-traps.md, AGENTS.md, tests/hooks/test_codex_mirror.py | spec: Rollout; 0. One staleness helper | needs: V271-4, V271-6, V271-8
```
