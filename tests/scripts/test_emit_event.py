"""v261: the host-side event CLI the backup scripts call, and the scripts' exit traps.

The CLI runs under the VM's host python3 without the repo venv: stdlib only."""
import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

from swingbot.core.infra import events

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "emit_event.py"
_SPEC = importlib.util.spec_from_file_location("emit_event", SCRIPT)
emit_event = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(emit_event)

WEDNESDAY = dt.datetime(2026, 12, 2, 8, 0, tzinfo=dt.timezone.utc)   # Wed 03:00 NY
SATURDAY = dt.datetime(2026, 12, 5, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """main() against tmp dirs; returns (exit code, parsed lines of the day file)."""
    events_dir, env_file = tmp_path / "events", tmp_path / ".env"

    def _run(*args, now=WEDNESDAY, env=None):
        if env is not None:
            env_file.write_text(env, encoding="utf-8")
        monkeypatch.setattr(events, "_clock", lambda: now)
        code = emit_event.main([*args, "--events-dir", str(events_dir),
                                "--env-file", str(env_file)])
        day = events_dir / events.file_name(events.ny_date(now))
        lines = day.read_text(encoding="utf-8").splitlines() if day.exists() else []
        return code, [json.loads(line) for line in lines]
    return _run


BACKUP = ("backup.job", "--container", "host", "job=pitr_backup", "duration_s=12", "outcome=ok")


def test_a_backup_job_line_with_typed_values(run):
    code, [line] = run(*BACKUP)
    assert code == 0
    assert (line["event"], line["container"], line["scan_id"]) == ("backup.job", "host", None)
    assert (line["job"], line["duration_s"], line["outcome"]) == ("pitr_backup", 12, "ok")
    assert "uncatalogued" not in line


def test_the_line_lands_in_the_new_york_date_file(run, tmp_path):
    run(*BACKUP)
    assert [p.name for p in (tmp_path / "events").iterdir()] == ["events-2026-12-02.jsonl"]


def test_a_weekend_writes_nothing_and_still_exits_0(run):
    assert run(*BACKUP, now=SATURDAY) == (0, [])


@pytest.mark.parametrize("env, writes", [
    (None, True),                                   # no .env: the field's default (on)
    ("LOG_LEVEL=INFO\n", True),                     # key absent: on
    ("EVENTS_ENABLED=true\n", True),
    ("EVENTS_ENABLED=false\n", False),
    ("EVENTS_ENABLED='False'\n", False),
    ('EVENTS_ENABLED="TRUE"\n', True),
    ("EVENTS_ENABLED=true\nEVENTS_ENABLED=false\n", False),   # the last line wins
    ("# EVENTS_ENABLED=false\n", True),             # a comment is not a setting
])
def test_the_env_off_switch(run, env, writes):
    code, lines = run(*BACKUP, env=env)
    assert code == 0 and bool(lines) is writes


def test_an_uncatalogued_name_is_written_flagged_outside_strict_mode(run):
    events.set_strict(False)        # the CLI never runs strict; the sandbox resets it
    code, [line] = run("backup.jobs", "--container", "host", "job=x")
    assert code == 0 and line["uncatalogued"] is True


def test_a_failed_write_is_swallowed_and_exits_0(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(events, "_clock", lambda: WEDNESDAY)
    code = emit_event.main([*BACKUP, "--events-dir", str(blocker / "events"),
                            "--env-file", str(tmp_path / "none")])
    assert code == 0


@pytest.mark.parametrize("text, value", [
    ("12", 12), ("1.5", 1.5), ("true", True), ("null", None),
    ("ok", "ok"), ('"12"', "12"), ("a=b", "a=b"), ("", ""),
])
def test_parse_value(text, value):
    assert emit_event.parse_value(text) == value
    assert type(emit_event.parse_value(text)) is type(value)


def test_parse_fields_splits_at_the_first_equals():
    assert emit_event.parse_fields(["msg=a=b", "n=3"]) == {"msg": "a=b", "n": 3}


@pytest.mark.parametrize("pair", ["novalue", "=1", "Bad-Key=1", "9x=1"])
def test_parse_fields_rejects_a_bad_pair(pair):
    with pytest.raises(ValueError):
        emit_event.parse_fields([pair])


@pytest.mark.parametrize("argv", [
    ["backup.job", "job=x"],                                  # no --container
    ["backup.job", "--container", "host", "novalue"],
    [],
])
def test_bad_arguments_exit_2(argv):
    with pytest.raises(SystemExit) as raised:
        emit_event.main(argv)
    assert raised.value.code == 2


def test_the_help_names_the_container_flag(capsys):
    with pytest.raises(SystemExit):
        emit_event.main(["--help"])
    assert "--container" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "linux", reason="host python3 + system tz data: the VM's case")
def test_it_runs_under_python_without_site_packages(tmp_path):
    """-S: no site-packages at all, as on the VM host -- so no third-party import."""
    out = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), *BACKUP, "--events-dir", str(tmp_path),
         "--env-file", str(tmp_path / "none")],
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stderr == ""
    for path in tmp_path.glob("events-*.jsonl"):
        assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["event"] == "backup.job"


# --- the backup scripts -------------------------------------------------------

OPS = REPO / "scripts" / "ops"


@pytest.mark.parametrize("name, job", [("pitr_backup.sh", "pitr_backup"),
                                       ("backup_db.sh", "backup_db")])
def test_each_backup_script_emits_its_job_at_exit(name, job):
    text = (OPS / name).read_text(encoding="utf-8")
    assert 'JOB_STARTED="$(date +%s)"' in text
    assert f"python3 scripts/ops/emit_event.py backup.job --container host job={job}" in text
    assert ">/dev/null 2>&1 || true" in text
    assert text.count("EXIT") == 1, "one EXIT trap per script: a second replaces the first"
    assert text.index('cd "$(dirname "$0")/../.."') < text.index("JOB_STARTED=")


def test_backup_db_still_removes_its_partial_file_at_exit():
    text = (OPS / "backup_db.sh").read_text(encoding="utf-8")
    assert "trap 'rm -f \"$TMP\"' EXIT" not in text
    func = text[text.index("on_exit()"):text.index("trap on_exit EXIT")]
    assert 'rm -f "$TMP"' in func and "local rc=$?" in func
    assert text.index('TMP="${OUT}.partial"') < text.index("trap on_exit EXIT")


def test_pitr_backup_keeps_its_err_trap():
    text = (OPS / "pitr_backup.sh").read_text(encoding="utf-8")
    assert "pitr_backup FAILED (line $LINENO)" in text and "ERR" in text


@pytest.mark.skipif(sys.platform != "linux", reason="bash -n on the CI runner")
@pytest.mark.parametrize("name", ["pitr_backup.sh", "backup_db.sh"])
def test_the_scripts_still_parse(name):
    assert subprocess.run(["bash", "-n", str(OPS / name)]).returncode == 0
