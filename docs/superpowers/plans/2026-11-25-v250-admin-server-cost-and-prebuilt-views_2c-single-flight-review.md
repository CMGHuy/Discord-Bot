# v250 — Part 2c: single-flight review amendment (held-request cap, fresh key)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md)
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md): Goal, Global Constraints, Parallelisation, the task ledger and the Handoff decisions live there and bind the task below.

Task: V250-6b, split out of Part 2's V250-6 by its task review amendment (2026-11-30; read that amendment under V250-6 first, it is the reason for this task). V250-6 is implemented and reviewed (`5aa098d7`); V250-6b runs in the plan's worktree after it and before the Phase A deploy (index Handoff 3), so V250-7 measures the capped module.

# Phase A — resampling and single-flight

### Task V250-6b: Single-flight holds at most seven request threads; a forced-fresh request builds alone

**Model:** sonnet — one small concurrency module and its thread tests, given verbatim and already run on a scratch copy; no design left open.

**Files:**
- Modify: `swingbot/admin/api_v1/single_flight.py` (whole module below: `MAX_HELD_REQUESTS`, `_held`, `held()`, `_leave()`, the cap in `_join`, `try`/`finally` in `run`, `#fresh` in `request_key`)
- Modify: `tests/admin_perf/test_single_flight.py` (one test replaced, six appended)

**Interfaces:**
- Consumes: V250-6's `single_flight` module as committed at `5aa098d7` (`run`, `_join`, `_lead`, `_wait`, `request_key`, `Busy`, `reset`, `_slots`, `_inflight`, `MAX_COLD_BUILDS`, `WAIT_S`); `swingbot.admin.freshness.FRESH_HEADER` (`"X-Swingbot-Fresh"`, `swingbot/admin/freshness.py:34`); `swingbot.admin.events.broker.MAX_CONNECTIONS` (8, `broker.py:85`); `deploy/gunicorn.conf.py` `threads = 16`; the test module's own helpers `sf`, `_until`, `_waiters`, `_in_thread`, `_blocking`, `URL`; conftest `admin_app`, `logged_in`.
- Produces (final; V250-15 and V250-17 rely on them): `MAX_HELD_REQUESTS = 7`; `held() -> int`; `request_key()` returns `"<endpoint>?<normalised query>#<principal repr>"` plus `"#fresh"` when `X-Swingbot-Fresh: 1` is sent (V250-15 no longer edits `single_flight.py`). Every V250-6 name and signature is unchanged.

**Why (V250-6 task review, 2026-11-30; partner: "Fix both now", before the Phase A deploy).**

1. *Waiters were uncapped.* V250-6 caps builds (`MAX_COLD_BUILDS = 2`) but a leader queued for a slot and every waiter still block a request thread for up to `WAIT_S = 25 s`. gunicorn runs one `gthread` worker with 16 threads, 8 of them the SSE broker's, so eight concurrent cold requests could hold every ordinary thread, contrary to the module docstring and spec § B6. The fix counts every request inside `run` (builders, requests waiting for a slot, waiters) and answers the next one 503 `busy` with `Retry-After: 5` at once, before it joins any flight.
2. *Choosing the cap from the web app.* Counted in `frontend/src/app` (2026-11-30): the single-flight routes are the 18 `ANALYTICS_GETS` plus `cancel-precision`. Only the Analytics workspace fires several at once, from `stores/analytics.store.ts` (`RESOLVERS` on a cold load, `LOADERS` on a tab switch, same sets):

   | Tab | Single-flight GETs in flight at once |
   |---|---|
   | Attribution | **7**: by-dimension (`breakdown`), heat-grid, strategies, performance, by-dimension `horizon`, `direction`, `dow` |
   | Execution | 4: exit-quality, journal, performance, override-fidelity |
   | Overview | 3: performance, equity-curve, variance-band |
   | Edge | 3: performance, strategies, calibration |
   | Tuning | 2: tuning/proposals, strategies (only when not loaded yet) |
   | Pipeline, Partials, Benchmark, Cancels | 1 each (plans, partials, benchmark, cancel-precision) |

   Outside Analytics: Research fires `analytics/registry` (1), trade detail `analytics/strategies` (1); the Dashboard, Calendar and Trades pages fire none. The maximum is **7**. The largest cap that leaves at least one of the 8 request threads free is 8 − 1 = **7**, which equals the maximum, so both conditions hold: `MAX_HELD_REQUESTS = 7`. When the Attribution `breakdown` is `horizon`, `direction` or `dow`, two of the seven share one key (one waiter), still seven held threads. Residual risk, accepted by the partner: the web app has no auto-retry, so a page sees a 503 in a panel when another browser tab, a second user or a fast tab switch is still holding threads (a cancelled XHR does not stop the server build); each panel has its retry button (`reload(panel)`), but a 503 on the resolver's first payload fails the tab's route resolution.
