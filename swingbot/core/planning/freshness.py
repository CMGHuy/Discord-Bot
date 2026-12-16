"""v262: quote staleness rules and the label text (pure, no I/O).

Age is `now - quote time` (the print or bid/ask time, so a delayed feed's
delay counts toward it), never cache-write time. A quote with no timestamp
has unknown age, which counts as stale. Equities use the NYSE session
(regular: QUOTE_STALE_SESSION_S; pre-market / after-hours, and under 23x5
premarket / afterhours / overnight: QUOTE_STALE_EXTENDED_S; closed and the
23x5 pause: never stale, and labelled "last close"). Futures and spot metals use the
CME Globex clock and FUTURES_STALE_S. Live-only: replay and backtest carry
no `quote_at`, so they never get a label.

`rebuild.py` must never import this module (it imports `session_label`).
"""
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from swingbot import config
from swingbot.core.market.session import last_regular_close, now_berlin, now_et
from swingbot.core.planning.rebuild import KIND_YF, session_label

if TYPE_CHECKING:
    from swingbot.core.marketdata.shared.kinds import QuoteDetail

FUTURES_STALE_S = 300.0
#: CME Globex: opens Sunday 18:00 ET, closes Friday 17:00 ET, and pauses
#: 17:00-18:00 ET each weekday. Exchange holidays are not modelled.
FUTURES_OPEN = dt.time(18, 0)
FUTURES_BREAK = dt.time(17, 0)
DELAYED_LABEL = "yfinance, delayed"

_FUTURE_CLASSES = frozenset({"future", "spot_metal"})
_LIMIT_ATTR = {"regular": "QUOTE_STALE_SESSION_S",
               "pre-market": "QUOTE_STALE_EXTENDED_S",
               "after-hours": "QUOTE_STALE_EXTENDED_S",
               "premarket": "QUOTE_STALE_EXTENDED_S",
               "afterhours": "QUOTE_STALE_EXTENDED_S",
               "overnight": "QUOTE_STALE_EXTENDED_S"}
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def is_spot_or_future(ticker: str) -> bool:
    """A future or spot metal: its own near-24 h clock, no equity session."""
    sym = (ticker or "").strip().upper()
    if not sym:
        return False
    from swingbot.core.marketdata.spot_metals import is_spot_metal
    if sym.endswith("=F") or is_spot_metal(sym):
        return True
    from swingbot.core.marketdata.asset_class import classify
    return classify(sym) in _FUTURE_CLASSES


def futures_market_open(now: dt.datetime) -> bool:
    """Whether CME Globex trades at `now` (Sun 18:00 ET to Fri 17:00 ET)."""
    et = now_et(now)
    day, t = et.weekday(), et.time()
    if day == 5:
        return False
    if day == 6:
        return t >= FUTURES_OPEN
    if day == 4:
        return t < FUTURES_BREAK
    return not FUTURES_BREAK <= t < FUTURES_OPEN


def quote_time(quote: QuoteDetail | None) -> dt.datetime | None:
    """The freshest of the quote's print time and bid/ask time."""
    if quote is None:
        return None
    stamps = [ts for ts in (quote.trade_at, quote.quote_at) if ts is not None]
    return max(stamps) if stamps else None


def quote_age_s(quote: QuoteDetail | None, now: dt.datetime) -> float | None:
    """Seconds from the quote's own time to `now`; None when it has no time."""
    at = quote_time(quote)
    return None if at is None else max(0.0, (now - at).total_seconds())


def stale_limit_s(session: str) -> float | None:
    """The equity stale limit for a session label; None when closed (never stale)."""
    attr = _LIMIT_ATTR.get(session or "")
    return None if attr is None else float(getattr(config, attr))


def is_stale(ticker: str, quote: QuoteDetail | None, now: dt.datetime) -> bool:
    """Whether the quote is past its limit at `now`; unknown age counts as stale."""
    age = quote_age_s(quote, now)
    if is_spot_or_future(ticker):
        return futures_market_open(now) and (age is None or age > FUTURES_STALE_S)
    limit = stale_limit_s(session_label(now))
    if limit is None:
        return False
    return age is None or age > limit


def age_text(seconds: float) -> str:
    """Seconds under 2 min, minutes under 2 h, then hours (whole units)."""
    s = int(max(0.0, seconds))
    if s < 120:
        return f"{s} s"
    if s < 7200:
        return f"{s // 60} min"
    return f"{s // 3600} h"


def stale_text(at: dt.datetime, age_s: float) -> str:
    """`as of 15:42 ET (21:42 Berlin) · 7 min old`."""
    et, berlin = now_et(at), now_berlin(at)
    return f"as of {et:%H:%M} ET ({berlin:%H:%M} Berlin) · {age_text(age_s)} old"


def close_text(issued: dt.datetime) -> str:
    """`last close, Fri 28 Nov`: the latest NYSE close at or before `issued`."""
    day = now_et(last_regular_close(issued)).date()
    return f"last close, {_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"


def _parse(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


def _old_quote_text(quote_at: str | None, issued: dt.datetime, limit: float | None) -> str | None:
    at = _parse(quote_at)
    if at is None or limit is None:
        return None
    age = max(0.0, (issued - at).total_seconds())
    return stale_text(at, age) if age > limit else None


def _delayed(kind: str | None, confirmed: bool | None) -> str | None:
    return DELAYED_LABEL if confirmed and kind == KIND_YF else None


def _futures_label(kind: str | None, confirmed: bool | None, quote_at: str | None,
                   issued: dt.datetime) -> str | None:
    if futures_market_open(issued):
        old = _old_quote_text(quote_at, issued, FUTURES_STALE_S)
        if old is not None:
            return old
    return _delayed(kind, confirmed)


def label_line(*, ticker: str, kind: str | None, confirmed: bool | None, session: str | None,
               quote_at: str | None, issued_at: str | None) -> str | None:
    """The one freshness line under a plan's quote line, from its stamped fields
    (reproducible); None when there is nothing to say. No drift text (partner,
    2026-12-03)."""
    if kind is None:
        return None
    issued = _parse(issued_at)
    if issued is None:
        return None
    if is_spot_or_future(ticker):
        return _futures_label(kind, confirmed, quote_at, issued)
    if session in ("closed", "pause"):
        return close_text(issued)
    if confirmed:
        return _delayed(kind, confirmed)
    return _old_quote_text(quote_at, issued, stale_limit_s(session))
