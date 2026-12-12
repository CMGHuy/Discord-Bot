#!/usr/bin/env python3
"""v264: archive the legacy JSON files once, verify the archive, then delete the loose copies.

    sudo python3 scripts/ops/archive_legacy_data.py --dry-run
    sudo python3 scripts/ops/archive_legacy_data.py --apply

Archives data/{trades,journal,account}.json, every copy of them
(data/<name>.json.*: .bak-, .predeploy-, .recover-) and the data/_backup_202608*
folders into backups/legacy/legacy-data-2026-12.tar.gz. Every store has been
Postgres-only since v116; tests/infra/test_no_legacy_json_readers.py proves no
code reads these files. Before anything is deleted the archive is verified (it
reads to the end of the gzip stream and every file is in it with the size and
SHA-256 of the copy on disk) and synced to disk; any failure to write, verify or
sync deletes nothing and exits 1, and an existing archive is never overwritten.
A rerun after --apply finds nothing and exits 0. Stdlib only: runs under the
host's python3.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tarfile
import zlib
from pathlib import Path
from typing import BinaryIO, Mapping, Sequence

ARCHIVE_REL = "backups/legacy/legacy-data-2026-12.tar.gz"
LEGACY_NAMES = ("trades.json", "journal.json", "account.json")
BACKUP_DIR_GLOB = "_backup_202608*"
DEFAULT_ROOT = Path(__file__).resolve().parents[2]
_CHUNK = 1 << 20


def legacy_paths(root: Path) -> list[Path]:
    """The loose legacy files and folders under root/data, sorted; empty when none are left."""
    data = Path(root) / "data"
    if not data.is_dir():
        return []
    found: set[Path] = set()
    for name in LEGACY_NAMES:
        found.update(p for p in data.glob(name) if p.is_file())
        found.update(p for p in data.glob(f"{name}.*") if p.is_file())
    found.update(p for p in data.glob(BACKUP_DIR_GLOB) if p.is_dir())
    return sorted(found)


def _files_under(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.rglob("*") if p.is_file())


def expected_sizes(root: Path, paths: Sequence[Path]) -> dict[str, int]:
    """Archive member name (relative to root, POSIX) -> size, for every file to archive."""
    return {p.relative_to(root).as_posix(): p.stat().st_size
            for path in paths for p in _files_under(path)}


def _digest(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    while chunk := stream.read(_CHUNK):
        digest.update(chunk)
    return digest.hexdigest()


def _file_digest(path: Path) -> str:
    with open(path, "rb") as stream:
        return _digest(stream)


def _read_archive(archive: Path) -> dict[str, tuple[int, str]]:
    """Member name -> (size, SHA-256) of every file, reading the whole gzip stream."""
    with tarfile.open(archive, "r:gz") as tar:
        members = {m.name: (m.size, _digest(tar.extractfile(m))) for m in tar if m.isfile()}
        while tar.fileobj.read(_CHUNK):  # gzip checks its CRC only at end of stream
            pass
    return members


def _problem(name: str, size: int, member: tuple[int, str] | None, root: Path) -> str | None:
    if member is None:
        return f"missing from archive: {name}"
    if member[0] != size:
        return f"size mismatch: {name} archive={member[0]} disk={size}"
    if member[1] != _file_digest(root / name):
        return f"content mismatch: {name}"
    return None


def verify(archive: Path, expected: Mapping[str, int], root: Path) -> list[str]:
    """Problems found; empty means every expected file is in the archive, equal to root's copy."""
    try:
        members = _read_archive(archive)
    except (OSError, EOFError, tarfile.TarError, zlib.error) as exc:
        return [f"archive does not open: {type(exc).__name__}: {exc}"]
    found = (_problem(name, size, members.get(name), root) for name, size in sorted(expected.items()))
    return [problem for problem in found if problem]


def _write_archive(root: Path, paths: Sequence[Path], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w:gz") as tar:
        for path in paths:
            tar.add(path, arcname=path.relative_to(root).as_posix())


def _fsync_file(path: Path) -> None:
    with open(path, "rb+") as stream:
        os.fsync(stream.fileno())


def _fsync_dir(path: Path) -> None:
    """Make the entries of a directory durable; POSIX only (Windows cannot open one)."""
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _store_archive(root: Path, paths: Sequence[Path], expected: Mapping[str, int]) -> list[str]:
    """Write, sync, verify and rename the archive; problems mean nothing may be deleted."""
    archive = root / ARCHIVE_REL
    tmp = archive.with_name(archive.name + ".tmp")
    try:
        _write_archive(root, paths, tmp)
        _fsync_file(tmp)
        problems = verify(tmp, expected, root)
        if not problems:
            os.replace(tmp, archive)
            # backups/legacy, backups and root: covers any parent the write created
            for directory in (archive.parent, archive.parent.parent, root):
                _fsync_dir(directory)
        return problems
    except Exception as exc:
        return [f"archiving failed: {type(exc).__name__}: {exc}"]
    finally:
        tmp.unlink(missing_ok=True)


def _delete(paths: Sequence[Path]) -> None:
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def _dry_run(root: Path, paths: Sequence[Path]) -> int:
    sizes = expected_sizes(root, paths)
    for path in paths:
        print(f"would archive {path.relative_to(root).as_posix()}{'/' if path.is_dir() else ''}")
    print(f"{len(paths)} path(s), {len(sizes)} file(s), {sum(sizes.values())} bytes -> {ARCHIVE_REL}")
    return 0


def _apply(root: Path, paths: Sequence[Path]) -> int:
    archive = root / ARCHIVE_REL
    if archive.exists():
        print(f"refusing: {ARCHIVE_REL} already exists; move it aside first", file=sys.stderr)
        return 1
    expected = expected_sizes(root, paths)
    problems = _store_archive(root, paths, expected)
    if problems:
        print("verification failed, nothing deleted:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    _delete(paths)
    print(f"archived {len(expected)} file(s), {sum(expected.values())} bytes to {ARCHIVE_REL}; "
          f"deleted {len(paths)} path(s)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Archive the legacy JSON files once, then delete them.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="list what would be archived")
    mode.add_argument("--apply", action="store_true", help="archive, verify, then delete")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="project root (default: this checkout)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    paths = legacy_paths(root)
    if not paths:
        print("nothing to archive")
        return 0
    return _dry_run(root, paths) if args.dry_run else _apply(root, paths)


if __name__ == "__main__":
    raise SystemExit(main())
