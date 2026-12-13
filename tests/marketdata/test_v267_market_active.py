"""v267 § 5: market activity on the v266 clock; rth keeps the old rule."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.admin import watchlist_rows
from swingbot.core.analytics import admin_snapshots
from swingbot.core.market import session
from swingbot.core.marketdata import data

NY = session.US_MARKET_TZ


def _et(m, d, hh, mm=0):
    return dt.datetime(2026, m, d, hh, mm, tzinfo=NY)


@pytest.fixture
def model(monkeypatch):
    def pin(value):
        monkeypatch.setattr(config, "SESSION_MODEL", value)
    pin("23x5")
    return pin


@pytest.mark.parametrize("now, active", [
    (_et(12, 6, 21, 30), True),     # Sunday 21:30: the week's first overnight
    (_et(12, 7, 2, 0), True),       # Monday 02:00 overnight
    (_et(12, 7, 10, 0), True),      # regular
    (_et(12, 7, 20, 30), False),    # the 20:00-21:00 pause
    (_et(12, 11, 20, 30), False),   # Friday after 20:00: the week is closed
    (_et(12, 12, 12, 0), False),    # Saturday
    (_et(11, 26, 12, 0), False),    # Thanksgiving
])
def test_23x5_activity_is_the_live_phase(model, now, active):
    assert data.is_us_market_active(now) is active


@pytest.mark.parametrize("now, active", [
    (_et(12, 6, 21, 30), False),
    (_et(12, 7, 2, 0), False),
    (_et(12, 7, 5, 0), True),
    (_et(12, 7, 19, 59), True),
    (_et(12, 7, 20, 30), False),
    (_et(11, 26, 12, 0), True),     # the old weekday rule knows no holidays
])
def test_rth_keeps_the_old_weekday_rule(model, now, active):
    model("rth")
    assert data.is_us_market_active(now) is active


def test_a_caller_sees_the_overnight_as_live(model, monkeypatch):
    monkeypatch.setattr(session, "is_market_live", lambda now=None: True)
    monkeypatch.setattr(watchlist_rows, "peek_cached_batch_price", lambda tickers: {"AAPL": 101.5})
    assert watchlist_rows._live_overlay(["AAPL"]) == {"AAPL": 101.5}


@pytest.mark.parametrize("now, expected", [
    (_et(12, 7, 10, 0), dt.date(2026, 12, 4)),     # Monday before the close: Friday's bar
    (_et(12, 7, 17, 0), dt.date(2026, 12, 4)),     # Monday's bar still within the grace
    (_et(12, 7, 20, 30), dt.date(2026, 12, 7)),    # pause: Monday's bar is due
    (_et(12, 7, 22, 0), dt.date(2026, 12, 7)),     # Tuesday's overnight
    (_et(12, 8, 2, 0), dt.date(2026, 12, 7)),
    (_et(12, 6, 21, 30), dt.date(2026, 12, 4)),    # Sunday night
    (_et(11, 27, 15, 0), dt.date(2026, 11, 25)),   # half day, after its 13:00 close
])
@pytest.mark.parametrize("value", ["23x5", "rth"])
def test_expected_bar_date_agrees_in_both_models(model, value, now, expected):
    model(value)
    assert admin_snapshots.expected_bar_date(now) == expected
