# v273 part 3 — Chart worker: the render call as data, a spawned render process, its lifecycle

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff decisions apply to every task here.

This part builds `swingbot/core/scanning/chart_worker.py` in three steps and proves it. V273-8 turns today's in-thread render into data (`ChartJob`) and runs it exactly as before (`run_inline`), so the switch-off path stays byte-identical. V273-9 adds the persistent spawn-context render process: submit without waiting, a timeout measured from the job's start (Handoff 5), kill and recreate on timeout, an in-thread fallback, and the 3-failures-per-scan cut-over. V273-10 wires the switch into `_render_alert_chart`, warms the worker at the start of the scheduled scan, shuts it down on SIGHUP-off, SIGTERM and bot stop, and puts the worker's RSS and `SCAN_WORKERS` on `scan.finished`. V273-11 runs the real spawned process: pixel parity with the in-thread render, a real timeout kill, and a shutdown that leaves no child alive.

Part 4 consumes `chart_worker.submit(job)` and the handles' `.result() -> RenderOutcome`; nothing in this part calls them from the early-post path.

---

# Phase 3 — Chart worker

### Task V273-8: Chart-job seam: `ChartJob`, `run_inline`, `_chart_job`

**Model:** sonnet — a behaviour-preserving extraction with one new small module and pinned call arguments.

**Files:**
- Create: `swingbot/core/scanning/chart_worker.py`
- Modify: `swingbot/core/scanning/scan_run.py` (`from . import (...)` at :54-56; `_render_alert_chart` at :1320-1361; new `_chart_job` directly above it)
- Test: `tests/scanning/test_chart_job.py` (joins the `scanning` suite through its `test_c*` glob; no `suites.toml` edit)

**Interfaces:**
- Consumes: nothing new. Existing `scan_run.generate_trade_chart`, `scan_run.render_decision_chart`, `scan_run.analyze.build_decision_context(item, dfs, spy_df) -> dict`, `scan_run.get_currency_symbol`, `scan_run.DEFAULT_TRENDLINE_LOOKBACK_DAYS`.
- Produces (final, consumed by V273-9, V273-10, V273-13):
  - `chart_worker.ChartJob(fn, args: tuple, kwargs: dict, ticker: str, chart_filename: str | None)` — frozen dataclass.
  - `chart_worker.RenderOutcome(chart_path: str | None, chart_filename: str | None, stages: dict)` — frozen dataclass; `stages` always has the three keys `render_queue_s`, `render_s`, `render_pickle_s` (floats rounded to 3 places, or None).
  - `chart_worker.run_inline(job: ChartJob, *, queue_s: float | None = None, pickle_s: float | None = None) -> RenderOutcome` — raises whatever `job.fn` raises.
  - `scan_run._chart_job(item, ap, df, h, nums, trade_id, trendline_fit) -> chart_worker.ChartJob | None` — None when `df is None`.

**Why this shape.** Today `_render_alert_chart` builds the arguments and calls the chart function in one breath. Making the call a value (`ChartJob`) is what lets V273-9 send it to a spawned process and V273-13 hand it to the finisher, while `run_inline` keeps the exact in-thread behaviour. `job.fn` is read from `scan_run`'s module globals when the job is built, so the existing tests that monkeypatch `scan_run.generate_trade_chart` (`tests/scanning/test_build_alert.py::alert_env`) still see their fake called. The decision branch keeps today's name contract: `render_decision_chart` writes `{ticker}_decision.png` and returns that path, while `chart_filename` stays `{ticker}_{trade_id}.png`; this task changes neither.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_chart_job.py`:

```python
"""V273-8: the alert chart render as data (`ChartJob`), run in-thread exactly as before."""
import dataclasses

import pytest

import swingbot.config as config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker, scan_run
from tests.scanning.test_build_alert import TradeLogFake, make_item, make_pass

NUMS = {"entry": 100.0, "stop_loss": 95.0, "take_profit": 110.0, "target2": 115.0}
H = {"fib_lookback": 60}


def _ap():
    return make_pass(TradeLogFake([]))


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


def _draw(path, *, suffix=""):
    return path + suffix


def _boom(*args, **kwargs):
    raise ValueError("render failed")


@pytest.fixture
def legacy(monkeypatch):
    calls = []

    def fake_chart(*args, **kwargs):
        calls.append((args, kwargs))
        return "/charts/AAPL_t1.png"

    monkeypatch.setattr(config, "DECISION_CHART_ENABLED", False)
    monkeypatch.setattr(config, "TRADE_CHART_DIR", "/charts")
    monkeypatch.setattr(scan_run, "generate_trade_chart", fake_chart)
    monkeypatch.setattr(scan_run, "get_currency_symbol", lambda ticker, default=None: "$")
    return calls


@pytest.fixture
def decision(monkeypatch, legacy):
    def fake_decision(*args):
        return "/charts/AAPL_decision.png"

    monkeypatch.setattr(config, "DECISION_CHART_ENABLED", True)
    monkeypatch.setattr(scan_run, "render_decision_chart", fake_decision)
    monkeypatch.setattr(scan_run.analyze, "build_decision_context",
                        lambda item, dfs, spy_df: {"built": True})
    return fake_decision


# --- _chart_job ----------------------------------------------------------------

def test_no_frame_gives_no_job(legacy):
    assert scan_run._chart_job(make_item(), _ap(), None, H, NUMS, "t1", None) is None


def test_the_legacy_job_carries_todays_call(legacy):
    fit = {"slope": 0.1}
    job = scan_run._chart_job(make_item(), _ap(), "DF", H, NUMS, "t1", fit)
    assert job.fn is scan_run.generate_trade_chart
    assert job.args == ("AAPL", "DF", 100.0, 95.0, 110.0, "bullish", "RSI", "4 weeks", "/charts")
    assert job.kwargs == {
        "filename": "AAPL_t1.png", "currency_symbol": "$", "target2": 115.0,
        "trendline_lookback": 60, "target_sources": ["r1"], "stop_sources": ["swing"],
        "horizon": H, "market_price": 100.0, "trendline_fit": fit,
    }
    assert (job.ticker, job.chart_filename) == ("AAPL", "AAPL_t1.png")


def test_a_snapshot_without_a_trade_id_keeps_its_name(legacy):
    job = scan_run._chart_job(make_item(), _ap(), "DF", {}, NUMS, None, None)
    assert job.chart_filename == "AAPL_snapshot.png"
    assert job.kwargs["filename"] == "AAPL_snapshot.png"
    assert job.kwargs["trendline_lookback"] == scan_run.DEFAULT_TRENDLINE_LOOKBACK_DAYS


def test_the_decision_job_carries_the_built_context_not_the_scan_state(decision):
    item, ap = make_item(), _ap()
    job = scan_run._chart_job(item, ap, "DF", H, NUMS, "t1", None)
    assert job.fn is decision
    assert job.args == ("AAPL", "DF", item.plan_v2, {"built": True}, "/charts")
    assert job.kwargs == {} and job.chart_filename == "AAPL_t1.png"
    assert all(arg is not ap.fresh_data and arg is not ap.spy_df for arg in job.args)


# --- run_inline ----------------------------------------------------------------

def test_run_inline_calls_the_job_and_times_it():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {"suffix": ".png"}, "AAPL", "AAPL_t1.png")
    out = chart_worker.run_inline(job)
    assert (out.chart_path, out.chart_filename) == ("/c/a.png", "AAPL_t1.png")
    assert set(out.stages) == {"render_queue_s", "render_s", "render_pickle_s"}
    assert out.stages["render_queue_s"] is None and out.stages["render_pickle_s"] is None
    assert out.stages["render_s"] >= 0.0


