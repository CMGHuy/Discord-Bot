"""v259: the intraday trend's words (spec § 3) -- notices, alert lines, labels.

One vocabulary for every surface: the flip notice (scanning/intraday_notices),
the alert lines (alert_embeds, V259-16) and the labels. Clock times are New
York wall time ("11:15 ET"): an aware ISO string is converted, a naive one is
New York already (the stamp's `since`). Pure: no config, no clock.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from swingbot.core.market.session import US_MARKET_TZ

LABELS = {"UP": "Up", "DOWN": "Down", "NEUTRAL": "Neutral", "UNKNOWN": "No data",
          "OFF_HOURS": "Off hours"}
UNCHANGED = "Alerts already sent and your resting orders are unchanged."
REISSUE = "Held setups may be re-issued at new prices if they still qualify."
CHOPPY = "Choppy session: {count} flips so far — details on the site"
#: confirmed state -> the side whose new alerts it holds
_HELD_SIDE = {"DOWN": "long", "UP": "short"}
#: plan direction -> the trend that held it
_AGAINST = {"bullish": "down", "bearish": "up"}


def _ny(iso: str) -> datetime:
    stamp = datetime.fromisoformat(iso)
    return stamp if stamp.tzinfo is None else stamp.astimezone(US_MARKET_TZ).replace(tzinfo=None)


def _hm(iso: str) -> str:
    return _ny(iso).strftime("%H:%M")


def et_clock(iso: str) -> str:
    """'11:15 ET' for an aware ISO instant or a naive New York ISO time."""
    return f"{_hm(iso)} ET"


def _turned(payload: Mapping) -> str:
    to_state, clock = payload["to_state"], et_clock(payload["flipped_at"])
    shadow = payload.get("mode") == "shadow"
    if to_state in _HELD_SIDE:
        hold = "would hold" if shadow else "on hold"
        return (f"Market turned {to_state} {clock} — new {_HELD_SIDE[to_state]} alerts {hold}."
                f" {UNCHANGED}")
    hold = "would not hold" if shadow else "no hold"
    return f"Market NEUTRAL {clock} — {hold}. {REISSUE}"


def notice_line(payload: Mapping) -> str:
    """The flip notice's one line (verbatim spec § 3), or the choppy line."""
    if payload.get("choppy"):
        return CHOPPY.format(count=payload["count"])
    return _turned(payload)


def alert_line(stamp: Mapping | None) -> str | None:
    """'Intraday market: Up since 10:45 ET' from a plan's own stamp; None without one."""
    if not isinstance(stamp, Mapping) or stamp.get("state") not in LABELS:
        return None
    line = f"Intraday market: {LABELS[stamp['state']]}"
    since = stamp.get("since")
    return f"{line} since {et_clock(since)}" if since else line


def held_line(stamp: Mapping | None, *, direction: str | None = None) -> str | None:
    """The released setup's line; None unless the stamp carries `first_held_at`."""
    if not isinstance(stamp, Mapping) or not stamp.get("first_held_at"):
        return None
    released = stamp.get("released_at")
    span = _hm(stamp["first_held_at"]) + (f"–{_hm(released)}" if released else "")
    trend = _AGAINST.get(direction, "against it")
    parts = [f"held back {span} while the market trend was {trend}"]
    if stamp.get("first_entry") is not None:
        parts.append(f"first qualified at {float(stamp['first_entry']):.2f}")
    parts.append("expiry counts from now")
    return " · ".join(parts)
