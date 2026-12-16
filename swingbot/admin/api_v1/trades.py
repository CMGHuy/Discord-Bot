"""GET /api/v1/trades — the unified trades collection.

Spec v11 Decision 2 and its NG1 amendment. Read the amendment before
changing anything here.

The Jinja UI split one concept across two stores and four pages: a *plan*
(data/plans.json, Plan Engine v2) and a *trade* (data/trades.json). Spec 3
abolished that split in the UI -- one Trades list, with status as a filter.
So this endpoint presents one collection.

**The two stores overlap.** When a plan fills, PlanManager calls
TradeLog.log_trade(..., plan_id=plan.plan_id) and the plan STAYS in
plans.json, advancing to ACTIVE. From that moment one real position exists
as two records. Concatenating the row sets would list it twice.

The union is a join, and it is built so a duplicate cannot occur rather
than being filtered out afterwards:

    all plans          -- authoritative for PENDING/ACTIVE/PARTIAL/
                          CLOSED/CANCELLED, which is exactly spec 3's
                          vocabulary; enriched by the matching trades.json
                          row when there is one
    + trades whose plan_id names no plan we loaded -- legacy v1 records
      (plan_id is None) and orphans whose plan has been deleted

A concatenate-then-dedup would be one forgotten branch away from letting
duplicates back in; "plans, plus trades that no plan claimed" cannot
produce one at all.

Derived values (P&L %, R multiple, holding period) are imported from
`dashboard`, not recomputed. The admin already has one definition of each
and a second would drift from it silently.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from flask import jsonify, request
from werkzeug.datastructures import MultiDict

from swingbot import config
from swingbot.admin import dashboard as dash
from swingbot.core.analytics import metrics
from swingbot.admin.trade_why import legacy_why_fields, plan_why_fields
from swingbot.core.analytics.override_fidelity import MANUAL_REASONS
from swingbot.core.tracking.performance import TradeLog
from swingbot.core.tracking.equity import open_shares as _open_shares  # v172: moved to core
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.freshness import label_line
from swingbot.core.planning.gap_sizing import gap_risk_amount_for, size_for
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.presentation.band_stop import band_stop_line
from swingbot.core.presentation.gap_risk import gap_risk_line
from swingbot.core.presentation.order_line import order_line_doc
from swingbot.core.presentation.plan_view import plan_view
from swingbot.core.presentation.short_notice import risk_notice_lines
from swingbot.core.marketdata import fx_convert

from . import api_v1, collection, error, parse_collection_params, ApiError
from .auth import require_auth
from .conditional import conditional
from .read_scope import read_scope
from .closed_window import ClosedWindow, closed_in_window, parse_closed_window
from .money import convert_amount, missing_count, to_account_currency
from . import trade_progress

log = logging.getLogger(__name__)

# Legacy v1 trades carry their own status vocabulary. They have no PENDING,
# PARTIAL or CANCELLED equivalent and none is synthesised for them.
_LEGACY_STATUS = {
    "open": "ACTIVE",
    "win": "CLOSED",
    "loss": "CLOSED",
    "closed": "CLOSED",
}

# Statuses where a live price is meaningless -- the position is over.
_TERMINAL = {"CLOSED", "CANCELLED"}
_UNFILLED_TERMINAL = {"CANCELLED", "EXPIRED"}

FILTERS = frozenset({"status", "outcome", "ticker", "strategy", "horizon", "tier",
                     "direction", "origin", "has_note",
                     # SR52. `strategy` and `horizon` were already
                     # accepted and had no control; these two were accepted by
                     # neither side. `tag` is deliberately NOT here -- journal
                     # tags are not on a trade row at all, so filtering by one
                     # needs the journal endpoint SR55 adds.
                     # v32 Task 11: `tier` (A/B/C) retired -- `confidence`
                     # already covered the same "filter by quality
                     # classification" role.
                     "badge", "confidence",
                     # The Dashboard lifecycle strip's "today" scope -- see
                     # `_row_from_plan`'s `today` field.
                     "today",
                     # v85 R6-01: date range filters on opened_at
                     "opened_from", "opened_to",
                     # v181: Dashboard range scope on the Closed tab.
                     "closed_from", "closed_to"})

# Query-parameter name -> row key, where the two differ. `confidence` reads
# better in a URL than `confidence_level` and is what the chip row calls it;
# the row field keeps its own name.
_FILTER_KEYS = {"confidence": "confidence_level"}

# Filters compared case-insensitively. These hold vocabulary the UI displays
# (VALIDATED, bullish, A) rather than free text, and `?badge=validated` failing
# to match VALIDATED is the exact shape of the NG54 bug.
_CASELESS_FILTERS = frozenset({"badge", "direction", "origin", "tier"})

# NG54. `status` normalises win and loss to CLOSED, so the two cannot be told
# apart by it -- but the Jinja UI had an `outcome` filter over exactly that
# distinction (dashboard.py's history table), and the SPA's Win/Loss chips
# were sending `status=win` into a field that never holds "win". This is the
# field they mean: the RAW status of the underlying trade, untranslated.
#
# `None` for a plan with no trade behind it. A PENDING or CANCELLED plan has
# no outcome, which is different from having an outcome of "not yet".
_OUTCOMES = frozenset({"win", "loss", "open", "closed"})

# The two plan statuses that both mean "position is live". `status=open` is
# accepted as an alias for either, because "open" is what a user means and
# splitting it across two chips would be exposing a storage detail.
_OPEN_STATUSES = frozenset({"ACTIVE", "PARTIAL"})

# Compared as booleans, not as strings. `has_note` and `today` are real bools
# on the row, and the generic comparison below stringifies it -- so
# `?has_note=1` would test "1" == "True" and quietly match nothing.
_BOOLEAN_FILTERS = frozenset({"has_note", "today"})
_TRUTHY = frozenset({"1", "true", "yes", "on"})

# Range filters on date fields (as opposed to equality filters).
_RANGE_FILTERS = {"opened_from", "opened_to"}

# Apply the paired window before the generic filter loop: either bound alone
# is meaningless, and adding an arm would raise list_trades complexity.
_CLOSED_WINDOW_FILTERS = ("closed_from", "closed_to")


def _as_date(value: str) -> date:
    """Parse a YYYY-MM-DD filter bound, or raise ApiError.

    A malformed bound is a malformed request -- unlike an unknown *value* for
    status or outcome, which the collection convention answers with an empty
    set. "last-tuesday" is not a request for no trades; it is a mistake.
    """
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ApiError("invalid", f"Not a YYYY-MM-DD date: {value!r}", 400)


def _row_opened_date(row: dict) -> date | None:
    """Extract opened_at as a date object, or None.

    A row with missing or malformed opened_at is treated as having no date,
    which causes it to be excluded from any range filter rather than kept:
    it cannot be shown to satisfy the range, and silently keeping it would
    make the count disagree with the rows.
    """
    raw = row.get("opened_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
    except ValueError:
        return None


class _AttrPlan:
    """Adapt the API's dict-shaped plan to the pure projection's protocol."""

    def __init__(self, data: dict):
        self._data = data

    def __getattr__(self, name):
        return self._data.get(name)

# Closed set, per the collection convention: an unsortable field is a 400.
SORTABLE = frozenset({
    "opened_at", "closed_at", "ticker", "status", "pnl_pct", "r_multiple",
    "entry", "exit_price", "held_hours", "realized_pnl_amount",
    # SR53. Both are plan-shaped: `created_at` is the only time an unfilled
    # plan has, and `follow_score` is a ranking, which is a column nobody wants
    # unsorted. `_sorted_rows` already puts valueless rows last in BOTH
    # directions, so a legacy row with no score sinks rather than floating to
    # the top of a descending sort.
    "created_at", "follow_score",
})


def _held_hours(opened_at, closed_at) -> float | None:
    """Holding period in hours. Open positions measure to now, closed ones
    to their close -- so the Trades list can sort both by the same column."""
    if not opened_at:
        return None
    try:
        start = datetime.fromisoformat(opened_at)
        end = datetime.fromisoformat(closed_at) if closed_at else datetime.now(timezone.utc)
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        return max(0.0, (end - start).total_seconds() / 3600.0)
    except (TypeError, ValueError):
        return None


def _first_set(*values):
    """First value that is not None -- 0 is a real confidence level."""
    return next((v for v in values if v is not None), None)


def _in_today_scope(status: str, closed_at: str | None) -> bool:
    """Whether a row belongs to the Dashboard's Today scope.

    Two ways in, matching how "Today" was defined once `active` ("Today +
    open") and `today` were merged into one mode: the row has not closed yet
    AT ALL, OR it closed today. A PENDING/ACTIVE/PARTIAL plan (or an open
    legacy trade) stays in Today no matter how old it is -- exactly what the
    lifecycle strip's own PENDING/ACTIVE/PARTIAL counts already do (SR53,
    all-time) -- so this only actually narrows CLOSED/CANCELLED rows, to
    whichever day they actually CLOSED. Keying this off when the row was
    *opened* instead (the previous behaviour) silently dropped any trade that
    ran for more than a day: it closed today but opened earlier, so it never
    matched "opened today" and vanished from the Dashboard's Closed table.
    `closed_at` is `_terminal_at(plan, trade)` for a plan row, `t.get("closed_at")`
    for a legacy one -- both already computed by the caller.
    """
    return status not in _TERMINAL or dash.is_today_berlin(closed_at)


def _in_closed_scope(status: str, closed_at: str | None, window: ClosedWindow) -> bool:
    """Keep open rows; count terminal rows by the dashboard's shared window rule."""
    return status not in _TERMINAL or closed_in_window(closed_at, window)


