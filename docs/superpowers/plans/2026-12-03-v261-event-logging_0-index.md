# v261 — Event logging: daily JSONL event files, a fixed catalogue, and a reader (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor · ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md)
**Brief:** `.superpowers/briefs/2026-12-03-v261-event-logging.md`
**Depends on:** nothing unshipped. v261 owns a minimal, v260-compatible `config.PROCESS_ROLE` (see `## Handoff`).

## Goal

The next two specs of the 2026-12-02 program promise numbers this system
cannot produce today. Spec 3 (fetch path and quote freshness for ~150
tickers) has to show provider latency, quote age and rate-limit headroom per
provider; spec 4 (alert and exit latency) has to show signal→post and
touch→detect times. Today the only machine-readable record is one telemetry
row per scan: logs are plain text that rotates away after about two weeks,
provider calls carry no latency, Discord 429s exist only as discord.py
warnings, the refresher logs to stdout only, and a fetch worker spawned by
`_run_bounded` loses the scan id it was working for.

Once this plan ships, every container (bot, admin, refresher, spawned fetch
workers and the host backup crons) appends one JSON line per notable event
to a shared daily file, `logs/events/events-YYYY-MM-DD.jsonl`, keyed by the
New York market date. A fixed catalogue of ten event names pins each event's
required fields, so a later spec fills values without renaming anything. A
summariser reads the newest 1, 5 or 10 files and folds them into provider
latency, rate-limit hits, budget fail-opens, quote freshness, scan and alert
latency and the top errors; an operator CLI prints it on the VM and a new
System › Events tab shows it on phone, tablet and desktop.

The idea is deliberately small: many writers append whole lines with one
`O_APPEND` write each, no lock and no database; weekends write nothing; the
bot alone prunes to the newest ten weekday files; the writer never raises
into its caller and a hot-reloadable `EVENTS_ENABLED` switch stops it without
a redeploy. Under pytest an autouse fixture makes the catalogue strict, so a
mis-shaped emit fails a test instead of shipping.

It leaves the text logs, the scan telemetry row, every trading decision and
every threshold alone: this is observability only, `Edge: none (integrity)`.
Precise `signal_to_post_s` / `touch_to_detect_s` and per-quote ages stay with
specs 4 and 3; this plan carries the fields. Success is measured after one
full weekday on production: events written per container, file size,
`provider.call` p50/p95 per provider, `ratelimit.hit` counts and
`lines_skipped` recorded in the spec's `## Results`, plus one cold 10-day
summary timed at ≤ 3 s on the VM.

## Architecture

- **Writer** `swingbot/core/infra/events.py`: `emit(name, **fields)` resolves
  settings (`config.EVENTS_ENABLED`, `config.PROCESS_ROLE`, `config.EVENTS_DIR`,
  `logsetup.scan_id_var`) and calls `record(...)`, the low-level writer the
  host CLI also uses. Module-level imports are stdlib plus three leaf modules
  (`swallowed`, `logsetup`, `event_catalogue`); `swingbot.config` is imported
  lazily, so `scripts/ops/emit_event.py` runs under host `python3`.
- **Catalogue** `swingbot/core/infra/event_catalogue.py`: frozen
  `{name: required fields}` plus the allowed enum values.
- **Handlers** `swingbot/core/infra/event_handlers.py`: an ERROR+ handler on
  the root logger (`error` events, de-duplicated) and a WARNING handler on
  `discord.http` (`ratelimit.hit`, service `discord`), installed idempotently
  by bot, admin and refresher.
- **Emit sites**: provider router + yfinance wrapper through one shared
  `swingbot/core/marketdata/call_events.py`; `counters.warn_fail_open`; scan
  end and live-price phase through `swingbot/core/scanning/scan_events.py`;
  alert delivery; position monitor; refresher steps; backup scripts.
- **Reader** `swingbot/core/infra/events_summary.py` (`summarize`, memoised per
  file, one aggregator per section) → CLI `scripts/ops/events_report.py`, route
  `GET /api/v1/system/events/summary` in `swingbot/admin/api_v1/system_events.py`,
  and the Angular `EventsTab` in `frontend/src/app/workspaces/system/`.

## Global Constraints

- Every function written or touched ends at cyclomatic complexity **< 15**
  (`python -m radon cc -s -n C <files>` prints nothing for touched functions);
  `run_scan` / `_sync_run_scan` only gain one-line calls to helpers.
- The writer **never raises into its caller** except a catalogue violation in
  strict mode; every new `except Exception` calls
  `swallowed(log, "<area>.<fn>", exc, ...)` or re-raises. `BASELINE = 227` in
  `tests/infra/test_swallowed_ratchet.py` must not rise (it may fall: lower it
  to the measured value in the task that lowers it).
