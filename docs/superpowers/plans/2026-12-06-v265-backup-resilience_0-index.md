# v265 — Backup resilience: scheduled pull to the partner's PC, backup freshness watch, monthly automated restore drill (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Brief:** `.superpowers/briefs/2026-12-02-v265-backup-resilience.md`
**Depends on:** nothing hard. v261 (V261-14 `scripts/ops/emit_event.py`): soft, every `backup.job` call is guarded by the file's existence. v264 (V264-11 legacy archive `backups/legacy/legacy-data-2026-12.tar.gz`): soft, the legacy pull is a no-op until the archive exists on the VM. Both were unmerged on 2026-12-06. See `## Handoff`.

## Goal

Every backup this project keeps lives on the Hetzner VM's own disk except
one: the copy the partner pulls to this PC with `/backup-pull`, by hand. On
2026-12-02 the last good pull was 61 days old, so a lost VM or disk would
have taken about two months of trades, plans and journal with it. The
restore drill that proves a PITR restore lands on an exact second last ran
on 2026-10-01 and is not scheduled at all. And nothing watches whether the
nightly jobs still succeed: their logs rotate weekly (v264), so a monthly
verdict disappears into a `.gz` within days.

Once this ships, every backup job writes one small status file at the end of
each run (`backups/status/<job>.json`: job, finished, outcome, detail),
written atomically by one shared helper. A Windows scheduled task on the
partner's PC runs the existing `pull_backups.sh` every day at 09:00 (or as
soon as the PC is on and logged in), and the pull tells the VM how it went:
`LAST_PC_PULL` after a verified pull, `LAST_PC_PULL_FAILED` with the reason
after a failed one. The host's existing five-minute `heartbeat_watch.sh`
cron gains a backup step that, once an hour, reads only those status files
and posts one ops-webhook notice per day per stale or failed item (PC pull
older than 7 days, pg_dump or pgBackRest older than 26 h, restic older than
3 h, verify or drill older than 35 days) and one recovery line when it
heals. The drill runs itself on the 2nd of each month at 04:30 UTC, under
the restic lock, always tears its scratch Postgres down, skips when the VM
is short of memory, and gains two checks: row counts pinned to the target
second and a restic spot restore of one `market_data` file.

The idea: status files, not logs and not events, are the one health source,
so the watch's decision is a pure Python function over small JSON files and
a JSON state file, unit-tested without cron, Discord or a VM. The pull's
own `backup_db.sh` run passes `--source pull` and writes no status, so the
09:00 pull can never hide a dead 03:00 cron. Status writes never change any
job's exit code.

It leaves alone what each job backs up and how long the repos keep it
(pgBackRest 30-day full, restic 30-day forget, `--keep 10` pulls), the
03:00 `backup_db.sh` crontab line, the heartbeat and monitor checks, and
every Postgres table (the drill writes only its existing `pitr_drill.marks`
schema). There is no off-site storage target: the partner chose the PC.

Success is measured on production after the release: the first scheduled
PC pull lands and `pc_pull.json` appears on the VM, the drill's first
scheduled (and one hand-run) VERDICT is PASS with all checks, and the
freshness step logs every item fresh. Those readings go into the spec's
`## Results`.

## Architecture

- **Status files.** `scripts/ops/write_status.sh <job> <outcome> [detail]`
  writes `<status dir>/<job>.json` through a temp file and `mv`. Pure bash,
  no Python (the PC side never calls it locally; the VM side calls it from
  cron scripts that must not depend on an interpreter for their verdict).
  Each job calls it from an `EXIT` trap that reads `$?` first and ends with
  `exit "$rc"`, so the job's own verdict is the exit status.
