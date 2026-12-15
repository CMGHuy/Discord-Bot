# v273 part 4 — Scan wiring: the alert finisher and the simple-first order

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff decisions apply.

This part joins the pieces of parts 1 and 3 on the scan side. V273-12 adds the `alert-finisher` thread to `early_post.py`: it waits on a render handle, builds the full alert and calls `EarlySink.fill_full`, so the early-post consumer never waits on a chart. A storage error in the finisher halts the consumer, and `EarlyPoster.finish()` joins the finisher with an `ALERT_FULL_HOLD_S` timeout. V273-13 switches `_build_alert` to the simple-first order when `ALERT_SIMPLE_FIRST=on`: labels, persist, stub, log the trade, `fill_simple`, then submit the render and hand the full part to the finisher. `_analyse` starts the finisher once per scan. With the switch off nothing here runs, and the v263 order stays byte-identical.

---

# Phase 4 — Scan wiring

### Task V273-12: `alert-finisher` thread

**Model:** opus — a second scan thread with a halt flag, a bounded queue, a stop with a deadline and race-sensitive tests.

**Files:**
- Modify: `swingbot/core/scanning/early_post.py` (imports :25-33, module docstring; new `_NO_RENDER_STAGES`, `FullJob`, `_halting`, `_render_outcome`, `AlertFinisher` after `EarlySink`)
- Create: `tests/scanning/test_early_finisher.py` (test file; joins `scanning-early-post` through its `test_early*` glob, no `suites.toml` edit)

**Interfaces:**
- Consumes: V273-3 `EarlySink.fill_full(self, event_id: str, alert: tuple, stages: dict | None = None) -> None` (raises `StoreWriteHalt` on a storage error, re-raises anything else); V273-8 `chart_worker.RenderOutcome(chart_path, chart_filename, stages)` and `chart_worker.STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s")`; V273-9 handles' `.result() -> RenderOutcome` (an `InlineHandle` renders when `.result()` is called and raises what the render raises).
- Produces (final, consumed by V273-12b and V273-13):
  - `early_post.FullJob(event_id: str, ticker: str, render, build)` — frozen dataclass; `render.result() -> RenderOutcome`; `build(chart_path, chart_filename) -> tuple` (the 4-tuple `fill_alert` takes).
  - `early_post.AlertFinisher(sink: EarlySink, *, maxsize: int = 64)` with `start() -> None`, `submit(job: FullJob) -> None` (never raises; drops once halted), `stop(timeout_s: float) -> bool` (True once the thread is gone), attributes `halted: StoreWriteHalt | None` and `filled: int`.

**Design (spec § Full-alert finisher, Handoff 6).** One daemon thread `alert-finisher` drains a `queue.Queue(maxsize=64)`. Per job it calls `job.render.result()`, then `job.build(chart_path, chart_filename)`, times the build as `embed_s`, and calls `sink.fill_full(event_id, alert, stages)`. A render that raises (worker and in-thread fallback both failed) builds the alert with no chart, as `_render_alert_chart` does today, under its own `swallowed` tag. A non-halting raise in the build or the fill leaves that row `full_pending`, so its hold posts the fallback embed. A halting raise sets `halted`, and later jobs are skipped (V273-12b makes the consumer adopt it). `stop(timeout_s)` queues the sentinel after the pending jobs and joins until the deadline. On a timeout the daemon thread is left running, one ERROR is counted under `scan.early_post.finisher_join` (Handoff 6), and it returns False. `early_post` does not import `chart_worker`: a failed render's stage keys are a local tuple that a test pins to `chart_worker.STAGE_KEYS`.
- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_early_finisher.py`:

```python
"""V273-12: the alert-finisher thread and its halt hand-off to the early-post
consumer. No DB, no chart: handles and the sink are fakes; only threads are real."""
import contextvars
import threading
import time
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker, early_post
from swingbot.core.scanning.chart_worker import RenderOutcome
from swingbot.core.scanning.early_post import AlertFinisher, FullJob

PLAN = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL")
STAGES = {"render_queue_s": 0.0, "render_s": 1.5, "render_pickle_s": 0.01}
SCAN_ID = contextvars.ContextVar("finisher_scan_id", default="-")


def _db_error():
    return sa_exc.OperationalError("UPDATE", {}, Exception("db down"))


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


def _until(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


def _within(seconds, fn):
    """Run fn on a helper thread; fail instead of hanging the suite."""
    box = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as exc:                           # noqa: BLE001 -- surfaced below
            box["exc"] = exc
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    assert not t.is_alive(), f"did not return within {seconds}s"
    if "exc" in box:
        raise box["exc"]
    return box.get("value")


class Sink:
    def __init__(self, exc=None):
        self.exc, self.tried, self.full = exc, [], []

    def fill_full(self, event_id, alert, stages=None):
        self.tried.append(event_id)
        if self.exc is not None:
            raise self.exc
        self.full.append((event_id, alert, stages, threading.current_thread().name))


class Done:
    def __init__(self, ticker="AAPL"):
        self.outcome = RenderOutcome(f"/c/{ticker}.png", f"{ticker}_t1.png", dict(STAGES))

    def result(self):
        return self.outcome


class Gate(Done):
    """A render that finishes only once `open` is set."""
    def __init__(self, ticker="AAPL"):
        super().__init__(ticker)
        self.open = threading.Event()

    def result(self):
        assert self.open.wait(10)
        return self.outcome


class Boom:
    def result(self):
        raise RuntimeError("worker and in-thread render both failed")


def _build(path, name):
    return (f"embed:{name}", path, PLAN, "simple")


def _job(event_id="ev-1", render=None, build=_build, ticker="AAPL"):
    return FullJob(event_id, ticker, render or Done(ticker), build)


# --- AlertFinisher ----------------------------------------------------------------

def test_the_finisher_fills_the_full_part_on_its_own_named_thread():
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job())
    assert finisher.stop(5) is True
    ((event_id, alert, stages, thread),) = sink.full
    assert (event_id, alert, thread) == ("ev-1", ("embed:AAPL_t1.png", "/c/AAPL.png", PLAN, "simple"),
                                         "alert-finisher")
    assert {k: stages[k] for k in STAGES} == STAGES and stages["embed_s"] >= 0.0
    assert finisher.filled == 1 and finisher.halted is None


