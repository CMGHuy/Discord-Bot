# v265 — Backup resilience, part 1: shared status writer, `backup_db --source`, PITR job statuses

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Index:** [2026-12-06-v265-backup-resilience_0-index.md](2026-12-06-v265-backup-resilience_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V265-1..V265-3. Order: V265-1 first, then V265-2 and V265-3 in parallel (disjoint files: `backup_db.sh` + `test_backup_db.py` vs the three PITR scripts + `test_pitr_crons.py`).

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes for later parts (beyond the index contracts):

- Callers always run the helper as `bash scripts/ops/write_status.sh ...` from the repo root (every caller already does `cd "$(dirname "$0")/../.."`), never `./scripts/...`: no reliance on the executable bit, and a test can run a copied repo without `chmod`.
- `write_status.sh` validates its arguments: the job must be one of the six jobs, the outcome one of `ok`/`fail`/`skipped-memory`, and `skipped-memory` is accepted for `pitr_drill` only; anything else exits 1 and writes nothing. The detail has tabs, CR and LF turned into spaces, `\` and `"` escaped, and is cut to 200 characters, so the file is always one valid JSON line.
- The temp file is `<status dir>/.<job>.json.XXXXXX` (a dot file, same directory, `mktemp`), renamed with `mv -f`; on any failure the temp file is removed.
- Every caller's exit hook is a function `on_exit` installed with `trap on_exit EXIT`; its first line is `rc=$?`, its last `exit "$rc"`, and each status call is followed by `|| echo "<script>: WARNING status write failed" >&2`. V265-4 (`pc_pull`, written on the VM by the REMOTE `mark` mode) and V265-9 (`pitr_drill`) follow the same shape.
- Details written by this part: `backup_db` ok `<dump file name> <size>`, fail `dump empty` or `exit <rc>`; `pitr_backup` ok `type=diff|full`, fail `line <n>`; `restic_hourly` ok `snapshot+forget`, fail `RESTIC_PASSWORD not set` or `line <n>`; `pitr_verify` ok `verdict PASS`, fail `verdict FAIL:<space-separated failed checks>` (`pgbackrest`, `restic-password`, `restic`).
- Behavioural tests stub `docker`, `python3`, `restic` as exported bash functions (a stub file is not executable on Windows; same trick as `_run_installer_twice`) and run the real script from a copied repo under `tmp_path`; they reuse `_working_bash` from `tests/scripts/test_pitr_crons.py`.

---

# Phase 1 — Status spine

### Task V265-1: Shared atomic status writer `write_status.sh`

**Model:** haiku — one new self-contained bash helper and its test file; the file shape, jobs, outcomes and exit codes are pinned verbatim by the index.

**Files:**
- Create: `scripts/ops/write_status.sh`
- Create: `tests/scripts/test_write_status.py`

**Interfaces:**
- Consumes: `_working_bash(*paths)` from `tests/scripts/test_pitr_crons.py:90` (exists; returns a bash path that can see the given host paths, or `None`).
- Produces: CLI `bash scripts/ops/write_status.sh <job> <outcome> [detail]` → exit 0 written, exit 1 bad arguments or failed write (nothing written). Env `SWINGBOT_STATUS_DIR` (default `<repo root>/backups/status`, the repo root being `$(dirname "$0")/../..`). File `<dir>/<job>.json`, exactly one line: `{"job": "<job>", "finished": "<YYYY-MM-DDTHH:MM:SSZ>", "outcome": "<outcome>", "detail": "<detail>"}` + LF. Consumed by V265-2, V265-3, V265-4 (VM side, `pc_pull`), V265-9 (`pitr_drill`) and read by V265-7.

Background for the implementer: the freshness watch (V265-7/8) reads only these files, never logs (logs rotate weekly). The helper must stay pure bash (no Python) and must never leave a half-written `<job>.json`: it writes a temp file in the same directory and renames it. Callers run it as `bash scripts/ops/write_status.sh ...` and guard it with `|| echo WARNING`, so its exit 1 is informational.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_write_status.py`:

```python
"""scripts/ops/write_status.sh (v265): one atomic status file per backup job,
the only health source the backup freshness watch reads."""
import json
import os
import pathlib
import re
import subprocess

import pytest

from tests.scripts.test_pitr_crons import _working_bash

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "write_status.sh"
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
KEYS = ["job", "finished", "outcome", "detail"]

@pytest.fixture
def bash(tmp_path):
    # REPO, not SCRIPT: the script is missing in the red phase and the test
    # must fail there, not skip.
    found = _working_bash(REPO, tmp_path)
    if found is None:
        pytest.skip("no bash that can see host paths")
    return found

def _run(bash, status_dir, *args, script=SCRIPT):
    env = {**os.environ}
    env.pop("SWINGBOT_STATUS_DIR", None)
    if status_dir is not None:
        env["SWINGBOT_STATUS_DIR"] = status_dir.as_posix()
    return subprocess.run([bash, script.as_posix(), *args], env=env,
                          capture_output=True, text=True, timeout=30)

def _load(path):
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 1 and b"\r" not in raw, raw
    return json.loads(raw.decode("utf-8"))

def test_writes_one_json_line_with_the_fixed_shape(bash, tmp_path):
    out = tmp_path / "status"
    r = _run(bash, out, "backup_db", "ok", "swingbot_2026-12-06.sql.gz 3.1M")
    assert r.returncode == 0, r.stderr
    doc = _load(out / "backup_db.json")
    assert list(doc) == KEYS
    assert doc["job"] == "backup_db" and doc["outcome"] == "ok"
    assert doc["detail"] == "swingbot_2026-12-06.sql.gz 3.1M"
    assert STAMP.match(doc["finished"]), doc["finished"]

def test_detail_is_optional_and_defaults_to_empty(bash, tmp_path):
    out = tmp_path / "status"
    assert _run(bash, out, "restic_hourly", "fail").returncode == 0
    assert _load(out / "restic_hourly.json")["detail"] == ""

def test_awkward_detail_stays_one_valid_json_line(bash, tmp_path):
    out = tmp_path / "status"
    detail = 'a "q" \\ b\nc\td\re'
    assert _run(bash, out, "pitr_verify", "fail", detail).returncode == 0
    assert _load(out / "pitr_verify.json")["detail"] == 'a "q" \\ b c d e'

def test_long_detail_is_cut_to_two_hundred_characters(bash, tmp_path):
    out = tmp_path / "status"
    assert _run(bash, out, "pitr_backup", "fail", "x" * 500).returncode == 0
    assert _load(out / "pitr_backup.json")["detail"] == "x" * 200

def test_rewrite_replaces_the_file_and_leaves_no_temp_file(bash, tmp_path):
    out = tmp_path / "status"
    assert _run(bash, out, "pitr_verify", "ok", "verdict PASS").returncode == 0
    assert _run(bash, out, "pitr_verify", "fail", "verdict FAIL: restic").returncode == 0
    assert _load(out / "pitr_verify.json")["outcome"] == "fail"
    assert sorted(p.name for p in out.iterdir()) == ["pitr_verify.json"]

@pytest.mark.parametrize("args", [
    (), ("backup_db",), ("nope", "ok"), ("backup_db", "maybe"),
    ("backup_db", "skipped-memory"), ("backup_db", "ok", "d", "extra"),
])
def test_bad_arguments_exit_one_and_write_nothing(bash, tmp_path, args):
    out = tmp_path / "status"
    r = _run(bash, out, *args)
    assert r.returncode == 1, (args, r.stdout, r.stderr)
    assert "write_status:" in r.stderr
    assert not out.exists() or list(out.iterdir()) == []

def test_skipped_memory_is_accepted_for_the_drill(bash, tmp_path):
    out = tmp_path / "status"
    r = _run(bash, out, "pitr_drill", "skipped-memory", "avail_mb=612")
    assert r.returncode == 0, r.stderr
    assert _load(out / "pitr_drill.json")["outcome"] == "skipped-memory"

def test_default_dir_is_backups_status_under_the_repo_root(bash, tmp_path):
    ops = tmp_path / "repo" / "scripts" / "ops"
    ops.mkdir(parents=True)
    copy = ops / "write_status.sh"
    copy.write_bytes(SCRIPT.read_bytes())
    r = _run(bash, None, "pc_pull", "ok", "123 abc", script=copy)
    assert r.returncode == 0, r.stderr
    assert _load(tmp_path / "repo" / "backups" / "status" / "pc_pull.json")["job"] == "pc_pull"

def test_unwritable_status_dir_exits_one(bash, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    r = _run(bash, blocker / "status", "backup_db", "ok")
    assert r.returncode == 1
    assert "write_status:" in r.stderr

def test_shape_pure_bash_strict_lf_atomic():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text
    assert b"\r" not in SCRIPT.read_bytes()
    assert "sed -i" not in text and "python" not in text
    assert "mktemp" in text and "mv -f" in text
    assert "SWINGBOT_STATUS_DIR" in text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_write_status.py`
Expected: FAIL — every behavioural test returns bash's exit 127 (`No such file or directory`) and `test_shape_pure_bash_strict_lf_atomic` raises `FileNotFoundError`. (On a machine with no usable bash the behavioural tests skip; the shape test still fails.)

- [ ] **Step 3: Write the helper**

Create `scripts/ops/write_status.sh` with LF line endings:

```bash
#!/usr/bin/env bash
# One status file per backup job (v265): <status dir>/<job>.json holds
#   {"job": ..., "finished": ..., "outcome": ..., "detail": ...}
# on one line, written atomically (temp file in the same directory, then
# mv -f), so the freshness watch in heartbeat_watch.sh never reads a
# half-written file. Logs rotate weekly (v264); these files are the one
# source of "last success".
#
# Usage: write_status.sh <job> <outcome> [detail]
#   job      backup_db | pitr_backup | restic_hourly | pitr_verify | pitr_drill | pc_pull
#   outcome  ok | fail | skipped-memory (pitr_drill only)
# Status dir: $SWINGBOT_STATUS_DIR, default <repo root>/backups/status.
# Exit 0 when written; 1 on bad arguments or a failed write (nothing is
# written). Callers guard every call with `|| echo WARNING`, so a failed
# write never changes a job's own exit code. Pure bash on purpose: no
# interpreter decides whether a backup's verdict gets recorded.
set -euo pipefail

TMP=""
die() {
  if [ -n "$TMP" ]; then rm -f "$TMP"; fi
  echo "write_status: $1" >&2
  exit 1
}

if [ $# -lt 2 ] || [ $# -gt 3 ]; then
  die "usage: write_status.sh <job> <outcome> [detail]"
fi
JOB="$1"
OUTCOME="$2"
DETAIL="${3:-}"

case "$JOB" in
  backup_db|pitr_backup|restic_hourly|pitr_verify|pitr_drill|pc_pull) ;;
  *) die "unknown job: $JOB" ;;
esac
case "$OUTCOME" in
  ok|fail) ;;
  skipped-memory)
    if [ "$JOB" != pitr_drill ]; then die "skipped-memory is for pitr_drill only"; fi ;;
  *) die "unknown outcome: $OUTCOME" ;;