- **PC pull.** `pull_backups.sh` keeps its pipeline. Two globals
  (`PULL_BYTES`, `PULL_MANIFEST_SHA`) carry the verified pull's size and the
  sha256 of its `manifest.json` into `cleanup_outbox`, which calls a new
  REMOTE mode `mark` on the VM (`mark ok <bytes> <sha>` or `mark fail
  <reason>`), guarded with `|| echo WARNING`. A second REMOTE pair streams
  the v264 legacy archive once, keyed by sha256, into `backups/legacy/`
  outside the `pulls/` rotation. `install_pull_task.ps1` registers the
  Windows task from an XML it builds itself (`-WhatIf` prints that XML,
  which is what the test reads).
- **Freshness watch.** `scripts/ops/backup_watch.py` (stdlib only, runs
  under host `python3`) holds the item table, parses status files, and
  decides; it prints `ITEM`/`POST`/`EVENT` lines and writes the proposed
  next state to `<state>.next`. `heartbeat_watch.sh`'s new `backup_check`
  posts each `POST` line through the existing `post()`, emits the guarded
  weekday events, and commits `<state>.next` over the state file only when
  every post was delivered, so an undelivered notice is retried.
- **Drill.** `pitr_drill.sh` moves its body into `drill_main`, run as
  `drill_main 2>&1 | tee -a "$LOG"`; `trap cleanup EXIT` is set inside
  `drill_main` (the pipeline's left side is a subshell, so variables and
  the trap must live there). `cleanup` always runs the scratch `down -v`,
  prints the VERDICT if none was printed, writes `pitr_drill.json`, and
  posts the verdict. `scripts/ops/drill_checks.py` holds the pure parts:
  the pinned row-count comparison, the restic spot-file picker and the
  single-blob hash fallback.

## Global Constraints

