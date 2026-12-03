# v261 — Event logging, part 2: instrumentation (scan_id hand-off, provider calls, budget fail-open)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md)
**Index:** [2026-12-03-v261-event-logging_0-index.md](2026-12-03-v261-event-logging_0-index.md) — Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes them.

Tasks V261-7..V261-10. All four run after V261-3 (strict mode, the autouse
`_events_strict_sandbox` fixture); V261-9 also after V261-8.

**Shared test pattern for this part.** The emit-site tests never read event
files: they replace `swingbot.core.infra.events.emit` with a recorder that
still enforces the catalogue, so a missing field fails exactly as strict mode
would. Every instrumented module calls `events.emit(...)` through the module
attribute (`from swingbot.core.infra import events`), never a `from ... import
emit` binding, so the recorder intercepts it:

```python
@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen
```

(`from swingbot.core.infra import event_catalogue, events`.) Each test file
below carries its own copy; it is eight lines and a shared conftest would cross
three test directories.

---

# Phase 1 — scan_id and provider instrumentation

### Task V261-7: `scan_id` across the process boundary

**Model:** sonnet — one signature change in a spawn-sensitive helper plus a real-subprocess test; contained, but the pickling and parent/child split need care.

**Files:**
- Modify: `swingbot/core/scanning/fetch.py:169-235` (`_counted_call`, the `pool.submit` line of `_run_bounded`, both docstrings; the logsetup import at line 16)
- Create: `tests/scanning/scan_id_probe.py`
- Create: `tests/scanning/test_run_bounded_scan_id.py`
- Modify: `tests/infra/test_swallowed.py:217-229` (the two direct `_counted_call(fn, 21)` calls gain the new first argument)

**Interfaces:**
- Consumes: `swingbot.core.infra.logsetup.scan_id_var`, `scan_context(scan_id)` (context manager, sets and resets the var), `ScanIdFilter`, `NO_SCAN = "-"` (all exist); `swingbot.core.infra.events.record(name, fields, *, container, events_dir, now=None, scan_id=None) -> bool` (V261-2; `scan_id=None` stamps the line with `scan_id_var.get()`).
- Produces: `fetch._counted_call(scan_id: str, fn, *args) -> tuple[object, dict]`; `_run_bounded` submits `(_counted_call, scan_id_var.get(), fn, *args)`. No caller of `_run_bounded` changes (`fetch.py:67`, `plan_manager.py:2033, :2061`, `loops.py:613` keep their arguments; outside a scan they carry `NO_SCAN`).

**Why.** A `spawn` child starts with a fresh interpreter: every contextvar is at
its default, so a cold fetch logs `[-]` and an event from it carries
`scan_id: "-"`. The parent reads the var and passes its value through
`_counted_call`, which already runs in the child and already tells child from
parent (`multiprocessing.parent_process()`). In the parent-process fake pools
(`tests/scanning/conftest.py::_InlineProcessPool`,
`test_cold_fetch_pool.py::_FakePool`, `tests/infra/test_swallowed.py::_InlinePool`)
the var is already right, so `_counted_call` leaves it alone and never sets it
twice. The swallowed-counts round trip is unchanged.

- [ ] **Step 1: Write the probe module** — `tests/scanning/scan_id_probe.py`. Spawn pickles a function by module path, so these are module-level (same reason as `tests/infra/swallowed_probe.py`).

```python
"""Module-level workers for tests/scanning/test_run_bounded_scan_id.py.
Spawn pickles a function by its module path, so these cannot be lambdas or
test-local closures."""
import logging
from datetime import datetime, timezone

from swingbot.core.infra import events
from swingbot.core.infra.logsetup import ScanIdFilter, scan_id_var

#: A Wednesday, 10:00 New York: the writer never skips it as a weekend.
WEDNESDAY = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)


def current_scan_id() -> str:
    """The scan id this process sees right now."""
    return scan_id_var.get()


def scan_id_record_and_event(events_dir: str) -> dict:
    """Stamp one log record the way the root handlers do and write one event
    into `events_dir`; report what each carried."""
    record = logging.LogRecord("probe", logging.INFO, __file__, 1, "probe", None, None)
    ScanIdFilter().filter(record)
    written = events.record(
        "error", {"logger": "probe", "exc_type": "ProbeError", "message": "probe"},
        container="test", events_dir=events_dir, now=WEDNESDAY)
    return {"record_scan_id": record.scan_id, "written": written}
```

- [ ] **Step 2: Write the failing tests** — `tests/scanning/test_run_bounded_scan_id.py`