3. *A fresh request could join a normal build.* The key omitted `X-Swingbot-Fresh`, so a forced-fresh timing request could receive a non-fresh build already in flight. Index Handoff 16 recommended a key suffix and Handoff 21 assigned it to V250-15; it moves here so Phase A ships it. `X-Swingbot-Fresh: 0` or no header keeps today's key.
4. *Two review strengthenings.* (a) `MAX_COLD_BUILDS` failing builds on a short `WAIT_S`, then a successful run: catches `slots.release()` leaving the `finally`. (b) Two waiters whose results must not be the same object: the existing leader-vs-waiter assertion cannot catch a removed `copy.deepcopy` in `_wait`, because the leader's value is already a different object from `flight.value`.

Checked on a scratch copy of the module below (2026-11-30, loaded under another module name, the route test excepted because it needs the real app): the replaced test and the five non-route new tests pass with the four untouched pure `run` tests (10 passed); each of five mutants fails its target test: `slots.release()` outside `finally`, no `deepcopy` in `_wait`, no `try`/`finally` around `_leave()`, no cap check in `_join`, no `#fresh` suffix.

- [ ] **Step 1: Strengthen the share-one-build test**

In `tests/admin_perf/test_single_flight.py`, replace the whole of `test_concurrent_callers_share_one_build_and_get_copies` with:

```python
def test_concurrent_callers_share_one_build_and_get_copies(sf):
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    compute = _blocking(calls, entered, release, value={"rows": [1, 2]})
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    waiters = [_in_thread(lambda: sf.run("k", compute), out, name) for name in ("b", "c")]
    _until(lambda: _waiters(sf) == 2)
    release.set()
    leader.join(5)
    for waiter in waiters:
        waiter.join(5)
    assert calls == [1]
    assert out["a"] == out["b"] == out["c"] == {"rows": [1, 2]}
    assert out["a"] is not out["b"]
    assert out["b"] is not out["c"] and out["b"]["rows"] is not out["c"]["rows"]
    assert sf._inflight == {}
```

- [ ] **Step 2: Append the cap, no-leak, slot and fresh-key tests**

Append to the end of `tests/admin_perf/test_single_flight.py` (it already imports `threading`, `time`, `pytest` and defines `URL`):

```python
# --- V250-6b: the held-request cap, no leaked count, fresh builds alone ------

class _Abort(BaseException):
    """Not an Exception: proves the held count is released on every exit."""


def _raises(exc):
    def compute():
        raise exc
    return compute


def test_requests_past_the_held_cap_are_busy_at_once(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 5.0)
    builds, spare = sf.MAX_COLD_BUILDS, sf.MAX_HELD_REQUESTS - sf.MAX_COLD_BUILDS
    entered = [threading.Event() for _ in range(builds)]
    release, out = threading.Event(), {}
    threads = [_in_thread(lambda i=i: sf.run(f"k{i}", _blocking([], entered[i], release, value=i)),
                          out, i) for i in range(builds)]
    assert all(event.wait(5) for event in entered)
    threads += [_in_thread(lambda j=j: sf.run(f"k{j % builds}", lambda: "never"), out, f"w{j}")
                for j in range(spare)]
    _until(lambda: sf.held() == sf.MAX_HELD_REQUESTS)
    started = time.monotonic()
    with pytest.raises(sf.Busy) as caught:
        sf.run("k-new", lambda: "never")
    assert time.monotonic() - started < 1.0
    assert caught.value.status == 503 and caught.value.headers == {"Retry-After": "5"}
    assert sf.held() == sf.MAX_HELD_REQUESTS and _waiters(sf) == spare
    release.set()
    for thread in threads:
        thread.join(5)
    assert [out[f"w{j}"] for j in range(spare)] == [j % builds for j in range(spare)]
    assert sf.held() == 0
    assert sf.run("k-new", lambda: "now") == "now"


def test_the_held_cap_leaves_one_request_thread_free():
    import re
    from pathlib import Path

    from swingbot.admin.api_v1 import single_flight
    from swingbot.admin.events import broker
    conf = (Path(__file__).resolve().parents[2] / "deploy" / "gunicorn.conf.py").read_text(encoding="utf-8")
    threads = int(re.search(r"^threads = (\d+)$", conf, re.M).group(1))
    request_threads = threads - broker.MAX_CONNECTIONS
    assert single_flight.MAX_COLD_BUILDS <= single_flight.MAX_HELD_REQUESTS == request_threads - 1


def test_no_exit_path_leaks_a_held_request(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.1)
    assert sf.run("ok", lambda: 1) == 1
    with pytest.raises(RuntimeError):
        sf.run("boom", _raises(RuntimeError("boom")))
    with pytest.raises(_Abort):
        sf.run("abort", _raises(_Abort()))
    slots = sf._slots
    for _ in range(sf.MAX_COLD_BUILDS):
        assert slots.acquire(timeout=1)
    try:
        with pytest.raises(sf.Busy):
            sf.run("slotless", lambda: 1)
    finally:
        for _ in range(sf.MAX_COLD_BUILDS):
            slots.release()
    entered, release, out = threading.Event(), threading.Event(), {}
    compute = _blocking([], entered, release, error=RuntimeError("late"))
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    with pytest.raises(sf.Busy):
        sf.run("k", lambda: 2)
    assert sf.held() == 1
    release.set()
    leader.join(5)
    assert isinstance(out["a"], RuntimeError)
    assert sf.held() == 0


def test_failed_builds_give_their_slots_back(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.05)
    for i in range(sf.MAX_COLD_BUILDS):
        with pytest.raises(RuntimeError):
            sf.run(f"fail{i}", _raises(RuntimeError("boom")))
    assert sf.run("after", lambda: "built") == "built"


def test_a_forced_fresh_request_never_joins_a_normal_flight(admin_app, sf):
    url = "/api/v1/analytics/heat-grid"
    with admin_app.test_request_context(url):
        normal = sf.request_key()
    with admin_app.test_request_context(url, headers={"X-Swingbot-Fresh": "1"}):
        fresh = sf.request_key()
    with admin_app.test_request_context(url, headers={"X-Swingbot-Fresh": "0"}):
        not_fresh = sf.request_key()
    assert fresh == normal + "#fresh"
    assert not_fresh == normal


def test_a_request_past_the_held_cap_answers_503_at_once(logged_in, sf, monkeypatch):
    monkeypatch.setattr(sf, "MAX_HELD_REQUESTS", 0)
    response = logged_in.get(URL)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert response.get_json()["error"]["code"] == "busy"
    assert sf.held() == 0
```

