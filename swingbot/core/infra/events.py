"""v261 event line writer.

One ``O_APPEND`` write per line, no lock. Files are named by the New York
date. Weekend (NY) dates write nothing. A write failure is swallowed (one
WARNING an hour), never raised into the caller. The one exception is strict
mode, which only the pytest autouse fixture turns on: an uncatalogued or
incomplete event raises EventCatalogueError. Production writes
"uncatalogued": true instead.
"""
import json
import logging
import math
import os
import re
import threading
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from swingbot.core.infra import event_catalogue, logsetup
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

MAX_LINE_BYTES = 4000
NY = ZoneInfo("America/New_York")
FILE_RE = re.compile(r"^events-(\d{4}-\d{2}-\d{2})\.jsonl$")


class EventCatalogueError(ValueError):
    """Strict mode: the event is not in the catalogue or lacks a required field."""


_STRICT = False
_local = threading.local()
_warned_names: set[str] = set()
_mono = time.monotonic
_last_failure_warn: float | None = None
_FAILURE_WARN_EVERY_S = 3600.0


def set_strict(flag: bool) -> None:
    global _STRICT
    _STRICT = bool(flag)


def strict() -> bool:
    return _STRICT


def _clock() -> datetime:
    return datetime.now(timezone.utc)


def ny_date(ts: datetime) -> date:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(NY).date()


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def file_name(d: date) -> str:
    return f"events-{d.isoformat()}.jsonl"


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)


def _encode(obj) -> bytes:
    return _dumps(obj).encode("utf-8") + b"\n"


def _compact(value) -> str:
    return _dumps(value)


def _clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _fit(head: dict, body: dict) -> bytes:
    body["truncated"] = True
    while True:
        line = _encode({**head, **body})
        over = len(line) - MAX_LINE_BYTES
        if over <= 0:
            return line
        key = max((k for k in body if k != "truncated"),
                  key=lambda k: len(_encode(body[k])), default=None)
        text = None if key is None else (body[key] if isinstance(body[key], str) else _compact(body[key]))
        if not text:
            return _encode({**head, "truncated": True})
        # a character costs at most 6 bytes encoded (\u00XX), so this never overshoots
        body[key] = text[: max(0, len(text) - max(1, over // 6))]


def build_line(name: str, fields: dict, *, ts: datetime, container: str,
               scan_id: str | None) -> bytes:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    head = {
        "ts": ts.astimezone(timezone.utc).isoformat(timespec="milliseconds"),
        "event": name,
        "container": container,
        "pid": os.getpid(),
        "scan_id": None if scan_id is None or scan_id == logsetup.NO_SCAN else scan_id,
    }
    body = {k: _clean(v) for k, v in fields.items() if k not in head}
    line = _encode({**head, **body})
    if len(line) <= MAX_LINE_BYTES:
        return line
    return _fit(head, body)


def _append(path: str, line: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0), 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def _checked(name: str, fields: dict) -> dict:
    problem = event_catalogue.problem(name, fields)
    if problem is None:
        return fields
    if _STRICT:
        raise EventCatalogueError(problem)
    if name not in _warned_names:
        _warned_names.add(name)
        log.warning("uncatalogued event written: %s", problem)
    return {**fields, "uncatalogued": True}


def _failure_level() -> int:
    global _last_failure_warn
    now = _mono()
    if _last_failure_warn is None or now - _last_failure_warn >= _FAILURE_WARN_EVERY_S:
        _last_failure_warn = now
        return logging.WARNING
    return logging.DEBUG


def _write(name: str, fields: dict, container: str, events_dir: str,
           now: datetime | None, scan_id: str | None) -> bool:
    ts = now or _clock()
    day = ny_date(ts)
    if is_weekend(day):
        return False
    if scan_id is None:
        scan_id = logsetup.scan_id_var.get()
    line = build_line(name, fields, ts=ts, container=container, scan_id=scan_id)
    _append(os.path.join(events_dir, file_name(day)), line)
    return True


def record(name: str, fields: dict, *, container: str, events_dir: str,
           now: datetime | None = None, scan_id: str | None = None) -> bool:
    if getattr(_local, "busy", False):
        return False                      # re-entered from a logging handler: drop
    fields = _checked(name, fields)      # the only raise that reaches a caller
    _local.busy = True
    try:
        return _write(name, fields, container, events_dir, now, scan_id)
    except Exception as exc:
        swallowed(log, "infra.events.emit", exc, level=_failure_level())
        return False
    finally:
        _local.busy = False


def emit(name: str, **fields) -> None:
    from swingbot import config
    if not getattr(config, "EVENTS_ENABLED", True):
        return
    record(name, fields, container=getattr(config, "PROCESS_ROLE", "local"),
           events_dir=config.EVENTS_DIR)


_last_prune_day: date | None = None


def prune(events_dir: str, keep_weekdays: int = 10) -> list[str]:
    """Delete all but the newest ``keep_weekdays`` event files, ranked by the
    date in the file name (never the mtime). Off-pattern files are untouched."""
    try:
        names = os.listdir(events_dir)
    except FileNotFoundError:
        return []
    dated = sorted((n for n in names if FILE_RE.match(n)),
                   key=lambda n: FILE_RE.match(n).group(1), reverse=True)
    deleted = []
    for name in dated[keep_weekdays:]:
        path = os.path.join(events_dir, name)
        try:
            os.remove(path)
        except OSError as exc:
            swallowed(log, "infra.events.prune", exc)
            continue
        deleted.append(path)
    return deleted


def prune_if_new_day(now: datetime | None = None) -> bool:
    """Prune config.EVENTS_DIR on the first call in a process and on each New
    York date change; True when it ran, never raises. Only the bot calls it
    (spec § Retention: two containers never race; while the bot is down
    nothing prunes)."""
    global _last_prune_day
    try:
        from swingbot import config
        day = ny_date(now or _clock())
        if day == _last_prune_day:
            return False
        _last_prune_day = day
        deleted = prune(config.EVENTS_DIR)
        if deleted:
            log.info("events: pruned %d old file(s)", len(deleted))
        return True
    except Exception as exc:
        swallowed(log, "infra.events.prune_if_new_day", exc)
        return False
