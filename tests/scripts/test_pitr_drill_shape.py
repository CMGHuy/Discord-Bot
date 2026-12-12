"""The PITR drill (spec § Proof). It runs only on the VM; this pins what
keeps it from harming production and what makes it a real proof."""
import json
import os
import pathlib
import subprocess
import sys

import pytest

from tests.scripts.conftest import _working_bash

yaml = pytest.importorskip("yaml")
REPO = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = REPO / "deploy" / "db" / "docker-compose.drill.yml"
SCRIPT = REPO / "scripts" / "ops" / "pitr_drill.sh"


@pytest.fixture(scope="module")
def drill():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_scratch_project_never_archives_into_production(drill):
    db = drill["services"]["db"]
    assert "archive_mode=off" in db["command"]
    for service in drill["services"].values():
        assert "/opt/swing-bot/backups/pitr:/var/lib/pgbackrest:ro" in service["volumes"]
        assert not any(v.startswith("pgdata:") for v in service["volumes"])


def test_scratch_project_has_its_own_name_port_and_volume(drill):
    assert drill["name"] == "swingbot-drill"
    assert drill["services"]["db"]["ports"] == ["127.0.0.1:55433:5432"]
    assert "drill_pgdata" in drill["volumes"]


def test_the_restore_targets_a_time_and_promotes(drill):
    command = " ".join(drill["services"]["restore"]["command"])
    assert "--type=time" in command and "--target-action=promote" in command


def test_the_drill_brackets_the_target_with_two_marks_and_checks_both():
    src = SCRIPT.read_text(encoding="utf-8")
    before, target, after = (src.index("-before')"), src.index("TARGET=\"$(psql_prod"),
                             src.index("-after')"))
    assert before < target < after
    assert "pg_switch_wal()" in src
    assert 'AFTER" = "0"' in src and 'BEFORE" = "1"' in src
    assert "VERDICT" in src and "logs/pitr_drill.log" in src
    assert "down -v" in src
    assert b"\r" not in SCRIPT.read_bytes()


def test_drill_target_is_exported_before_any_compose_call_on_the_scratch_project():
    # The compose file requires DRILL_TARGET at parse time, so every `$DRILL ...`
    # call (down, run, up, exec) needs it in the environment, not only `run restore`.
    src = SCRIPT.read_text(encoding="utf-8")
    export = src.index('export DRILL_TARGET="$TARGET"')
    first_use = src.index("$DRILL --profile restore down")
    assert src.index('TARGET="$(psql_prod') < export < first_use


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
  case "$*" in *"${DRILL_SIGNAL_ON:-@never@}"*) ctrl_c ;; esac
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
# A terminal Ctrl-C (or a TERM to the group): DRILL_SIGNAL (default INT) to the
# log's tee (a child of the script, $$) and to the drill body itself, then wait
# up to 2s for tee to go if it is going to.
ctrl_c() {
  local f pid comm state ppid tee="" i
  for f in /proc/[0-9]*/stat; do
    read -r pid comm state ppid _ < "$f" 2>/dev/null || continue
    if [ "$ppid" = "$$" ] && [ "$comm" = "(tee)" ]; then tee="$pid"; fi
  done
  [ -n "$tee" ] && kill -"${DRILL_SIGNAL:-INT}" "$tee"
  for i in $(seq 1 20); do
    { [ -n "$tee" ] && [ -e "/proc/$tee/stat" ]; } || break
    command sleep 0.1
  done
  printf 'tee=%s\n' "${tee:-none}" >> "$STUB/ctrl_c.log"
  kill -"${DRILL_SIGNAL:-INT}" "$BASHPID"
}
export -f docker python3 curl sleep ctrl_c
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


def test_an_empty_db_image_fails_at_step_image_and_still_tears_down(run_bash, tmp_path):
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_ENV_VALUE="")
    assert r.returncode == 1, r.stdout + r.stderr
    verdicts = _verdicts(r)
    assert len(verdicts) == 1 and verdicts[0].endswith("target=none FAIL step=image")
    assert "down -v" in _last_docker(stub)
    assert _status(root)["detail"] == "FAIL step=image"


@pytest.mark.parametrize("sig", ["INT", "TERM"])
def test_a_signal_mid_run_still_tears_down_and_records_one_verdict(run_bash, tmp_path, sig):
    # The signal reaches tee too, and lands inside a `>/dev/null` call; the
    # verdict, status file and notice must survive both.
    root, stub = _drill_repo(tmp_path)
    r = _run_drill(run_bash, root, stub, DRILL_SIGNAL_ON="pg_switch_wal", DRILL_SIGNAL=sig)
    assert _stub_log(stub, "ctrl_c.log").strip() != "tee=none", "tee not found"
    assert r.returncode == 1, r.stdout + r.stderr
    assert "down -v" in _last_docker(stub)
    assert _status(root)["detail"] == "FAIL step=signal"
    assert "PITR drill FAILED at step signal" in _stub_log(stub, "curl.log")
    verdicts = _verdicts(r)
    assert len(verdicts) == 1 and verdicts[0].endswith("FAIL step=signal")
    log = (root / "logs" / "pitr_drill.log").read_text(encoding="utf-8")
    assert log.count("VERDICT ") == 1


def test_cleanup_survives_a_dead_tee():
    src = SCRIPT.read_text(encoding="utf-8")
    cleanup = src[src.index("cleanup() {"):]
    assert cleanup.index("exec 1>&3 2>&1") < cleanup.index("verdict_line")
    assert cleanup.index("trap '' PIPE") < cleanup.index("verdict_line")
    body = src[src.index("drill_main() {"):]
    assert body.index("exec 3>&1") < body.index("trap cleanup EXIT")
    assert "(trap '' INT TERM HUP; exec tee -a \"$LOG\")" in src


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