- Status file shape, exactly: `{"job": "<job>", "finished": "<YYYY-MM-DDTHH:MM:SSZ>", "outcome": "<outcome>", "detail": "<detail>"}`, one line, UTF-8, LF. Written atomically: temp file in the same directory, then `mv -f`. Jobs: `backup_db`, `pitr_backup`, `restic_hourly`, `pitr_verify`, `pitr_drill`, `pc_pull`.
- Outcomes: `ok`, `fail`, `skipped-memory` (drill only). Nothing else.
- Status dir: `${SWINGBOT_STATUS_DIR:-<repo root>/backups/status}`, the repo root being `$(dirname "$0")/../..` of `write_status.sh`; on the VM that is `/opt/swing-bot/backups/status`.
- A status or marker write **never changes a job's exit code**: every call is `... || echo "<script>: WARNING status write failed" >&2`; a PASS stays PASS and a FAIL stays FAIL.
- `backup_db.sh --source cron|pull`, default `cron`; only `cron` writes `backup_db.json`. `pull_backups.sh`'s REMOTE stage passes `--source pull`. The 03:00 crontab line is not changed.
- `pc_pull.json` is written only after a verified pull (outcome `ok`, detail `<bytes> <manifest sha256>`). VM markers: `/opt/swing-bot/backups/LAST_PC_PULL` = `<iso stamp> <bytes> <manifest sha256>`; `/opt/swing-bot/backups/LAST_PC_PULL_FAILED` = `<iso stamp> <reason>`. `--stable` and a refused rerun (exit before `PULL_STARTED=1`) write neither.
- Freshness thresholds, verbatim from the spec, age strictly greater than: PC pull **7 days**, pg_dump **26 h**, pgBackRest **26 h**, restic **3 h**, monthly verify **35 days**, restore drill **35 days**. Evaluated at most **once an hour** (`last_eval` in the watch state).
- Verdict per item: outcome `ok` → stale when age > threshold; outcome `fail` → bad immediately; outcome `skipped-memory` → judged on the state's `last_ok` (the last time the watch saw `ok`; absent → `first_seen`), stale past the threshold; missing or unreadable file → `unknown`, judged like `skipped-memory`.
- Notices: **one webhook notice per item per UTC day** while bad; **one** recovery line when it heals. Message text is plain ASCII with no `"` or `\` (`post()` interpolates it into JSON). PC pull stale notices append the `LAST_PC_PULL_FAILED` reason when that file is newer than `pc_pull.json`.
- Watch state: its own file `logs/backup_watch.state` (JSON), never `logs/heartbeat_watch.state` (a bare heartbeat word read by `cat`). Shape: `{"last_eval": iso|null, "items": {"<job>": {"bad": bool, "notified_day": "YYYY-MM-DD"|null, "last_ok": iso|null, "first_seen": iso}}}`.
- Events: `scripts/ops/emit_event.py backup.job --container host job=<job> duration_s=0 outcome=<stale|fail|ok>` only when that file exists and `date -u +%u` ≤ 5, `>/dev/null 2>&1 || true`. Nothing reads events for health.
- Drill: cron `30 4 2 * *`, lock `logs/restic.lock` (lock name `restic`), log `logs/pitr_drill.log`; scratch `db` service `mem_limit: 512m`; pre-check `MemAvailable` ≥ **900 MB** from `${DRILL_MEMINFO:-/proc/meminfo}`, else VERDICT `SKIP memory` and outcome `skipped-memory`, exit 0. Root seam `DRILL_ROOT="${DRILL_ROOT:-/opt/swing-bot}"`.
- VERDICT line: `VERDICT <YYYY-MM-DD> target=<target|none> PASS|FAIL|SKIP [step=<step>] [memory avail_mb=<n>]`, printed exactly once per run on every exit path.
- Pinned counts: `trades WHERE opened_at <= target`, `plans WHERE created_at <= target`, `signal_state WHERE updated_at <= target`, captured on production right after `TARGET` (beside `TRADE_AT`/`STATE_AT`) and on the restore; `trades` has no `created_at`.
- Shell house rules (pinned by existing tests): LF only, no `sed -i`, `.env` grepped never sourced, plain `bash -s --` args, no new `exit` code in `pitr_backup.sh`/`restic_hourly.sh`/`pitr_verify.sh` beyond `0`, `1`, `"$rc"`; never exit 199 anywhere.
- Every new Python function stays at cyclomatic complexity **< 15**; `backup_watch.py` and `drill_checks.py` import the stdlib only.
- Tests go under `tests/scripts/` (suite `tooling`); no new `tests/` directory. Per-task verification is `python scripts/dev/testrun.py file <test file>`; no task runs the full suite (CI does).
- Production changes (cron install, drill hand-run) go through `mirror-prod`; the Windows task is installed by the partner.

## Parallelisation

Disjoint files and no contract dependency may run in parallel; at most 2
implementers at once (session rule).

- **Status spine:** V265-1 first (`write_status.sh` is called by V265-2, V265-3, V265-4, V265-9). V265-2 and V265-3 are disjoint (`backup_db.sh` + `test_backup_db.py` vs the three PITR scripts + `test_pitr_crons.py`) and run in parallel after V265-1.
- **Pull:** V265-4 → V265-5 (same file `pull_backups.sh`, same test file). V265-4 also needs V265-2 (`--source pull` must exist before the stage passes it). V265-6 is independent of everything (new `.ps1` and its test).
- **Watch:** V265-7 → V265-7b → V265-8 (the shell step consumes the helper's CLI and line protocol). V265-7 needs no other task (it reads status files by contract only).
- **Drill:** V265-9 → V265-9b → V265-11 (same file `pitr_drill.sh`). V265-10 is independent (new `drill_checks.py`) and runs in parallel with V265-9; V265-11 needs V265-9 and V265-10.
- **Cron:** V265-12 after V265-3 (both edit `tests/scripts/test_pitr_crons.py`) and V265-9 (the installer chmods the drill and the drill must be cron-safe).
- **Docs:** V265-13 after V265-6, V265-8, V265-12 (it documents the task name, the watch and the cron row).
- **Release:** V265-14 after every task.
- **Parallel groups after their prerequisites:** {V265-1, V265-6, V265-7, V265-10}; {V265-2, V265-3, V265-7b}; {V265-8, V265-9}; {V265-9b}; {V265-5, V265-11}.
- **Cross-plan file overlap:** v261 V261-14 edits `pitr_backup.sh`, `backup_db.sh` and `tests/scripts/test_backup_db.py` (an `emit_event.py` call at the end); v264 V264-14 adds a resource step to `heartbeat_watch.sh` and V264-15 a row to the `DEPLOY_HETZNER.md` cron table; v262/v263/v266 also edit `DEPLOY_HETZNER.md`. Whichever lands second rebases; no task changes another plan's lines, and the EXIT-trap pattern here leaves room for v261's event call before `exit "$rc"`.

## Task ledger

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V265-1 | Shared atomic status writer `write_status.sh` | 1 | haiku | C `scripts/ops/write_status.sh`, C `tests/scripts/test_write_status.py` | CLI `scripts/ops/write_status.sh <job> <outcome> [detail]` → exit 0 written / 1 bad args or write failed; env `SWINGBOT_STATUS_DIR`; file shape per Global Constraints |
| V265-2 | `backup_db.sh --source cron\|pull`, status on the cron run only | 1 | sonnet | M `scripts/ops/backup_db.sh`, M `tests/scripts/test_backup_db.py` | flag `--source cron\|pull` (default `cron`; anything else exits 2 with usage); stdout line `backup_db: wrote <path> (<size>)` unchanged |
| V265-3 | Status files for `pitr_backup`, `restic_hourly`, `pitr_verify` | 1 | sonnet | M `scripts/ops/pitr_backup.sh`, M `scripts/ops/restic_hourly.sh`, M `scripts/ops/pitr_verify.sh`, M `tests/scripts/test_pitr_crons.py` | each script: EXIT trap `on_exit` writing `<job>.json` (`ok` when rc 0, else `fail` with `line <n>` / verdict detail) |
| V265-4 | PC pull tells the VM: `LAST_PC_PULL`, `LAST_PC_PULL_FAILED`, `pc_pull.json`; `--source pull` | 2 | sonnet | M `scripts/ops/pull_backups.sh`, M `tests/scripts/test_pull_backups_shape.py` | REMOTE mode `mark ok <bytes> <sha>` / `mark fail <reason>`; globals `PULL_BYTES`, `PULL_MANIFEST_SHA`, `PULL_FAIL_REASON` |
| V265-5 | Legacy archive pulled once, keyed by sha256, outside `--keep 10` | 2 | sonnet | M `scripts/ops/pull_backups.sh`, M `tests/scripts/test_pull_backups_shape.py` | REMOTE modes `legacy-sum` (prints `<sha256> <name>` or nothing) and `legacy-stream <name>`; local `backups/legacy/<name>` + `<name>.sha256`; function `pull_legacy` |
| V265-6 | Windows task installer `install_pull_task.ps1` | 2 | sonnet | C `scripts/ops/install_pull_task.ps1`, C `tests/scripts/test_install_pull_task.py` | task name `SwingBot backup pull`; params `-Uninstall`, `-WhatIf`, `-RepoRoot <path>`, `-BashPath <path>`; function `New-PullTaskXml -RepoRoot -BashPath` → XML string |
| V265-7 | Pure backup freshness decision `backup_watch.py` | 3 | sonnet | C `scripts/ops/backup_watch.py`, C `tests/scripts/test_backup_watch.py` | `Item(job: str, label: str, max_age: timedelta)` frozen dataclass; `ITEMS: tuple[Item, ...]`; `Status(job: str, finished: datetime \| None, outcome: str, detail: str)`; `read_status(path: Path) -> Status`; `load_state`; `decide(statuses: dict[str, Status], state: dict, now: datetime, pc_reason: str = "") -> Decision`; `Decision(lines: list[str], state: dict, due: bool)` |
| V265-7b | `backup_watch.py` PC failure reason, state write and CLI | 3 | sonnet | M `scripts/ops/backup_watch.py`, M `tests/scripts/test_backup_watch.py` | `pc_failure_reason(backups_dir: Path, ok_finished: datetime \| None) -> str`; `write_next`; CLI `python3 scripts/ops/backup_watch.py --status-dir DIR --backups-dir DIR --state FILE [--now ISO]` printing `SKIP not-due` or `ITEM <job> <verdict> age_h=<n>` / `POST <text>` / `EVENT <job> <outcome>` and writing `<state>.next` |
| V265-8 | `heartbeat_watch.sh` backup step | 3 | sonnet | M `scripts/ops/heartbeat_watch.sh`, M `tests/scripts/test_heartbeat_watch_monitor.py`, C `tests/scripts/test_heartbeat_watch_backup.py` | function `backup_check`; vars `BACKUP_STATE_FILE="$ROOT/logs/backup_watch.state"`, `BACKUP_WATCH_PY="${BACKUP_WATCH_PY:-python3}"`; log lines `<iso> backup <job> verdict=<v> action=<post\|none>` |
| V265-9 | Drill teardown on every exit, VERDICT and status on every path | 4 | opus | M `scripts/ops/pitr_drill.sh`, M `tests/scripts/test_pitr_drill_shape.py` | functions `drill_main`, `cleanup`, `fail_at <step>`, `notify <text>`; vars `DRILL_ROOT`, `STEP`, `VERDICT_DONE` |
| V265-9b | Drill memory pre-check (MemAvailable ≥ 900 MB) and the 512 MB scratch limit | 4 | sonnet | M `scripts/ops/pitr_drill.sh`, M `deploy/db/docker-compose.drill.yml`, M `tests/scripts/test_pitr_drill_shape.py` | function `mem_ok`; vars `DRILL_MEMINFO`, `MIN_MEM_MB=900`, `AVAIL_MB`, `SKIP_MB`; step `memory`; VERDICT `target=none SKIP memory avail_mb=<n>`, outcome `skipped-memory` |
| V265-10 | Pure drill checks `drill_checks.py`: pinned counts, spot-file picker, single-blob hash | 4 | sonnet | C `scripts/ops/drill_checks.py`, C `tests/scripts/test_drill_checks.py` | `parse_counts(text: str) -> dict[str, int]`; `count_mismatches(prod: dict[str, int], restored: dict[str, int]) -> list[str]`; `pick_spot_file(lines: list[str], snapshot_epoch: float, margin_s: int = 60) -> str \| None`; `single_blob_id(tree: dict, name: str) -> str \| None`; CLI subcommands `counts --prod S --restored S` (exit 0 equal / 1 mismatch, prints `OK` or mismatches), `pick --snapshot-epoch E` (stdin `<mtime_epoch> <path>` lines), `blob --name N` (stdin tree JSON) |
| V265-11 | Drill wires pinned counts, restic spot check and verdict notices | 4 | sonnet | M `scripts/ops/pitr_drill.sh`, M `tests/scripts/test_pitr_drill_shape.py` | `COUNT_SQL` (returns `trades=<n> plans=<n> signal_state=<n>`); function `restic_spot_check`; steps `counts`, `restic-spot` |
| V265-12 | Drill cron in `install_pitr_crons.sh` | 5 | sonnet | M `scripts/ops/install_pitr_crons.sh`, M `tests/scripts/test_pitr_crons.py` | cron line `30 4 2 * * flock -n -E 199 .../logs/restic.lock .../scripts/ops/pitr_drill.sh >> .../logs/pitr_drill.log 2>&1; ...` |
| V265-13 | Docs, PC-task exception, skill and Codex mirror | 5 | haiku | M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/claude/working-conventions.md`, M `AGENTS.md`, M `.claude/skills/backup-pull/SKILL.md`, M `.agents/skills/backup-pull/SKILL.md` (via `python scripts/dev/sync_codex.py`), M `tests/scripts/test_backup_db.py` only if its doc assertion moves | - |
| V265-14 | Release: bot patch bump, rollout, Results | 5 | sonnet | M `VERSION.json`, M `version_history.json`, M `docs/superpowers/specs/2026-12-02-v265-backup-resilience-design.md` (`## Results`) | - |

