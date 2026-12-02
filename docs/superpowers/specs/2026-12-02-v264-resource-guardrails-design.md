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
close, 21:30 UTC), table-driven from `swingbot/core/infra/retention.py`.
Each rule logs what it would remove and what it removed, and emits a v261
`refresher.job` event with counts and bytes. A `--dry-run` CLI
(`scripts/ops/housekeeping.py`) prints the plan without deleting.

| Target | Rule |
|---|---|
| `data/scan_telemetry.jsonl` | Monthly rotation: rows of closed months move to `data/telemetry/scan_telemetry-YYYY-MM.jsonl.gz`; keep 6 monthly files. Readers of recent telemetry read only the current file; any reader that needs older months (the soak reports, `analysis_phase_report.py`) learns to open the archives. |
| `exports/chart_cache/` | Delete entries not accessed (mtime) for 14 days. |
| `exports/full_history/`, growth simulation output | Delete after 7 days; regenerated on demand. |
| `exports/trade_charts/` | Keep for trades closed in the last 12 months; an older chart is deleted only if no stored record references its path (the plan checks which records store chart paths). |
| `market_fetch_counts` | Delete rows older than 90 days. |
| `logs/events/` | v261's own pruner (newest 10 weekday files); not duplicated here. |

Outside the app, installed on the VM via `mirror-prod` from files kept in
the repo under `deploy/host/`:
- `/etc/logrotate.d/swing-bot`: `logs/restic.log`, `pitr_backup.log`,
  `pitr_verify.log`, `backup.log`, `*_cron.log`, `heartbeat_watch.log`:
  weekly, keep 8, compress, `copytruncate`.
- journald `SystemMaxUse=200M`.
- `/deploy` gains a post-step: `docker builder prune --keep-storage 1GB -f`
  and `docker image prune -f`.

### Legacy files, once

`scripts/ops/archive_legacy_data.py --dry-run | --apply`: tars the legacy
JSON files and the `_backup_202608*` folders into
`backups/legacy/legacy-data-2026-12.tar.gz` (spec 6 pulls it to the
partner's PC), verifies the archive lists every file, then deletes the
loose copies. Before it runs, a test asserts that no code path opens those
filenames (a grep-based test over `swingbot/`, `scripts/` and
`admin_ui.py`).

### Soft memory limits

`docker-compose.yml`:

| Container | `mem_limit` | `mem_reservation` |
|---|---|---|
| bot | 1.4 GB | 700 MB |
| admin | 1.1 GB | 750 MB |
| db | 512 MB | 200 MB |
| refresher | 1 GB (unchanged) | 400 MB |

The limits sum past physical RAM on purpose: they are ceilings that stop
one runaway process from taking the box, not reservations.

### 80 % warning

The existing ops watch (`ops_watch.py`, 1-minute loop) reads, each tick:
- per-container memory use against its limit, from the cgroup files the
  containers already expose (`/sys/fs/cgroup/memory.current` and
  `memory.max` inside each container; the bot reads its own, and the
  refresher's housekeeping writes the others' readings to a small status
  row once a minute; the plan picks the simplest working source);
- disk use of the data volume.

Above **80 %**: one Discord ops notice and a v261 event; the alert resets
once use falls below **70 %** (hysteresis, no flapping).

### Frame cache sized to the watchlist

`_normalized_frame_cache` capacity becomes `max(256, 3 × watchlist
tickers)`, read at scan start; `rss_mb` before and after is recorded in
`## Results` at 92 and at the next watchlist step.

## Error handling

A failing retention rule logs ERROR, emits the event with `outcome=error`,
and the other rules still run. Housekeeping never touches Postgres tables
other than `market_fetch_counts` and never touches `backups/` except to
write the legacy archive.

## Testing

- Retention rules on temp trees: age boundaries (13/15 days, 6/8 days),
  monthly rotation keeps 6 and gzips, trade-chart reference check, dry
  run deletes nothing.
- `market_fetch_counts` prune deletes only rows older than 90 days
  (DB-backed test, `/replicate-prod-db` first).
- Legacy archiver: dry run lists, apply archives then deletes, archive
  verified before delete; the no-reader test.
- Ops watch: 79/81/69/71 % sequences give one notice and one reset.
- Compose file parses with the new limits (existing compose test, if any,
  extended).

## Rollout

One worktree, one release. After deploy, via `mirror-prod`: install the
logrotate and journald files, run `archive_legacy_data.py --dry-run` then
`--apply`, run `housekeeping.py --dry-run` and record its plan, then let
the first nightly run happen. Record before/after sizes in `## Results`.

## Out of scope

- Backups and their off-site copy (spec 6).
- Scan speed (v245, v262).

## Results

_Filled after the first housekeeping run._
