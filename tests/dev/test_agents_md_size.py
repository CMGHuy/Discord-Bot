"""AGENTS.md fits what Codex reads, and condensing it dropped no rule (v258)."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# Codex's project_doc_max_bytes: what lies beyond it is never read.
CAP_BYTES = 32_768

# One phrase per passage V258-20 condensed, so a later trim cannot drop its rule.
KEPT = (
    "`CLAUDE.md` and `docs/claude/` are canonical",
    "Read the relevant document before working in its area",
    "Never load plan files, indexes or historical plans in full",
    "`enabledPlugins`",
    "never name their skills or agents as a next step",
    "`changed` runs only the tests reaching your diff",
    "`file tests/test_foo.py` (~7s)",
    "`fast` (~27s, skips the slow tier)",
    "never single trades or vibes",
    "never report done on unverified work",
    "a screen that hides how stale its data is has a correctness bug",
    "fetch_backtest_data.py",
    "run_backtest_range.py --train|--validation",
    "TRAIN-only grid",
    "boundary days reported, not failed",
    "refuses a changed cache",
    "never a screen",
    "`**Model:** <haiku|sonnet|opus> — <reason>`",
    "Dispatch `task-implementer` at the plan task's `**Model:**` tier",
    "a behaviour shared by several implementations goes in a contract helper",
)


def _lf_bytes() -> bytes:
    # Codex reads the LF blob; a Windows checkout adds one byte per line.
    return (ROOT / "AGENTS.md").read_bytes().replace(b"\r\n", b"\n")


def test_agents_md_fits_the_codex_limit():
    over = len(_lf_bytes()) - CAP_BYTES
    assert over < 0, f"AGENTS.md is {over} bytes over {CAP_BYTES}: condense, never drop a rule"


@pytest.mark.parametrize("phrase", KEPT)
def test_condensing_kept_the_rule(phrase):
    flat = " ".join(_lf_bytes().decode("utf-8").split())
    assert phrase in flat