## Context refs

```text
V265-1 | part: 1 | code: +scripts/ops/write_status.sh, scripts/ops/backup_db.sh, tests/scripts/test_backup_db.py, +tests/scripts/test_write_status.py | spec: Job status files (the one source of "last success"); Testing | needs: -
V265-2 | part: 1 | code: scripts/ops/backup_db.sh, scripts/ops/pull_backups.sh, tests/scripts/test_backup_db.py, tests/scripts/test_backup_db.py::+test_source_pull_writes_no_status | spec: Job status files (the one source of "last success"); Scheduled pull; Testing | needs: V265-1
V265-3 | part: 1 | code: scripts/ops/pitr_backup.sh, scripts/ops/restic_hourly.sh, scripts/ops/pitr_verify.sh, tests/scripts/test_pitr_crons.py, tests/scripts/test_pitr_crons.py::+test_each_pitr_job_writes_its_status_on_exit | spec: Job status files (the one source of "last success"); Error handling | needs: V265-1
V265-4 | part: 2 | code: scripts/ops/pull_backups.sh, scripts/ops/backup_manifest.py, tests/scripts/test_pull_backups_shape.py, tests/scripts/test_pull_backups_shape.py::+test_good_pull_marks_the_vm_and_exits_zero, tests/scripts/test_pull_backups_shape.py::+test_failed_marker_write_never_changes_the_exit_code | spec: Scheduled pull; Error handling; Testing | needs: V265-1, V265-2
V265-5 | part: 2 | code: scripts/ops/pull_backups.sh, scripts/ops/backup_manifest.py, tests/scripts/test_pull_backups_shape.py::+test_legacy_archive_is_skipped_when_its_hash_is_held | spec: Scheduled pull; Testing | needs: V265-4
V265-6 | part: 2 | code: +scripts/ops/install_pull_task.ps1, tests/hooks/test_session_backup_line.py, +tests/scripts/test_install_pull_task.py | spec: Scheduled pull; Testing; Rollout | needs: -
V265-7 | part: 3 | code: +scripts/ops/backup_watch.py, +tests/scripts/test_backup_watch.py | spec: Backup freshness watch (on the VM host); Error handling; Testing | needs: -
V265-7b | part: 3 | code: scripts/ops/backup_watch.py, tests/scripts/test_backup_watch.py | spec: Backup freshness watch (on the VM host); Error handling; Testing | needs: V265-7
V265-8 | part: 3 | code: scripts/ops/heartbeat_watch.sh, tests/scripts/test_heartbeat_watch.py, tests/scripts/test_heartbeat_watch_monitor.py, +tests/scripts/test_heartbeat_watch_backup.py | spec: Backup freshness watch (on the VM host); Testing | needs: V265-7b
V265-9 | part: 4 | code: scripts/ops/pitr_drill.sh, tests/scripts/test_pitr_drill_shape.py, tests/scripts/test_pitr_drill_shape.py::+test_trap_tears_down_after_an_early_failure | spec: Monthly automated drill; Error handling; Testing | needs: V265-1
V265-9b | part: 4 | code: scripts/ops/pitr_drill.sh, deploy/db/docker-compose.drill.yml, tests/scripts/test_pitr_drill_shape.py::+test_low_memory_skips_before_touching_production | spec: Monthly automated drill; Testing | needs: V265-9
V265-10 | part: 4 | code: swingbot/core/db/schema.py, +scripts/ops/drill_checks.py, +tests/scripts/test_drill_checks.py | spec: Monthly automated drill; Testing | needs: -
V265-11 | part: 4 | code: scripts/ops/pitr_drill.sh, scripts/ops/restic_hourly.sh, scripts/ops/drill_checks.py, tests/scripts/test_pitr_drill_shape.py::+test_counts_are_captured_beside_the_target_hashes | spec: Monthly automated drill; Testing | needs: V265-9, V265-9b, V265-10
V265-12 | part: 5 | code: scripts/ops/install_pitr_crons.sh, tests/scripts/test_pitr_crons.py, tests/scripts/test_pitr_crons.py::+test_installer_schedules_the_drill_on_the_second_under_the_restic_lock | spec: Monthly automated drill; Rollout | needs: V265-3, V265-9
V265-13 | part: 5 | code: docs/deploy/DEPLOY_HETZNER.md, docs/claude/working-conventions.md, AGENTS.md, .claude/skills/backup-pull/SKILL.md, scripts/dev/sync_codex.py, tests/scripts/test_backup_db.py, tests/hooks/test_codex_mirror.py | spec: Scheduled pull; Monthly automated drill; Rollout | needs: V265-6, V265-8, V265-12
V265-14 | part: 5 | code: VERSION.json | spec: Rollout; Results | needs: V265-1, V265-2, V265-3, V265-4, V265-5, V265-6, V265-7, V265-7b, V265-8, V265-9, V265-9b, V265-10, V265-11, V265-12, V265-13
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-06-v265-backup-resilience_1-status-files.md` | V265-1..V265-3 | shared status writer, `backup_db --source`, PITR job statuses |
| 2 | `2026-12-06-v265-backup-resilience_2-pc-pull.md` | V265-4..V265-6 | VM markers from the pull, legacy archive once, Windows task |
| 3 | `2026-12-06-v265-backup-resilience_3-freshness-watch.md` | V265-7..V265-8 (incl. V265-7b) | pure decision helper, CLI, `heartbeat_watch.sh` backup step |
| 4 | `2026-12-06-v265-backup-resilience_4-drill.md` | V265-9..V265-11 (incl. V265-9b) | trap/verdict/memory, pure drill checks, counts + restic spot check |
| 5 | `2026-12-06-v265-backup-resilience_5-cron-docs-release.md` | V265-12..V265-14 | drill cron, docs and mirrors, release and rollout |

