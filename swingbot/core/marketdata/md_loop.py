"""v262: the market-data loop -- one asyncio loop per process on its own daemon thread.

The scan thread (and, from v263, the live-price loop and the stop monitor)
hands it coroutines through ``run`` -- blocking, with a hard deadline, giving
the result or None exactly like ``scanning.fetch._run_bounded`` -- or
``submit`` (a future, no wait). It is **never** the Discord loop: it lives on
a daemon thread this module starts lazily, ``md-loop-<role>-<generation>``.

Hang safety: the deadline cancels the coroutine and returns on time;
per-request timeouts live in the client. A loop can be alive but stuck (a
blocking call on its thread), which "thread died" never catches, so a
heartbeat coroutine stamps ``beat`` every ``HEARTBEAT_S`` and every hand-off
checks its age first. Past ``STUCK_AFTER_S`` the loop is abandoned (it is a
daemon; a queued ``stop`` ends it if it ever unblocks) and a fresh one starts.
``MAX_RESTARTS_PER_SCAN`` restarts since ``begin_scan()`` turn
``sync_fallback()`` on for the rest of that scan.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import contextvars
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

from swingbot import config
from swingbot.core.db import side_engine
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.kinds import Asker

log = logging.getLogger(__name__)
T = TypeVar("T")

HEARTBEAT_S = 1.0
STUCK_AFTER_S = 10.0
MAX_RESTARTS_PER_SCAN = 2
MD_BUDGET_THREADS = 2
#: Seconds one budget take may run before it counts as a denial. 0.0 means the
#: side pool's own checkout timeout (side_engine.checkout_timeout_s()).
BUDGET_TAKE_TIMEOUT_S: float = 0.0

_START_WAIT_S = 5.0
_STOP_JOIN_S = 2.0
_STAT_KEYS = ("timeouts", "errors", "restarts", "denied", "budget_timeouts", "in_flight_max")

_clock = time.monotonic


@dataclass
class _LoopState:
    loop: asyncio.AbstractEventLoop
    generation: int
    beat: float
    thread: threading.Thread | None = None


_lock = threading.Lock()
_stats_lock = threading.Lock()
_state: _LoopState | None = None
_scan_restarts = 0
_stats: dict[str, int] = dict.fromkeys(_STAT_KEYS, 0)
# Its own lock: a loop thread asking for the executor must never wait on _lock,
# which _ensure() can hold while it starts a fresh loop.
_budget_lock = threading.Lock()
_budget: ThreadPoolExecutor | None = None
_slot_key: tuple[int, int] | None = None
_sem: asyncio.Semaphore | None = None
_in_flight = 0


def _bump(key: str, n: int = 1) -> None:
    with _stats_lock:
        _stats[key] += n


def stats() -> dict:
    """Lifetime counters of this process's loop (a copy)."""
    with _stats_lock:
        return dict(_stats)


async def _heartbeat(state: _LoopState) -> None:
    while True:
        state.beat = _clock()
        await asyncio.sleep(HEARTBEAT_S)


def _drain(loop: asyncio.AbstractEventLoop) -> None:
    """Cancel what is left on a stopped loop so closing it warns about nothing."""
    tasks = asyncio.all_tasks(loop)
    for task in tasks:
        task.cancel()
    if tasks:
        loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))


def _serve(state: _LoopState, ready: threading.Event) -> None:
    asyncio.set_event_loop(state.loop)
    state.loop.create_task(_heartbeat(state))
    state.loop.call_soon(ready.set)
    try:
        state.loop.run_forever()
    finally:
        _drain(state.loop)
        state.loop.close()


def _thread_name(generation: int) -> str:
    return f"md-loop-{getattr(config, 'PROCESS_ROLE', 'local')}-{generation}"


