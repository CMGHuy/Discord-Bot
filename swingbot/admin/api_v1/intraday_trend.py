"""v259: GET /market/intraday -- the intraday trend's derived state, today's flips and
today's holds grouped per setup (spec § 3). Read-only: the admin process never fetches
market data or runs the reader; the state is derived from today's stored flips. Core
imports live inside the functions (the circular-import note in api_v1/__init__.py).
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from flask import jsonify

from . import api_v1, iso
from .auth import require_auth

log = logging.getLogger(__name__)

RELEASED = "released"
OFF_HOURS, NEUTRAL = "OFF_HOURS", "NEUTRAL"
_FLIP_NUMBERS = ("spy_close", "vwap", "ema_fast", "ema_slow")


def _empty(mode: str) -> dict:
    return {"mode": mode, "session": None, "state": None, "flips": [], "holds": []}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _number(value) -> float | None:
    return None if value is None else float(value)


def _aware(naive_ny: datetime) -> datetime:
    from swingbot.core.market.session import US_MARKET_TZ
    return naive_ny.replace(tzinfo=US_MARKET_TZ)


def _session_wire(hours) -> dict | None:
    from swingbot.core.market import session
    if hours is None:
        return None
    return {"date": hours.day.isoformat(), "open": iso(_aware(hours.open)),
            "close": iso(_aware(hours.close)), "early_close": session.is_early_close(hours.day)}


def _state(hours, now_et: datetime, flips: Sequence[Mapping]) -> dict:
    """OFF_HOURS outside the session, else today's last flip, else NEUTRAL."""
    if hours is None or not hours.open <= now_et < hours.close:
        return {"state": OFF_HOURS, "since": None}
    if flips:
        return {"state": flips[-1]["to_state"], "since": iso(flips[-1]["flipped_at"])}
    return {"state": NEUTRAL, "since": None}


def _flip_wire(row: Mapping) -> dict:
    return {"flipped_at": iso(row["flipped_at"]), "from_state": row["from_state"],
            "to_state": row["to_state"], **{name: _number(row.get(name)) for name in _FLIP_NUMBERS}}


def _key(row: Mapping) -> tuple:
    return (row["ticker"], row["direction"], row["strategy"], row["horizon"])


def _by_key(rows: Sequence[Mapping], *, released: bool) -> dict[tuple, list]:
    """Hold rows (or release rows) per setup, in read order (held_at first)."""
    groups: dict[tuple, list] = {}
    for row in rows:
        if (row["reason"] == RELEASED) == released:
            groups.setdefault(_key(row), []).append(row)
    return groups


def _hold_wire(held: list, releases: Sequence[Mapping]) -> dict:
    first, last = held[0], held[-1]
    release = next((row for row in releases if row["held_at"] >= first["held_at"]), None)
    return {"ticker": first["ticker"], "direction": first["direction"],
            "strategy": first["strategy"], "horizon": first["horizon"],
            "sector": next((row["sector"] for row in held if row.get("sector")), None),
            "mode": last["mode"], "reason": first["reason"],
            "first_held_at": iso(first["held_at"]), "last_held_at": iso(last["held_at"]),
            "first_entry": _number(first["entry"]), "first_stop": _number(first["stop"]),
            "released_at": None if release is None else iso(release["held_at"]),
            "released_entry": None if release is None else _number(release["entry"])}


def _holds(rows: Sequence[Mapping]) -> list[dict]:
    releases = _by_key(rows, released=True)
    return [_hold_wire(held, releases.get(key, ()))
            for key, held in _by_key(rows, released=False).items()]


def intraday_payload(now: datetime | None = None, *, flips_repo=None, holds_repo=None) -> dict:
    """The /market/intraday body. `off` (or an unknown mode) reads nothing; an
    unreadable store answers the empty shape, never a partial one."""
    from swingbot.core.db.repositories import intraday_trend as intraday_repo
    from swingbot.core.infra.swallowed import swallowed
    from swingbot.core.market.intraday_trend import session_hours
    from swingbot.core.market.session import US_MARKET_TZ
    from swingbot.core.scanning.intraday_scan import intraday_mode

    mode = intraday_mode()
    if mode == "off":
        return _empty("off")
    now_et = (now or _utc_now()).astimezone(US_MARKET_TZ).replace(tzinfo=None)
    today = now_et.date()
    try:
        flips = list((flips_repo or intraday_repo.intraday_flips_repo()).flips_on(today))
        holds = list((holds_repo or intraday_repo.intraday_holds_repo()).holds_on(today))
    except Exception as exc:
        swallowed(log, "ops.admin.intraday_trend.read", exc,
                  "intraday: store unreadable: %s", exc)
        return _empty(mode)
    hours = session_hours(today)
    return {"mode": mode, "session": _session_wire(hours), "state": _state(hours, now_et, flips),
            "flips": [_flip_wire(row) for row in flips], "holds": _holds(holds)}


@api_v1.route("/market/intraday", methods=["GET"])
@require_auth
def market_intraday_view():
    return jsonify(intraday_payload())
