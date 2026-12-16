"""v267 § 2: what counts as a print outside `regular`.

The print filter (NBBO widened by max(1 tick, EXT_PRINT_BAND_R x R), quote no
older than EXT_QUOTE_MAX_AGE_S), the poll confirmation count, and the
observation record persisted on fill and exit events. Pure: no I/O, no
logging.

Observations: two per minute bar, adverse extreme first (stop-first), or one
sampled per poll. Fill prices: a stop at the stop or the gap open/print, never
better; a limit at the level or the better gap price, never worse.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime

import pandas as pd

from swingbot import config
from swingbot.core.backtesting.instrument import fills
from swingbot.core.planning import market_open

ACCEPT = "accept"
CONFIRM = "confirm"
REJECT_NBBO = "outside_nbbo"

MINUTE_SOURCE = "alpaca-1m"
POLL_SOURCE = "poll"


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


def bar_observations(bars: pd.DataFrame | None, direction: str) -> list[PrintObs]:
    """Two observations per minute bar in time order: adverse extreme, then favourable."""
    if bars is None or bars.empty:
        return []
    adverse, favourable = ("low", "high") if direction == "bullish" else ("high", "low")
    out: list[PrintObs] = []
    for stamp, row in bars.sort_index().iterrows():
        at, bar_open = stamp.isoformat(), float(row["open"])
        for column in (adverse, favourable):
            out.append(PrintObs(price=float(row[column]), at=at, source=MINUTE_SOURCE,
                                sampled=False, bar_open=bar_open))
    return out


def poll_observation(price: float, at: str, quote, now: datetime) -> PrintObs:
    """One sampled poll print, with the quote's age and half-spread when known."""
    age = _quote_age_s(quote, now)
    half_spread = (quote.ask - quote.bid) / 2 if _usable_quote(quote, now) else None
    return PrintObs(price=float(price), at=at,
                    source=quote.source if quote is not None else POLL_SOURCE,
                    sampled=True, bar_open=None,
                    quote_age_s=round(age, 1) if age is not None else None,
                    half_spread=half_spread)


def _snap(reference: float | None, level: float) -> float | None:
    """None when there is no reference or it sits within half a tick of `level`."""
    if reference is None or abs(reference - level) <= fills.half_tick(level):
        return None
    return float(reference)


def stop_fill_price(obs: PrintObs, stop: float, direction: str) -> float:
    """At the stop, or at the gap open / sampled print beyond it; never better."""
    ref = _snap(obs.bar_open if obs.bar_open is not None else obs.price, stop)
    return float(stop) if ref is None else float(fills.gap_stop_fill(ref, stop, direction))


def limit_fill_price(obs: PrintObs, level: float, side: str, continuous: bool) -> float:
    """Limit-or-better: at the level, or at the better gap open / first print after a gap."""
    if side not in ("buy", "sell"):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    if obs.bar_open is not None:
        reference = obs.bar_open
    else:
        reference = None if continuous else obs.price
    ref = _snap(reference, level)
    if ref is None:
        return float(level)
    return min(ref, float(level)) if side == "buy" else max(ref, float(level))
