"""context_refs.py finds Markdown sections and checks refs against ledger and checkout (V258-10)."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

MD = """\
# Title

## 1. First ##

intro

### Deep C#

deep

~~~~md
## Quoted
```
## Still quoted
~~~~

## Second

body

# End

tail
"""


def test_md_headings_skip_fences_and_closing_marks():
    assert context_refs.md_headings(MD) == [
        (1, "Title", 1), (2, "1. First", 3), (3, "Deep C#", 7), (2, "Second", 17), (1, "End", 21)]


def test_md_headings_of_text_without_any():
    assert context_refs.md_headings("") == []
    assert context_refs.md_headings("#tag\n####### seven\n    # code\n") == []


def test_md_section_runs_to_the_next_same_or_higher_heading():
    section = context_refs.md_section(MD, "1. First")
    assert section.startswith("## 1. First ##\n\nintro\n") and section.endswith("## Still quoted\n~~~~\n")
    assert context_refs.md_section(MD, "Deep C#").startswith("### Deep C#\n\ndeep\n")
    assert context_refs.md_section(MD, " Second ") == "## Second\n\nbody\n"
    assert context_refs.md_section(MD, "End") == "# End\n\ntail\n"


@pytest.mark.parametrize("heading", ["Quoted", "first", "First", "", "## Second"])
def test_md_section_missing_is_none(heading):
    assert context_refs.md_section(MD, heading) is None


def test_md_section_takes_the_first_of_two_and_reads_crlf():
    text = "## A\r\n\r\none\r\n\r\n## A\r\n\r\ntwo\r\n"
    assert context_refs.md_section(text, "A") == "## A\n\none\n"


BRIEF = "# Brief\n\n## 4. Test patterns\n\nrun it\n\n### sub\n\nmore\n\n## 6. Traps\n\nnone\n"


def test_brief_section():
    assert context_refs.brief_section(BRIEF, "Test patterns") == "## 4. Test patterns\n\nrun it\n\n### sub\n\nmore\n"
    assert context_refs.brief_section(BRIEF, "Traps") == "## 6. Traps\n\nnone\n"


@pytest.mark.parametrize("text", ["", "## Traps\n", "### 6. Traps\n", "## 6. Trapsy\n", "4. **Traps**\n",
                                  "```\n## 6. Traps\n```\n"])
def test_brief_section_missing_is_none(text):
    assert context_refs.brief_section(text, "Traps") is None


def test_the_markdown_outline_is_its_headings():
    assert context_refs.outline("a.md", BRIEF)[1] == (context_refs.Span(3, 3), "## 4. Test patterns")


def _index(*rows: str) -> str:
    return "## Context refs\n\n```text\n" + "\n".join(rows) + "\n```\n"


def _ref(task_id: str, code: str = "-", spec: str = "-", needs: str = "-") -> str:
    return f"{task_id} | part: 1 | code: {code} | spec: {spec} | needs: {needs}"


def test_grammar_passes_with_a_row_per_ledger_id():
    text = _index(_ref("V259-1"), _ref("V259-2", needs="V259-1"))
    assert context_refs.check_grammar(text, ["V259-1", "V259-2", "V259-2b"]) == []


@pytest.mark.parametrize(("rows", "ledger", "problem"), [
    ([_ref("V259-1")], ["V259-1", "V259-2"], "context refs: no row for V259-2"),
    ([_ref("V259-1")], ["V259-1", "V259-1c"], "context refs: no row for V259-1c"),
    ([_ref("V259-1"), _ref("V259-9")], ["V259-1"], "context refs: row V259-9 is not in the ledger"),
    ([_ref("V259-1", needs="V259-8")], ["V259-1"], "context refs: V259-1 needs unknown task V259-8"),
    ([_ref("V259-1"), _ref("V259-1")], ["V259-1"], "context refs: duplicate row for V259-1"),
])
def test_each_grammar_failure_is_one_problem(rows, ledger, problem):
    assert context_refs.check_grammar(_index(*rows), ledger) == [problem]


def test_a_missing_section_is_one_problem_not_one_per_task():
    assert context_refs.check_grammar("# Plan\n", ["V259-1", "V259-2"]) == [
        "context refs: no `## Context refs` section"]


def test_a_malformed_row_is_reported_with_the_rest():
    problems = context_refs.check_grammar(_index(_ref("V259-1"), "V259-2 | nonsense"), ["V259-1", "V259-2"])
    assert len(problems) == 2 and problems[1] == "context refs: no row for V259-2"


@pytest.fixture
def root(tmp_path):
    files = {"pkg/x.py": "def f():\n    pass\n", "pkg/bad.py": "def (:\n", "pkg/latin.py": None,
             "web/x.ts": "const a = 1;\n", "data/d.py": "x = 1\n", "gone.py": "x = 1\n"}
    for rel, text in files.items():
        target = tmp_path / rel
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(b"x = '\xff'\n" if text is None else text.encode("utf-8"))
    for args in (("init", "-q"), ("add", "-f", ".")):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)
    (tmp_path / "gone.py").unlink()
    return tmp_path


def _resolve(root: Path, *rows: str) -> list[str]:
    parsed, problems = context_refs.parse_refs(_index(*rows))
    assert problems == []
    return context_refs.check_resolution(parsed, root, "# Spec\n\n## Data flow\n\n## Tests\n")


@pytest.mark.parametrize("code", [
    "-", "pkg/x.py", "pkg/x.py::f", "+new.py", "+new.py::C", "pkg/x.py::+g", "web/x.ts", "web/x.ts::anything",
    "data/d.py", "data/d.py::nope", "+new.py::C, new.py::D", "pkg/x.py::+C, pkg/x.py::C.m", "pkg/bad.py",
])
def test_resolvable_items_pass(root, code):
    assert _resolve(root, _ref("V259-1", code)) == []


@pytest.mark.parametrize(("code", "needle"), [
    ("nope.py", "nope.py: no such file"),
    ("nope.py::+f", "nope.py: no such file"),
    ("gone.py", "gone.py: no such file"),
    ("pkg", "pkg: no such file"),
    ("pkg/x.py::g", "pkg/x.py::g: no such symbol"),
    ("pkg/x.py::f.inner", "pkg/x.py::f.inner: no such symbol"),
    ("pkg/bad.py::f", "not parsable as Python"),
    ("pkg/latin.py::x", "not UTF-8"),
])
def test_each_unresolved_item_is_one_problem(root, code, needle):
    problems = _resolve(root, _ref("V259-1", code))
    assert len(problems) == 1 and problems[0].startswith("context refs: V259-1: ") and needle in problems[0]


def test_a_mark_in_one_row_covers_another_row(root):
    assert _resolve(root, _ref("V259-1", "+new.py"), _ref("V259-2", "new.py::f")) == []


def test_spec_headings(root):
    assert _resolve(root, _ref("V259-1", spec="Data flow; Tests; Spec")) == []
    assert _resolve(root, _ref("V259-1", spec="Data flow; Nope")) == [
        "context refs: V259-1: spec has no heading `Nope`"]


def test_a_root_outside_git_is_one_problem(tmp_path):
    assert "not a git checkout" in context_refs.check_resolution([], tmp_path, "")[0]