esac

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIR="${SWINGBOT_STATUS_DIR:-$ROOT/backups/status}"

# One JSON line whatever the caller passed: control characters become
# spaces, the text is cut to 200 characters, then \ and " are escaped
# (cut first, so an escape is never split). The quoted-variable form is
# deliberate: bash 5.2's patsub_replacement drops a literal doubled
# backslash in the replacement; quoted expansions behave alike on 5.1/5.2.
bs='\'
q='"'
DETAIL="${DETAIL//[[:cntrl:]]/ }"
DETAIL="${DETAIL:0:200}"
DETAIL="${DETAIL//"$bs"/"$bs$bs"}"
DETAIL="${DETAIL//"$q"/"$bs$q"}"

FINISHED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mkdir -p "$DIR" 2>/dev/null || die "cannot create $DIR"
TMP="$(mktemp "$DIR/.$JOB.json.XXXXXX" 2>/dev/null)" || die "cannot create a temp file in $DIR"
printf '{"job": "%s", "finished": "%s", "outcome": "%s", "detail": "%s"}\n' \
  "$JOB" "$FINISHED" "$OUTCOME" "$DETAIL" > "$TMP" || die "cannot write $TMP"
# mktemp creates 0600; the watch (host cron) and the pull's mark (ssh user)
# may run as different users.
chmod 644 "$TMP" || die "cannot chmod $TMP"
mv -f "$TMP" "$DIR/$JOB.json" || die "cannot rename into $DIR/$JOB.json"
TMP=""
```

Mark it executable in git (the VM runs other ops scripts directly; callers use `bash ...` so this is belt and braces):

```bash
git add scripts/ops/write_status.sh
git update-index --chmod=+x scripts/ops/write_status.sh
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_write_status.py`
Expected: PASS, `0 failed`. The escape lines were checked on Git Bash 5.2.37: writing the doubled backslash literally inside the `${DETAIL//pat/rep}` replacement leaves a lone backslash there (invalid JSON), so keep the quoted-variable form (`bs`, `q`) exactly as written.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/write_status.sh tests/scripts/test_write_status.py
git commit -m "feat(v265): shared atomic backup status writer"
```


### Task V265-2: `backup_db.sh --source cron|pull`, status on the cron run only

**Model:** sonnet — argument parsing plus an EXIT-trap rewrite in a live production backup script, where the exit code and the stdout line another script parses must not move.

**Files:**
- Modify: `scripts/ops/backup_db.sh` (whole file, 39 lines today)
- Modify: `tests/scripts/test_backup_db.py`

**Interfaces:**
- Consumes: `bash scripts/ops/write_status.sh <job> <outcome> [detail]` (V265-1); `_working_bash` from `tests/scripts/test_pitr_crons.py:90` (exists).
- Produces: flag `--source cron|pull` (default `cron`; a missing value, any other value or any other argument exits **2** with `usage: backup_db.sh [--source cron|pull]` on stderr, before anything runs). Only `cron` writes `backups/status/backup_db.json` (ok detail `<dump file name> <size>`, fail detail `dump empty` or `exit <rc>`). The stdout line `backup_db: wrote <path> (<size>)` is unchanged: `pull_backups.sh:55-56` parses it with `sed -n 's/^backup_db: wrote \(.*\) (.*)$/\1/p'`. V265-4 makes the pull's REMOTE stage pass `--source pull`.

Background for the implementer: the 03:00 crontab line on the VM runs `./scripts/ops/backup_db.sh` with no arguments and is **not** changed (it is not in any installer), so the default must be `cron`. The pull (`pull_backups.sh` REMOTE `stage`) runs the same script daily at 09:00 from the partner's PC; if that run wrote the status, a dead 03:00 cron would look healthy. The existing `trap 'rm -f "$TMP"' EXIT` (line 21) becomes `on_exit`, which still removes the temp file first. A status-write failure is logged as a warning and never changes the exit code. `set -e` is active inside the trap, so the `|| echo` guard on each `write_status.sh` call is load-bearing.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_backup_db.py` (keep every existing test; add the imports at the top beside `pathlib`/`re`/`pytest`):

```python
import json
import os
import subprocess

from tests.scripts.test_pitr_crons import _working_bash

# pull_backups.sh:56 parses this exact line; it must not move.
DUMP_LINE = re.compile(r"^backup_db: wrote (.*) \((.*)\)$", re.M)
WARNING = "backup_db: WARNING status write failed"

@pytest.fixture
def bash(tmp_path):
    found = _working_bash(REPO, tmp_path)
    if found is None:
        pytest.skip("no bash that can see host paths")
    return found

def _repo(tmp_path):
    ops = tmp_path / "repo" / "scripts" / "ops"
    ops.mkdir(parents=True)
    for name in ("backup_db.sh", "write_status.sh"):
        (ops / name).write_bytes((SCRIPT.parent / name).read_bytes())
    return tmp_path / "repo"

def _run(bash, root, *args, dump_ok=True, status_dir=None):
    # docker is an exported bash function: a stub file is not executable on
    # Windows. A failing pg_dump is a non-zero left side of the gzip pipe.
    body = "printf 'SELECT 1;\\n'" if dump_ok else "return 1"
    script = (root / "scripts" / "ops" / "backup_db.sh").as_posix()
    fn = f'docker() {{ {body}; }}; export -f docker; bash "{script}" "$@"'
    env = {**os.environ}
    env.pop("SWINGBOT_STATUS_DIR", None)
    if status_dir is not None:
        env["SWINGBOT_STATUS_DIR"] = status_dir.as_posix()
    return subprocess.run([bash, "-c", fn, "backup_db_test", *args], cwd=root,
                          env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)

def _status(root):
    path = root / "backups" / "status" / "backup_db.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

@pytest.mark.parametrize("args", [(), ("--source", "cron")])
def test_cron_run_writes_an_ok_status_and_keeps_the_dump_line(bash, tmp_path, args):
    root = _repo(tmp_path)
    r = _run(bash, root, *args)
    assert r.returncode == 0, r.stderr
    m = DUMP_LINE.search(r.stdout)
    assert m, r.stdout
    dump = root / m.group(1)
    assert dump.is_file() and dump.name.startswith("swingbot_")
    doc = _status(root)
    assert doc["job"] == "backup_db" and doc["outcome"] == "ok"
    assert doc["detail"] == f"{dump.name} {m.group(2)}"

def test_source_pull_writes_no_status(bash, tmp_path):
    root = _repo(tmp_path)
    r = _run(bash, root, "--source", "pull")
    assert r.returncode == 0, r.stderr
    assert DUMP_LINE.search(r.stdout), r.stdout
    assert not (root / "backups" / "status").exists()

def test_failed_cron_dump_writes_a_fail_status_and_keeps_its_exit_code(bash, tmp_path):
    root = _repo(tmp_path)
    r = _run(bash, root, dump_ok=False)
    assert r.returncode == 1, r.stdout + r.stderr
    doc = _status(root)
    assert doc["outcome"] == "fail" and doc["detail"] == "exit 1"
    assert list((root / "data" / "backups" / "db").glob("*.partial")) == []

def test_failed_pull_dump_writes_no_status(bash, tmp_path):
    root = _repo(tmp_path)
    r = _run(bash, root, "--source", "pull", dump_ok=False)
    assert r.returncode == 1
    assert _status(root) is None

@pytest.mark.parametrize("dump_ok,rc", [(True, 0), (False, 1)])
def test_failed_status_write_never_changes_the_exit_code(bash, tmp_path, dump_ok, rc):
    root = _repo(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    r = _run(bash, root, dump_ok=dump_ok, status_dir=blocker / "status")
    assert r.returncode == rc, r.stdout + r.stderr
    assert WARNING in r.stderr

@pytest.mark.parametrize("args", [("--source", "x"), ("--source",), ("--bogus",)])
def test_bad_arguments_exit_two_before_anything_runs(bash, tmp_path, args):
    root = _repo(tmp_path)
    r = _run(bash, root, *args)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "usage: backup_db.sh [--source cron|pull]" in r.stderr
    assert not (root / "data").exists() and _status(root) is None

def test_status_is_written_from_the_exit_trap_with_a_guard(source):
    assert "trap on_exit EXIT" in source
    assert "write_status.sh backup_db" in source
    assert WARNING in source
    assert 'exit "$rc"' in source
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: FAIL — the ok-status tests find no `backup_db.json`, `test_source_pull_writes_no_status` and the bad-argument tests fail on exit code (today the script ignores its arguments), the failed-write test sees no `WARNING`, and the shape test finds no `trap on_exit EXIT`. The eight existing tests still pass.

- [ ] **Step 3: Rewrite `scripts/ops/backup_db.sh`**

Replace the whole file (LF line endings; the executable bit is already set in git):

```bash
#!/usr/bin/env bash
# Nightly Postgres backup: one timestamped dump into data/backups/db/,
# pruning anything older than 90 days.
#
# 90 days, by age and not by count (v116): day-level restores beyond the 30-day
# point-in-time window, and a day with three manual dumps must not evict older
# nightly ones.
#
# The dump streams over stdout from the db container to the host, so no
# container mount is needed. Restore: scripts/ops/restore_db.sh.
#
# --source cron|pull (v265, default cron). Only the cron run writes
# backups/status/backup_db.json: pull_backups.sh's stage passes --source pull,
# so a daily 09:00 PC pull can never hide a dead 03:00 cron. The 03:00
# crontab line runs this with no arguments. A failed status write is a
# warning and never changes the exit code.
set -euo pipefail

usage() {
  echo "usage: backup_db.sh [--source cron|pull]" >&2
  exit 2
}

SOURCE=cron
while [ $# -gt 0 ]; do
  case "$1" in
    --source)
      if [ $# -lt 2 ]; then usage; fi
      SOURCE="$2"
      shift 2 ;;
    *) usage ;;
  esac
done
case "$SOURCE" in
  cron|pull) ;;
  *) usage ;;
