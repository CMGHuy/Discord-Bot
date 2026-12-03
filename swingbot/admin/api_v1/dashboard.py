"""GET /api/v1/dashboard — the nine metrics of spec 3's header.

**Not `swingbot/admin/dashboard.py`.** That is the Jinja UI's view-model
builder module, and this file imports it as `dash`. The two have shared a name
since SR4 renamed this one from `cockpit.py` (plan v21, spec v18 Decision 7);
they are different packages and there is no import ambiguity, but a reader
grepping for "dashboard.py" will find both. The Jinja one dies at NG57.


Fourteen equal-weight stat cards became three large cards and six compact
chips. This endpoint returns exactly those nine:

    primary   account_balance · open_pnl_pct · heat_enforced_pct · risk_of_loss_pct
    chips     open_trades · avg_confidence · win_rate · expectancy_r ·
              payoff_ratio · equity_30d · position_premium

The six that moved to Analytics -- wins, losses, avg realised P&L, best
trade, worst trade, avg holding period -- are deliberately NOT here. They
are served by /api/v1/analytics/performance. Spec 3 accepted the cost of
that move, so re-adding one here is a design change, not a convenience.

**Nothing is computed in this module.** Spec 3's constraint is "UI renders,
analytics computes": every figure is projected from `dashboard`'s existing
builders, `core/analytics/dashboard_ledger`, or `collect_portfolio_state`. A second
definition of win rate here would drift from the projected one.

The equity sparkline ships as NUMBERS, via `_equity_30d()` below. Jinja's
equivalent builder returned a rendered `<svg>` string and was deleted with
it: the SPA owns how a sparkline looks, and a server that ships markup has
taken that decision away from it.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from flask import jsonify, request

from swingbot import config
from swingbot.admin import dashboard as dash
from swingbot.admin.queries import analytics_snapshot_read
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.planning.plan_engine import DEFAULT_EXPIRY_BARS
from swingbot.core.tracking.performance import TradeLog, expand_realized_legs
from swingbot.core.marketdata import fx_convert
from swingbot.core.analytics import dashboard_ledger as dl

from . import ApiError, api_v1, iso, prebuilt_read
from .auth import require_auth
from .read_scope import read_scope
from .closed_window import ClosedWindow, closed_in_window, parse_closed_window
from .money import convert_amount

log = logging.getLogger(__name__)


def _equity_30d() -> dict:
    """The last 30 balance points, raw, plus the window's change.

    Reads the same analytics snapshot `build_equity_curve` does, but stops
    before the SVG: the SPA gets the series and draws it itself.
    """
    try:
        snap, meta = analytics_snapshot_read()
        points = [
            p["balance"]
            for p in ((snap or {}).get("equity_curve") or {}).get("points", [])[-30:]
        ]
    except Exception:
        points, meta = [], None

    first = points[0] if points else None
    change = (
        round((points[-1] - first) / first * 100.0, 2)
        if first else None
    )
    return {"points": points, "change_pct": change, "market_meta": meta}


def _risk_figures(all_trades: list[dict]) -> dict:
    """Enforced heat, risk of loss beside it, and the cap (v189 B4).

    `heat_enforced_pct` is `heat.open_heat` over every open trade, both
    ledgers, at original size, placeholders included: exactly what the
    scanner gates on, so the admin view never shows headroom the scanner
    does not grant. `risk_of_loss_*` is the money below entry a fill at each
    held position's working stop would still lose (`position_risk_of_loss`),
    unheld placeholders excluded; it is never shown as a gauge against the
    cap. Not `collect_portfolio_state` (its per-ticker fetches cost ~3.7s).

    Degrades to None for everything but the cap: every other collector on
    the Risk page treats heat as best-effort, and this is the landing page.
    """
    cap = float(getattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0))
    out = {"heat_enforced_pct": None, "risk_of_loss_pct": None,
           "risk_of_loss_amount": None, "risk_cap_pct": cap}
    try:
        from swingbot.core.edge import heat
        from swingbot.core.planning import account as account_module
        from swingbot.core.tracking.equity import load_plans_by_id, position_risk_of_loss
        cfg = account_module.load_account_config()
        balance = cfg.get("balance", cfg.get("base_balance", 0.0))
        open_trades = [t for t in all_trades if t.get("status") == "open"]
        out["heat_enforced_pct"] = heat.open_heat(open_trades, balance)
        plans = load_plans_by_id()
        amounts = [position_risk_of_loss(t, plans.get(t.get("plan_id"))) for t in open_trades]
        amount = round(sum(a for a in amounts if a is not None), 2)
        out.update({
            "risk_of_loss_amount": amount,
            "risk_of_loss_pct": round(amount / balance * 100.0, 3) if balance and balance > 0 else None,
        })
    except Exception:
        pass
    return out


def _closed_row_in_scope(row: dict, mode: str, window: ClosedWindow | None) -> bool:
    """Whether a CLOSED/CANCELLED `build_rows` row belongs to the scope.

    The window is checked first, so `range` can never reach the Berlin-day
    `today` flag. `closed_at` on a row is already its terminal time (the
    trade's close, or the cancel transition of an unfilled plan).
    """
    if window is not None:
        return closed_in_window(row.get("closed_at"), window)
    return mode == "all" or bool(row["today"])


def _lifecycle_basis(all_trades: list[dict]) -> tuple[dict, list[dict]] | None:
    """The plan counts and the Closed table's rows both lifecycle strips count, read once per
    request (v250 V250-20: ``mode=all``/``range`` count a second, ``today`` strip from the same
    reads). None when either read fails: this is the landing page, and one blank strip is better
    than a 500 for the other nine figures."""
    try:
        from swingbot.admin.queries import plan_counts
        from swingbot.core.planning.plan_store import PlanStore
        from .trades import lifecycle_marks

        return plan_counts(PlanStore().all()), lifecycle_marks(all_trades)
    except Exception as exc:
        swallowed(log, "ops.admin.dashboard.lifecycle_basis", exc, level=logging.DEBUG)
        return None


def _lifecycle_counts(mode: str, basis: tuple[dict, list[dict]] | None,
                      window: ClosedWindow | None = None) -> dict:
    """The five plan-lifecycle counts the Jinja dashboard's strip showed.

    SR53. PENDING/ACTIVE/PARTIAL are all-time -- `queries.plan_counts` counts
    them that way, so those three are projected from it unchanged.

    CLOSED/CANCELLED are NOT projected from the plan counts: those count
    PLANS only, by `status_history`'s own timestamp, which is two different
    things from what the Dashboard's own Closed table (and the Trades
    collection behind it, `trades.build_rows`) shows -- a plan-only count
    misses legacy trades that never had a plan at all, and a `status_history`
    timestamp is a different clock than the trade's own `closed_at`
    (`trades._terminal_at`). So CLOSED/CANCELLED are counted from the Closed
    table's rows instead -- `trades.lifecycle_marks`, each row's status,
    closed_at and `today` flag through the same join and helpers as
    `build_rows` (v250 V250-21; test_lifecycle_marks.py pins them equal).
    `mode` selects between them the same way `today` is bound in
    trade-group.ts: 'all' counts every close ever, anything else counts only
    today's.
    v181: with a window, CLOSED/CANCELLED rows count when their terminal
    time falls inside it, using the same rule as the Closed table.

    ``basis`` is `_lifecycle_basis`'s reading; None (a failed read) gives an
    empty dict, never a raise.
    """
    if basis is None:
        return {}
    try:
        status_counts, rows = basis
        counts = dict(status_counts)
        for status in ("CLOSED", "CANCELLED"):
            counts[status] = sum(
                1 for r in rows
                if r["status"] == status and _closed_row_in_scope(r, mode, window))
        return counts
    except Exception:
        return {}


_SCOPES = ("active", "today", "all", "range")


def _scope() -> str:
    """SR58 -- the dashboard's date scope, from `?mode=`.

    The Jinja dashboard's three modes: `active` (today plus anything still
    open, the default), `today`, and `all` -- plus v181's `range`, whose
    window `_parse_range_window` reads. An unknown value is a 400 rather
    than a silent fall back to the default -- a scope that quietly ignores
    what was asked for makes all-time numbers read as today's, which is the
    same class of bug SR52 fixed on the Trades list.
    """
    raw = (request.args.get("mode") or "").strip() or "active"
    if raw not in _SCOPES:
        raise ApiError("invalid", f"mode must be one of {', '.join(_SCOPES)}", 400)
    return raw


def _parse_range_window(mode: str) -> ClosedWindow | None:
    """v181 -- `?from=&to=` for `mode=range`, `None` for every other mode.

    Both bounds required, aware, `from <= to`, else a 400 (`closed_window`).
    The SPA sends whole New York buckets; this side only sees two instants.
    """
    if mode != "range":
        return None
    return parse_closed_window(request.args.get("from"), request.args.get("to"))


def _realized_parts(trades: list[dict], mode: str,
                    window: ClosedWindow | None = None) -> list[dict]:
    """Every realized part of `trades` -- whole trades and individual legs --
    scoped by the part's OWN close.

    A partial is an individual trade (`expand_realized_legs`): the TP1 leg
    of a runner that is still open counts on the day it banked, and the two
    legs of a position that scaled out today count as two. That is the
    population the Trades table shows as CLOSED rows under it, and the one
    `get_stats` has counted since v79; scoping whole trades by the trade's
    close left this card and its chips a different book from that table.

    v181: a `window` (`mode=range`) wins over `mode`, so `range` never
    reaches the Berlin-day branch.

    v250 V250-10: no production caller any more -- the route scopes legs
    with `_keep` and `dl.leg_records`. Kept (with `_realized`) only as the
    tests' reference for the old formula the composed body must equal.
    """
    parts = [part for t in trades for part in expand_realized_legs(t)]
    if window is not None:
        return [part for part in parts if closed_in_window(part.get("closed_at"), window)]
    if mode == "all":
        return parts
    return [part for part in parts if dash.is_today_berlin(part.get("closed_at"))]


#: The old realised-card reducer, moved to core in v250 V250-10; like
#: `_realized_parts`, only the tests' reference now (the route reduces legs).
_realized = dl.realized_closed


def _total_or_none(values: list[float]) -> float | None:
    """None, not 0, when nothing contributed: no priced position is a
    different fact from a position that is exactly flat."""
    return round(sum(values), 2) if values else None


def _scope_echo(mode: str, window: ClosedWindow | None) -> dict:
    """SR58's echo of the applied scope, plus the bounds a `range` was read
    with (UTC ISO) -- null for every other mode."""
    if window is None:
        return {"mode": mode, "from": None, "to": None}
    return {"mode": mode, "from": iso(window.start), "to": iso(window.end)}


def _live_positions(open_trades: list[dict]) -> list[dict]:
    """The open trades that are actually held, sized as they are held now.

    The trade log says "open" for a trade whose plan is still PENDING (not
    filled), and keeps the ORIGINAL share count after a TP1 partial. The
    Positions table keys off the plan, so the card has to as well or its
    figures describe a different book than the table under it: PENDING
    plans are dropped and a partial runner is sized at its remaining shares.
    A trade with no plan (legacy) is kept as-is.

    v172: the filter lives in `core/tracking/equity.held_now`, shared with
    the equity recorder.
    """
    from swingbot.core.tracking.equity import held_now, load_plans_by_id

    return held_now(open_trades, load_plans_by_id())


def _open_amounts(open_trades: list[dict], prices: dict) -> tuple[list[float], int]:
    """Each held position's live money P&L in the account currency (v194 B7),
    over the same positions `build_open_trade_views` prices; plus how many
    were left out for want of today's rate."""
    amounts, missing = [], 0
    for t in open_trades:
        price = prices.get(t["id"])
        if not price or not t.get("entry"):
            continue
        raw = dash.unrealized_pnl_amount(t.get("entry"), t.get("direction"), t.get("shares"), price)
        value, flagged = convert_amount(raw, t.get("ticker"), fx_convert.berlin_today())
        missing += flagged
        if value is not None:
            amounts.append(value)
    return amounts, missing


