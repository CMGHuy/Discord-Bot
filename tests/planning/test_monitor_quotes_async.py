"""v263 Part B: the stop monitor's quote batch on v262's md_loop when
MARKETDATA_ASYNC=on; spawned worker otherwise and for spot metals (V263-20)."""
import functools
import threading
import time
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
    assert kw["ask"].keywords["asker"] is Asker.STOP_MONITOR
    assert callable(kw["ask"].keywords["on_fail"])
    assert isinstance(kw["yf_fetch"], functools.partial)
    assert kw["yf_fetch"].func is fetch_async.bounded_yf_quotes
    assert callable(kw["yf_fetch"].keywords["on_fail"])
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


@pytest.fixture
def router_like(monkeypatch):
    """get_quote_batch stand-in that calls the real hooks the way the router does:
    `ask` for Alpaca, `yf_fetch` for whatever Alpaca left unpriced."""
    def fake(tickers, **kw):
        got, _old = kw["ask"]("quote", list(tickers))
        rest = [t for t in tickers if t not in got]
        got = dict(got)
        if rest:
            got.update(kw["yf_fetch"](rest))
        return got

    monkeypatch.setattr(data, "get_quote_batch", fake)


def _yf_answers(monkeypatch, answer):
    """fetch._run_bounded: spot worker answers 2400; the yfinance leg answers `answer`."""
    def run_bounded(fn, args, timeout, label):
        if fn is fetch_async._yf_quote_worker:
            return answer
        return ({t: _quote(t, 2400.0).to_doc() for t in args[0]}, [])

    monkeypatch.setattr(fetch, "_run_bounded", run_bounded)


def test_a_wedged_md_loop_marks_the_batch_failed(modes, router_like, monkeypatch):
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 1.0)   # overall deadline
    spent = []

    def wedged(fn, deadline_s, label):                       # spends its whole deadline
        spent.append(deadline_s)
        time.sleep(deadline_s)
        return None

    monkeypatch.setattr(md_loop, "run", wedged)
    _yf_answers(monkeypatch, ({"AAPL": _quote("AAPL", 190.0)}, []))
    got = plan_manager.monitor_quotes(["AAPL"])
    assert spent and spent[0] < 1.0                          # the fallback keeps time
    assert got["AAPL"].price == 190.0                        # yfinance still prices it
    assert plan_manager.monitor_batch_failed() is True


def test_a_failed_yfinance_leg_marks_the_batch_failed(modes, router_like, monkeypatch):
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: ({}, ()))
    _yf_answers(monkeypatch, None)                           # spawned worker failed
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    assert set(got) == {"XAUUSD"}
    assert plan_manager.monitor_batch_failed() is True


def test_a_healthy_empty_answer_is_not_a_failure(modes, router_like, monkeypatch):
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: ({}, ()))
    _yf_answers(monkeypatch, ({}, []))                       # nobody has a price
    assert plan_manager.monitor_quotes(["AAPL"]) == {}
    assert plan_manager.monitor_batch_failed() is False


def test_a_slow_leg_is_cut_at_one_overall_deadline(modes, bounded, monkeypatch):
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 0.3)
    release = threading.Event()

    def stuck(tickers, **kw):
        release.wait(10)
        return {"AAPL": _quote("AAPL", 190.0)}

    monkeypatch.setattr(data, "get_quote_batch", stuck)
    started = time.monotonic()
    try:
        got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    finally:
        release.set()
    assert time.monotonic() - started < 3
    assert set(got) == {"XAUUSD"}                            # the finished leg is kept
    assert plan_manager.monitor_batch_failed() is True


def test_ask_quotes_reports_a_failed_loop_but_not_a_missing_provider(monkeypatch):
    fails = []
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: None)
    assert fetch_async.ask_quotes("quote", ["AAPL"], on_fail=lambda: fails.append(1)) == ({}, frozenset())
    assert fails == [1]
    monkeypatch.setattr(fetch_async, "_client", lambda asker: None)
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: __import__("asyncio").run(fn()))
    assert fetch_async.ask_quotes("quote", ["AAPL"], on_fail=lambda: fails.append(2)) == ({}, frozenset())
    assert fails == [1]                                      # no provider is not a failure


def test_bounded_yf_quotes_reports_only_a_failed_worker(monkeypatch):
    fails = []
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout, label: None)
    assert fetch_async.bounded_yf_quotes(["AAPL"], on_fail=lambda: fails.append(1)) == {}
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout, label: ({}, []))
    assert fetch_async.bounded_yf_quotes(["AAPL"], on_fail=lambda: fails.append(2)) == {}
    assert fails == [1]


def _one_worker_pool(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(plan_manager, "_monitor_pool", lambda: pool)
    return pool


def test_a_leg_still_queued_at_the_deadline_never_runs(modes, batch, monkeypatch):
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 0.3)
    pool = _one_worker_pool(monkeypatch)
    release = threading.Event()

    def slow_spot(fn, args, timeout, label):
        release.wait(10)
        return ({t: _quote(t, 2400.0).to_doc() for t in args[0]}, [])

    monkeypatch.setattr(fetch, "_run_bounded", slow_spot)
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])   # AAPL's leg waits behind XAUUSD's
    release.set()
    pool.shutdown(wait=True)
    assert got == {}
    assert batch == []                                       # cancelled, never started
    assert plan_manager.monitor_batch_failed() is True


def test_a_late_spot_failure_never_marks_a_later_tick(modes, monkeypatch):
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 0.3)
    pool = _one_worker_pool(monkeypatch)
    release = threading.Event()

    def late_failure(fn, args, timeout, label):
        release.wait(10)
        return None                                          # the spawned worker failed

    monkeypatch.setattr(fetch, "_run_bounded", late_failure)
    plan_manager.monitor_quotes(["XAUUSD"])
    assert plan_manager.monitor_batch_failed() is True       # this tick missed its deadline
    plan_manager.reset_monitor_batch_status()                # the next tick starts
    release.set()
    pool.shutdown(wait=True)                                 # the straggler finishes, failed
    assert plan_manager.monitor_batch_failed() is False


def test_the_sync_spot_worker_still_marks_the_global_flag(modes, monkeypatch):
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout, label: None)
    assert plan_manager._monitor_quotes_bounded(["XAUUSD"]) == {}
    assert plan_manager.monitor_batch_failed() is True


def test_ask_quotes_takes_an_optional_deadline(monkeypatch):
    seen = []
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: seen.append(deadline_s))
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_quotes("quote", ["AAPL"], deadline_s=12.5)
    assert seen == [60.0, 12.5]                              # the scan's default is unchanged
