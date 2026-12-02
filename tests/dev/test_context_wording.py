"""Agent and skill wording the context packs rely on (v258)."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

BRIEF_HEADINGS = ["## 1. Files to change", "## 2. Signatures", "## 3. Excerpts",
                  "## 4. Test patterns", "## 5. Symbols", "## 6. Traps"]


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _brief_headings() -> list[str]:
    return re.findall(r"^\d\. `(## \d\. [^`]+)`", _text(".claude/agents/plan-briefer.md"), re.M)


def test_the_briefer_names_its_six_headings_in_order():
    assert _brief_headings() == BRIEF_HEADINGS


def test_the_briefer_says_the_headings_are_exact():
    assert "exactly these headings" in _text(".claude/agents/plan-briefer.md")


@pytest.mark.parametrize("name", ["Test patterns", "Traps"])
def test_the_pack_finds_the_sections_it_reads_by_name(name):
    brief = "# Brief\n\n" + "".join(f"{head}\nbody of {head[6:]}\n\n" for head in _brief_headings())
    section = context_refs.brief_section(brief, name)
    assert section is not None and f"body of {name}" in section
