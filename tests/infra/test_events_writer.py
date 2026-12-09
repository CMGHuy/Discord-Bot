"""v261: the event line writer -- envelope, NY date, weekends, off switch, 4000-byte cap."""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from swingbot import config
from swingbot.core.infra import events, logsetup

REPO = Path(__file__).resolve().parents[2]
UTC = dt.timezone.utc
WED_10_NY = dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC)      # Wednesday 10:00 New York

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED_10_NY)
    return tmp_path

def _lines(path):
    return [json.loads(raw) for raw in path.read_bytes().splitlines()]

def test_ny_date_is_the_new_york_date_not_utc():
    assert events.ny_date(dt.datetime(2026, 12, 3, 3, 30, tzinfo=UTC)) == dt.date(2026, 12, 2)   # EST
    assert events.ny_date(dt.datetime(2026, 7, 1, 3, 30, tzinfo=UTC)) == dt.date(2026, 6, 30)    # EDT
    assert events.ny_date(dt.datetime(2026, 7, 1, 4, 30, tzinfo=UTC)) == dt.date(2026, 7, 1)

def test_saturday_and_sunday_are_weekends_a_weekday_holiday_is_not():
    assert events.is_weekend(dt.date(2026, 12, 5)) and events.is_weekend(dt.date(2026, 12, 6))
    assert not events.is_weekend(dt.date(2026, 12, 4))
    assert not events.is_weekend(dt.date(2026, 12, 25))

def test_file_name_and_its_pattern():
    assert events.file_name(dt.date(2026, 12, 2)) == "events-2026-12-02.jsonl"
    assert events.FILE_RE.match("events-2026-12-02.jsonl").group(1) == "2026-12-02"
    assert not events.FILE_RE.match("events-2026-12-02.jsonl.bak")

def test_emit_appends_one_line_with_the_envelope(edir):
    events.emit("budget.failed_open", operation="quotes.take", reason="db down")
    [line] = _lines(edir / "events-2026-12-02.jsonl")
    assert line == {"ts": "2026-12-02T15:00:00.000+00:00", "event": "budget.failed_open",
                    "container": "bot", "pid": os.getpid(), "scan_id": None,
                    "operation": "quotes.take", "reason": "db down"}
    assert list(line)[:5] == ["ts", "event", "container", "pid", "scan_id"]

def test_inside_a_scan_the_line_carries_the_scan_id(edir):
    with logsetup.scan_context("S1430ab"):
        events.emit("budget.failed_open", operation="o", reason="r")
    assert _lines(edir / "events-2026-12-02.jsonl")[0]["scan_id"] == "S1430ab"

def test_a_late_evening_utc_event_lands_in_the_new_york_days_file(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 3, 2, 0, tzinfo=UTC))
    events.emit("budget.failed_open", operation="o", reason="r")
    assert [p.name for p in edir.iterdir()] == ["events-2026-12-02.jsonl"]

def test_appends_never_overwrite(edir):
    for n in range(3):
        events.emit("budget.failed_open", operation=f"op{n}", reason="r")
    assert [l["operation"] for l in _lines(edir / "events-2026-12-02.jsonl")] == ["op0", "op1", "op2"]

@pytest.mark.parametrize("name, fields", [
    ("error", {"logger": "x", "exc_type": "KeyError", "message": "m"}),
    ("backup.job", {"job": "pitr", "duration_s": 3.0, "outcome": "ok"}),
    ("refresher.job", {"job": "quotes", "duration_s": 1.0, "outcome": "ok", "items": 4}),
])
def test_a_weekend_new_york_date_writes_nothing(edir, monkeypatch, name, fields):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 5, 15, 0, tzinfo=UTC))
    events.emit(name, **fields)
    assert list(edir.iterdir()) == []

def test_a_weekday_exchange_holiday_still_writes(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 25, 15, 0, tzinfo=UTC))
    events.emit("budget.failed_open", operation="o", reason="r")
    assert (edir / "events-2026-12-25.jsonl").exists()