esac

cd "$(dirname "$0")/../.."

BACKUP_DIR="data/backups/db"
STAMP="$(date -u +%Y-%m-%d_%H-%M-%S)"
OUT="${BACKUP_DIR}/swingbot_${STAMP}.sql.gz"
TMP="${OUT}.partial"
OK_DETAIL=""
FAIL_DETAIL=""

on_exit() {
  rc=$?
  rm -f "$TMP"
  if [ "$SOURCE" = cron ]; then
    if [ "$rc" = 0 ]; then
      bash scripts/ops/write_status.sh backup_db ok "$OK_DETAIL" \
        || echo "backup_db: WARNING status write failed" >&2
    else
      bash scripts/ops/write_status.sh backup_db fail "${FAIL_DETAIL:-exit $rc}" \
        || echo "backup_db: WARNING status write failed" >&2
    fi
  fi
  exit "$rc"
}
trap on_exit EXIT

mkdir -p "$BACKUP_DIR"

# --clean --if-exists so the dump can be replayed into a database that still
# has objects; -Fp (plain) so it is greppable and restorable with psql alone.
docker compose exec -T db \
  pg_dump -U swingbot -d swingbot --clean --if-exists -Fp \
  | gzip -9 > "$TMP"

# An empty file is the failure mode that would otherwise pass silently, and
# pruning after an empty dump is how the last good backup gets deleted.
if [ ! -s "$TMP" ]; then
  FAIL_DETAIL="dump empty"
  echo "backup_db: dump is empty, refusing to prune: $OUT" >&2
  exit 1