def _start(generation: int) -> _LoopState:
    state = _LoopState(loop=asyncio.new_event_loop(), generation=generation, beat=_clock())
    ready = threading.Event()
    state.thread = threading.Thread(target=_serve, args=(state, ready),
                                    name=_thread_name(generation), daemon=True)
    state.thread.start()
    ready.wait(_START_WAIT_S)
    return state


def _dead_reason(state: _LoopState) -> str | None:
    if state.thread is None or not state.thread.is_alive() or state.loop.is_closed():
        return "thread died"
    age = _clock() - state.beat
    if age > STUCK_AFTER_S:
        return f"heartbeat {age:.1f}s old"
    return None


def _stop(state: _LoopState) -> None:
    with contextlib.suppress(RuntimeError):   # the loop is already closed
        state.loop.call_soon_threadsafe(state.loop.stop)


def _restart_locked(old: _LoopState, reason: str) -> _LoopState:
    global _state, _scan_restarts
    log.error("md_loop generation %d: %s -- abandoning it and starting a fresh loop",
              old.generation, reason)
    _stop(old)
    _state = _start(old.generation + 1)
    _scan_restarts += 1
    _bump("restarts")
    return _state


def _ensure() -> _LoopState:
    """The live loop: started on first use, restarted when dead or stuck.

    The caller holds ``_lock`` and keeps holding it through the hand-off, so
    no shutdown() or restart can close the loop in between.
    """
    global _state
    if _state is None:
        _state = _start(1)
        return _state
    reason = _dead_reason(_state)
    return _state if reason is None else _restart_locked(_state, reason)


def _check_caller() -> None:
    state = _state
    if state is not None and threading.current_thread() is state.thread:
        raise RuntimeError("md_loop called from the market-data loop itself (would deadlock)")


async def _call(fn: Callable[[], Awaitable[T]]) -> T:
    return await fn()


async def _invoke(fn: Callable[[], Awaitable[T]], ctx: contextvars.Context) -> T:
    # Run fn in the caller's context: the router's asker and v261's scan_id
    # are ContextVars, and a task on the loop thread would otherwise see the
    # loop's own (default) values. Cancelling this coroutine cancels the task.
    return await asyncio.get_running_loop().create_task(_call(fn), context=ctx)


def submit(fn: Callable[[], Awaitable[T]], label: str) -> concurrent.futures.Future:
    """Schedule ``fn()`` on the loop and return its future at once."""
    _check_caller()
    ctx = contextvars.copy_context()
    # One critical section: ensure + hand-off. run_coroutine_threadsafe only
    # queues a callback, so nothing under the lock blocks on the loop.
    with _lock:
        state = _ensure()
        # Before the hand-off, so the coroutine never sees a stale semaphore.
        _refresh_slot_locked(state.generation)
        future = asyncio.run_coroutine_threadsafe(_invoke(fn, ctx), state.loop)
    log.debug("md_loop submit %s (generation %d)", label, state.generation)
    return future


def run(fn: Callable[[], Awaitable[T]], deadline_s: float, label: str) -> T | None:
    """``fn()``'s result, or None on the deadline (cancelled) or on any error."""
    future = submit(fn, label)
    done, _ = concurrent.futures.wait([future], timeout=deadline_s)
    if future not in done:
        future.cancel()
        _bump("timeouts")
        swallowed(log, "marketdata.md_loop.run", TimeoutError(label),
                  "%s did not finish within %ss -- cancelled", label, deadline_s,
                  level=logging.ERROR)
        return None
    try:
        return future.result()
    except Exception as exc:  # noqa: BLE001 - run's contract is "result or None"
        _bump("errors")
        swallowed(log, "marketdata.md_loop.run_failed", exc, "%s failed: %s", label, exc,
                  level=logging.ERROR, exc_info=True)
        return None


def _concurrency() -> int:
    return max(1, min(8, int(float(config.MARKETDATA_ASYNC_CONCURRENCY))))


