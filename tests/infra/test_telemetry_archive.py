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


# -- V264-4b: the rotation ---------------------------------------------------

NOW = datetime(2026, 12, 4, 21, 30, tzinfo=timezone.utc)


def _write_live(data_dir, rows):
    (data_dir / ta.LIVE_NAME).write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _live(data_dir):
    return ta._read_jsonl(str(data_dir / ta.LIVE_NAME))[0]


def _no_sleep(_seconds):
    pass


def _crash(*_args):
    raise RuntimeError("killed")


def test_rotate_gzips_closed_months_and_keeps_the_current_month_live(tmp_path):
    rows = [_row("2026-10-31T20:00:00+00:00"), _row("2026-11-02T15:00:00+00:00"),
            {"type": "deploy", "component": "bot", "at": "2026-11-20T09:00:00Z"},
            _row("2026-12-01T15:00:00+00:00"), {"duration_s": 7}]
    _write_live(tmp_path, rows)
    with open(tmp_path / ta.LIVE_NAME, "a", encoding="utf-8") as handle:
        handle.write("{broken\n")

    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    assert report.archived_months == ["2026-10", "2026-11"]
    assert report.rows_archived == 3 and report.rows_kept == 2
    assert report.bytes > 0 and report.pruned == []
    assert _archive(tmp_path, "2026-10") == [rows[0]]
    assert _archive(tmp_path, "2026-11") == [rows[1], rows[2]]   # "Z" kept as written
    assert _live(tmp_path) == [rows[3], rows[4]]
    assert not (tmp_path / ta.ROTATING_NAME).exists()


def test_rotate_settles_only_when_it_renames(tmp_path):
    waits = []
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    assert ta.rotate(str(tmp_path), NOW, sleep=waits.append) == ta.RotationReport()
    assert waits == []
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    ta.rotate(str(tmp_path), NOW, sleep=waits.append)
    assert waits == [5.0]


def test_an_append_between_rename_and_split_lands_in_the_live_file(tmp_path):
    old = _row("2026-11-30T15:00:00+00:00")
    late = _row("2026-12-04T21:30:01+00:00", late=True)
    _write_live(tmp_path, [old])

    def writer_appends(_seconds):
        assert (tmp_path / ta.ROTATING_NAME).exists()
        assert not (tmp_path / ta.LIVE_NAME).exists()
        with open(tmp_path / ta.LIVE_NAME, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(late) + "\n")

    ta.rotate(str(tmp_path), NOW, sleep=writer_appends)
    assert _live(tmp_path) == [late]
    assert _archive(tmp_path, "2026-11") == [old]


def test_a_crash_after_the_archive_write_resumes_without_duplicates(tmp_path, monkeypatch):
    rows = [_row("2026-11-30T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")]
    _write_live(tmp_path, rows)
    monkeypatch.setattr(ta, "_append_live", _crash)
    with pytest.raises(RuntimeError):
        ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert (tmp_path / ta.ROTATING_NAME).exists()
    assert _archive(tmp_path, "2026-11") == [rows[0]]

    monkeypatch.undo()
    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert report.archived_months == [] and report.rows_archived == 0
    assert _archive(tmp_path, "2026-11") == [rows[0]]
    assert _live(tmp_path) == [rows[1]]
    assert not (tmp_path / ta.ROTATING_NAME).exists()


def test_a_crash_before_the_leftover_is_deleted_never_duplicates_live_rows(tmp_path, monkeypatch):
    rows = [_row("2026-11-30T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")]
    _write_live(tmp_path, rows)
    monkeypatch.setattr(ta, "_finish", _crash)
    with pytest.raises(RuntimeError):
        ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert _live(tmp_path) == [rows[1]]

    monkeypatch.undo()
    ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert _live(tmp_path) == [rows[1]]
    assert _archive(tmp_path, "2026-11") == [rows[0]]
    assert not (tmp_path / ta.ROTATING_NAME).exists()


