"""get_next_earnings_datetime -- the timezone-aware companion to
get_next_earnings_date, added for the Watchlist Earnings calendar.

No prior test file existed for events.py; get_next_earnings_date itself is
only exercised indirectly today (tests/admin/test_api_v1_watchlist.py,
tests/edge/gate tests). This covers the new function directly since it
carries real timezone-conversion logic worth verifying on its own.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from swingbot.core.market import events


def _earnings_index(*timestamps: dt.datetime) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(timestamps, name="Earnings Date")


_EDT = dt.timezone(dt.timedelta(hours=-4))


def _days_ahead(days: int) -> dt.datetime:
    """16:00 EDT, `days` calendar days from today -- always in the future."""
    day = dt.datetime.now(_EDT).date() + dt.timedelta(days=days)
    return dt.datetime(day.year, day.month, day.day, 16, 0, tzinfo=_EDT)


def _frame(*timestamps: dt.datetime) -> pd.DataFrame:
    # A real yfinance response always carries EPS Estimate/Reported EPS/
    # Surprise(%) columns. This matters here, not just for realism: a
    # DataFrame with an index but ZERO columns reports .empty == True
    # regardless of index length (df.size == len(index) * len(columns)),
    # which silently swallowed every entry the first time this fixture was
    # written with no columns at all.
    return pd.DataFrame({"EPS Estimate": [1.0] * len(timestamps)},
                        index=_earnings_index(*timestamps))


class _FakeTicker:
    def __init__(self, frame: pd.DataFrame):
        self._frame = frame

    def get_earnings_dates(self, limit=6):
        return self._frame


@pytest.fixture(autouse=True)
def not_an_etf(monkeypatch):
    monkeypatch.setattr(events, "is_etf", lambda t: False)


@pytest.fixture(autouse=True)
def clean_cache():
    """`_earnings_datetime_cache` is a module-level dict with a 6h TTL --
    real across every test in this process, not per-test. Every test here
    uses "AAPL", so without this the second test to run would see the
    first test's cached result instead of exercising its own fake ticker."""
    events._earnings_datetime_cache.clear()
    events._earnings_datetimes_cache.clear()
    yield
    events._earnings_datetime_cache.clear()
    events._earnings_datetimes_cache.clear()


def test_get_earnings_datetimes_keeps_past_and_future_sorted(monkeypatch):
    tz = dt.timezone(dt.timedelta(hours=-4))
    past, future = dt.datetime(2026, 7, 30, 16, tzinfo=tz), dt.datetime(2026, 10, 29, 16, tzinfo=tz)
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(_frame(future, past)))
    assert events.get_earnings_datetimes("AAPL") == [past, future]


def test_get_earnings_datetimes_is_cached(monkeypatch):
    calls, tz = [], dt.timezone(dt.timedelta(hours=-4))
    def fake(symbol):
        calls.append(symbol)
        return _FakeTicker(_frame(dt.datetime(2026, 10, 29, 16, tzinfo=tz)))
    monkeypatch.setattr(events.yf, "Ticker", fake)
    events.get_earnings_datetimes("AAPL"); events.get_earnings_datetimes("AAPL")
    assert calls == ["AAPL"]


@pytest.fixture(autouse=True)
def one_candidate(monkeypatch):
    # candidate_symbols normally yields format variants; pin it to the
    # ticker itself so tests control exactly one yfinance call.
    monkeypatch.setattr(events, "candidate_symbols", lambda t: [t])


def test_returns_the_nearest_future_timestamp(monkeypatch):
    tz = dt.timezone(dt.timedelta(hours=-4))  # America/New_York, EDT
    past = dt.datetime(2020, 1, 1, 16, 0, tzinfo=tz)
    near_future = _days_ahead(30)
    far_future = _days_ahead(120)
    frame = _frame(far_future, past, near_future)  # deliberately unsorted
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(frame))

    result = events.get_next_earnings_datetime("AAPL")

    assert result == near_future


def test_returns_none_when_every_entry_is_in_the_past(monkeypatch):
    tz = dt.timezone(dt.timedelta(hours=-4))
    frame = _frame(dt.datetime(2020, 1, 1, 16, 0, tzinfo=tz))
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(frame))

    assert events.get_next_earnings_datetime("AAPL") is None


def test_returns_none_when_yfinance_has_nothing(monkeypatch):
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(pd.DataFrame()))

    assert events.get_next_earnings_datetime("AAPL") is None


