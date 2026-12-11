"""scripts/ops/archive_legacy_data.py: dry run lists; apply archives, verifies, deletes."""
import ast
import gzip
import importlib.util
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ops" / "archive_legacy_data.py"
_spec = importlib.util.spec_from_file_location("archive_legacy_data", SCRIPT)
arch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(arch)


@pytest.fixture
def root(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for name, size in [("trades.json", 300), ("journal.json", 200), ("account.json", 100),
                       ("trades.json.bak-20260805-153319", 50),
                       ("account.json.predeploy-20260806-080147", 40),
                       ("journal.json.recover-20260805-183128", 30)]:
        (data / name).write_bytes(b"j" * size)
    backup = data / "_backup_20260803_oom" / "nested"
    backup.mkdir(parents=True)
    (backup / "trades.json").write_bytes(b"b" * 20)
    (data / "_backup_20260804_184303_prereconcile").mkdir()
    (data / "_backup_20260804_184303_prereconcile" / "state.json").write_bytes(b"s" * 10)
    # out of scope: must survive every run
    for name in ("watchlist.json", "plans.json.bak-20260805-153319", "state.json.bak-20260806-150045"):
        (data / name).write_bytes(b"k")
    (data / "_backup_20260901_other").mkdir()
    return tmp_path


def _survivors(root):
    data = root / "data"
    return sorted(p.name for p in data.iterdir())


def test_legacy_paths_are_the_three_names_their_copies_and_the_august_folders(root):
    names = [p.relative_to(root).as_posix() for p in arch.legacy_paths(root)]
    assert names == sorted([
        "data/_backup_20260803_oom", "data/_backup_20260804_184303_prereconcile",
        "data/account.json", "data/account.json.predeploy-20260806-080147",
        "data/journal.json", "data/journal.json.recover-20260805-183128",
        "data/trades.json", "data/trades.json.bak-20260805-153319"])


def test_expected_sizes_list_every_file_inside_the_folders(root):
    sizes = arch.expected_sizes(root, arch.legacy_paths(root))
    assert sizes["data/_backup_20260803_oom/nested/trades.json"] == 20
    assert sizes["data/trades.json"] == 300 and len(sizes) == 8


def test_dry_run_lists_and_touches_nothing(root, capsys):
    before = _survivors(root)
    assert arch.main(["--dry-run", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "data/trades.json" in out and "8 path(s), 8 file(s), 750 bytes" in out
    assert _survivors(root) == before and not (root / arch.ARCHIVE_REL).exists()


def test_apply_archives_verifies_and_deletes(root):
    expected = arch.expected_sizes(root, arch.legacy_paths(root))
    assert arch.main(["--apply", "--root", str(root)]) == 0
    archive = root / arch.ARCHIVE_REL
    with tarfile.open(archive, "r:gz") as tar:
        members = {m.name: m.size for m in tar.getmembers() if m.isfile()}
    assert members == expected
    assert _survivors(root) == ["_backup_20260901_other", "plans.json.bak-20260805-153319",
                                "state.json.bak-20260806-150045", "watchlist.json"]
    assert not archive.with_name(archive.name + ".tmp").exists()


def test_rerun_after_apply_is_a_no_op(root, capsys):
    assert arch.main(["--apply", "--root", str(root)]) == 0
    archive = root / arch.ARCHIVE_REL
    stamp = archive.stat().st_mtime_ns
    assert arch.main(["--apply", "--root", str(root)]) == 0
    assert "nothing to archive" in capsys.readouterr().out
    assert archive.stat().st_mtime_ns == stamp


def test_a_truncated_archive_deletes_nothing_and_exits_non_zero(root, monkeypatch):
    real_write = arch._write_archive

    def truncating(root_dir, paths, target):
        real_write(root_dir, paths, target)
        data = target.read_bytes()
        target.write_bytes(data[: len(data) // 2])
    monkeypatch.setattr(arch, "_write_archive", truncating)
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert _survivors(root) == before
    archive = root / arch.ARCHIVE_REL
    assert not archive.exists() and not archive.with_name(archive.name + ".tmp").exists()


def _corrupt_after_write(monkeypatch, damage):
    """Let the real writer run, then rewrite the temp archive through damage(bytes) -> bytes."""
    real_write = arch._write_archive

    def corrupting(root_dir, paths, target):
        real_write(root_dir, paths, target)
        target.write_bytes(damage(target.read_bytes()))
    monkeypatch.setattr(arch, "_write_archive", corrupting)


def _flip_content_byte(raw):
    """Same names and sizes, valid gzip, one byte of data/trades.json changed."""
    tar_bytes = bytearray(gzip.decompress(raw))
    tar_bytes[tar_bytes.index(b"j" * 300)] ^= 0x01
    return gzip.compress(bytes(tar_bytes))


def _flip_crc_byte(raw):
    """Damage the gzip CRC trailer, which only a read to the end of the stream checks."""
    return raw[:-8] + bytes([raw[-8] ^ 0x01]) + raw[-7:]


@pytest.mark.parametrize("damage", [_flip_content_byte, _flip_crc_byte])
def test_a_same_size_corruption_deletes_nothing_and_exits_non_zero(root, monkeypatch, damage):
    _corrupt_after_write(monkeypatch, damage)
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert _survivors(root) == before
    assert list((root / arch.ARCHIVE_REL).parent.iterdir()) == []


def test_a_failing_write_leaves_no_temp_file_and_deletes_nothing(root, monkeypatch, capsys):
    def failing(root_dir, paths, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"half")
        raise OSError("disk full")
    monkeypatch.setattr(arch, "_write_archive", failing)
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert "disk full" in capsys.readouterr().err
    assert _survivors(root) == before
    assert list((root / arch.ARCHIVE_REL).parent.iterdir()) == []


def test_the_archive_and_its_directories_are_synced_before_anything_is_deleted(root, monkeypatch):
    events = []
    real_replace, real_delete = arch.os.replace, arch._delete
    monkeypatch.setattr(arch.os, "fsync", lambda fd: events.append("fsync file"))
    monkeypatch.setattr(arch.os, "replace", lambda a, b: (events.append("replace"), real_replace(a, b)))
    monkeypatch.setattr(arch, "_fsync_dir", lambda d: events.append(f"fsync dir {d.name}"))
    monkeypatch.setattr(arch, "_delete", lambda paths: (events.append("delete"), real_delete(paths)))
    assert arch.main(["--apply", "--root", str(root)]) == 0
    assert events == ["fsync file", "replace", "fsync dir legacy", "fsync dir backups",
                      f"fsync dir {root.name}", "delete"]


@pytest.mark.parametrize("failing", ["_fsync_file", "_fsync_dir"])
def test_a_failing_sync_deletes_nothing_and_exits_non_zero(root, monkeypatch, failing):
    def fail(path):
        raise OSError("sync failed")
    monkeypatch.setattr(arch, failing, fail)
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert _survivors(root) == before
    archive = root / arch.ARCHIVE_REL
    assert not archive.with_name(archive.name + ".tmp").exists()


def test_verify_reports_missing_and_mismatched_files(tmp_path):
    (tmp_path / "data").mkdir()
    src = tmp_path / "data" / "a.json"
    src.write_bytes(b"x" * 5)
    archive = tmp_path / "t.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(src, arcname="data/a.json")
    assert arch.verify(archive, {"data/a.json": 5}, tmp_path) == []
    problems = arch.verify(archive, {"data/a.json": 6, "data/b.json": 1}, tmp_path)
    assert any("size mismatch: data/a.json" in p for p in problems)
    assert any("missing from archive: data/b.json" in p for p in problems)
    src.write_bytes(b"y" * 5)
    assert arch.verify(archive, {"data/a.json": 5}, tmp_path) == ["content mismatch: data/a.json"]


def test_verify_reports_an_archive_that_does_not_open(tmp_path):
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a gzip stream")
    assert arch.verify(bad, {"data/a.json": 1}, tmp_path)[0].startswith("archive does not open")


def test_an_existing_archive_is_never_overwritten(root):
    archive = root / arch.ARCHIVE_REL
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"older archive")
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert archive.read_bytes() == b"older archive" and _survivors(root) == before


@pytest.mark.parametrize("argv", [[], ["--dry-run", "--apply"]])
def test_exactly_one_mode_is_required(argv):
    with pytest.raises(SystemExit) as exc:
        arch.main(argv)
    assert exc.value.code == 2


def test_the_script_is_stdlib_only():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    modules = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names}
    modules |= {node.module.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module}
    assert "swingbot" not in modules
    assert modules <= {"__future__", "argparse", "hashlib", "os", "shutil", "sys", "tarfile",
                       "zlib", "pathlib", "typing"}
