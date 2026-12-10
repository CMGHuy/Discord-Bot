"""v262 V262-13: shadow wiring -- uncached tier-5 refetch on md_loop, buckets,
denied requests, async_diffs with its tally row, the daily cold sample."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.scanning import async_shadow, fetch_async
from swingbot.core.scanning.async_shadow import QuotePoint

UTC = timezone.utc
SYNC_AT = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)          # Thu 13:00 ET
T = datetime(2026, 12, 3, 18, 0, 1, tzinfo=UTC)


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