def test_rotation_merges_into_an_existing_archive_by_key(tmp_path):
    marker = {"type": "deploy", "component": "bot", "at": "2026-11-20T09:00:00Z"}
    _seed_archive(tmp_path, "2026-11", [marker])
    same = {**marker, "at": "2026-11-20T09:00:00+00:00"}
    new = _row("2026-11-21T15:00:00+00:00")
    _write_live(tmp_path, [same, new])

    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert report.rows_archived == 1
    assert _archive(tmp_path, "2026-11") == [marker, new]


def test_running_twice_changes_nothing(tmp_path):
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")])
    ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    archive = ta.archive_path(str(tmp_path), "2026-11")

    def state():
        with open(archive, "rb") as handle:
            packed = handle.read()
        return os.stat(archive).st_mtime_ns, packed, (tmp_path / ta.LIVE_NAME).read_bytes()

    before = state()
    assert ta.rotate(str(tmp_path), NOW, sleep=_no_sleep) == ta.RotationReport()
    assert state() == before


def test_six_archives_are_kept(tmp_path):
    for month in ["2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]:
        _seed_archive(tmp_path, month)
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])

    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    kept = sorted(path.name for path in (tmp_path / "telemetry").glob("*.jsonl.gz"))
    assert kept == [f"scan_telemetry-{m}.jsonl.gz"
                    for m in ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-11"]]
    assert [os.path.basename(p) for p in report.pruned] == [
        "scan_telemetry-2026-03.jsonl.gz", "scan_telemetry-2026-04.jsonl.gz"]


def test_a_corrupt_archive_blocks_the_merge_and_keeps_the_leftover(tmp_path):
    _seed_archive(tmp_path, "2026-11")
    path = ta.archive_path(str(tmp_path), "2026-11")
    with open(path, "rb") as handle:
        data = handle.read()
    with open(path, "wb") as handle:
        handle.write(data[: len(data) // 2])
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    with pytest.raises((EOFError, OSError)):
        ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)
    assert (tmp_path / ta.ROTATING_NAME).exists()


def test_rotation_plan_describes_without_touching(tmp_path):
    assert ta.rotation_plan(str(tmp_path), NOW) == []
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    assert ta.rotation_plan(str(tmp_path), NOW) == []

    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")])
    before = (tmp_path / ta.LIVE_NAME).read_bytes()
    assert ta.rotation_plan(str(tmp_path), NOW) == [
        "rotate scan_telemetry.jsonl: 1 row(s) of 2026-11 -> telemetry/, 1 row(s) stay live"]
    assert (tmp_path / ta.LIVE_NAME).read_bytes() == before
    assert not (tmp_path / "telemetry").exists()


def test_rotation_plan_names_a_leftover_and_the_archives_to_prune(tmp_path):
    (tmp_path / ta.ROTATING_NAME).write_text(
        json.dumps(_row("2026-10-01T15:00:00+00:00")) + "\n", encoding="utf-8")
    for month in ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]:
        _seed_archive(tmp_path, month)
    lines = ta.rotation_plan(str(tmp_path), NOW)
    assert lines[0].startswith("resume scan_telemetry.rotating.jsonl: 1 row(s) of 2026-10")
    assert lines[1:] == ["prune telemetry/scan_telemetry-2026-04.jsonl.gz"]
    assert (tmp_path / ta.ROTATING_NAME).exists()


def _write_leftover(data_dir, rows):
    (data_dir / ta.ROTATING_NAME).write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_a_torn_last_live_line_never_swallows_a_resumed_row(tmp_path):
    kept = _row("2026-12-01T15:00:00+00:00")
    _write_leftover(tmp_path, [_row("2026-11-30T15:00:00+00:00"), kept])
    (tmp_path / ta.LIVE_NAME).write_text(json.dumps(kept)[:20], encoding="utf-8")

    ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    assert _live(tmp_path) == [kept]
    assert not (tmp_path / ta.ROTATING_NAME).exists()


def test_a_leftover_is_resumed_without_a_settle_and_the_live_file_waits(tmp_path):
    old = _row("2026-10-30T15:00:00+00:00")
    kept = _row("2026-12-01T15:00:00+00:00")
    _write_leftover(tmp_path, [old, kept])
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    before = (tmp_path / ta.LIVE_NAME).read_bytes()
    waits = []

    report = ta.rotate(str(tmp_path), NOW, sleep=waits.append)

    assert waits == []
    assert report.archived_months == ["2026-10"]
    assert _archive(tmp_path, "2026-10") == [old]
    assert _archive(tmp_path, "2026-11") == []
    after = (tmp_path / ta.LIVE_NAME).read_bytes()
    assert after.startswith(before)
    assert [json.loads(line) for line in after[len(before):].splitlines()] == [kept]
    assert not (tmp_path / ta.ROTATING_NAME).exists()


def test_a_naive_now_is_read_as_utc_on_both_sides_of_a_month_boundary(tmp_path):
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    assert ta.rotation_plan(str(tmp_path), datetime(2026, 11, 30, 23, 30)) == []
    assert ta.rotation_plan(str(tmp_path), datetime(2026, 12, 1, 0, 30)) == [
        "rotate scan_telemetry.jsonl: 1 row(s) of 2026-11 -> telemetry/, 0 row(s) stay live"]


# -- V264-5: reading across months --------------------------------------------

def test_telemetry_rows_spans_archives_the_leftover_and_the_live_file(tmp_path):
    _seed_archive(tmp_path, "2026-10", [_row("2026-10-15T15:00:00+00:00")])
    _seed_archive(tmp_path, "2026-11", [{"type": "deploy", "at": "2026-11-20T09:00:00Z"}])
    (tmp_path / ta.ROTATING_NAME).write_text(
        json.dumps(_row("2026-11-30T15:00:00+00:00")) + "\n", encoding="utf-8")
    _write_live(tmp_path, [_row("2026-12-02T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")])

    rows = ta.telemetry_rows(data_dir=str(tmp_path))

    assert [row["at"] for row in rows] == [
        "2026-10-15T15:00:00+00:00", "2026-11-20T09:00:00Z", "2026-11-30T15:00:00+00:00",
        "2026-12-01T15:00:00+00:00", "2026-12-02T15:00:00+00:00"]


def test_since_picks_archives_by_month_without_filtering_rows(tmp_path):
    _seed_archive(tmp_path, "2026-10", [_row("2026-10-15T15:00:00+00:00")])
    _seed_archive(tmp_path, "2026-11", [_row("2026-11-02T15:00:00+00:00")])
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])

    since = datetime(2026, 11, 25, tzinfo=timezone.utc)
    ats = [row["at"] for row in ta.telemetry_rows(since, data_dir=str(tmp_path))]

    assert ats == ["2026-11-02T15:00:00+00:00", "2026-12-01T15:00:00+00:00"]


