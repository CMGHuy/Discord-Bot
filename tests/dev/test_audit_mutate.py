"""v268 audit: mutation spot-check (spec section 1 mutate, section 3 step 3)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import coverage
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, mutate  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402
from testaudit.mutate import Mutant  # noqa: E402

SRC = '''def sign(x):
    if x < 0:
        return -1
    return 1


def ok(flag, items):
    if not flag:
        return None
    while True:
        break
    label = "é" if len(items) > 2 else ""
    return f"{len(items) + 1}"


def wrap(flag):
    if flag:
        return 1
    return 0
'''

CASES = [
    (2, "compare", "    if (not (x < 0)):\n"),
    (2, "negate", None),
    (2, "const_pm1", "    if x < 1:\n"),
    (2, "return_none", None),
    (3, "return_none", "        return None\n"),
    (3, "const_pm1", "        return -2\n"),
    (4, "compare", None),
    (8, "negate", "    if (flag):\n"),
    (9, "return_none", "        return 0\n"),
    (10, "negate", "    while False:\n"),
    (12, "compare", '    label = "é" if (not (len(items) > 2)) else ""\n'),
    (12, "const_pm1", '    label = "é" if len(items) > 3 else ""\n'),
    (12, "negate", None),
    (13, "const_pm1", None),
    (13, "return_none", "    return None\n"),
    (17, "negate", "    if (not (flag)):\n"),
    (18, "const_pm1", "        return 2\n"),
    (5, "compare", None),
    (99, "compare", None),
]


@pytest.mark.parametrize("line, op, expected", CASES, ids=[f"{c[0]}-{c[1]}" for c in CASES])
def test_mutate_source_splices_one_line_and_keeps_every_other(line, op, expected):
    out = mutate.mutate_source(SRC, line, op)
    if expected is None:
        assert out is None
        return
    before, after = SRC.splitlines(keepends=True), out.splitlines(keepends=True)
    assert after[line - 1] == expected
    assert after[:line - 1] + after[line:] == before[:line - 1] + before[line:]


def test_mutate_source_rejects_unknown_operators_and_unparsable_source():
    with pytest.raises(ValueError):
        mutate.mutate_source(SRC, 2, "swap_args")
    assert mutate.mutate_source("def (:\n", 1, "compare") is None


def test_mutate_source_skips_a_non_finite_constant_that_would_print_as_a_name():
    # 1e999 + 1 reprs as `inf`, which parses but raises NameError on import: a false kill.
    assert mutate.mutate_source("x = 1e999\n", 1, "const_pm1") is None


def test_mutate_source_rejects_a_splice_that_is_not_valid_python(monkeypatch):
    monkeypatch.setitem(mutate._RULES, "compare", lambda nodes, text, tests: (nodes[0], "not ("))
    assert mutate.mutate_source(SRC, 2, "compare") is None


def lines_fp(path: str, lines) -> Footprint:
    return Footprint(frozenset((path, n) for n in lines), frozenset())


M_LINES = lines_fp("swingbot/m.py", range(1, 20))


@pytest.fixture
def tree(tmp_path):
    """A miniature repo: a swingbot package, a scripts file and bot.py."""
    (tmp_path / "swingbot" / "sub").mkdir(parents=True)
    (tmp_path / "swingbot" / "__init__.py").write_text("")
    (tmp_path / "swingbot" / "m.py").write_text(SRC, encoding="utf-8")
    (tmp_path / "swingbot" / "sub" / "x.py").write_text("Y = 1\n")
    (tmp_path / "swingbot" / "__pycache__").mkdir()
    (tmp_path / "swingbot" / "__pycache__" / "m.cpython-311.pyc").write_bytes(b"stale")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "s.py").write_text("X = 1 < 2\n")
    (tmp_path / "bot.py").write_text("LIMIT = 5\n")
    return tmp_path


def test_pick_mutants_is_deterministic_and_mutates_only_production_lines(tree):
    fp = M_LINES.union(lines_fp("scripts/s.py", [1])).union(lines_fp("swingbot/gone.py", [1]))
    picked = mutate.pick_mutants(fp, repo=tree)
    assert picked == mutate.pick_mutants(fp, repo=tree)
    assert len(picked) == 11  # every line of SRC some operator applies to; under the cap of 12
    assert {m.path for m in picked} == {"swingbot/m.py"}
    assert len({m.line for m in picked}) == len(picked)  # one mutant per line
    assert all(mutate.mutate_source(SRC, m.line, m.operator) is not None for m in picked)
    assert mutate.pick_mutants(lines_fp("scripts/s.py", [1]), repo=tree) == []
    assert len(mutate.pick_mutants(M_LINES, repo=tree, minimum=1)) == mutate.CANDIDATES_PER_MINIMUM
    assert mutate.pick_mutants(lines_fp("bot.py", [1]), repo=tree) == [Mutant("bot.py", 1, "const_pm1")]


def test_build_overlay_copies_the_package_mutates_one_file_and_restores_the_last(tree):
    work = tree / "work"
    overlay = mutate.build_overlay(Mutant("swingbot/m.py", 2, "compare"), work, repo=tree)
    assert overlay == work / "overlay"
    assert "if (not (x < 0)):" in (overlay / "swingbot" / "m.py").read_text(encoding="utf-8")
    assert (overlay / "swingbot" / "sub" / "x.py").is_file()
    assert not (overlay / "swingbot" / "__pycache__").exists()
    assert (tree / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC  # the tree is never touched
    mutate.build_overlay(Mutant("swingbot/m.py", 3, "const_pm1"), work, repo=tree)
    text = (overlay / "swingbot" / "m.py").read_text(encoding="utf-8")
    assert "if x < 0:" in text and "return -2" in text
    mutate.build_overlay(Mutant("bot.py", 1, "const_pm1"), work, repo=tree)
    assert (overlay / "bot.py").read_text() == "LIMIT = 6\n"
    assert (overlay / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC
    with pytest.raises(ValueError):
        mutate.build_overlay(Mutant("swingbot/m.py", 5, "compare"), work, repo=tree)


def test_node_passes_runs_pytest_with_the_overlay_first(tmp_path, monkeypatch):
    seen, rcs = {}, [0, 1]

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, rcs.pop(0))
    monkeypatch.setattr(subprocess, "run", fake_run)
    overlay = tmp_path / "overlay"
    assert mutate.node_passes("tests/t.py::test_a", overlay, repo=tmp_path) is True
    cmd = seen["cmd"]
    assert cmd[1:4] == ["-P", "-m", "pytest"] and cmd[-1] == "tests/t.py::test_a"
    assert {"--import-mode=append", "addopts=", "no:cacheprovider"} <= set(cmd)
    assert seen["env"]["PYTHONPATH"] == f"{overlay.resolve()}{os.pathsep}{tmp_path.resolve()}"
    assert seen["env"]["PYTHONDONTWRITEBYTECODE"] == "1" and seen["env"]["PYTHONHASHSEED"] == "0"
    assert seen["cwd"] == tmp_path
    assert mutate.node_passes("tests/t.py::test_a", None, repo=tmp_path) is False
    assert seen["env"]["PYTHONPATH"] == str(tmp_path.resolve())

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert mutate.node_passes("tests/t.py::test_a", overlay, repo=tmp_path) is False


@pytest.fixture
def runner(tree, monkeypatch):
    """node_passes stand-in: `sees`/`strong` fail on any mutant, `weak`/`blind` never, `broken` always."""
    calls = []

    def fake(nodeid, overlay, repo=None):
        mutated = (overlay / "swingbot" / "m.py").read_text(encoding="utf-8") != SRC
        calls.append((nodeid, mutated))
        return {"sees": not mutated, "strong": not mutated, "weak": True, "blind": True, "broken": False}[nodeid]
    monkeypatch.setattr(mutate, "node_passes", fake)
    return calls


def test_pass_when_the_survivor_kills_every_counting_mutant(tree, runner):
    result = mutate.mutate_pair("sees", "strong", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed, len(result.mutants)) == ("pass", 3, 3, 3)
    assert runner[:2] == [("sees", False), ("strong", False)]  # the unmutated control comes first
    assert (tree / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC


def test_fail_when_the_survivor_misses_a_counting_mutant(tree, runner):
    result = mutate.mutate_pair("sees", "weak", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed, len(result.mutants)) == ("fail", 1, 0, 1)


def test_unprovable_when_the_deleted_test_sees_no_mutant(tree, runner):
    result = mutate.mutate_pair("blind", "strong", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed) == ("unprovable", 0, 0)
    assert result.mutants == mutate.pick_mutants(M_LINES, repo=tree)  # every offered mutant was tried


def test_unprovable_when_the_unmutated_control_fails(tree, runner):
    result = mutate.mutate_pair("sees", "broken", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.mutants) == ("unprovable", 0, [])
    assert runner == [("sees", False), ("broken", False)]


def test_unprovable_without_a_mutable_line_and_nothing_runs(tree, runner):
    result = mutate.mutate_pair("sees", "strong", lines_fp("scripts/s.py", [1]), repo=tree)
    assert (result.verdict, result.mutants) == ("unprovable", []) and runner == []


E2E_MODULE = "def sign(x):\n    if x < 0:\n        return -1\n    return 1\n"
E2E_TESTS = '''from swingbot.m import sign


def test_strict():
    assert sign(-2) == -1
    assert sign(3) == 1


def test_same():
    assert sign(-5) == -1
    assert sign(0) == 1


def test_weak():
    sign(-1)
'''


@pytest.fixture
def mini_repo(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    for package in ("swingbot", "tests"):
        (tmp_path / package).mkdir()
        (tmp_path / package / "__init__.py").write_text("")
    (tmp_path / "swingbot" / "m.py").write_text(E2E_MODULE)
    (tmp_path / "tests" / "test_m.py").write_text(E2E_TESTS)
    return tmp_path


@pytest.mark.slow
@pytest.mark.parametrize("deleted, survivor, verdict", [
    ("tests/test_m.py::test_strict", "tests/test_m.py::test_same", "pass"),
    ("tests/test_m.py::test_strict", "tests/test_m.py::test_weak", "fail"),
    ("tests/test_m.py::test_weak", "tests/test_m.py::test_strict", "unprovable"),
], ids=["survivor-kills", "survivor-blind", "deleted-blind"])
def test_mutate_pair_end_to_end_with_real_pytest_runs(mini_repo, deleted, survivor, verdict):
    """Real subprocess runs: proves the overlay shadows the package (else every verdict is unprovable)."""
    result = mutate.mutate_pair(deleted, survivor, lines_fp("swingbot/m.py", [1, 2, 3, 4]), repo=mini_repo)
    assert result.verdict == verdict, result
    assert (mini_repo / "swingbot" / "m.py").read_text() == E2E_MODULE


def test_cli_mutate_reads_the_deleted_tests_footprint_and_maps_the_verdict(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path)
    assert test_audit.main(["mutate", "a", "b", "--suite", "no-such-suite"]) == 2
    assert test_audit.main(["mutate", "a", "b", "--suite", "config"]) == 2  # no coverage collected yet
    rel = "swingbot/_v268_mutate_fixture.py"  # never created: only its path is recorded
    data = coverage.CoverageData(basename=str(tmp_path / "config.coverage"))
    data.set_context("tests/x/test_c.py::test_old[case-1]|run")
    data.add_arcs({str(REPO / rel): {(-1, 1), (1, 2)}})
    data.write()
    seen, verdicts = [], ["pass", "fail", "unprovable"]

    def fake_pair(deleted, survivor, fp, repo=None):
        seen.append((deleted, survivor, fp))
        return mutate.MutateResult(verdicts.pop(0), 1, 1, [Mutant(rel, 2, "compare")])
    monkeypatch.setattr(mutate, "mutate_pair", fake_pair)
    argv = ["mutate", "tests/x/test_c.py::test_old[case-1]", "tests/x/test_c.py::test_new", "--suite", "config"]
    assert [test_audit.main(argv) for _ in range(3)] == [0, 1, 2]
    deleted, survivor, fp = seen[0]
    assert (deleted, survivor) == ("tests/x/test_c.py::test_old", "tests/x/test_c.py::test_new")
    assert fp.lines == {(rel, 1), (rel, 2)}
    out = capsys.readouterr().out
    assert f"mutant {rel}:2 compare" in out and "UNPROVABLE: counting=1 killed=1" in out
