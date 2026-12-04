# v264 — Resource guardrails: one retention table, soft memory limits, an 80 % warning (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Brief:** `.superpowers/briefs/2026-12-04-v264-resource-guardrails.md`
**Depends on:** v261 (V261-1 `config.PROCESS_ROLE` + the compose `SWINGBOT_CONTAINER` lines: **hard gate for the release task V264-19**, not for writing code; V261-2/3 `events.emit`, V261-14 `scripts/ops/emit_event.py`: soft, every call is guarded) and v260 (B6 `TEST_DATABASE_URL` in CI: soft, the DB test skips in CI until then). Both were unmerged on 2026-12-04. See `## Handoff`.

## Goal

The program of 2026-12-02 grows the watchlist toward ~150 tickers on the same
Hetzner VM (2 vCPU, 3.8 GB RAM, 38 GB disk). Nothing is on fire today, but
nothing bounds what grows: `data/scan_telemetry.jsonl` is 9.8 MB and re-read
on every scan, `restic.log` is 116 MB and never rotated, `exports/` keeps
every chart and export forever, `market_fetch_counts` only grows, ~60 MB of
legacy JSON from before the Postgres cutover still sits in `data/`, and no
container but the refresher has a memory limit, so one runaway process can
take the whole box down. The bot, the likeliest runaway, cannot warn about
its own OOM kill.

Once this ships, a daily `housekeeping` job in the refresher (21:30 UTC,
every day) applies one retention table: telemetry rotates monthly into
gzipped archives (six kept), chart caches and regenerable exports expire
after 14 / 7 days, trade charts older than a year go unless a trade still
references them, and `market_fetch_counts` keeps 90 days. Every run writes
an atomic `logs/housekeeping_status.json`. The host gains logrotate and a
journald cap, `/deploy` prunes the Docker build cache, the legacy JSON goes
into one verified tarball, every long-lived container gets a soft memory
ceiling, and the host's existing `heartbeat_watch.sh` cron gains a resource
step that posts once when any container's memory or the disk passes 80 %
(reset below 70 %), or when the housekeeping status is older than 36 h. The
frame cache's capacity follows the watchlist (`max(256, 3 × tickers)`).

The idea: each rule is a small `Rule(name, plan, apply)` record with `now`
injected, run by one exception-isolating runner, so a failing rule never
stops the others and every boundary is unit-tested on temp trees. Telemetry
rotation renames the live file first (writers append and simply create a
fresh one), then splits it, so it never races a concurrent append and a
crash at any step resumes without duplicating rows. Readers that need older
months go through one helper, `telemetry_rows(since)`, so the admin's
release windows keep their history.

It leaves alone: backups and their off-site copy (spec 6), scan speed (v245,
v262), `market_data/` and every other cache under `data/`, every Postgres
table other than `market_fetch_counts`, and `logs/events/` (v261 prunes its
own files). No schema change, no new table, no status row.

Success is measured on production: the first nightly run's status file says
`outcome=ok`, `## Results` in the spec records before/after sizes (disk,
`exports/`, `logs/`, `data/scan_telemetry.jsonl`, journald, build cache) and
`rss_mb` before/after the frame-cache change, and the resource watch stays
silent under normal load and fires once on a synthetic breach in its tests.

## Architecture

- **`swingbot/core/infra/retention.py`** (V264-1, V264-2): the rule
  contract, the isolating runner, the atomic status writer, and the
  file-age / trade-chart rule factories. Stdlib only; no `swingbot.core.db`
  import (the DB rules are built in the wiring module).
- **`swingbot/core/infra/telemetry_archive.py`** (V264-4, V264-5): the
  crash-safe monthly rotation, archive pruning, and `telemetry_rows(since)`.
  Paths are computed at call time from a `data_dir` argument defaulting to
  `config.DATA_DIR`.
- **Readers** switch to it: `telemetry.recent_telemetry` and
  `deploy_marker.read_markers` (V264-5), `admin/release_windows.py` (V264-6),
  the three perf/ops reports (V264-7).
- **`swingbot/refresher/housekeeping.py`** (V264-8, V264-9): wires the
  table (`default_rules`), adds the DB rules over `MarketSharedRepository`
  and `TradeRepository` (V264-3), runs it, writes the status file, logs the
  summary, emits `refresher.job` when v261 is present, and schedules it from
  `loop._inner_tick` under the refresher lock, guarded by
  `config.PROCESS_ROLE == "refresher"`. `scripts/ops/housekeeping.py` is a
  dry-run-only CLI.
- **Legacy** (V264-10, V264-11): an AST-based no-reader test, then the
  one-shot archiver.
- **Host** (V264-12..V264-15): compose memory limits; a stdlib-only
  `scripts/ops/resource_watch.py` (pure `next_state`, per-target state)
  called from a new `resource_check` in `heartbeat_watch.sh`; `deploy/host/`
  logrotate + journald drop-in, installed by `hetzner-setup.sh`, documented
  in `DEPLOY_HETZNER.md`; the builder prune in `deploy.sh`.
