"""v262 V262-10: the live-price phase on the async path; quote ages."""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters
from swingbot.core.scanning import fetch, fetch_async, scan_run

T0 = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(fetch, "_utcnow", lambda: T0)
    yield
    async_mode.reset_warned()


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        async_mode.reset_warned()
    return set_mode


@pytest.fixture
def worker(monkeypatch):
    """The spawned live-price worker, faked: every ticker priced 2400 by
    yfinance, quoted 90 s before T0. Records (fn, chunk) per call."""
    calls = []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        chunk = list(args[0])
        calls.append((fn, chunk))
        sources = {t: "yfinance" for t in chunk}
        sources["__counts__"] = []
        sources["__quote_at__"] = {t: (T0 - timedelta(seconds=90)).isoformat() for t in chunk}
        return {t: 2400.0 for t in chunk}, sources
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    return calls


@pytest.fixture
def live(monkeypatch):
    seen = []

    def fake_live(tickers):
        seen.append(list(tickers))
        return ({"AAPL": 1.0, "MSFT": 2.0}, {"AAPL": "alpaca", "MSFT": "cache"},
                {"AAPL": T0 - timedelta(seconds=30), "MSFT": None})
    monkeypatch.setattr(fetch_async, "live_prices", fake_live)
    return seen


def test_async_prices_plain_tickers_in_process_and_spot_on_the_worker(mode, worker, live):
    mode("on")
    fetch.reset_fetch_stats()
    prices = fetch._fetch_live_prices(["AAPL", "XAUUSD", "MSFT"])
    assert live == [["AAPL", "MSFT"]]
    assert worker == [(fetch._price_batch_with_sources, ["XAUUSD"])]
    assert prices == {"AAPL": 1.0, "MSFT": 2.0, "XAUUSD": 2400.0}
    counts = fetch.fetch_stats()["price_sources"]
    assert (counts["alpaca"], counts["cache"], counts["yfinance"], counts["none"]) == (1, 1, 1, 0)
    assert sorted(fetch.live_quote_ages()) == [30.0, 90.0]


def test_async_without_spot_never_spawns(mode, live, monkeypatch):
    mode("on")
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("spawned"))
    fetch.reset_fetch_stats()
    assert fetch._fetch_live_prices(["AAPL", "MSFT"]) == {"AAPL": 1.0, "MSFT": 2.0}


def test_a_sync_fallback_sends_the_whole_chunk_to_the_worker(mode, worker, monkeypatch):
    mode("on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)
    monkeypatch.setattr(fetch_async, "live_prices", lambda t: pytest.fail("async after fallback"))
    fetch.reset_fetch_stats()
    assert fetch._fetch_live_prices(["AAPL", "XAUUSD"]) == {"AAPL": 2400.0, "XAUUSD": 2400.0}
    assert worker == [(fetch._price_batch_with_sources, ["AAPL", "XAUUSD"])]


def test_off_mode_keeps_the_worker_and_reads_its_quote_times(mode, worker, monkeypatch):
    mode("off")
    monkeypatch.setattr(fetch_async, "live_prices", lambda t: pytest.fail("async while off"))
    fetch.reset_fetch_stats()
    fetch._fetch_live_prices(["AAPL", "MSFT"])
    assert fetch.live_quote_ages() == [90.0, 90.0]
    assert "__quote_at__" not in fetch.fetch_stats()["price_sources"]


def test_ages_reset_on_every_call_and_skip_unknown_times(mode, worker, monkeypatch):
    mode("off")
    fetch._fetch_live_prices(["AAPL"])
    assert fetch.live_quote_ages() == [90.0]
    assert fetch._fetch_live_prices([]) == {}
    assert fetch.live_quote_ages() == []
    assert fetch._ages({"A": None, "B": T0 + timedelta(seconds=5), "C": T0 - timedelta(seconds=2)},
                       T0) == [0.0, 2.0]


def test_take_quote_times_pops_and_parses(monkeypatch):
    sources = {"AAPL": "alpaca", "__quote_at__": {"AAPL": T0.isoformat(), "MSFT": None}}
    assert fetch._take_quote_times(sources) == {"AAPL": T0, "MSFT": None}
    assert sources == {"AAPL": "alpaca"}
    assert fetch._take_quote_times({}) == {}


def test_the_sync_worker_ships_each_prices_quote_time(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"AAPL": 1.0, "MSFT": 2.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {})
    monkeypatch.setattr(fetch, "price_batch_quote_times", lambda: {"AAPL": T0, "ZZZ": T0})
    monkeypatch.setattr(router, "last_source", lambda t: "alpaca")
    monkeypatch.setattr(counters, "snapshot_and_clear", lambda: [])
    prices, sources = fetch._price_batch_with_sources(["AAPL", "MSFT"])
    assert prices == {"AAPL": 1.0, "MSFT": 2.0}
    assert sources["__quote_at__"] == {"AAPL": T0.isoformat(), "MSFT": None}
    assert (sources["AAPL"], sources["MSFT"], sources["__counts__"]) == ("alpaca", "alpaca", [])


def test_the_scan_begins_an_md_loop_scan_and_passes_quote_ages():
    source = inspect.getsource(scan_run._sync_run_scan)
    reset = source.index("fetch.reset_fetch_stats()")
    begin = source.index("md_loop.begin_scan()")
    crawl = source.index("fetch._crawl_latest_data(")
    live = source.index('_finish_phase("live_prices")')
    quotes = source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
    assert reset < begin < crawl < live < quotes


def test_an_unexpected_async_exception_leaves_the_chunk_unpriced(mode, monkeypatch):
    mode("on")

    def boom(tickers):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(fetch_async, "live_prices", boom)
    prices, sources, times = fetch._live_chunk(["AAPL", "MSFT"], 60)
    assert (prices, sources, times) == ({}, {}, {})
