"""v262 V262-6: the market-data loop -- deadline, cancel, watchdog, restarts."""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import threading
import time

import pytest

from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.marketdata import md_loop


@pytest.fixture(autouse=True)
def fresh_loop():
    md_loop.shutdown()
    yield
    md_loop.shutdown()


@pytest.fixture
def fast_watchdog(monkeypatch):
    monkeypatch.setattr(md_loop, "HEARTBEAT_S", 0.02)
    monkeypatch.setattr(md_loop, "STUCK_AFTER_S", 0.3)


def _value(v):
    async def go():
        return v
    return go


def _block_loop(release: threading.Event):
    """Occupy the loop thread with a *blocking* call -- alive but stuck."""
    async def blocker():
        release.wait(5.0)
    return md_loop.submit(blocker, "blocker")


def _tag_count(tag: str) -> int:
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


def test_run_returns_the_coroutine_result():
    assert md_loop.run(_value(42), 2.0, "answer") == 42


def test_stats_carry_exactly_the_contract_keys():
    assert set(md_loop.stats()) == {"timeouts", "errors", "restarts", "denied",
                                    "budget_timeouts", "in_flight_max"}
    assert all(v == 0 for v in md_loop.stats().values())


def test_the_loop_is_its_own_daemon_thread_never_the_callers_loop():
    seen = {}

    async def where():
        seen["thread"] = threading.current_thread()
        seen["loop"] = asyncio.get_running_loop()
        return True

    async def discord_like():
        caller = asyncio.get_running_loop()
        ok = await asyncio.to_thread(md_loop.run, where, 2.0, "where")
        return caller, ok

    caller, ok = asyncio.run(discord_like())
    assert ok is True
    assert seen["loop"] is not caller
    assert seen["thread"] is not threading.main_thread()
    assert seen["thread"].daemon
    assert seen["thread"].name.startswith("md-loop-") and seen["thread"].name.endswith("-1")


def test_the_thread_name_carries_the_process_role(monkeypatch):
    from swingbot import config
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    names = {}

    async def name():
        names["n"] = threading.current_thread().name
    md_loop.run(name, 2.0, "name")
    assert names["n"] == "md-loop-bot-1"


def test_started_lazily_once_and_reused():
    assert md_loop.generation() == 0
    assert md_loop.run(_value(1), 1.0, "a") == 1
    assert md_loop.run(_value(2), 1.0, "b") == 2
    assert md_loop.generation() == 1
    assert md_loop.stats()["restarts"] == 0


def test_deadline_returns_none_cancels_and_counts():
    cancelled = threading.Event()

    async def slow():
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    before = _tag_count("marketdata.md_loop.run")
    t0 = time.monotonic()
    assert md_loop.run(slow, 0.2, "slow") is None
    assert time.monotonic() - t0 < 1.0
    assert cancelled.wait(1.0), "the coroutine was not cancelled on the deadline"
    assert md_loop.stats()["timeouts"] == 1
    assert _tag_count("marketdata.md_loop.run") == before + 1


def test_an_exception_in_fn_returns_none_and_counts_an_error():
    async def boom():
        raise ValueError("nope")

    before = _tag_count("marketdata.md_loop.run_failed")
    assert md_loop.run(boom, 1.0, "boom") is None
    assert md_loop.stats()["errors"] == 1 and md_loop.stats()["timeouts"] == 0
    assert _tag_count("marketdata.md_loop.run_failed") == before + 1


def test_a_timeout_raised_by_fn_is_an_error_not_a_deadline():
    async def own_timeout():
        raise TimeoutError("provider said so")

    assert md_loop.run(own_timeout, 1.0, "own") is None
    assert md_loop.stats()["errors"] == 1 and md_loop.stats()["timeouts"] == 0


def test_submit_returns_a_future_without_blocking():
    gate = threading.Event()

    async def waits():
        while not gate.is_set():
            await asyncio.sleep(0.01)
        return "done"

    fut = md_loop.submit(waits, "waits")
    assert not fut.done()
    gate.set()
    assert fut.result(timeout=2.0) == "done"


_PROBE: contextvars.ContextVar[str] = contextvars.ContextVar("md_loop_probe", default="unset")


