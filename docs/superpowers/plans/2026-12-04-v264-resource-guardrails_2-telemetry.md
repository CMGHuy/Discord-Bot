# v264 — Resource guardrails, part 2: telemetry rotation and its readers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V264-4, V264-4b, V264-5, V264-6 (V264-7 lives in
[`_2b-telemetry-reports.md`](2026-12-04-v264-resource-guardrails_2b-telemetry-reports.md),
split out only for the 1500-line cap): the crash-safe, append-safe monthly rotation of
`data/scan_telemetry.jsonl` into `data/telemetry/scan_telemetry-YYYY-MM.jsonl.gz`
(rename, settle, split, merge by row key, prune to six archives), the one
reader `telemetry_rows(since)` that spans archives, a rotation leftover and
the live file, and every reader that needs more than the current month moved
onto it: `recent_telemetry`, `deploy_marker.read_markers`, the release-window
reader behind the admin `/versions` page (the three perf/soak scripts follow in part 2b).

Shared decisions for this part (they implement the index's Handoff):

- `swingbot/core/infra/telemetry_archive.py` imports **only the standard
  library at module level**. The perf scripts are piped into the bot
  container with `python -` and must stay runnable without the package; the
  `config.DATA_DIR` default is imported lazily inside `telemetry_rows`.
- `since` chooses **which archives to open** (months `>= since`'s UTC month);
  it never filters rows. The live file and a rotation leftover are always read
  whole. Callers filter by `at` as they already do.
- Rows are written back to archives and to the live file **in their original
  form** (`at` untouched); only the merge key and the month bucket use the
  normalised `at`.
- No broad `except Exception` in new code: handlers name `OSError`,
  `EOFError`, `ValueError` (the swallowed-handler ratchet only counts
  `Exception`), and a skipped archive is logged with `exc_info=True`.

---

### Task V264-4: Telemetry archive files: row identity, gzip archives, prune

**Model:** sonnet — a new stdlib-only module against a contract fixed in the ledger; the normalisation and merge-key rules are given exactly below.

V264-4 was split at 20 KB: this task builds the row identity, the archive
file layer and the pruning; V264-4b adds the rotation itself (rename,
settle, split, merge, resume) and `rotation_plan` to the same module.

**Files:**
- Create: `swingbot/core/infra/telemetry_archive.py`
- Create: `tests/infra/test_telemetry_archive.py` (suite `infra`, joins by directory)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces (V264-4b, V264-5 extend the module; V264-8 consumes it):
  `LIVE_NAME = "scan_telemetry.jsonl"`, `ROTATING_NAME = "scan_telemetry.rotating.jsonl"`,
  `ARCHIVE_DIRNAME = "telemetry"`, `KEEP_MONTHS = 6`;
  `normalise_at(at: str) -> str`; `row_key(row: dict) -> str`; `month_of(row: dict) -> str | None`;
  `archive_path(data_dir: str, month: str) -> str`; `read_archive(path: str) -> list[dict]`;
  `prune_archives(data_dir: str, keep: int = KEEP_MONTHS) -> list[str]` (removed paths).
  Private helpers reused by V264-4b and V264-5 inside the module:
  `_normalised(row)`, `_sort_key(row) -> str`, `_new_rows(rows, seen: set[str]) -> list[dict]`,
  `_parse_lines(lines) -> tuple[list[dict], int]`, `_read_jsonl(path) -> tuple[list[dict], int]`,
  `_archives(data_dir) -> list[tuple[str, str]]` (oldest first), `_write_gzip_atomic(path, rows)`,
  `_check_keep(keep)`, `_prune(data_dir, keep) -> tuple[list[str], int]` (paths, bytes freed).

Behaviour fixed here:
- `normalise_at`: `Z` and `+00:00` are the same instant, a naive stamp is
  UTC, any other offset is converted; output always has microseconds and
  `+00:00`. Text that is not ISO raises `ValueError`.
- `row_key`: the whole row with `at` replaced by its normalised value,
  `json.dumps(..., sort_keys=True, separators=(",", ":"), default=str)`. A row
  with no datable `at` keys on itself unchanged.
- `read_archive`: a missing archive is `[]`; a corrupt one (truncated gzip)
  **raises** (`EOFError` / `OSError`) — the merge in V264-4b must never write
  over an archive it could not read.
- Archives are written with `gzip.GzipFile(..., mtime=0)` through a temp file
  in the same folder, `fsync`, then `os.replace`, so identical content gives
  identical bytes and a reader never sees a torn archive.
- `prune_archives` keeps the newest `keep` archives by month name, ignores
  every other file in `data/telemetry/`, and rejects `keep < 1`.

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_telemetry_archive.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: FAIL at collection with `ImportError: cannot import name 'telemetry_archive'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/infra/telemetry_archive.py` (the `time`, `dataclass`,
`field` and `Callable` imports are used by the rotation V264-4b appends):

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: PASS (11 tests).

- [ ] **Step 5: Gates**

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: both pass (no broad `except Exception`; the largest new function, `_parse_lines`, is about 5).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/telemetry_archive.py tests/infra/test_telemetry_archive.py
git commit -m "feat(v264): telemetry archive files, row identity and pruning (V264-4)"
```

### Task V264-4b: Telemetry rotation: rename, settle, split, merge, resume, plan

**Model:** sonnet — extends the V264-4 module on a fixed contract; the crash and append orderings are spelled out step by step below.

Second half of V264-4 (split at 20 KB). Appends the rotation to
`swingbot/core/infra/telemetry_archive.py`.

**Files:**
- Modify: `swingbot/core/infra/telemetry_archive.py` (append the rotation section)
- Modify: `tests/infra/test_telemetry_archive.py` (append the rotation tests)

**Interfaces:**
- Consumes (V264-4): `LIVE_NAME`, `ROTATING_NAME`, `ARCHIVE_DIRNAME`, `KEEP_MONTHS`, `month_of`,
  `row_key`, `archive_path`, `read_archive`, `_read_jsonl`, `_archives`, `_new_rows`, `_sort_key`,
  `_write_gzip_atomic`, `_check_keep`, `_prune`; test helpers `_row`, `_archive`, `_seed_archive`.
- Produces (V264-8 calls these):
  `RotationReport(archived_months: list[str], rows_archived: int, rows_kept: int, pruned: list[str], bytes: int)`
  (dataclass, every field defaulted: `RotationReport()` means "nothing happened");
  `rotate(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS, settle_s: float = 5.0, sleep: Callable[[float], None] = time.sleep) -> RotationReport`;
  `rotation_plan(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS) -> list[str]` (human lines, empty when nothing to do; reads only).

Behaviour fixed here:
- `rotate` renames the live file only when it holds at least one row of a
  closed month (UTC month `<` `now`'s UTC month), so the daily run is a no-op
  on every day but the first run of a month. A leftover
  `scan_telemetry.rotating.jsonl` is resumed first, without a rename or a
  settle; the live file then waits for the next run.
- Rows of the current month, of a future month (skewed clock) and rows with no
  datable `at` go back to the live file in their original form. Malformed
  lines are dropped and counted in one INFO log line.
- Rows going back to the live file are de-duplicated against what the live
  file already holds, so a crash after that append and before the leftover is
  deleted never duplicates them. An archive with nothing new is not rewritten.
- A corrupt existing archive raises out of `rotate` (via `read_archive`); the
  leftover stays for the next run, and V264-8's runner records the error.
- `bytes` = size of the leftover processed plus the size of every pruned
  archive (0 when nothing happened). Pruning runs on every call.

- [ ] **Step 1: Write the failing tests**

Append to `tests/infra/test_telemetry_archive.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: the 11 V264-4 tests pass; the 11 new ones FAIL with `AttributeError: module ... has no attribute 'rotate'` (or `'RotationReport'`, `'rotation_plan'`, `'_append_live'`, `'_finish'`).

- [ ] **Step 3: Append the rotation to the module**

Append to `swingbot/core/infra/telemetry_archive.py`:

```python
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


def _append_live(live: str, rows: list[dict]) -> int:
    """Append rows the live file does not already hold (a resumed run may have)."""
    fresh = _new_rows(rows, {row_key(row) for row in _read_jsonl(live)[0]})
    if fresh:
        with open(live, "a", encoding="utf-8") as handle:
            handle.writelines(json.dumps(row) + "\n" for row in fresh)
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
            f"{len(kept)} row(s) stay live")
    return [line], months


def rotation_plan(data_dir: str, now: datetime, *, keep: int = KEEP_MONTHS) -> list[str]:
    """Human lines describing what `rotate` would do; empty when nothing. Reads only."""
    _check_keep(keep)
    lines, months = _plan_split(data_dir, _current_month(now))
    every = sorted({month for month, _path in _archives(data_dir)} | set(months))
    lines += [f"prune {ARCHIVE_DIRNAME}/scan_telemetry-{month}.jsonl.gz" for month in every[:-keep]]
    return lines
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: PASS (22 tests).

- [ ] **Step 5: Gates**

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_log_tracebacks.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: all pass; every new function is well under 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/telemetry_archive.py tests/infra/test_telemetry_archive.py
git commit -m "feat(v264): crash-safe monthly rotation of scan telemetry (V264-4b)"
```

### Task V264-5: `telemetry_rows(since)` and the scanning / deploy-marker readers

**Model:** opus — moves two cross-package readers (scan health, slowdown detection, deploy markers) onto a new source without changing what any existing caller sees; the order and fallback rules below are the judgement.

**Files:**
- Modify: `swingbot/core/infra/telemetry_archive.py` (append the reading section)
- Modify: `swingbot/core/scanning/telemetry.py:33-39` (`recent_telemetry`)
- Modify: `swingbot/core/infra/deploy_marker.py:61-75` (`read_markers`)
- Modify: `tests/infra/test_telemetry_archive.py`, `tests/infra/test_deploy_marker.py`
- Create: `tests/scanning/test_telemetry_rows_reader.py` (suite `scanning`, joins by directory)

**Interfaces:**
- Consumes (V264-4/4b): `LIVE_NAME`, `ROTATING_NAME`, `ARCHIVE_DIRNAME`, `read_archive`, `archive_path`,
  `_archives`, `_read_jsonl`, `_new_rows`, `_sort_key`, `_current_month`, `_write_gzip_atomic`.
- Produces (V264-6, V264-7 consume):
  `telemetry_rows(since: datetime | None = None, *, data_dir: str | None = None) -> list[dict]`;
  `archive_signature(data_dir: str | None = None) -> tuple` — `(name, mtime_ns, size)` for the live
  file, a leftover and every archive that exist; archive names are `telemetry/<file>`.

Behaviour fixed here:
- `telemetry_rows`: archives of months `>=` `since`'s UTC month (`since=None`
  opens all), then the rotation leftover, then the live file; de-duplicated by
  `row_key` (a crashed rotation can leave one row in two places); sorted by
  the normalised `at`, stably, rows without one first. `since` does **not**
  filter rows. An unreadable archive is skipped with one WARNING carrying
  `exc_info=True`; any other `OSError` propagates. `data_dir=None` reads
  `config.DATA_DIR`, imported lazily so the module stays stdlib-only.
- `recent_telemetry(n, path)`: unchanged for an explicit `path` and whenever
  the live file holds `>= n` rows or no archive / leftover sits beside it
  (every test that patches `TELEMETRY_PATH` keeps exact file order). Only when
  the default live file is short **and** a rotation has left files beside it
  (the first days of a month) does it return
  `telemetry_rows(<first day of the previous UTC month>, ...)[-n:]`, so
  `scan_slowdown` and the admin scan-health strip keep their 20-scan history
  across the month boundary. `recent_scan_telemetry` and `scan_slowdown` are
  untouched: they read through `recent_telemetry`.
- `read_markers()`: deploy rows across every archive and the live file,
  oldest first by `at`, cached per `(data_dir, archive_signature(data_dir))`
  so the `/versions` page does not re-read six archives per request. It
  returns a fresh list each call; the existing `except Exception: return []`
  stays (one handler, already counted in the swallowed ratchet's baseline).

- [ ] **Step 1: Write the failing tests**

Append to `tests/infra/test_telemetry_archive.py`:

```python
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
```

Append to `tests/infra/test_deploy_marker.py`:

```python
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
    real = marker.telemetry_rows
    monkeypatch.setattr(marker, "telemetry_rows",
                        lambda **kw: calls.append(1) or real(**kw))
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
```

Create `tests/scanning/test_telemetry_rows_reader.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: the six new tests FAIL with `AttributeError: ... has no attribute 'telemetry_rows'` / `'archive_signature'`.
Run: `python scripts/dev/testrun.py file tests/infra/test_deploy_marker.py`
Expected: `test_markers_of_an_archived_month_are_still_read` and `test_markers_are_parsed_once_until_a_file_changes` FAIL.
Run: `python scripts/dev/testrun.py file tests/scanning/test_telemetry_rows_reader.py`
Expected: the top-up, slowdown, missing-file and never-opens tests FAIL (the last on `AttributeError: ... has no attribute 'telemetry_rows'` from `monkeypatch.setattr`).

- [ ] **Step 3: Append the reader to `telemetry_archive.py`**

```python
# -- reading across months -------------------------------------------------

def _default_data_dir() -> str:
    from swingbot import config  # lazy: the module stays stdlib-only at import
    return config.DATA_DIR


def _archive_rows(path: str) -> list[dict]:
    try:
        return read_archive(path)
    except (OSError, EOFError):
        log.warning("skipping unreadable telemetry archive %s", path, exc_info=True)
        return []


def telemetry_rows(since: datetime | None = None, *, data_dir: str | None = None) -> list[dict]:
    """Rows across the monthly archives, a rotation leftover and the live file.

    `since` picks which archives to open (months >= its UTC month; None = all);
    it does not filter rows, callers filter by `at`. Rows are de-duplicated by
    `row_key` and sorted stably by the normalised `at` (rows without one first).
    """
    root = data_dir or _default_data_dir()
    floor = "" if since is None else _current_month(since)
    rows: list[dict] = []
    for month, path in _archives(root):
        if month >= floor:
            rows.extend(_archive_rows(path))
    for name in (ROTATING_NAME, LIVE_NAME):
        rows.extend(_read_jsonl(os.path.join(root, name))[0])
    return sorted(_new_rows(rows, set()), key=_sort_key)


def archive_signature(data_dir: str | None = None) -> tuple:
    """(name, mtime_ns, size) of the live file, a leftover and every archive that exist."""
    root = data_dir or _default_data_dir()
    named = [(name, os.path.join(root, name)) for name in (LIVE_NAME, ROTATING_NAME)]
    named += [(f"{ARCHIVE_DIRNAME}/{os.path.basename(path)}", path) for _m, path in _archives(root)]
    entries = []
    for name, path in named:
        try:
            stat = os.stat(path)
        except FileNotFoundError:
            continue
        entries.append((name, stat.st_mtime_ns, stat.st_size))
    return tuple(entries)
```

- [ ] **Step 4: Rewrite `recent_telemetry` in `swingbot/core/scanning/telemetry.py`**

Add the import below the existing `from swingbot import config` line:

```python
from swingbot.core.infra.telemetry_archive import LIVE_NAME, archive_signature, telemetry_rows
```

Replace lines 33-39 (`def recent_telemetry ...` through `return []`) with:

```python
def _tail(path: str, n: int) -> list:
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()[-n:]
    return [_json.loads(l) for l in lines if l.strip()]


def _has_older_months(path: str) -> bool:
    """True when `path` is the live stream and a rotation left files beside it."""
    if os.path.basename(path) != LIVE_NAME:
        return False
    return any(name != LIVE_NAME for name, _mtime, _size in archive_signature(os.path.dirname(path)))


def _previous_month_start(now: dt.datetime) -> dt.datetime:
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (first - dt.timedelta(days=1)).replace(day=1)


def recent_telemetry(n: int = 50, path: str | None = None) -> list:
    """The last `n` telemetry rows, in file order.

    An explicit `path` reads that file only. The default live file, when it
    holds fewer than `n` rows and a monthly rotation has left archives beside
    it (the first days of a month), is topped up through `telemetry_rows` from
    the previous month's archive on, so slowdown detection keeps its history.
    """
    target = path or TELEMETRY_PATH
    try:
        rows = _tail(target, n)
    except OSError:
        rows = []
    if path is not None or len(rows) >= n or not _has_older_months(target):
        return rows
    try:
        since = _previous_month_start(dt.datetime.now(dt.timezone.utc))
        return telemetry_rows(since, data_dir=os.path.dirname(target))[-n:]
    except OSError:
        return rows
```

- [ ] **Step 5: Rewrite `read_markers` in `swingbot/core/infra/deploy_marker.py`**

Add below `from swingbot import config`:

```python
from swingbot.core.infra.telemetry_archive import archive_signature, telemetry_rows
```

Replace lines 61-75 (`def read_markers ...` to the end of the file) with:

```python
#: read_markers() result per (data_dir, archive_signature): /versions asks on
#: every request and the history spans up to six gzip archives.
_MARKER_CACHE: dict = {"key": None, "markers": []}


def read_markers() -> list[dict]:
    """Deploy rows across the monthly archives and the live file, oldest first.

    Malformed and unrelated rows are skipped; any read failure gives []."""
    try:
        data_dir = os.path.dirname(_path())
        key = (data_dir, archive_signature(data_dir))
        if _MARKER_CACHE["key"] != key:
            rows = telemetry_rows(data_dir=data_dir)
            _MARKER_CACHE.update(key=key, markers=[row for row in rows if row.get("type") == "deploy"])
        return list(_MARKER_CACHE["markers"])
    except Exception:
        return []
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_telemetry_archive.py`
Expected: PASS (28 tests).
Run: `python scripts/dev/testrun.py file tests/infra/test_deploy_marker.py`
Expected: PASS (6 tests).
Run: `python scripts/dev/testrun.py file tests/scanning/test_telemetry_rows_reader.py`
Expected: PASS (6 tests).

- [ ] **Step 7: The existing readers' tests stay green**

Run each (narrow, one file at a time):
`python scripts/dev/testrun.py file tests/admin/test_api_v1_risk.py`
`python scripts/dev/testrun.py file tests/admin/test_api_v1_ops_health.py`
`python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py`
`python scripts/dev/testrun.py file tests/marketdata/test_universe.py`
`python scripts/dev/testrun.py file tests/admin/test_release_windows.py`
Expected: all PASS unchanged (none of them has an archive beside its patched telemetry file, so `recent_telemetry` keeps its file-order path; `test_release_windows.py` patches `read_markers` or uses a `DATA_DIR` whose markers come through the new reader).

- [ ] **Step 8: Gates**

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_log_tracebacks.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: all pass (no new broad handler; `recent_telemetry` is about 6).

- [ ] **Step 9: Commit**

```bash
git add swingbot/core/infra/telemetry_archive.py swingbot/core/scanning/telemetry.py swingbot/core/infra/deploy_marker.py tests/infra/test_telemetry_archive.py tests/infra/test_deploy_marker.py tests/scanning/test_telemetry_rows_reader.py
git commit -m "feat(v264): telemetry_rows spans archives; recent_telemetry and deploy markers read it (V264-5)"
```

### Task V264-6: Release windows read archived months

**Model:** sonnet — one module's reader swapped onto `telemetry_rows` with its cache re-keyed; behaviour for existing windows stays byte-identical.

**Files:**
- Modify: `swingbot/admin/release_windows.py:1-12` (imports), `:59-90` (cache comment, `_parse_scan_file`, `_sorted_scan_rows`)
- Modify: `tests/admin/test_release_windows.py` (rewrite `test_scan_file_is_parsed_once_until_it_changes`, add two tests)

**Interfaces:**
- Consumes (V264-5): `telemetry_rows(since=None, *, data_dir=None) -> list[dict]`,
  `archive_signature(data_dir=None) -> tuple`; `deploy_marker.read_markers()` (now archive-aware);
  test helpers `telemetry_archive._write_gzip_atomic`, `telemetry_archive.archive_path` (V264-4).
- Produces: nothing new; `windows()` and `telemetry_for(window)` keep their signatures and shapes.

Behaviour fixed here:
- The scan history is `telemetry_rows(data_dir=config.DATA_DIR)` (every
  archive, a leftover, the live file), filtered exactly as before (not a
  deploy marker, non-empty string `at`) and sorted by the raw `at` string as
  before, so every window that renders today renders the same numbers.
- The cache key is `(config.DATA_DIR, archive_signature(config.DATA_DIR))`,
  not the live file alone: a rotation that writes an archive, or a new
  append, invalidates it; nothing else re-reads.
- `windows()` needs no change: `read_markers()` already spans the archives
  (V264-5), so an archived release keeps its window on the admin page.
- `_parse_scan_file` and the now-unused `json` and `os` imports go.

- [ ] **Step 1: Write the failing tests**

In `tests/admin/test_release_windows.py`, add below `from swingbot.admin import release_windows as windows`:

```python
from swingbot.core.infra import telemetry_archive as ta
```

Replace the whole function `test_scan_file_is_parsed_once_until_it_changes` (the last test in the file) with:

```python
def test_scan_history_is_read_once_until_a_file_changes(tmp_path, monkeypatch):
    """/versions asks once per release (~180): the history must not be re-read each time."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    path = tmp_path / "scan_telemetry.jsonl"
    _write_rows(path, [{"at": "2026-09-06T00:00:00Z", "duration_s": 40}])
    calls = []
    real = windows.telemetry_rows
    monkeypatch.setattr(windows, "telemetry_rows", lambda **kw: calls.append(1) or real(**kw))
    window = {"from": "2026-09-05T00:00:00Z", "to": None}
    for _ in range(50):
        assert windows.telemetry_for(window)["median_scan_sec"] == 40.0
    assert len(calls) == 1

    _write_rows(path, [{"at": "2026-09-06T00:00:00Z", "duration_s": 40},
                       {"at": "2026-09-08T00:00:00Z", "duration_s": 60}])
    assert windows.telemetry_for(window)["median_scan_sec"] == 50.0
    assert len(calls) == 2
```

Append:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_release_windows.py`
Expected: `test_scan_history_is_read_once_until_a_file_changes` FAILS with `AttributeError: ... has no attribute 'telemetry_rows'`; `test_archived_month_window_renders` FAILS on `median_scan_sec` (`None != 40.0`, the archive is not read); `test_a_rotation_invalidates_the_cached_history` FAILS (`None != 45.0`). The five older tests pass.

- [ ] **Step 3: Implement**

In `swingbot/admin/release_windows.py`, replace the import block (lines 4-12):

```python
import bisect
import json
import os
import statistics
import subprocess
from datetime import datetime

from swingbot import config
from swingbot.core.infra.deploy_marker import read_markers
```

with:

```python
import bisect
import statistics
import subprocess
from datetime import datetime

from swingbot import config
from swingbot.core.infra.deploy_marker import read_markers
from swingbot.core.infra.telemetry_archive import archive_signature, telemetry_rows
```

Replace the block from the comment `# /versions asks for one window per release (~180) and the file is megabytes,`
through the end of `_sorted_scan_rows` (lines 59-90) with:

```python
# /versions asks for one window per release (~180) and the history spans the
# live file plus up to six monthly archives, so it is read once per
# (DATA_DIR, archive_signature) and kept sorted by `at`; each window is then a
# bisect, not a re-read (it took 30-90 s per request in prod).
_SCAN_CACHE: dict = {"key": None, "ats": [], "rows": []}


def _scan_rows(rows: list[dict]) -> list[dict]:
    """Scan rows (no deploy markers) with a non-empty string `at`, sorted by it."""
    kept = [row for row in rows
            if row.get("type") != "deploy" and isinstance(row.get("at"), str) and row["at"]]
    return sorted(kept, key=lambda row: row["at"])


def _sorted_scan_rows() -> tuple[list[str], list[dict]]:
    """Scan rows with a string `at`, sorted by it, plus the parallel `at` list."""
    data_dir = config.DATA_DIR
    try:
        key = (data_dir, archive_signature(data_dir))
        if _SCAN_CACHE["key"] != key:
            rows = _scan_rows(telemetry_rows(data_dir=data_dir))
            _SCAN_CACHE.update(key=key, ats=[row["at"] for row in rows], rows=rows)
    except OSError:
        return [], []
    return _SCAN_CACHE["ats"], _SCAN_CACHE["rows"]
```

Check nothing else in the module still uses `json` or `os`:

Run: `git grep -n "json\.\|os\." -- swingbot/admin/release_windows.py`
Expected: no output.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_release_windows.py`
Expected: PASS (8 tests).

- [ ] **Step 5: The versions endpoint stays green**

Run: `git grep -ln "release_windows\|/api/v1/versions" -- tests/`
Then run each listed file with `python scripts/dev/testrun.py file <file>`.
Expected: all PASS.

- [ ] **Step 6: Gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/release_windows.py tests/admin/test_release_windows.py
git commit -m "feat(v264): release windows read archived telemetry months (V264-6)"
```

