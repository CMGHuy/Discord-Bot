"""No skill asks a plan for a full-suite run: CI does it (CLAUDE.md, v258)."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLOSE_OUT = ".claude/skills/close-out/SKILL.md"
NEW_DOC = ".claude/skills/new-doc/SKILL.md"


def _flat(rel: str) -> str:
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("rel, gone", [
    (NEW_DOC, "ends with a single full-suite"),
    (CLOSE_OUT, "the full-suite run"),
    ("AGENTS.md", "final full-suite task"),
    ("AGENTS.md", "once as final verification of an entire plan"),
    ("AGENTS.md", "it ran once, before the merge"),
    ("AGENTS.md", "once as the final verification"),
    ("docs/claude/skills-tools.md", "final full-suite task"),
    ("docs/claude/document-lifecycle.md", "final full-suite task"),
])
def test_nothing_asks_a_plan_for_a_full_suite(rel, gone):
    assert gone not in _flat(rel)


@pytest.mark.parametrize("rel, rule", [
    (NEW_DOC, "no task of a plan schedules a full-suite run (CI runs it)"),
    (CLOSE_OUT, "Run as /close-out, or by Claude itself once every task of a plan is merged"),
    (CLOSE_OUT, "no full-suite run happens after a clean merge"),
    ("AGENTS.md", "`close-out` once every task of a plan is merged"),
    ("AGENTS.md", "A plan never runs the full suite; CI does"),
    ("AGENTS.md", "`npm test -- --include <spec>` per task"),
    ("AGENTS.md", "A full run to chase an observed failure is debugging"),
    ("AGENTS.md", "No full suite before or after merging"),
])
def test_the_rule_is_stated(rel, rule):
    assert rule in _flat(rel)


@pytest.mark.parametrize("rel", [NEW_DOC, CLOSE_OUT])
def test_the_codex_copy_says_the_same(rel):
    copy = _flat(rel.replace(".claude/", ".agents/"))
    assert "ends with a single full-suite" not in copy and "the full-suite run)" not in copy
