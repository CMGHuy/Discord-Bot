"""v268 audit: per-test coverage footprints (spec section 1, analyse: footprint).

The schema assumption is pinned twice: by a hand-built SQLite file, and by a
file coverage.py itself writes (and, marked slow, by a real pytest-cov + xdist run)."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import footprint  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402

SCHEMA = """
create table file (id integer primary key, path text);
create table context (id integer primary key, context text);
create table arc (file_id integer, context_id integer, fromno integer, tono integer);
create table line_bits (file_id integer, context_id integer, numbits blob);
"""


def _db(path: Path, files: dict[int, str], contexts: dict[int, str], arcs=(), bits=()) -> Path:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("insert into file values (?, ?)", files.items())
    con.executemany("insert into context values (?, ?)", contexts.items())
    con.executemany("insert into arc values (?, ?, ?, ?)", arcs)
    con.executemany("insert into line_bits values (?, ?, ?)", bits)
    con.commit()
    con.close()
    return path


@pytest.mark.parametrize("context, expected", [
    ("tests/a/test_x.py::test_one|run", "tests/a/test_x.py::test_one"),
    ("tests/a/test_x.py::test_one|setup", "tests/a/test_x.py::test_one"),
    ("tests/a/test_x.py::TestK::test_two[case-1]|teardown", "tests/a/test_x.py::TestK::test_two"),
    ("tests/a/test_x.py::test_p[a|b]|run", "tests/a/test_x.py::test_p"),
    ("tests/a/test_x.py::test_plain", "tests/a/test_x.py::test_plain"),
    ("", None),
], ids=["run", "setup", "class-param-teardown", "pipe-in-param", "no-phase", "empty"])
def test_context_nodeid_merges_phases_and_parametrize_cases(context, expected):
    assert footprint.context_nodeid(context) == expected


def test_arcs_give_lines_and_merge_phases_params_and_drop_outside_files(tmp_path):
    src = tmp_path / "swingbot" / "m.py"
    files = {1: str(src), 2: str(tmp_path.parent / "elsewhere.py")}
    contexts = {1: "", 2: "tests/t.py::test_a|run", 3: "tests/t.py::test_a[2]|setup",
                4: "tests/t.py::test_b|run"}
    arcs = [(1, 1, -1, 1), (1, 2, 1, 2), (1, 3, 2, -1), (2, 2, 5, 6), (1, 4, 1, 3)]
    fps = footprint.load_footprints(_db(tmp_path / "c.db", files, contexts, arcs), repo=tmp_path)
    assert set(fps) == {"tests/t.py::test_a", "tests/t.py::test_b"}
    assert fps["tests/t.py::test_a"] == Footprint(
        lines=frozenset({("swingbot/m.py", 1), ("swingbot/m.py", 2)}),
        arcs=frozenset({("swingbot/m.py", 1, 2), ("swingbot/m.py", 2, -1)}))
    assert footprint.suite_union(tmp_path / "c.db", repo=tmp_path).arcs >= {("swingbot/m.py", -1, 1)}


def test_line_bits_are_decoded_when_the_data_has_no_arcs(tmp_path):
    files = {1: str(tmp_path / "scripts" / "s.py")}
    contexts = {1: "tests/t.py::test_a|run"}
    bits = [(1, 1, bytes([0b00000110, 0b00000001]))]  # lines 1, 2 and 8
    fps = footprint.load_footprints(_db(tmp_path / "c.db", files, contexts, bits=bits), repo=tmp_path)
    assert fps["tests/t.py::test_a"].lines == {("scripts/s.py", 1), ("scripts/s.py", 2), ("scripts/s.py", 8)}


def test_footprint_algebra_and_by_module():
    a = Footprint(frozenset({("x.py", 1)}), frozenset({("x.py", 1, 2)}))
    b = Footprint(frozenset({("y.py", 3)}), frozenset())
    both = a.union(b)
    assert a.issubset(both) and not both.issubset(a)
    assert footprint.EMPTY.is_empty() and not a.is_empty()
    assert both.size() == 3
    assert footprint.by_module(both) == {"x.py": a, "y.py": b}


def test_union_of_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        footprint.union_of([tmp_path / "absent.coverage"], repo=tmp_path)


def test_a_file_written_by_coverage_itself_is_read(tmp_path):
    coverage = pytest.importorskip("coverage")
    src = str(tmp_path / "swingbot" / "m.py")
    data = coverage.CoverageData(basename=str(tmp_path / "real.coverage"))
    data.set_context("tests/t.py::test_a|run")
    data.add_arcs({src: {(-1, 1), (1, 2), (2, -1)}})
    data.set_context("tests/t.py::test_b|run")
    data.add_arcs({src: {(-1, 1), (1, -1)}})
    data.write()
    fps = footprint.load_footprints(tmp_path / "real.coverage", repo=tmp_path)
    assert fps["tests/t.py::test_b"].issubset(fps["tests/t.py::test_a"]) is False
    assert ("swingbot/m.py", 2) in fps["tests/t.py::test_a"].lines
    assert footprint.union_of([tmp_path / "real.coverage"], repo=tmp_path).lines == {
        ("swingbot/m.py", 1), ("swingbot/m.py", 2)}


def _clean_env(cov: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("COV_CORE_", "PYTEST_XDIST_", "COVERAGE_")) and k != "PYTEST_ADDOPTS"}
    return {**env, "COVERAGE_FILE": str(cov)}


@pytest.mark.slow
def test_pytest_cov_under_xdist_records_one_context_per_test(tmp_path):
    pytest.importorskip("pytest_cov")
    pytest.importorskip("xdist")
    (tmp_path / "pytest.ini").write_text("[pytest]\npythonpath = .\n")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "m.py").write_text(
        "def sign(x):\n    if x < 0:\n        return -1\n    return 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text(
        "import pytest\nfrom pkg.m import sign\n\n\ndef test_neg():\n    assert sign(-2) == -1\n\n\n"
        "@pytest.mark.parametrize('x', [1, 2])\ndef test_pos(x):\n    assert sign(x) == 1\n")
    cov = tmp_path / "out.coverage"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-n", "2",
         "--cov=pkg", "--cov-branch", "--cov-context=test", "--cov-report=", "-q", "tests"],
        cwd=tmp_path, env=_clean_env(cov), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    fps = footprint.load_footprints(cov, repo=tmp_path)
    assert set(fps) == {"tests/test_m.py::test_neg", "tests/test_m.py::test_pos"}
    assert ("pkg/m.py", 3) in fps["tests/test_m.py::test_neg"].lines
    assert ("pkg/m.py", 3) not in fps["tests/test_m.py::test_pos"].lines
    assert ("pkg/m.py", 4) in fps["tests/test_m.py::test_pos"].lines
    assert ("pkg/m.py", 1) in footprint.suite_union(cov, repo=tmp_path).lines  # import time, no test