- **Frame cache** (V264-16, V264-17): `frame_cache_capacity` and a resize
  function in `data_store.py`, set at scan start; a footprint script for the
  pre-ship measurement.
- **Rollout** (V264-18, V264-19): production measurements that may lower the
  db limit or the multiplier, then the release and host install via
  `mirror-prod`.

## Global Constraints

- Every function written or changed ends at cyclomatic complexity **< 15** (`scripts/dev/complexity_gate.py`); the runner loops over a table, never an `if/elif` per rule.
- `now` is always a parameter of a rule's `plan`; no rule reads the clock. Age rules delete when age is **strictly greater** than the limit: `mtime < now − limit` (exactly 14 days is kept).
- Retention limits, verbatim from the spec: chart cache **14 days**; `exports/full_history/` and growth simulation output **7 days**; trade charts **12 months** (365 days) unless referenced; `market_fetch_counts` **90 days**; telemetry **6** monthly archives `data/telemetry/scan_telemetry-YYYY-MM.jsonl.gz`.
- Growth simulation output is the file `exports/mc_fan.png` (`portfolio_charts.render_mc_fan` → `_save(fig, out_dir, "mc_fan.png")`, `portfolio_charts.py:57`, written into `config.EXPORT_DIR` by `commands/growth.py:66-67`); the rule matches the top-level pattern `mc_fan.png` only, never recursive.
- Housekeeping never touches Postgres tables other than `market_fetch_counts`, never touches `backups/` except the legacy archiver writing `backups/legacy/legacy-data-2026-12.tar.gz`, never touches `market_data/` or any other `data/` cache.
- Housekeeping runs only where `getattr(config, "PROCESS_ROLE", "local") == "refresher"`, inside the refresher's `lock.single_instance()` loop, daily at **21:30 UTC, every day including weekends**. The CLI is `--dry-run` only (an apply from the CLI would bypass the lock).
- Status file `logs/housekeeping_status.json`, written atomically (temp file in the same directory, then `os.replace`): `{"started", "finished", "outcome", "rules": {name: {"removed", "bytes", "error"}}}`; `outcome` is `"ok"` or `"error"`.
- Telemetry merge key: the row with `at` normalised to UTC ISO-8601 with microseconds and `+00:00` (a `Z` row and a `+00:00` row of the same instant are the same row), serialised with `json.dumps(..., sort_keys=True, separators=(",", ":"))`. Months bucket on the normalised UTC `at`.
- Memory limits, verbatim: bot `mem_limit: 1400m` / `mem_reservation: 700m`; admin `1100m` / `750m`; db `768m` / `200m` (raised only if V264-18 measures 1.5× peak above 768 MB); refresher `1g` (string unchanged, a test asserts it) / `400m`.
- Resource watch: notice above **80 %**, reset below **70 %**, housekeeping status stale after **36 h**; runs every heartbeat cron run (`*/5`), weekends included, no session gate. Pure `next_state(prev, pct) -> (state, notify)`.
- Host logrotate: `logs/restic.log`, `pitr_backup.log`, `pitr_verify.log`, `backup.log`, `*_cron.log`, `heartbeat_watch.log`: weekly, `rotate 8`, `compress`, `copytruncate`. journald `SystemMaxUse=200M`. `/deploy`: `docker builder prune --keep-storage 1GB -f` (the existing `docker image prune -f` stays).
- `frame_cache_capacity(n_tickers) = max(256, 3 × n_tickers)`; shrinking evicts LRU entries, growing only raises the cap; returned frames stay deep copies.
- Host-side Python (`resource_watch.py`, `housekeeping.py` is container-side) is **stdlib only**, runs under host `python3`. `heartbeat_watch.sh` stays `set -euo pipefail`, greps `.env` (never sources it), no `sed -i`, LF only, ends `exit 0`.
- New tests join existing suites by directory: `tests/infra/` (`infra`), `tests/refresher/` (`refresher`), `tests/scripts/` (`tooling`), `tests/db/` (`storage`), `tests/admin/` (`admin`), `tests/marketdata/` (`market-data` suite, beside `test_frame_equivalence.py`). No `suites.toml` edit.
- Per-task verification is `python scripts/dev/testrun.py file <test>`; no task runs the full suite. The DB-backed test runs locally after `/replicate-prod-db` in the shared `swing-db` container.
- Production steps (V264-18 manual backup, V264-19 installs and applies) go through `scripts/ops/ssh-hetzner.sh` and the `mirror-prod` skill; read-only inspection needs no asking.
- Do not commit plan edits from a task; every task ends with its own scoped commit on the worktree branch.

## Parallelisation

Disjoint files and no contract dependency may run in parallel; at most 2
implementers at once (session rule).

