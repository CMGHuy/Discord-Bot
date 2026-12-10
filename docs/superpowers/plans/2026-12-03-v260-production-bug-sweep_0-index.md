# v260 — Production bug sweep: DST hourly frames, price-source telemetry, Discord delete burst, DB pool, yfinance noise, CI DB tests (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v260-production-bug-sweep-design.md](../specs/2026-12-02-v260-production-bug-sweep-design.md)
**Brief:** `.superpowers/briefs/2026-12-03-v260-production-bug-sweep.md`
**Depends on:** v261's task V261-1 (`config.PROCESS_ROLE` and the three compose lines) **for the deploy only**. Code and tests do not need it: v260 reads the role with `getattr(config, "PROCESS_ROLE", "local")`. V260-17 refuses to release until V261-1 is on `main` (see `## Handoff`).

## Goal

Six days of production logs (2026-11-26 .. 2026-12-02) show six defects that
either corrupt a measurement or bury real errors in noise. Hourly CSVs that
span the 2026-11-01 DST change hold `-04:00` and `-05:00` rows side by side
and no longer parse, so plan expiry and excursion code read nothing for those
tickers. The scan's price-source telemetry labels every quote served from the
shared cache `none`, so the fallback and old-print rates the next spec relies
on are computed over almost nothing. The healthcheck cleanup deletes a whole
hour of messages in one burst (136 Discord 429s), synchronous DB reads on the
event loop stall the gateway heartbeat, the market-data side pool fails open
under ordinary contention (a rate-limit budget can leak), yfinance logs
"possibly delisted" for live tickers every night, and CI has been green while
skipping every database-backed test.

Once this plan ships: every intraday file in `market_data/` holds UTC rows
only, and readers parse a not-yet-repaired mixed file instead of dropping it;
`price_sources` gains `cache` and `stale` buckets so `none` means "no price";
the healthcheck is one message per clock hour, edited in place, with at most
one delete per tick and no duplicate after a restart; every DB read reachable
from the event loop runs in a thread; the side pool is sized per container
role and queues up to 1000 ms instead of failing open after 250 ms, with a
startup warning if the configured connections approach Postgres
`max_connections`; the yfinance one-minute fallback is skipped outside the
extended session and its two noise shapes are filtered; CI runs the database
suites against its `db-test` service and fails a suite whose tests skip for a
database reason.

How it works in idea: one small UTC index helper used at every intraday write
and in both readers; a per-thread label map filled where the shared layer's
`Entry.outcome` is still known and read back by the scan worker; pool sizes as
restart-only config keys chosen by container role; healthcheck state rebuilt
from channel history instead of a new store; a session helper that knows early
closes; a JUnit-report guard in the CI test step.

What it leaves alone: no entry, exit, stop or sizing logic changes; no bar
moves across a session boundary (only the stored offset of yfinance-written
rows changes); daily, weekly and monthly files keep their naive index; the
fallback and old-print rate formulas are unchanged by construction; no new
store, table or Alembic revision; the scan watchdog, refresh budget, silver
band and memory limits stay out of scope (spec § Out of scope).

Success is measured on production after one full session, read-only (spec §
Verification on production): 0 `unparseable index` warnings, `price_sources`
mostly `cache`/`alpaca` with `none` within ±2 of the live-price misses, 0
DELETE 429s, "Can't keep up" ≤ 2 per 6 days, 0 `QueuePool limit` fail-opens,
0 off-session `YFPricesMissingError` lines, CI's DB suites reporting passes.

## Architecture

- **B6 (CI)** `.github/workflows/deploy.yml` `backend-test` job gets
  `TEST_DATABASE_URL` for its `db-test` service (port 55432); the test step
  writes `--junitxml` through `scripts/dev/testrun.py` and a new
  `scripts/dev/ci_skip_guard.py` reads the report.
- **B1 (DST)** new `swingbot/core/marketdata/tz_index.py` (`to_utc_index`,
  `to_naive_utc`, `is_intraday`, `utc_for_write`), used by
  `data_store._normalize_cached`, `data_store.load_from_disk`, the one
  collapsed `data_store._align_tz`, `data_store.save_to_disk`,
  `data_store.update_cache`, `data_refresh._merge_save`, and the new
  `scripts/ops/repair_hourly_tz.py`.
- **B2 (telemetry)** `swingbot/core/marketdata/data.py` records a per-thread
  `{ticker: label}` map during `get_current_price_batch` (`_quote_sources`,
  `price_batch_sources`); `swingbot/core/scanning/fetch.py`
  `_price_batch_with_sources` reads it inside the spawned worker and ships it
  back in the existing `sources` dict.
- **B4 (pool)** `swingbot/config.py` gains nine restart-only keys;
  `swingbot/core/db/side_engine.py` picks sizes by role, uses its own pool
  timeout, and exposes the connection-budget check called once from
  `swingbot/bot_core.py` `setup_hook` in the `bot` role.
- **B3 (Discord)** `swingbot/commands/scanning/presence.py` keeps one
  healthcheck per hour (adopt from history, edit, one delete per tick);
  sync reads in `presence.py`, `loops.py` and every event-loop-reachable
  `side_connection` caller go through `asyncio.to_thread`; a static audit test
  pins the caller list.
- **B5 (yfinance)** `swingbot/core/market/session.py`
  `is_extended_session_open` gates `data._yf_download_quotes` and
  `data._yf_batch_prices`; new `swingbot/core/marketdata/yf_log_filter.py`
  filters two message shapes on the `yfinance` logger.

