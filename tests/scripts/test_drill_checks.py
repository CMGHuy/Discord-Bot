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
