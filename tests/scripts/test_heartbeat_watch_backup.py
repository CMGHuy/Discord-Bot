"""v265: the backup freshness step in heartbeat_watch.sh (spec: Backup freshness watch).

Same harness as test_heartbeat_watch.py: bash with `docker` and `curl` as
exported functions (a stub file is not executable on Windows). The step's
helper, scripts/ops/backup_watch.py, runs for real under this interpreter
(BACKUP_WATCH_PY); BACKUP_WATCH_NOW pins its clock and the weekday. The
heartbeat answers 30 s (ok, silent) and the monitor key is absent (silent), so
every post seen here is the backup step's. Skipped where no bash can see both
the repo and the tmp dir.
"""
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from tests.scripts.test_heartbeat_watch import SCRIPT, URL, _STUBS, _env, _working_bash

_TEXT = SCRIPT.read_text(encoding="utf-8")
_ISO = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
MONDAY = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
SATURDAY = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
JOBS = ("pc_pull", "backup_db", "pitr_backup", "restic_hourly", "pitr_verify", "pitr_drill")
PY = pathlib.Path(sys.executable).as_posix()
FAKE_EMIT = ('import pathlib, sys\n'
             'log = pathlib.Path(__file__).with_name("events.log")\n'
             'with log.open("a", encoding="utf-8") as fh:\n'
             '    fh.write(" ".join(sys.argv[1:]) + "\\n")\n')


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _body(name):
    return _TEXT.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0]


# --- shape (always runs) -----------------------------------------------------

def test_the_backup_step_has_its_own_state_file_and_interpreter():
    assert 'BACKUP_STATE_FILE="$ROOT/logs/backup_watch.state"' in _TEXT
    assert 'BACKUP_WATCH_PY="${BACKUP_WATCH_PY:-python3}"' in _TEXT
    assert 'BACKUP_WATCH_HELPER="$(dirname "$0")/backup_watch.py"' in _TEXT
    assert 'STATE_FILE="$ROOT/logs/heartbeat_watch.state"' in _TEXT


def test_the_backup_step_runs_last_on_the_cron_run_and_never_exits():
    call = 'backup_check || record "$(now_iso) backup verdict=error action=none"'
    assert call in _TEXT
    assert _TEXT.index("monitor_check ||") < _TEXT.index(call)
    assert _TEXT.index("resource_check ||") < _TEXT.index(call)
    assert _TEXT.rstrip().endswith("exit 0")
    for name in ("backup_check", "backup_post", "backup_event", "backup_weekday"):
        assert "exit" not in _body(name), name


def test_the_state_is_committed_holding_back_only_the_failed_posts():
    body = _body("backup_check")
    assert 'rm -f "$BACKUP_STATE_FILE.next"' in body
    assert 'mv -f "$BACKUP_STATE_FILE.next" "$BACKUP_STATE_FILE"' in body
    assert '--hold "$held"' in body and 'failed)' in body
    assert "|| all=0" not in body


def test_events_are_guarded_by_the_file_and_the_weekday():
    body = _body("backup_event")
    assert '[ -f "$emit" ] || return 0' in body and '-le 5 ]' in body
    assert "backup.job --container host" in body and ">/dev/null 2>&1 || true" in body
    assert "+%u" in _body("backup_weekday")


def test_the_header_names_the_backup_state_and_its_owner():
    head = _TEXT.split("set -euo pipefail", 1)[0]
    assert "logs/backup_watch.state" in head and "backup_watch.py" in head


# --- behaviour (needs bash) --------------------------------------------------

@pytest.fixture
def bash(tmp_path):
    found = _working_bash(SCRIPT, tmp_path)
    if found is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    return found


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "logs").mkdir(parents=True)
    (tmp_path / "stub").mkdir()
    _env(r, SCAN_INTERVAL_MINUTES="5", OPS_ALERT_WEBHOOK_URL=URL)
    return r


def _scene(root, now, **finished):
    """Every job ok 20 minutes before `now`; keyword overrides set a job's finished time."""
    folder = root / "backups" / "status"
    folder.mkdir(parents=True, exist_ok=True)
    for job in JOBS:
        when = finished.get(job, now - timedelta(minutes=20))
        body = {"job": job, "finished": _iso(when), "outcome": "ok", "detail": ""}
        (folder / f"{job}.json").write_text(json.dumps(body) + "\n", encoding="utf-8", newline="\n")


