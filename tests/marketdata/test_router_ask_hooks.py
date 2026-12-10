"""v262 V262-8: the router's ask / ask_bars hooks swap only the Alpaca call."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.base import (
    SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_OLD_PRINT, SOURCE_YF)
from swingbot.core.marketdata.shared.kinds import QuoteDetail

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _df():
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-02"]))


def _q(sym, price=100.0, source="alpaca-iex"):
    return QuoteDetail(symbol=sym, price=price, trade_at=NOW if price else None,
                       bid=None, ask=None, quote_at=None, source=source)


class FakeProvider:
    """The active sync provider: hook tests assert it is never called."""

    def __init__(self):
        self.calls = []

    def latest_quote_answers(self, tickers, max_age):
        self.calls.append("latest_quote_answers")
        return {t: _q(t) for t in tickers}, set()

    def daily_bars(self, tickers, period):
        self.calls.append("daily_bars")
        return {t: _df() for t in tickers}


@pytest.fixture
def prov(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", True)
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "k")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "s")
    monkeypatch.setattr(config, "ALPACA_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(config, "ALPACA_BARS_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    fake = FakeProvider()
    monkeypatch.setattr(router, "_provider_factory", lambda *a: fake)
    router.reset()
    yield fake
    router.reset()


def _yf_quotes(calls):
    def fetch(tickers):
        calls.append(list(tickers))
        return {t: _q(t, 50.0, "yfinance") for t in tickers}
    return fetch


def _yf_daily(calls):
    def fetch(tickers, period):
        calls.append(list(tickers))
        return {t: _df() for t in tickers}
    return fetch


def test_split_alpaca_is_the_routers_own_split(prov):
    assert router.split_alpaca(["AAPL", "SAP.DE", "MSFT"]) == (["AAPL", "MSFT"], ["SAP.DE"])
    assert router.split_alpaca(["AAPL"]) == router._split(["AAPL"])


def test_split_alpaca_with_the_provider_off_sends_everything_to_yfinance(prov, monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", False)
    assert router.split_alpaca(["AAPL", "SAP.DE"]) == ([], ["AAPL", "SAP.DE"])


def test_latest_quotes_ask_hook_replaces_the_alpaca_call(prov):
    asks, yf = [], []

    def ask(kind, wanted):
        asks.append((kind, list(wanted)))
        return {"AAPL": _q("AAPL", 190.0)}, frozenset()

    out = router.latest_quotes(["AAPL", "MSFT", "SAP.DE"], _yf_quotes(yf), ask=ask)
    assert asks == [("quote", ["AAPL", "MSFT"])]
    assert prov.calls == []
    assert yf == [["SAP.DE"], ["MSFT"]]
    assert out["AAPL"].price == 190.0 and out["MSFT"].price == 50.0
    assert router.last_source("AAPL") == SOURCE_ALPACA
    assert router.last_source("MSFT") == SOURCE_FALLBACK
    assert router.last_source("SAP.DE") == SOURCE_YF


def test_old_prints_from_the_hook_are_tagged_old_print(prov):
    yf = []
    out = router.latest_quotes(["MSFT"], _yf_quotes(yf),
                               ask=lambda kind, wanted: ({}, frozenset({"MSFT"})))
    assert yf == [["MSFT"]] and out["MSFT"].price == 50.0
    assert router.last_source("MSFT") == SOURCE_OLD_PRINT


def test_the_hook_is_not_called_when_nothing_is_alpaca_bound(prov):
    asks, yf = [], []
    router.latest_quotes(["SAP.DE"], _yf_quotes(yf),
                         ask=lambda kind, wanted: asks.append(wanted) or ({}, frozenset()))
    assert asks == [] and yf == [["SAP.DE"]]


def test_without_a_hook_the_sync_provider_answers(prov):
    yf = []
    out = router.latest_quotes(["AAPL"], _yf_quotes(yf))
    assert prov.calls == ["latest_quote_answers"]
    assert yf == [] and out["AAPL"].price == 100.0


def test_daily_bars_ask_bars_replaces_the_alpaca_batches(prov):
    seen, yf = [], []

    def ask_bars(batches, period):
        seen.append(([list(b) for b in batches], period))
        return [{t: _df() for t in b if t != "MSFT"} for b in batches]

    out = router.daily_bars(["AAPL", "MSFT", "SAP.DE"], "2y", _yf_daily(yf), ask_bars=ask_bars)
    assert seen == [([["AAPL", "MSFT"]], "2y")]
    assert prov.calls == []
    assert yf == [["SAP.DE"], ["MSFT"]]
    assert out["AAPL"].attrs["source"] == SOURCE_ALPACA
    assert out["SAP.DE"].attrs["source"] == SOURCE_YF
    assert out["MSFT"].attrs["source"] == SOURCE_FALLBACK


def test_ask_bars_gets_the_routers_batch_split(prov, monkeypatch):
    monkeypatch.setattr(router, "symbols_per_request", lambda period: 2)
    seen = []
    router.daily_bars(["AAPL", "MSFT", "NVDA"], "1y", _yf_daily([]),
                      ask_bars=lambda b, p: seen.append([list(x) for x in b]) or [None] * len(b))
    assert seen == [[["AAPL", "MSFT"], ["NVDA"]]]


def test_a_none_batch_from_ask_bars_falls_back_per_symbol(prov):
    yf = []
    out = router.daily_bars(["AAPL", "MSFT"], "2y", _yf_daily(yf),
                            ask_bars=lambda b, p: [None] * len(b))
    assert yf == [["AAPL", "MSFT"]]
    assert {t: df.attrs["source"] for t, df in out.items()} == {
        "AAPL": SOURCE_FALLBACK, "MSFT": SOURCE_FALLBACK}


def test_ask_bars_is_not_called_without_batches(prov):
    seen = []
    router.daily_bars(["SAP.DE"], "2y", _yf_daily([]),
                      ask_bars=lambda b, p: seen.append(b) or [])
    assert seen == []


def test_daily_bars_without_a_hook_is_the_sync_provider(prov):
    out = router.daily_bars(["AAPL"], "2y", _yf_daily([]))
    assert prov.calls == ["daily_bars"]
    assert out["AAPL"].attrs["source"] == SOURCE_ALPACA
