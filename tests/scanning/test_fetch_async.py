"""v262 V262-9 / V262-9b: fetch_async -- md_loop-backed router hooks."""
from __future__ import annotations

import asyncio
import inspect
import pickle
import threading
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.marketdata.providers import alpaca_async
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.scanning import fetch, fetch_async

AGE = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)
NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


class FakeAsync:
    """Stands in for AsyncAlpaca: answers from tables, records each call and
    the most bars requests it saw in flight at once."""

    def __init__(self):
        self.quotes = {"AAPL": "qA"}
        self.prices = {"AAPL": 1.0}
        self.bars = {"AAPL": "fA", "MSFT": "fM", "NVDA": "fN"}
        self.fail = set()
        self.calls, self.built = [], []
        self.active = self.max_active = 0

    async def latest_quote_answers(self, tickers, age):
        self.calls.append(("quote", list(tickers), age))
        if "quote" in self.fail:
            raise alpaca_async.AlpacaMiss("boom")
        return {t: self.quotes[t] for t in tickers if t in self.quotes}, frozenset({"OLD"} & set(tickers))

    async def latest_price_answers(self, tickers, age):
        self.calls.append(("price", list(tickers), age))
        return {t: self.prices[t] for t in tickers if t in self.prices}, frozenset()

    async def daily_bars(self, tickers, period):
        self.calls.append(("bars", list(tickers), period))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0.01)
        self.active -= 1
        if tickers[0] in self.fail:
            raise alpaca_async.AlpacaMiss("batch failed")
        return {t: self.bars[t] for t in tickers if t in self.bars}


@pytest.fixture(autouse=True)
def _fresh():
    fetch_async.reset_clients()
    yield
    fetch_async.reset_clients()
    async_mode.reset_warned()


@pytest.fixture
def client(monkeypatch):
    fake = FakeAsync()

    def from_config(**kw):
        fake.built.append(kw)
        return fake
    monkeypatch.setattr(alpaca_async, "from_config", from_config)
    return fake


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value, layer="on"):
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
        async_mode.reset_warned()
    return set_mode


# --- mode -------------------------------------------------------------------

@pytest.mark.parametrize("value,layer,on,shadow", [
    ("off", "on", False, False), ("on", "on", True, False), ("shadow", "on", False, True),
    ("on", "off", False, False), ("shadow", "count", False, False)])
def test_async_on_and_shadow_on_follow_the_effective_mode(mode, value, layer, on, shadow):
    mode(value, layer)
    assert (fetch_async.async_on(), fetch_async.shadow_on()) == (on, shadow)


def test_a_sync_fallback_turns_async_off_for_the_rest_of_the_scan(mode, monkeypatch):
    mode("on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)
    assert fetch_async.async_on() is False


# --- ask_quotes ---------------------------------------------------------------

def test_ask_quotes_runs_the_quote_answers_on_the_loop(inline_md_loop, client):
    got, old = fetch_async.ask_quotes("quote", ["AAPL", "OLD"])
    assert got == {"AAPL": "qA"} and old == frozenset({"OLD"})
    assert client.calls == [("quote", ["AAPL", "OLD"], AGE)]
    assert inline_md_loop.askers == [Asker.SCAN]
    assert inline_md_loop.labels == ["async quote answers x2"]


def test_ask_quotes_price_kind_at_another_asker(inline_md_loop, client):
    assert fetch_async.ask_quotes("price", ["AAPL"], asker=Asker.BACKGROUND) == (
        {"AAPL": 1.0}, frozenset())
    assert client.calls == [("price", ["AAPL"], AGE)]
    assert inline_md_loop.askers == [Asker.BACKGROUND]


def test_a_failed_call_leaves_every_symbol_unpriced(inline_md_loop, client):
    client.fail.add("quote")
    assert fetch_async.ask_quotes("quote", ["AAPL"]) == ({}, frozenset())
    assert len(inline_md_loop.errors) == 1


def test_no_active_provider_is_unpriced_and_never_cached(inline_md_loop, monkeypatch):
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: None)
    assert fetch_async.ask_quotes("quote", ["AAPL"]) == ({}, frozenset())
    assert fetch_async._clients == {}


def test_one_client_per_loop_generation_and_asker(inline_md_loop, client, monkeypatch):
    gen = {"n": 1}
    monkeypatch.setattr(md_loop, "generation", lambda: gen["n"])
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert len(client.built) == 1
    fetch_async.ask_quotes("quote", ["AAPL"], asker=Asker.BACKGROUND)
    assert len(client.built) == 2
    gen["n"] = 2                      # a restarted loop never reuses the old pool
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert len(client.built) == 3
    assert client.built[0]["slot"] is md_loop.slot and callable(client.built[0]["gate"])


# --- ask_bars -------------------------------------------------------------------

def test_ask_bars_gathers_the_batches_concurrently_in_order(inline_md_loop, client):
    out = fetch_async.ask_bars([["AAPL"], ["MSFT"], ["NVDA"]], "2y")
    assert out == [{"AAPL": "fA"}, {"MSFT": "fM"}, {"NVDA": "fN"}]
    assert client.max_active == 3
    assert inline_md_loop.labels == ["async daily bars x3 batch(es)"]


def test_a_failed_batch_is_none_and_the_others_survive(inline_md_loop, client):
    client.fail.add("MSFT")
    assert fetch_async.ask_bars([["AAPL"], ["MSFT"]], "2y") == [{"AAPL": "fA"}, None]


def test_a_late_bars_call_is_none_for_every_batch(monkeypatch, client):
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: None)
    assert fetch_async.ask_bars([["AAPL"], ["MSFT"]], "2y") == [None, None]


