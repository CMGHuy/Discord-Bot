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

Then the newest ``KEEP_MONTHS`` (6) month archives are kept and older ones
pruned, except their deploy markers (rows with ``"type": "deploy"``, the
release history): before a month archive is deleted, its markers are merged
by row key into ``data/telemetry/deploys.jsonl.gz``, which is kept
permanently and never pruned. A crash between the merge and the delete
re-runs the merge harmlessly. Every reader includes that file.

Standard library only at import time: the perf scripts piped into the bot
container import this module without the rest of the package.
"""
from __future__ import annotations

import bisect
import gzip
import json
import logging
import os
import re
import tempfile
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterable

log = logging.getLogger(__name__)

LIVE_NAME = "scan_telemetry.jsonl"
ROTATING_NAME = "scan_telemetry.rotating.jsonl"
ARCHIVE_DIRNAME = "telemetry"
KEEP_MONTHS = 6
DEPLOYS_NAME = "deploys.jsonl.gz"   # permanent; _ARCHIVE_RE never matches it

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


def deploys_path(data_dir: str) -> str:
    """The permanent file of deploy markers carried out of pruned month archives."""
    return os.path.join(data_dir, ARCHIVE_DIRNAME, DEPLOYS_NAME)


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


def _is_deploy(row: dict) -> bool:
    return row.get("type") == "deploy"


def _carry_deploys(data_dir: str, paths: list[str]) -> int:
    """Merge the deploy markers of `paths` into the permanent deploys file by
    row key; returns rows newly written (0 = file untouched). An unreadable
    archive raises, so a month whose markers cannot be carried is never pruned."""
    markers = [row for path in paths for row in read_archive(path) if _is_deploy(row)]
    target = deploys_path(data_dir)
    existing = read_archive(target)
    fresh = _new_rows(markers, {row_key(row) for row in existing})
    if fresh:
        _write_gzip_atomic(target, sorted(existing + fresh, key=_sort_key))
    return len(fresh)


def _prune(data_dir: str, keep: int) -> tuple[list[str], int]:
    """Remove all but the newest `keep` archives, after carrying their deploy
    markers into the deploys file; (removed paths, bytes freed)."""
    _check_keep(keep)
    doomed = [path for _month, path in _archives(data_dir)[:-keep]]
    if doomed:
        _carry_deploys(data_dir, doomed)
    removed: list[str] = []
    freed = 0
    for path in doomed:
        freed += os.path.getsize(path)
        os.remove(path)
        removed.append(path)
    return removed, freed


def prune_archives(data_dir: str, keep: int = KEEP_MONTHS) -> list[str]:
    return _prune(data_dir, keep)[0]


# -- rotation --------------------------------------------------------------

@dataclass
class RotationReport:
    """What one rotation did; the all-default value means nothing happened."""
    archived_months: list[str] = field(default_factory=list)
    rows_archived: int = 0
    rows_kept: int = 0
    pruned: list[str] = field(default_factory=list)
    bytes: int = 0


def _current_month(now: datetime) -> str:
    aware = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return aware.astimezone(timezone.utc).strftime("%Y-%m")


def _split(rows: list[dict], current: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """Rows of closed months by month, and the rows that stay live (the current
    month, a future month from a skewed clock, or no datable `at`)."""
    closed: dict[str, list[dict]] = {}
    kept: list[dict] = []
    for row in rows:
        month = month_of(row)
        if month is not None and month < current:
            closed.setdefault(month, []).append(row)
        else:
            kept.append(row)
    return closed, kept


def _needs_rotation(live: str, current: str) -> bool:
    closed, _kept = _split(_read_jsonl(live)[0], current)
    return bool(closed)


def _claim(data_dir: str, current: str, settle_s: float,
           sleep: Callable[[float], None]) -> str | None:
    """The file to split: a leftover from an interrupted run, else the live file
    renamed once it holds a closed month's row; None when there is nothing."""
    rotating = os.path.join(data_dir, ROTATING_NAME)
    if os.path.exists(rotating):
        return rotating
    live = os.path.join(data_dir, LIVE_NAME)
    if not _needs_rotation(live, current):
        return None
    os.replace(live, rotating)
    sleep(settle_s)
    return rotating


def _merge_month(data_dir: str, month: str, rows: list[dict]) -> int:
    """Merge rows into the month's archive; returns rows newly written (0 = untouched)."""
    path = archive_path(data_dir, month)
    existing = read_archive(path)
    fresh = _new_rows(rows, {row_key(row) for row in existing})
    if fresh:
        _write_gzip_atomic(path, sorted(existing + fresh, key=_sort_key))
    return len(fresh)