def test_jobs_fill_in_submit_order():
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    for n, ticker in enumerate(["AAPL", "MSFT", "NVDA"]):
        finisher.submit(_job(f"ev-{n}", ticker=ticker))
    assert finisher.stop(5)
    assert [row[0] for row in sink.full] == ["ev-0", "ev-1", "ev-2"] and finisher.filled == 3


def test_the_default_queue_holds_64_jobs():
    assert AlertFinisher(Sink())._queue.maxsize == 64


def test_a_failed_render_fills_the_alert_without_a_chart():
    before = _count("scan.early_post.finisher_render")
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job(render=Boom()))
    assert finisher.stop(5)
    ((_, alert, stages, _),) = sink.full
    assert alert == ("embed:None", None, PLAN, "simple")
    assert all(stages[k] is None for k in chart_worker.STAGE_KEYS)
    assert _count("scan.early_post.finisher_render") == before + 1


def test_the_failed_render_stage_keys_are_the_chart_workers():
    assert early_post._NO_RENDER_STAGES == chart_worker.STAGE_KEYS


def test_a_failing_build_leaves_its_row_pending_and_the_next_job_fills():
    def build(path, name):
        if name == "AAPL_t1.png":
            raise ValueError("embed field too long")
        return _build(path, name)
    before = _count("scan.early_post.finisher")
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job("ev-1", build=build))
    finisher.submit(_job("ev-2", build=build, ticker="MSFT"))
    assert finisher.stop(5)
    assert [row[0] for row in sink.full] == ["ev-2"] and finisher.halted is None
    assert finisher.filled == 1 and _count("scan.early_post.finisher") == before + 1


@pytest.mark.parametrize("make_exc", [_db_error, lambda: StoreWriteHalt("outbox down")])
def test_a_storage_error_halts_the_finisher_and_skips_later_jobs(make_exc):
    exc = make_exc()
    sink = Sink(exc=exc)
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job("ev-1"))
    finisher.submit(_job("ev-2", ticker="MSFT"))
    assert finisher.stop(5)
    assert isinstance(finisher.halted, StoreWriteHalt) and sink.tried == ["ev-1"]
    assert finisher.halted is exc or finisher.halted.__cause__ is exc
    assert finisher.filled == 0


def test_submit_after_a_halt_drops_without_blocking():
    finisher = AlertFinisher(Sink(), maxsize=1)
    finisher.halted = StoreWriteHalt("outbox down")
    _within(2, lambda: [finisher.submit(_job(f"ev-{n}")) for n in range(3)])
    assert finisher._queue.qsize() == 0


def test_stop_without_start_is_true():
    assert AlertFinisher(Sink()).stop(0.1) is True


def test_a_stop_past_its_timeout_returns_false_and_counts_once():
    before = _count("scan.early_post.finisher_join")
    sink, gate = Sink(), Gate()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job(render=gate))
    assert _within(3, lambda: finisher.stop(0.2)) is False
    assert _count("scan.early_post.finisher_join") == before + 1 and sink.full == []
    gate.open.set()
    _until(lambda: not finisher._thread.is_alive())
    assert [row[0] for row in sink.full] == ["ev-1"]          # it still fills, late


def test_the_finisher_carries_the_scan_context():
    token = SCAN_ID.set("scan-42")
    try:
        got = []
        finisher = AlertFinisher(Sink())
        finisher.start()
    finally:
        SCAN_ID.reset(token)
    finisher.submit(_job(build=lambda path, name: got.append(SCAN_ID.get()) or _build(path, name)))
    assert finisher.stop(5) and got == ["scan-42"]


```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_finisher.py`
Expected: FAIL — `ImportError: cannot import name 'AlertFinisher' from 'swingbot.core.scanning.early_post'`.

- [ ] **Step 3: Implement the finisher**

In `swingbot/core/scanning/early_post.py`, the imports become:

```python
import contextvars
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

from swingbot import config
from swingbot.core.db import write_failure
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.scanning import alert_outbox
```

and after `_PUT_POLL_S` add:

```python
# chart_worker.STAGE_KEYS (pinned by a test): the render stages of a failed render.
_NO_RENDER_STAGES = ("render_queue_s", "render_s", "render_pickle_s")
```

Append to the module docstring:

```text
v273 simple-first: `AlertFinisher` is a second thread, `alert-finisher`. The
consumer stores the simple alert, submits the chart render and hands the
finisher a `FullJob`; the finisher waits on the render, builds the full alert
and calls `EarlySink.fill_full`. A halting storage error there halts the
consumer before its next item, and `EarlyPoster.finish` joins the finisher
(timeout ALERT_FULL_HOLD_S) after the consumer and raises that halt.
```

After the `EarlySink` class (end of the file) add:

