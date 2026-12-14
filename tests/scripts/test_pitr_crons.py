"""The v116 PITR cron scripts' shape. They run only on the VM; what is
pinned is what an edit would silently break."""
import json
import os
import pathlib
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
OPS = REPO / "scripts" / "ops"
NAMES = ["pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh", "install_pitr_crons.sh"]


def _text(name):
    return (OPS / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_strict_mode_and_lf(name):
    assert "set -" in _text(name)
    assert b"\r" not in (OPS / name).read_bytes()
    assert "sed -i" not in _text(name)


def test_backup_is_full_on_sunday_and_differential_otherwise():
    text = _text("pitr_backup.sh")
    assert "TYPE=diff" in text and "TYPE=full" in text and "%u" in text
    assert 'pgbackrest --stanza=swingbot --type="$TYPE" backup' in text


def test_env_versions_are_pruned_after_the_backup():
    text = _text("pitr_backup.sh")
    assert text.index("backup </dev/null") < text.index("env_snapshot prune backups/env 30")


def test_restic_snapshots_market_data_and_keeps_thirty_days():
    text = _text("restic_hourly.sh")
    assert "restic backup" in text and "market_data" in text
    assert "--keep-within 30d --keep-tag stable --prune" in text
    assert "env_set.py --get RESTIC_PASSWORD" in text


def test_verify_checks_both_repos_and_prints_a_verdict():
    text = _text("pitr_verify.sh")
    assert "pgbackrest --stanza=swingbot verify" in text
    assert "restic check" in text
    assert "VERDICT" in text


def test_installer_is_idempotent_and_schedules_all_four():
    text = _text("install_pitr_crons.sh")
    assert "grep -vF" in text
    for name in ("pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh", "pitr_drill.sh"):
        assert name in text
    # the filter drops an older line of every script it installs, the drill included
    filt = next(l for l in text.splitlines() if "grep -vE" in l)
    for name in ("pitr_backup", "restic_hourly", "pitr_verify", "pitr_drill"):
        assert name + r"\.sh" in filt, name


def test_the_vm_setup_installs_restic_and_python3():
    text = (REPO / "deploy" / "hetzner-setup.sh").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if l.startswith("apt-get install -y ca-certificates"))
    assert "restic" in line and "python3" in line


def test_installer_wraps_each_cron_in_flock_with_shared_restic_lock():
    text = _text("install_pitr_crons.sh")
    assert "flock -n -E 199" in text and "mkdir -p" in text
    assert 'cronline "7 * * * *" restic_hourly.sh restic ' in text
    assert 'cronline "0 4 1 * *" pitr_verify.sh restic ' in text
    assert "cronline \"30 2 * * *\" pitr_backup.sh pitr_backup " in text
    assert 'cronline "30 4 2 * *" pitr_drill.sh restic pitr_drill.log' in text


def _run_installer_twice(bash, tmp_path, store):
    (tmp_path / "scripts" / "ops").mkdir(parents=True)
    for n in ("pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh", "pitr_drill.sh"):
        (tmp_path / "scripts" / "ops" / n).write_text("")
    env = {**os.environ, "BASE": tmp_path.as_posix()}
    # crontab buffers stdin first, like the real one (the reader runs concurrently).
    # crontab is an exported bash function: a stub file is not executable on Windows.
    fn = (f'crontab() {{ if [ "$1" = "-l" ]; then cat "{store.as_posix()}"; '
          f'else d=$(cat); printf "%s\n" "$d" > "{store.as_posix()}"; fi; }}; export -f crontab; '
          f'bash "{(OPS / "install_pitr_crons.sh").as_posix()}"')
    for _ in range(2):
        subprocess.run([bash, "-c", fn], env=env, check=True, capture_output=True)


def _lock_of(line):
    return next(t for t in line.split() if t.endswith(".lock"))


def test_wrapped_scripts_never_exit_with_the_flock_skip_code():
    """The cron wrapper treats exit 199 as 'lock held, skipped'; a script that
    could exit 199 would have a real failure logged as a skip."""
    import re
    for name in ("pitr_backup.sh", "restic_hourly.sh", "pitr_verify.sh"):
        # \b: `trap on_exit EXIT` (v265) is a trap, not an exit.
        codes = re.findall(r"\bexit\s+(\S+)", _text(name))
        assert all(c in ("0", "1", '"$rc"') for c in codes), (name, codes)


def _assert_flock_lines(cron):
    assert len(cron) == 4 and all("skipped: previous run" in l for l in cron)
    restic = [l for l in cron
              if any(n in l for n in ("restic_hourly", "pitr_verify", "pitr_drill"))]
    # verify and the drill both read the restic repo: one lock for all three
    assert len(restic) == 3 and len({_lock_of(l) for l in restic}) == 1
    assert _lock_of(next(l for l in cron if "pitr_backup" in l)) != _lock_of(restic[0])


def test_installer_really_is_idempotent_and_replaces_old_lines(tmp_path, working_bash):
    bash = working_bash(OPS / "install_pitr_crons.sh", tmp_path)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    store = tmp_path / "cron.txt"
    store.write_text("0 3 * * * /x/backup_db.sh\n7 * * * * /old/restic_hourly.sh >> l 2>&1\n"
                     "30 4 2 * * /old/pitr_drill.sh >> /old/pitr_drill.log 2>&1\n")
    _run_installer_twice(bash, tmp_path, store)
    lines = store.read_text().splitlines()
    assert sum("backup_db.sh" in l for l in lines) == 1
    assert sum("restic_hourly.sh" in l for l in lines) == 1
    assert sum("pitr_drill.sh" in l for l in lines) == 1
    assert not any("/old/" in l for l in lines)
    _assert_flock_lines([l for l in lines if "flock" in l])
    assert (tmp_path / "logs").is_dir()


def test_restic_forget_keeps_stable_snapshots_forever():
    """v120: a stable point's market_data must outlive the 30-day window.
    restic keeps a snapshot when ANY keep policy matches."""
    text = _text("restic_hourly.sh")
    forget = next(l for l in text.splitlines() if "restic forget" in l)
    assert "--keep-within 30d" in forget and "--keep-tag stable" in forget


JOBS = {"pitr_backup.sh": "pitr_backup", "restic_hourly.sh": "restic_hourly",
        "pitr_verify.sh": "pitr_verify"}
OK_STUBS = {"docker": "return 0", "python3": "echo pw", "restic": "return 0"}
WARNING = "WARNING status write failed"


@pytest.fixture
def job_bash(tmp_path, working_bash):
    found = working_bash(REPO, tmp_path)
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


def test_installer_schedules_the_drill_on_the_second_under_the_restic_lock(tmp_path, working_bash):
    """v265: the drill runs on the 2nd at 04:30, the day after the 1st's verify,
    under the restic lock (it restores a restic file and must not overlap the
    hourly snapshot or the verify), appending to logs/pitr_drill.log, and is
    made executable because cron runs it by its absolute path."""
    bash = working_bash(OPS / "install_pitr_crons.sh", tmp_path)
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
