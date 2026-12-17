"""v262 V262-11: cold chunks and the sector frame sites on the async path."""
from __future__ import annotations

import inspect

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.scanning import fetch, fetch_async, scan_run


def _frame(source="alpaca"):
    df = pd.DataFrame({"Close": [1.0]})
    df.attrs["source"] = source
    return df


def _spot_frame():
    """What _spot_daily_worker hands back: the attrs _log_spot_outcome reads."""
    df = _frame("spot")
    df.attrs.update(spot_ratio=1.0, spot_price=2400.0, spot_underlying="GC=F", futures_price=2400.0)
    return df


@pytest.fixture(autouse=True)
def _scan(monkeypatch):
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
    monkeypatch.setattr(config, "BATCH_FETCH_CHUNK_SIZE", 100)
    monkeypatch.setattr(fetch, "_with_cached_depth", lambda ticker, df: df)
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda t: _frame("cache") if t == "WARM" else None)
    fetch.reset_fetch_stats()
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
def frames(monkeypatch):
    """fetch_async.daily_frames, faked: answers every ticker but MISSING."""
    seen = []

    def fake(tickers, period):
        seen.append((list(tickers), period))
        return {t: _frame() for t in tickers if t != "MISSING"}
    monkeypatch.setattr(fetch_async, "daily_frames", fake)
    return seen


@pytest.fixture
def spawned(monkeypatch):
    """fetch._run_bounded, faked: records (worker, args) and answers like it."""
    calls = []

    def fake(fn, args, timeout_seconds, label):
        calls.append((fn, args))
        if fn is fetch._fetch_one_ticker:
            return args[0], _frame("yfinance")
        if fn is fetch._spot_daily_worker:
            return _spot_frame(), ""
        if fn is fetch._timed_daily_batch:
            return {t: _frame() for t in args[0]}, 0.5
        pytest.fail(f"unexpected worker {fn}")
    monkeypatch.setattr(fetch, "_run_bounded", fake)
    return calls


def test_async_crawl_fetches_the_cold_tickers_in_one_async_batch(mode, frames, spawned):
    mode("on")
    out = fetch._crawl_latest_data(["WARM", "AAPL", "MSFT"])
    assert set(out) == {"WARM", "AAPL", "MSFT"}
    assert frames == [(["AAPL", "MSFT"], config.DEFAULT_HISTORY_PERIOD)]
    assert spawned == []
    stats = fetch.fetch_stats()["cold_fetch_s"]
    assert len(stats) == 1 and stats[0] >= 0


def test_async_batches_follow_the_chunk_size(mode, frames, spawned, monkeypatch):
    mode("on")
    monkeypatch.setattr(config, "BATCH_FETCH_CHUNK_SIZE", 2)
    fetch._fetch_cold_frames(["A", "B", "C"])
    assert [t for t, _ in frames] == [["A", "B"], ["C"]]
    assert len(fetch.fetch_stats()["cold_fetch_s"]) == 2


def test_a_ticker_the_batch_missed_falls_back_to_the_spawned_single_fetch(mode, frames, spawned):
    mode("on")
    pairs = fetch._fetch_cold_frames(["AAPL", "MISSING"])
    assert [t for t, df in pairs if df is not None] == ["AAPL", "MISSING"]
    assert spawned == [(fetch._fetch_one_ticker, ("MISSING",))]


def test_sector_frames_take_the_async_batch(mode, frames, spawned):
    mode("on")
    out = fetch._fetch_frames(["WARM", "XLK", "XLF"])
    assert set(out) == {"WARM", "XLK", "XLF"}
    assert frames == [(["XLK", "XLF"], config.DEFAULT_HISTORY_PERIOD)]
    assert spawned == []


def test_both_scan_sector_sites_go_through_fetch_frames():
    assert "fetch._fetch_frames(etfs)" in inspect.getsource(scan_run._short_reference)
    assert "fetch._fetch_frames(needed_sector_etfs)" in inspect.getsource(scan_run._sync_run_scan)


def test_spot_metals_keep_the_spawned_worker_in_async_mode(mode, frames, spawned):
    mode("on")
    out = fetch._crawl_latest_data(["XAUUSD", "AAPL"])
    assert set(out) == {"XAUUSD", "AAPL"}
    assert spawned == [(fetch._spot_daily_worker, ("XAUUSD", config.DEFAULT_HISTORY_PERIOD))]
    assert frames == [(["AAPL"], config.DEFAULT_HISTORY_PERIOD)]


@pytest.mark.parametrize("value,fallback", [("off", False), ("shadow", False), ("on", True)])
def test_off_shadow_and_a_sync_fallback_keep_the_spawned_batch(mode, frames, spawned, monkeypatch,
                                                                value, fallback):
    mode(value)
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: fallback)
    fetch._fetch_cold_frames(["AAPL", "MSFT"])
    assert frames == []
    assert spawned == [(fetch._timed_daily_batch, (["AAPL", "MSFT"], config.DEFAULT_HISTORY_PERIOD))]
    assert fetch.fetch_stats()["cold_fetch_s"] == [0.5]


def test_an_unexpected_async_exception_leaves_the_cold_chunk_empty(mode, monkeypatch):
    mode("on")

    def boom(chunk, period):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(fetch_async, "daily_frames", boom)
    assert fetch._cold_chunk(["AAPL"], "2y", 60) == {}
