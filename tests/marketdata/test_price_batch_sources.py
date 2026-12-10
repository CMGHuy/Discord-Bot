"""v260 B2: each live price is labelled by how it was served -- the layer
Entry's outcome, the count-mode short-circuit, or the last-good fallback."""
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import base, router
from swingbot.core.marketdata.shared import layer
from swingbot.core.marketdata.shared.kinds import Asker, Entry, QuoteDetail


def _q(sym, price=190.0, age=1.0, source="alpaca-iex"):
    at = datetime.now(timezone.utc) - timedelta(seconds=age)
    return QuoteDetail(symbol=sym, price=price, trade_at=at, bid=None, ask=None,
                       quote_at=None, source=source)


def _entry(sym, outcome, price=190.0):
    return Entry(value=_q(sym, price), fetched_at=datetime.now(timezone.utc),
                 source="alpaca", outcome=outcome)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(data, "_batch_labels", threading.local())
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def entries(monkeypatch):
    """layer.get answers from this dict; a symbol absent from it is a miss."""
    held: dict = {}
    monkeypatch.setattr(layer, "get",
                        lambda kind, symbols, fetch, **kw: {s: held[s] for s in symbols if s in held})
    return held


def _router_labels(monkeypatch, labels):
    monkeypatch.setattr(router, "last_source", lambda t: labels.get(t))


def test_cache_and_stale_are_not_router_price_sources():
    assert (base.SOURCE_CACHE, base.SOURCE_STALE) == ("cache", "stale")
    assert base.PRICE_SOURCES == ("alpaca", "yfinance", "yfinance-fallback", "yfinance-old-print")


def test_quote_sources_labels_every_outcome_but_fetched_as_cache(monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca", "SAP.DE": "yfinance-old-print"})
    got = data._quote_sources({
        "AAPL": _entry("AAPL", "fetched"), "SAP.DE": _entry("SAP.DE", "fetched"),
        "ZZZ": _entry("ZZZ", "fetched"), "MSFT": _entry("MSFT", "hit"),
        "NVDA": _entry("NVDA", "shared-wait"), "AMD": _entry("AMD", "budget-deferred")})
    assert got == {"AAPL": "alpaca", "SAP.DE": "yfinance-old-print", "ZZZ": "none",
                   "MSFT": "cache", "NVDA": "cache", "AMD": "cache"}


def test_a_layer_hit_is_labelled_cache(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_miss_the_layer_fetched_keeps_the_router_label(entries, monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca", "SAP.DE": "yfinance-fallback"})
    entries["AAPL"] = _entry("AAPL", "fetched")
    entries["SAP.DE"] = _entry("SAP.DE", "fetched", 50.0)
    data.get_current_price_batch(["AAPL", "SAP.DE"])
    assert data.price_batch_sources() == {"AAPL": "alpaca", "SAP.DE": "yfinance-fallback"}


def test_a_peer_fetch_waited_on_is_cache(entries, monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca"})
    entries["AAPL"] = _entry("AAPL", "shared-wait")
    data.get_current_price_batch(["AAPL"])
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_last_good_fallback_is_labelled_stale(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert data.get_current_price_batch(["MSFT"]) == {"MSFT": 410.0}
    assert data.price_batch_sources() == {"MSFT": "stale"}


def test_a_trading_call_never_labels_a_ticker_it_did_not_price(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert data.get_current_price_batch(["MSFT"], allow_stale=False) == {}
    assert data.price_batch_sources() == {}


def test_ninety_two_cache_hits_are_ninety_two_cache_labels(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    symbols = [f"T{i:02d}" for i in range(92)]
    entries.update({s: _entry(s, "hit") for s in symbols})
    assert len(data.get_current_price_batch(symbols)) == 92
    labels = data.price_batch_sources()
    assert set(labels.values()) == {"cache"} and len(labels) == 92


def test_count_mode_display_short_circuit_is_cache(entries, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
    data._last_good_batch_price["AAPL"] = (190.0, time.monotonic())
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_spot_metal_keeps_the_router_label(entries, monkeypatch):
    _router_labels(monkeypatch, {"XAUUSD": "spot"})
    monkeypatch.setattr(router, "latest_quotes",
                        lambda syms, yf_fetch: {"XAUUSD": _q("XAUUSD", 2400.0, source="spot")})
    data.get_current_price_batch(["XAUUSD"])
    assert data.price_batch_sources() == {"XAUUSD": "spot"}


def test_off_mode_records_nothing(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data.get_current_price_batch(["AAPL"])
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(data, "_price_batch_legacy", lambda tickers, allow_stale=True: {"AAPL": 1.0})
    data.get_current_price_batch(["AAPL"])
    assert data.price_batch_sources() == {}


def test_each_call_starts_a_new_record(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    entries["MSFT"] = _entry("MSFT", "hit", 410.0)
    data.get_current_price_batch(["AAPL"])
    data.get_current_price_batch(["MSFT"])
    assert data.price_batch_sources() == {"MSFT": "cache"}


def test_labels_belong_to_the_thread_that_priced(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    seen = {}

    def price_in_thread():
        data.get_current_price_batch(["AAPL"])
        seen.update(data.price_batch_sources())
    worker = threading.Thread(target=price_in_thread)
    worker.start()
    worker.join()
    assert seen == {"AAPL": "cache"}
    assert data.price_batch_sources() == {}


def test_the_returned_labels_are_a_copy(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data.get_current_price_batch(["AAPL"])
    data.price_batch_sources()["AAPL"] = "alpaca"
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_marked_quotes_return_shape_is_unchanged(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    marked = data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert set(marked) == {"AAPL"}
    quote, fresh = marked["AAPL"]
    assert quote.price == 190.0 and fresh is True


def test_marked_quotes_alone_records_nothing_in_a_thread_that_never_priced(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert data.price_batch_sources() == {}


def test_a_later_quote_batch_in_the_same_thread_leaves_the_labels_alone(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    entries["MSFT"] = _entry("MSFT", "fetched", 410.0)
    data.get_current_price_batch(["AAPL"])
    data.get_quote_batch(["MSFT"], asker=Asker.SCAN)
    data._marked_quotes(["MSFT"], asker=Asker.SCAN)
    assert data.price_batch_sources() == {"AAPL": "cache"}