def test_a_row_in_two_places_is_returned_once(tmp_path):
    _seed_archive(tmp_path, "2026-11", [{"type": "deploy", "at": "2026-11-20T09:00:00Z"}])
    _write_live(tmp_path, [{"type": "deploy", "at": "2026-11-20T09:00:00+00:00"},
                           {"duration_s": 7}])
    rows = ta.telemetry_rows(data_dir=str(tmp_path))
    assert rows == [{"duration_s": 7}, {"type": "deploy", "at": "2026-11-20T09:00:00Z"}]


def test_an_unreadable_archive_is_skipped_with_a_warning(tmp_path, caplog):
    _seed_archive(tmp_path, "2026-11")
    path = ta.archive_path(str(tmp_path), "2026-11")
    with open(path, "wb") as handle:
        handle.write(b"not gzip at all")
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    with caplog.at_level("WARNING", logger=ta.__name__):
        rows = ta.telemetry_rows(data_dir=str(tmp_path))
    assert rows == [_row("2026-12-01T15:00:00+00:00")]
    assert "scan_telemetry-2026-11" in caplog.text


def test_an_archive_with_a_corrupt_body_is_skipped_with_a_warning(tmp_path, caplog):
    import gzip
    _seed_archive(tmp_path, "2026-11")
    path = ta.archive_path(str(tmp_path), "2026-11")
    text = (json.dumps(_row("2026-11-15T15:00:00+00:00")) + "\n") * 50
    body = bytearray(gzip.compress(text.encode("utf-8")))
    body[10] = 0xFF
    with open(path, "wb") as handle:
        handle.write(bytes(body))
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    with caplog.at_level("WARNING", logger=ta.__name__):
        rows = ta.telemetry_rows(data_dir=str(tmp_path))
    assert rows == [_row("2026-12-01T15:00:00+00:00")]
    assert "scan_telemetry-2026-11" in caplog.text


