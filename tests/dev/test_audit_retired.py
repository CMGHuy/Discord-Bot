"""v268 audit: RETIRED-DEAD (imports a repo symbol that no longer exists) and
RETIRED-WITNESS (version stamp or slug of a no-lift plan or closed pre-registration)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import retired  # noqa: E402
from testaudit.shapes import TestRecord  # noqa: E402


def _rec(nodeid, imports=()):
    path, *rest = nodeid.split("::")
    return TestRecord(nodeid, path, rest[-1], None, 1, "s", frozenset(), frozenset(),
                      frozenset(imports), frozenset())


@pytest.fixture
def repo(tmp_path):
    pkg = tmp_path / "swingbot" / "core"
    pkg.mkdir(parents=True)
    (tmp_path / "swingbot" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("from swingbot.core.sizing import size_for\n")
    (pkg / "sizing.py").write_text(
        "import os\nLIMIT = 2\ntry:\n    from fast import speed\nexcept ImportError:\n    speed = None\n"
        "if os.name:\n    def cap(x):\n        inner = 1\n        return x\nclass Plan:\n    field = 1\n"
        "def size_for(x):\n    return x\n")
    (pkg / "lazy.py").write_text("def __getattr__(name):\n    return name\n")
    (tmp_path / "scripts" / "dev").mkdir(parents=True)  # namespace package, no __init__
    (tmp_path / "scripts" / "dev" / "tool.py").write_text("def run():\n    pass\n")
    (tmp_path / "bot.py").write_text("def main():\n    pass\n")
    return tmp_path


@pytest.mark.parametrize("dotted, expected", [
    ("swingbot", True), ("swingbot.core.sizing", True), ("swingbot.core.sizing.LIMIT", True),
    ("swingbot.core.sizing.cap", True), ("swingbot.core.sizing.Plan", True),
    ("swingbot.core.sizing.speed", True), ("swingbot.core.size_for", True),
    ("swingbot.core.lazy.anything", True), ("scripts.dev.tool.run", True), ("bot.main", True),
    ("swingbot.core.sizing.inner", False), ("swingbot.core.sizing.field", False),
    ("swingbot.core.gone", False), ("swingbot.core.sizing.removed", False),
    ("scripts.dev.nothing", False), ("admin_ui.app", False),
], ids=lambda v: str(v))
def test_symbol_exists_reads_module_level_names_without_importing(repo, dotted, expected):
    assert retired.symbol_exists(dotted, repo) is expected


def test_find_dead_groups_per_file_and_names_the_missing_symbols(repo):
    recs = [_rec("tests/a/test_s.py::test_1", ("swingbot.core.sizing.LIMIT", "swingbot.core.gone.f")),
            _rec("tests/a/test_s.py::test_2", ("swingbot.core.gone.f",)),
            _rec("tests/a/test_t.py::test_3", ("swingbot.core.sizing.cap",))]
    [cand] = retired.find_dead(recs, "planning", repo)
    assert cand.bucket == "RETIRED-DEAD" and cand.removable == 2 and cand.survivor is None
    assert cand.nodeids == ("tests/a/test_s.py::test_1", "tests/a/test_s.py::test_2")
    assert cand.detail == "missing: swingbot.core.gone.f"


def _docs(root: Path) -> None:
    nolift = root / "docs" / "superpowers" / "plans" / "no-lift"
    nolift.mkdir(parents=True)
    for name in ("2026-08-16-v36-level-touch-strength.md", "2026-09-21-v98-downside-coverage_0-index.md",
                 "2026-09-21-v98-downside-coverage_2-wiring-and-verification.md", "2026-10-10-v156-ui.md"):
        (nolift / name).write_text("x")
    claude = root / "docs" / "claude"
    claude.mkdir(parents=True)
    (claude / "backtest-methodology.md").write_text(
        "intro\n### Closed pre-registrations — do not re-run these\n\n| Idea | Verdict |\n|---|---|\n"
        "| RSI gate (v84, 2026-09) | NO-LIFT |\n| Fib (v101 rescue) | NO-LIFT |\n\nAfter the table (v999).\n", encoding="utf-8")


def test_witness_stamps_read_no_lift_plans_and_the_closed_table(tmp_path):
    _docs(tmp_path)
    stamps = retired.witness_stamps(tmp_path)
    assert stamps["v36"] == stamps["level_touch_strength"] == "no-lift 2026-08-16-v36-level-touch-strength.md"
    assert stamps["downside_coverage"].startswith("no-lift 2026-09-21-v98-downside-coverage")
    assert stamps["v84"] == stamps["v101"] == "closed pre-registration table"
    assert "ui" not in stamps and "v999" not in stamps  # short slug; line after the table
    assert retired.witness_stamps(tmp_path / "empty") == {}


def test_find_witness_matches_stamps_in_file_stems_and_test_names(tmp_path):
    _docs(tmp_path)
    stamps = retired.witness_stamps(tmp_path)
    recs = [_rec("tests/b/test_v36_touch.py::test_1"), _rec("tests/b/test_v36_touch.py::test_2"),
            _rec("tests/b/test_misc.py::test_v84_gate_blocks"), _rec("tests/b/test_misc.py::test_v840_unrelated"),
            _rec("tests/b/test_downside_coverage_arms.py::test_3"), _rec("tests/b/test_rev2.py::test_4")]
    found = {(c.nodeids, c.detail) for c in retired.find_witness(recs, "backtesting-arms", stamps)}
    assert found == {
        (("tests/b/test_v36_touch.py::test_1", "tests/b/test_v36_touch.py::test_2"),
         "v36 -> no-lift 2026-08-16-v36-level-touch-strength.md"),
        (("tests/b/test_misc.py::test_v84_gate_blocks",), "v84 -> closed pre-registration table"),
        (("tests/b/test_downside_coverage_arms.py::test_3",),
         "downside_coverage -> no-lift 2026-09-21-v98-downside-coverage_0-index.md"),
    }
