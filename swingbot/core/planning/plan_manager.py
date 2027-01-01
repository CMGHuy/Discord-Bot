"""Intraday plan-lifecycle manager: evolves the 60s trade_monitor into a
PENDING -> ACTIVE -> PARTIAL -> CLOSED state machine over PlanStore.

Live-price approximation: poll() sees one price per plan per tick, not a
bar -- the live price stands in for both bar High and bar Low in the Task
18 trigger semantics. Between polls a spike can be missed; that is the
same granularity limitation the existing trade_monitor already has, and
gap-aware fills (Task 67) handle the overnight case."""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

from swingbot import config
from swingbot.core.analytics import runner_path as rp
from swingbot.core.analytics.metrics import net_outcome
from swingbot.core.backtesting.instrument import fills
from swingbot.core.db.engine import BOT_LOCK_TIMEOUT_MS, LockTimeout, transaction
from swingbot.core.edge import ext_brake
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.session import (LIVE_PHASES, PHASE_REGULAR, RTH_OPEN, US_MARKET_TZ,
                                          is_market_live, is_quiet_hours, is_regular_session,
                                          is_tape_open, market_today, now_et, nyse_calendar,
                                          session_close,
                                          session_label, session_model,
                                          session_phase, trade_date)
from swingbot.core.market.strategy_types import COMPRESSION_SHORT, HORIZONS
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.risk_limits import planned_loss_pct
from swingbot.core.planning import ext_feed, ext_prints
from swingbot.core.planning.ext_feed import ExtFeedMixin
from swingbot.core.planning import time_exit as te
from swingbot.core.planning.exit_sim import runner_structure_frame, runner_structure_step
from swingbot.core.planning.targets import _safe_atr_value
from swingbot.core.planning.plan_engine import (PlanStatus, TradePlanV2,
                                       chandelier_stop, giveback_level,
                                       pending_expired, pending_invalidated,
                                       record_transition, runner_floor,
                                       runner_giveback_pct, runner_stop_source,
                                       tighter_stop)
from swingbot.core.planning.lifecycle import at_or_beyond_stop, limit_cancelled, limit_hit
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.stop_scope import plan_stop_ceiling
from swingbot.core.planning.plan_types import breakeven_trigger, effective_stop
from swingbot.core.planning import session_expiry
from swingbot.core.planning import gap_reclaim, market_open
from swingbot.core.planning import net_r
from swingbot.core.tracking.origin import NEXT_SESSION

log = logging.getLogger(__name__)


def gap_stop_fill(bar_open: float, level: float, direction: str) -> float:
    """A stop can't fill better than the open if the bar gapped past it --
    same convention as performance.update_open_trades."""
    return min(bar_open, level) if direction == "bullish" else max(bar_open, level)


def gap_target_fill(bar_open: float, level: float, direction: str) -> float:
    """A gap THROUGH the target fills at the better open."""
    return max(bar_open, level) if direction == "bullish" else min(bar_open, level)


def poll_stop_fill(price: float, stop: float, continuous: bool) -> float:
    return stop if continuous else price


@dataclass
class PlanEvent:
    plan_id: str
    transition: str      # "filled"|"be_moved"|"tp1_partial"|"closed"|
                         # "pyramid_add"|any PENDING_CANCEL_EVENTS member;
                         # close reasons include "tp1_runner_progress_stall"
                         # (v123 structure exit)
    detail: dict = field(default_factory=dict)


#: v171 D2: exit transitions whose event carries the quote they were decided on.
EXIT_TRANSITIONS = frozenset({"closed", "tp1_partial"})


class QuotePrices(dict):
    """{ticker: price} for poll(), plus the QuoteDetail each price came from."""

    def __init__(self, prices: dict, details: dict):
        super().__init__(prices)
        self.details = details


@dataclass(frozen=True)
class PollDemand:
    """v184: the open-plan tickers one poll() asked the shared quote batch for,
    in store order and de-duplicated, and the subset that came back with a
    usable price -- truthy and > 0, the filter poll() applies before stepping a
    plan. The stop-monitor stamp reads it instead of fetching again."""
    demanded: tuple[str, ...]
    priced: frozenset[str]

    @property
    def unpriced(self) -> tuple[str, ...]:
        """Demanded tickers with no usable price, in demanded order."""
        return tuple(t for t in self.demanded if t not in self.priced)


def _usable_price(price) -> bool:
    """A quote the state machine may act on: a finite number above zero.
    ``not price`` let NaN through (NaN is truthy and ``NaN <= 0`` is False),
    and a NaN never crosses a level, so it silently looked like 'no move'
    (v189 D4)."""
    try:
        value = float(price)
    except (TypeError, ValueError):
        return False
    return math.isfinite(value) and value > 0


def quote_stamp(q, now) -> dict | None:
    """The stored quote stamp (D2) of one monitor quote, or None."""
    if q is None or q.price is None:
        return None
    age = (now - q.trade_at).total_seconds() if q.trade_at else None
    return {"at": q.trade_at.isoformat() if q.trade_at else None,
            "kind": "yf-1m" if q.source == "yfinance-1m" else "trade",
            "age_s": round(age, 1) if age is not None else None,
            "session": session_label(now),
            "confirmed": age is not None and age <= float(config.REBUILD_PRICE_MAX_AGE_S)}


def _stamp_exit_quote(event: PlanEvent, quote, now) -> None:
    """Attach the quote stamp to an exit event. Never raises: a stamping
    failure must not skip the event's handler (stop monitoring on real
    positions)."""
    if event.transition not in EXIT_TRANSITIONS or quote is None or "quote" in event.detail:
        return
    try:
        event.detail["quote"] = quote_stamp(quote, now or datetime.now(timezone.utc))
    except Exception as exc:
        swallowed(log, "scan.plan_manager.stamp_exit_quote", exc, "could not stamp the exit quote",
                  level=logging.DEBUG, exc_info=True)


def _quote_suffix(stamp) -> str:
    return f" quote={stamp['kind']} {stamp['age_s']}s" if stamp else ""


# v81 execution feed. Stop events tell the reader where to rest the stop and
# are acknowledged through plan.notified_stop; notice events are queued on
# plan.pending_notice and re-sent until acknowledged. Neither field is read
# by any exit path (tests/planning/test_plan_manager_feed.py pins that).
STOP_EVENTS = frozenset({"be_moved", "tp1_partial", "stop_moved"})
# v187 D3: every way a PENDING plan ends without a position. The placeholder
# discard in PlanManager._on_event and NOTICE_EVENTS both derive from this one
# set, so a new cancel event cannot be wired into one and missed by the other
# (a missed discard left placeholder trades "open" forever: 2026-09-11).
PENDING_CANCEL_EVENTS = frozenset({
    "cancelled_expired", "cancelled_invalidated", "cancelled_risk_cap",
    "cancelled_limit", "cancelled_gap_through_stop",
    "cancelled_trade_deleted",     # v189 A7: queued by tracking/plan_links, not by a step
    # v192: a waiting market plan's open-time cancels (through the stop; no reclaim)
    "cancelled_open_through_stop", "cancelled_gap_no_reclaim",
})
#: Cancels of a plan that never filled: scan_run.py logged a placeholder trade for
#: it at alert time (sized on the trigger), which _on_event deletes (2026-09-11
#: incident). The same set as PENDING_CANCEL_EVENTS, named for that reader.
PLACEHOLDER_DISCARD_EVENTS = PENDING_CANCEL_EVENTS
# v192: the reclaim DAY stop order is re-sent until acknowledged; the session's
# fill or its gap_no_reclaim cancel overwrites the single pending_notice slot.
NOTICE_EVENTS = frozenset({"filled", "closed", "gap_reclaim_order"}) | PENDING_CANCEL_EVENTS
NOTICE_RESEND_DAYS = 5

# v152 D1: events only the notify channel (commands/scanning/follow_notify.py)
# posts. The execution feed skips them (lifecycle_embeds.notify_plan_events).
FOLLOW_ONLY_EVENTS = frozenset({"near_stop"})
# near_stop arms within this many INITIAL R of the resting stop.
NEAR_STOP_R = 0.25
_NEAR_STOP_STATUSES = frozenset({PlanStatus.ACTIVE, PlanStatus.PARTIAL})

# v111: one INFO line per lifecycle transition, so a paper trade's life reads
# from bot.log at INFO alone. transition -> (label, detail key of the price).
# Feed-only events (stop_moved, pyramid_add) are absent on purpose.
_TRANSITION_LOG = {
    "filled": ("filled", "entry_price"),
    "be_moved": ("break-even moved", "working_stop"),
    "tp1_partial": ("TP1 hit", "exit_price"),
    "closed": ("closed", "exit_price"),
    "time_exit_due": ("time exit due", None),
    "time_exit_unresolved": ("time exit unresolved", None),
    "cancelled_expired": ("expired", None),
    "cancelled_invalidated": ("invalidated", "live_price"),
    "cancelled_risk_cap": ("risk cap hit", "entry_price"),
    "cancelled_limit": ("limit cancelled", "live_price"),
    "cancelled_gap_through_stop": ("gap through stop", "live_price"),
    "cancelled_trade_deleted": ("trade deleted", "live_price"),
    "cancelled_open_through_stop": ("opened through stop", "live_price"),   # v192
    "cancelled_gap_no_reclaim": ("no reclaim", "entry_price"),             # v192
    "gap_reclaim_order": ("reclaim order at entry", "entry_price"),        # v192
}
# Closes where a stop took the position out (initial, break-even, the
# post-TP1 runner floor, or the chandelier trail), not a target or a time rule.
_STOPPED_REASONS = frozenset({"loss", "scratch", "tp1_runner_be", "tp1_runner_trail"})

# v192: the close reason of a waiting market plan whose next open sat at or
# beyond TP1 -- next_open_entry.GAP_TARGET_REASON (that module imports this one,
# so the string is restated; tests pin the two equal).
GAP_TARGET_REASON = "gap_target"

#: v192: market_open phase -> the PlanManager method that steps a waiting market
#: plan in it.
_MARKET_PHASE_STEPS = {
    market_open.BEFORE: "_market_hold",
    market_open.EXTENDED: "_market_extended",
    market_open.OPEN: "_market_at_open",
    market_open.MISSED: "_market_missed",
    market_open.WAITING: "_market_waiting",
    market_open.AFTER_CLOSE: "_market_after_close",
}

#: v192: gap_reclaim.decide_at_open verdict -> the PlanManager method acting on it.
_OPEN_DECISIONS = {
    gap_reclaim.FILL_OPEN: "_fill_at_open",
    gap_reclaim.RECLAIM_WAIT: "_rest_for_reclaim",
    gap_reclaim.RISK_CAP: "_cancel_open_risk_cap",
    gap_reclaim.OPEN_THROUGH_STOP: "_cancel_open_through_stop",
}


def _opens_beyond_tp1(plan, price: float) -> bool:
    """The open already sits at or beyond TP1 (v180 _bar_exit's gap-target case)."""
    return price >= plan.tp1 if plan.direction == "bullish" else price <= plan.tp1


def _exit_side(plan) -> str:
    """v267: the side of a target leg's limit -- a long exits by selling."""
    return "sell" if plan.direction == "bullish" else "buy"


def _entry_side(plan) -> str:
    """v267: the side of an entry order -- a long enters by buying."""
    return "buy" if plan.direction == "bullish" else "sell"


def _mirror(plan) -> str:
    """v267: a buy stop entry triggers and prices like a short's protective stop."""
    return "bearish" if plan.direction == "bullish" else "bullish"


def _fmt_price(value) -> str:
    return "n/a" if value is None else f"{float(value):.2f}"


def _plan_line(label: str, plan, price, suffix: str = "") -> None:
    log.info("Plan %s: %s id=%s %s price=%s%s", label, plan.ticker,
             str(plan.plan_id)[:8], plan.direction, _fmt_price(price), suffix)


def log_plan_event(plan, event: PlanEvent) -> None:
    """INFO line for one lifecycle transition; silent for feed-only events.

    Never raises: a logging failure must not skip the event handler."""
    try:
        entry = _TRANSITION_LOG.get(event.transition)
        if entry is None:
            return
        label, price_key = entry
        reason = event.detail.get("reason")
        if event.transition == "closed" and reason in _STOPPED_REASONS:
            label = "stopped"
        price = event.detail.get(price_key) if price_key else None
        _plan_line(label, plan, price, (f" reason={reason}" if reason else "")
                   + _quote_suffix(event.detail.get("quote")))
    except Exception:
        log.debug("could not write the plan-transition line", exc_info=True)


def log_plan_armed(plan) -> None:
    """INFO line when the scan persists a new plan (the plan is armed)."""
    price = plan.entry_price if plan.entry_price is not None else plan.trigger_price
    _plan_line("armed", plan, price, f" status={plan.status}")


def trail_notify_min_r() -> float:
    """config.TRAIL_NOTIFY_MIN_R clamped to its safe range."""
    return min(1.0, max(0.01, float(config.TRAIL_NOTIFY_MIN_R)))


def last_told_stop(plan) -> float:
    """The stop last delivered to the reader; the ticket delivered stop_loss."""
    return plan.notified_stop if plan.notified_stop is not None else plan.stop_loss


def resting_stop(plan) -> float:
    """The stop the reader should leave resting, matching the exit check."""
    if plan.status == PlanStatus.PARTIAL and plan.working_stop is None:
        return runner_floor(plan.entry_price, plan.tp1)
    return effective_stop(plan)


def _arms_near_stop(now) -> bool:
    """v152 D1 / v267 § 5: under 23x5 near_stop arms in every live phase;
    under rth in the regular NYSE session only, whatever INTRADAY_RTH_ONLY says."""
    if session_model() == "23x5":
        return is_market_live(now)
    return is_regular_session(now)


def _poll_window(now=None) -> bool:
    """Whether poll() steps plans at all (INTRADAY_RTH_ONLY on). 23x5: every v266
    live phase, dark in pause and closed. rth: the operator's Berlin window,
    not quiet hours -- the pre-v267 rule, unchanged."""
    if session_model() == "23x5":
        return is_market_live(now)
    return not is_quiet_hours(now)


def ext_phase(now=None) -> bool:
    """v267: a live phase other than regular under 23x5 -- the phases whose
    leg rules part 4 changes. Always False under rth."""
    return session_model() == "23x5" and session_phase(now) in LIVE_PHASES - {PHASE_REGULAR}


def resting_model(plan) -> bool:
    """v267: the plan rests its entry and target legs outside regular -- 23x5
    and ext_eligible stamped True at issue. A plan issued before v267
    (ext_eligible None or absent) behaves as EXT_ENTRIES=off."""
    return session_model() == "23x5" and getattr(plan, "ext_eligible", None) is True


def entry_rests_outside(plan) -> bool:
    """v267 Handoff 8: a PENDING entry the bot fills outside regular -- a
    resting-model limit, or a resting-model outlook (next-session) non-market
    entry. A confluence/strategy stop entry steps only in regular. One
    predicate for the feeder and the alert's order line."""
    if not resting_model(plan):
        return False
    if plan.entry_type == "limit":
        return True
    return plan.entry_type != "market" and plan.origin == NEXT_SESSION


def bucket_day(now=None) -> str:
    """v267 § 5: the day key of _last_seen and of every session stamp -- the
    v266 trade date (one bucket per 23h trade date), the ET date in pause and
    closed. Under rth it equals the ET date."""
    return (trade_date(now) or market_today(now)).isoformat()


def _print_moment(trade_at: str | None) -> datetime | None:
    """The print's instant from its ISO stamp (naive = UTC), or None."""
    if not trade_at:
        return None
    try:
        moment = datetime.fromisoformat(str(trade_at))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _print_at(detail) -> str | None:
    """The ISO trade stamp of a poll's QuoteDetail; None when untimed or absent."""
    at = getattr(detail, "trade_at", None)
    return at.isoformat() if at is not None else None


