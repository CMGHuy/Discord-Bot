# v282 — Scan and issue a trade in under 30 seconds — Part 6: the Yahoo helper

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: release B. Today each Yahoo request of a scan starts its own Python process, which spends seconds
on imports. Here one process serves them all: it starts while the crawl fetches from Alpaca and has ended before the
analysis begins.

Order: V282-19 → V282-20 → V282-20b → V282-21 → V282-22 → V282-23. Each uses the one before. The last two are in
[part 6b](2027-01-01-v282-scan-and-issue-under-30s_6b-helper-in-scan.md), because one file would pass the 1500-line cap.

**Before you start.** V281-12 must be on `main` and merged into release B's branch: `git grep -n "def _spot_batch_worker"
-- swingbot/core/scanning/fetch.py` must find it. That function is the shared spot worker; there is no other. The code
below was tried on V281-12's branch. Release A edits the same files, so find each place by the quoted text, never by a
line number.

**How a request can end**

| What happens | This request | Later requests of the scan | Counted as |
|---|---|---|---|
| it answers | its result | helper | - |
| its function raises | `None`, as today | helper | `scan.yahoo_helper_request` |
| its time runs out | `None`, never asked again | `_run_bounded` | `scan.yahoo_helper_timeout` |
| the process dies | `_run_bounded`, with a full budget | `_run_bounded` | `scan.yahoo_helper_crash` |
| the process cannot start | `_run_bounded` | `_run_bounded` | `scan.yahoo_helper_start` |

**Database.** No new test needs one. Some existing files named in V282-21 and V282-22 do: run `/replicate-prod-db` once per
session first. A *skipped* test there proves nothing.

**Commits:** author and committer `caominhgiahuy@gmail.com`, one subject line, nothing else.

# Phase B — Release B: the Yahoo helper

### Task V282-19: A clean start for each request

**Model:** sonnet — four small functions, but the router's must not clear too much.

**Files:**
- Modify: `swingbot/core/infra/swallowed.py` (below `snapshot`)
- Modify: `swingbot/core/marketdata/data.py` (above `_normalise_tickers`)
- Modify: `swingbot/core/marketdata/providers/router.py` (below `reset`)
- Modify: `swingbot/core/marketdata/spot_metals.py` (the docstring of `reset`)
- Create: `tests/marketdata/test_request_resets.py`
- Test: `tests/infra/test_swallowed.py` (one case added)

**Interfaces:**
- Consumes: nothing.
- Produces, all called by V282-20 before or after each request:
  - `swallowed.snapshot_and_clear() -> dict[str, dict]`, the shape of `snapshot()`
  - `data.clear_last_good_prices() -> None`
  - `router.clear_spot_misses() -> None`
  - `spot_metals.reset() -> None`: unchanged code, now also a production call

Why: a process that serves one request starts with empty caches. One that serves many would answer a failed ticker with
the last request's price, and would hand its error counts back again with every later answer. `router.reset()` is no
substitute: it would also forget an open breaker and the token bucket.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_request_resets.py`:

```python
"""v282: what a long-lived Yahoo helper forgets before each request, and what it keeps."""
import time

import pytest

from swingbot.core.marketdata import data, spot_metals
from swingbot.core.marketdata.providers import router


@pytest.fixture(autouse=True)
def _clean():
    router.reset()
    yield
    router.reset()
    data._last_good_batch_price.clear()
    spot_metals.reset()


def test_a_forgotten_price_is_no_fallback_any_more():
    data._last_good_batch_price["SAP.DE"] = (200.0, time.monotonic())
    assert data._stale_batch_fallback(["SAP.DE"], time.monotonic()) == {"SAP.DE": 200.0}
    data.clear_last_good_prices()
    assert data._stale_batch_fallback(["SAP.DE"], time.monotonic()) == {}


def test_forgetting_the_miss_reasons_keeps_the_rest_of_the_router():
    """reset() would forget an open breaker and ask a provider that is down again."""
    kept = {name: getattr(router, name) for name in ("_provider", "_provider_key", "_bucket", "_breaker")}
    router._spot_miss["XAUUSD"] = "spot quote missing"
    router._last_source["AAPL"] = "alpaca"
    router._stats["alpaca"] = 3
    router.clear_spot_misses()
    assert router.spot_miss_reason("XAUUSD") is None
    assert {name: getattr(router, name) for name in kept} == kept
    assert router.last_source("AAPL") == "alpaca" and router._stats["alpaca"] == 3


def test_a_reset_spot_cache_asks_again(monkeypatch):
    asked = []
    monkeypatch.setattr(spot_metals, "_raw_get", lambda url: asked.append(url) or "{}")
    for _ in range(2):
        assert spot_metals.spot_quote("XAUUSD") is None
    assert len(asked) == 1                      # a failure is cached for 15 s too
    spot_metals.reset()
    spot_metals.spot_quote("XAUUSD")
    assert len(asked) == 2
```

In `tests/infra/test_swallowed.py`, above `test_module_is_a_leaf`:

```python
def test_snapshot_and_clear_hands_each_count_out_once():
    """v282: a process that serves many requests returns each one's own counts."""
    swallowed_mod.merge({"t.one": {"count": 2, "first_at": "a", "last_at": "b", "last_error": "E: x"}})
    taken = swallowed_mod.snapshot_and_clear()
    assert taken["t.one"]["count"] == 2
    assert swallowed_mod.snapshot() == swallowed_mod.snapshot_and_clear() == {}
    swallowed_mod.merge(taken)
    assert swallowed_mod.snapshot() == taken
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_request_resets.py
python scripts/dev/testrun.py file tests/infra/test_swallowed.py
```

Expected: three failures with `AttributeError` for the missing names. `test_a_reset_spot_cache_asks_again` passes already,
because that function exists.

- [ ] **Step 3: Add the functions**

