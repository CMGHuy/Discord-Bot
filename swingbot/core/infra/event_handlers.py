"""The logging-to-event bridges of v261.

Installed by the bot, admin and refresher processes. A failure inside a
handler is swallowed and never reaches the code that logged; the
thread-local guard in `events.record` stops recursion.
"""
import logging
import threading
import time
from typing import Callable

from swingbot.core.infra import events, logsetup
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)


def _error_fields(record: logging.LogRecord) -> dict:
    exc_info = record.exc_info
    exc_type = exc_info[0].__name__ if exc_info and exc_info[0] else record.levelname
    return {"logger": record.name, "exc_type": exc_type,
            "message": record.getMessage()[:500]}


class ErrorEventHandler(logging.Handler):
    """ERROR+ records become `error` events, de-duplicated per scan or per window."""

    WINDOW_S = 300
    MAX_KEYS = 2048

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(level=logging.ERROR)
        self._clock = clock
        self._seen: dict[tuple, float] = {}
        self._scan: str | None = None
        self._guard = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            fields = _error_fields(record)
            if self._is_duplicate(fields, str(record.msg)):
                return
            events.emit("error", **fields)
        except Exception as exc:
            swallowed(log, "infra.event_handlers.error", exc)

    def _is_duplicate(self, fields: dict, template: str) -> bool:
        scan_id = logsetup.scan_id_var.get()
        base = (fields["logger"], fields["exc_type"], template)
        with self._guard:
            if scan_id != logsetup.NO_SCAN:
                return self._seen_in_scan(scan_id, base)
            return self._seen_recently(base)

    def _remember(self, key: tuple, stamp: float) -> None:
        if len(self._seen) >= self.MAX_KEYS:
            self._seen.clear()
        self._seen[key] = stamp

    def _seen_in_scan(self, scan_id: str, base: tuple) -> bool:
        if scan_id != self._scan:
            self._seen = {k: v for k, v in self._seen.items() if len(k) != 4}
            self._scan = scan_id
        key = (scan_id, *base)
        if key in self._seen:
            return True
        self._remember(key, self._clock())
        return False

    def _seen_recently(self, base: tuple) -> bool:
        now = self._clock()
        last = self._seen.get(base)
        if last is not None and now - last < self.WINDOW_S:
            return True
        self._remember(base, now)
        return False
