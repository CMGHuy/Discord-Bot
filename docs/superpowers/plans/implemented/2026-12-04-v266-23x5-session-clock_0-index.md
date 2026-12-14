# v266 — One 23/5 session clock, RTH-only daily bars (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch, ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Brief:** `.superpowers/briefs/2026-12-04-v266-23x5-session-clock.md`
**Deadline:** the exchanges' first overnight session opens **Sunday 2026-12-06 21:00 New York**. Phase 1 (V266-1..V266-14) is the pre-launch set; the control measurement V266-10 must run before that instant.

## Goal

US equities gain a night session. From Sunday 2026-12-06, Nasdaq and other
venues trade 23 hours a day on weekdays: a day session 04:00-20:00 New York, a
one-hour maintenance pause, and a night session 21:00-04:00 whose trades carry
the next trading day's date. The bot knows only "regular / extended / closed"
and calls 20:00-04:00 closed. Two things then go wrong silently: the refresher
and the admin status run their closed cadence through a live market, and,
worse, overnight prints can leak into the daily bars that every level, signal
and backtest in this repo is measured on. A leaked bar moves levels, gets
persisted to `market_data/daily_alpaca`, and splits live from replay. There is
also a lookahead hole today: between 00:00 and 09:30 New York the scan can
see a next-day-dated partial bar of overnight prints.

Once this ships, `session.py` carries a second, additive clock: six phases
(`overnight`, `premarket`, `regular`, `afterhours`, `pause`, `closed`) from one
window table, a `trade_date`, and `is_market_live`, selected per call by
`SESSION_MODEL=23x5|rth`. Every existing helper keeps its exact meaning, so no
fill, stop or plan timing moves (that is v267). Daily bars stay RTH-only by
three locks: `completed_frame` drops every bar dated after the last completed
regular close; the writer persists bar D only after D's close plus
`SIP_DELAY`; and a new `rth_guard` rebuilds each new Alpaca daily bar from
30-minute bins (closing cross included) and asks, per field, whether prints
from outside its baseline window reached it: a field is held (the bar stays
out of the cache, counted on the refresher heartbeat) only when prints outside
04:00-20:00 (premarket too for the Open, after 20:00 for the Close) explain its
discrepancy; any other discrepancy (the official open and close, volume the
bins exclude) is logged as unexplained and counted, never held. A kill
switch, `RTH_BAR_SOURCE=rebuild`, makes the Alpaca provider build the daily
bars from the bins in today's measured basis (Open/High/Low RTH, Volume
04:00-20:00, the provider's Close when in range) under a new cache basis
`alpaca-rth`. Ops cadence,
the admin market status and the age hints then speak in phases.

What it leaves alone: plan activation, fills, stops, expiry, day-bucketing of
plan events, scan timing, the deferred callers listed in the spec § 2, the
v162 training store's `to_yf_daily`, and every `session_state` consumer the
spec does not name.

Success is measured on the VM, read-only: a control run of the guard over the
watchlist's Alpaca and yfinance daily bars before the launch (expected: nothing
held, the unexplained counts recorded as the baseline), and a run
over the first overnight-era dates after it, recording how Alpaca buckets
overnight prints. Any Alpaca mismatch then flips `RTH_BAR_SOURCE=rebuild`.

## Architecture

- **Clock** (V266-1, V266-2, V266-23): `swingbot/config.py` gains the two
  mode switches; `swingbot/core/market/session.py` gains `SESSION_WINDOWS`,
  the `PHASE_*` names, `session_model`, `session_phase`, `trade_date`,
  `is_market_live`. Nothing existing changes.
- **Persist rule and lookahead** (V266-3..V266-5): `SIP_DELAY` moves to
  `providers/base.py`; `daily_delta.last_persistable` turns an instant into
  the last persistable bar date via `session.last_regular_close`;
  `write_daily`/`delta_update`/`full_refetch` gain `now=`. `completed_frame`
  keeps only bars dated on or before the ET date of `last_regular_close(now)`;
  a scanning parity test pins it against a replay cut at D.
- **Provider and guard** (V266-6..V266-8, V266-12): the Alpaca provider drops
  non-trading-dated daily rows, judges print freshness with `is_market_live`,
  and serves all-session 30-minute bins (`halfhour_bins`, router wrapper).
  `swingbot/core/marketdata/rth_guard.py` holds the pure rebuild/compare
  rules and `screen_new_bars`; `write_daily` calls it for the `alpaca-all`
  basis before the lease, and `record_result` logs and counts mismatches.
- **Measurement** (V266-9, V266-10, V266-22): `scripts/ops/rth_guard_check.py`,
  checkpointed per ticker, imports only names that exist on the deployed
  image plus the pure guard module, so it runs on the VM before deploy.
- **Heartbeat counter** (V266-11): Alembic `v266_001` adds
  `refresher_heartbeat.rth_guard_mismatches`; the repository increments it
  from any container.
- **Kill switch** (V266-13, V266-13b, V266-14, V266-14b): `RTH_BAR_SOURCE=rebuild` makes
  `AlpacaProvider.daily_bars`/`daily_bars_between` build bars in the measured
  basis (`rth_guard.guard_bar`, Close by `close_in_range`) and tag
  `attrs["bar_basis"] = "alpaca-rth"`; `daily_delta` routes eligible symbols
  to basis `alpaca-rth`, cached under `market_data/daily_alpaca_rth/`.
- **Ops on phases** (V266-15..V266-19): 14 phase config keys,
  `admin_refresh` keyed on phases (unknown → closed values), the refresher
  loop, the admin market status (`phase`, `rth_guard_mismatches`), the
  frontend `MarketStatus.phase`, age-hint labels, and the System → Providers
  panel line.
- **Docs, release, after launch** (V266-20..V266-23).

## Global Constraints

