# v261 — Event logging: daily JSONL event files, a fixed catalogue, and a reader (CLI + System › Events)

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot minor · ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer, ux-designer

## Why

Program 2026-12-02 (opened by v260), spec 2 of 6, and v245's deferred
sub-project D. The later specs promise numbers this system cannot produce
today:

- spec 3 (fetch path and quote freshness, ~150 tickers) must show provider
  latency, quote age and rate-limit headroom per provider;
- spec 4 (alert and exit latency) must show signal→post and touch→detect
  latency.

Today:
- logs are plain text (`swingbot/core/infra/logsetup.py:27`), 5 MB × 3
  rotations, about two weeks of `bot.log`; nothing is machine-readable
  except `data/scan_telemetry.jsonl` (one row per scan);
- processes spawned by `fetch._run_bounded` lose `scan_id` (the contextvar
  does not cross a process boundary);
- the refresher container logs to stdout only;
- provider calls carry no latency record; Discord 429s are visible only as
  discord.py warnings.

## Design

### Writer: `swingbot/core/infra/events.py`

- `emit(name: str, **fields) -> None` appends one JSON line
  `{"ts", "event", "container", "pid", "scan_id", ...fields}` to
  `logs/events/events-YYYY-MM-DD.jsonl`. The date is the **New York market
  date** of `ts`.
- **Weekends write nothing** (partner, 2026-12-02, reconfirmed after the
  panel): on a Saturday or Sunday New York date, `emit` returns without
  writing -- **every** event, `backup.job`, `refresher.job` and `error`
  included. Exchange holidays that fall on weekdays still write. Weekend
  backup and refresher health is therefore not observable through events;
  v264 and v265 must not rely on weekend events (they use the job's own
  log line or status file). The New York date comes from
  `zoneinfo.ZoneInfo("America/New_York")`; tests inject the clock and never
  depend on the system zone.
- **Many writers, no lock.** Bot, admin, refresher and spawned fetch
  workers append to the same daily file: open with `O_APPEND`, one
  `os.write` per line, each line capped at 4000 **bytes of UTF-8** (longer
  field values are truncated before serialisation, so the line is always
  valid JSON, and it carries `"truncated": true`). On Linux an `O_APPEND`
  write that size to a local filesystem lands whole, never interleaved;
  the concurrency test is Linux-only (`skipif` on other platforms), so the
  Windows dev box does not flake.
- **Off switch.** `EVENTS_ENABLED` (config schema, default on,
  hot-reloadable): off makes `emit` a no-op and detaches nothing else, so
  production can stop the writer without a redeploy.
- **Never breaks the caller.** Any exception inside `emit` (disk full,
  permission, serialisation) goes through the existing
  `swallowed(log, "infra.events.emit", exc, ...)` (`swallowed.py:62`, a
  new tag counted by `tests/infra/test_swallowed_ratchet.py`), logged at
  WARNING at most once per process per hour. A thread-local re-entrancy
  flag makes `emit` return at once if it is re-entered from a logging
  handler, so a failing disk can never recurse through the `error` or
  `ratelimit` handlers; strict-mode raises are caught inside each
  handler's `Handler.emit` and never reach the code that logged.
- `container` comes from `config.PROCESS_ROLE`, which v260 adds (from the
  `SWINGBOT_CONTAINER` compose variable: `bot`, `admin`, `refresher`;
  unset means `local`). Host-side callers of `scripts/ops/emit_event.py`
  (the backup scripts run host `python3`, `pitr_backup.sh:18`) pass
  `--container host`, so production rows are never labelled `local`.
- The `logs/events/` directory is on the existing logs bind mount, which
  every container already shares.

### Catalogue: `swingbot/core/infra/event_catalogue.py`

A frozen registry `{name: required field names}`. `emit` with an unknown
name, or missing a required field, raises under pytest (an autouse
fixture sets strict mode) and in production logs one WARNING per name per
process and writes the event anyway with `"uncatalogued": true`.