def test_run_inline_carries_queue_and_pickle_times_when_given():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {}, "AAPL", "AAPL_t1.png")
    out = chart_worker.run_inline(job, queue_s=0.12345, pickle_s=0.0201)
    assert out.stages["render_queue_s"] == 0.123 and out.stages["render_pickle_s"] == 0.02


def test_run_inline_raises_what_the_render_raises():
    with pytest.raises(ValueError):
        chart_worker.run_inline(chart_worker.ChartJob(_boom, (), {}, "AAPL", None))


def test_the_job_is_frozen():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {}, "AAPL", None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        job.ticker = "MSFT"


# --- _render_alert_chart keeps its contract -------------------------------------

def test_render_alert_chart_returns_the_path_and_the_name(legacy):
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/charts/AAPL_t1.png", "AAPL_t1.png") and len(legacy) == 1


def test_render_alert_chart_without_a_frame_is_two_nones(legacy):
    assert scan_run._render_alert_chart(make_item(), _ap(), None, H, NUMS, "t1", None) == (None, None)
    assert legacy == []


def test_the_decision_chart_keeps_its_own_path_and_the_alert_name(decision):
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/charts/AAPL_decision.png", "AAPL_t1.png")


def test_a_failing_render_is_swallowed_under_todays_tag(legacy, monkeypatch):
    monkeypatch.setattr(scan_run, "generate_trade_chart", _boom)
    before = _count("scan.run_scan.trade_chart")
    assert scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None) == (None, None)
    assert _count("scan.run_scan.trade_chart") == before + 1


def test_a_failing_decision_context_is_swallowed_too(decision, monkeypatch):
    monkeypatch.setattr(scan_run.analyze, "build_decision_context", _boom)
    before = _count("scan.run_scan.trade_chart")
    assert scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None) == (None, None)
    assert _count("scan.run_scan.trade_chart") == before + 1
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_job.py`
Expected: FAIL at collection — `ImportError: cannot import name 'chart_worker' from 'swingbot.core.scanning'`.

- [ ] **Step 3: Create `swingbot/core/scanning/chart_worker.py`**

```python
"""v273: the alert chart render as a job, run in this thread or in a spawned process.

`ChartJob` is the render call as data: the chart function and exactly the
arguments the in-thread call gets. The bot builds every argument itself (`df`
exactly as the alert uses it, the decision context already built), so a job
never carries the scan's `fresh_data` or `spy_df`. `run_inline` is the render
the bot has always done, in the calling thread.

Stage timings (`RenderOutcome.stages`) are `time.monotonic()` differences in
one process; they reach `alert.posted` as `render_queue_s`, `render_s` and
`render_pickle_s` (spec v273, Telemetry).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger(__name__)

STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s")


@dataclass(frozen=True)
class ChartJob:
    """One alert chart render: `fn(*args, **kwargs)` returns the PNG path."""
    fn: Callable
    args: tuple
    kwargs: dict
    ticker: str
    chart_filename: str | None


@dataclass(frozen=True)
class RenderOutcome:
    """What the embed needs from a render, plus how long each stage took."""
    chart_path: str | None
    chart_filename: str | None
    stages: dict = field(default_factory=dict)


def _seconds(value: float | None) -> float | None:
    return None if value is None else round(float(value), 3)


def stages(*, queue_s: float | None = None, render_s: float | None = None,
           pickle_s: float | None = None) -> dict:
    """The three render stage fields, rounded to milliseconds, None when not measured."""
    return {"render_queue_s": _seconds(queue_s), "render_s": _seconds(render_s),
            "render_pickle_s": _seconds(pickle_s)}


def run_inline(job: ChartJob, *, queue_s: float | None = None,
               pickle_s: float | None = None) -> RenderOutcome:
    """Render in this thread, as the bot always has. Raises what the render raises.

    `queue_s` and `pickle_s` are passed by the worker's in-thread fallback
    (V273-9) so a fallback still reports the time the worker path spent.
    """
    started = time.monotonic()
    path = job.fn(*job.args, **job.kwargs)
    return RenderOutcome(path, job.chart_filename,
                         stages(queue_s=queue_s, render_s=time.monotonic() - started,
                                pickle_s=pickle_s))
```

- [ ] **Step 4: Split `_render_alert_chart` in `swingbot/core/scanning/scan_run.py`**

Add `chart_worker` to the relative import at :54 (alphabetical, after `analyze`):

```python
from . import (analyze, chart_worker, dedup, early_post, early_shadow, fetch, fetch_async, intraday_gate,
               intraday_scan, lane_overlap,
               progress_store, regime_scan, rejection_recorder, runstate, scan_events, shock_scan,
               short_funnel, strategy_pass, telemetry)
```

Replace the whole of `_render_alert_chart` (:1320-1361) with these two functions:

```python
def _chart_job(item, ap: _AlertPass, df, h, nums, trade_id,
               trendline_fit) -> "chart_worker.ChartJob | None":
    """v273: the alert's render call as data; None without a frame.

    Exactly the call `_render_alert_chart` used to make in-thread. The decision
    chart's context is built here, in the bot, so the job never carries
    `ap.fresh_data` or `ap.spy_df` (a spawned worker never needs them).
    """
    if df is None:
        return None
    result, plan = item.result, item.plan
    chart_filename = f"{result.ticker}_{trade_id or 'snapshot'}.png"
    if config.DECISION_CHART_ENABLED and item.plan_v2 is not None:
        # One-pager decision chart (Task E67): only when a v2 plan
        # exists -- render_decision_chart reads TradePlanV2's own
        # field names (trigger_price/tp1/tp2/...), which the legacy
        # `plan` object here does not share. Flag off, or no v2
        # plan yet, leaves the legacy path below byte-for-byte
        # unchanged. It writes {ticker}_decision.png; chart_filename
        # keeps the alert's own name, as before v273.
        ctx = analyze.build_decision_context(item, ap.fresh_data, ap.spy_df)
        return chart_worker.ChartJob(render_decision_chart,
                                     (result.ticker, df, item.plan_v2, ctx, config.TRADE_CHART_DIR),
                                     {}, result.ticker, chart_filename)
    kwargs = dict(
        filename=chart_filename,
        currency_symbol=get_currency_symbol(result.ticker, config.CURRENCY_SYMBOL), target2=nums["target2"],
        trendline_lookback=h.get("fib_lookback", DEFAULT_TRENDLINE_LOOKBACK_DAYS),
        target_sources=list(dict.fromkeys(plan.target_sources)),
        stop_sources=list(dict.fromkeys(plan.stop_sources)),
        horizon=h,
        market_price=plan.market_price,
        # The fit taken above, drawn rather than recomputed. This
        # is the point of storing it: the PNG and the chart
        # endpoint now read the same numbers. None here (fit
        # failed, or no line exists) simply restores the old
        # behaviour of fitting inline.
        trendline_fit=trendline_fit,
    )
    args = (result.ticker, df, nums["entry"], nums["stop_loss"], nums["take_profit"], result.trend,
            result.strategy, result.horizon_label, config.TRADE_CHART_DIR)
    return chart_worker.ChartJob(generate_trade_chart, args, kwargs, result.ticker, chart_filename)


def _render_alert_chart(item, ap: _AlertPass, df, h, nums, trade_id,
                        trendline_fit) -> tuple[str | None, str | None]:
    """Render the alert's PNG; return (chart_path, chart_filename), Nones on failure."""
    ticker = item.result.ticker
    log.debug("%s: generating trade chart (%s)", ticker, f"{ticker}_{trade_id or 'snapshot'}.png")
    try:
        chart_path, chart_filename = None, None
        job = _chart_job(item, ap, df, h, nums, trade_id, trendline_fit)
        if job is not None:
            outcome = chart_worker.run_inline(job)
            chart_path, chart_filename = outcome.chart_path, outcome.chart_filename
        log.info("Chart generated for %s -> %s", ticker, chart_filename)
    except Exception as e:
        swallowed(log, "scan.run_scan.trade_chart", e,
                  "Could not generate trade chart for %s: %s", ticker, e, exc_info=True)
        chart_path, chart_filename = None, None
    return chart_path, chart_filename
