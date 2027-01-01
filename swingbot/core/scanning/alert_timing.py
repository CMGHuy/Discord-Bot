"""v273: where an early alert's time goes, as one log line.

The stages, in order, each the seconds since the one before: `picked` (the
early-post consumer took the ticker up, so it includes its queue wait and
merge), `quoted` (the pre-post quote fetch), `requoted` (the rebuild at that
price), `gated` (labels and the issue gate), `fitted` (the frame, explanation
and trendline fit), `planned` (plan write, outbox stub), `logged`
(the paper trade), `queued` (the alert stored for delivery; with
ALERT_SIMPLE_FIRST off this includes the chart render). The clock starts at
`analysed_at`. Telemetry only: nothing reads the stamps back.
"""
import logging
import time

log = logging.getLogger(__name__)

STAGES = ("picked", "quoted", "requoted", "gated", "fitted", "planned", "logged")


def stamp(item, stage: str) -> None:
    """Note on the item that `stage` just finished."""
    marks = getattr(item, "timing", None)
    if marks is None:
        marks = item.timing = {}
    marks[stage] = time.time()


def summary(item, queued_at: float) -> str | None:
    """"picked=1.0s ... total=27.0s", or None with nothing to measure from.
    A stage without a stamp folds into the next one."""
    marks = getattr(item, "timing", None) or {}
    points = [("analysed", getattr(item, "analysed_at", None))]
    points += [(stage, marks.get(stage)) for stage in STAGES]
    points.append(("queued", queued_at))
    seen = [(name, at) for name, at in points if at is not None]
    if len(seen) < 2:
        return None
    parts = [f"{name}={at - before:.1f}s" for (_, before), (name, at) in zip(seen, seen[1:])]
    return " ".join([*parts, f"total={seen[-1][1] - seen[0][1]:.1f}s"])


def log_queued(item) -> None:
    """Log the item's stage line, as its alert is stored for delivery."""
    line = summary(item, time.time())
    if line is not None:
        log.info("early timing %s: %s", item.result.ticker, line)
