# v265 — Backup resilience, part 5: the drill cron, the docs and mirrors, the release and rollout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Index:** [2026-12-06-v265-backup-resilience_0-index.md](2026-12-06-v265-backup-resilience_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V265-12..V265-14. Order: V265-12 (needs V265-3, which edits the same test file, and V265-9, which makes the drill cron-safe), then V265-13 (needs V265-6, V265-8, V265-12: it documents the task name, the watch and the cron row), then V265-14 last (needs every task).

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts and the "Decisions" lists of parts 1-4, which bind here too):

- The drill cron line is written by the existing `cronline` helper, unchanged: `cronline "30 4 2 * *" pitr_drill.sh restic pitr_drill.log`. Its stdout is appended to `logs/pitr_drill.log`; the drill notices that (`[ /dev/stdout -ef "$LOG" ]`, part 4) and skips its own `tee`, so cron runs never log a line twice.
- The installer's `grep -vE` filter gains `pitr_drill\.sh`, so a rerun replaces any older drill line (hand-installed or from a previous installer) and never doubles it. The `chmod +x` list gains `pitr_drill.sh` (cron runs it by absolute path).
- The flock exit-code allowlist test (`\bexit\s+(\S+)`, tightened by V265-3) stays limited to the three v116 scripts: `pitr_drill.sh` is pinned by part 4's own `"199" not in src` test and its behavioural exit-code tests, and its comments may legitimately contain the word `exit`.
- V265-13 adds one doc test, `test_the_docs_describe_the_v265_backup_resilience`, to `tests/scripts/test_backup_db.py` beside the existing deploy-doc assertion (the ledger allows that file only "if its doc assertion moves"; a sibling assertion is the smallest place that pins the new rows, and no new test file is created).
- The SessionStart hook is not changed: it warns when the last good pull is more than 7 **whole** days old (`$days -gt 7`, so from day 8), while the VM watch warns past 168 h; the docs say so in one sentence.
- Rollout order in V265-14: release commits, push, CI green and deployed, then `mirror-prod` (installer rerun, one hand-run drill under the restic lock), then the partner installs the Windows task, then the readings go into the spec's `## Results`. The first scheduled drill runs on 2027-01-02 04:30 VM time; the Results record the hand run now and leave one line for that scheduled run.

---

# Phase 5 — Cron, docs and release

### Task V265-12: Drill cron in `install_pitr_crons.sh`

**Model:** sonnet — a small edit to a live production cron installer whose idempotency and lock sharing are pinned by behavioural tests that must change in step.

**Files:**
- Modify: `scripts/ops/install_pitr_crons.sh` (header comment, lock comment, `chmod +x` list, `grep -vE` filter, one new `cronline`)
- Modify: `tests/scripts/test_pitr_crons.py` (`_run_installer_twice`, `_assert_flock_lines`, two installer tests updated, one behavioural test extended, one test appended)

**Interfaces:**
- Consumes: V265-3's state of `tests/scripts/test_pitr_crons.py` (the exit-code regex is `\bexit\s+(\S+)` and must stay so; the status tests it appended stay untouched); V265-9's `pitr_drill.sh` (cron-safe: `trap cleanup EXIT`, exit 0 PASS/SKIP and 1 FAIL, never 199, no double logging when stdout is `logs/pitr_drill.log`); existing helpers `_text`, `_working_bash`, `_lock_of`, `_run_installer_twice`, `_assert_flock_lines` in the same test file.
- Produces: the VM crontab line `30 4 2 * * flock -n -E 199 /opt/swing-bot/logs/restic.lock /opt/swing-bot/scripts/ops/pitr_drill.sh >> /opt/swing-bot/logs/pitr_drill.log 2>&1; [ $? -eq 199 ] && echo "$(date -u) skipped: previous run still holding lock" >> /opt/swing-bot/logs/pitr_drill.log`, installed by `bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_pitr_crons.sh`. V265-13 documents the row; V265-14 installs it through `mirror-prod`.

Background for the implementer: `install_pitr_crons.sh` rewrites the v116 block of root's crontab on the VM idempotently: it keeps every foreign line (the 03:00 `backup_db.sh` line in particular), drops its marker and any line naming one of its scripts, and writes them back through `cronline`, which wraps each script in `flock -n -E 199 <lock>` and logs a skip when the lock is held. The spec adds the restore drill on the 2nd of each month at 04:30 VM time (the day after the 1st's verify), under the same `restic` lock as `restic_hourly.sh` and `pitr_verify.sh`, so none of the three overlap. `cronline` is used unchanged; the drill's stdout lands in `logs/pitr_drill.log`, and the drill (part 4) detects that and skips its own `tee`. The filter must gain `pitr_drill\.sh` or a rerun would keep an old drill line beside the new one. The tests run the real installer twice against a `crontab` bash function (a stub file is not executable on Windows), so the copied repo must hold a `pitr_drill.sh` for the `chmod` under `set -e`. Leave the exit-code allowlist test exactly as V265-3 left it (`\bexit\s+(\S+)`, three v116 scripts only): `pitr_drill.sh` has its own exit-code tests in `tests/scripts/test_pitr_drill_shape.py`.

- [ ] **Step 1: Write the failing tests**

