"""v271 § 0: the one definition of a stale daily frame.

A daily frame is stale at `as_of` when its last bar (New York date, bars
after `as_of` ignored) predates the last NYSE session strictly before
`as_of`'s New York date. A US listing gets no tolerance; a non-US listing
(per `is_alpaca_eligible`) may lag up to `NON_US_TOLERANCE_SESSIONS` NYSE
sessions. Outside the frozen NYSE calendar nothing is stale.

`stale_dates` reads only the last bar, so today's forming bar hides a hole
behind it; `missing_sessions` reads the dates themselves.

Callers pass `as_of`; this module never reads the clock.
"""
from __future__ import annotations

import bisect
import datetime as dt

import pandas as pd

from swingbot.core.market.session import market_today, nyse_calendar
from swingbot.core.marketdata.providers.base import is_alpaca_eligible

NON_US_TOLERANCE_SESSIONS = 3
#: How far back `missing_sessions` looks. A held bar leaves a hole that ends at the
#: expected session, so any length is seen; an old one-day halt ages out.
MISSING_LOOKBACK_SESSIONS = 20

_MARKET_TZ = "America/New_York"


def as_of_date(as_of: dt.date | dt.datetime) -> dt.date:
    """The New York date of `as_of`: aware -> converted to ET; naive is ET
    wall time already; a plain date is returned as is."""
    if isinstance(as_of, dt.datetime):  # before `date`: datetime subclasses it
        if as_of.tzinfo is not None:
            return market_today(as_of)
        return as_of.date()
    return as_of


def expected_session(as_of) -> dt.date | None:
    """The last NYSE session strictly before `as_of`'s New York date -- not
    BDay, which would flag everything the day after a holiday. None outside
    the frozen calendar."""
    today = as_of_date(as_of)
    sessions = nyse_calendar().sessions(today - dt.timedelta(days=14),
                                        today - dt.timedelta(days=1))
    return sessions[-1] if sessions else None


def bar_date(ts: pd.Timestamp) -> dt.date:
    """A bar's market date: tz-aware -> New York; naive is a market date."""
    if ts.tzinfo is not None:
        ts = ts.tz_convert(_MARKET_TZ)
    return ts.date()


def last_bar_date(df) -> dt.date | None:
    """The last bar's market date. None for None, an empty frame or a frame
    without a DatetimeIndex."""
    if df is None or df.empty or not isinstance(df.index, pd.DatetimeIndex):
        return None
    return bar_date(df.index[-1])


def _last_on_or_before(df, day: dt.date) -> dt.date | None:
    """The last bar dated on or before `day` (New York dates). Bars after
    `day` are ignored, so a historical `as_of` never sees the future."""
    last = last_bar_date(df)
    if last is None or last <= day:
        return last
    dates = [bar_date(ts) for ts in df.index]
    i = bisect.bisect_right(dates, day)
    return dates[i - 1] if i else None


def date_is_stale(last: dt.date, as_of, *, us_listed: bool) -> bool:
    expected = expected_session(as_of)
    if expected is None or last >= expected:
        return False
    if us_listed:
        return True
    lag = len(nyse_calendar().sessions(last + dt.timedelta(days=1), expected))
    return lag > NON_US_TOLERANCE_SESSIONS


def frame_is_stale(df, as_of, *, us_listed: bool) -> bool:
    last = _last_on_or_before(df, as_of_date(as_of))
    return last is not None and date_is_stale(last, as_of, us_listed=us_listed)


def stale_dates(ticker: str, df, as_of) -> tuple[dt.date, dt.date] | None:
    """`(last, expected)` when `ticker`'s frame is stale at `as_of`, else None."""
    last = _last_on_or_before(df, as_of_date(as_of))
    if last is None:
        return None
    if not date_is_stale(last, as_of, us_listed=is_alpaca_eligible(ticker)):
        return None
    return last, expected_session(as_of)


def missing_sessions(ticker: str, df, as_of) -> list[dt.date]:
    """The NYSE sessions a US-listed `ticker`'s frame should hold at `as_of` but
    does not: the last `MISSING_LOOKBACK_SESSIONS` sessions before `as_of`'s New
    York date, from the frame's first bar on. Empty for a non-US listing (other
    holidays), an empty frame, or outside the frozen calendar."""
    if last_bar_date(df) is None or not is_alpaca_eligible(ticker):
        return []
    today = as_of_date(as_of)
    if expected_session(today) is None:
        return []
    first = bar_date(df.index[0])
    # 2 calendar days per session leaves room for weekends and holidays
    sessions = nyse_calendar().sessions(today - dt.timedelta(days=2 * MISSING_LOOKBACK_SESSIONS),
                                        today - dt.timedelta(days=1))[-MISSING_LOOKBACK_SESSIONS:]
    recent = {bar_date(ts) for ts in df.index[-2 * MISSING_LOOKBACK_SESSIONS:]}
    return [s for s in sessions if s >= first and s not in recent]