```python
"""v261: the scan id crosses _run_bounded's spawn boundary (spec, scan_id
across processes)."""
import contextvars
import json

import pytest

from swingbot.core.infra.logsetup import NO_SCAN, scan_context, scan_id_var
from swingbot.core.scanning import fetch
from tests.scanning import scan_id_probe as probe
from tests.scanning.conftest import _InlineProcessPool


def _fresh(fn, *args):
    """Run fn in a copy of the current context so no test leaks a scan id."""
    return contextvars.copy_context().run(fn, *args)


def test_counted_call_in_a_child_runs_fn_under_the_given_scan_id(monkeypatch):
    monkeypatch.setattr(fetch.multiprocessing, "parent_process", lambda: object())

    result, counts = _fresh(fetch._counted_call, "scan-child", probe.current_scan_id)

    assert result == "scan-child"
    assert isinstance(counts, dict)


def test_counted_call_in_a_child_resets_the_var_afterwards(monkeypatch):
    monkeypatch.setattr(fetch.multiprocessing, "parent_process", lambda: object())

    def run():
        fetch._counted_call("scan-child", probe.current_scan_id)
        return scan_id_var.get()

    assert _fresh(run) == NO_SCAN


def test_counted_call_in_the_parent_leaves_the_var_alone():
    def run():
        with scan_context("scan-outer"):
            return fetch._counted_call("scan-other", probe.current_scan_id)

    assert _fresh(run) == ("scan-outer", {})


def test_run_bounded_passes_the_parents_scan_id(monkeypatch):
    seen = []

    class _Recording(_InlineProcessPool):
        def submit(self, fn, *args):
            seen.append(args[0])
            return super().submit(fn, *args)

    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _Recording)

    def run():
        with scan_context("scan-parent"):
            return fetch._run_bounded(probe.current_scan_id, (), 5, "probe-scan-id")

    assert _fresh(run) == "scan-parent"
    assert seen == ["scan-parent"]


def test_run_bounded_outside_a_scan_carries_no_scan(monkeypatch):
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlineProcessPool)

    assert _fresh(fetch._run_bounded, probe.current_scan_id, (), 5, "probe-no-scan") == NO_SCAN


@pytest.mark.slow
def test_a_spawned_worker_logs_and_emits_under_the_parents_scan_id(tmp_path):
    def run():
        with scan_context("scan-spawn"):
            return fetch._run_bounded(probe.scan_id_record_and_event, (str(tmp_path),),
                                      120, "probe-scan-id-spawn")

    out = _fresh(run)

    assert out == {"record_scan_id": "scan-spawn", "written": True}
    [path] = list(tmp_path.glob("events-*.jsonl"))
    [line] = path.read_text(encoding="utf-8").splitlines()
    event = json.loads(line)
    assert event["scan_id"] == "scan-spawn"
    assert event["event"] == "error" and event["container"] == "test"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m pytest tests/scanning/test_run_bounded_scan_id.py -v`
Expected: FAIL — `_counted_call` still takes `fn` first, so `"scan-child"` is
called (`TypeError: 'str' object is not callable`); the spawn test returns
`record_scan_id == "-"`.

- [ ] **Step 4: Implement** in `swingbot/core/scanning/fetch.py`

Import line 16 becomes
`from swingbot.core.infra.logsetup import scan_context, scan_id_var, with_current_context`.

`_counted_call(scan_id: str, fn, *args)`: in the parent
(`multiprocessing.parent_process() is None`) return `(fn(*args), {})` without
touching the var; in a child run `fn(*args)` inside `with scan_context(scan_id):`
and return `(result, swallowed_mod.snapshot())`. Add one docstring paragraph:
the child starts with every contextvar at its default, so the parent's scan id
travels as the first argument; the parent path leaves the var alone because it
is already set there.

In `_run_bounded` the submit becomes
`future = pool.submit(_counted_call, scan_id_var.get(), fn, *args)`; add one
sentence to its "v148 O5" docstring paragraph: v261 also passes the parent's
`scan_id_var`, so the child's log lines and events carry the scan id. Nothing
else in `_run_bounded` changes.

- [ ] **Step 5: Update the two direct calls in `tests/infra/test_swallowed.py`**

`fetch._counted_call(_probe().count_then_return, 21)` becomes
`fetch._counted_call(NO_SCAN, _probe().count_then_return, 21)` at lines 220 and
228 (import `NO_SCAN` from `swingbot.core.infra.logsetup`). Their assertions
stay as they are.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/scanning/test_run_bounded_scan_id.py tests/infra/test_swallowed.py -v`
Expected: PASS, `0 failed`, the spawn test included.

Run: `python scripts/dev/testrun.py suite scanning`
Expected: `0 failed` — every fake pool calls `fn(*args)` generically, so the
extra argument passes through. An emit-site failure here is fixed at the emit
site, never by relaxing strict mode.

Run: `python -m radon cc -s -n C swingbot/core/scanning/fetch.py`
Expected: neither `_counted_call` nor `_run_bounded` listed.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/fetch.py tests/scanning/scan_id_probe.py tests/scanning/test_run_bounded_scan_id.py tests/infra/test_swallowed.py
git commit -m "feat(v261): carry scan_id into _run_bounded's spawned worker"
```

### Task V261-8: `provider.call` / `ratelimit.hit` in the provider router

**Model:** opus — instruments the concurrent Alpaca router (two pools, per-batch deadlines, in-call retry); the event must be exact per network call without changing any breaker, stat or fallback behaviour.

**Files:**
- Create: `swingbot/core/marketdata/call_events.py`
- Modify: `swingbot/core/marketdata/providers/router.py:236-252` (`_attempt`, `_round`; new private helpers `_call_kind`, `_symbol_count`, `_timed_call`, `_emit_alpaca_call` placed just above `_attempt`; one import)
- Create: `tests/marketdata/test_call_events.py`
- Create: `tests/marketdata/test_router_call_events.py`