`swallowed.py`, below `snapshot`:

```python
def snapshot_and_clear() -> dict[str, dict]:
    """snapshot(), then start again from zero (v282: the Yahoo helper process
    lives for many requests, and each hands back only its own counts)."""
    with _lock:
        counts = dict(_counts)
        _counts.clear()
    return counts
```

`data.py`, above `_normalise_tickers`:

```python
def clear_last_good_prices() -> None:
    """Forget every last-good batch price (v282: each request to the Yahoo
    helper process starts as in a new one)."""
    _last_good_batch_price.clear()
```

`router.py`, below `reset`:

```python
def clear_spot_misses() -> None:
    """v282: forget why spot symbols were missed, and nothing else: the
    provider, its token bucket and its breaker outlive one helper request."""
    _spot_miss.clear()
```

`spot_metals.py`, the docstring of `reset`; its body does not change:

```python
    """Forget cached quotes and failure streaks: before each request to the
    Yahoo helper process (v282), and in tests."""
```

- [ ] **Step 4: Run the tests; they must pass**

```bash
for t in tests/marketdata/test_request_resets.py tests/infra/test_swallowed.py tests/marketdata/test_spot_metals.py \
         tests/marketdata/test_provider_router_spot.py tests/marketdata/test_price_batch_sources.py; do
  python scripts/dev/testrun.py file "$t" || break
done
```

Expected: `0 failed` in each.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/swallowed.py swingbot/core/marketdata tests/marketdata/test_request_resets.py tests/infra/test_swallowed.py
git commit -m "feat(v282): a long-lived worker can forget what its last request left behind"
```

### Task V282-20: The Yahoo helper

**Model:** opus — process lifetime, fallback and accounting under failure.

**Files:**
- Create: `swingbot/core/scanning/yahoo_helper.py`
- Create: `tests/scanning/test_yahoo_helper.py` (suite `scanning`)
- Create: `tests/scanning/helper_probe.py` (its workers)

**Interfaces:**
- Consumes: V282-19's three functions, `spot_metals.reset`, `counters.snapshot_and_clear`, `fetch._run_bounded`,
  `fetch._SPAWN_CTX`, `fetch.ProcessPoolExecutor`.
- Produces:
  - `YahooHelper`: `start() -> None`, `run(fn, args: tuple, timeout_seconds: float, label: str)`, `close() -> None`,
    `requests: int`
  - `for_scan(tickers) -> Iterator[YahooHelper]`, a context manager

Decisions:
- **The pool comes from `fetch.ProcessPoolExecutor`, looked up when it is needed.** Every fake that keeps a scan test
  away from real processes swaps exactly that name, so it catches the helper too.
- **`close` kills.** An idle worker holds nothing, and waiting for a hung one is the failure `_run_bounded` was built
  against.
- **`close` is final.** After it `run` uses `_run_bounded`; a helper that outlives its scan starts nothing.
- **A request that raised leaves its counts in the process.** The reset before the next request drops them, as they are
  lost today. So two failing requests count twice, never three times. The market-data counters need the same.
- `_last_scan_used_it` is a hint for an early start. It does not lead to a running helper.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/helper_probe.py`:

```python
"""Module-level workers for tests/scanning/test_yahoo_helper.py: spawn pickles a
function by its module path, so these cannot be lambdas or test-local closures."""
import logging

from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)


def count_and_raise(tag: str) -> None:
    """A worker that counts one swallowed error and then fails."""
    _swallow_one(tag)
    raise RuntimeError(f"{tag} failed")


def count_and_return(tag: str) -> str:
    _swallow_one(tag)
    return tag


def _swallow_one(tag: str) -> None:
    try:
        raise ValueError(tag)
    except ValueError as exc:
        swallowed(log, tag, exc, level=logging.DEBUG)
```

Create `tests/scanning/test_yahoo_helper.py`:

