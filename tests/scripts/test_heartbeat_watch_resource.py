"""v264: the resource step in heartbeat_watch.sh (spec "80 % warning, from the host").

Same harness as test_heartbeat_watch.py: bash with `docker`, `df`, `python3`
and `curl` as exported functions (a stub file is not executable on Windows).
The tmp ROOT carries a copy of scripts/ops/resource_watch.py, which is what
switches the step on. Skipped where no bash can see the repo, the tmp dir and
this Python.
"""
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import time

import pytest

from tests.scripts.test_heartbeat_watch import SCRIPT, URL, _env, _working_bash

HELPER = SCRIPT.parent / "resource_watch.py"
PYEXE = pathlib.Path(sys.executable)
_TEXT = SCRIPT.read_text(encoding="utf-8")

# `docker` answers `docker stats` from $STUB/stats, the monitor query with
# `absent` (silent) and the heartbeat query with a healthy 30 s; `df` prints
# $STUB/df; `python3` is this interpreter; `curl` records its arguments.
_STUBS = (
    'docker() { case "$*" in '
    '*stats*) cat "$STUB/stats" 2>/dev/null || true ;; '
    '*monitor*) echo absent ;; '
    '*) echo 30 ;; esac; }; '
    'df() { cat "$STUB/df"; }; '
    'python3() { "$PYEXE" "$@"; }; '
    'curl() { printf "%s\\n" "$*" >> "$STUB/curl.log"; '
    'return "$(cat "$STUB/curl_rc" 2>/dev/null || echo 0)"; }; '
    "export -f docker df python3 curl; "
)


# --- shape (always runs) -----------------------------------------------------

def test_state_file_and_helper_are_script_constants():
    assert 'RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"' in _TEXT
    assert 'RESOURCE_HELPER="$ROOT/scripts/ops/resource_watch.py"' in _TEXT
    assert 'HOUSEKEEPING_STATUS="$ROOT/logs/housekeeping_status.json"' in _TEXT


def test_the_step_reads_every_container_and_has_no_session_gate():
    assert "docker stats --no-stream --format '{{.Name}}|{{.MemPerc}}'" in _TEXT
    assert "df -P \"$ROOT\"" in _TEXT
    assert "in_session" not in _TEXT and "market_open" not in _TEXT.split("\nresource_check() {", 1)[1]


def test_the_step_runs_last_on_live_runs_only_and_the_script_still_exits_0():
    tail = _TEXT.rsplit("monitor_check || record", 1)[1]
    assert 'if [ "$DRY_RUN" = 0 ]; then\n  resource_check ||' in tail
    assert _TEXT.rstrip().endswith("exit 0")
    assert "sed -i" not in _TEXT and b"\r" not in SCRIPT.read_bytes()


# --- behaviour (needs bash) --------------------------------------------------

@pytest.fixture
def bash(tmp_path):
    found = _working_bash(SCRIPT, tmp_path, PYEXE)
    if found is None:
        pytest.skip("no bash that can see the repo, the tmp dir and this python")
    return found


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "logs").mkdir(parents=True)
    (r / "scripts" / "ops").mkdir(parents=True)
    shutil.copy(HELPER, r / "scripts" / "ops" / "resource_watch.py")
    (r / "logs" / "housekeeping_status.json").write_text("{}", encoding="utf-8")
    (tmp_path / "stub").mkdir()
    _env(r, SCAN_INTERVAL_MINUTES="5", OPS_ALERT_WEBHOOK_URL=URL)
    return r


def _run(bash, root, *args, stats="", disk=40, curl_rc=0):
    stub = root.parent / "stub"
    (stub / "stats").write_text(stats, encoding="utf-8", newline="\n")
    (stub / "df").write_text("Filesystem 1024-blocks Used Available Capacity Mounted on\n"
                             f"/dev/sda1 100 {disk} {100 - disk} {disk}% /\n",
                             encoding="utf-8", newline="\n")
    (stub / "curl_rc").write_text(str(curl_rc), encoding="utf-8")
    env = {**os.environ, "HEARTBEAT_WATCH_ROOT": root.as_posix(), "STUB": stub.as_posix(),
           "PYEXE": PYEXE.as_posix()}
    cmd = _STUBS + "bash " + " ".join(shlex.quote(a) for a in (SCRIPT.as_posix(), *args))
    return subprocess.run([bash, "-c", cmd], env=env, capture_output=True, text=True, timeout=120)


def _posts(root):
    log = root.parent / "stub" / "curl.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _resource_lines(root):
    log = (root / "logs" / "heartbeat_watch.log").read_text(encoding="utf-8")
    return [line for line in log.splitlines() if " resource " in line]