fi

mv "$TMP" "$OUT"
SIZE="$(du -h "$OUT" | cut -f1)"
echo "backup_db: wrote $OUT ($SIZE)"
OK_DETAIL="$(basename "$OUT") $SIZE"

find "$BACKUP_DIR" -name 'swingbot_*.sql.gz' -type f -mtime +90 -print -delete
```

Checks against the existing tests: `set -euo pipefail` stays at the start of a line; `pg_dump` still precedes the last `-mtime`; the first `-s ` in the file is still the `[ ! -s "$TMP" ]` guard (nothing above it contains `-s ` — keep it that way); `data/backups/db` and `-mtime +90` are unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: PASS, `0 failed` (the behavioural tests skip only on a machine with no bash that sees `tmp_path`).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/backup_db.sh tests/scripts/test_backup_db.py
git commit -m "feat(v265): backup_db --source, status written by the 03:00 cron run only"
```


### Task V265-3: Status files for `pitr_backup`, `restic_hourly`, `pitr_verify`

**Model:** sonnet — three live production cron scripts get the same EXIT-trap pattern under strict-mode subtleties (ERR trap line capture, a `-e`-less script), plus an exit-code allowlist test whose regex must be tightened without loosening it.

**Files:**
- Modify: `scripts/ops/pitr_backup.sh` (whole file, 19 lines today)
- Modify: `scripts/ops/restic_hourly.sh` (whole file, 21 lines today)
- Modify: `scripts/ops/pitr_verify.sh` (whole file, 25 lines today)
- Modify: `tests/scripts/test_pitr_crons.py` (one regex at `:112`, new tests appended)