```python
@dataclass(frozen=True)
class FullJob:
    """One early alert's full part (v273): wait on `render`, `build` the alert
    tuple from its chart, store it on the event's outbox row."""
    event_id: str
    ticker: str
    render: object      # .result() -> chart_worker.RenderOutcome
    build: Callable     # build(chart_path, chart_filename) -> alert tuple


def _halting(exc: BaseException) -> bool:
    return isinstance(exc, write_failure.StoreWriteHalt) or write_failure.halts_issuance(exc)


def _render_outcome(job: FullJob) -> tuple:
    """(chart_path, chart_filename, stages); no chart when the render failed,
    as the in-thread render has always done."""
    try:
        outcome = job.render.result()
    except Exception as exc:
        swallowed(log, "scan.early_post.finisher_render", exc,
                  "Could not generate trade chart for %s: %s -- the full alert posts without it",
                  job.ticker, exc, exc_info=True)
        return None, None, dict.fromkeys(_NO_RENDER_STAGES)
    return outcome.chart_path, outcome.chart_filename, dict(outcome.stages)


class AlertFinisher:
    """The `alert-finisher` thread (v273): every chart wait happens here, so the
    early-post consumer moves to the next ticker as soon as its simple alert is
    stored. A row whose full part never lands posts its fallback embed after
    ALERT_FULL_HOLD_S."""

    def __init__(self, sink: EarlySink, *, maxsize: int = 64):
        self._sink = sink
        self._queue: queue.Queue = queue.Queue(maxsize=maxsize)
        self._thread: threading.Thread | None = None
        self.halted: write_failure.StoreWriteHalt | None = None
        self.filled = 0

    def start(self) -> None:
        if self._thread is not None:
            return
        ctx = contextvars.copy_context()  # the scan thread's context (scan id)
        self._thread = threading.Thread(target=ctx.run, args=(self._drain,),
                                        name="alert-finisher", daemon=True)
        self._thread.start()

    def submit(self, job: FullJob) -> None:
        """Queue one full part (blocks while `maxsize` wait). Never raises: once
        halted, or with the thread gone, the job is dropped and its row posts
        the fallback embed when its hold expires."""
        while self.halted is None:
            try:
                self._queue.put(job, timeout=_PUT_POLL_S)
                return
            except queue.Full:
                if self._dead():
                    break
        log.warning("Alert finisher is %s; %s (%s) posts its fallback embed after the hold",
                    "halted" if self.halted is not None else "not running", job.ticker, job.event_id)

    def _dead(self) -> bool:
        return self._thread is not None and not self._thread.is_alive()

    def _halt(self, exc: BaseException, msg: str) -> None:
        if self.halted is None:
            self.halted = exc if isinstance(exc, write_failure.StoreWriteHalt) else _as_halt(
                exc, f"{msg}: {type(exc).__name__}: {exc}")
            log.error("Alert finisher halted: %s -- rows not yet filled post their fallback "
                      "embed after the hold", self.halted)

    def _drain(self) -> None:
        while True:
            job = self._queue.get()
            if job is _STOP:
                return
            if self.halted is not None:
                continue
            try:
                self._finish_one(job)
            except BaseException as exc:  # noqa: BLE001 -- the finisher must outlive any raise
                self._halt(exc, "alert finisher failed")

    def _finish_one(self, job: FullJob) -> None:
        chart_path, chart_filename, stages = _render_outcome(job)
        try:
            started = time.monotonic()
            alert = job.build(chart_path, chart_filename)
            stages["embed_s"] = round(time.monotonic() - started, 3)
            self._sink.fill_full(job.event_id, alert, stages)
        except Exception as exc:
            if _halting(exc):
                self._halt(exc, f"alert outbox full fill for event {job.event_id} failed")
                return
            swallowed(log, "scan.early_post.finisher", exc,
                      "Full alert for %s (%s) failed; its row posts the fallback embed after the hold",
                      job.ticker, job.event_id, level=logging.ERROR, exc_info=True)
            return
        self.filled += 1
        log.info("early post: full alert filled for %s (%s)", job.ticker, chart_filename)

    def stop(self, timeout_s: float) -> bool:
        """Stop after the queued jobs and wait up to `timeout_s`; True once the
        thread is gone. On a timeout the daemon thread is left to finish (its
        rows fill late or post their fallback) and the scan goes on."""
        if self._thread is None:
            return True
        deadline = time.monotonic() + float(timeout_s)
        if self._send_stop(deadline):
            self._thread.join(max(0.0, deadline - time.monotonic()))
        if not self._thread.is_alive():
            return True
        swallowed(log, "scan.early_post.finisher_join",
                  TimeoutError(f"alert finisher still busy {float(timeout_s):g}s after the consumer"),
                  "Alert finisher did not finish within %ss; unfilled rows post their fallback "
                  "embed after the hold", timeout_s, level=logging.ERROR)
        return False

    def _send_stop(self, deadline: float) -> bool:
        """Queue the sentinel before `deadline`; True when queued or the thread is gone."""
        while self._thread.is_alive():
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            try:
                self._queue.put(_STOP, timeout=min(_PUT_POLL_S, left))
                return True
            except queue.Full:
                continue
        return True
```

`EarlyPoster` and `EarlySink` are not touched in this task. New handlers: `_render_outcome` and `_finish_one` call `swallowed` with the new tags `scan.early_post.finisher_render` and `scan.early_post.finisher`. `stop` uses `scan.early_post.finisher_join` outside any handler. `_drain`'s `except BaseException` is not an `Exception` handler, so the ratchet does not count it (same as the consumer's).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_finisher.py`
Expected: PASS (12 tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_simple_first_outbox.py`
Expected: PASS with no edits.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (three new tags, each used once).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`AlertFinisher._finish_one` 3, `stop` 4, `_send_stop` 4, `submit` 4).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/early_post.py tests/scanning/test_early_finisher.py
git commit -m "feat(v273): alert-finisher thread -- full alerts fill off the early-post consumer (V273-12)"
```

### Task V273-12b: `EarlyPoster` finisher wiring: halt hand-off and join

**Model:** opus — the consumer's halt contract and the scan's join order change; a race here hangs a scan or lets the end pass run before the early alerts are filled.

**Files:**
- Modify: `swingbot/core/scanning/early_post.py` (`EarlyPoster.__init__` :62-69, `start` :71-77, `_drain` :108-118, `finish` :136-142; new `EarlyPoster._adopt_finisher_halt`)
- Modify: `tests/scanning/test_early_finisher.py` (append the wiring tests; two imports)

**Interfaces:**
- Consumes: V273-12 `AlertFinisher` (`start`, `submit`, `stop(timeout_s) -> bool`, `halted`), `FullJob`; V273-1 `config.ALERT_FULL_HOLD_S: int`.
- Produces (final, consumed by V273-13b): `early_post.EarlyPoster(process, *, maxsize=256, finisher: AlertFinisher | None = None)`. `start()` also starts the finisher (first). `finish()` joins the consumer, then the finisher (timeout `config.ALERT_FULL_HOLD_S`), then raises the consumer's or the finisher's halt.

**Design (spec § Full-alert finisher).** The consumer checks the finisher's halt flag before every item and adopts it as its own `halted`. It then drains without processing, exactly as after its own storage error, and `finish()` raises that same `StoreWriteHalt`. The finisher's row stays `full_pending`, so its hold posts the fallback once the database returns. `finish()` stops the finisher after the consumer, because the consumer may submit to it until it stops. So the scan's end pass never starts before the early alerts are filled. A halt the finisher hits during that join is adopted after it and raised. A join timeout is not a halt: `finish()` returns, and the unfilled rows post their fallback after the hold. With no finisher (switch off) nothing changes, and no second thread starts.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_early_finisher.py` add `import swingbot.config as config` after `import sqlalchemy.exc as sa_exc` (with its blank line), and change the `early_post` import line to:

