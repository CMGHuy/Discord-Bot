"""v260 B2: scan telemetry counts cache hits as `cache` and last-good answers
as `stale`; `none` is a ticker with no price at all. The rates ignore both."""
import threading
import time
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters, layer
from swingbot.core.marketdata.shared.kinds import Entry, QuoteDetail
from swingbot.core.scanning import fetch, telemetry


class _InlinePool:
    def __init__(self, max_workers=None, mp_context=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future
        fut = Future()
        try:
            fut.set_result(fn(*args))
        except Exception as exc:
            fut.set_exception(exc)
        return fut


def _entry(sym, outcome, price=190.0):
    now = datetime.now(timezone.utc)
    quote = QuoteDetail(symbol=sym, price=price, trade_at=now, bid=None, ask=None,
                        quote_at=None, source="alpaca-iex")
    return Entry(value=quote, fetched_at=now, source="alpaca", outcome=outcome)


@pytest.fixture(autouse=True)
def live_path(monkeypatch):
    """The real get_current_price_batch over a faked layer, run inline."""
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(data, "_batch_labels", threading.local())
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlinePool)
    monkeypatch.setattr(counters, "merge", lambda rows: None)
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    fetch.reset_fetch_stats()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def entries(monkeypatch):
    held: dict = {}
    monkeypatch.setattr(layer, "get",
                        lambda kind, symbols, fetch_fn, **kw: {s: held[s] for s in symbols if s in held})
    return held


def _counts():
    return fetch.fetch_stats()["price_sources"]


def test_price_source_keys_add_cache_and_stale_before_none():
    assert fetch._PRICE_SOURCE_KEYS == (
        "alpaca", "yfinance", "yfinance-fallback", "yfinance-old-print", "cache", "stale", "none")
    assert set(_counts()) == set(fetch._PRICE_SOURCE_KEYS)


def test_a_layer_hit_counts_as_cache(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries["AAPL"] = _entry("AAPL", "hit")
    assert fetch._fetch_live_prices(["AAPL"]) == {"AAPL": 190.0}
    assert _counts()["cache"] == 1 and _counts()["none"] == 0


def test_a_miss_answered_by_alpaca_counts_alpaca(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: "alpaca")
    entries["AAPL"] = _entry("AAPL", "fetched")
    fetch._fetch_live_prices(["AAPL"])
    assert _counts()["alpaca"] == 1 and _counts()["cache"] == 0


def test_a_last_good_fallback_counts_as_stale(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert fetch._fetch_live_prices(["MSFT"]) == {"MSFT": 410.0}
    assert _counts()["stale"] == 1 and _counts()["none"] == 0


def test_a_ninety_two_hit_batch_no_longer_reads_none(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    symbols = [f"T{i:02d}" for i in range(92)]
    entries.update({s: _entry(s, "hit") for s in symbols})
    assert len(fetch._fetch_live_prices(symbols)) == 92
    assert _counts()["cache"] == 92 and _counts()["none"] == 0


def test_the_only_none_is_a_ticker_with_no_price(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries["AAPL"] = _entry("AAPL", "hit")
    assert fetch._fetch_live_prices(["AAPL", "ZZZZ"]) == {"AAPL": 190.0}
    assert (_counts()["cache"], _counts()["none"]) == (1, 1)


def test_old_print_and_fallback_rates_over_a_cache_only_scan_are_none(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries.update({s: _entry(s, "hit") for s in ("AAPL", "MSFT")})
    fetch._fetch_live_prices(["AAPL", "MSFT"])
    assert telemetry.old_print_rate(_counts()) is None
    assert telemetry.fallback_rate([_counts()]) is None


def test_the_worker_path_carries_cache_and_stale_through_the_counts_merge(monkeypatch):
    rows = [("2026-12-03T14:00:00+00:00", "alpaca", "quote", "SCAN", "fetched", 1)]
    merged = []
    monkeypatch.setattr(fetch, "get_current_price_batch",
                        lambda tickers: {"AAPL": 190.0, "MSFT": 410.0, "NVDA": 120.0})
    monkeypatch.setattr(fetch, "price_batch_sources",
                        lambda: {"AAPL": "cache", "MSFT": "stale", "NVDA": "alpaca"})
    monkeypatch.setattr(router, "last_source", lambda t: "yfinance")
    monkeypatch.setattr(counters, "snapshot_and_clear", lambda: list(rows))
    monkeypatch.setattr(counters, "merge", merged.extend)
    fetch._fetch_live_prices(["AAPL", "MSFT", "NVDA"])
    assert merged == rows
    counts = _counts()
    assert (counts["cache"], counts["stale"], counts["alpaca"], counts["yfinance"]) == (1, 1, 1, 0)
    assert "__counts__" not in counts


def test_an_unlabelled_price_falls_back_to_the_router(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"AAPL": 190.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {})
    monkeypatch.setattr(router, "last_source", lambda t: "yfinance-old-print")
    fetch._fetch_live_prices(["AAPL"])
    assert _counts()["yfinance-old-print"] == 1


def test_a_spot_label_still_lands_in_none(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"XAUUSD": 2400.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {"XAUUSD": "spot"})
    fetch._fetch_live_prices(["XAUUSD"])
    assert _counts()["none"] == 1


def test_the_pooled_fallback_rate_does_not_shift_when_old_and_new_rows_mix():
    daily = {"alpaca": 40, "yfinance-fallback": 4}
    old_row = {"alpaca": 8, "yfinance-fallback": 2, "yfinance-old-print": 1, "none": 81}
    new_row = {"alpaca": 8, "yfinance-fallback": 2, "yfinance-old-print": 1,
               "cache": 79, "stale": 2, "none": 0}
    old_only = telemetry.fallback_rate([daily, old_row, daily, old_row])
    mixed = telemetry.fallback_rate([daily, old_row, daily, new_row])
    assert mixed == old_only
    assert telemetry.old_print_rate(new_row) == telemetry.old_print_rate(old_row)


def test_the_risk_page_pooled_rate_is_the_same_over_mixed_rows(monkeypatch):
    from swingbot.admin.api_v1 import risk
    monkeypatch.setattr(router, "stats", lambda: {"breaker_open": False})
    daily = {"alpaca": 40, "yfinance-fallback": 4}
    old_row = {"data_sources": daily, "price_sources": {"alpaca": 8, "yfinance-fallback": 2, "none": 82}}
    new_row = {"data_sources": daily,
               "price_sources": {"alpaca": 8, "yfinance-fallback": 2, "cache": 80, "stale": 2, "none": 0}}
    before = risk._data_sources_summary([old_row, old_row])["fallback_rate"]
    after = risk._data_sources_summary([old_row, new_row])["fallback_rate"]
    assert before == after == round(12 / 108, 4)   # (4+2+4+2) / (44+10+44+10)
