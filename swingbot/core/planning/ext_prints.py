"""v267 § 2: what counts as a print outside `regular`.

The print filter (NBBO widened by max(1 tick, EXT_PRINT_BAND_R x R), quote no
older than EXT_QUOTE_MAX_AGE_S), the poll confirmation count, and the
observation record persisted on fill and exit events. Pure: no I/O, no
logging.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime

from swingbot import config
from swingbot.core.backtesting.instrument import fills
from swingbot.core.planning import market_open

ACCEPT = "accept"
CONFIRM = "confirm"
REJECT_NBBO = "outside_nbbo"


@dataclasses.dataclass(frozen=True)
class PrintObs:
    """One observed print outside regular, as persisted on a fill or exit."""

    price: float
    at: str
    source: str
    sampled: bool
    bar_open: float | None = None
    quote_age_s: float | None = None
    half_spread: float | None = None

    def to_doc(self) -> dict:
        return {"price": self.price, "at": self.at, "source": self.source,
                "sampled": self.sampled, "quote_age_s": self.quote_age_s,
                "half_spread": self.half_spread}


def _aware(stamp: datetime) -> bool:
    return stamp.tzinfo is not None and stamp.utcoffset() is not None


def _quote_age_s(quote, now: datetime) -> float | None:
    """Seconds since the quote stamp; None without a stamp or with a naive one."""
    if quote is None or quote.quote_at is None:
        return None
    if not (_aware(quote.quote_at) and _aware(now)):
        return None
    return (now - quote.quote_at).total_seconds()


def _usable_quote(quote, now: datetime) -> bool:
    """A fresh, two-sided, uncrossed quote with a positive width."""
    if quote is None or quote.bid is None or quote.ask is None:
        return False
    if quote.bid <= 0 or quote.ask <= quote.bid:
        return False
    age = _quote_age_s(quote, now)
    return age is not None and age <= float(config.EXT_QUOTE_MAX_AGE_S)


def band(price: float, r_dollars: float) -> float:
    """The NBBO widening: max(one tick, EXT_PRINT_BAND_R x R)."""
    tick = fills.tick_size(price)
    if r_dollars is None or r_dollars <= 0:
        return tick
    return max(tick, float(config.EXT_PRINT_BAND_R) * r_dollars)


def quote_verdict(price: float, quote, now: datetime, r_dollars: float) -> str:
    """ACCEPT inside the widened NBBO, REJECT_NBBO outside, CONFIRM without a usable quote."""
    if not _usable_quote(quote, now):
        return CONFIRM
    width = band(price, r_dollars)
    if quote.bid - width <= price <= quote.ask + width:
        return ACCEPT
    return REJECT_NBBO


def confirm_step(count: int, beyond: bool) -> tuple[int, bool]:
    """Advance the consecutive-polls-beyond count; confirmed at the shared limit."""
    if not beyond:
        return 0, False
    count += 1
    return count, count >= market_open.PREMARKET_STOP_CONFIRM_POLLS