def test_fn_sees_the_callers_context_vars():
    # The router's asker and v261's scan_id are ContextVars; a coroutine on
    # the loop thread must see the submitting thread's values, not the loop's.
    async def read():
        return _PROBE.get()

    token = _PROBE.set("caller")
    try:
        assert md_loop.run(read, 2.0, "ctx") == "caller"
    finally:
        _PROBE.reset(token)
    assert md_loop.run(read, 2.0, "ctx-unset") == "unset"


def test_run_from_the_loop_thread_itself_is_refused():
    async def nested():
        return md_loop.run(_value(1), 1.0, "nested")

    assert md_loop.run(nested, 2.0, "outer") is None
    assert md_loop.stats()["errors"] == 1


def test_a_blocked_loop_trips_the_heartbeat_watchdog(fast_watchdog):
    release = threading.Event()
    md_loop.run(_value(0), 1.0, "warm")
    _block_loop(release)
    time.sleep(0.6)
    try:
        assert md_loop.run(_value(7), 1.0, "after") == 7
        assert md_loop.stats()["restarts"] == 1
        assert md_loop.generation() == 2
    finally:
        release.set()


def test_a_dead_loop_thread_is_restarted(fast_watchdog):
    md_loop.run(_value(0), 1.0, "warm")
    state = md_loop._state
    state.loop.call_soon_threadsafe(state.loop.stop)
    state.thread.join(2.0)
    assert not state.thread.is_alive()
    assert md_loop.run(_value(3), 1.0, "after") == 3
    assert md_loop.stats()["restarts"] == 1 and md_loop.generation() == 2


def test_two_restarts_in_one_scan_turn_on_the_sync_fallback(fast_watchdog):
    release = threading.Event()
    md_loop.begin_scan()
    try:
        md_loop.run(_value(0), 1.0, "warm")          # generation 1
        _block_loop(release)
        time.sleep(0.6)
        md_loop.run(_value(0), 1.0, "restart-1")     # generation 2
        assert not md_loop.sync_fallback()
        _block_loop(release)
        time.sleep(0.6)
        assert md_loop.run(_value(5), 1.0, "restart-2") == 5   # generation 3
        assert md_loop.stats()["restarts"] == 2
        assert md_loop.sync_fallback()
        md_loop.begin_scan()
        assert not md_loop.sync_fallback()
        assert md_loop.stats()["restarts"] == 2      # lifetime count survives the scan reset
    finally:
        release.set()


def test_shutdown_forgets_the_loop_and_zeroes_stats():
    async def boom():
        raise ValueError("x")
    md_loop.run(boom, 1.0, "boom")
    thread = md_loop._state.thread
    md_loop.shutdown()
    thread.join(2.0)
    assert not thread.is_alive()
    assert md_loop.generation() == 0
    assert md_loop.stats()["errors"] == 0


def _shutdown_before_handoff(monkeypatch):
    """Run a shutdown() from another thread right before the hand-off --
    the gap a split ensure/hand-off would leave open."""
    real = asyncio.run_coroutine_threadsafe
    fired = []

    def racing(coro, loop):
        if not fired:
            fired.append(threading.Thread(target=md_loop.shutdown))
            fired[0].start()
            fired[0].join(0.3)   # the fixed code holds _lock, so this waits out
        return real(coro, loop)

    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", racing)
    return fired


def test_a_shutdown_racing_run_never_raises(monkeypatch):
    md_loop.run(_value(0), 1.0, "warm")
    fired = _shutdown_before_handoff(monkeypatch)
    assert md_loop.run(_value(7), 2.0, "raced") in (7, None)
    fired[0].join(3.0)
    assert not fired[0].is_alive()


def test_a_shutdown_racing_submit_still_resolves_the_future(monkeypatch):
    md_loop.run(_value(0), 1.0, "warm")
    fired = _shutdown_before_handoff(monkeypatch)
    fut = md_loop.submit(_value(7), "raced")
    fired[0].join(3.0)
    assert not fired[0].is_alive()
    concurrent.futures.wait([fut], timeout=3.0)
    assert fut.done()
