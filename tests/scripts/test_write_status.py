"""scripts/ops/write_status.sh (v265): one atomic status file per backup job,
the only health source the backup freshness watch reads."""
import json
import os
import pathlib
import re
import subprocess

import pytest

from tests.scripts.conftest import _working_bash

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