```python
from swingbot.core.scanning.early_post import AlertFinisher, EarlyPoster, FullJob
```

Append to the end of the file:

```python
# --- EarlyPoster wiring -----------------------------------------------------------

def _poster(finisher, seen, renders):
    """A consumer whose `process` hands each ticker's full part to the finisher."""
    def process(per_ticker, analysed_at):
        ticker = per_ticker["ticker"]
        seen.append(ticker)
        finisher.submit(_job(f"ev-{ticker}", render=renders.get(ticker), ticker=ticker))
    return EarlyPoster(process, finisher=finisher)


def test_the_consumer_moves_on_while_a_render_still_waits():
    sink, gate, seen = Sink(), Gate("AAPL"), []
    finisher = AlertFinisher(sink)
    poster = _poster(finisher, seen, {"AAPL": gate})
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    poster.submit({"ticker": "MSFT"}, 2.0)
    _until(lambda: seen == ["AAPL", "MSFT"])
    assert sink.full == []                                    # AAPL's chart still renders
    gate.open.set()
    poster.finish()
    assert [row[0] for row in sink.full] == ["ev-AAPL", "ev-MSFT"]


def test_finish_joins_the_finisher_before_it_returns():
    sink, gate, seen = Sink(), Gate("AAPL"), []
    finisher = AlertFinisher(sink)
    poster = _poster(finisher, seen, {"AAPL": gate})
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    threading.Timer(0.2, gate.open.set).start()
    _within(5, poster.finish)
    assert [row[0] for row in sink.full] == ["ev-AAPL"] and not finisher._thread.is_alive()


def test_a_finisher_halt_makes_the_consumer_drop_the_next_item_and_raise():
    sink, seen = Sink(exc=_db_error()), []
    finisher = AlertFinisher(sink)
    poster = _poster(finisher, seen, {})
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    _until(lambda: finisher.halted is not None)
    poster.submit({"ticker": "MSFT"}, 2.0)
    with pytest.raises(StoreWriteHalt) as info:
        _within(5, poster.finish)
    assert info.value is finisher.halted and seen == ["AAPL"]


def test_a_halt_the_finisher_hits_during_the_join_is_raised_by_finish():
    sink, gate, seen = Sink(exc=_db_error()), Gate("AAPL"), []
    finisher = AlertFinisher(sink)
    poster = _poster(finisher, seen, {"AAPL": gate})
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    _until(lambda: seen == ["AAPL"])
    threading.Timer(0.2, gate.open.set).start()
    with pytest.raises(StoreWriteHalt):
        _within(5, poster.finish)


def test_a_finisher_join_timeout_does_not_hang_or_halt_the_scan(monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 0.2)
    before = _count("scan.early_post.finisher_join")
    sink, gate, seen = Sink(), Gate("AAPL"), []
    finisher = AlertFinisher(sink)
    poster = _poster(finisher, seen, {"AAPL": gate})
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    _within(3, poster.finish)                                 # no raise
    assert _count("scan.early_post.finisher_join") == before + 1
    gate.open.set()
    _until(lambda: not finisher._thread.is_alive())


def test_without_a_finisher_the_poster_starts_none():
    def finishers():
        return sum(t.name == "alert-finisher" for t in threading.enumerate())
    alive = finishers()
    poster = EarlyPoster(lambda pt, at: None)
    poster.start()
    poster.submit({"ticker": "AAPL"}, 1.0)
    assert finishers() == alive
    poster.finish()
    assert poster._finisher is None and poster.processed == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_finisher.py`
Expected: FAIL — `TypeError: EarlyPoster.__init__() got an unexpected keyword argument 'finisher'` in the six new tests; the twelve V273-12 tests still pass.

- [ ] **Step 3: Wire the finisher into `EarlyPoster`**

`EarlyPoster.__init__` becomes:

```python
    def __init__(self, process: Callable[[dict | None, float], None], *, maxsize: int = 256,
                 finisher: "AlertFinisher | None" = None):
        self._process = process
        self._queue: queue.Queue = queue.Queue(maxsize=maxsize)
        self._thread: threading.Thread | None = None
        self._finished = False
        self._finisher = finisher            # v273: None = switch off, no second thread
        self.halted: write_failure.StoreWriteHalt | None = None
        self.fallback: list[dict | None] = []
        self.processed = 0
```

`start` gains the finisher start before the consumer's, so a job the consumer submits always has a running finisher:

```python
    def start(self) -> None:
        if self._thread is not None:
            return
        if self._finisher is not None:
            self._finisher.start()
        ctx = contextvars.copy_context()  # the scan thread's context (scan id, v111)
        self._thread = threading.Thread(target=ctx.run, args=(self._drain,),
                                        name="early-post", daemon=True)
        self._thread.start()
```

`_drain` checks the finisher before every item:

```python
    def _drain(self) -> None:
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            self._adopt_finisher_halt()
            if self.halted is not None:
                continue
            try:
                self._run_one(*item)
            except BaseException as exc:  # noqa: BLE001 -- the consumer must outlive any raise
                self._halt(exc, "early post consumer failed")

    def _adopt_finisher_halt(self) -> None:
        """v273: a halting storage error in the finisher halts the consumer too."""
        finisher = self._finisher
        if self.halted is None and finisher is not None and finisher.halted is not None:
            self.halted = finisher.halted
            log.error("Early post halted by the alert finisher: %s -- draining without processing",
                      self.halted)
```

`finish` joins the finisher after the consumer:

