"""v262 V262-7: md_loop's concurrency slot and the budget take off the loop thread."""
from __future__ import annotations

import asyncio
import contextvars
import threading
import time

import pytest

from swingbot import config
from swingbot.core.db import side_engine
from swingbot.core.marketdata import md_loop
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker


@pytest.fixture(autouse=True)
def fresh_loop(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC_CONCURRENCY", 4)
    md_loop.shutdown()
    yield
    md_loop.shutdown()


@pytest.fixture
def takes(monkeypatch):
    seen = []

    def fake_take(provider, asker):
        seen.append((provider, asker, threading.current_thread().name))
        return True
    monkeypatch.setattr(budget, "take", fake_take)
    return seen


def _peak(n_tasks: int, hold_s: float = 0.03):
    """A coroutine factory: n requests under slot(), answering the peak seen."""
    seen = {"now": 0, "max": 0}

    async def one():
        async with md_loop.slot():
            seen["now"] += 1
            seen["max"] = max(seen["max"], seen["now"])
            await asyncio.sleep(hold_s)
            seen["now"] -= 1

    async def many():
        await asyncio.gather(*(one() for _ in range(n_tasks)))
        return seen["max"]
    return many


def _take(asker=Asker.SCAN):
    return lambda: md_loop.take(PROVIDER_ALPACA, asker)


def test_concurrency_never_exceeds_the_configured_limit():
    assert md_loop.run(_peak(12), 5.0, "peak") == 4
    assert md_loop.stats()["in_flight_max"] == 4


@pytest.mark.parametrize("value,expected", [(1, 1), (8, 8), (20, 8), (0, 1)])
def test_the_limit_follows_config_clamped_to_1_8(monkeypatch, value, expected):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC_CONCURRENCY", value)
    assert md_loop.run(_peak(12), 5.0, "peak") == expected


def test_a_sighup_change_rebuilds_the_semaphore_on_the_next_run(monkeypatch):
    assert md_loop.run(_peak(6), 5.0, "before") == 4
    monkeypatch.setattr(config, "MARKETDATA_ASYNC_CONCURRENCY", 2)
    assert md_loop.run(_peak(6), 5.0, "after") == 2


def test_requests_in_flight_finish_under_the_old_semaphore(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC_CONCURRENCY", 1)
    started, release = threading.Event(), threading.Event()

    async def hold():
        async with md_loop.slot():
            started.set()
            while not release.is_set():
                await asyncio.sleep(0.01)
        return "held"

    held = md_loop.submit(hold, "hold")
    assert started.wait(2.0)
    monkeypatch.setattr(config, "MARKETDATA_ASYNC_CONCURRENCY", 2)
    # The new size applies at once, although the old (size 1) place is still held.
    assert md_loop.run(_peak(4), 5.0, "new") == 2
    release.set()
    assert held.result(timeout=2.0) == "held"


def test_a_restarted_loop_gets_a_fresh_semaphore():
    assert md_loop.run(_peak(8), 5.0, "gen1") == 4      # contended: bound to loop 1
    state = md_loop._state
    state.loop.call_soon_threadsafe(state.loop.stop)
    state.thread.join(2.0)
    assert md_loop.run(_peak(8), 5.0, "gen2") == 4
    assert md_loop.generation() == 2
    assert md_loop.stats()["errors"] == 0


def test_take_runs_budget_take_off_the_loop_thread(takes):
    names = {}

    async def go():
        names["loop"] = threading.current_thread().name
        return await md_loop.take(PROVIDER_ALPACA, Asker.SCAN)

    assert md_loop.run(go, 5.0, "take") is True
    (provider, asker, thread_name), = takes
    assert (provider, asker) == (PROVIDER_ALPACA, Asker.SCAN)
    assert thread_name.startswith("md-budget")
    assert thread_name != names["loop"]


def test_the_budget_pool_has_md_budget_threads_workers(takes):
    md_loop.run(_take(), 5.0, "warm")
    assert md_loop.MD_BUDGET_THREADS == 2
    assert md_loop._budget_pool()._max_workers == 2


def test_a_denied_take_counts_and_returns_false(monkeypatch):
    monkeypatch.setattr(budget, "take", lambda provider, asker: False)
    assert md_loop.run(_take(Asker.ADMIN_PAGE), 5.0, "deny") is False
    stats = md_loop.stats()
    assert stats["denied"] == 1 and stats["budget_timeouts"] == 0


def test_a_take_slower_than_the_timeout_is_a_denial(monkeypatch):
    monkeypatch.setattr(md_loop, "BUDGET_TAKE_TIMEOUT_S", 0.1)
    release = threading.Event()

    def slow_take(provider, asker):
        release.wait(2.0)
        return True
    monkeypatch.setattr(budget, "take", slow_take)
    try:
        t0 = time.monotonic()
        assert md_loop.run(_take(), 5.0, "slow") is False
        assert time.monotonic() - t0 < 1.0
        stats = md_loop.stats()
        assert stats["denied"] == 1 and stats["budget_timeouts"] == 1
    finally:
        release.set()


def test_the_loop_keeps_beating_while_a_take_blocks(monkeypatch):
    monkeypatch.setattr(md_loop, "HEARTBEAT_S", 0.02)
    release = threading.Event()
    monkeypatch.setattr(budget, "take", lambda provider, asker: release.wait(2.0))
    pending = md_loop.submit(_take(), "blocking-take")
    time.sleep(0.3)
    try:
        assert md_loop._clock() - md_loop._state.beat < 0.2
        assert md_loop.stats()["restarts"] == 0
    finally:
        release.set()
        assert pending.result(timeout=3.0) is True


def test_a_raising_take_fails_open(monkeypatch):
    def boom(provider, asker):
        raise RuntimeError("store gone")
    monkeypatch.setattr(budget, "take", boom)
    assert md_loop.run(_take(), 5.0, "boom") is True
    assert md_loop.stats()["denied"] == 0


def test_gate_for_takes_one_token_per_request_at_its_asker(takes):
    gate = md_loop.gate_for(PROVIDER_ALPACA, Asker.ADMIN_PAGE)

    async def two():
        return [await gate("bars"), await gate("snapshots")]

    assert md_loop.run(two, 5.0, "gate") == [True, True]
    assert [(p, a) for p, a, _ in takes] == [(PROVIDER_ALPACA, Asker.ADMIN_PAGE)] * 2


def test_take_timeout_defaults_to_the_side_pool_checkout_timeout(monkeypatch):
    monkeypatch.setattr(md_loop, "BUDGET_TAKE_TIMEOUT_S", 0.0)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 1000)
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 250)
    expected = 1.0 + 0.25 + side_engine._CONNECT_TIMEOUT_S
    assert side_engine.checkout_timeout_s() == pytest.approx(expected)
    assert md_loop._take_timeout_s() == pytest.approx(expected)
    monkeypatch.setattr(md_loop, "BUDGET_TAKE_TIMEOUT_S", 0.4)
    assert md_loop._take_timeout_s() == pytest.approx(0.4)


def test_shutdown_drops_the_budget_pool_and_the_semaphore(takes):
    md_loop.run(_take(), 5.0, "warm")
    md_loop.run(_peak(2), 5.0, "slot")
    md_loop.shutdown()
    assert md_loop._budget is None and md_loop._sem is None
    assert md_loop.stats()["in_flight_max"] == 0


def test_the_take_sees_the_callers_context_on_the_budget_thread(monkeypatch):
    marker = contextvars.ContextVar("v262_marker", default="unset")
    seen = []

    def fake_take(provider, asker):
        seen.append(marker.get())
        return True
    monkeypatch.setattr(budget, "take", fake_take)
    token = marker.set("caller")
    try:
        assert md_loop.run(_take(), 5.0, "context") is True
    finally:
        marker.reset(token)
    assert seen == ["caller"]