## Global Constraints

- Every function written or touched ends at cyclomatic complexity **< 15**
  (`python -m radon cc -s -n C <files>` prints nothing new for touched
  functions); `data_refresh.refresh_all` (17, legacy) is not touched.
  `_post_healthcheck` and `_session_scan_tick` stay < 15 via named helpers.
- **UTC is the `market_data/` intraday convention.** Daily, weekly and monthly
  frames stay naive and are never converted (`atomic_write_csv` itself is not
  changed: it writes every timeframe). Naive intraday input is read as UTC.
  `adjustments._as_datetime_index` keeps returning `like`'s timezone when
  `like` is tz-aware.
- No bar changes its instant; only the stored offset changes (no-lookahead).
- `config.PROCESS_ROLE` is **never defined by v260**; read it as
  `getattr(config, "PROCESS_ROLE", "local")`; tests set it with
  `monkeypatch.setattr(config, "PROCESS_ROLE", "<role>", raising=False)`.
  `local` and any unknown role size like `bot`. No v260 edit to
  `docker-compose.yml`.
- New pool keys are `hot_reloadable=False` and documented restart-only;
  `side_engine._get` rebuilds only when `(url, statement ms)` changes.
- `price_sources` keys: `alpaca`, `yfinance`, `yfinance-fallback`,
  `yfinance-old-print`, `cache`, `stale`, `none`; `telemetry.fallback_rate`
  and `telemetry.old_print_rate` are not edited.
- The yfinance filter drops exactly two shapes (`possibly delisted`; the
  newline-led failed-downloads summary); every other yfinance record passes.
- Never print, echo or log `TEST_DATABASE_URL`, `DATABASE_URL` or `.env`
  values; the CI URL uses the workflow's own throwaway service credentials.
- A task whose tests reach Postgres (`tests/db/`, V260-10, V260-11) runs
  `/replicate-prod-db` first and uses the shared `swing-db` container on port
  56789; never a per-task container.
- New `.env` keys get an `.env.example` entry in the same task
  (`tests/infra/test_env_example_sync.py`).
- New tests join existing suites (`tests/suites.toml`); no new `tests/`
  directory. Check `python scripts/dev/testrun.py suites` counts before adding
  to a suite near `max_tests`.
- Per-task verification is the narrow run
  (`python scripts/dev/testrun.py file <test>` or `suite <name>`); no task
  runs the full suite (CI does; V260-2 watches it).
