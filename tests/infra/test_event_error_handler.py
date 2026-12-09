"""v261: ERROR+ log records become `error` events, one per (logger, type,
message template) per scan, or per 5 minutes outside scans."""
import datetime as dt
import json
import logging

import pytest

from swingbot import config
from swingbot.core.infra import events, logsetup
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.event_handlers import ErrorEventHandler

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
SITE = logging.getLogger("tests.infra.error_site")

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

@pytest.fixture
def clock():
    return [1000.0]

@pytest.fixture
def handler(clock, monkeypatch):
    h = ErrorEventHandler(clock=lambda: clock[0])
    SITE.addHandler(h)
    monkeypatch.setattr(SITE, "propagate", False)
    yield h
    SITE.removeHandler(h)

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def test_it_is_an_error_level_handler():
    h = ErrorEventHandler()
    assert h.level == logging.ERROR and ErrorEventHandler.WINDOW_S == 300

def test_the_same_error_50_times_in_one_scan_is_one_event(edir, handler):
    with logsetup.scan_context("S1430ab"):
        for _ in range(50):
            SITE.error("quote fetch failed for %s", "AAPL")
    [line] = _lines(edir)
    assert (line["event"], line["scan_id"], line["logger"], line["exc_type"], line["message"]) == (
        "error", "S1430ab", SITE.name, "ERROR", "quote fetch failed for AAPL")

def test_the_template_not_the_arguments_is_the_key(edir, handler):
    with logsetup.scan_context("S1430ab"):
        SITE.error("quote fetch failed for %s", "AAPL")
        SITE.error("quote fetch failed for %s", "MSFT")
        SITE.error("store write failed")
    assert [l["message"] for l in _lines(edir)] == ["quote fetch failed for AAPL", "store write failed"]

def test_the_same_error_in_the_next_scan_is_written_again(edir, handler):
    for scan in ("S1430ab", "S1435cd"):
        with logsetup.scan_context(scan):
            SITE.error("boom")
            SITE.error("boom")
    assert [l["scan_id"] for l in _lines(edir)] == ["S1430ab", "S1435cd"]

def test_outside_scans_it_repeats_after_five_minutes(edir, handler, clock):
    SITE.error("refresher step failed")
    clock[0] += 299
    SITE.error("refresher step failed")
    clock[0] += 2                                 # 301 s after the written one
    SITE.error("refresher step failed")
    assert [l["scan_id"] for l in _lines(edir)] == [None, None]

def test_exc_type_is_the_exception_class_else_the_level(edir, handler):
    try:
        {}["missing"]
    except KeyError:
        SITE.exception("lookup failed")
    SITE.critical("bot is going down")
    assert [l["exc_type"] for l in _lines(edir)] == ["KeyError", "CRITICAL"]

def test_the_message_is_capped_at_500_characters(edir, handler):
    SITE.error("x" * 2000)
    assert len(_lines(edir)[0]["message"]) == 500

def test_warnings_are_not_errors(edir, handler):
    SITE.warning("slow provider")
    assert _lines(edir) == []

@pytest.mark.parametrize("failure", [OSError(28, "No space left on device"),
                                     events.EventCatalogueError("event 'error' missing: message")])
def test_a_failing_emit_never_reaches_the_code_that_logged(edir, handler, monkeypatch, failure):
    def broken(name, **fields):
        raise failure
    monkeypatch.setattr(events, "emit", broken)
    SITE.error("boom")                            # must not raise
    assert swallowed_mod.snapshot()["infra.event_handlers.error"]["count"] == 1

def test_the_dedup_memory_stays_bounded(edir, handler, monkeypatch):
    monkeypatch.setattr(events, "emit", lambda name, **fields: None)
    for n in range(ErrorEventHandler.MAX_KEYS + 500):
        SITE.error("distinct %d" % n)
    assert len(handler._seen) <= ErrorEventHandler.MAX_KEYS