```python
    def finish(self) -> None:
        """Stop the consumer, then the finisher (v273), wait for both, and raise
        a halt if either hit one."""
        if self._thread is not None and not self._finished:
            self._finished = True
            self._stop_consumer()
            if self._finisher is not None:
                self._finisher.stop(float(config.ALERT_FULL_HOLD_S))
        self._adopt_finisher_halt()
        if self.halted is not None:
            raise self.halted
```

`_halt`, `_run_one`, `_stop_consumer` and `EarlySink` are unchanged, and no new `except Exception` handler is added.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_finisher.py`
Expected: PASS (18 tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py`
Expected: PASS with no edits (no finisher is passed, so the consumer runs as before).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`EarlyPoster.finish` 5, `_drain` 5, `_adopt_finisher_halt` 4).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/early_post.py tests/scanning/test_early_finisher.py
git commit -m "feat(v273): EarlyPoster adopts the finisher's halt and joins it after the consumer (V273-12b)"
```

### Task V273-13: Simple-first order in `_build_alert`

**Model:** opus — reorders the integrity-critical alert body across two threads; a wrong order posts before the trade is logged or loses the full alert.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (`_AlertPass` :997-1024; new `_hand_over_simple` after `_hand_over` :1072-1082; `_build_alert` :1523-1541 and its docstring; new helpers between `_render_alert_chart` and `_apply_alert_labels`)
- Create: `tests/scanning/test_build_alert_simple_first.py` (test file; joins `scanning-early-post` through its `test_build_alert*` glob, no `suites.toml` edit)

**Interfaces:**
- Consumes: V273-12 `early_post.FullJob(event_id, ticker, render, build)`, `early_post.AlertFinisher(sink)` with `start/submit/stop`; V273-3 `EarlySink.fill_simple(event_id, simple_embed, plan)`; V273-8 `scan_run._chart_job(item, ap, df, h, nums, trade_id, trendline_fit) -> ChartJob | None`, `chart_worker.RenderOutcome`, `chart_worker.stages()`; V273-9 `chart_worker.submit(job) -> InlineHandle | RenderHandle` (returns at once; with `CHART_RENDER_PROCESS=off` the `InlineHandle` renders only when `.result()` is called, i.e. on the finisher thread); V273-10 `_render_alert_chart` (unchanged here).
- Produces (final):
  - `_AlertPass.finisher: early_post.AlertFinisher | None = None` (set by V273-13b's `_finisher_for`).
  - `scan_run._hand_over_simple(item, ap, simple_embed, event_id: str) -> None`.
  - `scan_run._queue_full_alert(item, ap, job, event_id: str, build) -> None`.
  - `scan_run._full_alert_builder(item, explanation, perf_stats, warning)` returning `build(chart_path, chart_filename) -> tuple` (`(embed, chart_path, item.plan_v2, simple_embed)`).
  - Private: `_simple_first(ap, event_id) -> bool`, `_issue_simple_first(item, ap, chart_args, event_id, build)`, `_safe_chart_job(...)`, `_NoChart`.

**The order (spec § Flow, Integrity order).** The simple-first order applies when `ap.finisher` is set and the item has an outbox row (`event_id`). The consumer then runs: labels, persist, stub, `log_trade`, perf stats and the open-count warning, the intraday annotation, `build_simple_alert`, and `sink.fill_simple`. At that point the row is due now and the ticker counts as posted. Then `chart_worker.submit(job)` and `finisher.submit(FullJob)` run, and the consumer returns without waiting on the chart. The finisher later calls `build(chart_path, chart_filename)`. That builder holds today's `build_embed` + `lane_overlap` + 4-tuple code. The switch-off path calls the same builder inline after the render, in today's order, so its trace stays byte-identical. The intraday annotation mutates `item`, so it runs on the consumer before the simple fill. After that only the finisher reads `item`, and `EarlyPoster.finish()` joins the finisher before `_analyse` returns (V273-12b). A labels hold or suppression returns before `fill_simple`. A `fill_simple` storage halt raises before any render is submitted, and the stub's hold posts the fallback. The end pass never takes this path: `_sync_run_scan` sets `ap.sink = None` before `_end_pass` (:2259), so `event_id` is None there.
- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_build_alert_simple_first.py`:

```python
"""V273-13: the simple-first order (ALERT_SIMPLE_FIRST=on) in `_build_alert`
and the finisher wiring in `_analyse`. The off orders (V263-6 TODAY, V263-7
EARLY) must not move."""
import threading

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker, early_post, scan_run
from swingbot.core.scanning.chart_worker import RenderOutcome
from tests.scanning.test_build_alert import TODAY, alert_env, make_item, make_pass  # noqa: F401
from tests.scanning.test_build_alert_checks import EARLY, SinkFake, _open, seen  # noqa: F401

SIMPLE_FIRST = ["heat", "cluster", "kill", "persist", "stub", "log_trade", "fill_simple",
                "submit", "finisher", "secondary"]


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


class SimpleSink(SinkFake):
    def __init__(self, trace, simple_exc=None):
        super().__init__(trace)
        self.simple_exc, self.simples, self.full = simple_exc, [], []

    def fill_simple(self, event_id, simple_embed, plan):
        self.trace.append("fill_simple")
        if self.simple_exc is not None:
            raise self.simple_exc
        self.simples.append((event_id, simple_embed, plan))

    def fill_full(self, event_id, alert, stages=None):     # the finisher's thread: no trace
        self.full.append((event_id, alert))


class FinisherFake:
    def __init__(self, trace):
        self.trace, self.jobs = trace, []

    def submit(self, job):
        self.trace.append("finisher")
        self.jobs.append(job)


@pytest.fixture
def submits(alert_env, monkeypatch):
    """The real chart_worker.submit with the worker off, recorded in the trace."""
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    real, jobs = chart_worker.submit, []

    def submit(job):
        alert_env.trace.append("submit")
        jobs.append(job)
        return real(job)
    monkeypatch.setattr(chart_worker, "submit", submit)
    return jobs


def _simple_pass(alert_env, **over):
    sink = over.pop("sink", None) or SimpleSink(alert_env.trace)
    finisher = over.pop("finisher", None) or FinisherFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=over.pop("open_trades", _open(3))), sink=sink,
                   finisher=finisher, **over)
    return ap, sink, finisher


# --- _build_alert -----------------------------------------------------------------

def test_the_simple_alert_is_stored_after_the_trade_and_before_the_render(alert_env, seen, submits):
    item = make_item(analysed_at=1000.0)
    ap, sink, finisher = _simple_pass(alert_env)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == SIMPLE_FIRST                     # no chart, no embed on the consumer
    assert sink.simples == [("ev-p-AAPL", "simple", item.plan_v2)] and sink.filled == []
    assert ap.posted == {"AAPL": 72} and ap.alerts == []
    (job,) = finisher.jobs
    assert (job.event_id, job.ticker) == ("ev-p-AAPL", "AAPL")
    assert submits[0].ticker == "AAPL" and submits[0].chart_filename == "AAPL_t1.png"
    assert ("send", None) in ap.funnel.records


def test_the_full_part_renders_and_builds_only_when_the_finisher_runs_it(alert_env, seen, submits):
    item = make_item()
    ap, _sink, finisher = _simple_pass(alert_env)
    scan_run._build_alert(item, ap, None)
    (job,) = finisher.jobs
    outcome = job.render.result()                              # the in-thread render runs now
    assert alert_env.trace[-1] == "chart" and outcome.chart_path == "chart.png"
    assert job.build(outcome.chart_path, outcome.chart_filename) == (
        "embed", "chart.png", item.plan_v2, "simple")
    assert alert_env.trace[-1] == "embed"


def test_the_consumer_returns_before_a_blocking_render_completes(alert_env, seen, monkeypatch):
    gate = threading.Event()

    class Blocking:
        def result(self):
            assert gate.wait(10)
            return RenderOutcome("chart.png", "AAPL_t1.png", chart_worker.stages(render_s=1.0))
    monkeypatch.setattr(chart_worker, "submit", lambda job: Blocking())
    sink = SimpleSink(alert_env.trace)
    finisher = early_post.AlertFinisher(sink)
    finisher.start()
    item = make_item()
    ap, _, _ = _simple_pass(alert_env, sink=sink, finisher=finisher)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert sink.full == [] and "embed" not in alert_env.trace
    gate.set()
    assert finisher.stop(5) is True
    assert sink.full == [("ev-p-AAPL", ("embed", "chart.png", item.plan_v2, "simple"))]


def test_the_switch_off_keeps_the_v263_early_order(alert_env, seen):
    sink = SimpleSink(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), sink=sink)   # finisher None
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert alert_env.trace == EARLY and sink.simples == [] and len(sink.filled) == 1


def test_a_pass_without_an_outbox_row_never_takes_the_simple_path(alert_env):
    finisher = FinisherFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), finisher=finisher)                 # sink None: end pass, !check
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert alert_env.trace == TODAY and finisher.jobs == [] and len(ap.alerts) == 1


def test_a_held_plan_never_reaches_the_simple_fill(alert_env, seen, submits):
    ap, sink, finisher = _simple_pass(alert_env, open_trades=_open(4), reserve_cap_pct=4.5)
    assert scan_run._build_alert(make_item(), ap, None) == "held"
    assert alert_env.trace == ["heat"] and sink.simples == [] and finisher.jobs == []


def test_a_simple_fill_storage_halt_submits_no_render(alert_env, seen, submits):
    sink = SimpleSink(alert_env.trace, simple_exc=StoreWriteHalt("outbox down"))
    ap, _, finisher = _simple_pass(alert_env, sink=sink)
    with pytest.raises(StoreWriteHalt):
        scan_run._build_alert(make_item(), ap, None)
    assert alert_env.trace[-2:] == ["log_trade", "fill_simple"]
    assert submits == [] and finisher.jobs == [] and ap.posted == {}


def test_an_alert_without_a_frame_queues_a_chartless_full_part(alert_env, seen, submits, monkeypatch):
    monkeypatch.setattr(scan_run, "_chart_job", lambda *a: None)
    item = make_item()
    ap, _sink, finisher = _simple_pass(alert_env)
    scan_run._build_alert(item, ap, None)
    (job,) = finisher.jobs
    outcome = job.render.result()
    assert submits == [] and (outcome.chart_path, outcome.chart_filename) == (None, None)
    assert outcome.stages == chart_worker.stages()
    assert job.build(None, None) == ("embed", None, item.plan_v2, "simple")


def test_a_failing_chart_job_is_swallowed_and_the_full_part_still_queues(alert_env, seen, submits,
                                                                        monkeypatch):
    def boom(*a):
        raise ValueError("decision context failed")
    monkeypatch.setattr(scan_run, "_chart_job", boom)
    before = _count("scan.run_scan.chart_job")
    ap, sink, finisher = _simple_pass(alert_env)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert _count("scan.run_scan.chart_job") == before + 1
    assert len(sink.simples) == 1 and len(finisher.jobs) == 1
    assert finisher.jobs[0].render.result().chart_path is None


def test_the_builder_passes_todays_embed_arguments(alert_env, monkeypatch):
    got = []
    monkeypatch.setattr(scan_run, "build_embed", lambda item, *a, **k: got.append((a, k)) or "embed")
    item = make_item()
    build = scan_run._full_alert_builder(item, "why", {"open": 0}, None)
    assert build("/c/a.png", "AAPL_t1.png") == ("embed", "/c/a.png", item.plan_v2, "simple")
    assert got == [(("why", {"open": 0}, None, "AAPL_t1.png"),
                    {"htf_info": None, "layout": config.ALERT_EMBED_LAYOUT})]


```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_simple_first.py`
Expected: FAIL — `TypeError: _AlertPass.__init__() got an unexpected keyword argument 'finisher'` (and `AttributeError` for `_full_alert_builder`).

- [ ] **Step 3: Add the finisher to `_AlertPass`**

In `swingbot/core/scanning/scan_run.py`, `_AlertPass` gains one field directly after `sink`:

```python
    sink: "early_post.EarlySink | None" = None
    # v273 simple-first: the scan's alert finisher (None = ALERT_SIMPLE_FIRST
    # off, or no early order). Set by _analyse; only _build_alert reads it.
    finisher: "early_post.AlertFinisher | None" = None