def live_print(now, trade_at: str | None) -> bool:
    """Whether a poll's print at ``now`` is a LIVE print (v267 § 5), the only
    kind _watch may record. 2026-09-14: prepost=True returned yesterday's
    after-hours print at 02:00 ET; recording it filled a gapped stop AT the
    stop. So a print is live only when printed in the current phase instance.
    rth keeps the tape window; 23x5 regular keeps today's rule, timed or not."""
    if session_model() != "23x5":
        return is_tape_open(now)
    phase = session_phase(now)
    if phase == PHASE_REGULAR:
        return True
    moment = _print_moment(trade_at)
    if phase not in LIVE_PHASES or moment is None:
        return False
    clock = now_et(now)
    return (moment <= clock and session_phase(moment) == phase
            and trade_date(moment) == trade_date(clock))


def _event_phase(event: "PlanEvent", now=None) -> str:
    """v267 § 6: the v266 phase of the event's print, else of the poll."""
    doc = event.detail.get("print")
    moment = _print_moment(doc.get("at")) if isinstance(doc, dict) else None
    return session_phase(moment if moment is not None else _poll_clock(now))


def _held_days(plan, now=None) -> float:
    """Calendar days from activation to the poll (>= 0); 0.0 when unstamped."""
    if not plan.activated_at:
        return 0.0
    try:
        start = datetime.fromisoformat(str(plan.activated_at))
    except ValueError:
        return 0.0
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return max(0.0, (_poll_clock(now) - start).total_seconds() / 86_400.0)


def _initial_risk(plan) -> float:
    """abs(entry - initial stop); 0.0 when the plan has no entry yet."""
    if plan.entry_price is None:
        return 0.0
    return abs(float(plan.entry_price) - float(plan.stop_loss))


EXT_ON_TEXT = ("Extended-hours entries ON for new plans: entries and targets rest 23h from "
               "the next alert. Plans already resting keep their order line.")
_EXT_PHASES = LIVE_PHASES - {PHASE_REGULAR}


def _off_text(why: str) -> str:
    return (f"Extended-hours entries OFF for new plans ({why}). Plans already resting keep "
            "their order line; every stop still rests 23h.")


def _trip_text(state: dict, plan) -> str:
    return (f"Extended-hours entries OFF for new plans: {state['reason']} "
            f"(last: {plan.ticker} plan `{plan.plan_id}`). Plans already resting keep their "
            "order line; every stop still rests 23h. Clear the brake on the Risk page.")


def _outside_regular_stop(plan, event) -> bool:
    """A protective stop-out booked in a live phase other than the regular session."""
    return event.detail.get("reason") == "loss" and plan.exit_session in _EXT_PHASES


def _ext_effective_now() -> tuple[bool, str | None] | None:
    """(are extended-hours entries on, why not); None when the brake is unreadable."""
    if config.EXT_ENTRIES != "on":
        return False, "EXT_ENTRIES=off"
    try:
        state = ext_brake.brake_state()
    except Exception as exc:
        swallowed(log, "scan.plan_manager.ext_brake_read", exc,
                  "extended-hours brake unreadable; flip check skipped")
        return None
    if state["on"]:
        return False, f"brake: {state['reason']}"
    return True, None


def _stop_at_close(plan) -> float:
    """The stop the bot was holding when the plan closed."""
    if plan.working_stop is not None:
        return plan.working_stop
    if plan.legs_realized:
        return runner_floor(plan.entry_price, plan.tp1)
    return plan.stop_loss


def stop_move_event(plan, today_session: str, min_r: float) -> PlanEvent | None:
    """Emit stop_moved when the resting stop has changed by at least min_r."""
    if plan.entry_price is None or plan.status not in (PlanStatus.ACTIVE, PlanStatus.PARTIAL):
        return None
    risk = abs(plan.entry_price - plan.stop_loss)
    if risk <= 0:
        return None
    sign = 1 if plan.direction == "bullish" else -1
    old, new = last_told_stop(plan), resting_stop(plan)
    r_moved = (new - old) * sign / risk
    if abs(r_moved) < min_r - 1e-9:
        return None
    # A moved stop is live the instant it moves -- the bot's own exit check
    # (_active_stop) no longer holds the old stop through the arming
    # session, so the reader's resting order must not either.
    effective = "now"
    return PlanEvent(plan.plan_id, "stop_moved",
                     {"old": old, "new": new, "r_moved": r_moved, "effective": effective})


class Delivery(NamedTuple):
    """One execution-feed message that reached a notifying channel."""

    plan_id: str
    kind: str       # "stop" | "notice"
    value: object   # delivered stop price, or delivered notice transition


# Below this the suggested add is too small to be worth acting on -- a
# 3%-of-position add is noise once real commissions are paid.
PYRAMID_MIN_FRACTION = 0.05
PYRAMID_MAX_FRACTION = 0.50


def pyramid_add_fraction(plan) -> float:
    """The largest add that keeps the campaign at or above breakeven on a
    clean stop-out, as a fraction of the ORIGINAL position size.

    Derivation (bullish; the short side mirrors exactly). At the moment
    everything stops -- remainder at breakeven, add at the original entry
    -- the campaign is worth::

        banked   = tp1_fraction * (tp1 - entry)      # already realized
        remainder= 0                                 # stopped at breakeven
        add      = -f * (trigger - entry) = -f * R    # trigger is entry + 1R

    so `banked - f*R >= 0` iff `f <= tp1_fraction * (tp1 - entry) / R`.

    The plan's own numbers are used rather than a fixed R:R constant, so the
    bound stays correct regardless of which real level TP1 landed on (v31)
    or whether it was re-priced. A FIXED 0.5 add -- the size this rule is
    usually quoted with -- would violate the bound whenever TP1 sits below
    1R (tp1_fraction * R:R < 0.5 for any R:R under 1.0/tp1_fraction) and
    turn a winning campaign into a losing one on a clean stop-out; deriving
    the ceiling from the plan avoids depending on which regime TP1 pricing
    is in at all.
    """
    risk = abs(plan.entry_price - plan.stop_loss)
    if risk <= 0:
        return 0.0
    banked_r = plan.tp1_fraction * abs(plan.tp1 - plan.entry_price) / risk
    return min(banked_r, PYRAMID_MAX_FRACTION)


def maybe_pyramid(plan, price: float) -> dict | None:
    """Add size at +1R with the add's stop at the ORIGINAL entry. Only from
    PARTIAL (TP1 banked, remainder stopped at the v39 runner floor -- the
    derivation below still assumes plain breakeven, which is now a strictly
    conservative floor rather than the exact one, so the bound holds).

    A PURE DECISION, and a suggestion only -- the bot never sizes real
    money. 1R is taken from `abs(entry_price - stop_loss)`: TradePlanV2 has
    no `risk_per_share` field, and `stop_loss` is safe to read here because
    the breakeven move writes `working_stop` and never mutates it.

    RISK PROPERTIES, all three pinned by tests rather than asserted here:

      1. A clean stop-out -- remainder at breakeven, add at the original
         entry, no gap -- nets >= breakeven on the whole campaign. True by
         construction, because the add is sized by pyramid_add_fraction().
      2. Even a gap all the way to the plan's ORIGINAL stop leaves the
         campaign better than that plan's own original 1R risk.
      3. A gap BEYOND the original stop is unbounded, exactly as it is for
         any stop-based rule. Pyramiding does not create that exposure but
         it does scale it, and no sizing rule can remove it.

    Returns None when the derived add would be smaller than
    PYRAMID_MIN_FRACTION: a plan whose TP1 banked too little to pay for any
    meaningful add should not pyramid at all.
    """
    if getattr(plan, "status", None) != "PARTIAL":
        return None
    bull = plan.direction == "bullish"
    risk = abs(plan.entry_price - plan.stop_loss)
    if risk <= 0:
        return None
    fraction = pyramid_add_fraction(plan)
    if fraction < PYRAMID_MIN_FRACTION:
        return None
    trigger = plan.entry_price + risk if bull else plan.entry_price - risk
    if (price >= trigger) if bull else (price <= trigger):
        return {"add_shares_fraction": round(fraction, 4), "add_entry": price,
                "add_stop": plan.entry_price}
    return None


def _eligible_session(plan: TradePlanV2):
    """The one NYSE session (a date) that may fill a resting one-session plan.

    v144: an outlook plan names it (`valid_session`, an ISO date). Otherwise
    v119's compression rule: the first session strictly after the signal day. A
    date-only ``created_at`` is stored as UTC midnight, so midnight (read in UTC,
    whatever offset the database session handed it back in) is that calendar
    date; any other stamp is converted to its ET date. None when a stamp is
    unreadable or the calendar ends first (the caller then falls back to the
    normal path)."""
    if plan.valid_session is not None:
        try:
            return date.fromisoformat(str(plan.valid_session))
        except ValueError:
            return None
    try:
        created = datetime.fromisoformat(str(plan.created_at))
    except ValueError:
        return None
    if created.tzinfo is None:
        signal_day = created.date()
    else:
        utc = created.astimezone(timezone.utc)
        signal_day = utc.date() if utc.time() == datetime.min.time() \
            else created.astimezone(US_MARKET_TZ).date()
    return nyse_calendar().next_session(signal_day)


def _has_session_window(plan: TradePlanV2) -> bool:
    """v144: a plan that rests for one named session -- an outlook plan, or the
    v119 compression short. Every other plan keeps its bar-count expiry."""
    return plan.valid_session is not None or plan.strategy == COMPRESSION_SHORT


def _cached_hourly(ticker):
    """v144: the hourly cache on disk (never a fetch); session_expiry judges coverage."""
    from swingbot.core.marketdata.data_store import load_from_disk
    return load_from_disk(ticker, "hourly")


def _due_auction_passed(notice: dict, now=None) -> bool:
    """True for a time_exit_due notice whose stated auction time is already past.
    Anything unreadable stays owed (never drop on a doubt)."""
    if notice.get("transition") != te.TIME_EXIT_DUE:
        return False
    try:
        auction = datetime.fromisoformat(str(notice["detail"]["auction_time"]))
    except (KeyError, TypeError, ValueError):
        return False
    if auction.tzinfo is None:
        return False
    return now_et(now) >= auction


def entry_bar_position(frame, entered_at) -> int | None:
    """Position of the fill session's daily bar in `frame` (v123), or None."""
    if entered_at is None:
        return None
    try:
        when = datetime.fromisoformat(str(entered_at))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    fill_day = bucket_day(when)
    position = sum(day.isoformat() <= fill_day for day in frame.index.date) - 1
    return position if position >= 0 else None


def _holding_cap(plan) -> int | None:
    """Bars after entry the replay walk covers (simulate_exit's max_holding_days);
    None for a retired horizon key (a legacy plan)."""
    cap = HORIZONS.get(plan.horizon_key, {}).get("max_holding_days")
    if cap is None:
        return None
    hold = getattr(plan, "hold_cap_bars", None)
    return min(cap, int(hold)) if hold is not None else cap


# v171 D8: one forming-bar refresh per ticker per 60 s tick, shared by
# _daily_frame, _live_atr and _bars_since (the scan's basis and frame).
_SHARED_DAILY: dict = {}
_SHARED_DAILY_LOCK = threading.Lock()
_SHARED_DAILY_TTL_S = 60.0
_clock = time.monotonic                     # test seam


def _shared_daily(ticker):
    """The cached closed bars plus the refreshed forming bar, memoised for one
    tick; None when the delta path has no frame (spot metals, a cold miss)."""
    from swingbot.core.marketdata import daily_delta
    key = ticker.upper()
    with _SHARED_DAILY_LOCK:
        hit = _SHARED_DAILY.get(key)
        if hit is not None and _clock() - hit[0] < _SHARED_DAILY_TTL_S:
            return hit[1].copy()
    try:
        frame = daily_delta.delta_update([ticker], asker=Asker.STOP_MONITOR).get(key)
    except Exception as exc:  # noqa: BLE001 - any provider/cache error degrades to the cache
        swallowed(log, "scan.plan_manager.delta_update", exc,
                  "plan_manager: delta_update failed for %s: %s", ticker, exc, level=logging.DEBUG)
        return daily_delta.read_daily(ticker)
    if frame is None or frame.empty:
        return None
    with _SHARED_DAILY_LOCK:
        _SHARED_DAILY[key] = (_clock(), frame)
    return frame.copy()


def _manager_daily(ticker):
    """The one daily-frame source for the manager's helpers. Flag off (or no
    shared frame) -> today's 2y download, which raises on no data."""
    from swingbot.core.marketdata import data
    if config.DAILY_DELTA_FETCH:
        frame = _shared_daily(ticker)
        if frame is not None and not frame.empty:
            return frame
    return data.get_daily_data(ticker)


def _daily_frame(ticker):
    return _manager_daily(ticker)


class PlanWriteAborted(Exception):
    """PlanStore.update refused a stale write: the stored plan is terminal and
    this copy is not the same terminal write (v189 D3.3). The store logged it
    at INFO; the step that produced the write emits nothing."""

    def __init__(self, plan_id: str):
        super().__init__(plan_id)
        self.plan_id = plan_id


class PlanPersistFailed(Exception):
    """A plan transition and its trade write rolled back together; logged at
    ERROR where it failed. The step emits nothing and the next poll
    re-evaluates the plan from its stored state (v189 D3.1)."""

    def __init__(self, plan_id: str):
        super().__init__(plan_id)
        self.plan_id = plan_id


# Errors a persist helper re-raises untouched: an abort is not a failure, and
# a lock timeout is the caller's to skip (v189 D3.3 "Deadlock rules").
_PASS_THROUGH = (PlanWriteAborted, LockTimeout)
# Every way a step can end with nothing written for this plan this cycle.
_SKIP_PLAN = (PlanWriteAborted, PlanPersistFailed, LockTimeout)