def _open_meta(open_trades: list[dict], views: dict, fx_missing: int) -> dict:
    """v201 MarketMeta over the open-position totals (open_pnl_pct/_amount).

    With the door's quotes, each position's quote counts; without (refresher
    off, or no positions) an unpriced position counts as missing. A position
    left out for want of today's FX rate is missing either way."""
    from swingbot.admin import market_values
    quotes = views.get("quotes") or {}
    if quotes:
        return market_values.total_meta(
            [quotes.get(str(t.get("ticker") or "").upper()) for t in open_trades],
            extra_missing=fx_missing)
    unpriced = sum(1 for t in open_trades if views["price"].get(t["id"]) is None)
    return market_values.total_meta([], extra_missing=unpriced + fx_missing)


def _open_figures(all_trades: list[dict], account_cfg: dict) -> dict:
    """Current main-ledger positions and P&L, independent of date scope."""
    from swingbot.core.tracking.ledger import is_main

    # Open-side figures (open_pnl_pct, the open_trades chip, avg_confidence)
    # must live on the same ledger as `realized` below -- unfiltered here
    # would blend weak-ledger open positions into a main-ledger P&L card.
    open_trades = _live_positions(
        [t for t in all_trades if t.get("status") == "open" and is_main(t)])

    views = dash.build_open_trade_views(open_trades, account_cfg)
    pcts = views["unrealized_pcts"]
    amounts, fx_missing = _open_amounts(open_trades, views["price"])

    confidences = [
        t["confidence_level"] for t in open_trades
        if t.get("confidence_level") is not None
    ]
    return {
        "open_pnl_pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
        "open_pnl_amount": _total_or_none(amounts),
        "open_trades": len(open_trades),
        "avg_confidence": (
            round(sum(confidences) / len(confidences), 2) if confidences else None
        ),
        "market_meta": _open_meta(open_trades, views, fx_missing),
        "_fx_missing": fx_missing,
    }