**Interfaces:**
- Consumes: `bash scripts/ops/write_status.sh <job> <outcome> [detail]` (V265-1); `_working_bash` (this file, `:90`, exists).
- Produces: each script gets a function `on_exit` installed with `trap on_exit EXIT` that writes `backups/status/<job>.json`: `pitr_backup` ok `type=diff|full`, fail `line <n>`; `restic_hourly` ok `snapshot+forget`, fail `RESTIC_PASSWORD not set` or `line <n>`; `pitr_verify` ok `verdict PASS`, fail `verdict FAIL: <checks>` (`pgbackrest`, `restic-password`, `restic`, in that order), or `verdict FAIL: rc=<n>` when it died elsewhere. Read by V265-7 (`backup_watch.py`). V265-12 later edits this same test file (`_assert_flock_lines`, installer tests) — leave those alone here.

Background for the implementer: these run from the VM's crontab under `flock -n -E 199` (`install_pitr_crons.sh`); exit 199 means "lock held, skipped", so the scripts may only exit `0`, `1` or `"$rc"` — `test_wrapped_scripts_never_exit_with_the_flock_skip_code` pins that with `re.findall(r"exit\s+(\S+)", ...)`. That regex also matches inside `trap on_exit EXIT` (`on_exit EXIT` → captures `EXIT`), so it is tightened to `\bexit\s+(\S+)` (the underscore in `on_exit` is a word character, so `\b` skips it); the allowlist itself is unchanged. Keep the word `exit` followed by a space out of comments and detail strings for the same reason (hence `rc=<n>`, not `exit <n>`). `pitr_backup.sh` and `restic_hourly.sh` run `set -euo pipefail` with an ERR trap that already logs `FAILED (line N)`; the trap now also records the line in `FAIL_LINE` for the status detail. `pitr_verify.sh` runs `set -uo pipefail` (no `-e`) and keeps its `rc` accumulator; it now also collects the names of the failed checks. A status-write failure is a warning and never changes the exit status.

