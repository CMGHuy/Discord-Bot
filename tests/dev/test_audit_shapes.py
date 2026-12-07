"""v268 audit: per-test AST records (spec section 1, analyse: shape, outcomes, inputs, imports)."""
from __future__ import annotations

import ast
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import shapes  # noqa: E402


def _fn(src: str, name: str = "test_a"):
    tree = ast.parse(textwrap.dedent(src))
    return next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)


def _same(src_a: str, src_b: str) -> bool:
    return shapes.shape_hash(_fn(src_a)) == shapes.shape_hash(_fn(src_b))


def test_shape_ignores_literals_locals_test_names_and_docstrings():
    a = _fn('''
        def test_a(tmp_path):
            """First case."""
            result = compute(tmp_path, 3, "x")
            assert result == 9
        ''')
    b = _fn('''
        @pytest.mark.slow
        def test_other(tmp_path):
            value = compute(tmp_path, -4, f"y{tmp_path}")
            assert value == 16
        ''', "test_other")
    assert shapes.shape_hash(a) == shapes.shape_hash(b)
    assert len(shapes.shape_hash(a)) == 16


@pytest.mark.parametrize("src_a, src_b", [
    ("def test_a():\n    assert compute(1) == 2\n", "def test_a():\n    assert other(1) == 2\n"),
    ("def test_a(obj):\n    assert obj.alpha == 1\n", "def test_a(obj):\n    assert obj.beta == 1\n"),
    ("def test_a(tmp_path):\n    run(tmp_path)\n", "def test_a(monkeypatch):\n    run(monkeypatch)\n"),
    ("def test_a():\n    assert f(1) == 1\n", "def test_a():\n    assert f(1) != 1\n"),
], ids=["called-function", "attribute", "fixture", "operator"])
def test_shape_keeps_what_distinguishes_tests(src_a, src_b):
    assert not _same(src_a, src_b)


def test_shape_numbers_locals_by_first_binding():
    assert _same("def test_a():\n    x = f()\n    y = g(x)\n    assert y\n",
                 "def test_a():\n    p = f()\n    q = g(p)\n    assert q\n")
    assert not _same("def test_a():\n    x = f()\n    y = g(x)\n    assert y\n",
                     "def test_a():\n    x = f()\n    y = g(x)\n    assert x\n")


def test_asserted_outcomes_cover_assert_raises_and_mock_asserts():
    fn = _fn('''
        def test_a(mock):
            assert run(1) == pytest.approx(2.5)
            with pytest.raises(ValueError, match="bad"):
                run(-1)
            mock.assert_called_once_with(3)
            helper(4)
        ''')
    assert shapes.asserted_outcomes(fn) == frozenset({
        "run(1) == pytest.approx(2.5)",
        "raises:ValueError, match='bad'",
        "mock.assert_called_once_with(3)",
    })


def test_asserted_outcomes_keep_the_compared_values():
    one = shapes.asserted_outcomes(_fn("def test_a():\n    assert f(1) == 2\n"))
    two = shapes.asserted_outcomes(_fn("def test_a():\n    assert f(1) == 3\n"))
    assert one != two


def test_requested_inputs_are_arguments_and_usefixtures():
    fn = _fn('''
        class TestX:
            @pytest.mark.usefixtures("clean_db")
            def test_a(self, tmp_path, value):
                pass
        ''')
    assert shapes.requested_inputs(fn) == frozenset({"tmp_path", "value", "clean_db"})


SAMPLE = '''\
import os
import pytest
from swingbot.core.market import signals
from swingbot.core.scanning.engine import scan, run as run_scan
import swingbot.core.db.engine
from . import helpers

try:
    from swingbot.core.edge.old import gone
except ImportError:
    gone = None

pytestmark = [pytest.mark.slow, pytest.mark.invariant]


def helper():
    from swingbot.core.planning import inside_helper


def test_top(tmp_path):
    from swingbot.core.planning.plan import build
    pytest.importorskip("swingbot.core.edge.maybe")
    assert build(tmp_path) is not None


@pytest.mark.real_engine
class TestGroup:
    @pytest.mark.parametrize("v", [1, 2])
    def test_method(self, v):
        assert v

    class TestInner:
        async def test_deep(self):
            assert True


def not_a_test():
    pass
'''

MODULE_IMPORTS = {
    "swingbot.core.market.signals", "swingbot.core.scanning.engine.scan",
    "swingbot.core.scanning.engine.run", "swingbot.core.db.engine", "swingbot.core.edge.old.gone",
}


@pytest.fixture
def sample_repo(tmp_path):
    (tmp_path / "tests" / "pkg").mkdir(parents=True)
    (tmp_path / "tests" / "pkg" / "test_sample.py").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "tests" / "suites.toml").write_text(
        'max_tests = 10\n[suites.one]\ndescription = "x"\npaths = ["tests/pkg/"]\n', encoding="utf-8")
    return tmp_path


def test_records_for_file_walks_functions_classes_and_nested_classes(sample_repo):
    recs = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert [r.nodeid for r in recs] == [
        "tests/pkg/test_sample.py::test_top",
        "tests/pkg/test_sample.py::TestGroup::test_method",
        "tests/pkg/test_sample.py::TestGroup::TestInner::test_deep",
    ]
    assert [r.cls for r in recs] == [None, "TestGroup", "TestGroup::TestInner"]
    assert {r.path for r in recs} == {"tests/pkg/test_sample.py"}
    assert recs[0].lineno == SAMPLE.splitlines().index("def test_top(tmp_path):") + 1


def test_records_carry_module_class_and_function_markers(sample_repo):
    top, method, deep = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert top.markers == frozenset({"slow", "invariant"})
    assert method.markers == frozenset({"slow", "invariant", "real_engine", "parametrize"})
    assert deep.markers == frozenset({"slow", "invariant", "real_engine"})


def test_records_carry_repo_imports_only(sample_repo):
    top, method, _ = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert method.imports == frozenset(MODULE_IMPORTS)
    assert top.imports == frozenset(MODULE_IMPORTS | {
        "swingbot.core.planning.plan.build", "swingbot.core.edge.maybe"})


def test_records_for_suite_reads_the_manifest(sample_repo):
    recs = shapes.records_for_suite("one", sample_repo)
    assert len(recs) == 3
    with pytest.raises(KeyError, match="unknown suite"):
        shapes.records_for_suite("nope", sample_repo)


def test_records_for_this_repo_find_this_test():
    recs = shapes.records_for_suite("dev-setup")
    ids = [r.nodeid for r in recs]
    assert "tests/dev/test_audit_shapes.py::test_records_for_this_repo_find_this_test" in ids
    assert len(ids) == len(set(ids))