def _apply_closed_window(rows: list[dict], filters: dict) -> tuple[list[dict], dict]:
    """Apply the paired closed bounds and return the remaining generic filters.

    Empty values are absent under the collection convention. The shared parser
    rejects a missing partner, naive, unreadable or reversed bound, naming the
    query parameter in its 400 response.
    """
    rest = {k: v for k, v in filters.items() if k not in _CLOSED_WINDOW_FILTERS}
    if len(rest) == len(filters):
        return rows, filters
    window = parse_closed_window(filters.get("closed_from"), filters.get("closed_to"),
                                 names=_CLOSED_WINDOW_FILTERS)
    kept = [r for r in rows if _in_closed_scope(r.get("status"), r.get("closed_at"), window)]
    return kept, rest


def _terminal_at(plan: dict, trade: dict | None) -> str | None:
    """When a plan-backed row actually reached its terminal state.

    A CLOSED plan always has a trade behind it (closing a position is what
    creates the close), so the trade's own `closed_at` is authoritative. A
    CANCELLED plan never fills -- it has no trade at all -- so the only
    record of when the cancellation happened is the plan's own
    `status_history`, appended by `record_transition` at cancel time.
    """
    if trade and trade.get("closed_at"):
        return trade["closed_at"]
    history = plan.get("status_history") or []
    return history[-1].get("at") if history else None


_CLOSE_REASON_STATUSES = frozenset({"CLOSED", "CANCELLED"})


def _close_reason(plan: dict) -> str | None:
    """Why a plan row ended (v253): the stored `reason` of the plan's last
    `status_history` transition, on a CLOSED or CANCELLED plan.

    Passed through as stored (`loss`, `tp1_runner_tp2`, `expired`, `manual`,
    ...); the SPA maps it to an attention cue. None on every other status and
    when the plan has no history. Read-only: nothing is stored.
    """
    if plan.get("status") not in _CLOSE_REASON_STATUSES:
        return None
    history = plan.get("status_history") or []
    return history[-1].get("reason") if history else None


def _order_line(plan: dict) -> dict | None:
    """v267: the plan's order line as data. No earnings fetch (page loads never
    fetch), so ``earnings_note`` is None."""
    try:
        return order_line_doc(_AttrPlan(plan))
    except Exception as exc:  # noqa: BLE001 - one odd record must not fail the trades page
        swallowed(log, "ops.trades.order_line", exc, "order line failed for %s",
                  plan.get("plan_id"), level=logging.DEBUG)
        return None


def _row_from_plan(plan: dict, trade: dict | None, noted: set) -> dict:
    """A plan is the identity; its trade row supplies execution detail.

    Where both carry a field, the PLAN wins for intent (entry, stop, targets)
    and the TRADE wins for what actually happened (fills, exit, sizing).
    """
    t = trade or {}
    opened_at = t.get("opened_at")
    closed_at = t.get("closed_at")
    # A plan that died unfilled has no trade, so the plan's own lifetime stands
    # in for the execution span: created_at -> the cancel/expiry transition.
    # opened_at stays null (nothing was opened); the SPA reads created_at.
    held_from = opened_at
    if not trade and plan.get("status") in _UNFILLED_TERMINAL:
        closed_at = _terminal_at(plan, None)
        held_from = plan.get("created_at")
    # v73 keeps every surface on the same answer for a partial runner. In
    # particular TP1 is banked history, not a current target, and a missing
    # working stop falls back to its locked-in runner floor, never risk stop.
    view = plan_view(_AttrPlan(plan), price=None)
    row = {
        "id": plan["plan_id"],
        "origin": "plan",
        "status": plan.get("status"),
        # The linked trade's own status, or None when no trade exists yet.
        "outcome": t.get("status") if trade else None,
        "ticker": plan.get("ticker"),
        "direction": plan.get("direction"),
        "strategy": plan.get("strategy"),
        "horizon": plan.get("horizon_key"),
        "badge": plan.get("badge"),
        # v86 -- the cohort verdict rides the same row `badge` does. A plan
        # written before v86 (or one whose cohort field is explicitly None,
        # e.g. cohort_registry lookup miss -- see scan_run.py) has no
        # opinion, and "no opinion" must read as COHORT_UNKNOWN, never as a
        # missing/null field the SPA has to null-check separately from every
        # other label on this row.
        "cohort_label": plan.get("cohort_label") or "COHORT_UNKNOWN",
        "cohort_stats": plan.get("cohort_stats") or {},
        "tier": t.get("tier") or plan.get("tier"),
        "confidence_level": _first_set(t.get("confidence_level"), plan.get("confidence_level")),
        "confidence_score": _first_set(t.get("confidence_score"), plan.get("confidence_score")),
        "quality_score": plan.get("quality_score"),
        # Execution P&L remains based on the position's original fill. The
        # projection's runner entry is carried through the banked-leg facts.
        "entry": plan.get("entry_price"),
        "stop_loss": view.stop,
        "target": view.target,
        # TP1 as planned, whatever the status: `target` is the live target and
        # is TP2 once a PARTIAL runner has banked TP1.
        "target1": plan.get("tp1"),
        "target2": plan.get("tp2"),
        "target_is_banked_tp1": view.target_is_banked_tp1,
        "stop_kind": view.stop_kind,
        "bar_kind": view.bar_kind,
        # Best price since TP1: the 100% end of a trailing runner's bar, which
        # has no target to measure toward (see `_trailing_status_fields`).
        "runner_best": plan.get("runner_high_close"),
        "distance_to_trigger_r": view.distance_to_trigger_r,
        "bars_to_expiry": view.bars_to_expiry,
        "floor_r": view.floor_r,
        "price_r": view.price_r,
        "headroom_r": view.headroom_r,
        "banked_fraction": view.banked.fraction if view.banked else None,
        "banked_exit_price": view.banked.exit_price if view.banked else None,
        "banked_r": view.banked.r if view.banked else None,
        "banked_contribution_r": _banked_contribution(plan, view),
        "risk_reward": t.get("risk_reward_ratio"),
        "shares": t.get("shares"),
        # The ORIGINAL size: `shares` becomes the remaining count on an open
        # PARTIAL row in `_strip_internal_fields` (v189 B1).
        "entry_shares": t.get("shares"),
        "open_shares": _open_shares(t.get("shares"), plan.get("legs_realized") or []),
        "position_value": t.get("position_value"),
        "current_price": None,
        "current_price_stale": False,
        "price_age_s": None,
        "price_as_of": None,
        "exit_price": t.get("exit_price"),
        "realized_pnl_amount": t.get("realized_pnl_amount"),
        "pnl_pct": dash.closed_pnl(t) if trade else None,
        "r_multiple": _plan_row_r(plan, trade),
        # The plan's ORIGINAL risk stop (v166, public). `stop_loss` above is
        # `view.stop` -- the working/trailing stop once PARTIAL -- so this is
        # the only place the original survives on the row. Also read by
        # `_attach_unrealized_pnl` to measure live R against original risk.
        "risk_stop": plan.get("stop_loss"),
        "held_hours": _held_hours(held_from, closed_at),
        "opened_at": opened_at,
        "closed_at": closed_at,
        "has_note": plan["plan_id"] in noted or t.get("id") in noted,
        # Dashboard lifecycle-strip parity: clicking any of the five used to
        # land here with no date filter at all, regardless of the strip's
        # own Today/All days toggle. See `_in_today_scope`.
        "today": _in_today_scope(plan.get("status"), _terminal_at(plan, trade)),
        # SR53 — the plan's own numbers, for a row that has not filled.
        #
        # `opened_at` and `held_hours` both describe an execution, so both are
        # null on a PENDING plan; `created_at` is what it has instead, and it is
        # what the plans board's Age column showed. `trigger_price` is likewise
        # the only actionable price before a fill.
        "created_at": plan.get("created_at"),
        "trigger_price": plan.get("trigger_price"),
        # v267 -- the order line. A call, not a branch, as below.
        "order_line": _order_line(plan),
        # Composite ranking from analytics.rank. Attached by the caller, which
        # ranks the whole set at once -- scoring one plan in isolation here
        # would mean loading every other plan per row.
        "follow_score": None,
        # v79 -- which row this is out of how many, when a scaled-out
        # position has been split into one row per leg. See
        # `_expand_plan_row`. 0/1 for a row that hasn't been split.
        "leg_index": 0,
        "leg_total": 1,
        # v194 B3 -- set only on a realised leg row (`_row_from_leg`).
        "leg_exit_reason": None,
        # v253 -- why the plan ended (CLOSED/CANCELLED only), for the SPA's
        # attention cues. A call, not a branch: this function is pinned at 15.
        "close_reason": _close_reason(plan),
        # v255 -- the chart's fill markers (CLOSED only). A call, as above.
        "closed_fills": _closed_fills(plan, trade),
    }
    # v177 -- the Plan cell's runner fields. One call and no branch here:
    # this function is pinned at complexity 15, every condition lives in the
    # helpers below.
    row.update(_runner_cell_fields(plan, trade, row))
    return row