#: v217 P3-a: the scopes whose response also carries today's figures. Not
#: `active` or `today`: their own `realized`/`lifecycle` already are today's,
#: and their frozen goldens (tests/admin_perf/golden/dashboard*.json) must stay
#: byte-identical. The SPA sends only today/all/range (`scopeToRequest`).
_TODAY_BLOCK_MODES = dl.TODAY_BLOCK_MODES


@api_v1.route("/dashboard", methods=["GET"])
@require_auth
@read_scope
def dashboard():
    mode = _scope()
    window = _parse_range_window(mode)
    all_raw = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    return jsonify(compose(_ledger(mode, window, all_raw), live_overlay(mode, all_raw, window=window)))


def _keep(mode: str, window: ClosedWindow | None):
    if window is not None:
        return lambda stamp: closed_in_window(stamp, window)
    return dl.mode_keep(mode, dl.berlin_date())


def _composable(all_raw: list[dict]) -> Callable[[dict], bool]:
    """Whether stored ledger blocks compose with ``all_raw``'s live legs: never when a stored
    leg's trade is still open in ``all_raw`` (a snapshot behind the row would count its banked
    legs twice: stored as closed, live as open). v250 final fix F6."""
    still_open = {t.get("id") for t in all_raw if t.get("status") == "open"}

    def usable(blocks: dict) -> bool:
        return not any(leg.get("id") in still_open
                       for name in ("main", "weak", "today_main") for leg in blocks.get(name) or ())
    return usable


