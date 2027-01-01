"""
Trade log & performance tracker.

Every alert that fires gets logged as a trade (entry/stop/target/confidence).
On each subsequent scan, open trades are checked against new price bars:
if the high reaches the take-profit before the low reaches the stop-loss
(for a bullish trade -- mirrored for bearish), it's marked a WIN; if the
stop is hit first, a LOSS. This produces a real, growing track record you
can check per confidence level with `!performance`.

Conservative assumption: if a single day's bar range covers BOTH the stop
and the target, the stop is assumed to have been hit first (worst case),
since daily bars don't tell us the actual intraday order of events.

This is a paper-trade tracker -- it does not know about slippage, fees,
partial fills, or gaps beyond what the daily bar shows.
"""
import logging
import math
import secrets
import string
import time
from contextlib import nullcontext
from datetime import datetime, timezone, timedelta
from threading import Lock
from typing import TYPE_CHECKING

# Full alphanumeric charset (62 chars: 0-9, a-z, A-Z) trade ids are drawn
# from -- see log_trade() below.
_TRADE_ID_ALPHABET = string.ascii_letters + string.digits

from swingbot import config
from swingbot.core.infra import read_memo
from swingbot.core.planning import account as account_module
from swingbot.core.planning import gap_sizing as gap_sizing_mod
from swingbot.core.charts.trendline_fit import TRENDLINE_FIT_KEY
from swingbot.core.market.strategy_types import HORIZONS as _HORIZONS

if TYPE_CHECKING:
    from swingbot.core.tracking.plan_links import DeleteResult

# Baseline horizon the raw NEAR_TP_TIMEOUT_MINUTES/NEAR_TP_STALL_CHECK_MINUTES
# settings are tuned for -- see check_near_tp_timeout()'s horizon-scaling below.
_NEAR_TP_BASELINE_HORIZON_DAYS = _HORIZONS.get("2w", {}).get("max_holding_days", 14)

log = logging.getLogger(__name__)

_LOCK = Lock()


def _taken_by(plan_id: str) -> list[int] | None:
    """The plan's Following followers (plan_followers kind "taken"), sorted --
    the truth the trade's `taken_by` copy is taken from. None when the read
    fails. Runs on its own connection: a failed statement inside the
    manager's close transaction would abort it and lose the close."""
    try:
        from swingbot.core.db.repositories.followers import followers_repo
        return followers_repo().user_ids(plan_id, ("taken",))
    except Exception:
        log.warning("taken_by: could not read followers of plan %s -- keeping the trade's copy",
                    plan_id, exc_info=True)
        return None


def _restamp_taken_by(trade: dict, plan_id: str) -> None:
    """Copy the followers table onto a trade about to close. Writes nothing
    when the read failed, or when the plan never had a follower and the
    trade carries no copy (a missing key reads as "paper")."""
    taken = _taken_by(plan_id)
    if taken is None:
        return
    if taken or "taken_by" in trade:
        trade["taken_by"] = taken


def _journal_close_safely(trade: dict) -> None:
    """Lazy import to avoid a circular import (analytics.journal doesn't
    import performance, but importing it eagerly at module load time
    would still tie the two modules' import order together unnecessarily)
    and a try/except so a journaling bug can never surface as a broken
    trade close -- matches the lazy-import pattern already used by
    primary_strategy_label() in this same file. Must always be called
    AFTER the caller's own `with _LOCK:` block has released, since
    journal_trade_close() does its own separate file I/O (JournalStore
    has its own lock in journal.py) and calling it while TradeLog's
    _LOCK is still held would be an unnecessary nested-lock risk."""
    try:
        from swingbot.core.analytics.journal import journal_trade_close
        journal_trade_close(trade)
    except Exception:
        log.warning(
            "journal hook failed for trade %s", trade.get("id"), exc_info=True)


def _hold_days(trade: dict) -> float | None:
    """Calendar days from opened_at to closed_at, or None when either is
    missing, unparseable, or the two cannot be subtracted (naive vs aware)."""
    try:
        opened = datetime.fromisoformat(trade["opened_at"])
        closed = datetime.fromisoformat(trade["closed_at"])
        return (closed - opened).total_seconds() / 86400
    except (KeyError, TypeError, ValueError):
        return None


def _log_trade_closed(trade: dict) -> None:
    r = closed_r_multiple(trade)
    days = _hold_days(trade)
    log.info("Trade closed: %s %s id=%s outcome=%s R=%s hold=%s",
             trade.get("ticker") or "-", trade.get("direction") or "-",
             str(trade.get("id") or "-")[:8], trade.get("status") or "-",
             "n/a" if r is None else f"{r:+.2f}",
             "n/a" if days is None else f"{days:.1f}d")


def _after_close(trade: dict) -> None:
    """Everything that follows a trade close once TradeLog's lock is released:
    the v111 INFO line, then the journal hook. The line must never break a
    close, so a formatting failure is logged at DEBUG and swallowed."""
    try:
        _log_trade_closed(trade)
    except Exception:
        log.debug("trade-closed log line failed for %s", trade.get("id"), exc_info=True)
    _journal_close_safely(trade)


def run_after_commit(callbacks: list) -> None:
    """Run the hooks a transaction collected, once it has committed. Each is a
    zero-argument callable; one failing never stops the rest (v189 D3.2: the
    journal and the snapshot are rebuildable, the committed close is not)."""
    for callback in callbacks:
        try:
            callback()
        except Exception:
            log.warning("after-commit hook %r failed", callback, exc_info=True)


def _with_conn(conn) -> dict:
    """``{"conn": conn}`` inside a caller's transaction, else ``{}``, so a
    standalone call is byte-identical to the pre-v189 call."""
    return {} if conn is None else {"conn": conn}


def _lock_for(conn):
    """The process-local ``_LOCK`` for a standalone write. Inside a caller's
    transaction the plan row lock serialises writers across processes, and no
    threading lock may be held while waiting on a row lock (v189 D3.3)."""
    return _LOCK if conn is None else nullcontext()


def _locked_open_trade(plan_id: str, conn) -> dict | None:
    """The plan's open trade, read on ``conn`` and row-locked there (lock order
    plan -> trade -> account), in TradeLog's JSON shape; None when none is open."""
    import sqlalchemy as sa
    from swingbot.core.db.repositories.trades import OPEN_STATUS, trades_repo
    from swingbot.core.db.schema import trades as trades_table
    repo = trades_repo()
    rows = repo.list_all(conn=conn, limit=1, where=sa.and_(
        trades_table.c.doc["plan_id"].astext == plan_id,
        trades_table.c.status == OPEN_STATUS))
    if not rows:
        return None
    locked = repo.get_for_update(rows[0]["trade_id"], conn=conn)
    if locked is None or locked.get("status") != OPEN_STATUS:
        return None
    return _json_record(locked)


def _close_onto(t: dict, leg: dict | None, status: str, close_reason: str | None) -> None:
    """Apply a terminal close to an open trade dict in place (no I/O)."""
    if leg is not None:
        append_leg(t, leg)
    t["status"] = status
    t["exit_price"] = (t["legs"][-1]["exit_price"] if t.get("legs")
                       else t.get("exit_price"))
    t["closed_at"] = datetime.now(timezone.utc).isoformat()
    if close_reason is not None:
        t["close_reason"] = close_reason


def _close_linked_plan_safely(plan_id: str, reason: str, *, conn=None) -> None:
    """Close the v2 plan behind a trade row that was closed OUTSIDE the plan
    manager (today: a reversal). The row is only half the position; left
    alone, the plan stays open and the manager keeps stepping it. A PENDING
    plan can only cancel; ACTIVE/PARTIAL close (plan_links.LINKED_TERMINAL).

    v189 D3.2: with `conn` the plan ends inside the caller's transaction and
    a failure RAISES -- a half-ended position is what this replaces, and a
    swallowed SQL error would leave the transaction unusable anyway. Without
    `conn` it runs in its own short transaction and, as before, never breaks
    the trade close it follows."""
    from swingbot.core.tracking import plan_links
    if conn is not None:
        plan_links.end_linked_plan(plan_id, reason, conn=conn)
        return
    try:
        from swingbot.core.db.engine import ADMIN_LOCK_TIMEOUT_MS, transaction
        with transaction(lock_timeout_ms=ADMIN_LOCK_TIMEOUT_MS) as tx:
            plan_links.end_linked_plan(plan_id, reason, conn=tx)
    except Exception:
        log.warning(
            "could not close plan %s after its trade closed", plan_id, exc_info=True)


def _end_plan_for_delete(trade: dict, *, conn):
    """End the v2 plan behind a trade that is being deleted (v189 A7), in the
    delete's transaction, and queue its notice. None for a legacy trade or a
    plan that is already terminal."""
    plan_id = trade.get("plan_id")
    if not plan_id:
        return None
    from swingbot.core.tracking import plan_links
    return plan_links.end_linked_plan(plan_id, plan_links.TRADE_DELETED_REASON,
                                      conn=conn, notice=True)


def _plan_lock_order(trade: dict) -> tuple:
    """Plan rows lock in plan_id order (index lock-order rule); legacy rows last."""
    plan_id = trade.get("plan_id")
    return (plan_id is None, plan_id or "", trade["id"])


def _refresh_snapshot_safely() -> None:
    try:
        from swingbot.core.analytics.snapshots import refresh_snapshot
        refresh_snapshot()
    except Exception:
        log.warning(
            "post-close snapshot refresh failed", exc_info=True)


# ---------------------------------------------------------------------------
# Trade-health status (admin dashboard) -- how close an OPEN trade's live
# price is to hitting its stop-loss vs. its target, as a single -1..+1
# number and a color to match: red approaching the stop, green
# approaching the target, grey while it's still sitting near entry.
# Pure/no I/O so it's trivial to unit-test and safe to call on every
# dashboard render -- the admin UI supplies the live price (see
# swingbot.core.marketdata.data.get_current_price, which does its own caching).
# ---------------------------------------------------------------------------

# Endpoint colors the proximity score is interpolated between. Reusing
# the same red/grey/green already used elsewhere in the admin UI
# (win/loss stat cards, direction column) so this new indicator reads as
# part of the same color language instead of introducing a new palette.
_PROXIMITY_STOP_COLOR   = (0xff, 0x44, 0x44)   # bright red
_PROXIMITY_NEUTRAL_COLOR = (0x6e, 0x77, 0x8c)  # mid grey
_PROXIMITY_TARGET_COLOR = (0x44, 0xff, 0x88)   # bright green