def _ends_mid_line(path: str) -> bool:
    """Whether the file is non-empty and its last line has no newline (a torn append)."""
    try:
        with open(path, "rb") as handle:
            if handle.seek(0, os.SEEK_END) == 0:
                return False
            handle.seek(-1, os.SEEK_END)
            return handle.read(1) != b"\n"
    except FileNotFoundError:
        return False


def _append_block(path: str, data: bytes) -> None:
    """Append `data` through one O_APPEND fd, in one os.write where the OS allows,
    so a writer appending at the same moment cannot land inside the block."""
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o644)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
    finally:
        os.close(fd)


def _append_live(live: str, rows: list[dict]) -> int:
    """Append rows the live file does not already hold (a resumed run may have).

    A torn last line (a writer killed mid-append) is closed with a newline even
    when no row is fresh, so the next writer's row never glues onto it."""
    fresh = _new_rows(rows, {row_key(row) for row in _read_jsonl(live)[0]})
    lead = "\n" if _ends_mid_line(live) else ""
    block = lead + "".join(json.dumps(row) + "\n" for row in fresh)
    if block:
        _append_block(live, block.encode("utf-8"))
    return len(fresh)


def _finish(path: str) -> None:
    """Delete the leftover: the last step, after every archive is in place."""
    os.remove(path)


def _split_into_place(data_dir: str, rotating: str, current: str,
                      report: RotationReport) -> None:
    rows, bad = _read_jsonl(rotating)
    if bad:
        log.info("telemetry rotation dropped %d malformed line(s)", bad)
    closed, kept = _split(rows, current)
    for month in sorted(closed):
        written = _merge_month(data_dir, month, closed[month])
        if written:
            report.archived_months.append(month)
        report.rows_archived += written
    kept = _new_rows(kept, set())   # what stays live: identical rows land once
    _append_live(os.path.join(data_dir, LIVE_NAME), kept)
    report.rows_kept = len(kept)
    report.bytes += os.path.getsize(rotating)
    _finish(rotating)


def rotate(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS, settle_s: float = 5.0,
           sleep: Callable[[float], None] = time.sleep) -> RotationReport:
    """Archive closed months out of the live file, then prune to `keep` archives."""
    _check_keep(keep)
    report = RotationReport()
    current = _current_month(now)
    rotating = _claim(data_dir, current, settle_s, sleep)
    if rotating is not None:
        _split_into_place(data_dir, rotating, current, report)
    report.pruned, freed = _prune(data_dir, keep)
    report.bytes += freed
    return report


def _plan_split(data_dir: str, current: str) -> tuple[list[str], list[str]]:
    rotating = os.path.join(data_dir, ROTATING_NAME)
    resuming = os.path.exists(rotating)
    source = rotating if resuming else os.path.join(data_dir, LIVE_NAME)
    closed, kept = _split(_read_jsonl(source)[0], current)
    if not closed and not resuming:
        return [], []
    months = sorted(closed)
    count = sum(len(rows) for rows in closed.values())
    verb = "resume" if resuming else "rotate"
    line = (f"{verb} {os.path.basename(source)}: {count} row(s) of "
            f"{', '.join(months) or 'no closed month'} -> {ARCHIVE_DIRNAME}/, "
            f"{len(_new_rows(kept, set()))} row(s) stay live")
    return [line], months


def rotation_plan(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS) -> list[str]:
    """Human lines describing what `rotate` would do; empty when nothing. Reads only."""
    _check_keep(keep)
    lines, months = _plan_split(data_dir, _current_month(now))
    every = sorted({month for month, _path in _archives(data_dir)} | set(months))
    lines += [f"prune {ARCHIVE_DIRNAME}/scan_telemetry-{month}.jsonl.gz" for month in every[:-keep]]
    return lines


# -- reading across months -------------------------------------------------

def _default_data_dir() -> str:
    from swingbot import config  # lazy: the module stays stdlib-only at import
    return config.DATA_DIR


def _archive_rows(path: str) -> list[dict]:
    try:
        return read_archive(path)
    except (OSError, EOFError, UnicodeDecodeError, zlib.error):
        log.warning("skipping unreadable telemetry archive %s", path, exc_info=True)
        return []


def _stored_paths(root: str, floor: str = "") -> list[str]:
    """Month archives from `floor` on, oldest first, then the deploys file when
    it exists (whatever `floor`: it is small and holds markers older than any
    kept month)."""
    months = [path for month, path in _archives(root) if month >= floor]
    deploys = deploys_path(root)
    return months + [deploys] if os.path.exists(deploys) else months


