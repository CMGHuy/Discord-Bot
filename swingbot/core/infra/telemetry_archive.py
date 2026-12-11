"""Monthly archives of the append-only scan telemetry stream (v264).

``data/scan_telemetry.jsonl`` is appended to by every container on every
write (``scanning/telemetry.py`` and ``infra/deploy_marker.py`` open it in
append mode each time), so it is never rewritten in place. A rotation:

1. renames the live file to ``scan_telemetry.rotating.jsonl`` (atomic; the
   writers' next open creates a fresh live file);
2. waits ``settle_s`` for any append handle still open on the old file;
3. splits the renamed file: rows of closed months are merged by row key into
   ``data/telemetry/scan_telemetry-YYYY-MM.jsonl.gz`` (temp file, fsync,
   ``os.replace``); rows of the current month go back to the live file;
4. deletes the renamed file last.

A crash at any step leaves the renamed file and the next run resumes from it;
merging by key keeps the resume and any rerun free of duplicates.

Standard library only at import time: the perf scripts piped into the bot
container import this module without the rest of the package.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterable

log = logging.getLogger(__name__)

LIVE_NAME = "scan_telemetry.jsonl"
ROTATING_NAME = "scan_telemetry.rotating.jsonl"
ARCHIVE_DIRNAME = "telemetry"
KEEP_MONTHS = 6

_ARCHIVE_RE = re.compile(r"^scan_telemetry-(\d{4}-\d{2})\.jsonl\.gz$")


# -- row identity ----------------------------------------------------------

def normalise_at(at: str) -> str:
    """`at` as UTC ISO-8601 with microseconds and ``+00:00`` (naive = UTC).

    Raises ValueError for text that is not an ISO timestamp."""
    parsed = datetime.fromisoformat(at.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _normalised(row: dict) -> str | None:
    at = row.get("at")
    if not isinstance(at, str) or not at:
        return None
    try:
        return normalise_at(at)
    except ValueError:
        return None


def row_key(row: dict) -> str:
    """The merge key: the whole row, `at` normalised, as canonical JSON."""
    norm = _normalised(row)
    keyed = {**row, "at": norm} if norm else row
    return json.dumps(keyed, sort_keys=True, separators=(",", ":"), default=str)


def month_of(row: dict) -> str | None:
    """``YYYY-MM`` of the row's normalised UTC `at`; None when it has none."""
    norm = _normalised(row)
    return norm[:7] if norm else None


def _sort_key(row: dict) -> str:
    return _normalised(row) or ""


def _new_rows(rows: Iterable[dict], seen: set[str]) -> list[dict]:
    """Rows whose key is not in `seen`, de-duplicated among themselves; `seen` grows."""
    fresh = []
    for row in rows:
        key = row_key(row)
        if key not in seen:
            seen.add(key)
            fresh.append(row)
    return fresh


# -- files -----------------------------------------------------------------

def archive_path(data_dir: str, month: str) -> str:
    return os.path.join(data_dir, ARCHIVE_DIRNAME, f"scan_telemetry-{month}.jsonl.gz")


def _parse_lines(lines: Iterable[str]) -> tuple[list[dict], int]:
    """JSON-object rows and the count of malformed lines; blank lines are neither."""
    rows: list[dict] = []
    bad = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def _read_jsonl(path: str) -> tuple[list[dict], int]:
    """Rows of a plain JSONL file and its malformed-line count; missing = empty."""
    try:
        with open(path, encoding="utf-8") as handle:
            return _parse_lines(handle)
    except FileNotFoundError:
        return [], 0


def read_archive(path: str) -> list[dict]:
    """Rows of one gzip archive; missing = empty, a corrupt archive raises."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            return _parse_lines(handle)[0]
    except FileNotFoundError:
        return []


def _archives(data_dir: str) -> list[tuple[str, str]]:
    """(month, path) of every archive under ``data_dir/telemetry``, oldest first."""
    folder = os.path.join(data_dir, ARCHIVE_DIRNAME)
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return sorted((match.group(1), os.path.join(folder, name))
                  for name in names if (match := _ARCHIVE_RE.match(name)))


def _remove_quietly(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _write_gzip_atomic(path: str, rows: list[dict]) -> None:
    """Write rows to `path` as gzip JSONL via a temp file, fsync and os.replace."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
                for row in rows:
                    packed.write((json.dumps(row) + "\n").encode("utf-8"))
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, path)
    except BaseException:
        _remove_quietly(tmp)
        raise


# -- pruning ---------------------------------------------------------------

def _check_keep(keep: int) -> None:
    if keep < 1:
        raise ValueError(f"keep must be at least 1, got {keep}")


def _prune(data_dir: str, keep: int) -> tuple[list[str], int]:
    """Remove all but the newest `keep` archives; (removed paths, bytes freed)."""
    _check_keep(keep)
    removed: list[str] = []
    freed = 0
    for _month, path in _archives(data_dir)[:-keep]:
        freed += os.path.getsize(path)
        os.remove(path)
        removed.append(path)
    return removed, freed


def prune_archives(data_dir: str, keep: int = KEEP_MONTHS) -> list[str]:
    return _prune(data_dir, keep)[0]
