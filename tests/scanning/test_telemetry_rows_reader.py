"""v264 V264-5: recent_telemetry reaches into the archives only on a short live file."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.infra import telemetry_archive as ta
from swingbot.core.scanning import telemetry


def _months():
    first = datetime.now(timezone.utc).replace(day=1)
    return (first - timedelta(days=1)).strftime("%Y-%m"), first.strftime("%Y-%m")


def _row(month, day, duration=60.0):
    return {"at": f"{month}-{day:02d}T15:00:00+00:00", "duration_s": duration, "tickers": 150}


def _write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def live(tmp_path, monkeypatch):
    path = tmp_path / ta.LIVE_NAME
    monkeypatch.setattr(telemetry, "TELEMETRY_PATH", str(path))
    return path


def test_a_short_live_file_is_topped_up_from_the_previous_month(live, tmp_path):
    previous, current = _months()
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), previous),
                          [_row(previous, day) for day in (10, 11, 12)])
    _write(live, [_row(current, 1), _row(current, 1, 61.0)])
    rows = telemetry.recent_telemetry(4)
    assert [row["at"][:7] for row in rows] == [previous, previous, current, current]
    assert rows[-1]["duration_s"] == 61.0


def test_slowdown_detection_keeps_its_history_across_the_month_boundary(live, tmp_path):
    previous, current = _months()
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), previous),
                          [_row(previous, 1 + day % 27) for day in range(20)])
    _write(live, [_row(current, 1, 150.0)])
    assert telemetry.scan_slowdown() is True


def test_a_missing_live_file_after_rotation_reads_the_archive(live, tmp_path):
    previous, _current = _months()
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), previous), [_row(previous, 3)])
    assert telemetry.recent_telemetry(5) == [_row(previous, 3)]


def test_without_archives_the_file_order_is_kept(live):
    _previous, current = _months()
    rows = [_row(current, 3), {"type": "deploy", "at": f"{current}-01T00:00:00Z"}, _row(current, 2)]
    _write(live, rows)
    assert telemetry.recent_telemetry(50) == rows


def test_a_full_live_file_never_opens_the_archives(live, tmp_path, monkeypatch):
    previous, current = _months()
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), previous), [_row(previous, 3)])
    _write(live, [_row(current, 1)] * 3)
    monkeypatch.setattr(telemetry, "telemetry_rows",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("opened")))
    assert len(telemetry.recent_telemetry(3)) == 3


def test_an_explicit_path_reads_that_file_only(tmp_path):
    previous, current = _months()
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), previous), [_row(previous, 3)])
    path = tmp_path / ta.LIVE_NAME
    _write(path, [_row(current, 1)])
    assert telemetry.recent_telemetry(50, path=str(path)) == [_row(current, 1)]


def test_a_malformed_line_is_skipped_not_raised(tmp_path):
    _previous, current = _months()
    path = tmp_path / ta.LIVE_NAME
    path.write_text(json.dumps(_row(current, 1)) + "\n{torn\n\n"
                    + json.dumps(_row(current, 2)) + "\n" + '{"at": "half', encoding="utf-8")
    assert telemetry.recent_telemetry(50, path=str(path)) == [_row(current, 1), _row(current, 2)]
    assert telemetry.recent_scan_telemetry(50, path=str(path)) == [
        _row(current, 1), _row(current, 2)]
