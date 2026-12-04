# v264 — Resource guardrails, part 2b: the perf and soak reports

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Task V264-7, split out of part 2 ([`_2-telemetry.md`](2026-12-04-v264-resource-guardrails_2-telemetry.md))
only to keep that file under 1500 lines: the three perf/soak scripts move onto
`telemetry_rows` (V264-5). The shared decisions at the top of part 2 apply here
unchanged (stdlib-only archive module, `since` picks archives and never filters
rows, rows kept in their original form).

---

### Task V264-7: Perf and soak reports read through `telemetry_rows`

**Model:** haiku — three scripts get the same small reader swap with the exact code below; no design left open.

**Files:**
- Modify: `scripts/perf/analysis_phase_report.py` (docstring lines 4-6, imports, `_read` at `:86-96`, `main` at `:99-113`)
- Modify: `scripts/perf/analysis_cache_soak_report.py` (`main` at `:114-130`)
- Modify: `scripts/ops/v106_soak_check.py` (imports, new `read_rows` and `_archive_reader`, `main` at `:120-135`)
- Modify: `tests/scripts/test_analysis_phase_report.py`, `tests/scripts/test_analysis_cache_soak_report.py`, `tests/scripts/test_v106_soak_check.py`

**Interfaces:**
- Consumes (V264-5): `telemetry_rows(since=None, *, data_dir=None) -> list[dict]`; (V264-4) `LIVE_NAME`,
  and in tests `telemetry_archive._write_gzip_atomic`, `telemetry_archive.archive_path`.
- Produces: nothing for later tasks. Script-local: `analysis_phase_report._read_file(path)`,
  `v106_soak_check.read_rows(path, start, end) -> list`, `v106_soak_check._archive_reader()`.

Behaviour fixed here:
- The swingbot import stays **optional** in all three scripts: they are piped
  into the bot container with `python -` (working directory `/app`, so the
  package imports) and may run anywhere else, where only the `--path` file is
  read. `v106_soak_check.py` adds `/app` to `sys.path` only under `__main__`,
  so its import is lazy inside `_archive_reader()`.