| Event | Required fields | Emitted from |
|---|---|---|
| `scan.finished` | `duration_s`, `tickers`, `phases_s`, `alerts`, `errors` | `scan_run` where the telemetry row is written |
| `provider.call` | `provider`, `kind` (`bars`/`quotes`/`intraday`/`fundamentals`), `symbols`, `latency_ms`, `outcome` (`ok`/`empty`/`error`/`timeout`/`ratelimited`), `http_status` (nullable) | the provider router and the yfinance safe wrapper, once per network call |
| `quotes.summary` | `by_source` (dict), `age_s_p50`, `age_s_p95`, `age_s_max`, `missing` | once per scan after the live-price phase (uses v260's corrected sources) |
| `ratelimit.hit` | `service` (`alpaca`/`yfinance`/`discord`), `endpoint`, `retry_after_s` | provider layer on 429; a `logging.Handler` on the `discord.http` logger that parses the rate-limit warning |
| `budget.failed_open` | `operation`, `reason` | `warn_fail_open` (`swingbot/core/marketdata/shared/counters.py:80-88`), emitted **before** its 60 s per-(operation, exc type) de-dup, so every fail-open is counted, not every warning |
| `alert.posted` | `ticker`, `horizon`, `direction`, `signal_to_post_s` | the alert delivery path (spec 4 fills the latency; until then the scan-start→post time) |
| `exit.detected` | `ticker`, `kind` (`stop`/`target`/`time`), `touch_to_detect_s` | the position monitor (spec 4 fills it precisely) |
| `refresher.job` | `job`, `duration_s`, `outcome`, `items` | each refresher job |
| `backup.job` | `job`, `duration_s`, `outcome` | backup scripts, via a tiny `scripts/ops/emit_event.py` CLI they call at the end |
| `error` | `logger`, `exc_type`, `message` | a `logging.Handler` on ERROR+ records, de-duplicated per (logger, exc_type, message template) per scan or per 5 minutes outside scans |

Volume estimate at 92 tickers: ~92 `provider.call` per scan when cold,
far fewer when the shared cache answers, plus a few dozen others; ~1–3 MB
per weekday file, ~30 MB on disk at retention.

### `scan_id` across processes

No signature changes: `_run_bounded` (`fetch.py:185`) reads `scan_id_var`
in the parent and submits `_counted_call(scan_id, fn, *args)`;
`_counted_call` (`fetch.py:170`), which already runs in the child, sets
`scan_id_var` before calling `fn`. Its callers outside a scan
(`plan_manager.py:2033, :2061`, `loops.py:613`) carry `NO_SCAN`
unchanged. In the parent-process fake pools (`tests/scanning/`)
`_counted_call` sees `parent_process() is None` and leaves the var alone,
so it is never set twice. The existing `counters` round-trip
(`__counts__`) is unchanged.

### Refresher log file

`swingbot/refresher/__main__.py:11` replaces `logging.basicConfig` with
`logsetup.configure_logging("logs/refresher.log", config.LOG_LEVEL,
max_bytes=5_000_000, backups=3)` (`logsetup.py:64`), which attaches the
`ScanIdFilter`, plus a stdout handler so `docker logs` keeps working. The
admin Logs page (`admin/api_v1/system.py:358-364`) knows only `bot` and
`admin`; adding `refresher` as a third source there, clear action
included, is in scope so the new file has an owner on screen.

### Retention

`events.prune(dir, keep_weekdays=10)` deletes every file matching exactly
`events-YYYY-MM-DD.jsonl` except the newest 10 **by the date in the
filename** (never mtime; any other file is left alone). They are all
weekdays, since weekends write none. It runs at bot startup and when the
bot's scan loop sees the New York date change. Only the bot prunes, so two
containers never race. The eleventh weekday file removes the oldest
(partner, 2026-12-02). While the bot is down the refresher and host
crons keep appending to the current file but nothing prunes; v264's
retention table lists `logs/events/` as owned by this pruner, and neither
spec assumes the other covers a long bot outage.

### Field names are fixed here

`alert.posted` and `exit.detected` carry fields whose values spec 4 makes
precise. Spec 4 fills those values; it may not rename or add required
fields without amending this catalogue in the same commit.

### Reader

**Summariser** `swingbot/core/infra/events_summary.py`:
`summarize(dir, days: int = 1, date: str | None = None) -> dict` reads the
newest `days` files (or the one for `date`) and returns:

- per (`provider`, `kind`): calls, latency p50/p95, outcome counts;
- rate-limit hits per (`service`, `endpoint`);
- `budget.failed_open` count per budget;
- quote freshness: age p50/p95 (median of per-scan values) and summed
  counts by source, missing;
- scan duration and phase p50/p90;
- `signal_to_post_s` and `touch_to_detect_s` p50/p90;
- top 10 errors by count with first/last seen;
- `files` (dates read) and `lines_skipped` (corrupt or truncated lines).

Per-file results are memoised by (path, size, mtime), so a refresh of
today re-reads only today's file. Corrupt lines are skipped and counted.
`summarize` stays under complexity 15: one aggregator per section in a
table, each a small function over the parsed lines. A cold 10-day summary
(~30 MB) must finish in ≤ 3 s on the VM, measured once in `## Results`;
it is CPU work on the single admin worker (`deploy/gunicorn.conf.py:20-24`),
so the tab never auto-polls -- it loads on open and on an explicit refresh.

**CLI** `scripts/ops/events_report.py [--days N] [--date YYYY-MM-DD]
[--json]`: plain tables from `summarize`. Run in the bot container
through the SSH wrapper.

**Admin API** `GET /api/v1/system/events/summary?days=1|5|10` (admin
role, read-only, any other `days` value is a 400) returns the summariser
dict. It reads files only, never the database. The allowed set `{1, 5, 10}`
is one constant in `events_summary.py` that the route validates against;
the CLI's `--days` accepts any positive integer on purpose (an operator
tool), and says so in its help. The route lives in a new
`admin/api_v1/system_events.py` beside `system.py`, not in it.