- Each fix is its own scoped commit with its tests (spec § Rollout). Do not
  bump `VERSION.json` in a task; `/close-out` resolves `bot patch`
  (VERSION.json today: bot 2.20.3, ui 1.52.1; the spec's stamp is stale).
- Every new `except Exception` calls `swallowed(log, "<area>.<fn>", exc, ...)`
  or re-raises; the swallowed ratchet `BASELINE` in
  `tests/infra/test_swallowed_ratchet.py` must not rise.
- Spec citations corrected: `session_expiry._et_index` is
  `swingbot/core/planning/session_expiry.py:63`; `mfe_mae._naive_index` is
  `swingbot/core/analytics/mfe_mae.py:91`.

## Contracts

Final names and shapes; part writers must not change them.

**ci_skip_guard (V260-1)** — `scripts/dev/ci_skip_guard.py`
- `DB_SKIP_MARKER = "test database unreachable"`; `THRESHOLD = 0.05`.
- `db_skip_counts(junit_path: str) -> tuple[int, int]` — `(database skips, total tests)` over every `<testcase>` in the report; a skip counts when its `<skipped message=...>` (or text) contains `DB_SKIP_MARKER`.
- `main(argv: list[str] | None = None) -> int` — usage `ci_skip_guard.py <junit.xml> [--suite NAME]`; prints one count line (never a URL); returns 1 when `db_skips / total > THRESHOLD`, 0 otherwise (also 0 for an empty report).
- `scripts/dev/testrun.py`: new option `--junitxml PATH` on every mode, appended to the pytest invocation as `--junitxml=PATH`.
- `deploy.yml` `backend-test`: job-level `env: TEST_DATABASE_URL: postgresql+psycopg://swingbot:swingbot@127.0.0.1:55432/swingbot_test`; test step `python scripts/dev/testrun.py suite ${{ matrix.suite }} --junitxml junit-${{ matrix.suite }}.xml`; then step "DB skip guard (${{ matrix.suite }})" `if: success() || failure()` running `python scripts/dev/ci_skip_guard.py junit-${{ matrix.suite }}.xml --suite ${{ matrix.suite }}`.

**tz_index (V260-3)** — `swingbot/core/marketdata/tz_index.py` (pandas only, no swingbot imports)
- `to_utc_index(index) -> pd.DatetimeIndex` — tz-aware UTC; offsets of any kind (single, mixed, object dtype of tz-aware datetimes, strings) via `pd.to_datetime(index, utc=True)`; a naive input is localised as UTC.
- `to_naive_utc(index) -> pd.DatetimeIndex` — `to_utc_index(index).tz_localize(None)`.
- `COARSE_INTERVALS = frozenset({"daily", "weekly", "monthly", "1d", "1wk", "1mo"})`; `is_intraday(interval: str) -> bool` — `str(interval).strip().lower() not in COARSE_INTERVALS`.
- `utc_for_write(df: pd.DataFrame, interval: str) -> pd.DataFrame` — the input unchanged when `df` is None/empty or `not is_intraday(interval)`; else a copy with `index = to_utc_index(df.index)` and the original `index.name` kept.

**readers / writers (V260-4, V260-5)** — `swingbot/core/marketdata/data_store.py`
- `_normalize_cached` parses a non-DatetimeIndex with `to_naive_utc` and turns a tz-aware DatetimeIndex naive with `to_naive_utc` (UTC instant, not wall time); the `swallowed` branch stays for a truly unparseable index.
- `load_from_disk(ticker, interval, base_dir=DATA_DIR)`: for `is_intraday(interval)`, an index that is not a DatetimeIndex or carries offsets is returned as `to_utc_index`; daily and coarser are returned exactly as today.
- `_align_tz(a, b) -> tuple` — single definition: both indexes naive → returned unchanged (daily, `daily_delta.py:289`); otherwise both returned tz-aware UTC (naive side localised as UTC). `data_refresh._align_tz` becomes `from swingbot.core.marketdata.data_store import _align_tz` (name kept).
- Writes: `save_to_disk`, `update_cache` (both branches) and `data_refresh._merge_save` (both branches) pass the frame through `utc_for_write(frame, interval)` immediately before writing; the frame they return to callers is the merged frame (tz-aware UTC when either side was tz-aware).

**repair script (V260-6)** — `scripts/ops/repair_hourly_tz.py`
- `find_non_utc(base_dir: str) -> list[str]` — intraday CSVs (every `market_data/<interval>/*.csv` with `is_intraday(interval)`) whose index fails the plain `pd.to_datetime` parse or parses with any offset other than `+00:00`.
- `repair(path: str) -> None` — `<path>.bak` copy, then rewrite via `to_utc_index` + `atomic_write_csv`.
- `purge_bak(base_dir: str) -> int` — deletes `*.csv.bak` under the intraday folders, returns the count.
- `main(argv=None) -> int`; flags `--dry-run` (default) | `--apply` | `--purge-bak`, `--base-dir` (default `data_store.DATA_DIR`); prints counts only.

**price-source labels (V260-7, V260-8)**
- `swingbot/core/marketdata/providers/base.py`: `SOURCE_CACHE = "cache"`, `SOURCE_STALE = "stale"` (not added to `PRICE_SOURCES`).
- `swingbot/core/marketdata/data.py`: `_quote_sources(entries: dict) -> dict[str, str]` — `SOURCE_CACHE` when `entry.outcome != "fetched"` (so `shared-wait` too), else `router.last_source(t) or "none"`; `price_batch_sources() -> dict[str, str]` — a copy of the labels the last `get_current_price_batch` call recorded **in this thread** (`threading.local`), reset at the start of each `_price_batch_layer` call. Labels: layer entries via `_quote_sources`, spot tickers `router.last_source(t)`, a `_count_mode_display_hit` answer `SOURCE_CACHE` for every ticker, `_stale_batch_fallback` answers `SOURCE_STALE`. `MARKETDATA_LAYER=off` records nothing.
- `swingbot/core/scanning/fetch.py`: `_PRICE_SOURCE_KEYS = PRICE_SOURCES + (SOURCE_CACHE, SOURCE_STALE, "none")`; `_price_batch_with_sources` labels `labels.get(t) or router.last_source(t) or "none"` with `labels = data.price_batch_sources()`.

**config (V260-9)** — `swingbot/config.py`, category "Data Sources", beside `MARKETDATA_PG_TIMEOUT_MS`, all `type="number"`, `hot_reloadable=False`, help text says "restart-only"
- `MARKETDATA_PG_POOL_TIMEOUT_MS` default 1000, min 100, max 10000, step 50.
- `MARKETDATA_PG_POOL_BOT_SIZE` 2 / `MARKETDATA_PG_POOL_BOT_OVERFLOW` 3; `MARKETDATA_PG_POOL_ADMIN_SIZE` 1 / `MARKETDATA_PG_POOL_ADMIN_OVERFLOW` 3; `MARKETDATA_PG_POOL_REFRESHER_SIZE` 1 / `MARKETDATA_PG_POOL_REFRESHER_OVERFLOW` 1; `MARKETDATA_PG_POOL_WORKER_SIZE` 1 / `MARKETDATA_PG_POOL_WORKER_OVERFLOW` 1. Sizes min 1 max 10; overflows min 0 max 10; step 1.

**side_engine (V260-10, V260-11)** — `swingbot/core/db/side_engine.py`
- `ROLE_KEYS = {"bot": "BOT", "admin": "ADMIN", "refresher": "REFRESHER", "worker": "WORKER"}`.
- `role_limits(role: str) -> tuple[int, int]` — `(MARKETDATA_PG_POOL_<KEY>_SIZE, ..._OVERFLOW)`; unknown role → `bot`.
- `pool_limits() -> tuple[int, int]` — `role_limits("worker")` when `multiprocessing.parent_process()` is not None, else `role_limits(getattr(config, "PROCESS_ROLE", "local"))`.
- `_build(url: str, ms: int, size: int, overflow: int, pool_timeout_ms: int) -> Engine` — `pool_timeout=pool_timeout_ms / 1000.0`; statement/lock timeout stays `ms`.
- `_get()` sig `(url, ms)`; limits and `MARKETDATA_PG_POOL_TIMEOUT_MS` read at build.
- `side_connection()`: `sa.exc.TimeoutError` (pool wait) propagates **without** setting `_down_until`.
- `MAIN_POOL_PER_PROCESS = engine._POOL_SIZE + engine._MAX_OVERFLOW`; `connection_budget(scan_workers: int) -> int` — `3 * MAIN_POOL_PER_PROCESS + sum(role_limits(r)) for bot, admin, refresher + (scan_workers + 1) * sum(role_limits("worker"))`.
- `check_connection_budget(show_max_connections: Callable[[], int], *, scan_workers: int) -> bool` — logs one WARNING and returns True when the budget exceeds 80 % of `max_connections`; the line states that all containers are assumed to read the same `.env`; logs INFO and returns False otherwise; a failing callable is swallowed (`ops.side_engine_budget`) and returns False.
- `swingbot/bot_core.py` `setup_hook`: when `getattr(config, "PROCESS_ROLE", "local") == "bot"`, `await asyncio.to_thread(side_engine.check_connection_budget, _show_max_connections, scan_workers=int(config.SCAN_WORKERS))` where `_show_max_connections()` runs `SHOW max_connections` on the main engine.

**healthcheck (V260-12)**
- `swingbot/commands/scanning/notices.py`: `is_healthcheck_text(content: str) -> bool` — True when `content` starts with `f"{HEALTHCHECK_BADGE} **Healthcheck**"`.
- `swingbot/commands/scanning/presence.py`: module state `_healthcheck_current` (message or None), `_healthcheck_hour_bucket`, `_healthcheck_pending: list`, `_healthcheck_adopted: bool`; helpers `async _adopt_healthchecks(channel) -> None` (history `limit=25`, own messages with `is_healthcheck_text`; newest of the current hour adopted, the rest queued), `async _edit_or_post(channel, text: str) -> None`, `async _delete_one_pending() -> None`; `_post_healthcheck(channel, text)` keeps its signature.

**off-loop reads (V260-13, V260-14)**
- `presence._refresh_presence` calls `await asyncio.to_thread(_presence_text)`; `_check_session_transition` and `loops._session_scan_tick` call `await asyncio.to_thread(trade_log.get_stats)`.
- `tests/infra/test_side_connection_audit.py`: `AUDIT: dict[str, str]` mapping every non-test module that calls `side_connection` to `"to_thread"` (wrapped at its async boundary) or `"sync-only"` (no event-loop caller, reason in a comment); the test fails when `git grep -n side_connection` finds a module missing from it.

**session / yfinance (V260-15, V260-16)**
- `swingbot/core/market/session.py`: `EARLY_CLOSE_TAPE_CLOSE = dt.time(17, 0)`; `is_extended_session_open(now: dt.datetime | None = None) -> bool` — False on weekends and on non-sessions of `nyse_calendar()`; else `TAPE_OPEN <= et.time() < (EARLY_CLOSE_TAPE_CLOSE if is_early_close(d) else TAPE_CLOSE)`. `is_tape_open` unchanged.
- `swingbot/core/marketdata/data.py`: `_log_yf_miss(tickers: list, period: str, session_open: bool) -> None` — one INFO line `yfinance fallback: no 1m data for <tickers> (<period>, session=<open|closed>)`; `_yf_download_quotes` and `_yf_batch_prices` return `{}` without calling `yf_safe.download` when the session is closed (logging once with `session=closed`), and log once with `session=open` for tickers an in-session download left without a bar.
- `swingbot/core/marketdata/yf_log_filter.py`: `class YfNoiseFilter(logging.Filter)`; `install_yf_noise_filter() -> None` (idempotent, on `logging.getLogger("yfinance")`), called at import of `swingbot/core/marketdata/yf_safe.py`.

## Review Focus

- A daily CSV merged with a tz-aware fresh frame must stay naive (stored-shape change otherwise) — V260-5 pins `update_cache(..., "1d")` and `_merge_save(..., "daily")` round trips byte-identical.
- A file with one single non-UTC offset (`-05:00` only) must read as its UTC instant, not wall time — V260-4 (rewritten `test_archive_time_basis` case).
- A healthcheck from the previous hour found in history after a restart must be queued for delete, never adopted — V260-12.
- A QueuePool wait timeout must not trigger the 30 s "database down" back-off — V260-10.
- An early-close day after 17:00 ET counts as closed; 16:59 on that day is open — V260-15.

## Parallelisation

- **Spine (spec rollout order):** B6 first. V260-1 → V260-2 (V260-2 watches the CI run of V260-1's branch; its bound can stop the plan before B1-B5).
- **B1:** V260-3 → V260-4 → V260-5 (V260-4 and V260-5 both edit `data_store.py`). V260-6 after V260-3 (consumes `to_utc_index`, `is_intraday`); disjoint files from V260-4/5, may run beside them.
- **B2:** V260-7 → V260-8 (consumes `price_batch_sources`, `SOURCE_CACHE`, `SOURCE_STALE`).
- **B4:** V260-9 → V260-10 (consumes the pool keys) → V260-11 (same file `side_engine.py`; consumes `role_limits`).
- **B3:** V260-12 → V260-13 (same file `presence.py`). V260-14 is disjoint from both and may run beside them; it must merge before release because V260-10's 1000 ms pool wait is only safe once no event-loop caller waits on the pool (spec § B4).
- **B5:** V260-15 after V260-7 (both edit `data.py`); V260-16 after V260-15 (same `data.py` functions).
- **Groups that may run in parallel once their spine holds:** {B1 chain}, {V260-7, V260-8}, {V260-9..V260-11}, {V260-12, V260-13, V260-14}; B5 waits on V260-7 only.
- **V260-17** (release, production repair, Results) after every other task.

### Shared files with v261 (merge-conflict risk)

v261 (event logging) edits the same files; whichever plan merges second
rebases and keeps both changes:

| File | v260 task | v261 task |
|---|---|---|
| `swingbot/config.py` | V260-9 (pool Fields) | V261-1 (`PROCESS_ROLE`, `EVENTS_*`) |
| `docker-compose.yml` | none (read only by V260-17) | V261-1 |
| `swingbot/bot_core.py` | V260-11 (`setup_hook`) | V261-4, V261-6 |
| `swingbot/commands/scanning/loops.py` | V260-13 (`_session_scan_tick`) | V261-4, V261-12 |
| `swingbot/commands/scanning/ops_watch.py` | V260-14 | v261 emit sites (per its brief) |
| `swingbot/core/scanning/fetch.py` | V260-8 | V261-7 (`_counted_call`, `_run_bounded`) |
| `swingbot/core/marketdata/providers/router.py` | none (read only) | V261-8 (`_timed_call`) |
| `swingbot/core/marketdata/shared/layer.py`, `counters.py` | V260-14 (only if a caller there is wrapped) | V261-10 (`counters.warn_fail_open`) |

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V260-1 | CI runs the DB suites; JUnit DB-skip guard | 1 | sonnet | M `.github/workflows/deploy.yml`, M `scripts/dev/testrun.py`, C `scripts/dev/ci_skip_guard.py`, C `tests/dev/test_ci_skip_guard.py`, M `tests/dev/test_ci_db_image.py` | `ci_skip_guard.db_skip_counts`, `main`, `DB_SKIP_MARKER`, `THRESHOLD`; `testrun.py --junitxml` |
| V260-2 | First branch CI run: fix exposed DB-test failures (stop above 15) | 1 | opus | M the failing tests or code, one commit each (named in the commit); M `docs/superpowers/plans/2026-12-03-v260-production-bug-sweep_0-index.md` (`## Handoff` failure list) | — |
| V260-3 | `tz_index` helper | 1 | sonnet | C `swingbot/core/marketdata/tz_index.py`, C `tests/marketdata/test_tz_index.py` | `to_utc_index`, `to_naive_utc`, `COARSE_INTERVALS`, `is_intraday`, `utc_for_write` |
| V260-4 | Readers parse mixed offsets as UTC; consumer pins | 1 | opus | M `swingbot/core/marketdata/data_store.py`, M `tests/marketdata/test_archive_time_basis.py`, C `tests/marketdata/test_hourly_dst_readers.py` | `_normalize_cached` / `load_from_disk` UTC behaviour |
| V260-5 | One UTC `_align_tz`; intraday writes in UTC; daily untouched | 1 | opus | M `swingbot/core/marketdata/data_store.py`, M `swingbot/core/marketdata/data_refresh.py`, C `tests/marketdata/test_hourly_dst_writers.py` | collapsed `_align_tz(a, b)` |
| V260-6 | `repair_hourly_tz.py` dry-run / apply / purge-bak | 1 | sonnet | C `scripts/ops/repair_hourly_tz.py`, C `tests/scripts/test_repair_hourly_tz.py` | CLI `repair_hourly_tz.py --dry-run|--apply|--purge-bak [--base-dir]` |
| V260-7 | Per-ticker price labels from the layer `Entry` | 2 | sonnet | M `swingbot/core/marketdata/providers/base.py`, M `swingbot/core/marketdata/data.py`, C `tests/marketdata/test_price_batch_sources.py` | `SOURCE_CACHE`, `SOURCE_STALE`, `_quote_sources`, `price_batch_sources` |
| V260-8 | Scan telemetry counts `cache` / `stale`; worker path; rates inert | 2 | sonnet | M `swingbot/core/scanning/fetch.py`, C `tests/scanning/test_price_source_labels.py`, M `tests/scanning/test_scan_telemetry_sources.py` | `_PRICE_SOURCE_KEYS` with `cache`, `stale` |
| V260-9 | Side-pool config keys (restart-only) | 2 | haiku | M `swingbot/config.py`, M `.env.example`, C `tests/test_config_v260_keys.py`, M `tests/test_config_v171_keys.py` | `config.MARKETDATA_PG_POOL_*` (nine keys) |
| V260-10 | Role-sized side pool, own pool timeout, no back-off on pool wait | 2 | sonnet | M `swingbot/core/db/side_engine.py`, M `tests/db/test_side_engine.py`, C `tests/db/test_side_engine_roles.py` | `ROLE_KEYS`, `role_limits`, `pool_limits`, `_build(..., pool_timeout_ms)` |
| V260-11 | Startup connection-budget check (bot role) | 2 | sonnet | M `swingbot/core/db/side_engine.py`, M `swingbot/bot_core.py`, C `tests/db/test_side_engine_budget.py` | `MAIN_POOL_PER_PROCESS`, `connection_budget`, `check_connection_budget` |
| V260-12 | One healthcheck per hour: adopt, edit, one delete per tick | 3 | sonnet | M `swingbot/commands/scanning/presence.py`, M `swingbot/commands/scanning/notices.py`, M `tests/commands/test_healthcheck_cleanup.py`, C `tests/commands/test_healthcheck_hourly.py` | `notices.is_healthcheck_text`, presence helpers |
| V260-13 | Presence and scan-tick reads off the event loop | 3 | sonnet | M `swingbot/commands/scanning/presence.py`, M `swingbot/commands/scanning/loops.py`, C `tests/commands/test_presence_off_loop.py`, M `scripts/dev/complexity_baseline.json` | — |
| V260-14 | `side_connection` caller audit: event-loop callers via `to_thread` | 3 | sonnet | M `swingbot/commands/scanning/ops_watch.py`, M other loop-reachable callers the audit finds, C `tests/infra/test_side_connection_audit.py`, C `tests/commands/test_ops_watch_off_loop.py`, M `swingbot/commands/scanning/alerts.py`, M `swingbot/core/scanning/lifecycle_embeds.py` | `AUDIT` table |
| V260-15 | Extended-session helper; skip the 1m fallback off-session | 3 | sonnet | M `swingbot/core/market/session.py`, M `swingbot/core/marketdata/data.py`, C `tests/market/test_extended_session.py`, C `tests/marketdata/test_yf_fallback_session.py`, M `tests/conftest.py` | `EARLY_CLOSE_TAPE_CLOSE`, `is_extended_session_open`, `_log_yf_miss` |
| V260-16 | yfinance noise filter and our one INFO line | 3 | sonnet | C `swingbot/core/marketdata/yf_log_filter.py`, M `swingbot/core/marketdata/yf_safe.py`, M `swingbot/core/marketdata/data.py`, C `tests/marketdata/test_yf_log_filter.py` | `YfNoiseFilter`, `install_yf_noise_filter` |
| V260-17 | Release, production repair, verification and `## Results` | 3 | sonnet | M `docs/superpowers/specs/2026-12-02-v260-production-bug-sweep-design.md` | — |

## Context refs

```text
V260-1 | part: 1 | code: .github/workflows/deploy.yml, scripts/dev/testrun.py, scripts/dev/swing_db.py::local_url, tests/db/conftest.py, tests/dev/test_ci_db_image.py, tests/dev/test_testrun_db_preflight.py, +scripts/dev/ci_skip_guard.py, +tests/dev/test_ci_skip_guard.py | spec: B6: CI skips every DB-backed test; Rollout | needs: -
V260-2 | part: 1 | code: .github/workflows/deploy.yml, tests/db/conftest.py, scripts/dev/ci_skip_guard.py | spec: B6: CI skips every DB-backed test | needs: V260-1
V260-3 | part: 1 | code: +swingbot/core/marketdata/tz_index.py, swingbot/core/marketdata/adjustments.py::_as_datetime_index, +tests/marketdata/test_tz_index.py | spec: B1: hourly frames that span a DST change | needs: -
V260-4 | part: 1 | code: swingbot/core/marketdata/data_store.py::_normalize_cached, swingbot/core/marketdata/data_store.py::load_from_disk, swingbot/core/planning/session_expiry.py::_et_index, swingbot/core/analytics/mfe_mae.py::_naive_index, swingbot/core/planning/plan_manager.py::_cached_hourly, swingbot/core/scanning/telemetry.py, swingbot/core/scanning/analyze.py, swingbot/core/marketdata/daily_delta.py, tests/marketdata/test_archive_time_basis.py, +tests/marketdata/test_hourly_dst_readers.py | spec: B1: hourly frames that span a DST change | needs: V260-3
V260-5 | part: 1 | code: swingbot/core/marketdata/data_store.py::_align_tz, swingbot/core/marketdata/data_store.py::save_to_disk, swingbot/core/marketdata/data_store.py::update_cache, swingbot/core/marketdata/data_store.py::_fetch_merge_intraday, swingbot/core/marketdata/data_store.py::atomic_write_csv, swingbot/core/marketdata/data_refresh.py::_align_tz, swingbot/core/marketdata/data_refresh.py::_merge_save, swingbot/core/marketdata/adjustments.py::merge_adjusted, swingbot/core/marketdata/daily_delta.py, tests/marketdata/test_daily_delta.py, +tests/marketdata/test_hourly_dst_writers.py | spec: B1: hourly frames that span a DST change | needs: V260-4
V260-6 | part: 1 | code: +scripts/ops/repair_hourly_tz.py, swingbot/core/marketdata/data_store.py::cache_path, swingbot/core/marketdata/data_store.py::atomic_write_csv, swingbot/core/marketdata/training_data.py, +tests/scripts/test_repair_hourly_tz.py | spec: B1: hourly frames that span a DST change; Rollout | needs: V260-3
V260-7 | part: 2 | code: swingbot/core/marketdata/data.py::_marked_quotes, swingbot/core/marketdata/data.py::_price_batch_layer, swingbot/core/marketdata/data.py::_count_mode_display_hit, swingbot/core/marketdata/data.py::_stale_batch_fallback, swingbot/core/marketdata/data.py::get_current_price_batch, swingbot/core/marketdata/shared/kinds.py::Entry, swingbot/core/marketdata/shared/layer.py::_passthrough, swingbot/core/marketdata/providers/base.py, swingbot/core/marketdata/providers/router.py::last_source, +tests/marketdata/test_price_batch_sources.py | spec: B2: price-source telemetry counts cache hits as "none" | needs: -
V260-8 | part: 2 | code: swingbot/core/scanning/fetch.py::_price_batch_with_sources, swingbot/core/scanning/fetch.py::_merge_worker_counts, swingbot/core/scanning/fetch.py::_record_price_sources, swingbot/core/scanning/telemetry.py::old_print_rate, swingbot/core/scanning/telemetry.py::fallback_rate, swingbot/admin/api_v1/risk.py::_data_sources_summary, tests/scanning/test_scan_telemetry_sources.py, +tests/scanning/test_price_source_labels.py | spec: B2: price-source telemetry counts cache hits as "none" | needs: V260-7
V260-9 | part: 2 | code: swingbot/config.py, .env.example, tests/infra/test_env_example_sync.py, tests/test_config_v204_keys.py, +tests/test_config_v260_keys.py, tests/test_config_v171_keys.py | spec: B4: market-data DB pool too small for its callers | needs: -
V260-10 | part: 2 | code: swingbot/core/db/side_engine.py::pool_limits, swingbot/core/db/side_engine.py::_build, swingbot/core/db/side_engine.py::_get, swingbot/core/db/side_engine.py::side_connection, tests/db/test_side_engine.py, +tests/db/test_side_engine_roles.py | spec: B4: market-data DB pool too small for its callers | needs: V260-9
V260-11 | part: 2 | code: swingbot/core/db/side_engine.py, swingbot/core/db/engine.py, swingbot/bot_core.py::setup_hook, +tests/db/test_side_engine_budget.py | spec: B4: market-data DB pool too small for its callers | needs: V260-10
V260-12 | part: 3 | code: swingbot/commands/scanning/presence.py::_post_healthcheck, swingbot/commands/scanning/presence.py::_delete_healthcheck, swingbot/commands/scanning/notices.py::healthcheck_text, tests/commands/test_healthcheck_cleanup.py, tests/commands/test_system_notices.py, +tests/commands/test_healthcheck_hourly.py | spec: B3: Discord delete burst and event-loop blocking | needs: -
V260-13 | part: 3 | code: swingbot/commands/scanning/presence.py::_presence_text, swingbot/commands/scanning/presence.py::_refresh_presence, swingbot/commands/scanning/presence.py::_check_session_transition, swingbot/commands/scanning/loops.py::_session_scan_tick, tests/commands/test_loops_cooldown.py, +tests/commands/test_presence_off_loop.py, scripts/dev/complexity_baseline.json | spec: B3: Discord delete burst and event-loop blocking | needs: V260-12
V260-14 | part: 3 | code: swingbot/core/db/side_engine.py::side_connection, swingbot/commands/scanning/ops_watch.py::_read_held_view, swingbot/admin/events/broker.py, swingbot/core/marketdata/shared/counters.py::flush, swingbot/core/marketdata/shared/budget.py, swingbot/core/marketdata/shared/layer.py, +tests/infra/test_side_connection_audit.py, +tests/commands/test_ops_watch_off_loop.py, swingbot/commands/scanning/alerts.py, swingbot/core/scanning/lifecycle_embeds.py | spec: B3: Discord delete burst and event-loop blocking; B4: market-data DB pool too small for its callers | needs: -
V260-15 | part: 3 | code: swingbot/core/market/session.py::is_tape_open, swingbot/core/market/session.py::is_early_close, swingbot/core/market/session.py::nyse_calendar, swingbot/core/marketdata/data.py::_yf_download_quotes, swingbot/core/marketdata/data.py::_yf_batch_prices, swingbot/core/marketdata/data.py::_yf_quote_details, +tests/market/test_extended_session.py, +tests/marketdata/test_yf_fallback_session.py, tests/conftest.py | spec: B5: yfinance one-minute fallback outside the session | needs: V260-7
V260-16 | part: 3 | code: +swingbot/core/marketdata/yf_log_filter.py, swingbot/core/marketdata/yf_safe.py, swingbot/core/marketdata/data.py::_yf_download_quotes, +tests/marketdata/test_yf_log_filter.py | spec: B5: yfinance one-minute fallback outside the session | needs: V260-15
V260-17 | part: 3 | code: scripts/ops/repair_hourly_tz.py, docker-compose.yml, swingbot/config.py, docs/superpowers/specs/2026-12-02-v260-production-bug-sweep-design.md | spec: Rollout; Verification on production (after one full session, read-only); Results | needs: V260-2, V260-5, V260-6, V260-8, V260-11, V260-13, V260-14, V260-16
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-03-v260-production-bug-sweep_1-ci-and-hourly-tz.md` | V260-1..V260-6 | B6 CI database tests and skip guard; B1 UTC helper, readers, writers, repair script |
| 2 | `2026-12-03-v260-production-bug-sweep_2-telemetry-and-pool.md` | V260-7..V260-11 | B2 price-source labels; B4 pool keys, role sizing, budget check |
| 3 | `2026-12-03-v260-production-bug-sweep_3-discord-yfinance-release.md` | V260-12..V260-17 | B3 healthcheck and off-loop reads; B5 session gate and log filter; release and production check |

## Spec coverage

| Spec section | Tasks |
|---|---|
| B1 helper, readers, consumers table | V260-3, V260-4 |
| B1 writers, one `_align_tz`, merge test, round trip | V260-5 |
| B1 repair script, `.bak` ignored, `--purge-bak` | V260-6, V260-17 |
| B2 labels from `Entry.outcome`, `stale`, worker path, rates unchanged | V260-7, V260-8 |
| B3 healthcheck one per hour, restart adoption | V260-12 |
| B3 `to_thread` for presence, tick, every loop-reachable `side_connection` caller | V260-13, V260-14 |
| B4 role sizes, restart-only keys, pool timeout, ten-thread test, budget check | V260-9, V260-10, V260-11 |
| B5 session gate, early close, filter, one INFO line | V260-15, V260-16 |
| B6 `TEST_DATABASE_URL`, skip guard, exposed failures and the 15 bound | V260-1, V260-2 |
| Rollout, Verification on production, Results | V260-17 |

## Handoff

Decisions taken at plan time (binding for part writers and implementers):

- **`PROCESS_ROLE` ownership.** v261's V261-1 owns `config.PROCESS_ROLE`
  (`SWINGBOT_CONTAINER`, default `"local"`) and the three compose lines.
  v260 never adds them, reads the role with `getattr(..., "local")`, and sizes
  `local` and unknown roles like `bot`. Either plan may merge first; v260's
  **release** waits for V261-1: V260-17 step 1 checks
  `git grep -n "^PROCESS_ROLE = " swingbot/config.py` and the three
  `SWINGBOT_CONTAINER` lines in `docker-compose.yml` on `main`; if missing it
  stops and asks the partner to implement V261-1 alone first (a self-contained
  haiku task in `2026-12-03-v261-event-logging_1-writer-core.md`). Without it,
  admin and refresher would size like `bot` and the budget check would never
  run. The spec's Rollout item 4 phrase "the `SWINGBOT_CONTAINER` compose line
  is inert" applies to v261's line.
- **Budget check runs for role `bot` only; `local` skips it.** Dev and test
  processes have no three-container layout, so the sum would be meaningless
  against a dev database; tests call `check_connection_budget` directly with
  an injected `show_max_connections`.
- **Worker process count** in the budget is `SCAN_WORKERS + 1`: each scan
  thread can hold one `_run_bounded` child (`fetch.py:219`,
  `max_workers=1` per call) plus the trade monitor's quote worker
  (`plan_manager.py:2061`). Admin runs one gunicorn worker
  (`deploy/gunicorn.conf.py:20`); refresher one process.
- **Restart-only is enforced by code:** `_get`'s signature drops the limits,
  so SIGHUP never resizes the live pool (the brief found the old sig rebuilt
  on any change).
- **B1 interval rule:** conversion is decided by `is_intraday(interval)` in
  the writer, never inside `atomic_write_csv`; `_align_tz` passes two naive
  frames through untouched, which keeps `daily_delta.py:289` naive-safe.
  `_merge_save` and `update_cache` convert at the write in **both** the
  no-existing-file and merge branches.
- **B2 label rules beyond the spec's text:** `shared-wait` → `cache` (literal
  spec rule: outcome is not `fetched`); `MARKETDATA_LAYER=off` records nothing
  and `fetch.py` falls back to `router.last_source` exactly as today; the
  `count`-mode display short-circuit → `cache`. Spot metals keep the router's
  label (`spot`, which `_PRICE_SOURCE_KEYS` still maps to `none` as today).
- **Risk page:** neither the Risk API (`risk._data_sources_summary` returns a
  rate, not buckets) nor the frontend lists `price_sources` buckets today, so
  there is nothing to extend; V260-8 pins that the pooled rate is unchanged
  over mixed old/new rows. No UI change (spec adds no UI scope).
- **v261 `quotes.summary`:** v261's `emit_quotes_summary` reads
  `fetch_stats()["price_sources"]`; once V260-8 lands the dict carries
  `cache` and `stale`. The v261 part-3 writer must treat them as priced
  (`cache`) and priced-but-stale (`stale`), not `missing`.
- **B5 scope:** both `_yf_download_quotes` and `_yf_batch_prices` (the
  spec's `data.py:440`) are gated. A new `is_extended_session_open` sits
  beside `is_tape_open`, which keeps its callers (`alpaca_provider.py:83`,
  `session.py:256`) and its no-early-close behaviour. An off-session skip logs
  the INFO line once per call with `session=closed`.
- **Healthcheck marker** is the existing text prefix
  `f"{HEALTHCHECK_BADGE} **Healthcheck**"` (`notices.py:20,151,171`), read
  through `notices.is_healthcheck_text`; no new constant in the message.
- **CI on a branch:** `deploy.yml` triggers on `push` to `main` and
  `workflow_dispatch`; publish/hold/cleanup/deploy are gated on
  `refs/heads/main`. V260-2 pushes the branch and runs
  `gh workflow run deploy.yml --ref <branch>`, which runs tests and builds but
  never deploys. The 15-failure / design-decision bound stops the plan before
  V260-3 and asks the partner (AskUserQuestion) whether to split.
- **Spec mis-citations** corrected in Global Constraints
  (`session_expiry`, `mfe_mae` module paths).
- **Risk page buckets (partner, 2026-12-03):** no UI in v260. The spec line
  "the Risk page lists the two new buckets" is not built; v260 adds the
  `cache`/`stale` buckets to the stats only, and price sources become
  visible through v261's `quotes.summary` (System > Events).
- **Accepted risk (controller, 2026-12-03):** `_normalize_cached` reads any
  tz-aware timestamp as its UTC instant without knowing the interval, so a
  daily file stored with a non-US offset would shift date. No daily writer
  stores tz-aware dates today; left open rather than widening the contract.
- **Known limit (controller, 2026-12-03):** `is_extended_session_open` uses
  `nyse_calendar()`, covered through 2030 (`NYSE_LAST_YEAR_COVERED`); past that
  the 1m fallback never runs. Not addressed in v260.
- **Swallowed tag:** V260-11 uses `ops.side_engine_budget` (the ratchet TAG_RE
  allows only scan|marketdata|earnings|runstate|ops prefixes).

- **V260-2 result (2026-12-09).** Branch CI run 48268570914 (workflow_dispatch on the plan branch, V260-1 at 62de03f4a): all jobs green, `ci_skip_guard` printed `db_skips=0` for all 32 suites. Exposed DB-test failures: none. B1-B5 proceed.
