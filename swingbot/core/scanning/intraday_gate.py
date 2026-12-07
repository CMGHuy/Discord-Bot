"""v259: the intraday market trend gate's decision (spec § 2).

Pure: no config, no clock, no store. `decide` is the spec table; `IntradayContext`
is one immutable snapshot per scan pass, built by scanning/intraday_scan (never
under mode off); `stamp_plan` writes plan.entry_context["intraday_trend"].
With ctx None (mode off) `decide_for` passes and `stamp_plan` is a no-op, which
is what keeps off byte-identical at every call site.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from swingbot.core.market.intraday_trend import DOWN, UNKNOWN, UP, IntradayTrend

HOLD, PASS = "HOLD", "PASS"
REASON_DOWN, REASON_UP, REASON_RELEASED = "intraday_trend_down", "intraday_trend_up", "released"
WOULD_DOWN, WOULD_UP = "would_hold_down", "would_hold_up"
STAMP_KEY = "intraday_trend"
MODES = ("shadow", "on")


@dataclass(frozen=True)
class Decision:
    action: str               # HOLD | PASS
    would_hold: bool          # the trend is against the direction (true for a HOLD too)
    reason: str | None        # REASON_DOWN | REASON_UP when would_hold, else None


_PASS = Decision(PASS, False, None)

#: direction -> (the confirmed state against it, its hold reason). One row per
#: direction keeps the long rule and the short rule independent.
_AGAINST = {"bullish": (DOWN, REASON_DOWN), "bearish": (UP, REASON_UP)}
_WOULD = {REASON_DOWN: WOULD_DOWN, REASON_UP: WOULD_UP}


def decide(direction: str, trend: IntradayTrend | None, mode: str, long_on: bool,
           short_on: bool) -> Decision:
    against = _AGAINST.get(direction)
    if against is None or trend is None or mode not in MODES or trend.state != against[0]:
        return _PASS
    enabled = long_on if direction == "bullish" else short_on
    return Decision(HOLD if mode == "on" and enabled else PASS, True, against[1])


def funnel_reason(decision: Decision) -> str | None:
    """The funnel row's reason: a hold's own reason, a would-hold's WOULD_*, else None."""
    if not decision.would_hold:
        return None
    return decision.reason if decision.action == HOLD else _WOULD[decision.reason]


@dataclass(frozen=True)
class HoldRef:
    held_at: datetime         # aware UTC, earliest mode-"on" hold of the key this session
    entry: float
    stop: float


@dataclass(frozen=True)
class IntradayContext:
    trend: IntradayTrend | None
    mode: str                 # "shadow" | "on" (never built under "off")
    long_on: bool
    short_on: bool
    now: datetime             # aware UTC, the scan pass time
    session_date: date | None
    prior_holds: Mapping[tuple[str, str, str], HoldRef] = field(default_factory=dict)

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"intraday context mode must be one of {MODES}, not {self.mode!r}")
        if self.now.tzinfo is None:
            raise ValueError("intraday context time must be timezone-aware")


def hold_key(plan) -> tuple[str, str, str]:
    return (plan.ticker, plan.direction, plan.strategy)


def decide_for(plan, ctx: IntradayContext | None) -> Decision:
    if ctx is None:
        return _PASS
    return decide(plan.direction, ctx.trend, ctx.mode, ctx.long_on, ctx.short_on)


def _number(value) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _utc_iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).isoformat()


def _trend_fields(trend: IntradayTrend | None) -> dict:
    if trend is None:
        return {"state": UNKNOWN, "since": None, "vwap": None, "ema_fast": None, "ema_slow": None}
    return {"state": trend.state,
            "since": None if trend.since is None else trend.since.isoformat(),
            "vwap": _number(trend.vwap), "ema_fast": _number(trend.ema_fast),
            "ema_slow": _number(trend.ema_slow)}


def _release_fields(plan, ctx: IntradayContext, decision: Decision) -> dict:
    prior = ctx.prior_holds.get(hold_key(plan)) if decision.action == PASS else None
    if prior is None:
        return {}
    return {"first_held_at": _utc_iso(prior.held_at), "first_entry": _number(prior.entry),
            "first_stop": _number(prior.stop), "released_at": _utc_iso(ctx.now)}


def stamp_plan(plan, ctx: IntradayContext | None, decision: Decision) -> None:
    """Merge the intraday stamp into plan.entry_context (a new dict); ctx None -> no-op."""
    if ctx is None:
        return
    fields = _trend_fields(ctx.trend)
    stamp = {"state": fields["state"], "since": fields["since"], "would_hold": decision.would_hold,
             "vwap": fields["vwap"], "ema_fast": fields["ema_fast"], "ema_slow": fields["ema_slow"],
             **_release_fields(plan, ctx, decision)}
    plan.entry_context = {**(plan.entry_context or {}), STAMP_KEY: stamp}