- Only a path whose file name is `scan_telemetry.jsonl` is widened to its
  archives and leftover (`data_dir` = the path's folder); any other `--path`
  is read alone, exactly as today.
- `bad_lines` still counts malformed lines of the `--path` file itself.
- "no telemetry file" (exit 1) now means: the file is missing **and** no rows
  came back (a live file that does not exist yet right after a rotation, with
  archives beside it, still reports).
- `analysis_cache_soak_report.py` reads through `analysis_phase_report._read`,
  so its only change is the missing-file check.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_analysis_phase_report.py`:

```python
def _seed_archive(data_dir, month, rows):
    from swingbot.core.infra import telemetry_archive as ta
    ta._write_gzip_atomic(ta.archive_path(str(data_dir), month), rows)


def test_read_spans_the_monthly_archives(tmp_path):
    _seed_archive(tmp_path, "2026-10", [_scan("2026-10-30T15:00:00+00:00", 60.0)])
    path = tmp_path / "scan_telemetry.jsonl"
    path.write_text(json.dumps(_scan("2026-11-25T15:00:00+00:00", 46.0)) + "\n{not json\n",
                    encoding="utf-8")
    rows, bad = apr._read(str(path))
    assert [row["at"][:7] for row in rows] == ["2026-10", "2026-11"]
    assert bad == 1


def test_read_of_another_file_name_reads_that_file_only(tmp_path):
    _seed_archive(tmp_path, "2026-10", [_scan("2026-10-30T15:00:00+00:00", 60.0)])
    path = tmp_path / "copy.jsonl"
    path.write_text(json.dumps(_scan("2026-11-25T15:00:00+00:00", 46.0)) + "\n", encoding="utf-8")
    rows, _bad = apr._read(str(path))
    assert [row["at"][:7] for row in rows] == ["2026-11"]


def test_without_the_package_only_the_file_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(apr, "telemetry_rows", None)
    _seed_archive(tmp_path, "2026-10", [_scan("2026-10-30T15:00:00+00:00", 60.0)])
    path = tmp_path / "scan_telemetry.jsonl"
    path.write_text(json.dumps(_scan("2026-11-25T15:00:00+00:00", 46.0)) + "\n", encoding="utf-8")
    assert [row["at"][:7] for row in apr._read(str(path))[0]] == ["2026-11"]


def test_main_reads_the_archives_when_the_live_file_is_gone(tmp_path, capsys):
    _seed_archive(tmp_path, "2026-10", [_scan("2026-10-30T15:00:00+00:00", 46.0)])
    assert apr.main(["--path", str(tmp_path / "scan_telemetry.jsonl")]) == 0
    assert json.loads(capsys.readouterr().out)["scans"] == 1
```

Append to `tests/scripts/test_analysis_cache_soak_report.py`:

```python
def test_main_counts_days_from_an_archived_month(tmp_path, capsys):
    from swingbot.core.infra import telemetry_archive as ta
    ta._write_gzip_atomic(ta.archive_path(str(tmp_path), "2026-11"),
                          [_row(f"{d}T15:00:00+00:00") for d in WEEK[:4]])
    path = tmp_path / "scan_telemetry.jsonl"
    _write(path, [_row(f"{WEEK[4]}T15:00:00+00:00")])
    assert soak.main(["--path", str(path), "--now", "2026-11-30T22:00:00+00:00"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counted"] == WEEK and out["verdict"] == "PASS"
```

Append to `tests/scripts/test_v106_soak_check.py`:

```python
def _seed_archive(data_dir, month, rows):
    from swingbot.core.infra import telemetry_archive as ta
    ta._write_gzip_atomic(ta.archive_path(str(data_dir), month), rows)


def test_read_rows_spans_the_monthly_archives(tmp_path):
    _seed_archive(tmp_path, "2026-09", [_row(at="2026-09-29T14:00:00+00:00"),
                                        _row(at="2026-09-30T14:00:00+00:00")])
    path = tmp_path / "scan_telemetry.jsonl"
    path.write_text(json.dumps(_row(at="2026-10-01T14:00:00+00:00")) + "\n", encoding="utf-8")
    rows = soak.read_rows(str(path), "2026-09-30", "2026-10-07")
    assert [row["at"][:10] for row in rows] == ["2026-09-30", "2026-10-01"]


def test_read_rows_of_another_file_reads_it_only(tmp_path):
    _seed_archive(tmp_path, "2026-09", [_row(at="2026-09-30T14:00:00+00:00")])
    path = tmp_path / "copy.jsonl"
    path.write_text(json.dumps(_row(at="2026-10-01T14:00:00+00:00")) + "\n", encoding="utf-8")
    assert [row["at"][:10] for row in soak.read_rows(str(path), "2026-09-30", "2026-10-07")] == [
        "2026-10-01"]


def test_read_rows_without_the_package_reads_the_file_only(tmp_path, monkeypatch):
    monkeypatch.setattr(soak, "_archive_reader", lambda: None)
    _seed_archive(tmp_path, "2026-09", [_row(at="2026-09-30T14:00:00+00:00")])
    path = tmp_path / "scan_telemetry.jsonl"
    path.write_text(json.dumps(_row(at="2026-10-01T14:00:00+00:00")) + "\n", encoding="utf-8")
    assert len(soak.read_rows(str(path), "2026-09-30", "2026-10-07")) == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_analysis_phase_report.py`
Expected: `test_read_spans_the_monthly_archives` FAILS (one row, not two), `test_without_the_package_only_the_file_is_read` FAILS (`AttributeError: ... has no attribute 'telemetry_rows'`), `test_main_reads_the_archives_when_the_live_file_is_gone` FAILS (exit 1).
Run: `python scripts/dev/testrun.py file tests/scripts/test_analysis_cache_soak_report.py`
Expected: `test_main_counts_days_from_an_archived_month` FAILS (`verdict` is `WAIT`).
Run: `python scripts/dev/testrun.py file tests/scripts/test_v106_soak_check.py`
Expected: the three new tests FAIL with `AttributeError: ... has no attribute 'read_rows'` / `'_archive_reader'`.

- [ ] **Step 3: `scripts/perf/analysis_phase_report.py`**

In the module docstring replace the line
`On production, read-only, piped to the bot container (no swingbot import):`
with
`On production, read-only, piped to the bot container (the swingbot import is optional: in the container it adds the monthly archives under data/telemetry/, elsewhere only --path is read):`

Below `from datetime import datetime, timezone` add:

```python

try:  # the monthly-archive reader (v264); importable from the repo root and in the bot container
    from swingbot.core.infra.telemetry_archive import LIVE_NAME, telemetry_rows
except ImportError:  # anywhere else: the --path file only
    LIVE_NAME, telemetry_rows = "scan_telemetry.jsonl", None
```

Replace `_read` (lines 86-96) with:

```python
def _read_file(path: str) -> tuple[list[dict], int]:
    rows, bad = [], 0
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    bad += 1
    except FileNotFoundError:
        pass
    return rows, bad


def _read(path: str) -> tuple[list[dict], int]:
    """Rows of `path` and its malformed-line count. The live telemetry file is
    widened to its monthly archives and any rotation leftover (v264)."""
    rows, bad = _read_file(path)
    if telemetry_rows is None or os.path.basename(path) != LIVE_NAME:
        return rows, bad
    return telemetry_rows(data_dir=os.path.dirname(path) or "."), bad
```

In `main`, replace

```python
    if not os.path.exists(args.path):
        print(f"no telemetry file at {args.path}", file=sys.stderr)
        return 1
    rows, bad = _read(args.path)
```

with

```python
    rows, bad = _read(args.path)
    if not rows and not os.path.exists(args.path):
        print(f"no telemetry file at {args.path}", file=sys.stderr)
        return 1
```

- [ ] **Step 4: `scripts/perf/analysis_cache_soak_report.py`**

In `main`, make the same replacement (the block is identical text):

```python
    rows, bad = _read(args.path)
    if not rows and not os.path.exists(args.path):
        print(f"no telemetry file at {args.path}", file=sys.stderr)
        return 1
```

- [ ] **Step 5: `scripts/ops/v106_soak_check.py`**

Add `import os` after `import json`. Below `scan_rows` add:

```python
def _archive_reader():
    """telemetry_rows when the swingbot package is importable, else None. Lazy:
    __main__ only puts /app on sys.path right before main() runs."""
    try:
        from swingbot.core.infra.telemetry_archive import telemetry_rows
    except ImportError:
        return None
    return telemetry_rows


def read_rows(path: str, start: str, end: str) -> list:
    """Scan rows in [start, end]. The live telemetry file is widened to its
    monthly archives (v264) when the swingbot package is importable."""
    reader = _archive_reader()
    if reader is not None and os.path.basename(path) == "scan_telemetry.jsonl":
        since = dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc)
        rows = reader(since, data_dir=os.path.dirname(path) or ".")
        return scan_rows((json.dumps(row) for row in rows), start, end)
    with open(path, encoding="utf-8") as f:
        return scan_rows(f, start, end)
```

In `main`, replace

```python
    with open(path, encoding="utf-8") as f:
        rows = scan_rows(f, args.start, args.end)
```

with

```python
    rows = read_rows(path, args.start, args.end)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_analysis_phase_report.py`
Expected: PASS (13 tests).
Run: `python scripts/dev/testrun.py file tests/scripts/test_analysis_cache_soak_report.py`
Expected: PASS (every earlier test plus the new one).
Run: `python scripts/dev/testrun.py file tests/scripts/test_v106_soak_check.py`
Expected: PASS (10 tests).

- [ ] **Step 7: Gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass.

- [ ] **Step 8: Commit**

```bash
git add scripts/perf/analysis_phase_report.py scripts/perf/analysis_cache_soak_report.py scripts/ops/v106_soak_check.py tests/scripts/test_analysis_phase_report.py tests/scripts/test_analysis_cache_soak_report.py tests/scripts/test_v106_soak_check.py
git commit -m "feat(v264): perf and soak reports read archived telemetry months (V264-7)"
```