- **Sequential spine A (retention):** V264-1 → V264-2 (same file `retention.py`, same test file). V264-3 is independent of both (DB repositories).
- **Sequential spine B (telemetry):** V264-4 → V264-5 (V264-5 adds `telemetry_rows` to `telemetry_archive.py` and consumes the archive layout) → V264-6, V264-7 (both consume `telemetry_rows` / `archive_signature`; disjoint files, parallel with each other).
- **Wiring:** V264-8 needs V264-2 (`file_rules`, `trade_chart_rule`, runner, status writer), V264-3 (`prune_counts`, `count_older`, `chart_trades`) and V264-4 (`rotate`, `rotation_plan`). V264-9 needs V264-8 (`run_housekeeping`, `status_path`) and edits `refresher/loop.py`.
- **Legacy:** V264-10 → V264-11 (spec order: the no-reader test exists before the archiver, so a reader it finds is fixed first; no shared symbol).
- **Host:** V264-12 independent (`docker-compose.yml`, `tests/db/test_compose.py`). V264-13 → V264-14 (the shell step calls the CLI contract). V264-15 after V264-14 (its `DEPLOY_HETZNER.md` cron-table row describes the resource step).
- **Frame cache:** V264-16, V264-17 independent of each other and of everything above (V264-17 uses only existing `data_store` functions).
- **Rollout:** V264-18 needs V264-12, V264-16, V264-17 (it may edit `docker-compose.yml` and the multiplier). V264-19 needs every task, and v261's V261-1 merged.
- **Parallel groups after their prerequisites:** {V264-1, V264-3, V264-4, V264-10, V264-12, V264-13, V264-16, V264-17} are pairwise disjoint; {V264-6, V264-7}; {V264-11, V264-14}.
- **Cross-plan file overlap:** v261's V261-1 also edits `docker-compose.yml` (environment lines) and V261-13 edits `swingbot/refresher/loop.py` / `tests/refresher/test_loop.py`. V264-12 and V264-9 rebase onto whichever lands first; neither changes the other's lines. v260 B-tasks touching `telemetry.py` (v260 part 2 "telemetry-and-pool"): V264-5 is written against `recent_telemetry`'s current shape and keeps its signature.

