#!/usr/bin/env python3
"""The v267 one-shot comparison: 23h resting orders vs the RTH counterfactual.

Spec section 6. Prints ``{"summary", "decisive"}`` as JSON. ``--append``
writes the verdict row to the pre-registration ledger once N = 100 is reached;
the ledger refuses a second row with the same id, so the comparison is never
re-run. The row's ``hypothesis`` carries the window, week count, seed,
resamples, CI and the judged plan ids, because the ledger has fixed fields. A closed plan with no
exit price (a deleted trade) is left out, and the count goes to stderr.

    python scripts/reports/rth_cf_verdict.py [--append] [--ledger PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swingbot.core.analytics import rth_pairs  # noqa: E402
from swingbot.core.analytics.rth_record import LEDGER_ID  # noqa: E402
from swingbot.core.backtesting.instrument import stats  # noqa: E402

SPEC_RECORD = "docs/superpowers/specs/implemented/2026-12-04-v267-23h-plan-lifecycle-design.md"
HYPOTHESIS = ("23h resting orders vs the RTH counterfactual: paired net R (live - RTH) over "
              "the union population, week-clustered 95% CI; CI wholly below zero turns "
              "EXT_ENTRIES off")


def load_inputs() -> tuple[list, list[dict]]:
    """Every stored plan and every counterfactual row (Postgres, read only)."""
    from swingbot.core.db.repositories.plan_rth_cf import plan_rth_cf_repo
    from swingbot.core.planning.plan_store import PlanStore

    return PlanStore().all(), plan_rth_cf_repo().rows()


def load_pairs() -> list[rth_pairs.Pair]:
    return rth_pairs.build_pairs(*load_inputs())


def report(pairs: list) -> dict:
    return {"summary": rth_pairs.arm_summary(pairs), "decisive": rth_pairs.decisive(pairs)}


def _ledger_verdict(result: dict) -> str:
    if result["verdict"] == "off":
        return "FAIL"
    return "PASS" if result["ci_low"] > 0 else "INCONCLUSIVE"


def ledger_row(result: dict, *, today: str) -> dict | None:
    """The ledger row for a decided ``decisive`` result; None while pending."""
    if result["verdict"] == "pending":
        return None
    window = result["window"]
    hypothesis = (f"{HYPOTHESIS}; window {window['first']}..{window['last']}, "
                  f"{result['weeks']} weeks, seed {result['seed']}, {result['resamples']} resamples, "
                  f"CI [{result['ci_low']:.4f}, {result['ci_high']:.4f}], "
                  f"plans {','.join(result['plan_ids'])}")
    return {"id": LEDGER_ID, "date": today, "hypothesis": hypothesis, "instrument": "v2",
            "n": result["n"], "exp_r": round(result["mean_diff"], 4), "p": None,
            "verdict": _ledger_verdict(result), "record": SPEC_RECORD}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--append", action="store_true",
                        help="write the one-shot verdict row once N = 100 is reached")
    parser.add_argument("--ledger", default=str(stats.LEDGER_PATH))
    return parser


def _append(result: dict, ledger: str) -> int:
    row = ledger_row(result, today=date.today().isoformat())
    if row is None:
        print(f"pending: {result['eligible']} of {result['n_required']} eligible pairs; "
              "nothing written")
        return 1
    try:
        stats.append_ledger_row(row, path=ledger)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(row, indent=2))
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    body = report(load_pairs())
    print(f"unpriced: {body['summary']['unpriced']} pairs left out (closed with no exit price)",
          file=sys.stderr)
    if args.append:
        return _append(body["decisive"], args.ledger)
    print(json.dumps(body, default=str, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
