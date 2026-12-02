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

### Scheduled pull

- `scripts/ops/install_pull_task.ps1` (run once by the partner, kept in
  the repo): registers the Windows scheduled task **"SwingBot backup
  pull"**, daily 09:00 local, `StartWhenAvailable` (a missed run starts as
  soon as the PC is on), only when a network is available, running the
  existing `scripts/ops/pull_backups.sh` through Git Bash from the main
  checkout, appending to `backups/pull_task.log`. `-Uninstall` removes it.
- `pull_backups.sh` is unchanged in what it pulls and verifies (manifest
  verify, keep 10, `LAST_GOOD_PULL`). Two additions:
  - after a verified pull it writes `/opt/swing-bot/backups/LAST_PC_PULL`
    on the VM (`<iso stamp> <bytes> <manifest sha256>`) through
    `ssh-hetzner.sh`;
  - after a failed pull it writes `LAST_PC_PULL_FAILED` (`<iso stamp>
    <reason>`), so the VM knows the difference between "PC off" and
    "pull broken".
- v264's legacy archive (`backups/legacy/`) is included in the pull set.

### Backup freshness watch (on the VM)

A check in the existing ops watch, run hourly, reading file stamps and log
verdicts the jobs already write:

| Backup | Source of "last success" | Warn when older than |
|---|---|---|
| PC pull | `backups/LAST_PC_PULL` | **7 days** |
| pg_dump | newest `data/backups/db/*.sql.gz` mtime | 26 h |
| pgBackRest | last `expire command end: completed successfully` in `logs/pitr_backup.log` (or `pgbackrest info` JSON, whichever the plan finds more robust) | 26 h |
| restic | `restic snapshots --latest 1 --json` time | 3 h |
| monthly verify | last `VERDICT ... PASS` in `logs/pitr_verify.log` | 35 days |
| restore drill | last `VERDICT ... PASS` in `logs/pitr_drill.log` | 35 days |

A stale or failed item posts **one Discord ops notice per day** until it
recovers (naming the item, its age, and for the PC pull the failure reason
if `LAST_PC_PULL_FAILED` is newer), and emits a v261 `backup.job` event
with `outcome=stale`. Recovery posts a single all-clear.

The SessionStart hook (`.claude/hooks/session-cursor.ps1`) uses the same
7-day threshold for its local warning, so both sides agree.

### Monthly automated drill

- Cron on the VM: `30 4 2 * *` (the 2nd, after the 1st's verify), under
  the same `flock` as restic and verify (`logs/restic.lock`), so none of
  the three overlap; skip-and-log if the lock is held, as the existing
  entries do.
- Runs `pitr_drill.sh` unchanged in its core checks (before/after marks,
  trade record hash, `signal_state` hash) and adds:
  - row counts of `trades`, `plans` and `signal_state` in the restored
    database equal production's counts at the target second (counted on
    production inside the same transaction that records the target);
  - a restic spot check: restore one recent file from the latest
    `market_data` snapshot into a temp dir and compare its sha256 with the
    live file.
- Verdict: PASS → one line in the ops channel; FAIL → an ops notice with
  the failing check. Both emit `backup.job job=drill` (v261).
- The cron line and the script changes are committed; installing the cron
  goes through `mirror-prod`.

## Error handling

- Pull task failures never delete anything; the existing `.partial`
  handling stays.
- A freshness check that cannot read its source reports `unknown`, which
  counts as stale after its threshold.
- A drill failure leaves the scratch compose project torn down (existing
  `trap`), and never touches production data beyond the existing
  `pitr_drill` marks schema.

## Testing

- `pull_backups.sh` test seams (`PULL_STAMP`, `SWINGBOT_BACKUPS_DIR`,
  `SSH_HETZNER` stub): success writes `LAST_PC_PULL` with the manifest
  hash; failure writes `LAST_PC_PULL_FAILED` with the reason.
- `install_pull_task.ps1`: a Pester-free smoke test that the generated
  task XML has `StartWhenAvailable`, the 09:00 trigger and the right
  command (run with `-WhatIf`).
- Freshness watch: each source parsed from fixture files; thresholds at
  boundary ages; one notice per day; all-clear once; `unknown` handling.
- Drill additions: the row-count comparison and restic spot-check
  functions unit-tested on fixtures; the full drill is proven by its first
  scheduled run on the VM, recorded in `## Results`.

## Rollout

1. Worktree; one release.
2. Partner runs `install_pull_task.ps1` once; first scheduled pull recorded.
3. Via `mirror-prod`: install the drill cron; run the drill once by hand
   to prove it; record the verdict.
4. Confirm the freshness watch reports all items fresh.

## Out of scope

- A third-party off-site storage target (partner chose PC pull).
- Retention of the backup repos themselves (pgBackRest 30-day full,
  restic 30-day forget are unchanged).

## Results

_Filled after the first scheduled pull and drill._
