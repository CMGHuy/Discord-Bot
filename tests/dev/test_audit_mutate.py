"""v268 audit: mutation spot-check (spec section 1 mutate, section 3 step 3)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import mutate  # noqa: E402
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