```python
"""v282: one process for all of a base scan's Yahoo requests.

These tests use `Pool`, an in-process stand-in for fetch.ProcessPoolExecutor."""
import threading
import time
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.marketdata import data, spot_metals
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters
from swingbot.core.scanning import fetch, yahoo_helper
from swingbot.core.scanning.yahoo_helper import YahooHelper, for_scan
from tests.scanning import helper_probe as probe


class Pool:
    """fetch.ProcessPoolExecutor, in process. `mode`: run | hang | dead."""
    made: list = []
    mode = "run"

    def __init__(self, max_workers=None, mp_context=None):
        assert (max_workers, mp_context) == (1, fetch._SPAWN_CTX)
        self.jobs, self.log = [], []
        self._processes = {1: SimpleNamespace(kill=lambda: self.log.append("kill"))}
        Pool.made.append(self)

    def submit(self, fn, *args):
        self.jobs.append(fn)
        future = Future()
        if fn is not yahoo_helper._warm and Pool.mode == "hang":
            return future
        if fn is not yahoo_helper._warm and Pool.mode == "dead":
            raise BrokenProcessPool("the process died")
        try:
            future.set_result(fn(*args))
        except Exception as exc:
            future.set_exception(exc)
        return future

    def shutdown(self, wait=False, cancel_futures=False):
        self.log.append(("shutdown", wait))


ENDED = ["kill", ("shutdown", True)]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(yahoo_helper, "_last_scan_used_it", False)
    swallowed_mod.reset()
    yield
    swallowed_mod.reset()


@pytest.fixture
def pool(monkeypatch):
    """The fake process, and every call that reached _run_bounded instead."""
    monkeypatch.setattr(Pool, "made", [])
    monkeypatch.setattr(Pool, "mode", "run")
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", Pool)
    bounded = []
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout_seconds, label:
                        bounded.append((fn, args, timeout_seconds, label)) or "bounded")
    return SimpleNamespace(cls=Pool, made=Pool.made, bounded=bounded)


def _counts():
    return {tag: entry["count"] for tag, entry in swallowed_mod.snapshot().items()}


# --- the contract of _run_bounded ----------------------------------------------------

def test_one_process_serves_every_request_of_a_scan(pool):
    with for_scan(["AAPL", "XAUUSD"]) as helper:
        assert helper.run(max, (3, 4), 5, "a") == 4
        assert helper.run(min, (3, 4), 5, label="b") == 3
    [only] = pool.made
    assert only.jobs == [yahoo_helper._warm, yahoo_helper._clean_call, yahoo_helper._clean_call]
    assert only.log == ENDED and pool.bounded == [] and _counts() == {}


def test_a_raising_request_is_none_and_the_process_stays(pool):
    helper = YahooHelper()
    assert helper.run(int, ("x",), 5, "bad") is None
    assert helper.run(int, ("7",), 5, "good") == 7
    assert len(pool.made) == 1 and pool.bounded == []
    assert _counts() == {"scan.yahoo_helper_request": 1}


def test_a_timeout_is_final_and_ends_the_process(pool):
    pool.cls.mode = "hang"
    helper = YahooHelper()
    assert helper.run(max, (1, 2), 0.01, "slow") is None
    assert pool.made[0].log == ENDED and pool.bounded == []          # not asked a second time
    assert helper.run(max, (1, 2), 9, "next") == "bounded"
    assert pool.bounded == [(max, (1, 2), 9, "next")] and len(pool.made) == 1
    assert _counts() == {"scan.yahoo_helper_timeout": 1}


def test_a_dead_process_hands_this_request_and_the_later_ones_over(pool):
    pool.cls.mode = "dead"
    helper = YahooHelper()
    assert [helper.run(max, (1, 2), 5, label) for label in ("a", "b")] == ["bounded"] * 2
    assert [call[3] for call in pool.bounded] == ["a", "b"]
    assert pool.made[0].log == ENDED and len(pool.made) == 1
    assert _counts() == {"scan.yahoo_helper_crash": 1}


def test_a_helper_that_cannot_start_never_ends_the_scan(pool, monkeypatch):
    def no_process(**kwargs):
        raise OSError("out of memory")
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", no_process)
    with for_scan(["XAUUSD"]) as helper:
        assert helper.run(max, (1, 2), 5, "a") == "bounded"
    assert _counts() == {"scan.yahoo_helper_start": 1}


def test_requests_never_overlap(pool):
    """A second caller waits, and its time starts only when its request is sent."""
    running, overlaps = [], []

    def slow(_n):
        overlaps.append(len(running))
        running.append(1)
        time.sleep(0.05)
        running.pop()
    helper = YahooHelper()
    threads = [threading.Thread(target=helper.run, args=(slow, (n,), 5, "slow")) for n in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert overlaps == [0, 0, 0]


# --- when it starts, when it ends -----------------------------------------------------

def test_it_starts_at_once_only_when_it_will_be_needed(pool):
    with for_scan(["AAPL", "XAUUSD"]):
        assert len(pool.made) == 1                       # before any request
    with for_scan(["AAPL"]) as helper:
        assert len(pool.made) == 1                       # the scan before sent nothing
        helper.run(max, (1, 2), 5, "first fallback")
        assert len(pool.made) == 2
    with for_scan(["AAPL"]):
        assert len(pool.made) == 3                       # the scan before needed it
    with for_scan(["AAPL"]):
        assert len(pool.made) == 3


def test_a_scan_with_nothing_to_fetch_starts_none(pool, monkeypatch):
    monkeypatch.setattr(yahoo_helper, "_last_scan_used_it", True)
    with for_scan([]):
        pass
    assert pool.made == []


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_every_exit_path_ends_it(pool, error):
    with pytest.raises(error):
        with for_scan(["XAUUSD"]):
            raise error
    assert pool.made[0].log == ENDED


def test_a_helper_that_outlived_its_scan_starts_no_process(pool):
    with for_scan(["XAUUSD"]) as helper:
        pass
    assert helper.run(max, (1, 2), 5, "late") == "bounded" and len(pool.made) == 1


def test_a_failing_close_is_counted_not_raised(pool, monkeypatch):
    def stuck(self, **kwargs):
        raise OSError("no")
    monkeypatch.setattr(Pool, "shutdown", stuck)
    with for_scan(["XAUUSD"]):
        pass
    assert _counts() == {"scan.yahoo_helper_close": 1}


# --- each request starts clean --------------------------------------------------------

@pytest.fixture
def in_helper(monkeypatch):
    """_clean_call as the helper process runs it, with the real caches."""
    monkeypatch.setattr(yahoo_helper.multiprocessing, "parent_process", lambda: object())
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(config, "ALPACA_ENABLED", False)
    yahoo_helper._forget_last_request()
    yield lambda fn, *args: yahoo_helper._clean_call("scan-1", fn, *args)
    yahoo_helper._forget_last_request()


def test_a_second_spot_request_asks_for_a_new_quote(in_helper, monkeypatch):
    """The 15 s quote cache of one request never answers the next."""
    bodies = ['{"price": %s, "updatedAt": "%s"}' % (p, datetime.now(timezone.utc).isoformat())
              for p in (2400.0, 2410.0)]
    monkeypatch.setattr(spot_metals, "_raw_get", lambda url: bodies.pop(0))
    got = [in_helper(fetch._price_batch_with_sources, ["XAUUSD"])[0][0] for _ in range(2)]
    assert got == [{"XAUUSD": 2400.0}, {"XAUUSD": 2410.0}]


def test_an_old_price_never_answers_a_failed_request(in_helper, monkeypatch):
    """In a new worker a failed ticker has no price; here it must have none either."""
    answers = [{"SAP.DE": 200.0}, {}]
    monkeypatch.setattr(data, "_yf_batch_prices", lambda tickers: answers.pop(0))
    got = [in_helper(fetch._price_batch_with_sources, ["SAP.DE"])[0][0] for _ in range(2)]
    assert got == [{"SAP.DE": 200.0}, {}]


def test_what_a_raising_request_left_behind_is_not_counted_again(in_helper):
    with pytest.raises(RuntimeError):
        in_helper(probe.count_and_raise, "probe.first")
    counters._tally[("2027-01-01T15:00:00+00:00", "yfinance", "quote", "scan", "fetched")] += 1
    router._spot_miss["XAUUSD"] = "spot quote missing"
    result, counts = in_helper(probe.count_and_return, "probe.second")
    assert result == "probe.second" and list(counts) == ["probe.second"]
    assert counters.snapshot_and_clear() == [] and router.spot_miss_reason("XAUUSD") is None
```

