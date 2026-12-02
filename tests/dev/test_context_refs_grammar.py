"""context_refs.py parses the index's `## Context refs` block (V258-6)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

CodeItem = context_refs.CodeItem
ROW = ("V259-3 | part: 2b | code: pkg/x.py::build_row, +tests/test_x.py "
       "| spec: Data flow; Tests | needs: V259-1, V259-2b")


def _index(*rows: str, info: str = "text") -> str:
    body = "\n".join(rows)
    return f"# Plan\n\n## Context refs\n\n```{info}\n{body}\n```\n\n## Handoff\n\nnone\n"


def _row(task_id: str, code: str = "-"):
    rows, problems = context_refs.parse_refs(_index(f"{task_id} | part: 1 | code: {code} | spec: - | needs: -"))
    assert problems == []
    return rows[0]


def test_a_full_row_is_parsed():
    rows, problems = context_refs.parse_refs(_index(ROW))
    assert problems == []
    assert rows == [context_refs.RefRow(
        "V259-3", "2b",
        (CodeItem("pkg/x.py", "build_row", False, False), CodeItem("tests/test_x.py", None, True, False)),
        ("Data flow", "Tests"), ("V259-1", "V259-2b"))]


def test_every_field_empty_and_part_zero_and_blank_lines():
    rows, problems = context_refs.parse_refs(_index("", "V259-1 | part: 0 | code: - | spec: - | needs: -", "  "))
    assert problems == []
    assert rows == [context_refs.RefRow("V259-1", "0", (), (), ())]


@pytest.mark.parametrize(("raw", "item"), [
    ("a/b.py", CodeItem("a/b.py", None, False, False)),
    ("a/b.py::f", CodeItem("a/b.py", "f", False, False)),
    ("a/b.py::C.m", CodeItem("a/b.py", "C.m", False, False)),
    ("+a/b.py", CodeItem("a/b.py", None, True, False)),
    ("+a/b.py::C", CodeItem("a/b.py", "C", True, False)),
    ("a/b.py::+C.m", CodeItem("a/b.py", "C.m", False, True)),
    ("a\\b.py::f", CodeItem("a/b.py", "f", False, False)),
    ("s.scss::.card", CodeItem("s.scss", ".card", False, False)),
    ("s.scss::%box", CodeItem("s.scss", "%box", False, False)),
    ("s.scss::$gap-2", CodeItem("s.scss", "$gap-2", False, False)),
    ("s.scss::@mixin panel", CodeItem("s.scss", "@mixin panel", False, False)),
])
def test_code_item_forms(raw, item):
    assert context_refs.parse_code_item(raw) == item


@pytest.mark.parametrize("raw", ["", "+", "::f", "a.py::", "a.py::+", "a.py::f(x)", "a.py::a..b",
                                 "a.py::1x", "+a.py::+f", "++a.py", "`a.py`"])
def test_malformed_code_items_raise(raw):
    with pytest.raises(context_refs.RefsError):
        context_refs.parse_code_item(raw)


@pytest.mark.parametrize(("row", "needle"), [
    ("V259-1 | part: 1 | code: - | spec: -", "expected an id and 4 fields"),
    ("V259-1 | part: 1 | code: - | needs: - | spec: -", "expected `spec: <value>`"),
    ("V259-1 | part: 1 | code: | spec: - | needs: -", "expected `code: <value>`"),
    ("V259-1 | part: two | code: - | spec: - | needs: -", "part `two`"),
    ("V259-1 | part: 1 | code: a.py,, b.py | spec: - | needs: -", "an empty entry"),
    ("V259-1 | part: 1 | code: a.py::f( | spec: - | needs: -", "malformed symbol"),
    ("V259-1 | part: 1 | code: - | spec: - | needs: later", "needs `later`"),
    ("lower-1 | part: 1 | code: - | spec: - | needs: -", "does not start with a task id"),
])
def test_a_malformed_row_is_one_problem_and_the_rest_still_parse(row, needle):
    rows, problems = context_refs.parse_refs(_index(row, ROW))
    assert [r.task_id for r in rows] == ["V259-3"]
    assert len(problems) == 1 and needle in problems[0]


def test_a_duplicate_row_is_a_problem_and_the_first_wins():
    second = ROW.replace("part: 2b", "part: 3")
    rows, problems = context_refs.parse_refs(_index(ROW, second))
    assert [r.part for r in rows] == ["2b"]
    assert problems == ["context refs: duplicate row for V259-3"]


@pytest.mark.parametrize(("text", "needle"), [
    ("# Plan\n", "no `## Context refs` section"),
    ("# Plan\n\n```md\n## Context refs\n```\n", "no `## Context refs` section"),
    ("## Context refs\n\nnothing\n", "found 0"),
    (_index(ROW, info="python"), "found 0"),
    ("## Context refs\n\n```text\n" + ROW + "\n", "unclosed"),
    (_index(ROW).replace("## Handoff", "```text\n```\n\n## Handoff"), "found 2"),
])
def test_block_defects_give_no_rows_and_one_problem(text, needle):
    rows, problems = context_refs.parse_refs(text)
    assert rows == [] and len(problems) == 1 and needle in problems[0]


def test_a_longer_fence_keeps_an_inner_fence_and_heading_hidden():
    text = "# Plan\n\n````md\n```\n## Context refs\n```\n````\n"
    rows, problems = context_refs.parse_refs(text)
    assert rows == [] and problems == ["context refs: no `## Context refs` section"]


def test_the_section_ends_at_the_next_heading():
    text = _index(ROW) + "\n```text\nnot a row\n```\n"
    rows, problems = context_refs.parse_refs(text)
    assert problems == [] and [r.task_id for r in rows] == ["V259-3"]


def test_crlf_index_parses():
    rows, problems = context_refs.parse_refs(_index(ROW).replace("\n", "\r\n"))
    assert problems == [] and rows[0].needs == ("V259-1", "V259-2b")


def test_row_for_falls_back_from_b_only():
    rows = [_row("V259-1"), _row("V259-2"), _row("V259-2b")]
    assert context_refs.row_for(rows, "V259-1b") is rows[0]
    assert context_refs.row_for(rows, "V259-2b") is rows[2]
    assert context_refs.row_for(rows, "V259-1c") is None
    assert context_refs.row_for(rows, "V259-9b") is None


def test_marks_are_plan_wide():
    rows = [_row("V259-1", "+new.py::C, old.py::+added"), _row("V259-2", "new.py::C.m, old.py::added")]
    marks = context_refs.plan_marks(rows)
    assert marks.files == {"new.py"} and marks.symbols == {("old.py", "added")}
    assert all(context_refs.is_marked(item, marks) for item in rows[1].code)


@pytest.mark.parametrize(("raw", "marked"), [
    ("new.py", True), ("new.py::anything", True), ("old.py::added", True), ("old.py::added.method", True),
    ("old.py", False), ("old.py::other", False), ("old.py::addedX", False), ("else.py::added", False),
])
def test_is_marked(raw, marked):
    marks = context_refs.Marks(frozenset({"new.py"}), frozenset({("old.py", "added")}))
    assert context_refs.is_marked(context_refs.parse_code_item(raw), marks) is marked