class PlanManager(ExtFeedMixin):
    def __init__(self, store: PlanStore, price_fn, bar_count_fn=None,
                 atr_fn=None, trade_log=None, price_batch_fn=None,
                 auction_close_fn=None, daily_frame_fn=None, runner_bars_fn=None,
                 hourly_frame_fn=None, minute_bars_fn=None):
        self.store = store
        # v267 V267-11: (ticker, since, now) -> completed minute bars | None,
        # read by the outside-regular feeder (ext_feed.ExtFeedMixin).
        self.minute_bars_fn = minute_bars_fn
        # v267 V267-11: feeder state, in memory on purpose -- a restart means
        # unknown continuity, so no bars are read and no counts carried.
        self._ext_hits: dict[tuple[str, str], int] = {}      # (plan_id, leg) -> beyond count
        self._last_poll_at: dict[str, datetime] = {}         # plan_id -> last poll (bars cursor)
        self._last_bar: dict[str, datetime] = {}             # plan_id -> newest bar consumed
        self._last_stepped_at: dict[str, datetime] = {}      # plan_id -> last stepped print time
        self._quotes: dict = {}                              # this poll's ticker -> QuoteDetail
        self.price_fn = price_fn            # ticker -> live float
        # Optional on purpose: the deterministic unit-test feeds only expose
        # a one-ticker callable.  Production supplies the batch function so
        # one manager tick does not make one network request per open plan.
        self.price_batch_fn = price_batch_fn  # [ticker] -> {ticker: live float}
        self.bar_count_fn = bar_count_fn    # (ticker, created_at) -> bars since
        self.atr_fn = atr_fn                # ticker -> current ATR(14) (Task 66)
        self.trade_log = trade_log          # TradeLog (Task 70)
        # v119: (ticker, day) -> (price, source, asof) | None. Fail-closed
        # default: with no official closing-auction source nothing is ever
        # closed on the time rule, the reader gets an unresolved notice instead.
        self.auction_close_fn = auction_close_fn
        self._last_seen: dict[str, tuple[str, float]] = {}
        # v267 V267-10: the observation the feeder (V267-11) is stepping, or None.
        # None = today's rules byte-for-byte; set = the outside-regular rules.
        self._obs: ext_prints.PrintObs | None = None
        self._after_hold = False       # the observation being stepped confirmed a held crossing
        self._risk_cap_warned: set[str] = set()
        self.daily_frame_fn = daily_frame_fn   # ticker -> daily OHLCV (v123)
        # v142: ticker -> cached daily bars for the runner_path stamp. Disk
        # only (rp.cached_daily_bars in production); None = stamp null.
        self.runner_bars_fn = runner_bars_fn
        self._structure_seen: dict[str, tuple[str, bool]] = {}
        # v144: ticker -> hourly bars from disk, for the outlook expiry reason
        # (session_expiry). None = hourly unused, the daily bar decides.
        self.hourly_frame_fn = hourly_frame_fn
        # v184: what the last poll() demanded from the quote batch and what it
        # priced. None = nothing demanded (quiet hours, serial seam, not polled).
        self.last_poll_demand: PollDemand | None = None
        self.last_poll_check_errors: list[str] = []
        # v192: plan_id -> consecutive extended-hours polls at or through the stop
        # of a market plan waiting for its next open. In memory on purpose: after
        # a restart two fresh confirming polls are needed before it cancels.
        self._premarket_hits: dict[str, int] = {}
        # v263: True while a stream-woken poll runs. Such a poll never counts a
        # premarket stop hit, so confirming polls stay the 60 s tick's, >= 60 s apart.
        self._woken_poll = False
        # v189 D3.3: exits that failed twice, drained by take_exit_failures()
        # and posted to the ops channel by commands/scanning/loops.py.
        self._exit_failures: list[dict] = []
        # v267: queued flip notices and the last effective extended-hours entry
        # state seen, drained by take_ext_notices(); memory only, a start records
        # the state without a notice
        self._ext_notices: list[str] = []
        self._ext_effective: bool | None = None
        # v189 D3.3: the bot path waits at most BOT_LOCK_TIMEOUT_MS for a plan
        # row another process holds, then skips that plan for one poll. Store
        # doubles without the attribute are left alone.
        if hasattr(store, "lock_timeout_ms"):
            store.lock_timeout_ms = BOT_LOCK_TIMEOUT_MS

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def resend_notices(self, now=None) -> list[PlanEvent]:
        """Re-emit unacknowledged notices, dropping ones older than five days.
        The v119 time notices are exempt from that age drop: they stay owed until
        acknowledged -- except a due notice whose auction has passed (see
        _resend_time_notices). ``now`` is test injection; production reads the clock."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=NOTICE_RESEND_DAYS)
        events: list[PlanEvent] = []
        for plan in self.store.owed_notices():
            events.extend(self._resend_time_notices(plan, now))
            event = self._resend_pending(plan, cutoff)
            if event is not None:
                events.append(event)
        return events

    def _resend_time_notices(self, plan: TradePlanV2, now=None) -> list[PlanEvent]:
        """The unacknowledged time notices of a still-open plan, first in line
        (before any single-slot close). A terminal plan's are superseded by its
        close notice and dropped: "cover in the auction" must never follow
        "exited". An open plan's due notice is dropped too once its auction has
        passed -- the unresolved / close notice covers that case, and "cover in
        the closing auction" would be stale."""
        if not plan.pending_time_notices:
            return []
        if plan.status in (PlanStatus.CLOSED, PlanStatus.CANCELLED):
            plan.pending_time_notices = []
            self.store.update(plan)
            return []
        live = [n for n in plan.pending_time_notices if not _due_auction_passed(n, now)]
        if len(live) != len(plan.pending_time_notices):
            plan.pending_time_notices = live
            self.store.update(plan)
        return [PlanEvent(plan.plan_id, notice["transition"],
                          dict(notice["detail"], notice_id=notice["id"]))
                for notice in live]

    def _resend_pending(self, plan: TradePlanV2, cutoff) -> PlanEvent | None:
        """The single-slot notice as an event, or None (and the slot cleared)
        when it is empty or older than the cutoff."""
        notice = plan.pending_notice
        if not notice:
            return None
        try:
            queued = datetime.fromisoformat(notice["at"])
            if queued.tzinfo is None:
                queued = queued.replace(tzinfo=timezone.utc)
        except (KeyError, TypeError, ValueError):
            queued = None
        if queued is None or queued < cutoff:
            log.warning("execution feed: dropping undelivered %s for plan %s (queued %s)",
                        notice.get("transition"), plan.plan_id, notice.get("at"))
            plan.pending_notice = None
            self.store.update(plan)
            return None
        # Marked on the copy only: a replayed close is not a new exit (loops._emit_plan_exits).
        return PlanEvent(plan.plan_id, notice["transition"], dict(notice["detail"], _resend=True))

    def _stamp_booking(self, plan: TradePlanV2, new_events: list[PlanEvent], now=None) -> None:
        """v267 § 6: stamp the phase on fills and closes and book the net once."""
        stamped = False
        for event in new_events:
            if event.transition == "filled":
                plan.fill_session = event.detail["phase"] = _event_phase(event, now)
                stamped = True
            elif event.transition == "closed":
                self._stamp_close(plan, event, now)
                stamped = True
        if stamped:
            self.store.update(plan)      # as the notice write below: the plan is already persisted

    @staticmethod
    def _stamp_close(plan: TradePlanV2, event: PlanEvent, now=None) -> None:
        """The exit phase, the trade's net R over every leg and the exit print's gross R."""
        plan.exit_session = event.detail["phase"] = _event_phase(event, now)
        plan.net_r_total = net_r.net_r_total(plan, days=_held_days(plan, now),
                                             final_leg=event.detail.get("leg"))
        plan.exit_print_r = net_r.exit_print_r(plan, event.detail.get("exit_price"))

    def _feed_bookkeeping(self, plan: TradePlanV2, new_events: list[PlanEvent],
                          regular: bool, now=None) -> list[PlanEvent]:
        """Stamp and queue feed events after ordinary lifecycle bookkeeping.
        v267: the phase and the net R are stamped first."""
        self._stamp_booking(plan, new_events, now)
        self._brake_bookkeeping(plan, new_events)
        for event in new_events:
            if event.transition == "tp1_partial":
                event.detail["working_stop"] = plan.working_stop
            elif event.transition == "closed":
                event.detail["session"] = "regular" if regular else "extended"
                event.detail["notified_stop"] = last_told_stop(plan)
                event.detail["bot_stop"] = _stop_at_close(plan)
        self._record_time_notices(plan, new_events)
        notices = [event for event in new_events if event.transition in NOTICE_EVENTS]
        if notices:
            latest = notices[-1]
            plan.pending_notice = {"transition": latest.transition,
                                   "detail": dict(latest.detail), "at": self._now()}
            self.store.update(plan)
        if (not regular and not resting_model(plan)) or any(
                event.transition in STOP_EVENTS | NOTICE_EVENTS | te.TIME_EVENTS
                for event in new_events):
            return new_events
        moved = stop_move_event(plan, bucket_day(now), trail_notify_min_r())
        return new_events + [moved] if moved is not None else new_events

    def _record_time_notices(self, plan: TradePlanV2, new_events: list[PlanEvent]) -> None:
        """Make sure every time event is on the durable list (the step already
        queued it with its guard in one write; this is the idempotent backstop).
        Time events never touch the single pending_notice slot."""
        if any(event.transition == "closed" for event in new_events):
            # The terminal notice supersedes whatever was owed on the time rule.
            if plan.pending_time_notices:
                plan.pending_time_notices = []
                self.store.update(plan)
            return
        queued = {notice["id"] for notice in plan.pending_time_notices}
        added = False
        for event in new_events:
            notice_id = event.detail.get("notice_id")
            if event.transition in te.TIME_EVENTS and notice_id and notice_id not in queued:
                plan.pending_time_notices.append(self._time_notice(
                    notice_id, event.transition, event.detail))
                queued.add(notice_id)
                added = True
        if added:
            self.store.update(plan)

    def _record_poll_demand(self, open_plans, prices) -> None:
        """v184: remember what this poll() demanded and priced. ``prices`` is
        poll()'s own batch result (no second fetch); None with plans open is the
        serial seam, which demands nothing from the batch, so the record stays
        None. No open plans is a known, empty demand."""
        if prices is None and open_plans:
            return
        tickers = tuple(dict.fromkeys(plan.ticker for plan in open_plans))
        got = prices or {}
        self.last_poll_demand = PollDemand(
            tickers, frozenset(t for t in tickers if (got.get(t) or 0) > 0))

    def poll(self, now=None, *, woken: bool = False) -> list[PlanEvent]:
        """`woken` (v263): a stream-woken pass, not the 60 s tick."""
        self._woken_poll = woken
        self.last_poll_demand = None  # v184: unknown until this poll demands quotes
        self.last_poll_check_errors = []
        # One gate, and only one: _poll_window. Under SESSION_MODEL=23x5 (v267)
        # that is v266's live clock -- overnight, premarket, regular,
        # afterhours -- dark only in the 20:00-21:00 pause and while the week
        # is closed. Under rth it is still the operator's Berlin window (not
        # quiet hours, 2026-09-14). Inside it the FULL state machine runs;
        # which legs act outside regular is decided per leg (ext_phase,
        # resting_model), not here.
        #
        # Through v70 there WAS such a mode: anything outside true NYSE RTH
        # got a debounced, terminal-closes-only `_step_extended`, which
        # existed to avoid "Divergence B" (see
        # docs/superpowers/specs/implemented/2026-09-03-v70-extended-hours-exit-check-design.md
        # SS1.2) -- a single thin extended-hours print once armed break-even
        # permanently or closed a position outright, on a print the
        # daily-bar backtest never modeled. The operator was shown that
        # incident and chose the full machine across the whole Berlin-local
        # window anyway, so that mode and its debounce are gone rather than
        # left sitting unreachable.
        #
        # What did NOT come with it: the claim that every tick in this
        # window is a live tape print. See `live_print` and `_watch`.
        #
        # INTRADAY_RTH_ONLY=false is still the documented pre-v64 escape
        # hatch -- every tick, round the clock, no quiet-hours gate either.
        if config.INTRADAY_RTH_ONLY and not _poll_window(now):
            return []
        # v81: true NYSE RTH, not the wider tape/quiet windows above -- a
        # resting broker stop order only fires during regular hours, so the
        # feed's session label and stop-move notices key off this, not off
        # whether _step() ran (which no longer distinguishes RTH at all).
        # INTRADAY_RTH_ONLY=false is still the pre-v64 escape hatch: no RTH
        # distinction at all, so this is unconditionally "regular" there too.
        regular = is_regular_session(now) if config.INTRADAY_RTH_ONLY else True
        events: list[PlanEvent] = self.resend_notices(now)
        open_plans = self.store.open_plans()
        prices: dict[str, float] | None = None
        if self.price_batch_fn is not None and open_plans:
            tickers = list(dict.fromkeys(plan.ticker for plan in open_plans))
            try:
                prices = self.price_batch_fn(tickers) or {}
            except Exception as exc:
                # No per-plan fallback here: the point of batching is to
                # bound the tick, and a failed fresh batch must not turn into
                # stale or serial quote requests that delay every plan.
                log.debug("poll: batch price fetch failed: %s", exc)
                prices = {}
        self._record_poll_demand(open_plans, prices)
        details = getattr(prices, "details", {})
        self._quotes = details
        for plan in self._ordered(open_plans):
            if prices is not None:
                price = prices.get(plan.ticker)
            else:
                try:
                    price = float(self.price_fn(plan.ticker))
                except Exception as exc:
                    log.debug("poll: price fetch failed for %s: %s", plan.ticker, exc)
                    continue
            if not _usable_price(price):
                continue
            # Step the plan as it is NOW, not the copy open_plans() handed out
            # before this and every earlier plan's price fetch. The admin UI
            # closes and cancels plans from its own process; stepping the stale
            # copy wrote it back over that change and resurrected the plan.
            plan = self.store.get(plan.plan_id)
            if plan is None or plan.status not in (
                    PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL):
                continue
            self._warn_legacy_open_risk(plan)
            new_events = self._step_safely(plan, price, now)
            if new_events is None:
                continue
            self._watch(plan, price, now, details.get(plan.ticker))
            for event in new_events:
                _stamp_exit_quote(event, details.get(plan.ticker), now)
                log_plan_event(plan, event)
                self._on_event(plan, event)
            events.extend(self._feed_bookkeeping(plan, new_events, regular, now))
            events.extend(self._near_stop_event(plan, price, now))
        return events

    @staticmethod
    def _ordered(plans: list) -> list:
        """Stop-bearing (non-PENDING) plans first, each group in its given
        order: with a 1s lock budget per plan, exits are attempted before
        entries (v189 D3.3)."""
        return sorted(plans, key=lambda plan: plan.status == PlanStatus.PENDING)

    def _step_safely(self, plan: TradePlanV2, price: float, now) -> list[PlanEvent] | None:
        """``_step`` for one plan of a poll. None = skip the plan this poll:
        nothing was written, so nothing is emitted or bookkept. A refused stale
        write or a locked row is a skip, not a check error; a rolled-back write
        or an unexpected exception is one (v184 liveness stamp)."""
        try:
            events = self._feed_ext(plan, price, now)     # v267: outside regular
            return self._step(plan, price, now) if events is None else events
        except PlanWriteAborted:
            return None          # logged at INFO by the store
        except PlanPersistFailed:
            self.last_poll_check_errors.append(plan.ticker)
            return None          # logged at ERROR where it rolled back
        except LockTimeout:
            log.info("poll: plan %s is locked by another writer; skipped this poll",
                     plan.plan_id)
            return None
        except Exception:
            log.warning("poll: step failed for plan %s", plan.plan_id, exc_info=True)
            self.last_poll_check_errors.append(plan.ticker)
            return None
        finally:
            # The poll clock moves on every poll, inside regular too, so the
            # first outside-regular read starts one bar before the last poll
            # (ext_feed._BAR_SPAN): it reads the last regular minute, never
            # earlier regular-session bars.
            self._last_poll_at[plan.plan_id] = _poll_clock(now)

    def _near_stop_event(self, plan: TradePlanV2, price, now) -> list[PlanEvent]:
        """v152 D1: one near_stop event when an ACTIVE/PARTIAL plan's price is
        within NEAR_STOP_R initial R of its resting stop, not beyond it, in
        the regular session; else []. Emits on every in-band tick -- the
        notifier's plan_notifications claim makes it once per plan. Pure: it
        reads the plan poll() just stepped and writes nothing."""
        if plan.status not in _NEAR_STOP_STATUSES or not price or not _arms_near_stop(now):
            return []
        risk = _initial_risk(plan)
        if risk <= 0:
            return []
        stop, price = float(resting_stop(plan)), float(price)
        beyond = price < stop if plan.direction == "bullish" else price > stop
        distance = abs(price - stop)
        if beyond or distance > NEAR_STOP_R * risk:
            return []
        return [PlanEvent(plan.plan_id, "near_stop",
                          {"stop": stop, "price": price, "r_dist": distance / risk})]

    def _warn_legacy_open_risk(self, plan: TradePlanV2) -> None:
        """Log once for a pre-cap live plan without changing the position.

        Existing positions may have been accepted before the 2% policy. A
        warning makes them visible to the operator, but silently moving their
        stop or closing them would be an unapproved trading decision.
        """
        if plan.status not in (PlanStatus.ACTIVE, PlanStatus.PARTIAL):
            return
        risk_pct = planned_loss_pct(plan.entry_price, plan.stop_loss)
        ceiling_pct = plan_stop_ceiling(plan)
        if risk_pct <= ceiling_pct or plan.plan_id in self._risk_cap_warned:
            return
        self._risk_cap_warned.add(plan.plan_id)
        log.warning(
            "risk cap: active plan %s (%s) has a %.2f%% initial stop, above the %.2f%% cap; "
            "leaving the existing position unchanged",
            plan.plan_id, plan.ticker, risk_pct, ceiling_pct,
        )

    def _on_event(self, plan: TradePlanV2, event: PlanEvent) -> None:
        if self.trade_log is None:
            return
        try:
            if event.transition == "filled":
                # scan_run.py already logged a placeholder trade for this
                # plan_id the moment the stop_entry setup was first detected
                # (still PENDING, sized against the trigger price) -- this is
                # that same trade catching up to the real fill, not a new
                # position. _persist_fill -> record_plan_fill() finds it by
                # plan_id and moves its entry (shares stay as issued, v267) onto
                # plan.entry_price, in the plan's own transaction.
                # log_trade()-ing a SECOND record here (the old behaviour)
                # left two open trades sharing one plan_id: close_plan_trade()
                # only ever finds and closes the first, so the second -- the
                # one the admin UI's plan/trade join actually shows, since
                # that join keeps the LAST trade per plan_id -- never closed,
                # no matter what price did (production incident, 2026-09-10:
                # QCOM sat "open" well past its armed stop indefinitely).
                # v189 D3.1: the fill step already moved the placeholder onto
                # the fill inside the plan's own transaction (_persist_fill)
                # and put the trade id on the event.
                trade_id = event.detail.get("trade_id")
                if trade_id is None:
                    # No placeholder found -- plan reached the store some
                    # other way than the normal scan_run.py alert path.
                    # Log it now so the fill is never silently unrecorded.
                    trade_id = self.trade_log.log_trade(
                        ticker=plan.ticker, strategy=plan.strategy,
                        horizon_key=plan.horizon_key, direction=plan.direction,
                        # v32 Task 11: plan.confidence_level now exists (set at
                        # plan-build time by _apply_quality), so this stop-entry
                        # fill can pass the real level instead of a hardcoded
                        # None -- confidence_label isn't stored on the plan, so
                        # that half stays None.
                        confidence_level=plan.confidence_level, confidence_label=None,
                        entry=plan.entry_price, stop_loss=plan.stop_loss,
                        take_profit=plan.tp1, target2=plan.tp2,
                        plan_id=plan.plan_id, badge=plan.badge,
                        quality_score=plan.quality_score, source=plan.source,
                        cohort_label=plan.cohort_label, cohort_stats=plan.cohort_stats,
                        risk_features=plan.risk_features, origin=plan.origin,
                        gap_sizing=plan.gap_sizing,
                        risk_notice=plan.risk_notice)
                event.detail["trade_id"] = trade_id
            elif event.transition in PLACEHOLDER_DISCARD_EVENTS:
                # A PENDING plan never filled -- scan_run.py's placeholder
                # trade for it (still open, sized against the trigger price)
                # has no real position behind it. Left unhandled, it sat
                # "open" in the dashboard/risk numbers forever: production
                # incident, 2026-09-11 (INTU, META among 10 stuck trades
                # found via a dashboard mismatch -- the other 8 were the
                # separate double-logging bug 5d72c1ab already fixed).
                # v187: the set, not a hand list, so no cancel is missed.
                self.trade_log.discard_plan_placeholder(plan.plan_id)
            elif event.transition == "closed":
                if event.detail.get("_terminal_persisted"):
                    return
                reason = event.detail["reason"]
                # "win" is v70's terminal-target reason: an ACTIVE plan with
                # no tp2 whose tp1 was confirmed outside regular hours closes
                # the whole position at its last remaining target.
                status = ("win" if reason == "win" or reason.startswith("tp1_")
                          else "loss" if reason == "loss" else "closed")
                leg = event.detail.get("leg")
                if leg is None:
                    # Pre-TP1 loss/scratch closes the ORIGINAL single
                    # position -- synthesize a fraction=1.0 leg from the
                    # plan's own entry/stop (the event carries no r-multiple).
                    is_bull = plan.direction == "bullish"
                    sign = 1 if is_bull else -1
                    risk = abs(plan.entry_price - plan.stop_loss)
                    exit_price = event.detail["exit_price"]
                    r = (exit_price - plan.entry_price) * sign / risk if risk > 0 else 0.0
                    leg = {"fraction": 1.0, "exit_price": exit_price,
                          "r": r, "reason": reason}
                self.trade_log.close_plan_trade(plan.plan_id, leg, status)
        except Exception:
            log.warning("trade-log hook failed for plan %s", plan.plan_id,
                        exc_info=True)   # bookkeeping must never break the manager

    def _save(self, plan: TradePlanV2, *, conn=None) -> None:
        """Write the plan through the guarded store (v189 D3.3). A refused
        stale write raises PlanWriteAborted; ``is False`` (not falsiness) so a
        store double returning None keeps working."""
        if conn is None:
            written = self.store.update(plan)
        else:
            written = self.store.update(plan, conn=conn)
        if written is False:
            raise PlanWriteAborted(plan.plan_id)

    @staticmethod
    def _rolled_back(plan: TradePlanV2, what: str, exc: Exception) -> PlanPersistFailed:
        log.error("plan %s (%s): %s not recorded, transaction rolled back: %s",
                  plan.plan_id, plan.ticker, what, exc, exc_info=exc)
        return PlanPersistFailed(plan.plan_id)

    def _persist_fill(self, plan: TradePlanV2, fill: float) -> str | None:
        """The ACTIVE transition and the placeholder trade's fill, in one
        transaction (v189 D3.1). Returns the trade id, or None without a trade
        log or without a placeholder (``_on_event`` then logs the trade)."""
        if self.trade_log is None:
            self._save(plan)
            return None
        try:
            with transaction(lock_timeout_ms=BOT_LOCK_TIMEOUT_MS) as conn:
                self._save(plan, conn=conn)
                return self.trade_log.record_plan_fill(plan.plan_id, fill, conn=conn)
        except _PASS_THROUGH:
            raise
        except Exception as exc:
            raise self._rolled_back(plan, "fill", exc) from exc

    def _persist_partial(self, plan: TradePlanV2, leg: dict) -> None:
        """The PARTIAL transition and the trade's TP1 leg, in one transaction
        (v189 D3.1): the plan is never PARTIAL without its trade leg."""
        if self.trade_log is None:
            self._save(plan)
            return
        try:
            with transaction(lock_timeout_ms=BOT_LOCK_TIMEOUT_MS) as conn:
                self._save(plan, conn=conn)
                self.trade_log.append_leg_by_plan(plan.plan_id, dict(leg), conn=conn)
        except _PASS_THROUGH:
            raise
        except Exception as exc:
            raise self._rolled_back(plan, "TP1 leg", exc) from exc

    def _close_in_transaction(self, plan: TradePlanV2, leg: dict, status: str,
                              close_reason: str | None) -> None:
        """One attempt at the terminal write: the plan, the trade's close and
        its balance point commit together (v189 D3.2); the journal and the
        snapshot refresh run only after the commit."""
        from swingbot.core.tracking.performance import run_after_commit
        callbacks: list = []
        with transaction(lock_timeout_ms=BOT_LOCK_TIMEOUT_MS) as conn:
            self._save(plan, conn=conn)
            self.trade_log.close_plan_trade(plan.plan_id, leg, status, conn=conn,
                                            close_reason=close_reason,
                                            after_commit=callbacks)
        run_after_commit(callbacks)

    def _persist_terminal(self, plan: TradePlanV2, leg: dict, status: str,
                          close_reason: str | None = None) -> bool:
        """Persist a terminal plan and its linked trade as one DB transaction.
        True when the trade was closed with it; False without a trade log.

        v189 D3.3: a failed or timed-out exit is retried once, at once, with
        the same plan, leg and observed price -- a missed stop would flatter
        the book, and the next poll may never see that price again. A refused
        stale write (PlanWriteAborted) is not a failure and is never retried."""
        if self.trade_log is None:
            self._save(plan)
            return False
        try:
            self._close_in_transaction(plan, leg, status, close_reason)
        except PlanWriteAborted:
            raise
        except Exception as first:
            swallowed(log, "scan.plan_manager.exit_retry", first,
                      "plan %s (%s): exit write failed (%s); retrying once at %s",
                      plan.plan_id, plan.ticker, first, leg.get("exit_price"), exc_info=True)
            self._retry_close(plan, leg, status, close_reason)
        return True

    def _retry_close(self, plan: TradePlanV2, leg: dict, status: str,
                     close_reason: str | None) -> None:
        try:
            self._close_in_transaction(plan, leg, status, close_reason)
        except PlanWriteAborted:
            raise
        except Exception as exc:
            self._record_exit_failure(plan, leg, exc)
            raise PlanPersistFailed(plan.plan_id) from exc

    def _record_exit_failure(self, plan: TradePlanV2, leg: dict, exc: Exception) -> None:
        failure = {"plan_id": plan.plan_id, "ticker": plan.ticker,
                   "exit_price": float(leg["exit_price"]), "reason": leg.get("reason"),
                   "error": f"{type(exc).__name__}: {exc}"}
        self._exit_failures.append(failure)
        log.error("plan %s (%s): exit not recorded -- observed %s exit at %.4f failed "
                  "twice, the book still shows it open: %s",
                  plan.plan_id, plan.ticker, failure["reason"], failure["exit_price"],
                  failure["error"], exc_info=exc)

    def take_exit_failures(self) -> list[dict]:
        """The exits that failed twice since the last call, oldest first."""
        failures, self._exit_failures = self._exit_failures, []
        return failures

    def _brake_bookkeeping(self, plan: TradePlanV2, new_events: list[PlanEvent]) -> None:
        """v267 § 3: every close feeds the EXT_LOSS_STREAK brake; a trip queues its notice."""
        if session_model() != "23x5":
            return
        for event in new_events:
            if event.transition != "closed":
                continue
            try:
                state = ext_brake.record_exit(outside_regular_stop=_outside_regular_stop(plan, event))
            except Exception as exc:
                swallowed(log, "scan.plan_manager.ext_brake", exc,
                          "plan %s: extended-hours brake not updated", plan.plan_id, exc_info=True)
                continue
            if state.get("tripped"):
                self._ext_notices.append(_trip_text(state, plan))
                self._ext_effective = False          # the watcher must not notice it again

    def take_ext_notices(self) -> list[str]:
        """The flip notices since the last call: queued trips, then a watched flip."""
        notices, self._ext_notices = self._ext_notices, []
        if session_model() != "23x5":
            self._ext_effective = None
            return notices
        seen = _ext_effective_now()
        if seen is None:
            return notices
        effective, why = seen
        if self._ext_effective is not None and effective != self._ext_effective:
            notices.append(EXT_ON_TEXT if effective else _off_text(why))
        self._ext_effective = effective
        return notices

    def _continuous(self, plan: TradePlanV2, stop: float, now=None) -> bool:
        seen = self._last_seen.get(plan.plan_id)
        if seen is None or seen[0] != bucket_day(now):
            return False
        return seen[1] > stop if plan.direction == 'bullish' else seen[1] < stop

    # -- v267 V267-10: leg predicates and fills, regular vs an observation ----

    def _stop_hit(self, plan, price: float, stop: float, now=None) -> bool:
        """Today's touch with no observation; the half-tick crossing with one.
        `now` is unused: every leg predicate shares one call shape."""
        if self._obs is None:
            return price <= stop if plan.direction == "bullish" else price >= stop
        return fills.stop_reached(price, stop, plan.direction)

    def _stop_fill(self, plan, price: float, stop: float, now=None) -> float:
        """Today's continuity shortcut with no observation; outside regular the
        stop, the gap open or the sampled print -- never better than the stop."""
        if self._obs is None:
            return poll_stop_fill(price, stop, self._continuous(plan, stop, now))
        return ext_prints.stop_fill_price(self._obs, stop, plan.direction)

    def _target_hit(self, plan, price: float, level: float, now=None) -> bool:
        """Targets rest outside regular only for a resting plan; with an
        observation a print must trade strictly through the limit."""
        if ext_phase(now) and not resting_model(plan):
            return False
        if self._obs is None:
            return price >= level if plan.direction == "bullish" else price <= level
        return fills.limit_through(price, level, _exit_side(plan))

    def _target_fill(self, plan, price: float, level: float, now=None) -> float:
        """The observed price with no observation (today); limit-or-better with
        one. A print confirming a held first crossing books at the level: the
        held print was watched, so there is no gap and no price improvement."""
        if self._obs is None:
            return price
        side = _exit_side(plan)
        continuous = self._after_hold or self._limit_continuous(plan, level, side, now)
        return ext_prints.limit_fill_price(self._obs, level, side, continuous)

    def _limit_continuous(self, plan, level: float, side: str, now=None) -> bool:
        """The last watched print is in this trade date and has not traded
        through `level` (a sell limit: at or below it; a buy limit: at or above
        it, within half a tick). A print at the level is a touch the tape was
        watched to, so the next print through fills at the level, not as a gap."""
        seen = self._last_seen.get(plan.plan_id)
        if seen is None or seen[0] != bucket_day(now):
            return False
        return not fills.limit_through(seen[1], level, side)

    def _book_print(self, plan, leg: dict, *, closing: bool) -> dict:
        """Stamp the leg (and, when closing, the plan) with the observation the
        exit was booked from; {} and nothing touched without one. A leg booked
        from a sampled print carries `sampled: True`, so a partial's sampling
        survives on the plan (v267 spec § 2: sampled pairs are never decisive)."""
        if self._obs is None:
            return {}
        doc = self._obs.to_doc()
        if self._obs.half_spread is not None:
            leg["half_spread"] = self._obs.half_spread
        if self._obs.sampled is True:
            leg["sampled"] = True
        if closing:
            plan.exit_print = doc
        return {"print": doc}

    def _watch(self, plan: TradePlanV2, price: float, now, detail) -> None:
        """Record a LIVE print (live_print) as watched: _continuous() lets a stop
        breach book AT the stop on the claim we watched the tape cross it, so
        only a print from the current phase may count. Memory only: after a
        restart the next crossing is a gap."""
        if not live_print(now, _print_at(detail)):
            return
        if plan.first_seen_price is None:
            plan.first_seen_price = float(price)
            self.store.update(plan)
        self._last_seen[plan.plan_id] = (bucket_day(now), price)

    # -- per-status handlers -------------------------------------------------

    def _step(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        if gap_reclaim.waits_for_open(plan):
            return self._step_market_open(plan, price, now)     # v192
        if plan.status == PlanStatus.PENDING:
            return self._annotate_outlook(plan, self._step_pending(plan, price, now))
        if self._past_time_exit_close(plan, now):
            # v119: from the due session's official close on, the paper close
            # is owned by the time rule alone. A later print -- an extended-hours
            # spike through the stop, a day-11 tick -- must neither book a stop
            # after the MOC covered nor fabricate a close while the official
            # price is unresolved.
            return self._compression_time_events(plan, now)
        if plan.status == PlanStatus.ACTIVE:
            events = self._step_active(plan, price, now)     # Tasks 61-63
        elif plan.status == PlanStatus.PARTIAL:
            events = self._step_partial(plan, price, now)    # Tasks 64-66
        else:
            return []
        # v119: the ten-session time rule runs strictly AFTER the stop/target
        # checks above and never when they already closed the plan this tick.
        if (plan.strategy != COMPRESSION_SHORT or plan.status == PlanStatus.CLOSED
                or any(event.transition == "closed" for event in events)):
            return events
        return events + self._compression_time_events(plan, now)

    def _bar_count_expiry(self, plan: TradePlanV2, now) -> int | None:
        """The bars waited when a bar-count plan has expired, else None. Under 23x5
        the plan also ends on the clock at its last entry session's 20:00 ET -- the
        time its order line states -- not once a later daily bar exists."""
        bars = (self.bar_count_fn(plan.ticker, plan.created_at)
                if self.bar_count_fn is not None else None)
        if bars is not None and pending_expired(plan, bars):
            return bars
        if session_model() != "23x5":
            return None
        end = session_expiry.trade_date_end(session_expiry.last_entry_session(plan))
        return (plan.expiry_bars if bars is None else bars) if self._window_at(now) >= end else None

    def _session_window(self, plan: TradePlanV2, now) -> list[PlanEvent] | None:
        """v119, generalised in v144: a resting one-session plan (an outlook plan
        or the compression short) lives for exactly its eligible session, counted
        on the session calendar. None = the session is open, run the normal fill
        checks; a list (maybe empty) = nothing further to do this poll.

        The window ends at ``session_expiry.trade_date_end(D)``: 20:00 New York
        under 23x5, the official close under rth (13:00 on a half-day). A plan
        whose entry rests (v267, ``_rests_entry``) is open from issue; every
        other plan from D's 09:30. A fed observation is judged at its own time.
        Delivery of the expiry is at-least-once and may be
        delayed to the next poll that runs with a price (quiet hours or a missing
        quote); ``expires_at`` still records the real close. The plan turns
        CANCELLED on that poll, so the event is emitted once, and the pending
        notice is re-sent until acknowledged."""
        eligible = _eligible_session(plan)
        if eligible is None:
            return None
        at, end = self._window_at(now), session_expiry.trade_date_end(eligible)
        if at >= end:
            return self._expire_window(plan, eligible, end)
        return None if self._window_open(plan, eligible, at) else []

    def _window_at(self, now) -> datetime:
        """The aware time the window is judged at: the fed observation's, else the poll's."""
        if self._obs is None:
            return now_et(now)
        at = datetime.fromisoformat(self._obs.at)
        return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)

    def _window_open(self, plan: TradePlanV2, eligible, at: datetime) -> bool:
        """A resting entry is open from issue; otherwise same-bar / pre-open prints never fill."""
        if self._rests_entry(plan):
            return True
        return at >= datetime.combine(eligible, RTH_OPEN, tzinfo=US_MARKET_TZ)

    def _expire_window(self, plan: TradePlanV2, eligible, end: datetime) -> list[PlanEvent]:
        closed_at = end.isoformat()
        reason, extra = self._window_reason(plan, eligible)
        record_transition(plan, PlanStatus.CANCELLED, reason=reason, at=closed_at)
        self._save(plan)
        return [PlanEvent(plan.plan_id, "cancelled_expired", {
            "bars_waited": 1, "cancel_resting_order": True,
            "eligible_session": eligible.isoformat(), "expires_at": closed_at, **extra})]

    def _window_reason(self, plan: TradePlanV2, eligible) -> tuple[str, dict]:
        """("expired", {}) for the compression short, unchanged; for an outlook
        plan the session_expiry verdict from D's own bars."""
        if plan.origin != NEXT_SESSION:
            return "expired", {}
        verdict = session_expiry.classify_expiry(
            plan, eligible, hourly=self._frame_or_none(self.hourly_frame_fn, plan.ticker),
            daily=self._frame_or_none(self.daily_frame_fn, plan.ticker))
        plan.cancel_reason_message = verdict.message
        return verdict.code, {session_expiry.REASON_CODE: verdict.code,
                              session_expiry.REASON_MESSAGE: verdict.message}

    @staticmethod
    def _frame_or_none(fn, ticker):
        if fn is None:
            return None
        try:
            return fn(ticker)
        except Exception:
            log.debug("outlook expiry: no frame for %s", ticker, exc_info=True)
            return None

    def _annotate_outlook(self, plan: TradePlanV2, events: list[PlanEvent]) -> list[PlanEvent]:
        """v144: an outlook plan's in-session cancellation (invalidated / risk_cap)
        gains its catalogue code and message, on the event and the plan."""
        if plan.origin != NEXT_SESSION:
            return events
        for event in events:
            message = session_expiry.in_session_message(plan, event.transition, event.detail)
            if message is None:
                continue
            plan.cancel_reason_message = message
            event.detail[session_expiry.REASON_CODE] = session_expiry.code_for(event.transition)
            event.detail[session_expiry.REASON_MESSAGE] = message
            self._save(plan)
        return events

    def _step_pending(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """One tick for a PENDING plan: expiry first, then the entry rule for
        its entry_type (v187 D3: a limit rests and fills at its own price;
        every other type is a stop entry), then pre-entry invalidation."""
        if _has_session_window(plan):
            window = self._session_window(plan, now)
            if window is not None:
                return window
        else:
            bars = self._bar_count_expiry(plan, now)
            if bars is not None:
                record_transition(plan, PlanStatus.CANCELLED, reason="expired",
                                  at=self._now())
                self._save(plan)
                return [PlanEvent(plan.plan_id, "cancelled_expired",
                                  {"bars_waited": bars})]

        if plan.entry_type == "limit":
            limit_events = self._step_limit(plan, price, now)
            if limit_events is not None:
                return limit_events
        else:
            stop_events = self._stop_entry(plan, price)
            if stop_events is not None:
                return stop_events

        if pending_invalidated(plan, price):
            record_transition(plan, PlanStatus.CANCELLED, reason="invalidated",
                              at=self._now())
            self._save(plan)
            return [PlanEvent(plan.plan_id, "cancelled_invalidated",
                              {"live_price": price})]
        return []

    # -- v267 V267-12: entry legs, regular vs an observation -----------------

    def _entry_hit(self, plan, price: float) -> bool:
        """The feeder's entry predicate: a limit trades strictly through its
        level (half-tick rule shared with the replay); any other entry is a
        stop entry crossing its trigger."""
        if plan.entry_type == "limit":
            return fills.limit_through(price, plan.trigger_price, _entry_side(plan))
        return self._stop_entry_crossed(plan, price)

    def _stop_entry_crossed(self, plan, price: float) -> bool:
        """Today's touch with no observation; with one, a print at or through
        the trigger within half a tick, like a protective stop of the
        opposite direction."""
        if self._obs is None:
            bull = plan.direction == "bullish"
            return price >= plan.trigger_price if bull else price <= plan.trigger_price
        return fills.stop_reached(price, plan.trigger_price, _mirror(plan))

    def _stop_entry_fill(self, plan, price: float) -> float:
        """Today's tick-or-trigger with no observation; with one, the trigger,
        the gap open or the sampled print -- never better than the trigger."""
        if self._obs is None:
            bull = plan.direction == "bullish"
            return max(price, plan.trigger_price) if bull else min(price, plan.trigger_price)
        return ext_prints.stop_fill_price(self._obs, plan.trigger_price, _mirror(plan))

    def _stop_entry(self, plan, price: float) -> list[PlanEvent] | None:
        """A stop entry's fill this tick, or None when the trigger is not crossed."""
        if not self._stop_entry_crossed(plan, price):
            return None
        return self._fill_pending(plan, self._stop_entry_fill(plan, price), price,
                                  "stop_entry_fill")

    def _resting_limit(self, plan, price: float, now=None) -> list[PlanEvent] | None:
        """Outside regular: a print strictly through the limit fills at the
        limit, or at the better print / bar open after a gap. A print that
        confirms a held first crossing books at the limit: the held print was
        watched, so the second one is no gap. A fill at or
        through the stop is the bracket: no risk-cap cancel, the stop books
        on the re-step of the same observation."""
        if not self._entry_hit(plan, price):
            return self._limit_cancel(plan, price)
        side = _entry_side(plan)
        continuous = self._after_hold or self._limit_continuous(
            plan, plan.trigger_price, side, now)
        fill = ext_prints.limit_fill_price(self._obs, plan.trigger_price, side, continuous)
        return self._fill_pending(plan, fill, price, "limit_fill",
                                  cap_check=not at_or_beyond_stop(plan, fill))

    def _limit_cancel(self, plan, price: float) -> list[PlanEvent] | None:
        """The limit's cancel level was reached this tick; None when not."""
        if limit_cancelled(plan, price, price):
            record_transition(plan, PlanStatus.CANCELLED, reason="limit_cancelled",
                              at=self._now())
            self._save(plan)
            return [PlanEvent(plan.plan_id, "cancelled_limit", {
                "live_price": price,
                "limit_cancel_level": plan.limit_cancel_level,
            })]
        return None

    def _step_limit(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent] | None:
        """v187 D3: a resting limit on one tick, the live twin of
        exit_sim._limit_entry_exit. A tick is a one-print bar (High = Low =
        price), so limit_strict_fill keeps its meaning. The fill is checked
        before the cancel level, as in the backtest.

        Fills AT the limit, never at the better tick: a 60s poll that first
        sees price through the limit usually missed the print at the limit,
        and booking the tick would beat the backtest's non-gap fill.
        A tick at or through the stop opens nothing (the backtest's 0R
        gap_through_stop scratch); checked on the tick, before the risk cap,
        because planned_loss_pct takes abs() and would pass a stop on the
        wrong side. None when nothing happened this tick.

        Outside regular (V267-12) a resting limit fills strictly through, at
        the limit or the better gap price; a fill at or through the stop is
        the bracket."""
        if self._obs is not None:
            return self._resting_limit(plan, price, now)
        if limit_hit(plan, price, price):
            if at_or_beyond_stop(plan, price):
                record_transition(plan, PlanStatus.CANCELLED, reason="gap_through_stop",
                                  at=self._now())
                self._save(plan)
                return [PlanEvent(plan.plan_id, "cancelled_gap_through_stop", {
                    "entry_price": plan.trigger_price,
                    "live_price": price,
                    "stop_loss": plan.stop_loss,
                })]
            return self._fill_pending(plan, plan.trigger_price, price, "limit_fill")
        return self._limit_cancel(plan, price)

    def _fill_pending(self, plan: TradePlanV2, fill: float, price: float,
                      reason: str, *, cap_check: bool = True) -> list[PlanEvent]:
        """Fill a PENDING plan at `fill` (tick `price`), or cancel it when the
        planned loss from that fill is over the plan's stop ceiling. Shared by
        the stop-entry and limit branches; only the ACTIVE reason differs.
        cap_check=False only for the bracket: the fill is at or through the
        stop and the stop books at once. With an observation (outside regular)
        the plan and the event carry the print the fill was booked from."""
        if cap_check and planned_loss_pct(fill, plan.stop_loss) > plan_stop_ceiling(plan):
            return self._cancel_risk_cap(plan, fill)
        plan.entry_price = fill
        record_transition(plan, PlanStatus.ACTIVE, reason=reason, at=self._now())
        detail = {"entry_price": fill, "live_price": price}
        if self._obs is not None:
            plan.fill_print = self._obs.to_doc()
            detail["print"] = self._obs.to_doc()
        trade_id = self._persist_fill(plan, fill)
        if trade_id is not None:
            detail["trade_id"] = trade_id
        return [PlanEvent(plan.plan_id, "filled", detail)]

    def _cancel_risk_cap(self, plan: TradePlanV2, fill: float) -> list[PlanEvent]:
        """Cancel a plan whose fill would breach its stop ceiling: the stop-entry
        and limit fills and (v192) a waiting market plan's open. Same record, same event."""
        risk_pct = planned_loss_pct(fill, plan.stop_loss)
        ceiling_pct = plan_stop_ceiling(plan)
        record_transition(plan, PlanStatus.CANCELLED, reason="risk_cap",
                          at=self._now(), extra={"entry_price": fill})
        self._save(plan)
        return [PlanEvent(plan.plan_id, "cancelled_risk_cap", {
            "entry_price": fill,
            "stop_loss": plan.stop_loss,
            "planned_loss_pct": round(risk_pct, 4),
            "max_planned_loss_pct": ceiling_pct,
        })]

    # -- v192: a market plan waiting for its next open -------------------------

    def _step_market_open(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """One poll of a market plan waiting for its next open. market_open picks
        the phase; the open decision is gap_reclaim.decide_at_open, the function
        the replay calls. Outside EXTENDED the premarket count starts over."""
        phase = market_open.market_phase(plan, now)
        if phase != market_open.EXTENDED:
            self._premarket_hits.pop(plan.plan_id, None)
        return getattr(self, _MARKET_PHASE_STEPS[phase])(plan, price, now)

    def _market_hold(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        return []

    def _market_extended(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """A live extended-hours print before the deciding open: PREMARKET_STOP_CONFIRM_POLLS
        consecutive prints at or through the stop cancel; a print back inside resets.
        A stream-woken poll (v263) neither counts nor resets: only the 60 s tick
        confirms, so two confirming polls stay >= 60 s apart."""
        if self._woken_poll:
            return []
        if not at_or_beyond_stop(plan, price):
            self._premarket_hits.pop(plan.plan_id, None)
            return []
        hits = self._premarket_hits.get(plan.plan_id, 0) + 1
        if hits < market_open.PREMARKET_STOP_CONFIRM_POLLS:
            self._premarket_hits[plan.plan_id] = hits
            return []
        self._premarket_hits.pop(plan.plan_id, None)
        return self._cancel_through_stop(plan, price, "premarket")

    def _market_at_open(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        decision = gap_reclaim.decide_at_open(plan, price)
        return getattr(self, _OPEN_DECISIONS[decision])(plan, price, now)

    def _fill_at_open(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """Fill at the deciding open. The ACTIVE write and the placeholder trade's
        move onto the open share one transaction (_persist_fill, v189 D3.1)."""
        plan.entry_price = price
        record_transition(plan, PlanStatus.ACTIVE, reason="next_open_fill", at=self._now())
        detail = {"entry_price": price, "live_price": price, "fill": "open"}
        trade_id = self._persist_fill(plan, price)
        if trade_id is not None:
            detail["trade_id"] = trade_id
        filled = PlanEvent(plan.plan_id, "filled", detail)
        if not _opens_beyond_tp1(plan, price):
            return [filled]
        return [filled, self._gap_target_close(plan, price)]

    def _gap_target_close(self, plan: TradePlanV2, price: float) -> PlanEvent:
        """v180's _bar_exit convention, booked as the replay books it: an open at or
        beyond TP1 fills there and closes there, a 0R scratch. The trade-log close
        runs from _on_event (``_terminal_persisted: False``) after the fill event,
        so the placeholder trade is on the open before it is closed."""
        leg = {"fraction": 1.0, "exit_price": price, "r": 0.0, "reason": GAP_TARGET_REASON}
        record_transition(plan, PlanStatus.CLOSED, reason=GAP_TARGET_REASON, at=self._now())
        self._save(plan)
        return PlanEvent(plan.plan_id, "closed", {"reason": GAP_TARGET_REASON, "exit_price": price,
                                                  "leg": leg, "_terminal_persisted": False})

    def _rest_for_reclaim(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """The veto armed: the open sat at or beyond X. The plan rests for this one
        session as a DAY stop order at E; V192-9 fills or cancels it."""
        plan.reclaim_session = bucket_day(now)
        self._save(plan)
        order = "buy_stop" if plan.direction == "bullish" else "sell_stop"
        return [PlanEvent(plan.plan_id, "gap_reclaim_order", {
            "entry_price": plan.trigger_price, "open_price": price,
            "reclaim_level": plan.reclaim_level, "order": order, "tif": "DAY"})]

    def _cancel_open_risk_cap(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        return self._cancel_risk_cap(plan, price)

    def _cancel_open_through_stop(self, plan: TradePlanV2, price: float,
                                  now=None) -> list[PlanEvent]:
        return self._cancel_through_stop(plan, price, "open")

    def _cancel_through_stop(self, plan: TradePlanV2, price: float, phase: str) -> list[PlanEvent]:
        record_transition(plan, PlanStatus.CANCELLED, reason=gap_reclaim.OPEN_THROUGH_STOP,
                          at=self._now(), extra={"phase": phase})
        self._save(plan)
        return [PlanEvent(plan.plan_id, "cancelled_open_through_stop",
                          {"live_price": price, "phase": phase})]

    def _market_missed(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """No poll saw the deciding open (the bot was down or silent through it):
        cancel, never fill at a stale price."""
        session = market_open.deciding_session(plan)
        record_transition(plan, PlanStatus.CANCELLED, reason="missed_open", at=self._now())
        self._save(plan)
        return [PlanEvent(plan.plan_id, "cancelled_expired", {
            "reason": "missed_open", "bars_waited": 0,
            "session": session.isoformat() if session else None,
            "cancel_resting_order": True})]

    def _market_waiting(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """Resting as a DAY stop order at E: fill at E on the first regular-session
        print one tick through it (the live price stands in for High and Low). A
        print through the stop cancels nothing -- the stop order rests above. No
        risk-cap check: the scan admitted the plan on its loss at this same E. The
        ACTIVE write and the placeholder trade's move share one transaction
        (_persist_fill, v189 D3.1)."""
        if not is_regular_session(now) or not gap_reclaim.reclaim_touched(plan, price, price):
            return []
        entry = plan.trigger_price
        plan.entry_price = entry
        record_transition(plan, PlanStatus.ACTIVE, reason="gap_reclaim_fill", at=self._now())
        detail = {"entry_price": entry, "live_price": price, "fill": "reclaim"}
        trade_id = self._persist_fill(plan, entry)
        if trade_id is not None:
            detail["trade_id"] = trade_id
        return [PlanEvent(plan.plan_id, "filled", detail)]

    def _market_after_close(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        """The resting session closed without a reclaim: the DAY order is gone.
        Recorded at that session's official close, whenever the poll lands.
        market_phase returns AFTER_CLOSE only for a readable reclaim_session."""
        rest = date.fromisoformat(plan.reclaim_session)
        closed_at = datetime.combine(rest, session_close(rest), tzinfo=US_MARKET_TZ).isoformat()
        record_transition(plan, PlanStatus.CANCELLED, reason=gap_reclaim.GAP_NO_RECLAIM,
                          at=closed_at)
        self._save(plan)
        return [PlanEvent(plan.plan_id, "cancelled_gap_no_reclaim",
                          {"entry_price": plan.trigger_price, "session": plan.reclaim_session})]

    def _active_stop(self, plan: TradePlanV2, now=None) -> tuple[float, bool]:
        if plan.working_stop is None:
            return plan.stop_loss, False
        return plan.working_stop, True

    def _days_since_entry(self, plan: TradePlanV2) -> int | None:
        """Bars elapsed since the fill that moved this plan PENDING -> ACTIVE
        -- the live equivalent of exit_sim's `j - entry_index`. TradePlanV2
        has no dedicated entry-timestamp field, so this reads the fill's
        `at` off status_history (recorded once, by the fill transition:
        stop_entry_fill or limit_fill) and hands it to bar_count_fn exactly as _step_pending
        already does with plan.created_at. None (no stall check possible)
        when the fill was never recorded -- a plan persisted before this
        history existed, or one filled some other way."""
        entered_at = self._entered_at(plan)
        if entered_at is None:
            return None
        return self.bar_count_fn(plan.ticker, entered_at)

    def _entered_at(self, plan) -> str | None:
        """The `at` of the transition that moved this plan to ACTIVE, or None."""
        return next((h.get("at") for h in plan.status_history
                     if h.get("status") == PlanStatus.ACTIVE), None)

    def _step_active(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        is_bull = plan.direction == "bullish"
        sign = 1 if is_bull else -1
        entry = plan.entry_price
        risk = abs(entry - plan.stop_loss)

        stop, is_be_stop = self._active_stop(plan, now)
        hit_stop = self._stop_hit(plan, price, stop, now)
        if hit_stop:
            reason = "scratch" if is_be_stop else "loss"
            fill = self._stop_fill(plan, price, stop, now)
            record_transition(plan, PlanStatus.CLOSED, reason=reason, at=self._now())
            leg = {"fraction": 1.0, "exit_price": fill,
                   "r": (fill - entry) * sign / risk if risk > 0 else 0.0,
                   "reason": reason}
            stamp = self._book_print(plan, leg, closing=True)
            persisted = self._persist_terminal(plan, leg, "loss" if reason == "loss" else "closed")
            return [PlanEvent(plan.plan_id, "closed",
                              {"reason": reason, "exit_price": fill, "leg": leg,
                               "_terminal_persisted": persisted, **stamp})]

        hit_tp1 = self._target_hit(plan, price, plan.tp1, now)
        if hit_tp1:
            # A stop-limit sell can't fill BETTER than the observed live
            # price -- the observed price IS the fill (may exceed tp1 on a
            # gap up: a real, favorable fill, not clamped to tp1). Outside
            # regular the limit-or-better rule, V267-10.
            fill = self._target_fill(plan, price, plan.tp1, now)
            r1 = (fill - entry) * sign / risk if risk > 0 else 0.0
            at = self._now()
            leg = {"fraction": plan.tp1_fraction, "exit_price": fill,
                   "r": r1, "reason": "tp1", "closed_at": at}
            stamp = self._book_print(plan, leg, closing=False)
            plan.legs_realized.append(leg)
            plan.working_stop = runner_floor(entry, plan.tp1)   # v39 runner floor
            plan.runner_floor_session = bucket_day(now)
            record_transition(plan, PlanStatus.PARTIAL, reason="tp1_partial",
                              at=at)
            self._persist_partial(plan, leg)
            return [PlanEvent(plan.plan_id, "tp1_partial", {**leg, **stamp})]

        # Task 13 (v92 Hypothesis 2): the live-poll counterpart of
        # exit_sim._scale_out_exit_walk's Task 12 stall-exit block. Checked
        # after the stop/TP1 checks above -- same conservative ordering as
        # the backtest walk, so a genuine stop breach or TP1 touch always
        # wins a same-tick collision with a stall exit. `current_r` reuses
        # this function's own entry/sign/risk -- the identical formula the
        # TP1 branch above already uses -- so live and backtest cannot
        # silently diverge on this mechanism.
        stall = self._stall_exit_step(plan, price, entry, sign, risk)
        if stall:
            return stall

        be_trigger = breakeven_trigger(plan, entry)
        reached_be = price >= be_trigger if is_bull else price <= be_trigger
        if reached_be and plan.working_stop is None:
            plan.working_stop = entry
            plan.be_armed_session = bucket_day(now)
            self._save(plan)
            return [PlanEvent(plan.plan_id, "be_moved",
                              {"working_stop": entry, "live_price": price})]
        return []

    def _stall_exit_step(self, plan: TradePlanV2, price: float, entry: float,
                         sign: int, risk: float) -> list[PlanEvent]:
        """_step_active's stall-exit block, moved verbatim (v267 V267-10, to
        keep _step_active under the complexity limit). [] = no stall exit."""
        if (config.STALL_EXIT_ENABLED and plan.stall_exit_day is not None
                and self.bar_count_fn is not None):
            days_held = self._days_since_entry(plan)
            if days_held is not None and days_held > plan.stall_exit_day:
                current_r = (price - entry) * sign / risk if risk > 0 else 0.0
                if current_r < 0.5:
                    reason = "stall_exit"
                    r = round(current_r, 3)
                    record_transition(plan, PlanStatus.CLOSED, reason=reason,
                                      at=self._now())
                    leg = {"fraction": 1.0, "exit_price": price, "r": r,
                           "reason": reason}
                    persisted = self._persist_terminal(
                        plan, leg, "loss" if r < 0 else "closed")
                    return [PlanEvent(plan.plan_id, "closed",
                                      {"reason": reason, "exit_price": price,
                                       "leg": leg,
                                       "_terminal_persisted": persisted})]
        return []

    def _structure_runner_step(self, plan, price, now=None) -> list[PlanEvent]:
        """v123: the runner's structure exit on the last COMPLETED daily bar,
        never a tick. A stall closes at the first regular-session tick after
        the confirming bar -- the live counterpart of replay's Open[j+1]."""
        if config.RUNNER_STRUCTURE_EXIT == "off" or self.daily_frame_fn is None:
            return []
        try:
            verdict = self._structure_verdict(plan, now)
        except Exception as exc:
            log.debug("structure exit: evaluation failed for %s: %s", plan.ticker, exc)
            return []
        if verdict is None or not verdict[1]:
            return []
        if not is_regular_session(now) or bucket_day(now) <= verdict[0]:
            return []
        risk = abs(plan.entry_price - plan.stop_loss)
        sign = 1 if plan.direction == "bullish" else -1
        return self._close_runner(plan, price, "tp1_runner_progress_stall", risk, sign)

    def _structure_verdict(self, plan, now) -> tuple[str, bool] | None:
        """(completed bar date, stall fired), evaluated once per completed bar."""
        bar = self._completed_runner_bar(plan, now)
        if bar is None:
            return None
        completed, j, entry_index, bar_date = bar
        cached = self._structure_seen.get(plan.plan_id)
        if cached is not None and cached[0] == bar_date:
            return cached
        verdict = (bar_date, self._apply_structure_bar(plan, completed, j, entry_index))
        self._structure_seen[plan.plan_id] = verdict
        return verdict

    def _completed_runner_bar(self, plan, now):
        from swingbot.core.scanning.strategy_pass import completed_frame
        try:
            completed = completed_frame(self.daily_frame_fn(plan.ticker), now)
        except Exception as exc:
            log.debug("structure exit: daily frame failed for %s: %s", plan.ticker, exc)
            return None
        if completed is None or len(completed) == 0:
            return None
        j = len(completed) - 1
        bar_date = completed.index[j].date().isoformat()
        entry_index = entry_bar_position(completed, self._entered_at(plan))
        cap = _holding_cap(plan)
        if entry_index is None or cap is None or j <= entry_index or j >= entry_index + cap:
            return None
        if plan.runner_floor_session is not None and bar_date <= plan.runner_floor_session:
            return None
        return completed, j, entry_index, bar_date

    def _apply_structure_bar(self, plan, completed, j, entry_index) -> bool:
        from swingbot.core.market.indicators import atr
        stop = (plan.working_stop if plan.working_stop is not None
                else runner_floor(plan.entry_price, plan.tp1))
        atr_value = _safe_atr_value(plan.entry_price, float(atr(completed, 14).iloc[j]))
        new_stop, fires = runner_structure_step(
            runner_structure_frame(completed), j, entry_index=entry_index,
            direction=plan.direction, runner_stop=stop, atr_value=atr_value)
        if new_stop != stop:
            plan.working_stop = new_stop
            self._save(plan)
            _plan_line("structure trail", plan, new_stop, " reason=structure_trail")
        return fires

    def _step_partial(self, plan: TradePlanV2, price: float, now=None) -> list[PlanEvent]:
        is_bull = plan.direction == "bullish"
        sign = 1 if is_bull else -1
        entry = plan.entry_price
        risk = abs(entry - plan.stop_loss)
        # v176: the extreme is tracked and the give-back applied on EVERY tick,
        # before the structure step and before the stop is read below, so a
        # runner open at deploy tightens on its first tick and a structure
        # exit can never skip the give-back.
        moved = self._track_extreme(plan, price, is_bull)
        self._apply_giveback(plan, price)
        structure = self._structure_runner_step(plan, price, now)
        if structure:
            return structure
        # A PARTIAL plan always has working_stop set (the TP1 branch above
        # writes it). The fallback only fires for a plan persisted to
        # data/plans.json before v39; using the floor there tightens those
        # legacy runners too, and keeps the reason label below correct.
        stop = (plan.working_stop if plan.working_stop is not None
                else runner_floor(entry, plan.tp1))

        # Pyramiding (edge E38), flag-gated OFF and at most once per plan.
        # Emits a SUGGESTION only: no leg is realized, no stop is moved, no
        # status changes -- the Discord layer posts it and the operator
        # decides. Checked before the stop/TP2 branches so it can't fire on
        # the same tick that closes the runner.
        pyramid = self._maybe_suggest_pyramid(plan, price)
        if pyramid:
            return pyramid

        # No same-session guard here (removed 2026-09-10, trader decision):
        # v64 suppressed both checks for the rest of the session TP1 fired
        # in, to match a bar-based backtest that can't see intraday
        # sequencing within the fill bar. Live paid for that parity in real
        # money -- a runner that spiked through TP2 and back the same
        # afternoon TP1 hit (NBIS, 2026-09-08) never auto-closed and had to
        # be closed manually. Both now fire the instant price crosses,
        # same session or not; `runner_floor_session` is still stamped
        # (other callers/tests read it) but no longer gates either check.
        hit_stop = self._stop_hit(plan, price, stop, now)
        if hit_stop:
            # v39: "tp1_runner_be" now means "closed at the initial post-TP1
            # floor", not literally at entry. The string is unchanged on
            # purpose -- see the same note in plan_engine._scale_out_exit_walk.
            reason = ("tp1_runner_be" if stop == runner_floor(entry, plan.tp1)
                      else "tp1_runner_trail")
            # Inside regular the runner stop books `price`, as before v267.
            fill = price if self._obs is None else self._stop_fill(plan, price, stop, now)
            return self._close_runner(plan, fill, reason, risk, sign,
                                      extra=self._runner_stop_extra(plan, stop),
                                      observed=True)

        if plan.tp2 is not None:
            hit_tp2 = self._target_hit(plan, price, plan.tp2, now)
            if hit_tp2:
                return self._close_runner(plan, self._target_fill(plan, price, plan.tp2, now),
                                          "tp1_runner_tp2", risk, sign, observed=True)

        self._ratchet_chandelier(plan, is_bull, entry, moved)
        return []

    def _maybe_suggest_pyramid(self, plan, price) -> list[PlanEvent]:
        """Edge E38 suggestion, flag-gated OFF, at most once per plan."""
        if not config.PYRAMIDING_ENABLED or plan.pyramid_add is not None:
            return []
        add = maybe_pyramid(plan, price)
        if add is None:
            return []
        plan.pyramid_add = add
        self._save(plan)
        return [PlanEvent(plan.plan_id, "pyramid_add", dict(add))]

    def _track_extreme(self, plan, price: float, is_bull: bool) -> bool:
        """v176: the runner's best tick since TP1 (bearish: lowest), on every
        tick and independent of atr_fn. True when it moved; persisted then."""
        old = plan.runner_high_close
        extreme = price if old is None else (max(old, price) if is_bull
                                             else min(old, price))
        if extreme == old:
            return False
        plan.runner_high_close = extreme
        self._save(plan)
        return True

    def _apply_giveback(self, plan, price: float) -> None:
        """v176: tighten working_stop to the give-back level off the tracked
        extreme. Never loosens; persists and logs only when the stop moves."""
        level = giveback_level(plan.runner_high_close, plan.direction)
        if level is None:
            return
        current = (plan.working_stop if plan.working_stop is not None
                   else runner_floor(plan.entry_price, plan.tp1))
        new_stop = tighter_stop(current, level, plan.direction == "bullish")
        if new_stop == current:
            return
        plan.working_stop = new_stop
        self._save(plan)
        _plan_line("giveback stop", plan, price,
                   f" stop={new_stop:.2f} from={current:.2f}"
                   f" extreme={plan.runner_high_close:.2f}")

    def _ratchet_chandelier(self, plan, is_bull: bool, entry: float, moved: bool) -> None:
        """Live chandelier ratchet off the extreme tick since TP1 (Task 66).

        v176: the extreme is tracked by _track_extreme; the chandelier still
        moves only on a new extreme and only with atr_fn wired."""
        if self.atr_fn is None or not moved:
            return
        atr_val = float(self.atr_fn(plan.ticker))
        trail = chandelier_stop(plan.runner_high_close, atr_val,
                                plan.trail_atr_mult, plan.direction)
        floor = (plan.working_stop if plan.working_stop is not None
                 else runner_floor(entry, plan.tp1))
        new_stop = tighter_stop(floor, trail, is_bull)
        if new_stop != plan.working_stop:
            plan.working_stop = new_stop
            self._save(plan)

    def _runner_stop_extra(self, plan, stop: float) -> dict:
        """v176: the closing runner leg's stop_source, plus the give-back
        level's inputs when the give-back set the stop that fired."""
        floor = runner_floor(plan.entry_price, plan.tp1)
        level = giveback_level(plan.runner_high_close, plan.direction)
        source = runner_stop_source(stop, floor, level)
        if source != "giveback":
            return {"stop_source": source}
        return {"stop_source": source, "giveback_pct": runner_giveback_pct(),
                "giveback_extreme": float(plan.runner_high_close),
                "giveback_stop": level}

    def _plan_outcome(self, plan: TradePlanV2) -> tuple[str, str | None]:
        """The trade status and close_reason of a close with two or more
        realized legs (v189 D2): the sign of the unrounded blended net R via
        metrics.net_outcome -- win above +SCRATCH_EPS_R, loss below its
        negative, closed/scratch inside, closed/unscored when the net cannot
        be computed. Never "TP1 was touched, so win". Live only: the backtest
        keeps its event labels (exit_sim_v2)."""
        return net_outcome({"plan_id": plan.plan_id, "entry": plan.entry_price,
                            "stop_loss": plan.stop_loss, "direction": plan.direction,
                            "legs": [dict(leg) for leg in plan.legs_realized]})

    def _close_runner(self, plan: TradePlanV2, fill: float, reason: str,
                      risk: float, sign: int, extra: dict | None = None,
                      observed: bool = False) -> list[PlanEvent]:
        r2 = (fill - plan.entry_price) * sign / risk if risk > 0 else 0.0
        at = self._now()
        leg = {"fraction": 1.0 - plan.tp1_fraction, "exit_price": fill,
               "r": r2, "reason": reason, "closed_at": at, **(extra or {})}
        # Only a stop/target close is priced from the observation; the time
        # exit (auction price) and the structure stall never carry its print.
        stamp = self._book_print(plan, leg, closing=True) if observed else {}
        plan.legs_realized.append(leg)
        record_transition(plan, PlanStatus.CLOSED, reason=reason, at=at)
        rp.stamp_runner_path(plan, self.runner_bars_fn, source="live")   # v142; never raises
        self._structure_seen.pop(plan.plan_id, None)
        # v189 D2: labelled by the net of every realized leg (the runner leg
        # was appended above), not by the reason's "tp1_" prefix.
        status, close_reason = self._plan_outcome(plan)
        persisted = self._persist_terminal(plan, leg, status, close_reason)
        return [PlanEvent(plan.plan_id, "closed",
                          {"reason": reason, "exit_price": fill, "leg": leg,
                           "_terminal_persisted": persisted, **stamp})]

    # -- v119 ten-session time exit (compression short) ---------------------------
    # Called from _step AFTER the stop/target checks. A notice never closes a
    # plan: only an official closing-auction price, at or after the verified
    # close, persists the paper close. No price = an explicit unresolved notice.

    def _past_time_exit_close(self, plan: TradePlanV2, now) -> bool:
        """True for an open compression short at or after the official close of
        its tenth session (any later day too, while it is still open)."""
        if plan.strategy != COMPRESSION_SHORT or plan.status not in (
                PlanStatus.ACTIVE, PlanStatus.PARTIAL):
            return False
        try:
            due = te.tenth_session(te.fill_day_from_history(plan.status_history),
                                   nyse_calendar())
        except ValueError:
            return False
        et = now_et(now)
        close_at = te.official_close_at(due)
        return et.date() > due if close_at is None else et >= close_at

    def _time_notice(self, notice_id: str, transition: str, detail: dict) -> dict:
        return {"id": notice_id, "transition": transition, "detail": dict(detail),
                "at": self._now(), "acked": False}

    def _queue_time_notice_once(self, plan: TradePlanV2, transition: str, day,
                                detail: dict) -> PlanEvent | None:
        """Queue one notice with id plan_id + transition + date on the durable
        list (no store write: the caller persists it with its own guard).
        None when that id is already queued."""
        notice_id = te.time_notice_id(plan.plan_id, transition, day)
        if any(notice["id"] == notice_id for notice in plan.pending_time_notices):
            return None
        detail = dict(detail, notice_id=notice_id)
        plan.pending_time_notices.append(self._time_notice(notice_id, transition, detail))
        return PlanEvent(plan.plan_id, transition, detail)

    def _unresolved_events(self, plan: TradePlanV2, due, et: datetime,
                           why: str) -> list[PlanEvent]:
        """One explicit time_exit_unresolved notice per ET date; the plan stays
        open and nothing is fabricated."""
        today = et.date()
        if plan.time_exit_unresolved_date == today.isoformat():
            return []
        plan.time_exit_unresolved_date = today.isoformat()
        event = self._queue_time_notice_once(plan, te.TIME_EXIT_UNRESOLVED, today, {
            "reason": why, "due_session": due.isoformat() if due else None,
            # no due session known = no cover advice (the position may be days from due)
            "cover_fraction": te.cover_fraction(plan) if due else None})
        self._save(plan)
        return [event] if event is not None else []

    def _due_notice_events(self, plan: TradePlanV2, due, et: datetime,
                           close_at: datetime) -> list[PlanEvent]:
        """The single time_exit_due notice, from the notice deadline on. The
        due date on the plan is the guard against a second one (restart-safe)."""
        if plan.time_exit_due_date == due.isoformat():
            return []
        if et >= close_at:
            # The auction is over: "cover in the closing auction" would be stale.
            # Mark it handled and let the close / unresolved notice speak.
            plan.time_exit_due_date = due.isoformat()
            self._save(plan)
            return []
        deadline = te.notice_deadline(close_at)
        if et < deadline:
            return []
        event = self._queue_time_notice_once(plan, te.TIME_EXIT_DUE, due, {
            "cover_fraction": te.cover_fraction(plan), "auction_time": close_at.isoformat(),
            "due_session": due.isoformat(), "late": et > deadline + te.LATE_GRACE})
        plan.time_exit_due_date = plan.time_exit_notified_date = due.isoformat()
        self._save(plan)
        return [event] if event is not None else []

    def _official_auction(self, plan: TradePlanV2, due) -> te.AuctionClose | None:
        if self.auction_close_fn is None:
            return None
        try:
            return te.parse_auction(self.auction_close_fn(plan.ticker, due))
        except Exception as exc:
            log.warning("time exit: auction close lookup failed for %s: %s", plan.ticker, exc, exc_info=True)
            return None

    def _close_time_exit(self, plan: TradePlanV2, auction: te.AuctionClose) -> list[PlanEvent]:
        """Persist the paper close of whatever is still open at the official
        auction price, through the one terminal path. A scaled-out plan closes
        its runner through _close_runner and is labelled by net R (v189 D2);
        a plan with no realized leg keeps the single-leg label."""
        sign = 1 if plan.direction == "bullish" else -1
        entry = plan.entry_price
        risk = abs(entry - plan.stop_loss)
        basis = {"price_basis": te.OFFICIAL_BASIS, "auction_asof": auction.asof}
        if plan.legs_realized:      # legacy PARTIAL: the prior leg stays untouched
            return self._close_runner(plan, auction.price, te.TIME_EXIT_REASON, risk, sign, basis)
        r = (auction.price - entry) * sign / risk if risk > 0 else 0.0
        at = self._now()
        leg = {"fraction": 1.0, "exit_price": auction.price, "r": r,
               "reason": te.TIME_EXIT_REASON, "closed_at": at, **basis}
        record_transition(plan, PlanStatus.CLOSED, reason=te.TIME_EXIT_REASON, at=at)
        persisted = self._persist_terminal(plan, leg, "loss" if r < 0 else "closed")
        return [PlanEvent(plan.plan_id, "closed",
                          {"reason": te.TIME_EXIT_REASON, "exit_price": auction.price,
                           "leg": leg, "_terminal_persisted": persisted})]

    def _close_or_unresolved(self, plan: TradePlanV2, due, et: datetime) -> list[PlanEvent]:
        auction = self._official_auction(plan, due)
        if auction is None:
            return self._unresolved_events(
                plan, due, et, "no official closing-auction price is available")
        return self._close_time_exit(plan, auction)

    def _compression_time_events(self, plan: TradePlanV2, now) -> list[PlanEvent]:
        """The ten-session rule for one open compression short: the due notice
        from the deadline on, the paper close once the official close has passed.
        Fails closed (unresolved notice) when the exchange schedule or the
        official price is missing."""
        try:
            fill_day = te.fill_day_from_history(plan.status_history)
        except ValueError:
            log.warning("time exit: plan %s has no recorded fill; not timing it", plan.plan_id)
            return []
        et = now_et(now)
        try:
            due = te.tenth_session(fill_day, nyse_calendar())
        except ValueError:
            if et.date() < fill_day + te.MIN_TEN_SESSION_SPAN:
                return []            # ten sessions cannot have passed yet
            return self._unresolved_events(
                plan, None, et, "exchange schedule does not cover the due session")
        if et.date() < due:
            return []
        close_at = te.official_close_at(due)
        if close_at is None:
            return self._unresolved_events(
                plan, due, et, "official close time unavailable for the due session")
        events = self._due_notice_events(plan, due, et, close_at)
        if et < close_at:
            return events
        return events + self._close_or_unresolved(plan, due, et)

    # -- overnight/session-open bar check (Task 67) --------------------------
    # UNWIRED: production exits exclusively through poll(); see known-traps.md.
    #
    # Same gap-fill convention as performance.update_open_trades (and the
    # tick-poll fills above): a stop/target can't fill better than the bar's
    # open if the bar gapped past it; a same-bar stop+target touch resolves
    # stop-first (conservative ordering).

    def check_bar(self, plan_id: str, bar_open: float, bar_high: float,
                  bar_low: float) -> list[PlanEvent]:
        plan = self.store.get(plan_id)
        if plan is None:
            return []
        try:
            events = self._check_bar_step(plan, bar_open, bar_high, bar_low)
        except _SKIP_PLAN as exc:
            # v189 D3.3: aborted, rolled back or locked -- nothing was
            # written, so nothing is emitted (logged where it happened).
            log.info("check_bar: plan %s skipped (%s)", plan_id, type(exc).__name__)
            return []
        for event in events:
            log_plan_event(plan, event)
            self._on_event(plan, event)
        return events

    def _check_bar_step(self, plan: TradePlanV2, bar_open: float, bar_high: float,
                        bar_low: float) -> list[PlanEvent]:
        if plan.status == PlanStatus.ACTIVE:
            return self._check_bar_active(plan, bar_open, bar_high, bar_low)
        if plan.status == PlanStatus.PARTIAL:
            return self._check_bar_partial(plan, bar_open, bar_high, bar_low)
        return []

    def _check_bar_active(self, plan: TradePlanV2, bar_open: float,
                          bar_high: float, bar_low: float) -> list[PlanEvent]:
        is_bull = plan.direction == "bullish"
        sign = 1 if is_bull else -1
        entry = plan.entry_price
        risk = abs(entry - plan.stop_loss)
        stop = plan.working_stop if plan.working_stop is not None else plan.stop_loss

        hit_stop = bar_low <= stop if is_bull else bar_high >= stop
        if hit_stop:
            fill = gap_stop_fill(bar_open, stop, plan.direction)
            reason = "scratch" if plan.working_stop is not None else "loss"
            r = (fill - entry) * sign / risk if risk > 0 else 0.0
            leg = {"fraction": 1.0, "exit_price": fill, "r": r, "reason": reason}
            plan.legs_realized.append(leg)
            record_transition(plan, PlanStatus.CLOSED, reason=reason, at=self._now())
            persisted = self._persist_terminal(plan, leg, "loss" if reason == "loss" else "closed")
            return [PlanEvent(plan.plan_id, "closed",
                              {"reason": reason, "exit_price": fill, "leg": leg,
                               "_terminal_persisted": persisted})]

        hit_tp1 = bar_high >= plan.tp1 if is_bull else bar_low <= plan.tp1
        if hit_tp1:
            fill = gap_target_fill(bar_open, plan.tp1, plan.direction)
            r1 = (fill - entry) * sign / risk if risk > 0 else 0.0
            at = self._now()
            leg = {"fraction": plan.tp1_fraction, "exit_price": fill,
                   "r": r1, "reason": "tp1", "closed_at": at}
            plan.legs_realized.append(leg)
            plan.working_stop = runner_floor(entry, plan.tp1)   # v39 runner floor
            record_transition(plan, PlanStatus.PARTIAL, reason="tp1_partial",
                              at=at)
            self._persist_partial(plan, leg)
            return [PlanEvent(plan.plan_id, "tp1_partial", dict(leg))]
        return []

    def _check_bar_partial(self, plan: TradePlanV2, bar_open: float,
                           bar_high: float, bar_low: float) -> list[PlanEvent]:
        is_bull = plan.direction == "bullish"
        sign = 1 if is_bull else -1
        risk = abs(plan.entry_price - plan.stop_loss)
        # v176: tighten from the STORED extreme before the bar test. Never the
        # checked bar's own high/low (no intrabar lookahead), and the bar path
        # never moves runner_high_close itself.
        self._apply_giveback(plan, bar_open)
        stop = (plan.working_stop if plan.working_stop is not None
                else runner_floor(plan.entry_price, plan.tp1))

        hit_stop = bar_low <= stop if is_bull else bar_high >= stop
        if hit_stop:
            fill = gap_stop_fill(bar_open, stop, plan.direction)
            # v39: "tp1_runner_be" == "closed at the initial post-TP1 floor".
            reason = ("tp1_runner_be"
                      if stop == runner_floor(plan.entry_price, plan.tp1)
                      else "tp1_runner_trail")
            return self._close_runner(plan, fill, reason, risk, sign,
                                      extra=self._runner_stop_extra(plan, stop))

        if plan.tp2 is not None:
            hit_tp2 = bar_high >= plan.tp2 if is_bull else bar_low <= plan.tp2
            if hit_tp2:
                fill = gap_target_fill(bar_open, plan.tp2, plan.direction)
                return self._close_runner(plan, fill, "tp1_runner_tp2", risk, sign)
        return []


# -- module singleton wiring the manager into the 60s trade_monitor loop -----
# (Task 71) -- INTRADAY_MANAGER_V2 flag off is a pure no-op: no PlanStore
# instantiation, no data/plans.json file created.

_MANAGER: PlanManager | None = None


# -- v184: per-tick "the shared quote batch failed" flag ---------------------
# monitor_quotes / _price_batch_fn return {} both for a failed or timed-out
# batch (_run_bounded -> None) and for an empty one; the stop-monitor stamp
# needs the difference. trade_monitor resets the flag first thing each tick;
# any bounded batch that fails in that tick marks it. Sticky until the next
# reset. Return types are deliberately unchanged.
_MONITOR_BATCH: dict[str, bool] = {"failed": False}


def reset_monitor_batch_status() -> None:
    """Start a monitor tick with no batch failure recorded."""
    _MONITOR_BATCH["failed"] = False


def mark_monitor_batch_failed() -> None:
    """Record that a monitor quote batch failed or timed out this tick."""
    _MONITOR_BATCH["failed"] = True


def monitor_batch_failed() -> bool:
    """Whether any monitor quote batch failed since the last reset."""
    return _MONITOR_BATCH["failed"]


def _price_fn(ticker):                      # module-level so tests can patch it
    from swingbot.core.marketdata.data import get_current_price
    # Never a stale cached print: this feeds live stop/target decisions, and
    # a repeated cached value would read as a fresh tick confirming a level
    # the tape may have left minutes ago.
    return get_current_price(ticker, allow_stale=False, asker=Asker.STOP_MONITOR)


def _legacy_price_batch(tickers):
    """Fresh-only price map for plan transitions; never fall back to UI data.

    Routed through scanning.fetch._run_bounded (2026-09-17): a hung
    yfinance call here has no exception and no CPU use to signal it, and
    this function's result is awaited by trade_monitor's single 60s
    tasks.loop, which does not schedule its next tick until the current
    one returns -- an unbounded hang here wedges plan_manager.poll()
    forever, and poll() is the ONLY path that closes a v2-linked trade
    (see performance.update_open_trades / close_if_live_price_hit).
    Confirmed live: a Yahoo connection wedged mid-request, and two real
    positions (AXON, NBIS) sat open more than an hour past their stop with
    nothing logged anywhere before this fix, because nothing here had ever
    given this call the same process-level kill ceiling scanning/fetch.py's
    own cold-fetch/live-price paths already had (_run_bounded's own
    docstring has the full incident history it now protects against here
    too). Reuses that helper as-is rather than a second implementation --
    it is deliberately a PROCESS, not a thread, so a stuck call is
    actually killable and can't race yfinance's non-reentrant module
    global from a second thread.
    """
    import functools
    from swingbot.core.marketdata.data import get_current_price_batch
    from swingbot.core.scanning.fetch import _run_bounded
    timeout = float(getattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60))
    fn = functools.partial(get_current_price_batch, allow_stale=False)
    result = _run_bounded(fn, (tickers,), timeout,
                          label=f"plan manager: live-price batch of {len(tickers)} ticker(s)")
    if result is None:  # v184: failed or timed out, not merely empty
        mark_monitor_batch_failed()
    return result or {}


def _monitor_quote_worker(tickers: list) -> tuple:
    """Spawned-worker body: fresh-only STOP_MONITOR quotes as docs, plus this
    process's D9 counter rows (the worker exits after the call)."""
    from swingbot.core.marketdata.data import get_quote_batch
    from swingbot.core.marketdata.shared import counters
    quotes = get_quote_batch(tickers, asker=Asker.STOP_MONITOR, fresh_only=True)
    return ({t: q.to_doc() for t, q in quotes.items() if _usable_price(q.price)},
            counters.snapshot_and_clear())


def monitor_quotes(tickers: list) -> dict:
    """v171 D8: the one quote fetch trade_monitor and the plan manager share.
    v263: on v262's md_loop when fetch_async.async_on(); process-bounded
    otherwise, exactly as before (_monitor_quotes_bounded)."""
    if not tickers:
        return {}
    if config.MARKETDATA_LAYER == "off":
        return {t: QuoteDetail(symbol=t, price=p, trade_at=None, bid=None, ask=None,
                               quote_at=None, source="legacy")
                for t, p in _legacy_price_batch(tickers).items()}
    from swingbot.core.scanning import fetch_async
    if fetch_async.async_on():
        return _monitor_quotes_async(list(tickers))
    return _monitor_quotes_bounded(list(tickers))


def _flush_monitor_counters() -> None:
    """D9: persist the STOP_MONITOR rows now; no scan flushes them off-session."""
    from swingbot.core.marketdata.shared import counters
    try:
        counters.flush()
    except Exception as exc:  # counting never breaks the monitor tick
        swallowed(log, "scan.plan_manager.counter_flush", exc, "D9 counter flush failed",
                  level=logging.DEBUG, exc_info=True)


def _monitor_quotes_bounded(tickers: list, on_fail=None) -> dict:
    """Process-bounded like every live-price path (_run_bounded's docstring);
    also the spot-metal leg of the async path. A failure calls `on_fail()`,
    by default mark_monitor_batch_failed (the sync path's global flag)."""
    from swingbot.core.marketdata.shared import counters
    from swingbot.core.scanning import fetch
    out = fetch._run_bounded(_monitor_quote_worker, (list(tickers),),
                             float(getattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)),
                             label=f"stop monitor: shared quote batch of {len(tickers)} ticker(s)")
    if out is None:  # v184: failed or timed out, not merely empty
        (on_fail or mark_monitor_batch_failed)()
        return {}
    if not out:
        return {}
    docs, rows = out
    counters.merge(rows)
    _flush_monitor_counters()
    return {t: QuoteDetail.from_doc(d) for t, d in docs.items()}


#: The async path's legs (spot worker, md_loop batch) run here so one overall
#: deadline bounds the tick. At the deadline a still-queued leg is cancelled
#: and never runs; a running leg cannot be cancelled and finishes on its own
#: limits (at most 4 at once), reporting only to its own tick's flag.
_MONITOR_POOL = None
_MONITOR_POOL_LOCK = threading.Lock()


def _monitor_pool():
    global _MONITOR_POOL
    with _MONITOR_POOL_LOCK:
        if _MONITOR_POOL is None:
            from concurrent.futures import ThreadPoolExecutor
            _MONITOR_POOL = ThreadPoolExecutor(max_workers=4,
                                               thread_name_prefix="monitor-quotes")
        return _MONITOR_POOL


def _monitor_deadline() -> float:
    return float(getattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60))


def _md_loop_deadline() -> float:
    """Half the overall deadline: a wedged md_loop still leaves the yfinance
    fallback time inside it, so its tickers stay priced that tick."""
    return _monitor_deadline() / 2


def _monitor_quotes_md_loop(plain: list, on_fail) -> dict:
    """The non-spot leg: one in-process batch, Alpaca on md_loop at
    STOP_MONITOR, yfinance in a spawned process. `on_fail()` on an md_loop
    deadline or failure, a failed yfinance worker, or a raise."""
    import functools
    from swingbot.core.marketdata import data
    from swingbot.core.scanning import fetch_async
    try:
        quotes = data.get_quote_batch(
            plain, asker=Asker.STOP_MONITOR, fresh_only=True,
            ask=functools.partial(fetch_async.ask_quotes, asker=Asker.STOP_MONITOR,
                                  on_fail=on_fail, deadline_s=_md_loop_deadline()),
            yf_fetch=functools.partial(fetch_async.bounded_yf_quotes, on_fail=on_fail))
    except Exception as exc:  # v184: the liveness stamp must see the failure
        swallowed(log, "scan.plan_manager.monitor_quotes_async", exc,
                  "stop monitor: async quote batch failed: %s", exc,
                  level=logging.WARNING, exc_info=True)
        on_fail()
        return {}
    _flush_monitor_counters()
    return {t: q for t, q in quotes.items() if _usable_price(q.price)}


def _monitor_quotes_async(tickers: list) -> dict:
    """v263: MARKETDATA_ASYNC=on. Alpaca on v262's md_loop at STOP_MONITOR,
    yfinance and spot metals in a spawned process, so a stream-woken pass
    pays no interpreter start (spec Part B). Both legs run at once under one
    LIVE_PRICE_TIMEOUT_SECONDS deadline, the bounded path's cap."""
    from concurrent.futures import wait
    from swingbot.core.marketdata import spot_metals
    spot, plain = spot_metals.split_spot(tickers)
    failed = threading.Event()
    pool = _monitor_pool()
    legs = ([pool.submit(_monitor_quotes_bounded, list(spot), failed.set)] if spot else []) + \
           ([pool.submit(_monitor_quotes_md_loop, list(plain), failed.set)] if plain else [])
    done, late = wait(legs, timeout=_monitor_deadline())
    for leg in late:
        leg.cancel()  # a queued leg never starts; a running one finishes alone
    if late:
        log.warning("stop monitor: %d quote leg(s) missed the %ss deadline", len(late),
                    _monitor_deadline())
    if late or failed.is_set():
        mark_monitor_batch_failed()
    out: dict = {}
    for leg in legs:
        if leg in done:
            out.update(leg.result())
    return out


def _price_batch_fn(tickers):
    """Fresh-only price map for plan transitions (see _legacy_price_batch).
    v171: count/on read monitor_quotes and keep each price's QuoteDetail."""
    if config.MARKETDATA_LAYER == "off":
        return _legacy_price_batch(tickers)
    details = monitor_quotes(tickers)
    return QuotePrices({t: q.price for t, q in details.items() if _usable_price(q.price)},
                       details)


# Retain the serial seam for deterministic callers/tests that replace
# ``_price_fn``.  Supplying the production batch implementation beside a
# custom feed would bypass that feed and unexpectedly make live requests.
_DEFAULT_PRICE_FN = _price_fn


def _live_atr(ticker):
    from swingbot.core.market.indicators import atr
    df = _manager_daily(ticker)
    return float(atr(df, 14).iloc[-1])


def _session_wall_clock(stamp):
    """A plan timestamp as a naive New York wall-clock time, the frame the daily
    bar index is dated in. Plans store tz-aware ISO strings (UTC or offset); a
    naive string is taken as already being wall-clock."""
    import pandas as pd
    ts = pd.Timestamp(stamp)
    return ts.tz_convert(US_MARKET_TZ).tz_localize(None) if ts.tzinfo is not None else ts


def _bars_since(ticker, created_at):
    index = _manager_daily(ticker).index
    if index.tz is not None:
        index = index.tz_localize(None)
    if session_model() == "23x5":                   # v267 § 4: sessions after the issue's trade date
        import pandas as pd
        day = pd.Timestamp(session_expiry.issue_trade_date(created_at))
        return int((index.normalize() > day).sum())
    return int((index > _session_wall_clock(created_at)).sum())


def _manager() -> PlanManager:
    """The process-wide PlanManager, built on first use."""
    global _MANAGER
    if _MANAGER is None:
        from swingbot.core.tracking.performance import TradeLog
        batch_fn = _price_batch_fn if _price_fn is _DEFAULT_PRICE_FN else None
        _MANAGER = PlanManager(PlanStore(), _price_fn, atr_fn=_live_atr,
                               bar_count_fn=_bars_since, trade_log=TradeLog(),
                               price_batch_fn=batch_fn, daily_frame_fn=_daily_frame,
                               runner_bars_fn=rp.cached_daily_bars,
                               hourly_frame_fn=_cached_hourly,
                               minute_bars_fn=_minute_bars_since)
    return _MANAGER


def _poll_clock(now=None) -> datetime:
    """The poll's instant: `now`, or the wall clock (UTC) when the tick passes None."""
    return now if now is not None else datetime.now(timezone.utc)


def _minute_bars_since(ticker, since, now):
    """v267: the Alpaca completed minute bars in (since, now]; None when uncovered."""
    from swingbot.core.marketdata.providers import router
    return router.minute_bars_since(ticker, since, now)


def overnight_feed_status() -> dict:
    """The bot process's last outside-regular read: quotes and minute bars
    usable (None before the first read) and when."""
    return ext_feed.feed_status()


def run_manager_tick(woken: bool = False) -> list[PlanEvent]:
    """One synchronous manager tick -- the trade_monitor loop calls this via
    asyncio.to_thread. Flag off = pure no-op (no store instantiation, no
    file creation)."""
    from swingbot import config
    if not config.INTRADAY_MANAGER_V2:
        return []
    # Production reads the wall clock; poll's optional clock is test injection.
    # v263: a stream-woken pass says so; the 60 s tick's call is unchanged.
    return _manager().poll(woken=True) if woken else _manager().poll()


def drain_exit_failures() -> list[dict]:
    """The process manager's failed exits since the last call (v189 D3.3), for
    the trade_monitor loop to post; [] before the manager's first tick."""
    if _MANAGER is None:
        return []
    return _MANAGER.take_exit_failures()


def drain_ext_notices() -> list[str]:
    """The process manager's extended-hours flip notices (v267 § 4), for the
    trade_monitor loop to post; [] before the manager's first tick."""
    if _MANAGER is None:
        return []
    return _MANAGER.take_ext_notices()


def last_poll_demand() -> PollDemand | None:
    """v184: what the live manager's last poll() demanded and priced, for the
    stop-monitor stamp. None while INTRADAY_MANAGER_V2 is off or the manager was
    never built (the plan side demanded nothing). Never builds the manager and
    never fetches."""
    if not config.INTRADAY_MANAGER_V2 or _MANAGER is None:
        return None
    return _MANAGER.last_poll_demand


def last_poll_check_errors() -> tuple[str, ...]:
    """Tickers whose plan step failed inside the last manager poll."""
    if not config.INTRADAY_MANAGER_V2 or _MANAGER is None:
        return ()
    return tuple(dict.fromkeys(_MANAGER.last_poll_check_errors))


def run_notice_sweep() -> list[PlanEvent]:
    """Re-send notices while no open position exists; this fetches no prices."""
    from swingbot import config
    if not config.INTRADAY_MANAGER_V2:
        return []
    return _manager().resend_notices()


def _ack_notice(plan, value) -> bool:
    """Clear the delivered notice: a v119 time notice by its stable id, else the
    single slot by transition. False when nothing matched."""
    remaining = [n for n in plan.pending_time_notices if n["id"] != value]
    if len(remaining) != len(plan.pending_time_notices):
        plan.pending_time_notices = remaining
        return True
    notice = plan.pending_notice
    if not notice or notice.get("transition") != value:
        return False
    plan.pending_notice = None
    return True


def ack_notified(deliveries) -> None:
    """Record execution-feed deliveries through the manager-owned plan store."""
    if not deliveries:
        return
    store = _MANAGER.store if _MANAGER is not None else PlanStore()
    for delivery in deliveries:
        plan = store.get(delivery.plan_id)
        if plan is None:
            continue
        if delivery.kind == "stop":
            plan.notified_stop = float(delivery.value)
        elif delivery.kind != "notice" or not _ack_notice(plan, delivery.value):
            continue
        store.update(plan)


RECYCLE_PROGRESS_R = 0.3


def recycle_candidates(plans: list, prices: dict) -> list:
    """Positions past their strategy's time stop with <0.3R to show for it.
    Advice-only: the notice says 'this capital is statistically dead',
    the operator decides."""
    import datetime as dt
    out = []
    today = dt.date.today()
    for p in plans:
        if getattr(p, "status", None) not in ("ACTIVE", "PARTIAL"):
            continue
        ts_days = getattr(p, "time_stop_days", None)
        price = prices.get(p.ticker)
        if ts_days is None or price is None or not getattr(p, "activated_at", None):
            continue
        age = (today - dt.date.fromisoformat(p.activated_at[:10])).days
        if age <= ts_days:
            continue
        sign = 1 if p.direction == "bullish" else -1
        progress = (price - p.entry_price) * sign / p.risk_per_share
        if progress < RECYCLE_PROGRESS_R:
            out.append({"plan_id": p.plan_id, "ticker": p.ticker,
                        "age_days": age, "progress_r": round(progress, 3)})
    return out