def _run(bash, root, now, *args, curl_rc=0, py=PY, curl_fails_on=None):
    stub = root.parent / "stub"
    (stub / "age").write_text("30", encoding="utf-8")
    (stub / "curl_rc").write_text(str(curl_rc), encoding="utf-8")
    env = {**os.environ, "HEARTBEAT_WATCH_ROOT": root.as_posix(), "STUB": stub.as_posix(),
           "BACKUP_WATCH_PY": py, "BACKUP_WATCH_NOW": _iso(now)}
    if curl_fails_on:    # this curl fails only for a body containing the text
        cmd_stub = ('curl() { printf "%s\\n" "$*" >> "$STUB/curl.log"; '
                    f'case "$*" in *"{curl_fails_on}"*) return 22;; esac; return 0; }}; export -f curl; ')
    else:
        cmd_stub = ""
    cmd = _STUBS + cmd_stub + "bash " + " ".join(shlex.quote(a) for a in (SCRIPT.as_posix(), *args))
    return subprocess.run([bash, "-c", cmd], env=env, capture_output=True, text=True, timeout=120)


def _posts(root):
    log = root.parent / "stub" / "curl.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _backup_log(root):
    lines = (root / "logs" / "heartbeat_watch.log").read_text(encoding="utf-8").splitlines()
    return [l for l in lines if " backup " in l]


def _state(root):
    path = root / "logs" / "backup_watch.state"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_all_fresh_logs_one_ok_line_per_item_and_commits_the_state(bash, root):
    _scene(root, MONDAY)
    r = _run(bash, root, MONDAY)
    assert r.returncode == 0, r.stderr
    lines = _backup_log(root)
    assert [l.split()[2] for l in lines] == list(JOBS)
    for line in lines:
        assert re.fullmatch(rf"{_ISO} backup [a-z_]+ verdict=ok age_h=0 action=none", line), line
    assert _posts(root) == []
    assert _state(root)["last_eval"] == _iso(MONDAY)
    assert not (root / "logs" / "backup_watch.state.next").exists()
    assert (root / "logs" / "heartbeat_watch.state").read_text(encoding="utf-8").strip() == "ok"


def test_a_stale_item_posts_once_a_day_then_one_recovery(bash, root):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY)
    assert len(_posts(root)) == 1 and "Backup STALE: restic last succeeded 5h ago" in _posts(root)[0]
    assert any(re.fullmatch(rf"{_ISO} backup restic_hourly verdict=stale age_h=5 action=post "
                            r"delivered=yes", l) for l in _backup_log(root))
    _run(bash, root, MONDAY + timedelta(minutes=10))             # not due: silent, nothing logged
    assert len(_backup_log(root)) == 6 and len(_posts(root)) == 1
    later = MONDAY + timedelta(hours=2)
    _scene(root, later, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, later)                                      # due, still stale, same day
    assert len(_backup_log(root)) == 12 and len(_posts(root)) == 1
    tuesday = MONDAY + timedelta(days=1)
    _scene(root, tuesday, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, tuesday)
    assert len(_posts(root)) == 2 and "Backup STALE: restic" in _posts(root)[1]
    healed = tuesday + timedelta(hours=2)
    _scene(root, healed)
    _run(bash, root, healed)
    assert len(_posts(root)) == 3 and "Backup RECOVERED: restic is fresh again" in _posts(root)[2]


def test_the_post_is_a_json_body_to_the_ops_webhook(bash, root):
    _scene(root, MONDAY)
    body = {"job": "pitr_verify", "finished": _iso(MONDAY - timedelta(hours=1)), "outcome": "fail",
            "detail": "verdict FAIL:restic"}
    (root / "backups" / "status" / "pitr_verify.json").write_text(json.dumps(body) + "\n",
                                                                 encoding="utf-8")
    _run(bash, root, MONDAY)
    post = _posts(root)[0]
    assert ('{"content":"[swingbot ops] Backup FAILED: monthly verify last run failed 1h ago '
            '(verdict FAIL:restic)."}') in post
    assert post.rstrip().endswith(URL)