# v177 -- the Plan cell's runner fields. Derived from what the plan already
# holds; nothing is stored. `tp1` and the two percentages feed the two-line
# cell of a PARTIAL runner with no TP2; `runner_exit_*` feed the closed cell
# of a plan that banked TP1 and then closed its runner.
_RUNNER_CELL_CLEARED = {"tp1": None, "best_pnl_pct": None, "stop_pnl_pct": None}
_NO_RUNNER_EXIT = {"runner_exit_price": None, "runner_exit_reason": None}


def _is_trailing_runner(row: dict) -> bool:
    """A PARTIAL plan whose runner trails with no TP2 (`plan_view` gives it
    `bar_kind == "trailing"`)."""
    return row.get("status") == "PARTIAL" and row.get("bar_kind") == "trailing"


def _runner_best_or_fill(row: dict) -> float | None:
    """The runner's best price since TP1, or the TP1 fill until a tick has
    recorded one -- a freshly banked runner still has a best price to show."""
    for key in ("runner_best", "banked_exit_price"):
        value = row.get(key)
        if isinstance(value, (int, float)):
            return value
    return None


def _runner_pnl_fields(row: dict) -> dict:
    """Per-share P&L % from the original entry at the runner's stop and at its
    best price. The one entry point for the status bar and the Plan cell, and
    independent of the live price, so the cell keeps line 2 when the feed is
    down."""
    stop, best = row.get("stop_loss"), _runner_best_or_fill(row)
    numbers = all(isinstance(v, (int, float)) for v in (stop, best))
    if not (_is_trailing_runner(row) and numbers):
        return {"stop_pnl_pct": None, "best_pnl_pct": None}
    return _trailing_pnl_ends(row, stop, best, row.get("direction") != "bearish")


def _runner_exit_reason(leg: dict) -> str | None:
    """What closed the runner. A v176 give-back stop rides a trail-stop leg
    reason, so `stop_source` names it."""
    if leg.get("stop_source") == "giveback":
        return "giveback"
    return leg.get("reason")


def _closed_manually_after_tp1(plan: dict, legs: list) -> bool:
    """A PARTIAL plan closed from the admin UI: `_close_plan` records a
    "manual" CLOSED transition and writes no runner leg, so TP1 is the only
    leg."""
    history = plan.get("status_history") or []
    return (plan.get("status") == "CLOSED"
            and len(legs) == 1 and legs[0].get("reason", "tp1") == "tp1"
            and bool(history) and history[-1].get("reason") in MANUAL_REASONS)


def _runner_exit_fields(plan: dict, trade: dict | None) -> dict:
    """The runner's actual exit on a CLOSED plan that banked TP1 first.

    An automated runner close appends its own leg (the last one). A manual
    close appends none, so the trade's own `exit_price` is the runner's exit;
    it is read here, before `_row_from_leg` overwrites the row's `exit_price`
    with the leg fill. An ACTIVE stop-out (one leg, `fraction: 1.0`) never
    banked TP1 and gets nothing.
    """
    if plan.get("status") != "CLOSED":
        return dict(_NO_RUNNER_EXIT)
    legs = plan.get("legs_realized") or []
    if len(legs) >= 2 and legs[-1].get("reason") != "tp1":
        return {"runner_exit_price": legs[-1].get("exit_price"),
                "runner_exit_reason": _runner_exit_reason(legs[-1])}
    price = (trade or {}).get("exit_price")
    if _closed_manually_after_tp1(plan, legs) and price is not None:
        return {"runner_exit_price": price, "runner_exit_reason": "manual"}
    return dict(_NO_RUNNER_EXIT)


def _banked_contribution(plan: dict, view) -> float | None:
    """v189 B3: the realized legs' share of the trade's R, `Σ fraction x r`
    (+1.00R for a +2R TP1 on half). Present exactly when `banked_r` is;
    `banked_r` keeps meaning the TP1 leg's own R."""
    if view.banked is None:
        return None
    return metrics.banked_contribution_r(plan.get("legs_realized") or [])


def _plan_row_r(plan: dict, trade: dict | None) -> float | None:
    """A closed plan's R is its trade's blended R. An open plan has none
    until `_attach_unrealized_pnl` prices it: the banked blend alone is not
    the trade's R (v189 B3)."""
    if trade is None or plan.get("status") not in _TERMINAL:
        return None
    return dash.closed_r(trade)


def _banked_tp1_fill(plan: dict) -> dict | None:
    """The TP1 fill of a plan that scaled out: its first leg, when that leg
    is TP1 (`reason` defaults as in `_closed_manually_after_tp1`) and left a
    runner (`fraction` < 1)."""
    legs = plan.get("legs_realized") or [{}]
    leg = legs[0]
    if leg.get("reason", "tp1") != "tp1" or not 0 < leg.get("fraction", 0) < 1:
        return None
    return {key: leg.get(key) for key in ("exit_price", "r", "fraction")}


def _closed_fills(plan: dict, trade: dict | None) -> dict | None:
    """v255: what the chart's fill markers need from a CLOSED plan. Its own
    key because the `banked_*` row fields are PARTIAL-only and drive table
    cells. `stop` is the stop in force at the close (`stop_loss` on a CLOSED
    row is the original one); `trade_r` is the whole trade's R, also on a leg
    row, whose `r_multiple` is the leg's."""
    if plan.get("status") != "CLOSED":
        return None
    working = plan.get("working_stop")
    return {"tp1": _banked_tp1_fill(plan),
            "trade_r": _plan_row_r(plan, trade),
            "stop": plan.get("stop_loss") if working is None else working}


def _live_r(row: dict, price: float) -> float | None:
    """Live R for an open row. A row with a banked TP1 leg gets the blended
    trade R, `metrics.open_trade_r` over that one leg (an open plan has
    realized at most its TP1 leg) -- None when the leg has no `r`. A row
    with nothing banked keeps the whole position's live R. Both measure
    against the ORIGINAL stop (`risk_stop`)."""
    entry, stop, direction = row.get("entry"), row.get("risk_stop"), row.get("direction")
    if row.get("banked_fraction") is None:
        return dash.unrealized_r(entry, stop, direction, price)
    banked_leg = {"fraction": row["banked_fraction"], "r": row.get("banked_r")}
    blended = metrics.open_trade_r(
        {"entry": entry, "stop_loss": stop, "direction": direction, "legs": [banked_leg]}, price)
    return None if blended is None else round(blended, 2)


def _runner_cell_fields(plan: dict, trade: dict | None, row: dict) -> dict:
    """Exactly the five v177 keys, for `_row_from_plan` to merge."""
    out = {"tp1": plan.get("tp1") if _is_trailing_runner(row) else None}
    out.update(_runner_pnl_fields(row))
    out.update(_runner_exit_fields(plan, trade))
    return out


def _leg_closed_at(plan: dict, trade: dict | None, leg: dict,
                   leg_index: int) -> str | None:
    """A leg's own close time, falling back to the plan's status_history
    for data predating v79's per-leg `closed_at` stamp (Task 1). Legs are
    normally appended in the order their transitions happen -- leg 0 the
    TP1 leg (the transition into PARTIAL), any later leg the runner's own
    close (the transition into CLOSED) -- so the positional match holds
    for every shape written by the plan manager, but it is still a match
    on ordering rather than on an identifier the leg carries.

    When no history entry matches either, fall back to when the POSITION
    reached its terminal state (`_terminal_at`) before the plan's own
    `created_at`. `created_at` predates every fill, so a row stamped with
    it is scored against the wrong day: `_in_today_scope` would drop a
    leg that closed today out of the Dashboard's Today/CLOSED scope.
    It stays only as the true last resort, for a row with no other date."""
    if leg.get("closed_at"):
        return leg["closed_at"]
    history = plan.get("status_history") or []
    wanted_status = "PARTIAL" if leg_index == 0 else "CLOSED"
    for entry in history:
        if entry.get("status") == wanted_status:
            return entry.get("at")
    return _terminal_at(plan, trade) or plan.get("created_at")