```

- [ ] **Step 4: The builder, the hand-overs and the simple-first helpers**

After `_hand_over` add:

```python
def _hand_over_simple(item, ap: _AlertPass, simple_embed, event_id: str) -> None:
    """v273: store the simple alert on its outbox row (due at once) and mark the
    ticker posted, so MAX_ALERTS_PER_SCAN and cluster suppression count it from
    here. A storage error halts before any render is submitted; the stub's hold
    posts the fallback embed."""
    result = item.result
    ap.sink.fill_simple(event_id, simple_embed, item.plan_v2)
    ap.posted[result.ticker] = item.conf.score
    log.info("early post (simple first): %s (%s, %s) score=%s",
             result.ticker, result.horizon_key, result.trend, item.conf.score)
```

Directly after `_render_alert_chart` (V273-10's version, unchanged) add:

```python
def _full_alert_builder(item, explanation, perf_stats, warning) -> Callable:
    """The full alert as a function of its chart (v273): `build(chart_path,
    chart_filename)` returns the 4-tuple `_hand_over` and `EarlySink.fill_full`
    take. The switch-off path calls it inline right after the render, as before;
    the simple-first path calls it on the alert-finisher thread, which reads
    `item` only after the consumer is done with it."""
    def build(chart_path, chart_filename) -> tuple:
        embed = build_embed(item, explanation, perf_stats, warning, chart_filename,
                            htf_info=item.htf_info, layout=config.ALERT_EMBED_LAYOUT)
        lane_overlap.append_overlap_field(embed, item.result.ticker)   # v144: display only
        # 4th element: the stripped-down text mirror for
        # DISCORD_CHANNEL_TRADES_SIMPLE_ID. Built here, alongside the embed,
        # because this is the only frame where the full `item` (result, conf,
        # legacy plan AND plan_v2) is in scope -- the alert tuple itself only
        # carries plan_v2. Rendered unconditionally and cheaply (string
        # formatting, no chart); _send_alerts decides whether a simple channel
        # is configured to receive it.
        return (embed, chart_path, item.plan_v2, build_simple_alert(item))
    return build


class _NoChart:
    """The render handle of an alert without a chart (no frame, or no job)."""

    def result(self) -> "chart_worker.RenderOutcome":
        return chart_worker.RenderOutcome(None, None, chart_worker.stages())


def _simple_first(ap: _AlertPass, event_id: str | None) -> bool:
    """v273: the simple-first order -- an early-order outbox row on a scan
    whose finisher runs (ALERT_SIMPLE_FIRST=on, read once in _analyse)."""
    return event_id is not None and ap.finisher is not None


def _safe_chart_job(item, ap: _AlertPass, df, h, nums, trade_id, trendline_fit):
    """`_chart_job`, or None when building it raised (the decision context):
    the full alert then posts without a chart, as the in-thread path does."""
    try:
        return _chart_job(item, ap, df, h, nums, trade_id, trendline_fit)
    except Exception as exc:
        swallowed(log, "scan.run_scan.chart_job", exc,
                  "Could not prepare the trade chart for %s: %s", item.result.ticker, exc,
                  exc_info=True)
        return None


def _queue_full_alert(item, ap: _AlertPass, job, event_id: str, build) -> None:
    """v273: submit the render (returns at once) and hand the full part to the
    alert finisher; the consumer never waits on the chart."""
    handle = _NoChart() if job is None else chart_worker.submit(job)
    ap.finisher.submit(early_post.FullJob(event_id, item.result.ticker, handle, build))


def _issue_simple_first(item, ap: _AlertPass, chart_args: tuple, event_id: str, build) -> None:
    """v273 consumer side, after the trade is logged: annotate, store the simple
    alert, then queue the chart and the full alert. Labels already ran (the
    early order), so nothing between the two posts can withdraw the alert."""
    _intraday_annotation(item)   # mutates item: before the simple alert and the finisher
    _hand_over_simple(item, ap, build_simple_alert(item), event_id)
    _queue_full_alert(item, ap, _safe_chart_job(item, ap, *chart_args), event_id, build)
```

- [ ] **Step 5: `_build_alert` takes the branch**

Replace `_build_alert`'s lines from `perf_stats = ap.trade_log.get_stats(conf.level)` down to `_hand_over(item, ap, alert, event_id)` (:1523-1541, including the 4th-element comment that moved into the builder) with:

```python
    perf_stats = ap.trade_log.get_stats(conf.level)
    warning = _open_count_warning(ap)
    build = _full_alert_builder(item, explanation, perf_stats, warning)
    if _simple_first(ap, event_id):
        # v273: the simple alert is stored now; the chart and the full alert
        # follow on the alert-finisher thread.
        _issue_simple_first(item, ap, (df, h, nums, trade_id, trendline_fit), event_id, build)
    else:
        chart_path, chart_filename = _render_alert_chart(item, ap, df, h, nums, trade_id,
                                                         trendline_fit)
        if not early:
            _apply_alert_labels(item, ap)
        _intraday_annotation(item)
        _hand_over(item, ap, build(chart_path, chart_filename), event_id)