**Interfaces:**
- Consumes: `swingbot.core.infra.events.emit(name, **fields)` (V261-2; strict under pytest via V261-3's autouse fixture); `event_catalogue.problem`, `CALL_OUTCOMES` (V261-2); `router.with_current_context`, `_QUOTE_METHODS`, `PROVIDER_ALPACA = "alpaca"` (exist).
- Produces (index Contracts, final):
  - `call_events.http_status(exc: BaseException | None) -> int | None` — the exception's own `status_code`, else its own `status`, else the same two on `exc.__cause__`; only a real `int` counts (not `bool`); `None` when absent.
  - `call_events.outcome_of(exc: BaseException | None, result: object, *, late: bool) -> str` — one of `CALL_OUTCOMES`.
  - `call_events.emit_call(provider: str, kind: str, symbols: int, started: float, outcome: str, status: int | None) -> None`.
  - `call_events.emit_ratelimit(service: str, endpoint: str, retry_after_s: float | None) -> None`.
  - Also public, used by this task and V261-9 only: `call_events.retry_after(exc: BaseException | None) -> float | None` (the `Retry-After` header of the exception's or its cause's HTTP response, in seconds; `None` when absent or not a number).

**Design (from the index Handoff).** There is exactly one `provider.call` site in
the router: `_timed_call`, the worker-side wrapper that `_attempt` and `_round`
both submit instead of the bare provider method. One future is one network
call, so a retried batch emits twice and a batch that never got a token
(`_NotSent`) emits nothing. Latency is measured inside the worker, so it
excludes pool queueing and stays exact for batches collected in order. A call
that finishes after its deadline is still recorded when it finishes, with
outcome `timeout` and its true latency. `_timed_call` is wrapped by
`with_current_context`, so the event carries the scan's `scan_id`. Breaker
verdicts, `_stats`, fallback and every return value are unchanged: the wrapper
returns the provider's result or re-raises its exception untouched.

`outcome_of` precedence, first match wins:

| Condition | Outcome |
|---|---|
| `http_status(exc) == 429`, or `"RateLimit"` in the class name of `exc` or `exc.__cause__` | `ratelimited` |
| `late`, or `exc`/`exc.__cause__` is a `TimeoutError` or has `"Timeout"` in its class name | `timeout` |
| `exc is not None` | `error` |
| `result` is empty: `None`; a non-empty tuple whose first item is empty (the `*_answers` methods return `(prices, old)`); an object with `.empty is True` (a DataFrame); a sized object of length 0 | `empty` |
| otherwise | `ok` |

Kind per router method: a method in `_QUOTE_METHODS` → `quotes`;
`intraday_bars` → `intraday`; everything else (`daily_bars`,
`daily_bars_between`) → `bars`. `symbols` is the length of the first
positional argument when it is a list, tuple or set, else 1 (a single ticker).

- [ ] **Step 1: Write the failing unit tests** — `tests/marketdata/test_call_events.py`

```python
"""v261: the provider.call / ratelimit.hit helpers (spec, Catalogue)."""
from types import SimpleNamespace

import pandas as pd
import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.providers.alpaca_provider import AlpacaMiss


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


class _HTTPError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = SimpleNamespace(headers=headers or {})


def _wrapped(cause, outer=AlpacaMiss):
    exc = outer(str(cause))
    exc.__cause__ = cause
    return exc


class _Status(Exception):
    status = 503


class _Boolish(Exception):
    status_code = True


class _YFRateLimitError(Exception):
    pass


class _ReadTimeout(Exception):
    pass


@pytest.mark.parametrize("exc, expected", [
    (None, None),
    (_HTTPError(429), 429),
    (_Status("down"), 503),
    (_wrapped(_HTTPError(500)), 500),
    (ValueError("plain"), None),
    (_Boolish("odd"), None),
])
def test_http_status(exc, expected):
    assert call_events.http_status(exc) == expected


@pytest.mark.parametrize("exc, expected", [
    (_wrapped(_HTTPError(429, {"Retry-After": "2"})), 2.0),
    (_HTTPError(429, {"Retry-After": "1.5"}), 1.5),
    (_HTTPError(429, {"Retry-After": "Wed, 02 Dec 2026 15:00:00 GMT"}), None),
    (_HTTPError(429), None),
    (ValueError("no response"), None),
    (None, None),
])
def test_retry_after(exc, expected):
    assert call_events.retry_after(exc) == expected


@pytest.mark.parametrize("exc, result, late, expected", [
    (None, {"AAPL": 1.0}, False, "ok"),
    (None, pd.DataFrame({"Close": [1.0]}), False, "ok"),
    (None, ({"AAPL": 1.0}, set()), False, "ok"),
    (None, None, False, "empty"),
    (None, {}, False, "empty"),
    (None, pd.DataFrame(), False, "empty"),
    (None, ({}, {"MSFT"}), False, "empty"),
    (None, {"AAPL": 1.0}, True, "timeout"),
    (TimeoutError("deadline"), None, False, "timeout"),
    (_wrapped(_ReadTimeout("read")), None, False, "timeout"),
    (AlpacaMiss("boom"), None, False, "error"),
    (AlpacaMiss("boom"), None, True, "timeout"),
    (_wrapped(_HTTPError(429)), None, False, "ratelimited"),
    (_wrapped(_HTTPError(429)), None, True, "ratelimited"),
    (_YFRateLimitError("Too Many Requests"), None, False, "ratelimited"),
    (_wrapped(_HTTPError(500)), None, False, "error"),
])
def test_outcome_of(exc, result, late, expected):
    assert call_events.outcome_of(exc, result, late=late) == expected
    assert expected in event_catalogue.CALL_OUTCOMES


def test_emit_call_measures_latency_from_started(emitted, monkeypatch):
    monkeypatch.setattr(call_events.time, "monotonic", lambda: 100.25)

    call_events.emit_call("alpaca", "quotes", 3, 100.0, "ok", None)

    assert emitted == [("provider.call", {
        "provider": "alpaca", "kind": "quotes", "symbols": 3,
        "latency_ms": 250.0, "outcome": "ok", "http_status": None})]


def test_emit_ratelimit_keeps_a_missing_retry_after_as_null(emitted):
    call_events.emit_ratelimit("yfinance", "download", None)

    assert emitted == [("ratelimit.hit", {
        "service": "yfinance", "endpoint": "download", "retry_after_s": None})]
```

- [ ] **Step 2: Write the failing router tests** — `tests/marketdata/test_router_call_events.py`

```python
"""v261: one provider.call per Alpaca network call, from the router's
worker-side _timed_call (index Handoff)."""
import time

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.infra import event_catalogue, events
from swingbot.core.infra.logsetup import scan_context, scan_id_var
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.alpaca_provider import AlpacaAuthError, AlpacaMiss


def _df():
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-02"]))


class _HTTPError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = type("R", (), {"headers": headers or {}})()


def _wrapped(outer, cause):
    exc = outer(str(cause))
    exc.__cause__ = cause
    return exc


class FakeProvider:
    def __init__(self, prices=None, exc=None, sleep=0.0, fail_first=0):
        self.prices, self.exc, self.sleep, self.fail_first = prices or {}, exc, sleep, fail_first
        self.calls = 0

    def _maybe_fail(self):
        self.calls += 1
        time.sleep(self.sleep)
        if self.exc is not None and self.calls <= (self.fail_first or self.calls):
            raise self.exc

    def latest_prices(self, tickers, max_age):
        self._maybe_fail()
        return {t: p for t, p in self.prices.items() if t in tickers}

    def daily_bars(self, tickers, period):
        self._maybe_fail()
        return {t: _df() for t in tickers}

    def intraday_bars(self, ticker, interval):
        self._maybe_fail()
        return _df()


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", True)
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "k")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "s")
    monkeypatch.setattr(config, "ALPACA_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(config, "ALPACA_BARS_TIMEOUT_SECONDS", 2.0)
    monkeypatch.setattr(config, "ALPACA_BREAKER_FAILURES", 5)
    monkeypatch.setattr(config, "ALPACA_BREAKER_COOLDOWN_SECONDS", 60)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    router.reset()
    yield
    router.reset()


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields, scan_id at emit time) per emit; catalogue-checked."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields, scan_id_var.get()))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _use(monkeypatch, prov):
    monkeypatch.setattr(router, "_provider_factory", lambda *a: prov)


def _calls(seen):
    return [f for name, f, _ in seen if name == "provider.call"]


def _wait_for(seen, n, limit_s=3.0):
    stop = time.monotonic() + limit_s
    while len(seen) < n and time.monotonic() < stop:
        time.sleep(0.02)


def test_a_quote_call_emits_one_ok_event(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0, "MSFT": 410.0}))

    router.latest_prices(["AAPL", "MSFT"], lambda ts: {})

    [call] = _calls(emitted)
    assert {k: call[k] for k in ("provider", "kind", "symbols", "outcome", "http_status")} == {
        "provider": "alpaca", "kind": "quotes", "symbols": 2, "outcome": "ok", "http_status": None}
    assert call["latency_ms"] >= 0


def test_an_empty_answer_is_outcome_empty(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={}))

    router.latest_prices(["AAPL"], lambda ts: {})

    assert [c["outcome"] for c in _calls(emitted)] == ["empty"]


def test_a_429_emits_ratelimited_and_one_ratelimit_hit(enabled, emitted, monkeypatch):
    exc = _wrapped(AlpacaMiss, _HTTPError(429, {"Retry-After": "2"}))
    _use(monkeypatch, FakeProvider(exc=exc))

    assert router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0}) == {"AAPL": 1.0}

    [(first, call, _), (second, hit, _)] = emitted
    assert first == "provider.call"
    assert (call["outcome"], call["http_status"]) == ("ratelimited", 429)
    assert (second, hit) == ("ratelimit.hit", {
        "service": "alpaca", "endpoint": "latest_prices", "retry_after_s": 2.0})


def test_an_auth_error_is_outcome_error_with_its_status(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=_wrapped(AlpacaAuthError, _HTTPError(401))))

    router.latest_prices(["AAPL"], lambda ts: {})

    assert [(c["outcome"], c["http_status"]) for c in _calls(emitted)] == [("error", 401)]


def test_a_call_past_its_deadline_is_recorded_late_as_timeout(enabled, emitted, monkeypatch):
    monkeypatch.setattr(config, "ALPACA_TIMEOUT_SECONDS", 0.1)
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}, sleep=0.4))

    router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0})
    _wait_for(emitted, 1)

    [call] = _calls(emitted)
    assert call["outcome"] == "timeout"
    assert call["latency_ms"] >= 300  # slept 0.4 s; Windows timer slack


def test_each_bars_batch_is_one_event(enabled, emitted, monkeypatch):
    monkeypatch.setattr(router, "symbols_per_request", lambda period: 2)
    _use(monkeypatch, FakeProvider())

    router.daily_bars(["AAPL", "MSFT", "NVDA"], "1y", lambda ts, period: {})

    calls = _calls(emitted)
    assert sorted(c["symbols"] for c in calls) == [1, 2]
    assert {(c["kind"], c["outcome"]) for c in calls} == {("bars", "ok")}


def test_a_retried_batch_emits_once_per_attempt(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=AlpacaMiss("flaky"), fail_first=1))

    router.daily_bars(["AAPL"], "1y", lambda ts, period: {})

    assert sorted(c["outcome"] for c in _calls(emitted)) == ["error", "ok"]


def test_intraday_is_its_own_kind(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider())

    router.intraday_bars("AAPL", "1h", lambda t, iv: None)

    assert [(c["kind"], c["symbols"], c["outcome"]) for c in _calls(emitted)] == [
        ("intraday", 1, "ok")]


def test_a_batch_without_a_token_emits_nothing(enabled, emitted, monkeypatch):
    monkeypatch.setattr(router, "_take_token", lambda: False)
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}))

    router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0})

    assert emitted == []


def test_the_worker_event_carries_the_callers_scan_id(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}))

    with scan_context("scan-router"):
        router.latest_prices(["AAPL"], lambda ts: {})

    assert [sid for name, _, sid in emitted if name == "provider.call"] == ["scan-router"]


def test_results_and_fallback_are_unchanged(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=AlpacaMiss("boom")))

    out = router.latest_prices(["AAPL"], lambda ts: {"AAPL": 5.0})

    assert out == {"AAPL": 5.0}
    assert router.stats()["failures"] == 1
```

`FakeProvider(exc=..., fail_first=0)` raises on every call; `fail_first=1`
raises on the first call only. `router.stats()["failures"]` is the existing
per-call miss counter (`_stats`, router.py:119, bumped in `_collect`).

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m pytest tests/marketdata/test_call_events.py tests/marketdata/test_router_call_events.py -v`
Expected: FAIL — `ModuleNotFoundError: swingbot.core.marketdata.call_events`;
the router tests see no `provider.call` events.

- [ ] **Step 4: Implement `swingbot/core/marketdata/call_events.py`**

Stdlib plus `from swingbot.core.infra import events` (module import, so tests
can replace `events.emit`). Functions as in Interfaces, with the outcome
precedence table above. Private helpers keep each function well under
complexity 15: `_chain(exc)` → `(exc, exc.__cause__)` without `None`s;
`_own_status(e)`; `_response(e)` → `e.response`, else `e._http_error.response`
(alpaca-py's `APIError` keeps the `requests` error there); `_is_ratelimit`,
`_is_timeout`, `_is_empty`. `emit_call` computes
`latency_ms = round((time.monotonic() - started) * 1000.0, 1)` and emits
`provider.call` with `symbols=int(symbols)`; `emit_ratelimit` emits
`ratelimit.hit`. Reading an attribute uses `getattr(..., None)`; a `float()`
parse catches `(TypeError, ValueError)` only — no `except Exception` in this
module. Module docstring: what the two events are, that a call is one network
round trip, and that the helpers never raise (the writer swallows its own
failures; only strict mode raises, under pytest).

- [ ] **Step 5: Implement the router site** in `swingbot/core/marketdata/providers/router.py`

Add `from swingbot.core.marketdata import call_events`. Above `_attempt`:

```python
def _call_kind(method: str) -> str:
    if method in _QUOTE_METHODS:
        return "quotes"
    return "intraday" if method == "intraday_bars" else "bars"


def _symbol_count(args: tuple) -> int:
    first = args[0] if args else None
    return len(first) if isinstance(first, (list, tuple, set, frozenset)) else 1


def _timed_call(fn, method: str, deadline: float, *args):
    """v261: the one provider.call site. Runs in the pool worker around one
    network call; returns fn's result or re-raises its exception untouched."""
    started = time.monotonic()
    try:
        result = fn(*args)
    except Exception as exc:
        _emit_alpaca_call(method, args, started, deadline, exc, None)
        raise
    _emit_alpaca_call(method, args, started, deadline, None, result)
    return result
```

`_emit_alpaca_call(method, args, started, deadline, exc, result) -> None`:
`outcome = call_events.outcome_of(exc, result, late=time.monotonic() > deadline)`;
`call_events.emit_call(PROVIDER_ALPACA, _call_kind(method), _symbol_count(args), started, outcome, call_events.http_status(exc))`;
when `outcome == "ratelimited"` also
`call_events.emit_ratelimit("alpaca", method, call_events.retry_after(exc))`.

The two submits change to the wrapper (deadline is already computed before
each submit):

```python
# _attempt
return _collect(pool.submit(with_current_context(_timed_call), getattr(prov, method),
                            method, deadline, *args), method, deadline)
# _round
futures = [_pool.submit(with_current_context(_timed_call), getattr(prov, method),
                        method, deadline, b, *args)
           if _take_token() else None for b in batches]
```

The `except Exception` in `_timed_call` re-raises, so the swallowed ratchet
(`tests/infra/test_swallowed_ratchet.py`) does not count it and `BASELINE`
stays 227.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/marketdata/test_call_events.py tests/marketdata/test_router_call_events.py -v`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py suite market-data`
Expected: `0 failed`. Every router test now emits through the strict sandbox:
a failure naming a missing field is fixed in `_emit_alpaca_call`, never by
relaxing strict mode. Thread-name tests (`test_latest_quotes_runs_on_the_quote_pool`)
still pass because the wrapper runs the provider method in the same worker.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (count unchanged at 227).

Run: `python -m radon cc -s -n C swingbot/core/marketdata/call_events.py swingbot/core/marketdata/providers/router.py`
Expected: none of the new or touched functions listed.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/call_events.py swingbot/core/marketdata/providers/router.py tests/marketdata/test_call_events.py tests/marketdata/test_router_call_events.py
git commit -m "feat(v261): provider.call and ratelimit.hit events from the Alpaca router"
```

### Task V261-9: `provider.call` / `ratelimit.hit` in the yfinance safe wrapper

**Model:** sonnet — one wrapped call site with a known yfinance quirk (rate limits arrive in `shared._ERRORS`, not as exceptions); the helpers come from V261-8.

**Files:**
- Modify: `swingbot/core/marketdata/yf_safe.py:68-80` (`download`; new private helpers `_timed_download`, `_rate_limited`, `_download_kind`, `_ticker_count`, `_emit_download`; imports)
- Create: `tests/marketdata/test_yf_safe_call_events.py`

**Interfaces:**
- Consumes (V261-8): `call_events.outcome_of(exc, result, *, late)`, `call_events.http_status(exc)`, `call_events.retry_after(exc)`, `call_events.emit_call(provider, kind, symbols, started, outcome, status)`, `call_events.emit_ratelimit(service, endpoint, retry_after_s)`; `PROVIDER_YF = "yfinance"` (`swingbot/core/marketdata/shared/kinds.py:22`).
- Produces: nothing new for later tasks; `yf_safe.download(*args, lock_timeout=None, **kwargs)` keeps its signature, return value and exceptions.

**Design.** One `provider.call` per `yf.download` invocation, measured around
that call only, so the time spent waiting for `_DOWNLOAD_LOCK` or a budget
token is not latency. Nothing is emitted when no request leaves:
`BudgetDeferred` (from `_take_yf_token`) and `DownloadBusy` (lock wait limit)
both raise before `yf.download` runs. The emit happens inside the lock (the
`try` that already releases it), so `_ERRORS` is read before another download
can reset it.

yfinance 0.2.66's `download` never raises a rate limit: it catches each
ticker's exception and stores `repr(exc)` in `yfinance.shared._ERRORS`, a dict
it **replaces** (`shared._ERRORS = {}`) at the start of every call. So the
wrapper keeps a reference to the dict object before the call; afterwards a
different object holding a value that contains `YFRateLimitError` (or `Rate
limited`) means this call was rate-limited. The same object means the call
never reset it (a test fake, or a future yfinance that stops using it), and a
stale entry from an earlier call is never misread.

| Call result | `outcome` | Also emitted |
|---|---|---|
| raised | `outcome_of(exc, None, late=False)` (`ratelimited` / `timeout` / `error`) | `ratelimit.hit` when `ratelimited` |
| returned, `_ERRORS` replaced and holding a rate-limit entry | `ratelimited` | `ratelimit.hit` (`service="yfinance"`, `endpoint="download"`, `retry_after_s=None`) |
| returned otherwise | `outcome_of(None, frame, late=False)` (`ok` / `empty`) | — |

Kind: `kwargs.get("interval", "1d")` in
`_INTRADAY_INTERVALS = frozenset({"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"})`
→ `intraday`, else `bars`. Symbols: `tickers` keyword, else the first
positional argument; a string counts its space- or comma-separated tickers, a
list/tuple/set its length, anything else 0.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_yf_safe_call_events.py`

```python
"""v261: one provider.call per yfinance download, ratelimit.hit when yfinance
recorded a rate limit (spec, Catalogue)."""
import pandas as pd
import pytest
import yfinance

from swingbot import config
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata import yf_safe

_LIMITED = "YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')"


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture(autouse=True)
def _plain(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(yfinance.shared, "_ERRORS", {})  # restored after the test
    yield
    yf_safe.set_default_lock_timeout(None)


def _frame():
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-02"]))


def _fake(monkeypatch, result=None, exc=None, errors=None):
    def download(*args, **kwargs):
        if errors is not None:
            yfinance.shared._ERRORS = dict(errors)  # yfinance replaces the dict per call
        if exc is not None:
            raise exc
        return result
    monkeypatch.setattr("yfinance.download", download)


def test_a_bars_download_emits_one_ok_call(emitted, monkeypatch):
    _fake(monkeypatch, result=_frame(), errors={})

    yf_safe.download(tickers=["AAPL", "MSFT"], period="1y", interval="1d")

    [(name, call)] = emitted
    assert name == "provider.call"
    assert {k: call[k] for k in ("provider", "kind", "symbols", "outcome", "http_status")} == {
        "provider": "yfinance", "kind": "bars", "symbols": 2, "outcome": "ok", "http_status": None}
    assert call["latency_ms"] >= 0


@pytest.mark.parametrize("tickers, expected", [
    ("AAPL MSFT NVDA", 3), ("AAPL,MSFT", 2), ("AAPL", 1), (("AAPL",), 1)])
def test_a_positional_ticker_argument_is_counted(emitted, monkeypatch, tickers, expected):
    _fake(monkeypatch, result=_frame())

    yf_safe.download(tickers, period="5d")

    assert emitted[0][1]["symbols"] == expected


@pytest.mark.parametrize("interval, kind", [
    ("1h", "intraday"), ("15m", "intraday"), ("1d", "bars"), ("1wk", "bars"), ("1mo", "bars")])
def test_the_interval_decides_the_kind(emitted, monkeypatch, interval, kind):
    _fake(monkeypatch, result=_frame())

    yf_safe.download(tickers="AAPL", period="5d", interval=interval)

    assert emitted[0][1]["kind"] == kind


@pytest.mark.parametrize("result", [pd.DataFrame(), None])
def test_no_rows_is_outcome_empty(emitted, monkeypatch, result):
    _fake(monkeypatch, result=result, errors={})

    yf_safe.download(tickers="AAPL", period="5d")

    assert [f["outcome"] for _, f in emitted] == ["empty"]


def test_a_recorded_rate_limit_is_ratelimited_plus_one_hit(emitted, monkeypatch):
    _fake(monkeypatch, result=pd.DataFrame(), errors={"AAPL": _LIMITED})

    yf_safe.download(tickers=["AAPL", "MSFT"], period="5d")

    [(first, call), (second, hit)] = emitted
    assert (first, call["outcome"], call["symbols"]) == ("provider.call", "ratelimited", 2)
    assert (second, hit) == ("ratelimit.hit", {
        "service": "yfinance", "endpoint": "download", "retry_after_s": None})


def test_a_stale_rate_limit_from_an_earlier_call_is_ignored(emitted, monkeypatch):
    monkeypatch.setattr(yfinance.shared, "_ERRORS", {"AAPL": _LIMITED})
    _fake(monkeypatch, result=_frame())  # never replaces _ERRORS

    yf_safe.download(tickers="AAPL", period="5d")

    assert [(n, f["outcome"]) for n, f in emitted] == [("provider.call", "ok")]


def test_a_raising_download_emits_error_and_still_raises(emitted, monkeypatch):
    _fake(monkeypatch, exc=RuntimeError("socket closed"))

    with pytest.raises(RuntimeError, match="socket closed"):
        yf_safe.download(tickers="AAPL", period="5d")

    assert [f["outcome"] for _, f in emitted] == ["error"]
    assert yf_safe._DOWNLOAD_LOCK.acquire(blocking=False)
    yf_safe._DOWNLOAD_LOCK.release()


def test_a_busy_lock_sends_nothing_and_emits_nothing(emitted, monkeypatch):
    _fake(monkeypatch, result=_frame())
    yf_safe._DOWNLOAD_LOCK.acquire()
    try:
        with pytest.raises(yf_safe.DownloadBusy):
            yf_safe.download(tickers="AAPL", period="5d", lock_timeout=0.01)
    finally:
        yf_safe._DOWNLOAD_LOCK.release()

    assert emitted == []


def test_the_frame_is_returned_unchanged(emitted, monkeypatch):
    frame = _frame()
    _fake(monkeypatch, result=frame)

    assert yf_safe.download(tickers="AAPL", period="5d") is frame
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/marketdata/test_yf_safe_call_events.py -v`
Expected: FAIL — `emitted == []` for every download (no emit site yet);
`test_a_busy_lock_sends_nothing_and_emits_nothing` already passes.

- [ ] **Step 3: Implement** in `swingbot/core/marketdata/yf_safe.py`

Imports: `import time`; `from swingbot.core.marketdata import call_events`;
`PROVIDER_YF` is already imported. `download` keeps its token, lock and
debug-log lines; only the call inside the `try` changes:

```python
    try:
        frame = _timed_download(args, kwargs)
    finally:
        _DOWNLOAD_LOCK.release()
```

`_timed_download(args: tuple, kwargs: dict)`: keep
`before = getattr(getattr(yf, "shared", None), "_ERRORS", None)`, take
`started = time.monotonic()`, call `yf.download(*args, **kwargs)` (looked up at
call time, so `monkeypatch.setattr("yfinance.download", ...)` still
intercepts); on `except Exception as exc:` call `_emit_download(args, kwargs,
started, exc, None, limited=False)` and `raise`; on success call
`_emit_download(args, kwargs, started, None, frame, limited=_rate_limited(before))`
and return the frame.

`_rate_limited(before) -> bool`: the current `yf.shared._ERRORS`; `False` when
it `is before` or is not a dict; else whether any value's `str()` contains
`"YFRateLimitError"` or `"Rate limited"`.

`_emit_download(args, kwargs, started, exc, frame, *, limited) -> None`:
`outcome = "ratelimited" if limited else call_events.outcome_of(exc, frame, late=False)`;
`call_events.emit_call(PROVIDER_YF, _download_kind(kwargs), _ticker_count(args, kwargs), started, outcome, call_events.http_status(exc))`;
when `outcome == "ratelimited"`,
`call_events.emit_ratelimit("yfinance", "download", call_events.retry_after(exc))`.

`_download_kind(kwargs) -> str` and `_ticker_count(args, kwargs) -> int` as in
Design. Add two sentences to the module docstring: every download emits one
`provider.call` (v261), and a rate limit is read from `shared._ERRORS` because
yfinance never raises it. The `except Exception` re-raises, so the swallowed
ratchet `BASELINE` (227) is unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/marketdata/test_yf_safe_call_events.py tests/marketdata/test_yf_safe_lock_timeout.py -v`
Expected: PASS, `0 failed` (the lock-timeout tests' fake returns the string
`"frame"`, which `outcome_of` reads as a non-empty result: `ok`).

Run: `python scripts/dev/testrun.py suite market-data`
Expected: `0 failed`. Every test that reaches `yf_safe.download` now emits
under strict mode; a missing-field failure is fixed in `_emit_download`, never
by relaxing strict mode.

Run: `python -m radon cc -s -n C swingbot/core/marketdata/yf_safe.py`
Expected: no function listed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/yf_safe.py tests/marketdata/test_yf_safe_call_events.py
git commit -m "feat(v261): provider.call and ratelimit.hit events from the yfinance wrapper"
```

### Task V261-10: `budget.failed_open` before the de-dup

**Model:** haiku — one emit line at the top of an existing function, with the test pattern given.

**Files:**
- Modify: `swingbot/core/marketdata/shared/counters.py:80-88` (`warn_fail_open`; one import)
- Modify: `tests/marketdata/test_shared_counters.py` (new fixture `emitted`, two tests appended after line 94)

**Interfaces:**
- Consumes: `swingbot.core.infra.events.emit(name, **fields)` (V261-2), catalogue row `budget.failed_open` → `operation`, `reason` (V261-2).
- Produces: nothing for later tasks. `warn_fail_open(operation: str, exc: BaseException) -> None` keeps its signature and its 60 s per-(operation, exception type) WARNING de-dup.

**Design.** The spec counts every fail-open, not every warning: the event is
emitted on **every** call, **before** the de-dup check, so a summariser
(V261-15) sees the true count while the log still gets at most one WARNING per
key per 60 s. `reason` is `f"{type(exc).__name__}: {exc}"` (the writer caps the
line at 4000 bytes, so no slicing here).

- [ ] **Step 1: Write the failing tests** — append to `tests/marketdata/test_shared_counters.py`

Imports to add at the top: `from swingbot.core.infra import event_catalogue, events`.

```python
@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def test_every_fail_open_is_an_event_even_when_the_warning_is_deduplicated(emitted, caplog):
    counters.reset()
    with caplog.at_level(logging.WARNING):
        counters.warn_fail_open("read", TimeoutError("x"))
        counters.warn_fail_open("read", TimeoutError("y"))
        counters.warn_fail_open("lease", OSError("z"))

    assert emitted == [
        ("budget.failed_open", {"operation": "read", "reason": "TimeoutError: x"}),
        ("budget.failed_open", {"operation": "read", "reason": "TimeoutError: y"}),
        ("budget.failed_open", {"operation": "lease", "reason": "OSError: z"}),
    ]
    assert len(caplog.records) == 2


def test_an_exception_without_a_message_keeps_its_type(emitted):
    counters.reset()

    counters.warn_fail_open("take", RuntimeError())

    assert emitted == [("budget.failed_open", {"operation": "take", "reason": "RuntimeError: "})]
```

`counters.reset()` clears `_warned` (counters.py:91-96), so each test starts
with no de-dup history.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_shared_counters.py`
Expected: FAIL — `emitted == []` in both new tests.

- [ ] **Step 3: Implement** in `swingbot/core/marketdata/shared/counters.py`

Add `from swingbot.core.infra import events` (module import, so the test
recorder intercepts). The first statement of `warn_fail_open` becomes:

```python
    events.emit("budget.failed_open", operation=operation,
                reason=f"{type(exc).__name__}: {exc}")
```

followed by the unchanged de-dup and WARNING. Extend the function's comment or
docstring with one line: the event counts every fail-open (v261); only the
warning is de-duplicated.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_shared_counters.py`
Expected: PASS, `0 failed`; the existing
`test_warn_fail_open_is_per_operation_and_error_class` still counts 3 warnings.

Run: `python scripts/dev/testrun.py suite market-data`
Expected: `0 failed` — every path that fails open now emits under strict mode;
a missing-field failure is fixed at this emit, never by relaxing strict mode.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/shared/counters.py tests/marketdata/test_shared_counters.py
git commit -m "feat(v261): budget.failed_open event on every fail-open"
```
