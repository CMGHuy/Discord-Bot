"""v262 V262-13: shadow wiring -- uncached tier-5 refetch on md_loop, buckets,
denied requests, async_diffs with its tally row, the daily cold sample."""
from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.scanning import async_shadow, fetch, fetch_async, scan_run
from swingbot.core.scanning.async_shadow import QuotePoint

UTC = timezone.utc
SYNC_AT = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)          # Thu 13:00 ET
T = datetime(2026, 12, 3, 18, 0, 1, tzinfo=UTC)
TICKERS = ["A", "B", "SAP.DE"]


def _bars(n=25, source=None):
    idx = pd.bdate_range(end="2026-12-03", periods=n)
    close = 124.0 - np.arange(n)[::-1]
    df = pd.DataFrame({"Open": close - 0.5, "High": close + 1.0, "Low": close - 1.0,
                       "Close": close, "Volume": np.full(n, 1_000_000.0)}, index=idx)
    if source:
        df.attrs["source"] = source
    return df


def _detail(ticker, price, at):
    return QuoteDetail(symbol=ticker, price=price, trade_at=at, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


class FakeShadowClient:
    def __init__(self):
        self.quotes, self.frames, self.raise_on, self.calls = {}, {}, {}, []

    async def latest_quote_answers(self, tickers, max_trade_age_s):
        self.calls.append(("quotes", list(tickers)))
        if "quotes" in self.raise_on:
            raise self.raise_on["quotes"]
        return {t: q for t, q in self.quotes.items() if t in tickers}, frozenset()

    async def daily_bars(self, tickers, period):
        self.calls.append(("bars", list(tickers), period))
        return {t: self.frames[t].copy() for t in tickers if t in self.frames}


def _set_mode(monkeypatch, value):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
    async_mode.reset_warned()


@pytest.fixture
def log_rows(tmp_path, monkeypatch):
    path = str(tmp_path / "async_shadow.jsonl")
    monkeypatch.setattr(async_shadow, "SHADOW_LOG_PATH", path)
    fetch_async.reset_shadow()

    def read():
        async_shadow.close_writers()
        try:
            with open(path, encoding="utf-8") as fh:
                return [json.loads(line) for line in fh]
        except FileNotFoundError:
            return []
    yield read
    async_shadow.close_writers()
    fetch_async.reset_shadow()
    async_mode.reset_warned()


@pytest.fixture
def client(monkeypatch, inline_md_loop, log_rows):
    fake = FakeShadowClient()
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: fake)
    monkeypatch.setattr(router, "split_alpaca",
                        lambda ts: ([t for t in ts if t != "SAP.DE"], [t for t in ts if t == "SAP.DE"]))
    _set_mode(monkeypatch, "shadow")
    return fake


def _drain():
    return fetch_async.shadow_telemetry()["async_diffs"]


def test_shadow_quotes_refetch_uncached_at_tier_5_and_tally(client, inline_md_loop):
    client.quotes = {"AAPL": _detail("AAPL", 100.0, T),
                     "MSFT": _detail("MSFT", 50.1, T + timedelta(seconds=2))}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None),
                               "MSFT": QuotePoint(50.0, "alpaca", T, None),
                               "SAP.DE": QuotePoint(9.0, "yfinance", T, None),
                               "NVDA": QuotePoint(None, None, None, None)})
    assert client.calls == [("quotes", ["AAPL", "MSFT"])]
    assert inline_md_loop.askers == [Asker.SCAN_SHADOW]
    counts = _drain()
    assert (counts["price_pairs_same"], counts["price_diffs"], counts["divergent"]) == (1, 0, 0)


def test_a_divergent_price_is_logged(client, log_rows):
    client.quotes = {"AAPL": _detail("AAPL", 101.0, T + timedelta(seconds=2))}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    assert _drain()["divergent"] == 1
    rows = [r for r in log_rows() if r["kind"] == "price"]
    assert [(r["ticker"], r["verdict"], r["reason"]) for r in rows] == [("AAPL", "divergent", "price")]


