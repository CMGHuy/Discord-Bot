"""v261: the writer never breaks its caller -- strict mode, uncatalogued events,
swallowed write failures (one WARNING per hour), the re-entrancy guard."""
import datetime as dt
import json
import logging
import threading

import pytest

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
TAG = "infra.events.emit"

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    monkeypatch.setattr(events, "_warned_names", set())
    monkeypatch.setattr(events, "_last_failure_warn", None)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def test_the_sandbox_runs_every_test_strict():
    assert events.strict() is True
    assert issubclass(events.EventCatalogueError, ValueError)

def test_strict_mode_raises_on_an_unknown_name(edir):
    with pytest.raises(events.EventCatalogueError, match="unknown event 'scan.started'"):
        events.emit("scan.started", tickers=3)
    assert _lines(edir) == []

def test_strict_mode_raises_on_a_missing_field(edir):
    with pytest.raises(events.EventCatalogueError, match="missing: outcome"):
        events.emit("backup.job", job="pitr", duration_s=1.0)

def test_strict_mode_raises_even_on_a_weekend(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 5, 15, 0, tzinfo=dt.timezone.utc))
    with pytest.raises(events.EventCatalogueError):
        events.emit("error", logger="x")

def test_switched_off_never_checks_or_raises(edir, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False)
    events.emit("not.an.event")
    assert _lines(edir) == []

def test_outside_strict_mode_it_writes_uncatalogued_and_warns_once_per_name(edir, caplog):
    events.set_strict(False)
    caplog.set_level(logging.WARNING, logger=events.log.name)
    events.emit("scan.started", tickers=3)
    events.emit("scan.started", tickers=4)
    events.emit("backup.job", job="pitr")
    lines = _lines(edir)
    assert [(l["event"], l["uncatalogued"]) for l in lines] == [
        ("scan.started", True), ("scan.started", True), ("backup.job", True)]
    warned = [r.getMessage() for r in caplog.records if r.name == events.log.name]
    assert len(warned) == 2 and "scan.started" in warned[0] and "backup.job" in warned[1]

def test_a_complete_event_carries_no_uncatalogued_flag(edir):
    events.emit("budget.failed_open", operation="o", reason="r")
    assert "uncatalogued" not in _lines(edir)[0]

def _disk_full(path, line):
    raise OSError(28, "No space left on device")

def test_a_failing_write_is_swallowed_and_warns_once_an_hour(edir, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=events.log.name)
    monkeypatch.setattr(events, "_append", _disk_full)
    now = [1000.0]
    monkeypatch.setattr(events, "_mono", lambda: now[0])
    for _ in range(3):
        events.emit("budget.failed_open", operation="o", reason="r")    # must not raise
    now[0] += 3601
    events.emit("budget.failed_open", operation="o", reason="r")
    tagged = [r for r in caplog.records if getattr(r, "swallowed_tag", None) == TAG]
    assert [r.levelno for r in tagged] == [logging.WARNING, logging.DEBUG, logging.DEBUG, logging.WARNING]
    assert swallowed_mod.snapshot()[TAG]["count"] == 4

def test_record_reports_a_failed_write_as_false(edir, monkeypatch):
    monkeypatch.setattr(events, "_append", _disk_full)
    assert events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                         container="host", events_dir=str(edir), now=WED) is False

def test_an_unserialisable_value_is_swallowed_not_raised(edir):
    events.emit("quotes.summary", by_source={"alpaca": float("nan")}, age_s_p50=None,
                age_s_p95=None, age_s_max=None, missing=0)
    assert _lines(edir) == [] and swallowed_mod.snapshot()[TAG]["count"] == 1

def test_a_permission_error_on_open_is_swallowed(edir, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(events.os, "open", denied)
    events.emit("budget.failed_open", operation="o", reason="r")
    assert swallowed_mod.snapshot()[TAG]["count"] == 1

def test_an_emit_from_a_logging_handler_inside_emit_is_dropped(edir, monkeypatch):
    inner = []

    class Echo(logging.Handler):
        def emit(self, record):
            inner.append(events.record("error", {"logger": record.name, "exc_type": "E",
                                                 "message": record.getMessage()},
                                       container="bot", events_dir=str(edir)))

    noisy_log = logging.getLogger("tests.infra.events_reentry")
    handler = Echo(level=logging.ERROR)
    noisy_log.addHandler(handler)
    monkeypatch.setattr(noisy_log, "propagate", False)
    real_append = events._append

    def logging_append(path, line):
        noisy_log.error("disk is slow")
        real_append(path, line)

    monkeypatch.setattr(events, "_append", logging_append)
    try:
        events.emit("budget.failed_open", operation="o", reason="r")
    finally:
        noisy_log.removeHandler(handler)
    assert inner == [False]
    assert [l["event"] for l in _lines(edir)] == ["budget.failed_open"]

def test_the_guard_is_per_thread(edir, monkeypatch):
    real_append = events._append
    spawned = []

    def append_while_another_thread_emits(path, line):
        if not spawned:                      # the worker's own append must not spawn again
            spawned.append(True)
            worker = threading.Thread(target=events.emit, args=("budget.failed_open",),
                                      kwargs={"operation": "other-thread", "reason": "r"})
            worker.start()
            worker.join()
        real_append(path, line)

    monkeypatch.setattr(events, "_append", append_while_another_thread_emits)
    events.emit("budget.failed_open", operation="main", reason="r")
    assert sorted(l["operation"] for l in _lines(edir)) == ["main", "other-thread"]
