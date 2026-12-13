"""v267 § 5: daily_delta._today_ny is today's trade date under 23x5."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata import daily_delta as dd
from swingbot.core.marketdata import freshness_dates

NY = session.US_MARKET_TZ


def _pin(monkeypatch, model, m, d, hh, mm=0):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    at = dt.datetime(2026, m, d, hh, mm, tzinfo=NY).astimezone(dt.timezone.utc)
    monkeypatch.setattr(dd, "_utc_now", lambda: at)


@pytest.mark.parametrize("when, trade, calendar", [
    ((12, 7, 21, 30), dt.date(2026, 12, 8), dt.date(2026, 12, 7)),    # Monday night: Tuesday's trade date
    ((12, 6, 21, 30), dt.date(2026, 12, 7), dt.date(2026, 12, 6)),    # Sunday night: Monday's
    ((12, 7, 20, 30), dt.date(2026, 12, 7), dt.date(2026, 12, 7)),    # pause: the calendar date
    ((12, 11, 21, 0), dt.date(2026, 12, 11), dt.date(2026, 12, 11)),  # Friday night, closed
    ((10, 16, 16, 30), dt.date(2026, 10, 16), dt.date(2026, 10, 16)), # V266-3's pinned instant
])
def test_today_is_the_trade_date_under_23x5_and_the_calendar_under_rth(monkeypatch, when,
                                                                       trade, calendar):
    _pin(monkeypatch, "23x5", *when)
    assert dd._today_ny() == trade
    _pin(monkeypatch, "rth", *when)
    assert dd._today_ny() == calendar


def test_the_crawl_wants_mondays_bar_from_monday_night(monkeypatch):
    _pin(monkeypatch, "23x5", 12, 7, 21, 30)
    assert freshness_dates.expected_session(dd._today_ny()) == dt.date(2026, 12, 7)
    _pin(monkeypatch, "rth", 12, 7, 21, 30)
    assert freshness_dates.expected_session(dd._today_ny()) == dt.date(2026, 12, 4)
