"""v263 V263-13: the shadow end-of-scan set of an early-post scan.

The rollout compares what an early scan posted against what the end-of-scan
path would have posted (spec section Rollout step 2). This module makes no
store, network or Discord call and writes only the one JSONL file. The dry run
and the file are removed one release after the switch is judged (owner:
V263-24).
"""
from __future__ import annotations

import copy
import json
import os

from swingbot import config
from swingbot.core.edge import heat

from . import dedup

SHADOW_PATH = os.path.join(config.LOG_DIR, "early_post_shadow.jsonl")


def item_row(item) -> dict:
    return {"ticker": item.result.ticker, "horizon": item.result.horizon_key,
            "direction": item.result.trend, "score": item.conf.score}


def alert_row(alert: tuple, scores: dict) -> dict | None:
    """None for an alert built without a v2 plan: it has no ticker to compare."""
    plan = alert[2]
    if plan is None:
        return None
    return {"ticker": plan.ticker, "horizon": plan.horizon_key,
            "direction": plan.direction, "score": scores.get(plan.ticker)}


def suppressed_row(row: dict) -> dict:
    """An `alert.suppressed` row carries neither horizon nor direction."""
    return {"ticker": row["ticker"], "horizon": None, "direction": None, "score": row["score"]}


def best_scores(items) -> dict[str, int]:
    best: dict[str, int] = {}
    for item in items:
        ticker, score = item.result.ticker, item.conf.score
        best[ticker] = max(score, best.get(ticker, score))
    return best


def dry_run_selection(items: list, *, open_tickers_at_start: set[str], open_trades_at_start: list,
                      balance: float, risk_pct: float, cap_pct: float, max_alerts: int) -> list[dict]:
    """What the scheduled end-of-scan path would have alerted over the scan's
    raw items (`require_confirmation=True`). The requote rebuild and reversal
    settlement are not modelled, because they need the network and the store:
    a rebuild drop or a reversal shows up as a difference in the report. Rows
    past `max_alerts` would have gone to the overflow digest on both paths."""
    reps = dedup.dedup_scan_items([copy.copy(item) for item in items])
    reps.sort(key=lambda it: (it.all_requirements_met, it.conf.score), reverse=True)
    book, taken, rows = list(open_trades_at_start), set(open_tickers_at_start), []
    for item in reps:
        ticker = item.result.ticker
        if not item.all_requirements_met or ticker in taken:
            continue
        taken.add(ticker)
        # The off order logs the trade before the heat label, so the candidate
        # sits in the book when its own check runs (index Handoff 2).
        book.append({"ticker": ticker, "risk_pct": risk_pct})
        chk = heat.heat_check(book, balance, candidate_risk_pct=risk_pct, cap_pct=cap_pct)
        rows.append({**item_row(item), "heat_blocked": not chk["allowed"]})
    return rows[:max_alerts]


def append_shadow(row: dict, path: str | None = None) -> None:
    path = path or SHADOW_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")
