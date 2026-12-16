"""v267 spec § 6: pair each v267 plan's live arm with its RTH counterfactual.

The population is the union -- a pair counts when either arm touched the
extended session (a fill or exit session set and not ``"regular"``) or the two
arms disagree on whether the plan filled -- so it is never conditioned on the
live arm alone. The decision is taken once, at N = 100, with the seeded
week-clustered bootstrap of the mean paired diff (Sunday gaps and earnings hit
many plans at once, so pairs are clustered by ISO week of entry). Sampled
pairs (a polled, not observed, print) are reported but never decisive; the
first ``n_required`` eligible pairs in ``(decided_at, plan_id)`` order decide,
and a later pair never moves the verdict.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from swingbot.core.analytics.risk_metrics import max_drawdown_r
from swingbot.core.backtesting.instrument import stats
from swingbot.core.planning.plan_types import PlanStatus

FIXED_RISK_DOLLARS = 100.0
N_REQUIRED = 100

_TERMINAL = (PlanStatus.CLOSED, PlanStatus.CANCELLED)
_EPOCH = datetime.min.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Pair:
    plan_id: str
    ticker: str
    entry_date: str
    live_terminal: bool
    live_filled: bool
    live_r: float | None
    cf_filled: bool | None
    cf_r: float | None
    fill_session: str | None
    exit_session: str | None
    sampled: bool
    decided_at: datetime | None

    @property
    def complete(self) -> bool:
        return self.live_terminal and self.live_r is not None and self.cf_r is not None

    @property
    def diff(self) -> float | None:
        return self.live_r - self.cf_r if self.complete else None


def _utc(value) -> datetime | None:
    """An aware-UTC datetime from a datetime or ISO string; None when unparsable."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _history(plan) -> list:
    return list(getattr(plan, "status_history", None) or [])


def _live_filled(plan) -> bool:
    return any((entry or {}).get("status") == PlanStatus.ACTIVE for entry in _history(plan))


def _live_r(plan, filled: bool) -> float | None:
    if not filled:
        return 0.0
    net = getattr(plan, "net_r_total", None)
    if net is None:
        return None
    value = float(net)
    return value if math.isfinite(value) else None


def _sampled(plan) -> bool:
    """A fill, an exit or any realised leg (a TP1 partial) booked from a sampled print."""
    prints = (getattr(plan, "fill_print", None), getattr(plan, "exit_print", None),
              *(getattr(plan, "legs_realized", None) or ()))
    return any((doc or {}).get("sampled") is True for doc in prints)


def _decided_at(plan, row: dict | None) -> datetime | None:
    """The later of the live terminal stamp and the row's ``terminated_at``,
    taken over the stamps that parse (a market entry may stamp a bare date)."""
    history = _history(plan)
    live_at = _utc((history[-1] or {}).get("at")) if history else None
    stamps = [s for s in (live_at, _utc((row or {}).get("terminated_at"))) if s is not None]
    return max(stamps) if stamps else None


def _order_key(pair: Pair) -> tuple:
    return (pair.decided_at is None, pair.decided_at or _EPOCH, pair.plan_id)


def _cf_r(row: dict | None) -> float | None:
    value = (row or {}).get("rth_cf_net_r")
    return None if value is None else float(value)


def _pair(plan, row: dict | None) -> Pair:
    filled = _live_filled(plan)
    pair = Pair(plan_id=plan.plan_id, ticker=plan.ticker,
                entry_date=str(plan.created_at or "")[:10],
                live_terminal=plan.status in _TERMINAL, live_filled=filled,
                live_r=_live_r(plan, filled),
                cf_filled=None if row is None else row.get("rth_cf_filled"),
                cf_r=_cf_r(row), fill_session=getattr(plan, "fill_session", None),
                exit_session=getattr(plan, "exit_session", None), sampled=_sampled(plan),
                decided_at=None)
    if not pair.complete:
        return pair
    return Pair(**{**pair.__dict__, "decided_at": _decided_at(plan, row)})


