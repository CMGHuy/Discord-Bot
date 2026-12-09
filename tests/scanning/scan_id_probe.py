"""Module-level workers for tests/scanning/test_run_bounded_scan_id.py.
Spawn pickles a function by its module path, so these cannot be lambdas or
test-local closures."""
import logging
from datetime import datetime, timezone

from swingbot.core.infra import events
from swingbot.core.infra.logsetup import ScanIdFilter, scan_id_var

#: A Wednesday, 10:00 New York: the writer never skips it as a weekend.
WEDNESDAY = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)


def current_scan_id() -> str:
    """The scan id this process sees right now."""
    return scan_id_var.get()


def scan_id_record_and_event(events_dir: str) -> dict:
    """Stamp one log record the way the root handlers do and write one event
    into `events_dir`; report what each carried."""
    record = logging.LogRecord("probe", logging.INFO, __file__, 1, "probe", None, None)
    ScanIdFilter().filter(record)
    written = events.record(
        "error", {"logger": "probe", "exc_type": "ProbeError", "message": "probe"},
        container="test", events_dir=events_dir, now=WEDNESDAY)
    return {"record_scan_id": record.scan_id, "written": written}