@pytest.mark.parametrize("exc,denied", [(alpaca_async.BudgetDenied("denied"), 1),
                                        (alpaca_async.AlpacaMiss("timeout"), 0)])
def test_a_denied_or_failed_request_is_skipped_never_retried(client, exc, denied):
    client.raise_on["quotes"] = exc
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    assert len(client.calls) == 1
    counts = _drain()
    assert (counts["denied"], counts["price_pairs_same"], counts["uncomparable"]) == (denied, 0, 0)


def test_shadow_frames_compare_alpaca_frames_in_their_buckets(client):
    client.frames = {"A": _bars(), "B": _bars(), "C": _bars()}
    sync = {"A": _bars(), "B": _bars(source="alpaca"), "C": _bars(source="yfinance"), "SAP.DE": _bars()}
    fetch_async.shadow_frames(sync, {t: df.attrs.get("source") for t, df in sync.items()}, "2y", SYNC_AT)
    assert client.calls == [("bars", ["A", "B"], "2y")]
    counts = _drain()
    assert (counts["frame_pairs_cache"], counts["frame_pairs_fetched"], counts["frame_diffs"]) == (1, 1, 0)


def test_a_completed_bar_diff_is_logged_with_bucket_and_source(client, log_rows):
    fresh = _bars()
    fresh.loc[pd.Timestamp("2026-11-20"), "Close"] += 0.02
    client.frames = {"B": fresh}
    fetch_async.shadow_frames({"B": _bars(source="alpaca")}, {"B": "alpaca"}, "2y", SYNC_AT)
    assert _drain()["frame_diffs"] == 1
    diff = next(r for r in log_rows() if r["kind"] == "frame")
    assert (diff["ticker"], diff["verdict"], diff["bucket"], diff["sync_source"]) == \
        ("B", "diff", "fetched", "alpaca")


def test_telemetry_drains_the_counts_and_logs_one_tally_row_per_scan(client, log_rows):
    client.quotes = {"AAPL": _detail("AAPL", 100.0, T)}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    first, second = fetch_async.shadow_telemetry(), fetch_async.shadow_telemetry()
    assert first["async_diffs"]["price_pairs_same"] == 1 and set(second["async_diffs"].values()) == {0}
    assert list(first["async_diffs"]) == list(async_shadow.TALLY_KEYS)
    assert [r["price_pairs_same"] for r in log_rows() if r["kind"] == "tally"] == [1, 0]


@pytest.mark.parametrize("value", ["off", "on"])
def test_outside_shadow_nothing_is_fetched_counted_or_reported(client, monkeypatch, value):
    _set_mode(monkeypatch, value)
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    fetch_async.shadow_frames({"A": _bars()}, {}, "2y", SYNC_AT)
    assert client.calls == [] and fetch_async.shadow_telemetry() == {}


def test_shadow_quotes_compares_a_copy_of_the_callers_points(client, monkeypatch):
    """The coroutine runs later on md_loop; the scan may clear or reuse its dict."""
    import asyncio
    import concurrent.futures
    from swingbot.core.marketdata import md_loop
    pending = []

    def deferred(fn, label):
        pending.append(fn)
        return concurrent.futures.Future()
    monkeypatch.setattr(md_loop, "submit", deferred)
    client.quotes = {"AAPL": _detail("AAPL", 100.0, T)}
    points = {"AAPL": QuotePoint(100.0, "alpaca", T, None)}
    fetch_async.shadow_quotes(points)
    points.clear()
    asyncio.run(pending[0]())
    assert _drain()["price_pairs_same"] == 1


@pytest.mark.parametrize("value", ["off", "on"])
def test_shadow_crawl_outside_shadow_neither_compares_nor_samples(client, monkeypatch, value):
    _set_mode(monkeypatch, value)
    monkeypatch.setattr(fetch_async, "_spawn_cold", lambda fn, *args: pytest.fail("cold sample started"))
    fetch_async.shadow_crawl(TICKERS, {"A": _bars()}, SYNC_AT, now=datetime(2026, 12, 3, 20, 5, tzinfo=UTC))
    assert client.calls == []


