import json

from swingbot import config
from swingbot.core.infra import deploy_marker as marker


def test_boot_markers_append_to_the_existing_telemetry_stream(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    marker.record_boot("bot")
    marker.record_boot("admin")
    assert [row["component"] for row in marker.read_markers()] == ["bot", "admin"]


def test_marker_has_versions_and_unrelated_rows_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    path = tmp_path / "scan_telemetry.jsonl"
    path.write_text(json.dumps({"duration_s": 4}) + "\n{broken\n", encoding="utf-8")
    marker.record_boot("bot")
    row = marker.read_markers()[0]
    assert row["ui"] and row["bot"]
    assert row["at"].endswith("Z")


def test_write_failure_never_blocks_startup(monkeypatch):
    monkeypatch.setattr(marker, "_append", lambda _row: (_ for _ in ()).throw(OSError("read-only")))
    marker.record_boot("bot")


def _seed_archive(data_dir, month, rows):
    from swingbot.core.infra import telemetry_archive as ta
    ta._write_gzip_atomic(ta.archive_path(str(data_dir), month), rows)


def test_markers_of_an_archived_month_are_still_read(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    old = {"type": "deploy", "component": "bot", "bot": "2.10.0", "at": "2026-09-01T10:00:00Z"}
    _seed_archive(tmp_path, "2026-09", [old, {"duration_s": 4, "at": "2026-09-01T11:00:00+00:00"}])
    marker.record_boot("admin")
    rows = marker.read_markers()
    assert rows[0] == old
    assert [row["component"] for row in rows] == ["bot", "admin"]


def test_markers_are_parsed_once_until_a_file_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    marker.record_boot("bot")
    calls = []
    real = marker.cached_telemetry_rows
    monkeypatch.setattr(marker, "cached_telemetry_rows",
                        lambda *a, **kw: calls.append(1) or real(*a, **kw))
    for _ in range(20):
        assert len(marker.read_markers()) == 1
    assert len(calls) == 1
    marker.record_boot("admin")
    assert len(marker.read_markers()) == 2
    assert len(calls) == 2


def test_a_caller_cannot_mutate_the_cached_list(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    marker.record_boot("bot")
    marker.read_markers().clear()
    assert len(marker.read_markers()) == 1


def test_a_new_boot_marker_never_re_reads_the_archives(tmp_path, monkeypatch):
    from swingbot.core.infra import telemetry_archive as ta
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    old = {"type": "deploy", "component": "bot", "bot": "2.10.0", "at": "2026-09-01T10:00:00Z"}
    _seed_archive(tmp_path, "2026-09", [old])
    reads = []
    real = ta.read_archive
    monkeypatch.setattr(ta, "read_archive", lambda path: reads.append(path) or real(path))
    assert marker.read_markers() == [old]
    marker.record_boot("admin")
    marker.record_boot("bot")
    assert [row["component"] for row in marker.read_markers()] == ["bot", "admin", "bot"]
    assert len(reads) == 1
