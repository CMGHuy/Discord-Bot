"""v250 V250-10 (spec § B7.1): the Dashboard's ledger blocks -- per mode, a leg per
realized part of every non-open trade (main, weak, today's main). Float sums depend on
order (Handoff 11): legs are stored, never sums; the admin merges stored and live legs
into book order and reduces them here. No admin import; "today" is fx_convert's."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone

from swingbot.core.analytics import page_bodies
from swingbot.core.marketdata import fx_convert
from swingbot.core.tracking.performance import TradeLog, closed_pnl_pct, expand_realized_legs

LEDGER_MODES = ("active", "today", "all")
#: v217 P3-a: modes also carrying today's block.
TODAY_BLOCK_MODES = ("all", "range")
Keep = Callable[[str | None], bool]


def berlin_date(now: datetime | None = None) -> date:
    return fx_convert.berlin_today() if now is None else now.astimezone(fx_convert.FX_DAY_TZ).date()


def is_on(iso_ts: str | None, day: date) -> bool:
    """admin ``is_today_berlin``'s rule, day passed in."""
    if not iso_ts:
        return False
    try:
        stamp = datetime.fromisoformat(iso_ts)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(fx_convert.FX_DAY_TZ).date() == day
    except (TypeError, ValueError, OverflowError):   # not a string, malformed, off the calendar
        return False


def mode_keep(mode: str, day: date) -> Keep:
    if mode == "all":
        return lambda _stamp: True
    return lambda stamp: is_on(stamp, day)


def _leg(key: tuple, part: dict, money: dict) -> dict:
    from swingbot.core.analytics import metrics as m
    return {"id": key[0], "i": key[1], "status": part.get("status"), "r": m.r_multiple(part),
            "amount": money.get("realized_pnl_amount"), "pct": closed_pnl_pct(part),
            "fx_missing": bool(money.get("fx_missing"))}


def leg_records(trades: list[dict], keep: Keep) -> list[dict]:
    """Legs of realized parts closing under ``keep``, trade then leg order."""
    keyed = [((trade.get("id"), i), part) for trade in trades
             for i, part in enumerate(expand_realized_legs(trade)) if keep(part.get("closed_at"))]
    money = page_bodies.to_account_currency([part for _key, part in keyed])
    return [_leg(key, part, conv) for (key, part), conv in zip(keyed, money)]


def scoped_blocks(all_raw: list[dict], mode: str, keep: Keep, today_keep: Keep | None = None) -> dict:
    from swingbot.core.tracking.ledger import is_main, is_weak
    closed = [t for t in all_raw if t.get("status") != "open"]
    main = [t for t in closed if is_main(t)]
    block = {"mode": mode, "main": leg_records(main, keep),
             "weak": leg_records([t for t in closed if is_weak(t)], keep)}
    if today_keep is not None:
        block["today_main"] = leg_records(main, today_keep)
    return block


def ledger_blocks(mode: str, *, all_raw: list[dict] | None = None,
                  now: datetime | None = None) -> dict:
    if mode not in LEDGER_MODES:
        raise ValueError(f"mode must be one of {LEDGER_MODES}, got {mode!r}")
    if all_raw is None:
        all_raw = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    day = berlin_date(now)
    today_keep = mode_keep("today", day) if mode in TODAY_BLOCK_MODES else None
    return scoped_blocks(all_raw, mode, mode_keep(mode, day), today_keep)


def merge_legs(stored: list[dict], live: list[dict], order: dict) -> list[dict]:
    """``order``: trade id -> book index."""
    last = len(order)
    return sorted([*stored, *live], key=lambda leg: (order.get(leg["id"], last), leg["i"]))


def realized_from_legs(legs: list[dict]) -> dict:
    amounts = [leg["amount"] for leg in legs if isinstance(leg["amount"], (int, float))]
    pcts = [leg["pct"] for leg in legs if leg["pct"] is not None]
    return {
        "amount": round(sum(amounts), 2) if amounts else None,
        "pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
        "n": len(legs),
        "wins": sum(1 for leg in legs if leg["status"] == "win"),
        "losses": sum(1 for leg in legs if leg["status"] == "loss"),
        "fx_missing_count": sum(1 for leg in legs if leg["fx_missing"]),
    }


def chips_from_legs(legs: list[dict]) -> dict:
    """expectancy_r: ``metrics.expectancy_r``'s arithmetic."""
    from swingbot.core.analytics import metrics as m
    rs = [leg["r"] for leg in legs if leg["r"] is not None]
    return {"win_rate": m.win_rate(legs),
            "win_rate_n": sum(1 for leg in legs if leg["status"] in ("win", "loss")),
            "expectancy_r": (sum(rs) / len(rs)) if rs else None,
            "expectancy_n": len(rs),
            "payoff_ratio": m.payoff_ratio_from_rs(rs)}


def realized_closed(trades: list[dict]) -> dict:
    """Realised P&L over a list of realized parts (the admin `dashboard._realized_parts`
    reference the tests compare with; the route reduces leg records with
    `realized_from_legs` since v250 V250-10).

    **`active` and `today` are identical here, deliberately.** The only thing
    separating those two modes is whether still-open positions are included,
    and an open position has no realised P&L to contribute. `2026-08-07-v9`
    made the same call for Trade History; asserting it in a test stops a
    later change inventing a difference.

    Amounts are `None` rather than `0.0` when nothing closed: "nothing closed
    today" and "closed exactly flat" are different facts and a card must not
    render them identically.

    Amounts are in the account currency (v194 B7); `pct` reads the stored rows.
    """
    money = page_bodies.to_account_currency(trades)
    amounts = [a for a in (t.get("realized_pnl_amount") for t in money)
               if isinstance(a, (int, float))]
    pcts = [p for p in (closed_pnl_pct(t) for t in trades) if p is not None]

    return {
        "amount": round(sum(amounts), 2) if amounts else None,
        "pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
        "n": len(trades),
        "wins": sum(1 for t in trades if t.get("status") == "win"),
        "losses": sum(1 for t in trades if t.get("status") == "loss"),
        "fx_missing_count": page_bodies.missing_count(money),
    }