def _lerp_color(c1: tuple, c2: tuple, t: float) -> str:
    """Linear-interpolates between two (r,g,b) tuples at t in [0,1], returns '#rrggbb'."""
    t = max(0.0, min(1.0, t))
    r = round(c1[0] + (c2[0] - c1[0]) * t)
    g = round(c1[1] + (c2[1] - c1[1]) * t)
    b = round(c1[2] + (c2[2] - c1[2]) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def trade_proximity(direction: str, entry: float, stop_loss: float, take_profit: float,
                     current_price: float) -> dict:
    """
    Where a trade's current price sits between its stop-loss and its
    target, as a single normalized score:
      -1.0 = at or past the stop-loss (worst case)
       0.0 = sitting right at entry (neutral)
      +1.0 = at or past the target (best case)
    with everything in between scaled linearly against however far away
    the stop/target actually are (a trade with a tight 2% stop reaches
    -1.0 much sooner, in price terms, than one with a wide 10% stop).

    Returns a dict with:
      - "proximity": the -1..+1 float above
      - "color": a '#rrggbb' string interpolated red (stop) -> grey
        (entry) -> green (target)
      - "blink_seconds": how fast the dashboard's pulse animation should
        run for this trade -- faster as it gets closer to EITHER end,
        so a trade about to hit its stop or target visibly demands more
        attention than one sitting quietly near entry.
      - "label": short human-readable description for a tooltip.

    Direction-aware: for a bearish (short) trade, a FALLING price is the
    good direction and a RISING one is bad -- the mirror image of a
    bullish trade -- so this isn't just "higher price = greener".
    """
    is_bull = direction == "bullish"
    risk = abs(entry - stop_loss) or 1e-9      # guard div-by-zero on a malformed record
    reward = abs(take_profit - entry) or 1e-9

    if is_bull:
        delta = current_price - entry
    else:
        delta = entry - current_price   # mirrored: falling price is progress for a short

    if delta >= 0:
        proximity = delta / reward          # moving toward target
    else:
        proximity = delta / risk            # moving toward stop (delta already negative)
    proximity = max(-1.0, min(1.0, proximity))

    if proximity >= 0:
        color = _lerp_color(_PROXIMITY_NEUTRAL_COLOR, _PROXIMITY_TARGET_COLOR, proximity)
        label = "Near target" if proximity > 0.66 else ("Trending toward target" if proximity > 0.15 else "Near entry")
    else:
        color = _lerp_color(_PROXIMITY_NEUTRAL_COLOR, _PROXIMITY_STOP_COLOR, -proximity)
        label = "Near stop-loss" if proximity < -0.66 else ("Trending toward stop" if proximity < -0.15 else "Near entry")

    # 2.2s at rest (proximity 0) down to 0.6s right at either extreme --
    # urgency speeds the pulse up rather than just changing its color.
    urgency = abs(proximity)
    blink_seconds = round(2.2 - (1.6 * urgency), 2)

    return {"proximity": round(proximity, 4), "color": color, "blink_seconds": blink_seconds, "label": label}


def primary_strategy_label(t: dict) -> str:
    """
    The real per-trade "strategy" label to SHOW, as opposed to
    t["strategy"] itself -- which, for every trade produced by the live
    confluence engine, is just ScenarioSignal's hardcoded default
    ("S/R Confluence", see levels.ScenarioSignal) and is never actually
    overridden per-trade. Every trade in the trades table ends up with that
    exact same literal string, which is why any view that reads
    t["strategy"] directly (the admin Performance page's Trade Log table
    and By-Strategy breakdown, before this function existed) showed the
    same strategy for every single row.

    The real per-trade signal instead lives in target_sources /
    stop_sources: the independent methods (EMA20, VWAP, Fib 61.8%, Volume
    Profile, a diagonal trendline, ...) that a real confluence pass found
    agreeing on this trade's levels (see levels.count_confirming_strategies()).
    This reuses chart_geometry._pick_primary_source -- the same ranking
    (METHOD_PRIORITY) already used to choose which single confirming
    method gets drawn on that trade's own chart, and that the dashboard's
    open-trades table already uses for its Strategy column -- so every
    place in the admin UI that shows a trade's strategy now agrees,
    instead of three different labels for the same trade.

    Falls back to t["strategy"] (or "--") for older trades logged before
    target_sources/stop_sources existed, or if neither list has anything
    _pick_primary_source recognizes.

    Imported lazily to avoid pulling matplotlib/mplfinance (chart_style.py's
    import chain) into every process that imports performance.py just to
    read a trade log -- only paid for by the callers (admin UI page
    renders) that actually need this label.
    """
    from swingbot.core.charts.chart_geometry import _pick_primary_source
    sources = t.get("target_sources") or t.get("stop_sources") or []
    return _pick_primary_source(sources) or t.get("strategy") or "--"


def settle_legs(t: dict) -> float | None:
    """Realized currency P&L for a two-leg (v2) trade: each leg closes
    `fraction` of the snapshotted share count at its own exit price. None
    when the trade never got a sizing snapshot (same rule as legacy)."""
    shares, entry = t.get("shares"), t.get("entry")
    legs = t.get("legs") or []
    if not shares or entry is None or not legs:
        return None
    sign = 1 if t.get("direction") == "bullish" else -1
    return round(sum(shares * leg["fraction"] * (leg["exit_price"] - entry) * sign
                     for leg in legs), 2)


def append_leg(t: dict, leg: dict) -> None:
    t.setdefault("legs", []).append(leg)


def closed_pnl_pct(t: dict) -> float | None:
    """Signed % return on the full original position for a closed trade --
    the percentage-terms analogue of realized_pnl_amount.

    A scaled-out (v2 two-leg) trade does NOT reduce to a single
    (exit_price - entry) calculation: close_plan_trade() sets `exit_price`
    to only the LAST leg's exit (the runner), so pricing a % off it alone
    silently drops the TP1 leg's contribution entirely. For a win that gave
    back some of its TP1 gain on the runner -- a common, healthy outcome --
    that understatement can even flip the sign negative: a losing
    percentage shown next to a winning dollar amount, which is exactly what
    made scaled-out WIN trades (never losses -- a stop-out closes the whole
    position at once, before any scale-out could happen) look like they had
    no P&L% at all.

    Derived instead from realized_pnl_amount (already correctly blended
    across every leg by settle_legs) against the ORIGINAL full position
    value (shares * entry) -- mathematically identical to the
    fraction-weighted average of each leg's own % return, and always
    sign-consistent with the $ amount shown beside it.

    Falls back to the plain single-exit formula for a trade with no legs
    (every loss, every legacy/v1 trade), where the two formulas agree
    exactly anyway -- kept as its own branch rather than always going
    through realized_pnl_amount so a trade whose sizing snapshot failed
    (shares is None, e.g. account balance was 0 at open time) still gets a
    % reading even though it never got a $ one.
    """
    if t.get("legs"):
        shares, entry = t.get("shares"), t.get("entry")
        amount = t.get("realized_pnl_amount")
        if not shares or not entry or amount is None:
            return None
        return round(amount / (shares * entry) * 100, 2)

    entry, exit_p = t.get("entry"), t.get("exit_price")
    if not entry or not exit_p:
        return None
    raw = (exit_p - entry) / entry * 100
    return round(raw if t.get("direction") == "bullish" else -raw, 2)


def closed_r_multiple(t: dict) -> float | None:
    """Realized R-multiple for a closed trade, rounded to 2 dp.

    v189 D1: a thin delegate to `metrics.r_multiple`, the one trade-level R
    (fraction-weighted across legs, against the ORIGINALLY-planned risk,
    entry -> the plan's starting stop_loss). This used to be a second copy
    of the same blend; the only behaviour difference is that a record whose
    direction is not exactly ``bullish``/``bearish`` now returns None instead
    of being priced as a short.

    Imported lazily: `swingbot.core.analytics`'s package ``__init__`` pulls in
    modules that import this one.
    """
    from swingbot.core.analytics import metrics
    r = metrics.r_multiple(t)
    return None if r is None else round(r, 2)


def _leg_status(leg: dict, entry: float | None, direction: str | None) -> str:
    """Win/loss for one realized leg.

    The leg's own `r` is authoritative (the plan's Global Constraint: a
    leg's outcome is the sign of its own r, so a real `r == 0` -- scratched
    at breakeven -- is a win). But a leg appended WITHOUT an `r`
    (`_check_bar_active`'s stop-out mirror path in plan_manager.py writes
    some legs that shape) must not silently read as a win just because a
    missing value folds to 0: fall back to the sign of the realized move
    itself, direction-adjusted. Only when even that is unavailable does
    this default to "win".

    Deliberately duplicated from the admin API's `_leg_outcome`
    (`swingbot/admin/api_v1/trades.py`) rather than shared: the dependency
    runs admin -> core, and importing the other way would invert it.
    """
    r = leg.get("r")
    if r is not None:
        return "win" if r >= 0 else "loss"
    exit_price = leg.get("exit_price")
    if entry is not None and exit_price is not None:
        diff = (exit_price - entry) * (1 if direction == "bullish" else -1)
        return "win" if diff >= 0 else "loss"
    return "win"


def expand_trade_legs(trade: dict) -> list[dict]:
    """Split a scaled-out trade into one synthetic row per realized leg,
    plus (if the position is still open) one more for the unrealized
    remainder. A trade with no legs returns `[trade]` unchanged.

    Each returned row carries no `legs` key of its own, so
    `closed_pnl_pct`/`closed_r_multiple` fall through to their plain
    single-exit formula when called on it -- the correct behaviour for one
    already-realized leg, not the fraction-weighted blend those two
    functions use for a still-nested multi-leg trade.

    v189 B2: each leg row also carries `fraction` (that leg's share of the
    original position; the remainder's share on the open row) and `leg_r`
    (the leg's stored `r`, None when it has none or on the open row), so
    anything that sums leg rows can weight them with
    `metrics.leg_contribution_r`. A trade with no legs gains neither key.

    NOT a blanket drop-in: only some of a returned row's fields are
    leg-accurate. Leg-accurate are `status`, `shares`, `exit_price`,
    `closed_at`, and anything derived through
    `closed_pnl_pct`/`closed_r_multiple` (which read only
    entry/exit_price/stop_loss/direction, all correctly leg-scoped here).
    NOT leg-accurate is every money/position-size field inherited
    unchanged from the original trade -- `position_value`,
    `realized_pnl_amount` and friends still describe the WHOLE position,
    so summing them across a scaled-out trade's rows double-counts. Use
    this only where outcomes, counts and R-multiples are what is being
    walked.
    """
    legs = trade.get("legs") or []
    if not legs:
        return [trade]

    shares = trade.get("shares")
    entry = trade.get("entry")
    direction = trade.get("direction")
    stop_loss = trade.get("stop_loss")
    rows = []
    for leg in legs:
        leg_shares = (
            round(shares * leg.get("fraction", 0), 4) if shares is not None else None
        )
        rows.append({
            **trade,
            "legs": None,
            "shares": leg_shares,
            "exit_price": leg.get("exit_price"),
            "closed_at": leg.get("closed_at") or trade.get("closed_at"),
            "status": _leg_status(leg, entry, direction),
            "entry": entry,
            "direction": direction,
            "stop_loss": stop_loss,
            # v189 B2: the leg's share of the original position and its own
            # stored R, so a sum can add its contribution (fraction x r).
            "fraction": leg.get("fraction"),
            "leg_r": leg.get("r"),
        })

    if trade.get("status") == "open":
        realized_fraction = sum(leg.get("fraction", 0) for leg in legs)
        remaining_fraction = max(0.0, 1.0 - realized_fraction)
        rows.append({
            **trade,
            "legs": None,
            "shares": (
                round(shares * remaining_fraction, 4) if shares is not None else None
            ),
            "exit_price": None,
            "status": "open",
            "fraction": remaining_fraction,
            "leg_r": None,
        })

    return rows


_REALIZED_STATUSES = ("win", "loss", "closed")


def _leg_amount(row: dict) -> float | None:
    """One expanded leg's own dollars: its shares times its own move."""
    shares, entry, exit_price = row.get("shares"), row.get("entry"), row.get("exit_price")
    if shares is None or entry is None or exit_price is None:
        return None
    sign = 1 if row.get("direction") == "bullish" else -1
    return round(shares * (exit_price - entry) * sign, 2)


def expand_realized_legs(trade: dict) -> list[dict]:
    """Every realized part of a trade as its own closed trade -- one row per
    realized leg of a scaled-out position, else the trade itself (or
    nothing, if it is still open with nothing banked).

    `expand_trade_legs` minus the still-open remainder, and unlike it
    leg-accurate in `realized_pnl_amount`: each leg carries its own dollars,
    and the closing leg of a finished trade carries the trade's total minus
    the earlier legs, so a trade's rows always sum to the trade's own
    realized figure. Each row also says which leg it is (`leg_index`) of how
    many (`leg_total`, counting a still-open runner), the shape the Trades
    table's leg rows carry.

    This is how the Dashboard's chips and the P&L calendar count a partial:
    as an individual trade, on the day it banked, with its own outcome. Its R
    on the calendar is its contribution (`fraction x r`, v189 B2), not the
    leg's R at full size.
    """
    expanded = expand_trade_legs(trade)
    total = len(expanded)
    rows = [
        {**row, "leg_index": index, "leg_total": total}
        for index, row in enumerate(expanded)
        if row.get("status") in _REALIZED_STATUSES
    ]
    if total == 1 or not rows:
        return rows
    for row in rows:
        row["realized_pnl_amount"] = _leg_amount(row)
    trade_amount = trade.get("realized_pnl_amount")
    earlier = [row["realized_pnl_amount"] for row in rows[:-1]]
    if (trade.get("status") in _REALIZED_STATUSES and trade_amount is not None
            and None not in earlier):
        rows[-1]["realized_pnl_amount"] = round(trade_amount - sum(earlier), 2)
    return rows


def _apply_exit_price(t: dict, price: float, reason: str) -> None:
    """Records `price` as `t`'s exit, realizing whatever fraction of the
    position is still open as one more leg on top of any TP1 already
    banked -- the same shape `_close_runner`'s real leg takes. Shared by
    `close_trade_manual` (closing right now) and `backfill_exit_price`
    (repairing a past close that recorded none); callers still own
    status/closed_at and settling the account balance."""
    legs = t.get("legs")
    if legs:
        remaining = round(1.0 - sum(leg.get("fraction", 0) for leg in legs), 6)
        if remaining > 0:
            entry, sl = t.get("entry"), t.get("stop_loss")
            is_bull = t.get("direction") == "bullish"
            risk = abs(entry - sl) if entry is not None and sl else None
            r = (((price - entry) if is_bull else (entry - price)) / risk
                 if risk else 0.0)
            append_leg(t, {"fraction": remaining, "exit_price": price,
                           "r": r, "reason": reason})
    t["exit_price"] = price


def _usable_price(price) -> bool:
    """A price a close may settle at: finite and positive. A NaN quote is
    truthy, so `if price:` let it write a NaN leg (v189 D4)."""
    return price is not None and math.isfinite(price) and price > 0


def _manual_close_label(t: dict) -> tuple[str, str | None]:
    """(status, close_reason override) of a manual close (v189 D2).

    Two or more realized legs: the sign of the unrounded net R
    (`metrics.net_outcome`) -- win/loss keep the caller's reason, a scratch
    or an uncomputable net replaces it with `scratch` / `unscored`. One leg or
    none: today's `closed`, reason untouched, so single-leg labels never move.
    Imported lazily: the analytics package imports this module."""
    if len(t.get("legs") or []) < 2:
        return "closed", None
    from swingbot.core.analytics import metrics
    return metrics.net_outcome(t)


def _close_manually_onto(t: dict, price: float | None, reason: str) -> None:
    """Apply a manual close to an open trade dict in place (no I/O): the
    still-open remainder realized as one more leg at a usable `price`, then
    the label."""
    if _usable_price(price):
        _apply_exit_price(t, price, reason="manual")
    status, labelled = _manual_close_label(t)
    t["status"] = status
    t["closed_at"] = datetime.now(timezone.utc).isoformat()
    t["close_reason"] = labelled or reason


def _confidence_point_fields(points, unevaluated) -> dict:
    """v146 I1: the two record fields written beside `confidence_breakdown`.

    `points` is the integer each scored factor added (ConfidenceResult.points)
    and `unevaluated` the factors whose line was a neutral fallback for a
    missing input. Both are copied, so the stored record never aliases the
    scorer's own objects. None stays None -- a trade that carried no score
    (strategy-path trades, plan-manager fills) -- and is never turned into an
    empty map, which would read as "scored, nothing awarded"."""
    return {
        "confidence_points": (None if points is None
                              else {str(key): int(value) for key, value in points.items()}),
        "confidence_unevaluated": (None if unevaluated is None
                                   else [str(key) for key in unevaluated]),
    }


def _quote_field(quote: dict | None) -> dict:
    """v171 D2: the trade record's `quote` stamp ({"at", "kind", "age_s",
    "session", "confirmed"}), copied so the record never aliases the caller's
    dict. None writes no key, so an unstamped trade is byte-identical to a
    pre-v171 one."""
    return {} if quote is None else {"quote": dict(quote)}


def _stop_only_sizing(entry, stop_loss) -> dict | None:
    """Today's sizing: the stop distance alone. None when it cannot be computed
    (balance 0, zero stop distance) -- the pre-v183 behaviour, kept."""
    try:
        return account_module.compute_position_size(entry, stop_loss)
    except Exception:
        return None


def _positive(value) -> bool:
    """Whether a stored share count is a positive number."""
    try:
        return value is not None and float(value) > 0
    except (TypeError, ValueError):
        return False


def _size_from_fill(t: dict, fill_price: float) -> None:
    """Size a placeholder that carries no shares from its fill (pre-v267 path)."""
    sizing = _paper_sizing(fill_price, t["stop_loss"], t.get("direction"),
                           t.get("gap_sizing"), t.get("ticker", ""))
    if sizing is not None:
        t["shares"] = sizing["shares"]
        t["position_value"] = sizing["position_value"]
        t["sizing_mode"] = sizing["mode"]


def _paper_sizing(entry, stop_loss, direction, gap_sizing, label) -> dict | None:
    """The paper book's share count, from the alert's one sizing path (v183).

    A failure in the gap path logs one line and sizes on the stop, never
    leaving the trade unsized; an unstamped long never logs."""
    try:
        return gap_sizing_mod.size_for(entry, stop_loss, direction=direction,
                                       gap_sizing=gap_sizing, label=label)
    except Exception as exc:
        if gap_sizing:
            log.info("%s: gap sizing fell back to stop (%s)", label, exc)
        return _stop_only_sizing(entry, stop_loss)


def _log_trade_timing(ticker: str, clock: list[float]) -> None:
    """v273: where `log_trade`'s time went. Telemetry only."""
    sizing, shadow, write = (after - before for before, after in zip(clock, clock[1:]))
    log.info("log_trade timing %s: sizing=%.1fs shadow=%.1fs write=%.1fs", ticker, sizing, shadow, write)


def _gap_sizing_field(gap_sizing: dict | None) -> dict:
    """{"gap_sizing": stamp} for a stamped short, else {} -- the key stays absent
    on longs and pre-v183 plans so their records are byte-identical."""
    return {"gap_sizing": dict(gap_sizing)} if gap_sizing is not None else {}


def _risk_notice_field(risk_notice: dict | None) -> dict:
    """{"risk_notice": snapshot} for a short alerted with the v183 notice, else
    {} -- the key stays absent on longs and pre-v183 trades."""
    return {"risk_notice": dict(risk_notice)} if risk_notice is not None else {}


def format_quote_age(quote: dict | None) -> str:
    """The reader side of the v171 trade quote stamp; n/a for pre-v171 rows."""
    age_s = (quote or {}).get("age_s")
    return "n/a" if age_s is None else f"{age_s:.1f} s"


def _db_record(trade: dict) -> dict:
    """Translate a JSON-store trade dict for the normalized trades table."""
    rest = {key: value for key, value in trade.items()
            if key not in ("id", "horizon_key")}
    return {**rest, "trade_id": trade["id"], "horizon": trade["horizon_key"]}


def _json_record(row: dict) -> dict:
    """Translate a database row back to TradeLog's established JSON shape."""
    rest = {key: value for key, value in row.items()
            if key not in ("trade_id", "horizon", "entry", "stop_loss")}
    result = {**rest, "id": row["trade_id"], "horizon_key": row.get("horizon")}
    for name in ("entry", "stop_loss"):
        if row.get(name) is not None:
            result[name] = float(row[name])
    # The JSON backend exposes ISO timestamps and floats.  Keep that public
    # shape at the database boundary too, rather than leaking PostgreSQL's
    # datetime/Decimal values into analytics and command consumers.
    from swingbot.core.db.codec import normalise
    return normalise(result)


def _load_trade_records() -> list[dict]:
    """Every trades row in TradeLog's JSON shape, read fresh (TradeLog._all's loader)."""
    from swingbot.core.db.repositories.trades import trades_repo
    return [_json_record(row) for row in trades_repo().list_all()]


def _load_open_trade_records(ticker: str | None = None) -> list[dict]:
    """The open rows only, in the same shape. One full read cost 0.96 s on
    production (1616 rows, 11 open) and the scan paid it once per ticker."""
    from swingbot.core.db.repositories.trades import trades_repo
    return [_json_record(row) for row in trades_repo().open_rows(ticker)]


def _load_ticker_trade_records(ticker: str) -> list[dict]:
    """v281: one ticker's rows, any status, in the same shape."""
    from swingbot.core.db.repositories.trades import trades_repo
    return [_json_record(row) for row in trades_repo().rows_for_ticker(ticker)]


def _load_settled_trade_records(confidence_level: int) -> list[dict]:
    """v281: the finished rows of one confidence level, in the same shape."""
    from swingbot.core.db.repositories.trades import trades_repo
    return [_json_record(row) for row in trades_repo().settled_rows(confidence_level)]


def _manual_close_quote(ticker: str) -> float | None:
    """The live price a manual close settles at when its caller has none.
    Never raises: a network hiccup must never block the close itself."""
    try:
        from swingbot.core.marketdata.data import get_current_price
        return get_current_price(ticker, allow_stale=False)
    except Exception:
        return None


def _realized_amount(t: dict) -> float | None:
    """The trade's realized currency P&L, or None when the close settles
    nothing (no share snapshot, no entry, an unsettled status, or a manual
    close without an exit price). Pure: no account I/O."""
    shares = t.get("shares")
    entry = t.get("entry")
    status = t.get("status")
    if not shares or entry is None or status not in ("win", "loss", "closed"):
        return None
    if t.get("legs"):
        # v2 two-leg trade: a runner scratch settles as status "closed",
        # not "win"/"loss" -- settle_legs handles the sign/fraction math.
        return settle_legs(t)
    exit_price = t.get("exit_price")
    # "closed" is included because a reversal exits early at the live price --
    # real money moved, so it must hit the account balance like any win/loss.
    # A manual admin close still no-ops: it records no exit_price.
    if exit_price is None:
        return None
    is_bull = t.get("direction") == "bullish"
    pnl_amount = shares * (exit_price - entry) if is_bull else shares * (entry - exit_price)
    return round(pnl_amount, 2)


class TradeLog:
    """The trade ledger. Every read goes to the `trades` table and every write
    is a row-level upsert/delete, so an instance holds no snapshot."""

    @staticmethod
    def _db_upsert(trade: dict, *, conn=None) -> None:
        """Write one changed trade to the trades table."""
        from swingbot.core.db.repositories.trades import trades_repo
        trades_repo().upsert(_db_record(trade), conn=conn)

    @staticmethod
    def _db_delete(trade_id: str, *, conn=None) -> None:
        from swingbot.core.db.repositories.trades import trades_repo
        trades_repo().delete(trade_id, conn=conn)

    @staticmethod
    def _db_delete_rows(status: str | None = None,
                        trade_id: str | None = None) -> int:
        """Delete straight from the trades table and return how many rows
        went. `trade_id` deletes one row, else `status` selects
        "open"/"closed"/None(all) exactly as `TradeRepository.clear`."""
        from swingbot.core.db.repositories.trades import trades_repo
        if trade_id is not None:
            return int(trades_repo().delete(trade_id))
        return trades_repo().clear(status=status)

    def _persist_changed(self, changed: list[dict]) -> None:
        """Persist a bulk mutation: one upsert per mutated trade (by id, from
        the copies `_all()` returned)."""
        for trade in changed:
            self._db_upsert(trade)

    def _all(self) -> list[dict]:
        """Every trade, in TradeLog's API shape. v205: inside an admin read scope
        (``read_memo.scope()``) the table is read and parsed once per request and
        each call gets shallow copies; outside one, today's direct read."""
        return read_memo.records(read_memo.TRADES, _load_trade_records)

    def _open_trades(self, ticker: str | None = None) -> list[dict]:
        """Open trades only, optionally one ticker's. Inside an admin read scope
        the scope's one memoised read is filtered, so no second query runs."""
        if not read_memo.active():
            return _load_open_trade_records(ticker)
        return [t for t in self._all() if t["status"] == "open"
                and (ticker is None or t["ticker"] == ticker)]

    def ticker_trades(self, ticker: str) -> list[dict]:
        """v281: one ticker's trades in any status, matched exactly. Inside an admin
        read scope the memoised read is filtered, as in `_open_trades`."""
        if not read_memo.active():
            return _load_ticker_trade_records(ticker)
        return [t for t in self._all() if t["ticker"] == ticker]

    def settled_trades(self, confidence_level: int) -> list[dict]:
        """v281: the finished trades of one confidence level, read fresh on every call,
        so a trade closed a moment ago is in. Both ledgers and lanes: `get_stats`
        applies its own ledger rule."""
        if not read_memo.active():
            return _load_settled_trade_records(confidence_level)
        from swingbot.core.db.repositories.trades import SETTLED_STATUSES
        return [t for t in self._all() if t["status"] in SETTLED_STATUSES
                and t.get("confidence_level") == confidence_level]

    def open_count(self) -> int:
        """v281: exactly `get_stats()["open"]`, from the open rows alone. No finished
        trade can add an open row: every leg of one expands to a win or a loss."""
        return self.get_stats(trades=self._open_trades())["open"]

    def _listing_base(self, status: str | None) -> list[dict]:
        """What `get_trades` filters: an open listing never needs closed rows."""
        return self._open_trades() if status == "open" else list(self._all())

    def _open_trade_for_plan(self, plan_id: str, *, conn=None) -> dict | None:
        """The plan's open trade. Standalone: from ``self._all()`` exactly as
        before. Inside a transaction: read and row-locked on ``conn``."""
        if conn is None:
            return next((t for t in self._open_trades()
                         if t.get("plan_id") == plan_id), None)
        return _locked_open_trade(plan_id, conn)

    def _open_trade_by_id(self, trade_id: str, *, conn=None) -> dict | None:
        """The open trade `trade_id`. Standalone: from `self._all()` as before.
        Inside a transaction: read and row-locked on `conn` (lock order plan ->
        trade -> account), in TradeLog's JSON shape. None when not open."""
        if conn is None:
            return next((t for t in self._open_trades() if t["id"] == trade_id), None)
        from swingbot.core.db.repositories.trades import OPEN_STATUS, trades_repo
        row = trades_repo().get_for_update(trade_id, conn=conn)
        return _json_record(row) if row and row.get("status") == OPEN_STATUS else None

    def _manual_close_price(self, trade_id: str, exit_price: float | None) -> float | None:
        """The settlement price of a standalone manual close: the caller's, else
        one live fetch for the open trade's ticker, made OUTSIDE any lock."""
        if exit_price is not None:
            return exit_price
        trade = self._open_trade_by_id(trade_id)
        return _manual_close_quote(trade["ticker"]) if trade else None

    def _shadow_sizing(self, strategy: str) -> dict | None:
        """What each E6 sizing mode WOULD have sized this trade at, computed
        from inputs available right here (this strategy's own R-multiple
        history in this same log, and the current open-position count) --
        never applied, purely recorded for the E55 shadow comparison.
        ticker_atr_pct isn't wired into log_trade's call sites, so
        vol_target is genuinely omitted rather than fabricated -- not a
        missing feature, an honest gap (a future wiring task, matching the
        rest of this plan's own recorded gaps).
        """
        from swingbot.core.analytics.metrics import r_multiple as _r_multiple
        from swingbot.core.edge import sizing as edge_sizing

        rs = [r for t in self._all() if t.get("strategy") == strategy
              and (r := _r_multiple(t)) is not None]
        shadow: dict = {}
        kelly_val = None
        if rs:
            wins = [r for r in rs if r > 0]
            losses = [r for r in rs if r <= 0]
            stats = {
                "n": len(rs),
                "win_rate": len(wins) / len(rs),
                "avg_win_r": (sum(wins) / len(wins)) if wins else 0.0,
                "avg_loss_r": (abs(sum(losses) / len(losses)) if losses else 1.0),
            }
            kelly_val = edge_sizing.kelly_risk_pct(stats)
            shadow["kelly"] = kelly_val

        if kelly_val is not None:
            try:
                config_risk = float(account_module.load_account_config().get("risk_pct", 1.0))
            except Exception:
                config_risk = 1.0
            shadow["min_of_all"] = edge_sizing.effective_risk_pct(config_risk, kelly_risk=kelly_val)

        return shadow or None

    def log_trade(self, ticker, strategy, horizon_key, direction, confidence_level,
                  confidence_label, entry, stop_loss, take_profit, target2=None,
                  confidence_score=None, confidence_breakdown=None, target_sources=None,
                  stop_sources=None, target2_sources=None, risk_reward_ratio=None,
                  explanation=None, confirmed_by=None, plan_id=None,
                  badge=None, quality_score=None, source=None,
                  trendline_fit=None, cohort_label=None, cohort_stats=None,
                  risk_features=None, ledger=None, entry_context=None, origin=None,
                  confidence_points=None, confidence_unevaluated=None,
                  gap_sizing=None, risk_notice=None, quote=None) -> str:
        """
        The extra keyword args (confidence_score/breakdown, target/stop
        sources, explanation, confirmed_by) are optional and purely for
        the admin UI's trade-detail page -- they capture the same
        information the Discord alert showed at the moment it fired, so
        clicking a trade later shows exactly what you saw then, not a
        best-effort reconstruction from today's (possibly since-moved)
        levels. Trades logged before this field existed simply won't
        have it; the detail page handles that gracefully.
        `gap_sizing` is the plan's v183 sizing stamp; the share count comes
        from the same `size_for` the alert used.
        `risk_notice` is the alert's v183 squeeze/event snapshot, copied so the
        trade page shows what the alert said.
        """
        # 16 characters, drawn from the full alphanumeric set (0-9, a-z, A-Z
        # -- 62 possible characters per position), not just the first 8 hex
        # characters of a UUID4 (which can only ever be 0-9a-f). With trade
        # volume potentially running many trades a day, a full-alphanumeric
        # 16-char id keeps the collision space enormous (62^16) while still
        # staying short enough to read/type/paste around, unlike a full
        # 36-char UUID string.
        trade_id = "".join(secrets.choice(_TRADE_ID_ALPHABET) for _ in range(16))
        record = {
            "id": trade_id,
            "plan_id": plan_id,     # v2 plan-engine link; None for v1/legacy trades
            "badge": badge,         # "VALIDATED" | "WEAK" | None
            "quality_score": quality_score,
            # v86: the frozen cohort verdict and risk-feature snapshot the
            # plan was stamped with at issuance -- copied here so the
            # closed trade (and later journal.build_entry) carries what the
            # plan was TOLD at issuance, not a regenerated registry lookup.
            "cohort_label": cohort_label,
            "cohort_stats": cohort_stats or {},
            "risk_features": risk_features or {},
            "source": source,       # "strategy" | "confluence" | None
            "ledger": ledger or "main",  # v93: frozen at creation
            "origin": origin,       # v144: None = regular lane; frozen at creation
            "entry_context": entry_context or {},
            "legs": [],             # v2 two-leg realization (Task 63/64/65/66); [] for v1
            "ticker": ticker,
            "strategy": strategy,
            "horizon_key": horizon_key,
            "direction": direction,
            "confidence_level": confidence_level,
            "confidence_label": confidence_label,
            "confidence_score": confidence_score,
            "confidence_breakdown": confidence_breakdown,     # dict: factor -> explanation string, from confidence.py
            # v146 I1: the same factors as numbers, so no reader parses the
            # breakdown text. None on both = this trade carried no score.
            **_confidence_point_fields(confidence_points, confidence_unevaluated),
            "entry": entry,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "target2": target2,     # stretch target beyond take_profit, if a second level was found -- may be None
            "target_sources": target_sources or [],            # independent methods confirming target 1 (EMA/VWAP/Fib/etc.)
            "stop_sources": stop_sources or [],                 # independent methods confirming the stop level
            "target2_sources": target2_sources or [],
            "risk_reward_ratio": risk_reward_ratio,
            "explanation": explanation,                          # the "why this trade" text shown in the original alert
            "confirmed_by": confirmed_by or [],                  # strategy/horizon combos that agreed on this exact plan
            "opened_at": datetime.now(timezone.utc).isoformat(),
            "status": "open",       # open | win | loss
            "closed_at": None,
            "exit_price": None,
            "near_close_alerted": False,  # tracks whether we've already warned this trade is close to SL/TP
            "near_tp_since": None,        # ISO timestamp of when price FIRST reached the near-TP timeout
                                           # threshold and hasn't dropped back below it since -- see
                                           # check_near_tp_timeout(). None while price isn't in that zone.
            "near_tp_snapshots": [],       # [iso_ts, price] pairs used for the near-TP stall check -- see
                                           # check_near_tp_timeout(). Reset whenever near_tp_since resets.
        }

        # The trendline fitted when this plan was created, as absolute
        # (epoch, price) points -- see charts/trendline_fit.py. Set ONLY when
        # there was a line to fit, so the key's absence means "no trendline"
        # and nothing else; a stored null would mean that AND "written before
        # this field existed", which are different facts. Every trade logged
        # before this change simply has no key, and every reader treats it as
        # optional forever.
        if trendline_fit:
            record[TRENDLINE_FIT_KEY] = trendline_fit
        record.update(_quote_field(quote))   # v171 D2: present only when stamped
        record.update(_gap_sizing_field(gap_sizing))   # v183: present only when stamped
        record.update(_risk_notice_field(risk_notice))   # v183: present only when stamped

        # Snapshot position sizing NOW, at the moment the trade is opened --
        # not recomputed later from whatever the account balance happens to
        # be when it closes. Without this, a trade opened when the account
        # was €1,000,000 (sized at €1,000 on a 0.1% account_pct allocation)
        # would settle its P&L using a completely different share count if
        # the balance had since moved. See account.py's docstring for the
        # two sizing modes. `shares` is None (and no P&L is ever settled to
        # the account) if sizing can't be computed at all -- e.g. account
        # balance is 0/unset, or (risk_pct mode) stop distance is zero.
        clock = [time.monotonic()]
        sizing = _paper_sizing(entry, stop_loss, direction, gap_sizing, ticker)
        clock.append(time.monotonic())
        record["shares"] = sizing["shares"] if sizing else None
        record["position_value"] = sizing["position_value"] if sizing else None
        record["sizing_mode"] = sizing["mode"] if sizing else None
        record["realized_pnl_amount"] = None      # filled in on close by _settle_account_balance
        record["account_balance_after"] = None    # filled in on close by _settle_account_balance
        record["shadow_sizing"] = self._shadow_sizing(strategy)
        clock.append(time.monotonic())

        with _LOCK:
            self._db_upsert(record)
        _log_trade_timing(ticker, [*clock, time.monotonic()])
        return trade_id

    def append_leg_by_plan(self, plan_id: str, leg: dict, *, conn=None) -> None:
        """Bank a leg (e.g. TP1 partial) onto the still-open v2 trade this
        plan created. No-op if the plan's trade can't be found (log_trade
        may have failed, or trade_log was wired in after the fill). With
        ``conn`` the leg commits or rolls back with the plan's transition."""
        with _lock_for(conn):
            t = self._open_trade_for_plan(plan_id, conn=conn)
            if t is None:
                return
            append_leg(t, leg)
            self._db_upsert(t, conn=conn)

    def record_plan_fill(self, plan_id: str, fill_price: float, *, conn=None) -> str | None:
        """Move the placeholder trade a stop_entry plan_v2 got at scan-detection
        time (see scan_run.py's log_trade() call, fired while the plan is still
        PENDING and waiting for its trigger) onto its real fill price.

        v267: shares are fixed at issue (spec § 1, § 3): the fill moves `entry`
        and `position_value` only. A placeholder without a positive share count
        is sized from the fill as before. Returns the trade id, or None if no
        placeholder trade exists for this plan (log_trade may have failed,
        or trade_log was wired in after the alert was built) -- PlanManager
        falls back to creating one fresh in that case.

        Deliberately does NOT create a new trade itself: a second log_trade()
        call here is exactly the bug this method replaces -- two trade
        records for one plan_id, of which close_plan_trade() only ever
        finds and closes one, leaving the other open forever.

        With ``conn`` the fill commits or rolls back with the plan's ACTIVE
        transition (v189 D3.1)."""
        with _lock_for(conn):
            t = self._open_trade_for_plan(plan_id, conn=conn)
            if t is None:
                return None
            t["entry"] = fill_price
            if _positive(t.get("shares")):
                t["position_value"] = round(float(t["shares"]) * fill_price, 2)
            else:
                _size_from_fill(t, fill_price)
            self._db_upsert(t, conn=conn)
            return t["id"]

    def discard_plan_placeholder(self, plan_id: str, *, conn=None) -> bool:
        """Remove the still-open placeholder trade a PENDING plan_v2 got at
        scan-detection time (see scan_run.py's log_trade() call), for a plan
        that was cancelled before it ever filled.

        Deletes rather than closes: the placeholder was sized against the
        trigger price for a position that never actually opened, so it has
        no real fill, exit or P&L to record -- marking it "closed" would
        invent a trade that never happened and double up win/loss/expectancy
        stats. Returns False if no open placeholder exists for this plan
        (already handled, or trade_log was wired in after the alert)."""
        with _lock_for(conn):
            t = self._open_trade_for_plan(plan_id, conn=conn)
            if t is None:
                return False
            self._db_delete(t["id"], conn=conn)
        return True

    def close_plan_trade(self, plan_id: str, leg: dict | None, status: str, *, conn=None,
                         close_reason: str | None = None,
                         after_commit: list | None = None) -> dict | None:
        """Final leg + terminal status for a v2 plan's trade. `leg` is the
        real leg dict for a runner close; the caller (PlanManager._on_event,
        which has the TradePlanV2 and so can recompute the r-multiple)
        synthesizes a fraction=1.0 leg for a pre-TP1 loss/scratch that
        closes the ORIGINAL single position -- this method just appends
        whatever it's given so settle_legs always has a leg to work from.

        v189 D3.2: with ``conn`` the close and its balance point join the
        caller's transaction (a failed balance write raises). The journal hook
        and the snapshot refresh are appended to ``after_commit`` when the
        caller passes a list, to run once it has committed
        (``run_after_commit``); with no list they run at once, as before.
        Returns the closed trade, or None when the plan has no open trade."""
        with _lock_for(conn):
            t = self._open_trade_for_plan(plan_id, conn=conn)
            if t is None:
                return None
            _close_onto(t, leg, status, close_reason)
            if conn is None:
                self._settle_account_balance(t)
            else:
                self._settle_account_balance(t, conn=conn)
            _restamp_taken_by(t, plan_id)
            closed_trade = dict(t)
            self._db_upsert(t, conn=conn)
        hooks = [lambda: _after_close(closed_trade), lambda: _refresh_snapshot_safely()]
        if after_commit is None:
            run_after_commit(hooks)
        else:
            after_commit.extend(hooks)
        return closed_trade

    def _settle_account_balance(self, t: dict, *, conn=None) -> None:
        """
        Computes this trade's realized currency P&L -- using the share
        count SNAPSHOTTED at log_trade() time, not today's account
        balance/sizing settings -- and applies it to the account balance
        via account.apply_realized_pnl(), which also appends a
        balance_history entry the admin Performance page charts.

        Mutates `t` in place (realized_pnl_amount, account_balance_after)
        so the trade record itself carries a permanent record of what it
        actually did to the account, alongside its %-based pnl_pct.

        No-op (never touches the account) for:
          - a trade logged before this feature existed / that never got a
            valid `shares` snapshot (e.g. account balance was 0 at open time)
          - a close with no exit price. A manual admin-UI "closed" has none,
            so it realizes nothing. A REVERSED close does carry one (it exits
            at the live price), and settles like any other real exit --
            status alone is not the test, the exit price is.

        Call this BEFORE saving `t` to disk (inside the same lock the
        caller already holds) so realized_pnl_amount/account_balance_after
        land in the same write instead of needing a second save.

        v189 D3.2: with ``conn`` the balance point is written in the caller's
        transaction and a failure RAISES, rolling the whole close back -- a
        close without its balance point is the half-write this replaces.
        Without ``conn`` a failure is logged and swallowed, as before.
        """
        pnl_amount = _realized_amount(t)
        if pnl_amount is None:
            return
        meta = {"trade_id": t.get("id"), "ticker": t.get("ticker"), "status": t.get("status")}
        try:
            updated_cfg = account_module.apply_realized_pnl(pnl_amount, meta, **_with_conn(conn))
        except Exception:
            if conn is not None:
                raise
            # Standalone close: account bookkeeping must never prevent the
            # trade itself from closing. Logged, though: a silent miss here
            # leaves the balance wrong with nothing to say why.
            log.warning(
                "account settlement failed for trade %s", t.get("id"), exc_info=True)
            return
        t["realized_pnl_amount"] = pnl_amount
        t["account_balance_after"] = updated_cfg.get("balance")

    def update_open_trades(self, ticker: str, df, live_price: float | None = None) -> list:
        """
        Check this ticker's open trades against bars since they were opened.
        `df` must be indexed by date with High/Low columns, most recent last.
        `live_price` is the current quote including premarket/aftermarket -- when
        provided it is checked as a "virtual" final bar so intraday SL/TP hits
        (including extended-hours moves not yet in the daily df) are caught
        immediately rather than waiting for the next completed daily bar.
        Returns the list of trades that were newly closed this call.
        """
        # Compute outcomes WITHOUT the lock first (pure pandas work, no writes).
        # Re-acquire it to actually apply the mutations and save, so the
        # status updates are written as one unit.
        #
        # `plan_id`-linked trades are excluded: this loop only ever knows the
        # trade's ORIGINAL stop_loss/take_profit (snapshotted once at
        # log_trade() time and never updated), but a v2 plan-linked trade's
        # real levels move once it fills -- TP1 hit moves the stop to
        # break-even and hands the runner a NEW target (TP2), which this
        # trade record never sees. Left unguarded, the runner's own price
        # (now sitting at/above the stale `take_profit`==TP1) re-triggers
        # `hit_target` on the very next scan and closes the trade record
        # early at essentially the TP1 price again -- before plan_manager's
        # own accurate TP2/trailing-stop check ever runs. That leaves the
        # trade already "won"/closed by the time close_plan_trade() looks
        # for an open trade to attach the real runner leg to, so the actual
        # close is silently dropped. plan_manager.py is the sole authority
        # on when a plan-linked trade closes -- matches the same guard
        # check_near_tp_timeout() already applies below, for the same reason.
        open_trades = [t for t in self._open_trades(ticker) if not t.get("plan_id")]
        if not open_trades:
            return []

        updates = []   # [(trade_id, new_status, exit_price)]
        already_closed_ids: set = set()
        for trade in open_trades:
            opened_at = datetime.fromisoformat(trade["opened_at"])
            bars_since = (
                df[df.index.tz_localize(None) > opened_at.replace(tzinfo=None)]
                if df.index.tz is not None
                else df[df.index > opened_at.replace(tzinfo=None)]
            )

            is_bull = trade["direction"] == "bullish"
            hit = False
            for _, bar in bars_since.iterrows():
                hi, lo, op = float(bar["High"]), float(bar["Low"]), float(bar["Open"])
                if is_bull:
                    hit_stop   = lo <= trade["stop_loss"]
                    hit_target = hi >= trade["take_profit"]
                else:
                    hit_stop   = hi >= trade["stop_loss"]
                    hit_target = lo <= trade["take_profit"]

                if hit_stop:
                    # Same gap-fill convention as plan_manager.gap_stop_fill /
                    # gap_target_fill (Task 67) -- kept independent here since
                    # this loop's shape (trade dicts, not TradePlanV2) predates
                    # the v2 plan manager.
                    #
                    # Realistic fill, not always the nominal stop price: if
                    # this bar GAPPED past the stop before ever trading at it
                    # (e.g. opened well below an overnight stop on a bullish
                    # trade), the real fill is that worse open price, not the
                    # stop level itself -- a stop order can't fill better
                    # than the first price actually available. Only when the
                    # bar merely traded DOWN (or up, for a short) to the stop
                    # intrabar, without gapping past it at the open, does it
                    # fill at the stop exactly. Previously this always used
                    # the exact stop_loss/take_profit price no matter what,
                    # which is why every single loss showed an identical,
                    # suspiciously-perfect -1.00 R-multiple regardless of
                    # what the market actually did -- real losses (and wins)
                    # should vary with real gap/slippage the same way a live
                    # broker fill would.
                    fill = min(op, trade["stop_loss"]) if is_bull else max(op, trade["stop_loss"])
                    updates.append((trade["id"], "loss", fill))
                    already_closed_ids.add(trade["id"])
                    hit = True
                    break
                elif hit_target:
                    fill = max(op, trade["take_profit"]) if is_bull else min(op, trade["take_profit"])
                    updates.append((trade["id"], "win", fill))
                    already_closed_ids.add(trade["id"])
                    hit = True
                    break

            # Check live price (premarket/aftermarket) if the bar scan didn't
            # already close this trade and we have a live quote to work with.
            # Uses the actual observed live_price as the fill (not the
            # nominal stop/target level) for the same reason as above -- it's
            # a real price we actually saw, not a theoretical perfect fill.
            if not hit and live_price and live_price > 0 and trade["id"] not in already_closed_ids:
                if is_bull:
                    if live_price <= trade["stop_loss"]:
                        updates.append((trade["id"], "loss", live_price))
                    elif live_price >= trade["take_profit"]:
                        updates.append((trade["id"], "win", live_price))
                else:
                    if live_price >= trade["stop_loss"]:
                        updates.append((trade["id"], "loss", live_price))
                    elif live_price <= trade["take_profit"]:
                        updates.append((trade["id"], "win", live_price))

        if not updates:
            return []

        # Apply mutations and persist under the lock so concurrent writers
        # cannot interleave between the dict mutation and the upsert.
        newly_closed = []
        closed_at = datetime.now(timezone.utc).isoformat()
        with _LOCK:
            id_to_trade = {t["id"]: t for t in self._all()}
            for trade_id, new_status, exit_price in updates:
                t = id_to_trade.get(trade_id)
                if t is None or t["status"] != "open":
                    continue   # already closed by a parallel call
                t["status"] = new_status
                t["exit_price"] = exit_price
                t["closed_at"] = closed_at
                self._settle_account_balance(t)
                newly_closed.append(t)
            if newly_closed:
                self._persist_changed(newly_closed)
        for t in newly_closed:
            _after_close(t)
        if newly_closed:
            _refresh_snapshot_safely()
        return newly_closed

    def get_stats(self, confidence_level: int = None, trades: list | None = None,
                  *, expand: bool = True, ledger: str | None = "main") -> dict:
        """
        `ledger` defaults to "main" (v93 ledger-separation rule). `open_count()`
        and with it every "N open trades" text rely on this default rather than
        passing `ledger="main"` explicitly -- changing this default would
        silently reintroduce main+weak pooling at those call sites.

        `trades`, if given, overrides the base trade set the stats are
        computed over (e.g. the dashboard's "Today" mode passing in just
        today's opened/closed trades instead of the whole history). Defaults
        to every trade on record, same as before this parameter existed.

        `expand` (v79) decides whether a scaled-out position counts as its
        own legs or as one blended outcome. The default -- each realized leg
        is its own win/loss -- is what every REPORTING surface wants: that is
        what actually happened. `expand=False` restores the pre-v79 one
        outcome per position, and exists for exactly one consumer:
        `analyze.py`'s `track_record`, feeding `score_confidence`'s
        expectancy factor. That formula pays every counted win the scenario's
        full reward:risk, and a TP1 leg banks roughly 1R -- so counting legs
        there would overstate the empirical edge and silently re-tier live
        alerts. Anything that only DISPLAYS or ranks results should keep the
        default.
        """
        base = self._all() if trades is None else trades
        from swingbot.core.tracking import ledger as _ledger
        if ledger == _ledger.MAIN:
            base = [trade for trade in base if _ledger.is_main(trade)]
        elif ledger == _ledger.WEAK:
            base = [trade for trade in base if _ledger.is_weak(trade)]
        trades = base if confidence_level is None else [
            t for t in base if t["confidence_level"] == confidence_level
        ]
        if expand:
            trades = [row for t in trades for row in expand_trade_legs(t)]
        # "closed" = manually closed from admin UI (no SL/TP hit recorded).
        # It counts toward the total/win-rate denominator. Its own status is
        # neither win nor loss, so a manual close with NO legs contributes no
        # win and no loss -- but once expanded (the default), a scaled-out
        # manual close's realized legs DO each count as a win or a loss, on
        # the sign of their own r, like any other leg.
        closed = [t for t in trades if t["status"] in ("win", "loss", "closed")]
        wins = [t for t in closed if t["status"] == "win"]
        open_trades = [t for t in trades if t["status"] == "open"]

        win_rate = (len(wins) / len(closed) * 100) if closed else None
        return {
            "total": len(trades),
            "open": len(open_trades),
            "closed": len(closed),
            "wins": len(wins),
            "losses": len(closed) - len(wins),
            "win_rate": win_rate,
        }

    def get_stats_by_confidence(self) -> dict:
        return {level: self.get_stats(level) for level in range(1, 6)}

    def weak_summary(self) -> dict:
        """Return the weak ledger's separate, never-summed performance block."""
        from swingbot.core.analytics import metrics as m
        from swingbot.core.tracking import ledger as _ledger
        closed = [trade for trade in self._all()
                  if _ledger.is_weak(trade) and trade.get("status") in ("win", "loss", "closed")]
        wins = [trade for trade in closed if trade["status"] == "win"]
        losses = [trade for trade in closed if trade["status"] == "loss"]
        return {"n": len(closed), "wins": len(wins), "losses": len(losses),
                "win_rate": len(wins) / len(closed) * 100 if closed else None,
                "expectancy_r": m.expectancy_r(closed) if closed else None,
                "total_pnl": round(sum(float(t.get("realized_pnl_amount") or 0.0) for t in closed), 2)}

    def get_extended_stats(self, confidence_level: int = None, trades: list | None = None,
                           *, expand: bool = True) -> dict:
        """
        Additional performance metrics beyond get_stats()'s win/loss counts,
        for the admin dashboard's stat cards:

          - expectancy_r: average realized R-multiple across individual trade
            legs that actually hit their stop or target (status win/loss) -- R =
            (exit - entry) / (entry - stop_loss), sign-adjusted for direction.
            For scaled-out (multi-leg) trades, each leg is counted separately.
            A single number summarizing the whole track record's edge per
            realized outcome. None if there are no win/loss outcomes yet.
          - payoff_ratio: mean winning R over the magnitude of mean losing R,
            across this SAME expectancy_r r_multiples list -- v85 D9. None
            without at least one win and one loss.
          - avg_holding_days: average calendar days between opened_at and
            closed_at across every closed POSITION (one value per original trade,
            not per leg). Computed before leg expansion to keep position-accurate.
          - avg_open_confidence: average confidence_level (1-5) across
            currently OPEN trades -- a quick read on how strong the setups
            sitting in the book right now are, independent of past results.

        Manually-closed trades (status == "closed", no stop/target hit)
        count toward avg_holding_days but not expectancy_r -- there's no
        real R to compute without a stop or target actually being reached.

        `expand` mirrors `get_stats`'s: the default counts each realized leg
        as its own R, `expand=False` restores the pre-v79 single blended R
        per position. See `get_stats` for who is allowed to pass False.
        """
        base = self._all() if trades is None else trades
        trades = base if confidence_level is None else [
            t for t in base if t["confidence_level"] == confidence_level
        ]

        # Compute holding_days from PRE-expansion trades (one value per original position)
        # before expanding legs, so scaled-out trades don't double-count their duration.
        holding_days = []
        for t in trades:
            if t["status"] not in ("win", "loss", "closed"):
                continue
            if not t.get("closed_at") or not t.get("opened_at"):
                continue
            try:
                opened = datetime.fromisoformat(t["opened_at"])
                closed_dt = datetime.fromisoformat(t["closed_at"])
                holding_days.append((closed_dt - opened).total_seconds() / 86400.0)
            except (ValueError, TypeError):
                continue

        # Expand legs for r_multiples and open-trade confidence (each leg is its own outcome)
        if expand:
            trades = [row for t in trades for row in expand_trade_legs(t)]
        closed = [t for t in trades if t["status"] in ("win", "loss", "closed")]
        open_trades = [t for t in trades if t["status"] == "open"]

        r_multiples = [
            r for t in closed if t["status"] in ("win", "loss")
            if (r := closed_r_multiple(t)) is not None
        ]

        open_confidences = [
            t["confidence_level"] for t in open_trades if t.get("confidence_level") is not None
        ]

        # Deferred import: swingbot.core.analytics's __init__ pulls in
        # aggregate.py, which imports primary_strategy_label back from this
        # module -- a module-level import here is a circular import.
        from swingbot.core.analytics.metrics import payoff_ratio_from_rs

        return {
            "expectancy_r": (sum(r_multiples) / len(r_multiples)) if r_multiples else None,
            "r_multiples_count": len(r_multiples),
            # The SAME r_multiples list expectancy_r is averaged from, so win
            # rate and payoff ratio genuinely decompose expectancy rather than
            # describing two different populations -- v85 D9.
            "payoff_ratio": payoff_ratio_from_rs(r_multiples),
            "avg_holding_days": (sum(holding_days) / len(holding_days)) if holding_days else None,
            "avg_open_confidence": (sum(open_confidences) / len(open_confidences)) if open_confidences else None,
        }

    def get_trades(self, status: str = None, ticker: str = None, limit: int | None = 20,
                    sort_by: str = "opened_at", ledger: str | None = None) -> list:
        """
        Filtered list of trade records. `sort_by`:
          - "opened_at" (default): most-recent-first.
          - "confidence": highest confidence LEVEL first, ties broken by
            highest confidence SCORE (0-100) -- i.e. within the same
            level (e.g. two Lv4 trades), the one with the stronger
            underlying score sorts first, not just whichever is newer.
            Trades missing a confidence_score (older records predating
            that field) sort after ones that have it, at the same level.
        `limit=None` returns every matching trade (used for pagination,
        where the caller slices pages out of the full sorted list).

        Always reads the trades table, so it reflects changes made by the
        admin UI (or any other process).
        """
        trades = self._listing_base(status)
        from swingbot.core.tracking import ledger as _ledger
        if ledger == _ledger.MAIN:
            trades = [trade for trade in trades if _ledger.is_main(trade)]
        elif ledger == _ledger.WEAK:
            trades = [trade for trade in trades if _ledger.is_weak(trade)]
        if status and status != "all":
            trades = [t for t in trades if t["status"] == status]
        if ticker:
            trades = [t for t in trades if t["ticker"] == ticker.upper()]

        if sort_by == "confidence":
            trades.sort(key=lambda t: (t.get("confidence_level") or 0, t.get("confidence_score") or 0), reverse=True)
        else:
            trades.sort(key=lambda t: t["opened_at"], reverse=True)

        return trades[:limit] if limit is not None else trades

    def get_trade_by_id(self, trade_id: str) -> dict | None:
        return next((t for t in self._all() if t["id"] == trade_id), None)

    def trade_for_plan(self, plan_id: str) -> dict | None:
        """The paper trade linked to ``plan_id``, in ANY status (v170 A1).

        append_leg_by_plan and close_plan_trade match only open trades; the
        execution feed's lifecycle money and the P&L-now button also need a
        closed one. A thin wrapper over the repository's own any-status
        lookup (limit 1, unordered): legacy data holding two records for one
        plan id returns either of them."""
        if not plan_id:
            return None
        from swingbot.core.db.repositories.trades import trades_repo
        row = trades_repo().by_plan_id(plan_id)
        return _json_record(row) if row else None

    def open_trade_for_ticker(self, ticker: str, origin: str | None = None) -> dict | None:
        """The open trade on this ticker, if there is one.

        The bot holds at most ONE open trade per ticker. This is deliberately
        blind to strategy, horizon, entry price and direction -- unlike
        has_open_trade()/has_similar_open_trade() below, which are scoped to a
        matching direction and near-identical levels and therefore let a
        second position through whenever a different strategy, a different
        horizon, or a far enough entry produced it (and never blocked an
        opposite-direction trade at all, so one ticker could carry a long and
        a short simultaneously).

        A same-direction trade is only possible again once this one closes; an
        opposite-direction one only via the reversal path (core/reversal.py),
        which closes this trade first.

        v144: scoped to one lane. `origin` None (the default, every pre-v144
        caller) sees only regular trades, so an outlook trade never blocks or
        reverses a regular one; the outlook run passes "next_session".
        """
        if ticker is None:      # `_open_trades(None)` means every ticker
            return None
        return next((t for t in self._open_trades(ticker) if t.get("origin") == origin), None)

    def close_trade_reversed(self, trade_id: str, exit_price: float) -> dict | None:
        """Close an open trade early because the opposite setup has taken over.

        Modelled on check_near_tp_timeout()'s early close, NOT on
        close_trade_manual(): that one records no exit_price and never settles
        the account balance, which would leave P&L and R blank in Trade
        History and hide the whole point of cutting the loss sooner.

        Lands as status "closed" with close_reason "reversed", so it counts as
        a scratch rather than a win or a loss -- win rate is computed over
        wins+losses only, and a reversal is neither. The reason keeps them
        filterable.

        A plan-linked (v2) trade is realized the way close_trade_manual
        realizes one: any runner remainder left after TP1 becomes its own leg
        at `exit_price`, so settle_legs prices the whole position.

        v189 A1/D3: one transaction on the bot's lock timeout, lock order plan
        -> trade -> account. A trade whose plan is still PENDING under its row
        lock is a never-filled placeholder, not a position: the plan is
        cancelled, the placeholder discarded, no P&L booked, and None is
        returned. Otherwise the trade closes, its balance point and its plan's
        CLOSED transition commit together, and the journal and snapshot hooks
        run after commit.

        Returns the closed record, or None if the trade was not open (a
        parallel tick may have closed it first) or was a placeholder.
        """
        from swingbot.core.db.engine import BOT_LOCK_TIMEOUT_MS, transaction
        from swingbot.core.tracking import plan_links
        found = self._open_trade_by_id(trade_id)
        plan_id = found.get("plan_id") if found else None
        with transaction(lock_timeout_ms=BOT_LOCK_TIMEOUT_MS) as tx:
            if plan_id and plan_links.cancel_unfilled_in(plan_id, "reversed", conn=tx):
                return None
            closed = self._reverse_open_trade(trade_id, exit_price, conn=tx)
            if closed is not None and plan_id:
                _close_linked_plan_safely(plan_id, reason="reversed", conn=tx)
        if closed is not None:
            run_after_commit([lambda: _after_close(closed), lambda: _refresh_snapshot_safely()])
        return closed

    def _reverse_open_trade(self, trade_id: str, exit_price: float, *, conn) -> dict | None:
        """The reversal close of one open trade inside `conn`'s transaction:
        the runner remainder as a leg, `closed`/`reversed`, and its balance
        point (a failed balance write raises). None when it is not open."""
        t = self._open_trade_by_id(trade_id, conn=conn)
        if t is None:
            return None
        _apply_exit_price(t, exit_price, reason="reversed")
        t["status"] = "closed"
        t["closed_at"] = datetime.now(timezone.utc).isoformat()
        t["close_reason"] = "reversed"
        self._settle_account_balance(t, conn=conn)
        closed = dict(t)
        self._db_upsert(t, conn=conn)
        return closed

    def has_open_trade(self, ticker: str, strategy: str, horizon_key: str, direction: str) -> bool:
        """True if this exact setup is already being tracked as an open trade --
        used to avoid logging duplicate positions when a snapshot scan re-surfaces
        a still-active signal that was already recommended."""
        return any(
            t["ticker"] == ticker and t["strategy"] == strategy and t["horizon_key"] == horizon_key
            and t["direction"] == direction and t["status"] == "open"
            for t in self._all()
        )

    def has_similar_open_trade(self, ticker: str, direction: str, entry: float, stop_loss: float,
                                take_profit: float, tol_pct: float) -> bool:
        """
        True if ANY currently open trade on this ticker+direction -- regardless
        of strategy or horizon -- has entry/stop/target all within `tol_pct`
        of the candidate values (config.DEDUP_TOLERANCE_PCT, same tolerance
        dedup_scan_items()/_plans_similar() use to merge multiple scenarios
        found in a single scan into one alert).

        has_open_trade() above only catches an EXACT (strategy, horizon_key)
        repeat -- running !check repeatedly could still log a fresh "new"
        trade every time for what's really the same real-world setup, just
        surfaced under a different horizon (e.g. 3m/5m/7m/9m all finding
        essentially the same support/resistance levels on the same ticker),
        since each horizon_key is a distinct key to has_open_trade(). This
        checks the ACTUAL price levels instead of the strategy/horizon label,
        so a near-identical plan is caught as a duplicate no matter which
        strategy/horizon combo produced it -- respecting the "Dedup tolerance
        %" setting the same way a single scan's own internal dedup already
        does, just extended across separate !check invocations over time.
        """

        def _close(a, b):
            ref = max(abs(a), abs(b))
            if ref == 0:
                return True
            return abs(a - b) / ref * 100 <= tol_pct

        return any(
            t["ticker"] == ticker and t["direction"] == direction and t["status"] == "open"
            and _close(t["entry"], entry) and _close(t["stop_loss"], stop_loss)
            and _close(t["take_profit"], take_profit)
            for t in self._all()
        )

    def mark_near_close(self, trade_id: str, alerted: bool):
        """Sets/clears the near_close_alerted flag so we warn once per approach,
        not every single check while price lingers near the level."""
        with _LOCK:
            for t in self._all():
                if t["id"] == trade_id:
                    t["near_close_alerted"] = alerted
                    self._db_upsert(t)
                    return

    def mark_taken(self, plan_id: str, user_ids: list[int]) -> bool:
        """v152 D2: copy the plan's Following followers onto its open trade
        as `taken_by` (sorted, unique -- the whole set, so a repeated press
        converges). A JSONB patch of that one key, never a read-modify-write
        of the row. False when the plan has no open trade."""
        from swingbot.core.db.repositories.trades import trades_repo
        taken = sorted({int(user_id) for user_id in user_ids})
        with _LOCK:
            repo = trades_repo()
            row = next((r for r in repo.open_trades() if r.get("plan_id") == plan_id), None)
            if row is None:
                return False
            repo.patch(row["trade_id"], {"taken_by": taken})
        return True

    def store_trendline_fit(self, trade_id: str, fit: dict) -> bool:
        """Write a backfilled trendline fit onto an existing trade.

        For trades logged before the fit was stored at creation
        (scanning/engine.py). Returns False and writes nothing if the trade
        already HAS a fit: re-fitting an old trade on every read would move
        its line between two viewings of the same chart, and the stored line
        is the one its PNG was drawn from.

        Locked like every other mutator here -- the bot's scan loop writes
        the same trades table from a different process.
        """
        if not fit:
            return False
        with _LOCK:
            for t in self._all():
                if t["id"] == trade_id:
                    if t.get("trendline_fit"):
                        return False
                    t["trendline_fit"] = fit
                    self._db_upsert(t)
                    return True
        return False

    def close_trade_manual_in_transaction(self, trade_id: str, reason: str, *, exit_price,
                                          closed_at: str, transition_id: str,
                                          conn) -> dict | None:
        """v197: close a trade inside the caller's transaction and return the
        closed record, or None when the trade is missing or not open.

        The caller owns the advisory lock, the commit and the post-commit
        effects (`after_manual_close_commit`). Every read and write goes
        through `conn`: the trade row is locked (`SELECT ... FOR UPDATE`),
        the balance point is written in the same transaction and a
        settlement failure raises. No process-local `_LOCK`, no price fetch
        (a missing `exit_price` settles nothing), no journal/snapshot hook.
        The leg and label rules are `close_trade_manual`'s own; `closed_at`
        and `transition_id` are the caller's, so the record carries the
        transition that closed it."""
        if conn is None:
            raise ValueError("caller_connection_required")
        trade = self._open_trade_by_id(trade_id, conn=conn)
        if trade is None:
            return None
        _close_manually_onto(trade, exit_price, reason)
        trade.update(closed_at=closed_at, manual_transition_id=transition_id)
        self._settle_account_balance(trade, conn=conn)
        self._db_upsert(trade, conn=conn)
        return dict(trade)

    def after_manual_close_commit(self, trade: dict) -> None:
        """v197: the derived effects of a transactional manual close (journal,
        snapshot), run by the caller only after its commit succeeded."""
        _after_close(trade)
        _refresh_snapshot_safely()

    def close_trade_manual(self, trade_id: str, reason: str = "manual", *,
                           exit_price: float | None = None, conn=None,
                           after_commit: list | None = None) -> bool:
        """
        Marks an open trade as closed, fetching the live market price to
        stand in as its exit (used by the admin UI's "Close" button -- a
        human override of TIMING, not of price: the position really did
        exit at whatever the market was doing at that moment, so it
        settles like any other close -- account balance, pnl_pct,
        r_multiple -- rather than leaving all three permanently null. A
        PARTIAL trade's still-open remainder (whatever `legs` hasn't
        already banked) is realized as one more leg at that price, on top
        of TP1. Falls back to the old no-exit-price close if the price
        fetch fails or the ticker has no live quote -- a network hiccup
        must never block the close itself.

        `exit_price` (v173): the live quote the caller already fetched for
        the plan's override stamp. Given, it is the settlement price and no
        second fetch happens, so the stamp and the trade carry one price.
        None keeps the fetch above.

        v189 D2: a close that leaves two or more realized legs is labelled by
        the sign of its net R (`metrics.net_outcome`); one leg or none stays
        `closed`, as before.

        Concurrency (v189 D3.3). Standalone (no `conn`), the read-modify-write
        runs under the process-local `_LOCK`, the price fetch outside it --
        that guards this process only. Cross-process protection comes from
        the database: with `conn` the trade row is locked (`SELECT ... FOR
        UPDATE`) inside the caller's transaction, which has already locked
        the plan row, so a bot close of the same position waits or is
        refused. With `conn` nothing is fetched (no network inside a row
        lock), the balance point is written in the same transaction (a
        failure raises and rolls the close back), and the journal / snapshot
        hooks go to `after_commit` when given.
        Returns True if a matching OPEN trade was found and closed.
        """
        price = exit_price if conn is not None else self._manual_close_price(trade_id, exit_price)
        with _lock_for(conn):
            t = self._open_trade_by_id(trade_id, conn=conn)
            if t is None:
                return False
            _close_manually_onto(t, price, reason)
            if conn is None:
                self._settle_account_balance(t)
            else:
                self._settle_account_balance(t, conn=conn)
            closed_trade = dict(t)
            self._db_upsert(t, conn=conn)
        hooks = [lambda: _after_close(closed_trade), lambda: _refresh_snapshot_safely()]
        if after_commit is None:
            run_after_commit(hooks)
        else:
            after_commit.extend(hooks)
        return True

    def backfill_exit_price(self, trade_id: str, price: float) -> bool:
        """One-time repair for a trade that closed with no exit price on
        record -- the old close_trade_manual() left every manual admin
        close this way. Fills in exit_price (and, for a trade that already
        banked a TP1 leg, one more leg for whatever fraction was still
        open) and re-settles the account balance from a price recovered
        after the fact, e.g. the historical close on the day it closed --
        see scripts/ops/backfill_manual_close_price.py.

        Never overwrites a real settlement: no-ops if the trade is still
        open, or already has an exit_price, so this can only fill a gap,
        not second-guess a real close. Does not touch status/closed_at --
        those are already correct; only the pricing was ever missing.
        """
        with _LOCK:
            for t in self._all():
                if t["id"] == trade_id:
                    if t["status"] == "open" or t.get("exit_price") is not None:
                        return False
                    _apply_exit_price(t, price, reason="manual")
                    self._settle_account_balance(t)
                    self._db_upsert(t)
                    return True
        return False

    def delete_trade(self, trade_id: str) -> "DeleteResult":
        """Remove one trade record by id, any status. v189 A7: its linked plan
        ends in the same transaction -- PENDING cancels, ACTIVE/PARTIAL close
        with no P&L -- with its feed / follow notice queued. Falsy when nothing
        was deleted. LockTimeout propagates and nothing changes."""
        from swingbot.core.db.engine import ADMIN_LOCK_TIMEOUT_MS, transaction
        from swingbot.core.db.repositories.trades import trades_repo
        from swingbot.core.tracking.plan_links import DeleteResult
        trade = next((t for t in self._all() if t["id"] == trade_id), None)
        if trade is None:
            return DeleteResult(0)
        with transaction(lock_timeout_ms=ADMIN_LOCK_TIMEOUT_MS) as tx:
            ended = _end_plan_for_delete(trade, conn=tx)
            removed = int(trades_repo().delete(trade_id, conn=tx))
        return DeleteResult(removed, (ended,) if ended else ())

    def clear_history(self, *, force: bool = False) -> int:
        """v189 A6: the archived full reset (`account_reset.reset_closed_history`);
        returns how many closed trades it removed. Raises ResetRefused while the
        kill switch is tripped unless forced, ArchiveFailed when the archive
        cannot be written (then nothing is deleted). No `_LOCK`: the reset
        serialises on a Postgres table lock."""
        from swingbot.core.tracking import account_reset   # lazy: it imports this module
        return account_reset.reset_closed_history(force=force).removed_trades

    def clear_open(self) -> "DeleteResult":
        """Delete every open trade this call reads, leaving closed history
        untouched, and end each one's linked plan in the same transaction
        (v189 A7). Plan rows lock in plan_id order, each trade row after its
        plan; a trade closed meanwhile is kept. LockTimeout propagates and
        nothing changes."""
        from swingbot.core.db.engine import ADMIN_LOCK_TIMEOUT_MS, transaction
        from swingbot.core.tracking.plan_links import DeleteResult
        doomed = sorted((t for t in self._all() if t["status"] == "open"), key=_plan_lock_order)
        if not doomed:
            return DeleteResult(0)
        with transaction(lock_timeout_ms=ADMIN_LOCK_TIMEOUT_MS) as tx:
            outcomes = [self._delete_open_with_plan(t, conn=tx) for t in doomed]
        return DeleteResult(sum(removed for removed, _ in outcomes),
                            tuple(ended for _, ended in outcomes if ended))

    def _delete_open_with_plan(self, trade: dict, *, conn) -> tuple:
        """(rows removed, EndedPlan | None) for one open trade inside `conn`:
        the plan first, then the trade row under its lock, deleted only if
        it is still open."""
        from swingbot.core.db.repositories.trades import trades_repo
        ended = _end_plan_for_delete(trade, conn=conn)
        if self._open_trade_by_id(trade["id"], conn=conn) is None:
            return 0, ended
        return int(trades_repo().delete(trade["id"], conn=conn)), ended

    def clear_all(self) -> int:
        """Delete every trade record. Returns how many were removed."""
        with _LOCK:
            return self._db_delete_rows(None)

    def close_if_live_price_hit(self, ticker: str, live_price: float) -> list:
        """
        Fast SL/TP check using only a live price quote -- no DataFrame needed.
        Called by the trade_monitor background task (60s interval) to catch
        hits immediately between full scan cycles.
        Returns the list of newly-closed trade records (already saved to disk).
        """
        # `plan_id`-linked trades are excluded for the same reason
        # update_open_trades (see its filter) and check_near_tp_timeout skip
        # them: a v2 trade record's take_profit/stop_loss are frozen at
        # log_trade time and never updated after TP1, so run_manager_tick is
        # the ONLY path that may close them. Closing one here booked the FULL
        # position at TP1 and cleared `legs`, after which the tp1_partial
        # event and the eventual close_plan_trade both found no open trade and
        # silently did nothing -- the entire scale-out mechanism never reached
        # the trades table or the account for any plan-linked trade.
        open_trades = [t for t in self._open_trades(ticker) if not t.get("plan_id")]
        if not open_trades:
            return []

        updates = []
        for trade in open_trades:
            is_bull = trade["direction"] == "bullish"
            # Fill at the price actually observed, never the nominal
            # stop/target level -- same convention as update_open_trades.
            # Recording the nominal level re-introduced a fake exactly -1.00 R
            # on every gap, and since this runs every 60s while a scan takes
            # minutes it won that race on essentially every non-plan trade,
            # truncating real losses at the stop and inflating expectancy.
            if is_bull:
                if live_price <= trade["stop_loss"]:
                    updates.append((trade["id"], "loss", live_price))
                elif live_price >= trade["take_profit"]:
                    updates.append((trade["id"], "win", live_price))
            else:
                if live_price >= trade["stop_loss"]:
                    updates.append((trade["id"], "loss", live_price))
                elif live_price <= trade["take_profit"]:
                    updates.append((trade["id"], "win", live_price))

        if not updates:
            return []

        newly_closed = []
        changed = []
        closed_at = datetime.now(timezone.utc).isoformat()
        with _LOCK:
            id_map = {t["id"]: t for t in self._all()}
            for trade_id, new_status, exit_price in updates:
                t = id_map.get(trade_id)
                if t is None or t["status"] != "open":
                    continue
                t["status"] = new_status
                t["exit_price"] = exit_price
                t["closed_at"] = closed_at
                t["close_reason"] = "auto (price monitor)"
                self._settle_account_balance(t)
                newly_closed.append(dict(t))
                changed.append(t)
            if newly_closed:
                self._persist_changed(changed)
        for t in newly_closed:
            _after_close(t)
        if newly_closed:
            _refresh_snapshot_safely()
        return newly_closed

    def check_near_tp_timeout(self, ticker: str, live_price: float) -> list:
        """
        Closes an open trade early, locking in the profit already made, if
        price has gotten most of the way to the target and then gone
        sideways there instead of actually tapping it -- see
        config.NEAR_TP_TIMEOUT_ENABLED / _THRESHOLD_PCT / _MINUTES, plus
        the faster "stall" exit below (_STALL_CHECK_MINUTES / _STALL_MAX_
        FLUCTUATION_PCT).

        Called by the trade_monitor background task (60s interval) on
        whatever's still open AFTER close_if_live_price_hit's exact SL/TP
        check has already run for this tick -- a trade that just hit its
        real target or stop this same call is already closed by the time
        this runs and won't show up in the `open_trades` query below.

        Progress toward the target is measured as a % of the entry ->
        target-1 distance (mirrored for a short: falling price is
        progress). Reaching config.NEAR_TP_TIMEOUT_THRESHOLD_PCT starts a
        per-trade clock (persisted as "near_tp_since" so it survives a
        bot restart between checks); dropping back below the threshold
        resets it to None rather than accumulating partial credit across
        separate approaches.

        Two ways the trade can then close early, at the current live
        price, marked a win:
          1. "timeout" -- price has stayed AT OR ABOVE the threshold
             continuously for config.NEAR_TP_TIMEOUT_MINUTES.
          2. "stall" -- a faster check: once price has been in the near-TP
             zone for at least config.NEAR_TP_STALL_CHECK_MINUTES (which
             must be shorter than the full timeout), if price hasn't moved
             by more than config.NEAR_TP_STALL_MAX_FLUCTUATION_PCT (as a %
             of entry) over that trailing window, it's basically gone flat
             right at the target -- no reason to keep waiting out the full
             timeout, so it closes now. Price snapshots for this check are
             persisted as "near_tp_snapshots" (list of [iso_ts, price]) and
             reset whenever the clock resets.

        Returns the list of newly-closed trade records (already saved to
        disk), same shape as close_if_live_price_hit.
        """
        if not config.NEAR_TP_TIMEOUT_ENABLED:
            return []

        open_trades = self._open_trades(ticker)
        if not open_trades:
            return []

        now = datetime.now(timezone.utc)
        threshold = config.NEAR_TP_TIMEOUT_THRESHOLD_PCT / 100.0
        base_timeout = config.NEAR_TP_TIMEOUT_MINUTES
        base_stall_minutes = getattr(config, "NEAR_TP_STALL_CHECK_MINUTES", 0) or 0
        stall_max_fluct = (getattr(config, "NEAR_TP_STALL_MAX_FLUCTUATION_PCT", 0) or 0) / 100.0

        def _parse_ts(iso_ts):
            ts = datetime.fromisoformat(iso_ts)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return ts

        # (trade_id, action, reason, snapshots) where action is "start" (set
        # the clock to now), "reset" (clear it), "snapshot" (update the
        # trailing price-history list), or "close" (timeout or stall).
        actions = []
        for trade in open_trades:
            if trade.get("plan_id"):
                # v2 manager-owned trade: the runner/trail (plan_manager)
                # owns the "stalled near target" decision now -- double
                # management would close the runner out from under it.
                continue
            entry = trade.get("entry")
            target = trade.get("take_profit")
            if not entry or not target or entry == target:
                continue   # malformed record -- nothing sane to measure progress against

            # NEAR_TP_TIMEOUT_MINUTES/NEAR_TP_STALL_CHECK_MINUTES are tuned
            # for the SHORTEST horizon (2w, max_holding_days=14) -- applying
            # that same few-minutes clock to a 9-month swing trade meant to
            # take up to 270 days to play out was closing multi-month theses
            # within minutes of merely nudging 80% toward target, which is
            # exactly why trades meant to run for weeks/months were actually
            # closing within hours. Scale both windows up proportionally to
            # how much longer this trade's own horizon is meant to run than
            # the 2-week baseline, so a longer-horizon trade gets proportionally
            # longer to actually reach its target (or genuinely stall there)
            # before being force-closed early.
            horizon_days = _HORIZONS.get(trade.get("horizon_key"), {}).get(
                "max_holding_days", _NEAR_TP_BASELINE_HORIZON_DAYS
            )
            scale = max(1.0, horizon_days / _NEAR_TP_BASELINE_HORIZON_DAYS)
            timeout = base_timeout * scale
            stall_minutes = base_stall_minutes * scale
            # Stall window must be strictly shorter than the full timeout, or it's
            # meaningless as an "early" check -- clamp defensively in case of a
            # misconfigured .env rather than trusting the raw value.
            if stall_minutes >= timeout:
                stall_minutes = 0

            is_bull = trade["direction"] == "bullish"
            reward = (target - entry) if is_bull else (entry - target)
            if reward <= 0:
                continue   # target isn't actually beyond entry in the trade's own direction
            progress = ((live_price - entry) if is_bull else (entry - live_price)) / reward

            near_tp_since = trade.get("near_tp_since")
            if progress >= threshold:
                if near_tp_since is None:
                    actions.append((trade["id"], "start", None, None))
                    continue

                started = _parse_ts(near_tp_since)
                elapsed_minutes = (now - started).total_seconds() / 60.0
                if elapsed_minutes >= timeout:
                    actions.append((trade["id"], "close", "timeout", None))
                    continue

                if stall_minutes <= 0:
                    continue  # stall check disabled/misconfigured -- only the full timeout applies

                snapshots = list(trade.get("near_tp_snapshots") or [])
                snapshots.append([now.isoformat(), live_price])
                cutoff = now - timedelta(minutes=stall_minutes)
                trimmed = [[iso_ts, px] for iso_ts, px in snapshots if _parse_ts(iso_ts) >= cutoff]

                # Only judge "stalled" once we actually have a full stall
                # window's worth of history -- i.e. the oldest snapshot we
                # kept is at (or older than) the cutoff, not just the first
                # reading since the clock started.
                have_full_window = elapsed_minutes >= stall_minutes and trimmed and _parse_ts(trimmed[0][0]) <= cutoff + timedelta(seconds=61)
                if have_full_window:
                    prices_in_window = [px for _, px in trimmed]
                    fluct_pct = (max(prices_in_window) - min(prices_in_window)) / entry
                    if fluct_pct <= stall_max_fluct:
                        actions.append((trade["id"], "close", "stall", None))
                        continue

                actions.append((trade["id"], "snapshot", None, trimmed))
            elif near_tp_since is not None:
                actions.append((trade["id"], "reset", None, None))

        if not actions:
            return []

        newly_closed = []
        changed = []
        now_iso = now.isoformat()
        with _LOCK:
            id_map = {t["id"]: t for t in self._all()}
            for trade_id, action, reason, snapshots in actions:
                t = id_map.get(trade_id)
                if t is None or t["status"] != "open":
                    continue   # already closed by a parallel call this tick
                changed.append(t)
                if action == "start":
                    t["near_tp_since"] = now_iso
                    t["near_tp_snapshots"] = [[now_iso, live_price]]
                elif action == "reset":
                    t["near_tp_since"] = None
                    t["near_tp_snapshots"] = []
                elif action == "snapshot":
                    t["near_tp_snapshots"] = snapshots
                elif action == "close":
                    t["status"] = "win"
                    t["exit_price"] = live_price
                    t["closed_at"] = now_iso
                    t["close_reason"] = (
                        "auto (near-TP stall)" if reason == "stall" else "auto (near-TP timeout)"
                    )
                    t["near_tp_since"] = None
                    t["near_tp_snapshots"] = []
                    self._settle_account_balance(t)
                    newly_closed.append(dict(t))
            self._persist_changed(changed)
        for t in newly_closed:
            _after_close(t)
        if newly_closed:
            _refresh_snapshot_safely()
        return newly_closed