## Spec coverage

| Spec item | Task |
|---|---|
| Job status files, shared atomic helper | V265-1; callers V265-2, V265-3, V265-4 (`pc_pull`), V265-9 (`pitr_drill`) |
| `--source pull` writes no `backup_db` status | V265-2 (flag), V265-4 (stage passes it) |
| `install_pull_task.ps1`, 09:00, `StartWhenAvailable`, network, logged-on, `-Uninstall` | V265-6 |
| PC-task exception in `working-conventions.md` | V265-13 (+ `AGENTS.md`) |
| `LAST_PC_PULL`, `LAST_PC_PULL_FAILED`, `pc_pull.json`, rc never masked | V265-4 |
| Legacy archive once, by sha256, outside `--keep 10` | V265-5 |
| Freshness table, hourly, one notice/day, one all-clear, `unknown`, survives restart | V265-7 (decision), V265-8 (wiring) |
| Weekday `backup.job` events, best-effort | V265-8 (watch), V265-11 (drill `job=drill`) |
| SessionStart hook 7-day threshold | already in place (`session-cursor.ps1:152`, pinned by `tests/hooks/test_session_backup_line.py`); no task, see Handoff |
| Drill cron `30 4 2 * *` in `install_pitr_crons.sh`, restic lock, cron table row | V265-12 (installer), V265-13 (table) |
| `trap cleanup EXIT`, VERDICT and status on every path | V265-9 |
| `mem_limit: 512m`, `MemAvailable` ≥ 900 MB, `skipped-memory` | V265-9b |
| Pinned row counts | V265-10 (compare), V265-11 (SQL + wiring) |
| Restic spot check, older-than-snapshot picker, recorded-hash fallback | V265-10 (picker, blob id), V265-11 (wiring) |
| PASS/FAIL webhook | V265-9 (`notify`), V265-11 (failing-check text) |
| Rollout steps 2-4, `## Results` | V265-14 |

