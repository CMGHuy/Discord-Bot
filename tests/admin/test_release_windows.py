import json

from swingbot import config
from swingbot.admin import release_windows as windows
from swingbot.core.infra import telemetry_archive as ta


def test_windows_close_only_at_the_next_version_of_the_same_component(monkeypatch):
    monkeypatch.setattr(windows, "read_markers", lambda: [
        {"component": "bot", "bot": "1.7.1", "at": "2026-09-01T00:00:00Z"},
        {"component": "admin", "ui": "1.17.0", "at": "2026-09-03T00:00:00Z"},
        {"component": "bot", "bot": "1.7.2", "at": "2026-09-05T00:00:00Z"},
    ])
    rows = [row for row in windows.windows() if row["component"] == "bot"]
    assert [row["version"] for row in rows] == ["1.7.2", "1.7.1"]
    assert rows[-1]["to"] == "2026-09-05T00:00:00Z"


def test_same_version_restart_does_not_split_a_window(monkeypatch):
    monkeypatch.setattr(windows, "read_markers", lambda: [
        {"component": "bot", "bot": "1.7.2", "at": "2026-09-05T00:00:00Z"},
        {"component": "bot", "bot": "1.7.2", "at": "2026-09-06T00:00:00Z"},
    ])
    assert len(windows.windows()) == 1


def test_scan_telemetry_is_scoped_to_the_window(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    (tmp_path / "scan_telemetry.jsonl").write_text("\n".join(json.dumps(row) for row in [
        {"at": "2026-09-02T00:00:00Z", "duration_s": 100},
        {"at": "2026-09-06T00:00:00Z", "duration_s": 40},
        {"at": "2026-09-07T00:00:00Z", "duration_s": 60},
    ]), encoding="utf-8")
    telemetry = windows.telemetry_for({"from": "2026-09-05T00:00:00Z", "to": None})
    assert telemetry["median_scan_sec"] == 50.0
    assert telemetry["n_days"] == 2
    assert telemetry["error_rate"] is None


def _write_rows(path, rows):
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def test_window_bounds_are_from_inclusive_to_exclusive(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    _write_rows(tmp_path / "scan_telemetry.jsonl", [
        {"at": "2026-09-05T00:00:00Z", "duration_s": 10},
        {"at": "2026-09-06T00:00:00Z", "duration_s": 20},
        {"at": "2026-09-07T00:00:00Z", "duration_s": 99},
        {"type": "deploy", "at": "2026-09-06T12:00:00Z", "duration_s": 500},
        {"duration_s": 7},
        {"at": 12345, "duration_s": 7},
    ])
    telemetry = windows.telemetry_for({"from": "2026-09-05T00:00:00Z", "to": "2026-09-07T00:00:00Z"})
    assert telemetry["median_scan_sec"] == 15.0
    assert telemetry["n_days"] == 2


def test_empty_or_missing_telemetry_gives_nulls(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    window = {"from": "2026-09-05T00:00:00Z", "to": None}
    assert windows.telemetry_for(window)["median_scan_sec"] is None
    (tmp_path / "scan_telemetry.jsonl").write_text("", encoding="utf-8")
    assert windows.telemetry_for(window) == {
        "uptime_pct": None, "error_rate": None, "median_scan_sec": None, "n_days": 0}


def test_scan_history_is_read_once_until_a_file_changes(tmp_path, monkeypatch):
    """/versions asks once per release (~180): the history must not be re-read each time."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    path = tmp_path / "scan_telemetry.jsonl"
    _write_rows(path, [{"at": "2026-09-06T00:00:00Z", "duration_s": 40}])
    calls = []
    real = windows.cached_telemetry_rows
    monkeypatch.setattr(windows, "cached_telemetry_rows",
                        lambda *a, **kw: calls.append(1) or real(*a, **kw))
    window = {"from": "2026-09-05T00:00:00Z", "to": None}
    for _ in range(50):
        assert windows.telemetry_for(window)["median_scan_sec"] == 40.0
    assert len(calls) == 1

    _write_rows(path, [{"at": "2026-09-06T00:00:00Z", "duration_s": 40},
                       {"at": "2026-09-08T00:00:00Z", "duration_s": 60}])
    assert windows.telemetry_for(window)["median_scan_sec"] == 50.0
    assert len(calls) == 2


def test_archived_month_window_renders(tmp_path, monkeypatch):
    """After the monthly rotation an old release keeps its window and its numbers."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), "2026-09"), [
        {"type": "deploy", "component": "bot", "bot": "2.10.0", "at": "2026-09-05T00:00:00Z"},
        {"at": "2026-09-05T15:00:00+00:00", "duration_s": 30},
        {"at": "2026-09-06T15:00:00+00:00", "duration_s": 50},
    ])
    _write_rows(tmp_path / "scan_telemetry.jsonl", [
        {"type": "deploy", "component": "bot", "bot": "2.11.0", "at": "2026-12-01T00:00:00Z"},
        {"at": "2026-12-02T15:00:00+00:00", "duration_s": 99},
    ])

    bot = [row for row in windows.windows() if row["component"] == "bot"]

    assert [row["version"] for row in bot] == ["2.11.0", "2.10.0"]
    old = bot[-1]
    assert old["from"] == "2026-09-05T00:00:00Z" and old["to"] == "2026-12-01T00:00:00Z"
    assert windows.telemetry_for(old)["median_scan_sec"] == 40.0
    assert windows.telemetry_for(old)["n_days"] == 2
    assert windows.telemetry_for(bot[0])["median_scan_sec"] == 99.0


def test_a_rotation_invalidates_the_cached_history(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    window = {"from": "2026-09-05T00:00:00Z", "to": "2026-10-01T00:00:00Z"}
    _write_rows(tmp_path / "scan_telemetry.jsonl",
                [{"at": "2026-12-02T15:00:00+00:00", "duration_s": 99}])
    assert windows.telemetry_for(window)["median_scan_sec"] is None
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), "2026-09"),
                          [{"at": "2026-09-06T15:00:00+00:00", "duration_s": 45}])
    assert windows.telemetry_for(window)["median_scan_sec"] == 45.0


def test_a_new_scan_row_never_re_reads_the_archives(tmp_path, monkeypatch):
    """Every scan appends to the live file; /versions must not decompress the
    monthly archives again because of it."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), "2026-09"),
                          [{"at": "2026-09-06T15:00:00+00:00", "duration_s": 30}])
    path = tmp_path / "scan_telemetry.jsonl"
    _write_rows(path, [{"at": "2026-12-02T15:00:00+00:00", "duration_s": 50}])
    reads = []
    real = ta.read_archive
    monkeypatch.setattr(ta, "read_archive", lambda p: reads.append(p) or real(p))
    window = {"from": "2026-09-01T00:00:00Z", "to": None}
    assert windows.telemetry_for(window)["median_scan_sec"] == 40.0
    _write_rows(path, [{"at": "2026-12-02T15:00:00+00:00", "duration_s": 50},
                       {"at": "2026-12-03T15:00:00+00:00", "duration_s": 70}])
    assert windows.telemetry_for(window)["median_scan_sec"] == 50.0
    assert len(reads) == 1