def test_deadlines_reuse_the_existing_batch_budgets(monkeypatch, client):
    seen = []
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: seen.append(deadline_s))
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 42)
    monkeypatch.setattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 99)
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_bars([["AAPL"]], "2y")
    assert seen == [42.0, 99.0]


def test_the_inline_fixture_starts_no_loop_thread(inline_md_loop, client):
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert not any(t.name.startswith("md-loop-") for t in threading.enumerate())


# --- V262-9b: bounded yfinance -------------------------------------------------------

@pytest.fixture
def bounded(monkeypatch):
    seen, merged = [], []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        seen.append((fn, args, timeout_seconds, label))
        return {"X": "answer"}, [("row",)]
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    monkeypatch.setattr(fetch_async.counters, "merge", merged.append)
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180)
    return seen, merged


def test_bounded_yf_quotes_runs_the_worker_in_a_spawned_process(bounded):
    seen, merged = bounded
    assert fetch_async.bounded_yf_quotes(["GC=F"]) == {"X": "answer"}
    assert seen == [(fetch_async._yf_quote_worker, (["GC=F"],), 60, "yfinance quotes for 1 ticker(s)")]
    assert merged == [[("row",)]]


def test_bounded_yf_daily_runs_the_worker_in_a_spawned_process(bounded):
    seen, merged = bounded
    assert fetch_async.bounded_yf_daily(["SAP.DE", "GC=F"], "2y") == {"X": "answer"}
    assert seen == [(fetch_async._yf_daily_worker, (["SAP.DE", "GC=F"], "2y"), 180,
                     "yfinance daily bars for 2 ticker(s)")]
    assert merged == [[("row",)]]


def test_a_failed_bounded_call_is_empty(monkeypatch):
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout_seconds, label: None)
    assert fetch_async.bounded_yf_quotes(["X"]) == {}
    assert fetch_async.bounded_yf_daily(["X"], "2y") == {}


def test_workers_are_picklable_and_carry_their_counter_rows(monkeypatch):
    from swingbot.core.marketdata import data
    monkeypatch.setattr(data, "_yf_quote_details", lambda tickers: {t: "q" for t in tickers})
    monkeypatch.setattr(data, "_yf_daily_batch", lambda tickers, period: {t: period for t in tickers})
    for fn in (fetch_async._yf_quote_worker, fetch_async._yf_daily_worker):
        assert pickle.loads(pickle.dumps(fn)) is fn
    got, rows = fetch_async._yf_quote_worker(["X"])
    assert got == {"X": "q"} and isinstance(rows, list)
    assert fetch_async._yf_daily_worker(["X"], "2y")[0] == {"X": "2y"}


# --- V262-9b: live_prices / daily_frames -------------------------------------------

def test_live_prices_hooks_the_layer_and_reads_labels_and_times(monkeypatch):
    seen = {}

    def fake_batch(tickers, **kw):
        seen["tickers"], seen["kw"] = list(tickers), kw
        return {"AAPL": 1.0, "MSFT": 2.0, "NVDA": 3.0}
    monkeypatch.setattr(fetch_async, "get_current_price_batch", fake_batch)
    monkeypatch.setattr(fetch_async, "price_batch_sources", lambda: {"AAPL": "cache"})
    monkeypatch.setattr(fetch_async, "price_batch_quote_times", lambda: {"AAPL": NOW, "MSFT": None})
    monkeypatch.setattr(fetch_async.router, "last_source", lambda t: {"MSFT": "alpaca"}.get(t))
    prices, sources, times = fetch_async.live_prices(["AAPL", "XAUUSD", "MSFT", "NVDA"])
    assert seen["tickers"] == ["AAPL", "MSFT", "NVDA"]           # spot is never priced here
    assert seen["kw"] == {"ask": fetch_async.ask_quotes, "yf_fetch": fetch_async.bounded_yf_quotes}
    assert prices == {"AAPL": 1.0, "MSFT": 2.0, "NVDA": 3.0}
    assert sources == {"AAPL": "cache", "MSFT": "alpaca", "NVDA": "none"}
    assert times == {"AAPL": NOW, "MSFT": None, "NVDA": None}


def test_live_prices_of_only_spot_prices_nothing(monkeypatch):
    monkeypatch.setattr(fetch_async, "get_current_price_batch",
                        lambda *a, **k: pytest.fail("spot priced in-process"))
    assert fetch_async.live_prices(["XAUUSD"]) == ({}, {}, {})


def test_daily_frames_threads_both_hooks(monkeypatch):
    seen = {}

    def fake(tickers, period, **kw):
        seen.update(tickers=list(tickers), period=period, kw=kw)
        return {"AAPL": "f"}
    monkeypatch.setattr(fetch_async, "get_daily_data_batch", fake)
    assert fetch_async.daily_frames(["AAPL"], "2y") == {"AAPL": "f"}
    assert seen == {"tickers": ["AAPL"], "period": "2y",
                    "kw": {"ask_bars": fetch_async.ask_bars, "yf_fetch": fetch_async.bounded_yf_daily}}


def test_no_in_process_yfinance_and_marketdata_never_imports_scanning():
    src = inspect.getsource(fetch_async)
    assert "yf_safe" not in src and "import yfinance" not in src
    for mod in (md_loop, alpaca_async):
        assert "swingbot.core.scanning" not in inspect.getsource(mod)


def test_a_restarted_loop_drops_the_dead_generations_clients(inline_md_loop, client, monkeypatch):
    gen = {"n": 1}
    monkeypatch.setattr(md_loop, "generation", lambda: gen["n"])
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_quotes("quote", ["AAPL"], asker=Asker.BACKGROUND)
    assert {k[0] for k in fetch_async._clients} == {1}
    gen["n"] = 2
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert {k[0] for k in fetch_async._clients} == {2} and len(fetch_async._clients) == 1