- New `swallowed` tags start with `infra.`; `TAG_RE` gains `infra` in V261-3.
- Line cap **4000 bytes of UTF-8**, always valid JSON; `"truncated": true` when
  a field was cut.
- File name `events-YYYY-MM-DD.jsonl`, date = `ts` converted with
  `zoneinfo.ZoneInfo("America/New_York")`; Saturday/Sunday NY dates write
  nothing (every event); weekday exchange holidays still write.
- Tests inject the clock (`events._clock`) and never depend on the system zone.
- Concurrency test is `skipif(sys.platform != "linux")`.
- Strict mode is never relaxed to make a test pass: fix the emit site's fields.
- `events.py`, `event_catalogue.py`, `swallowed.py`, `logsetup.py` stay
  importable without third-party packages (host `python3`).
- Only the bot prunes; `keep_weekdays=10`; prune by the filename date, never
  mtime; files not matching the exact pattern are never touched.
- Route `days` ∈ `ALLOWED_DAYS = (1, 5, 10)` else 400; CLI `--days` takes any
  positive integer (its help says so).
- The Events tab never auto-polls; Settings stays the landing tab.
- UI: phone one column, tablet 2 columns, desktop 4 cards in a row via a
  **container query on the tab body**; every interactive target ≥ 44 px; no
  sideways scroll at 390 / 768 / 1440 nor at 1024 with the dock open.
- Missing values render "n/a" in muted text, never 0.
- Per-task verification is the narrow run
  (`python scripts/dev/testrun.py file <test>` or `suite <name>`, frontend
  `npx vitest run <spec>` from `frontend/`); no task runs the full suite.
- New `tests/infra/` files join the `infra` suite (276 / 1200 tests today).
- Do not bump `VERSION.json` in a task; `/close-out` resolves the bump.

## Contracts

Final names and shapes; part writers must not change them.

**config (V261-1)**
- `config.PROCESS_ROLE: str` — `os.environ.get("SWINGBOT_CONTAINER", "").strip().lower() or "local"`; computed once at import, not a `Field`, not in `.env.example`.
- `config.EVENTS_DIR = os.path.join(LOG_DIR, "events")`; `config.REFRESHER_LOG_FILE = os.path.join(LOG_DIR, "refresher.log")`.
- `Field("EVENTS_ENABLED", "EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)", type="checkbox", default="true", hot_reloadable=True, help=...)` → `config.EVENTS_ENABLED: bool`.
- `docker-compose.yml`: `SWINGBOT_CONTAINER: bot|admin|refresher` in each service's `environment:`.

**event_catalogue (V261-2)**
- `CATALOGUE: Mapping[str, frozenset[str]]` (a `MappingProxyType`), the ten names and required fields of the spec table, verbatim.
- `PROVIDER_KINDS = ("bars", "quotes", "intraday", "fundamentals")`, `CALL_OUTCOMES = ("ok", "empty", "error", "timeout", "ratelimited")`, `RATELIMIT_SERVICES = ("alpaca", "yfinance", "discord")`, `EXIT_KINDS = ("stop", "target", "time")`.
- `problem(name: str, fields: Mapping[str, object]) -> str | None` — `None` when catalogued and complete, else a one-line description (`"unknown event 'x'"`, `"event 'x' missing: a, b"`).

**events (V261-2, V261-3, V261-4)**
- `MAX_LINE_BYTES = 4000`; `NY = ZoneInfo("America/New_York")`; `FILE_RE = re.compile(r"^events-(\d{4}-\d{2}-\d{2})\.jsonl$")`.
- `_clock: Callable[[], datetime]` (UTC-aware now; tests monkeypatch it).
- `ny_date(ts: datetime) -> date`; `is_weekend(d: date) -> bool`; `file_name(d: date) -> str`.
- `build_line(name: str, fields: dict, *, ts: datetime, container: str, scan_id: str) -> bytes` — `{"ts", "event", "container", "pid", "scan_id", **fields}` + `\n`, ≤ `MAX_LINE_BYTES`.
- `record(name: str, fields: dict, *, container: str, events_dir: str, now: datetime | None = None, scan_id: str | None = None) -> bool` — True when a line was written.
- `emit(name: str, **fields) -> None`.
- `class EventCatalogueError(ValueError)`; `set_strict(flag: bool) -> None`; `strict() -> bool`.
- `prune(events_dir: str, keep_weekdays: int = 10) -> list[str]` (deleted paths); `prune_if_new_day(now: datetime | None = None) -> bool` (prunes `config.EVENTS_DIR` on first call and on each NY date change).
- swallowed tag `infra.events.emit`.

