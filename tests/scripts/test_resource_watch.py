"""v264: the host resource watch helper (scripts/ops/resource_watch.py).

Pure functions and the two-phase CLI, without Docker or Discord. The module is
loaded from its file: scripts/ops is not a package and runs under host python3.
"""
import ast
import importlib.util
import io
import json
import os
import pathlib
from datetime import datetime, timedelta, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "resource_watch.py"

_spec = importlib.util.spec_from_file_location("resource_watch", SCRIPT)
rw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rw)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _run(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = rw.main(list(argv), stdin=io.StringIO(stdin), out=out, err=err)
    return code, out.getvalue().splitlines(), err.getvalue().splitlines()


# --- next_state ----------------------------------------------------------------

def test_thresholds_are_the_spec_values():
    assert (rw.HIGH_PCT, rw.RESET_PCT, rw.STALE_HOURS) == (80.0, 70.0, 36.0)


def test_79_81_71_69_gives_one_notice_and_one_reset():
    state, seen = "ok", []
    for pct in (79, 81, 71, 69, 79):
        state, notify = rw.next_state(state, pct)
        seen.append((state, notify))
    assert seen == [("ok", False), ("high", True), ("high", False), ("ok", False), ("ok", False)]


def test_a_second_rise_after_a_reset_notifies_again():
    state, _ = rw.next_state("ok", 81)
    state, _ = rw.next_state(state, 69)
    assert rw.next_state(state, 81) == ("high", True)


@pytest.mark.parametrize("prev,pct,expected", [
    ("ok", 80.0, ("ok", False)),        # strictly above 80 notifies
    ("high", 70.0, ("high", False)),    # strictly below 70 resets
    ("high", 95.0, ("high", False)),    # already high: no second notice
    ("garbage", 81.0, ("high", True)),  # an unknown state reads as ok
])
def test_boundaries(prev, pct, expected):
    assert rw.next_state(prev, pct) == expected


# --- stale_state -----------------------------------------------------------------

def test_a_stale_status_warns_once_then_recovers_silently():
    state, notify = rw.stale_state("ok", 37.0)
    assert (state, notify) == ("stale", True)
    assert rw.stale_state(state, 40.0) == ("stale", False)
    assert rw.stale_state(state, 2.0) == ("ok", False)


def test_exactly_36_hours_is_not_stale():
    assert rw.stale_state("ok", 36.0) == ("ok", False)


def test_a_missing_status_is_recorded_and_never_posts():
    assert rw.stale_state("ok", None) == ("missing", False)


# --- parsing ---------------------------------------------------------------------

def test_parse_docker_stats_keeps_name_and_percent_lines_only():
    text = "swing-bot|83.12%\r\nswing-db|--\n\nnot a row\nswing-bot-admin| 40.5% \n|12%\n"
    assert rw.parse_docker_stats(text) == {"swing-bot": 83.12, "swing-bot-admin": 40.5}


def test_status_age_hours_reads_the_mtime(tmp_path):
    status = tmp_path / "housekeeping_status.json"
    status.write_text("{}", encoding="utf-8")
    stamp = (NOW - timedelta(hours=40)).timestamp()
    os.utime(status, (stamp, stamp))
    assert rw.status_age_hours(str(status), NOW) == pytest.approx(40.0)
    assert rw.status_age_hours(str(tmp_path / "absent.json"), NOW) is None


# --- evaluate ----------------------------------------------------------------------

def test_targets_are_independent():
    state = {"swing-bot": "high", "swing-db": "ok"}
    new, notices = rw.evaluate(state, {"swing-bot": 85.0, "swing-db": 82.0}, 1.0)
    assert new["swing-bot"] == "high" and new["swing-db"] == "high"
    assert len(notices) == 1 and notices[0].startswith("swing-db 82.0% of limit")


def test_a_container_absent_from_this_run_keeps_its_state():
    new, notices = rw.evaluate({"swing-refresher": "high"}, {}, 1.0)
    assert new["swing-refresher"] == "high" and notices == []


def test_disk_and_status_notices():
    new, notices = rw.evaluate({}, {"disk": 91.0}, 50.0)
    assert new == {"disk": "high", "housekeeping": "stale"}
    assert notices[0].startswith("disk 91.0% of limit")
    assert notices[1].startswith("housekeeping status 50.0 h old")


def test_notices_are_safe_inside_a_json_string():
    _, notices = rw.evaluate({}, {"swing-bot": 99.9, "disk": 99.0}, 99.0)
    assert notices and all('"' not in n and "\\" not in n for n in notices)


def test_changes_names_resets_and_missing_but_not_rises():
    old = {"swing-bot": "high", "swing-db": "ok", "housekeeping": "ok"}
    new = {"swing-bot": "ok", "swing-db": "high", "housekeeping": "missing"}
    assert rw.changes(old, new) == [
        "change target=housekeeping from=ok to=missing",
        "change target=swing-bot from=high to=ok",
    ]


# --- CLI -----------------------------------------------------------------------------

@pytest.fixture
def files(tmp_path):
    status = tmp_path / "housekeeping_status.json"
    status.write_text("{}", encoding="utf-8")
    stamp = (NOW - timedelta(hours=1)).timestamp()
    os.utime(status, (stamp, stamp))
    return tmp_path / "resource_watch.state", status


def _check(state, status, stdin, *extra):
    return _run("check", "--state", str(state), "--status", str(status),
                "--now", "2026-12-05T12:00:00Z", *extra, stdin=stdin)


def test_check_writes_pending_only_and_prints_one_notice_per_line(files):
    state, status = files
    code, out, err = _check(state, status, "swing-bot|85%\nswing-db|81%\n", "--disk-pct", "50")
    assert code == 0 and err == []
    assert [line.split(" ")[0] for line in out] == ["swing-bot", "swing-db"]
    assert not state.exists()
    pending = json.loads(pathlib.Path(f"{state}.pending").read_text(encoding="utf-8"))
    assert pending == {"disk": "ok", "housekeeping": "ok", "swing-bot": "high", "swing-db": "high"}


def test_commit_promotes_pending_and_a_restored_state_does_not_renotify(files):
    state, status = files
    _check(state, status, "swing-bot|85%\n")
    assert _run("commit", "--state", str(state))[0] == 0
    assert json.loads(state.read_text(encoding="utf-8"))["swing-bot"] == "high"
    assert not pathlib.Path(f"{state}.pending").exists()
    code, out, _ = _check(state, status, "swing-bot|86%\n")
    assert code == 0 and out == []


def test_an_uncommitted_check_raises_the_same_notice_again(files):
    state, status = files
    assert len(_check(state, status, "swing-bot|85%\n")[1]) == 1
    assert len(_check(state, status, "swing-bot|85%\n")[1]) == 1


def test_commit_without_pending_is_a_no_op(files):
    state, _ = files
    assert _run("commit", "--state", str(state)) == (0, [], [])
    assert not state.exists()


def test_a_reset_is_silent_on_stdout_and_named_on_stderr(files):
    state, status = files
    state.write_text(json.dumps({"swing-bot": "high", "housekeeping": "ok"}), encoding="utf-8")
    code, out, err = _check(state, status, "swing-bot|60%\n")
    assert code == 0 and out == []
    assert err == ["change target=swing-bot from=high to=ok"]


def test_a_stale_status_file_warns_through_the_cli(files):
    state, status = files
    stamp = (NOW - timedelta(hours=37)).timestamp()
    os.utime(status, (stamp, stamp))
    _, out, _ = _check(state, status, "")
    assert len(out) == 1 and out[0].startswith("housekeeping status 37.0 h old")


def test_a_corrupt_state_file_reads_as_empty(files):
    state, status = files
    state.write_text("{not json", encoding="utf-8")
    code, out, _ = _check(state, status, "swing-bot|85%\n")
    assert code == 0 and len(out) == 1


def test_the_helper_is_stdlib_only_and_lf():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = {alias.name.split(".")[0] for node in ast.walk(tree)
             if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module.split(".")[0] for node in ast.walk(tree)
              if isinstance(node, ast.ImportFrom) and node.module}
    assert names <= {"__future__", "argparse", "json", "os", "sys", "tempfile", "datetime"}, names
    assert b"\r" not in SCRIPT.read_bytes()
