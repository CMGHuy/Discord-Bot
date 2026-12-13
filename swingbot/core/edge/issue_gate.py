"""Heat at issue, resting plans counted (v267 spec § 3, Handoff 3/4).

Under resting orders every issued plan can fill without the bot acting, so
heat at issue counts every open trade (as `heat.open_heat` counts it, at its
original risk) plus every PENDING plan with no open trade row, at the account
`risk_pct`. A breach is a rejection, never a label: the plan is neither stored
nor posted. There is no re-check at fill -- the order is already at the broker.

`ext_eligible` is stamped once at issue (`stamp_issue`); a later `EXT_ENTRIES`
flip or brake trip never rewrites a stamped plan.
"""
from __future__ import annotations

import logging

from swingbot.core.edge import correlation, ext_brake, heat
from swingbot.core.planning.plan_types import PlanStatus

log = logging.getLogger(__name__)

PORTFOLIO_HEAT = "portfolio heat"
CORRELATED_HEAT = "correlated heat"


def resting_rows(open_trades: list[dict], plans: list, risk_pct: float) -> list[dict]:
    """One heat row per PENDING plan that has no open trade row yet; a plan
    with a placeholder trade counts once, through that row."""
    traded = {t.get("plan_id") for t in open_trades if t.get("plan_id") is not None}
    return [{"ticker": p.ticker, "plan_id": p.plan_id, "risk_pct": float(risk_pct), "resting": True}
            for p in plans
            if p.status == PlanStatus.PENDING and p.plan_id not in traded]


def issue_rejection(ticker: str, frames: dict, account_cfg: dict, *,
                    open_trades: list[dict], plans: list) -> str | None:
    """The reason issuing a plan on `ticker` would breach heat, else None."""
    risk = account_cfg.get("risk_pct", 1.0)
    balance = account_cfg.get("balance", 0.0)
    rows = [*open_trades, *resting_rows(open_trades, plans, risk)]
    if not heat.heat_check(rows, balance, candidate_risk_pct=risk)["allowed"]:
        return PORTFOLIO_HEAT
    exposure = correlation.cluster_exposure(rows, ticker, frames, balance)
    if not correlation.cluster_check(exposure, risk)["allowed"]:
        return CORRELATED_HEAT
    return None


def stamp_issue(plan) -> None:
    """Stamp `ext_eligible` from the effective switch, once; never rewrite it."""
    if getattr(plan, "ext_eligible", None) is None:
        plan.ext_eligible = ext_brake.ext_entries_effective()


def log_rejection(ticker: str, reason: str) -> None:
    log.info("%s: plan rejected (%s) -- not stored, not posted", ticker, reason)