- [ ] **Step 2: Run it; it must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_yahoo_helper.py
```

Expected: a collection error, `cannot import name 'yahoo_helper'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/scanning/yahoo_helper.py`:

```python
"""v282: one spawned process for all of a base scan's Yahoo requests.

fetch._run_bounded starts an interpreter per request: seconds of imports each
time, for the spot metals and for every fallback quote. Here one process
serves them all. It is passed down as `run=` and never looked up, so the stop
monitor, the SHORT lane and the analysis-phase re-quote stay on _run_bounded.
Requests run one at a time, in the order the scan makes them (yfinance 0.2.66
is not safe for concurrent downloads), and each starts as clean as a new
worker would.

Nothing here can cost a scan more than today's path: a dead process hands its
request and all later ones to _run_bounded; a timeout is final for its request
and kills the process.
"""
from __future__ import annotations

import logging
import multiprocessing
import threading
from collections.abc import Iterator
from concurrent.futures import BrokenExecutor
from concurrent.futures import wait as _futures_wait
from contextlib import contextmanager

from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.logsetup import scan_context, scan_id_var
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import data, spot_metals
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters

from . import fetch

log = logging.getLogger(__name__)

#: Whether the last base scan sent a request: the next one then starts its
#: helper at once. A hint only, never a way to reach a running helper.
_last_scan_used_it = False


# --- inside the helper process ------------------------------------------------

def _warm() -> None:
    """The first job of the process. Unpickling it has already imported the
    fetch stack; that is the work the early start moves out of the requests."""


def _forget_last_request() -> None:
    """What a new worker would not know: the last request's spot quotes,
    last-good prices and miss reasons, and the counts a request that raised
    left behind. The Alpaca provider, its bucket and its breaker stay."""
    spot_metals.reset()
    data.clear_last_good_prices()
    router.clear_spot_misses()
    counters.snapshot_and_clear()
    swallowed_mod.snapshot_and_clear()


def _clean_call(scan_id: str, fn, *args) -> tuple:
    """fetch._counted_call for a process that lives on: (fn's result, the
    swallowed counts of this request alone). In the bot process -- the
    in-process fake pools of the tests -- nothing is reset or counted twice."""
    if multiprocessing.parent_process() is None:
        return fn(*args), {}
    _forget_last_request()
    with scan_context(scan_id):
        result = fn(*args)
    return result, swallowed_mod.snapshot_and_clear()


# --- in the bot ---------------------------------------------------------------

class YahooHelper:
    """One scan's helper process. `run` keeps _run_bounded's contract: fn's
    result, or None when fn raised or the time ran out."""

    def __init__(self) -> None:
        self._pool = None
        self._closed = False
        self._one_at_a_time = threading.Lock()
        self.requests = 0

    def start(self) -> None:
        """Spawn the process and return while it still imports. After a failed
        start every request goes to _run_bounded."""
        if self._pool is not None or self._closed:
            return
        try:
            self._pool = fetch.ProcessPoolExecutor(max_workers=1, mp_context=fetch._SPAWN_CTX)
            self._pool.submit(_warm)
        except Exception as exc:
            swallowed(log, "scan.yahoo_helper_start", exc,
                      "Yahoo helper did not start (%s) -- one worker per request", exc)
            self.close()

    def run(self, fn, args: tuple, timeout_seconds: float, label: str):
        with self._one_at_a_time:
            self.requests += 1
            self.start()
            if self._pool is None:
                return fetch._run_bounded(fn, args, timeout_seconds, label=label)
            return self._ask(fn, args, timeout_seconds, label)

    def _ask(self, fn, args: tuple, timeout_seconds: float, label: str):
        try:
            future = self._pool.submit(_clean_call, scan_id_var.get(), fn, *args)
            if not _futures_wait([future], timeout=timeout_seconds).done:
                return self._timed_out(timeout_seconds, label)
            result, counts = future.result()
        except BrokenExecutor as exc:
            swallowed(log, "scan.yahoo_helper_crash", exc,
                      "Yahoo helper died during %s -- one worker per request from here on", label,
                      level=logging.ERROR)
            self.close()
            return fetch._run_bounded(fn, args, timeout_seconds, label=label)
        except Exception as exc:
            swallowed(log, "scan.yahoo_helper_request", exc, "%s failed: %s", label, exc,
                      level=logging.ERROR, exc_info=True)
            return None
        swallowed_mod.merge(counts)
        return result

    def _timed_out(self, timeout_seconds: float, label: str) -> None:
        swallowed(log, "scan.yahoo_helper_timeout", TimeoutError(label),
                  "%s did not finish within %ss -- killing the Yahoo helper and "
                  "treating this as a failed fetch", label, timeout_seconds, level=logging.ERROR)
        self.close()

    def close(self) -> None:
        """End the process for good: kill it, then join it, as _run_bounded
        does. An idle helper has nothing to lose, and a hung one never exits
        by itself. Requests after this go to _run_bounded."""
        self._closed = True
        pool, self._pool = self._pool, None
        if pool is None:
            return
        try:
            for proc in list((pool._processes or {}).values()):
                proc.kill()
            pool.shutdown(wait=True, cancel_futures=True)
        except Exception as exc:
            swallowed(log, "scan.yahoo_helper_close", exc, "Yahoo helper did not close cleanly: %s",
                      exc, exc_info=True)