def _refresh_slot_locked(gen: int) -> asyncio.Semaphore:
    """The semaphore for (loop generation, configured size). The caller holds ``_lock``."""
    global _slot_key, _sem
    key = (gen, _concurrency())
    if _sem is None or _slot_key != key:
        _sem, _slot_key = asyncio.Semaphore(key[1]), key
    return _sem


def _flight(delta: int) -> None:
    global _in_flight
    with _stats_lock:
        _in_flight += delta
        _stats["in_flight_max"] = max(_stats["in_flight_max"], _in_flight)


class _Slot:
    """One request's place under the semaphore it was handed out with."""

    def __init__(self, sem: asyncio.Semaphore):
        self._sem = sem

    async def __aenter__(self) -> "_Slot":
        await self._sem.acquire()
        _flight(1)
        return self

    async def __aexit__(self, *exc_info) -> bool:
        _flight(-1)
        self._sem.release()
        return False


def slot() -> _Slot:
    """The ``MARKETDATA_ASYNC_CONCURRENCY`` limit around one HTTP request."""
    sem = _sem
    if sem is None:
        with _lock:
            sem = _refresh_slot_locked(generation())
    return _Slot(sem)


def _budget_pool() -> ThreadPoolExecutor:
    global _budget
    with _budget_lock:
        if _budget is None:
            _budget = ThreadPoolExecutor(max_workers=MD_BUDGET_THREADS,
                                         thread_name_prefix="md-budget")
        return _budget


def _take_timeout_s() -> float:
    return float(BUDGET_TAKE_TIMEOUT_S) or side_engine.checkout_timeout_s()


async def take(provider: str, asker: Asker) -> bool:
    """One shared budget token, taken on the budget executor -- never on this loop's thread."""
    limit = _take_timeout_s()
    # run_in_executor drops ContextVars; budget.take reads the asker's freshness
    # and its fail-open event reads the scan_id.
    ctx = contextvars.copy_context()
    pending = asyncio.get_running_loop().run_in_executor(
        _budget_pool(), ctx.run, budget.take, provider, asker)
    try:
        ok = await asyncio.wait_for(pending, timeout=limit)
    except TimeoutError:
        _bump("budget_timeouts")
        _bump("denied")
        log.warning("md_loop: budget take for %s/%s took over %.2fs -- counted as a denial",
                    provider, getattr(asker, "value", asker), limit)
        return False
    except Exception as exc:  # noqa: BLE001 - fail open, as budget.take itself does
        swallowed(log, "marketdata.md_loop.take", exc, "md_loop: budget take raised: %s", exc)
        return True
    if not ok:
        _bump("denied")
    return bool(ok)


def gate_for(provider: str, asker: Asker) -> Callable[[str], Awaitable[bool]]:
    """``AsyncAlpaca``'s ``gate(kind)``: one token per HTTP request at ``asker``."""
    async def gate(kind: str) -> bool:
        return await take(provider, asker)
    return gate


def begin_scan() -> None:
    """A new scan: restarts counted from here decide ``sync_fallback()``."""
    global _scan_restarts
    with _lock:
        _scan_restarts = 0


def sync_fallback() -> bool:
    """True once this scan restarted the loop ``MAX_RESTARTS_PER_SCAN`` times."""
    return _scan_restarts >= MAX_RESTARTS_PER_SCAN


def generation() -> int:
    state = _state
    return 0 if state is None else state.generation


def shutdown() -> None:
    """Stop and forget the loop, its executor and semaphore; zero the counters (tests, exit)."""
    global _state, _scan_restarts, _budget, _sem, _slot_key, _in_flight
    with _lock:
        state, _state, _scan_restarts = _state, None, 0
        _sem, _slot_key = None, None
    if state is not None:
        _stop(state)
        if state.thread is not None and state.thread is not threading.current_thread():
            state.thread.join(_STOP_JOIN_S)
    with _budget_lock:
        pool, _budget = _budget, None
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
    with _stats_lock:
        _in_flight = 0
        for key in _STAT_KEYS:
            _stats[key] = 0