def _leg_outcome(entry: float | None, exit_price: float | None, is_bull: bool,
                  r: float | None) -> str:
    """Win/loss for one leg. The leg's own `r` is authoritative (the plan's
    Global Constraint: a leg's outcome is the sign of its own r) -- but a
    leg appended without one (`_check_bar_active`'s stop-out mirror path,
    plan_manager.py, appends a leg with no `r` key in some shapes) must NOT
    silently read as a win. Fall back to the sign of the realized move
    itself, in the same entry/exit/direction convention the rest of this
    row uses (see `realized_pnl_amount` above); only if even that is
    unavailable does this default to "win", same as before."""
    if r is not None:
        return "win" if r >= 0 else "loss"
    if entry is not None and exit_price is not None:
        diff = (exit_price - entry) * (1 if is_bull else -1)
        return "win" if diff >= 0 else "loss"
    return "win"


def _row_from_leg(plan: dict, trade: dict, leg: dict, leg_index: int, noted: set) -> dict:
    """One row for a single REALIZED leg of a scaled-out plan's position --
    the TP1 leg (leg_index 0) or the runner leg (leg_index 1). Built from
    _row_from_plan's row (so every other field -- ticker, strategy, badge,
    quality_score, ... -- stays identical to what the whole-position row
    already carried) with overrides for what actually happened on just
    this leg."""
    row = _row_from_plan(plan, trade, noted)
    entry = plan.get("entry_price")
    is_bull = plan.get("direction") == "bullish"
    shares = (
        round(trade["shares"] * leg.get("fraction", 0), 4)
        if trade.get("shares") is not None else None
    )
    exit_price = leg.get("exit_price")
    leg_r = leg.get("r")
    closed_at = _leg_closed_at(plan, trade, leg, leg_index)
    leg_trade = {"entry": entry, "exit_price": exit_price, "direction": plan.get("direction")}
    row.update({
        "status": "CLOSED",
        "outcome": _leg_outcome(entry, exit_price, is_bull, leg_r),
        "shares": shares,
        "open_shares": None,
        # The TP1 leg is a closed trade of its own: its target is TP1, not the
        # runner's TP2 that the PARTIAL plan's projection reports. A closed
        # runner leg is likewise TP2 (None for a trailing runner): the CLOSED
        # plan's projection falls back to TP1, which the banked leg already shows.
        "target": plan.get("tp1") if leg_index == 0 else plan.get("tp2"),
        "target_is_banked_tp1": False if leg_index == 0 else row["target_is_banked_tp1"],
        "exit_price": exit_price,
        "realized_pnl_amount": (
            round(shares * (exit_price - entry) * (1 if is_bull else -1), 2)
            if shares is not None and entry is not None and exit_price is not None
            else None
        ),
        "pnl_pct": dash.closed_pnl(leg_trade),
        # The leg's own `r` is the source of truth (the plan's Global
        # Constraint) -- NOT a recomputation through `dash.closed_r`, which
        # needs a `stop_loss` this synthetic leg_trade dict doesn't carry
        # and would silently return None for every scaled-out leg.
        "r_multiple": leg_r,
        "banked_fraction": None,
        "banked_exit_price": None,
        "banked_r": None,
        "banked_contribution_r": None,
        "closed_at": closed_at,
        # The leg's OWN holding period -- from the position's open to this
        # leg's own close, not the whole position's span (`_row_from_plan`'s
        # inherited `held_hours` measures the trade's overall opened_at ->
        # closed_at, and on a still-open PARTIAL that end is "now", which
        # would make an already-closed leg's row keep growing every refresh).
        "held_hours": _held_hours(row.get("opened_at"), closed_at),
        "today": _in_today_scope("CLOSED", closed_at),
        "leg_index": leg_index,
        # v194 B3 -- what closed THIS leg (legs realise in close order, so
        # leg 1 may be a stop); `giveback` for a v176 give-back stop.
        "leg_exit_reason": _runner_exit_reason(leg),
        # v177 -- a leg row is always CLOSED: the two-line runner cell never
        # applies to it, even on the TP1 leg of a still-PARTIAL plan. Keep
        # `bar_kind` (the Trades page's leg icon) and the runner-exit fields
        # (both rows of a closed partial trade show the runner's exit).
        **_RUNNER_CELL_CLEARED,
    })
    return row


def _expand_plan_row(plan: dict, trade: dict | None, noted: set) -> list[dict]:
    """Split a scaled-out plan's position into one row per realized leg,
    plus (if the runner is still open) one more row for the remainder --
    v79's leg-accurate Trades table. A plan that never scaled out returns
    exactly the one row _row_from_plan already built, unchanged."""
    legs = plan.get("legs_realized") or []
    if not legs:
        return [_row_from_plan(plan, trade, noted)]

    t = trade or {}
    still_open = plan.get("status") != "CLOSED"
    total = len(legs) + (1 if still_open else 0)
    rows = [_row_from_leg(plan, t, leg, i, noted) for i, leg in enumerate(legs)]
    if still_open:
        remainder = _row_from_plan(plan, trade, noted)
        remainder["leg_index"] = len(legs)
        rows.append(remainder)
    for row in rows:
        row["leg_total"] = total
    return rows


def _row_from_trade(t: dict, noted: set) -> dict:
    """A trade no plan claimed: legacy v1, or an orphan whose plan is gone.

    Orphans are deliberately included rather than dropped -- losing real
    trading history is a worse failure than showing a row unjoined.
    """
    return {
        "id": t.get("id"),
        "origin": "legacy",
        "status": _LEGACY_STATUS.get(t.get("status"), "CLOSED"),
        # Legacy rows ARE the trade, so their raw status is the outcome.
        "outcome": t.get("status"),
        "ticker": t.get("ticker"),
        "direction": t.get("direction"),
        "strategy": t.get("strategy"),
        "horizon": t.get("horizon_key"),
        "badge": t.get("badge"),
        # v86 -- same default as _row_from_plan: a legacy/pre-v86 trade has
        # no cohort opinion, which reports as COHORT_UNKNOWN rather than a
        # null the chip would have to special-case.
        "cohort_label": t.get("cohort_label") or "COHORT_UNKNOWN",
        "cohort_stats": t.get("cohort_stats") or {},
        "tier": t.get("tier"),
        "confidence_level": t.get("confidence_level"),
        "confidence_score": t.get("confidence_score"),
        "quality_score": t.get("quality_score"),
        "entry": t.get("entry"),
        "stop_loss": t.get("stop_loss"),
        "target": t.get("take_profit"),
        "target1": t.get("take_profit"),
        "target2": t.get("target2"),
        "target_is_banked_tp1": False,
        "stop_kind": "risk",
        "bar_kind": "none",
        "runner_best": None,
        # v177 -- the Plan cell's runner fields. A legacy trade never scales
        # out, so none apply; emitted as null so both origins share one shape.
        "tp1": None,
        "best_pnl_pct": None,
        "stop_pnl_pct": None,
        "runner_exit_price": None,
        "runner_exit_reason": None,
        "distance_to_trigger_r": None,
        "bars_to_expiry": None,
        "floor_r": None,
        "price_r": None,
        "headroom_r": None,
        "banked_fraction": None,
        "banked_exit_price": None,
        "banked_r": None,
        "banked_contribution_r": None,
        "risk_reward": t.get("risk_reward_ratio"),
        "shares": t.get("shares"),
        "entry_shares": t.get("shares"),
        # Legacy v1 trades have no PARTIAL status and never scale out --
        # the full size stays open until the whole position closes at once.
        "open_shares": t.get("shares") if t.get("status") == "open" else None,
        "position_value": t.get("position_value"),
        "current_price": None,
        "current_price_stale": False,
        "price_age_s": None,
        "price_as_of": None,
        "exit_price": t.get("exit_price"),
        "realized_pnl_amount": t.get("realized_pnl_amount"),
        "pnl_pct": dash.closed_pnl(t),
        "r_multiple": dash.closed_r(t),
        # See `_row_from_plan`'s matching field. Legacy v1 trades never scale
        # out, so `risk_stop` is always the same value shown as `stop_loss`.
        "risk_stop": t.get("stop_loss"),
        "held_hours": _held_hours(t.get("opened_at"), t.get("closed_at")),
        "opened_at": t.get("opened_at"),
        "closed_at": t.get("closed_at"),
        "has_note": t.get("id") in noted,
        # See `_row_from_plan`'s "today" for what this represents.
        "today": _in_today_scope(_LEGACY_STATUS.get(t.get("status"), "CLOSED"),
                                 t.get("closed_at")),
        # SR53. A legacy trade has no plan, so it has no creation time apart
        # from its open, no trigger it waited on, and no ranking. Emitted as
        # null rather than omitted, so both origins return one shape -- the
        # same rule the detail payload follows.
        "created_at": t.get("opened_at"),
        "trigger_price": None,
        "order_line": None,
        "follow_score": None,
        # v79 -- a legacy trade never scales out, so it is never split.
        "leg_index": 0,
        "leg_total": 1,
        # v194 B3 -- set only on a realised leg row (`_row_from_leg`).
        "leg_exit_reason": None,
        # v253 -- a legacy trade never gets an attention cue (Handoff 10).
        "close_reason": None,
        # v255 -- no plan, no legs and no working stop to report.
        "closed_fills": None,
    }


