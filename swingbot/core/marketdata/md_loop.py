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
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

from swingbot import config
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)
T = TypeVar("T")

HEARTBEAT_S = 1.0
STUCK_AFTER_S = 10.0
MAX_RESTARTS_PER_SCAN = 2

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
    """Stop and forget the loop, zero the counters (tests, process exit)."""
    global _state, _scan_restarts
    with _lock:
        state, _state, _scan_restarts = _state, None, 0
    if state is not None:
        _stop(state)
        if state.thread is not None and state.thread is not threading.current_thread():
            state.thread.join(_STOP_JOIN_S)
    with _stats_lock:
        for key in _STAT_KEYS:
            _stats[key] = 0