**UI: System › Events tab**, directly after Providers and before Settings
(current order scan, providers, settings, logs, users,
`frontend/src/app/stores/system.store.ts:35`), so the two readouts sit
together. Settings stays the landing tab. Wiring: `SYSTEM_TABS` /
`SystemTab` gain `events` (`system.store.ts:35`), `TAB_ACTION` gets
`events: null` -- a readout, no header action (`system.ts:37-43`) -- and
the `TABS` array and `@switch` gain the tab (`system.ts:24-30, 139-155`).
- Range control 1d / 5d / 10d: a segmented control with radiogroup
  semantics and `aria-label="Event range"`, keyboard-operable (arrow keys).
  Default 1d on every device class; the choice rides in the URL as
  `?range=` beside the existing tab parameter (`system.ts:70-72`) and is
  not otherwise persisted.
- Four cards: **Providers** (calls, p50/p95 latency in ms, error share in
  %), **Rate limits** (hits per service; zero shown as a calm "none"),
  **Freshness** (quote age p50/p95 in s, share by source in %, missing as a
  count), **Latency** (scan, signal→post and touch→detect, all p50/p90 in
  s). Numbers use the `.num` face with their unit; a value with no data
  shows "n/a" in muted text, never 0 (signal→post and touch→detect stay
  n/a until spec 4). The Providers card subtitle reads "from event files,
  <range>" so it is not confused with the live `provider-health-panel` on
  the Providers tab, which shows current health.
- A **Top errors** table (type, logger, count, last seen) built with
  `sb-data-table` (table id `system-events-top-errors`), at most 10 rows:
  desktop and tablet show all 10 with no pager; compact (phone) shows 5
  per page with the standard pager and rows-per-page dropdown
  (`ui-design.md` § Tables and pagers), via `compact` slots that render
  label/value rows. Long logger names and error types wrap
  (`overflow-wrap: anywhere`); nothing scrolls sideways at any width.
  Rows are not clickable.
- **Phone:** cards stack in one column; range control full width; every
  interactive target ≥ 44 px (range buttons, pager, Retry). **Tablet:**
  2-column card grid. **Desktop:** 4 cards in a row. The card grid uses a
  container query on the tab body, not the viewport, so it reflows when
  the dock narrows the workspace at 1024 (`ui-design.md`).
- **Loading:** card skeletons while the summary is pending (a cold 10-day
  read can take seconds). **Empty:** "No events in this range. Weekends
  write none. Events start on <ship date>." **Error:** an inline card with
  the short message and a **Retry** button; the rest of System is
  unaffected. **Partial:** a muted footer line "N files read · M lines
  skipped · K files unreadable" whenever `lines_skipped` or `files_failed`
  is non-zero.
