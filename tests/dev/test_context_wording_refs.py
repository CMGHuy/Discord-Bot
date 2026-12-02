"""Index authors are told the Context refs grammar that the scripts parse (v258)."""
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

CONVENTIONS = "docs/claude/document-conventions.md"
WRITER = ".claude/agents/plan-writer.md"
HEADING = "## Context refs in a plan index (above v258)\n"


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _flat(rel: str) -> str:
    return " ".join(_text(rel).split())


def _conventions_section() -> str:
    _, _, rest = _text(CONVENTIONS).partition(HEADING)
    return rest.split("\n## ", 1)[0]


def _example_rows(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if re.match(r"\s*V\d+-\d+ \| part: ", line)]


def _parsed(rows: list[str]):
    fence = "`" * 3
    return context_refs.parse_refs(
        "# x\n\n## Context refs\n\n" + f"{fence}text\n" + "\n".join(rows) + f"\n{fence}\n")


@pytest.mark.parametrize("read", [lambda: _text(WRITER), _conventions_section],
                         ids=["plan-writer", "document-conventions"])
def test_the_example_rows_parse_without_a_problem(read):
    rows, problems = _parsed(_example_rows(read()))
    assert rows and problems == []


def test_the_conventions_example_shows_every_mark_and_an_empty_field():
    rows, _ = _parsed(_example_rows(_conventions_section()))
    items = [item for row in rows for item in row.code]
    assert any(item.new_file and item.symbol is None for item in items)
    assert any(item.new_symbol and not item.new_file for item in items)
    assert any(item.symbol is None and not item.new_file for item in items)
    assert any(not row.needs for row in rows) and any(row.needs for row in rows)


@pytest.mark.parametrize("phrase", [
    "in this order, all five always present", "`-` is an empty field",
    "`0` for a single-file plan", "separated by semicolons", "never its body",
    "plan-wide", "`<id>b`", "`--resolve-refs`", "above 258", "not parsed for files",
])
def test_the_conventions_state_the_rule(phrase):
    assert phrase in " ".join(_conventions_section().split())


@pytest.mark.parametrize("phrase", [
    "`## Context refs`", "one row per ledger id", "above v258",
    "every new test is a new symbol", "document-conventions.md",
])
def test_the_index_mode_authors_the_block(phrase):
    index_mode = _text(WRITER).partition("## mode=index")[2].partition("## mode=part")[0]
    assert phrase in " ".join(index_mode.split())


def test_the_controller_resolves_the_refs_once_before_committing_the_index():
    flat = _flat("docs/claude/skills-tools.md")
    command = "python scripts/dev/plan_lint.py <index> --resolve-refs"
    assert flat.count(command) == 1
    assert flat.index(command) < flat.index("On `SPLIT: <id> -> <id>b`")
    assert "later lints leave the flag out" in flat


def test_agents_md_mirrors_the_refs_rule():
    flat = _flat("AGENTS.md")
    assert "`## Context refs`" in flat and "--resolve-refs" in flat