def _noted_ids() -> set:
    """Ids with a journal note, for the `has_note` flag and its filter.

    Read once per request rather than per row. A missing or unreadable
    journal degrades to "no notes" -- it must never fail the trades list.
    """
    try:
        from swingbot.core.analytics.journal import JournalStore
        from swingbot.core.infra import read_memo
        from swingbot.core.tracking.origin import ALL

        def load() -> list[dict]:
            return [{"trade_id": e.get("trade_id")}
                    for e in JournalStore().entries(cohort=ALL) if e.get("note")]

        # v217 V217-3: memoised per request, so a second build_rows pass (the
        # dashboard's today block) does not read the journal again.
        return {e["trade_id"] for e in read_memo.records(read_memo.NOTED_IDS, load)}
    except Exception:
        return set()


def _note_for(trade_id: str | None) -> str | None:
    """The note TEXT for one position, for the detail payload.

    `has_note` on the row answers "is there one"; the Notes tab needs the
    words, and there is no journal endpoint in v1 to fetch them from -- so
    without this the tab could write a note through
    `PUT /trades/{id}/note` and then never read it back.

    Notes attach to the TRADE id: `set_note` resolves a plan-backed position
    to its linked trade before writing, so callers must pass the trade id
    rather than the plan id or the lookup silently misses.

    Same defensive read as `_noted_ids` -- an unreadable journal degrades to
    "no note" rather than failing the whole detail response.
    """
    if not trade_id:
        return None
    try:
        from swingbot.core.analytics.journal import JournalStore
        from swingbot.core.tracking.origin import ALL
        for entry in JournalStore().entries(cohort=ALL):
            if entry.get("trade_id") == trade_id:
                return entry.get("note") or None
    except Exception:
        return None
    return None


def _attach_follow_scores(rows: list[dict], plans: list[dict]) -> None:
    """Fill in `follow_score` for the plan-backed rows, in one pass.

    SR53. This is the plans board's ranking column, and the parity audit found
    it nowhere in the SPA because it was never on the wire.

    Scored for the whole set at once rather than per row: `follow_score` is a
    composite over the plan population (`analytics.rank`), so scoring one plan
    in isolation would mean loading every other plan once per row. Failure is
    silent and leaves every score None -- a ranking is a nicety, and the list
    itself must not 500 because the ranker did.
    """
    try:
        from swingbot.core.analytics.rank import follow_score
        from swingbot.core.planning.plan_engine import plan_from_dict
    except Exception:
        return

    by_id: dict[str, float] = {}
    for plan in plans:
        try:
            by_id[plan["plan_id"]] = follow_score(plan_from_dict(plan))
        except Exception:
            continue

    for row in rows:
        if row["id"] in by_id:
            row["follow_score"] = by_id[row["id"]]


def _join(plans: list[dict], trades: list[dict]) -> tuple[list[tuple[dict, dict | None]], list[dict]]:
    """build_rows' join: each plan with its trade (the last trade naming it), then the trades no
    plan claimed -- legacy v1, or an orphan whose plan is gone. Shared with `lifecycle_marks`
    (v250 V250-21), so the Dashboard's counts and the Closed table walk the same rows."""
    by_plan_id: dict[str, dict] = {}
    for t in trades:
        pid = t.get("plan_id")
        if pid:
            by_plan_id[pid] = t
    # Structural: a trade cannot be emitted twice because it is only
    # reached when its plan_id matched nothing above.
    claimed = {p.get("plan_id") for p in plans}
    unclaimed = [t for t in trades if not t.get("plan_id") or t.get("plan_id") not in claimed]
    return [(p, by_plan_id.get(p.get("plan_id"))) for p in plans], unclaimed


def _plan_mark(plan: dict, trade: dict | None) -> dict:
    """`_row_from_plan`'s status, closed_at and today, without building the row."""
    status = plan.get("status")
    closed_at = (trade or {}).get("closed_at")
    if not trade and status in _UNFILLED_TERMINAL:
        closed_at = _terminal_at(plan, None)
    return {"status": status, "closed_at": closed_at,
            "today": _in_today_scope(status, _terminal_at(plan, trade))}


def _leg_mark(plan: dict, trade: dict, leg: dict, leg_index: int) -> dict:
    """`_row_from_leg`'s status, closed_at and today."""
    closed_at = _leg_closed_at(plan, trade, leg, leg_index)
    return {"status": "CLOSED", "closed_at": closed_at, "today": _in_today_scope("CLOSED", closed_at)}


def _plan_marks(plan: dict, trade: dict | None) -> list[dict]:
    """`_expand_plan_row`'s rows as marks: one per realized leg, plus the remainder while the plan
    is not CLOSED; a plan that never scaled out is its one row."""
    legs = plan.get("legs_realized") or []
    if not legs:
        return [_plan_mark(plan, trade)]
    t = trade or {}
    marks = [_leg_mark(plan, t, leg, i) for i, leg in enumerate(legs)]
    if plan.get("status") != "CLOSED":
        marks.append(_plan_mark(plan, trade))
    return marks


def _trade_mark(t: dict) -> dict:
    """`_row_from_trade`'s status, closed_at and today."""
    status = _LEGACY_STATUS.get(t.get("status"), "CLOSED")
    return {"status": status, "closed_at": t.get("closed_at"),
            "today": _in_today_scope(status, t.get("closed_at"))}


def lifecycle_marks(trades: list[dict]) -> list[dict]:
    """Each ``build_rows(trades)`` row's ``status``, ``closed_at`` and ``today``, in its order,
    without building the rows (v250 V250-21): the Dashboard's lifecycle strips read only these.
    Same join and same helpers as the rows; tests/admin_perf/test_lifecycle_marks.py pins the
    two equal on every row shape. Reads the plans only: no journal, no follow scores."""
    pairs, unclaimed = _join(PlanStore().records(), trades)
    marks = [mark for plan, trade in pairs for mark in _plan_marks(plan, trade)]
    return marks + [_trade_mark(t) for t in unclaimed]


def build_rows(trades: list[dict] | None = None) -> list[dict]:
    """The join. Every row the collection can return, unfiltered.

    `trades` is the full, unfiltered trade list when the caller has already
    read it (the dashboard has); omitted, it is read here. Passing a filtered
    list would silently drop rows, so only ever pass the whole log.
    """
    plans = PlanStore().records()
    if trades is None:
        trades = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    noted = _noted_ids()

    pairs, unclaimed = _join(plans, trades)
    rows = []
    for plan, trade in pairs:
        rows.extend(_expand_plan_row(plan, trade, noted))
    _attach_follow_scores(rows, plans)
    rows += [_row_from_trade(t, noted) for t in unclaimed]
    return rows


def _looks_like_a_plan_id(value: str) -> bool:
    """NG1's invariant, applied as routing.

    Plan ids are 36-char dashed uuid4s; trade ids are 16 dash-free
    alphanumerics. The spaces are disjoint by length AND by charset, so a
    bare id names its own store and needs no `plan:` / `trade:` prefix.
    Pinned by tests/admin/test_id_uniqueness.py -- if that ever fails, this
    function is the first thing that breaks.
    """
    return len(value) == 36 and value.count("-") == 4


# v171 D2: response key -> the plan record's flat field (V171-17).
_QUOTE_PLAN_FIELDS = (("at", "quote_at"), ("kind", "quote_kind"), ("age_s", "quote_age_s"),
                      ("session", "quote_session"), ("confirmed", "price_confirmed"))


def _quote_label(stamp: dict, plan: dict | None, trade: dict | None) -> str | None:
    """v262: the freshness line (`freshness.label_line`) from the stamp shown,
    the plan's ticker and its issue time. The SPA renders it as given."""
    p, t = plan or {}, trade or {}
    return label_line(ticker=p.get("ticker") or t.get("ticker") or "", kind=stamp.get("kind"),
                      confirmed=stamp.get("confirmed"), session=stamp.get("session"),
                      quote_at=stamp.get("at"), issued_at=p.get("issued_at") or t.get("issued_at"))


def _quote_stamp(plan: dict | None, trade: dict | None) -> dict | None:
    """The quote a posted plan was built from (v171 D2), or None before v171.

    The trade record's `quote` is written with the trade (V171-20) and wins;
    a plan with no trade row carries the same values as flat fields. No
    read-time upcasting: a row without them answers None and the SPA shows
    n/a (docs/claude/schema-evolution.md). v262 adds `label`, computed from
    those stamped fields (not stored).
    """
    quote = (trade or {}).get("quote")
    if isinstance(quote, dict):
        stamp = {key: quote.get(key) for key, _ in _QUOTE_PLAN_FIELDS}
    elif not plan or plan.get("quote_kind") is None:
        return None
    else:
        stamp = {key: plan.get(field) for key, field in _QUOTE_PLAN_FIELDS}
    return {**stamp, "label": _quote_label(stamp, plan, trade)}


