# v262 — Async fetch path and quote freshness, part 2: market-data loop and router hooks

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Contracts`, `## Parallelisation`, `## Handoff` and the task ledger live there; every task below implicitly includes the Global Constraints.

Part 2 builds the process-wide market-data loop (`md_loop`) that the async
Alpaca client from part 1 runs on, and the router/data hooks through which
part 3's scan glue swaps only the network call and the yfinance call. With
`MARKETDATA_ASYNC=off` (the default) nothing in this part is reached: the hooks
default to today's calls, byte for byte. V262-8b (threading the hooks through
`data.py`) sits in part 2b, `2026-12-03-v262-async-fetch-and-quote-freshness_2b-data-hooks.md`.

# Phase 3 — Market-data loop

### Task V262-6: md_loop: daemon loop, `run`/`submit` with deadline, heartbeat watchdog, restarts

**Model:** opus — threading plus asyncio lifecycle with a stuck-loop watchdog; a subtle race here stalls every scan.

**Cross-plan gate:** needs **V261-1** merged (`config.PROCESS_ROLE`, used in the loop thread's name). Check with `git grep -n "PROCESS_ROLE" -- swingbot/config.py`; no hit means stop and report. Needs V262-2 merged (the config keys exist; this task reads none of them yet, V262-7 does).

**Files:**
- Create: `swingbot/core/marketdata/md_loop.py`
- Create: `tests/marketdata/test_md_loop.py` (suite `market-data`, directory already in it)

**Interfaces:**
- Consumes: `swallowed(log, tag, exc, msg, *args, level=, exc_info=)` (`swingbot/core/infra/swallowed.py`); `config.PROCESS_ROLE` (V261-1, read with `getattr(config, "PROCESS_ROLE", "local")`).
- Produces (index `## Contracts`, V262-6):
  - `HEARTBEAT_S = 1.0`, `STUCK_AFTER_S = 10.0`, `MAX_RESTARTS_PER_SCAN = 2`.
  - `run(fn: Callable[[], Awaitable[T]], deadline_s: float, label: str) -> T | None` — blocks the caller up to `deadline_s`. On the deadline: the future is cancelled (the coroutine sees `CancelledError`), `stats()["timeouts"] += 1`, `swallowed(log, "marketdata.md_loop.run", TimeoutError(label), ...)`, returns None. When `fn` raises anything (a `TimeoutError` of its own included): `stats()["errors"] += 1`, `swallowed(log, "marketdata.md_loop.run_failed", ...)`, returns None. Calling `run`/`submit` from the loop thread itself raises `RuntimeError` (it would deadlock).
  - `submit(fn: Callable[[], Awaitable[T]], label: str) -> concurrent.futures.Future` — never blocks; `fn()` is called on the loop thread.
  - `begin_scan() -> None` (resets the per-scan restart count); `sync_fallback() -> bool` (True once `MAX_RESTARTS_PER_SCAN` restarts happened since `begin_scan`); `generation() -> int` (0 before the first start, 1 for the first loop, +1 per restart); `stats() -> dict` with exactly the keys `timeouts`, `errors`, `restarts`, `denied`, `budget_timeouts`, `in_flight_max` (the last three are filled by V262-7); `shutdown() -> None` (stops and forgets the loop, zeroes the stats and the scan count; tests).
  - Private, extended by V262-7: `_ensure() -> _LoopState` (the one place a loop is started or restarted), `_bump(key, n=1)`, `_lock`, `_stats_lock`, `_stats`, `_STAT_KEYS`.

**Design notes:**
- The loop thread is created lazily on the first `run`/`submit`, is a daemon, and is named `md-loop-<role>-<generation>`. It is never the Discord loop: nothing here touches the caller's event loop.
- The watchdog runs on the *caller's* side: `_ensure()` (under `_lock`) checks that the thread is alive and the heartbeat is younger than `STUCK_AFTER_S` before every hand-off. A stuck loop is abandoned (a `stop` is queued on it; if it ever unblocks it exits) and a fresh loop starts. `log.error` names the generation and the reason. `HEARTBEAT_S` and `STUCK_AFTER_S` are read at use time so tests can shrink them.
- `run` waits with `concurrent.futures.wait` (as `_run_bounded` does) and only then reads the result, so a `TimeoutError` raised *by* `fn` is an error, never mistaken for the deadline. (`concurrent.futures.CancelledError` is an `Exception` subclass on 3.11, so the one handler covers it.)
- Two swallowed tags, one per path (`tests/infra/test_swallowed_ratchet.py` rule 3): the deadline path is not a handler and uses `marketdata.md_loop.run`; the handler uses `marketdata.md_loop.run_failed`. No untagged `except Exception` is added, so `BASELINE` does not move.
- Every function stays under complexity 15 (all ≤ 4 here).

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_md_loop.py`

```python
"""v262 V262-6: the market-data loop -- deadline, cancel, watchdog, restarts."""
from __future__ import annotations

import asyncio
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_md_loop.py`
Expected: FAIL — `ImportError: cannot import name 'md_loop' from 'swingbot.core.marketdata'`.

- [ ] **Step 3: Write the module** — `swingbot/core/marketdata/md_loop.py`

```python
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
    if state.thread is None or not state.thread.is_alive():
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
    """The live loop: started on first use, restarted when dead or stuck."""
    global _state
    with _lock:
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
    state = _ensure()
    log.debug("md_loop submit %s (generation %d)", label, state.generation)
    return asyncio.run_coroutine_threadsafe(_invoke(fn, contextvars.copy_context()), state.loop)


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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_md_loop.py`
Expected: PASS (14 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (two new tags, both literal and `marketdata.`-prefixed; no untagged handler added).

- [ ] **Step 5: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/marketdata/md_loop.py`
Expected: no output (every function below C).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/md_loop.py tests/marketdata/test_md_loop.py
git commit -m "feat(marketdata): v262 md_loop -- daemon asyncio loop, deadline run/submit, heartbeat watchdog (V262-6)"
```

### Task V262-7: md_loop: concurrency slot (SIGHUP rebuild) and budget take on an executor

**Model:** sonnet — extends the V262-6 module along a fixed contract; the tests pin each behaviour.

**Cross-plan gate:** needs **V260-11** merged (role-sized side pool and `MARKETDATA_PG_POOL_TIMEOUT_MS`; check `git grep -n "def connection_budget" -- swingbot/core/db/side_engine.py`) and **V261-10** merged (a store error inside `budget.take` emits `budget.failed_open`, which Goal 2 reads; check `git grep -n "failed_open" -- swingbot/core/marketdata/shared/counters.py`). No hit on either means stop and report. Needs V262-6 merged.

**Files:**
- Modify: `swingbot/core/marketdata/md_loop.py`
- Modify: `swingbot/core/db/side_engine.py` (one function and a docstring paragraph)
- Create: `tests/marketdata/test_md_loop_budget.py` (suite `market-data`)

**Interfaces:**
- Consumes: V262-6 `md_loop` (`_ensure`, `submit`, `_bump`, `_lock`, `_stats_lock`, `_stats`, `_STAT_KEYS`, `generation`, `shutdown`); `budget.take(provider, asker) -> bool` (`shared/budget.py:58`, blocking Postgres, fails open); `config.MARKETDATA_ASYNC_CONCURRENCY` (V262-2); `config.MARKETDATA_PG_POOL_TIMEOUT_MS` (V260-9), `config.MARKETDATA_PG_TIMEOUT_MS`, `side_engine._CONNECT_TIMEOUT_S` (exist).
- Produces (index `## Contracts`, V262-7):
  - `MD_BUDGET_THREADS = 2`.
  - `BUDGET_TAKE_TIMEOUT_S: float = 0.0` — seconds a take may run before it counts as a denial; `0.0` means "the side pool's checkout timeout", `side_engine.checkout_timeout_s()`, read at each take (tests set a small positive value).
  - `slot() -> AsyncContextManager` — one place under the `MARKETDATA_ASYNC_CONCURRENCY` semaphore (clamped 1..8). The semaphore is keyed by `(generation(), concurrency)` and rebuilt by `submit` (so by `run` too) when either changed: after a SIGHUP the next hand-off gets the new size, a restarted loop never reuses a semaphore bound to the old one, and a request already holding a place keeps the semaphore it got. Entering/leaving updates `stats()["in_flight_max"]`.
  - `async take(provider: str, asker: Asker) -> bool` — `budget.take` on a dedicated `MD_BUDGET_THREADS`-thread executor (`md-budget-*`), never on the loop thread. Denied: `stats()["denied"] += 1`, False. Slower than the timeout: `denied` and `budget_timeouts` += 1, WARNING, False (the executor thread finishes on its own). Raising: swallowed under `marketdata.md_loop.take`, True (fails open, as `budget.take` itself does).
  - `gate_for(provider: str, asker: Asker) -> Callable[[str], Awaitable[bool]]` — the `gate(kind)` `AsyncAlpaca` awaits before each request: one `take` per request, whatever the kind.
  - `side_engine.checkout_timeout_s() -> float` — `(MARKETDATA_PG_POOL_TIMEOUT_MS + MARKETDATA_PG_TIMEOUT_MS) / 1000 + _CONNECT_TIMEOUT_S`.

**Design notes:**
- The executor and the semaphore survive loop restarts' callers but not `shutdown()`, which now also shuts the executor (`wait=False, cancel_futures=True`) and forgets the semaphore.
- The executor has its own lock (`_budget_lock`) so a loop thread asking for it never waits on `_lock`, which `_ensure()` can hold while it starts a fresh loop.
- The md_loop's two budget threads draw on the process's existing role-sized side pool (V260-10); no new pool, so `connection_budget` (V260-11) is unchanged. Say so in `side_engine`'s module docstring.
- One new swallowed tag (`marketdata.md_loop.take`); the `TimeoutError` handler catches no `Exception` and logs plainly, so the ratchet's `BASELINE` does not move.
- Tests use the existing tier-5 asker `Asker.ADMIN_PAGE` where a low tier is wanted; this task does not depend on V262-3.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_md_loop_budget.py`

```python
"""v262 V262-7: md_loop's concurrency slot and the budget take off the loop thread."""
from __future__ import annotations

import asyncio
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_md_loop_budget.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.md_loop' has no attribute 'slot'` (and `take`, `gate_for`, `checkout_timeout_s`).

- [ ] **Step 3: Add `checkout_timeout_s` to `swingbot/core/db/side_engine.py`**

Below `pool_limits()` (as V260-10 left it), add:

```python
def checkout_timeout_s() -> float:
    """The longest one healthy side-pool call takes: pool wait + connect + one statement.

    v262: md_loop runs ``budget.take`` on its two-thread executor and counts a
    take slower than this as a denial for that one request.
    """
    pool_ms = float(config.MARKETDATA_PG_POOL_TIMEOUT_MS)
    statement_ms = float(config.MARKETDATA_PG_TIMEOUT_MS)
    return (pool_ms + statement_ms) / 1000.0 + _CONNECT_TIMEOUT_S
```

Append this paragraph to the module docstring, before its closing `"""`:

```text
v262: md_loop's budget executor (``md_loop.MD_BUDGET_THREADS`` = 2 threads)
draws on this same role-sized pool -- it opens no pool of its own, so
``connection_budget`` counts it already. ``checkout_timeout_s()`` is how long
md_loop lets one budget take run before it counts as a denial.
```

- [ ] **Step 4: Extend `swingbot/core/marketdata/md_loop.py`**

1. Imports — add beside the existing ones:

```python
from concurrent.futures import ThreadPoolExecutor

from swingbot.core.db import side_engine
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.kinds import Asker
```

2. Constants and state — below `MAX_RESTARTS_PER_SCAN`:

```python
MD_BUDGET_THREADS = 2
#: Seconds one budget take may run before it counts as a denial. 0.0 means the
#: side pool's own checkout timeout (side_engine.checkout_timeout_s()).
BUDGET_TAKE_TIMEOUT_S: float = 0.0
```

and below `_stats = ...`:

```python
_budget_lock = threading.Lock()
_budget: ThreadPoolExecutor | None = None
_slot_key: tuple[int, int] | None = None
_sem: asyncio.Semaphore | None = None
_in_flight = 0
```

3. In `submit`, right after `state = _ensure()`, add `_refresh_slot(state.generation)`.

4. Add, after `submit`/`run` and before `begin_scan`:

```python
def _concurrency() -> int:
    return max(1, min(8, int(float(config.MARKETDATA_ASYNC_CONCURRENCY))))


def _refresh_slot(gen: int) -> asyncio.Semaphore:
    """The semaphore for (loop generation, configured size); rebuilt when either changed."""
    global _slot_key, _sem
    key = (gen, _concurrency())
    with _lock:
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
    return _Slot(sem if sem is not None else _refresh_slot(generation()))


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
    pending = asyncio.get_running_loop().run_in_executor(_budget_pool(), budget.take, provider, asker)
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
```

5. Replace `shutdown` with:

```python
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
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_md_loop_budget.py`
Expected: PASS (17 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_md_loop.py`
Expected: PASS (V262-6's 14 tests unchanged).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_shared_budget.py`
Expected: PASS (`budget.py` is untouched; this pins it).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS.

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/marketdata/md_loop.py swingbot/core/db/side_engine.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/md_loop.py swingbot/core/db/side_engine.py tests/marketdata/test_md_loop_budget.py
git commit -m "feat(marketdata): v262 md_loop concurrency slot and off-loop budget take (V262-7)"
```


# Phase 4 — Router and data hooks

### Task V262-8: Router accepts `ask` / `ask_bars` hooks; `split_alpaca`

**Model:** sonnet — keyword-only hooks on two router functions with defaults that keep today's calls; mechanical, pinned by fakes.

**Cross-plan gate:** needs **V261-8** merged (it edits `router.py`; this task is written on top of it). Check with `git grep -n "def emit_call" -- swingbot/core/marketdata/call_events.py`; no hit means stop and report. Needs V262-5 merged (ledger order; this task imports nothing from it).

**Split:** this task adds the router hooks; V262-8b (part 2b) threads them through `data.py` and adds `price_batch_quote_times`.

**Files:**
- Modify: `swingbot/core/marketdata/providers/router.py` (`latest_quotes`, `daily_bars`; new `split_alpaca`, `_answers`, `_bar_parts`)
- Create: `tests/marketdata/test_router_ask_hooks.py` (suite `market-data`)

**Interfaces:**
- Consumes: `router._split`, `router._ask_alpaca(kind, wanted) -> (dict, frozenset)`, `router._attempt_many("daily_bars", batches, period) -> list[dict | None]`, `symbols_per_request(period)` (exist).
- Produces (index `## Contracts`, V262-8):
  - `router.latest_quotes(tickers, yf_fetch, *, ask=None)` — `ask(kind, wanted) -> (answers, old_set)` replaces `_ask_alpaca(kind, wanted)` for the Alpaca-bound tickers; it is never called with an empty `wanted`.
  - `router.daily_bars(tickers, period, yf_fetch, *, ask_bars=None)` — `ask_bars(batches: list[list[str]], period) -> list[dict | None]` replaces `_attempt_many("daily_bars", batches, period)`; never called with no batches.
  - `router.split_alpaca(tickers: list[str]) -> tuple[list[str], list[str]]` — the public form of `_split`.

**Design notes:**
- **A default call stays today's call, byte for byte**: with no hook, `latest_quotes` reaches `_ask_alpaca` and `daily_bars` reaches `_attempt_many` exactly as now (empty lists included).
- Only the Alpaca call is swapped. The yfinance fetch, source tags (`alpaca`, `yfinance`, `yfinance-fallback`, `yfinance-old-print`), `_last_source`, `_stats`, the spot paths and `_merge` stay one code path.
- The async path gets no breaker accounting from the router (`_attempt_many`'s `_account` is skipped with `ask_bars`): the hook owns its errors, which `AsyncAlpaca` reports as `provider.call` events (V262-4). `_split` still refuses when the sync breaker is open, so the async path never routes round an open breaker.
- No `except` is added.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_router_ask_hooks.py`

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_router_ask_hooks.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.providers.router' has no attribute 'split_alpaca'` and `TypeError: latest_quotes() got an unexpected keyword argument 'ask'`.

- [ ] **Step 3: Add the hooks** — `swingbot/core/marketdata/providers/router.py`

Below `_split`, add:

```python
def split_alpaca(tickers):
    """v262: (Alpaca-bound, yfinance-bound) exactly as this router splits them,
    for the scan's async path, which must route the way the router would."""
    return _split(tickers)
```

Below `_ask_alpaca`, add:

```python
def _answers(kind: str, wanted: list, ask) -> tuple[dict, frozenset]:
    """v262: the Alpaca live answer -- from ``ask`` (the scan's md_loop path)
    when given, else today's ``_ask_alpaca``. ``ask`` never sees an empty list."""
    if ask is None or not wanted:
        return _ask_alpaca(kind, wanted)
    got, old = ask(kind, list(wanted))
    return dict(got or {}), frozenset(old or ())


def _bar_parts(batches: list, period, ask_bars) -> list:
    """v262: one result per batch -- from ``ask_bars`` when given (never with no
    batches), else today's bounded sync batches."""
    if ask_bars is None:
        return _attempt_many("daily_bars", batches, period)
    return ask_bars(batches, period) if batches else []
```

Change `daily_bars` — the signature, a docstring and the batch loop only:

```python
def daily_bars(tickers, period, yf_fetch, *, ask_bars=None):
    """v262: ``ask_bars(batches, period)`` replaces the sync Alpaca batches when given."""
    spot, tickers = spot_metals.split_spot(tickers)
    wanted, rest = _split(tickers)

    def fetch(ts):
        return yf_fetch(ts, period)

    side = _spot_alongside(spot, tickers, wanted, fetch)
    n = symbols_per_request(period)
    batches = [wanted[i:i + n] for i in range(0, len(wanted), n)]
    got = {}
    for part in _bar_parts(batches, period, ask_bars):
        got.update(part or {})
    misses = [t for t in wanted if t not in got]
    _log_fallback("daily_bars", misses)
    out = _merge(got, rest, misses, fetch)
    out.update(side.result() if side is not None else _spot_daily(spot, out, fetch))
    return out
```

Change `latest_quotes` — the signature, one docstring sentence and the `_ask_alpaca` call only:

```python
def latest_quotes(tickers, yf_fetch, *, ask=None):
    """v171: latest_prices' routing with timestamps. A symbol whose Alpaca
    answer has no fresh trade price is re-asked from yfinance, keeping the
    Alpaca bid/ask on the merged detail; v223 tags an old print
    yfinance-old-print and a real miss yfinance-fallback. v262: ``ask(kind,
    wanted)`` replaces the sync Alpaca call when given."""
    spot, tickers = spot_metals.split_spot(tickers)
    wanted, rest = _split(tickers)
    got, old_set = _answers("quote", wanted, ask)
    # ... every following line of the function unchanged ...
```

If V261-8 changed any line of these two functions, keep its lines and change only the signature and the one call named above.

- [ ] **Step 4: Run the new tests and the router's neighbours**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_router_ask_hooks.py`
Expected: PASS (11 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_provider_router.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_provider_router_robust.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_router_shared_budget.py`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/marketdata/providers/router.py`
Expected: no line for `daily_bars`, `latest_quotes`, `split_alpaca`, `_answers` or `_bar_parts`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/providers/router.py tests/marketdata/test_router_ask_hooks.py
git commit -m "feat(marketdata): v262 router ask/ask_bars hooks and split_alpaca (V262-8)"
```

