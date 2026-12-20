# v265 — Backup resilience: scheduled pull to the partner's PC, backup freshness watch, monthly automated restore drill

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer

## Why

Program 2026-12-02 (opened by v260), spec 6 of 6. The partner asked that
data be "backed up and fresh". Production, 2026-12-02:

| Backup | Schedule | State |
|---|---|---|
| `backup_db.sh` pg_dump → `data/backups/db/` | daily 03:00 UTC | last 2026-12-02, 3.1 MB |
| pgBackRest PITR (`pitr_backup.sh`) | daily 02:30 UTC | completed 2026-12-02 |
| restic `market_data` (`restic_hourly.sh`) | hourly :07 | 722 snapshots, ~2 GB |
| `pitr_verify.sh` (pgbackrest verify + restic check) | monthly, 1st 04:00 UTC | PASS 2026-12-01 |
| `pitr_drill.sh` (real PITR restore to an exact second) | **not scheduled** | last run 2026-10-01 |
| off-VM copy (`pull_backups.sh` to the partner's PC) | **manual** (`/backup-pull`) | **last good pull 61 days ago** |

Every copy above lives on the VM's own disk except the manual pull. A lost
VM or disk would lose about two months of trades, plans and journal. The
partner chose (2026-12-02): backups stay on the VM and are **pulled back
to this PC on a schedule**; a **monthly automated restore drill**; a
Discord warning after **7 days** without a good pull.

## Design

### Job status files (the one source of "last success")

Log files are a poor health source: v264 rotates `pitr_backup.log` and
`pitr_verify.log` weekly, so a monthly `VERDICT ... PASS` moves into a
`.gz` within days, and v261 writes no events on weekends. So every backup
job writes its own status file at the end of each run, atomically (temp
file then rename), the way v264's `housekeeping_status.json` does:
`backups/status/<job>.json` = `{job, finished, outcome, detail}` for
`backup_db` (the 03:00 cron run only, see below), `pitr_backup`,
`restic_hourly`, `pitr_verify`, `pitr_drill` and `pc_pull`. A small shared
helper, `scripts/ops/write_status.sh <job> <outcome> [detail]`, does the
write so every script uses one format. Log lines stay for humans
(`DEPLOY_HETZNER.md:556` keeps reading them).

### Scheduled pull

- `scripts/ops/install_pull_task.ps1` (run once by the partner, kept in
  the repo): registers the Windows scheduled task **"SwingBot backup
  pull"**, daily 09:00 local, `StartWhenAvailable` (a missed run starts as
  soon as the PC is on), only when a network is available, and **only when
  the user is logged on** (`ssh-hetzner.sh:14-16` shells out to `wsl ssh`,
  which needs the logon session). It runs the existing
  `scripts/ops/pull_backups.sh` through Git Bash from the main checkout,
  appending to `backups/pull_task.log`. `-Uninstall` removes it.
- **A recorded exception to "scheduled work runs on the VM"**
  (`working-conventions.md` § Scheduling far-off work): pulling *to* the
  PC can only run on the PC. The partner chose it (2026-12-02); this spec
  adds one line to that section naming the task as the exception.
- `pull_backups.sh` is unchanged in what it pulls and verifies (manifest
  verify, keep 10, `LAST_GOOD_PULL`). Additions:
  - after a verified pull it writes `/opt/swing-bot/backups/LAST_PC_PULL`
    (`<iso stamp> <bytes> <manifest sha256>`) and `backups/status/pc_pull.json`
    on the VM through `ssh-hetzner.sh`;
  - after a failed pull it writes `LAST_PC_PULL_FAILED` (`<iso stamp>
    <reason>`), so the VM knows "PC off" from "pull broken";
  - both writes happen in `cleanup_outbox` (`pull_backups.sh:135-150`)
    **without masking `rc`**: the pull's own verdict is the exit status,
    and a failed status write after a good pull is logged as a warning,
    never turning PASS into FAIL or the reverse.
- The pull stage's own `backup_db.sh` run (`pull_backups.sh:55`) passes
  `--source pull`, which writes no `backup_db` status, so a daily 09:00
  pull can never hide a dead 03:00 cron.
- v264's legacy archive (`backups/legacy/`, ~60 MB, written once) is pulled
  **once**, keyed by its sha256 (skipped when the PC already holds that
  hash), and kept outside the `--keep 10` rotation.

### Backup freshness watch (on the VM host)

There is no hourly ops watch to extend; the host already runs
`scripts/ops/heartbeat_watch.sh` every 5 minutes from cron
(`install_heartbeat_watch_cron.sh`), posting through its webhook, and v264
adds its resource step there. v265 adds a **backup step** to the same
script, evaluated once an hour (tracked in its existing state file,
`logs/heartbeat_watch.state`), reading only the status files:

| Backup | Status file | Warn when older than |
|---|---|---|
| PC pull | `pc_pull.json` (plus `LAST_PC_PULL_FAILED` for the reason) | **7 days** |
| pg_dump (03:00 cron) | `backup_db.json` | 26 h |
| pgBackRest | `pitr_backup.json` | 26 h |
| restic | `restic_hourly.json` | 3 h |
| monthly verify | `pitr_verify.json` | 35 days |
| restore drill | `pitr_drill.json` | 35 days |