@contextmanager
def for_scan(tickers) -> Iterator[YahooHelper]:
    """The helper of one base scan; its process has ended when the block is
    left, however it is left. It starts at once when this scan is sure or
    likely to need it, else with the first request."""
    global _last_scan_used_it
    helper = YahooHelper()
    try:
        if tickers and (_last_scan_used_it or spot_metals.split_spot(tickers)[0]):
            helper.start()
        yield helper
    finally:
        helper.close()
        _last_scan_used_it = helper.requests > 0
```

- [ ] **Step 4: Run the tests; they must pass**

```bash
for t in tests/scanning/test_yahoo_helper.py tests/infra/test_swallowed_ratchet.py tests/dev/test_suites.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 15 passed in the first file, `0 failed` in the others, `VERDICT: PASS`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/yahoo_helper.py tests/scanning/test_yahoo_helper.py tests/scanning/helper_probe.py
git commit -m "feat(v282): one helper process for a scan's Yahoo requests"
```

### Task V282-20b: The helper leaves no process behind

**Model:** opus — real processes, and a parent that dies without a word.

**Files:**
- Modify: `swingbot/core/scanning/yahoo_helper.py` (`_warm`)
- Modify: `tests/scanning/helper_probe.py`
- Modify: `tests/scanning/test_yahoo_helper.py` (cases added at the end)

**Interfaces:**
- Consumes: V282-20's `YahooHelper`, `for_scan`, `_warm`.
- Produces: no new name for other tasks.

Why: `close` covers every exit the bot survives. A killed bot runs no code, and a pool worker whose parent is gone
waits for its next job for ever (seen on Windows while this plan was written). So the helper watches its parent and
ends itself. That also covers the bot being stopped in the middle of a download.

- [ ] **Step 1: Write the tests**

In `helper_probe.py` add `import os`, `import time` and `from swingbot.core.infra.logsetup import scan_id_var`, and at the end:

```python
_seen: list = []


def pid() -> int:
    return os.getpid()


def remember(x) -> tuple:
    """(pid, everything this process was asked so far, the scan id it sees)."""
    _seen.append(x)
    return os.getpid(), list(_seen), scan_id_var.get()


def die() -> None:
    """What a segfault or the kernel's OOM killer looks like from outside."""
    os._exit(3)


def beat(path: str) -> None:
    """Writes the time to `path` every 50 ms until the process is ended, or for
    two minutes: a pool worker never exits by itself once its parent is gone."""
    for _ in range(2400):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(repr(time.time()))
        time.sleep(0.05)
    os._exit(1)
```

In `test_yahoo_helper.py` add the imports `multiprocessing`, `os`, `subprocess`, `sys` and
`from swingbot.core.infra.logsetup import scan_context`. Below the imports:

```python
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
```

and at the end:

```python
# --- real processes -------------------------------------------------------------------

def _children():
    return {p.pid for p in multiprocessing.active_children()}


@pytest.mark.slow
def test_real_requests_share_a_process_and_bring_their_own_counts_home():
    before = _children()
    with scan_context("scan-42"), for_scan(["XAUUSD"]) as helper:
        first, second = (helper.run(probe.remember, (n,), 120, "probe") for n in (1, 2))
        assert first[0] == second[0] != os.getpid()
        assert second[1:] == ([1, 2], "scan-42")
        for _ in range(2):
            assert helper.run(probe.count_and_return, ("probe.twice",), 120, "probe") == "probe.twice"
    assert _counts() == {"probe.twice": 2}                # two failures count twice, not three times
    assert _children() == before


@pytest.mark.slow
def test_a_real_crash_falls_back_and_leaves_no_process():
    before = _children()
    with for_scan(["XAUUSD"]) as helper:
        assert helper.run(probe.die, (), 120, "probe-dead") is None   # _run_bounded crashed as well
        assert isinstance(helper.run(probe.pid, (), 120, "probe"), int)
        assert _children() == before
    assert _counts() == {"scan.yahoo_helper_crash": 1, "scan.run_bounded": 1}


def _still_beats(path) -> bool:
    last = path.read_text(encoding="utf-8")
    time.sleep(1.0)
    return path.read_text(encoding="utf-8") != last


@pytest.mark.slow
def test_a_real_timeout_kills_the_download(tmp_path):
    before, path = _children(), tmp_path / "beat"
    with for_scan(["XAUUSD"]) as helper:
        assert helper.run(probe.pid, (), 120, "warm")
        assert helper.run(probe.beat, (str(path),), 2, "probe-stuck") is None
        assert _children() == before and not _still_beats(path)


PARENT = """
import sys
from swingbot.core.scanning.yahoo_helper import YahooHelper
from tests.scanning import helper_probe
if __name__ == "__main__":
    YahooHelper().run(helper_probe.beat, (sys.argv[1],), 120, "probe-orphan")
"""


@pytest.mark.slow
def test_a_killed_bot_leaves_no_helper_behind(tmp_path):
    """Nothing in the bot can run any more, so the helper must end itself."""
    script, path = tmp_path / "parent.py", tmp_path / "beat"
    script.write_text(PARENT, encoding="utf-8")
    parent = subprocess.Popen([sys.executable, str(script), str(path)], cwd=ROOT,
                              env={**os.environ, "PYTHONPATH": ROOT})
    try:
        deadline = time.monotonic() + 120
        while not path.exists() or not path.read_text(encoding="utf-8"):
            assert parent.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
    finally:
        parent.kill()
        parent.wait()
    time.sleep(1.0)
    assert not _still_beats(path)