- **Additive clock.** `session_state`, `is_tape_open`, `is_regular_session`, `is_nyse_regular_session`, `last_regular_close`, `session_date`, `market_today`, `is_quiet_hours` stay byte-identical; their existing tests stay unchanged and green. No existing caller switches to `trade_date` in this plan.
- **Phase table (New York, weekdays, `SESSION_MODEL=23x5`):** `overnight` 21:00→04:00, trade date = the next calendar day for 21:00-24:00 and today for 00:00-04:00, and the phase exists only when that trade date is a trading day; `premarket` 04:00→09:30; `regular` 09:30→`session_close(d)` (13:00 on early-close days); `afterhours` from the regular close to 20:00 (also 20:00 on early-close days); `pause` 20:00→21:00 only when today and the next calendar day are both trading days; everything else `closed` (weekends, holidays, Friday from 20:00, the evening before a holiday from 20:00, Sunday before 21:00). A trading day is `weekday < 5 and d not in NYSE_HOLIDAYS` (the rule `is_tape_open` uses). The week opens Sunday 21:00 (overnight dated Monday) and closes Friday 20:00.
- **`SESSION_MODEL=rth`:** `session_phase` never returns `overnight` or `pause`; 20:00-04:00 is `closed`; the map onto `session_state` is exact: `regular`→`regular`, `premarket`/`afterhours`→`extended`, `closed`→`closed`. `trade_date` is today in `premarket`/`regular`/`afterhours`, `None` otherwise.
- `session_model()` reads `config.SESSION_MODEL` **per call** (`getattr(config, "SESSION_MODEL", "23x5")`, unknown → `"23x5"`); same for `providers.base.rth_bar_source()` over `config.RTH_BAR_SOURCE` (unknown → `"provider"`). Never read at import time.
- Config: `SESSION_MODEL` select `["23x5", "rth"]` default `"23x5"`; `RTH_BAR_SOURCE` select `["provider", "rebuild"]` default `"provider"`; both in `_MODE_VALUES` and `_MODE_FALLBACK` (fallbacks `"23x5"`, `"provider"`), section `"Data Sources"`, `hot_reloadable=True`, `"v266"` in `help`, rows in `.env.example`.
- **Persist rule:** bar D is persisted only when `D <= last_persistable(now=now)` = the New York date of `session.last_regular_close(now - SIP_DELAY)`. With `today=` and no `now=`, the old rule holds (`D < today`). Every closed-bar cut inside `write_daily`, `_next_meta` and `_apply_delta` uses the same `last_persistable` date. `_with_forming` stays keyed on the calendar `today`.
- `SIP_DELAY = timedelta(minutes=16)` lives in `swingbot/core/marketdata/providers/base.py`; `alpaca_provider` imports it, so `alpaca_provider.SIP_DELAY` stays importable for `scripts/data/fetch_alpaca_history.py` and `scripts/data/alpaca_history/update.py`.
- **`completed_frame(df, now)`** keeps the leading rows whose date is `<=` the New York date of `session.last_regular_close(now)` and drops every trailing row after it (not just one). Independent of `SESSION_MODEL`.
- **Dating:** non-trading-dated daily rows are dropped in `AlpacaProvider.daily_bars` and `daily_bars_between` (and the rebuild path), **never** in `providers/base.to_yf_daily`, whose output stays byte-identical (v162 training store).
- **Guard rebuild (`window="rth"`):** bins stamped from 09:30 up to and including the bin stamped `session_close(day)` (the closing-cross bin); O = Open of the 09:30 bin; C = Open of the close-stamped bin (the cross print), else Close of the last earlier bin; H = max(High of the bins before the close bin, C); L = min(Low of those bins, C); V = sum of Volume over all included bins, close bin included. Other windows (`extended` also gives the guard's Volume baseline; the rest are measurement only): `extended` = bins stamped 04:00 ≤ t < 20:00 of `day`; `calendar` = 00:00 ≤ t < 24:00 of `day`; `trade_date` = from 20:00 of the previous calendar day to 20:00 of `day`; O first Open, H max, L min, C last Close, V sum.
- **Guard attribution (spec § 3 amended at b2c6642c):** `rth_guard.attribute_bar(provider, bins, day) -> (held, unexplained)`. A field is **held** only when prints from its `ATTRIBUTION_SPANS` window explain its discrepancy; any other discrepancy is **unexplained** (logged and counted, never held). Price tolerance `max(0.01, 0.0005 * abs(price))`; "explains a price" = some bin of the span has `Low - tol <= value <= High + tol`. Open: clean inside the 09:30 bin's Low-High, held when an overnight or premarket bin (20:00 the evening before to 09:30) explains it. High: clean within tolerance of the RTH high, held when above it and a bin of either span outside 04:00-20:00 reaches it: the trade date's night (20:00 the evening before to 04:00) or the day's own 20:00-24:00 (spec 3de27ff8: Alpaca's bucketing is unmeasured); Low mirrors. Close: clean inside the RTH Low-High (`close_in_range`), held when a bin after 20:00 of the day explains it. Volume: clean within 2 % of the 04:00-20:00 sum, held when the surplus exceeds `max(0.05 * that sum, 0.5 * the span's volume)` and that span's volume is at least the surplus, for one of the same two spans judged on its own. NaN is unexplained. Fields in order Open, High, Low, Close, Volume. `compare_bar` (exact) is measurement only. There is no `GUARD_WINDOW` and no `FIELD_WINDOWS`.
- **Guard placement:** `write_daily` screens only basis `alpaca-all`, after the persist-rule cut and **before** the lease; the 30-minute fetch runs outside the lease. A bar with a held field and every later bar of that write are not persisted (no hole in the cache); a failed fetch (`{}` or ticker missing) holds every new bar; `router.halfhour_bins` returning `None` (no active Alpaca provider) passes bars through unchecked. Bars older than `INTRADAY_DAYS` before `now` pass unchecked. Same adjustment both sides (`Adjustment.ALL`).
- Mismatch log line, verbatim shape: `rth_guard mismatch <ticker> <YYYY-MM-DD> <Field,Field>` at WARNING; the heartbeat counter increment is swallowed on failure (tag `marketdata.rth_guard.count`) and never blocks a write. Unexplained fields (`GuardResult.unexplained`) are logged at INFO as `rth_guard unexplained <ticker> <YYYY-MM-DD> <Field,Field>` and counted in a separate heartbeat column `rth_guard_unexplained` (controller decision, 2026-12-04), never held. A full or overlap-mismatch refetch that rewrites a cached bar inside `INTRADAY_DAYS` re-screens every rewritten bar whose values differ from the cache (unchanged bars are not); if any rewritten bar of a write is held (or unbinned, or the fetch failed), the whole cached frame stays for that write (all or nothing, never a mix of re-adjusted and unadjusted bars), logged as one `rth_guard mismatch ... (rewrite, cached bar kept)` line per held day plus `rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written`; held days are counted.
- **Kill switch:** basis name `alpaca-rth`, attrs key `bar_basis`, cache dir `market_data/daily_alpaca_rth/` (`data_store.ALPACA_RTH_DAILY_DIR`). A frame tagged `bar_basis="alpaca-rth"` is refused by the `alpaca-all` cache and an untagged one by the `alpaca-rth` cache (known-traps: never write a frame across caches). Default `provider`; `SESSION_MODEL` never touches bars. Rebuilt bars (spec § 3): Open, High, Low from the RTH bins, Volume from the 04:00-20:00 bins, Close = the provider's daily close when `close_in_range`, else the 16:00 bin's Open (`guard_bar`'s Close), flagged `close_approx`.
- **Ops phases:** the 14 new keys default to today's `EXTENDED` values for `premarket`/`afterhours`/`overnight` and to today's `CLOSED` values for `pause`; `stale_after_s` is `None` for `closed` and `pause`; an unknown phase returns the `closed` values; an unknown staleness `kind` still raises `ValueError`. The legacy `"extended"` key keeps working.
- `status_block` keeps `session` (old three values) and adds `phase`; `heartbeat` gains `rth_guard_mismatches` (int, `0` when the row or column is missing). Frontend fields are **optional** (`phase?`, `rth_guard_mismatches?`).
- Session callers not named by the spec stay on `session_state`: `commands/scanning/ops_watch.py`, `core/marketdata/yf_backoff.py`, `core/analytics/benchmark_view.py`, and the deferred list in spec § 2.
- Every function written or changed ends at cyclomatic complexity **< 15**; phases come from the `SESSION_WINDOWS` table, not `if/elif` ladders.
- Per-task verification is `python scripts/dev/testrun.py file <test>` (frontend: the spec file via the repo's frontend test command); **no task runs the full suite**. DB tests (V266-11) run after `/replicate-prod-db` in the shared `swing-db` container.
- Production: read-only work through `bash scripts/ops/ssh-hetzner.sh`; any change (deploy, VM `.env`) through the `mirror-prod` skill. Long runs checkpoint per ticker and skip finished tickers on restart.
- UI work is checked at mobile, tablet and desktop widths with Playwright (`docs/claude/ui-design.md`); after regex edits run `grep -P "\x08"` on touched files.
- Every task ends with its own scoped commit on the worktree branch; no task edits the plan.

## Parallelisation

At most 2 implementers at once (session rule). Disjoint files and no contract
dependency may run together; every sequential edge below names its reason.

- **Pre-launch order (urgency):** V266-1 → V266-2 → … → V266-14 is the
  recommended order; V266-10 runs before 2026-12-06 21:00 ET.
- V266-1 → V266-2: `session_model` reads the `SESSION_MODEL` field (contract) and the tests set it.
- V266-3 is independent of V266-1/2 (uses the existing `last_regular_close`). V266-3 → V266-6: both edit `alpaca_provider.py` (file).
- V266-4 is independent (`strategy_pass.py` only). V266-4 → V266-5: the parity test pins the new predicate (contract).
- V266-6 needs V266-2 (`is_market_live`) and V266-3 (file).
- V266-7 is independent (new file, existing session names only). V266-7b needs V266-7 (same file `rth_guard.py`).
- V266-8 needs V266-6 (same file `alpaca_provider.py`). V266-8b needs V266-7b (`attribute_bar`, same file) and V266-8 (`router.halfhour_bins`).
- V266-9 needs V266-7 and V266-7b (rebuild, bucketing, `attribute_bar`). V266-10 needs V266-9b and changes no code.
- V266-11 is independent (db package).
- V266-12 needs V266-8b (`screen_new_bars`, `GuardResult`, same file) and V266-10 (the pre-launch run must show nothing held before the guard can hold bars). V266-12b needs V266-12 (`RewriteResult`, same file) and V266-11 (`add_rth_guard_mismatches`, `add_rth_guard_unexplained`). V266-12c needs V266-12 (`screen_write`), V266-12b (`record_result`) and V266-3/V266-3b (`write_daily(now=)`, file).
- V266-13 needs V266-1 (`RTH_BAR_SOURCE`) and V266-7b (`guard_bar`, `close_in_range`, same file `rth_guard.py`). V266-13b needs V266-13 (`rth_bar_source`, `guard_frame`, same test file), V266-6 (`_daily_frames`) and V266-8 (`halfhour_bins`, files `alpaca_provider.py`, `router.py`). V266-14 needs V266-13/V266-13b (`BASIS_ALPACA_RTH`, `bar_basis` frames) and V266-12c (same `daily_delta.py` lines in `write_daily`, `_guarded`). V266-14b needs V266-14 (same file and test file) and V266-3b (`_full_basis`/`_delta_basis` with `now`).
- V266-15 needs V266-1 (same file `config.py`, rows after `RTH_BAR_SOURCE`). V266-15b needs V266-15 (the phase keys) and V266-2 (`PHASE_*`, `PHASES`). V266-16 needs V266-15b (`cadence_s`/`snapshot_cadence_s` accept phases). V266-17 needs V266-15b and V266-11 (heartbeat columns read).
- V266-18 needs V266-17 (API fields). V266-19 needs V266-18 (`models.ts`).
- V266-20 after V266-14b and V266-17 (it documents their names). V266-21 after V266-1..V266-20. V266-22 after V266-21 and the first overnight-era close (Mon 2026-12-07 16:16 ET). V266-23 after V266-21 and the 2026-12-24 early close.
- **Parallel pairs:** {V266-1, V266-3}, {V266-4, V266-7}, {V266-5, V266-11}, {V266-9, V266-11}, {V266-16, V266-17}, {V266-13, V266-15}, {V266-13b, V266-15b}.
- **If time runs short before launch:** release V266-1..V266-14 + V266-20 first. V266-15..V266-19 are ops polish: without them the refresher keeps today's three-state cadence (no crash, because nothing calls `admin_refresh` with a phase until V266-16/17).
- **Cross-plan overlap:** v262/v263/v264 plans also touch `swingbot/refresher/loop.py`, `tests/refresher/test_loop.py` and `swingbot/config.py`; rebase onto whichever lands first, no shared lines. v267 builds on V266-2's API and must not start before this plan merges.

## Task ledger

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V266-1 | `SESSION_MODEL` and `RTH_BAR_SOURCE` config switches | 1 | haiku | M `swingbot/config.py`, M `.env.example`, C `tests/test_config_v266_keys.py` | Fields `SESSION_MODEL` (select `23x5`/`rth`, default `23x5`), `RTH_BAR_SOURCE` (select `provider`/`rebuild`, default `provider`); `_MODE_VALUES`/`_MODE_FALLBACK` entries |
| V266-2 | Additive session API: phases, window table, `trade_date`, `is_market_live` | 1 | sonnet | M `swingbot/core/market/session.py`, C `tests/market/test_session_phase.py` | `PHASE_OVERNIGHT="overnight"`, `PHASE_PREMARKET="premarket"`, `PHASE_REGULAR="regular"`, `PHASE_AFTERHOURS="afterhours"`, `PHASE_PAUSE="pause"`, `PHASE_CLOSED="closed"`; `PHASES: tuple[str, ...]` (that order); `LIVE_PHASES: frozenset[str]` (overnight, premarket, regular, afterhours); `SessionWindow(phase: str, start: dt.time, end: dt.time, trade_offset: int)` NamedTuple; `SESSION_WINDOWS: dict[str, tuple[SessionWindow, ...]]` (keys `"23x5"`, `"rth"`); `session_model() -> str`; `session_phase(now: dt.datetime \| None = None) -> str`; `trade_date(now: dt.datetime \| None = None) -> dt.date \| None`; `is_market_live(now: dt.datetime \| None = None) -> bool` |
| V266-3 | Persist rule: shared `SIP_DELAY`, `last_persistable`, `write_daily(now=)` | 2 | opus | M `swingbot/core/marketdata/providers/base.py`, M `swingbot/core/marketdata/providers/alpaca_provider.py` (import only), M `swingbot/core/marketdata/daily_delta.py`, C `tests/marketdata/test_persist_rule.py` | `base.SIP_DELAY = timedelta(minutes=16)`; `daily_delta.last_persistable(*, now: datetime \| None = None, today: date \| None = None) -> date`; `write_daily(ticker, fresh, *, basis, full, today=None, now: datetime \| None = None, anchor_checked=None)`; `delta_update(tickers, *, asker, today=None, now=None, fetch_window=None, fetch_full=None)`; `full_refetch(tickers, *, asker, today=None, now=None, fetch_full=None, fetch_window=None)` |
| V266-3b | Thread `now=` through the delta/full-refetch chain | 2 | opus | M `swingbot/core/marketdata/daily_delta.py`, M `tests/marketdata/test_persist_rule.py`, M `tests/marketdata/test_daily_delta.py`, M `tests/scanning/test_crawl_delta_path.py` | trailing `now=None` on `_delta_basis`, `_splice_warm`, `_apply_delta`, `_full_basis`, `_write_full` |
| V266-4 | `completed_frame` drops every bar after the last completed regular close | 2 | opus | M `swingbot/core/scanning/strategy_pass.py`, C `tests/scanning/test_completed_frame_trade_date.py` | `completed_frame(df, now)` (same signature, new predicate) |
| V266-5 | Truncation parity: overnight-era scans equal a replay cut at D | 2 | opus | C `tests/scanning/test_overnight_truncation_parity.py` | — |
| V266-6 | Alpaca provider: drop non-trading-dated daily rows, live tape by `is_market_live` | 3 | sonnet | M `swingbot/core/marketdata/providers/alpaca_provider.py`, M `tests/marketdata/test_alpaca_provider.py`, M `tests/marketdata/test_providers_base.py` | `alpaca_provider._trading_days_only(df: pd.DataFrame) -> pd.DataFrame` (naive Date index in, rows on trading days out); `_tape_is_live(now)` now `session.is_market_live(now)` |
| V266-7 | `rth_guard` core: rebuild, compare, tolerance, bucketing | 3 | sonnet | C `swingbot/core/marketdata/rth_guard.py`, C `tests/marketdata/test_rth_guard.py` | `TICK = 0.01`, `PRICE_TOL_PCT = 0.0005`, `VOLUME_TOL_PCT = 0.02`, `WINDOWS = ("rth", "extended", "calendar", "trade_date")`, `FIELDS = ("Open", "High", "Low", "Close", "Volume")` (no `GUARD_WINDOW`); `price_tolerance(price: float) -> float`; `rebuild_bar(bins: pd.DataFrame, day: date, *, window: str = "rth") -> dict[str, float] \| None` (bins: NY tz-aware index, yf columns); `compare_bar(provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> tuple[str, ...]` (exact compare, measurement only); `rebuild_frame(bins: pd.DataFrame, *, window: str = "rth") -> pd.DataFrame` (naive `Date` index, trading days only, yf columns); `bucketing(provider: Mapping[str, float], bins: pd.DataFrame, day: date) -> str` (first window clean under `compare_bar`, or `"unexplained"`). Module imports only pandas, stdlib and `session` names present at HEAD 353531b3 |
| V266-7b | `rth_guard` attribution: hold a field only when outside prints explain it | 3 | sonnet | M `swingbot/core/marketdata/rth_guard.py`, M `tests/marketdata/test_rth_guard.py` | `HELD = "held"`, `UNEXPLAINED = "unexplained"`, `VOLUME_HOLD_PCT = 0.05`; `ATTRIBUTION_SPANS: dict[str, tuple[tuple[int, time, int, time], ...]]` (Open `((-1, 20:00, 0, 09:30),)`; High/Low/Volume `((-1, 20:00, 0, 04:00), (0, 20:00, 1, 00:00))`; Close `((0, 20:00, 1, 00:00),)`); `guard_bar(bins: pd.DataFrame, day: date) -> dict[str, float] \| None` (rth rebuild, Volume 04:00-20:00; Close = the 16:00 cross bin's Open, the rebuild fallback); `close_in_range(close: float, reference: Mapping[str, float]) -> bool`; `attribute_bar(provider: Mapping[str, float], bins: pd.DataFrame, day: date) -> tuple[tuple[str, ...], tuple[str, ...]] \| None` (`(held, unexplained)`, FIELDS order; `None` without regular bins); test constants `FLAT_GUARD`, `CLEAN` |
| V266-8 | 30-minute bins in provider and router | 3 | sonnet | M `swingbot/core/marketdata/providers/alpaca_provider.py`, M `swingbot/core/marketdata/providers/router.py`, M `tests/marketdata/test_provider_router.py`, M `tests/marketdata/test_alpaca_provider.py` | `AlpacaProvider.halfhour_bins(self, tickers, start: date, end: date, *, adjustment=Adjustment.ALL) -> dict[str, pd.DataFrame]` (all sessions, NY tz-aware, yf columns); `router.halfhour_bins(tickers, start: date, end: date) -> dict[str, pd.DataFrame] \| None` (`None` = no active Alpaca provider; frames tagged `SOURCE_ALPACA`); `router.HALFHOUR_ROWS_PER_DAY = 48` |
| V266-8b | `rth_guard.screen_new_bars`: hold every bar from the first held field | 4 | sonnet | M `swingbot/core/marketdata/rth_guard.py`, M `tests/marketdata/test_rth_guard.py` | `UNCHECKED_NO_PROVIDER = "no-provider"`, `UNCHECKED_FETCH_FAILED = "fetch-failed"`; `Mismatch(ticker: str, day: date, fields: tuple[str, ...])` frozen dataclass; `GuardResult(kept: pd.DataFrame, mismatches: tuple[Mismatch, ...] = (), unchecked: str \| None = None, unexplained: tuple[Mismatch, ...] = ())` frozen dataclass with eq=False (`mismatches` = held fields only, at most one day; `unexplained` = one entry per day with unexplained fields, logged and counted, never held); `screen_new_bars(ticker, closed, *, after: pd.Timestamp \| None, now: datetime, fetch=None) -> GuardResult` (default fetch is a lazy `router.halfhour_bins`; each day judged by `attribute_bar`) |
| V266-9 | Control measurement script: per-day comparison and summary | 4 | sonnet | C `scripts/ops/rth_guard_check.py`, C `tests/scripts/test_rth_guard_check.py` | `check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *, source: str, since: date \| None) -> dict` (each day judged by `attribute_bar`; row keys `ticker, source, checked, held: [{date, fields, bucketing, field_windows}], unexplained: [same], non_trading_dates, unchecked: [{date, reason[, error]}]`); `summarise(rows: list[dict]) -> dict` (`sources{pairs, checked, held{days, tickers, fields, bucketing, field_windows, last}, unexplained{same}, non_trading_dates, unchecked}`, `clean` = a checked day and no held day); `SOURCES`, `NO_DAILY`, `NO_BINS`, `NO_RTH_BINS`, `FETCH_FAILED`, `NOT_ELIGIBLE` |
| V266-9b | Control measurement script: checkpointed run, fetch, CLI | 4 | sonnet | M `scripts/ops/rth_guard_check.py`, M `tests/scripts/test_rth_guard_check.py` | CLI `python scripts/ops/rth_guard_check.py [--tickers A,B] [--days N] [--since YYYY-MM-DD] [--sources alpaca,yfinance] --out PATH [--summary PATH]` (JSONL, one row per ticker x source, finished pairs skipped, fetch-failed retried; exit 0 clean / 1 mismatches; summary = `summarise` + `window`, `tickers`); `run(tickers, sources, out, fetch, *, since=None, eligible=None, log=print) -> list[dict]`; `load_rows(path) -> list[dict]`; `finished_pairs(rows) -> set`; `check_window(now, days, since) -> (date, date)`; `make_fetch(provider, start, end)` |
| V266-10 | Pre-launch control run: zero held, unexplained counts recorded | 4 | sonnet | M `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (`### Control run, pre-launch` under the existing `## Results`) | the pre-launch verdict: case A (zero held) unblocks V266-12; case B (any held field) is a guard bug, `BLOCKED:` |
| V266-11 | Heartbeat columns `rth_guard_mismatches` and `rth_guard_unexplained` (Alembic `v266_001`) | 5 | opus | C `swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py`, M `swingbot/core/db/schema.py`, M `swingbot/core/db/repositories/market_refresh.py`, M `tests/db/test_market_refresh_repos.py`, M `tests/db/test_v201_tables.py` | columns `refresher_heartbeat.rth_guard_mismatches` and `refresher_heartbeat.rth_guard_unexplained`, Integer NOT NULL server_default `0`, promoted; `RefresherHeartbeatRepository.add_rth_guard_mismatches(self, n: int, *, conn=None) -> None` and `.add_rth_guard_unexplained(self, n: int, *, conn=None) -> None` (UPDATE `+ n`, no-op for `n <= 0`, never inserts); `RefresherHeartbeatRepository.read()` returns keys `rth_guard_mismatches`, `rth_guard_unexplained`; `beat()` never resets them |
| V266-12 | Rewritten bars in `rth_guard`: `screen_rewritten_bars`, `screen_write` (all or nothing, one fetch) | 5 | opus | M `swingbot/core/marketdata/rth_guard.py`, M `tests/marketdata/test_rth_guard.py` | `rth_guard.REWRITE_RTOL = 1e-9`; `rth_guard.RewriteResult(GuardResult)` frozen dataclass eq=False with `rewritten: int = 0` (`kept` empty + `rewritten > 0` = every changed bar stays cached); `rth_guard.screen_rewritten_bars(ticker, closed, cached, *, now, fetch=None) -> RewriteResult` (any held, unbinned or fetch-failed rewrite empties `kept`: the write persists nothing; `mismatches` = every held day); `rth_guard.screen_write(ticker, closed, cached, *, now, fetch=None) -> tuple[GuardResult, RewriteResult]` (`(new, rewritten)`, one fetch; persist `rewritten.kept`) |
| V266-12b | `rth_guard.record_result`: log lines and heartbeat counters | 5 | sonnet | M `swingbot/core/marketdata/rth_guard.py`, M `tests/marketdata/test_rth_guard.py` | `rth_guard.record_result(result: GuardResult, ticker: str, *, rewrite: bool = False) -> None` (WARNING held line per day, rewrite suffix ` (rewrite, cached bar kept)`; INFO unexplained line per day; WARNING fetch-failed; WARNING summary `rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written`; counters via V266-11, swallowed tag `marketdata.rth_guard.count`) |
| V266-12c | `write_daily` screens `alpaca-all` bars before the lease | 5 | opus | M `swingbot/core/marketdata/daily_delta.py`, C `tests/marketdata/test_daily_delta_guard.py` | `daily_delta._guarded(ticker, closed, basis, now) -> pd.DataFrame`; `write_daily` screens basis `alpaca-all` after the persist cut, before the lease; an all-held write returns the cached frame |
| V266-13 | `RTH_BAR_SOURCE` in `providers/base.py` and `rth_guard.guard_frame` | 6 | opus | M `swingbot/core/marketdata/providers/base.py`, M `swingbot/core/marketdata/rth_guard.py`, C `tests/marketdata/test_rth_rebuild_provider.py` | `base.BASIS_ALPACA_RTH = "alpaca-rth"`; `base.BAR_BASIS_ATTR = "bar_basis"`; `base.CLOSE_APPROX_ATTR = "close_approx"` (**close_approx is carried in `attrs`**: a tuple of ISO dates whose Close is the 16:00 cross bin's Open, in memory only, plus an INFO log line; the caches hold OHLCV); `base.RTH_BAR_SOURCES = ("provider", "rebuild")`; `base.rth_bar_source() -> str` (per call, unknown → `"provider"`); `rth_guard.guard_frame(bins: pd.DataFrame \| None) -> pd.DataFrame` (`guard_bar` for every trading day in one vectorised pass; naive `Date` index, `FIELDS` columns) |
| V266-13b | The Alpaca provider rebuilds daily bars under `RTH_BAR_SOURCE=rebuild` | 6 | opus | M `swingbot/core/marketdata/providers/alpaca_provider.py`, M `swingbot/core/marketdata/providers/router.py`, M `tests/marketdata/test_rth_rebuild_provider.py` | `alpaca_provider.REBUILD_ROWS_PER_DAY = 48`; `alpaca_provider.rows_per_symbol(days: int) -> int` (times 48 under `rebuild`; `symbols_per_request` and `router.daily_bars_between` size batches with it); `alpaca_provider.rebuild_daily(daily: pd.DataFrame, bins: pd.DataFrame \| None, ticker: str = "") -> pd.DataFrame` (O/H/L from RTH bins, Volume 04:00-20:00, Close = provider close if `close_in_range` else the cross Open, High/Low widened to the Close; `attrs == {"bar_basis": "alpaca-rth", "close_approx": (...)}`); `AlpacaProvider.daily_bars`/`daily_bars_between` return rebuilt frames under `rebuild` (a ticker without bins is absent), unchanged under `provider`; `AlpacaProvider._rebuilt(self, frames, start, end, adjustment)` |
| V266-14 | The `alpaca-rth` cache basis in `daily_delta`: folder, routing, no cross-cache writes | 6 | opus | M `swingbot/core/marketdata/daily_delta.py`, M `swingbot/core/marketdata/data_store.py`, C `tests/marketdata/test_daily_delta_rth_basis.py` | `daily_delta.BASIS_ALPACA_RTH` (re-export); `daily_delta._ALPACA_BASES`; `data_store.ALPACA_RTH_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca_rth")`; `basis_for` (per call), `cache_file`, `_SOURCES`, `_check_source` (refuses a frame across the two Alpaca caches either way), `_alpaca_only(frames, basis=BASIS_ALPACA)`, `provider_window`/`provider_full` know `alpaca-rth`; `alpaca-rth` bars are not guard-screened (controller decision) |
| V266-14b | A switch is one full refetch per symbol: `basis-switch` and the `alpaca-rth` fallback | 6 | sonnet | M `swingbot/core/marketdata/daily_delta.py`, M `tests/marketdata/test_daily_delta_rth_basis.py` | `daily_delta._SIBLING`; `daily_delta._switched(ticker: str, basis: str) -> bool`; `daily_delta._cold_reason(ticker, df, meta, basis, today)` (ticker first; `"basis-switch"` logged at INFO); `_full_basis` serves a cold miss of either Alpaca basis from yfinance (`yfinance-fallback`) |
| V266-15 | Phase cadence config keys | 7 | sonnet | M `swingbot/config.py`, M `.env.example`, M `tests/test_config_v266_keys.py` | 14 Fields `ADMIN_REFRESH_{PREMARKET,AFTERHOURS,OVERNIGHT,PAUSE}_S`, `ADMIN_STALE_PRICE_{PREMARKET,AFTERHOURS,OVERNIGHT}_S`, `ADMIN_SNAPSHOT_{PREMARKET,AFTERHOURS,OVERNIGHT,PAUSE}_S`, `ADMIN_STALE_SNAPSHOT_{PREMARKET,AFTERHOURS,OVERNIGHT}_S` (defaults/ranges of the `*_EXTENDED_S` keys, pause of `*_CLOSED_S`), directly after `RTH_BAR_SOURCE` |
| V266-15b | `admin_refresh` keyed on the session phases | 7 | sonnet | M `swingbot/core/marketdata/shared/admin_refresh.py`, M `tests/refresher/test_admin_refresh_contract.py`, M `tests/admin_snapshots/test_snapshot_contract.py` | `cadence_s(phase: str) -> float`, `snapshot_cadence_s(phase: str) -> float` accept the six phases and `"extended"`, unknown → closed values; `stale_after_s(kind: str, phase: str) -> float \| None` (`None` for closed/pause/unknown, unknown kind → `ValueError`) |
| V266-16 | Refresher cycle on `session_phase` | 7 | sonnet | M `swingbot/refresher/loop.py`, M `tests/refresher/test_loop.py` | `CycleContext.session` / heartbeat `session` carry the phase string |
| V266-17 | Admin market status: `phase`, guard counters, market values on phases | 7 | sonnet | M `swingbot/admin/api_v1/market_updates.py`, M `swingbot/admin/market_values.py`, M `tests/admin_market/conftest.py`, M `tests/admin_market/test_market_updates.py`, M `tests/admin_market/test_market_values.py`, M `tests/admin/test_api_quote_fields.py` | `status_block(now)` keys add `phase` and `heartbeat.rth_guard_mismatches: int`, `heartbeat.rth_guard_unexplained: int` (0 when missing); `refresher_health()` (on) adds both counters, off dict unchanged; `session_is` fixture pins `session_state` and `session_phase` together |
| V266-18 | Frontend `MarketStatus.phase` and age-hint phase labels | 8 | sonnet | M `frontend/src/app/api/models.ts`, M `frontend/src/app/ui/age-hint.ts`, M `frontend/src/app/ui/age-hint.spec.ts` | `export type MarketPhase = 'overnight' \| 'premarket' \| 'regular' \| 'afterhours' \| 'pause' \| 'closed'`; `MarketStatus.phase?: MarketPhase`; `MarketStatus.heartbeat.rth_guard_mismatches?: number`, `MarketStatus.heartbeat.rth_guard_unexplained?: number` |
| V266-19 | System → Providers: RTH guard line, three widths | 8 | sonnet | M `frontend/src/app/workspaces/system/provider-health-panel.ts`, M `frontend/src/app/workspaces/system/provider-health-panel.spec.ts`, M `frontend/src/app/stores/live-values.store.ts`, M `frontend/src/app/stores/live-values.store.spec.ts` | `LiveValuesStore.rthGuardMismatches: Signal<number>`, `LiveValuesStore.rthGuardUnexplained: Signal<number>` (the panel line shows held and unexplained totals) |
| V266-20 | Docs: known trap, deploy knobs and rollback, Codex mirror | 8 | haiku | M `docs/claude/known-traps.md`, M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/guide/04-levels.md`, M `AGENTS.md` (only if the mirror test demands) | — |
| V266-21 | Release before launch: deploy, VM checks | 9 | sonnet | M `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (`## Results`), M `docs/deploy/DEPLOY_HETZNER.md` (`Set` cells) | — |
| V266-22 | Post-launch measurement; Alpaca bucketing; kill-switch decision | 9 | sonnet | M `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (`## Results`) | — |
| V266-23 | Early-close after-hours check on 2026-12-24 | 9 | sonnet | M `swingbot/core/market/session.py` (one row, only if exchanges end after-hours at 17:00), M `tests/market/test_session_phase.py` (same), M the spec (`## Results`) | — |

## Context refs

```text
V266-1 | part: 1 | code: swingbot/config.py::Field, swingbot/config.py::_cast_mode, .env.example, tests/test_config_v201_keys.py, +tests/test_config_v266_keys.py | spec: 1. Additive session API in `session.py`; 3. Daily bars stay RTH-only; Tests | needs: -
V266-2 | part: 1 | code: swingbot/core/market/session.py, swingbot/core/market/session.py::session_state, swingbot/core/market/session.py::is_tape_open, swingbot/core/market/session.py::session_close, swingbot/core/market/session.py::now_et, tests/market/test_session.py, tests/refresher/test_admin_refresh_contract.py::test_session_state, swingbot/core/market/session.py::+session_phase, swingbot/core/market/session.py::+trade_date, swingbot/core/market/session.py::+is_market_live, swingbot/core/market/session.py::+session_model, +tests/market/test_session_phase.py | spec: 1. Additive session API in `session.py`; Tests | needs: V266-1
V266-3 | part: 2 | code: swingbot/core/marketdata/daily_delta.py::write_daily, swingbot/core/marketdata/daily_delta.py::_apply_delta, swingbot/core/marketdata/daily_delta.py::_next_meta, swingbot/core/marketdata/daily_delta.py::_write_full, swingbot/core/marketdata/daily_delta.py::_full_basis, swingbot/core/marketdata/daily_delta.py::_delta_basis, swingbot/core/marketdata/daily_delta.py::delta_update, swingbot/core/marketdata/daily_delta.py::full_refetch, swingbot/core/marketdata/daily_delta.py::+last_persistable, swingbot/core/marketdata/providers/base.py, swingbot/core/marketdata/providers/alpaca_provider.py, swingbot/core/market/session.py::last_regular_close, tests/marketdata/test_daily_delta.py, tests/marketdata/daily_fakes.py, +tests/marketdata/test_persist_rule.py | spec: 3. Daily bars stay RTH-only; Tests | needs: -
V266-3b | part: 2 | code: swingbot/core/marketdata/daily_delta.py::delta_update, swingbot/core/marketdata/daily_delta.py::full_refetch, swingbot/core/marketdata/daily_delta.py::_delta_basis, swingbot/core/marketdata/daily_delta.py::_apply_delta, swingbot/core/marketdata/daily_delta.py::_full_basis, swingbot/core/marketdata/daily_delta.py::_write_full, tests/marketdata/test_persist_rule.py, tests/marketdata/test_daily_delta.py, tests/scanning/test_crawl_delta_path.py | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-3
V266-4 | part: 2 | code: swingbot/core/scanning/strategy_pass.py::completed_frame, swingbot/core/market/session.py::last_regular_close, swingbot/core/marketdata/daily_delta.py::_with_forming, swingbot/core/scanning/regime_calendar.py, swingbot/core/scanning/short_reference.py, +tests/scanning/test_completed_frame_trade_date.py | spec: 3. Daily bars stay RTH-only; Tests | needs: -
V266-5 | part: 2 | code: swingbot/core/scanning/strategy_pass.py::completed_frame, swingbot/core/scanning/analyze.py, tests/backtesting/test_headroom_parity.py, tests/scanning/test_engine_v2_plans.py::_structured_df, tests/scanning/test_strategy_pass_emit.py, swingbot/core/backtesting/backtest_scenarios.py, +tests/scanning/test_overnight_truncation_parity.py | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-4
V266-6 | part: 3 | code: swingbot/core/marketdata/providers/alpaca_provider.py::_tape_is_live, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider._price_verdict, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.daily_bars, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.daily_bars_between, swingbot/core/marketdata/providers/base.py::to_yf_daily, scripts/data/alpaca_history/fetch.py, tests/marketdata/test_alpaca_provider.py, tests/marketdata/test_providers_base.py | spec: 2. Ops cadence on the new phases; 3. Daily bars stay RTH-only; Tests | needs: V266-2, V266-3
V266-7 | part: 3 | code: +swingbot/core/marketdata/rth_guard.py, swingbot/core/market/session.py::session_close, swingbot/core/market/session.py::is_early_close, swingbot/core/marketdata/providers/base.py::to_yf_hourly, tests/marketdata/test_providers_base.py, +tests/marketdata/test_rth_guard.py | spec: 3. Daily bars stay RTH-only; Tests | needs: -
V266-7b | part: 3 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/marketdata/rth_guard.py::+ATTRIBUTION_SPANS, swingbot/core/marketdata/rth_guard.py::+guard_bar, swingbot/core/marketdata/rth_guard.py::+close_in_range, swingbot/core/marketdata/rth_guard.py::+attribute_bar, tests/marketdata/test_rth_guard.py, tests/marketdata/test_rth_guard.py::+test_a_high_is_held_only_when_a_bin_outside_0400_to_2000_reaches_it, tests/marketdata/test_rth_guard.py::+test_nothing_can_be_held_before_launch | spec: 3. Daily bars stay RTH-only; Results | needs: V266-7
V266-8 | part: 3 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider._bars, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.intraday_bars, swingbot/core/marketdata/providers/router.py::daily_bars_between, swingbot/core/marketdata/providers/router.py::_attempt_many, swingbot/core/marketdata/providers/router.py::_tag, swingbot/core/marketdata/providers/router.py::_active_provider, tests/marketdata/test_provider_router.py, tests/marketdata/test_alpaca_provider.py, swingbot/core/marketdata/providers/router.py::+halfhour_bins, swingbot/core/marketdata/providers/alpaca_provider.py::+AlpacaProvider.halfhour_bins, tests/marketdata/test_provider_router.py::+test_halfhour_bins_is_alpaca_only_and_tagged | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-6
V266-8b | part: 4 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/marketdata/rth_guard.py::+screen_new_bars, swingbot/core/marketdata/rth_guard.py::+GuardResult, swingbot/core/marketdata/rth_guard.py::+Mismatch, swingbot/core/marketdata/providers/router.py::halfhour_bins, swingbot/core/marketdata/providers/alpaca_provider.py, swingbot/core/market/session.py::now_et, tests/marketdata/test_rth_guard.py::+test_screen_holds_every_bar_from_the_first_held_field, tests/marketdata/test_rth_guard.py::+test_screen_reports_an_unexplained_field_and_keeps_the_bar | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-7b, V266-8
V266-9 | part: 4 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/market/session.py::NYSE_HOLIDAYS, +scripts/ops/rth_guard_check.py, +tests/scripts/test_rth_guard_check.py | spec: 3. Daily bars stay RTH-only | needs: V266-7, V266-7b
V266-9b | part: 4 | code: scripts/ops/rth_guard_check.py, tests/scripts/test_rth_guard_check.py, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider._bars, swingbot/core/marketdata/providers/base.py::to_yf_daily, swingbot/core/marketdata/yf_safe.py::download, swingbot/core/marketdata/watchlist.py::load_watchlist, scripts/ops/data_sources_check.py::_alpaca_provider, scripts/ops/rth_guard_check.py::+load_rows, scripts/ops/rth_guard_check.py::+finished_pairs, scripts/ops/rth_guard_check.py::+run, scripts/ops/rth_guard_check.py::+check_window, scripts/ops/rth_guard_check.py::+make_fetch, scripts/ops/rth_guard_check.py::+main, tests/scripts/test_rth_guard_check.py::+test_run_checkpoints_each_pair_and_a_restart_skips_finished_ones, tests/scripts/test_rth_guard_check.py::+test_a_failed_fetch_is_retried_and_an_ineligible_ticker_is_not, tests/scripts/test_rth_guard_check.py::+test_a_line_cut_by_a_kill_is_ignored, tests/scripts/test_rth_guard_check.py::+test_check_window_ends_at_the_last_completed_session, tests/scripts/test_rth_guard_check.py::+test_main_writes_the_summary_and_exits_1_on_a_mismatch, tests/scripts/test_rth_guard_check.py::+test_main_rejects_an_unknown_source, tests/scripts/test_rth_guard_check.py::+test_frame_adapters_give_yf_columns_on_a_naive_date_index, tests/scripts/test_rth_guard_check.py::+test_the_script_imports_only_pre_v266_names_and_the_pure_guard | spec: 3. Daily bars stay RTH-only | needs: V266-9
V266-10 | part: 4 | code: scripts/ops/rth_guard_check.py, swingbot/core/marketdata/rth_guard.py, tests/marketdata/test_rth_guard.py, docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md | spec: 3. Daily bars stay RTH-only; Rollout | needs: V266-9b
V266-11 | part: 5 | code: swingbot/core/db/schema.py, swingbot/core/db/repositories/market_refresh.py::RefresherHeartbeatRepository, swingbot/core/db/migrations/versions/v239_001_market_regime.py, tests/db/test_market_refresh_repos.py, tests/db/test_v201_tables.py, +swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py, swingbot/core/db/repositories/market_refresh.py::+RefresherHeartbeatRepository.add_rth_guard_unexplained, tests/db/test_market_refresh_repos.py::+test_rth_guard_mismatches_accumulate_across_beats, tests/db/test_market_refresh_repos.py::+test_v266_001_downgrade_drops_both_counters_and_upgrade_restores_them | spec: 3. Daily bars stay RTH-only | needs: -
V266-12 | part: 5 | code: swingbot/core/marketdata/rth_guard.py, tests/marketdata/test_rth_guard.py, swingbot/core/marketdata/rth_guard.py::+screen_rewritten_bars, swingbot/core/marketdata/rth_guard.py::+screen_write, swingbot/core/marketdata/rth_guard.py::+RewriteResult, tests/marketdata/test_rth_guard.py::+test_one_held_bar_of_a_re_adjustment_keeps_all_three_cached, tests/marketdata/test_rth_guard.py::+test_screen_write_a_held_rewrite_also_holds_the_new_bars | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-8b, V266-10
V266-12b | part: 5 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/infra/swallowed.py, swingbot/core/db/repositories/market_refresh.py::refresher_heartbeat_repo, tests/marketdata/test_rth_guard.py, swingbot/core/marketdata/rth_guard.py::+record_result, tests/marketdata/test_rth_guard.py::+test_record_result_logs_held_at_warning_and_unexplained_at_info, tests/marketdata/test_rth_guard.py::+test_record_result_of_a_held_rewrite_adds_one_summary_line | spec: 3. Daily bars stay RTH-only | needs: V266-11, V266-12
V266-12c | part: 5 | code: swingbot/core/marketdata/daily_delta.py::write_daily, swingbot/core/marketdata/daily_delta.py::read_daily, swingbot/core/marketdata/daily_delta.py::_ohlcv, swingbot/core/marketdata/daily_delta.py::+_guarded, tests/marketdata/test_daily_delta.py, tests/conftest.py, +tests/marketdata/test_daily_delta_guard.py | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-3, V266-3b, V266-12, V266-12b
V266-13 | part: 6 | code: swingbot/core/marketdata/providers/base.py, swingbot/core/marketdata/rth_guard.py::guard_bar, swingbot/core/marketdata/rth_guard.py::close_in_range, swingbot/core/marketdata/rth_guard.py::_frame, swingbot/core/marketdata/providers/base.py::+rth_bar_source, swingbot/core/marketdata/providers/base.py::+BASIS_ALPACA_RTH, swingbot/core/marketdata/providers/base.py::+BAR_BASIS_ATTR, swingbot/core/marketdata/providers/base.py::+CLOSE_APPROX_ATTR, swingbot/core/marketdata/rth_guard.py::+guard_frame, swingbot/core/marketdata/rth_guard.py::+_keyed, tests/marketdata/test_rth_guard.py, +tests/marketdata/test_rth_rebuild_provider.py, tests/marketdata/test_rth_rebuild_provider.py::+test_guard_frame_equals_guard_bar_day_by_day, tests/marketdata/test_rth_rebuild_provider.py::+test_rth_bar_source_reads_config_per_call | spec: 3. Daily bars stay RTH-only; Rollout | needs: V266-1, V266-7b
V266-13b | part: 6 | code: swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.daily_bars, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider.daily_bars_between, swingbot/core/marketdata/providers/alpaca_provider.py::symbols_per_request, swingbot/core/marketdata/providers/alpaca_provider.py::+rebuild_daily, swingbot/core/marketdata/providers/alpaca_provider.py::+rows_per_symbol, swingbot/core/marketdata/providers/alpaca_provider.py::+AlpacaProvider._rebuilt, swingbot/core/marketdata/providers/router.py::daily_bars_between, swingbot/core/marketdata/providers/router.py::_tag, tests/marketdata/test_alpaca_provider.py, tests/marketdata/test_provider_router.py, tests/marketdata/test_rth_rebuild_provider.py::+test_rebuild_takes_ohl_from_rth_bins_and_volume_from_the_day_session, tests/marketdata/test_rth_rebuild_provider.py::+test_router_between_batches_count_the_bins_under_rebuild | spec: 3. Daily bars stay RTH-only | needs: V266-6, V266-8, V266-13
V266-14 | part: 6 | code: swingbot/core/marketdata/daily_delta.py::basis_for, swingbot/core/marketdata/daily_delta.py::cache_file, swingbot/core/marketdata/daily_delta.py::_check_source, swingbot/core/marketdata/daily_delta.py::_guarded, swingbot/core/marketdata/daily_delta.py::_alpaca_only, swingbot/core/marketdata/daily_delta.py::provider_window, swingbot/core/marketdata/daily_delta.py::provider_full, swingbot/core/marketdata/daily_delta.py::+_bar_basis_ok, swingbot/core/marketdata/daily_delta.py::+_alpaca_dir, swingbot/core/marketdata/data_store.py::+ALPACA_RTH_DAILY_DIR, tests/marketdata/daily_fakes.py, +tests/marketdata/test_daily_delta_rth_basis.py, tests/marketdata/test_daily_delta_rth_basis.py::+test_frames_never_cross_the_two_alpaca_caches, tests/marketdata/test_daily_delta_rth_basis.py::+test_rebuilt_bars_are_never_guard_screened | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-12c, V266-13, V266-13b
V266-14b | part: 6 | code: swingbot/core/marketdata/daily_delta.py::_cold_reason, swingbot/core/marketdata/daily_delta.py::_delta_basis, swingbot/core/marketdata/daily_delta.py::_full_basis, swingbot/core/marketdata/daily_delta.py::_log_refusals, swingbot/core/marketdata/daily_delta.py::+_switched, swingbot/core/marketdata/daily_delta.py::+_SIBLING, tests/marketdata/daily_fakes.py, tests/marketdata/test_daily_delta_rth_basis.py::+test_switching_to_rebuild_refetches_once_and_never_compares_caches, tests/marketdata/test_daily_delta_rth_basis.py::+test_switching_back_finds_the_alpaca_all_cache_warm, tests/marketdata/test_daily_delta_rth_basis.py::+test_a_cold_alpaca_rth_miss_falls_back_to_yfinance_for_this_call | spec: 3. Daily bars stay RTH-only; Tests | needs: V266-3b, V266-14
V266-15 | part: 7 | code: swingbot/config.py, .env.example, tests/test_config_v201_keys.py, tests/test_config_v204_keys.py, tests/test_config_v208_keys.py, tests/test_config_v266_keys.py::+test_phase_cadence_fields, tests/test_config_v266_keys.py::+test_phase_fields_sit_together_after_the_rth_bar_source, tests/test_config_v266_keys.py::+test_phase_default_and_range_equal_the_legacy_key | spec: 2. Ops cadence on the new phases | needs: V266-1
V266-15b | part: 7 | code: swingbot/core/marketdata/shared/admin_refresh.py::cadence_s, swingbot/core/marketdata/shared/admin_refresh.py::stale_after_s, swingbot/core/marketdata/shared/admin_refresh.py::snapshot_cadence_s, swingbot/core/marketdata/shared/admin_refresh.py::+_phase_value, tests/refresher/test_admin_refresh_contract.py::test_cadence_and_staleness_read_config_at_call_time, tests/refresher/test_admin_refresh_contract.py::+test_every_phase_has_a_cadence_staleness_and_snapshot_cadence, tests/refresher/test_admin_refresh_contract.py::+test_an_unknown_phase_returns_the_closed_values, tests/admin_snapshots/test_snapshot_contract.py::test_snapshot_cadence_per_session | spec: 2. Ops cadence on the new phases; Tests | needs: V266-2, V266-15
V266-16 | part: 7 | code: swingbot/refresher/loop.py::run_cycle, swingbot/refresher/loop.py::_cadence_now, swingbot/refresher/snapshot_job.py::due_keys, swingbot/refresher/benchmarks.py, tests/refresher/test_loop.py::+test_overnight_cycle_uses_the_overnight_cadence | spec: 2. Ops cadence on the new phases; Tests | needs: V266-15b
V266-17 | part: 7 | code: swingbot/admin/api_v1/market_updates.py::status_block, swingbot/admin/api_v1/market_updates.py::refresher_health, swingbot/admin/api_v1/market_updates.py::+_guard_counts, swingbot/admin/market_values.py, tests/admin_market/conftest.py::session_is, tests/admin/test_api_quote_fields.py::door, tests/admin_market/test_market_updates.py::+test_status_block_reports_phase_and_guard_count, tests/admin_market/test_market_updates.py::+test_health_carries_both_guard_counters, tests/admin_market/test_market_values.py::+test_overnight_reads_the_overnight_price_staleness | spec: 2. Ops cadence on the new phases; 3. Daily bars stay RTH-only | needs: V266-11, V266-15b
V266-18 | part: 8 | code: frontend/src/app/api/models.ts, frontend/src/app/ui/age-hint.ts, frontend/src/app/ui/age-hint.spec.ts, frontend/src/app/testing/fake-live-values.ts | spec: 2. Ops cadence on the new phases; Tests | needs: V266-17
V266-19 | part: 8 | code: frontend/src/app/workspaces/system/provider-health-panel.ts, frontend/src/app/workspaces/system/provider-health-panel.spec.ts, frontend/src/app/stores/live-values.store.ts, frontend/src/app/stores/live-values.store.spec.ts | spec: 3. Daily bars stay RTH-only | needs: V266-18
V266-20 | part: 8 | code: docs/claude/known-traps.md, docs/deploy/DEPLOY_HETZNER.md, docs/guide/04-levels.md, AGENTS.md, .env.example | spec: Rollout; 3. Daily bars stay RTH-only | needs: V266-14, V266-14b, V266-17
V266-21 | part: 9 | code: docs/deploy/DEPLOY_HETZNER.md, scripts/ops/rollback_to.sh, docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md | spec: Rollout | needs: V266-1, V266-2, V266-3, V266-4, V266-5, V266-6, V266-7, V266-8, V266-9, V266-10, V266-11, V266-12, V266-12b, V266-12c, V266-13, V266-13b, V266-14, V266-14b, V266-15, V266-16, V266-17, V266-18, V266-19, V266-20
V266-22 | part: 9 | code: scripts/ops/rth_guard_check.py, swingbot/core/marketdata/rth_guard.py, docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md | spec: 3. Daily bars stay RTH-only; Rollout | needs: V266-10, V266-21
V266-23 | part: 9 | code: swingbot/core/market/session.py, tests/market/test_session_phase.py, docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md | spec: 1. Additive session API in `session.py` | needs: V266-2, V266-21
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-04-v266-23x5-session-clock_1-clock.md` | V266-1, V266-2 | config switches, additive phase clock |
| 2 | `2026-12-04-v266-23x5-session-clock_2-persist-lookahead.md` | V266-3..V266-5 | persist rule, `completed_frame` lookahead fix, truncation parity |
| 3 | `2026-12-04-v266-23x5-session-clock_3-provider-guard-core.md` | V266-6, V266-7, V266-7b, V266-8 | provider dating and liveness, guard rules and attribution, 30-minute bins |
| 4 | `2026-12-04-v266-23x5-session-clock_4-control.md` | V266-8b, V266-9, V266-9b, V266-10 | `screen_new_bars`, measurement script, pre-launch control run |
| 5 | `2026-12-04-v266-23x5-session-clock_5-guard-write-path.md` | V266-11, V266-12, V266-12b, V266-12c | heartbeat counters, rewrite screen, `record_result`, guard wired before `write_daily` |
| 6 | `2026-12-04-v266-23x5-session-clock_6-rebuild-switch.md` | V266-13, V266-13b, V266-14, V266-14b | `RTH_BAR_SOURCE` switch and `guard_frame`, provider rebuild, `alpaca-rth` basis, one refetch per switch |
| 7 | `2026-12-04-v266-23x5-session-clock_7-ops-cadence.md` | V266-15, V266-15b, V266-16, V266-17 | phase cadence keys, refresher, admin status |
| 8 | `2026-12-04-v266-23x5-session-clock_8-frontend-docs.md` | V266-18..V266-20 | `MarketStatus.phase`, age hints, Providers line, docs |
| 9 | `2026-12-04-v266-23x5-session-clock_9-release-measure.md` | V266-21..V266-23 | release, post-launch measurement, early-close check |

## Spec coverage

| Spec item | Tasks |
|---|---|
| § 1 phases, window table, `trade_date`, `is_market_live`, `SESSION_MODEL` per call | V266-1, V266-2 |
| § 1 existing helpers unchanged | V266-2 (existing tests untouched) |
| § 1 early-close after-hours checked 2026-12-24 | V266-23 |
| § 2 cadence/staleness/snapshot keyed on phases, unknown → closed, contract flip | V266-15b |
| § 2 callers: refresher, market updates, market values | V266-16, V266-17 |
| § 2 config tables gain four phases | V266-15 |
| § 2 `_tape_is_live` / `_price_verdict` via `is_market_live` | V266-6 |
| § 2 admin `phase`, frontend optional `phase`, age-hint labels, three widths | V266-17, V266-18 |
| § 3 guard: 30-minute rebuild with closing cross, attribution (held only when outside prints explain a field, else unexplained), tolerance, same adjustment | V266-7, V266-7b, V266-8, V266-8b |
| § 3 guard before `write_daily`, log line, heartbeat column, shown in admin | V266-11, V266-12, V266-12b, V266-12c, V266-17, V266-19 |
| § 3 guard cost, failed fetch holds, `INTRADAY_DAYS` reach | V266-8, V266-12, V266-12b, V266-12c |
| § 3 persist rule, `now=` keyword, shared `SIP_DELAY` | V266-3 |
| § 3 dating: non-trading rows dropped in the provider, `to_yf_daily` unchanged | V266-6 |
| § 3 `RTH_BAR_SOURCE=rebuild` in the measured basis (Close provider-in-range else cross Open, `close_approx`), basis `alpaca-rth`, refetch once | V266-13, V266-13b, V266-14, V266-14b |
| § 3 `completed_frame` predicate, truncation parity | V266-4, V266-5 |
| § 3 measurement 1 (control) and 2 (post-launch), Results | V266-9, V266-10, V266-22 |
| Tests list | every task; config modes V266-1; frontend V266-18 |
| Rollout: defaults, kill switches, rollback script | V266-20, V266-21, V266-22 |

## Handoff

Choices made at index time; deviations from the spec are marked.

- **The guard runs inline in `write_daily`, not as a refresher job (deviation).**
  The spec says the guard "runs before `write_daily`" and costs "one 30-minute
  fetch per ticker per new bar, run in the refresher after the close". The
  refresher writes no daily bars (`loop.STEPS` = quotes, FX, snapshots,
  benchmarks); the bot's scan, the stop monitor and the weekly re-anchor do,
  through `daily_delta`. Only an inline screen can hold a failing bar out of
  the cache. Cost stays one 30-minute fetch per ticker per new bar (a bar is
  new once), paced by the router's Alpaca path. The counter is incremented by
  an `UPDATE` from whichever container writes.
- **The write-path guard screens `alpaca-all` only.** "Same fetch pass with
  the same adjustment" is only possible on Alpaca (yfinance `auto_adjust` vs
  Alpaca `Adjustment.ALL` would false-alarm). yfinance daily bars are measured
  by the check script (V266-10, V266-22) against Alpaca RTH bins for
  Alpaca-eligible tickers; a yfinance mismatch is answered per the spec's
  router fallback, decided in V266-22 with the partner.
- **A failing bar holds every later bar of that write**, so the cache never
  gains a hole; the next cycle retries.
- **`alpaca-rth` has its own directory** `market_data/daily_alpaca_rth/`, so
  switching back to `provider` finds the untouched `alpaca-all` file and its
  sidecar (no second refetch storm on rollback). The switch to `rebuild` is a
  cold cache, so one full refetch per symbol: the spec's "refetches once". The
  rebuild fetches 30-minute bins over `DEFAULT_HISTORY_PERIOD`, not
  `INTRADAY_DAYS` (that reach applies to the guard only).
- **Rebuild lives in the provider** (`daily_bars`/`daily_bars_between`), so
  `data.py`'s `router.daily_bars` path gets RTH bars too; `history_bars`
  (v162 store) is untouched.
- **Closing-cross rule** (Global Constraints) uses the close bin's Open as the
  cross price for C/H/L in the `rth` rebuild; the guard's baseline (`guard_bar`)
  takes the rth bar with Volume over 04:00-20:00.
- **Spec amendments de53ccdc, b2c6642c and 3de27ff8 (2026-12-04): the guard attributes,
  it does not reconstruct.** The writer's smokes found that SIP dailies cannot
  be rebuilt from bins (official open and close; volume 2-4 % above the bins on
  some tickers), so a field is held only when prints outside 04:00-20:00
  (premarket too for the Open; for High, Low and Volume both the trade date's
  night and the day's own evening, since Alpaca's bucketing is unmeasured; after
  20:00 for the Close) explain its discrepancy; everything else
  is unexplained, logged and counted. Plan amended in V266-7 (split into
  V266-7b), V266-8b, V266-9, V266-9b and V266-10; there is no `GUARD_WINDOW`
  to settle any more. Re-run of the 8-ticker smoke under these rules: 0 held,
  11 unexplained days (Volume 10, High 1). Before launch nothing can be held
  except an Open explained by premarket, so V266-10 expects zero held; any held
  field is a guard bug.
- **The day's own 20:00-24:00 bins exist only on a later refetch:** a write
  at 16:16 ET cannot see them, and `screen_new_bars` checks only new bars, so
  an evening leak into a bar already written is attributed only if that bar is
  fetched and screened again (V266-12 and V266-22 decide whether to).
- **V266-8b moved to part 4** (part 3 passed 1500 lines after the V266-7b
  split); the parts table says so.
- **Phase defaults (spec gap filled):** the spec names `premarket`/`afterhours`
  defaults only. `overnight` takes the `EXTENDED` values (live, thin market),
  `pause` the `CLOSED` cadence values with no staleness. No
  `ADMIN_STALE_*_PAUSE_S` key exists (like `closed`).
- **Under `rth`, 20:00-04:00 is `closed`**, not `pause`: the spec's "pause
  covers 20:00-04:00 as closed" read as the exact 1:1 map onto `session_state`.
- **`completed_frame` uses `last_regular_close`**: the spec's predicate
  ("dated after the last completed trade date") equals keeping rows dated on
  or before the New York date of `session.last_regular_close(now)`; no new
  session helper. It changes behaviour only outside regular hours (the spec
  pins RTH timestamps) and on early-close afternoons (kept after 13:00).
  Replay never calls `completed_frame` (no caller under
  `swingbot/core/backtesting/`); V266-5 re-verifies.
- **Spec Tests line "`to_yf_daily` drops a Sunday-dated row" is superseded**
  by the amended Dating paragraph: the provider drops it, `to_yf_daily` keeps
  it (V266-6 tests both).
- **Measurement runs before deploy:** `rth_guard_check.py` imports only names
  present on the deployed image (`AlpacaProvider._bars`, `to_yf_daily`,
  `yf_safe`, `load_watchlist`, `session.session_close`) plus the pure
  `rth_guard` module. **Controller decision (2026-12-04): V266-10 runs the
  check locally** with `.env`'s Alpaca keys (loaded in the script, never
  printed). Copying files into the production container is not read-only
  access, and market data is the same from either machine. Results say so.
- **Heartbeat counter is cumulative** (never reset by `beat()`); the admin line
  reads it as a total since the column was added.
- **Version bump** is left to `/close-out` (bot patch, ui patch);
  V266-21 deploys the merged code before close-out because of the launch date.
- **Controller decision (2026-12-04): close out after V266-22.** V266-23
  (early-close check, 2026-12-24) is carried as a dated follow-up in the
  spec's `## Results`, not a reason to keep the plan open.
- **Controller decision (2026-12-04): the guard runs inline in `write_daily`**
  (accepted deviation from the spec's "refresher after the close"; the spec's
  goal, no failing bar reaches the cache, needs the inline screen).
- **Controller decisions (2026-12-04, part 5):** unexplained fields log at INFO
  (`rth_guard unexplained <ticker> <date> <Fields>`) and count in a separate
  heartbeat column `rth_guard_unexplained` (V266-11). A refetch that rewrites a
  cached bar inside `INTRADAY_DAYS` re-screens every changed bar; a held
  rewrite keeps the cached bar (`rth_guard.screen_write`, V266-12). This also
  answers the evening-leak note above: a later refetch re-screens a written bar
  exactly when its values changed. V266-12 split at 20 KB into V266-12
  (`rth_guard` pieces) and V266-12b (`write_daily` wiring); V266-14 now needs V266-12b.
- **Amendment (2026-12-04, controller):** a held rewrite keeps the **whole** cached
  frame for that write (all or nothing; never a mix of re-adjusted and unadjusted
  bars), one held line per day plus one summary line, held days counted. V266-12
  split again: V266-12 (`screen_rewritten_bars`, `screen_write`, `RewriteResult`),
  V266-12b (`record_result`), V266-12c (`write_daily` wiring); V266-14 needs V266-12c.
- **Part 6 decisions (2026-12-04, writer):** `close_approx` is carried in the
  rebuilt frame's `attrs` (`base.CLOSE_APPROX_ATTR`, a tuple of ISO dates) plus
  an INFO line `rth rebuild <ticker>: close_approx on <N> day(s), last <date>`;
  the caches hold OHLCV only, so a column would never reach them. The rebuild
  widens High/Low to the provider Close it keeps (the rebuild rule
  `H = max(.., C)`), so no bar closes outside its range. The rebuild reads
  30-minute bins over `DEFAULT_HISTORY_PERIOD` (10y: ~100k rows per symbol), so
  `symbols_per_request` and `router.daily_bars_between` count those rows under
  `rebuild` (`alpaca_provider.rows_per_symbol`; one symbol per full-history
  batch); a batch that still misses is served by yfinance for that call and
  retried. `rth_guard.guard_frame` vectorises `guard_bar` (about 0.2 s per
  ten-year symbol). A cold file whose sibling Alpaca basis exists logs
  `full refetch (basis-switch)` at INFO, and a cold `alpaca-rth` miss falls
  back to yfinance like `alpaca-all`. Controller decision honoured: rebuilt
  `alpaca-rth` bars are not guard-screened. V266-13 split into V266-13/13b
  (rule vs provider wiring) and V266-14 into V266-14/14b (past 20 KB).
- **Part 7 decisions (2026-12-04, writer):** V266-15 split at 20 KB into
  V266-15 (the 14 config keys, placed directly after `RTH_BAR_SOURCE`, since
  the v201/v204/v208 tests pin every earlier spot) and V266-15b (`admin_refresh`
  on phases); V266-16 and V266-17 need V266-15b. `stale_after_s` now checks the
  kind first, so `("bogus", "closed")` raises instead of returning `None` (no
  caller passes another kind). The four legacy `*_EXTENDED_S` helps gain a
  sentence pointing at the phase keys (labels and values unchanged).
  `tests/admin_snapshots/test_snapshot_contract.py` also pinned `ValueError`
  for an unknown state and flips with V266-15b. The admin shows both counters
  (controller decision): `status_block.heartbeat` carries
  `rth_guard_mismatches` and `rth_guard_unexplained`, and so does
  `refresher_health` when the refresher is on; the off dict stays exact (no
  heartbeat read when off). `session_is` in `tests/admin_market/conftest.py`
  pins both clocks, so every test using it keeps working after
  `market_values` reads `session_phase`. `admin_snapshots._THRESHOLD_FIELDS`
  (recorded snapshot inputs) still names the `*_EXTENDED_S` keys: not in the
  spec, left as is.
