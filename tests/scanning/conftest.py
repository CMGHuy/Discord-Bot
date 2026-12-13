import asyncio
import concurrent.futures
import contextlib
import datetime as dt

import pytest

from swingbot.core.market.events import EarningsSnapshot
from swingbot.core.market.levels import Scenario
from swingbot.core.scanning import engine as scan_engine, fetch


class _InlineProcessPool:
    """Stands in for ProcessPoolExecutor: runs fn(*args) directly, in-process
    -- no subprocess, no pickling constraints, no network. For tests that
    drive _sync_run_scan/_crawl_latest_data end-to-end but don't care about
    the real batching/bounded-pool machinery itself (see stub_batch_fetch
    below). Tests that DO exercise that machinery use their own fake pool --
    see tests/scanning/test_cold_fetch_pool.py and
    test_no_cross_ticker_mixing.py.
    """

    def __init__(self, max_workers=None, mp_context=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future
        fut = Future()
        try:
            fut.set_result(fn(*args))
        except Exception as exc:
            fut.set_exception(exc)
        return fut


@pytest.fixture
def stub_batch_fetch(monkeypatch):
    """v55: a test driving _sync_run_scan/_crawl_latest_data end-to-end while
    controlling fetch behaviour via get_daily_data()/a live-price expectation
    would otherwise hit the real, batched get_daily_data_batch()/
    get_current_price_batch() -- real network -- through a real
    ProcessPoolExecutor -- a real subprocess. This fixture forces both batch
    calls to resolve empty, so _fetch_cold_frames falls through to the
    single-ticker get_daily_data() fallback (which the test already mocks)
    and _fetch_live_prices resolves no live price for anyone (the same "no
    live price -> falls back to today's daily close" behavior the old
    per-ticker get_current_price()->None mock used to produce), and swaps in
    an in-process fake pool so _run_bounded never touches a real subprocess.
    """
    monkeypatch.setattr(fetch, "get_daily_data_batch", lambda tickers, period=None: {})
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {})
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlineProcessPool)


class _InlineMdLoop:
    """What inline_md_loop records: run/submit labels, the askers whose budget
    gate was built, what fn raised, and the generation -- bumped once per run,
    so a cached client never outlives the asyncio.run loop it was built on."""

    def __init__(self):
        self.labels, self.askers, self.errors = [], [], []
        self.generation = 0

    def call(self, fn, label):
        self.labels.append(label)
        self.generation += 1
        return asyncio.run(fn())


@pytest.fixture
def inline_md_loop(monkeypatch):
    """v262: md_loop.run/submit run the coroutine in the test's own thread
    (asyncio.run), never on a loop thread; the budget gate always allows and
    the slot is a no-op; fetch_async's bounded yfinance calls run their worker body
    directly, never in a spawned process. `run` keeps md_loop's contract: fn raising gives None."""
    from swingbot.core.marketdata import md_loop
    from swingbot.core.scanning import fetch_async
    state = _InlineMdLoop()

    def run(fn, deadline_s, label):
        try:
            return state.call(fn, label)
        except Exception as exc:
            state.errors.append(exc)
            return None

    def submit(fn, label):
        fut = concurrent.futures.Future()
        try:
            fut.set_result(state.call(fn, label))
        except Exception as exc:
            fut.set_exception(exc)
        return fut

    def gate_for(provider, asker):
        state.askers.append(asker)

        async def gate(kind):
            return True
        return gate

    monkeypatch.setattr(md_loop, "run", run)
    monkeypatch.setattr(md_loop, "submit", submit)
    monkeypatch.setattr(md_loop, "gate_for", gate_for)
    monkeypatch.setattr(md_loop, "slot", contextlib.nullcontext)
    monkeypatch.setattr(md_loop, "generation", lambda: state.generation)
    monkeypatch.setattr(fetch_async, "bounded_yf_quotes",
                        lambda tickers: fetch_async._yf_quote_worker(tickers)[0])
    monkeypatch.setattr(fetch_async, "bounded_yf_daily",
                        lambda tickers, period: fetch_async._yf_daily_worker(tickers, period)[0])
    fetch_async.reset_clients()
    yield state
    fetch_async.reset_clients()


@pytest.fixture
def sample_scenario():
    """A representative bullish scenario with real Scenario field values --
    used to compare the legacy and unified score_confidence() paths (v32
    Task 6) without either path having to special-case a mock."""
    return Scenario(
        direction="bullish",
        entry=100.0,
        market_price=100.0,
        stop_loss=98.0,
        stop_sources=["EMA", "VWAP"],
        stop_distance_pct=2.0,
        tight_stop=False,
        atr_floor_pct=1.5,
        take_profit=106.0,
        target_distance_pct=6.0,
        target_sources=["EMA", "VWAP", "Fibonacci"],
        target2_price=None,
        target2_distance_pct=None,
        target2_sources=None,
    )


def _empty_snapshot(ticker, **kw):
    """A confirmed earnings observation with no reports."""
    return EarningsSnapshot(dt.datetime.now(dt.timezone.utc), (), True, "test-stub")


class _NoEarnings:
    """An earnings source with no reports -- what a fund looks like."""

    def reports(self, ticker):
        return []


@pytest.fixture(autouse=True)
def _no_live_earnings(monkeypatch):
    """v146 I2: attach_plan_v2 now asks the live earnings calendar (Yahoo)
    for days_to_earnings. No scanning test may reach the network, so every
    test here sees an empty calendar; a test that needs real readings
    patches analyze._earnings_source with its own stub.

    v267: a logged ticket also reads earnings_snapshot for its order line."""
    from swingbot.core.scanning import analyze, execution_embeds
    monkeypatch.setattr(analyze, "_earnings_source", lambda: _NoEarnings())
    monkeypatch.setattr(execution_embeds, "earnings_snapshot", _empty_snapshot)