def test_returns_none_for_an_etf(monkeypatch):
    monkeypatch.setattr(events, "is_etf", lambda t: True)

    def boom(symbol):
        raise AssertionError("must not fetch calendar data for an ETF")

    monkeypatch.setattr(events.yf, "Ticker", boom)

    assert events.get_next_earnings_datetime("SPY") is None


def test_a_fetch_exception_is_swallowed(monkeypatch):
    def boom(symbol):
        raise RuntimeError("network hiccup")

    monkeypatch.setattr(events.yf, "Ticker", boom)

    assert events.get_next_earnings_datetime("AAPL") is None


def test_the_returned_datetime_converts_correctly_to_utc(monkeypatch):
    # 16:00 EDT (UTC-4) is 20:00 UTC -- the exact AAPL case from manual
    # verification against the real yfinance API.
    tz = dt.timezone(dt.timedelta(hours=-4))
    upcoming = _days_ahead(30)
    frame = _frame(upcoming)
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(frame))

    result = events.get_next_earnings_datetime("AAPL")

    assert result.astimezone(dt.timezone.utc) == dt.datetime(
        upcoming.year, upcoming.month, upcoming.day, 20, 0, tzinfo=dt.timezone.utc)


# --- caching: the fix for the 23s watchlist load ---------------------------

def test_a_second_call_within_the_ttl_does_not_refetch(monkeypatch):
    calls = []

    def spy(symbol):
        calls.append(symbol)
        raise RuntimeError("no data")

    monkeypatch.setattr(events.yf, "Ticker", spy)

    events.get_next_earnings_datetime("AAPL")
    events.get_next_earnings_datetime("AAPL")

    assert len(calls) == 1


def test_a_cached_none_is_still_a_cache_hit(monkeypatch):
    # None is a real, valid cached result ("checked, nothing found") --
    # confirming it doesn't fall through the cache's own truthiness check
    # and refetch every time.
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(pd.DataFrame()))
    events.get_next_earnings_datetime("AAPL")

    def boom(symbol):
        raise AssertionError("must not refetch a cached None")

    monkeypatch.setattr(events.yf, "Ticker", boom)
    assert events.get_next_earnings_datetime("AAPL") is None


def test_peek_returns_not_cached_before_anything_has_been_fetched():
    assert events.peek_cached_earnings_datetime("AAPL") is events._NOT_CACHED


def test_peek_returns_the_cached_value_without_fetching(monkeypatch):
    tz = dt.timezone(dt.timedelta(hours=-4))
    upcoming = _days_ahead(30)
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(_frame(upcoming)))
    events.get_next_earnings_datetime("AAPL")  # populates the cache

    def boom(symbol):
        raise AssertionError("peek must never fetch")

    monkeypatch.setattr(events.yf, "Ticker", boom)
    assert events.peek_cached_earnings_datetime("AAPL") == upcoming


def test_warm_earnings_cache_background_populates_the_cache(monkeypatch):
    tz = dt.timezone(dt.timedelta(hours=-4))
    upcoming = _days_ahead(30)
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(_frame(upcoming)))

    thread = events.warm_earnings_cache_background(["AAPL"])
    thread.join(timeout=5)

    assert events.peek_cached_earnings_datetime("AAPL") == upcoming


def test_warm_earnings_cache_background_survives_a_failing_ticker(monkeypatch):
    # One bad symbol in the batch must not stop the rest, and must not
    # raise on the daemon thread where nothing would ever see it.
    def boom(symbol):
        raise RuntimeError("network hiccup")

    monkeypatch.setattr(events.yf, "Ticker", boom)

    thread = events.warm_earnings_cache_background(["AAPL", "MSFT"])
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert events.peek_cached_earnings_datetime("AAPL") is None
    assert events.peek_cached_earnings_datetime("MSFT") is None


@pytest.mark.parametrize("frame, expected", [
    (None, ([], True)),
    (pd.DataFrame(), ([], True)),
])
def test_walk_dates_reports_an_answered_empty_lookup(monkeypatch, frame, expected):
    monkeypatch.setattr(events.yf, "Ticker", lambda symbol: _FakeTicker(frame))

    assert events._walk_dates(["AAPL"]) == expected


def test_walk_dates_reports_no_answer_when_every_candidate_raises(monkeypatch):
    def boom(symbol):
        raise RuntimeError("network hiccup")

    monkeypatch.setattr(events.yf, "Ticker", boom)

    assert events._walk_dates(["AAPL", "AAPL.US"]) == ([], False)
