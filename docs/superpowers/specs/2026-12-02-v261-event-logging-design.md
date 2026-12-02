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
- **Weekends write nothing** (partner, 2026-12-02): on a Saturday or
  Sunday New York date, `emit` returns without writing. Exchange holidays
  that fall on weekdays still write.
- **Many writers, no lock.** Bot, admin, refresher and spawned fetch
  workers append to the same daily file: open with `O_APPEND`, one
  `os.write` per line, each line capped at 4000 bytes (longer field values
  are truncated and the line carries `"truncated": true`). On Linux an
  `O_APPEND` write that size lands whole, never interleaved.
- **Never breaks the caller.** Any exception inside `emit` (disk full,
  permission, serialisation) is swallowed; the first failure per process
  per hour is logged once at WARNING through the normal logger.
- `container` comes from a `SWINGBOT_CONTAINER` env var set in
  `docker-compose.yml` (`bot`, `admin`, `refresher`), default `local`.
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
| `budget.failed_open` | `budget`, `reason` | the market-data layer where it fails open today (`shared/counters.py:88`) |
| `alert.posted` | `ticker`, `horizon`, `direction`, `signal_to_post_s` | the alert delivery path (spec 4 fills the latency; until then the scan-start→post time) |
| `exit.detected` | `ticker`, `kind` (`stop`/`target`/`time`), `touch_to_detect_s` | the position monitor (spec 4 fills it precisely) |
| `refresher.job` | `job`, `duration_s`, `outcome`, `items` | each refresher job |
| `backup.job` | `job`, `duration_s`, `outcome` | backup scripts, via a tiny `scripts/ops/emit_event.py` CLI they call at the end |
| `error` | `logger`, `exc_type`, `message` | a `logging.Handler` on ERROR+ records, de-duplicated per (logger, exc_type, message template) per scan or per 5 minutes outside scans |

Volume estimate at 92 tickers: ~92 `provider.call` per scan when cold,
far fewer when the shared cache answers, plus a few dozen others; ~1–3 MB
per weekday file, ~30 MB on disk at retention.

### `scan_id` across processes

`fetch._run_bounded` passes the caller's `scan_id` to the spawned worker
as an argument; the worker's entry sets `scan_id_var` before running, so
both its log lines and its events carry the scan id. The existing
`counters` round-trip pattern (`__counts__`) is unchanged.

### Refresher log file

The refresher's entry calls the same `logsetup` used by the bot, writing
`logs/refresher.log` (5 MB × 3), keeping stdout too.

### Retention

`events.prune(dir, keep_weekdays=10)` deletes every `events-*.jsonl`
except the newest 10 (they are all weekdays, since weekends write none).
It runs at bot startup and when the bot's scan loop sees the New York
date change. Only the bot prunes, so two containers never race. The
eleventh weekday file removes the oldest (partner, 2026-12-02).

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

**CLI** `scripts/ops/events_report.py [--days N] [--date YYYY-MM-DD]
[--json]`: plain tables from `summarize`. Run in the bot container
through the SSH wrapper.

**Admin API** `GET /api/v1/system/events/summary?days=1|5|10` (admin
role, read-only, any other `days` value is a 400) returns the summariser
dict. It reads files only, never the database.

**UI: System › Events tab**, between Providers and Logs.
- Range control 1d / 5d / 10d (segmented control; default 1d).
- Four cards: **Providers** (calls, p50/p95 latency, error share per
  provider), **Rate limits** (hits per service; zero shown as a calm
  "none"), **Freshness** (quote age p50/p95, share by source, missing),
  **Latency** (scan p50/p90, signal→post, touch→detect).
- A **Top errors** table (type, logger, count, last seen).
- **Phone:** cards stack in one column; tables render as label/value rows;
  range control full width with ≥ 44 px targets. **Tablet:** 2-column card
  grid. **Desktop:** 4 cards in a row, full tables. Checked at all three
  widths with Playwright (`ui-design.md`).
- Empty state: "No events in this range. Weekends write none."; a window
  that includes days before the feature shipped says how many files were
  read.

## Error handling

- Writer: swallow and rate-limited WARNING (above).
- Summariser: unreadable file → listed in `files_failed`, the rest still
  summarised; corrupt line → skipped and counted.
- API: summariser exception → 500 with a short message, logged; the tab
  shows an inline error card, the rest of System is unaffected.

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
- Frontend: each card, empty state, error state, range control, phone
  label/value rendering.

New tests join the suites that own the touched modules; a new frontend
spec file sits beside the tab in `frontend/src/app/workspaces/system/`.

## Rollout

One worktree; one release (bot minor, ui minor) via `/deploy`. No
production data migration. After one full weekday session, run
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

_Filled after the production check._