```

- [ ] **Step 2: Run them**

```bash
python scripts/dev/testrun.py file tests/scanning/test_yahoo_helper.py
```

Expected: 18 passed and **one failed**, `test_a_killed_bot_leaves_no_helper_behind`. The other three new cases pass: they
prove V282-20 with real processes. The failing run leaves one Python process, which ends by itself within two minutes.

- [ ] **Step 3: Let the helper watch its parent**

In `yahoo_helper.py` add `import os` and replace `_warm` with:

```python
def _end_with_parent() -> None:
    """A killed bot cannot close its helper, so the helper watches the bot."""
    multiprocessing.parent_process().join()
    os._exit(1)


def _warm() -> None:
    """The first job of the process. Unpickling it has already imported the
    fetch stack; that is the work the early start moves out of the requests."""
    if multiprocessing.parent_process() is not None:   # None: an in-process fake pool
        threading.Thread(target=_end_with_parent, name="end-with-parent", daemon=True).start()
```

- [ ] **Step 4: Run the file again; it must pass**

Same command. Expected: 19 passed in about a minute. Then look for processes that were left:

```bash
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object CommandLine -match 'spawn_main' | Select-Object ProcessId,ParentProcessId,CreationDate"
```

Expected: nothing created by this run. Other sessions may run their own; end only a process that is yours, by its id.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/yahoo_helper.py tests/scanning/test_yahoo_helper.py tests/scanning/helper_probe.py
git commit -m "feat(v282): the Yahoo helper ends itself when the bot is gone"
```

### Task V282-21: Fetch functions take a runner

**Model:** opus — every live price and bar of the scan passes through these lines.

**Files:**
- Modify: `swingbot/core/scanning/fetch.py`
- Modify: `swingbot/core/scanning/fetch_async.py`
- Create: `tests/scanning/test_fetch_runner.py` (suite `scanning`)
- Test: `tests/scanning/test_crawl_spot.py`, `tests/scanning/test_frames_async.py` (one case each, at the end)

**Interfaces:**
- Consumes: V282-20's contract of `YahooHelper.run`, which is the one of `_run_bounded`. It does not import the helper.
- Produces:
  - `fetch._crawl_latest_data(tickers, progress=None, *, run=None)`, `fetch._fetch_live_prices(tickers, progress=None, *, run=None)`
  - `fetch_async.bounded_yf_quotes(tickers, *, on_fail=None, run=None)`, `fetch_async.bounded_yf_daily(tickers, period, *, run=None)`
  - `fetch_async.with_run(fn, run)`: `fn` with `run=` bound, or `fn` itself when `run` is `None`

Decisions:
- **`None` means `_run_bounded`, looked up at call time.** Many tests and the profiler swap that attribute.
- **A call gets `run=` only when there is one** (`with_run`) wherever a test replaces the callee with a fake of today's
  signature. So no such fake changes, and the SHORT lane, the stop monitor and the re-quote call exactly what they call now.
- `_fetch_frames` and `_daily_frame_for` (enrichment) get no runner: the helper has ended by then. Neither does
  `_cold_sample`, which runs on its own thread.
- `_run_bounded`, `_counted_call` and `_SPAWN_CTX` do not change.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_fetch_runner.py`:

```python
"""v282: the base scan's crawl and live prices send every worker call through the runner
they are given; without one each call goes to fetch._run_bounded, as before."""
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, daily_delta, md_loop
from swingbot.core.scanning import fetch, fetch_async

FRAME = pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-31"]))
#: What each worker answers, by name; the shapes are fetch.py's own.
ANSWERS = {
    "_timed_daily_batch": lambda tickers, period: ({t: FRAME for t in tickers if t != "MISSED"}, 0.5),
    "_fetch_one_ticker": lambda ticker: (ticker, FRAME),
    "_spot_batch_worker": lambda tickers, period: {t: (None, "no quote") for t in tickers},
    "_delta_provider_worker": lambda op, tickers, *rest: ({t: FRAME for t in tickers}, [], 0.1),
    "_price_batch_with_sources": lambda tickers: (dict.fromkeys(tickers, 1.0), {}),
    "_yf_daily_worker": lambda tickers, period: ({t: FRAME for t in tickers}, []),
    "_yf_quote_worker": lambda tickers: (dict.fromkeys(tickers, 1.0), []),
}


class Runner:
    """Records (worker, timeout, label) and answers like the worker."""
    def __init__(self):
        self.calls = []

    def __call__(self, fn, args, timeout_seconds, label):
        self.calls.append((fn.__name__, timeout_seconds, label))
        return ANSWERS[fn.__name__](*args)

    @property
    def workers(self):
        return [call[0] for call in self.calls]


@pytest.fixture(autouse=True)
def bounded(monkeypatch):
    """fetch._run_bounded's stand-in, swapped in after the import, as the profiler does."""
    monkeypatch.setattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180)
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")
    async_mode.reset_warned()
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: False)
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: False)
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda ticker: None)
    monkeypatch.setattr(fetch, "_with_cached_depth", lambda ticker, df: df)
    runner = Runner()
    monkeypatch.setattr(fetch, "_run_bounded", runner)
    yield runner
    async_mode.reset_warned()


def _delta_update(tickers, *, asker, fetch_window, fetch_full):
    """daily_delta.delta_update's two provider calls, on the yfinance basis."""
    day = date(2026, 12, 31)
    return {**fetch_window(tickers[:1], day, day, daily_delta.BASIS_YF),
            **fetch_full(tickers[1:], daily_delta.BASIS_YF)}


def _delta_raises(tickers, **kwargs):
    raise RuntimeError("store down")


def _sync_crawl(monkeypatch, run):
    return fetch._crawl_latest_data(["AAPL", "MISSED", "XAUUSD"], run=run)