def test_a_failed_post_is_held_back_and_retried_at_the_next_evaluation_only(bash, root):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY, curl_rc=22)
    assert any("verdict=stale age_h=5 action=post delivered=failed" in l for l in _backup_log(root))
    state = _state(root)
    assert state["last_eval"] == _iso(MONDAY)                     # the evaluation is committed
    assert "restic_hourly" not in state["items"]                  # the failed item is held back
    assert not (root / "logs" / "backup_watch.state.next").exists()
    _run(bash, root, MONDAY + timedelta(minutes=5), curl_rc=22)   # not due: no re-post, no log
    assert len(_posts(root)) == 1 and len(_backup_log(root)) == 6
    _run(bash, root, MONDAY + timedelta(hours=1))                 # next evaluation: the retry lands
    assert len(_posts(root)) == 2
    assert _state(root)["items"]["restic_hourly"]["notified_day"] == "2026-12-07"


def test_a_partial_delivery_commits_the_delivered_item_and_retries_only_the_failed(bash, root):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5),
           pitr_verify=MONDAY - timedelta(days=400))
    _run(bash, root, MONDAY, curl_fails_on="monthly verify")
    items = _state(root)["items"]
    assert items["restic_hourly"]["notified_day"] == "2026-12-07"
    assert "pitr_verify" not in items
    assert len(_posts(root)) == 2
    _run(bash, root, MONDAY + timedelta(hours=1))
    posts = _posts(root)
    assert len(posts) == 3 and "monthly verify" in posts[2] and "restic" not in posts[2]
    assert _state(root)["items"]["pitr_verify"]["notified_day"] == "2026-12-07"


def test_no_webhook_is_logged_and_committed_not_retried(bash, root):
    _env(root, SCAN_INTERVAL_MINUTES="5")
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    r = _run(bash, root, MONDAY)
    assert r.returncode == 0, r.stderr
    assert any("action=post delivered=no-webhook" in l for l in _backup_log(root))
    assert _posts(root) == []
    state = _state(root)
    assert state["last_eval"] == _iso(MONDAY) and state["items"]["restic_hourly"]["notified_day"]
    _run(bash, root, MONDAY + timedelta(minutes=5))               # not due: nothing more logged
    assert len(_backup_log(root)) == 6


@pytest.mark.parametrize("now, expected", [
    (MONDAY, ["backup.job --container host job=restic_hourly duration_s=0 outcome=stale"]),
    (SATURDAY, None),
])
def test_events_go_out_on_weekdays_only(bash, root, now, expected):
    (root / "scripts" / "ops").mkdir(parents=True)
    (root / "scripts" / "ops" / "emit_event.py").write_text(FAKE_EMIT, encoding="utf-8")
    _scene(root, now, restic_hourly=now - timedelta(hours=5))
    assert _run(bash, root, now).returncode == 0
    events = root / "scripts" / "ops" / "events.log"
    got = events.read_text(encoding="utf-8").splitlines() if events.exists() else None
    assert got == expected


@pytest.mark.parametrize("py", ["false", "/nowhere/python3"])
def test_a_broken_helper_is_one_error_line_and_exit_zero(bash, root, py):
    _scene(root, MONDAY)
    r = _run(bash, root, MONDAY, py=py)
    assert r.returncode == 0, r.stderr
    assert any(re.fullmatch(rf"{_ISO} backup verdict=error action=none", l) for l in _backup_log(root))
    assert _state(root) is None
    assert (root / "logs" / "heartbeat_watch.state").read_text(encoding="utf-8").strip() == "ok"


def test_a_leftover_proposal_is_never_committed(bash, root):
    _scene(root, MONDAY)
    _run(bash, root, MONDAY)
    before = _state(root)
    (root / "logs" / "backup_watch.state.next").write_text('{"last_eval": null, "items": {}}\n',
                                                          encoding="utf-8")
    _run(bash, root, MONDAY + timedelta(minutes=10))             # not due
    assert _state(root) == before
    assert not (root / "logs" / "backup_watch.state.next").exists()


@pytest.mark.parametrize("args", [("--dry-run", "--age", "30"), ("--test",)])
def test_dry_runs_and_test_posts_never_run_the_backup_step(bash, root, args):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY, *args)
    assert _backup_log(root) == [] and _state(root) is None
    assert not any("Backup" in p for p in _posts(root))
