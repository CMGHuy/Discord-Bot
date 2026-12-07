"""v268 audit: the protected-test inventory and the CLI's inventory command
(spec section 1 "Protected tests" and Done when: an empty report must never
mean a protected test was deleted)."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "dev" / "test_audit.py"
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import inventory, protect, shapes  # noqa: E402


def _rec(nodeid: str, markers=()) -> shapes.TestRecord:
    return shapes.TestRecord(
        nodeid=nodeid, path=nodeid.split("::")[0], name=nodeid.rsplit("::", 1)[-1], cls=None,
        lineno=1, shape="0" * 16, outcomes=frozenset(), inputs=frozenset(), imports=frozenset(),
        markers=frozenset(markers))


RECORDS = [
    _rec("tests/dev/test_x.py::test_dev"),
    _rec("tests/a/test_b.py::test_marked", {"invariant"}),
    _rec("tests/a/test_b.py::test_plain"),
    _rec("tests/c/test_d.py::test_seeded"),
]
KEEP = protect.KeepList(protected={"tests/c/test_d.py": "seed: pins the draws"},
                        keep={"tests/a/test_b.py::test_plain": "reviewed"})
EXPECTED = {
    "tests/a/test_b.py::test_marked": "marker: invariant",
    "tests/c/test_d.py::test_seeded": "protected: seed: pins the draws",
    "tests/dev/test_x.py::test_dev": "protected path tests/dev/",
}


def test_inventory_file_path():
    assert inventory.INVENTORY_FILE == \
        REPO / "docs" / "superpowers" / "results" / "2026-12-07-v268-protected-inventory.json"


def test_protected_inventory_lists_protected_tests_only_sorted():
    found = inventory.protected_inventory(RECORDS, KEEP)
    assert found == EXPECTED
    assert list(found) == sorted(found)


def test_marker_count_counts_the_invariant_marker():
    assert inventory.marker_count(RECORDS) == 1


def test_missing_follows_renames():
    saved = {"tests/a/test_b.py::test_marked": "x", "tests/old.py::test_gone": "x",
             "tests/old.py::test_moved": "x"}
    keep = protect.KeepList(renamed={"tests/old.py::test_moved": "tests/c/test_d.py::test_seeded"})
    assert inventory.missing(saved, RECORDS, keep) == ["tests/old.py::test_gone"]


def test_payload_shape_and_round_trip(tmp_path):
    payload = inventory.inventory_payload(RECORDS, KEEP, today=dt.date(2026, 12, 7))
    assert payload == {"generated": "2026-12-07", "marker_count": 1, "tests": EXPECTED}
    path = inventory.write_inventory(payload, tmp_path / "sub" / "inv.json")
    assert inventory.load_inventory(path) == EXPECTED


@pytest.fixture
def fake_tree(monkeypatch, tmp_path):
    monkeypatch.setattr(inventory, "all_records", lambda repo=None: list(RECORDS))
    monkeypatch.setattr(protect, "load_keep", lambda path=None: KEEP)
    monkeypatch.setattr(inventory, "INVENTORY_FILE", tmp_path / "inv.json")
    return tmp_path / "inv.json"


def test_cli_inventory_prints_counts_and_writes_nothing(fake_tree, capsys):
    assert test_audit.main(["inventory"]) == 0
    assert "protected tests: 3, invariant marker: 1" in capsys.readouterr().out
    assert not fake_tree.exists()


def test_cli_inventory_write_then_check_passes(fake_tree):
    assert test_audit.main(["inventory", "--write"]) == 0
    assert json.loads(fake_tree.read_text(encoding="utf-8"))["tests"] == EXPECTED
    assert test_audit.main(["inventory", "--check"]) == 0


def test_cli_check_fails_when_a_protected_test_is_gone(fake_tree, monkeypatch, capsys):
    test_audit.main(["inventory", "--write"])
    monkeypatch.setattr(inventory, "all_records", lambda repo=None: RECORDS[1:])
    assert test_audit.main(["inventory", "--check", "--write"]) == 1
    assert "MISSING tests/dev/test_x.py::test_dev" in capsys.readouterr().out
    assert "tests/dev/test_x.py::test_dev" in json.loads(fake_tree.read_text(encoding="utf-8"))["tests"]


def test_cli_check_without_a_saved_inventory_fails(fake_tree, capsys):
    assert test_audit.main(["inventory", "--check"]) == 1
    assert "no inventory at" in capsys.readouterr().out


def test_cli_requires_a_subcommand():
    with pytest.raises(SystemExit) as exc:
        test_audit.main([])
    assert exc.value.code == 2


def test_cli_runs_as_a_script():
    proc = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True,
                          cwd=REPO, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert b"inventory" in proc.stdout


CATEGORIES = ("lookahead:", "parity:", "cache:", "pit:", "seed:", "measured-empty:")


def _committed() -> dict:
    return json.loads(inventory.INVENTORY_FILE.read_text(encoding="utf-8"))


def _key_exists(key: str) -> bool:
    path = key.split("::")[0]
    return (REPO / path).is_file() or any(REPO.glob(path + "*.py"))


def test_committed_inventory_has_the_payload_shape():
    data = _committed()
    assert set(data) == {"generated", "marker_count", "tests"}
    assert data["marker_count"] > 0
    assert all(isinstance(v, str) and v for v in data["tests"].values())
    assert "tests/backtesting/test_week_bootstrap_pin.py::test_the_paired_draws_are_pinned_bit_for_bit" \
        in data["tests"]


def test_every_inventoried_guard_still_exists():
    """Done when: a protected test is never deleted, only renamed through [renamed].
    tests/hooks/ and tests/dev/ are skipped here (protected in code; parsing them all is slow)."""
    saved = {k: v for k, v in _committed()["tests"].items()
             if not k.startswith(protect.PROTECTED_PREFIXES)}
    keep = protect.load_keep()
    paths = sorted({nid.split("::")[0] for nid in [*saved, *keep.renamed.values()]})
    records = [r for p in paths if (REPO / p).is_file() for r in shapes.records_for_file(REPO / p)]
    assert inventory.missing(saved, records, keep) == []


def test_every_protected_reason_names_a_category():
    reasons = list(protect.load_keep().protected.values())
    assert reasons
    assert [r for r in reasons if not r.startswith(CATEGORIES)] == []


def test_the_protected_seed_covers_every_category():
    reasons = list(protect.load_keep().protected.values())
    assert [c for c in CATEGORIES if not any(r.startswith(c) for r in reasons)] == []


def test_every_protected_key_names_an_existing_file():
    assert [k for k in protect.load_keep().protected if not _key_exists(k)] == []