def test_telemetry_rows_defaults_to_the_configured_data_dir(tmp_path, monkeypatch):
    from swingbot import config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    assert ta.telemetry_rows() == [_row("2026-12-01T15:00:00+00:00")]
    assert [name for name, _m, _s in ta.archive_signature()] == [ta.LIVE_NAME]


def test_archive_signature_follows_every_file(tmp_path):
    assert ta.archive_signature(str(tmp_path / "nowhere")) == ()
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    first = ta.archive_signature(str(tmp_path))
    _seed_archive(tmp_path, "2026-11")
    second = ta.archive_signature(str(tmp_path))
    assert second != first
    assert [name for name, _m, _s in second] == [
        ta.LIVE_NAME, "telemetry/scan_telemetry-2026-11.jsonl.gz"]


# -- v264 final review: the live append is one write, a torn tail always heals --

def test_append_live_writes_the_whole_block_in_one_append_write(tmp_path, monkeypatch):
    live = str(tmp_path / ta.LIVE_NAME)
    _write_live(tmp_path, [_row("2026-12-01T10:00:00+00:00")])
    rows = [_row(f"2026-12-0{day}T15:00:00+00:00") for day in (2, 3, 4)]
    opened, writes = [], []
    real_open, real_write = os.open, os.write

    def spy_open(path, flags, *args):
        opened.append((path, flags))
        return real_open(path, flags, *args)

    def spy_write(fd, data):
        writes.append(bytes(data))
        return real_write(fd, data)

    monkeypatch.setattr(ta.os, "open", spy_open)
    monkeypatch.setattr(ta.os, "write", spy_write)
    assert ta._append_live(live, rows) == 3
    monkeypatch.undo()

    assert [path for path, _flags in opened] == [live]
    assert opened[0][1] & os.O_APPEND
    assert writes == ["".join(json.dumps(row) + "\n" for row in rows).encode("utf-8")]
    assert _live(tmp_path)[1:] == rows


def test_a_torn_live_tail_is_closed_even_when_no_row_is_fresh(tmp_path):
    kept = _row("2026-12-01T15:00:00+00:00")
    _write_leftover(tmp_path, [_row("2026-11-30T15:00:00+00:00"), kept])
    (tmp_path / ta.LIVE_NAME).write_text(
        json.dumps(kept) + "\n" + json.dumps(kept)[:20], encoding="utf-8")

    ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    assert (tmp_path / ta.LIVE_NAME).read_bytes().endswith(b"\n")
    with open(tmp_path / ta.LIVE_NAME, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(_row("2026-12-05T15:00:00+00:00")) + "\n")
    assert _live(tmp_path) == [kept, _row("2026-12-05T15:00:00+00:00")]


def test_append_live_leaves_an_intact_file_untouched_when_nothing_is_fresh(tmp_path):
    kept = _row("2026-12-01T15:00:00+00:00")
    _write_live(tmp_path, [kept])
    before = (tmp_path / ta.LIVE_NAME).read_bytes()
    assert ta._append_live(str(tmp_path / ta.LIVE_NAME), [kept]) == 0
    assert (tmp_path / ta.LIVE_NAME).read_bytes() == before


