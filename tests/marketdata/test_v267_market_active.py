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


@pytest.mark.parametrize("now, priced", [
    (_et(12, 6, 21, 30), False),    # Sunday night: overnight, no feed prices it
    (_et(12, 7, 2, 0), False),      # Monday 02:00 overnight
    (_et(12, 7, 5, 0), True),       # premarket
    (_et(12, 7, 10, 0), True),      # regular
    (_et(12, 7, 19, 0), True),      # after-hours
    (_et(12, 7, 20, 30), False),    # the pause
    (_et(11, 26, 12, 0), False),    # Thanksgiving
])
def test_23x5_priced_session_is_live_but_not_overnight(model, now, priced):
    assert data.is_priced_session_active(now) is priced


@pytest.mark.parametrize("now", [_et(12, 7, 2, 0), _et(12, 7, 5, 0), _et(12, 7, 20, 30),
                                 _et(11, 26, 12, 0)])
def test_rth_priced_session_is_the_old_weekday_rule(model, now):
    model("rth")
    assert data.is_priced_session_active(now) is data._tape_hours_active(now)


@pytest.fixture
def clock(monkeypatch):
    """Pin the one clock's "now" for callers that take no `now` argument."""
    real = session.now_et

    def pin(at):
        monkeypatch.setattr(session, "now_et", lambda now=None: real(at if now is None else now))
    return pin


@pytest.fixture
def overlay(monkeypatch):
    warmed = []
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(watchlist_rows, "peek_cached_batch_price", lambda tickers: {"AAPL": 101.5})
    monkeypatch.setattr(watchlist_rows, "warm_batch_price_cache_background", warmed.extend)
    return warmed


def test_page_views_neither_read_nor_warm_quotes_overnight(model, clock, overlay):
    clock(_et(12, 7, 2, 0))
    assert watchlist_rows._live_overlay(["AAPL", "MSFT"]) == {}
    assert overlay == []


def test_page_views_overlay_and_warm_in_the_day_session(model, clock, overlay):
    clock(_et(12, 7, 10, 0))
    assert watchlist_rows._live_overlay(["AAPL", "MSFT"]) == {"AAPL": 101.5}
    assert overlay == ["MSFT"]


def test_the_layer_overlay_does_not_warm_overnight(model, clock, monkeypatch):
    from swingbot.admin import freshness
    monkeypatch.setattr(freshness, "cached_quotes", lambda t: {})
    monkeypatch.setattr(freshness, "warm_quotes_background",
                        lambda t, **k: pytest.fail("warmed overnight"))
    clock(_et(12, 7, 2, 0))
    assert watchlist_rows._layer_overlay(["AAPL"]) == ({}, {})


def test_daily_bars_keep_the_long_window_overnight(model, clock, monkeypatch, tmp_path):
    import os
    import time
    from swingbot.admin import freshness
    from swingbot.core.marketdata import data_store
    path = tmp_path / "AAPL.csv"
    path.write_text("Date,Close\n")
    old = time.time() - 120
    os.utime(path, (old, old))
    monkeypatch.setattr(data_store, "cache_path", lambda t, i, base_dir=None: str(path))
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_ADMIN_S", 60)
    monkeypatch.setattr(config, "SCAN_CACHE_MAX_AGE_HOURS", 6)
    clock(_et(12, 7, 2, 0))
    assert freshness._daily_stale("AAPL") is False     # a 2-minute-old file, 6 h window
    clock(_et(12, 7, 10, 0))
    assert freshness._daily_stale("AAPL") is True      # the 60 s page window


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
