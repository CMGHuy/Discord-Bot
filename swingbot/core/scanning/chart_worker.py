"""v273: the alert chart render as a job, run in this thread or in a spawned process.

`ChartJob` is the render call as data: the chart function and exactly the
arguments the in-thread call gets. The bot builds every argument itself (`df`
exactly as the alert uses it, the decision context already built), so a job
never carries the scan's `fresh_data` or `spy_df`. `run_inline` is the render
the bot has always done, in the calling thread.

Stage timings (`RenderOutcome.stages`) are `time.monotonic()` differences in
one process; they reach `alert.posted` as `render_queue_s`, `render_s` and
`render_pickle_s` (spec v273, Telemetry).

v273 (CHART_RENDER_PROCESS=on): `submit` sends the job to one persistent
spawn-context process (fetch._SPAWN_CTX; never fork, E47), started lazily by
the first render. The bot waits CHART_RENDER_TIMEOUT_S from the job's start,
kills and drops the pool on a timeout, and renders that job in-thread once.
Three worker failures in one scan (a broken pool, a timeout, a refused
submit or an unpicklable job) send the rest of the scan in-thread; a chart
that raises inside the worker is re-rendered in-thread once, uncounted.
"""
from __future__ import annotations

import logging
import multiprocessing
import os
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


_render_lock = threading.Lock()   # one in-thread render at a time: pyplot is not thread-safe


def run_inline(job: ChartJob, *, queue_s: float | None = None,
               pickle_s: float | None = None) -> RenderOutcome:
    """Render in this thread, as the bot always has. Raises what the render raises.

    `queue_s` and `pickle_s` are passed by the worker's in-thread fallback
    (V273-9) so a fallback still reports the time the worker path spent.
    In-thread renders take turns (the alert finisher's fallback and the end
    pass may render at once); `render_s` starts once this one's turn comes.
    """
    with _render_lock:
        started = time.monotonic()
        path = job.fn(*job.args, **job.kwargs)
    return RenderOutcome(path, job.chart_filename,
                         stages(queue_s=queue_s, render_s=time.monotonic() - started,
                                pickle_s=pickle_s))


MAX_FAILURES_PER_SCAN = 3

_lock = threading.Lock()
_pool = None                 # the one ProcessPoolExecutor; created by the first submit()
_generation = 0              # bumped whenever the pool is killed or shut down
_tail = None                 # the last RenderHandle submitted to the current pool
_retired: dict = {}          # generation -> its pool while that pool's shutdown runs
_failures = 0                # worker failures in this scan (begin_scan resets)
_atexit_registered = False


def enabled() -> bool:
    """True when renders go to the worker: switch on, fewer than 3 failures this scan."""
    return config.CHART_RENDER_PROCESS == "on" and _failures < MAX_FAILURES_PER_SCAN


def _timeout_s() -> float:
    return float(config.CHART_RENDER_TIMEOUT_S)


def _queue_cap_s() -> float:
    """How long a job may wait behind the one before it: the hold less its own
    wait and one in-thread fallback, so a job queued behind a hung render
    falls back while its full part can still land inside the hold."""
    return max(0.0, float(config.ALERT_FULL_HOLD_S) - 2.0 * _timeout_s())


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


def _kill(pool) -> None:
    for proc in list((getattr(pool, "_processes", None) or {}).values()):
        proc.kill()


def _retire(generation: int):
    """Take the pool of `generation` out of service (it stays in `_retired`
    until its shutdown returns); None when it is not the current pool."""
    global _pool, _generation, _tail
    with _lock:
        if generation != _generation or _pool is None:
            return None
        pool, _pool, _tail = _pool, None, None
        _retired[generation] = pool
        _generation += 1
    return pool


def _drop(generation: int, *, kill: bool) -> bool:
    """Retire the pool of `generation`; False when it is already retired.

    A kill for a generation already retired but still shutting down (a SIGHUP
    stop waiting on a hung render) kills that pool, so the stop returns."""
    pool = _retire(generation)
    if pool is None:
        with _lock:
            retired = _retired.get(generation)
        if kill and retired is not None:
            _kill(retired)
        return False
    if kill:
        _kill(pool)
    # wait=True joins the manager thread (fetch._run_bounded, v56); after a
    # kill the process is already dead, so this never waits on a hung render.
    try:
        pool.shutdown(wait=True, cancel_futures=kill)
    finally:
        with _lock:
            _retired.pop(generation, None)
    return True


def _ensure_pool():
    global _pool, _atexit_registered
    if _pool is None:
        _pool = _new_pool()
        if not _atexit_registered:
            # Never outlive the bot, and never hang its exit on a hung render:
            # threading's exit hooks run newest first, before atexit, so this
            # kill runs before concurrent.futures' _python_exit joins the
            # pool's manager thread (which waits on the in-flight job).
            threading._register_atexit(shutdown, kill=True)
            _atexit_registered = True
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
        """max(submit, previous job's finish); None when still queued past _queue_cap_s()."""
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
            return self._timed_out(time.monotonic(), "queued past its share of the hold")
        left = started + _timeout_s() - time.monotonic()
        done, _ = _futures_wait([self.future], timeout=max(0.0, left))
        if not done:
            return self._timed_out(started, f"no result {_timeout_s():g}s after its start")
        try:
            path, counts, render_s = self.future.result()
        except Exception as exc:  # noqa: BLE001 - a crashed worker or a chart error renders in-thread
            swallowed(log, "scan.chart_worker.result", exc,
                      "%s: chart worker failed (%s) -- rendering in-thread", self.job.ticker, exc)
            return self._raised(started, exc)
        swallowed_mod.merge(counts)
        return RenderOutcome(path, self.job.chart_filename,
                             stages(queue_s=started - self.submitted, render_s=render_s,
                                    pickle_s=self.pickle_s))

    def _raised(self, started: float, exc: Exception) -> RenderOutcome:
        """A broken pool is a worker failure (kill, count); anything else is the
        chart's own error, rendered in-thread once and never counted -- a
        deterministic chart bug must not switch the scan off the worker."""
        if isinstance(exc, BrokenProcessPool):
            return self._failed(started, kill=True)
        return run_inline(self.job, queue_s=started - self.submitted, pickle_s=self.pickle_s)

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