def _risk_notice_detail_lines(plan: dict | None, trade: dict | None) -> list[str] | None:
    """v183: the alert's squeeze/event lines, from the snapshot saved when it went
    out (plan doc first, then the paper record) -- never rebuilt, so the page
    matches the alert. None for longs and pre-v183 rows."""
    snapshot = (plan or {}).get("risk_notice") or (trade or {}).get("risk_notice")
    return risk_notice_lines(snapshot, currency=config.CURRENCY_SYMBOL) if snapshot else None


def _recorded_sizing_view(sizing: dict, shares, entry, stop, stamp, direction: str) -> dict:
    """The size_for result re-expressed on the shares actually shown."""
    if shares is None or "gap_sized" not in sizing:
        return dict(sizing)
    return {**sizing, "risk_amount": round(float(shares) * abs(float(entry) - float(stop)), 2),
            "gap_risk_amount": gap_risk_amount_for(shares, entry, stop, stamp, direction=direction)}


def _gap_stamp_for(p: dict, t: dict) -> tuple[str, dict] | None:
    """The saved stamp, plan first, for a short or an explicitly stamped long."""
    stamp = p.get("gap_sizing") or t.get("gap_sizing")
    direction = (p or t).get("direction")
    if not stamp or direction not in ("bullish", "bearish"):
        return None
    if direction == "bullish" and "n_down_gaps" not in stamp:
        return None
    return direction, stamp


def _p99_keys(direction: str, stamp: dict) -> dict:
    """Keep the short response shape and expose the adverse-side long percentile."""
    if direction == "bearish":
        return {"up_gap_p99_pct": stamp.get("up_gap_p99_pct")}
    return {"up_gap_p99_pct": None, "down_gap_p99_pct": stamp.get("down_gap_p99_pct")}


def _gap_sizing_detail(plan: dict | None, trade: dict | None) -> dict | None:
    """The order block's share count and gap-risk line for a stamped short or long."""
    p, t = plan or {}, trade or {}
    found = _gap_stamp_for(p, t)
    if found is None:
        return None
    direction, stamp = found
    entry = t.get("entry") or p.get("trigger_price") or p.get("entry_price")
    stop = t.get("stop_loss") or p.get("stop_loss")
    sizing = size_for(entry, stop, direction=direction, gap_sizing=stamp) or {}
    shares = t["shares"] if t.get("shares") is not None else sizing.get("shares")
    view = _recorded_sizing_view(sizing, shares, entry, stop, stamp, direction)
    return {"rule": stamp.get("rule"), **_p99_keys(direction, stamp),
            "shares": shares, "risk_amount": view.get("risk_amount"),
            "gap_risk_amount": view.get("gap_risk_amount"), "gap_sized": bool(view.get("gap_sized")),
            "line": gap_risk_line(view, currency=config.CURRENCY_SYMBOL)}


def _band_stop_detail(plan: dict) -> str | None:
    return band_stop_line(plan or {}, currency=config.CURRENCY_SYMBOL)


def _plan_detail(plan: dict, trade: dict | None) -> dict:
    """Heavy fields for a plan-backed position.

    `trade_id` is deliberately exposed: the plan id is the public identity,
    but close/cancel/delete act on the underlying trade record, and the SPA
    would otherwise have no way to name it.
    """
    t = trade or {}
    return {
        **plan_why_fields(plan, trade),
        "trade_id": t.get("id"),
        "note": _note_for(t.get("id")),
        "created_at": plan.get("created_at"),
        "plan_source": plan.get("source"),
        "entry_type": plan.get("entry_type"),
        "trigger_price": plan.get("trigger_price"),
        "expiry_bars": plan.get("expiry_bars"),
        "tp1_fraction": plan.get("tp1_fraction"),
        "breakeven_trigger_fraction": plan.get("breakeven_trigger_fraction"),
        "trail_atr_mult": plan.get("trail_atr_mult"),
        "working_stop": plan.get("working_stop"),
        "runner_high_close": plan.get("runner_high_close"),
        "stop_mult_applied": plan.get("stop_mult_applied"),
        "quality_breakdown": plan.get("quality_breakdown") or [],
        "badge_stats": plan.get("badge_stats") or {},
        "status_history": plan.get("status_history") or [],
        "legs_realized": plan.get("legs_realized") or [],
        "legs": t.get("legs") or [],
        "confidence_breakdown": t.get("confidence_breakdown"),
        "explanation": t.get("explanation"),
        "confirmed_by": t.get("confirmed_by") or [],
        "target_sources": t.get("target_sources") or [],
        "stop_sources": t.get("stop_sources") or [],
        "target2_sources": t.get("target2_sources") or [],
        "sizing_mode": t.get("sizing_mode"),
        "account_balance_after": t.get("account_balance_after"),
        "quote": _quote_stamp(plan, trade),
        "risk_notice_lines": _risk_notice_detail_lines(plan, trade),
        "gap_sizing": _gap_sizing_detail(plan, trade),
        "band_stop_line": _band_stop_detail(plan),
    }


def _legacy_detail(t: dict) -> dict:
    """Same keys as _plan_detail, with the plan-only fields None.

    One detail shape rather than two: the SPA renders one Plan tab, and
    branching it on `origin` would double the component for a handful of
    fields that are simply absent on older records.
    """
    return {
        **legacy_why_fields(t),
        "trade_id": t.get("id"),
        "note": _note_for(t.get("id")),
        "created_at": t.get("opened_at"),
        "plan_source": t.get("source"),
        "entry_type": None,
        "trigger_price": None,
        "expiry_bars": None,
        "tp1_fraction": None,
        "breakeven_trigger_fraction": None,
        "trail_atr_mult": None,
        "working_stop": None,
        "runner_high_close": None,
        "stop_mult_applied": None,
        "quality_breakdown": [],
        "badge_stats": {},
        "status_history": [],
        "legs_realized": [],
        "legs": t.get("legs") or [],
        "confidence_breakdown": t.get("confidence_breakdown"),
        "explanation": t.get("explanation"),
        "confirmed_by": t.get("confirmed_by") or [],
        "target_sources": t.get("target_sources") or [],
        "stop_sources": t.get("stop_sources") or [],
        "target2_sources": t.get("target2_sources") or [],
        "sizing_mode": t.get("sizing_mode"),
        "account_balance_after": t.get("account_balance_after"),
        "quote": _quote_stamp(None, t),
        "risk_notice_lines": _risk_notice_detail_lines(None, t),
        "gap_sizing": _gap_sizing_detail(None, t),
        "band_stop_line": None,
    }


@api_v1.route("/trades/<trade_id>", methods=["GET"])
@require_auth
def get_trade(trade_id: str):
    """One position, as the list row plus a `detail` object.

    Spec v11 open question 1, answered: detail EXTENDS the list row rather
    than being its own shape, so a detail response drops straight into the
    SPA's store beside list rows instead of needing reconciliation.

    Looks in one store, not both -- see _looks_like_a_plan_id.
    """
    noted = _noted_ids()
    log = TradeLog()

    if _looks_like_a_plan_id(trade_id):
        plan = PlanStore().get_record(trade_id)
        if plan is None:
            return error("not_found", f"No trade with id {trade_id!r}", 404)
        trade = next(
            (t for t in log.get_trades(status=None, limit=None) or []
             if t.get("plan_id") == trade_id),
            None,
        )
        row = to_account_currency([_row_from_plan(plan, trade, noted)])[0]
        row["detail"] = _plan_detail(plan, trade)
        # SR53. Ranked against the whole plan population, exactly as the list
        # does -- follow_score is a composite, so scoring this plan alone would
        # give a different number from the one the list shows for the same row.
        # `test_detail_row_fields_match_the_list_exactly` is what caught that.
        _attach_follow_scores([row], PlanStore().records())
    else:
        trade = log.get_trade_by_id(trade_id)
        if trade is None:
            return error("not_found", f"No trade with id {trade_id!r}", 404)
        row = to_account_currency([_row_from_trade(trade, noted)])[0]
        row["detail"] = _legacy_detail(trade)

    _attach_current_prices([row])
    _attach_status_fields([row])
    _attach_unrealized_pnl([row])
    _strip_internal_fields([row])
    row["market_meta"] = _page_market_meta([row])
    return jsonify(row)


#: `sort=status` means "how close is this to its target", not the status
#: word. Alphabetical status is meaningless to a trader; progress is the
#: thing the column actually draws. SR16 step 5.
_SORT_ALIASES = {"status": "progress_pct"}


def _sort_key(field: str):
    """None sorts to the bottom rather than raising -- a half-populated row
    must never 500 the whole list."""
    def key(row):
        value = row.get(field)
        return (value is None, value if value is not None else "")
    return key