- Checked at 390 / 768 / 1440 and with the dock open at 1024: the tab
  joins `ROUTES` in `frontend/scripts/layout-audit-lib.mjs` in the same
  commit, and `layout-audit.mjs` exits 0.

## Error handling

- Writer: swallow and rate-limited WARNING (above).
- Summariser: unreadable file → listed in `files_failed`, the rest still
  summarised; corrupt line → skipped and counted.
- API: summariser exception → 500 with a short message, logged; the tab
  shows an inline error card with Retry, the rest of System is unaffected.

## Testing

- `events.py`: line shape; weekend date writes nothing; truncation at
  4000 bytes; a failing open is swallowed and warns once; concurrent
  appends from several processes (multiprocessing, 4 × 500 lines) yield
  2000 parseable lines.
- Catalogue: unknown name and missing field raise in strict mode, warn and
  write with `uncatalogued` otherwise.
- `scan_id` reaches a spawned worker's log record and event.
- Retention: 12 weekday files → newest 10 remain; date-change trigger runs
  it once.
- Discord handler: a sample discord.py rate-limit warning becomes one
  `ratelimit.hit` event with service `discord` and the endpoint.
- Error handler: the same error 50 times in one scan yields one event.
- Summariser: empty dir, a weekend gap, corrupt lines, memoisation reuse,
  percentile maths on known inputs.
- API: role check, `days` validation, contract shape.
- Frontend: each card, n/a placeholders, loading, empty, error with Retry,
  partial footer, range control (keyboard and `?range=`), Top errors
  pager on compact only, phone label/value rendering; layout audit at
  390/768/1440 exits 0.

- Re-entrancy: a handler that logs at ERROR from inside `emit` produces
  no recursion and no second event.
- `scan_id`: both the spawned path and the parent-process fake-pool path.
- Discord handler: pinned to the installed discord.py version; the
  test's docstring records that a discord.py upgrade must re-check the
  warning text it parses.
- Refresher logging writes `logs/refresher.log` and stdout; the admin
  Logs page lists and clears the `refresher` source.

New tests for `swingbot/core/infra/` join the `infra` suite
(`tests/suites.toml:105-107`, under its `max_tests` or split by feature);
others join the suites that own the touched modules; a new frontend spec
file sits beside the tab in `frontend/src/app/workspaces/system/`.

**Strict-mode risk for the implementer.** The autouse strict fixture makes
any existing test that reaches an instrumented path with incomplete
fields fail. Each instrumentation task runs its owning suite and fixes
the emit site's fields, never by relaxing strict mode.

## Rollout

One worktree; one release (bot minor, ui minor) via `/deploy`. No
production data migration. Rollback: the previous image via
`scripts/ops/rollback_to.sh`; the compose variable is inert to it and
`logs/events/` stays behind, inert. `EVENTS_ENABLED=0` (SIGHUP) stops the
writer without a rollback. After one full weekday session, run
`events_report.py --days 1` on the VM and record in `## Results`:
events written per container, file size, `provider.call` p50/p95 per
provider, `ratelimit.hit` counts, `lines_skipped`.

## Out of scope

- Shipping events to an external service or Postgres (partner chose
  files, 2026-12-02).
- Replacing text logs (kept for humans).
- Charts over time (partner chose cards and tables).
- Precise `signal_to_post_s` and `touch_to_detect_s` (spec 4 owns the
  timestamps; this spec only carries the fields).

## Results

Production check 2026-12-10 (bot 2.22.1, ui 1.60.0), session NY 2026-12-10, read at 21:03 UTC
(the file was still open, so late rows such as the nightly backup are not in these counts):

| Measure | Value |
|---|---|
| Events written per container | bot 3500 · admin 0 · refresher 10316 |
| Events by name | scan.finished 168 · provider.call 5574 · quotes.summary 168 · ratelimit.hit 0 · budget.failed_open 0 · alert.posted 15 · exit.detected 14 · refresher.job 7870 · backup.job 0 · error 7 |
| File size (newest weekday) | 2614038 bytes (2.6 MB) |
| `provider.call` p50 / p95 (ms) | alpaca quotes 240.6/439.2 (2597 calls, 499 empty) · alpaca bars 788.6/1607.3 · alpaca intraday 7002.6/9157.4 (4 calls) · yfinance bars 430.1/1008.6 · yfinance intraday 392.5/6158.7 (3 empty) |
| `ratelimit.hit` | none |
| `lines_skipped` | 0 (also 0 unparseable lines on 2026-12-09) |
| Cold summary read | 2 files, 2.8 MB, 0.21 s (10-day target ≤ 3 s: estimate about 2.3 s for 30 MB, linear scaling; the measured 10-day figure is owed) |
| Events tab | checked at 390 / 768 / 1440 on bomeo-capital.com: ok |