- [ ] **Step 3: Run the tests to see the new ones fail**

Run: `python -m pytest tests/admin_perf/test_single_flight.py -n 0 -q`
Expected: FAIL in `test_requests_past_the_held_cap_are_busy_at_once`, `test_the_held_cap_leaves_one_request_thread_free`, `test_no_exit_path_leaks_a_held_request` and `test_a_request_past_the_held_cap_answers_503_at_once` (`AttributeError`: no `MAX_HELD_REQUESTS` / `held`) and in `test_a_forced_fresh_request_never_joins_a_normal_flight` (no `#fresh`). `test_failed_builds_give_their_slots_back` and the strengthened share-one-build test already pass: they are guards against the two mutants named in Why 4.

- [ ] **Step 4: Replace the module**

Write `swingbot/admin/api_v1/single_flight.py` as:

```python
"""v250 V250-6 (spec § A4, § B6): one build per identical analytics request.

Concurrent requests with one key (endpoint + normalised query + principal) wait for
the first request's build. A failed build releases the key and raises to every
waiter; failures are never cached and a finished flight is forgotten at once, so
this coalesces, it does not cache. At most MAX_COLD_BUILDS builds run at once, and
at most MAX_HELD_REQUESTS requests are held here at once (builders, requests
waiting for a build slot and waiters together), so single-flight never holds more
than seven of the eight request threads (deploy/gunicorn.conf.py); the next
request gets 503 ``busy`` with ``Retry-After`` at once. A request that cannot
start its build, or whose wait does not end, within WAIT_S gets the same 503. A
forced-fresh request (``X-Swingbot-Fresh: 1``) never joins a normal request's
build. /risk's ``_cached`` was the starting shape.

Order: ``@api_v1.route`` / ``@require_auth`` / (``@conditional``) / ``@flight`` /
``@read_scope``; only the leader opens the read scope, and ``functools.wraps``
carries READ_SCOPE_ATTR and SINGLE_FLIGHT_ATTR out to the registered view."""
from __future__ import annotations

import copy
import functools
import threading
from typing import Callable, TypeVar

from flask import current_app, request

from swingbot.admin.freshness import FRESH_HEADER

from . import ApiError
from .conditional import _principal, normalised_query

T = TypeVar("T")

MAX_COLD_BUILDS = 2
# One cold Attribution tab fires 7 single-flight GETs at once (V250-6b); 8 request
# threads minus one always left free for every other route.
MAX_HELD_REQUESTS = 7
WAIT_S = 25.0
RETRY_AFTER_S = 5
SINGLE_FLIGHT_ATTR = "__single_flight__"


class Busy(ApiError):
    """503 ``busy``: MAX_HELD_REQUESTS already held, no build slot freed, or the
    leader's build outlasted WAIT_S."""

    def __init__(self) -> None:
        super().__init__("busy", "this view is being built for other requests; retry shortly",
                         503, headers={"Retry-After": str(RETRY_AFTER_S)})


class _Flight:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.value = None
        self.error: BaseException | None = None
        self.waiters = 0


_lock = threading.Lock()
_inflight: dict[str, _Flight] = {}
_slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)
_held = 0   # requests inside run(); guarded by _lock


def reset() -> None:
    """Forget every flight, free every slot and zero the held count (tests)."""
    global _slots, _held
    with _lock:
        _inflight.clear()
        _slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)
        _held = 0


def held() -> int:
    """How many requests are inside ``run`` right now."""
    with _lock:
        return _held


def _join(key: str) -> tuple[_Flight, bool]:
    """Hold one request slot; the key's flight and whether this caller leads it.

    Raises Busy, holding nothing, when MAX_HELD_REQUESTS are already held."""
    global _held
    with _lock:
        if _held >= MAX_HELD_REQUESTS:
            raise Busy()
        _held += 1
        flight = _inflight.get(key)
        if flight is not None:
            flight.waiters += 1
            return flight, False
        flight = _inflight[key] = _Flight()
        return flight, True


def _wait(flight: _Flight):
    if not flight.done.wait(WAIT_S):
        raise Busy()
    if flight.error is not None:
        raise flight.error
    return copy.deepcopy(flight.value)


def _lead(key: str, flight: _Flight, compute: Callable[[], T]) -> T:
    slots = _slots
    try:
        if not slots.acquire(timeout=WAIT_S):
            raise Busy()
        try:
            value = compute()
        finally:
            slots.release()
        flight.value = copy.deepcopy(value)
        return value
    except BaseException as exc:
        flight.error = exc
        raise
    finally:
        with _lock:
            _inflight.pop(key, None)
        flight.done.set()


def _leave() -> None:
    global _held
    with _lock:
        _held -= 1


def run(key: str, compute: Callable[[], T]) -> T:
    """``compute()`` once for every concurrent caller of ``key``."""
    flight, leader = _join(key)
    try:
        return _lead(key, flight, compute) if leader else _wait(flight)
    finally:
        _leave()


def request_key() -> str:
    """``<endpoint>?<normalised query>#<principal repr>``, plus ``#fresh`` when the
    request sends ``X-Swingbot-Fresh: 1``: a forced-fresh request builds alone."""
    key = f"{request.endpoint}?{normalised_query(request.args)}#{_principal()!r}"
    return key + "#fresh" if request.headers.get(FRESH_HEADER) == "1" else key


def _frozen(view, args, kwargs) -> tuple[bytes, int, list[tuple[str, str]]]:
    response = current_app.make_response(view(*args, **kwargs))
    headers = [(k, v) for k, v in response.headers.items() if k.lower() != "content-length"]
    return response.get_data(), response.status_code, headers


def flight(view):
    """Run ``view`` through ``run(request_key(), ...)``; every caller gets a fresh response."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        data, status, headers = run(request_key(), lambda: _frozen(view, args, kwargs))
        return current_app.response_class(data, status=status, headers=headers)

    setattr(wrapper, SINGLE_FLIGHT_ATTR, True)
    return wrapper
```

The waiter's `flight.waiters` count is untouched by a capped request (it raises before joining), and `reset()` zeroes `_held`; tests reset only after their threads have joined. Every function stays A-grade (`_join` is the largest, 3).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/admin_perf/test_single_flight.py -n 0 -q`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_read_scope_routes.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_conditional_routes.py`
Run: `python -m pytest tests/admin/test_api_v1_analytics.py tests/admin/test_api_v1_cancel_precision.py -q`
Expected: PASS everywhere, `0 failed`, `0 xfailed`. A route test that now sees a 503 means a test fires more than seven concurrent single-flight requests or leaks a held count: find the leak in `run`, never raise the cap. `test_the_held_cap_leaves_one_request_thread_free` failing after a gunicorn or broker change means the cap is re-derived from Why 2, not the test edited.

- [ ] **Step 6: Complexity gate**

Run: `python scripts/dev/complexity_gate.py` — Expected: pass; no baseline entry grows.

- [ ] **Step 7: Commit (on the plan's worktree branch; the controller reviews and merges)**

```bash
git add tests/admin_perf/test_single_flight.py swingbot/admin/api_v1/single_flight.py
git commit -m "fix(v250): single-flight holds at most seven request threads; fresh requests build alone (V250-6b)"
```