def _state(root):
    path = root / "logs" / "resource_watch.state"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_a_quiet_run_posts_nothing_logs_nothing_and_commits(bash, root):
    r = _run(bash, root, stats="swing-bot|50.00%\nswing-db|20.1%\n")
    assert r.returncode == 0, r.stderr
    assert _posts(root) == [] and _resource_lines(root) == []
    assert _state(root) == {"disk": "ok", "housekeeping": "ok", "swing-bot": "ok", "swing-db": "ok"}


def test_one_notice_per_rise_a_silent_reset_and_a_second_rise(bash, root):
    _run(bash, root, stats="swing-bot|85%\n")
    posts = _posts(root)
    assert len(posts) == 1 and "Resource WARNING" in posts[0]
    assert "swing-bot 85.0% of limit" in posts[0]
    assert _state(root)["swing-bot"] == "high"
    assert re.search(r" resource notices=1 action=alert delivered=yes$", _resource_lines(root)[-1])

    _run(bash, root, stats="swing-bot|86%\n")
    assert len(_posts(root)) == 1

    _run(bash, root, stats="swing-bot|69%\n")
    assert len(_posts(root)) == 1
    assert _resource_lines(root)[-1].endswith(" resource change target=swing-bot from=high to=ok")

    _run(bash, root, stats="swing-bot|81%\n")
    assert len(_posts(root)) == 2


def test_all_of_a_runs_notices_go_out_as_one_post(bash, root):
    _run(bash, root, stats="swing-bot|85%\nswing-bot-admin|90%\n", disk=91)
    posts = _posts(root)
    assert len(posts) == 1
    assert all(t in posts[0] for t in ("swing-bot 85.0%", "swing-bot-admin 90.0%", "disk 91.0%"))


def test_a_stale_housekeeping_status_posts_once(bash, root):
    status = root / "logs" / "housekeeping_status.json"
    stamp = time.time() - 40 * 3600
    os.utime(status, (stamp, stamp))
    _run(bash, root)
    _run(bash, root)
    posts = _posts(root)
    assert len(posts) == 1 and "housekeeping status 40." in posts[0]


def test_a_missing_status_is_logged_once_and_never_posted(bash, root):
    (root / "logs" / "housekeeping_status.json").unlink()
    _run(bash, root)
    _run(bash, root)
    assert _posts(root) == []
    assert [l.split(" ", 1)[1] for l in _resource_lines(root)] == [
        "resource change target=housekeeping from=ok to=missing"]


def test_a_failed_post_leaves_the_state_and_retries(bash, root):
    _run(bash, root, stats="swing-bot|85%\n", curl_rc=22)
    assert _resource_lines(root)[-1].endswith("delivered=failed")
    assert _state(root) is None
    _run(bash, root, stats="swing-bot|85%\n")
    assert len(_posts(root)) == 2 and _state(root)["swing-bot"] == "high"


def test_no_webhook_logs_and_leaves_the_state(bash, root):
    _env(root, SCAN_INTERVAL_MINUTES="5")
    r = _run(bash, root, stats="swing-bot|85%\n")
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root)[-1].endswith("delivered=no-webhook")
    assert _state(root) is None


def test_a_delivered_notice_emits_one_v261_error_event(bash, root):
    (root / "scripts" / "ops" / "emit_event.py").write_text(
        "import pathlib, sys\n"
        "out = pathlib.Path(__file__).resolve().parents[2] / 'logs' / 'events.args'\n"
        "with open(out, 'a', encoding='utf-8') as fh:\n"
        "    fh.write('|'.join(sys.argv[1:]) + '\\n')\n", encoding="utf-8")
    _run(bash, root, stats="swing-bot|85%\n")
    _run(bash, root, stats="swing-bot|86%\n")
    lines = (root / "logs" / "events.args").read_text(encoding="utf-8").splitlines()
    assert lines == ["error|--container|host|logger=host.resource|exc_type=ResourceThreshold|"
                     "message=swing-bot 85.0% of limit (notice above 80%, resets below 70%)"]


def test_dry_runs_skip_the_step(bash, root):
    r = _run(bash, root, "--dry-run", "--age", "30", stats="swing-bot|99%\n", disk=99)
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root) == [] and _state(root) is None


def test_a_broken_helper_logs_one_error_line_and_never_touches_the_heartbeat(bash, root):
    (root / "scripts" / "ops" / "resource_watch.py").write_text("import sys\nsys.exit(3)\n",
                                                               encoding="utf-8")
    r = _run(bash, root, stats="swing-bot|85%\n")
    assert r.returncode == 0, r.stderr
    assert "verdict=ok age_s=30" in r.stdout.splitlines()[0]
    assert _resource_lines(root)[-1].endswith(" resource verdict=error action=none")
    assert _posts(root) == []


def test_without_the_helper_the_step_is_silent(bash, root):
    (root / "scripts" / "ops" / "resource_watch.py").unlink()
    r = _run(bash, root, stats="swing-bot|99%\n", disk=99)
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root) == [] and _state(root) is None
