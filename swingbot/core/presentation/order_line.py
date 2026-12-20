"""v267 § 4: the order line an alert carries — entry, stop, target, whether it
rests 23h, when to cancel it, and an earnings warning. Pure except
``cancel_by``'s optional ``now``; reads plan stamps, never fetches."""
from __future__ import annotations

import datetime as dt

from swingbot.core.market.session import RTH_OPEN, US_MARKET_TZ, session_close, session_model
from swingbot.core.planning import session_expiry
from swingbot.core.planning.gap_reclaim import waits_for_open
from swingbot.core.planning.plan_manager import (_eligible_session, _has_session_window,
                                                 entry_rests_outside)
from swingbot.core.planning.plan_types import PlanStatus
from swingbot.core.presentation import tokens
from swingbot.core.presentation.instructions import approx_last_trigger_session

MODE_TEXT = {"ext": "extended-hours / 23h eligible", "rth": "regular hours only",
             "moo": "market-on-open: fills at the 09:30 auction"}
# Under 23x5 the stop of a regular-hours plan still rests overnight (spec § 1).
RTH_ENTRY_TEXT = "entry fills in regular hours only · stop rests 23h"
_ENTRY_KIND = {"limit": "limit", "stop_entry": "stop", "market": "market"}


def order_mode(plan) -> str:
    """"moo" for a plan waiting for its open, "ext" for one resting 23h, else "rth"."""
    if waits_for_open(plan):
        return "moo"
    return "ext" if entry_rests_outside(plan) else "rth"


def last_entry_session(plan) -> dt.date:
    """The last session a bar-count plan can fill in, counted from its issue trade date."""
    issued = session_expiry.issue_trade_date(plan.created_at)
    return approx_last_trigger_session(issued.isoformat(), plan.expiry_bars)


def one_session_day(plan) -> dt.date | None:
    """The named session of a one-session plan; None for a bar-count plan, or when
    its stamp is unreadable."""
    return _eligible_session(plan) if _has_session_window(plan) else None


def cancel_by(plan, now=None) -> dt.datetime | None:
    """When to cancel the resting entry order; None when nothing rests or that
    time is at or before ``now``."""
    if plan.status != PlanStatus.PENDING or plan.entry_type == "market":
        return None
    if _has_session_window(plan):
        day = one_session_day(plan)
    else:
        day = last_entry_session(plan)
    end = session_expiry.trade_date_end(day) if day is not None else None
    if end is None or (now is not None and end <= now):
        return None
    return end


def _issued_at(plan) -> dt.datetime:
    """The issue moment; a date-only stamp is 00:00 New York that day."""
    text = str(plan.created_at)
    moment = dt.datetime.fromisoformat(text)
    if len(text) <= 10 or moment.tzinfo is None:
        moment = moment.replace(tzinfo=US_MARKET_TZ)
    return moment


def _report_side(report: dt.datetime) -> str | None:
    """"before open" / "after close" in New York; None for an intraday report."""
    local = report.astimezone(US_MARKET_TZ)
    if local.time() < RTH_OPEN:
        return "before open"
    return "after close" if local.time() >= session_close(local.date()) else None


def earnings_note(plan, reports, cancel_at, now=None) -> str | None:
    """The warning for the first off-hours report while the entry order rests."""
    if cancel_at is None:
        return None
    start = now if now is not None else _issued_at(plan)
    for report in sorted(reports):
        side = _report_side(report)
        if start < report <= cancel_at and side is not None:
            day = report.astimezone(US_MARKET_TZ)
            return f"entry order rests through earnings {day:%Y-%m-%d} {side}"
    return None


def _mode_text(mode: str) -> str:
    """The mode's text; a regular-hours plan under 23x5 says its stop still rests."""
    if mode == "rth" and session_model() == "23x5":
        return RTH_ENTRY_TEXT
    return MODE_TEXT[mode]


def _mode_line(mode: str, at: dt.datetime | None) -> str:
    """Line 2: the mode's text, with the cancel time when an order rests."""
    if at is None:
        return _mode_text(mode)
    local = at.astimezone(US_MARKET_TZ)
    return f"{_mode_text(mode)} · cancel by {local:%a %H:%M} ET {local:%Y-%m-%d}"


def order_lines(plan, *, earnings_reports=(), now=None) -> list[str]:
    """The ticket's order line, its mode/cancel-by line and any earnings warning.
    ``now`` is the alert moment: it only starts the earnings window, so the
    cancel time stays the one the CANCEL line states."""
    mode = order_mode(plan)
    kind = "market-on-open" if mode == "moo" else _ENTRY_KIND.get(plan.entry_type, plan.entry_type)
    at = cancel_by(plan)
    lines = [f"Order: entry {kind} {tokens.fmt_price(plan.trigger_price)} · "
             f"stop {tokens.fmt_price(plan.stop_loss)} · target {tokens.fmt_price(plan.tp1)}",
             _mode_line(mode, at)]
    note = earnings_note(plan, earnings_reports, at, now=now)
    if note is not None:
        lines.append(note)
    return lines


def order_line_doc(plan, *, earnings_reports=()) -> dict:
    """The same facts as data, for the trades rows."""
    at = cancel_by(plan)
    return {"entry": plan.trigger_price, "stop": plan.stop_loss, "target": plan.tp1,
            "mode": order_mode(plan), "mode_text": _mode_text(order_mode(plan)),
            "cancel_by": at.isoformat() if at is not None else None,
            "earnings_note": earnings_note(plan, earnings_reports, at)}
