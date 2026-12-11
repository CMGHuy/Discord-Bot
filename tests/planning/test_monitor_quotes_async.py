"""v263 Part B: the stop monitor's quote batch on v262's md_loop when
MARKETDATA_ASYNC=on; spawned worker otherwise and for spot metals (V263-20)."""
import functools
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data, md_loop
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.scanning import fetch, fetch_async

AT = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _quote(symbol, price):
    return QuoteDetail(symbol=symbol, price=price, trade_at=AT, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


@pytest.fixture
def modes(monkeypatch):
    """Layer on, async on, no sync fallback; counter flushes recorded (no DB)."""
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: False)
    flushed = []
    monkeypatch.setattr(counters, "flush", lambda: flushed.append(1))
    plan_manager.reset_monitor_batch_status()
    return flushed


@pytest.fixture
def bounded(monkeypatch):
    """fetch._run_bounded recorded; answers like the worker (docs, counter rows)."""
    calls = []

    def run_bounded(fn, args, timeout, label):
        calls.append((fn, list(args[0])))
        return ({t: _quote(t, 2400.0).to_doc() for t in args[0]}, [])

    monkeypatch.setattr(fetch, "_run_bounded", run_bounded)
    return calls


@pytest.fixture
def batch(monkeypatch):
    seen = []

    def fake(tickers, **kw):
        seen.append((list(tickers), kw))
        return {"AAPL": _quote("AAPL", 190.0), "MSFT": _quote("MSFT", float("nan"))}

    monkeypatch.setattr(data, "get_quote_batch", fake)
    return seen


def test_async_on_fetches_in_process_through_the_md_loop_hooks(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["AAPL", "MSFT"])
    assert bounded == []                                    # no spawned interpreter
    (tickers, kw), = batch
    assert tickers == ["AAPL", "MSFT"]
    assert kw["asker"] is Asker.STOP_MONITOR and kw["fresh_only"] is True
    assert isinstance(kw["ask"], functools.partial)
    assert kw["ask"].func is fetch_async.ask_quotes
    assert kw["ask"].keywords == {"asker": Asker.STOP_MONITOR}
    assert kw["yf_fetch"] is fetch_async.bounded_yf_quotes
    assert set(got) == {"AAPL"}                             # a NaN price is never usable
    assert modes == [1]                                     # D9 rows flushed once


def test_spot_metals_keep_the_spawned_worker(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    assert bounded == [(plan_manager._monitor_quote_worker, ["XAUUSD"])]
    assert batch[0][0] == ["AAPL"]
    assert got["XAUUSD"].price == 2400.0 and got["AAPL"].price == 190.0


def test_only_spot_makes_no_in_process_batch(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["XAGUSD"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["XAGUSD"])]
    assert set(got) == {"XAGUSD"}


def test_async_off_keeps_the_spawned_worker(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")
    got = plan_manager.monitor_quotes(["AAPL"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["AAPL"])]
    assert got["AAPL"].price == 2400.0


def test_sync_fallback_keeps_the_spawned_worker(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)   # two md_loop restarts this scan
    plan_manager.monitor_quotes(["AAPL"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["AAPL"])]


def test_an_async_failure_marks_the_batch_failed_and_keeps_the_spot_quotes(modes, bounded, monkeypatch):
    def boom(tickers, **kw):
        raise RuntimeError("md_loop wedged")

    monkeypatch.setattr(data, "get_quote_batch", boom)
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    assert set(got) == {"XAUUSD"}
    assert plan_manager.monitor_batch_failed() is True


def test_layer_off_is_the_legacy_branch_untouched(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(plan_manager, "_legacy_price_batch", lambda tickers: {"AAPL": 1.5})
    monkeypatch.setattr(fetch_async, "async_on", lambda: pytest.fail("layer off never asks"))
    got = plan_manager.monitor_quotes(["AAPL"])
    assert got["AAPL"].price == 1.5 and got["AAPL"].source == "legacy"
    assert batch == [] and bounded == []


def test_get_quote_batch_forwards_given_hooks_only(monkeypatch):
    seen = []

    def marked(tickers, *, asker, max_age_s=None, **hooks):
        seen.append(hooks)
        return {"AAPL": (_quote("AAPL", 1.0), True), "OLD": (_quote("OLD", 2.0), False)}

    monkeypatch.setattr(data, "_marked_quotes", marked)
    ask, yf_fetch = object(), object()
    got = data.get_quote_batch(["AAPL", "OLD"], asker=Asker.STOP_MONITOR, fresh_only=True,
                               ask=ask, yf_fetch=yf_fetch)
    assert set(got) == {"AAPL"}
    assert set(data.get_quote_batch(["AAPL", "OLD"], asker=Asker.SCAN)) == {"AAPL", "OLD"}
    assert seen == [{"ask": ask, "yf_fetch": yf_fetch}, {}]