- [ ] **Step 1: Write the failing tests**

In `tests/scripts/test_pitr_crons.py`, change line 112 inside `test_wrapped_scripts_never_exit_with_the_flock_skip_code` from

```python
        codes = re.findall(r"exit\s+(\S+)", _text(name))
```

to

```python
        # \b: `trap on_exit EXIT` (v265) is a trap, not an exit.
        codes = re.findall(r"\bexit\s+(\S+)", _text(name))
```

Then add `import json` to the imports at the top and append:

```python
JOBS = {"pitr_backup.sh": "pitr_backup", "restic_hourly.sh": "restic_hourly",
        "pitr_verify.sh": "pitr_verify"}
OK_STUBS = {"docker": "return 0", "python3": "echo pw", "restic": "return 0"}
WARNING = "WARNING status write failed"

@pytest.fixture
def job_bash(tmp_path):
    found = _working_bash(REPO, tmp_path)
    if found is None:
        pytest.skip("no bash that can see host paths")
    return found

def _job_repo(tmp_path, name):
    ops = tmp_path / "repo" / "scripts" / "ops"
    ops.mkdir(parents=True)
    for n in (name, "write_status.sh"):
        (ops / n).write_bytes((OPS / n).read_bytes())
    return tmp_path / "repo"

def _run_job(bash, root, name, overrides=None, status_dir=None):
    # docker/python3/restic are exported bash functions: a stub file is not
    # executable on Windows (same trick as _run_installer_twice).
    stubs = {**OK_STUBS, **(overrides or {})}
    fns = "; ".join(f"{fn}() {{ {body}; }}; export -f {fn}" for fn, body in stubs.items())
    script = (root / "scripts" / "ops" / name).as_posix()
    env = {**os.environ}
    env.pop("SWINGBOT_STATUS_DIR", None)
    if status_dir is not None:
        env["SWINGBOT_STATUS_DIR"] = status_dir.as_posix()
    return subprocess.run([bash, "-c", f'{fns}; bash "{script}"'], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=60)

def _job_status(root, job):
    path = root / "backups" / "status" / f"{job}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

@pytest.mark.parametrize("name,details", [
    ("pitr_backup.sh", {"type=diff", "type=full"}),
    ("restic_hourly.sh", {"snapshot+forget"}),
    ("pitr_verify.sh", {"verdict PASS"}),
])
def test_each_pitr_job_writes_its_status_on_exit(job_bash, tmp_path, name, details):
    root = _job_repo(tmp_path, name)
    r = _run_job(job_bash, root, name)
    assert r.returncode == 0, r.stdout + r.stderr
    doc = _job_status(root, JOBS[name])
    assert doc["job"] == JOBS[name] and doc["outcome"] == "ok"
    assert doc["detail"] in details, doc

@pytest.mark.parametrize("name,overrides,detail", [
    ("pitr_backup.sh", {"docker": "return 1"}, "line "),
    ("restic_hourly.sh", {"python3": "echo"}, "RESTIC_PASSWORD not set"),
    ("restic_hourly.sh", {"restic": "return 1"}, "line "),
    ("pitr_verify.sh", {"restic": "return 1"}, "verdict FAIL: restic"),
    ("pitr_verify.sh", {"docker": "return 1", "python3": "echo"},
     "verdict FAIL: pgbackrest restic-password"),
])
def test_a_failed_pitr_job_writes_fail_and_keeps_exit_one(job_bash, tmp_path, name,
                                                          overrides, detail):
    root = _job_repo(tmp_path, name)
    r = _run_job(job_bash, root, name, overrides)
    assert r.returncode == 1, r.stdout + r.stderr
    doc = _job_status(root, JOBS[name])
    assert doc["outcome"] == "fail"
    if detail == "line ":
        assert doc["detail"].startswith("line ") and doc["detail"][5:].isdigit(), doc
    else:
        assert doc["detail"] == detail, doc

def test_verify_still_prints_its_verdict_line(job_bash, tmp_path):
    root = _job_repo(tmp_path, "pitr_verify.sh")
    r = _run_job(job_bash, root, "pitr_verify.sh", {"restic": "return 1"})
    assert "VERDICT " in r.stdout and r.stdout.rstrip().endswith("FAIL"), r.stdout

@pytest.mark.parametrize("name,overrides,rc", [
    ("pitr_backup.sh", None, 0), ("restic_hourly.sh", None, 0), ("pitr_verify.sh", None, 0),
    ("pitr_backup.sh", {"docker": "return 1"}, 1),
    ("pitr_verify.sh", {"restic": "return 1"}, 1),
])
def test_failed_status_write_never_changes_a_pitr_exit_code(job_bash, tmp_path, name,
                                                            overrides, rc):
    root = _job_repo(tmp_path, name)
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    r = _run_job(job_bash, root, name, overrides, status_dir=blocker / "status")
    assert r.returncode == rc, r.stdout + r.stderr
    assert WARNING in r.stderr

@pytest.mark.parametrize("name", sorted(JOBS))
def test_status_is_written_from_a_guarded_exit_trap(name):
    text = _text(name)
    assert "trap on_exit EXIT" in text
    assert f"write_status.sh {JOBS[name]} " in text
    assert WARNING in text and 'exit "$rc"' in text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: FAIL — the status tests find no `<job>.json`, the warning tests see no `WARNING`, and the shape tests find no `trap on_exit EXIT`. The existing tests (including the tightened exit-code test) still pass.

- [ ] **Step 3: Rewrite the three scripts**

Replace `scripts/ops/pitr_backup.sh` (LF; executable bit already set):

```bash
#!/usr/bin/env bash
# Nightly pgBackRest backup (v116 Phase 0): full on Sundays, differential on
# other days. pgBackRest applies repo1-retention-full=30 (time-based) itself,
# keeping 30 days of point-in-time history. Then .env versions older than 30
# days are pruned (the newest of them is kept: it was live when the window
# opened). Installed by install_pitr_crons.sh; logs to logs/pitr_backup.log.
# v265: every run ends by writing backups/status/pitr_backup.json (the backup
# freshness watch reads it); a failed status write is only a warning.
set -euo pipefail
cd "$(dirname "$0")/../.."
FAIL_LINE=""
TYPE=""
trap 'FAIL_LINE=$LINENO; echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) pitr_backup FAILED (line $LINENO) ===" >&2' ERR
on_exit() {
  rc=$?
  if [ "$rc" = 0 ]; then
    bash scripts/ops/write_status.sh pitr_backup ok "type=$TYPE" \
      || echo "pitr_backup: WARNING status write failed" >&2
  else
    bash scripts/ops/write_status.sh pitr_backup fail "line ${FAIL_LINE:-unknown}" \
      || echo "pitr_backup: WARNING status write failed" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT

# Weekday is UTC-based (cron fires on VM local time); off-by-a-day is benign.
TYPE=diff
if [ "$(date -u +%u)" = "7" ]; then
  TYPE=full
fi
echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) pgbackrest ${TYPE} ==="
docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --type="$TYPE" backup </dev/null
python3 -m swingbot.core.infra.env_snapshot prune backups/env 30
echo "=== done ==="
```

Replace `scripts/ops/restic_hourly.sh` (LF; keep its current git mode):

```bash
#!/usr/bin/env bash
# Hourly restic snapshot of market_data/ (v116 Phase 0), then forget
# snapshots older than 30 days. The repo is local (backups/restic): this
# protects against a bad refresh or a bad rollback, not against losing the VM
# (spec § Honest limits). Installed by install_pitr_crons.sh.
# v265: every run ends by writing backups/status/restic_hourly.json (the
# backup freshness watch reads it); a failed status write is only a warning.
set -euo pipefail
cd "$(dirname "$0")/../.."
FAIL_LINE=""
FAIL_DETAIL=""
trap 'FAIL_LINE=$LINENO; echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) restic_hourly FAILED (line $LINENO) ===" >&2' ERR
on_exit() {
  rc=$?
  if [ "$rc" = 0 ]; then
    bash scripts/ops/write_status.sh restic_hourly ok "snapshot+forget" \
      || echo "restic_hourly: WARNING status write failed" >&2
  else
    bash scripts/ops/write_status.sh restic_hourly fail "${FAIL_DETAIL:-line ${FAIL_LINE:-unknown}}" \
      || echo "restic_hourly: WARNING status write failed" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT

RESTIC_PASSWORD="$(python3 scripts/ops/env_set.py --get RESTIC_PASSWORD)"
if [ -z "$RESTIC_PASSWORD" ]; then
  FAIL_DETAIL="RESTIC_PASSWORD not set"
  echo "restic_hourly: RESTIC_PASSWORD is not set in .env" >&2
  exit 1
fi
export RESTIC_PASSWORD
export RESTIC_REPOSITORY="$PWD/backups/restic"

echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) restic backup market_data ==="
restic backup --host swing-bot --tag market_data "$PWD/market_data"
# v120: restic keeps a snapshot if ANY keep policy matches, so snapshots tagged stable outlive the 30d window
restic forget --host swing-bot --tag market_data --keep-within 30d --keep-tag stable --prune
```

Replace `scripts/ops/pitr_verify.sh` (LF; executable bit already set):

```bash
#!/usr/bin/env bash
# Monthly proof that both PITR repos are readable (v116 Phase 0):
# `pgbackrest verify` and `restic check`. Ends with one VERDICT line.
# Installed by install_pitr_crons.sh; logs to logs/pitr_verify.log.
# v265: every run ends by writing backups/status/pitr_verify.json with the
# verdict and the failed checks; a failed status write is only a warning.
set -uo pipefail
cd "$(dirname "$0")/../.."