## Task ledger

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V264-1 | Retention core: rule contract, isolating runner, atomic status file | 1 | sonnet | C `swingbot/core/infra/retention.py`, C `tests/infra/test_retention.py` | `Action(rule: str, target: str, bytes: int = 0, detail: str = "")` frozen dataclass; `Rule(name: str, plan: Callable[[datetime, Path], list[Action]], apply: Callable[[Action], None])` frozen dataclass; `RuleResult(removed: int = 0, bytes: int = 0, error: str \| None = None)`; `run_rules(rules: Sequence[Rule], now: datetime, root: Path, *, dry_run: bool = False) -> dict[str, RuleResult]`; `outcome(results: Mapping[str, RuleResult]) -> str`; `status_record(started: datetime, finished: datetime, results) -> dict`; `write_status(path: str \| Path, record: dict) -> None` (atomic); `summary_line(results) -> str`; `STATUS_FILE_NAME = "housekeeping_status.json"` |
| V264-2 | File retention rules: age rules and the trade-chart rule | 1 | sonnet | M `swingbot/core/infra/retention.py`, M `tests/infra/test_retention.py` | `expired_files(directory: Path, now: datetime, max_age: timedelta, *, pattern: str = "*", recursive: bool = False) -> list[Path]`; `age_rule(name: str, rel_dir: str, max_age: timedelta, *, pattern: str = "*", recursive: bool = False) -> Rule`; `trade_chart_rule(rel_dir: str, is_referenced: Callable[[Path], bool], max_age: timedelta = TRADE_CHART_MAX_AGE) -> Rule` (name `"trade_charts"`); `file_rules() -> list[Rule]` (names `"chart_cache"`, `"full_history"`, `"growth_sims"`); constants `CHART_CACHE_MAX_AGE = timedelta(days=14)`, `EXPORT_MAX_AGE = timedelta(days=7)`, `TRADE_CHART_MAX_AGE = timedelta(days=365)`, `GROWTH_PATTERN = "mc_fan.png"` |
| V264-3 | DB reads and prune for retention | 1 | sonnet | M `swingbot/core/db/repositories/market_shared.py`, M `swingbot/core/db/repositories/trades.py`, C `tests/db/test_retention_queries.py` | `MarketSharedRepository.count_older(self, before: datetime, *, conn) -> int`; `MarketSharedRepository.prune_counts(self, before: datetime, *, conn) -> int` (rows with `hour < before`); `TradeRepository.chart_trades(self, since: datetime, *, conn=None) -> list[dict]` (keys `ticker`, `trade_id`; status open **or** `closed_at >= since`) |
| V264-4 | Telemetry archive: row identity, gzip archive I/O, `prune_archives` | 2 | sonnet | C `swingbot/core/infra/telemetry_archive.py`, C `tests/infra/test_telemetry_archive.py` | `LIVE_NAME = "scan_telemetry.jsonl"`, `ROTATING_NAME = "scan_telemetry.rotating.jsonl"`, `ARCHIVE_DIRNAME = "telemetry"`, `KEEP_MONTHS = 6`; `normalise_at(at: str) -> str`; `row_key(row: dict) -> str`; `month_of(row: dict) -> str \| None`; `archive_path(data_dir: str, month: str) -> str`; `read_archive(path: str) -> list[dict]`; `RotationReport(archived_months: list[str], rows_archived: int, rows_kept: int, pruned: list[str], bytes: int)`; `rotation_plan(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS) -> list[str]` (human lines, empty when nothing to do); `rotate(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS, settle_s: float = 5.0, sleep: Callable[[float], None] = time.sleep) -> RotationReport`; `prune_archives(data_dir: str, keep: int = KEEP_MONTHS) -> list[str]` |
| V264-4b | Telemetry rotation: `RotationReport`, `rotate`, `rotation_plan` | 2 | sonnet | M `swingbot/core/infra/telemetry_archive.py`, M `tests/infra/test_telemetry_archive.py` | `RotationReport`; `rotate(...)`; `rotation_plan(...)` (signatures in part 2) |
| V264-5 | `telemetry_rows(since)` and the scanning / deploy-marker readers | 2 | opus | M `swingbot/core/infra/telemetry_archive.py`, M `swingbot/core/scanning/telemetry.py`, M `swingbot/core/infra/deploy_marker.py`, M `tests/infra/test_telemetry_archive.py`, M `tests/infra/test_deploy_marker.py`, C `tests/scanning/test_telemetry_rows_reader.py` | `telemetry_rows(since: datetime \| None = None, *, data_dir: str \| None = None) -> list[dict]` (archives ≥ since's month + rotating leftover + live, de-duplicated by `row_key`, sorted by normalised `at`; `since=None` = all); `archive_signature(data_dir: str \| None = None) -> tuple` (`(name, mtime_ns, size)` of live, rotating and every archive) |
| V264-6 | Release windows read archived months | 2 | sonnet | M `swingbot/admin/release_windows.py`, M `tests/admin/test_release_windows.py` | — |
| V264-7 | Perf and soak reports read through `telemetry_rows` | 2b | haiku | M `scripts/perf/analysis_phase_report.py`, M `scripts/perf/analysis_cache_soak_report.py`, M `scripts/ops/v106_soak_check.py`, M `tests/scripts/test_analysis_phase_report.py`, M `tests/scripts/test_analysis_cache_soak_report.py`, M `tests/scripts/test_v106_soak_check.py` | — |
| V264-8 | Housekeeping wiring: the table, DB rules, status, summary, `refresher.job` | 3 | opus | C `swingbot/refresher/housekeeping.py`, C `tests/refresher/test_housekeeping.py` | `FETCH_COUNTS_MAX_AGE = timedelta(days=90)`; `status_path() -> str` (`config.LOG_DIR/housekeeping_status.json`); `project_root() -> Path` (`Path(config.DATA_DIR).parent`); `telemetry_rule() -> Rule` (`"telemetry"`); `fetch_counts_rule(connect: Callable[[], ContextManager]) -> Rule` (`"market_fetch_counts"`); `referenced_chart_names(now: datetime, *, conn) -> set[str]`; `default_rules(now: datetime, *, connect: Callable[[], ContextManager] \| None = None) -> list[Rule]`; `run_housekeeping(now: datetime \| None = None, *, dry_run: bool = False, rules: Sequence[Rule] \| None = None) -> dict` (status record; dry run writes nothing and returns `{"plan": {name: [Action...]}}`); `read_status(path: str \| None = None) -> dict \| None` |
| V264-8b | Housekeeping run: `plan_rules`, `run_housekeeping`, `read_status`, `refresher.job` event | 3 | sonnet | M `swingbot/refresher/housekeeping.py`, M `tests/refresher/test_housekeeping.py` | `plan_rules(rules, now, root) -> {"plan": {name: [Action]}, "errors": {name: str}}`; `run_housekeeping(...)`; `read_status(...)` (signatures in part 3) |
| V264-9 | Daily schedule in the refresher, role guard, dry-run CLI | 3 | sonnet | M `swingbot/refresher/housekeeping.py`, M `swingbot/refresher/loop.py`, M `tests/refresher/test_housekeeping.py`, M `tests/refresher/test_loop.py`, C `scripts/ops/housekeeping.py`, C `tests/scripts/test_housekeeping_cli.py` | `HOUSEKEEPING_AT = datetime.time(21, 30)` (UTC); `is_due(now: datetime, last_started: datetime \| None) -> bool`; `maybe_run(now: datetime \| None = None) -> bool`; swallowed tag `ops.refresher.housekeeping`; CLI `python scripts/ops/housekeeping.py --dry-run` |
| V264-10 | No code path opens the legacy JSON files | 3 | sonnet | C `tests/infra/test_no_legacy_json_readers.py` | `LEGACY_NAMES = ("trades.json", "journal.json", "account.json")`; `ALLOWLIST` (the four importers) — test-module constants, not imported elsewhere |
| V264-11 | One-shot legacy archiver | 3 | sonnet | C `scripts/ops/archive_legacy_data.py`, C `tests/scripts/test_archive_legacy_data.py` | CLI `python scripts/ops/archive_legacy_data.py --dry-run \| --apply [--root DIR]`; `legacy_paths(root: Path) -> list[Path]`; `verify(archive: Path, expected: Mapping[str, int]) -> list[str]`; `ARCHIVE_REL = "backups/legacy/legacy-data-2026-12.tar.gz"` |
| V264-12 | Soft memory limits in compose | 4 | haiku | M `docker-compose.yml`, M `tests/db/test_compose.py` | `_size_bytes(text: str) -> int` (test-module helper) |
| V264-13 | Resource watch helper: `next_state`, per-target state, stale status | 4 | sonnet | C `scripts/ops/resource_watch.py`, C `tests/scripts/test_resource_watch.py` | `HIGH_PCT = 80.0`, `RESET_PCT = 70.0`, `STALE_HOURS = 36.0`; `next_state(prev: str, pct: float) -> tuple[str, bool]` (states `"ok"`/`"high"`); `stale_state(prev: str, age_h: float \| None) -> tuple[str, bool]` (states `"ok"`/`"stale"`); `parse_docker_stats(text: str) -> dict[str, float]` (`name\|MemPerc` lines); `status_age_hours(path: str, now: datetime) -> float \| None`; `evaluate(state: dict, readings: dict[str, float], status_age_h: float \| None) -> tuple[dict, list[str]]`; CLI `resource_watch.py check --state FILE --status FILE --disk-pct N [--now ISO]` (docker stats on stdin; writes `FILE.pending`; prints one notice per line) and `resource_watch.py commit --state FILE` |
| V264-14 | `heartbeat_watch.sh` resource step | 4 | sonnet | M `scripts/ops/heartbeat_watch.sh`, C `tests/scripts/test_heartbeat_watch_resource.py` | `RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"`; shell function `resource_check` |
| V264-15 | Host files, setup script, `/deploy` builder prune, deploy docs | 4 | sonnet | C `deploy/host/logrotate-swing-bot`, C `deploy/host/journald-swing-bot.conf`, M `deploy/hetzner-setup.sh`, M `deploy/deploy.sh`, M `docs/deploy/DEPLOY_HETZNER.md`, C `tests/scripts/test_host_files.py` | — |
| V264-16 | Frame cache sized to the watchlist | 5 | opus | M `swingbot/core/marketdata/data_store.py`, M `swingbot/core/scanning/scan_run.py`, C `tests/marketdata/test_frame_cache_capacity.py` | `FRAME_CACHE_FLOOR = 256`; `FRAME_CACHE_PER_TICKER = 3`; `frame_cache_capacity(n_tickers: int) -> int`; `set_normalized_frame_cache_capacity(capacity: int) -> int` (returns entries evicted); `normalized_frame_cache_stats()` gains `"capacity"` |
| V264-17 | Frame-cache footprint script | 5 | sonnet | C `scripts/perf/frame_cache_footprint.py`, C `tests/scripts/test_frame_cache_footprint.py` | `max_multiplier(mb_per_frame: float, *, n_tickers: int = 150, peak_mb: float = 964.0, ceiling_mb: float = 1400.0, headroom: float = 1.25, floor: int = 256) -> int`; CLI `python scripts/perf/frame_cache_footprint.py [--frames N]` (prints `mb_per_frame`, `max_multiplier`) |
| V264-18 | Pre-ship production measurements (db backup peak, bytes per frame) | 5 | sonnet | M `docker-compose.yml` (db limit only if raised), M `swingbot/core/marketdata/data_store.py` (multiplier only if lowered), M `tests/db/test_compose.py` (db `MEMORY` row, only if raised), M `tests/marketdata/test_frame_cache_capacity.py` (only if multiplier lowered), M `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md` (`## Results`) | — |
| V264-19 | Release and rollout: host installs, legacy archive, first nightly run | 5 | sonnet | M `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md` (`## Results`), M `docs/deploy/DEPLOY_HETZNER.md` (only if a step differs) | — |

## Context refs

```text
V264-1 | part: 1 | code: swingbot/core/infra/deploy_marker.py, swingbot/core/infra/swallowed.py, +swingbot/core/infra/retention.py, tests/infra/test_deploy_marker.py, +tests/infra/test_retention.py | spec: Retention table; Error handling; Testing | needs: -
V264-2 | part: 1 | code: swingbot/core/infra/retention.py, swingbot/core/charts/portfolio_charts.py::render_mc_fan, swingbot/core/charts/cache.py, swingbot/commands/data.py::handle_scrapeall, swingbot/core/scanning/lifecycle_embeds.py, tests/infra/test_retention.py::+test_age_rule_boundaries | spec: Retention table; Testing | needs: V264-1
V264-3 | part: 1 | code: swingbot/core/db/repositories/market_shared.py::MarketSharedRepository, swingbot/core/db/repositories/trades.py::TradeRepository, swingbot/core/db/schema.py, tests/db/conftest.py, +tests/db/test_retention_queries.py | spec: Retention table; Testing | needs: -
V264-4 | part: 2 | code: swingbot/core/scanning/telemetry.py, swingbot/core/infra/deploy_marker.py, +swingbot/core/infra/telemetry_archive.py, +tests/infra/test_telemetry_archive.py | spec: Retention table; Testing | needs: -
V264-4b | part: 2 | code: swingbot/core/scanning/telemetry.py, swingbot/core/infra/deploy_marker.py, +swingbot/core/infra/telemetry_archive.py, +tests/infra/test_telemetry_archive.py | spec: Retention table; Testing | needs: V264-4
V264-5 | part: 2 | code: swingbot/core/infra/telemetry_archive.py, swingbot/core/scanning/telemetry.py::recent_telemetry, swingbot/core/infra/deploy_marker.py::read_markers, tests/infra/test_deploy_marker.py, tests/admin/test_api_v1_risk.py, +tests/scanning/test_telemetry_rows_reader.py | spec: Retention table; Testing | needs: V264-4
V264-6 | part: 2 | code: swingbot/admin/release_windows.py, tests/admin/test_release_windows.py::+test_archived_month_window_renders | spec: Retention table; Testing | needs: V264-5
V264-7 | part: 2b | code: scripts/perf/analysis_phase_report.py, scripts/perf/analysis_cache_soak_report.py, scripts/ops/v106_soak_check.py, tests/scripts/test_analysis_phase_report.py, tests/scripts/test_analysis_cache_soak_report.py, tests/scripts/test_v106_soak_check.py | spec: Retention table | needs: V264-5
V264-8 | part: 3 | code: swingbot/core/infra/retention.py, swingbot/core/infra/telemetry_archive.py::rotate, swingbot/core/db/repositories/market_shared.py::market_shared_repo, swingbot/core/db/repositories/trades.py::trades_repo, swingbot/core/db/engine.py, swingbot/refresher/loop.py, +swingbot/refresher/housekeeping.py, +tests/refresher/test_housekeeping.py | spec: Retention table; Error handling; Testing | needs: V264-2, V264-3, V264-4, V264-4b
V264-8b | part: 3 | code: swingbot/core/infra/retention.py, swingbot/core/infra/telemetry_archive.py::rotate, swingbot/core/db/repositories/market_shared.py::market_shared_repo, swingbot/core/db/repositories/trades.py::trades_repo, swingbot/core/db/engine.py, swingbot/refresher/loop.py, +swingbot/refresher/housekeeping.py, +tests/refresher/test_housekeeping.py | spec: Retention table; Error handling; Testing | needs: V264-8
V264-9 | part: 3 | code: swingbot/refresher/housekeeping.py, swingbot/refresher/loop.py::_inner_tick, swingbot/refresher/lock.py, tests/refresher/test_loop.py, tests/refresher/test_housekeeping.py::+test_maybe_run_skips_outside_refresher_role, +scripts/ops/housekeeping.py, +tests/scripts/test_housekeeping_cli.py | spec: Retention table; Testing | needs: V264-8, V264-8b
V264-10 | part: 3 | code: swingbot/config.py, swingbot/admin/app.py, swingbot/core/analytics/snapshots.py, scripts/db/import_trades.py, scripts/db/import_journal.py, scripts/db/import_account.py, scripts/db/parity_report.py, +tests/infra/test_no_legacy_json_readers.py | spec: Legacy files, once; Testing | needs: -
V264-11 | part: 3 | code: scripts/ops/rollback_checks.py, +scripts/ops/archive_legacy_data.py, +tests/scripts/test_archive_legacy_data.py | spec: Legacy files, once; Testing; Rollout | needs: V264-10
V264-12 | part: 4 | code: docker-compose.yml, tests/db/test_compose.py::+test_every_memory_limit_covers_its_reservation | spec: Soft memory limits; Testing | needs: -
V264-13 | part: 4 | code: swingbot/core/infra/pitr_watch.py, scripts/ops/rollback_checks.py, +scripts/ops/resource_watch.py, +tests/scripts/test_resource_watch.py | spec: 80 % warning, from the host; Testing | needs: -
V264-14 | part: 4 | code: scripts/ops/heartbeat_watch.sh, scripts/ops/install_heartbeat_watch_cron.sh, tests/scripts/test_heartbeat_watch.py, tests/scripts/test_heartbeat_watch_monitor.py, +tests/scripts/test_heartbeat_watch_resource.py | spec: 80 % warning, from the host; Testing | needs: V264-13
V264-15 | part: 4 | code: deploy/hetzner-setup.sh, deploy/deploy.sh, docs/deploy/DEPLOY_HETZNER.md, scripts/ops/rollback_to.sh, +deploy/host/logrotate-swing-bot, +deploy/host/journald-swing-bot.conf, +tests/scripts/test_host_files.py | spec: Host files, installed and documented; Rollout | needs: V264-14
V264-16 | part: 5 | code: swingbot/core/marketdata/data_store.py, swingbot/core/scanning/scan_run.py::run_scan, +tests/marketdata/test_frame_cache_capacity.py | spec: Frame cache sized to the watchlist; Testing | needs: -
V264-17 | part: 5 | code: swingbot/core/marketdata/data_store.py::load_normalized, swingbot/core/scanning/structure.py::rss_mb, +scripts/perf/frame_cache_footprint.py, +tests/scripts/test_frame_cache_footprint.py | spec: Frame cache sized to the watchlist | needs: -
V264-18 | part: 5 | code: docker-compose.yml, scripts/ops/pitr_backup.sh, scripts/ops/rollback_to.sh, swingbot/core/marketdata/data_store.py, docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md | spec: Soft memory limits; Frame cache sized to the watchlist; Results | needs: V264-12, V264-16, V264-17
V264-19 | part: 5 | code: docs/deploy/DEPLOY_HETZNER.md, docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md | spec: Rollout; Results | needs: V264-1, V264-2, V264-3, V264-4, V264-4b, V264-5, V264-6, V264-7, V264-8, V264-8b, V264-9, V264-10, V264-11, V264-12, V264-13, V264-14, V264-15, V264-16, V264-17, V264-18
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-04-v264-resource-guardrails_1-retention-core.md` | V264-1..V264-3 | rule contract, runner, status file, file rules, DB queries |
| 2 | `2026-12-04-v264-resource-guardrails_2-telemetry.md` | V264-4..V264-6 (incl. V264-4b) | crash-safe rotation, `telemetry_rows`, scanning/deploy-marker/release-window readers |
| 2b | `2026-12-04-v264-resource-guardrails_2b-telemetry-reports.md` | V264-7 | perf and soak reports read through `telemetry_rows` |
| 3 | `2026-12-04-v264-resource-guardrails_3-housekeeping-legacy.md` | V264-8..V264-11 | refresher wiring and schedule, dry-run CLI, legacy no-reader test and archiver |
| 4 | `2026-12-04-v264-resource-guardrails_4-host.md` | V264-12..V264-15 | compose limits, resource watch, host files, deploy docs |
| 5 | `2026-12-04-v264-resource-guardrails_5-frame-cache-rollout.md` | V264-16..V264-19 | frame cache capacity, footprint script, measurements, release |

## Spec coverage

| Spec section | Tasks |
|---|---|
| Retention table: shape, runner, boundaries | V264-1, V264-2 |
| Health record (status file, summary, `refresher.job`) | V264-1, V264-8 |
| `--dry-run` CLI | V264-9 |
| Table rows: telemetry / chart cache / full_history + growth / trade charts / `market_fetch_counts` / `logs/events/` (not duplicated) | V264-4, V264-2, V264-2, V264-2 + V264-8, V264-3 + V264-8, none by design |
| Telemetry rotation | V264-4 |
| Readers of older telemetry | V264-5, V264-6, V264-7 |
| Role guard + lock, daily schedule | V264-9 |
| Host files, setup script, docs, `/deploy` prune | V264-15 |
| Legacy files | V264-10, V264-11, V264-19 |
| Soft memory limits + db measurement | V264-12, V264-18 |
| 80 % warning from the host | V264-13, V264-14 |
| Frame cache | V264-16, V264-17, V264-18 |
| Error handling | V264-1, V264-8 |
| Testing list | every task; compose check V264-12 |
| Rollout, blast radius, rollback steps in DEPLOY_HETZNER.md | V264-15, V264-19 |
| Results | V264-18, V264-19 |

## Handoff

Choices made at index time; the deviations from the spec are marked.

- **Resource step cadence: `*/5`, not each minute (deviation).** The spec
  says the host check runs "each minute"; `install_heartbeat_watch_cron.sh:18`
  schedules `heartbeat_watch.sh` at `*/5 * * * *` and two tests assert it
  (`tests/scripts/test_heartbeat_watch.py:68, 287`). The spec's logic
  (hysteresis, 36 h staleness) needs no per-minute sampling, so the step runs
  on every existing run. The spec gets a one-line note in V264-19's Results.
- **Resource state lives in its own file (deviation).** The spec says "the
  script's existing state file". `heartbeat_watch.sh` already keeps one state
  file per check (`STATE_FILE` for the heartbeat word, `MONITOR_STATE_FILE`
  for the monitor), and the heartbeat file holds a bare word a JSON map would
  break. The resource step follows that pattern: `logs/resource_watch.state`
  (JSON, per target). It survives cron restarts exactly as the spec requires.
- **Resource event name: `error` (spec gap filled from v261's catalogue).**
  v261's catalogue is fixed at ten names and has no resource event. On
  weekdays the step calls `emit_event.py error --container host
  logger=host.resource exc_type=ResourceThreshold message="<target> <pct>%
  of limit"` (fields match the catalogued `error` row), only when
  `scripts/ops/emit_event.py` exists, `>/dev/null 2>&1 || true`. The writer
  itself drops weekend days.
- **The reset is silent.** "One webhook notice … resets once use falls below
  70 %": only the rise posts; the reset changes state and writes one log
  line. A missing `housekeeping_status.json` (before the first run) records
  `housekeeping=missing` and does not post; a file older than 36 h posts once.
- **`/deploy` prune:** `deploy.sh:267-268` already runs `docker image prune
  -f`; V264-15 adds only `docker builder prune --keep-storage 1GB -f` beside it.
- **Growth simulation output** is `exports/mc_fan.png` (fixed name, top level
  of `exports/`); the rule matches that pattern non-recursively, so the
  `/export` CSVs and charts at the same level are untouched.
- **Telemetry merge key:** the whole row with `at` normalised (UTC,
  microseconds, `+00:00`), canonical JSON. Rows have no id and the file mixes
  `+00:00` scan rows with `Z` deploy markers; normalising first makes a
  re-merged row identical whatever its source format. Archived rows are
  written back in their original form; only the key and the month bucket use
  the normalised value.
- **`is_referenced` (spec gap: no stored record holds a chart path).** Chart
  files in `config.TRADE_CHART_DIR` are named after the trade:
  `{ticker}_{trade_id}.png` (`scan_run.py:1328`, `short_run.py` the same
  shape) and `{ticker}_{id}_view.png` (`lifecycle_embeds.py:66`). Snapshot,
  decision (`{ticker}_decision.png`) and strategy (`{ticker}_strategy*`)
  charts carry no trade id. `referenced_chart_names(now)` builds the set of
  names `{ticker}_{trade_id}.png` and `{ticker}_{trade_id}_view.png` for
  every trade open or closed within 365 days (`TradeRepository.chart_trades`);
  a chart older than 365 days by mtime is deleted only when its name is not
  in that set. V264-8 carries a verification step: grep every writer under
  `TRADE_CHART_DIR` and confirm `trade["id"]` in `lifecycle_embeds.py` is the
  `trade_id`; a writer with another name shape is added to the set or
  reported `BLOCKED`.
- **v261 dependency, how tasks behave without it.** `config.PROCESS_ROLE`:
  code reads `getattr(config, "PROCESS_ROLE", "local")`, tests set it with
  `monkeypatch.setattr(config, "PROCESS_ROLE", "refresher", raising=False)`,
  so every task builds and tests green before v261 lands; but in production
  the guard would never pass, so **V264-19 starts only once V261-1 is on main
  and deployed** (step 1 checks `git grep -n "^PROCESS_ROLE" swingbot/config.py`
  and the compose `SWINGBOT_CONTAINER: refresher` line). `events.emit`:
  imported lazily inside `housekeeping._emit_job_event`; an `ImportError`
  returns silently. `emit_event.py`: the shell guards it with `[ -f ]`.
  `logs/events/`: not touched by this plan.
- **v260 B6:** the DB-backed test in `tests/db/test_retention_queries.py`
  skips in CI until `TEST_DATABASE_URL` is set there; V264-3 runs it locally
  after `/replicate-prod-db`.
- **Frame-cache fit formula (interpretation of the spec's sentence):** it
  fits when `(964 + max(0, 3 × 150 − 256) × mb_per_frame) × 1.25 ≤ 1400`;
  `max_multiplier` returns the largest integer multiplier satisfying that
  (never below the floor's equivalent). V264-18 records the measured value.
- **Housekeeping runs synchronously in the refresher's inner tick.** The run
  includes the 5 s telemetry settle; at 21:30 UTC (after the close) a few
  seconds' pause in quote refresh is harmless, and it keeps the lock
  semantics trivial.
- **CLI is dry-run only.** An apply from a second process would bypass the
  refresher lock the spec requires; `--dry-run` is required and the script
  exits 2 without it.

- **2026-12-04, part 1 writer:** `RuleResult.removed` counts planned *actions*, not rows; a DB rule (e.g. V264-8's `market_fetch_counts` prune) plans one action and puts its row count in `Action.detail`. Part 3 follows this contract.
- **2026-12-04, part 2 writer:** SPLIT V264-4 -> V264-4b (archive I/O vs `rotate`); V264-7 moved unchanged to part file `_2b-telemetry-reports.md` (part 2 passed 1500 lines). V264-8 now needs V264-4b.
- **2026-12-04, part 3 writer:** SPLIT V264-8 -> V264-8b (rule table vs run). Legacy archive scope read narrowly: only `trades.json`/`journal.json`/`account.json` and their `.json.*` copies (34 on prod) plus the four `_backup_202608*` folders; copies of `plans.json`, `state.json`, `watchlist.json`, `ticker_meta_cache.json` stay unless the partner widens `LEGACY_NAMES`. `{ticker}_{plan_id}_panel.png` (views.py:135) is not trade-id named; it is re-rendered per request, so the 365-day rule pruning it is harmless.
- **2026-12-04, part 4 writer:** `stale_state` may return `"missing"` (logged, never posted); `--disk-pct` optional. The resource step no-ops when `scripts/ops/resource_watch.py` is absent; v261 events emit only after a delivered post. Logrotate adds `su root root`, `missingok`, `notifempty`; V264-19 install checks `logrotate -d` output for `error:` lines. The `deploy.sh` builder prune only warns on failure.