@pytest.fixture
def cold(client, monkeypatch):
    spawned = []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        spawned.append((fn, args))
        return {t: _bars(source="alpaca") for t in args[0]}, 0.4
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    monkeypatch.setattr(fetch_async, "_spawn_cold", lambda fn, *args: fn(*args))
    client.frames = {"A": _bars(), "B": _bars()}
    return spawned


def test_the_cold_sample_runs_once_per_session_from_15_00_et(cold, client, log_rows):
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=datetime(2026, 12, 3, 19, 30, tzinfo=UTC))   # 14:30 ET
    assert cold == []
    late = datetime(2026, 12, 3, 20, 5, tzinfo=UTC)                                                 # 15:05 ET
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=late)
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=late + timedelta(minutes=5))
    assert cold == [(fetch_async._shadow_cold_batch, (["A", "B"], config.DEFAULT_HISTORY_PERIOD, "SCAN_SHADOW"))]
    assert _drain()["frame_pairs_fetched"] == 2
    row = next(r for r in log_rows() if r["kind"] == "cold_sample")
    assert (row["tickers"], row["pairs"], row["diffs"]) == (2, 2, 0)


def test_the_cold_samples_sync_side_spends_the_shadow_tier(monkeypatch):
    seen = []
    monkeypatch.setattr(fetch, "_timed_daily_batch",
                        lambda tickers, period: seen.append(router.current_asker()) or ({}, 0.1))
    assert fetch_async._shadow_cold_batch(["A"], "1y", "SCAN_SHADOW") == ({}, 0.1)
    assert seen == [Asker.SCAN_SHADOW] and router.current_asker() is not Asker.SCAN_SHADOW


@pytest.mark.parametrize("value,handed", [("shadow", True), ("off", False)])
def test_live_prices_hand_the_served_quotes_to_the_shadow(monkeypatch, value, handed):
    _set_mode(monkeypatch, value)
    seen = []
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout_seconds, label: (
        {"AAPL": 100.0}, {"AAPL": "alpaca", "__counts__": [], "__quote_at__": {"AAPL": T.isoformat()}}))
    monkeypatch.setattr(fetch_async, "shadow_quotes", seen.append)
    assert fetch._fetch_live_prices(["AAPL"]) == {"AAPL": 100.0}
    assert seen == [{"AAPL": QuotePoint(100.0, "alpaca", T, None)} if handed else {}]
    async_mode.reset_warned()


def test_the_scan_wires_the_crawl_shadow_and_the_telemetry():
    source = inspect.getsource(scan_run._sync_run_scan)
    crawl = source.index("fresh_data = fetch._crawl_latest_data(tickers, progress)")
    assert source.index("crawl_at = datetime.now(timezone.utc)") < crawl
    assert source.index("fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)") > crawl
    assert "**fetch_async.shadow_telemetry()," in source


def test_shadow_frame_comparison_runs_off_the_md_loop_thread(client, monkeypatch):
    """Comparing ~92 full histories costs seconds of CPU: on the loop's own
    thread it starved md_loop's heartbeat into a restart every scan (prod,
    2026-12-10/11). The loop only awaits it; a worker thread does the work."""
    import threading
    loop_threads, compare_threads = [], []
    real_bars = fetch_async._shadow_bars

    async def bars(*args):
        loop_threads.append(threading.get_ident())
        return await real_bars(*args)

    real_compare = async_shadow.compare_frames

    def compare(*args, **kwargs):
        compare_threads.append(threading.get_ident())
        return real_compare(*args, **kwargs)
    monkeypatch.setattr(fetch_async, "_shadow_bars", bars)
    monkeypatch.setattr(async_shadow, "compare_frames", compare)
    client.frames = {"A": _bars(), "B": _bars()}
    fetch_async.shadow_frames({"A": _bars(), "B": _bars(source="alpaca")}, {"B": "alpaca"}, "2y", SYNC_AT)
    assert len(loop_threads) == 1 and len(compare_threads) == 2
    assert loop_threads[0] not in compare_threads
    counts = _drain()
    assert (counts["frame_pairs_cache"], counts["frame_pairs_fetched"]) == (1, 1)
