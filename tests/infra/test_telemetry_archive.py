"""v264 V264-4/4b: monthly archives of scan telemetry and their rotation."""
import json
import os
from datetime import datetime, timezone

import pytest

from swingbot.core.infra import telemetry_archive as ta


def _row(at, **extra):
    return {"at": at, "duration_s": 60.0, **extra}


def _archive(data_dir, month):
    return ta.read_archive(ta.archive_path(str(data_dir), month))


def _seed_archive(data_dir, month, rows=None):
    rows = rows if rows is not None else [_row(f"{month}-15T15:00:00+00:00")]
    ta._write_gzip_atomic(ta.archive_path(str(data_dir), month), rows)


def test_normalise_at_folds_z_offsets_and_naive_into_one_form():
    want = "2026-11-30T23:59:59.000000+00:00"
    assert ta.normalise_at("2026-11-30T23:59:59Z") == want
    assert ta.normalise_at("2026-11-30T23:59:59+00:00") == want
    assert ta.normalise_at("2026-11-30T23:59:59") == want
    assert ta.normalise_at("2026-12-01T00:59:59+01:00") == want
    with pytest.raises(ValueError):
        ta.normalise_at("yesterday")


def test_row_key_treats_z_and_utc_offset_as_the_same_row():
    a = {"type": "deploy", "component": "bot", "at": "2026-11-03T10:00:00Z"}
    b = {"component": "bot", "at": "2026-11-03T10:00:00.000000+00:00", "type": "deploy"}
    assert ta.row_key(a) == ta.row_key(b)
    assert ta.row_key(a) != ta.row_key({**a, "component": "admin"})
    assert ta.row_key({"duration_s": 4}) == ta.row_key({"duration_s": 4})


def test_month_of_buckets_on_the_normalised_utc_at():
    assert ta.month_of({"at": "2026-12-01T00:30:00+01:00"}) == "2026-11"
    assert ta.month_of({"at": "2026-12-01T00:30:00Z"}) == "2026-12"
    assert ta.month_of({"duration_s": 4}) is None
    assert ta.month_of({"at": 12345}) is None
    assert ta.month_of({"at": "garbage"}) is None


def test_new_rows_drops_seen_keys_and_inner_duplicates():
    seen = {ta.row_key(_row("2026-11-01T00:00:00Z"))}
    rows = [_row("2026-11-01T00:00:00+00:00"), _row("2026-11-02T00:00:00Z"),
            _row("2026-11-02T00:00:00+00:00")]
    assert ta._new_rows(rows, seen) == [rows[1]]
    assert len(seen) == 2


def test_archive_path_layout():
    assert ta.archive_path("data", "2026-11") == os.path.join(
        "data", "telemetry", "scan_telemetry-2026-11.jsonl.gz")


def test_archives_round_trip_in_their_original_form(tmp_path):
    rows = [_row("2026-11-02T15:00:00+00:00"),
            {"type": "deploy", "component": "bot", "at": "2026-11-20T09:00:00Z"}]
    _seed_archive(tmp_path, "2026-11", rows)
    assert _archive(tmp_path, "2026-11") == rows
    assert _archive(tmp_path, "2026-10") == []
    assert ta._archives(str(tmp_path)) == [("2026-11", ta.archive_path(str(tmp_path), "2026-11"))]
    assert not [p for p in (tmp_path / "telemetry").iterdir() if p.name.endswith(".tmp")]


def test_identical_content_gives_identical_archive_bytes(tmp_path):
    rows = [_row("2026-11-02T15:00:00+00:00")]
    _seed_archive(tmp_path, "2026-11", rows)
    first = open(ta.archive_path(str(tmp_path), "2026-11"), "rb").read()
    _seed_archive(tmp_path, "2026-11", rows)
    assert open(ta.archive_path(str(tmp_path), "2026-11"), "rb").read() == first
    # gzip header bytes 4:8 are the mtime; its 1 s resolution hides a missing mtime=0 above
    assert first[4:8] == bytes(4)


def test_a_failed_replace_keeps_the_old_archive_and_no_temp_file(tmp_path, monkeypatch):
    rows = [_row("2026-11-02T15:00:00+00:00")]
    _seed_archive(tmp_path, "2026-11", rows)

    def refuse(_src, _dst):
        raise OSError("disk full")

    monkeypatch.setattr(ta.os, "replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        _seed_archive(tmp_path, "2026-11", [_row("2026-11-03T15:00:00+00:00")])
    assert _archive(tmp_path, "2026-11") == rows
    assert [p.name for p in (tmp_path / "telemetry").iterdir()] == ["scan_telemetry-2026-11.jsonl.gz"]


def test_read_jsonl_counts_malformed_lines_and_treats_missing_as_empty(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('{"a": 1}\n\n{broken\n[1, 2]\n', encoding="utf-8")
    assert ta._read_jsonl(str(path)) == ([{"a": 1}], 2)
    assert ta._read_jsonl(str(tmp_path / "absent.jsonl")) == ([], 0)


def test_a_truncated_archive_raises(tmp_path):
    _seed_archive(tmp_path, "2026-11")
    path = ta.archive_path(str(tmp_path), "2026-11")
    with open(path, "rb") as handle:
        data = handle.read()
    with open(path, "wb") as handle:
        handle.write(data[: len(data) // 2])
    with pytest.raises((EOFError, OSError)):
        ta.read_archive(path)


def test_prune_archives_keeps_the_newest_and_ignores_other_files(tmp_path):
    for month in ["2026-01", "2026-02", "2026-03"]:
        _seed_archive(tmp_path, month)
    (tmp_path / "telemetry" / "notes.txt").write_text("x", encoding="utf-8")
    assert ta.prune_archives(str(tmp_path), keep=2) == [ta.archive_path(str(tmp_path), "2026-01")]
    assert (tmp_path / "telemetry" / "notes.txt").exists()
    assert [m for m, _p in ta._archives(str(tmp_path))] == ["2026-02", "2026-03"]
    assert ta.prune_archives(str(tmp_path), keep=6) == []
    assert ta.prune_archives(str(tmp_path / "nowhere")) == []
    with pytest.raises(ValueError):
        ta.prune_archives(str(tmp_path), keep=0)


def test_prune_reports_the_bytes_it_freed(tmp_path):
    for month in ["2026-01", "2026-02"]:
        _seed_archive(tmp_path, month)
    size = os.path.getsize(ta.archive_path(str(tmp_path), "2026-01"))
    assert ta._prune(str(tmp_path), 1) == ([ta.archive_path(str(tmp_path), "2026-01")], size)