def _sorted_rows(rows: list[dict], field: str, descending: bool) -> list[dict]:
    """Sort, with valueless rows last in BOTH directions.

    `sort(key=..., reverse=True)` reverses the whole comparison including the
    is-None flag, so the plain version floats every null to the TOP on
    descending -- a user asking for "closest to target first" would get a
    screenful of rows with no live price. Partitioning first is what makes
    "missing" mean "last" rather than "extreme".
    """
    field = _SORT_ALIASES.get(field, field)
    present = [r for r in rows if r.get(field) is not None]
    missing = [r for r in rows if r.get(field) is None]
    try:
        present.sort(key=_sort_key(field), reverse=descending)
    except TypeError:
        # Mixed types in one column: fall back to string order rather than
        # 500 the list.
        present.sort(key=lambda r: str(r.get(field) or ""), reverse=descending)
    return present + missing


def _filter_by_status(rows: list[dict], value: str) -> list[dict]:
    """Match the `status` filter, case-insensitively, with one alias.

    NG54. This was an exact, case-sensitive string compare, which meant the
    SPA's own chips matched nothing: they send the lowercase legacy vocabulary
    (`open`, `cancelled`, `expired`) and rows carry the uppercase plan
    vocabulary. Every chip but "All" returned an empty list, and it looked
    exactly like "no trades in that state".

    `open` is an alias for ACTIVE-or-PARTIAL rather than a status of its own.
    A partially-realised position is still open, and making the user pick
    between two chips to see all their live trades would be exposing how the
    plan lifecycle is stored rather than what they asked for.
    """
    want = value.strip().lower()
    if want == "open":
        return [r for r in rows if r.get("status") in _OPEN_STATUSES]
    return [r for r in rows if str(r.get("status") or "").lower() == want]


#: v218 P3-c: sorts that price the whole set before slicing (see `list_trades`),
#: so a page sorted on one may read a live price and is never conditional.
_PRICED_SORT_FIELDS = frozenset({"progress_pct", "pnl_pct", "r_multiple"})
_CLOSED_OUTCOMES = frozenset({"win", "loss"})


def _closed_filter(args: MultiDict) -> bool:
    """status=closed or outcome=win|loss, read the way `list_trades` reads them."""
    status = str(args.get("status") or "").strip().lower()
    outcome = str(args.get("outcome") or "").strip().lower()
    return status == "closed" or outcome in _CLOSED_OUTCOMES


def _priced_sort(args: MultiDict) -> bool:
    field = str(args.get("sort") or "").lstrip("-")
    return _SORT_ALIASES.get(field, field) in _PRICED_SORT_FIELDS


def closed_only_query(args: MultiDict) -> bool:
    """v218 P3-c: may this /trades query answer 304? The audit's verdict, as code.

    Only a page that can hold closed rows alone, with no sort that prices rows.
    Two more conditions come from the audit (v206 `### Plan 3 route audits`).
    The refresher must be on: off, a closed row's FX can come from the pair
    frame, which no tag input versions. And the ET date must equal the Berlin
    date: `follow_score` counts days in ET (`rank.follow_score`), and the tag
    keys only the Berlin date, so the shape is admitted from 06:00 to 24:00
    Berlin, when one date also names the other.
    """
    from swingbot.core.market import session
    from swingbot.core.marketdata.shared import admin_refresh
    return (_closed_filter(args) and not _priced_sort(args) and admin_refresh.refresher_on()
            and session.market_today() == fx_convert.berlin_today())


@api_v1.route("/trades", methods=["GET"])
@require_auth
@conditional("trades", closed_only_query)
@read_scope
def list_trades():
    params = parse_collection_params(
        request.args, allowed_filters=FILTERS, sortable=SORTABLE
    )

    rows = to_account_currency(build_rows())

    # Filter -> sort -> slice, in that order, so `total` is the post-filter
    # pre-slice count the collection convention requires.
    rows, filters = _apply_closed_window(rows, params.filters)
    for key, value in filters.items():
        if key in _BOOLEAN_FILTERS:
            want = str(value).strip().lower() in _TRUTHY
            rows = [r for r in rows if bool(r.get(key)) is want]
        elif key == "status":
            rows = _filter_by_status(rows, str(value))
        elif key == "outcome":
            # Case-insensitive, like status. Values outside _OUTCOMES simply
            # match nothing rather than 400ing: an unknown filter value is a
            # request for an empty set, and the collection convention reserves
            # 400 for a malformed request, not an unsatisfiable one.
            want = str(value).strip().lower()
            rows = [r for r in rows
                    if str(r.get("outcome") or "").lower() == want]
        elif key == "ticker":
            want = str(value).strip().lower()
            rows = [r for r in rows if want in str(r.get("ticker") or "").lower()]
        elif key in _CASELESS_FILTERS:
            want = str(value).strip().lower()
            field = _FILTER_KEYS.get(key, key)
            rows = [r for r in rows
                    if str(r.get(field) or "").strip().lower() == want]
        elif key in _RANGE_FILTERS:
            bound = _as_date(str(value))
            if key == "opened_from":
                rows = [r for r in rows
                        if (d := _row_opened_date(r)) is not None and d >= bound]
            else:
                rows = [r for r in rows
                        if (d := _row_opened_date(r)) is not None and d <= bound]
        else:
            field = _FILTER_KEYS.get(key, key)
            rows = [r for r in rows if str(r.get(field) or "") == str(value)]

    field, direction = params.sort or ("opened_at", "desc")
    # progress_pct/pnl_pct/r_multiple are only live-priced AFTER slicing
    # (a price is fetched for at most one page of tickers) -- a sort on any
    # of the three has to compute it for the whole set first, or it sorts on
    # a column that is still None for every open row.
    if _SORT_ALIASES.get(field) == "progress_pct" or field in ("pnl_pct", "r_multiple"):
        _attach_current_prices(rows)
        _attach_status_fields(rows)
        _attach_unrealized_pnl(rows)
    rows = _sorted_rows(rows, field, direction == "desc")

    total = len(rows)
    start = (params.page - 1) * params.per_page
    page_rows = rows[start:start + params.per_page]

    _attach_current_prices(page_rows)
    _attach_status_fields(page_rows)
    _attach_unrealized_pnl(page_rows)
    _strip_internal_fields(page_rows)
    body = collection(page_rows, total, params.page, params.per_page)
    body["prices_as_of"] = _prices_as_of(page_rows)
    body["market_meta"] = _page_market_meta(page_rows)
    return jsonify(body)


def _prices_as_of(page_rows: list[dict]) -> str | None:
    """v201: with the refresher on, the OLDEST input's as-of among the priced
    rows (the page is only as fresh as its stalest price); off, today's
    now-stamp whenever any row is priced."""
    from swingbot.core.marketdata.shared import admin_refresh
    if not admin_refresh.refresher_on():
        return (datetime.now(timezone.utc).isoformat(timespec="seconds")
                if any(row.get("current_price") is not None for row in page_rows)
                else None)
    stamps = [row["price_as_of"] for row in page_rows
              if row.get("current_price") is not None and row.get("price_as_of")]
    return min(stamps, key=datetime.fromisoformat, default=None)


def _position_rows(rows: list[dict]) -> list[dict]:
    """Rows that hold a position: not terminal, not PENDING, with a ticker."""
    return [r for r in rows
            if r["status"] not in _TERMINAL and r["status"] != "PENDING" and r.get("ticker")]


def _row_quote(row: dict):
    """The door's `MarketQuote`, rebuilt from the row's quote fields."""
    from swingbot.admin.market_values import MarketQuote
    price = (None if row.get("price_kind") == trade_progress.PRICE_PREV_CLOSE
             else row.get("current_price"))
    return MarketQuote(str(row["ticker"]).upper(), price,
                       row.get("price_as_of"), row.get("price_age_s"),
                       bool(row.get("price_refreshing")), row.get("price_error"))


def _page_market_meta(rows: list[dict]) -> dict:
    """`MarketMeta` for a page: unpriced positions and FX gaps count as missing."""
    from swingbot.admin.market_values import total_meta
    from swingbot.core.marketdata.shared import admin_refresh
    pos = _position_rows(rows)
    fx = missing_count(pos)
    if admin_refresh.refresher_on():
        return total_meta([_row_quote(r) for r in pos], extra_missing=fx)
    unpriced = sum(1 for r in pos if r.get("current_price") is None)
    return total_meta([], extra_missing=fx + unpriced)


def _status_fields(row: dict, price: float | None) -> dict:
    """The status-bar numbers; the arithmetic lives in `trade_progress`."""
    return trade_progress.status_fields(row, price)