def test_rows_kept_counts_identical_kept_rows_once(tmp_path):
    kept = _row("2026-12-01T15:00:00+00:00")
    same = {**kept, "at": "2026-12-01T15:00:00Z"}
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00"), kept, same, kept,
                           _row("2026-12-02T15:00:00+00:00")])
    assert ta.rotation_plan(str(tmp_path), NOW) == [
        "rotate scan_telemetry.jsonl: 1 row(s) of 2026-11 -> telemetry/, 2 row(s) stay live"]

    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    assert report.rows_kept == 2
    assert _live(tmp_path) == [kept, _row("2026-12-02T15:00:00+00:00")]


# -- v264 final review: parsed archives cached on an archive-only signature ----

def _count_archive_reads(monkeypatch):
    reads = []
    real = ta.read_archive
    monkeypatch.setattr(ta, "read_archive", lambda path: reads.append(path) or real(path))
    return reads


def test_archive_only_signature_ignores_the_live_file_and_the_leftover(tmp_path):
    assert ta.archive_only_signature(str(tmp_path / "nowhere")) == ()
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    _write_leftover(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    assert ta.archive_only_signature(str(tmp_path)) == ()
    _seed_archive(tmp_path, "2026-10")
    first = ta.archive_only_signature(str(tmp_path))
    assert [name for name, _m, _s in first] == ["telemetry/scan_telemetry-2026-10.jsonl.gz"]
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00"), _row("2026-12-02T15:00:00+00:00")])
    assert ta.archive_only_signature(str(tmp_path)) == first


def test_cached_telemetry_rows_returns_what_telemetry_rows_returns(tmp_path):
    _seed_archive(tmp_path, "2026-10", [_row("2026-10-15T15:00:00+00:00"),
                                        _row("2026-10-16T15:00:00+00:00")])
    _seed_archive(tmp_path, "2026-11", [{"type": "deploy", "at": "2026-11-20T09:00:00Z"},
                                        _row("2026-11-30T15:00:00+00:00")])
    _write_leftover(tmp_path, [_row("2026-11-30T15:00:00+00:00"),        # already archived
                               _row("2026-11-30T15:00:00Z", late=True),
                               _row("2026-12-01T15:00:00+00:00")])
    _write_live(tmp_path, [{"type": "deploy", "at": "2026-11-20T09:00:00+00:00"},   # same row, other offset
                           _row("2026-12-01T15:00:00+00:00"), {"duration_s": 7},
                           _row("2026-10-16T15:00:00+00:00", tie=True)])
    expected = ta.telemetry_rows(data_dir=str(tmp_path))
    assert ta.cached_telemetry_rows(str(tmp_path)) == expected
    assert ta.cached_telemetry_rows(str(tmp_path)) == expected
    assert len(expected) == 8


def test_archives_are_not_re_read_when_only_the_live_file_changes(tmp_path, monkeypatch):
    _seed_archive(tmp_path, "2026-10")
    _seed_archive(tmp_path, "2026-11")
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    reads = _count_archive_reads(monkeypatch)

    assert len(ta.cached_telemetry_rows(str(tmp_path))) == 3
    assert len(reads) == 2
    with open(tmp_path / ta.LIVE_NAME, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(_row("2026-12-02T15:00:00+00:00")) + "\n")
    _write_leftover(tmp_path, [_row("2026-11-30T09:00:00+00:00")])

    rows = ta.cached_telemetry_rows(str(tmp_path))

    assert [row["at"][:10] for row in rows] == [
        "2026-10-15", "2026-11-15", "2026-11-30", "2026-12-01", "2026-12-02"]
    assert len(reads) == 2
    _seed_archive(tmp_path, "2026-09")
    assert len(ta.cached_telemetry_rows(str(tmp_path))) == 6
    assert len(reads) == 5


def test_a_caller_cannot_mutate_the_cached_archive_rows(tmp_path):
    _seed_archive(tmp_path, "2026-10")
    ta.cached_telemetry_rows(str(tmp_path)).clear()
    assert len(ta.cached_telemetry_rows(str(tmp_path))) == 1


def _deploy(at, component="bot"):
    return {"type": "deploy", "component": component, "at": at}


def _deploys(data_dir):
    return ta.read_archive(ta.deploys_path(str(data_dir)))


def test_deploys_path_layout():
    assert ta.deploys_path("data") == os.path.join("data", "telemetry", "deploys.jsonl.gz")


def test_prune_carries_deploy_markers_into_the_permanent_file(tmp_path):
    old_scan = _row("2026-01-10T15:00:00+00:00")
    late, early = _deploy("2026-01-20T09:00:00Z"), _deploy("2026-01-05T09:00:00+00:00", "admin")
    _seed_archive(tmp_path, "2026-01", [old_scan, late, early])
    _seed_archive(tmp_path, "2026-02", [_deploy("2026-02-03T09:00:00Z")])

    removed = ta.prune_archives(str(tmp_path), keep=1)

    assert removed == [ta.archive_path(str(tmp_path), "2026-01")]
    assert not os.path.exists(ta.archive_path(str(tmp_path), "2026-01"))
    assert _deploys(tmp_path) == [early, late]                  # scan rows are not carried
    assert _archive(tmp_path, "2026-02") == [_deploy("2026-02-03T09:00:00Z")]
    with open(ta.deploys_path(str(tmp_path)), "rb") as handle:
        assert handle.read()[4:8] == bytes(4)                   # gzip mtime=0


def test_a_month_without_deploy_markers_leaves_no_deploys_file(tmp_path):
    _seed_archive(tmp_path, "2026-01")
    _seed_archive(tmp_path, "2026-02")
    ta.prune_archives(str(tmp_path), keep=1)
    assert not os.path.exists(ta.deploys_path(str(tmp_path)))


def test_a_crash_after_the_carry_reruns_without_duplicates(tmp_path, monkeypatch):
    marker = _deploy("2026-01-20T09:00:00Z")
    _seed_archive(tmp_path, "2026-01", [marker, _row("2026-01-21T15:00:00+00:00")])
    _seed_archive(tmp_path, "2026-02")
    monkeypatch.setattr(ta.os, "remove", _crash)
    with pytest.raises(RuntimeError):
        ta.prune_archives(str(tmp_path), keep=1)
    monkeypatch.undo()
    assert _deploys(tmp_path) == [marker]
    assert os.path.exists(ta.archive_path(str(tmp_path), "2026-01"))
    before = os.stat(ta.deploys_path(str(tmp_path))).st_mtime_ns

    ta.prune_archives(str(tmp_path), keep=1)

    assert _deploys(tmp_path) == [marker]
    assert os.stat(ta.deploys_path(str(tmp_path))).st_mtime_ns == before   # nothing new: untouched
    assert not os.path.exists(ta.archive_path(str(tmp_path), "2026-01"))


def test_carried_markers_merge_with_earlier_ones_by_key(tmp_path):
    first = _deploy("2025-12-02T09:00:00Z")
    ta._write_gzip_atomic(ta.deploys_path(str(tmp_path)), [first])
    _seed_archive(tmp_path, "2026-01", [{**first, "at": "2025-12-02T09:00:00+00:00"},
                                        _deploy("2026-01-20T09:00:00Z")])
    _seed_archive(tmp_path, "2026-02")
    ta.prune_archives(str(tmp_path), keep=1)
    assert _deploys(tmp_path) == [first, _deploy("2026-01-20T09:00:00Z")]


def test_an_unreadable_month_is_not_pruned(tmp_path):
    _seed_archive(tmp_path, "2026-01")
    _seed_archive(tmp_path, "2026-02")
    path = ta.archive_path(str(tmp_path), "2026-01")
    with open(path, "wb") as handle:
        handle.write(b"not gzip at all")
    with pytest.raises((OSError, EOFError)):
        ta.prune_archives(str(tmp_path), keep=1)
    assert os.path.exists(path)


def test_the_deploys_file_is_never_a_month_and_never_pruned(tmp_path):
    ta._write_gzip_atomic(ta.deploys_path(str(tmp_path)), [_deploy("2025-01-02T09:00:00Z")])
    for month in ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]:
        _seed_archive(tmp_path, month)
    assert [m for m, _p in ta._archives(str(tmp_path))][0] == "2026-04"
    assert ta.rotation_plan(str(tmp_path), NOW) == []
    _write_live(tmp_path, [_row("2026-11-30T15:00:00+00:00")])
    assert ta.rotation_plan(str(tmp_path), NOW)[1:] == [
        "prune telemetry/scan_telemetry-2026-04.jsonl.gz"]

    report = ta.rotate(str(tmp_path), NOW, sleep=_no_sleep)

    assert [os.path.basename(p) for p in report.pruned] == ["scan_telemetry-2026-04.jsonl.gz"]
    assert _deploys(tmp_path) == [_deploy("2025-01-02T09:00:00Z")]
    assert ta.prune_archives(str(tmp_path), keep=1) and os.path.exists(ta.deploys_path(str(tmp_path)))


