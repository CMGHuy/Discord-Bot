"""Early alert posting during the scan (v263 spec, Part A "one consumer thread").

The scan's analyse pool calls only `EarlyPoster.submit`, so pool threads
analyse and enqueue, and every heat check and store write happens on the one
`early-post` consumer thread: there is exactly one issuance writer, as in the
end-of-scan loop it replaces.

Halt rule: a `process` exception that `write_failure.halts_issuance` accepts
becomes `halted` (a `StoreWriteHalt`); the consumer then discards every later
item but keeps draining, so a producer blocked in `put` is always released,
and `finish` raises the halt on the scan thread as the end-of-scan loop does.

Fallback contract with scan_run's `_early_process`: any other exception from
`process` puts that `per_ticker` in `fallback`, for the end pass to re-merge.
`EarlyPoster` cannot tell where inside `process` the raise happened, so
`_early_process` catches its own exceptions after the merge step and routes
those items to the end pass itself; only a raise before or during the merge
may reach here.

`EarlySink` is the `_build_alert` sink: it stubs the alert in the outbox
before the trade is logged and fills it once the embed exists.

v273 simple-first: `AlertFinisher` is a second thread, `alert-finisher`. The
consumer stores the simple alert, submits the chart render and hands the
finisher a `FullJob`; the finisher waits on the render, builds the full alert
and calls `EarlySink.fill_full`. A halting storage error there halts the
consumer before its next item, and `EarlyPoster.finish` joins the finisher
(timeout ALERT_FULL_HOLD_S) after the consumer and raises that halt. A halt
the finisher hits after that join timed out stays on `AlertFinisher.halted`;
scan_run's end pass raises it before its next build. Every in-thread chart
render takes chart_worker's render lock, so a finisher still rendering never
draws at the same time as the end pass.
"""
from __future__ import annotations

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

log = logging.getLogger(__name__)

_STOP = object()
_PUT_POLL_S = 0.2  # how often a blocked put re-checks for a halt or a dead consumer
# chart_worker.STAGE_KEYS (pinned by a test): the render stages of a failed render.
_NO_RENDER_STAGES = ("render_queue_s", "render_s", "render_pickle_s")


def _ticker_of(per_ticker) -> str:
    """The ticker for a log line; the scan's per_ticker dict usually has no
    "ticker" key, so fall back to the first item's result."""
    if not isinstance(per_ticker, dict):
        return "?"
    if per_ticker.get("ticker"):
        return per_ticker["ticker"]
    items = per_ticker.get("items") or []
    result = getattr(items[0], "result", None) if items else None
    return getattr(result, "ticker", None) or "?"


def _as_halt(exc: BaseException, msg: str, *, alerts=None) -> write_failure.StoreWriteHalt:
    halt = write_failure.StoreWriteHalt(msg[:300], alerts=alerts)
    halt.__cause__ = exc
    return halt


class EarlyPoster:
    """One consumer thread draining a bounded queue of analysed tickers."""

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

    def start(self) -> None:
        if self._thread is not None:
            return
        if self._finisher is not None:
            self._finisher.start()
        ctx = contextvars.copy_context()  # the scan thread's context (scan id, v111)
        self._thread = threading.Thread(target=ctx.run, args=(self._drain,),
                                        name="early-post", daemon=True)
        self._thread.start()

    def submit(self, per_ticker: dict | None, analysed_at: float) -> None:
        """Enqueue one ticker; drops once halted. Never raises a halt into the pool."""
        if self.halted is not None:
            return
        self._put((per_ticker, analysed_at))

    def _consumer_dead(self) -> bool:
        return self._thread is not None and not self._thread.is_alive()

    def _put(self, item) -> None:
        """Blocking put that gives up once halted or once the consumer is gone,
        so a dead consumer can never hang the scan."""
        while True:
            try:
                self._queue.put(item, timeout=_PUT_POLL_S)
                return
            except queue.Full:
                if self.halted is not None:
                    return
                if self._consumer_dead():
                    self._halt(RuntimeError("early-post consumer thread is not alive"),
                               "early post consumer died")
                    return

    def _halt(self, exc: BaseException, msg: str) -> None:
        if self.halted is None:
            self.halted = _as_halt(exc, f"{msg}: {type(exc).__name__}: {exc}")
            log.error("Early post halted: %s -- draining without processing", self.halted)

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

    def _run_one(self, per_ticker, analysed_at) -> None:
        try:
            self._process(per_ticker, analysed_at)
        except Exception as exc:
            if write_failure.halts_issuance(exc):
                self.halted = exc if isinstance(exc, write_failure.StoreWriteHalt) else _as_halt(
                    exc, f"early post store write failed: {type(exc).__name__}: {exc}")
                log.error("Early post halted: %s -- draining without processing", self.halted)
                return
            swallowed(log, "scan.early_post.process", exc,
                      "Early post failed for %s; it falls back to the end pass",
                      _ticker_of(per_ticker), level=logging.ERROR, exc_info=True)
            self.fallback.append(per_ticker)
            return
        self.processed += 1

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

    def _stop_consumer(self) -> None:
        """Send the sentinel and join; a consumer already gone is a halt, never a hang."""
        while self._thread.is_alive():
            try:
                self._queue.put(_STOP, timeout=_PUT_POLL_S)
                break
            except queue.Full:
                continue
        self._thread.join()
        if self._consumer_died_early():
            self._halt(RuntimeError("early-post consumer thread exited before the stop"),
                       "early post consumer died")

    def _consumer_died_early(self) -> bool:
        """True when items were left unread: the thread exited without reaching _STOP."""
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return False
            if item is not _STOP:
                return True