rc=0
FAILED=""
on_exit() {
  rc=$?
  if [ "$rc" = 0 ]; then
    bash scripts/ops/write_status.sh pitr_verify ok "verdict PASS" \
      || echo "pitr_verify: WARNING status write failed" >&2
  else
    bash scripts/ops/write_status.sh pitr_verify fail "verdict FAIL:${FAILED:- rc=$rc}" \
      || echo "pitr_verify: WARNING status write failed" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT

echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) pitr verify ==="
docker compose exec -T -u postgres db pgbackrest --stanza=swingbot verify </dev/null \
  || { rc=1; FAILED="$FAILED pgbackrest"; }
RESTIC_PASSWORD="$(python3 scripts/ops/env_set.py --get RESTIC_PASSWORD)" || RESTIC_PASSWORD=""
if [ -z "$RESTIC_PASSWORD" ]; then
  echo "pitr_verify: RESTIC_PASSWORD is not set in .env" >&2
  rc=1
  FAILED="$FAILED restic-password"
else
  export RESTIC_PASSWORD
  export RESTIC_REPOSITORY="$PWD/backups/restic"
  restic check || { rc=1; FAILED="$FAILED restic"; }
fi
if [ "$rc" = 0 ]; then
  echo "VERDICT $(date -u +%F) PASS"
else
  echo "VERDICT $(date -u +%F) FAIL"
fi
exit "$rc"
```

Checks against the existing tests in this file: `pgbackrest --stanza=swingbot verify`, `restic check`, `VERDICT`, `TYPE=diff`/`TYPE=full`/`%u`, `pgbackrest --stanza=swingbot --type="$TYPE" backup`, `backup </dev/null` before `env_snapshot prune backups/env 30`, `restic backup` + `market_data`, `--keep-within 30d --keep-tag stable --prune` on the `restic forget` line and `env_set.py --get RESTIC_PASSWORD` all stay verbatim; the only `exit` words left are `exit 1` and `exit "$rc"`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_write_status.py`
Expected: PASS, `0 failed` (the helper these scripts call is unchanged).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/pitr_backup.sh scripts/ops/restic_hourly.sh scripts/ops/pitr_verify.sh tests/scripts/test_pitr_crons.py
git commit -m "feat(v265): pitr_backup, restic_hourly and pitr_verify write their status on exit"
```

