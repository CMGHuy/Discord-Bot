"""v270 multiple-comparison family: comparison ids and in-memory BH q-values.

DESCRIPTION ledger rows carry p: null, so q-values are computed here from the
audit's own {"id", "p"} list and are never written into the ledger."""
from __future__ import annotations

from typing import Mapping, Sequence

from swingbot.core.backtesting.instrument.stats import ledger_qvalues

PARTS = ("general", "intraday")
STAGES = (2, 3)


def comparison_id(part: str, stage: int, detector: str) -> str:
    if part not in PARTS or stage not in STAGES:
        raise ValueError(f"no gated comparison for part {part!r}, stage {stage!r}")
    return f"v270-{part}-s{stage}-{detector}"


def qvalues(comparisons: Sequence[Mapping]) -> dict[str, float | None]:
    rows = [{"id": c["id"], "p": c["p"]} for c in comparisons]
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate comparison id in the v270 family")
    return ledger_qvalues(rows)
