"""v268 audit: analysis (exclusions applied), analysis.json, ranked report.md, suite order."""
from __future__ import annotations

import json
import sqlite3
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, report  # noqa: E402
from testaudit.buckets import Candidate  # noqa: E402
from testaudit.protect import KeepList  # noqa: E402

ONE = '''
    import pytest

    def test_add_one():
        assert add(1) == 2

    def test_add_two():
        assert add(2) == 3

    @pytest.mark.invariant
    def test_add_three():
        assert add(3) == 4

    def test_dup_a():
        x = f()
        assert x == 1

    def test_dup_b():
        x = f()
        y = 0
        assert x == 1
'''


@pytest.fixture
def audit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path / "audit")
    return tmp_path / "audit"


@pytest.fixture
def repo(tmp_path, audit_dir):
    root = tmp_path / "repo"
    (root / "tests" / "alpha").mkdir(parents=True)
    (root / "tests" / "suites.toml").write_text(
        'max_tests = 50\n[suites.alpha]\ndescription = "a"\npaths = ["tests/alpha/"]\n')
    (root / "tests" / "alpha" / "test_one.py").write_text(textwrap.dedent(ONE))
    (root / "tests" / "alpha" / "test_old.py").write_text(
        "from swingbot.gone import thing\n\n\ndef test_thing():\n    assert thing\n")
    (root / "tests" / "alpha" / "test_v36_touch.py").write_text("def test_touch():\n    assert touch()\n")
    nolift = root / "docs" / "superpowers" / "plans" / "no-lift"
    nolift.mkdir(parents=True)
    (nolift / "2026-08-16-v36-level-touch-strength.md").write_text("x")
    audit_dir.mkdir()
    con = sqlite3.connect(audit_dir / "alpha.coverage")
    con.executescript("create table file (id integer primary key, path text);"
                      "create table context (id integer primary key, context text);"
                      "create table arc (file_id integer, context_id integer, fromno integer, tono integer);")
    con.execute("insert into file values (1, ?)", (str(root / "swingbot" / "core" / "f.py"),))
    con.executemany("insert into context values (?, ?)", [
        (1, "tests/alpha/test_one.py::test_dup_a|run"), (2, "tests/alpha/test_one.py::test_dup_b|run")])
    con.executemany("insert into arc values (?, ?, ?, ?)", [(1, 1, 1, 2), (1, 2, 1, 2)])
    con.commit()
    con.close()
    return root


def _by_bucket(cands):
    return {c.bucket: c for c in cands}


def test_analyse_suite_finds_every_bucket_and_drops_protected_tests(repo):
    found = _by_bucket(report.analyse_suite("alpha", KeepList(), repo))
    assert set(found) == {"RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "DUP"}
    assert found["PARAM"].nodeids == ("tests/alpha/test_one.py::test_add_one",
                                      "tests/alpha/test_one.py::test_add_two")  # invariant test dropped
    assert found["PARAM"].removable == 1
    assert found["DUP"].nodeids == ("tests/alpha/test_one.py::test_dup_b",)
    assert found["DUP"].survivor == "tests/alpha/test_one.py::test_dup_a"
    assert found["RETIRED-DEAD"].detail == "missing: swingbot.gone.thing"
    assert found["RETIRED-WITNESS"].nodeids == ("tests/alpha/test_v36_touch.py::test_touch",)


def test_keep_entries_and_missing_coverage_shrink_the_analysis(repo, audit_dir):
    keep = KeepList({}, {"tests/alpha/test_old.py": "reviewed: guards an optional import"}, {})
    (audit_dir / "alpha.coverage").unlink()
    found = _by_bucket(report.analyse_suite("alpha", keep, repo))
    assert set(found) == {"RETIRED-WITNESS", "PARAM"}


def test_analyse_merges_into_analysis_json_and_round_trips(audit_dir, monkeypatch):
    cand = Candidate("PARAM", "alpha", ("t::a", "t::b"), None, 1, "shape s")
    monkeypatch.setattr(report, "load_keep", lambda: KeepList())
    monkeypatch.setattr(report, "analyse_suite", lambda suite, keep: [cand] if suite == "alpha" else [])
    audit_dir.mkdir()
    (audit_dir / "analysis.json").write_text(json.dumps({"generated": "x", "suites": {
        "beta": [Candidate("DUP", "beta", ("u::a",), "u::b", 1, "d").to_dict()]}}))
    assert report.analyse(["alpha"]) == {"alpha": [cand]}
    loaded = report.load_analysis()
    assert loaded["alpha"] == [cand] and loaded["beta"][0].survivor == "u::b"


def test_suite_order_ranks_by_removable_then_name():
    analysis = {"b": [Candidate("DUP", "b", ("x",), "y", 1, "")], "a": [], "c": [
        Candidate("PARAM", "c", ("p", "q", "r"), None, 2, "")], "d": [Candidate("DUP", "d", ("z",), "y", 1, "")]}
    assert report.suite_order(analysis) == [("c", 2), ("b", 1), ("d", 1), ("a", 0)]


def test_render_report_ranks_suites_lists_buckets_and_escapes_pipes():
    analysis = {"alpha": [Candidate("PARAM", "alpha", ("t.py::a", "t.py::b", "t.py::c"), None, 2, "shape s|1"),
                          Candidate("DUP", "alpha", ("t.py::d",), "t.py::e", 1, "identical")],
                "beta": []}
    text = report.render_report(analysis, missing_coverage=["beta"])
    assert "DUP/SUBSUMED not computed (no coverage data): beta" in text
    assert "| 1 | alpha | 3 | 0 | 0 | 2 | 0 | 1 | 0 |" in text
    assert "## alpha — 3 removable" in text and "## beta — 0 removable" in text
    assert "### PARAM (2 removable)" in text and "t.py::a<br>t.py::b<br>t.py::c" in text
    assert "shape s\|1" in text and "### SUBSUMED (0 removable)\n\n_no candidates_" in text
    assert text.index("## alpha") < text.index("## beta")


def test_cli_report_needs_an_analysis_then_writes_report_md(audit_dir, capsys):
    assert test_audit.main(["report"]) == 1
    assert "run `analyse` first" in capsys.readouterr().out
    audit_dir.mkdir()
    (audit_dir / "analysis.json").write_text(json.dumps({"generated": "x", "suites": {"alpha": []}}))
    assert test_audit.main(["report", "--top", "1"]) == 0
    assert (audit_dir / "report.md").read_text(encoding="utf-8").startswith("# v268 test audit report")
    assert test_audit.main(["analyse", "no-such-suite"]) == 2