def test_switched_off_emit_is_a_no_op(edir, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False)
    events.emit("budget.failed_open", operation="o", reason="r")
    assert list(edir.iterdir()) == []

def test_record_takes_explicit_container_time_and_scan_id(tmp_path):
    sub = tmp_path / "nested" / "events"
    wrote = events.record("backup.job", {"job": "pitr", "duration_s": 2.5, "outcome": "ok"},
                          container="host", events_dir=str(sub), now=WED_10_NY,
                          scan_id=logsetup.NO_SCAN)
    assert wrote is True
    [line] = _lines(sub / "events-2026-12-02.jsonl")
    assert (line["container"], line["scan_id"], line["duration_s"]) == ("host", None, 2.5)

def test_record_ignores_the_off_switch_and_writes_to_its_explicit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False, raising=False)   # only emit() reads it
    assert events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                         container="host", events_dir=str(tmp_path), now=WED_10_NY) is True
    assert (tmp_path / "events-2026-12-02.jsonl").exists()

def test_record_without_a_scan_id_stamps_the_current_scan(tmp_path):
    with logsetup.scan_context("S0930zz"):
        events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                      container="bot", events_dir=str(tmp_path), now=WED_10_NY)
    assert _lines(tmp_path / "events-2026-12-02.jsonl")[0]["scan_id"] == "S0930zz"

def test_record_on_a_weekend_returns_false(tmp_path):
    sunday = dt.datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
    assert events.record("backup.job", {"job": "j", "duration_s": 1, "outcome": "ok"},
                         container="host", events_dir=str(tmp_path), now=sunday) is False

def _line(fields, name="error"):
    return events.build_line(name, fields, ts=WED_10_NY, container="bot", scan_id=None)

def test_a_short_line_carries_no_truncated_flag():
    raw = _line({"logger": "x", "exc_type": "E", "message": "short"})
    assert raw.endswith(b"\n") and "truncated" not in json.loads(raw)

def test_a_long_multibyte_field_is_cut_to_4000_bytes_and_stays_json():
    raw = _line({"logger": "x", "exc_type": "E", "message": "é" * 5000})
    assert len(raw) <= events.MAX_LINE_BYTES and raw.endswith(b"\n")
    line = json.loads(raw)
    assert line["truncated"] is True
    assert line["message"].startswith("éé") and set(line["message"]) == {"é"}
    assert (line["logger"], line["exc_type"]) == ("x", "E")

def test_a_huge_non_string_field_is_cut_as_its_json_text():
    by_source = {f"src{n}": n for n in range(2000)}
    raw = _line({"by_source": by_source, "age_s_p50": None, "age_s_p95": None,
                 "age_s_max": None, "missing": 0}, name="quotes.summary")
    line = json.loads(raw)
    assert len(raw) <= events.MAX_LINE_BYTES and line["truncated"] is True
    assert isinstance(line["by_source"], str) and line["by_source"].startswith('{"src0":0')

def test_quote_and_control_characters_never_break_the_cap():
    raw = _line({"logger": "x", "exc_type": "E", "message": '"\n\\' * 3000})
    assert len(raw) <= events.MAX_LINE_BYTES and json.loads(raw)["truncated"] is True

def test_non_finite_floats_become_null_and_odd_values_become_text():
    line = json.loads(_line({"provider": "alpaca", "kind": "bars", "symbols": 1,
                             "latency_ms": float("nan"), "outcome": "ok",
                             "http_status": None, "when": dt.date(2026, 12, 2)},
                            name="provider.call"))
    assert line["latency_ms"] is None and line["when"] == "2026-12-02"

def test_fields_cannot_overwrite_the_envelope():
    line = json.loads(_line({"event": "spoof", "pid": -1, "logger": "x",
                             "exc_type": "E", "message": "m"}))
    assert (line["event"], line["pid"]) == ("error", os.getpid())

def test_the_writer_imports_without_third_party_packages_or_config():
    code = ("import sys, swingbot.core.infra.events; "
            "print(sorted(m for m in ('pandas', 'numpy', 'discord', 'swingbot.config') "
            "if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == "[]"