def _delta_crawl(monkeypatch, run, update=_delta_update):
    """SPX needs an alias, so it takes the legacy cold path."""
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", True)
    monkeypatch.setattr(daily_delta, "delta_update", update)
    return fetch._crawl_latest_data(["SAP.DE", "BMW.DE", "SPX"], run=run)


def _failed_delta_crawl(monkeypatch, run):
    return _delta_crawl(monkeypatch, run, _delta_raises)


def _async_crawl(monkeypatch, run):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    monkeypatch.setattr(fetch_async, "get_daily_data_batch",
                        lambda tickers, period, ask_bars, yf_fetch: yf_fetch(tickers, period))
    return fetch._crawl_latest_data(["SAP.DE"], run=run)


def _sync_prices(monkeypatch, run):
    return fetch._fetch_live_prices(["AAPL", "XAUUSD"], run=run)


def _async_prices(monkeypatch, run):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    monkeypatch.setattr(fetch_async, "get_current_price_batch", lambda tickers, ask, yf_fetch: yf_fetch(tickers))
    return fetch._fetch_live_prices(["SAP.DE", "XAUUSD"], run=run)


PATHS = [
    (_sync_crawl, ["_timed_daily_batch", "_fetch_one_ticker", "_spot_batch_worker"], 180),
    (_delta_crawl, ["_delta_provider_worker"] * 2 + ["_timed_daily_batch"], 180),
    (_failed_delta_crawl, ["_timed_daily_batch"] * 2, 180),
    (_async_crawl, ["_yf_daily_worker"], 180),
    (_sync_prices, ["_price_batch_with_sources"], 60),
    (_async_prices, ["_yf_quote_worker", "_price_batch_with_sources"], 60),
]


@pytest.mark.parametrize("path, workers, timeout", PATHS, ids=[p[0].__name__ for p in PATHS])
def test_every_worker_call_takes_the_given_runner(monkeypatch, bounded, path, workers, timeout):
    given = Runner()
    got = path(monkeypatch, given)
    assert given.workers == workers and bounded.calls == []
    assert {call[1] for call in given.calls} == {timeout}        # each call keeps its own budget

    assert list(path(monkeypatch, None)) == list(got)            # no runner: _run_bounded, same calls
    assert bounded.calls == given.calls


def test_the_short_lanes_crawl_has_no_runner(monkeypatch, bounded):
    frames, reason = fetch._crawl_bounded(["AAPL"], max_symbols=5, budget_s=60)
    assert list(frames) == ["AAPL"] and reason is None
    assert bounded.workers == ["_timed_daily_batch"]
```

At the end of `tests/scanning/test_crawl_spot.py`:

```python
def test_a_given_runner_takes_the_shared_worker_and_its_fallback(workers, monkeypatch):
    """v282: the scan's helper crashed on the shared request, so it is asked once per
    symbol; YahooHelper.run itself has gone over to _run_bounded by then."""
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("bypassed the runner"))
    assert set(fetch._crawl_spot(METALS, run=workers.run)) == set(METALS)
    assert workers.calls == [_batch_call(), (fetch._spot_daily_worker, ("XAUUSD", PERIOD)),
                             (fetch._spot_daily_worker, ("XAGUSD", PERIOD))]
```

At the end of `tests/scanning/test_frames_async.py`:

```python
def test_a_given_runner_gets_what_the_async_path_still_spawns(mode, spawned, monkeypatch):
    """v282: the single-ticker fallback and the spot metals; the async batch itself is
    handed the runner for its yfinance part."""
    mode("on")
    seen = {}
    monkeypatch.setattr(fetch_async, "daily_frames", lambda tickers, period, run=None: seen.update(run=run) or {})
    run = fetch._run_bounded
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("bypassed the runner"))
    assert set(fetch._crawl_latest_data(["MISSING", "XAUUSD"], run=run)) == {"MISSING", "XAUUSD"}
    assert [fn for fn, _ in spawned] == [fetch._fetch_one_ticker, fetch._spot_batch_worker]
    assert seen["run"] is run
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_fetch_runner.py
```

Expected: six failures, `unexpected keyword argument 'run'`. The SHORT lane's case passes: it pins today's path.

- [ ] **Step 3: `fetch_async.py`**

Add `from functools import partial`. In `_bounded` add the last parameter `*, run=None` and replace its
`got = fetch._run_bounded(...)` line:

```python
    got = (run or fetch._run_bounded)(
        worker, args, int(getattr(config, timeout_key, default)), label=label)
```

Its docstring says "(fetch._run_bounded, or the base scan's `run`, v282)". `bounded_yf_quotes` gets
`*, on_fail=None, run=None`, `bounded_yf_daily` gets `*, run=None`; both pass `run=run` to `_bounded`. Then, above
`live_prices`:

```python
def with_run(fn, run):
    """`fn` with the base scan's runner bound, or `fn` itself without one
    (v282): every other caller's call stays exactly as it was."""
    return fn if run is None else partial(fn, run=run)
```

`live_prices(tickers, *, run=None)` and `daily_frames(tickers, period, *, run=None)` hand it to the router's hook:

```python
    prices = get_current_price_batch(plain, ask=ask_quotes,
                                     yf_fetch=with_run(bounded_yf_quotes, run))
```

```python
    return get_daily_data_batch(list(tickers), period, ask_bars=ask_bars,
                                yf_fetch=with_run(bounded_yf_daily, run))
```

- [ ] **Step 4: `fetch.py`**

Below `from . import async_shadow, fetch_async, runstate` add `from .fetch_async import with_run`, and above
`_timed_daily_batch`:

```python
def _bounded(run, fn, args: tuple, timeout_seconds: float, label: str):
    """fn(*args) through the caller's runner, or _run_bounded (v282). Read at
    call time, so whoever swaps _run_bounded still sees every call."""
    return (run or _run_bounded)(fn, args, timeout_seconds, label=label)
