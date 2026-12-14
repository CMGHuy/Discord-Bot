# v264 — Resource guardrails: one retention table, soft memory limits, an 80 % warning

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer

## Why

Program 2026-12-02 (opened by v260), spec 5 of 6, and v245's sub-project C.
The program grows the watchlist toward ~150 tickers on the same VM (2 vCPU,
3.8 GB RAM, 38 GB disk). Production inventory, 2026-12-02:

| Item | Size / state |
|---|---|
| disk `/` | 17 GB of 38 GB (48 %) |
| `backups/` | 5.7 GB (pgBackRest + restic) |
| `exports/` | 572 MB (chart cache, trade charts, `/export` output, growth sims) |
| `logs/` | 144 MB, of which `restic.log` 116 MB, never rotated |
| `data/scan_telemetry.jsonl` | 9.8 MB, 19.7k rows, never pruned, re-read every scan by `recent_telemetry` |
| `market_fetch_counts` table | ~5.5k rows, grows |
| journald | 198 MB |
| Docker build cache / reclaimable images | 681 MB / 475 MB |
| legacy JSON in `data/` (`trades.json`, `journal.json`, `account.json`, ~25 `.bak`/`predeploy`/`recover` copies) and four `_backup_202608*` folders | ~60 MB, unused since Postgres-only (v116, 2026-10-01) |
| memory limits | none on bot, admin, db; refresher 1 GB |
| live memory | bot 667–964 MB (`rss_mb` p50 697 / max 964), admin ~754 MB, db ~181 MB, refresher ~412 MB; ~1.1 GB available |
| `_normalized_frame_cache` | capped at 256 ticker×timeframe pairs; thrashes past that |