def build_pairs(plans: list, cf_rows: list[dict]) -> list[Pair]:
    """One pair per v267 plan (``ext_eligible is not None``), in decision order."""
    rows = {row["plan_id"]: row for row in cf_rows}
    pairs = [_pair(plan, rows.get(plan.plan_id)) for plan in plans
             if getattr(plan, "ext_eligible", None) is not None]
    return sorted(pairs, key=_order_key)


def _extended(session: str | None) -> bool:
    return bool(session) and session != "regular"


def in_population(pair: Pair) -> bool:
    if _extended(pair.fill_session) or _extended(pair.exit_session):
        return True
    return pair.cf_filled is not None and pair.live_filled != pair.cf_filled


def _arm(rs: list[float], filled: list[bool]) -> dict:
    filled_rs = [r for r, f in zip(rs, filled) if f]
    return {"n": len(rs), "filled": len(filled_rs),
            "exp_r": sum(rs) / len(rs) if rs else None,
            "win_rate": sum(1 for r in filled_rs if r > 0) / len(filled_rs) if filled_rs else None,
            "dollars": round(sum(rs) * FIXED_RISK_DOLLARS, 2),
            "worst_r": min(filled_rs) if filled_rs else None,
            "max_dd_r": max_drawdown_r(rs)}


def _block(pairs: list[Pair]) -> dict:
    return {"n": len(pairs),
            "live": _arm([p.live_r for p in pairs], [p.live_filled for p in pairs]),
            "cf": _arm([p.cf_r for p in pairs], [bool(p.cf_filled) for p in pairs])}


def _split(pairs: list[Pair], attr: str) -> dict:
    groups: dict[str, list[Pair]] = {}
    for pair in pairs:
        groups.setdefault(getattr(pair, attr) or "unfilled", []).append(pair)
    return {key: _block(group) for key, group in groups.items()}


def arm_summary(pairs: list[Pair]) -> dict:
    """Both arms over every complete pair, the population and the session splits.
    Reports only; ``decisive`` is the one place a verdict is taken."""
    complete = sorted((p for p in pairs if p.complete), key=_order_key)
    population = [p for p in complete if in_population(p)]
    unpriced = sum(1 for p in pairs if p.live_terminal and p.live_r is None)
    return {**_block(complete), "unpriced": unpriced, "population": _block(population),
            "by_fill_session": _split(complete, "fill_session"),
            "by_exit_session": _split(complete, "exit_session")}


def _mean_of_sums(totals: np.ndarray) -> np.ndarray:
    return totals[:, 0] / totals[:, 1]


def decisive(pairs: list[Pair], *, seed: int = 42, n_required: int = N_REQUIRED) -> dict:
    """The one-shot verdict: the first ``n_required`` complete, in-population,
    non-sampled pairs; ``"off"`` when the 95 % CI of the mean diff is below zero.
    ``plan_ids`` names the judged pairs in decision order (``[]`` while pending),
    for the one-shot ledger row."""
    eligible = sorted((p for p in pairs if p.complete and in_population(p) and not p.sampled),
                      key=_order_key)
    out = {"n": min(len(eligible), n_required), "n_required": n_required,
           "eligible": len(eligible), "seed": seed, "resamples": stats.WEEK_BOOTSTRAP_RESAMPLES,
           "mean_diff": None, "ci_low": None, "ci_high": None, "weeks": None, "window": None,
           "plan_ids": [], "verdict": "pending"}
    if len(eligible) < n_required:
        return out
    used = eligible[:n_required]
    sums = stats.week_sums(used, lambda p: (p.diff, 1.0))
    boot = stats.week_cluster_bootstrap_sums(sums, _mean_of_sums,
                                             n_resamples=stats.WEEK_BOOTSTRAP_RESAMPLES, seed=seed)
    low, high = (float(v) for v in np.percentile(boot, [2.5, 97.5]))
    return {**out, "mean_diff": float(np.mean([p.diff for p in used])), "ci_low": low,
            "ci_high": high, "weeks": int(sums.shape[0]),
            "window": {"first": used[0].decided_at.isoformat(),
                       "last": used[-1].decided_at.isoformat()},
            "plan_ids": [p.plan_id for p in used],
            "verdict": "off" if high < 0 else "stay"}
