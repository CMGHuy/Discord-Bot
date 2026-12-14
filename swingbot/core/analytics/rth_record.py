"""The recorded v267 verdict: the one-shot comparison's ledger row, read back.

``scripts/reports/rth_cf_verdict.py`` writes the row. The ledger has fixed
fields, so the window, week count, seed, resamples, CI and judged plan ids are
read out of the ``hypothesis`` text that script builds."""
from __future__ import annotations

import re

from swingbot.core.backtesting.instrument import stats

LEDGER_ID = "v267-23h-vs-rth-verdict"

_VERDICT_WORDS = {"FAIL": "off", "PASS": "stay", "INCONCLUSIVE": "stay"}
_JUDGED = re.compile(r"; window (?P<first>\S+)\.\.(?P<last>\S+), (?P<weeks>\d+) weeks, "
                     r"seed (?P<seed>\d+), "
                     r"(?P<resamples>\d+) resamples, CI \[(?P<low>[^,]+), (?P<high>[^\]]+)\], "
                     r"plans (?P<ids>\S+)$")


def _decisive_block(row: dict) -> dict:
    """``rth_pairs.decisive``'s shape from the row. ``eligible`` is the judged
    count, not today's."""
    judged = _JUDGED.search(row["hypothesis"])
    if judged is None or row["verdict"] not in _VERDICT_WORDS:
        raise ValueError(f"ledger row {LEDGER_ID!r}: not in the verdict script's format")
    return {"n": row["n"], "n_required": row["n"], "eligible": row["n"],
            "seed": int(judged["seed"]), "resamples": int(judged["resamples"]),
            "mean_diff": row["exp_r"], "ci_low": float(judged["low"]),
            "ci_high": float(judged["high"]), "weeks": int(judged["weeks"]),
            "window": {"first": judged["first"], "last": judged["last"]},
            "plan_ids": judged["ids"].split(","), "verdict": _VERDICT_WORDS[row["verdict"]]}


def recorded_decisive(path) -> dict | None:
    """The recorded decisive block; None while the ledger at ``path`` (or the
    file itself) holds no verdict row. Raises ValueError on an invalid ledger."""
    row = next((r for r in stats.load_ledger(path) if r["id"] == LEDGER_ID), None)
    return None if row is None else _decisive_block(row)