```

The lines after it (`ap.funnel.record_item(item, "send")`, `notify_secondary`, the progress bump, `return "alerted"`) stay as they are. The docstring becomes:

```python
    """One alert-loop item (v263: shared by the end-of-scan pass and the
    early-post consumer; v273: on the simple-first order the chart and the full
    alert are left to the alert finisher). Returns an ALERT_OUTCOMES value."""
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_simple_first.py`
Expected: PASS (10 tests).

The switch-off byte-identical set, with no edits to any of them:

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_job.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_chart_worker_lifecycle.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`scan.run_scan.chart_job` is new and used once).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_build_alert` 8 → 9; every new helper ≤ 2).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_build_alert_simple_first.py
git commit -m "feat(v273): simple-first order -- the simple alert is stored before the chart renders (V273-13)"
```

### Task V273-13b: `_analyse` starts the finisher; sink accounting end to end

**Model:** sonnet — one wiring call at a known site plus a once-per-scan switch read, pinned by a fake poster and one real-thread test.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (`_analyse` :1650; new `_finisher_for` directly above `_analyse`)
- Modify: `tests/scanning/test_build_alert_simple_first.py` (append four tests; one import)

**Interfaces:**
- Consumes: V273-12b `early_post.EarlyPoster(process, *, maxsize=256, finisher=None)` (starts and joins the finisher); V273-12 `early_post.AlertFinisher(sink)`; V273-13 `_AlertPass.finisher`, the simple-first `_build_alert`; V273-3 `EarlySink.fill_simple` / `fill_full` slot accounting; V273-1 `config.ALERT_SIMPLE_FIRST`.
- Produces: `scan_run._finisher_for(ectx) -> early_post.AlertFinisher | None` (private; nothing later consumes it).

**Design.** `_finisher_for` reads `ALERT_SIMPLE_FIRST` once per scan, when `_analyse` builds the poster, and only on the early path (`ectx` not None). With early post off the switch does nothing, as V273-1's warning says. When on, it builds one `AlertFinisher` on the scan's `EarlySink`, arms `ap.finisher` with it, and hands it to `EarlyPoster`, which starts it with the consumer and joins it in `finish()` inside `_analyse`'s existing `try/finally`. The end-to-end test runs the real `EarlySink` and `AlertFinisher` (outbox calls monkeypatched). It pins Handoff 9: the alert is counted from the simple fill, and once the finisher has joined, `sink.posted` holds the full tuple in that slot.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_build_alert_simple_first.py` add `from types import SimpleNamespace` after `import threading`, and append to the end of the file:

```python
def test_the_sink_counts_the_alert_from_the_simple_fill_and_keeps_the_full_one(alert_env, seen,
                                                                               monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    calls = []
    outbox = early_post.alert_outbox
    monkeypatch.setattr(outbox, "stub_alert",
                        lambda plan, analysed_at, channel_id: calls.append("stub") or f"ev-{plan.plan_id}")
    monkeypatch.setattr(outbox, "fill_simple", lambda event_id, simple: calls.append("simple") or True)
    monkeypatch.setattr(outbox, "fill_full",
                        lambda event_id, alert, stages=None: calls.append("full") or True)
    sink = early_post.EarlySink("42", wake=None)
    finisher = early_post.AlertFinisher(sink)
    finisher.start()
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=_open(3)), sink=sink, finisher=finisher)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert finisher.stop(5) is True and finisher.filled == 1
    assert calls == ["stub", "simple", "full"]
    assert sink.posted == [("embed", "chart.png", item.plan_v2, "simple")]


# --- _analyse ---------------------------------------------------------------------

class PosterFake:
    def __init__(self):
        self.fallback = []

    def start(self):
        pass

    def submit(self, per_ticker, analysed_at):
        pass

    def finish(self):
        pass


@pytest.fixture
def analyse_env(monkeypatch):
    made = []
    monkeypatch.setattr(early_post, "EarlyPoster", lambda process, **kw: made.append(kw) or PosterFake())
    monkeypatch.setattr(scan_run.fetch, "map_tickers", lambda fn, tickers: [fn(t) for t in tickers])
    monkeypatch.setattr(scan_run, "_scan_ticker", lambda *a: None)
    return made


@pytest.mark.parametrize("switch", ["on", "off"])
def test_analyse_builds_a_finisher_only_with_the_switch_on(analyse_env, monkeypatch, switch):
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", switch)
    sink = early_post.EarlySink("42", wake=None)
    ap = make_pass(None, sink=sink)
    ectx = SimpleNamespace(ap=ap, sink=sink, stale=[], merged=[], held=[], end_items=[])
    assert scan_run._analyse(["AAPL"], {}, {}, None, ectx) == []
    (kw,) = analyse_env
    if switch == "on":
        assert isinstance(kw["finisher"], early_post.AlertFinisher) and ap.finisher is kw["finisher"]
        assert kw["finisher"]._sink is sink
    else:
        assert kw["finisher"] is None and ap.finisher is None


def test_the_end_of_scan_path_never_builds_a_finisher(analyse_env, monkeypatch):
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", "on")
    assert scan_run._analyse(["AAPL"], {}, {}, None, None) == [None]
    assert analyse_env == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_simple_first.py`
Expected: FAIL — both cases of `test_analyse_builds_a_finisher_only_with_the_switch_on` with `KeyError: 'finisher'` (`_analyse` passes no `finisher=` yet). The end-to-end test and the end-of-scan test already pass on V273-12b + V273-13; they pin the contract this task must keep.

- [ ] **Step 3: `_analyse` builds the finisher once per scan**

Above `_analyse` add:

```python
def _finisher_for(ectx: _EarlyCtx) -> "early_post.AlertFinisher | None":
    """v273: the scan's alert finisher when ALERT_SIMPLE_FIRST is on (read here,
    once per scan); None keeps the render and the fill inline, as before."""
    if config.ALERT_SIMPLE_FIRST != "on":
        return None
    finisher = early_post.AlertFinisher(ectx.sink)
    ectx.ap.finisher = finisher
    return finisher
```

and in `_analyse` the poster line becomes:

```python
    poster = early_post.EarlyPoster(functools.partial(_early_process, ectx=ectx),
                                    finisher=_finisher_for(ectx))
```

`poster.start()` starts the finisher and `poster.finish()` joins it (V273-12), both already in `_analyse`'s `try/finally`. The early-post log line after it counts `len(ectx.sink.posted)`, which includes the simple fills (V273-3's slot list).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_simple_first.py`
Expected: PASS (14 tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py`
Expected: PASS with no edits (`ALERT_SIMPLE_FIRST` defaults to `off`, so `finisher=None`).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_finisher_for` 2; `_analyse` unchanged).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_build_alert_simple_first.py
git commit -m "feat(v273): _analyse starts the alert finisher when ALERT_SIMPLE_FIRST is on (V273-13b)"
```
