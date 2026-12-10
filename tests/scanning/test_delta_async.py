"""v262 V262-11b: the delta crawl's alpaca-all fetches on the async path."""
from __future__ import annotations

import inspect
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, daily_delta, md_loop
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.scanning import fetch, fetch_async

START, END = date(2026, 11, 20), date(2026, 12, 3)
FRAMES = {"A": pd.DataFrame({"Close": [1.0]}), "B": pd.DataFrame({"Close": [2.0]})}


class FakeAsync:
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    async def daily_bars_between(self, tickers, start, end):
        self.calls.append((list(tickers), start, end))
        if set(tickers) & self.fail:
            raise alpaca_async.AlpacaMiss("batch failed")
        return {t: FRAMES[t].copy() for t in tickers if t in FRAMES}

    async def daily_bars(self, tickers, period):
        self.calls.append((list(tickers), period))
        return {t: FRAMES[t].copy() for t in tickers if t in FRAMES}


@pytest.fixture
def client(monkeypatch, inline_md_loop):
    fake = FakeAsync()
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: fake)
    monkeypatch.setattr(router, "split_alpaca",
                        lambda ts: ([t for t in ts if t != "SAP.DE"], [t for t in ts if t == "SAP.DE"]))
    return fake


@pytest.fixture
def counted(monkeypatch):
    rows = []
    monkeypatch.setattr(counters, "count", lambda *a, **k: rows.append((a, k)))
    return rows


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        async_mode.reset_warned()
    yield set_mode
    async_mode.reset_warned()


def _tagged(tickers):
    out = {t: FRAMES[t].copy() for t in tickers if t in FRAMES}
    for df in out.values():
        df.attrs["source"] = "alpaca"
    return out


def test_delta_window_answers_and_counts_like_provider_window(client, counted, monkeypatch):
    monkeypatch.setattr(router, "daily_bars_between", lambda ts, s, e: _tagged(ts))
    with router.asker_scope(Asker.SCAN):
        want = daily_delta.provider_window(["A", "B", "C"], START, END, daily_delta.BASIS_ALPACA)
        sync_rows = list(counted)
        counted.clear()
        got = fetch_async.delta_window(["A", "B", "C"], START, END)
    assert set(got) == set(want) == {"A", "B"}
    assert all(df.attrs["source"] == "alpaca" for df in got.values())
    assert counted == sync_rows                         # fetched 2, failed 1, same asker
    assert client.calls == [(["A", "B", "C"], START, END)]


def test_delta_window_batches_as_daily_bars_between_does(client, counted, monkeypatch):
    monkeypatch.setattr(fetch_async, "ROWS_PER_PAGE", 20)       # 13 days -> 18 rows -> 1 symbol each
    fetch_async.delta_window(["A", "B"], START, END)
    assert [c[0] for c in client.calls] == [["A"], ["B"]]


def test_a_failed_window_batch_counts_as_failed_and_keeps_the_rest(client, counted, monkeypatch):
    monkeypatch.setattr(fetch_async, "ROWS_PER_PAGE", 20)
    client.fail.add("B")
    assert set(fetch_async.delta_window(["A", "B"], START, END)) == {"A"}
    # daily_delta._count calls counters.count(provider, kind, asker, outcome, n=...)
    assert [(a[3], k["n"]) for a, k in counted] == [("fetched", 1), ("failed", 1)]


def test_delta_window_never_asks_for_spot_or_unroutable_symbols(client, counted):
    fetch_async.delta_window(["A", "XAUUSD", "SAP.DE"], START, END)
    assert client.calls == [(["A"], START, END)]


def test_delta_full_is_provider_full_with_the_async_bars_hook(client, counted, monkeypatch):
    seen = {}

    def fake_daily_bars(tickers, period, yf_fetch, *, ask_bars=None):
        seen.update(tickers=list(tickers), period=period, yf=yf_fetch(["X"], period))
        parts = ask_bars([["A"], ["B"]], period)
        out = {}
        for part in parts:
            out.update(part or {})
        out["A"].attrs["source"] = "alpaca"
        out["B"].attrs["source"] = "yfinance"           # never kept: alpaca-all only
        return out
    monkeypatch.setattr(router, "daily_bars", fake_daily_bars)
    got = fetch_async.delta_full(["A", "B"])
    assert set(got) == {"A"}
    assert seen == {"tickers": ["A", "B"], "period": config.DEFAULT_HISTORY_PERIOD, "yf": {}}
    assert sorted(c[0] for c in client.calls) == [["A"], ["B"]]


@pytest.mark.parametrize("value,basis,async_path", [
    ("on", daily_delta.BASIS_ALPACA, True),
    ("on", daily_delta.BASIS_YF, False),
    ("off", daily_delta.BASIS_ALPACA, False)])
def test_window_routing_by_mode_and_basis(mode, monkeypatch, value, basis, async_path):
    mode(value)
    seen = []
    monkeypatch.setattr(fetch_async, "delta_window", lambda ts, s, e: seen.append("async") or {})
    monkeypatch.setattr(fetch, "_run_bounded",
                        lambda fn, args, timeout, label: seen.append(fn.__name__) or ({}, [], 0.1))
    fetch._delta_window_fetch(["A"], START, END, basis)
    assert seen == (["async"] if async_path else ["_delta_provider_worker"])


def test_async_full_fetch_records_its_time(mode, monkeypatch):
    mode("on")
    monkeypatch.setattr(fetch_async, "delta_full", lambda ts: _tagged(ts))
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("spawned"))
    fetch.reset_fetch_stats()
    assert set(fetch._delta_full_fetch(["A"], daily_delta.BASIS_ALPACA)) == {"A"}
    assert len(fetch.fetch_stats()["cold_fetch_s"]) == 1


def test_the_delta_chunk_still_hands_both_fetchers_to_delta_update():
    src = inspect.getsource(fetch._delta_chunk)
    assert "fetch_window=_delta_window_fetch" in src and "fetch_full=_delta_full_fetch" in src