## Handoff

- Partner decision 2026-12-06: `/close-out` runs once the hand-run drill and all six freshness items pass at rollout (V265-14); the first scheduled drill (2027-01-02) is appended to the spec's Results afterwards, not waited on.
- **Retry rule changed in the final review (supersedes "Undelivered notices retry" below and
  the commit-only-when-all-delivered wording in V265-7b/V265-8).** The whole-branch review
  found the rule re-ran the step every 5 minutes after any undelivered post, re-posting every
  bad item and flooding the shared 2000-line log. Now `backup_watch.py` takes `--hold
  job[,job]`; the shell commits the proposed state every run, holding back only the items whose
  post failed (they retry at the next hourly evaluation), and `no-webhook` commits and logs
  `delivered=no-webhook`. Accepted residual: if the `--hold` call itself fails, `.next` is
  removed, nothing is committed and the next 5-minute run re-evaluates (logged `backup
  verdict=error`); helper failure only. Part files `_3-freshness-watch.md` keep the old text as
  a historical record.

Choices made at index time; deviations from the spec are marked.

- **Watch helper is v265's own `scripts/ops/backup_watch.py` (deviation).**
  The spec puts the decision "in the same Python helper v264 adds"; that
  helper (`resource_watch.py`, V264-13) is unimplemented and has another
  job. A separate file keeps v265 free of a v264 dependency; if v264 lands
  first nothing merges, they sit side by side.
