# v265 — Backup resilience, part 4: the drill tears down on every exit, checks pinned counts and a restic spot file

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Index:** [2026-12-06-v265-backup-resilience_0-index.md](2026-12-06-v265-backup-resilience_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V265-9..V265-11 (incl. V265-9b). Order: V265-9 (needs V265-1's `write_status.sh`) then V265-9b (same script and test file); V265-10 (needs nothing) runs in parallel with either; V265-11 last (same script and test file, consumes V265-10's CLI and V265-9b's skip path).

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts and the "Decisions" lists of parts 1-3, which bind here too):

- `pitr_drill.sh` keeps one body function `drill_main`, run as `drill_main | tee -a "$LOG"`; its first line is `exec 2>&1` (so the EXIT trap's own stderr lands in the log too) and its next two install `trap cleanup EXIT` and `trap 'fail_at signal' INT TERM HUP` (a signal becomes a FAIL with `step=signal`, still torn down). When stdout already *is* the log (`[ /dev/stdout -ef "$LOG" ]`, the cron line V265-12 writes appends to `logs/pitr_drill.log`), it runs `drill_main` without `tee`, so cron runs never log every line twice.
- `STEP` names the step in progress: `memory`, `image`, `marks`, `target`, `archive`, `restore`, `startup`, `checks`, `counts` and `restic-spot` (V265-11), `prune`. Any failing command under `set -e` ends the run as `FAIL step=<STEP>`; `fail_at <step>` sets `STEP` and leaves with rc 1.
- Check results accumulate in `FAILED_CHECKS` through `check <name> <command...>`: `before-mark`, `after-mark`, `trade-hash`, `state-hash` (V265-9), `counts`, `restic-spot` (V265-11). A failed check never stops the run early; after the prune step a non-empty list is `fail_at checks`.
- `cleanup` is the only place that prints the VERDICT, writes `pitr_drill.json` and posts the notice. It always tears the scratch project down first (`DRILL_TARGET` and `SWING_BOT_DB_IMAGE` default to `none` there, because the compose file refuses to parse without them); a failed teardown turns a would-be PASS into `FAIL step=teardown`. The explicit teardown line after the checks is removed (cleanup does it).
- Exit codes: PASS 0, SKIP 0, FAIL 1. The script never uses another code and never 199.
- VERDICT lines: `VERDICT <date> target=<TARGET> PASS`, `VERDICT <date> target=<TARGET|none> FAIL step=<step>`, `VERDICT <date> target=none SKIP memory avail_mb=<n>`. `target=` keeps the existing `YYYY-MM-DD HH:MM:SS+00` form (one space inside), as the drill always printed it.
- Status details (≤ 200 characters, no `exit ` wording): `PASS target=<TARGET>`, `FAIL step=<step>` plus ` checks=<a,b>` when checks failed, `SKIP memory avail_mb=<n>`.
- Notices (plain ASCII, no `"` or `\`): `[swingbot ops] PITR drill PASSED: target <TARGET>, all checks matched.`; `[swingbot ops] PITR drill FAILED at step <step> (failed checks: <a,b>), target <TARGET>. Log: logs/pitr_drill.log.` (the parenthesis only when checks failed) plus ` Scratch teardown FAILED: run docker compose -p swingbot-drill down -v on the VM.` when it did; `[swingbot ops] PITR drill SKIPPED: only <n> MB available (needs 900 MB). The backup watch flags it after 35 days without a pass.` The skip notice is the drill's verdict of the month, so it is posted like PASS and FAIL.
- Memory: `MemAvailable` (kB) from `$DRILL_MEMINFO` divided by 1024 (integer MB); a missing or unparsable value counts as 0, so it skips. The check runs before anything touches production or `env_set.py`.
- The v261 event is `python3 scripts/ops/emit_event.py backup.job --container host job=drill duration_s=<SECONDS> outcome=<ok|fail|skipped-memory>`, only when that file exists and the weekday (`${DRILL_WEEKDAY:-$(date -u +%u)}`, a test seam) is ≤ 5, `>/dev/null 2>&1 || true`.
- `drill_checks.py` prints with LF line ends on every platform (`sys.stdout.reconfigure(newline="\n")`): the shell reads its output with `$(...)`, which would keep a Windows `\r`. Beyond the ledger's `counts`/`pick`/`blob` it has `subtree --name N` and `snapshot` (newest snapshot's `<id> <tree> <epoch>`), consumed only by V265-11.
- The restic spot check: live mode restores the most recently modified `market_data` file whose mtime is at least 60 s before the latest snapshot's time and compares sha256s with the live file; when no file qualifies, recorded mode takes the first five live files under 512 KiB (byte order), walks the snapshot tree (`restic cat blob`) to the first one the snapshot holds as a single blob, and compares the restored file's sha256 with that blob id.
- Behavioural tests run the real script from a copied repo (`DRILL_ROOT=<tmp repo>`) with `docker`, `python3` (delegating to the real interpreter except for `env_set.py`), `curl`, `sleep` and, from V265-11, `restic` as bash functions sourced from a `stubs.sh` file and exported (a stub file is not executable on Windows).

---

# Phase 4 — Restore drill

### Task V265-9: Drill teardown on every exit, VERDICT and status on every path

**Model:** opus — a production script that writes into the live database is restructured around a subshell-scoped EXIT trap under `set -euo pipefail`, where a wrong trap placement silently loses the verdict or leaves a Postgres running on a 3.8 GB VM.

**Files:**
- Modify: `scripts/ops/pitr_drill.sh` (whole file, 69 lines today)
- Modify: `tests/scripts/test_pitr_drill_shape.py` (imports at the top; new helpers and tests appended)

**Interfaces:**
- Consumes: `bash scripts/ops/write_status.sh pitr_drill <ok|fail> <detail>` (V265-1); `_working_bash` from `tests/scripts/test_pitr_crons.py` (exists, `:90`).
- Produces: functions `drill_main`, `cleanup`, `fail_at <step>`, `notify <text>`, `check <name> <command...>`, `teardown`, `verdict_line <words...>`, `finish <outcome> <detail> <notice>`, `env_value`; vars `DRILL_ROOT`, `STEP`, `VERDICT_DONE`, `FAILED_CHECKS`. Test helpers in `tests/scripts/test_pitr_drill_shape.py`: `STUBS`, `HOOK`, `MEM_OK`, `TARGET`, fixture `run_bash`, `_drill_repo(tmp_path, meminfo=MEM_OK) -> (root, stub)`, `_run_drill(bash, root, stub, status_dir=None, **env)`, `_verdicts(r)`, `_status(root)`, `_stub_log(stub, name)`, `_last_docker(stub)`. V265-9b adds the memory pre-check (`mem_ok`, `DRILL_MEMINFO`, `SKIP_MB`) to this script; V265-11 adds checks inside `drill_main` (before `STEP=prune`), an event call inside `finish`, and extends `STUBS` and `_drill_repo`.

Background for the implementer: the drill (v116) proves a pgBackRest point-in-time restore lands on an exact second. It writes two marks into a throwaway `pitr_drill` schema on production, restores the second between them into a scratch compose project (`swingbot-drill`), and compares. Today it has no `trap`: any failure before its teardown line leaves the scratch Postgres running and prints no VERDICT. The body is the left side of `| tee -a "$LOG"`, which bash runs in a subshell, so the trap and every variable it reads must live inside that subshell: that is why the body becomes the function `drill_main` and the trap is installed inside it. The scratch compose file uses `${DRILL_TARGET:?}` and `${SWING_BOT_DB_IMAGE:?}`, so even `down -v` fails to parse unless both are set: `teardown` defaults them to `none`. The existing test `test_drill_target_is_exported_before_any_compose_call_on_the_scratch_project` requires the first `$DRILL --profile restore down` in the file to come after `export DRILL_TARGET="$TARGET"`: define `teardown` and `cleanup` *after* `drill_main`. This part's "Decisions" list fixes every VERDICT, detail and notice text. The drill only runs on the VM; the tests run the real script against stubs (the spec's "the trap tears down after a forced early failure (stubbed docker)"). The test helpers already write a `meminfo` fixture and pass `DRILL_MEMINFO`, unused until V265-9b, so that task adds no helper churn.

- [ ] **Step 1: Write the failing tests**

At the top of `tests/scripts/test_pitr_drill_shape.py`, replace the import block with the following (keep `yaml = pytest.importorskip("yaml")`, `REPO`, `COMPOSE`, `SCRIPT` as they are):

```python
import json
import os
import pathlib
import subprocess
import sys

import pytest

from tests.scripts.test_pitr_crons import _working_bash
```

Then append:

```python
OPS = REPO / "scripts" / "ops"
HOOK = "https://example.invalid/ops-hook"
MEM_OK = "MemTotal:       3900000 kB\nMemAvailable:   2048000 kB\n"
TARGET = "2026-12-02 04:30:05+00"
# docker/python3/curl/sleep as exported bash functions: a stub file is not
# executable on Windows. DRILL_FAIL_ON makes any docker call containing it
# fail; the 'trades=' answers serve V265-11's pinned counts.
STUBS = r'''
docker() {
  printf '%s\n' "$*" >> "$STUB/docker.log"
  case "$*" in *"${DRILL_FAIL_ON:-@never@}"*) return 1 ;; esac
  case "$*" in
    *"to_char(clock_timestamp()"*) echo "2026-12-02 04:30:05+00" ;;
    *pg_stat_archiver*|*pg_is_in_recovery*) echo t ;;
    *swingbot-drill*"'trades='"*) echo "${DRILL_COUNTS_RESTORED:-trades=3 plans=5 signal_state=7}" ;;
    *"'trades='"*) echo "trades=3 plans=5 signal_state=7" ;;
    *"count(*) FROM pitr_drill.marks"*"-before'"*) echo 1 ;;
    *"count(*) FROM pitr_drill.marks"*"-after'"*) echo "${DRILL_AFTER:-0}" ;;
    *md5*) echo abc ;;
  esac
  return 0
}
python3() {
  case "$1" in
    *env_set.py) echo "${DRILL_ENV_VALUE-img}" ;;
    *) "$REAL_PY" "$@" ;;
  esac
}
curl() { printf '%s\n' "$*" >> "$STUB/curl.log"; return "${DRILL_CURL_RC:-0}"; }
sleep() { return 0; }
export -f docker python3 curl sleep
'''

@pytest.fixture
def run_bash(tmp_path):
    found = _working_bash(REPO, tmp_path)
    if found is None:
        pytest.skip("no bash that can see host paths")
    return found

def _drill_repo(tmp_path, meminfo=MEM_OK):
    root, stub = tmp_path / "repo", tmp_path / "stub"
    ops = root / "scripts" / "ops"
    ops.mkdir(parents=True)
    for name in ("pitr_drill.sh", "write_status.sh"):
        (ops / name).write_bytes((OPS / name).read_bytes())
    (root / "logs").mkdir()
    (root / ".env").write_text(f"OPS_ALERT_WEBHOOK_URL={HOOK}\n", encoding="utf-8", newline="\n")
    stub.mkdir()
    (stub / "stubs.sh").write_text(STUBS, encoding="utf-8", newline="\n")
    if meminfo is not None:
        (stub / "meminfo").write_text(meminfo, encoding="utf-8", newline="\n")
    return root, stub

def _run_drill(bash, root, stub, status_dir=None, **extra):
    env = {**os.environ, "DRILL_ROOT": root.as_posix(), "STUB": stub.as_posix(),
           "DRILL_MEMINFO": (stub / "meminfo").as_posix(),
           "REAL_PY": pathlib.Path(sys.executable).as_posix(), **extra}
    env.pop("SWINGBOT_STATUS_DIR", None)
    if status_dir is not None:
        env["SWINGBOT_STATUS_DIR"] = status_dir.as_posix()
    script = (root / "scripts" / "ops" / "pitr_drill.sh").as_posix()
    cmd = f'source "{(stub / "stubs.sh").as_posix()}"; bash "{script}"'
    return subprocess.run([bash, "-c", cmd], cwd=root, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)

def _verdicts(r):
    return [line for line in r.stdout.splitlines() if line.startswith("VERDICT ")]

def _status(root):
    path = root / "backups" / "status" / "pitr_drill.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

def _stub_log(stub, name):
    path = stub / name
    return path.read_text(encoding="utf-8") if path.exists() else ""

def _last_docker(stub):
    return _stub_log(stub, "docker.log").splitlines()[-1]

def test_the_trap_lives_inside_the_drill_body():
    src = SCRIPT.read_text(encoding="utf-8")
    body = src[src.index("drill_main() {"):]
    assert body.index("exec 2>&1") < body.index("trap cleanup EXIT") < body.index("STEP=")
    assert 'DRILL_ROOT="${DRILL_ROOT:-/opt/swing-bot}"' in src and "cd /opt/swing-bot" not in src
    assert "write_status.sh pitr_drill" in src and "WARNING status write failed" in src
    assert '[ /dev/stdout -ef "$LOG" ]' in src and 'tee -a "$LOG"' in src
    assert "199" not in src

def test_trap_tears_down_after_an_early_failure(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_FAIL_ON="pg_switch_wal")
    assert r.returncode == 1, r.stdout + r.stderr
    last = _last_docker(stub)
    assert "swingbot-drill" in last and "down -v" in last
    verdicts = _verdicts(r)
    assert len(verdicts) == 1 and verdicts[0].endswith(f"target={TARGET} FAIL step=archive")
    assert _status(root)["outcome"] == "fail"
    assert _status(root)["detail"] == "FAIL step=archive"
    assert "PITR drill FAILED at step archive, target" in _stub_log(stub, "curl.log")

def test_a_clean_stubbed_run_passes_tears_down_and_writes_ok(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 0, r.stdout + r.stderr
    verdicts = _verdicts(r)
    assert len(verdicts) == 1 and verdicts[0].endswith(f"target={TARGET} PASS")
    assert "down -v" in _last_docker(stub)
    assert _status(root)["outcome"] == "ok"
    assert _status(root)["detail"] == f"PASS target={TARGET}"
    posted = _stub_log(stub, "curl.log")
    assert "PITR drill PASSED: target" in posted and HOOK in posted
    assert "VERDICT " in (root / "logs" / "pitr_drill.log").read_text(encoding="utf-8")

def test_a_failed_check_is_a_fail_verdict_that_names_the_check(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_AFTER="1")
    assert r.returncode == 1, r.stdout + r.stderr
    verdicts = _verdicts(r)
    assert len(verdicts) == 1 and verdicts[0].endswith("FAIL step=checks")
    assert _status(root)["detail"] == "FAIL step=checks checks=after-mark"
    assert "(failed checks: after-mark)" in _stub_log(stub, "curl.log")
    assert "down -v" in _last_docker(stub)

def test_a_failed_teardown_turns_pass_into_fail(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_FAIL_ON="down -v")
    assert r.returncode == 1, r.stdout + r.stderr
    assert _verdicts(r)[0].endswith("FAIL step=teardown")
    assert "Scratch teardown FAILED" in _stub_log(stub, "curl.log")

@pytest.mark.parametrize("extra,rc", [({}, 0), ({"DRILL_AFTER": "1"}, 1),
                                      ({"DRILL_FAIL_ON": "pg_switch_wal"}, 1)])
def test_failed_status_write_never_changes_the_drill_exit_code(run_bash, tmp_path, extra, rc):
    root, stub = _drill_repo(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    r = _run_drill(run_bash, root, stub, status_dir=blocker / "status", **extra)
    assert r.returncode == rc, r.stdout + r.stderr
    assert "pitr_drill: WARNING status write failed" in r.stdout + r.stderr
    assert len(_verdicts(r)) == 1

def test_an_undelivered_notice_never_changes_the_verdict(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_CURL_RC="7")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARNING ops notice not delivered" in r.stdout + r.stderr
    assert _status(root)["outcome"] == "ok"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: FAIL — the shape test finds no `drill_main() {`, and every behavioural test fails at `cd /opt/swing-bot` or finds no status file. The five existing tests still pass.

- [ ] **Step 3: Rewrite `scripts/ops/pitr_drill.sh`**

Replace the whole file (LF; keep the executable bit). Lines marked `# (unchanged)` keep their exact current text; the listing repeats them so the order is unambiguous.

```bash
#!/usr/bin/env bash
# PITR drill (v116 Phase 0): prove a restore lands on an exact second.
#
# Writes one mark before and one after a target second into a throwaway
# `pitr_drill` schema in production (outside schema.py; nothing reads it),
# restores that second into the scratch project deploy/db/docker-compose.drill.yml,
# and checks: the "before" mark is there, the "after" mark is not, and a known
# trade record and the whole signal_state table hash to what production held at
# the target. Appends to logs/pitr_drill.log; one VERDICT line per run.
# Runs ON the VM as root; re-runnable (V116-33 repeats it within 7 days of Phase 4).
#
# v265: runs monthly from cron (install_pitr_crons.sh, under the restic lock).
# drill_main is the left side of `| tee`, a subshell, so its EXIT trap lives
# inside it: on every path `cleanup` tears the scratch project down, prints
# the one VERDICT line (FAIL names the step), writes
# backups/status/pitr_drill.json and posts the verdict to OPS_ALERT_WEBHOOK_URL.
# PASS 0, FAIL 1; a failed status write or notice is a warning and never
# changes that. Test seam: DRILL_ROOT (default /opt/swing-bot).
set -euo pipefail
DRILL_ROOT="${DRILL_ROOT:-/opt/swing-bot}"
cd "$DRILL_ROOT"
LOG=logs/pitr_drill.log
DRILL="docker compose -p swingbot-drill -f deploy/db/docker-compose.drill.yml"
TRADE_SQL="SELECT coalesce(md5(doc::text || status), 'none') FROM trades ORDER BY trade_id LIMIT 1"
STATE_SQL="SELECT md5(coalesce(string_agg(key || doc::text, ',' ORDER BY key), '')) FROM signal_state"
STEP=start
TARGET=none
VERDICT_DONE=0
FAILED_CHECKS=""

psql_prod() { docker compose exec -T db psql -U swingbot -d swingbot -tA -v ON_ERROR_STOP=1 -c "$1" </dev/null; }
psql_drill() { $DRILL exec -T db psql -U swingbot -d swingbot -tA -v ON_ERROR_STOP=1 -c "$1" </dev/null; }

env_value() {   # KEY -> its value in .env, or nothing (grepped, never sourced)
  { grep "^$1=" .env 2>/dev/null || true; } | tail -n 1 | cut -d= -f2- | tr -d '\r'
}

notify() {      # text -> one ops webhook post, best-effort; never prints the URL
  local url
  url="$(env_value OPS_ALERT_WEBHOOK_URL)"
  if [ -z "$url" ]; then
    echo "pitr_drill: no ops notice (OPS_ALERT_WEBHOOK_URL unset)" >&2
    return 0
  fi
  curl -fsS -m 15 -o /dev/null -H 'Content-Type: application/json' \
    -d "{\"content\":\"$1\"}" "$url" >/dev/null 2>&1 \
    || echo "pitr_drill: WARNING ops notice not delivered" >&2
  return 0
}

fail_at() {     # step -> end the run as FAIL step=<step> (cleanup prints and records it)
  STEP="$1"
  exit 1
}

check() {       # name command... -> records name in FAILED_CHECKS when the command fails
  local name="$1"
  shift
  "$@" || FAILED_CHECKS="${FAILED_CHECKS:+$FAILED_CHECKS }$name"
}

drill_main() {
  exec 2>&1
  trap cleanup EXIT
  trap 'fail_at signal' INT TERM HUP
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) PITR drill ==="
  STEP=image
  SWING_BOT_DB_IMAGE="$(python3 scripts/ops/env_set.py --get SWING_BOT_DB_IMAGE)"
  [ -n "$SWING_BOT_DB_IMAGE" ] || fail_at image
  export SWING_BOT_DB_IMAGE
  echo "db image $SWING_BOT_DB_IMAGE"
  STEP=marks
  psql_prod "CREATE SCHEMA IF NOT EXISTS pitr_drill"                     # (unchanged)
  psql_prod "CREATE TABLE IF NOT EXISTS pitr_drill.marks (id bigserial PRIMARY KEY, note text NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp())"
  RUN="drill-$(date -u +%Y%m%dT%H%M%SZ)"
  psql_prod "INSERT INTO pitr_drill.marks (note) VALUES ('${RUN}-before')"
  sleep 2
  STEP=target
  TARGET="$(psql_prod "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') || '+00'")"
  # The scratch compose file requires DRILL_TARGET whenever it is parsed (run, up, exec, down).
  export DRILL_TARGET="$TARGET"
  TRADE_AT="$(psql_prod "$TRADE_SQL")"
  STATE_AT="$(psql_prod "$STATE_SQL")"
  sleep 2
  STEP=archive
  psql_prod "INSERT INTO pitr_drill.marks (note) VALUES ('${RUN}-after')"
  psql_prod "SELECT pg_switch_wal()" >/dev/null
  for _ in $(seq 1 60); do                                              # (unchanged loop)
    [ "$(psql_prod "SELECT last_archived_time > now() - interval '2 minutes' FROM pg_stat_archiver")" = "t" ] && break
    sleep 5
  done
  echo "target=$TARGET trade_md5=$TRADE_AT state_md5=$STATE_AT"
  STEP=restore
  $DRILL --profile restore down -v --remove-orphans >/dev/null 2>&1 || true
  $DRILL --profile restore run --rm --entrypoint sh restore \
    -c 'mkdir -p /var/lib/postgresql/18/docker && chmod 700 /var/lib/postgresql/18/docker'
  $DRILL --profile restore run --rm restore
  STEP=startup
  $DRILL up -d --wait db
  for _ in $(seq 1 60); do                                              # (unchanged loop)
    [ "$(psql_drill "SELECT NOT pg_is_in_recovery()")" = "t" ] && break
    sleep 5
  done
  STEP=checks
  BEFORE="$(psql_drill "SELECT count(*) FROM pitr_drill.marks WHERE note = '${RUN}-before'")"
  AFTER="$(psql_drill "SELECT count(*) FROM pitr_drill.marks WHERE note = '${RUN}-after'")"
  TRADE_R="$(psql_drill "$TRADE_SQL")"
  STATE_R="$(psql_drill "$STATE_SQL")"
  echo "restored: before_mark=$BEFORE after_mark=$AFTER trade_md5=$TRADE_R state_md5=$STATE_R"
  check before-mark [ "$BEFORE" = "1" ]
  check after-mark [ "$AFTER" = "0" ]
  check trade-hash [ "$TRADE_R" = "$TRADE_AT" ]
  check state-hash [ "$STATE_R" = "$STATE_AT" ]
  STEP=prune
  psql_prod "DELETE FROM pitr_drill.marks WHERE at < now() - interval '30 days'" >/dev/null
  [ -z "$FAILED_CHECKS" ] || fail_at checks
}

# Defined after drill_main on purpose: the first `$DRILL --profile restore down`
# in this file must follow `export DRILL_TARGET` (pinned by a test).
teardown() {    # -> 0 when the scratch project is down; the compose file needs both vars to parse
  export DRILL_TARGET="${DRILL_TARGET:-none}" SWING_BOT_DB_IMAGE="${SWING_BOT_DB_IMAGE:-none}"
  $DRILL --profile restore down -v --remove-orphans >/dev/null 2>&1
}

verdict_line() {  # words... -> the run's one VERDICT line (a second call prints nothing)
  [ "$VERDICT_DONE" = 0 ] || return 0
  VERDICT_DONE=1
  echo "VERDICT $(date -u +%F) target=$TARGET $*"
}

finish() {      # outcome detail notice -> status file and ops notice, both best-effort
  bash scripts/ops/write_status.sh pitr_drill "$1" "$2" \
    || echo "pitr_drill: WARNING status write failed" >&2
  notify "$3"
}

cleanup() {
  rc=$?
  set +e
  trap - INT TERM HUP
  torn=yes
  teardown || torn=no
  if [ "$rc" = 0 ] && [ "$torn" = no ]; then
    rc=1
    STEP=teardown
  fi
  if [ "$rc" = 0 ]; then
    verdict_line PASS
    finish ok "PASS target=$TARGET" "[swingbot ops] PITR drill PASSED: target $TARGET, all checks matched."
  else
    rc=1
    checks="${FAILED_CHECKS// /,}"
    verdict_line FAIL "step=$STEP"
    note="[swingbot ops] PITR drill FAILED at step $STEP${checks:+ (failed checks: $checks)}, target $TARGET. Log: logs/pitr_drill.log."
    [ "$torn" = yes ] || note="$note Scratch teardown FAILED: run docker compose -p swingbot-drill down -v on the VM."
    finish fail "FAIL step=$STEP${checks:+ checks=$checks}" "$note"
  fi
  exit "$rc"
}

# Cron appends stdout to the log itself (install_pitr_crons.sh); tee only when it does not.
if [ /dev/stdout -ef "$LOG" ]; then
  drill_main
else
  drill_main | tee -a "$LOG"
fi
```

Drop the `# (unchanged ...)` markers when writing the file. Notes: `rc=1` in the FAIL branch folds any odd status (a signal, a 127 from a missing tool) into the one FAIL code. `check` runs its command in an `||` context, so a false `[ ... ]` never trips `set -e`. The existing shape tests still find `-before')` < `TARGET="$(psql_prod` < `-after')`, `pg_switch_wal()`, `AFTER" = "0"`, `BEFORE" = "1"`, `VERDICT`, `logs/pitr_drill.log`, `down -v` and no `\r`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: PASS, `0 failed`. (Where no bash can see host paths the behavioural tests skip; the shape and compose tests still run.)

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/pitr_drill.sh tests/scripts/test_pitr_drill_shape.py
git commit -m "feat(v265): drill tears down on every exit, one VERDICT and status per run"
```

### Task V265-9b: Drill memory pre-check (`MemAvailable` ≥ 900 MB) and the 512 MB scratch limit

**Model:** sonnet — two additive edits to the script V265-9 restructured (a guard before the first production write, one more branch in `cleanup`) plus a one-line compose limit, all pinned by the tests below.

**Files:**
- Modify: `scripts/ops/pitr_drill.sh` (header comment, variables block, one new function, the start of `drill_main`, the start of `cleanup`)
- Modify: `deploy/db/docker-compose.drill.yml:19-32` (the `db` service gains `mem_limit`)
- Modify: `tests/scripts/test_pitr_drill_shape.py` (tests appended)

**Interfaces:**
- Consumes: V265-9's `drill_main`, `cleanup`, `finish`, `verdict_line`, `STEP`; test helpers `MEM_OK`, `run_bash`, `_drill_repo(tmp_path, meminfo=...)` (writes `stub/meminfo` unless `meminfo=None`), `_run_drill` (already passes `DRILL_MEMINFO`), `_verdicts`, `_status`, `_stub_log`. `write_status.sh` accepts `skipped-memory` for `pitr_drill` only (V265-1).
- Produces: function `mem_ok`; vars `DRILL_MEMINFO="${DRILL_MEMINFO:-/proc/meminfo}"`, `MIN_MEM_MB=900`, `AVAIL_MB`, `SKIP_MB`; step `memory`; VERDICT `... target=none SKIP memory avail_mb=<n>`, status `skipped-memory` / `SKIP memory avail_mb=<n>`. V265-7's watch judges `skipped-memory` on its `last_ok`.

Background for the implementer: the VM has 3.8 GB and runs production Postgres, the bot, the admin and the refresher; the scratch Postgres restored by the drill would compete with them. The spec caps it at `mem_limit: 512m` and skips the whole drill when `MemAvailable` (kB in `/proc/meminfo`) is under 900 MB, before anything touches production. A skip is exit 0 (cron should not call it an error) with outcome `skipped-memory`; the freshness watch reports it like a failure once 35 days pass without a pass. `mem_ok` runs in an `if` condition, so a failing `awk` inside it never trips `set -e`; an unreadable or missing value counts as 0 MB and skips. `cleanup` still tears down on a skip (harmless when nothing was started, and it clears a scratch project an earlier crashed run might have left).

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_pitr_drill_shape.py`:

```python
def test_scratch_db_is_capped_at_512_megabytes(drill):
    assert drill["services"]["db"]["mem_limit"] == "512m"

def test_the_memory_check_comes_before_any_production_write():
    src = SCRIPT.read_text(encoding="utf-8")
    body = src[src.index("drill_main() {"):]
    assert 'DRILL_MEMINFO="${DRILL_MEMINFO:-/proc/meminfo}"' in src and "MIN_MEM_MB=900" in src
    assert "MemAvailable" in src
    assert body.index("STEP=memory") < body.index("if ! mem_ok") < body.index("env_set.py")
    assert body.index("if ! mem_ok") < body.index("psql_prod")

@pytest.mark.parametrize("meminfo,avail", [
    ("MemTotal: 3900000 kB\nMemAvailable:  512000 kB\n", 500),
    ("MemTotal: 3900000 kB\nMemAvailable:  920576 kB\n", 899),
    ("MemTotal: 3900000 kB\n", 0),
    ("MemAvailable:  lots kB\n", 0),
    (None, 0),
])
def test_low_memory_skips_before_touching_production(run_bash, tmp_path, meminfo, avail):
    root, stub = _drill_repo(tmp_path, meminfo=meminfo)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 0, r.stdout + r.stderr
    verdicts = _verdicts(r)
    assert len(verdicts) == 1
    assert verdicts[0].endswith(f"target=none SKIP memory avail_mb={avail}")
    docker = _stub_log(stub, "docker.log")
    assert "pitr_drill" not in docker and "psql" not in docker   # no production SQL at all
    assert "down -v" in docker                                    # cleanup still tears down
    assert _status(root)["outcome"] == "skipped-memory"
    assert _status(root)["detail"] == f"SKIP memory avail_mb={avail}"
    assert f"PITR drill SKIPPED: only {avail} MB available (needs 900 MB)" in _stub_log(stub, "curl.log")

def test_memory_exactly_at_the_threshold_runs_the_drill(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path, meminfo="MemAvailable:  921600 kB\n")   # 900 MB
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _verdicts(r)[0].endswith("PASS")
    assert "MemAvailable 900 MB" in r.stdout

def test_a_skip_with_a_failed_status_write_still_exits_zero(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path, meminfo="MemAvailable:  1024 kB\n")
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    r = _run_drill(run_bash, root, stub, status_dir=blocker / "status")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pitr_drill: WARNING status write failed" in r.stdout + r.stderr
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: FAIL — no `mem_limit`, no `DRILL_MEMINFO` seam, and the low-memory runs go on to a PASS (rc 0 but a `PASS` VERDICT and production SQL in `docker.log`). V265-9's tests still pass.

- [ ] **Step 3: Add the memory limit**

In `deploy/db/docker-compose.drill.yml`, add to the `db` service directly under `command:`:

```yaml
  db:
    image: ${SWING_BOT_DB_IMAGE:?set SWING_BOT_DB_IMAGE to the production db image}
    command: ["postgres", "-c", "archive_mode=off"]
    # v265: the drill shares a 3.8 GB VM with production; pitr_drill.sh also
    # skips when MemAvailable is under 900 MB.
    mem_limit: 512m
```

- [ ] **Step 4: Add the pre-check to `scripts/ops/pitr_drill.sh`**

4a. In the header comment, replace the last two v265 lines

```bash
# PASS 0, FAIL 1; a failed status write or notice is a warning and never
# changes that. Test seam: DRILL_ROOT (default /opt/swing-bot).
```

with

```bash
# Under 900 MB MemAvailable it skips before touching production (SKIP,
# status skipped-memory, rc 0). PASS 0, SKIP 0, FAIL 1; a failed status
# write or notice is a warning and never changes that.
# Test seams: DRILL_ROOT (default /opt/swing-bot), DRILL_MEMINFO (/proc/meminfo).
```

4b. Directly under `DRILL_ROOT="${DRILL_ROOT:-/opt/swing-bot}"` add:

```bash
DRILL_MEMINFO="${DRILL_MEMINFO:-/proc/meminfo}"
MIN_MEM_MB=900
```

and directly under `FAILED_CHECKS=""` add:

```bash
SKIP_MB=""
AVAIL_MB=0
```

4c. Directly above `fail_at() {` add:

```bash
mem_ok() {      # -> 0 when MemAvailable >= MIN_MEM_MB; sets AVAIL_MB (unreadable counts as 0)
  local kb
  kb="$(awk '/^MemAvailable:/ {print $2}' "$DRILL_MEMINFO" 2>/dev/null | head -n 1)" || kb=""
  case "$kb" in ''|*[!0-9]*) kb=0 ;; esac
  AVAIL_MB=$((kb / 1024))
  [ "$AVAIL_MB" -ge "$MIN_MEM_MB" ]
}

```

4d. In `drill_main`, replace

```bash
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) PITR drill ==="
  STEP=image
```

with

```bash
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) PITR drill ==="
  STEP=memory
  if ! mem_ok; then
    SKIP_MB="$AVAIL_MB"
    echo "pitr_drill: MemAvailable is $AVAIL_MB MB, the drill needs $MIN_MEM_MB MB; skipping"
    exit 0
  fi
  STEP=image
```

and replace `  echo "db image $SWING_BOT_DB_IMAGE"` with

```bash
  echo "db image $SWING_BOT_DB_IMAGE, MemAvailable $AVAIL_MB MB"
```

4e. In `cleanup`, directly after `teardown || torn=no` add:

```bash
  if [ -n "$SKIP_MB" ]; then
    verdict_line SKIP memory "avail_mb=$SKIP_MB"
    finish skipped-memory "SKIP memory avail_mb=$SKIP_MB" \
      "[swingbot ops] PITR drill SKIPPED: only $SKIP_MB MB available (needs $MIN_MEM_MB MB). The backup watch flags it after 35 days without a pass."
    exit 0
  fi
```

`TARGET` is still `none` on this path, so the VERDICT reads `target=none SKIP memory avail_mb=<n>`, as the index's VERDICT grammar requires.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_write_status.py`
Expected: PASS, `0 failed` (confirms `skipped-memory` stays accepted for `pitr_drill`).

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/pitr_drill.sh deploy/db/docker-compose.drill.yml tests/scripts/test_pitr_drill_shape.py
git commit -m "feat(v265): drill skips under 900 MB MemAvailable; scratch Postgres capped at 512m"
```

### Task V265-10: Pure drill checks `drill_checks.py`: pinned counts, spot-file picker, single-blob hash

**Model:** sonnet — one new stdlib-only module of small pure functions and a thin CLI, unit-tested on fixtures; restic's tree and snapshot JSON shapes are given below.

**Files:**
- Create: `scripts/ops/drill_checks.py`
- Create: `tests/scripts/test_drill_checks.py`

**Interfaces:**
- Consumes: nothing from other tasks. Facts it encodes: `COUNT_SQL` (V265-11) returns one line `trades=<n> plans=<n> signal_state=<n>`; `find -printf '%T@ %p\n'` prints `<mtime_epoch> <path>`; `restic snapshots --json` prints a JSON list of `{"id", "time" (RFC 3339, nanoseconds, `Z` or offset), "tree", ...}`; `restic cat blob <tree id>` prints `{"nodes": [{"name", "type": "file"|"dir"|..., "content": [blob ids] (files), "subtree": id (dirs)}]}`.
- Produces: `COUNT_TABLES = ("trades", "plans", "signal_state")`; `parse_counts(text: str) -> dict[str, int]` (ValueError on anything else); `count_mismatches(prod: dict[str, int], restored: dict[str, int]) -> list[str]` (`"<table> prod=<n> restored=<n>"` per differing table); `pick_spot_file(lines: list[str], snapshot_epoch: float, margin_s: int = 60) -> str | None`; `single_blob_id(tree: dict, name: str) -> str | None`; `subtree_id(tree: dict, name: str) -> str | None`; `snapshot_epoch(stamp: str) -> float`; `latest_snapshot(snapshots: list) -> tuple[str, str, float] | None` (`(id, tree, epoch)`); `main(argv: list[str] | None = None) -> int`. CLI (`python3 scripts/ops/drill_checks.py <cmd>`): `counts --prod S --restored S` → prints `OK` exit 0, or the mismatches joined by `; ` exit 1, or `unparsable counts: <why>` exit 2; `pick --snapshot-epoch E` (stdin lines) → prints the path, exit 1 when none; `blob --name N` / `subtree --name N` (stdin tree JSON) → prints the id, exit 1 when none; `snapshot` (stdin snapshots JSON) → prints `<id> <tree> <epoch with 3 decimals>`, exit 1 when none. Output lines end in LF on every platform. V265-11 calls every subcommand.

Background for the implementer: the monthly drill (V265-9) gains two checks in V265-11, and everything in them that decides lives here so it is unit-tested without a VM. (1) Pinned row counts: production's counts of `trades`/`plans`/`signal_state` up to the target second must equal the restored database's. (2) A restic spot check: restore one `market_data` file from the latest snapshot and compare sha256s. The live file is a fair reference only if it has not changed since the snapshot, so `pick_spot_file` takes the most recently modified file whose mtime is at least `margin_s` before the snapshot time (ties broken by the larger path, so the choice is deterministic). If none qualifies, the drill compares the restored bytes with the snapshot's own recorded hash: restic splits files into chunks of at least 512 KiB, so a smaller file is one blob, and a blob's id is the sha256 of its plaintext; `single_blob_id` returns that id only when the file node has exactly one content blob, and `subtree_id` lets the shell walk the snapshot tree one directory at a time. Runs under the VM host's `python3`: stdlib only, Python 3.8-compatible (`from __future__ import annotations`, no `match`, no `str.removeprefix`; `datetime.fromisoformat` there takes neither `Z` nor nine fraction digits, hence `snapshot_epoch`'s normalising). The shell reads every output with `$(...)`, which keeps a Windows `\r`, so `main` reconfigures stdout to LF newlines. Keep each function under cyclomatic complexity 15 (`main` dispatches through a table).

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_drill_checks.py`:

```python
"""scripts/ops/drill_checks.py (v265): the pure parts of the monthly PITR
drill's pinned-count and restic spot checks."""
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HELPER = REPO / "scripts" / "ops" / "drill_checks.py"
sys.path.insert(0, str(HELPER.parent))
import drill_checks as dc  # noqa: E402

SNAP = datetime(2026, 12, 2, 4, 0, 0, tzinfo=timezone.utc).timestamp()
SHA = "a" * 64
TREE = {"nodes": [
    {"name": "AAPL.csv", "type": "file", "content": [SHA]},
    {"name": "big.parquet", "type": "file", "content": ["b" * 64, "c" * 64]},
    {"name": "empty.csv", "type": "file", "content": []},
    {"name": "daily", "type": "dir", "subtree": "d" * 64},
    {"name": "link", "type": "symlink"},
]}

def _cli(*args, stdin=""):
    return subprocess.run([sys.executable, str(HELPER), *args], input=stdin,
                          capture_output=True, text=True, timeout=30)

def test_parse_counts_reads_the_three_tables():
    assert dc.parse_counts("trades=3 plans=5 signal_state=7\n") == {
        "trades": 3, "plans": 5, "signal_state": 7}

@pytest.mark.parametrize("text", ["", "trades=3 plans=5", "trades=3 plans=5 signal_state=x",
                                  "trades=3 plans=5 signal_state=7 extra=1", "garbage",
                                  "trades=-1 plans=5 signal_state=7"])
def test_parse_counts_refuses_anything_else(text):
    with pytest.raises(ValueError):
        dc.parse_counts(text)

def test_count_mismatches_names_each_differing_table():
    prod = {"trades": 3, "plans": 5, "signal_state": 7}
    assert dc.count_mismatches(prod, dict(prod)) == []
    assert dc.count_mismatches(prod, {**prod, "plans": 4, "signal_state": 8}) == [
        "plans prod=5 restored=4", "signal_state prod=7 restored=8"]

def test_pick_takes_the_newest_file_older_than_the_snapshot_by_the_margin():
    lines = [f"{SNAP - 3600} /opt/swing-bot/market_data/daily/A.csv",
             f"{SNAP - 120} /opt/swing-bot/market_data/daily/B.csv",
             f"{SNAP - 30} /opt/swing-bot/market_data/hourly/C.parquet",   # inside the margin
             f"{SNAP + 600} /opt/swing-bot/market_data/hourly/D.parquet"]
    assert dc.pick_spot_file(lines, SNAP) == "/opt/swing-bot/market_data/daily/B.csv"

def test_pick_boundary_is_inclusive_and_ties_break_on_the_path():
    lines = [f"{SNAP - 60} /m/a.csv", f"{SNAP - 60} /m/b.csv"]
    assert dc.pick_spot_file(lines, SNAP) == "/m/b.csv"
    assert dc.pick_spot_file(lines, SNAP, margin_s=61) is None

def test_pick_keeps_spaces_in_paths_and_skips_junk():
    lines = ["", "not-a-number /m/x.csv", "123", f"{SNAP - 500} /m/with space.csv\r\n"]
    assert dc.pick_spot_file(lines, SNAP) == "/m/with space.csv"

def test_pick_returns_none_when_every_file_changed_since():
    assert dc.pick_spot_file([f"{SNAP + 1} /m/a.csv"], SNAP) is None
    assert dc.pick_spot_file([], SNAP) is None

def test_single_blob_id_only_for_a_one_blob_file():
    assert dc.single_blob_id(TREE, "AAPL.csv") == SHA
    assert dc.single_blob_id(TREE, "big.parquet") is None
    assert dc.single_blob_id(TREE, "empty.csv") is None
    assert dc.single_blob_id(TREE, "daily") is None          # a directory
    assert dc.single_blob_id(TREE, "missing.csv") is None
    assert dc.single_blob_id({}, "AAPL.csv") is None

def test_subtree_id_only_for_a_directory():
    assert dc.subtree_id(TREE, "daily") == "d" * 64
    assert dc.subtree_id(TREE, "AAPL.csv") is None
    assert dc.subtree_id({"nodes": None}, "daily") is None

@pytest.mark.parametrize("stamp", ["2026-12-02T04:00:00Z", "2026-12-02T04:00:00.000000000Z",
                                   "2026-12-02T05:00:00.5+01:00", "2026-12-02T04:00:00.123456789+00:00"])
def test_snapshot_epoch_reads_restic_times(stamp):
    assert abs(dc.snapshot_epoch(stamp) - SNAP) < 1

def test_latest_snapshot_picks_the_newest_valid_entry():
    snaps = [{"id": "old", "tree": "t1", "time": "2026-12-01T04:00:00Z"},
             {"id": "new", "tree": "t2", "time": "2026-12-02T04:00:00.5Z"},
             {"id": "bad", "tree": "t3", "time": "yesterday"},
             {"tree": "t4", "time": "2026-12-03T04:00:00Z"}]
    snap_id, tree, epoch = dc.latest_snapshot(snaps)
    assert (snap_id, tree) == ("new", "t2") and abs(epoch - SNAP - 0.5) < 0.01
    assert dc.latest_snapshot([]) is None and dc.latest_snapshot({"not": "a list"}) is None

def test_cli_counts_exit_codes():
    ok = _cli("counts", "--prod", "trades=1 plans=2 signal_state=3",
              "--restored", "trades=1 plans=2 signal_state=3")
    assert ok.returncode == 0 and ok.stdout == "OK\n"
    bad = _cli("counts", "--prod", "trades=1 plans=2 signal_state=3",
               "--restored", "trades=0 plans=2 signal_state=3")
    assert bad.returncode == 1 and bad.stdout == "trades prod=1 restored=0\n"
    junk = _cli("counts", "--prod", "", "--restored", "trades=1 plans=2 signal_state=3")
    assert junk.returncode == 2 and junk.stdout.startswith("unparsable counts:")

def test_cli_pick_blob_subtree_and_snapshot():
    pick = _cli("pick", "--snapshot-epoch", str(SNAP), stdin=f"{SNAP - 90} /m/a.csv\n")
    assert pick.returncode == 0 and pick.stdout == "/m/a.csv\n"
    assert _cli("pick", "--snapshot-epoch", str(SNAP), stdin="").returncode == 1
    blob = _cli("blob", "--name", "AAPL.csv", stdin=json.dumps(TREE))
    assert blob.returncode == 0 and blob.stdout == SHA + "\n"
    assert _cli("blob", "--name", "AAPL.csv", stdin="not json").returncode == 1
    sub = _cli("subtree", "--name", "daily", stdin=json.dumps(TREE))
    assert sub.returncode == 0 and sub.stdout == "d" * 64 + "\n"
    snap = _cli("snapshot", stdin=json.dumps([{"id": "s1", "tree": "t1",
                                               "time": "2026-12-02T04:00:00Z"}]))
    assert snap.returncode == 0 and snap.stdout == f"s1 t1 {SNAP:.3f}\n"
    assert _cli("snapshot", stdin="[]").returncode == 1

def test_stdlib_only():
    src = HELPER.read_text(encoding="utf-8")
    imports = {line.split()[1].split(".")[0] for line in src.splitlines()
               if line.startswith(("import ", "from "))}
    assert imports <= {"__future__", "argparse", "json", "re", "sys", "datetime"}
```

(`_cli` uses `text=True`, which on Windows would turn a `\r\n` into `\n`; the LF guarantee is exercised for real by V265-11's bash runs.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_drill_checks.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'drill_checks'` at collection.

- [ ] **Step 3: Write `scripts/ops/drill_checks.py`**

```python
"""Pure checks for the monthly PITR drill (v265, scripts/ops/pitr_drill.sh).

Pinned row counts: production's and the restore's counts of trades, plans
and signal_state up to the target second must agree. Restic spot check: pick
a live market_data file that predates the latest snapshot, or else find a
file the snapshot holds as one blob (restic chunks are at least 512 KiB, and
a blob id is the sha256 of its plaintext), so the restored bytes can be
compared with a hash the drill trusts.

Runs under the VM host's python3: stdlib only, Python 3.8-compatible.
CLI (stdout lines end in LF on every platform; the shell reads them):
  counts --prod S --restored S   OK / exit 0; mismatches / exit 1; unparsable / exit 2
  pick --snapshot-epoch E        stdin "<mtime_epoch> <path>" lines -> path, exit 1 when none
  blob --name N                  stdin restic tree JSON -> the file's single blob id
  subtree --name N               stdin restic tree JSON -> the directory's subtree id
  snapshot                       stdin `restic snapshots --json` -> "<id> <tree> <epoch>"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

COUNT_TABLES = ("trades", "plans", "signal_state")
_FRACTION = re.compile(r"\.(\d+)")

def parse_counts(text: str) -> dict[str, int]:
    """'trades=3 plans=5 signal_state=7' -> {'trades': 3, ...}; ValueError otherwise."""
    counts: dict[str, int] = {}
    for token in text.split():
        name, sep, value = token.partition("=")
        if not sep or name not in COUNT_TABLES or not value.isdigit() or name in counts:
            raise ValueError(f"bad count token {token!r}")
        counts[name] = int(value)
    if len(counts) != len(COUNT_TABLES):
        raise ValueError(f"expected {' '.join(COUNT_TABLES)}, got {text.strip()!r}")
    return counts

def count_mismatches(prod: dict[str, int], restored: dict[str, int]) -> list[str]:
    """One '<table> prod=<n> restored=<n>' per table whose counts differ."""
    return [f"{t} prod={prod.get(t)} restored={restored.get(t)}"
            for t in COUNT_TABLES if prod.get(t) != restored.get(t)]

def _mtime_and_path(line: str) -> tuple[float, str] | None:
    stamp, sep, path = line.rstrip("\r\n").partition(" ")
    if not sep or not path:
        return None
    try:
        return float(stamp), path
    except ValueError:
        return None

def pick_spot_file(lines: list[str], snapshot_epoch: float, margin_s: int = 60) -> str | None:
    """The most recently modified file whose mtime is at least margin_s before
    the snapshot (ties: the larger path), or None when every file changed since."""
    cutoff = snapshot_epoch - margin_s
    best = None
    for line in lines:
        item = _mtime_and_path(line)
        if item is not None and item[0] <= cutoff and (best is None or item > best):
            best = item
    return best[1] if best else None

def _node(tree: dict, name: str, kind: str) -> dict | None:
    nodes = tree.get("nodes") if isinstance(tree, dict) else None
    for node in nodes or []:
        if isinstance(node, dict) and node.get("name") == name and node.get("type") == kind:
            return node
    return None

def single_blob_id(tree: dict, name: str) -> str | None:
    """The content blob id of file `name` when restic stored it as exactly one blob."""
    node = _node(tree, name, "file")
    content = node.get("content") if node else None
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], str):
        return content[0]
    return None

def subtree_id(tree: dict, name: str) -> str | None:
    """The tree id of directory `name`, for walking a snapshot one level at a time."""
    node = _node(tree, name, "dir")
    sub = node.get("subtree") if node else None
    return sub if isinstance(sub, str) and sub else None

def snapshot_epoch(stamp: str) -> float:
    """restic's RFC 3339 time (up to nine fraction digits, Z or offset) -> epoch seconds."""
    text = stamp.strip().replace("Z", "+00:00")
    text = _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), text, count=1)
    return datetime.fromisoformat(text).timestamp()

def latest_snapshot(snapshots: list) -> tuple[str, str, float] | None:
    """(id, tree, epoch) of the newest well-formed snapshot entry, or None."""
    best = None
    for snap in snapshots if isinstance(snapshots, list) else []:
        try:
            item = (snapshot_epoch(snap["time"]), str(snap["id"]), str(snap["tree"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if best is None or item[0] > best[0]:
            best = item
    return (best[1], best[2], best[0]) if best else None

def _emit(value: str | None) -> int:
    if value is None:
        return 1
    print(value)
    return 0

def _stdin_json():
    try:
        return json.loads(sys.stdin.read())
    except ValueError:
        return None

def _cmd_counts(args) -> int:
    try:
        prod, restored = parse_counts(args.prod), parse_counts(args.restored)
    except ValueError as exc:
        print(f"unparsable counts: {exc}")
        return 2
    bad = count_mismatches(prod, restored)
    print("; ".join(bad) if bad else "OK")
    return 1 if bad else 0

def _cmd_pick(args) -> int:
    return _emit(pick_spot_file(sys.stdin.read().splitlines(), args.snapshot_epoch))

def _cmd_blob(args) -> int:
    return _emit(single_blob_id(_stdin_json() or {}, args.name))

def _cmd_subtree(args) -> int:
    return _emit(subtree_id(_stdin_json() or {}, args.name))

def _cmd_snapshot(args) -> int:
    found = latest_snapshot(_stdin_json())
    return _emit(None if found is None else f"{found[0]} {found[1]} {found[2]:.3f}")

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="pure checks for pitr_drill.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    counts = sub.add_parser("counts")
    counts.add_argument("--prod", required=True)
    counts.add_argument("--restored", required=True)
    sub.add_parser("pick").add_argument("--snapshot-epoch", type=float, required=True)
    sub.add_parser("blob").add_argument("--name", required=True)
    sub.add_parser("subtree").add_argument("--name", required=True)
    sub.add_parser("snapshot")
    return parser

COMMANDS = {"counts": _cmd_counts, "pick": _cmd_pick, "blob": _cmd_blob,
            "subtree": _cmd_subtree, "snapshot": _cmd_snapshot}

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(newline="\n")
    args = _parser().parse_args(argv)
    return COMMANDS[args.cmd](args)

if __name__ == "__main__":
    sys.exit(main())
```

Notes: `required=True` on `add_subparsers` is Python 3.7+. `"trades=-1"` fails `isdigit()`, so negative counts are refused. The file needs no executable bit (V265-11 runs it as `python3 scripts/ops/drill_checks.py ...`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_drill_checks.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (every function here is well under 15).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/drill_checks.py tests/scripts/test_drill_checks.py
git commit -m "feat(v265): drill_checks.py -- pinned counts, restic spot-file picker, single-blob hash"
```

### Task V265-11: Drill wires pinned counts, restic spot check and verdict notices

**Model:** sonnet — additive shell functions in the script V265-9 restructured, calling V265-10's tested CLI; the restic tree walk and the `set -e`-free `check` context are spelled out below.

**Files:**
- Modify: `scripts/ops/pitr_drill.sh` (header comment, new functions above `drill_main`, three insertions inside `drill_main`, one line in `finish`)
- Modify: `tests/scripts/test_pitr_drill_shape.py` (a `STUBS` extension, `_drill_repo` replaced, a seeding helper and tests appended)

**Interfaces:**
- Consumes: V265-9/9b's `drill_main`, `check`, `finish`, `STEP`, `FAILED_CHECKS`, `TARGET`, `psql_prod`, `psql_drill`; V265-10's CLI `python3 scripts/ops/drill_checks.py counts|pick|blob|subtree|snapshot` (exit codes and LF output as listed there); test helpers `STUBS`, `MEM_OK`, `HOOK`, `TARGET`, `run_bash`, `_run_drill`, `_verdicts`, `_status`, `_stub_log`. The V265-9 docker stub already answers `COUNT_SQL` (`'trades='` in the SQL; `DRILL_COUNTS_RESTORED` overrides the restored side). Optional `scripts/ops/emit_event.py` (v261 V261-14, unmerged: guarded by its existence).
- Produces: `COUNT_SQL` (set right after `TARGET`; returns `trades=<n> plans=<n> signal_state=<n>`), `COUNTS_AT`, `COUNTS_R`; functions `counts_match`, `restic_spot_check`, `spot_recorded <tree>`, `recorded_blob <tree> <abs path>`, `drill_event <outcome>`; vars `SPOT_FILE`, `SPOT_WANT`; steps and check names `counts`, `restic-spot`; log lines `counts: prod=<...> restored=<...>`, `restic-spot: mode=live|recorded snapshot=<id> file=<rel path> want=<sha> got=<sha>`; test seam `DRILL_WEEKDAY`. V265-13 documents the checks; V265-14 reads them in the first drill's log.

Background for the implementer: the spec adds two checks to the drill. (1) Pinned row counts: rows committed later in the target second would make a plain count differ, so each count is pinned to the target: `trades.opened_at` (the table has no `created_at`), `plans.created_at`, `signal_state.updated_at` (its only timestamp; see the index `## Handoff`). Production's counts are taken right after `TARGET`, beside `TRADE_AT`/`STATE_AT`; the restore's after it is up. (2) A restic spot check: restore one `market_data` file from the latest snapshot and compare sha256s: live mode uses a file whose mtime predates the snapshot by 60 s (`drill_checks.py pick`); recorded mode, when every file changed since, walks the snapshot's tree with `restic cat blob` to a file the snapshot holds as one blob and compares with that blob id. Both run through `check`, i.e. in an `||` context where `set -e` is off, so every step inside them handles its own failure and returns 1. The restic repo and password come exactly as `restic_hourly.sh` sets them (`$PWD/backups/restic`, `env_set.py --get RESTIC_PASSWORD`); the cron runs the drill under the restic lock, so no hourly snapshot runs meanwhile. Notices already name failed checks (V265-9's `cleanup`), so `counts` and `restic-spot` show up in them unchanged; this task adds the weekday-only `backup.job job=drill` event inside `finish`. Define the new functions above `drill_main` (none contains `$DRILL --profile restore down`, so the export-order test stays green).

- [ ] **Step 1: Write the failing tests**

In `tests/scripts/test_pitr_drill_shape.py`, add `import hashlib` to the imports. Directly below the `STUBS = r'''...'''` block add:

```python
# restic as a bash function (V265-11): `snapshots` serves stub/snapshots.json,
# `dump` serves stub/snap/market_data/<rel>, `cat blob dN` walks the drill's
# own $PWD one directory per level, then serves stub/leaf.json.
STUBS += r'''
restic() {
  printf '%s\n' "$*" >> "$STUB/restic.log"
  case "$1" in
    snapshots) cat "$STUB/snapshots.json" ;;
    dump) cat "$STUB/snap/market_data/${3#*/market_data/}" ;;
    cat) restic_tree "$3" ;;
    *) return 1 ;;
  esac
}
restic_tree() {
  local n="${1#d}" parts
  IFS=/ read -r -a parts <<< "${PWD#/}/market_data/daily"
  if [ "$n" -lt "${#parts[@]}" ]; then
    printf '{"nodes":[{"name":"%s","type":"dir","subtree":"d%s"}]}\n' "${parts[$n]}" "$((n + 1))"
  else
    cat "$STUB/leaf.json"
  fi
}
export -f restic restic_tree
'''
LIVE = b"date,close\n2026-12-01,10\n"
OLDER = b"date,close\n2026-11-30,9\n"
FAKE_EMIT = ("import pathlib, sys\n"
             "with pathlib.Path(__file__).with_name('events.log').open('a', encoding='utf-8') as fh:\n"
             "    fh.write(' '.join(sys.argv[1:]) + chr(10))\n")
```

Replace `_drill_repo` (from V265-9) with:

```python
def _drill_repo(tmp_path, meminfo=MEM_OK, **seed):
    root, stub = tmp_path / "repo", tmp_path / "stub"
    ops = root / "scripts" / "ops"
    ops.mkdir(parents=True)
    for name in ("pitr_drill.sh", "write_status.sh", "drill_checks.py"):
        (ops / name).write_bytes((OPS / name).read_bytes())
    (root / "logs").mkdir()
    (root / ".env").write_text(f"OPS_ALERT_WEBHOOK_URL={HOOK}\n", encoding="utf-8", newline="\n")
    stub.mkdir()
    (stub / "stubs.sh").write_text(STUBS, encoding="utf-8", newline="\n")
    if meminfo is not None:
        (stub / "meminfo").write_text(meminfo, encoding="utf-8", newline="\n")
    _seed_restic(root, stub, **seed)
    return root, stub

def _seed_restic(root, stub, snap_time="2030-01-01T00:00:00Z", snapped=LIVE, recorded=None):
    """One live file market_data/daily/A.csv; the snapshot holds `snapped` and
    records `recorded` (default: snapped's sha256) as its single blob id. The
    default snapshot time lies after every live mtime, so live mode applies."""
    (root / "market_data" / "daily").mkdir(parents=True)
    (root / "market_data" / "daily" / "A.csv").write_bytes(LIVE)
    (stub / "snap" / "market_data" / "daily").mkdir(parents=True)
    (stub / "snap" / "market_data" / "daily" / "A.csv").write_bytes(snapped)
    snaps = [{"id": "snap1", "tree": "d0", "time": snap_time}]
    (stub / "snapshots.json").write_text(json.dumps(snaps), encoding="utf-8", newline="\n")
    blob = recorded or hashlib.sha256(snapped).hexdigest()
    leaf = {"nodes": [{"name": "A.csv", "type": "file", "content": [blob]}]}
    (stub / "leaf.json").write_text(json.dumps(leaf), encoding="utf-8", newline="\n")
```

Append:

```python
def test_counts_are_captured_beside_the_target_hashes():
    src = SCRIPT.read_text(encoding="utf-8")
    target, state_at = src.index('TARGET="$(psql_prod'), src.index('STATE_AT="$(psql_prod')
    counts_at, after = src.index('COUNTS_AT="$(psql_prod "$COUNT_SQL")"'), src.index("-after')")
    assert target < state_at < counts_at < after
    assert src.index('COUNTS_R="$(psql_drill "$COUNT_SQL")"') > after
    for pinned in ("FROM trades WHERE opened_at <= '$TARGET'",
                   "FROM plans WHERE created_at <= '$TARGET'",
                   "FROM signal_state WHERE updated_at <= '$TARGET'"):
        assert pinned in src
    assert "check counts counts_match" in src and "check restic-spot restic_spot_check" in src

def test_a_clean_run_checks_counts_and_a_live_spot_file(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "counts: prod=trades=3 plans=5 signal_state=7" in r.stdout
    spot = next(line for line in r.stdout.splitlines() if line.startswith("restic-spot:"))
    assert "mode=live" in spot and "file=market_data/daily/A.csv" in spot
    assert f"want={hashlib.sha256(LIVE).hexdigest()}" in spot
    assert "snapshots --json --latest 1 --host swing-bot --tag market_data" in _stub_log(stub, "restic.log")

def test_a_count_mismatch_fails_the_counts_check(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_COUNTS_RESTORED="trades=2 plans=5 signal_state=7")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "trades prod=3 restored=2" in r.stdout
    assert _verdicts(r)[0].endswith("FAIL step=checks")
    assert _status(root)["detail"] == "FAIL step=checks checks=counts"
    assert "(failed checks: counts)" in _stub_log(stub, "curl.log")

def test_a_live_spot_mismatch_fails_the_restic_check(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path, snapped=OLDER)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 1, r.stdout + r.stderr
    assert _status(root)["detail"] == "FAIL step=checks checks=restic-spot"

def test_recorded_mode_compares_with_the_snapshot_blob_id(run_bash, tmp_path):
    # every live file is newer than the snapshot: the restore must match the
    # snapshot's own recorded hash, not the (changed) live file.
    root, stub = _drill_repo(tmp_path, snap_time="2000-01-01T00:00:00.123456789Z", snapped=OLDER)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 0, r.stdout + r.stderr
    spot = next(line for line in r.stdout.splitlines() if line.startswith("restic-spot:"))
    assert "mode=recorded" in spot and f"got={hashlib.sha256(OLDER).hexdigest()}" in spot

def test_recorded_mode_with_a_wrong_blob_id_fails(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path, snap_time="2000-01-01T00:00:00Z", snapped=OLDER,
                             recorded="0" * 64)
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 1, r.stdout + r.stderr
    assert _status(root)["detail"] == "FAIL step=checks checks=restic-spot"

def test_no_snapshot_fails_the_restic_check(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    (stub / "snapshots.json").write_text("[]", encoding="utf-8")
    r = _run_drill(run_bash, root, stub)
    assert r.returncode == 1 and "restic-spot: no market_data snapshot" in r.stdout

@pytest.mark.parametrize("meminfo,extra,outcome", [
    (MEM_OK, {}, "ok"),
    (MEM_OK, {"DRILL_AFTER": "1"}, "fail"),
    ("MemAvailable:  1024 kB\n", {}, "skipped-memory"),
])
def test_a_weekday_run_emits_one_backup_job_event(run_bash, tmp_path, meminfo, extra, outcome):
    root, stub = _drill_repo(tmp_path, meminfo=meminfo)
    (root / "scripts" / "ops" / "emit_event.py").write_text(FAKE_EMIT, encoding="utf-8")
    _run_drill(run_bash, root, stub, DRILL_WEEKDAY="3", **extra)
    events = (root / "scripts" / "ops" / "events.log").read_text(encoding="utf-8").splitlines()
    assert len(events) == 1
    assert events[0].startswith("backup.job --container host job=drill duration_s=")
    assert events[0].endswith(f" outcome={outcome}")

def test_no_event_on_a_weekend_or_without_emit_event(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    (root / "scripts" / "ops" / "emit_event.py").write_text(FAKE_EMIT, encoding="utf-8")
    assert _run_drill(run_bash, root, stub, DRILL_WEEKDAY="6").returncode == 0
    assert not (root / "scripts" / "ops" / "events.log").exists()
    bare_root, bare_stub = _drill_repo(tmp_path / "bare")
    assert _run_drill(run_bash, bare_root, bare_stub, DRILL_WEEKDAY="2").returncode == 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: FAIL — the shape test finds no `COUNTS_AT`, the new behavioural tests find no `counts:`/`restic-spot:` lines, no `checks=counts`, no `events.log`. V265-9/9b's tests still pass (the copied `drill_checks.py` and the seeded files are unused so far).

- [ ] **Step 3: Wire the checks into `scripts/ops/pitr_drill.sh`**

3a. In the header comment, directly after the line `# the target. Appends to logs/pitr_drill.log; one VERDICT line per run.`, insert:

```bash
# v265 adds: trades/plans/signal_state row counts pinned to the target second
# (opened_at / created_at / updated_at <= target), taken on production right
# after the target and on the restore; and a restic spot check restoring one
# market_data file from the latest snapshot (scripts/ops/drill_checks.py).
```

3b. Directly above `drill_main() {` add:

```bash
counts_match() {  # -> 0 when production's and the restore's pinned counts agree; prints the comparison
  python3 scripts/ops/drill_checks.py counts --prod "$COUNTS_AT" --restored "$COUNTS_R"
}

recorded_blob() {  # tree_id abs_path -> prints the snapshot's single blob id for that file
  local id="$1" rel="${2#/}" part parts
  IFS=/ read -r -a parts <<< "${rel%/*}"
  for part in "${parts[@]}"; do
    id="$(restic cat blob "$id" | python3 scripts/ops/drill_checks.py subtree --name "$part")" || return 1
  done
  restic cat blob "$id" | python3 scripts/ops/drill_checks.py blob --name "${rel##*/}"
}

spot_recorded() {  # tree_id -> SPOT_FILE/SPOT_WANT from the first small live file the snapshot holds as one blob
  local f
  while IFS= read -r f; do
    if SPOT_WANT="$(recorded_blob "$1" "$f")"; then
      SPOT_FILE="$f"
      return 0
    fi
  done < <(find "$PWD/market_data" -type f -size -512k | LC_ALL=C sort | head -n 5)
  return 1
}

# Runs inside `check` (set -e is off there): every step handles its own failure.
restic_spot_check() {  # -> 0 when one market_data file restores from the latest snapshot byte-exact
  local snap id tree epoch got mode=live
  RESTIC_PASSWORD="$(python3 scripts/ops/env_set.py --get RESTIC_PASSWORD)" || RESTIC_PASSWORD=""
  if [ -z "$RESTIC_PASSWORD" ]; then
    echo "restic-spot: RESTIC_PASSWORD is not set in .env"
    return 1
  fi
  export RESTIC_PASSWORD
  export RESTIC_REPOSITORY="$PWD/backups/restic"
  snap="$(restic snapshots --json --latest 1 --host swing-bot --tag market_data \
    | python3 scripts/ops/drill_checks.py snapshot)" \
    || { echo "restic-spot: no market_data snapshot"; return 1; }
  read -r id tree epoch <<< "$snap"
  SPOT_FILE="$(find "$PWD/market_data" -type f -printf '%T@ %p\n' \
    | python3 scripts/ops/drill_checks.py pick --snapshot-epoch "$epoch")" || SPOT_FILE=""
  if [ -n "$SPOT_FILE" ]; then
    SPOT_WANT="$(sha256sum < "$SPOT_FILE" | cut -d' ' -f1)"
  else
    mode=recorded
    spot_recorded "$tree" \
      || { echo "restic-spot: no single-blob market_data file found in snapshot $id"; return 1; }
  fi
  got="$(restic dump "$id" "$SPOT_FILE" | sha256sum | cut -d' ' -f1)" || got="dump-failed"
  echo "restic-spot: mode=$mode snapshot=$id file=${SPOT_FILE#"$PWD"/} want=$SPOT_WANT got=$got"
  [ -n "$SPOT_WANT" ] && [ "$got" = "$SPOT_WANT" ]
}

drill_event() {   # outcome -> one best-effort v261 backup.job event, weekdays only
  [ -f scripts/ops/emit_event.py ] || return 0
  [ "${DRILL_WEEKDAY:-$(date -u +%u)}" -le 5 ] 2>/dev/null || return 0
  python3 scripts/ops/emit_event.py backup.job --container host job=drill \
    "duration_s=$SECONDS" "outcome=$1" >/dev/null 2>&1 || true
}

```

3c. In `drill_main`, directly after `  STATE_AT="$(psql_prod "$STATE_SQL")"` insert:

```bash
  # Pinned to the target second: rows committed later in that second never count (v265).
  COUNT_SQL="SELECT 'trades=' || (SELECT count(*) FROM trades WHERE opened_at <= '$TARGET') || ' plans=' || (SELECT count(*) FROM plans WHERE created_at <= '$TARGET') || ' signal_state=' || (SELECT count(*) FROM signal_state WHERE updated_at <= '$TARGET')"
  COUNTS_AT="$(psql_prod "$COUNT_SQL")"
```

3d. In `drill_main`, directly after `  check state-hash [ "$STATE_R" = "$STATE_AT" ]` (and before `  STEP=prune`) insert:

```bash
  STEP=counts
  COUNTS_R="$(psql_drill "$COUNT_SQL")"
  echo "counts: prod=$COUNTS_AT restored=$COUNTS_R"
  check counts counts_match
  STEP=restic-spot
  check restic-spot restic_spot_check
```

3e. In `finish`, after the `notify "$3"` line add:

```bash
  drill_event "$1"
```

(`$1` is the status outcome: `ok`, `fail` or `skipped-memory`.)

Notes: a `psql_drill` failure for `COUNTS_R` is a real error (the scratch database stopped answering), so it stays under `set -e` and ends the run as `FAIL step=counts`. The `restic dump` path is the snapshot's absolute path (`$PWD/market_data/...` is what `restic_hourly.sh` backs up), so live and snapshot paths match on the VM. `find -printf` and `sha256sum` are GNU tools present on the VM and in Git Bash.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_drill_shape.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_drill_checks.py`
Expected: PASS, `0 failed` (unchanged helper).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/pitr_drill.sh tests/scripts/test_pitr_drill_shape.py
git commit -m "feat(v265): drill checks pinned row counts and a restic spot file, emits its backup.job event"
```

