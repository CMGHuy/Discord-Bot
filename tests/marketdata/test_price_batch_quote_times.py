"""v262 V262-8b: data's hooks reach the router; per-quote times per thread."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import layer
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail

T_TRADE = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
T_QUOTE = T_TRADE - timedelta(seconds=30)


def _q(sym, price, trade_at, quote_at=None):
    return QuoteDetail(symbol=sym, price=price, trade_at=trade_at, bid=None, ask=None,
                       quote_at=quote_at, source="alpaca-iex")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def marked(monkeypatch):
    rec = {"kw": [], "answer": {}}

    def fake(tickers, *, asker, max_age_s=None, **kw):
        rec["kw"].append(kw)
        return {t: v for t, v in rec["answer"].items() if t in tickers}
    monkeypatch.setattr(data, "_marked_quotes", fake)
    return rec


def test_quote_times_carry_trade_at_else_quote_at(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE, T_QUOTE), True),
                        "MSFT": (_q("MSFT", 410.0, None, T_QUOTE), True)}
    assert data.get_current_price_batch(["AAPL", "MSFT"]) == {"AAPL": 190.0, "MSFT": 410.0}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE, "MSFT": T_QUOTE}


def test_a_served_non_fresh_layer_value_keeps_its_own_time(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), False)}
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE}


def test_a_fresh_only_call_drops_the_non_fresh_value_and_its_time(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), False)}
    assert data.get_current_price_batch(["AAPL"], allow_stale=False) == {}
    assert data.price_batch_quote_times() == {}


def test_a_last_good_fallback_price_has_no_time(marked):
    data._last_good_batch_price["NVDA"] = (120.0, time.monotonic())
    assert data.get_current_price_batch(["NVDA"]) == {"NVDA": 120.0}
    assert data.price_batch_quote_times() == {"NVDA": None}


def test_times_reset_on_every_call(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True),
                        "MSFT": (_q("MSFT", 410.0, T_QUOTE), True)}
    data.get_current_price_batch(["AAPL"])
    data.get_current_price_batch(["MSFT"])
    assert data.price_batch_quote_times() == {"MSFT": T_QUOTE}


def test_times_are_per_thread(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True)}
    data.get_current_price_batch(["AAPL"])
    other = {}
    t = threading.Thread(target=lambda: other.update(data.price_batch_quote_times()))
    t.start()
    t.join()
    assert other == {}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE}


def test_off_mode_records_no_times(marked, monkeypatch):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True)}
    data.get_current_price_batch(["AAPL"])
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(data, "_price_batch_legacy", lambda tickers, allow_stale=True: {"AAPL": 1.0})
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 1.0}
    assert data.price_batch_quote_times() == {}


def test_a_default_call_forwards_no_hook(marked):
    data.get_current_price_batch(["AAPL"])
    assert marked["kw"] == [{}]


def test_given_hooks_reach_marked_quotes(marked):
    ask, yf = object(), object()
    data.get_current_price_batch(["AAPL"], ask=ask, yf_fetch=yf)
    assert marked["kw"] == [{"ask": ask, "yf_fetch": yf}]


def test_marked_quotes_hands_the_hooks_to_router_latest_quotes(monkeypatch):
    seen = []

    def fake_latest(tickers, yf_fetch, **kw):
        seen.append((list(tickers), yf_fetch, kw))
        return {}

    def fake_get(kind, symbols, fetch, **kw):
        fetch(list(symbols))
        return {}
    monkeypatch.setattr(router, "latest_quotes", fake_latest)
    monkeypatch.setattr(layer, "get", fake_get)

    def ask(kind, wanted):
        return {}, frozenset()

    def yf(tickers):
        return {}

    data._marked_quotes(["AAPL"], asker=Asker.SCAN, ask=ask, yf_fetch=yf)
    assert seen == [(["AAPL"], yf, {"ask": ask})]
    seen.clear()
    data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert seen == [(["AAPL"], data._yf_quote_details, {})]


def test_daily_batch_hooks_reach_the_router(monkeypatch):
    seen = []

    def fake_daily(tickers, period, yf_fetch, **kw):
        seen.append((list(tickers), period, yf_fetch, kw))
        return {}
    monkeypatch.setattr(router, "daily_bars", fake_daily)

    def ask_bars(batches, period):
        return []

    def yf(tickers, period):
        return {}

    data.get_daily_data_batch(["aapl"], "1y", ask_bars=ask_bars, yf_fetch=yf)
    assert seen == [(["AAPL"], "1y", yf, {"ask_bars": ask_bars})]
    seen.clear()
    data.get_daily_data_batch(["AAPL"])
    assert seen == [(["AAPL"], "2y", data._yf_daily_batch, {})]