- **Watch state lives in `logs/backup_watch.state` (deviation).** The spec
  says `logs/heartbeat_watch.state`, which holds one bare heartbeat word
  read with `cat` and asserted by `tests/scripts/test_heartbeat_watch.py`.
  v264 made the same call for its resource step (`resource_watch.state`).
- **Skipped and unknown items age from `last_ok` (gap filled).** The status
  file keeps only the last run, so "skipped-memory is reported like a
  failure after 35 days" needs the watch to remember the last `ok` it saw;
  the state carries `last_ok` and `first_seen` per item.
- **Undelivered notices retry.** The helper writes `<state>.next`; the shell
  commits it only when every `POST` was delivered (`post()` returns 0).
- **Pinned count columns (spec delegates to the brief):** `trades.opened_at`
  (no `created_at`, not null, immutable), `plans.created_at`,
  `signal_state.updated_at` (its only timestamp; a row updated inside the
  target second already fails the existing state hash, so the count adds no
  new false FAIL). Counts are captured on production right after `TARGET`,
  not after the restore.
- **Restic fallback hash:** a file smaller than restic's minimum chunk
  (512 KiB) is stored as one blob whose id is the sha256 of its content;
  the fallback restores such a file and compares its sha256 with that blob
  id from the snapshot tree (`restic cat` walk), which is "the snapshot's
  own recorded content hash".
- **Hook threshold left as is.** `session-cursor.ps1` warns when whole days
  `-gt 7` (7 d 23 h is fine, 8 d warns, both tested); the VM warns past
  168 h. The spec's "same 7-day threshold" holds; the up-to-one-day gap is
  the hook's whole-day display and is not changed.
- **`backup_db.sh` cron line untouched:** it runs with no arguments, so the
  default `--source cron` writes the status; no `mirror-prod` crontab edit.
- **v261/v264 are soft:** the `emit_event.py` calls are guarded by the
  file's existence and the weekday; the legacy pull logs `legacy: none on
  VM` and moves on until V264-11 has run.