A stale or failed item posts **one webhook notice per day** until it
recovers (naming the item, its age, and for the PC pull the failure reason
if `LAST_PC_PULL_FAILED` is newer); recovery posts a single all-clear. The
per-item "last notified" day and state live in `logs/heartbeat_watch.state`,
never in events. On weekdays the step also calls
`scripts/ops/emit_event.py --container host backup.job ... outcome=stale`
(v261), best-effort only; weekends write none, and nothing reads events
for health. The decision is a pure function in the same Python helper v264
adds, unit-tested without cron or Discord. Owner: this spec; the step
lives as long as the backups it watches.

The SessionStart hook (`.claude/hooks/session-cursor.ps1`) uses the same
7-day threshold for its local warning, so both sides agree.

### Monthly automated drill

- Cron on the VM: `30 4 2 * *` (the 2nd, after the 1st's verify), added
  to `install_pitr_crons.sh` (`:20-28`: chmod list, the `grep -vE`
  filter, `cronline "30 4 2 * *" pitr_drill.sh restic pitr_drill.log`), so
  reruns stay idempotent and a rebuilt VM gets it; the cron table in
  `docs/deploy/DEPLOY_HETZNER.md:666` gains the row. It runs under the same
  `flock` as restic and verify (`logs/restic.lock`), so none of the three
  overlap; skip-and-log if the lock is held, as the existing entries do.
- **Teardown on every exit.** `pitr_drill.sh` has no `trap` today (it runs
  `set -euo pipefail`, line 11, and tears down only at line 62), so any
  earlier failure would leave the `swingbot-drill` Postgres running on the
  3.8 GB VM. The script gains `trap cleanup EXIT` that always runs
  `docker compose -p swingbot-drill ... down -v`, and writes a `VERDICT`
  line and `pitr_drill.json` on every exit path (FAIL with the step that
  failed).
- **Memory budget.** The scratch Postgres runs with `mem_limit: 512m`,
  and the drill first checks free memory (`/proc/meminfo` `MemAvailable`
  ≥ 900 MB, v264's limits included); below that it skips with
  `outcome=skipped-memory`, which the watch reports like a failure after
  35 days.
- Core checks unchanged (before/after marks, trade record hash,
  `signal_state` hash), plus:
  - row counts of `trades`, `plans` and `signal_state` with a predicate
    pinned to the target: `created_at <= target` (or the table's commit
    timestamp column the plan's brief names) on production and on the
    restore, so rows committed later in the same second
    (`pitr_drill.sh:29-33` truncates to the whole second) never cause a
    false FAIL;
  - a restic spot check: restore from the latest `market_data` snapshot
    one file whose live mtime **predates** the snapshot time, and compare
    sha256s; if every candidate changed since, compare against the
    snapshot's own recorded content hash instead.
- Verdict: PASS → one line in the ops channel; FAIL → an ops notice with
  the failing check; both via the webhook, plus the weekday-only
  `backup.job job=drill` event.
- The cron line and the script changes are committed; installing the cron
  goes through `mirror-prod`.

## Error handling

- Pull task failures never delete anything; the existing `.partial`
  handling stays.
- A status file that is missing or unreadable reports `unknown`, which
  counts as stale after its threshold.
- A drill failure always tears the scratch project down (the new `trap`)
  and never touches production data beyond the existing `pitr_drill`
  marks schema.

## Testing

- `pull_backups.sh` test seams (`PULL_STAMP`, `SWINGBOT_BACKUPS_DIR`,
  `SSH_HETZNER` stub): success writes `LAST_PC_PULL` and `pc_pull.json`
  with the manifest hash; failure writes `LAST_PC_PULL_FAILED` with the
  reason; a failing status write after a good pull still exits 0, and
  after a bad pull still exits non-zero; `--source pull` writes no
  `backup_db` status; the legacy archive is skipped when its hash is
  already held.
- `write_status.sh`: atomic write, fixed format.
- `install_pull_task.ps1`: a Pester-free smoke test that the generated
  task XML has `StartWhenAvailable`, the 09:00 trigger, "run only when
  user is logged on" and the right command (run with `-WhatIf`).
- Freshness step: each status file parsed from fixtures; thresholds at
  boundary ages; one notice per day; one all-clear; `unknown` handling;
  state survives a restart without re-notifying.
- Drill: the `trap` tears down after a forced early failure (stubbed
  docker); the memory pre-check skips; the pinned row-count comparison and
  the restic spot-check picker unit-tested on fixtures; the full drill is
  proven by its first scheduled run on the VM, recorded in `## Results`.

## Rollout

1. Worktree; one release.
2. Partner runs `install_pull_task.ps1` once; first scheduled pull recorded.
3. Via `mirror-prod`: rerun `install_pitr_crons.sh` (adds the drill),
   run the drill once by hand to prove it; record the verdict.
4. Confirm the freshness step reports all items fresh.

**Rollback.** Windows task: `install_pull_task.ps1 -Uninstall`. Drill
cron: remove its line via `install_pitr_crons.sh` from the previous
commit. Freshness step: revert `heartbeat_watch.sh`. Status files are
inert if nothing reads them. `pitr_drill.sh` changes revert with the
commit; the `trap` only adds a teardown.

## Out of scope

- A third-party off-site storage target (partner chose PC pull).
- Retention of the backup repos themselves (pgBackRest 30-day full,
  restic 30-day forget are unchanged).

## Results

Rollout readings, 2026-12-16 (VM read-only via `ssh-hetzner.sh`):

- Drill cron `30 4 2 * *` installed once under the `# v116 PITR` marker. Hand-run drill 2026-12-15: `VERDICT 2026-12-15 target=2026-12-15 09:29:29+00 PASS`, counts `trades=1746 plans=1442 signal_state=5190` equal on production and restore, restic spot check `market_data/daily/V.csv` hash equal.
- Freshness watch: all six items (`backup_db`, `pc_pull`, `pitr_backup`, `pitr_drill`, `pitr_verify`, `restic_hourly`) `bad: false`, `notified_day: null`, last evaluated 2026-12-16T20:15Z.
- PC pull: Windows task `SwingBot backup pull` installed by the partner; `pc_pull.json` and `LAST_PC_PULL` on the VM (2026-12-15T10:29:40Z). The first unattended run (2026-12-16 08:23 UTC, after the PC woke past 09:00) started twice in the same second; one copy took the lock and died without logging, the other was refused (task exit 2). Hand-started runs the same evening passed (252 MB, then 4 MB). Hardening shipped: `start pid=`/`finish pid= rc=` lines in `pull_task.log`, and the task sets `PULL_REFUSE_RC=0` so a refused copy exits 0. The partner re-runs `install_pull_task.ps1` to register it. Root cause of the silent death is unexplained; a start line with no finish line in `pull_task.log` marks the next occurrence.
- The first scheduled drill (2027-01-02 04:30 UTC) is appended here afterwards, not waited on.

## Panel review

Panel 2026-12-02 (staff-engineer).

- staff-engineer (BLOCKING): `pitr_drill.sh` has no `trap`; an early failure leaves the scratch Postgres running and writes no VERDICT -- applied: `trap cleanup EXIT`, verdict and status on every path
- staff-engineer: v264's weekly log rotation hides monthly verdicts -- applied: atomic per-job status files are the only health source
- staff-engineer: the pull's own `backup_db.sh` run hides a dead 03:00 cron -- applied: `--source pull` writes no status
- staff-engineer: no hourly ops watch exists; name script, installer, state -- applied: backup step in `heartbeat_watch.sh`, hourly via its state file
- staff-engineer: `backup.job` events best-effort; weekend silence -- applied: health never read from events
- staff-engineer: drill cron belongs in `install_pitr_crons.sh` and the DEPLOY_HETZNER cron table -- applied
- staff-engineer: same-second rows cause false FAILs -- applied: counts pinned with `<= target`
- staff-engineer: restic spot check against a live file rewritten hourly -- applied: pick a file older than the snapshot
- staff-engineer: WSL needs a logged-on user; record the PC-task exception -- applied
- staff-engineer: status writes must not mask `rc` -- applied, both cases tested
- staff-engineer: pull the legacy archive once, outside `--keep 10` -- applied
- staff-engineer: no rollback; scratch Postgres memory budget -- applied: rollback steps, 512 MB limit, `MemAvailable` pre-check

Pre-close-out panel 2026-12-15 (staff-engineer, merged diff `e2909edd8~1..d24e6dedc`): no BLOCKING, eight ADVISORY.

- staff-engineer: stage `mkdir "$OUT"` not idempotent, a same-minute rerun of a killed pull fails (`pull_backups.sh:55`) -- applied: stage replaces the stamp's leftover folder
- staff-engineer: the task's two-hour limit skips the EXIT trap, leaving the VM outbox and an unfinished local pull -- applied: next pull marks pulls newer than the last good one `.FAILED`; runbook names the recovery (the outbox copy is swept after 120 minutes; no code can run on a kill)
- staff-engineer: unfinished folders take `--keep 10` slots and could pass for a restore set -- applied: same marking, done before the prune
- staff-engineer: hand `/backup-pull` and the task are not serialised -- applied: `backups/.pull.lock` (taken over after three hours), exit 2 for the second pull
- staff-engineer: the unattended drill runs beside the live scan -- rejected as code change: the 512 MB cap and `MemAvailable` floor are the accepted guard; runbook now says so
- staff-engineer: a lock- or memory-skipped drill gives about four weeks of STALE with no named response -- applied: runbook names the hand run as the response
- staff-engineer: an unconfirmed WAL archive falls through to a confusing `step=restore` -- applied: fails at `step=archive`
- staff-engineer: `LAST_PULL`/`LAST_GOOD_PULL` written before `prune`/`du`, so a failure there disagrees with the VM mark -- rejected: handed to senior-engineer; recorded, not changed (a prune failure after a verified pull still leaves a good pull on disk)
