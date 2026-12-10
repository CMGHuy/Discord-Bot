"""v262 V262-9 / V262-9b: fetch_async -- md_loop-backed router hooks."""
from __future__ import annotations

import asyncio
import threading

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.marketdata.providers import alpaca_async
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.scanning import fetch_async

AGE = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)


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