In `tests/scripts/test_pitr_crons.py` make these edits (everything else stays as V265-3 left it).

1a. Replace `test_installer_is_idempotent_and_schedules_all_three` with:

```python
def test_installer_is_idempotent_and_schedules_all_four():
    text = _text("install_pitr_crons.sh")
    assert "grep -vF" in text
    for name in ("pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh", "pitr_drill.sh"):
        assert name in text
    # the filter drops an older line of every script it installs, the drill included
    filt = next(l for l in text.splitlines() if "grep -vE" in l)
    for name in ("pitr_backup", "restic_hourly", "pitr_verify", "pitr_drill"):
        assert name + r"\.sh" in filt, name
```

1b. In `test_installer_wraps_each_cron_in_flock_with_shared_restic_lock`, add as its last line:

```python
    assert 'cronline "30 4 2 * *" pitr_drill.sh restic pitr_drill.log' in text
```

1c. In `_run_installer_twice`, change the loop that creates the empty scripts to:

```python
    for n in ("pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh", "pitr_drill.sh"):
        (tmp_path / "scripts" / "ops" / n).write_text("")
```

1d. Replace `_assert_flock_lines` with:

```python
def _assert_flock_lines(cron):
    assert len(cron) == 4 and all("skipped: previous run" in l for l in cron)
    restic = [l for l in cron
              if any(n in l for n in ("restic_hourly", "pitr_verify", "pitr_drill"))]
    # verify and the drill both read the restic repo: one lock for all three
    assert len(restic) == 3 and len({_lock_of(l) for l in restic}) == 1
    assert _lock_of(next(l for l in cron if "pitr_backup" in l)) != _lock_of(restic[0])
```

1e. In `test_installer_really_is_idempotent_and_replaces_old_lines`, replace the `store.write_text(...)` line and add one assertion after the `restic_hourly.sh` count:

```python
    store.write_text("0 3 * * * /x/backup_db.sh\n7 * * * * /old/restic_hourly.sh >> l 2>&1\n"
                     "30 4 2 * * /old/pitr_drill.sh >> /old/pitr_drill.log 2>&1\n")
```

```python
    assert sum("pitr_drill.sh" in l for l in lines) == 1
```

1f. Append this test at the end of the file:

```python
def test_installer_schedules_the_drill_on_the_second_under_the_restic_lock(tmp_path):
    """v265: the drill runs on the 2nd at 04:30, the day after the 1st's verify,
    under the restic lock (it restores a restic file and must not overlap the
    hourly snapshot or the verify), appending to logs/pitr_drill.log, and is
    made executable because cron runs it by its absolute path."""
    bash = _working_bash(OPS / "install_pitr_crons.sh", tmp_path)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    store = tmp_path / "cron.txt"
    store.write_text("")
    _run_installer_twice(bash, tmp_path, store)
    lines = store.read_text().splitlines()
    base = tmp_path.as_posix()
    log = f"{base}/logs/pitr_drill.log"
    want = (f"30 4 2 * * flock -n -E 199 {base}/logs/restic.lock "
            f"{base}/scripts/ops/pitr_drill.sh >> {log} 2>&1; "
            f'[ $? -eq 199 ] && echo "$(date -u) skipped: previous run still holding lock" >> {log}')
    assert [l for l in lines if "pitr_drill.sh" in l] == [want]
    assert sum(l.startswith("# v116 PITR") for l in lines) == 1
    text = _text("install_pitr_crons.sh")
    start = text.index("chmod +x")
    assert "pitr_drill.sh" in text[start:text.index("{\n", start)]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: FAIL — `test_installer_is_idempotent_and_schedules_all_four` (no `pitr_drill.sh` in the installer), `test_installer_wraps_each_cron_in_flock_with_shared_restic_lock` (no drill `cronline`), `test_installer_really_is_idempotent_and_replaces_old_lines` (3 flock lines, and the `/old/pitr_drill.sh` line survives) and `test_installer_schedules_the_drill_on_the_second_under_the_restic_lock` (no drill line). On a machine with no bash that sees host paths the two behavioural tests skip; the two text tests still fail. Every other test passes, the V265-3 status tests and the exit-code test included.

- [ ] **Step 3: Add the drill to `scripts/ops/install_pitr_crons.sh`**

Replace the header comment (lines 2-5) with:

```bash
# Installs (idempotently) the v116 PITR crons and the v265 monthly restore drill
# on the Hetzner VM. Run ON the VM as root, from a dev machine via:
#   bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_pitr_crons.sh
# backup_db.sh's own 03:00 line (installed 2026-09-30) is left alone.
```

Replace the lock comment (the four lines starting `# One lock per repo`) with:

```bash
# One lock per repo: restic_hourly, pitr_verify and pitr_drill share the restic
# repo (its own lock would make an overlap fail; the drill restores a restic
# file), so none of the three overlap; pgbackrest gets a separate one.
# flock -n -E 199 skips an overlapping run and exits 199, which is logged. 199 is
# a code the wrapped scripts never produce (they exit 0/1), so a real failure
# can never be mistaken for a lock skip.
```

Replace the `chmod` statement and the crontab block (from `chmod +x` to `} | crontab -`) with:

```bash
chmod +x "$BASE/scripts/ops/pitr_backup.sh" "$BASE/scripts/ops/restic_hourly.sh" \
         "$BASE/scripts/ops/pitr_verify.sh" "$BASE/scripts/ops/pitr_drill.sh"
{
  crontab -l 2>/dev/null | grep -vF "$MARKER" \
    | grep -vE 'pitr_backup\.sh|restic_hourly\.sh|pitr_verify\.sh|pitr_drill\.sh' || true
  echo "$MARKER"
  cronline "30 2 * * *" pitr_backup.sh pitr_backup pitr_backup.log
  cronline "7 * * * *" restic_hourly.sh restic restic.log
  cronline "0 4 1 * *" pitr_verify.sh restic pitr_verify.log
  # v265: the restore drill on the 2nd, the day after verify; its stdout is
  # already logs/pitr_drill.log, so the drill skips its own tee.
  cronline "30 4 2 * *" pitr_drill.sh restic pitr_drill.log
} | crontab -
```

Keep LF line endings and no `sed -i` (`test_strict_mode_and_lf` covers the installer).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: PASS, `0 failed` (the drill itself is unchanged; this confirms the script the cron now runs is the part 4 one).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/install_pitr_crons.sh tests/scripts/test_pitr_crons.py
git commit -m "feat(v265): install_pitr_crons schedules the monthly restore drill under the restic lock"
```

### Task V265-13: Docs, PC-task exception, skill and Codex mirror

**Model:** haiku — prose edits with every replacement text given verbatim below, one doc test and a mechanical mirror regeneration.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (Backups table row, status-file paragraph, backup-freshness paragraph in "Liveness", "The drill" paragraph, "Off-VM copy" sentence, new "Scheduled pull" paragraph)
- Modify: `docs/claude/working-conventions.md` (§ Scheduling far-off work: one bullet)
- Modify: `AGENTS.md` (§ Far-off scheduled work: one sentence)
- Modify: `.claude/skills/backup-pull/SKILL.md` (Steps 1-3)
- Modify: `.agents/skills/backup-pull/SKILL.md` (regenerated by `python scripts/dev/sync_codex.py`, never edited by hand)
- Modify: `tests/scripts/test_backup_db.py` (one helper and one doc test appended; the existing deploy-doc assertion is unchanged)

**Interfaces:**
- Consumes (documented, not called): V265-1's status file shape and `backups/status/`; V265-2's `--source pull`; V265-4's VM markers `LAST_PC_PULL` (`<iso> <bytes> <manifest sha256>`) and `LAST_PC_PULL_FAILED` (`<iso> <step>:rc=<n>`, steps `stage|stream|verify|extract|finish|legacy`) and the `pull_backups: WARNING could not record ...` lines; V265-5's `legacy:` lines; V265-6's task `SwingBot backup pull`, log `backups/pull_task.log`, `-WhatIf`/`-Uninstall`; V265-7/8's item labels, thresholds, notice kinds, state `logs/backup_watch.state` and log lines `<iso> backup <job> verdict=<v> age_h=<n> action=none|post delivered=yes|failed|no-webhook`; V265-9..11's VERDICT forms, step names, checks, exit codes and notices; V265-12's cron row.
- Produces: nothing consumed by code. V265-14 follows the docs' commands during rollout.

Background for the implementer: the spec's rollout needs operators to find every new moving part in `docs/deploy/DEPLOY_HETZNER.md` (the VM runbook), and the PC task is a recorded exception to the rule that scheduled work runs on the VM, so `docs/claude/working-conventions.md` § Scheduling far-off work names it and `AGENTS.md` (Codex's condensed mirror of the Claude docs, hand-maintained) says the same in one sentence. The `/backup-pull` skill still runs the pull by hand; it now mentions the task. Every Claude skill edit must be followed by `python scripts/dev/sync_codex.py`, which rewrites `.agents/skills/backup-pull/SKILL.md`; `tests/hooks/test_codex_mirror.py` fails on drift. The SessionStart hook is not changed (index `## Handoff`): it warns after 7 whole days, the VM watch past 168 h, and the docs say so. Keep the skill's existing sentence containing "main tree's `backups/" (`tests/hooks/test_skill_shape.py::test_backup_skills_match_the_v120_final_fixes` asserts it). Use the Edit tool with the exact old strings quoted below; each is unique in its file.

- [ ] **Step 1: Write the failing doc test**

Append to `tests/scripts/test_backup_db.py`:

```python
def _section(text, heading):
    """From `heading` up to the next level-2 heading (or the end)."""
    body = text[text.index(heading):]
    end = body.find("\n## ", 1)
    return body if end < 0 else body[:end]

def test_the_docs_describe_the_v265_backup_resilience():
    doc = (REPO / "docs" / "deploy" / "DEPLOY_HETZNER.md").read_text(encoding="utf-8")
    assert "| `30 4 2 * *` | `pitr_drill.sh` |" in doc
    for text in ("backups/status/<job>.json", "logs/backup_watch.state",
                 "SwingBot backup pull", "backups/pull_task.log", "LAST_PC_PULL_FAILED",
                 "--source pull", "target=none SKIP memory avail_mb=", "FAIL step=checks",
                 "restic-spot", "mem_limit: 512m", "7 whole days", "168 h",
                 "install_pull_task.ps1 -Uninstall"):
        assert text in doc, text
    assert "it is manual" not in doc
    conv = (REPO / "docs" / "claude" / "working-conventions.md").read_text(encoding="utf-8")
    assert "SwingBot backup pull" in _section(conv, "## Scheduling far-off work")
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    assert "SwingBot backup pull" in _section(agents, "## Far-off scheduled work")
    skill = (REPO / ".claude" / "skills" / "backup-pull" / "SKILL.md").read_text(
        encoding="utf-8")
    assert "SwingBot backup pull" in skill and "backups/pull_task.log" in skill
    assert "LAST_PC_PULL" in skill
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: FAIL — `test_the_docs_describe_the_v265_backup_resilience` on the first assertion (no drill row). Every other test in the file passes.

- [ ] **Step 3: Edit `docs/deploy/DEPLOY_HETZNER.md`**

3a. In the **Backups** table, directly below the row that starts ``| `0 4 1 * *` | `pitr_verify.sh` |``, insert:

```markdown
| `30 4 2 * *` | `pitr_drill.sh` | monthly restore drill under the restic lock: restores one second into a throwaway Postgres and checks it (see "The drill" below); skips when the VM is short of memory |
```

3b. Directly below that table (after the ``| `0 3 * * *` | `backup_db.sh` |`` row and its blank line), insert this paragraph followed by a blank line:

```markdown
**Status files (v265).** Each backup job writes one line of JSON at the end of every run, atomically (temp file and `mv`), to `backups/status/<job>.json`: `{"job": ..., "finished": "<YYYY-MM-DDTHH:MM:SSZ>", "outcome": "ok|fail|skipped-memory", "detail": ...}`. Jobs: `backup_db` (the 03:00 cron run only; the PC pull's run passes `--source pull` and writes nothing), `pitr_backup`, `restic_hourly`, `pitr_verify`, `pitr_drill`, `pc_pull` (written when a PC pull is verified). These files, never the logs (which rotate weekly), are what the backup freshness step below reads. A failed status write is a warning in the job's log and never changes its exit code.
```

3c. In **Liveness (v148)**, directly after the paragraph that starts ``bash scripts/ops/heartbeat_watch.sh --test` forces one post`` (and its blank line), insert:

````markdown
**Backup freshness (v265).** The same five-minute `heartbeat_watch.sh` run has a backup step. At most once an hour (`last_eval` in its own state file `logs/backup_watch.state`, never `logs/heartbeat_watch.state`) it runs `scripts/ops/backup_watch.py` over the status files above and judges each item:

| Item (status file) | Flagged when the last `ok` is older than |
|---|---|
| PC pull (`pc_pull.json`) | 7 days (168 h) |
| pg_dump, 03:00 cron (`backup_db.json`) | 26 h |
| pgBackRest (`pitr_backup.json`) | 26 h |
| restic (`restic_hourly.json`) | 3 h |
| monthly verify (`pitr_verify.json`) | 35 days |
| restore drill (`pitr_drill.json`) | 35 days |

An outcome `fail` is flagged at once. A `skipped-memory` drill, or a status file that is missing or unreadable (`unknown`), is judged from the last `ok` the watch saw (or the first time it saw the item) and flagged past the threshold. While an item is flagged it posts **one** notice per UTC day to `OPS_ALERT_WEBHOOK_URL` (`Backup STALE: ...` or `Backup FAILED: ...`; a PC pull notice adds the reason from `LAST_PC_PULL_FAILED` when that file is newer than `pc_pull.json`), and **one** `Backup RECOVERED: ...` line when it heals. A notice that was not delivered is retried on the next run (the state is committed only after every post landed). Each evaluated run logs one line per item to `logs/heartbeat_watch.log`:

```text
2026-12-07T10:00:03Z backup restic_hourly verdict=ok age_h=0 action=none
2026-12-07T10:00:03Z backup pc_pull verdict=stale age_h=170 action=post delivered=yes
```

It never runs under `--dry-run` or `--test`, and it can never change the heartbeat verdict, either state file or the exit code. When `scripts/ops/emit_event.py` exists (v261), each notice also emits a `backup.job` event on weekdays; nothing reads events for health. Rollback: revert `heartbeat_watch.sh`; status files are inert when nothing reads them.
````

3d. Replace the whole paragraph that starts `**The drill.** \`scripts/ops/pitr_drill.sh\` writes a mark before and after a` (four lines, ending `within 7 days before a revision that drops or renames a doc field on production.`) with:

````markdown
**The drill (v116; monthly since v265).** `scripts/ops/pitr_drill.sh` writes a mark before and after a
target second, restores that second into the throwaway
`deploy/db/docker-compose.drill.yml` project (its `db` capped at `mem_limit: 512m`) and checks: the
marks, two content hashes (a trade record and the whole `signal_state` table), row counts of `trades`,
`plans` and `signal_state` pinned to the target second (`opened_at`, `created_at`, `updated_at <=
target`, so rows committed later in that second never cause a false FAIL), and `restic-spot`: one
`market_data` file restored from the latest restic snapshot and compared by sha256 with a live file
unchanged since that snapshot, or, when every file changed, with the snapshot's own recorded blob hash.
Cron runs it on the 2nd at 04:30 under the restic lock (Backups table). It first reads `MemAvailable`
from `/proc/meminfo` and skips below 900 MB. A `trap` tears the scratch project down on every exit,
including a failure or a signal. Every run prints exactly one VERDICT, the last line of
`logs/pitr_drill.log`:

```text
VERDICT 2027-01-02 target=2027-01-02 04:31:07+00 PASS
VERDICT 2027-01-02 target=2027-01-02 04:31:07+00 FAIL step=checks
VERDICT 2027-01-02 target=none SKIP memory avail_mb=742
```

`step=` names where it stopped: `memory`, `image`, `marks`, `target`, `archive`, `restore`,
`startup`, `checks` (one or more checks differed: `before-mark`, `after-mark`, `trade-hash`,
`state-hash`, `counts`, `restic-spot`), `counts`, `restic-spot`, `prune`, `teardown` (the scratch
project would not go down), `signal`. Exit codes: PASS 0, SKIP 0, FAIL 1. Each run writes
`backups/status/pitr_drill.json` (`ok`, `fail` or `skipped-memory`) and posts one notice to
`OPS_ALERT_WEBHOOK_URL`: `PITR drill PASSED`, `PITR drill FAILED at step ...` with the failed checks
(plus the `docker compose -p swingbot-drill down -v` command when teardown failed), or
`PITR drill SKIPPED`. Run it by hand under the same lock (the drill skips its own `tee` when its
stdout is the log):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && flock -n logs/restic.lock scripts/ops/pitr_drill.sh >> logs/pitr_drill.log 2>&1; tail -n 1 logs/pitr_drill.log"
```

When the lock is held, `flock -n` runs nothing and the tail shows the previous VERDICT: check its
date. Repeat the drill within 7 days before a revision that drops or renames a doc field on
production. Rollback of the cron: run `install_pitr_crons.sh` from the previous commit.
````

3e. In the paragraph that starts `**Off-VM copy and stable snapshots (v120).**`, replace the exact text

`it is manual, and the SessionStart \`BACKUP\` line warns when it is overdue.`

with

`since v265 the Windows scheduled task \`SwingBot backup pull\` runs it daily (see "Scheduled pull (v265)" below), and \`/backup-pull\` still runs it by hand.`

(the backslashes above only escape the backticks for this plan; the doc text has plain backticks).

3f. Directly after that **Off-VM copy** paragraph (and its blank line), insert:

```markdown
**Scheduled pull (v265).** `scripts/ops/install_pull_task.ps1`, run once by the partner from the main checkout (`powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1`; `-WhatIf` prints the task XML and registers nothing), registers the Windows task `SwingBot backup pull`: daily at 09:00 local, a missed run starts as soon as the PC is on (`StartWhenAvailable`), only with a network, and only while the partner is logged on (`ssh-hetzner.sh` needs `wsl ssh`, which needs the logon session). It runs `scripts/ops/pull_backups.sh` through Git Bash and appends to `backups/pull_task.log` in the main checkout. This is the one recorded exception to "scheduled work runs on the VM" (`docs/claude/working-conventions.md`): a pull to the PC can only run on the PC. Every started pull tells the VM how it went: a verified pull writes `/opt/swing-bot/backups/LAST_PC_PULL` (`<iso> <bytes> <manifest sha256>`) and `backups/status/pc_pull.json`; a failed one writes `/opt/swing-bot/backups/LAST_PC_PULL_FAILED` (`<iso> <step>:rc=<n>`, step `stage`, `stream`, `verify`, `extract`, `finish` or `legacy`), which a later good pull leaves in place (the watch compares its stamp with `pc_pull.json`). A marker that cannot be written prints `pull_backups: WARNING could not record ...` and never changes the pull's exit code. The pull's own `backup_db.sh` run passes `--source pull` and writes no status, so the 09:00 pull never hides a dead 03:00 cron. v264's legacy archive (`backups/legacy/*.tar.gz` on the VM) is pulled once into the PC's `backups/legacy/<name>` with a `<name>.sha256` sidecar, outside the `--keep 10` rotation; the pull logs `legacy: none on VM`, `legacy: <name> already held` or `legacy: stored <name>`, and a legacy problem is a warning, never a failed pull. Two clocks watch the PC copy: the SessionStart `BACKUP` line warns when the last good pull is more than 7 whole days old (from day 8), the VM watch past 168 h, so the VM notice can come up to a day earlier. Rollback: `powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -Uninstall`.
```

- [ ] **Step 4: Edit `docs/claude/working-conventions.md` and `AGENTS.md`**

4a. In `docs/claude/working-conventions.md` § Scheduling far-off work, directly after the line `- Tell the partner when it will run and where the log is.` insert:

```markdown
- **One recorded exception (v265, partner's call 2026-12-02):** the Windows
  scheduled task `SwingBot backup pull` (`scripts/ops/install_pull_task.ps1`,
  installed by the partner) runs `scripts/ops/pull_backups.sh` on this PC daily
  at 09:00, because a pull *to* the PC can only run on the PC. It runs only
  while the partner is logged on; its log is the main checkout's
  `backups/pull_task.log`, and the VM's backup watch flags it after 7 days
  without a verified pull (`DEPLOY_HETZNER.md`, "Scheduled pull (v265)").
```

4b. In `AGENTS.md` § Far-off scheduled work, replace the line

`on the dev laptop. Cron runs read-only checks; suite runs, commits and close-outs wait. Detail: \`docs/claude/working-conventions.md\` § Scheduling.`

with these two lines (backslashes only escape backticks for this plan):

```markdown
on the dev laptop. Cron runs read-only checks; suite runs, commits and close-outs wait. One exception: the Windows task `SwingBot backup pull`
(`scripts/ops/install_pull_task.ps1`, v265) pulls VM backups to the PC daily, since a pull to the PC can only run there. Detail: `docs/claude/working-conventions.md` § Scheduling.
```

- [ ] **Step 5: Edit `.claude/skills/backup-pull/SKILL.md` and regenerate the Codex mirror**

5a. In Step 1, replace `This skill is the checklist; the reasoning lives there.` with:

```markdown
This skill is the checklist; the reasoning lives there. The scheduled pull,
the VM markers and the watch (v265) are described in `docs/deploy/DEPLOY_HETZNER.md`,
"Scheduled pull (v265)".
```

5b. In Step 2, directly after the paragraph that ends `this session runs in a worktree.`, insert:

```markdown
The Windows scheduled task `SwingBot backup pull` (v265,
`scripts/ops/install_pull_task.ps1`) runs this same script daily at 09:00 and
appends to the main tree's `backups/pull_task.log`; a by-hand run is fine at any
time. When the task's run started in the same minute, the script refuses
(exit 2): wait a minute and rerun.
```

5c. In Step 3, directly after the paragraph that ends `` `backups/market_data/` is never pruned).``, insert:

```markdown
Also report any `pull_backups: WARNING could not record ...` line (the VM marker
`LAST_PC_PULL` or `LAST_PC_PULL_FAILED` was not written; the pull's own verdict
stands) and the `legacy:` line (`none on VM`, `already held` or `stored <name>`).
```

5d. Regenerate the mirror:

Run: `python scripts/dev/sync_codex.py`
Expected: it rewrites `.agents/skills/backup-pull/SKILL.md` and reports no problems.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/hooks/test_skill_shape.py`
Expected: PASS, `0 failed`.

- [ ] **Step 7: Commit**

Two scoped commits (the Claude doc and its Codex mirror ship together; the doc test goes in the second, when everything it reads is committed):

```bash
git add docs/claude/working-conventions.md AGENTS.md .claude/skills/backup-pull/SKILL.md .agents/skills/backup-pull/SKILL.md
git commit -m "docs(v265): record the PC pull task as the scheduling exception; backup-pull skill and Codex mirror"
git add docs/deploy/DEPLOY_HETZNER.md tests/scripts/test_backup_db.py
git commit -m "docs(v265): runbook for status files, backup freshness, the monthly drill and the scheduled pull"
```

### Task V265-14: Release: bot patch bump, rollout, Results

**Model:** sonnet — an ordered release and production rollout through `mirror-prod`, with verification reads on the VM and on the PC and a partner hand-off; no new code.

**Files:**
- Modify: `VERSION.json` (`bot` patch +1, `bot_updated`)
- Modify: `swingbot/admin/version_history.json` (regenerated by `python scripts/dev/build_version_matrix.py`, never edited by hand)
- Modify: `docs/superpowers/specs/2026-12-02-v265-backup-resilience-design.md` (`## Results` only)

**Interfaces:**
- Consumes: every earlier task, merged and green on the narrow runs. Commands documented by V265-13 in `docs/deploy/DEPLOY_HETZNER.md`: the installer rerun, the hand-run drill, the `install_pull_task.ps1` install and `-WhatIf`. Read-only readings: `logs/pitr_drill.log` (`VERDICT ...`, `counts: prod=... restored=...`, `restic-spot: mode=... snapshot=... file=... want=... got=...`), `backups/status/*.json`, `backups/LAST_PC_PULL`, `logs/heartbeat_watch.log` (`<iso> backup <job> verdict=<v> age_h=<n> action=...`), `logs/backup_watch.state`, the PC's `backups/pull_task.log`.
- Produces: the release `bot <x.y.z+1>`; the spec's `## Results` filled with the rollout readings.

Background for the implementer: the spec's rollout is four steps: (1) one release from the worktree; (2) the partner runs `install_pull_task.ps1` once and the first scheduled pull is recorded; (3) via `mirror-prod`, rerun `install_pitr_crons.sh` (adds the drill) and run the drill once by hand; (4) confirm the freshness step reports every item fresh. The Windows task is installed **by the partner**, never by Claude: that real install is the only proof that Task Scheduler accepts the generated XML and that the Git Bash path in its action works (the tests only parse the `-WhatIf` XML). The first **scheduled** drill runs on the 2nd of the month at 04:30 VM time (2027-01-02 for a December release); the hand run is the proof recorded now. A version bump is its own commit and goes last, after the work it names is committed and green; the version history is regenerated **after** the bump commit (the generator walks `git log` for `VERSION.json`), and `tests/scripts/test_build_version_matrix.py` fails if it is not. `VERSION.json` is stored with CRLF line ends in this checkout: change only the two values with the Edit tool, never rewrite the file. No step runs the full suite: CI runs it after the push, and Claude watches that run until green. Production reads through `scripts/ops/ssh-hetzner.sh` are always allowed; every production change (crontab rewrite, hand-run drill, hand-run verify) goes through the `mirror-prod` skill. The SSH wrapper expands `$(...)` and `$?` locally, so the commands below avoid them.

- [ ] **Step 1: Narrow gate on every file the plan touched**

Run each, expecting PASS with `0 failed` and `0 xfailed`:

```bash
python scripts/dev/testrun.py file tests/scripts/test_write_status.py
python scripts/dev/testrun.py file tests/scripts/test_backup_db.py
python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py
python scripts/dev/testrun.py file tests/scripts/test_pull_backups_shape.py
python scripts/dev/testrun.py file tests/scripts/test_install_pull_task.py
python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch.py
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_monitor.py
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_backup.py
python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py
python scripts/dev/testrun.py file tests/scripts/test_drill_checks.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_skill_shape.py
python scripts/dev/testrun.py file tests/hooks/test_session_backup_line.py
python scripts/dev/complexity_gate.py
```

Expected: every file green; the complexity gate prints no new or worsened function. A failure is fixed in the task that owns the file and re-run alone.

- [ ] **Step 2: Bump commit**

Read the current `bot` value in `VERSION.json` (for example `2.20.6`). With the Edit tool set `"bot"` to the next patch (`2.20.7` in that example) and `"bot_updated"` to the current UTC time in `YYYY-MM-DD HH-MM-SS` (take it from `date -u "+%Y-%m-%d %H-%M-%S"`). Leave `ui` and `ui_updated` alone. Then:

```bash
git add VERSION.json
git commit -m "release(bot): <new bot version> -- v265 backup resilience: scheduled PC pull, backup freshness watch, monthly restore drill"
```

- [ ] **Step 3: Regenerate the version history and test it**

```bash
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
```

Expected: the generator rewrites `swingbot/admin/version_history.json`; the test passes (`0 failed`); the file's newest pair names the release commit, never `"commit": "uncommitted"`.

```bash
git add swingbot/admin/version_history.json
git commit -m "chore(bot): <new bot version> -- v265 backup resilience: scheduled PC pull, backup freshness watch, monthly restore drill"
```

- [ ] **Step 4: Merge, push, watch CI and the deploy**

Merge the worktree branch into `main` with the `worktree-lifecycle` skill (fetch first, compare `origin/main`), push `main`, and watch the run:

```bash
git fetch origin
git status -sb
git push origin main
gh run list --branch main --limit 3
gh run watch <run id> --exit-status
```

Expected: every suite job green and the `deploy` job done. A failing test is fixed and re-run alone, pushed, and watched again. Then confirm the VM has the new scripts (read-only):

```bash
bash scripts/ops/ssh-hetzner.sh "runuser -u deploy -- git -C /opt/swing-bot log -1 --format=%h && ls -l /opt/swing-bot/scripts/ops/write_status.sh /opt/swing-bot/scripts/ops/backup_watch.py /opt/swing-bot/scripts/ops/drill_checks.py"
```

Expected: the short hash is the pushed `main` head, and the three files are listed.

- [ ] **Step 5: Install the drill cron (`mirror-prod`)**

Invoke the `mirror-prod` skill, then:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_pitr_crons.sh
```

Expected: the printed crontab has the `# v116 PITR` marker once; the `pitr_backup.sh`, `restic_hourly.sh`, `pitr_verify.sh` lines; exactly one line starting `30 4 2 * * flock -n -E 199 /opt/swing-bot/logs/restic.lock /opt/swing-bot/scripts/ops/pitr_drill.sh >> /opt/swing-bot/logs/pitr_drill.log 2>&1;`; the 03:00 `backup_db.sh` line and the `*/5` `heartbeat_watch.sh` line unchanged. The installer is the committed source of that crontab, so the mirror is already in the repo; note the rerun's date for the Results.

- [ ] **Step 6: Hand-run the drill once (`mirror-prod`)**

Check memory first (read-only):

```bash
bash scripts/ops/ssh-hetzner.sh "grep MemAvailable /proc/meminfo"
```

Below `921600 kB` (900 MB) the drill would only print `SKIP memory`: wait for a quieter hour (outside the 02:30-03:30 VM-time backup window and the US session) and check again. Then run it under the restic lock, exactly as `DEPLOY_HETZNER.md` documents:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && flock -n logs/restic.lock scripts/ops/pitr_drill.sh >> logs/pitr_drill.log 2>&1; tail -n 1 logs/pitr_drill.log"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -E '^(counts|restic-spot):' logs/pitr_drill.log | tail -n 2 && cat backups/status/pitr_drill.json && docker ps --filter name=swingbot-drill --format '{{.Names}}'"
```

Expected: the last line is `VERDICT <today> target=<YYYY-MM-DD HH:MM:SS+00> PASS` dated today (an older date means the lock was held: rerun later); the `counts:` line shows equal prod and restored values; the `restic-spot:` line shows `want` equal to `got`; `pitr_drill.json` has outcome `ok` and detail `PASS target=...`; `docker ps` prints no `swingbot-drill` container; the ops channel shows `[swingbot ops] PITR drill PASSED: ...`. A `FAIL step=<step>` stops the rollout here: run `superpowers:systematic-debugging` on `logs/pitr_drill.log`, fix in a new task, release again; never record a FAIL as a pass.

- [ ] **Step 7: Hand-run the monthly verify once (`mirror-prod`), so every item has a status file**

`pitr_verify.json` otherwise appears only on the 1st of next month. The verify is read-only on both repositories:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && flock -n logs/restic.lock scripts/ops/pitr_verify.sh >> logs/pitr_verify.log 2>&1; tail -n 1 logs/pitr_verify.log && cat backups/status/pitr_verify.json"
```

Expected: `VERDICT ... PASS` and outcome `ok`, detail `verdict PASS`.

- [ ] **Step 8: The partner installs the Windows task**

Ask the partner with `AskUserQuestion` (recommended option first: "I run it now") to run, in PowerShell from the main checkout `E:\Documents\Private\Projects\Discord-Bot`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -WhatIf
powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1
```

Claude never registers the task itself. Once the partner confirms, read it back (read-only):

```bash
powershell -NoProfile -Command "Get-ScheduledTask -TaskName 'SwingBot backup pull' | Select-Object TaskName,State; (Get-ScheduledTaskInfo -TaskName 'SwingBot backup pull').NextRunTime"
```

Expected: `State` `Ready` and a `NextRunTime` at 09:00. A registration error (XML rejected, bash path not found) goes back to V265-6 as a fix task. The first run is either the next 09:00 or, if the partner chooses, `Start-ScheduledTask -TaskName 'SwingBot backup pull'` run by the partner. After it ran:

```bash
tail -n 5 backups/pull_task.log
bash scripts/ops/ssh-hetzner.sh "cat /opt/swing-bot/backups/LAST_PC_PULL /opt/swing-bot/backups/status/pc_pull.json"
```

Expected: the log ends with `pull_backups: PASS ...` (plus a `pull_backups: legacy: ...` line); `LAST_PC_PULL` is `<iso> <bytes> <sha256>` with today's stamp; `pc_pull.json` has outcome `ok` and the same `<bytes> <sha256>` detail.

- [ ] **Step 9: Confirm the freshness step reports every item fresh**

After the next 03:00 VM-time `backup_db.sh` run (so `backup_db.json` exists) and the next hourly evaluation:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && ls backups/status && grep ' backup ' logs/heartbeat_watch.log | tail -n 6 && cat logs/backup_watch.state"
```

Expected: six status files (`backup_db`, `pitr_backup`, `restic_hourly`, `pitr_verify`, `pitr_drill`, `pc_pull`); the six newest backup lines, all from one evaluation, read `verdict=ok ... action=none`; the state has `"bad": false` for every item. Any `stale`, `fail` or `unknown` is diagnosed before Results are written.

- [ ] **Step 10: Panel over the merged diff**

The spec carries `**Panel:** staff-engineer`. Run `/panel staff-engineer` over the merged v265 diff (from the merge base to the release commit) and apply or record each finding before close-out.

- [ ] **Step 11: Write `## Results` and commit**

In `docs/superpowers/specs/2026-12-02-v265-backup-resilience-design.md`, replace the line `_Filled after the first scheduled pull and drill._` with the readings, each `<...>` replaced by what Steps 4-9 printed (verbatim lines where a line is named):

```markdown
Released as bot <version> on <YYYY-MM-DD> (release commit `<short sha>`), deployed by CI run <run id>.

- **Drill cron:** `install_pitr_crons.sh` rerun on <YYYY-MM-DD>; the crontab holds one `30 4 2 * *` `pitr_drill.sh` line under `logs/restic.lock`; the 03:00 `backup_db.sh` line is unchanged.
- **Hand-run drill (<YYYY-MM-DD HH:MM> UTC, MemAvailable <n> MB):** `<VERDICT line>`; `<counts: line>`; `<restic-spot: line>`; `pitr_drill.json` outcome `ok`; no `swingbot-drill` container left; ops notice received.
- **Hand-run verify:** `<VERDICT line>`, `pitr_verify.json` outcome `ok`.
- **Windows task:** installed by the partner on <YYYY-MM-DD>; first run <scheduled 09:00 | started by the partner> at <stamp>: `<pull_backups: PASS line>`; VM `LAST_PC_PULL` = `<content>`; `pc_pull.json` outcome `ok`.
- **Freshness step (<iso of the evaluation>):** all six items `verdict=ok`.
- **Panel:** <findings applied or recorded, one line>.
- **First scheduled drill (2027-01-02 04:30 VM time):** read and appended after it runs.
```

```bash
git add docs/superpowers/specs/2026-12-02-v265-backup-resilience-design.md
git commit -m "docs(v265): Results -- first scheduled PC pull, hand-run drill PASS, freshness all ok"
git push origin main
```

Then `/close-out` (standing permission) once every task is merged and these Results are in; the first scheduled drill's VERDICT is appended to the spec's Results after 2027-01-02.