def telemetry_rows(since: datetime | None = None, *, data_dir: str | None = None) -> list[dict]:
    """Rows across the monthly archives, the deploys file, a rotation leftover
    and the live file.

    `since` picks which archives to open (months >= its UTC month; None = all;
    the deploys file is always read); it does not filter rows, callers filter
    by `at`. Rows are de-duplicated by `row_key` and sorted stably by the
    normalised `at` (rows without one first).
    """
    root = data_dir or _default_data_dir()
    floor = "" if since is None else _current_month(since)
    rows: list[dict] = []
    for path in _stored_paths(root, floor):
        rows.extend(_archive_rows(path))
    for name in (ROTATING_NAME, LIVE_NAME):
        rows.extend(_read_jsonl(os.path.join(root, name))[0])
    return sorted(_new_rows(rows, set()), key=_sort_key)


def _stat_entries(named: list[tuple[str, str]]) -> tuple:
    entries = []
    for name, path in named:
        try:
            stat = os.stat(path)
        except FileNotFoundError:
            continue
        entries.append((name, stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


def _archive_names(root: str) -> list[tuple[str, str]]:
    return [(f"{ARCHIVE_DIRNAME}/{os.path.basename(path)}", path) for path in _stored_paths(root)]


def archive_signature(data_dir: str | None = None) -> tuple:
    """(name, mtime_ns, size) of the live file, a leftover, every archive and
    the deploys file that exist."""
    root = data_dir or _default_data_dir()
    named = [(name, os.path.join(root, name)) for name in (LIVE_NAME, ROTATING_NAME)]
    return _stat_entries(named + _archive_names(root))


def archive_only_signature(data_dir: str | None = None) -> tuple:
    """(name, mtime_ns, size) of every archive and the deploys file: unlike
    `archive_signature` it ignores the live file and a leftover, so a scan's
    append leaves it unchanged."""
    return _stat_entries(_archive_names(data_dir or _default_data_dir()))


# -- cached reading for the long-lived admin process -------------------------

@dataclass(frozen=True)
class _ArchiveCache:
    """Every archive's rows, de-duplicated and sorted, with their sort keys and
    the rows by month (to find the overlap with the live side)."""
    key: tuple
    rows: list[dict]
    sort_keys: list[str]
    by_month: dict[str | None, list[dict]]


#: One entry, replaced whole (a single assignment, so a concurrent reader sees
#: either the old cache or the new one, never a mix).
_ARCHIVE_CACHE: dict = {"entry": None}


def _build_archive_cache(root: str, key: tuple) -> _ArchiveCache:
    rows: list[dict] = []
    for path in _stored_paths(root):
        rows.extend(_archive_rows(path))
    rows = sorted(_new_rows(rows, set()), key=_sort_key)
    sort_keys = [_sort_key(row) for row in rows]
    by_month: dict[str | None, list[dict]] = {}
    for row, sort_key in zip(rows, sort_keys):
        by_month.setdefault(sort_key[:7] or None, []).append(row)
    return _ArchiveCache(key, rows, sort_keys, by_month)


def _archive_cache(root: str) -> _ArchiveCache:
    key = (root, archive_only_signature(root))
    entry = _ARCHIVE_CACHE["entry"]
    if entry is None or entry.key != key:
        entry = _build_archive_cache(root, key)
        _ARCHIVE_CACHE["entry"] = entry
    return entry


def _live_side(root: str, cache: _ArchiveCache) -> list[dict]:
    """Leftover then live rows not already archived, sorted; only the months
    these rows fall in are checked against the archives."""
    rows: list[dict] = []
    for name in (ROTATING_NAME, LIVE_NAME):
        rows.extend(_read_jsonl(os.path.join(root, name))[0])
    months = {month_of(row) for row in rows} - {None}
    seen = {row_key(row) for month in months for row in cache.by_month.get(month, ())}
    return sorted(_new_rows(rows, seen), key=_sort_key)


def _merge_sorted(cache: _ArchiveCache, fresh: list[dict]) -> list[dict]:
    """Insert sorted `fresh` rows into the sorted archive rows; on a tie the
    archive row comes first, as in telemetry_rows' stable sort."""
    merged: list[dict] = []
    start = 0
    for row in fresh:
        end = bisect.bisect_right(cache.sort_keys, _sort_key(row), lo=start)
        merged.extend(cache.rows[start:end])
        merged.append(row)
        start = end
    merged.extend(cache.rows[start:])
    return merged


def cached_telemetry_rows(data_dir: str | None = None) -> list[dict]:
    """`telemetry_rows(data_dir=...)` over every month, for a long-lived process.

    The parsed archives are cached per `archive_only_signature`, so a call reads
    only the leftover and the live file (a scan's append never re-decompresses
    the archives) and de-duplicates only their overlap with the archives.
    Returns a new list; the row dicts are shared with the cache, read-only."""
    root = data_dir or _default_data_dir()
    cache = _archive_cache(root)
    return _merge_sorted(cache, _live_side(root, cache))
