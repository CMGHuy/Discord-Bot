"""v260 B5: the US extended session (04:00-20:00 ET on NYSE sessions; the
after-hours session ends 17:00 on an early-close day)."""
import datetime as dt

import pytest

from swingbot.core.market import session

ET = session.US_MARKET_TZ


def _et(y, m, d, h, mi=0):
    return dt.datetime(y, m, d, h, mi, tzinfo=ET)


@pytest.mark.parametrize("now,expected", [
    (_et(2026, 12, 2, 3, 59), False),     # Wednesday, before pre-market
    (_et(2026, 12, 2, 4, 0), True),
    (_et(2026, 12, 2, 19, 59), True),
    (_et(2026, 12, 2, 20, 0), False),
    (_et(2026, 12, 5, 12, 0), False),     # Saturday
    (_et(2026, 11, 26, 12, 0), False),    # Thanksgiving, full holiday
    (_et(2026, 12, 25, 12, 0), False),    # Christmas, full holiday
    (_et(2026, 11, 27, 16, 59), True),    # day after Thanksgiving, early close
    (_et(2026, 11, 27, 17, 0), False),
    (_et(2026, 12, 24, 9, 0), True),      # Christmas Eve, early close
    (_et(2026, 12, 24, 18, 0), False),
])
def test_extended_session_window(now, expected):
    assert session.is_extended_session_open(now) is expected


def test_a_utc_instant_is_read_in_new_york_time():
    # 22:00 UTC on 2026-11-27 is 17:00 EST, after an early close's after-hours.
    assert session.is_extended_session_open(dt.datetime(2026, 11, 27, 22, 0, tzinfo=dt.timezone.utc)) is False
    assert session.is_extended_session_open(dt.datetime(2026, 11, 27, 21, 59, tzinfo=dt.timezone.utc)) is True


def test_is_tape_open_keeps_ignoring_early_closes():
    assert session.is_tape_open(_et(2026, 11, 27, 18, 0)) is True
    assert session.EARLY_CLOSE_TAPE_CLOSE == dt.time(17, 0)