class EarlySink:
    """`_build_alert`'s sink: the outbox writes (v263 two-phase, v273 simple-first) plus the delivery wake."""

    def __init__(self, channel_id, wake: Callable[[], None] | None):
        self.channel_id = channel_id
        self.wake = wake
        self.posted: list[tuple] = []
        self._slots: dict[str, int] = {}     # v273: event id -> its index in `posted`
        self._lock = threading.Lock()        # fill_full runs on the alert-finisher thread

    def stub(self, plan, analysed_at: float | None) -> str:
        """Queue the held alert; called before the trade is logged."""
        try:
            return alert_outbox.stub_alert(plan, analysed_at=analysed_at,
                                           channel_id=self.channel_id)
        except Exception as exc:
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox stub for plan {plan.plan_id} failed") from exc
            raise

    def fill(self, event_id: str, alert: tuple) -> None:
        """Store the rendered alert on its stub and wake the delivery side.

        A storage error halts with no alerts: the trade is logged and the stub
        posts the plan's fallback embed once the database returns, so carrying
        the alert on the halt would post it twice."""
        try:
            filled = alert_outbox.fill_alert(event_id, alert)
        except Exception as exc:
            self.posted.append(alert)
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox fill for event {event_id} failed",
                               alerts=[]) from exc
            raise
        self.posted.append(alert)
        if not filled:
            log.warning("Alert outbox row %s was already claimed; the plan's fallback embed "
                        "posts instead", event_id)
        self._wake()

    def fill_simple(self, event_id: str, simple_embed, plan) -> None:
        """v273: store the simple embed on its stub and wake the delivery side.

        `posted` gets a chart-less `(None, None, plan, simple_embed)` entry that
        `fill_full` later replaces. Halt contract as `fill`: a storage error halts
        with no alerts (the stub's hold posts the fallback embed); a claimed or
        delivered row only logs."""
        entry = (None, None, plan, simple_embed)
        try:
            filled = alert_outbox.fill_simple(event_id, simple_embed)
        except Exception as exc:
            self._keep(event_id, entry)
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox simple fill for event {event_id} failed",
                               alerts=[]) from exc
            raise
        self._keep(event_id, entry)
        if not filled:
            log.warning("Alert outbox row %s was already claimed or delivered; the simple fill "
                        "is a no-op and the plan's fallback embed posts instead", event_id)
        self._wake()

    def fill_full(self, event_id: str, alert: tuple, stages: dict | None = None) -> None:
        """v273: store the full alert (embed, chart, stage timings) on a row whose
        simple part is stored, and wake the delivery side. Same halt contract."""
        try:
            filled = alert_outbox.fill_full(event_id, alert, stages=stages)
        except Exception as exc:
            self._keep(event_id, alert)
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox full fill for event {event_id} failed",
                               alerts=[]) from exc
            raise
        self._keep(event_id, alert)
        if not filled:
            log.warning("Alert outbox row %s no longer waits for its full part; nothing stored "
                        "(already delivered, or its hold posted the fallback)", event_id)
        self._wake()

    def _keep(self, event_id: str, entry: tuple) -> None:
        """Put `entry` in the event's slot of `posted`, appending on first sight."""
        with self._lock:
            slot = self._slots.get(event_id)
            if slot is None:
                self._slots[event_id] = len(self.posted)
                self.posted.append(entry)
            else:
                self.posted[slot] = entry

    def _wake(self) -> None:
        if self.wake is None:
            return
        try:
            self.wake()
        except Exception as exc:
            swallowed(log, "scan.early_post.wake", exc,
                      "Alert outbox wake failed; the 30 s drain delivers it")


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
