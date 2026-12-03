"""Part writers read their pack first and record what it lacked (v258)."""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WRITER = ".claude/agents/plan-writer.md"
TOOLS = "docs/claude/skills-tools.md"


def _load(name: str):
    path = ROOT / "scripts" / "dev"
    sys.path.insert(0, str(path))
    try:
        spec = importlib.util.spec_from_file_location(name, path / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path))
    return module


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(rel: str, start: str) -> str:
    _, _, rest = _text(rel).partition(f"\n{start}")
    return _flat(re.split(r"\n##+ ", rest, maxsplit=1)[0])


@pytest.mark.parametrize("phrase", [
    "Read your pack first",
    "only for a gap you can name",
    "batch lookups into few commands",
    "`## Handoff`",
    "No pack in your prompt",
])
def test_part_mode_reads_the_pack_first(phrase):
    assert phrase in _section(WRITER, "## mode=part N")


def test_part_mode_still_stays_inside_the_ledger():
    body = _section(WRITER, "## mode=part N")
    assert "Stay inside the ledger" in body and "return `BLOCKED:`" in body


def test_index_mode_still_reads_the_whole_spec_and_brief():
    assert "Read the spec whole and the brief" in _section(WRITER, "## mode=index")


def test_the_findings_example_is_a_line_the_pack_can_parse():
    command = re.search(r"printf '%s\\n' '(.+)' >>", _text(WRITER))
    assert command, "the agent file shows the exact append command"
    finding = _load("context_pack").parse_findings(command.group(1) + "\n")[0]
    assert finding.item is not None and finding.item.symbol and finding.fact


def test_findings_go_to_the_part_s_own_file():
    text = _text(WRITER)
    assert ".superpowers/ctx/<plan base>/findings/part-<N>.md" in text
    assert "one line per lookup" in _flat(text)


@pytest.mark.parametrize("phrase", [
    "python scripts/dev/context_pack.py part <index> <suffix>",
    "for both parts of the pair before dispatching either",
    "`CTX-FALLBACK <plan> <part>: <reason>`",
    "`.superpowers/sdd/progress.md`",
    "its pack path and the index path",
])
def test_the_controller_builds_packs_and_logs_the_fallback(phrase):
    assert phrase in _section(TOOLS, "### Plan writing (two phases)")


def test_the_two_writer_cap_is_unchanged():
    assert "at most 2 part writers at once" in _section(TOOLS, "### Plan writing (two phases)")


def test_agents_md_mirrors_the_pack_step():
    flat = _flat(_text("AGENTS.md"))
    assert "context_pack.py part <index> <N>" in flat and "CTX-FALLBACK" in flat
