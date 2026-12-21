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
