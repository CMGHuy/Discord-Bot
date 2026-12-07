# v265 — Backup resilience, part 2: the pull tells the VM, the legacy archive once, the Windows task

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Index:** [2026-12-06-v265-backup-resilience_0-index.md](2026-12-06-v265-backup-resilience_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V265-4..V265-6. Order: V265-4 (needs V265-1 and V265-2 from part 1) then V265-5 (same script, same test file); V265-6 is independent of everything and may run beside either.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts and part 1's "Decisions" list, which bind here too):

- The VM learns how a pull went from a REMOTE mode `mark`, called from `cleanup_outbox` through a helper `mark_vm "$rc"`, after the local marking and before `exit "$rc"`. The VM marker follows the exit status: `mark ok` only when `rc` is 0 and `PULL_OK=1`; every other started pull sends `mark fail`. `--stable` and a refused rerun (no `PULL_STARTED=1`) send nothing.
- `PULL_FAIL_REASON` holds the pull step in progress (`stage`, `stream`, `verify`, `extract`, `finish`, `legacy`); the reason sent to the VM is `<step>:rc=<rc>`, squeezed to the characters `A-Za-z0-9._:=-` (anything else becomes `-`) and cut to 120, so it is one plain word after `bash -s --` (the wrapper hands that command string to a remote shell). The VM re-checks the same character class and exits 2 on anything else.
- `PULL_MANIFEST_SHA` is the sha256 of the verified `pulls/<STAMP>/manifest.json` (`sha256sum`), taken right after `verify` passes; `PULL_BYTES` is the `du -sb` of the pull folder, the same number the `PASS` line prints.
- VM side, `mark ok <bytes> <sha>` writes `backups/LAST_PC_PULL` (temp file + `mv -f`) and then `bash scripts/ops/write_status.sh pc_pull ok "<bytes> <sha>"`; `mark fail <reason>` writes only `backups/LAST_PC_PULL_FAILED` (no `pc_pull.json`: that file means "last verified pull", per the index). `LAST_PC_PULL_FAILED` is never removed by a later good pull; V265-7 compares its stamp with `pc_pull.json`'s `finished`.
- The REMOTE script's VM side is tested for real by running the heredoc body under bash with `cd /opt/swing-bot` swapped for a temp folder (`_remote_body(src, vm)`); the script itself gains no seam.
- The legacy archive: REMOTE `legacy-sum` prints one `<sha256> <name>` line per `backups/legacy/*.tar.gz` (nothing, exit 0, when the folder or the archive is absent); `legacy-stream <name>` base64-streams one archive. Locally `pull_legacy` runs after a passed `pull_normal`, keeps `$B/legacy/<name>` plus `$B/legacy/<name>.sha256` (the hash alone, one line), skips a name whose sidecar already holds that hash, verifies a fresh download's sha256 before the rename, and never changes the exit code: every problem is a `WARNING` and a mismatched or broken download stays as `<name>.partial` (overwritten by the next run, never deleted: "pull task failures never delete anything").
- `install_pull_task.ps1` runs under Windows PowerShell 5.1 and pwsh 7 (ASCII only, no `??`, no ternary, no `[CmdletBinding()]`, so `-WhatIf` is the script's own switch). It builds the task XML itself (`New-PullTaskXml`), prints it under `-WhatIf` and registers it with `Register-ScheduledTask -Xml` otherwise. The action is Git Bash `-lc "cd '<repo>' && { echo ...; bash scripts/ops/pull_backups.sh; } >> backups/pull_task.log 2>&1"`.

---

# Phase 2 — PC pull

### Task V265-4: PC pull tells the VM: `LAST_PC_PULL`, `LAST_PC_PULL_FAILED`, `pc_pull.json`; `--source pull`

**Model:** sonnet — a bounded edit to one existing bash script plus behavioural tests through a stub wrapper; the trap's exit-status handling needs care but the contracts are pinned.

**Files:**
- Modify: `scripts/ops/pull_backups.sh` (REMOTE `stage` line 55, new REMOTE mode `mark` before `  *)` at line 94, globals at lines 109-111, new `fail_reason`/`mark_vm` before `cleanup_outbox` at line 135, `cleanup_outbox`, `pull_normal` at lines 204-237)
- Test: `tests/scripts/test_pull_backups_shape.py`

**Interfaces:**
- Consumes: `bash scripts/ops/write_status.sh <job> <outcome> [detail]` (V265-1; on the VM it resolves `/opt/swing-bot/backups/status`, creates the folder, exits 1 on a failed write); `backup_db.sh --source pull` (V265-2; writes no `backup_db.json`). Test helpers already in the file: `_bash()`, `_func(src, name)`, `_remote(src)`, `_good_folder(tmp_path, stamp)`, `_complete_pull_shim()`; `_working_bash(*paths)` from `tests/scripts/test_pitr_crons.py:89`.
- Produces: REMOTE mode `mark ok <bytes> <sha256>` (writes `backups/LAST_PC_PULL` = `<iso> <bytes> <sha>` and `pc_pull.json` outcome `ok` detail `<bytes> <sha>`) and `mark fail <reason>` (writes `backups/LAST_PC_PULL_FAILED` = `<iso> <reason>` only); bad arguments exit 2 and write nothing. Globals `PULL_BYTES`, `PULL_MANIFEST_SHA`, `PULL_FAIL_REASON`; functions `fail_reason <rc>`, `mark_vm <rc>`. Read on the VM by V265-7 (`pc_pull.json`, `LAST_PC_PULL_FAILED`); V265-5 adds the step `legacy` to `PULL_FAIL_REASON`.

Background for the implementer: until now only this PC knew whether a pull worked (`$B/LAST_PULL`, `$B/LAST_GOOD_PULL`). The VM's freshness watch (V265-7/8) must warn after 7 days without a good pull and say why, so the pull now reports to the VM at exit, from the existing `cleanup_outbox` EXIT trap. `set -e` is active inside the trap: every `remote mark ...` is guarded with `|| echo "pull_backups: WARNING ..." >&2`, so a VM that cannot be reached (or a failed status write there) never turns a PASS into a FAIL or the reverse. The reason travels as one plain word after `bash -s --` (the wrapper passes that string to a remote shell), so it is squeezed to `A-Za-z0-9._:=-`. The pull's own `backup_db.sh` run now passes `--source pull`, so the 09:00 pull can never stand in for a dead 03:00 cron. Keep every existing test green: in particular `test_backups_dir_resolves_the_main_worktree` forbids a local `backups/LAST_...` path outside the REMOTE heredoc, and `test_remote_args_are_plain_not_inline_substitutions` forbids `$(` on the `bash -s ... SSH_HETZNER` line.

- [ ] **Step 1: Write the failing tests**

In `tests/scripts/test_pull_backups_shape.py`, extend the imports at the top of the file to:

```python
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

from tests.scripts.test_pitr_crons import _working_bash
```

Change the second assertion of the existing `test_stage_calls_do_not_read_the_script_from_stdin` from `"backup_db.sh </dev/null"` to:

```python
    assert "./scripts/ops/backup_db.sh --source pull </dev/null" in src
```

Append at the end of the file:

```python
# ---- v265: the pull tells the VM ---------------------------------------------

ISO = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"

def _log_line():
    return "printf '%s\\n' \"$1\" >> \"$CALLS\""

def _marking_shim(mark_rc=0, stream_ok=True):
    """The complete-pull shim plus: every command line is appended to $CALLS
    and `mark` exits mark_rc. stream_ok=False: stream sends a short tar, fails."""
    head = ["cat >/dev/null", _log_line(), 'case "$1" in', f'  *"mark "*) exit {mark_rc} ;;']
    if stream_ok:
        return head + _complete_pull_shim()[2:]
    return head + ['  *"stream "*) set -- $1; d="$(mktemp -d)"; mkdir "$d/$5"; echo hi > "$d/$5/f"; '
                   'tar czf - -C "$d" "$5" | base64 -w0; exit 1 ;;', "  *) exit 0 ;;", "esac"]

def _run_pull(base, stamp, shim_body, args=()):
    """Run the real script from a copied repo under base; returns
    (backups dir, completed process, logged wrapper command lines)."""
    root = base / "repo"
    (root / "scripts" / "ops").mkdir(parents=True, exist_ok=True)
    for n in ("pull_backups.sh", "backup_manifest.py"):
        (root / "scripts" / "ops" / n).write_bytes((SCRIPT.parent / n).read_bytes())
    shim = base / "shim.sh"
    shim.write_text(chr(10).join(shim_body) + chr(10), encoding="utf-8", newline=chr(10))
    calls = base / "calls.log"
    backups = root / "backups"
    env = {**os.environ, "SSH_HETZNER": shim.as_posix(), "PULL_STAMP": stamp,
           "PY": sys.executable.replace(chr(92), "/"), "ROOT": root.as_posix(),
           "CALLS": calls.as_posix(), "SWINGBOT_BACKUPS_DIR": backups.as_posix()}
    r = subprocess.run([_bash(), (root / "scripts/ops/pull_backups.sh").as_posix(), *args],
                       cwd=root, env=env, capture_output=True, text=True, timeout=120)
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return backups, r, lines

def _marks(lines):
    return [ln.split("bash -s -- ", 1)[1] for ln in lines if "bash -s -- mark " in ln]

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_good_pull_marks_the_vm_and_exits_zero(tmp_path):
    stamp = "2026-12-06T09-00Z"
    backups, r, lines = _run_pull(tmp_path, stamp, _marking_shim())
    assert r.returncode == 0, r.stdout + r.stderr
    marks = _marks(lines)
    assert len(marks) == 1, lines
    mode, verdict, size, sha = marks[0].split()
    assert (mode, verdict) == ("mark", "ok")
    manifest = backups / "pulls" / stamp / "manifest.json"
    assert sha == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert int(size) > 0 and f"bytes={size} " in r.stdout
    assert "WARNING" not in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_marker_write_never_changes_the_exit_code(tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    _, r, _ = _run_pull(good, "2026-12-06T09-01Z", _marking_shim(mark_rc=1))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert "pull_backups: WARNING could not record the pull on the VM" in r.stderr
    _, r, lines = _run_pull(bad, "2026-12-06T09-02Z", _marking_shim(mark_rc=1, stream_ok=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stream:rc=1"]
    assert "pull_backups: WARNING could not record the failure on the VM" in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_pull_marks_the_vm_with_its_step(tmp_path):
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-03Z", _marking_shim(stream_ok=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stream:rc=1"]
    assert "WARNING" not in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_stage_failure_marks_the_vm_with_the_stage_step(tmp_path):
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-04Z", ["cat >/dev/null", _log_line(), "exit 1"])
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stage:rc=1"]
    assert "(nothing pulled)" in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_refused_and_stable_runs_never_mark_the_vm(tmp_path):
    stamp = "2026-12-06T09-05Z"
    _good_folder(tmp_path, stamp)
    body = ["cat >/dev/null", _log_line(), "exit 1"]
    _, r, lines = _run_pull(tmp_path, stamp, body)
    assert r.returncode == 2 and lines == []
    _, r, lines = _run_pull(tmp_path, stamp, body, ["--stable", "stable-2026-12-01"])
    assert r.returncode != 0 and _marks(lines) == []

def test_marker_writes_are_guarded_and_run_before_the_exit(src):
    trap = _func(src, "cleanup_outbox")
    assert trap.index('mark_vm "$rc"') < trap.index('exit "$rc"')
    body = _func(src, "mark_vm")
    assert '[ "$PULL_STARTED" = 1 ] || return 0' in body
    calls = [ln for ln in body.splitlines() if "remote mark" in ln]
    assert len(calls) == 2
    assert all('|| echo "pull_backups: WARNING' in ln for ln in calls), calls
    pull = _func(src, "pull_normal")
    assert pull.index("PULL_FAIL_REASON=stage") < pull.index("remote stage")
    assert pull.index("PULL_FAIL_REASON=verify") < pull.index("backup_manifest.py verify")
    assert pull.index("backup_manifest.py verify") < pull.index("PULL_MANIFEST_SHA=")

def _remote_body(src, vm):
    body = _remote(src).split(chr(10), 1)[1]
    assert body.count("cd /opt/swing-bot") == 1
    return body.replace("cd /opt/swing-bot", 'cd "' + vm.as_posix() + '"')

@pytest.fixture
def vm(tmp_path):
    root = tmp_path / "vm"
    (root / "scripts" / "ops").mkdir(parents=True)
    (root / "backups").mkdir()
    helper = SCRIPT.parent / "write_status.sh"
    (root / "scripts" / "ops" / "write_status.sh").write_bytes(helper.read_bytes())
    return root

def _vm_run(src, vm, *args):
    """Run the REMOTE heredoc as the VM would, rooted at vm. Bytes in, so no
    CRLF translation reaches bash on Windows."""
    bash = _working_bash(vm)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    env = {**os.environ}
    env.pop("SWINGBOT_STATUS_DIR", None)
    r = subprocess.run([bash, "-s", "--", *args], input=_remote_body(src, vm).encode("utf-8"),
                       env=env, capture_output=True, timeout=60)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")

def test_vm_mark_ok_writes_the_marker_and_the_pc_pull_status(src, vm):
    sha = "ab" * 32
    rc, _, err = _vm_run(src, vm, "mark", "ok", "4096", sha)
    assert rc == 0, err
    marker = (vm / "backups" / "LAST_PC_PULL").read_text(encoding="utf-8")
    assert re.fullmatch(ISO + " 4096 " + sha + "\n", marker), marker
    status = json.loads((vm / "backups" / "status" / "pc_pull.json").read_text(encoding="utf-8"))
    assert (status["job"], status["outcome"], status["detail"]) == ("pc_pull", "ok", "4096 " + sha)
    assert not (vm / "backups" / "LAST_PC_PULL_FAILED").exists()
    assert not list((vm / "backups").glob(".LAST_PC_PULL*"))

def test_vm_mark_fail_writes_only_the_failed_marker(src, vm):
    rc, _, err = _vm_run(src, vm, "mark", "fail", "stream:rc=1")
    assert rc == 0, err
    marker = (vm / "backups" / "LAST_PC_PULL_FAILED").read_text(encoding="utf-8")
    assert re.fullmatch(ISO + " stream:rc=1\n", marker), marker
    assert not (vm / "backups" / "LAST_PC_PULL").exists()
    assert not (vm / "backups" / "status").exists()

@pytest.mark.parametrize("args", [("mark",), ("mark", "maybe"), ("mark", "ok", "12x", "ab" * 32),
                                  ("mark", "ok", "1", "xyz"), ("mark", "fail"), ("mark", "fail", "a;b")])
def test_vm_mark_rejects_bad_arguments_and_writes_nothing(src, vm, args):
    rc, _, _ = _vm_run(src, vm, *args)
    assert rc == 2
    assert list((vm / "backups").iterdir()) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pull_backups_shape.py`
Expected: FAIL — `test_stage_calls_do_not_read_the_script_from_stdin` (no `--source pull`), the three marking tests and `test_stage_failure_marks_the_vm_with_the_stage_step` (no `mark` call logged), `test_marker_writes_are_guarded_and_run_before_the_exit` (no `mark_vm`), the three `test_vm_mark_*` tests (mode `mark` hits `unknown remote mode`, exit 2, so the bad-argument cases may already pass). The existing tests still pass.

- [ ] **Step 3: Implement**

In `scripts/ops/pull_backups.sh`, REMOTE `stage`, replace line 55 with:

```bash
    # --source pull: this run writes no backup_db status, so a daily pull can
    # never hide a dead 03:00 cron (v265).
    BACKUP_OUT="$(./scripts/ops/backup_db.sh --source pull </dev/null)"
```

In the REMOTE heredoc, insert before the `  *)` branch (line 94):

```bash
  mark)
    # v265: the PC reports its pull. ok <bytes> <manifest sha256> | fail <reason>.
    # ok writes LAST_PC_PULL and backups/status/pc_pull.json; fail writes only
    # LAST_PC_PULL_FAILED. Each marker goes through a temp file and mv.
    NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    case "$ARG" in
      ok)
        [[ "${3:-}" =~ ^[0-9]+$ ]] || exit 2
        [[ "${4:-}" =~ ^[0-9a-f]{64}$ ]] || exit 2
        printf '%s %s %s\n' "$NOW" "$3" "$4" > backups/.LAST_PC_PULL.tmp
        mv -f backups/.LAST_PC_PULL.tmp backups/LAST_PC_PULL
        bash scripts/ops/write_status.sh pc_pull ok "$3 $4"
        ;;
      fail)
        [[ "${3:-}" =~ ^[A-Za-z0-9._:=-]+$ ]] || exit 2
        printf '%s %s\n' "$NOW" "$3" > backups/.LAST_PC_PULL_FAILED.tmp
        mv -f backups/.LAST_PC_PULL_FAILED.tmp backups/LAST_PC_PULL_FAILED
        ;;
      *)
        exit 2
        ;;
    esac
    ;;
```

Replace the three globals (lines 109-111) with:

```bash
OUTBOX_DIRTY=0
PULL_STARTED=0
PULL_OK=0
# v265: what mark_vm tells the VM. PULL_FAIL_REASON is the step in progress.
PULL_BYTES=""
PULL_MANIFEST_SHA=""
PULL_FAIL_REASON=""
```

Insert before the comment block above `cleanup_outbox()`:

```bash
# The reason the VM records for a failed pull: "<step>:rc=<rc>", one plain word
# (it travels as an argument after `bash -s --`), at most 120 characters.
fail_reason() {
  printf '%s:rc=%s' "${PULL_FAIL_REASON:-unknown}" "$1" | tr -c 'A-Za-z0-9._:=-' '-' | cut -c1-120
}

# Tell the VM how this pull went (v265): LAST_PC_PULL and pc_pull.json after a
# verified pull, LAST_PC_PULL_FAILED with the reason otherwise, so the VM can
# tell "PC off" (nothing new) from "pull broken". Never changes the exit
# status. A --stable run or a refused rerun (PULL_STARTED=0) sends nothing.
mark_vm() {
  local status="$1" reason
  [ "$PULL_STARTED" = 1 ] || return 0
  if [ "$status" = 0 ] && [ "$PULL_OK" = 1 ]; then
    remote mark ok "$PULL_BYTES" "$PULL_MANIFEST_SHA" >/dev/null 2>&1 || echo "pull_backups: WARNING could not record the pull on the VM (LAST_PC_PULL)" >&2
  else
    reason="$(fail_reason "$status")"
    remote mark fail "$reason" >/dev/null 2>&1 || echo "pull_backups: WARNING could not record the failure on the VM (LAST_PC_PULL_FAILED $reason)" >&2
  fi
}
```

In `cleanup_outbox`, add one line between the closing `fi` of the local-marking `if/elif` and `exit "$rc"`:

```bash
  mark_vm "$rc"
  exit "$rc"
}
```

Replace `pull_normal` (lines 204-237) with:

```bash
pull_normal() {
  local since pull_dir vm_epoch added missing_out missing_count
  since="$(since_epoch)"
  pull_dir="$B/pulls/$STAMP"
  if [ -e "$pull_dir" ] || [ -e "$pull_dir.FAILED" ]; then
    echo "pull_backups: $pull_dir (or its .FAILED) already exists for this minute, refusing; wait a minute and rerun" >&2
    exit 2
  fi
  mkdir -p "$B/pulls" "$B/market_data"
  PULL_STARTED=1
  OUTBOX_DIRTY=1
  PULL_FAIL_REASON=stage
  remote stage "$STAMP" "$since"
  PULL_FAIL_REASON=stream
  remote stream "$STAMP" | base64 -d | tar xzf - -C "$B/pulls/"
  remote clean "$STAMP" >/dev/null && OUTBOX_DIRTY=0

  PULL_FAIL_REASON=verify
  if ! python scripts/ops/backup_manifest.py verify "$pull_dir"; then
    mark_pull_failed "verify failed"
    exit 1
  fi
  # stdin, not a path: sha256sum escapes a name holding a backslash.
  PULL_MANIFEST_SHA="$(sha256sum < "$pull_dir/manifest.json" | cut -d' ' -f1)"

  PULL_FAIL_REASON=extract
  # --force-local: an absolute drive path (E:/...) would be read as host:file.
  added="$(tar --force-local -tf "$pull_dir/market_data.tar" | wc -l | tr -d ' ')"
  tar --force-local -xf "$pull_dir/market_data.tar" -C "$B/market_data"
  vm_epoch="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["vm_epoch"])' "$pull_dir/manifest.json")"
  missing_out="$(report_market "$pull_dir")"
  missing_count="$(printf '%s\n' "$missing_out" | sed -n 's/^MISSING_COUNT=//p')"
  printf '%s\n' "$missing_out" | grep -v '^MISSING_COUNT=' || true
  echo "$(iso_now) PASS pulls/$STAMP" > "$B/LAST_PULL"
  echo "$(iso_now) pulls/$STAMP $vm_epoch" > "$B/LAST_GOOD_PULL"
  PULL_OK=1
  PULL_FAIL_REASON=finish
  python scripts/ops/backup_manifest.py prune "$B" --keep 10
  PULL_BYTES="$(du -sb "$pull_dir" | cut -f1)"
  echo "pull_backups: PASS $pull_dir bytes=$PULL_BYTES files_added=$added missing_on_vm=$missing_count"
}
```

Also extend the header comment (after line 7) with one line: `# v265: at exit it tells the VM how the pull went (REMOTE mode mark).`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pull_backups_shape.py`
Expected: PASS, `0 failed` (old and new tests).

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: PASS, `0 failed` (V265-2's `--source pull` still behaves as the stage now calls it).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/pull_backups.sh tests/scripts/test_pull_backups_shape.py
git commit -m "feat(v265): the PC pull marks the VM (LAST_PC_PULL, LAST_PC_PULL_FAILED, pc_pull.json)"
```

### Task V265-5: Legacy archive pulled once, keyed by sha256, outside `--keep 10`

**Model:** sonnet — one new local function and two REMOTE modes in an existing script, with behavioural tests through the same stub wrapper; best-effort semantics need care, the contract is pinned.

**Files:**
- Modify: `scripts/ops/pull_backups.sh` (two REMOTE modes after `stream-stable)`, new function `pull_legacy` before `pull_stable()`, the dispatcher at the end of the file)
- Test: `tests/scripts/test_pull_backups_shape.py`

**Interfaces:**
- Consumes: from V265-4 — `_run_pull(base, stamp, shim_body, args=())`, `_log_line()`, `_marks(lines)`, `_vm_run(src, vm, *args)`, the `vm` fixture, `_complete_pull_shim()`, and the global `PULL_FAIL_REASON`.
- Produces: REMOTE `legacy-sum` (one `<sha256> <name>` line per `backups/legacy/*.tar.gz`, nothing and exit 0 when there is none) and `legacy-stream <name>` (base64 of that archive; empty, malformed or missing name exits 2). Local `pull_legacy`: `$B/legacy/<name>` plus `$B/legacy/<name>.sha256` (the hash and LF); stdout lines `pull_backups: legacy: none on VM`, `pull_backups: legacy: <name> already held`, `pull_backups: legacy: stored <name>`; problems are `pull_backups: WARNING legacy: ...` on stderr and never change the exit status.

Background for the implementer: v264 (V264-11, unmerged on 2026-12-06) writes a one-off archive of the retired JSON data, `backups/legacy/legacy-data-2026-12.tar.gz` (~60 MB), on the VM. It must reach this PC once and then stay put: it lives under `$B/legacy/`, outside `$B/pulls/`, so `backup_manifest.py prune "$B" --keep 10` (which only ever lists `pulls/`) never touches it. The sha256 sidecar is the key: when the PC already holds a file with that hash, nothing is streamed. Until v264 has run, `legacy-sum` finds no folder and the pull logs `legacy: none on VM`. A legacy problem is never a pull failure (the daily pull's verdict is about the daily backup): a failed or mismatched download stays as `<name>.partial`, overwritten by the next run, never deleted ("pull task failures never delete anything"). The REMOTE heredoc is quoted, so `${f##*/}` there expands on the VM. Put the `legacy-stream` and `legacy-sum` test-shim cases **before** the generic `*"stream "*` case: `legacy-stream <name>` contains the text `stream `.

- [ ] **Step 1: Write the failing tests**

Add `import base64` to the imports at the top of `tests/scripts/test_pull_backups_shape.py`, then append at the end of the file:

```python
# ---- v265: the legacy archive, once ------------------------------------------

LEGACY = "legacy-data-2026-12.tar.gz"
LEGACY_BYTES = b"legacy archive bytes\n"

def _sha(data):
    return hashlib.sha256(data).hexdigest()

def _legacy_shim(sum_line, payload=LEGACY_BYTES):
    """Complete pull + logging; legacy-sum prints sum_line (nothing when empty),
    legacy-stream sends payload as base64."""
    data = base64.b64encode(payload).decode("ascii")
    listing = f'echo "{sum_line}"; ' if sum_line else ""
    head = ["cat >/dev/null", _log_line(), 'case "$1" in',
            f'  *"legacy-sum"*) {listing}exit 0 ;;',
            f'  *"legacy-stream "*) printf "%s" "{data}"; exit 0 ;;']
    return head + _complete_pull_shim()[2:]

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_archive_is_pulled_once_outside_the_rotation(tmp_path):
    sha = _sha(LEGACY_BYTES)
    backups, r, lines = _run_pull(tmp_path, "2026-12-06T09-10Z", _legacy_shim(f"{sha} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (backups / "legacy" / LEGACY).read_bytes() == LEGACY_BYTES
    assert (backups / "legacy" / (LEGACY + ".sha256")).read_text(encoding="utf-8") == sha + "\n"
    assert f"pull_backups: legacy: stored {LEGACY}" in r.stdout
    assert sum("legacy-stream " in ln for ln in lines) == 1
    assert not list((backups / "pulls").glob("*legacy*"))
    assert _marks(lines)[0].startswith("mark ok ")

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_archive_is_skipped_when_its_hash_is_held(tmp_path):
    sha = _sha(LEGACY_BYTES)
    legacy = tmp_path / "repo" / "backups" / "legacy"
    legacy.mkdir(parents=True)
    (legacy / LEGACY).write_bytes(LEGACY_BYTES)
    (legacy / (LEGACY + ".sha256")).write_text(sha + "\n", encoding="utf-8", newline="\n")
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-11Z", _legacy_shim(f"{sha} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"pull_backups: legacy: {LEGACY} already held" in r.stdout
    assert not any("legacy-stream " in ln for ln in lines)
    assert (legacy / LEGACY).read_bytes() == LEGACY_BYTES

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_hash_mismatch_keeps_the_partial_and_the_pass(tmp_path):
    backups, r, lines = _run_pull(tmp_path, "2026-12-06T09-12Z", _legacy_shim(f"{'0' * 64} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert "pull_backups: WARNING legacy:" in r.stderr and "hash mismatch" in r.stderr
    assert not (backups / "legacy" / LEGACY).exists()
    assert (backups / "legacy" / (LEGACY + ".partial")).read_bytes() == LEGACY_BYTES
    assert _marks(lines)[0].startswith("mark ok ")

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_no_legacy_archive_on_the_vm_is_a_quiet_no_op(tmp_path):
    backups, r, _ = _run_pull(tmp_path, "2026-12-06T09-13Z", _legacy_shim(""))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: legacy: none on VM" in r.stdout
    assert not (backups / "legacy").exists()
    assert "WARNING" not in r.stderr

def test_legacy_pull_follows_a_passed_normal_pull_and_never_fails_it(src):
    tail = src[src.index('if [ "${1:-}" = "--stable" ]'):]
    assert tail.index("pull_normal") < tail.index("pull_legacy")
    assert "pull_legacy" not in _func(src, "pull_stable")
    body = _func(src, "pull_legacy")
    assert '"$B/legacy' in body and "pulls/" not in body
    assert "exit" not in body
    assert not re.search(r"\brm\b", body)
    assert body.index("already held") < body.index("remote legacy-stream")
    assert body.index("remote legacy-stream") < body.index('mv -f "$dest.partial" "$dest"')

def test_vm_legacy_sum_lists_each_archive_or_nothing(src, vm):
    assert _vm_run(src, vm, "legacy-sum")[:2] == (0, "")
    (vm / "backups" / "legacy").mkdir()
    assert _vm_run(src, vm, "legacy-sum")[:2] == (0, "")
    (vm / "backups" / "legacy" / LEGACY).write_bytes(LEGACY_BYTES)
    (vm / "backups" / "legacy" / "notes.txt").write_text("x", encoding="utf-8")
    rc, out, err = _vm_run(src, vm, "legacy-sum")
    assert rc == 0, err
    assert out == f"{_sha(LEGACY_BYTES)} {LEGACY}\n"

def test_vm_legacy_stream_sends_the_archive_and_refuses_bad_names(src, vm):
    (vm / "backups" / "legacy").mkdir()
    (vm / "backups" / "legacy" / LEGACY).write_bytes(LEGACY_BYTES)
    rc, out, err = _vm_run(src, vm, "legacy-stream", LEGACY)
    assert rc == 0, err
    assert base64.b64decode(out) == LEGACY_BYTES
    assert _vm_run(src, vm, "legacy-stream")[0] == 2
    for bad in ("../env.tar.gz", "notes.txt", "missing.tar.gz"):
        assert _vm_run(src, vm, "legacy-stream", bad)[0] == 2, bad
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pull_backups_shape.py`
Expected: FAIL — the four pull tests find no `legacy:` line and no `$B/legacy` (the shim's `legacy-sum` is never called), the shape test finds no `pull_legacy`, the two `test_vm_legacy_*` tests get `unknown remote mode` (exit 2, so their first assertion fails). V265-4's tests still pass.

- [ ] **Step 3: Implement**

In `scripts/ops/pull_backups.sh`, REMOTE heredoc, insert after the `stream-stable)` branch (before V265-4's `mark)`):

```bash
  legacy-sum)
    # v265: v264's legacy archive, pulled once. One "<sha256> <name>" line per
    # backups/legacy/*.tar.gz; nothing (and success) when there is none.
    [ -d backups/legacy ] || exit 0
    for f in backups/legacy/*.tar.gz; do
      [ -f "$f" ] || continue
      printf '%s %s\n' "$(sha256sum < "$f" | cut -d' ' -f1)" "${f##*/}"
    done
    ;;
  legacy-stream)
    [ -n "$ARG" ] || exit 2
    [[ "$ARG" =~ ^[A-Za-z0-9._-]+\.tar\.gz$ ]] || exit 2
    [ -f "backups/legacy/$ARG" ] || exit 2
    base64 -w0 < "backups/legacy/$ARG"
    ;;
```

Insert before `pull_stable() {`:

```bash
# v264's legacy archive (backups/legacy/ on the VM, written once), pulled once
# (v265): keyed by its sha256, kept under $B/legacy outside the rotation that
# prune applies. Best effort: every problem is a WARNING and never changes the
# exit status; a bad download stays as <name>.partial (the next run overwrites it).
pull_legacy() {
  local sums sha name dest got
  PULL_FAIL_REASON=legacy
  if ! sums="$(remote legacy-sum)"; then
    echo "pull_backups: WARNING legacy: could not list the archive on the VM" >&2
    return 0
  fi
  if [ -z "$sums" ]; then
    echo "pull_backups: legacy: none on VM"
    return 0
  fi
  mkdir -p "$B/legacy" || { echo "pull_backups: WARNING legacy: cannot create $B/legacy" >&2; return 0; }
  while read -r sha name; do
    if ! [[ "$sha" =~ ^[0-9a-f]{64}$ && "$name" =~ ^[A-Za-z0-9._-]+\.tar\.gz$ ]]; then
      echo "pull_backups: WARNING legacy: ignoring an unexpected line from the VM" >&2
      continue
    fi
    dest="$B/legacy/$name"
    if [ -f "$dest" ] && [ "$(cat "$dest.sha256" 2>/dev/null)" = "$sha" ]; then
      echo "pull_backups: legacy: $name already held"
      continue
    fi
    if ! remote legacy-stream "$name" | base64 -d > "$dest.partial"; then
      echo "pull_backups: WARNING legacy: download of $name failed, left $dest.partial" >&2
      continue
    fi
    got="$(sha256sum < "$dest.partial" | cut -d' ' -f1)"
    if [ "$got" != "$sha" ]; then
      echo "pull_backups: WARNING legacy: $name hash mismatch, left $dest.partial" >&2
      continue
    fi
    if ! mv -f "$dest.partial" "$dest" || ! printf '%s\n' "$sha" > "$dest.sha256"; then
      echo "pull_backups: WARNING legacy: could not store $dest" >&2
      continue
    fi
    echo "pull_backups: legacy: stored $name"
  done <<< "$sums"
  PULL_FAIL_REASON=finish
}
```

Replace the dispatcher's `else` branch at the end of the file:

```bash
if [ "${1:-}" = "--stable" ]; then
  [ -n "${2:-}" ] || { echo "usage: pull_backups.sh [--stable <name>]" >&2; exit 2; }
  pull_stable "$2"
else
  pull_normal
  pull_legacy
fi
```

Add one header comment line after V265-4's: `# v265: after a passed pull it fetches v264's legacy archive once (backups/legacy/).`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pull_backups_shape.py`
Expected: PASS, `0 failed` (old, V265-4 and new tests; `test_no_rm_touches_the_mirror_or_stable_folders` and `test_backups_dir_resolves_the_main_worktree` stay green: no `rm`, no local `backups/...` literal).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/pull_backups.sh tests/scripts/test_pull_backups_shape.py
git commit -m "feat(v265): pull v264's legacy archive once, keyed by sha256, outside the pull rotation"
```

### Task V265-6: Windows task installer `install_pull_task.ps1`

**Model:** sonnet — a new self-contained PowerShell script and its smoke test; the Task Scheduler XML schema and 5.1/7 compatibility need care, nothing else depends on its internals.

**Files:**
- Create: `scripts/ops/install_pull_task.ps1`
- Create: `tests/scripts/test_install_pull_task.py`

**Interfaces:**
- Consumes: `scripts/ops/pull_backups.sh` (exists; run unchanged by the task, from the main checkout). Pattern for running PowerShell from pytest: `tests/hooks/test_session_backup_line.py:14-31` (`shutil.which("pwsh")`, `-NoProfile -File`).
- Produces: task name `SwingBot backup pull`; script params `-Uninstall`, `-WhatIf`, `-RepoRoot <path>`, `-BashPath <path>`; function `New-PullTaskXml -RepoRoot <string> -BashPath <string>` → task XML string (no `<?xml?>` declaration). V265-13 documents the task name, the log path `backups/pull_task.log` and the install/uninstall commands.

Background for the implementer: the partner runs this once on this PC (Rollout step 2); nothing installs it automatically, and the tests never register anything. The task must start daily at 09:00 local time, start as soon as possible after a missed start (`StartWhenAvailable`), only with a network (`RunOnlyIfNetworkAvailable`), and only while the user is logged on (`LogonType` `InteractiveToken`): `ssh-hetzner.sh` shells out to `wsl ssh`, which needs the logon session. `Register-ScheduledTask -WhatIf` emits no XML, so the script builds the XML itself and `-WhatIf` (the script's own switch: no `[CmdletBinding()]`, so no common parameters clash) prints it; the test parses that output. The action runs Git Bash (`Git\bin\bash.exe`, never WSL's `bash.exe`) with one Windows argument after `-lc`: no inner double quote (Windows argument parsing) and no `%` (Task Scheduler expands `%VAR%` in arguments), hence `date -u -Iseconds`. The script runs under Windows PowerShell 5.1 (which reads a BOM-less file as ANSI) and pwsh 7, so it stays ASCII with no `??` or ternary. The default `-RepoRoot` is the main worktree (parent of git's common dir), so installing from a worktree still schedules the main checkout, where `backups/` lives.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_install_pull_task.py`:

```python
"""scripts/ops/install_pull_task.ps1 (v265): the Windows task that pulls the VM
backups to this PC daily. -WhatIf prints the task XML; these tests read it and
never register anything."""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "install_pull_task.ps1"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
SHELLS = [s for s in (shutil.which("pwsh"), shutil.which("powershell")) if s]
on_windows = pytest.mark.skipif(sys.platform != "win32" or not SHELLS,
                                reason="needs Windows PowerShell or pwsh on Windows")

def _run(shell, *args):
    return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=120, cwd=REPO)

def _xml(shell, *args):
    r = _run(shell, "-WhatIf", *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", r.stdout.strip()))

def _one(root, path):
    found = root.findall(path, NS)
    assert len(found) == 1, path
    return found[0].text

def _norm(path):
    return os.path.normcase(os.path.realpath(path))

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_whatif_prints_a_daily_0900_task_that_catches_up_and_needs_a_logon(shell, tmp_path):
    root = _xml(shell, "-RepoRoot", str(tmp_path), "-BashPath", r"C:\Program Files\Git\bin\bash.exe")
    assert _one(root, "t:RegistrationInfo/t:URI") == "\\SwingBot backup pull"
    assert _one(root, "t:Settings/t:StartWhenAvailable") == "true"
    assert _one(root, "t:Settings/t:RunOnlyIfNetworkAvailable") == "true"
    assert _one(root, "t:Settings/t:Enabled") == "true"
    start = _one(root, "t:Triggers/t:CalendarTrigger/t:StartBoundary")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T09:00:00", start), start  # local time: no Z, no offset
    assert _one(root, "t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval") == "1"
    assert _one(root, "t:Principals/t:Principal/t:LogonType") == "InteractiveToken"
    assert _one(root, "t:Principals/t:Principal/t:UserId")

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_the_action_runs_pull_backups_through_git_bash_from_the_repo(shell, tmp_path):
    repo = tmp_path / "it's here"  # a quote in the path must survive bash quoting
    repo.mkdir()
    bash = r"D:\Tools\Git\bin\bash.exe"
    root = _xml(shell, "-RepoRoot", str(repo), "-BashPath", bash)
    assert _one(root, "t:Actions/t:Exec/t:Command") == bash
    assert _one(root, "t:Actions/t:Exec/t:WorkingDirectory") == str(repo)
    args = _one(root, "t:Actions/t:Exec/t:Arguments")
    quoted = "'" + repo.as_posix().replace("'", "'\\''") + "'"
    assert args.startswith('-lc "cd ' + quoted + " && "), args
    assert args.endswith('"')
    assert "bash scripts/ops/pull_backups.sh;" in args
    assert ">> backups/pull_task.log 2>&1" in args
    assert '"' not in args[len('-lc "'):-1]  # one Windows argument
    assert "%" not in args  # Task Scheduler expands %VAR% in arguments

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_default_repo_root_is_the_main_checkout(shell):
    common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    root = _xml(shell, "-BashPath", r"C:\x\bash.exe")
    workdir = _one(root, "t:Actions/t:Exec/t:WorkingDirectory")
    assert _norm(workdir) == _norm(pathlib.Path(common).parent)

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_uninstall_whatif_changes_nothing(shell):
    r = _run(shell, "-Uninstall", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "would unregister the scheduled task 'SwingBot backup pull'" in r.stdout

def test_whatif_returns_before_anything_is_registered_and_the_file_is_ascii():
    raw = SCRIPT.read_bytes()
    assert raw.isascii() and b"\r" not in raw
    text = raw.decode("ascii")
    assert text.index("if ($WhatIf) { Write-Output $xml; exit 0 }") < text.index("Register-ScheduledTask -TaskName")
    assert text.index("would unregister") < text.index("Unregister-ScheduledTask")
    assert "[CmdletBinding" not in text  # -WhatIf is the script's own switch
    assert "function New-PullTaskXml" in text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_install_pull_task.py`
Expected: FAIL — every test fails: the PowerShell runs exit non-zero (`-File` names a missing script) and the shape test raises `FileNotFoundError`.

- [ ] **Step 3: Implement**

Create `scripts/ops/install_pull_task.ps1` (LF line endings, ASCII only):

```powershell
# Registers the Windows scheduled task "SwingBot backup pull" (v265): daily at
# 09:00 local, StartWhenAvailable (a missed run starts as soon as the PC is on),
# only with a network, only while the user is logged on (ssh-hetzner.sh needs
# `wsl ssh`, which needs the logon session). The task runs the main checkout's
# scripts/ops/pull_backups.sh through Git Bash, appending to backups/pull_task.log.
# The recorded exception to "scheduled work runs on the VM": a pull TO this PC
# can only run on this PC (docs/claude/working-conventions.md, Scheduling).
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1             # install or update
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -WhatIf     # print the XML only
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -Uninstall  # remove the task
# Windows PowerShell 5.1 and pwsh 7: ASCII only, no CmdletBinding (so -WhatIf
# is this script's own switch, not the common parameter).
param(
    [switch]$Uninstall,
    [switch]$WhatIf,
    [string]$RepoRoot = "",
    [string]$BashPath = ""
)
$ErrorActionPreference = 'Stop'
$TaskName = 'SwingBot backup pull'

function Resolve-MainRoot {
    # The main worktree: the parent of git's common dir, so a worktree copy of
    # this script still schedules the checkout that owns backups/.
    $common = $null
    try {
        $common = & git -C $PSScriptRoot rev-parse --path-format=absolute --git-common-dir 2>$null
    } catch {
        $common = $null
    }
    if ($common) {
        $root = Split-Path -Parent ($common.Trim())
        if (Test-Path -LiteralPath $root -PathType Container) {
            return (Resolve-Path -LiteralPath $root).Path
        }
    }
    return (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
}

function Resolve-BashPath {
    # Git for Windows' bash only: WSL's bash.exe cannot run this repo's scripts.
    $candidates = @()
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'Git\bin\bash.exe') }
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) {
        $candidates += (Join-Path (Split-Path -Parent (Split-Path -Parent $git.Source)) 'bin\bash.exe')
    }
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c -PathType Leaf) { return $c }
    }
    throw 'Git Bash not found; pass -BashPath <path to Git\bin\bash.exe>'
}

function ConvertTo-BashQuoted([string]$Text) {
    # 'single-quoted' for bash, forward slashes (Git Bash reads E:/... paths).
    $posix = $Text -replace '\\', '/'
    return "'" + ($posix -replace "'", "'\''") + "'"
}

function New-PullTaskXml {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$BashPath
    )
    # One Windows argument after -lc: no inner double quote, and no percent
    # sign (Task Scheduler expands %VAR% in arguments), hence date -Iseconds.
    $inner = 'cd ' + (ConvertTo-BashQuoted $RepoRoot) +
        ' && mkdir -p backups && { echo === $(date -u -Iseconds) scheduled pull ===;' +
        ' bash scripts/ops/pull_backups.sh; } >> backups/pull_task.log 2>&1'
    $arguments = '-lc "' + $inner + '"'
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $xml = @'
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>v265: pulls the VM backups to this PC daily (scripts/ops/pull_backups.sh).</Description>
    <URI>\SwingBot backup pull</URI>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-12-01T09:00:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>@USER@</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>@COMMAND@</Command>
      <Arguments>@ARGUMENTS@</Arguments>
      <WorkingDirectory>@WORKDIR@</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
'@
    $esc = [System.Security.SecurityElement]
    return $xml.Replace('@USER@', $esc::Escape($user)).Replace('@COMMAND@', $esc::Escape($BashPath)).Replace('@ARGUMENTS@', $esc::Escape($arguments)).Replace('@WORKDIR@', $esc::Escape($RepoRoot))
}

if ($Uninstall) {
    if ($WhatIf) {
        Write-Output "WhatIf: would unregister the scheduled task '$TaskName'"
        exit 0
    }
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Output "Removed the scheduled task '$TaskName'."
    } else {
        Write-Output "No scheduled task '$TaskName' to remove."
    }
    exit 0
}

if (-not $RepoRoot) { $RepoRoot = Resolve-MainRoot }
if (-not $BashPath) { $BashPath = Resolve-BashPath }
$xml = New-PullTaskXml -RepoRoot $RepoRoot -BashPath $BashPath
if ($WhatIf) { Write-Output $xml; exit 0 }
Register-ScheduledTask -TaskName $TaskName -Xml $xml -Force | Out-Null
Write-Output "Registered '$TaskName': daily 09:00 (StartWhenAvailable, network, logged-on user); runs $BashPath in $RepoRoot; log backups\pull_task.log"
```

`StartBoundary` is a fixed past local date: Task Scheduler repeats it daily from there, and a fixed value keeps `-WhatIf` output deterministic. `SecurityElement.Escape` turns `&&`, `>>` and `'` into XML entities; Task Scheduler and `ElementTree` read them back verbatim.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_install_pull_task.py`
Expected: PASS, `0 failed` (each PowerShell test runs once per shell found: `pwsh` and Windows `powershell` are both on PATH on this PC).

Then a by-hand check that Task Scheduler accepts the XML without registering anything (prints the XML; no side effect):

Run: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -WhatIf`
Expected: the XML, with this PC's user in `<UserId>`, `C:\Program Files\Git\bin\bash.exe` (or this PC's Git path) in `<Command>`, and the main checkout in `<WorkingDirectory>`. The real `Register-ScheduledTask` call is the partner's, at rollout (V265-14).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/install_pull_task.ps1 tests/scripts/test_install_pull_task.py
git commit -m "feat(v265): install_pull_task.ps1 registers the daily 09:00 backup pull task"
```

