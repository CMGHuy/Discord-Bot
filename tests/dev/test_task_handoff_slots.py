"""task_handoff.py finds sections and slots fence-aware, inside their own section (v258)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "task_handoff", ROOT / "scripts" / "dev" / "task_handoff.py")
task_handoff = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(task_handoff)

FENCE = "`" * 3
PREFLIGHT = task_handoff.PREFLIGHT_SLOT
CODE = task_handoff.CODE_SLOT
QUOTE = f"{FENCE}text\n## Preflight\n\n{PREFLIGHT}\n\n## Code\n\n{CODE}\n{FENCE}"


def _handoff(task: str = "Do it.", preflight: str = PREFLIGHT, code: str = CODE) -> str:
    return (f"# Handoff: Task V300-1\n\n## Task\n\n### Task V300-1: t\n\n{task}\n\n"
            f"## Deliverables\n\n- D1 x\n\n## Environment\n\n- env\n\n"
            f"## Preflight\n\n{preflight}\n\n## Code\n\n{code}\n")


def _preflight_open(text: str) -> bool:
    return task_handoff.slot_open(text, "Preflight", PREFLIGHT)


def _code_open(text: str) -> bool:
    return task_handoff.slot_open(text, "Code", CODE)


def test_section_bounds_run_from_the_heading_to_the_next_heading():
    lines = ["# H", "", "## Task", "", "body", "", "## Code", "", "x"]
    assert task_handoff.section_bounds(lines, "Task") == (2, 6)
    assert task_handoff.section_bounds(lines, "Code") == (6, 9)


@pytest.mark.parametrize("lines", [
    [],
    ["# H", "", "text"],
    ["## Coded", "", "x"],
    ["### Code", "", "x"],
    [FENCE, "## Code", FENCE],
])
def test_section_bounds_is_none_without_the_section(lines):
    assert task_handoff.section_bounds(lines, "Code") is None


def test_section_bounds_skips_headings_inside_a_fence():
    lines = task_handoff._lines(_handoff(task=QUOTE))
    start, end = task_handoff.section_bounds(lines, "Task")
    assert lines[start] == "## Task" and lines[end] == "## Deliverables"
    start, _ = task_handoff.section_bounds(lines, "Code")
    assert start == len(lines) - 4


def test_section_bounds_is_none_when_a_fence_never_closes():
    lines = task_handoff._lines(_handoff(code=f"{FENCE}python\nx = 1"))
    assert task_handoff.section_bounds(lines, "Preflight") is None


def test_both_slots_are_open_in_a_fresh_handoff():
    assert _preflight_open(_handoff()) and _code_open(_handoff())


def test_crlf_and_blank_lines_do_not_close_a_slot():
    text = _handoff(preflight=f"\n{PREFLIGHT}\n\n").replace("\n", "\r\n")
    assert _preflight_open(text) and _code_open(text)


def test_each_slot_is_judged_alone():
    text = _handoff(code=f"### `a.py:1-1 (blob abc)`\n\n{FENCE}\nx\n{FENCE}")
    assert _preflight_open(text) and not _code_open(text)
    text = _handoff(preflight="3a CONFIRMED")
    assert _code_open(text) and not _preflight_open(text)


@pytest.mark.parametrize("text", [
    _handoff(task=QUOTE, preflight="3a CONFIRMED"),
    _handoff(task=f"Edit the line\n{PREFLIGHT}\nof the file.", preflight="3a CONFIRMED"),
    _handoff(preflight="3a CONFIRMED", code=QUOTE),
    _handoff(preflight=f"3a CONFIRMED\n\n{PREFLIGHT}"),
    _handoff(preflight=f"{FENCE}\n{PREFLIGHT}\n{FENCE}"),
    _handoff(preflight=f"Keeps {PREFLIGHT} in prose"),
    _handoff(preflight=""),
    _handoff(task=f"{FENCE}python\nnever closed"),
    "# Handoff: Task V300-1\n\n## Task\n\nno other section\n",
    "",
])
def test_a_filled_or_unreadable_preflight_is_not_open(text):
    assert not _preflight_open(text)


def test_a_quoted_slot_does_not_hide_an_open_one():
    assert _preflight_open(_handoff(task=QUOTE, code=QUOTE))


def _guard(tmp_path, text: str) -> Path:
    target = tmp_path / "task-V300-1-handoff.md"
    target.write_text(text, encoding="utf-8")
    return target


def test_guard_passes_when_there_is_no_handoff(tmp_path):
    task_handoff._refuse_filled(tmp_path / "absent.md")


@pytest.mark.parametrize("text", [
    _handoff(),
    _handoff(code="### `a.py:1-1 (blob abc)`"),
    _handoff(task=QUOTE),
])
def test_guard_lets_an_open_preflight_be_regenerated(tmp_path, text):
    task_handoff._refuse_filled(_guard(tmp_path, text))


@pytest.mark.parametrize("text", [
    _handoff(preflight="3a CONFIRMED"),
    _handoff(task=QUOTE, preflight="3a CONFIRMED"),
    _handoff(preflight="3a CONFIRMED", code=QUOTE),
    _handoff(task=f"{FENCE}python\nnever closed"),
    "not a handoff\n",
])
def test_guard_refuses_when_preflight_is_not_open(tmp_path, text):
    target = _guard(tmp_path, text)
    with pytest.raises(task_handoff.HandoffError, match="already filled"):
        task_handoff._refuse_filled(target)
    assert target.read_text(encoding="utf-8") == text


LINE_PREFIX = "- Code starts at line "


def _render(task: str = "Do it.", environment: str = "- env\n", count: int = 1) -> list[str]:
    items = [task_handoff.Deliverable(f"D{n}", "x") for n in range(1, count + 1)]
    text = task_handoff.render_handoff(f"### Task V300-1: t\n\n{task}\n", items, environment)
    return text.split("\n")


def _named_line(lines: list[str]) -> int:
    return int(next(line for line in lines if line.startswith(LINE_PREFIX))[len(LINE_PREFIX):])


@pytest.mark.parametrize("kwargs", [
    {},
    {"task": QUOTE},
    {"task": "many\n" * 400},
    {"task": f"{FENCE}python\nnever closed"},
    {"environment": "- a\n- b\n- c\n"},
    {"environment": ""},
    {"count": 120},
])
def test_environment_names_the_line_of_the_code_heading(kwargs):
    lines = _render(**kwargs)
    number = _named_line(lines)
    assert lines[number - 1] == "## Code"
    assert lines[number:] == ["", CODE, ""]


def test_the_code_line_is_the_last_line_of_environment():
    lines = _render(environment="- a\n- b\n")
    start, end = task_handoff.section_bounds(lines, "Environment")
    body = [line for line in lines[start + 1:end] if line]
    assert body[:2] == ["- a", "- b"] and len(body) == 3
    assert body[2].startswith(LINE_PREFIX)


def test_a_task_quoting_the_code_line_does_not_move_it():
    lines = _render(task=f"Text:\n\n{LINE_PREFIX}3\n")
    start, end = task_handoff.section_bounds(lines, "Environment")
    number = _named_line(lines[start:end])
    assert lines[number - 1] == "## Code"
