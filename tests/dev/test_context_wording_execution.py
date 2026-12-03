"""task-brief, implementer and reviewer use the Code the script filled (v258)."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "task_handoff", ROOT / "scripts" / "dev" / "task_handoff.py")
task_handoff = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(task_handoff)

BRIEF = ".claude/skills/task-brief/SKILL.md"
CODE_LINE = task_handoff.CODE_LINE.format(n="<n>")
FENCE = "`" * 3


def _flat(rel: str) -> str:
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("phrase", [
    "the marker is gone from `## Preflight`",
    "A filled `## Code` is normal",
    "Do not gather or edit a filled `## Code`",
    "`### Unresolved`",
    "Start no Preflight line with `## `",
    f"`{CODE_LINE}`",
    "the first `## Code` line below the `## Preflight` you filled",
    "Change nothing else in the file",
    "not `## Environment` beyond that one line",
])
def test_task_brief_states_the_rule(phrase):
    assert phrase in _flat(BRIEF)


@pytest.mark.parametrize("gone", ["either slot marker is already gone", "exactly two things"])
def test_task_brief_lost_the_old_rule(gone):
    assert gone not in _flat(BRIEF)


def _refreshed(text: str) -> str:
    """The skill's rule, as worded: the first `## Code` line below the filled `## Preflight`."""
    lines = text.split("\n")
    preflight = task_handoff.section_bounds(lines, "Preflight")[0]
    number = lines.index("## Code", preflight) + 1
    old = next(i for i in range(preflight, -1, -1)
               if lines[i].startswith(task_handoff.CODE_LINE.format(n="")))
    lines[old] = task_handoff.CODE_LINE.format(n=number)
    return "\n".join(lines)


@pytest.mark.parametrize("task", [
    "Do it.",
    f"{FENCE}text\n## Preflight\n\nquoted\n\n## Code\n{FENCE}",
    f"Quote: {task_handoff.CODE_LINE.format(n=3)}\n\n{task_handoff.CODE_LINE.format(n=3)}",
])
@pytest.mark.parametrize("code", [task_handoff.CODE_SLOT, f"`a.py:1-2`\n\n{FENCE}text\n## Code\n{FENCE}"])
def test_the_refreshed_line_names_the_code_heading_after_preflight_is_filled(task, code):
    items = [task_handoff.Deliverable("D1", "x")]
    text = task_handoff.render_handoff(f"### Task V300-1: t\n\n{task}\n", items, "- env\n", code)
    filled = text.replace(f"\n{task_handoff.PREFLIGHT_SLOT}\n", "\n" + "3a CONFIRMED\n" * 40, 1)
    lines = _refreshed(filled).split("\n")
    environment = slice(*task_handoff.section_bounds(lines, "Environment"))
    heading = task_handoff.section_bounds(lines, "Code")[0] + 1
    assert task_handoff.CODE_LINE.format(n=heading) in lines[environment]
    assert task_handoff.CODE_LINE.format(n=heading) not in filled.split("\n")


def test_implementer_batches_what_code_does_not_carry():
    flat = _flat(".claude/agents/task-implementer.md")
    assert "one command, several ranges" in flat
    assert "Trust its `## Code` excerpts before searching" in flat


def test_reviewer_reads_the_handoff_up_to_code():
    flat = _flat(".claude/agents/task-reviewer.md")
    assert f"`{CODE_LINE}`" in flat
    assert "Read the handoff up to that line" in flat
    assert "only for a finding the diff cannot settle" in flat


LINE_REGEX = "^" + task_handoff.CODE_LINE.format(n="[0-9]+") + "$"


@pytest.mark.parametrize("rel", [".claude/agents/task-reviewer.md", BRIEF])
def test_the_line_is_found_by_the_anchored_regex_above_preflight(rel):
    flat = _flat(rel)
    assert f'grep -nE "{LINE_REGEX}"' in flat
    assert "if more than one matches, the one just above the filled `## Preflight`" in flat


def test_a_task_that_quotes_the_line_does_not_win():
    quote = task_handoff.CODE_LINE.format(n=3)
    text = task_handoff.render_handoff(
        f"### Task V300-1: t\n\n{FENCE}text\n{quote}\n{FENCE}\n",
        [task_handoff.Deliverable("D1", "x")], "- env\n")
    lines = text.split("\n")
    matches = [i for i, line in enumerate(lines) if re.fullmatch(LINE_REGEX, line)]
    preflight = task_handoff.section_bounds(lines, "Preflight")[0]
    environment = range(*task_handoff.section_bounds(lines, "Environment"))
    assert len(matches) == 2 and matches[0] not in environment
    assert max(i for i in matches if i < preflight) in environment


def test_docs_say_who_fills_code_and_who_logs_the_fallback():
    tools = _flat("docs/claude/skills-tools.md")
    assert "`CTX-FALLBACK <plan> <id>: <reason>`" in tools
    assert "fills the Preflight slot, the Code slot when the script left it" in tools
    assert "pre-fills `## Code`" in _flat("AGENTS.md")