Nothing is on fire, but nothing bounds any of it, and the program adds
load (more tickers, v261 event files, v263's stream).

## Design

### Retention table

One daily `housekeeping` job in the refresher container (after the US
close, 21:30 UTC, **every day including weekends**), table-driven from
`swingbot/core/infra/retention.py`. It runs only where `config.PROCESS_ROLE
== "refresher"` (v260) and under the refresher's existing single-instance
lock (`swingbot/refresher/lock.py`), so no second process ever runs the
same deletes.

**Shape (complexity < 15).** Each rule is a record `Rule(name, plan(now,
root) -> list[Action], apply(action))`; `now` is always a parameter, never
read inside a rule. The runner loops over the table, isolates each rule's
exceptions (a failing rule logs ERROR and the others still run), and
returns per-rule counts and bytes. The database rule takes an injected
connection; the trade-chart rule takes an injected
`is_referenced(path) -> bool`. Age rules delete when age is **strictly
greater** than the limit (`mtime < now − limit`).

**Health record that survives weekends.** v261 writes no events on
Saturday and Sunday, so the job's health is never read from events. Each
run writes `logs/housekeeping_status.json` atomically (temp file then
rename): `{started, finished, outcome, rules: {name: {removed, bytes,
error}}}`, and logs one summary line. It also emits v261's `refresher.job`
on weekdays (a no-op on weekends). The host resource watch below reads the
status file and warns when `finished` is older than 36 h, so a job that
silently stopped is noticed on any day.

A `--dry-run` CLI (`scripts/ops/housekeeping.py`) prints the plan without
deleting.

| Target | Rule |
|---|---|
| `data/scan_telemetry.jsonl` | Monthly rotation (scheme below); keep 6 monthly archives `data/telemetry/scan_telemetry-YYYY-MM.jsonl.gz`. Deploy markers are kept permanently: before a month archive is pruned, its `"type": "deploy"` rows are merged by row key into `data/telemetry/deploys.jsonl.gz`, which is never pruned and which every reader includes (partner decision 2026-12-11). |
| `exports/chart_cache/` | Delete entries whose mtime is older than 14 days. |
| `exports/full_history/`, growth simulation output | Delete after 7 days; regenerated on demand. |
| `exports/trade_charts/` | Keep for trades closed in the last 12 months; an older chart is deleted only if `is_referenced` is false (the plan's brief lists every stored record that holds a chart path). |
| `market_fetch_counts` | Delete rows older than 90 days. |
| `logs/events/` | v261's own pruner (newest 10 weekday files); not duplicated here. v261 runs it from the bot, so while the bot is down nothing prunes; neither spec assumes the other covers a long outage. |

**Telemetry rotation, crash-safe and append-safe.** `telemetry.py:27` and
`deploy_marker.py:44` open the file in append mode on every write, from
every container. So the rotation never rewrites the live file in place:
1. rename `scan_telemetry.jsonl` to `scan_telemetry.rotating.jsonl`
   (atomic; writers' next open creates a fresh live file);
2. wait 5 s for any open append handle to close;
3. split the renamed file: rows of closed months go to
   `scan_telemetry-YYYY-MM.jsonl.gz` (written to a temp name, fsynced,
   renamed; a month whose archive already exists is merged by row key so a
   rerun never duplicates), rows of the current month are appended back to
   the live file;
4. delete the renamed file only after every archive is renamed into
   place. A crash at any step leaves the renamed file, and the next run
   resumes from it.

**Readers of older telemetry.** Readers that need more than the current
month go through one new helper, `telemetry_rows(since)`, which reads the
archives it needs plus the live file: `recent_telemetry`, the soak
reports, `analysis_phase_report.py`, and the release-window readers
(`deploy_marker.read_markers`, `deploy_marker.py:61-73`, and
`admin/release_windows.py:34, 79-90`), so older release windows on the
admin page do not go empty.

### Host files, installed and documented

Kept in the repo under `deploy/host/`, installed on the VM via
`mirror-prod`, **and** added to `deploy/hetzner-setup.sh` and
`docs/deploy/DEPLOY_HETZNER.md` so a rebuilt VM gets them:
- `/etc/logrotate.d/swing-bot`: `logs/restic.log`, `pitr_backup.log`,
  `pitr_verify.log`, `backup.log`, `*_cron.log`, `heartbeat_watch.log`:
  weekly, keep 8, compress, `copytruncate`.
- journald `SystemMaxUse=200M` (drop-in under
  `/etc/systemd/journald.conf.d/`).
- `/deploy` gains a post-step: `docker builder prune --keep-storage 1GB -f`
  and `docker image prune -f`.

### Legacy files, once

`scripts/ops/archive_legacy_data.py --dry-run | --apply`: tars the legacy
JSON files and the `_backup_202608*` folders into
`backups/legacy/legacy-data-2026-12.tar.gz` (spec 6 pulls it to the
partner's PC), verifies that the archive opens and lists every file with
matching sizes, then deletes the loose copies. A failed verification
deletes nothing and exits non-zero; a rerun after `--apply` finds nothing
and exits 0.

Before it runs, a test (`tests/infra/test_no_legacy_json_readers.py`,
`infra` suite) asserts that no code path **opens** those filenames: it
scans `swingbot/`, `scripts/` and `admin_ui.py` for `open(`/`Path(...)`
reads of the names, ignoring docstrings and comments (`config.py:58,571`,
`scan_run.py:248`, `admin/app.py:73` mention them), with a named allowlist
for the importers that read them by design (`scripts/db/import_trades.py`,
`import_journal.py`, `import_account.py`, `parity_report.py`). Those keep
working against the tarball if ever needed.

### Soft memory limits

`docker-compose.yml`:

| Container | `mem_limit` | `mem_reservation` |
|---|---|---|
| bot | 1.4 GB | 700 MB |
| admin | 1.1 GB | 750 MB |
| db | 768 MB | 200 MB |
| refresher | 1 GB (unchanged) | 400 MB |

The limits sum past physical RAM on purpose: they are ceilings that stop
one runaway process from taking the box, not reservations. `db` gets 768
MB, not 512: `pgbackrest archive-push` (`docker-compose.yml:54`) and the
backups `rollback_to.sh:27, 54` runs inside the same cgroup, and an OOM
kill there halts every store write. Before the limit ships, the plan
measures db peak memory during one nightly `pitr_backup.sh` run and one
manual `pgbackrest backup` (`docker stats` sampled every 2 s) and sets the
limit to at least 1.5× that peak.

### 80 % warning, from the host

A process inside one container cannot see the others' cgroups, and the
bot -- the likeliest runaway -- cannot warn about its own OOM kill. So the
check runs **on the VM host**: `scripts/ops/heartbeat_watch.sh`, which
already runs from cron and posts through its webhook
(`heartbeat_watch.sh:167, 232`), gains a resource step each minute:
- `docker stats --no-stream` for every container's memory against its
  limit;
- `df` for the data volume;
- the age of `logs/housekeeping_status.json`.

It runs every day, weekends included (no `in_session` gate, unlike the
session verdicts in `ops_watch.py:79`). Above **80 %**: one webhook notice
and, on weekdays, a v261 event via `emit_event.py --container host`; the
notice resets once use falls below **70 %**. Hysteresis state is kept per
target (each container, the disk) in the script's existing state file, so
a cron restart never re-notifies. The decision is a pure function,
`next_state(prev, pct) -> (state, notify)`, in a small Python helper the
script calls, so it is unit-tested without Docker or Discord. No database
table or status row is added.

### Frame cache sized to the watchlist

A pure `frame_cache_capacity(n_tickers) = max(256, 3 × n_tickers)` sets
`_normalized_frame_cache`'s capacity (`data_store.py:257`), read at scan
start. Shrinking evicts least-recently-used entries down to the new size;
growing only raises the cap. Before shipping, the plan measures bytes per
cached frame on production (`rss_mb` delta over a warm scan divided by
frames held) and checks that 3 × 150 frames fit under the bot's 1.4 GB
ceiling with 25 % headroom over today's 964 MB peak; if not, the
multiplier is lowered to what fits and the spec records it. `rss_mb`
before and after goes in `## Results` at 92 and at the next watchlist step.

## Error handling

A failing retention rule logs ERROR, records `outcome=error` in the status
file (and the weekday event), and the other rules still run. Housekeeping
never touches Postgres tables other than `market_fetch_counts` and never
touches `backups/` except to write the legacy archive.

## Testing

- Rules on temp trees with an injected `now` and `os.utime`: 13 days kept,
  exactly 14 days kept, 15 deleted; 6/7/8 days likewise; trade charts:
  a referenced old chart kept, an unreferenced one deleted (and removing
  the reference check fails this test); dry run deletes nothing.
- Runner: a rule that raises leaves the others run and the status file
  records the error; the status file is written atomically.
- Telemetry rotation: closed months gzipped, 6 kept; an append between the
  rename and the split lands in the live file; a crash after the archive
  write resumes without duplicating rows; running twice changes nothing;
  `telemetry_rows(since)` spans archives and the live file; release
  windows for an archived month still render; pruning a month carries its
  deploy markers (only those) into `deploys.jsonl.gz` before the delete, a
  rerun after a crash between the two adds no duplicate, and the markers
  are still read after the month is gone.
- `market_fetch_counts` prune: the cutoff via an injected `now`, plus one
  local DB-backed test (`/replicate-prod-db` first; CI runs it once v260's
  B6 sets `TEST_DATABASE_URL`).
- Legacy archiver: dry run lists; apply archives, verifies, deletes; a
  truncated archive deletes nothing and exits non-zero; rerun is a no-op;
  the no-reader test ignores docstrings and honours the allowlist.
- Host resource watch: `next_state` for 79/81/69/71 % gives one notice and
  one reset; targets are independent; a restored state file does not
  re-notify; a stale status file warns.
- Frame cache: `frame_cache_capacity` at 0, 85, 86, 150 tickers; shrink
  evicts LRU.
- Compose: `tests/db/test_compose.py` gains a check that every service's
  `mem_limit >= mem_reservation` (per-service only; the sum exceeds RAM
  by design).
- Housekeeping does not start outside the `refresher` role.

New tests join the suites that own their modules (`infra` for
`swingbot/core/infra/`), split by feature if a suite passes `max_tests`.

## Rollout

One worktree, one release. After deploy, via `mirror-prod`: install the
host files, run `archive_legacy_data.py --dry-run` then `--apply`, run
`housekeeping.py --dry-run` and record its plan, then let the first
nightly run happen. Record before/after sizes in `## Results`.

**Blast radius and rollback.**

| Change | Blast radius | Rollback |
|---|---|---|
| housekeeping deletes | `exports/`, rotated telemetry, `market_fetch_counts` rows | regenerable outputs; telemetry archives are kept 6 months, deploy markers permanently (`data/telemetry/deploys.jsonl.gz`); the dry run is recorded first |
| telemetry rotation | admin release windows, soak reports | readers use `telemetry_rows`; the previous image reads only the live file (older months then missing from its views, no data lost) |
| memory limits | an OOM kill restarts one container | remove the lines from `docker-compose.yml`, `docker compose up -d` |
| logrotate / journald | host logs | delete `/etc/logrotate.d/swing-bot` and the journald drop-in, `systemctl restart systemd-journald` |
| `/deploy` prune step | build cache only | revert the step |
| legacy archive | loose legacy files | untar `backups/legacy/legacy-data-2026-12.tar.gz` in place |

`scripts/ops/rollback_to.sh` (`:59-92`) restores image and database only,
so these host steps are written in `DEPLOY_HETZNER.md` beside it.

## Out of scope

- Backups and their off-site copy (spec 6).
- Scan speed (v245, v262).

## Results

### Rollout (V264-19, 2026-12-12)

Deployed 18e9cbac6 (bot 2.23.0) by re-running CI run 48989927844 about 22:10 UTC;
V261-1 was live (`PROCESS_ROLE=refresher`).

| Measure | Before | After first run |
|---|---|---|
| disk used (`/` volume, 38 GB) | 18 GB (51 %) | 19 GB (52 %), one extra image, 490 MB reclaimable |
| `exports/` | 613 MB | 613 MB |
| `logs/` | 175 MB | 175 MB |
| `backups/` | 6.7 GB | 6.8 GB (holds the legacy tarball) |
| `data/` | 780 MB | 694 MB |
| `data/scan_telemetry.jsonl` | 11.8 MB, 21,014 lines | 1.9 MB, 1,542 lines (+ 5 monthly archives, 19,473 rows) |
| `data/` legacy files | 41 paths | archived to `backups/legacy/legacy-data-2026-12.tar.gz` (138 files, 80.9 MB -> 13.0 MB) |
| journald | 195 MB | 195 MB (cap 200 MB) |
| build cache (`docker system df`) | not read | 681 MB |
| `market_fetch_counts` rows | 9,634, oldest 2026-10-20 | 9,636, oldest 2026-10-20 |

- First housekeeping run: 22:11:06 -> 22:11:52 UTC, `outcome=ok`, no rule errors.
  telemetry rotated 2026-07..11 (pruned 0), growth_sims 1 file / 64,424 bytes,
  chart_cache, full_history, trade_charts and market_fetch_counts 0.
- Host files installed; `logrotate -d` considered 11 logs from the six patterns
  and printed 0 `error:` lines.
- Memory limits live (`docker inspect`): bot 1400m/700m, admin 1100m/750m,
  db 768m/200m, refresher 1g/400m. Resource watch armed, all targets `ok`
  (`housekeeping` was `missing` until the first run, no post).
- Frame cache after the change (read 2026-12-14 15:02 UTC, session still
  running): `capacity` 276, 122 entries, 2388 hits / 122 misses at 92 tickers;
  `rss_mb_max` 768.2 MB over 27 scans since 12:51 UTC (limit 1400 MB; before the
  change 963.9 MB over 4,796 scans, a much longer window), scan p50 0.68 s
  against the 0.7 s target. Nightly housekeeping of 2026-12-13 21:30 UTC:
  `outcome=ok`, no rule errors.
- **Deviation:** no housekeeping dry run before the first real run. The partner
  chose to deploy after 21:30 UTC, so the job was due at refresher start.
- **Deviation:** the host resource step runs on the existing `*/5` heartbeat
  cron, not each minute (the hysteresis and the 36 h staleness need nothing
  finer). Its per-target state lives in `logs/resource_watch.state`, not in the
  heartbeat's state file.

### Pre-ship measurements (V264-18)

- **db memory during backups** (`docker stats` every ~2 s, swing-db, VM clock
  UTC): manual `pgbackrest --type=full backup` on 2026-12-11 22:05 UTC took
  13 s and peaked at 165.3 MiB (5 samples). The nightly `pitr_backup.sh`
  sample (a `diff` on Saturday 2026-12-12 02:30 UTC) was cancelled: a diff is
  lighter than the full already measured. 1.5 x 165.3 = 248 MiB, below 768 ->
  `db.mem_limit` stays 768m.
- **Frame cache:** 90 frames held (watchlist 92), rss 136.6 -> 184.2 MB,
  0.529 MB per frame (pandas deep size 0.468 MB). Fit at 150 tickers with 25 %
  headroom over a 964 MB peak under 1400 MB: max multiplier 3 ->
  `FRAME_CACHE_PER_TICKER` stays 3 (projected 1,330 MB at 450 frames).
- **Bot rss before the change, at 92 tickers:** `rss_mb_max` 963.9 MB over
  scans since 2026-11-01 (4,796 scans, scan p50 2.24 s). The after-deploy
  reading is in V264-19's entry; the next watchlist step adds a third.

## Panel review

Panel 2026-12-02 (staff-engineer, senior-engineer).

- staff-engineer (BLOCKING): no rollback or blast radius for host files, limits and deletions -- applied: table, steps written beside `rollback_to.sh` in DEPLOY_HETZNER.md
- staff-engineer: weekend runs leave no record under v261's weekend silence -- applied: atomic status file, read by the host watch; job runs every day
- staff-engineer: in-container cgroup reads cannot see other containers; a bot OOM warns nobody -- applied: host-side check in `heartbeat_watch.sh`
- staff-engineer: unnamed status row -- applied: none added (status file)
- staff-engineer: release-window readers lose rotated months -- applied: `telemetry_rows(since)` used by every reader
- staff-engineer + senior-engineer: rotation races concurrent appends; crash order loses or duplicates rows -- applied: rename-then-split, resumable, idempotent
- staff-engineer: db 512 MB vs pgBackRest in its cgroup -- applied: 768 MB, measured against a backup peak first
- staff-engineer: frame cache growth vs the 1.4 GB ceiling -- applied: bytes-per-frame measured, multiplier lowered if it does not fit
- staff-engineer: legacy grep test fails on docstrings and importers -- applied: `open()` reads only, allowlist
- staff-engineer: host files not in DEPLOY_HETZNER.md / setup script -- applied
- staff-engineer: resource check must not gate on the session -- applied
- staff-engineer: housekeeping role guard -- applied: `PROCESS_ROLE == "refresher"` plus the refresher lock
- senior-engineer: rule contract for complexity -- applied: `Rule` record, isolating runner
- senior-engineer: inject `now`, pin the boundary -- applied: strictly greater
- senior-engineer: reference lookup injected, mutation test -- applied
- senior-engineer: archiver failure path and rerun -- applied
- senior-engineer: name the test file and suite -- applied
- senior-engineer: per-target hysteresis, restart, pure `next_state` -- applied
- senior-engineer: frame cache capacity function and resize semantics -- applied
- senior-engineer: a raising rule test; DB test skipped in CI -- applied
- senior-engineer: name the compose test -- applied: `tests/db/test_compose.py`

Pre-close-out panel 2026-12-14 (staff-engineer, senior-engineer) over
`3932bfa62^1...3932bfa62`: 0 blocking. All advisories are recorded, none applied.

- staff-engineer: the 150-ticker projection (1,330 MB) is 95 % of the bot limit, above the 80 % warning line -- recorded: re-measure and re-decide the multiplier or limit before the next watchlist step
- staff-engineer: frame cache reading missing from Results -- applied: read above
- staff-engineer: the rollback row relies on a recorded dry run, which the rollout skipped -- recorded
- staff-engineer: housekeeping records counts and bytes, not deleted paths -- recorded
- senior-engineer: one undeletable file stops the rest of its rule every night -- recorded
- senior-engineer: the host watch reads the status file's age, not its `outcome` -- recorded
- senior-engineer: a failed resource helper's traceback is overwritten by the next run -- recorded
- senior-engineer: `prune_archives` has no production caller -- recorded