def _ledger(mode: str, window: ClosedWindow | None, all_raw: list[dict]) -> dict:
    """Stored blocks when the refresher's row is live (v250 V250-16) and composes with
    ``all_raw``, else today's compute. ``range`` is never stored: its window is the caller's."""
    if window is None:
        return prebuilt_read.serve("dashboard.ledger",
                                   lambda: dl.ledger_blocks(mode, all_raw=all_raw), variant=mode,
                                   usable=_composable(all_raw))
    return dl.scoped_blocks(all_raw, mode, _keep(mode, window), dl.mode_keep("today", dl.berlin_date()))


def live_overlay(mode: str, all_raw: list[dict], *, window: ClosedWindow | None = None) -> dict:
    """Live part of the body; ``_`` keys feed ``compose`` only."""
    from swingbot.core.tracking.ledger import is_main, is_weak
    account_cfg = dash.load_account_config()
    open_figures = _open_figures(all_raw, account_cfg)
    open_missing = open_figures.pop("_fx_missing")
    still_open = [t for t in all_raw if t.get("status") == "open"]
    main_open = [t for t in still_open if is_main(t)]
    keep = _keep(mode, window)
    basis = _lifecycle_basis(all_raw)
    overlay = {
        "account_balance": account_cfg.get("balance"), **open_figures, **_risk_figures(all_raw),
        "equity_30d": _equity_30d(),
        "position_premium": dash.build_sizing_note(account_cfg),
        "lifecycle": _lifecycle_counts(mode, basis, window),
        "default_expiry_bars": DEFAULT_EXPIRY_BARS,
        "scope": _scope_echo(mode, window),
        "_open_missing": open_missing,
        "_order": {t.get("id"): n for n, t in enumerate(all_raw)},
        "_legs": {"main": dl.leg_records(main_open, keep),
                  "weak": dl.leg_records([t for t in still_open if is_weak(t)], keep)},
    }
    if mode in _TODAY_BLOCK_MODES:
        overlay["_legs"]["today_main"] = dl.leg_records(main_open, dl.mode_keep("today", dl.berlin_date()))
        overlay["_today_lifecycle"] = _lifecycle_counts("today", basis)
    return overlay


#: Overlay keys served after the chips.
_TAIL = ("equity_30d", "position_premium", "lifecycle", "default_expiry_bars", "scope")


def compose(ledger: dict, overlay: dict) -> dict:
    """Ledger and overlay must share a mode."""
    legs = {name: dl.merge_legs(ledger.get(name, []), live, overlay["_order"])
            for name, live in overlay["_legs"].items()}
    realized = dl.realized_from_legs(legs["main"])
    head = {k: v for k, v in overlay.items() if not k.startswith("_") and k not in _TAIL}
    body = {**head, **dl.chips_from_legs(legs["main"]), **{k: overlay[k] for k in _TAIL},
            "realized": realized,
            "fx_missing_count": overlay["_open_missing"] + realized["fx_missing_count"],
            "realized_weak": dl.realized_from_legs(legs["weak"])}
    if "today_main" in legs:
        body["today"] = {"realized": dl.realized_from_legs(legs["today_main"]),
                         "lifecycle": overlay["_today_lifecycle"]}
    return body