```

Add `*, run=None` as the last parameter of these 17 functions: `_cold_chunk`, `_async_cold_chunk`, `_sync_live_chunk`,
`_async_live_chunk`, `_live_chunk`, `_fetch_cold_frames`, `_spot_one_by_one`, `_spot_outcomes`, `_crawl_spot`,
`_bounded_delta_call`, `_delta_window_fetch`, `_delta_full_fetch`, `_delta_chunk`, `_crawl_aliased`, `_crawl_delta`,
`_crawl_latest_data`, `_fetch_live_prices`.

**The six worker calls.** In `_cold_chunk`, `_sync_live_chunk`, `_fetch_cold_frames` (the single-ticker fallback),
`_spot_one_by_one`, `_spot_outcomes` and `_bounded_delta_call`, `_run_bounded(<worker>, ...)` becomes
`_bounded(run, <worker>, ...)`. Worker, arguments, timeout and label stay:

```python
    result, elapsed = _bounded(
        run, _timed_daily_batch, (chunk, period), timeout,
        label=f"Crawl: cold-fetch batch of {len(chunk)} ticker(s)") or ({}, None)
```

**Passing it on.** Each line below replaces the same call without `run`:

```python
# _cold_chunk
        return _async_cold_chunk(chunk, period, run=run)
# _async_cold_chunk
        frames = with_run(fetch_async.daily_frames, run)(chunk, period)
# _async_live_chunk
        prices, sources, times = (dict(part) for part in with_run(fetch_async.live_prices, run)(plain))
        more = _sync_live_chunk(spot, timeout, run=run)
# _live_chunk
        return _async_live_chunk(chunk, timeout, run=run)
    return _sync_live_chunk(chunk, timeout, run=run)
# _fetch_cold_frames
        result = _cold_chunk(chunk, period, timeout, run=run)
# _spot_outcomes
    return _spot_one_by_one(tickers, period, timeout, run=run)
# _crawl_spot
    outcomes = _spot_outcomes(tickers, config.DEFAULT_HISTORY_PERIOD, timeout, run=run)
    for ticker, (df, reason) in outcomes.items():
# _delta_window_fetch
    return _bounded_delta_call("window", tickers, start, end, basis, run=run)
# _delta_full_fetch
    return _bounded_delta_call("full", tickers, None, None, basis, run=run)
# _crawl_aliased
    for ticker, df in (with_run(_fetch_cold_frames, run)(cold, progress) if cold else []):
# _crawl_delta
    jobs = [partial(_delta_chunk, chunk, progress, run=run)
            for chunk in _chunked([t for t in plain if t not in aliased], chunk_size)]
    jobs.append(partial(_crawl_aliased, aliased, progress, run=run))
    results.update(with_run(_crawl_spot, run)(spot, progress))
# _crawl_latest_data
        return _crawl_delta(tickers, progress, run=run)
    for ticker, df in with_run(_fetch_cold_frames, run)(cold, progress):
    results.update(with_run(_crawl_spot, run)(spot, progress))
# _fetch_live_prices
        result, sources, times = _live_chunk(chunk, timeout, run=run)
```

`_delta_chunk` keeps the words `fetch_window=_delta_window_fetch` and `fetch_full=_delta_full_fetch`, which
`test_delta_async.py` looks for:

```python
    fetchers = dict(fetch_window=_delta_window_fetch, fetch_full=_delta_full_fetch)
    try:
        got = daily_delta.delta_update(chunk, asker=Asker.SCAN,
                                       **{name: with_run(fn, run) for name, fn in fetchers.items()})
```

and the last line of its `except` block becomes:

```python
        cold = with_run(_fetch_cold_frames, run)(chunk, progress)
        return {t: df for t, df in cold if df is not None}
```

At the end of `_crawl_latest_data`'s docstring:

```text
    v282: `run` replaces _run_bounded for this crawl's worker calls, with the
    same contract. Only the base scan passes one (its YahooHelper.run).
```

and of `_fetch_live_prices`'s: ``v282: `run` as in _crawl_latest_data.``

- [ ] **Step 5: Check that no call was missed**

```bash
git grep -n "_run_bounded(" -- swingbot/core/scanning/fetch.py swingbot/core/scanning/fetch_async.py
```

Expected: no call in `fetch.py` outside `_bounded`'s `(run or _run_bounded)(`, only the definition and two comments; in
`fetch_async.py` only `_cold_sample`'s.

- [ ] **Step 6: Run the tests; they must pass**

```bash
for t in tests/scanning/test_fetch_runner.py tests/scanning/test_crawl_spot.py tests/scanning/test_frames_async.py \
         tests/scanning/test_fetch_async.py tests/scanning/test_delta_async.py tests/scanning/test_live_prices_async.py \
         tests/scanning/test_crawl_delta_path.py tests/scanning/test_crawl_cache_first.py \
         tests/scanning/test_cold_fetch_pool.py tests/scanning/test_cold_fetch_splice.py \
         tests/scanning/test_no_cross_ticker_mixing.py tests/scanning/test_price_source_labels.py \
         tests/scanning/test_scan_telemetry_sources.py tests/scanning/test_shadow_wiring.py \
         tests/scanning/test_outlook_run.py tests/planning/test_monitor_quotes_async.py \
         tests/infra/test_swallowed_ratchet.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skipped case in `test_crawl_delta_path.py`, `VERDICT: PASS`. Apart from the two cases you added, no
existing test may need an edit.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/fetch.py swingbot/core/scanning/fetch_async.py tests/scanning/test_fetch_runner.py \
        tests/scanning/test_crawl_spot.py tests/scanning/test_frames_async.py
git commit -m "feat(v282): the crawl and the live prices can send their requests to one runner"
```
