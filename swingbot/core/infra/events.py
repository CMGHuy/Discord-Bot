"""v261 event line writer.

One ``O_APPEND`` write per line, no lock. Files are named by the New York
date. Weekend (NY) dates write nothing. Never raises into the caller (V261-3).
"""
import json
import math
import os
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from swingbot.core.infra import logsetup

MAX_LINE_BYTES = 4000
NY = ZoneInfo("America/New_York")
FILE_RE = re.compile(r"^events-(\d{4}-\d{2}-\d{2})\.jsonl$")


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


def record(name: str, fields: dict, *, container: str, events_dir: str,
           now: datetime | None = None, scan_id: str | None = None) -> bool:
    ts = now or _clock()
    day = ny_date(ts)
    if is_weekend(day):
        return False
    if scan_id is None:
        scan_id = logsetup.scan_id_var.get()
    line = build_line(name, fields, ts=ts, container=container, scan_id=scan_id)
    _append(os.path.join(events_dir, file_name(day)), line)
    return True


def emit(name: str, **fields) -> None:
    from swingbot import config
    if not getattr(config, "EVENTS_ENABLED", True):
        return
    record(name, fields, container=getattr(config, "PROCESS_ROLE", "local"),
           events_dir=config.EVENTS_DIR)