Findings:

- The admin container wrote no lines on 2026-12-09 or 2026-12-10. Its writer is enabled, the directory and file are writable, and `logs/admin.log` holds no ERROR line, so there was probably nothing to emit. No admin-written line has been observed on production yet.
- 6 of the 7 `error` events are yfinance HTTP 404 `quoteSummary` for `XAUUSD`.
- 1 `error` is `md_loop` abandoning a loop after a 10.3 s old heartbeat (20:34 UTC).
- Quote freshness over 168 scans: age p50 7.6 s, p95 33.7 s, 1814 missing.
- `signal_to_post` p50 92.0 s, p90 115.2 s (n=15); `touch_to_detect` has no data (owed by spec 4).
- 2026-12-09 holds 1158 lines and only 2 scans, so it is a partial day.

## Panel review

Panel 2026-12-02 (staff-engineer, senior-engineer, ux-designer).

- ux-designer (BLOCKING): Top errors table had no pager rule or `sb-data-table` compact declaration -- applied: table id, all 10 on desktop/tablet, 5 per page on compact
- ux-designer (BLOCKING): phone wrapping and the 390/768/1440 layout audit plus `ROUTES` entry unstated -- applied
- staff-engineer: weekend silence drops `backup.job`/`refresher.job`/`error` that v264/v265 use -- rejected: partner reconfirmed 2026-12-02 that weekends write nothing, ops events included; v264/v265 must not rely on weekend events (recorded in the Writer section)
- staff-engineer + senior-engineer: `scan_id` "as an argument" read as a `_run_bounded` signature change -- applied: read in parent, set in `_counted_call`, no caller changes, `NO_SCAN` outside scans
- staff-engineer + senior-engineer: `counters.py:88` path wrong, sits after the 60 s de-dup, field is `operation` -- applied
- staff-engineer + senior-engineer: refresher `basicConfig` and an unowned `refresher.log` -- applied: `configure_logging` call named, Logs page gains the source
- staff-engineer: `SWINGBOT_CONTAINER` read from env; host callers labelled `local` -- applied: `config.PROCESS_ROLE` (v260), `--container host`
- staff-engineer: cold 10-day parse on one admin worker -- applied: ≤ 3 s ceiling, no auto-poll
- staff-engineer: no rollback or kill switch -- applied: rollback line, `EVENTS_ENABLED`
- staff-engineer + senior-engineer: handler re-entrancy, strict raises escaping `Handler.emit`, reuse `swallowed()` -- applied
- staff-engineer: discord.py warning text is not a stable API -- applied: version-pinned test
- staff-engineer: no pruning while the bot is down -- applied: dependency on v264 named
- senior-engineer: `O_APPEND` atomicity is Linux-only; UTF-8 byte cap; valid JSON after truncation -- applied
- senior-engineer: `zoneinfo`, injected clock, prune by filename date with an exact glob -- applied
- senior-engineer: `summarize` complexity, one `days` constant, CLI differs, route placement -- applied
- senior-engineer: name the suite, test the role variable -- applied: `infra` suite; the role is tested in v260
- senior-engineer: spec 4 may change catalogue fields; strict-fixture risk -- applied
- ux-designer: tab position wrong (Settings sits between) -- applied: after Providers, before Settings
- ux-designer: three tab wiring points unlisted -- applied
- ux-designer: Providers card may duplicate the live provider-health panel -- applied: subtitle names the source
- ux-designer: range control keyboard, label, persistence -- applied: radiogroup, URL `?range=`
- ux-designer: no next step in empty/error, no loading, partial result hidden -- applied
- ux-designer: units, p50/p90 vs p95, missing shown as 0 -- applied: units, "n/a"
- ux-designer: container query for the dock at 1024 -- applied
- ux-designer: 44 px for every target -- applied