def test_telemetry_rows_keeps_deploy_markers_after_their_month_is_pruned(tmp_path):
    marker = _deploy("2026-01-20T09:00:00Z")
    _seed_archive(tmp_path, "2026-01", [marker, _row("2026-01-21T15:00:00+00:00")])
    _seed_archive(tmp_path, "2026-02", [_row("2026-02-21T15:00:00+00:00")])
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    ta.prune_archives(str(tmp_path), keep=1)

    rows = ta.telemetry_rows(data_dir=str(tmp_path))
    assert rows == [marker, _row("2026-02-21T15:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")]
    since = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert marker in ta.telemetry_rows(since, data_dir=str(tmp_path))
    assert ta.cached_telemetry_rows(str(tmp_path)) == rows


def test_cached_telemetry_rows_matches_with_a_deploys_file_present(tmp_path):
    marker = _deploy("2026-11-20T09:00:00Z")
    ta._write_gzip_atomic(ta.deploys_path(str(tmp_path)), [_deploy("2026-01-05T09:00:00Z"), marker])
    _seed_archive(tmp_path, "2026-11", [marker, _row("2026-11-30T15:00:00+00:00")])
    _write_leftover(tmp_path, [{**marker, "at": "2026-11-20T09:00:00+00:00"}])
    _write_live(tmp_path, [_deploy("2026-01-05T09:00:00+00:00"), _row("2026-12-01T15:00:00+00:00")])
    expected = ta.telemetry_rows(data_dir=str(tmp_path))
    assert len(expected) == 4
    assert ta.cached_telemetry_rows(str(tmp_path)) == expected


def test_signatures_follow_the_deploys_file(tmp_path):
    _seed_archive(tmp_path, "2026-11")
    before_all, before_archives = ta.archive_signature(str(tmp_path)), ta.archive_only_signature(str(tmp_path))
    ta._write_gzip_atomic(ta.deploys_path(str(tmp_path)), [_deploy("2026-01-05T09:00:00Z")])
    after = ta.archive_only_signature(str(tmp_path))
    assert ta.archive_signature(str(tmp_path)) != before_all and after != before_archives
    assert [name for name, _m, _s in after] == [
        "telemetry/scan_telemetry-2026-11.jsonl.gz", "telemetry/deploys.jsonl.gz"]


def test_cached_telemetry_rows_defaults_to_the_configured_data_dir(tmp_path, monkeypatch):
    from swingbot import config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    _write_live(tmp_path, [_row("2026-12-01T15:00:00+00:00")])
    assert ta.cached_telemetry_rows() == [_row("2026-12-01T15:00:00+00:00")]