def _trailing_status_fields(row: dict, price: float | None, *,
                            price_kind: str = trade_progress.PRICE_LIVE) -> dict:
    """The status bar for a PARTIAL runner that has no TP2 (see
    `trade_progress.trailing_bar_fields`), plus the runner P&L ends."""
    out = trade_progress.trailing_bar_fields(row, price, price_kind=price_kind)
    if out["progress_pct"] is not None:
        # Same entry point as the Plan cell (`_row_from_plan` already wrote these
        # keys; on this priced path `runner_best` is a number, so the value is
        # identical and a second attach pass stays idempotent).
        out.update(_runner_pnl_fields(row))
    return out


def _trailing_pnl_ends(row: dict, stop: float, best: float, is_bull: bool) -> dict:
    """P&L % (vs the original fill) at the bar's two ends: the trailing stop
    being hit (0%) and the best price since TP1 (100%)."""
    entry = row.get("entry")
    if not isinstance(entry, (int, float)) or not entry:
        return {"stop_pnl_pct": None, "best_pnl_pct": None}
    sign = 1 if is_bull else -1
    return {"stop_pnl_pct": round((stop - entry) * sign / entry * 100, 2),
            "best_pnl_pct": round((best - entry) * sign / entry * 100, 2)}


def _attach_status_fields(rows: list[dict]) -> None:
    """Merge the status-bar fields into every row, terminal ones included.

    Every row gets all five keys. A cell that has to ask whether a field
    exists before reading it is a cell with two rendering paths, and the
    second one only runs on data nobody tests with.
    """
    for row in rows:
        price = row.get("current_price")
        kind = row.get("price_kind", trade_progress.PRICE_LIVE)
        if trade_progress.uses_trailing_bar(row):
            row.update(_trailing_status_fields(row, price, price_kind=kind))
        else:
            row.update(trade_progress.row_progress(row, price, price_kind=kind))


def _attach_unrealized_pnl(rows: list[dict]) -> None:
    """Live pnl_pct/r_multiple/realized_pnl_amount for a row that hasn't
    closed yet -- must run AFTER `_attach_current_prices` so `current_price`
    is there to compute from.

    `_row_from_plan`/`_row_from_trade` leave these three None on every
    still-open row (there is no exit_price yet for `dash.closed_pnl`/
    `closed_r` to read), which is the exact display gap that made a PARTIAL
    position look unpriced -- it has real live P&L, just not the terminal
    kind those two functions compute.

    Reads `risk_stop` (the original stop, set by the two row builders and
    published on the wire since v166). Like `_attach_status_fields`, this
    may run twice on the same row objects when a request sorts by a field
    that needs a price for every row, not just the page (see the
    `_SORT_ALIASES` branch in `list_trades`), so it only ever reads it.

    v189 B3: a row with a banked TP1 leg gets the blended trade R (`_live_r`).

    Sets transient `_display_shares` when a row has realized a leg; this is
    applied to the public `shares` field exactly once by `_strip_internal_fields`
    to avoid overwriting the original value before all P&L calculations complete.
    """
    for row in rows:
        if row["status"] in _TERMINAL or row["status"] == "PENDING":
            continue
        price = row.get("current_price")
        entry, direction = row.get("entry"), row.get("direction")
        if price is not None and entry is not None:
            row["pnl_pct"] = dash.unrealized_pnl(entry, direction, price)
            row["r_multiple"] = _live_r(row, price)
            row["realized_pnl_amount"], row["fx_missing"] = convert_amount(
                dash.unrealized_pnl_amount(entry, direction, row.get("open_shares"), price),
                row.get("ticker"), fx_convert.berlin_today())
        # Store the display value in a transient field; apply it exactly once
        # in _strip_internal_fields after all passes are complete.
        if row.get("open_shares") is not None:
            row["_display_shares"] = row["open_shares"]


def _strip_internal_fields(rows: list[dict]) -> None:
    """Drop the transient `_display_shares` key -- must run exactly once,
    after every other row transform, so it never leaks onto the wire and
    breaks the row's declared shape.

    Applies `_display_shares` to the public `shares` field for partially-realized
    rows (v79), showing the true remaining share count instead of the original
    size. This override happens exactly once here, after all possible passes of
    `_attach_unrealized_pnl` are complete, so the original `shares` value is
    preserved for each P&L calculation pass. (`risk_stop`, transient as
    `_risk_stop` until v166, is a public field now and is kept.)
    """
    for row in rows:
        if "_display_shares" in row:
            row["shares"] = row.pop("_display_shares")
        else:
            row.pop("_display_shares", None)


def _attach_layer_prices(live: list[dict]) -> None:
    """v171: price the live rows with one shared-layer batch. The age fields
    carry the staleness signal, so `current_price_stale` stays False; an
    empty cache leaves the row exactly as a failed fetch does today."""
    from swingbot.admin import freshness
    quotes = freshness.page_quotes([r["ticker"] for r in live],
                                   dashboard=freshness.from_dashboard())
    for r in live:
        q = quotes.get(str(r["ticker"]).upper())
        price = q.price if q is not None and q.price and q.price > 0 else None
        r["current_price"] = price
        r["current_price_stale"] = False
        if price is not None:
            r["price_age_s"], r["price_as_of"] = freshness.quote_age(q)


def _attach_door_prices(live: list[dict]) -> None:
    """v201: price the live rows from the never-fetch door -- one cache read.

    v248: held rows then always carry a price and its `price_kind`."""
    from swingbot.admin import market_values
    quotes = market_values.read_quotes([r["ticker"] for r in live])
    for r in live:
        r.update(market_values.quote_fields(quotes.get(str(r["ticker"]).upper())))
    unpriced = [r["ticker"] for r in live if r.get("current_price") is None]
    closes = market_values.last_close_fields(unpriced)
    for r in live:
        if r.get("current_price") is None:
            r.update(closes.get(str(r["ticker"]).upper(), {}))
    _price_held_rows(live)


def _held_price_fields(row: dict) -> dict:
    """The price a held row shows (v248 spec § 2): the live trade, else the
    cached daily close tagged `prev_close`, never the bid/ask midpoint."""
    if row.get("current_price") is not None:
        return {"price_kind": trade_progress.PRICE_LIVE}
    close = row.get("last_close")
    if close is None:
        return {}
    return {"current_price": close, "price_kind": trade_progress.PRICE_PREV_CLOSE,
            "price_as_of": None, "price_age_s": None, "current_price_stale": False}


def _price_held_rows(live: list[dict]) -> None:
    """Give every held (ACTIVE/PARTIAL) door row a price and its `price_kind`.

    `price_as_of = None` on a prev-close row lets the client overlay upgrade it
    on any priced update. Idempotent: `list_trades` may price the same dicts
    twice, and the door's `quote_fields` resets `current_price` before this
    runs again, so a live price is never replaced by a close."""
    for row in live:
        if row.get("status") in _OPEN_STATUSES:
            row.pop("price_kind", None)
            row.update(_held_price_fields(row))


def _attach_current_prices(rows: list[dict]) -> None:
    """Live price for the still-open rows ON THIS PAGE only.

    Prefetching after slicing is the whole point: `prefetch_prices` fetches
    concurrently and fills an in-memory cache, so this costs one batched
    round trip for at most `per_page` tickers rather than one per row, and
    never touches the tickers on pages nobody asked for.

    A price failure leaves `current_price` as None. The list must render
    without the network.

    `current_price_stale` (2026-09-18): True when the price did not come
    from a live intraday tick -- yfinance's fast_info fallback, or the
    last-known-good cache served past its TTL (`PriceQuote.stale`'s own
    docstring has the full MRNA incident this exists to surface: the
    dashboard read "Near stop-loss" from yesterday's close because the
    primary fetch had failed, and nothing on screen said so). Always False,
    never null, when there is no price at all -- there is nothing to call
    stale.
    """
    live = [r for r in rows if r["status"] not in _TERMINAL and r.get("ticker")]
    if not live:
        return
    from swingbot.core.marketdata.shared import admin_refresh
    if admin_refresh.refresher_on():
        _attach_door_prices(live)
        return
    from swingbot.admin import freshness
    if freshness.layer_on():
        _attach_layer_prices(live)
        return
    try:
        from swingbot.core.marketdata.data import get_current_price_detail, prefetch_prices
        prefetch_prices([r["ticker"] for r in live])
        for r in live:
            detail = get_current_price_detail(r["ticker"])
            r["current_price"] = detail.price if detail is not None else None
            r["current_price_stale"] = detail.stale if detail is not None else False
    except Exception:
        pass


@api_v1.route("/trades/export.csv", methods=["GET"])
@require_auth
def export_trades_csv():
    """Stays CSV rather than JSON (spec v11): rebuilding the file in the SPA
    would mean shipping every row to the browser only to serialise it back,
    and what the user wants is a download.

    Shares its serialiser with the Jinja route so the two cannot drift.
    """
    from flask import Response

    from swingbot.admin.trade_export import FILENAME, trades_csv_bytes

    return Response(
        trades_csv_bytes(TradeLog().get_trades(status=None, limit=None)),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={FILENAME}"},
    )
