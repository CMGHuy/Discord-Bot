"""v267 § 6: the live arm's R, booked once. Planned risk is the denominator,
the actual fills of every leg the numerator, frictions through
`frictions.net_r_legs` (the replay's function); a measured half-spread replaces
the model slippage on the leg it was measured for."""
from __future__ import annotations

from datetime import datetime, timezone

from swingbot.core.edge.frictions import NET_R_SIDES, net_r_legs


def planned_risk(plan) -> float:
    """abs(trigger - initial stop): the R the plan was issued with."""
    return abs(float(plan.trigger_price) - float(plan.stop_loss))


def _bps(half_spread, price) -> float | None:
    """A dollar half-spread as basis points of `price`; None when unmeasured."""
    if half_spread is None or price is None or float(price) == 0:
        return None
    return float(half_spread) / float(price) * 10_000.0


def _priced(leg) -> dict:
    """The leg as net_r_legs prices it: fraction, exit and a measured slippage."""
    priced = {"fraction": leg["fraction"], "exit_price": leg["exit_price"]}
    bps = _bps(leg.get("half_spread"), leg["exit_price"])
    if bps is not None:
        priced["slippage_bps"] = bps
    return priced


def _legs(plan, final_leg) -> list:
    """Every realised leg, plus `final_leg` when it is not already among them."""
    legs = list(plan.legs_realized or [])
    if final_leg is not None and not any(leg is final_leg or leg == final_leg for leg in legs):
        legs.append(final_leg)
    return legs


def _aware(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def held_days(plan, end) -> float:
    """Calendar days from activation to `end` (an ISO stamp), >= 0; 0.0 when
    either is missing or unparsable. The admin close's clock, as the plan
    manager's `_held_days` is the poll's."""
    if not plan.activated_at:
        return 0.0
    start, stop = _aware(plan.activated_at), _aware(end)
    if start is None or stop is None:
        return 0.0
    return max(0.0, (stop - start).total_seconds() / 86_400.0)


def net_r_total(plan, *, days: float, final_leg: dict | None = None) -> float | None:
    """The trade's net R over every leg, from the actual fill against planned risk.

    None without an entry, with a zero planned risk, or when the legs do not
    price (no legs, fractions not summing to 1)."""
    if plan.entry_price is None:
        return None
    risk = planned_risk(plan)
    if risk == 0:
        return None
    fill_print = plan.fill_print or {}
    try:
        return net_r_legs(plan.trigger_price, plan.stop_loss, plan.direction,
                          [_priced(leg) for leg in _legs(plan, final_leg)], days=days,
                          fill_entry=plan.entry_price,
                          entry_slippage_bps=_bps(fill_print.get("half_spread"), plan.entry_price))
    except (ValueError, KeyError, TypeError):
        return None


def exit_print_r(plan, exit_price: float) -> float | None:
    """The gross R of the exit print itself: (exit - entry) x sign / planned risk."""
    side = NET_R_SIDES.get(plan.direction)
    if plan.entry_price is None or exit_price is None or side is None:
        return None
    risk = planned_risk(plan)
    if risk == 0:
        return None
    sign = 1.0 if side == "long" else -1.0
    return (float(exit_price) - float(plan.entry_price)) * sign / risk