```

The `except Exception` keeps its existing `swallowed` tag, so the ratchet's handler count is unchanged.

- [ ] **Step 5: Run the new tests and the byte-identical neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_job.py`
Expected: PASS (13 tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py`
Expected: PASS with no edits to either file (the `"chart"` trace entry still comes from the patched `scan_run.generate_trade_chart`).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_chart_job` and `_render_alert_chart` both well under 15).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/chart_worker.py swingbot/core/scanning/scan_run.py tests/scanning/test_chart_job.py
git commit -m "feat(v273): chart render as a ChartJob, run in-thread as before (V273-8)"
```

### Task V273-9: Chart worker pool: submit, timeout from start, kill, fallback

**Model:** opus — concurrency across three threads and a child process, with a timeout measured from the job's start without IPC.

**Files:**
- Modify: `swingbot/core/scanning/chart_worker.py` (created by V273-8)
- Test: `tests/scanning/test_chart_worker.py` (joins the `scanning` suite through `test_c*`)

**Interfaces:**
- Consumes: V273-8 `ChartJob`, `RenderOutcome`, `stages(...)`, `run_inline(job, *, queue_s, pickle_s)`; V273-1 `config.CHART_RENDER_PROCESS`, `config.CHART_RENDER_TIMEOUT_S`, `config.ALERT_FULL_HOLD_S`; existing `fetch._SPAWN_CTX`, `swallowed_mod.snapshot/merge/reset`, `logsetup.scan_context`, `logsetup.scan_id_var`.
- Produces (final): `MAX_FAILURES_PER_SCAN = 3`; `enabled() -> bool`; `submit(job) -> InlineHandle | RenderHandle` (never waits); `InlineHandle(job, *, pickle_s=None)` and `RenderHandle`, both `.result() -> RenderOutcome`, raising only what an in-thread render of the job raises; `render(job) -> RenderOutcome`; seams `_new_pool()`, `_worker_call(scan_id, blob)`, `_drop(generation, *, kill)`, state `_pool`, `_generation`, `_tail`, `_failures`. V273-9b adds `shutdown`, `begin_scan`, `warm_up`, the `atexit` hook and the pool initializer.

**Timeout from start (Handoff 5).** One process runs jobs in submit order, so a job starts at `max(its submit, the previous job's finish)`. Each `RenderHandle` holds the previous handle; a future done-callback stamps `finished_at` (`time.monotonic()`). `result()` waits for the previous job, capped at `ALERT_FULL_HOLD_S` from its own submit (that wait is `render_queue_s`), then waits `CHART_RENDER_TIMEOUT_S` from the start. A job still queued past the hold, or running past the timeout, is a timeout: the process is killed, the pool dropped (the next `submit` creates one), and the job renders in-thread once.

**Failures and casualties.** A timeout, a crash (`BrokenProcessPool`, which also drops the pool), a render that raised in the worker (pool kept), an unpicklable job and a refused submit each count once toward `MAX_FAILURES_PER_SCAN` and render in-thread once. A job broken only because another job's timeout killed the pool (its `generation` is no longer current) is a casualty: in-thread, not counted. The worker outlives a job, so `_worker_call` resets the child's swallowed counter first and returns this job's snapshot, which the parent merges on success.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_chart_worker.py`:

```python
"""V273-9: the chart worker pool -- submit, timeout from start, kill, in-thread fallback."""
import queue
import threading
import time
from concurrent.futures import Future, InvalidStateError
from concurrent.futures.process import BrokenProcessPool

import pytest

import swingbot.config as config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker
from swingbot.core.scanning.chart_worker import ChartJob

HANG = threading.Event()


def _draw(path):
    return path


def _sleep_draw(path, seconds):
    time.sleep(seconds)
    return path


def _in_worker():
    return threading.current_thread().name == "fake-worker"


def _hang_in_worker(path):
    if _in_worker():
        HANG.wait(5)
    return path


def _fail_in_worker(path):
    if _in_worker():
        raise ValueError("render failed in the worker")
    return path


def _job(fn=_draw, *args, ticker="AAPL"):
    return ChartJob(fn, args or (f"/c/{ticker}.png",), {}, ticker, f"{ticker}_t1.png")


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


class FakeProcess:
    def __init__(self, pool):
        self.pool, self.killed = pool, False

    def kill(self):
        self.killed = True
        self.pool.break_all()


class FakePool:
    """One-worker ProcessPoolExecutor stand-in: one thread, FIFO, futures a kill breaks."""
    instances: list = []
    mode = "run"

    def __init__(self):
        self.jobs, self.futures, self.shutdowns, self.dead = queue.Queue(), [], [], False
        self._processes = {4242: FakeProcess(self)}
        FakePool.instances.append(self)
        threading.Thread(target=self._run, name="fake-worker", daemon=True).start()

    def submit(self, fn, *args):
        if self.dead:
            raise BrokenProcessPool("pool is dead")
        fut = Future()
        self.futures.append(fut)
        self.jobs.put((fut, fn, args))
        return fut

    def _run(self):
        while True:
            fut, fn, args = self.jobs.get()
            if fut is None:
                return
            try:
                if not fut.set_running_or_notify_cancel():
                    continue
            except RuntimeError:
                continue   # broken by a kill while queued
            if FakePool.mode == "crash":
                self._settle(fut, exc=BrokenProcessPool("worker died"))
                continue
            try:
                self._settle(fut, value=fn(*args))
            except Exception as exc:  # noqa: BLE001 - reported like a pool does
                self._settle(fut, exc=exc)

    @staticmethod
    def _settle(fut, value=None, exc=None):
        try:
            fut.set_exception(exc) if exc else fut.set_result(value)
        except InvalidStateError:
            pass   # already broken by a kill

    def break_all(self):
        self.dead = True
        for fut in self.futures:
            if not fut.done():
                self._settle(fut, exc=BrokenProcessPool("killed"))
        self.jobs.put((None, None, None))

    def shutdown(self, wait=True, cancel_futures=False):
        self.shutdowns.append((wait, cancel_futures))
        self.jobs.put((None, None, None))


@pytest.fixture(autouse=True)
def pools(monkeypatch):
    HANG.clear()
    FakePool.instances, FakePool.mode = [], "run"
    for name, value in {"_pool": None, "_generation": 0, "_tail": None, "_failures": 0,
                        "_new_pool": FakePool}.items():
        monkeypatch.setattr(chart_worker, name, value)
    for name, value in {"CHART_RENDER_PROCESS": "on", "CHART_RENDER_TIMEOUT_S": 2,
                        "ALERT_FULL_HOLD_S": 10}.items():
        monkeypatch.setattr(config, name, value)
    yield FakePool.instances
    HANG.set()


def test_off_gives_an_inline_handle_and_no_pool(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    handle = chart_worker.submit(_job())
    assert isinstance(handle, chart_worker.InlineHandle) and pools == []
    out = handle.result()
    assert (out.chart_path, out.chart_filename) == ("/c/AAPL.png", "AAPL_t1.png")


def test_on_renders_in_the_worker_with_the_three_stages(pools):
    handle = chart_worker.submit(_job())
    assert isinstance(handle, chart_worker.RenderHandle)
    out = handle.result()
    assert (out.chart_path, out.chart_filename) == ("/c/AAPL.png", "AAPL_t1.png")
    assert min(out.stages.values()) >= 0.0
    assert len(pools) == 1 and len(pools[0].futures) == 1


def test_the_pool_is_created_once_and_reused(pools):
    first, second = chart_worker.submit(_job()), chart_worker.submit(_job(ticker="MSFT"))
    assert first.result().chart_path == "/c/AAPL.png"
    assert second.result().chart_path == "/c/MSFT.png"
    assert len(pools) == 1 and chart_worker.render(_job()).chart_path == "/c/AAPL.png"


def test_a_queued_job_does_not_time_out(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.6)
    before = _count("scan.chart_worker.timeout")
    first = chart_worker.submit(_job(_sleep_draw, "/c/A.png", 0.4))
    second = chart_worker.submit(_job(_sleep_draw, "/c/B.png", 0.4))
    assert first.result().chart_path == "/c/A.png"
    out = second.result()   # ~0.8 s after its submit, ~0.4 s after its start
    assert out.chart_path == "/c/B.png" and out.stages["render_queue_s"] >= 0.3
    assert _count("scan.chart_worker.timeout") == before and chart_worker._failures == 0


def test_a_hung_job_is_killed_the_pool_dropped_and_rendered_in_thread(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.3)
    before = _count("scan.chart_worker.timeout")
    assert chart_worker.submit(_job(_hang_in_worker)).result().chart_path == "/c/AAPL.png"
    assert pools[0]._processes[4242].killed and pools[0].shutdowns == [(True, True)]
    assert _count("scan.chart_worker.timeout") == before + 1 and chart_worker._failures == 1
    chart_worker.submit(_job()).result()
    assert len(pools) == 2   # recreated by the next submit


def test_a_job_broken_by_another_jobs_kill_is_not_counted(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.3)
    hung = chart_worker.submit(_job(_hang_in_worker))
    queued = chart_worker.submit(_job(ticker="MSFT"))
    hung.result()
    assert queued.result().chart_path == "/c/MSFT.png"
    assert chart_worker._failures == 1


def test_a_queue_wait_past_the_hold_is_a_timeout(pools, monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 0.3)
    chart_worker.submit(_job(_hang_in_worker))
    behind = chart_worker.submit(_job(ticker="MSFT"))
    before = _count("scan.chart_worker.timeout")
    assert behind.result().chart_path == "/c/MSFT.png"   # asked before the hung one
    assert _count("scan.chart_worker.timeout") == before + 1
    assert pools[0]._processes[4242].killed


def test_a_crash_renders_in_thread_once_and_drops_the_pool(pools):
    FakePool.mode = "crash"
    before = _count("scan.chart_worker.result")
    assert chart_worker.submit(_job()).result().chart_path == "/c/AAPL.png"
    assert _count("scan.chart_worker.result") == before + 1 and chart_worker._failures == 1
    assert pools[0]._processes[4242].killed
    FakePool.mode = "run"
    chart_worker.submit(_job()).result()
    assert len(pools) == 2


def test_a_render_error_in_the_worker_keeps_the_pool(pools):
    assert chart_worker.submit(_job(_fail_in_worker)).result().chart_path == "/c/AAPL.png"
    assert chart_worker._failures == 1 and not pools[0]._processes[4242].killed
    chart_worker.submit(_job()).result()
    assert len(pools) == 1

```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker.py`
Expected: FAIL — `AttributeError: <module 'swingbot.core.scanning.chart_worker'> has no attribute '_pool'` (from the fixture's `monkeypatch.setattr`).

- [ ] **Step 3: Add the pool to `swingbot/core/scanning/chart_worker.py`**

Add this paragraph to the module docstring:

```text
v273 (CHART_RENDER_PROCESS=on): `submit` sends the job to one persistent
spawn-context process (fetch._SPAWN_CTX; never fork, E47), started lazily by
the first render. The bot waits CHART_RENDER_TIMEOUT_S from the job's start,
kills and drops the pool on a timeout, and renders that job in-thread once.
Three failures in one scan send the rest of the scan in-thread.
```

Replace the import block with:

```python
from __future__ import annotations

import logging
import multiprocessing
import pickle
import threading
import time
from concurrent.futures import ProcessPoolExecutor, wait as _futures_wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from typing import Callable

from swingbot import config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.logsetup import scan_context, scan_id_var
from swingbot.core.infra.swallowed import swallowed
```

Append after `run_inline`:

```python
MAX_FAILURES_PER_SCAN = 3

_lock = threading.Lock()
_pool = None                 # the one ProcessPoolExecutor; created by the first submit()
_generation = 0              # bumped whenever the pool is killed or shut down
_tail = None                 # the last RenderHandle submitted to the current pool
_failures = 0                # worker failures in this scan (V273-9b: begin_scan resets)


def enabled() -> bool:
    """True when renders go to the worker: switch on, fewer than 3 failures this scan."""
    return config.CHART_RENDER_PROCESS == "on" and _failures < MAX_FAILURES_PER_SCAN


def _timeout_s() -> float:
    return float(config.CHART_RENDER_TIMEOUT_S)


def _queue_cap_s() -> float:
    return float(config.ALERT_FULL_HOLD_S)


def _new_pool() -> ProcessPoolExecutor:
    from . import fetch   # here, so a spawned worker never loads the fetch stack
    return ProcessPoolExecutor(max_workers=1, mp_context=fetch._SPAWN_CTX)


def _worker_call(scan_id: str, blob: bytes) -> tuple:
    """In the worker: (chart path, this job's swallowed counts, render seconds).

    The worker outlives a job, so its counter is reset first. In the parent
    (the tests' in-process fake pools) the counts already landed, so {}.
    """
    started = time.monotonic()
    fn, args, kwargs = pickle.loads(blob)
    if multiprocessing.parent_process() is None:
        return fn(*args, **kwargs), {}, time.monotonic() - started
    swallowed_mod.reset()
    with scan_context(scan_id):
        path = fn(*args, **kwargs)
    return path, swallowed_mod.snapshot(), time.monotonic() - started


def _note_failure() -> None:
    global _failures
    with _lock:
        _failures += 1
        failures = _failures
    if failures == MAX_FAILURES_PER_SCAN:
        log.warning("Chart worker failed %d times this scan -- rendering in-thread until the next scan",
                    failures)


def _is_current(generation: int) -> bool:
    with _lock:
        return generation == _generation


def _drop(generation: int, *, kill: bool) -> bool:
    """Retire the pool of `generation`; False when it is already gone."""
    global _pool, _generation, _tail
    with _lock:
        if generation != _generation or _pool is None:
            return False
        pool, _pool, _tail = _pool, None, None
        _generation += 1
    if kill:
        for proc in list((getattr(pool, "_processes", None) or {}).values()):
            proc.kill()
    # wait=True joins the manager thread (fetch._run_bounded, v56); after a
    # kill the process is already dead, so this never waits on a hung render.
    pool.shutdown(wait=True, cancel_futures=kill)
    return True


def _ensure_pool():
    global _pool
    if _pool is None:
        _pool = _new_pool()
    return _pool


class InlineHandle:
    """Renders in the calling thread when `.result()` is called."""

    def __init__(self, job: ChartJob, *, pickle_s: float | None = None):
        self.job, self.pickle_s = job, pickle_s

    def result(self) -> RenderOutcome:
        return run_inline(self.job, pickle_s=self.pickle_s)


class RenderHandle:
    """A render in the worker; `.result()` waits from the job's start, not its submit."""

    def __init__(self, job: ChartJob, future, *, prev, generation: int, pickle_s: float):
        self.job, self.future, self.prev = job, future, prev
        self.generation, self.pickle_s = generation, pickle_s
        self.submitted = time.monotonic()
        self.finished_at = None
        future.add_done_callback(self._finished)

    def _finished(self, _future) -> None:
        self.finished_at = time.monotonic()

    def _started(self) -> float | None:
        """max(submit, previous job's finish); None when still queued past the hold."""
        prev, self.prev = self.prev, None
        if prev is None:
            return self.submitted
        cap = self.submitted + _queue_cap_s() - time.monotonic()
        _futures_wait([prev.future], timeout=max(0.0, cap))
        if not prev.future.done():
            return None
        return max(self.submitted, prev.finished_at or time.monotonic())

    def result(self) -> RenderOutcome:
        started = self._started()
        if started is None:
            return self._timed_out(time.monotonic(), "queued past ALERT_FULL_HOLD_S")
        left = started + _timeout_s() - time.monotonic()
        done, _ = _futures_wait([self.future], timeout=max(0.0, left))
        if not done:
            return self._timed_out(started, f"no result {_timeout_s():g}s after its start")
        try:
            path, counts, render_s = self.future.result()
        except Exception as exc:  # noqa: BLE001 - a crashed or broken worker renders in-thread
            swallowed(log, "scan.chart_worker.result", exc,
                      "%s: chart worker failed (%s) -- rendering in-thread", self.job.ticker, exc)
            return self._failed(started, kill=isinstance(exc, BrokenProcessPool))
        swallowed_mod.merge(counts)
        return RenderOutcome(path, self.job.chart_filename,
                             stages(queue_s=started - self.submitted, render_s=render_s,
                                    pickle_s=self.pickle_s))

    def _timed_out(self, started: float, why: str) -> RenderOutcome:
        swallowed(log, "scan.chart_worker.timeout", TimeoutError(why),
                  "%s: chart worker %s -- killing it and rendering in-thread", self.job.ticker, why,
                  level=logging.ERROR)
        return self._failed(started, kill=True)

    def _failed(self, started: float, *, kill: bool) -> RenderOutcome:
        """One in-thread render; counted unless another job's kill broke this one."""
        casualty = not _is_current(self.generation)
        if kill:
            _drop(self.generation, kill=True)
        if not casualty:
            _note_failure()
        return run_inline(self.job, queue_s=started - self.submitted, pickle_s=self.pickle_s)


def _enqueue(job: ChartJob, blob: bytes, pickle_s: float):
    global _tail
    with _lock:
        generation = _generation
        try:
            future = _ensure_pool().submit(_worker_call, scan_id_var.get(), blob)
        except Exception as exc:  # noqa: BLE001 - a broken or stopped pool renders in-thread
            swallowed(log, "scan.chart_worker.submit", exc,
                      "%s: chart worker refused the job (%s) -- rendering in-thread", job.ticker, exc)
            future = None
        if future is not None:
            _tail = RenderHandle(job, future, prev=_tail, generation=generation, pickle_s=pickle_s)
            return _tail
    _drop(generation, kill=True)
    _note_failure()
    return InlineHandle(job, pickle_s=pickle_s)


def submit(job: ChartJob):
    """Start a render without waiting; an InlineHandle when the worker is off or cut over."""
    if not enabled():
        return InlineHandle(job)
    started = time.monotonic()
    try:
        blob = pickle.dumps((job.fn, job.args, job.kwargs), protocol=pickle.HIGHEST_PROTOCOL)
    except Exception as exc:  # noqa: BLE001 - an unpicklable job renders in-thread
        swallowed(log, "scan.chart_worker.pickle", exc,
                  "%s: chart job does not pickle (%s) -- rendering in-thread", job.ticker, exc)
        _note_failure()
        return InlineHandle(job)
    return _enqueue(job, blob, time.monotonic() - started)


def render(job: ChartJob) -> RenderOutcome:
    """Render and wait: in the worker when enabled, in this thread otherwise."""
    return submit(job).result()

```

`_enqueue` releases `_lock` before `_drop`/`_note_failure` (both take it); done-callbacks take no lock. Each `except Exception` has its own `swallowed` tag; `.timeout` is outside any handler.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker.py`
Expected: PASS (9 tests; the slowest wait on 0.3–0.8 s timers).

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_job.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (largest new function: `RenderHandle.result`, complexity 4).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/chart_worker.py tests/scanning/test_chart_worker.py
git commit -m "feat(v273): spawned chart worker -- timeout from start, kill, in-thread fallback (V273-9)"
```

### Task V273-9b: Chart worker set-up and scan lifecycle: initializer, warm-up, cut-over, shutdown

**Model:** sonnet — small additions to a module whose concurrency V273-9 already settled.

**Files:**
- Modify: `swingbot/core/scanning/chart_worker.py`
- Test: `tests/scanning/test_chart_worker_scan.py` (new; joins the `scanning` suite through `test_c*`)

**Interfaces:**
- Consumes: V273-9 `submit`, `enabled`, `_drop`, `_ensure_pool`, `_new_pool`, `_lock`, `_generation`, `_failures`, `InlineHandle`, `RenderHandle`; the test file reuses V273-9's `FakePool`, `_job`, `_count` and the autouse `pools` fixture from `tests/scanning/test_chart_worker.py`.
- Produces (final; V273-10, V273-11, V273-13 rely on these):
  - `chart_worker.shutdown(*, kill: bool = False) -> None` — `kill=False` lets the in-flight and queued jobs finish; `kill=True` kills the process now. A no-op when there is no pool.
  - `chart_worker.begin_scan(*, warm: bool = False) -> None` — resets the failure count; `warm=True` calls `warm_up()`.
  - `chart_worker.warm_up() -> None` — when `enabled()`, submits a no-op job. (The ledger lists it under V273-10. It lives here because `begin_scan` needs it. It is in the same file, keeps the same signature and has no other consumer.)
  - `chart_worker._font_state() -> tuple[str | None, list]`, `chart_worker._init_worker(ttf, font_family) -> None` — the pool initializer, used by `_new_pool`.
  - `atexit` registers `shutdown(kill=True)` once, on the first pool (`_atexit_registered`).

**Why the initializer replays the font.** `chart_style` registers Inter only if `Inter-Medium.ttf` exists, and sets `rcParams["font.family"]` at import. The worker imports the same modules (Agg, mplfinance styles), and then gets the bot's resolved font path and family as `initargs`. The child therefore draws with whatever the bot draws with, including a family set after import. V273-11 proves pixel parity with the real process.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_chart_worker_scan.py`:

```python
"""V273-9b: the chart worker's set-up and scan lifecycle -- initializer, warm-up, cut-over, shutdown."""
import matplotlib

import swingbot.config as config
from swingbot.core.scanning import chart_worker
from tests.scanning.test_chart_worker import FakePool, _count, _job, pools  # noqa: F401 - autouse fixture


def test_an_unpicklable_job_renders_in_thread_without_a_pool(pools):
    before = _count("scan.chart_worker.pickle")
    handle = chart_worker.submit(_job(lambda path: path))
    assert isinstance(handle, chart_worker.InlineHandle) and pools == []
    assert handle.result().chart_path == "/c/AAPL.png"
    assert _count("scan.chart_worker.pickle") == before + 1 and chart_worker._failures == 1


def test_a_refused_submit_renders_in_thread(pools):
    chart_worker.submit(_job()).result()
    pools[0].dead = True
    before = _count("scan.chart_worker.submit")
    handle = chart_worker.submit(_job(ticker="MSFT"))
    assert isinstance(handle, chart_worker.InlineHandle)
    assert handle.result().chart_path == "/c/MSFT.png"
    assert _count("scan.chart_worker.submit") == before + 1 and chart_worker._failures == 1


def test_three_failures_cut_the_scan_over_and_begin_scan_resets(pools):
    for _ in range(chart_worker.MAX_FAILURES_PER_SCAN):
        chart_worker.submit(_job(lambda path: path))
    assert not chart_worker.enabled()
    assert isinstance(chart_worker.submit(_job()), chart_worker.InlineHandle)
    chart_worker.begin_scan()
    assert chart_worker.enabled()
    assert isinstance(chart_worker.submit(_job()), chart_worker.RenderHandle)


def test_warm_up_submits_a_no_op_only_when_on(pools, monkeypatch):
    chart_worker.begin_scan(warm=True)
    assert len(pools) == 1 and len(pools[0].futures) == 1
    assert pools[0].futures[0].result(timeout=2)[0] is None
    monkeypatch.setattr(chart_worker, "_pool", None)
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    chart_worker.begin_scan(warm=True)
    assert len(pools) == 1


def test_a_job_after_warm_up_counts_its_queue_from_the_no_op(pools):
    chart_worker.warm_up()
    out = chart_worker.submit(_job()).result()
    assert out.chart_path == "/c/AAPL.png" and out.stages["render_queue_s"] >= 0.0


def test_shutdown_lets_the_job_finish_and_kill_kills(pools):
    chart_worker.submit(_job()).result()
    chart_worker.shutdown()
    assert pools[0].shutdowns == [(True, False)] and not pools[0]._processes[4242].killed
    assert chart_worker._pool is None
    chart_worker.submit(_job()).result()
    chart_worker.shutdown(kill=True)
    assert pools[1].shutdowns == [(True, True)] and pools[1]._processes[4242].killed
    chart_worker.shutdown()   # nothing left: a no-op


def test_the_first_pool_registers_one_atexit_kill(pools, monkeypatch):
    registered = []
    monkeypatch.setattr(chart_worker, "_atexit_registered", False)
    monkeypatch.setattr(chart_worker.atexit, "register",
                        lambda fn, **kw: registered.append((fn, kw)))
    chart_worker.submit(_job()).result()
    chart_worker.shutdown()
    chart_worker.submit(_job()).result()
    assert registered == [(chart_worker.shutdown, {"kill": True})]


def test_the_pool_is_spawned_with_the_initializer(monkeypatch):
    seen = {}
    monkeypatch.setattr(chart_worker, "ProcessPoolExecutor", lambda **kw: seen.update(kw) or "pool")
    monkeypatch.setattr(chart_worker, "_font_state", lambda: (None, ["DejaVu Sans"]))
    assert chart_worker._spawn_pool() == "pool"   # _new_pool() delegates here; the fixture fakes _new_pool
    assert seen["max_workers"] == 1 and seen["mp_context"].get_start_method() == "spawn"
    assert seen["initializer"] is chart_worker._init_worker
    assert seen["initargs"] == (None, ["DejaVu Sans"])


def test_the_initializer_replays_the_bots_font_setup(monkeypatch):
    monkeypatch.setitem(matplotlib.rcParams, "font.family", ["sans-serif"])
    chart_worker._init_worker(None, ["DejaVu Serif"])
    assert matplotlib.rcParams["font.family"] == ["DejaVu Serif"]
    ttf, family = chart_worker._font_state()
    assert family == ["DejaVu Serif"]
    assert ttf is None or ttf.endswith("Inter-Medium.ttf")
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker_scan.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.chart_worker' has no attribute 'begin_scan'` (and `shutdown`, `warm_up`, `_spawn_pool`, `_init_worker`, `_font_state`, `atexit`). The pickle and refused-submit tests already pass on V273-9's code.

- [ ] **Step 3: Extend `swingbot/core/scanning/chart_worker.py`**

Add `import atexit` and `import os` to the standard-library imports (alphabetical). Add `_atexit_registered = False` below `_failures = 0`.

Replace V273-9's `_new_pool` with:

```python
def _font_state() -> tuple:
    """The bot's chart font set-up, replayed in the worker by `_init_worker`."""
    import matplotlib
    from swingbot.core.charts import chart_style
    ttf = chart_style._INTER_TTF if os.path.exists(chart_style._INTER_TTF) else None
    return ttf, list(matplotlib.rcParams["font.family"])


def _init_worker(ttf: str | None, font_family: list) -> None:
    """Pool initializer: import the chart modules (Agg, styles), then match the bot's font."""
    import matplotlib
    from matplotlib import font_manager
    from swingbot.core.charts import chart_style, decision_chart, decision_panels, trade_chart  # noqa: F401
    if ttf and os.path.exists(ttf):
        font_manager.fontManager.addfont(ttf)
    matplotlib.rcParams["font.family"] = font_family


def _spawn_pool() -> ProcessPoolExecutor:
    from . import fetch   # here, so a spawned worker never loads the fetch stack
    return ProcessPoolExecutor(max_workers=1, mp_context=fetch._SPAWN_CTX,
                               initializer=_init_worker, initargs=_font_state())


def _new_pool() -> ProcessPoolExecutor:
    """The pool factory (tests replace it with an in-process fake)."""
    return _spawn_pool()
```

Replace V273-9's `_ensure_pool` with:

```python
def _ensure_pool():
    global _pool, _atexit_registered
    if _pool is None:
        _pool = _new_pool()
        if not _atexit_registered:
            atexit.register(shutdown, kill=True)   # never outlive the bot
            _atexit_registered = True
    return _pool
```

Append at the end of the module:

```python
def _noop() -> None:
    return None


def warm_up() -> None:
    """Start the worker and its chart imports now, so the first alert never pays for them."""
    if enabled():
        submit(ChartJob(_noop, (), {}, "warm-up", None))


def begin_scan(*, warm: bool = False) -> None:
    """A fresh failure count for this scan; `warm=True` also warms the worker."""
    global _failures
    with _lock:
        _failures = 0
    if warm:
        warm_up()


def shutdown(*, kill: bool = False) -> None:
    """Stop the worker: after the in-flight and queued jobs, or at once with kill=True."""
    with _lock:
        generation = _generation
    _drop(generation, kill=kill)
```

The warm-up handle becomes `_tail`. Nobody calls its `.result()`, but the next job's `_started()` waits on its future, so the spawn and import time lands in that job's `render_queue_s` and never in its timeout.

In `tests/scanning/test_chart_worker.py`, add `"_atexit_registered": True` to the `pools` fixture's `chart_worker` dict. That stops the fake pools from registering an `atexit` hook:

```python
    for name, value in {"_pool": None, "_generation": 0, "_tail": None, "_failures": 0,
                        "_atexit_registered": True, "_new_pool": FakePool}.items():
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker_scan.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker.py`
Expected: PASS (9 + 9 tests).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/chart_worker.py tests/scanning/test_chart_worker.py tests/scanning/test_chart_worker_scan.py
git commit -m "feat(v273): chart worker initializer, warm-up, per-scan cut-over and shutdown (V273-9b)"
```

### Task V273-10: Worker lifecycle: render switch, warm-up, SIGHUP/SIGTERM, RSS

**Model:** sonnet — wiring at known sites (one call swap, one scan-start call, two signal hooks), each pinned by a direct or source-order test.

**Files:**
- Modify: `swingbot/core/scanning/chart_worker.py` (`on_reload`, `worker_rss_mb`, `_PROC`)
- Modify: `swingbot/core/scanning/scan_run.py` (`_render_alert_chart`: `run_inline` → `render`; `_sync_run_scan` :1949-1952 and :2322; new `_render_extras` above `_sync_run_scan`)
- Modify: `swingbot/core/scanning/scan_events.py` (`emit_scan_finished` :107-115)
- Modify: `swingbot/bot_core.py` (`install_reload_signal_handler` :322-343; new `_handle_term_signal`, `_install_chart_worker_hooks`)
- Modify: `bot.py` (:69-73)
- Modify: `tests/scanning/test_scan_events.py:163` (its source check names the old `emit_scan_finished(scan_stats)` call)
- Test: `tests/scanning/test_chart_worker_lifecycle.py` (new; `scanning` suite via `test_c*`)

**Interfaces:**
- Consumes: V273-8 `_chart_job`, `RenderOutcome`; V273-9 `render(job)`, `_lock`, `_pool`; V273-9b `begin_scan(*, warm)`, `shutdown(*, kill)`; existing `bot_core.on_config_reload(fn)` (callbacks get `changed = {attr: (old, new)}`), `config.SCAN_WORKERS`.
- Produces (final):
  - `chart_worker.on_reload(changed: dict) -> None` — when `CHART_RENDER_PROCESS` changed and is no longer `"on"`, stops the worker on a daemon thread `chart-worker-stop` (after its in-flight job; the event loop never waits on a render).
  - `chart_worker.worker_rss_mb() -> float | None` — `VmRSS` of the worker from `/proc/<pid>/status`, MB to one decimal; None with no pool or no `/proc` (Windows).
  - `scan_events.emit_scan_finished(scan_stats, *, extra: dict | None = None)` — extras ride as optional fields and never override the five catalogue fields.
  - `scan.finished` extras `scan_workers` (int) and `render_worker_rss_mb` (float | None), read by V273-14.
  - `scan_run._render_extras() -> dict`.

**Where warm-up fires.** `step_shock` is True only for the scheduled session scan (`_sync_run_scan` docstring). So `chart_worker.begin_scan(warm=step_shock)` runs right after `md_loop.begin_scan()`. Every scan gets a fresh failure count, and only the session scan warms a worker, and only when the switch is on. `!check` and the admin scan never start a worker just to warm it. They still render through it when the switch is on, since `CHART_RENDER_PROCESS` is read per render call.

**SIGTERM (Handoff 8).** discord.py installs no SIGTERM handler, so today the default action kills the bot. The new handler kills the worker, then removes itself, restores `SIG_DFL` and re-sends SIGTERM to the bot's own pid. Stop behaviour stays as it was. It uses `try/finally` and no `except Exception`, so the ratchet's repo-wide `BASELINE` is unchanged and the re-send happens even if the shutdown raises. `bot.py` also shuts the worker down after `bot.run` returns, and V273-9b's `atexit` hook covers any other exit. `admin` and `refresher` never call `install_reload_signal_handler`, so they never import the worker.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_chart_worker_lifecycle.py`:

```python
"""V273-10: the chart worker's lifecycle -- render switch, warm-up site, SIGHUP/SIGTERM, RSS."""
import inspect
import signal
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot import bot_core
from swingbot.core.infra import event_catalogue
from swingbot.core.scanning import chart_worker, scan_events, scan_run
from tests.scanning.test_chart_job import H, NUMS, _ap, legacy  # noqa: F401 - fixture
from tests.scanning.test_build_alert import make_item

STATS = {"duration_s": 1.0, "tickers": 3, "phases_s": {"fetch": 0.5}, "alerts": 1, "errors": 0}


@pytest.fixture
def emitted(monkeypatch):
    seen = []
    monkeypatch.setattr(scan_events.events, "emit", lambda name, **fields: seen.append((name, fields)))
    return seen


# --- chart_worker ----------------------------------------------------------------

def test_switching_the_render_process_off_stops_the_worker_off_the_loop(monkeypatch):
    stopped, threads = threading.Event(), []
    monkeypatch.setattr(chart_worker, "shutdown",
                        lambda **kw: threads.append(threading.current_thread().name) or stopped.set())
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    chart_worker.on_reload({"CHART_RENDER_PROCESS": ("on", "off")})
    assert stopped.wait(2) and threads == ["chart-worker-stop"]


@pytest.mark.parametrize("changed, now", [({"LOG_LEVEL": ("INFO", "DEBUG")}, "off"),
                                          ({"CHART_RENDER_PROCESS": ("off", "on")}, "on")])
def test_other_reloads_leave_the_worker_alone(monkeypatch, changed, now):
    calls = []
    monkeypatch.setattr(chart_worker, "shutdown", lambda **kw: calls.append(kw))
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", now)
    chart_worker.on_reload(changed)
    assert calls == []


def test_worker_rss_reads_vmrss_from_proc(monkeypatch, tmp_path):
    (tmp_path / "4242").mkdir()
    (tmp_path / "4242" / "status").write_text("Name:\tpython\nVmRSS:\t  204800 kB\n", encoding="ascii")
    monkeypatch.setattr(chart_worker, "_PROC", str(tmp_path))
    monkeypatch.setattr(chart_worker, "_pool", SimpleNamespace(_processes={4242: object()}))
    assert chart_worker.worker_rss_mb() == 200.0


def test_worker_rss_is_none_without_a_worker_or_a_proc_file(monkeypatch, tmp_path):
    monkeypatch.setattr(chart_worker, "_pool", None)
    assert chart_worker.worker_rss_mb() is None
    monkeypatch.setattr(chart_worker, "_PROC", str(tmp_path))
    monkeypatch.setattr(chart_worker, "_pool", SimpleNamespace(_processes={4242: object()}))
    assert chart_worker.worker_rss_mb() is None


# --- scan_events / scan_run --------------------------------------------------------

def test_scan_finished_carries_the_extras_without_overriding_the_row(emitted):
    scan_events.emit_scan_finished(STATS, extra={"scan_workers": 4, "render_worker_rss_mb": 210.5,
                                                 "alerts": 99})
    (name, fields), = emitted
    assert fields["scan_workers"] == 4 and fields["render_worker_rss_mb"] == 210.5
    assert fields["alerts"] == 1
    assert event_catalogue.problem(name, fields) is None


def test_scan_finished_without_extras_is_unchanged(emitted):
    scan_events.emit_scan_finished(STATS)
    assert set(emitted[0][1]) == set(STATS)


def test_render_extras_name_the_pool_size_and_the_worker_rss(monkeypatch):
    monkeypatch.setattr(config, "SCAN_WORKERS", 8)
    monkeypatch.setattr(chart_worker, "worker_rss_mb", lambda: 123.4)
    assert scan_run._render_extras() == {"scan_workers": 8, "render_worker_rss_mb": 123.4}


def test_the_alert_chart_renders_through_the_switch(legacy, monkeypatch):
    jobs = []
    monkeypatch.setattr(chart_worker, "render", lambda job: jobs.append(job) or
                        chart_worker.RenderOutcome("/w/AAPL_t1.png", job.chart_filename, {}))
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/w/AAPL_t1.png", "AAPL_t1.png")
    assert len(jobs) == 1 and isinstance(jobs[0], chart_worker.ChartJob) and legacy == []


def test_every_scan_resets_the_worker_and_the_session_scan_warms_it():
    source = inspect.getsource(scan_run._sync_run_scan)
    md = source.index("md_loop.begin_scan()")
    begin = source.index("chart_worker.begin_scan(warm=step_shock)")
    mark = source.index("scan_events.mark_scan_started()")
    finished = source.index("scan_events.emit_scan_finished(scan_stats, extra=_render_extras())")
    assert md < begin < mark < finished


# --- bot_core / bot.py ------------------------------------------------------------

def test_sigterm_kills_the_worker_then_stops_as_before(monkeypatch):
    calls = []
    monkeypatch.setattr(chart_worker, "shutdown", lambda **kw: calls.append(("shutdown", kw)))
    monkeypatch.setattr(bot_core.signal, "signal", lambda sig, handler: calls.append(("signal", sig, handler)))
    monkeypatch.setattr(bot_core.os, "kill", lambda pid, sig: calls.append(("kill", pid, sig)))
    bot_core._handle_term_signal()
    assert calls == [("shutdown", {"kill": True}), ("signal", signal.SIGTERM, signal.SIG_DFL),
                     ("kill", bot_core.os.getpid(), signal.SIGTERM)]


def test_sigterm_still_stops_the_bot_when_the_shutdown_raises(monkeypatch):
    sent = []

    def broken(**kw):
        raise OSError("no such process")

    monkeypatch.setattr(chart_worker, "shutdown", broken)
    monkeypatch.setattr(bot_core.signal, "signal", lambda sig, handler: None)
    monkeypatch.setattr(bot_core.os, "kill", lambda pid, sig: sent.append(sig))
    with pytest.raises(OSError):
        bot_core._handle_term_signal()
    assert sent == [signal.SIGTERM]


def test_the_hooks_register_the_reload_callback_and_the_sigterm_handler(monkeypatch):
    added = []
    monkeypatch.setattr(bot_core, "_reload_callbacks", [])
    loop = SimpleNamespace(add_signal_handler=lambda sig, fn: added.append((sig, fn)))
    bot_core._install_chart_worker_hooks(loop)
    assert bot_core._reload_callbacks == [chart_worker.on_reload]
    assert added == [(signal.SIGTERM, bot_core._handle_term_signal)]


def test_bot_py_stops_the_worker_after_bot_run():
    text = (Path(__file__).resolve().parents[2] / "bot.py").read_text(encoding="utf-8")
    assert text.index("bot.run(config.TOKEN") < text.index("finally:") \
        < text.index("chart_worker.shutdown(kill=True)")
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker_lifecycle.py`
Expected: FAIL — `AttributeError: ... has no attribute 'on_reload'` / `'_PROC'` / `'_render_extras'` / `'_handle_term_signal'`; `TypeError: emit_scan_finished() got an unexpected keyword argument 'extra'`; `ValueError: substring not found` in the two source checks.

- [ ] **Step 3: `chart_worker.py` — reload hook and RSS**

Append to `swingbot/core/scanning/chart_worker.py`:

```python
_PROC = "/proc"


def on_reload(changed: dict) -> None:
    """SIGHUP: CHART_RENDER_PROCESS turned off stops the worker after its in-flight job.

    On a thread, so the bot's event loop (which runs reload callbacks) never
    waits on a render; renders from now on go in-thread (enabled() is False).
    """
    if "CHART_RENDER_PROCESS" not in changed or config.CHART_RENDER_PROCESS == "on":
        return
    threading.Thread(target=shutdown, name="chart-worker-stop", daemon=True).start()


def _vm_rss_mb(pid: int) -> float | None:
    try:
        with open(os.path.join(_PROC, str(pid), "status"), encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except (OSError, ValueError, IndexError):
        return None
    return None


def worker_rss_mb() -> float | None:
    """The worker's resident memory in MB (VmRSS); None with no worker or no /proc."""
    with _lock:
        pool = _pool
    for pid in list((getattr(pool, "_processes", None) or {}).keys()):
        rss = _vm_rss_mb(pid)
        if rss is not None:
            return rss
    return None
```

- [ ] **Step 4: `scan_events.py` — optional extras**

Replace `emit_scan_finished` (:107-115) with:

```python
def emit_scan_finished(scan_stats, *, extra: dict | None = None) -> None:
    """One `scan.finished` per scan, from the telemetry row's own values.

    v273: `extra` adds optional fields (`scan_workers`, `render_worker_rss_mb`);
    it never overrides the five catalogue fields.
    """
    try:
        fields = {key: scan_stats[key] for key in _SCAN_KEYS}
        fields["phases_s"] = dict(fields["phases_s"])
    except Exception as exc:  # noqa: BLE001 - a malformed row never stops the scan
        swallowed(log, "infra.scan_events.scan_finished", exc, level=logging.WARNING)
        return
    for key, value in (extra or {}).items():
        fields.setdefault(key, value)
    events.emit("scan.finished", **fields)
```

- [ ] **Step 5: `scan_run.py` — the switch, the warm-up site, the extras**

In `_render_alert_chart`, change the one call:

```python
            outcome = chart_worker.render(job)   # v273: in the worker when CHART_RENDER_PROCESS=on
```

Add above `_sync_run_scan`:

```python
def _render_extras() -> dict:
    """v273: `scan.finished` extras -- the scan pool size and the chart worker's RSS, read once."""
    rss = chart_worker.worker_rss_mb()
    if rss is not None:
        log.info("Chart worker RSS: %.1f MB", rss)
    return {"scan_workers": config.SCAN_WORKERS, "render_worker_rss_mb": rss}
```

In `_sync_run_scan`, directly after `md_loop.begin_scan()` (:1951):

```python
    chart_worker.begin_scan(warm=step_shock)   # v273: fresh failure count; the session scan warms the worker
```

and change :2322 to:

```python
        scan_events.emit_scan_finished(scan_stats, extra=_render_extras())   # v261 row; v273 extras
```

In `tests/scanning/test_scan_events.py:163`, change the searched string to match:

```python
    finished = source.index("scan_events.emit_scan_finished(scan_stats, extra=_render_extras())")
```

- [ ] **Step 6: `bot_core.py` and `bot.py` — SIGTERM and stop**

In `swingbot/bot_core.py` add `import os` to the standard-library imports, and add above `install_reload_signal_handler`:

```python
def _handle_term_signal():
    """v273: SIGTERM kills the chart worker, then stops the bot exactly as before.

    discord.py installs no SIGTERM handler, so the default action stopped the
    bot; this restores that action and re-sends the signal. try/finally, not
    except: the bot stops even if the shutdown raised.
    """
    from swingbot.core.scanning import chart_worker
    try:
        chart_worker.shutdown(kill=True)
    finally:
        try:
            asyncio.get_running_loop().remove_signal_handler(signal.SIGTERM)
        except RuntimeError:
            pass   # no running loop (direct call)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTERM)


def _install_chart_worker_hooks(loop) -> None:
    """v273: SIGHUP turning CHART_RENDER_PROCESS off, and SIGTERM, stop the chart worker."""
    from swingbot.core.scanning import chart_worker
    on_config_reload(chart_worker.on_reload)
    loop.add_signal_handler(signal.SIGTERM, _handle_term_signal)
```

In `install_reload_signal_handler`, inside the `try`, directly after `loop.add_signal_handler(signal.SIGHUP, _handle_reload_signal)`:

```python
        _install_chart_worker_hooks(loop)
```

In `bot.py`, replace :69-73 with:

```python
    try:
        bot.run(config.TOKEN, log_handler=None)
    except Exception as exc:
        log.critical("bot.run() failed — bot did not start: %s", exc, exc_info=True)
        raise
    finally:
        from swingbot.core.scanning import chart_worker
        chart_worker.shutdown(kill=True)   # v273: no render process outlives the bot
```

- [ ] **Step 7: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker_lifecycle.py`
Expected: PASS (14 tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_job.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: PASS. `test_chart_job.py::test_render_alert_chart_*` still passes: with the switch off, `render` takes the `InlineHandle` path.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_sync_run_scan` gains no branch).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/scanning/chart_worker.py swingbot/core/scanning/scan_run.py swingbot/core/scanning/scan_events.py \
        swingbot/bot_core.py bot.py tests/scanning/test_scan_events.py tests/scanning/test_chart_worker_lifecycle.py
git commit -m "feat(v273): chart worker switch, session warm-up, SIGHUP/SIGTERM stop, RSS on scan.finished (V273-10)"
```

V273-11 (the real-process parity and lifecycle tests) continues in [part 3b](2026-12-15-v273-simple-first-alerts_3b-chart-worker-parity.md).