**event_handlers (V261-5, V261-6)**
- `class ErrorEventHandler(logging.Handler)` (level ERROR; `WINDOW_S = 300`); `class DiscordRateLimitHandler(logging.Handler)` (level WARNING); `install_event_handlers() -> None` (idempotent, marker attribute `_swingbot_events`); `uninstall_event_handlers() -> None`.
- `error` fields: `logger`, `exc_type` (exception class name, else the record's `levelname`), `message` (`record.getMessage()`, ≤ 500 chars). De-dup key `(scan_id, logger, exc_type, record.msg)` inside a scan, `(logger, exc_type, record.msg)` per 300 s outside.
- `ratelimit.hit` from discord: `service="discord"`, `endpoint="<METHOD> <path>"` (`https://discord.com/api/v10` prefix stripped), `retry_after_s: float`.

**scan_id (V261-7)**: `fetch._counted_call(scan_id: str, fn, *args)`; `_run_bounded` submits `(_counted_call, scan_id_var.get(), fn, *args)`; no caller changes.

**call_events (V261-8)** `swingbot/core/marketdata/call_events.py`
- `http_status(exc: BaseException | None) -> int | None` (own or `__cause__`'s `status_code`/`status`).
- `outcome_of(exc: BaseException | None, result: object, *, late: bool) -> str` → one of `CALL_OUTCOMES`.
- `emit_call(provider: str, kind: str, symbols: int, started: float, outcome: str, status: int | None) -> None` (`started` = `time.monotonic()` at call start).
- `emit_ratelimit(service: str, endpoint: str, retry_after_s: float | None) -> None`.

**scan_events (V261-11)** `swingbot/core/scanning/scan_events.py`
- `mark_scan_started(now: float | None = None) -> None`; `seconds_since_scan_start(now: float | None = None) -> float | None` (wall clock, `time.time()`).
- `quotes_summary(sources: Mapping[str, int], ages_s: Sequence[float] = ()) -> dict` → `{"by_source": {src: n, ...without "none"}, "age_s_p50", "age_s_p95", "age_s_max", "missing"}` (ages `None` when empty).
- `emit_quotes_summary(sources, ages_s=()) -> None`; `emit_scan_finished(scan_stats: Mapping) -> None`.

**percentiles (V261-11)** `swingbot/core/infra/percentiles.py`: `percentile(values: Sequence[float], q: float) -> float | None` (linear interpolation between closest ranks, `q` in 0..100, `None` for no values, rounded to 3 dp).

**events_summary (V261-15, V261-16)**
- `ALLOWED_DAYS: tuple[int, ...] = (1, 5, 10)`; `TOP_ERRORS = 10`.
- `summarize(events_dir: str, days: int = 1, date: str | None = None) -> dict`, shape:

```python
{
  "files": ["2026-12-03", "2026-12-02"],       # dates read, newest first
  "files_failed": ["2026-12-01"],               # unreadable
  "lines_skipped": 0,
  "providers": [{"provider": "alpaca", "kind": "bars", "calls": 12,
                 "latency_ms_p50": 210.0, "latency_ms_p95": 480.0,
                 "outcomes": {"ok": 11, "error": 1}}],
  "ratelimits": [{"service": "discord", "endpoint": "POST /channels/{id}/messages", "hits": 2}],
  "budget_failed_open": [{"operation": "quotes.take", "count": 3}],
  "freshness": {"scans": 4, "age_s_p50": None, "age_s_p95": None,
                "by_source": {"alpaca": 300, "yfinance": 40}, "missing": 6},
  "scan": {"scans": 4, "duration_s_p50": 61.2, "duration_s_p90": 75.0,
           "phases": [{"phase": "crawl", "p50": 20.1, "p90": 25.0}]},
  "latency": {"signal_to_post_s": {"n": 3, "p50": 70.1, "p90": 88.0},
              "touch_to_detect_s": {"n": 0, "p50": None, "p90": None}},
  "errors": [{"exc_type": "KeyError", "logger": "swingbot.x", "message": "...",
              "count": 5, "first_seen": "2026-12-03T14:30:00+00:00",
              "last_seen": "2026-12-03T15:02:11+00:00"}],
}
```
- `render(summary: dict) -> str` in `scripts/ops/events_report.py`; `main(argv: list[str] | None = None) -> int`.

**API (V261-18)**: `GET /api/v1/system/events/summary?days=1|5|10` → the dict above (200); bad `days` → `error("invalid", "days must be one of [1, 5, 10]", 400)`; summariser exception → `error("unavailable", "Could not read the event files", 500)` and a logged swallow (`infra.events_summary.route`).

**Logs source (V261-19)**: `_LOG_SOURCES = ("bot", "admin", "refresher")`; frontend `LogSource = 'bot' | 'admin' | 'refresher'`.

**Frontend (V261-20..V261-23)**
- `models.ts`: `EventsSummary` (mirrors the dict above, `number | null` for percentiles) plus `EventProviderRow`, `EventRateLimitRow`, `EventBudgetRow`, `EventErrorRow`, `EventLatencyStat`.
- `api-client.ts`: `eventsSummary(days: EventRange): Observable<EventsSummary>`.
- `system.store.ts`: `EVENT_RANGES = [1, 5, 10] as const`; `type EventRange`; `eventRangeFrom(raw: string | null | undefined): EventRange` (default 1); store members `eventsState: Signal<{ status: 'idle' | 'loading' | 'ok' | 'error'; data: EventsSummary | null; error: string | null }>`, `loadEvents(range: EventRange): void`; `SYSTEM_TABS = ['scan', 'providers', 'events', 'settings', 'logs', 'users']`.
- `system.ts`: `TABS` adds `{ id: 'events', label: 'Events' }` after Providers; `TAB_ACTION.events = null`; `@case ('events') { <sb-events-tab [range]="range()" (rangeChange)="goToRange($event)" /> }`; `range = computed(...)` from `?range=`; `goToRange(range: EventRange)` merges `range` (null for 1).
- `ui/segmented.ts`: `semantics = input<'group' | 'radiogroup'>('group')`.
- `workspaces/system/events-tab.ts`: `selector: 'sb-events-tab'`, `range = input.required<EventRange>()`, `rangeChange = output<EventRange>()`; table id `system-events-top-errors`.

## Parallelisation

- **Sequential spine:** V261-1 → V261-2 → V261-3. V261-2 consumes `config.EVENTS_*`/`PROCESS_ROLE`; V261-3 edits `events.py` and adds the strict fixture every later emit test relies on.
- **Group A (parallel, after V261-3):** V261-4 (`events.py` prune, `bot_core.py`, `loops.py`), V261-5 (`event_handlers.py`), V261-7 (`fetch.py`), V261-8 (`call_events.py`, `router.py`), V261-10 (`counters.py`), V261-11 (`percentiles.py`, `scan_events.py`, `scan_run.py`), V261-14 (`emit_event.py`, backup scripts), V261-21 (`ui/segmented.ts`). Disjoint files; each consumes only the V261-1..V261-3 contracts.
- **Sequential edges:**
  - V261-4 and V261-12 both edit `swingbot/commands/scanning/loops.py` → V261-12 after V261-4.
  - V261-6 after V261-5 (same file `event_handlers.py`; installs the handler V261-5 creates). V261-6 edits `bot_core.py`, which V261-4 also edits → V261-6 after V261-4.
  - V261-9 after V261-8 (consumes `call_events`).
  - V261-12 after V261-11 (`seconds_since_scan_start`); V261-15 after V261-11 (`percentiles.percentile`).
  - V261-13 after V261-6 (calls `install_event_handlers`).
  - V261-16 after V261-15 (same file); V261-17 and V261-18 after V261-16 (consume the full `summarize` shape).
  - V261-19 after V261-3 (both edit `tests/infra/test_swallowed_ratchet.py`: V261-3 the tag regex, V261-19 may lower `BASELINE`) and after V261-13 (`config.REFRESHER_LOG_FILE` written by the refresher).
  - V261-20 after V261-19 (both edit `system.store.ts` and `api-client.ts`).
  - V261-22 after V261-20 and V261-21; V261-23 after V261-22 (same component); V261-24 after release.
- **Group B (parallel):** V261-17 and V261-18 (CLI vs route, disjoint files); V261-12 and V261-13 once their edges hold (disjoint files); V261-21 alongside any backend task.

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V261-1 | Process role, event settings, compose identity | 1 | haiku | M `swingbot/config.py`, M `.env.example`, M `docker-compose.yml`, C `tests/infra/test_events_config.py` | `config.PROCESS_ROLE`, `config.EVENTS_ENABLED`, `config.EVENTS_DIR`, `config.REFRESHER_LOG_FILE` |
| V261-2 | Catalogue and the line writer (`record`/`emit`, NY date, weekend, truncation) | 1 | sonnet | C `swingbot/core/infra/event_catalogue.py`, C `swingbot/core/infra/events.py`, C `tests/infra/test_events_writer.py`, C `tests/infra/test_event_catalogue.py` | `CATALOGUE`, enum tuples, `problem`, `build_line`, `record`, `emit`, `ny_date`, `is_weekend`, `file_name`, `FILE_RE`, `_clock` |
| V261-3 | Never break the caller: strict mode, uncatalogued, swallow, re-entrancy, concurrency | 1 | opus | M `swingbot/core/infra/events.py`, M `tests/conftest.py`, M `tests/infra/test_swallowed_ratchet.py`, C `tests/infra/test_events_failures.py`, C `tests/infra/test_events_concurrency.py` | `EventCatalogueError`, `set_strict`, `strict`, autouse fixture `_events_strict_sandbox`, tag `infra.events.emit` |
| V261-4 | Retention: `prune` and the date-change trigger | 1 | sonnet | M `swingbot/core/infra/events.py`, M `swingbot/bot_core.py`, M `swingbot/commands/scanning/loops.py`, C `tests/infra/test_events_prune.py` | `prune`, `prune_if_new_day` |
| V261-5 | `error` handler with per-scan / 5-minute de-dup | 1 | sonnet | C `swingbot/core/infra/event_handlers.py`, C `tests/infra/test_event_error_handler.py` | `ErrorEventHandler` |
| V261-6 | Discord rate-limit handler and handler install in bot/admin | 1 | sonnet | M `swingbot/core/infra/event_handlers.py`, M `swingbot/bot_core.py`, M `admin_ui.py`, C `tests/infra/test_event_discord_handler.py`, M `tests/conftest.py` | `DiscordRateLimitHandler`, `install_event_handlers`, `uninstall_event_handlers` |
| V261-7 | `scan_id` across the process boundary | 2 | sonnet | M `swingbot/core/scanning/fetch.py`, C `tests/scanning/scan_id_probe.py`, C `tests/scanning/test_run_bounded_scan_id.py`, M `tests/infra/test_swallowed.py` | `_counted_call(scan_id, fn, *args)` |
| V261-8 | `provider.call` / `ratelimit.hit` in the provider router | 2 | opus | C `swingbot/core/marketdata/call_events.py`, M `swingbot/core/marketdata/providers/router.py`, C `tests/marketdata/test_call_events.py`, C `tests/marketdata/test_router_call_events.py` | `http_status`, `outcome_of`, `emit_call`, `emit_ratelimit` |
| V261-9 | `provider.call` / `ratelimit.hit` in the yfinance safe wrapper | 2 | sonnet | M `swingbot/core/marketdata/yf_safe.py`, C `tests/marketdata/test_yf_safe_call_events.py` | — |
| V261-10 | `budget.failed_open` before the de-dup | 2 | haiku | M `swingbot/core/marketdata/shared/counters.py`, M `tests/marketdata/test_shared_counters.py` | — |
| V261-11 | `scan.finished` and `quotes.summary` from the scan | 3 | sonnet | C `swingbot/core/infra/percentiles.py`, C `swingbot/core/scanning/scan_events.py`, M `swingbot/core/scanning/scan_run.py`, C `tests/infra/test_percentiles.py`, C `tests/scanning/test_scan_events.py` | `percentile`, `mark_scan_started`, `seconds_since_scan_start`, `quotes_summary`, `emit_quotes_summary`, `emit_scan_finished` |
| V261-12 | `alert.posted` and `exit.detected` | 3 | sonnet | M `swingbot/commands/scanning/alerts.py`, M `swingbot/commands/scanning/loops.py`, C `tests/commands/test_latency_events.py` | — |
| V261-13 | Refresher log file, handlers and `refresher.job` | 3 | sonnet | M `swingbot/refresher/__main__.py`, M `swingbot/refresher/loop.py`, C `tests/refresher/test_refresher_events.py`, M `tests/refresher/test_loop.py` | — |
| V261-14 | Host CLI `emit_event.py` and backup scripts | 3 | sonnet | C `scripts/ops/emit_event.py`, M `scripts/ops/pitr_backup.sh`, M `scripts/ops/backup_db.sh`, C `tests/scripts/test_emit_event.py` | CLI `emit_event.py NAME --container C key=value...` |
| V261-15 | Summariser core: file choice, parse, memo, providers / rate limits / budgets | 4 | opus | C `swingbot/core/infra/events_summary.py`, C `tests/infra/test_events_summary.py` | `ALLOWED_DAYS`, `TOP_ERRORS`, `summarize` (partial sections) |
| V261-16 | Summariser sections: freshness, scan, latency, top errors | 4 | sonnet | M `swingbot/core/infra/events_summary.py`, C `tests/infra/test_events_summary_sections.py` | `summarize` full shape |
| V261-17 | Operator CLI `events_report.py` | 4 | haiku | C `scripts/ops/events_report.py`, C `tests/scripts/test_events_report.py` | `render`, `main` |
| V261-18 | Admin route `/system/events/summary` | 4 | sonnet | C `swingbot/admin/api_v1/system_events.py`, M `swingbot/admin/api_v1/__init__.py`, M `tests/admin/access_expectations.py`, C `tests/admin/test_api_v1_system_events.py` | the route |
| V261-19 | Logs page `refresher` source (API + UI) | 4 | sonnet | M `swingbot/admin/api_v1/system.py`, M `swingbot/admin/helpers.py`, M `tests/infra/test_swallowed_ratchet.py`, C `tests/admin/test_api_v1_system_logs_refresher.py`, M `frontend/src/app/stores/system.store.ts`, M `frontend/src/app/workspaces/system/logs-tab.ts`, M `frontend/src/app/workspaces/system/logs-tab.spec.ts` | `LogSource` incl. `'refresher'` |
| V261-20 | Events data path and tab wiring (types, client, store, shell, `?range=`) | 5 | sonnet | M `frontend/src/app/api/models.ts`, M `frontend/src/app/api/api-client.ts`, M `frontend/src/app/stores/system.store.ts`, M `frontend/src/app/stores/system.store.spec.ts`, M `frontend/src/app/workspaces/system/system.ts`, M `frontend/src/app/workspaces/system/system.spec.ts`, C `frontend/src/app/workspaces/system/events-tab.ts` (stub) | `EventsSummary` types, `eventsSummary`, `EVENT_RANGES`, `EventRange`, `eventRangeFrom`, `eventsState`, `loadEvents`, `goToRange` |
| V261-21 | `sb-segmented` radiogroup semantics | 5 | haiku | M `frontend/src/app/ui/segmented.ts`, M `frontend/src/app/ui/segmented.spec.ts` | `semantics` input |
| V261-22 | Events tab: range control, four cards, loading / empty / error / partial | 5 | sonnet | M `frontend/src/app/workspaces/system/events-tab.ts`, C `frontend/src/app/workspaces/system/events-tab.component.scss`, C `frontend/src/app/workspaces/system/events-tab.spec.ts` | `EventsTab` |
| V261-23 | Top errors table, responsive grid, layout audit | 5 | sonnet | M `frontend/src/app/workspaces/system/events-tab.ts`, M `frontend/src/app/workspaces/system/events-tab.component.scss`, M `frontend/src/app/workspaces/system/events-tab.spec.ts`, M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | — |
| V261-24 | Production check and `## Results` | 5 | sonnet | M `docs/superpowers/specs/2026-12-02-v261-event-logging-design.md`, M `frontend/src/app/workspaces/system/events-tab.ts` | — |

## Context refs

```text
V261-1 | part: 1 | code: swingbot/config.py, swingbot/config.py::Field, .env.example, docker-compose.yml, tests/infra/test_env_example_sync.py, tests/infra/test_config_ops_alerts.py, +tests/infra/test_events_config.py | spec: Writer: `swingbot/core/infra/events.py` | needs: -
V261-2 | part: 1 | code: +swingbot/core/infra/event_catalogue.py, +swingbot/core/infra/events.py, swingbot/core/infra/logsetup.py, swingbot/core/infra/swallowed.py::swallowed, +tests/infra/test_events_writer.py, +tests/infra/test_event_catalogue.py | spec: Writer: `swingbot/core/infra/events.py`; Catalogue: `swingbot/core/infra/event_catalogue.py`; Testing | needs: V261-1
V261-3 | part: 1 | code: swingbot/core/infra/events.py, swingbot/core/infra/swallowed.py::swallowed, tests/conftest.py, tests/infra/test_swallowed_ratchet.py, tests/infra/test_swallowed.py, +tests/infra/test_events_failures.py, +tests/infra/test_events_concurrency.py | spec: Writer: `swingbot/core/infra/events.py`; Catalogue: `swingbot/core/infra/event_catalogue.py`; Testing | needs: V261-2
V261-4 | part: 1 | code: swingbot/core/infra/events.py, swingbot/bot_core.py::setup_hook, swingbot/commands/scanning/loops.py::_session_scan_tick, +tests/infra/test_events_prune.py | spec: Retention; Testing | needs: V261-3
V261-5 | part: 1 | code: +swingbot/core/infra/event_handlers.py, swingbot/core/infra/logsetup.py::ScanIdFilter, swingbot/core/infra/logsetup.py::scan_id_var, tests/infra/test_logsetup.py, +tests/infra/test_event_error_handler.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py`; Writer: `swingbot/core/infra/events.py`; Testing | needs: V261-3
V261-6 | part: 1 | code: swingbot/core/infra/event_handlers.py, swingbot/bot_core.py::configure_bot_logging, admin_ui.py::setup_logging, tests/infra/test_logsetup.py, +tests/infra/test_event_discord_handler.py, tests/conftest.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py`; Testing | needs: V261-5
V261-7 | part: 2 | code: swingbot/core/scanning/fetch.py::_counted_call, swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/infra/logsetup.py::scan_id_var, tests/infra/swallowed_probe.py, +tests/scanning/scan_id_probe.py, +tests/scanning/test_run_bounded_scan_id.py, tests/infra/test_swallowed.py | spec: `scan_id` across processes; Testing | needs: V261-3
V261-8 | part: 2 | code: +swingbot/core/marketdata/call_events.py, swingbot/core/marketdata/providers/router.py::_attempt, swingbot/core/marketdata/providers/router.py::_round, swingbot/core/marketdata/providers/router.py::_wait, swingbot/core/marketdata/providers/router.py::_collect, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider._call, tests/marketdata/test_router_shared_budget.py, +tests/marketdata/test_call_events.py, +tests/marketdata/test_router_call_events.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py` | needs: V261-3
V261-9 | part: 2 | code: swingbot/core/marketdata/yf_safe.py::download, swingbot/core/marketdata/call_events.py, tests/marketdata/test_yf_safe_lock_timeout.py, +tests/marketdata/test_yf_safe_call_events.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py` | needs: V261-8
V261-10 | part: 2 | code: swingbot/core/marketdata/shared/counters.py::warn_fail_open, tests/marketdata/test_shared_counters.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py` | needs: V261-3
V261-11 | part: 3 | code: +swingbot/core/infra/percentiles.py, +swingbot/core/scanning/scan_events.py, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/fetch.py::fetch_stats, +tests/infra/test_percentiles.py, +tests/scanning/test_scan_events.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py`; Reader | needs: V261-3
V261-12 | part: 3 | code: swingbot/commands/scanning/alerts.py::_post_alert, swingbot/commands/scanning/loops.py::_check_open_ticker, swingbot/core/planning/plan_types.py::TradePlanV2, swingbot/core/scanning/scan_events.py, tests/commands/test_trade_monitor_checks.py, +tests/commands/test_latency_events.py | spec: Catalogue: `swingbot/core/infra/event_catalogue.py`; Field names are fixed here | needs: V261-4, V261-11
V261-13 | part: 3 | code: swingbot/refresher/__main__.py::main, swingbot/refresher/loop.py::_run_steps, swingbot/refresher/loop.py::CycleReport, swingbot/core/infra/logsetup.py::configure_logging, tests/refresher/test_loop.py, +tests/refresher/test_refresher_events.py | spec: Refresher log file; Catalogue: `swingbot/core/infra/event_catalogue.py`; Testing | needs: V261-1, V261-6
V261-14 | part: 3 | code: +scripts/ops/emit_event.py, scripts/ops/pitr_backup.sh, scripts/ops/backup_db.sh, swingbot/core/infra/events.py, tests/scripts/test_backup_db.py, +tests/scripts/test_emit_event.py | spec: Writer: `swingbot/core/infra/events.py`; Catalogue: `swingbot/core/infra/event_catalogue.py` | needs: V261-3
V261-15 | part: 4 | code: +swingbot/core/infra/events_summary.py, swingbot/core/infra/events.py, swingbot/core/infra/percentiles.py, +tests/infra/test_events_summary.py | spec: Reader; Error handling; Testing | needs: V261-2, V261-11
V261-16 | part: 4 | code: swingbot/core/infra/events_summary.py, +tests/infra/test_events_summary_sections.py | spec: Reader; Testing | needs: V261-15
V261-17 | part: 4 | code: +scripts/ops/events_report.py, swingbot/core/infra/events_summary.py, +tests/scripts/test_events_report.py | spec: Reader | needs: V261-16
V261-18 | part: 4 | code: +swingbot/admin/api_v1/system_events.py, swingbot/admin/api_v1/__init__.py::register, swingbot/admin/api_v1/ops_health.py, tests/admin/access_expectations.py, tests/admin/test_api_v1_system_scan.py, +tests/admin/test_api_v1_system_events.py | spec: Reader; Error handling; Testing | needs: V261-16
V261-19 | part: 4 | code: swingbot/admin/api_v1/system.py::_log_text, swingbot/admin/api_v1/system.py::_log_path, swingbot/admin/api_v1/system.py::clear_logs, swingbot/admin/helpers.py::_tail_log, swingbot/admin/helpers.py::_clear_log, tests/infra/test_swallowed_ratchet.py, tests/admin/test_api_v1_system_scan.py, +tests/admin/test_api_v1_system_logs_refresher.py, frontend/src/app/stores/system.store.ts, frontend/src/app/workspaces/system/logs-tab.ts, frontend/src/app/workspaces/system/logs-tab.spec.ts | spec: Refresher log file; Testing | needs: V261-1, V261-3, V261-13
V261-20 | part: 5 | code: frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/stores/system.store.ts, frontend/src/app/stores/system.store.spec.ts, frontend/src/app/workspaces/system/system.ts, frontend/src/app/workspaces/system/system.spec.ts, +frontend/src/app/workspaces/system/events-tab.ts | spec: Reader | needs: V261-18, V261-19
V261-21 | part: 5 | code: frontend/src/app/ui/segmented.ts, frontend/src/app/ui/segmented.spec.ts | spec: Reader | needs: -
V261-22 | part: 5 | code: frontend/src/app/workspaces/system/events-tab.ts, +frontend/src/app/workspaces/system/events-tab.component.scss, +frontend/src/app/workspaces/system/events-tab.spec.ts, frontend/src/app/workspaces/system/providers-tab.ts, frontend/src/app/workspaces/system/providers-tab.spec.ts, frontend/src/app/ui/segmented.ts | spec: Reader; Error handling; Testing | needs: V261-20, V261-21
V261-23 | part: 5 | code: frontend/src/app/workspaces/system/events-tab.ts, frontend/src/app/workspaces/system/events-tab.component.scss, frontend/src/app/workspaces/system/events-tab.spec.ts, frontend/src/app/ui/data-table/data-table.ts, frontend/src/app/ui/data-table/data-table.types.ts, frontend/src/app/workspaces/cancels/cancels-table.ts, frontend/scripts/layout-audit-lib.mjs, frontend/scripts/layout-audit-lib.test.mjs | spec: Reader; Testing | needs: V261-22
V261-24 | part: 5 | code: scripts/ops/events_report.py, docs/superpowers/specs/2026-12-02-v261-event-logging-design.md, frontend/src/app/workspaces/system/events-tab.ts | spec: Rollout; Results | needs: V261-17
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-03-v261-event-logging_1-writer-core.md` | V261-1..V261-6 | config and role, catalogue, writer, failure modes, retention, logging handlers |
| 2 | `2026-12-03-v261-event-logging_2-instrumentation.md` | V261-7..V261-10 | scan_id hand-off, provider router, yfinance wrapper, budget fail-open |
| 3 | `2026-12-03-v261-event-logging_3-scan-alerts-ops.md` | V261-11..V261-14 | scan and quote events, alert/exit events, refresher, host CLI and backups |
| 4 | `2026-12-03-v261-event-logging_4-reader.md` | V261-15..V261-19 | summariser, CLI, admin route, refresher Logs source |
| 5 | `2026-12-03-v261-event-logging_5-events-tab.md` | V261-20..V261-24 | frontend data path, segmented radiogroup, Events tab, layout audit, production Results |

## Spec coverage

| Spec section | Tasks |
|---|---|
| Writer (shape, NY date, weekends, O_APPEND, 4000 B cap, off switch, never breaks the caller, re-entrancy, container) | V261-1, V261-2, V261-3 |
| Catalogue (ten events, strict vs uncatalogued) | V261-2, V261-3; emit sites V261-5..V261-14 |
| `scan_id` across processes | V261-7 |
| Refresher log file + Logs page source | V261-13, V261-19 |
| Retention | V261-4 |
| Field names are fixed here | V261-2 (catalogue), V261-12 |
| Reader: summariser, CLI, API, UI | V261-15..V261-18, V261-20..V261-23 |
| Error handling | V261-3, V261-15, V261-18, V261-22 |
| Testing list | every task's tests; concurrency V261-3; layout audit V261-23 |
| Rollout / Results | V261-24 |

## Handoff

- **`config.PROCESS_ROLE` is owned here, not by v260.** v260 (spec only, no
  plan, unimplemented) also introduces `SWINGBOT_CONTAINER` → `PROCESS_ROLE`.
  v261 defines it minimally (V261-1): the stripped, lower-cased env value,
  `"local"` when unset, plus the three compose lines. v260's spec says "unset
  means `bot`" for *pool sizing*; that stays compatible — v260's `pool_limits()`
  must treat `local` like `bot`. Whichever plan ships second reuses the
  definition and the compose lines instead of adding its own. Recorded here so
  the v260 plan writer finds it.
- **`quotes.summary` sources are today's `fetch_stats()["price_sources"]`.**
  v260 B2 corrects them (cache hits currently counted as `none`); until v260
  ships, `missing` over-counts. No per-quote age reaches the scan
  (`scan_run.py:692`: "live_prices carry no per-quote time"), so
  `age_s_p50/p95/max` are `null` and the Freshness card shows "n/a" until
  spec 3 supplies ages through `emit_quotes_summary(sources, ages_s)`.
- **`signal_to_post_s` interim value**: the catalogue row ("until then the
  scan-start→post time") wins over the UI note ("stay n/a until spec 4"):
  `alert.posted` carries seconds since the last `run_scan` start
  (`scan_events.seconds_since_scan_start()`), so the Latency card shows that
  interim figure; `touch_to_detect_s` is `null` (n/a) until spec 4.
- `alert.posted` is emitted only for alerts with a plan (horizon and direction
  come from `TradePlanV2.horizon_key` / `.direction`); a plan-less legacy alert
  emits nothing.
- Spec cite `admin/api_v1/system.py` is `swingbot/admin/api_v1/system.py`.
- Single `provider.call` site in the router: the worker-side wrapper
  `_timed_call` that both `_attempt` and `_round` submit (one future = one
  network call; latency measured inside the worker, so it is exact even for
  batches collected in order). A call that finishes after its deadline is
  recorded with outcome `timeout`.
- Refresher `items` = growth of `len(quotes_ok) + len(quotes_missed) +
  len(snapshots_written)` across that step.
