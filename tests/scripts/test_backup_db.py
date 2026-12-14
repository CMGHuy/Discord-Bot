"""The backup script's shape. It cannot be executed in CI, so what is
asserted is the properties a broken edit would remove."""
import json
import os
import pathlib
import re
import subprocess

import pytest

from tests._contracts import registry_params
from tests._contracts.shell_script_fail_fast_contract import ShellScriptFailFastContract
from tests._contracts.shell_script_lf_contract import ShellScriptLfContract
from tests.scripts.conftest import _working_bash

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "backup_db.sh"


@pytest.fixture(scope="module")
def source():
    assert SCRIPT.exists(), "scripts/ops/backup_db.sh is missing"
    return SCRIPT.read_text(encoding="utf-8")


def test_it_dumps_with_a_timestamped_name(source):
    assert "pg_dump" in source
    assert "%Y" in source or "date " in source


@pytest.mark.parametrize("needle", [
    pytest.param("data/backups/db", id="writes_into_the_backups_directory"),
    pytest.param("-mtime +90", id="prunes_by_age_not_by_count"),
])
def test_it(source, needle):
    """Merged (v268) from test_it_writes_into_the_backups_directory and
    test_it_prunes_by_age_not_by_count (90 DAYS (v116: day-level restores beyond the 30-day PITR
    window), not 90 files: a day with three manual dumps must not evict older nightly ones)."""
    assert needle in source


def test_it_verifies_the_dump_is_non_empty_before_pruning(source):
    """Prune-then-dump, or prune without checking, is how a bad night deletes
    the last good backup."""
    dump_at = source.index("pg_dump")
    prune_at = source.rindex("-mtime") if "-mtime" in source else len(source)
    assert dump_at < prune_at, "pruning must come after a verified dump"
    assert "-s " in source or "wc -c" in source or "test -s" in source
    assert source.index("-s ") < prune_at


def test_the_makefile_exposes_it():
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")
    assert "backup-db:" in makefile
    phony = next(l for l in makefile.splitlines() if l.startswith(".PHONY"))
    assert "backup-db" in phony


def test_the_deploy_doc_carries_the_cron_line():
    doc = (REPO / "docs" / "deploy" / "DEPLOY_HETZNER.md").read_text(
        encoding="utf-8")
    # v116 moved the cron lines into the Backups table of the PITR section.
    assert "| `0 3 * * *` | `backup_db.sh` |" in doc
    assert "Nightly backups do not exist yet" not in doc


class TestShellScriptFailFastContract(ShellScriptFailFastContract):
    @pytest.fixture(params=registry_params(["backup_db"]))
    def script_source(self, request, source):
        return source


class TestShellScriptLfContract(ShellScriptLfContract):
    @pytest.fixture(params=registry_params(["backup_db"]))
    def script_path(self, request):
        return SCRIPT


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
