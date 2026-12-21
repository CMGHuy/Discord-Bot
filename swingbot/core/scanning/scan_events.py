"""v261 scan events: `quotes.summary`, `scan.finished` and the scan-start clock.

Sources rule: the key "none" counts tickers with no price (`missing`); every other
key, known or not, is a priced source and goes into `by_source` as it is. That
holds v260's `cache` and `stale` keys (priced, not missing) with no code change.
Ages are `null` until spec 3 passes per-quote ages through.
"""
import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping, Sequence

from swingbot.core.infra import events
from swingbot.core.infra.percentiles import percentile
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

MISSING_KEY = "none"
_SCAN_KEYS = ("duration_s", "tickers", "phases_s", "alerts", "errors")
_started_at: float | None = None

#: v263: plan_id -> wall-clock time its frame was analysed; newest last. In memory
#: only, so a restart empties it (the outbox payload carries the stamp).
_ANALYSED_MAX = 500
_analysed: OrderedDict = OrderedDict()
_analysed_lock = threading.Lock()


def mark_scan_started(now: float | None = None) -> None:
    global _started_at
    _started_at = time.time() if now is None else float(now)


def seconds_since_scan_start(now: float | None = None) -> float | None:
    if _started_at is None:
        return None
    return round(max(0.0, (time.time() if now is None else now) - _started_at), 3)


def note_analysed(plan_id: str, at: float) -> None:
    """Remember when `plan_id`'s frame was analysed (`time.time()`). Thread-safe,
    bounded to the newest `_ANALYSED_MAX` ids."""
    if not plan_id or at is None:
        return
    with _analysed_lock:
        _analysed[plan_id] = float(at)
        _analysed.move_to_end(plan_id)
        while len(_analysed) > _ANALYSED_MAX:
            _analysed.popitem(last=False)


def analysed_at(plan_id: str) -> float | None:
    """The stamp noted for `plan_id`, or None. The read does not consume it: a
    retried send must find it again."""
    if not plan_id:
        return None
    with _analysed_lock:
        return _analysed.get(plan_id)


def _count(value) -> int | None:
    try:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            return int(float(value))
    except ValueError:
        return None
    return None


def quotes_summary(sources: Mapping[str, int], ages_s: Sequence[float] = ()) -> dict:
    by_source: dict[str, int] = {}
    missing = 0
    for key, value in sources.items():
        n = _count(value)
        if n is None:
            continue
        if key == MISSING_KEY:
            missing += n
        else:
            by_source[key] = n
    finite = [float(a) for a in ages_s
              if isinstance(a, (int, float)) and math.isfinite(a)]
    return {"by_source": by_source,
            "age_s_p50": percentile(finite, 50),
            "age_s_p95": percentile(finite, 95),
            "age_s_max": round(max(finite), 3) if finite else None,
            "missing": missing}


def emit_quotes_summary(sources, ages_s=()) -> None:
    """One `quotes.summary` per scan."""
    try:
        summary = quotes_summary(sources, ages_s)
    except Exception as exc:  # noqa: BLE001 - a malformed value never stops the scan
        swallowed(log, "infra.scan_events.quotes_summary", exc, level=logging.WARNING)
        return
    events.emit("quotes.summary", **summary)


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
