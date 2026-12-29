# v281 — Production headroom — Part 3: the report and release 1

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: V281-9 and V281-9b build the read-only report every acceptance figure comes from (9: scan phases, view builds and
heap trims over a time range; 9b: the bot's CPU between scans). V281-10 times the one new query that no index serves.
V281-11 takes the "before" reading, ships parts 1 and 2, and reads one full session back.

Order: V281-9 → V281-9b (same two files), V281-10 (after V281-1), then V281-11, which needs every other task of
parts 1-3, **V281-5b and V281-9b included**. The report runs from a checkout, piped over SSH, so the "before" reading does
not wait for a deploy.

# Phase 1 — Plan and trade reads, release

### Task V281-9: `headroom_report.py`, the range report

**Model:** sonnet — one self-contained script over three known file formats.

**Files:**
- Create: `scripts/perf/headroom_report.py`
- Create: `tests/scripts/test_headroom_report.py`

**Interfaces:**
- Consumes: `telemetry_archive.telemetry_rows(since=None, *, data_dir=None) -> list[dict]`; `logsetup.LOG_FORMAT`; the line
  of `snapshot_job._log_prebuilt`; V281-14's future line, exactly
  `heap trim process=<name> before_mb=<f> after_mb=<f> returned_mb=<f> ms=<d>`.
- Produces: `--since ISO --until ISO` (V281-11, V281-18, V281-19) prints one JSON object: `since`, `until`,
  `log_starts` {`bot`, `refresher`, `admin`}, `deploys` [{`at`, `component`, `sha`}],
  `scans` {`n`, `crawl_p50_s`, `analysis_p50_s`, `scan_p50_s`, `scan_p95_s`},
  `cancel_precision` {`builds`, `fingerprints`, `ms`}, `heap_trim` {process: {`n`, `returned_mb_median`, `ms_p95`}}.
- Produces for V281-9b: `when`, `_median`, `_nearest`, `log_lines(log_dir, process)`, `scan_rows(rows)`, `_telemetry(data_dir)`.

**Rules:**
- The script arrives on stdin (`python -`), so it must not import anything from `scripts/`.
- The range is half-open. A telemetry row's `at` is the **end** of its scan.
- Logs rotate by size (three 5 MB rotations), so an old range can be cut off. `log_starts` shows it; the reader checks it.
- `heap_trim` is `{}` until release 2 ships. That is the expected answer, not an error.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_headroom_report.py` (the `tooling-e-z` suite in `tests/suites.toml` already covers it):

```python
"""v281 V281-9: the read-only production headroom report."""
import json

import pytest

from scripts.perf import headroom_report as hr

SINCE, UNTIL = hr.when("2026-01-05T14:30Z"), hr.when("2026-01-05T21:00Z")


def _at(clock):
    return hr.when(f"2026-01-05T{clock}+00:00")


def _scan(clock, duration, crawl=20.0, analysis=50.0):
    return {"at": _at(clock).isoformat(), "duration_s": duration,
            "phases_s": {"crawl": crawl, "analysis": analysis}}


def _line(clock, message, scan_id="-", level="INFO"):
    return f"2026-01-05 {clock},250 [{level}] [{scan_id}] swingbot.some.module: {message}\n"


def _prebuilt(ms, fingerprint, outcome="landed", view="analytics.cancel_precision"):
    return f"prebuilt view={view} ms={ms} fingerprint={fingerprint} outcome={outcome}"


def test_scan_summary_is_half_open_and_skips_deploy_markers():
    rows = [{"type": "deploy", "at": _at("15:00:00").isoformat()}, _scan("14:29:59", 999.0),
            _scan("14:30:00", 60.0, crawl=10.0), _scan("15:00:00", 80.0, crawl=14.0), _scan("21:00:00", 999.0)]
    assert hr.scan_summary(rows, SINCE, UNTIL) == {
        "n": 2, "crawl_p50_s": 12.0, "analysis_p50_s": 50.0, "scan_p50_s": 70.0, "scan_p95_s": 80.0}


def test_scan_p95_is_the_nearest_rank():
    rows = [_scan(f"15:{minute:02d}:00", float(minute)) for minute in range(1, 41)]
    assert hr.scan_summary(rows, SINCE, UNTIL)["scan_p95_s"] == 38.0


def test_scan_summary_without_scans_or_phases():
    assert hr.scan_summary([], SINCE, UNTIL) == {
        "n": 0, "crawl_p50_s": None, "analysis_p50_s": None, "scan_p50_s": None, "scan_p95_s": None}
    bare = {"at": _at("15:00:00").isoformat(), "duration_s": 5.0}
    assert hr.scan_summary([bare], SINCE, UNTIL)["crawl_p50_s"] is None


def test_a_deploy_inside_the_range_is_named():
    def marker(clock):
        return {"type": "deploy", "component": "bot", "sha": "abc", "bot": "9.9.9", "at": _at(clock).isoformat()}
    rows = [marker("14:00:00"), marker("18:00:00"), _scan("18:05:00", 60.0)]
    assert hr.deploys_in(rows, SINCE, UNTIL) == [
        {"at": "2026-01-05T18:00:00+00:00", "component": "bot", "sha": "abc"}]


def test_log_lines_read_the_rotations_in_time_order_and_skip_tracebacks(tmp_path):
    (tmp_path / "bot.log").write_text(
        _line("16:00:00", "new", "s-1600ab") + "Traceback (most recent call last):\n", encoding="utf-8")
    (tmp_path / "bot.log.1").write_text(_line("15:00:00", "old", level="ERROR"), encoding="utf-8")
    (tmp_path / "admin.log").write_text(_line("15:30:00", "other process"), encoding="utf-8")
    lines = hr.log_lines(str(tmp_path), "bot")
    assert [line[1:] for line in lines] == [("-", "old"), ("s-1600ab", "new")]
    assert lines[1][0] == _at("16:00:00.250")


def test_cancel_precision_counts_every_outcome_of_that_view_only():
    lines = [(_at("15:00:00"), "-", _prebuilt(14537, "aa")),
             (_at("15:05:00"), "-", _prebuilt(13000, "aa", "kept")),
             (_at("15:10:00"), "-", _prebuilt(12000, "-", "stale")),
             (_at("15:15:00"), "-", _prebuilt(4931, "bb", view="analytics.exit_quality")),
             (_at("22:00:00"), "-", _prebuilt(9000, "cc"))]
    assert hr.cancel_precision_summary(lines, SINCE, UNTIL) == {"builds": 3, "fingerprints": 1, "ms": 39537}


def test_trim_summary_reads_the_v281_14_log_line_per_process():
    def trim(process, returned, ms):
        return f"heap trim process={process} before_mb=600.0 after_mb=500.0 returned_mb={returned} ms={ms}"
    lines = [(_at("15:00:00"), "s-1500ab", trim("bot", "100.0", 40)), (_at("15:05:00"), "-", trim("bot", "60.5", 90)),
             (_at("15:06:00"), "-", trim("admin", "-1.5", 12)), (_at("22:00:00"), "-", trim("refresher", "9.0", 9))]
    assert hr.trim_summary(lines, SINCE, UNTIL) == {
        "admin": {"n": 1, "returned_mb_median": -1.5, "ms_p95": 12},
        "bot": {"n": 2, "returned_mb_median": 80.25, "ms_p95": 90}}


def test_main_prints_one_json_object_for_a_range(tmp_path, capsys):
    (tmp_path / "scan_telemetry.jsonl").write_text(json.dumps(_scan("15:00:00", 80.0)) + "\n", encoding="utf-8")
    (tmp_path / "refresher.log").write_text(_line("15:00:00", _prebuilt(14537, "aa")), encoding="utf-8")
    assert hr.main(["--since", "2026-01-05T14:30Z", "--until", "2026-01-05T21:00Z",
                    "--data-dir", str(tmp_path), "--log-dir", str(tmp_path)]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["scans"]["n"] == 1 and got["cancel_precision"]["ms"] == 14537 and got["heap_trim"] == {}
    assert got["log_starts"] == {"bot": None, "refresher": "2026-01-05T15:00:00.250000+00:00", "admin": None}
    assert "cpu" not in got


@pytest.mark.parametrize("argv", [[], ["--since", "2026-01-05T14:30Z"], ["--until", "2026-01-05T21:00Z"]])
def test_main_refuses_half_a_question(argv):
    with pytest.raises(SystemExit):
        hr.main(argv)
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_headroom_report.py`
Expected: a collection error, `cannot import name 'headroom_report' from 'scripts.perf'`.

- [ ] **Step 3: Write the script**

Create `scripts/perf/headroom_report.py`:

```python
"""Production headroom in one read-only report (v281, spec § Acceptance).

Usage, piped into the bot container, which mounts data/ and every process's log:
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
        --since 2026-01-05T14:30Z --until 2026-01-05T21:00Z" < scripts/perf/headroom_report.py

--since/--until (half-open, UTC): scan phases from the scan telemetry,
`cancel_precision` builds from refresher.log, heap trims from the three logs.

Prints one JSON object on stdout. Changes no application state.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import statistics
import sys
from datetime import datetime, timezone

try:  # the container's own readers; the script arrives on stdin and must also load elsewhere
    from swingbot.core.infra.telemetry_archive import telemetry_rows
except ImportError:
    telemetry_rows = None

PROCESSES = ("bot", "refresher", "admin")

# logsetup.LOG_FORMAT. The containers run in UTC, so asctime is UTC.
_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) \[\w+\] \[([^\]]+)\] \S+: (.*)$")
_PREBUILT = re.compile(r"prebuilt view=(\S+) ms=(\d+) fingerprint=(\S+) outcome=\S+")
_TRIM = re.compile(r"heap trim process=(\w+) before_mb=[\d.]+ after_mb=[\d.]+ returned_mb=(-?[\d.]+) ms=(\d+)")


def when(stamp: str) -> datetime:
    """An ISO stamp as an aware UTC datetime ("Z" and naive accepted)."""
    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _median(values: list) -> float | None:
    return round(statistics.median(values), 3) if values else None


def _nearest(values: list, q: float) -> float | None:
    """Nearest-rank percentile, as analysis_phase_report._p90."""
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)] if values else None


def log_lines(log_dir: str, process: str) -> list[tuple[datetime, str, str]]:
    """(time, scan id, message) of one process's log and its rotations, by time.
    A traceback line carries no stamp and is skipped."""
    out = []
    for path in glob.glob(os.path.join(log_dir, process + ".log*")):
        with open(path, encoding="utf-8", errors="replace") as handle:
            for match in filter(None, map(_LINE.match, handle)):
                stamp, millis, scan_id, message = match.groups()
                out.append((when(f"{stamp}.{millis}"), scan_id, message))
    return sorted(out, key=lambda line: line[0])


def scan_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row.get("at") and "duration_s" in row]


def scan_summary(rows: list[dict], since: datetime, until: datetime) -> dict:
    scans = [row for row in scan_rows(rows) if since <= when(row["at"]) < until]

    def phase(name: str) -> list[float]:
        values = ((row.get("phases_s") or {}).get(name) for row in scans)
        return [value for value in values if value is not None]

    durations = [row["duration_s"] for row in scans]
    return {"n": len(scans), "crawl_p50_s": _median(phase("crawl")),
            "analysis_p50_s": _median(phase("analysis")),
            "scan_p50_s": _median(durations), "scan_p95_s": _nearest(durations, 0.95)}


def deploys_in(rows: list[dict], since: datetime, until: datetime) -> list[dict]:
    """Deploy markers inside the range. Any one means the reading mixes two versions."""
    return [{key: row.get(key) for key in ("at", "component", "sha")} for row in rows
            if row.get("type") == "deploy" and row.get("at") and since <= when(row["at"]) < until]


def _matches(pattern: re.Pattern, lines, since: datetime, until: datetime) -> list[tuple]:
    found = (pattern.search(message) for at, _scan, message in lines if since <= at < until)
    return [match.groups() for match in found if match]


def cancel_precision_summary(lines, since: datetime, until: datetime) -> dict:
    """Every build counts, whatever its outcome: the CPU was spent."""
    builds = [(int(ms), fingerprint) for view, ms, fingerprint in _matches(_PREBUILT, lines, since, until)
              if view == "analytics.cancel_precision"]
    return {"builds": len(builds), "fingerprints": len({f for _ms, f in builds if f != "-"}),
            "ms": sum(ms for ms, _f in builds)}


def trim_summary(lines, since: datetime, until: datetime) -> dict:
    """{process: n, median MB returned, p95 ms}; a process without a trim is absent."""
    by_process: dict[str, list[tuple[float, int]]] = {}
    for process, returned, ms in _matches(_TRIM, lines, since, until):
        by_process.setdefault(process, []).append((float(returned), int(ms)))
    return {process: {"n": len(trims), "returned_mb_median": _median([mb for mb, _ms in trims]),
                      "ms_p95": _nearest([ms for _mb, ms in trims], 0.95)}
            for process, trims in sorted(by_process.items())}


def _telemetry(data_dir: str) -> list[dict]:
    if telemetry_rows is None:
        raise SystemExit("run this in the bot container or from the repo root: swingbot is not importable")
    return telemetry_rows(data_dir=data_dir)


def range_report(since: datetime, until: datetime, data_dir: str, log_dir: str) -> dict:
    logs = {process: log_lines(log_dir, process) for process in PROCESSES}
    rows = _telemetry(data_dir)
    every_line = [line for lines in logs.values() for line in lines]
    return {"since": since.isoformat(), "until": until.isoformat(),
            # Logs rotate by size: a first line later than `since` means the counts are partial.
            "log_starts": {process: lines[0][0].isoformat() if lines else None for process, lines in logs.items()},
            "deploys": deploys_in(rows, since, until),
            "scans": scan_summary(rows, since, until),
            "cancel_precision": cancel_precision_summary(logs["refresher"], since, until),
            "heap_trim": trim_summary(every_line, since, until)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Production headroom report (v281), read-only.")
    parser.add_argument("--since", type=when, help="ISO, UTC, inclusive")
    parser.add_argument("--until", type=when, help="ISO, UTC, exclusive")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--log-dir", default="logs")
    return parser


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.since is None or args.until is None:
        parser.error("--since and --until go together")
    print(json.dumps(range_report(args.since, args.until, args.data_dir, args.log_dir), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_headroom_report.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, and the gate reports nothing new.

- [ ] **Step 5: Commit**

```bash
git add scripts/perf/headroom_report.py tests/scripts/test_headroom_report.py
git commit -m "feat(v281): headroom report over scan telemetry and the process logs"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-9b: `headroom_report.py`, the bot's CPU between scans

**Model:** sonnet — a sampling loop with a checkpoint file and one interval test.

**Files:**
- Modify: `scripts/perf/headroom_report.py`
- Modify: `tests/scripts/test_headroom_report.py`

**Interfaces:**
- Consumes: V281-9's helpers; `equity_samples_repo().list_rows(sources=("live",), since=<datetime>)`, whose `at` is an
  aware datetime.
- Produces: `--cpu-minutes N [--cpu-file PATH]` (V281-11, V281-19) adds the key `cpu`: {`windows`, `dropped_scan`,
  `between_scans`, `with_equity_sample`}, the last two each {`n`, `cores_mean`, `cores_p50`, `cores_max`}.
  **`cpu.between_scans.cores_mean` is the figure judged against 0.05.** Alone or together with `--since/--until`.

**Rules:**
- A run of hours must survive a dropped SSH connection: each finished window is on disk before the next one starts, and
  a rerun with the same `--cpu-file` samples only what is missing. `--cpu-minutes 0` reports the file and samples nothing.
- Use one file name per reading. A file left from an earlier reading counts as finished windows.
- Progress goes to stderr. Stdout carries the JSON object alone.
- A scan in progress when sampling ends has no telemetry row yet; its `Scan starting:` log line marks it. The short lane
  never writes a telemetry row; its log lines share a scan id.

- [ ] **Step 1: Write the failing tests**

Apply to `tests/scripts/test_headroom_report.py`:

```diff
--- a/tests/scripts/test_headroom_report.py
+++ b/tests/scripts/test_headroom_report.py
@@ -1,4 +1,5 @@
 """v281 V281-9: the read-only production headroom report."""
 import json
+from datetime import timedelta
 
 import pytest
@@ -20,4 +21,8 @@
 def _line(clock, message, scan_id="-", level="INFO"):
     return f"2026-01-05 {clock},250 [{level}] [{scan_id}] swingbot.some.module: {message}\n"
+
+
+def _window(clock, cores=0.04):
+    return {"start": _at(clock).isoformat(), "wall_s": 55.0, "usage_us": int(cores * 55e6)}
 
 
@@ -82,4 +87,75 @@
 
 
+def test_windows_that_touch_a_scan_are_dropped_and_equity_windows_kept_apart():
+    scans = hr.scan_spans([_scan("15:02:00", 60.0)], [])                      # 15:01:00 .. 15:02:00
+    equity = [(_at("15:05:20"), _at("15:05:30"))]
+    windows = [_window("15:00:00", 0.02), _window("15:00:30", 0.9), _window("15:01:30", 0.9),
+               _window("15:03:00", 0.06), _window("15:05:00", 0.5)]
+    got = hr.cpu_summary(windows, scans, equity)
+    assert (got["windows"], got["dropped_scan"]) == (5, 2)
+    assert got["between_scans"] == {"n": 2, "cores_mean": 0.04, "cores_p50": 0.04, "cores_max": 0.06}
+    assert got["with_equity_sample"] == {"n": 1, "cores_mean": 0.5, "cores_p50": 0.5, "cores_max": 0.5}
+
+
+def test_the_short_lane_and_posting_count_as_scan_time():
+    lines = [(_at("15:01:00"), "s-1501ab", "Scan starting: horizon_filter=all"),
+             (_at("15:04:00"), "s-1501ab", "posted"), (_at("15:06:00"), "-", "trade_monitor: idle")]
+    spans = hr.scan_spans([_scan("15:02:00", 60.0)], lines)
+    assert hr.cpu_summary([_window("15:03:00"), _window("15:05:00")], spans, [])["dropped_scan"] == 1
+
+
+def test_a_scan_still_running_at_the_end_has_no_telemetry_row_yet():
+    lines = [(_at("15:05:00"), "s-1505ab", "Scan starting: horizon_filter=all")]
+    spans = hr.scan_spans([_scan("15:02:00", 60.0)], lines)
+    assert hr.cpu_summary([_window("15:03:00"), _window("15:07:00")], spans, [])["dropped_scan"] == 1
+
+
+def test_no_windows_gives_nulls_not_a_crash():
+    empty = {"n": 0, "cores_mean": None, "cores_p50": None, "cores_max": None}
+    assert hr.cpu_summary([], [], []) == {"windows": 0, "dropped_scan": 0, "between_scans": empty,
+                                          "with_equity_sample": empty}
+
+
+class _Machine:
+    """A clock that moves only when the sampler sleeps, at 0.25 of a core."""
+
+    def __init__(self, die_after=None):
+        self.now, self.sleeps, self.die_after = 0.0, 0, die_after
+
+    def sleep(self, seconds):
+        if self.sleeps == self.die_after:
+            raise KeyboardInterrupt
+        self.sleeps += 1
+        self.now += seconds
+
+    def sample(self, minutes, path):
+        return hr.sample_cpu(minutes, str(path), read=lambda: int(self.now * 250_000),
+                             sleep=self.sleep, clock=lambda: self.now)
+
+
+def test_sampler_reports_progress_and_usage(tmp_path, capsys):
+    windows = _Machine().sample(2, tmp_path / "cpu.jsonl")                    # 120 s: 3 windows of 55 s
+    assert [(w["wall_s"], w["usage_us"]) for w in windows] == [(55.0, 13_750_000)] * 3
+    captured = capsys.readouterr()
+    assert "cpu: 3/3 windows (100%)" in captured.err and captured.out == ""
+
+
+def test_a_killed_sampler_resumes_from_the_windows_on_file(tmp_path):
+    path = tmp_path / "cpu.jsonl"
+    with pytest.raises(KeyboardInterrupt):
+        _Machine(die_after=2).sample(4, path)
+    with open(path, "a", encoding="utf-8") as handle:
+        handle.write('\n{"start": "2026-')                                    # a torn write
+    machine = _Machine()
+    assert len(machine.sample(4, path)) == 5 and machine.sleeps == 3
+    assert len(hr.read_windows(str(path))) == 5
+
+
+def test_usage_us_reads_the_cgroup_file(tmp_path):
+    stat = tmp_path / "cpu.stat"
+    stat.write_text("usage_usec 236208025\nuser_usec 219336094\nnr_periods 3493\n", encoding="utf-8")
+    assert hr.usage_us(str(stat)) == 236208025
+
+
 def test_main_prints_one_json_object_for_a_range(tmp_path, capsys):
     (tmp_path / "scan_telemetry.jsonl").write_text(json.dumps(_scan("15:00:00", 80.0)) + "\n", encoding="utf-8")
@@ -93,4 +169,14 @@
 
 
+def test_main_reports_the_windows_on_file_without_sampling(tmp_path, capsys, monkeypatch):
+    path = tmp_path / "cpu.jsonl"
+    path.write_text(json.dumps(_window("15:00:00")) + "\n", encoding="utf-8")
+    monkeypatch.setattr(hr, "equity_spans", lambda since: [(since + timedelta(minutes=1), hr.FOREVER)])
+    assert hr.main(["--cpu-minutes", "0", "--cpu-file", str(path),
+                    "--data-dir", str(tmp_path), "--log-dir", str(tmp_path)]) == 0
+    got = json.loads(capsys.readouterr().out)
+    assert list(got) == ["cpu"] and got["cpu"]["with_equity_sample"]["n"] == 1
+
+
 @pytest.mark.parametrize("argv", [[], ["--since", "2026-01-05T14:30Z"], ["--until", "2026-01-05T21:00Z"]])
 def test_main_refuses_half_a_question(argv):
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_headroom_report.py`
Expected: the eight new tests fail (`AttributeError: ... has no attribute 'scan_spans'` / `'cpu_summary'` / `'sample_cpu'` /
`'usage_us'` / `'equity_spans'`); V281-9's still pass.

- [ ] **Step 3: Add the sampler**

Apply to `scripts/perf/headroom_report.py`:

```diff
--- a/scripts/perf/headroom_report.py
+++ b/scripts/perf/headroom_report.py
@@ -4,7 +4,14 @@
     bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
         --since 2026-01-05T14:30Z --until 2026-01-05T21:00Z" < scripts/perf/headroom_report.py
+    ... python - --cpu-minutes 60
 
 --since/--until (half-open, UTC): scan phases from the scan telemetry,
 `cancel_precision` builds from refresher.log, heap trims from the three logs.
+--cpu-minutes N: the bot container's CPU in 55 s windows. Windows that touch a
+scan are dropped; windows with a 5-minute equity sample are reported apart.
+Each finished window goes to --cpu-file at once and progress to stderr. A rerun
+with the same file samples only what is missing; `--cpu-minutes 0` samples
+nothing and reports the file. The default file is in the container's /tmp, so
+a deploy or `docker compose up` removes it.
 
 Prints one JSON object on stdout. Changes no application state.
@@ -20,5 +27,6 @@
 import statistics
 import sys
-from datetime import datetime, timezone
+import time
+from datetime import datetime, timedelta, timezone
 
 try:  # the container's own readers; the script arrives on stdin and must also load elsewhere
@@ -27,5 +35,10 @@
     telemetry_rows = None
 
+CGROUP_CPU = "/sys/fs/cgroup/cpu.stat"
+WINDOW_S = 55.0
+# A live equity sample re-reads every trade just after the moment stored in its `at`.
+EQUITY_SPAN = timedelta(seconds=10)
 PROCESSES = ("bot", "refresher", "admin")
+FOREVER = datetime.max.replace(tzinfo=timezone.utc)
 
 # logsetup.LOG_FORMAT. The containers run in UTC, so asctime is UTC.
@@ -106,4 +119,85 @@
                       "ms_p95": _nearest([ms for _mb, ms in trims], 0.95)}
             for process, trims in sorted(by_process.items())}
+
+
+def _log_spans(bot_lines) -> list[tuple[datetime, datetime]]:
+    """First to last line of each scan id: covers the short lane and the posting."""
+    by_id: dict[str, tuple[datetime, datetime]] = {}
+    for at, scan_id, _message in bot_lines:
+        if scan_id != "-":
+            key = f"{at.date()}/{scan_id}"      # an id is HHMM plus two characters: it can recur
+            by_id[key] = (by_id.get(key, (at, at))[0], at)
+    return list(by_id.values())
+
+
+def scan_spans(rows: list[dict], bot_lines) -> list[tuple[datetime, datetime]]:
+    """When the bot was scanning: finished scans from telemetry, plus the log's scan ids.
+    A scan that started after the last telemetry row is still running: no end."""
+    ends = [(when(row["at"]), row["duration_s"]) for row in scan_rows(rows)]
+    last_end = max((end for end, _s in ends), default=datetime.min.replace(tzinfo=timezone.utc))
+    running = [(at, FOREVER) for at, _id, message in bot_lines
+               if message.startswith("Scan starting:") and at > last_end]
+    return [(end - timedelta(seconds=s), end) for end, s in ends] + _log_spans(bot_lines) + running
+
+
+def _touches(window: dict, spans) -> bool:
+    start = when(window["start"])
+    end = start + timedelta(seconds=window["wall_s"])
+    return any(start <= span_end and span_start <= end for span_start, span_end in spans)
+
+
+def _cores(windows: list[dict]) -> dict:
+    cores = [window["usage_us"] / 1e6 / window["wall_s"] for window in windows]
+    return {"n": len(cores), "cores_mean": round(statistics.fmean(cores), 3) if cores else None,
+            "cores_p50": _median(cores), "cores_max": round(max(cores), 3) if cores else None}
+
+
+def cpu_summary(windows: list[dict], scans, equity) -> dict:
+    """`between_scans.cores_mean` is the acceptance figure."""
+    free = [window for window in windows if not _touches(window, scans)]
+    return {"windows": len(windows), "dropped_scan": len(windows) - len(free),
+            "between_scans": _cores([window for window in free if not _touches(window, equity)]),
+            "with_equity_sample": _cores([window for window in free if _touches(window, equity)])}
+
+
+def read_windows(path: str) -> list[dict]:
+    """The finished windows on file; a line cut off by a kill is skipped."""
+    if not os.path.exists(path):
+        return []
+    out = []
+    with open(path, encoding="utf-8") as handle:
+        for line in handle:
+            try:
+                out.append(json.loads(line))
+            except json.JSONDecodeError:
+                continue
+    return out
+
+
+def usage_us(path: str = CGROUP_CPU) -> int:
+    with open(path, encoding="utf-8") as handle:
+        return int(dict(line.split() for line in handle)["usage_usec"])
+
+
+def sample_cpu(minutes: float, path: str, *, read=usage_us, sleep=time.sleep, clock=time.monotonic) -> list[dict]:
+    """Sample until `path` holds `minutes` worth of windows; each is on disk before the next starts."""
+    windows, target = read_windows(path), math.ceil(minutes * 60 / WINDOW_S)
+    if windows:
+        print(f"cpu: {len(windows)} window(s) already in {path}", file=sys.stderr, flush=True)
+    while len(windows) < target:
+        start, tick, before = datetime.now(timezone.utc), clock(), read()
+        sleep(WINDOW_S)
+        window = {"start": start.isoformat(), "wall_s": round(clock() - tick, 3), "usage_us": read() - before}
+        with open(path, "a", encoding="utf-8") as handle:
+            handle.write("\n" + json.dumps(window))       # leading newline: a torn last line stays alone
+        windows.append(window)
+        print(f"cpu: {len(windows)}/{target} windows ({100 * len(windows) // target}%)", file=sys.stderr, flush=True)
+    return windows
+
+
+def equity_spans(since: datetime) -> list[tuple[datetime, datetime]]:
+    from swingbot.core.db.repositories.equity_samples import equity_samples_repo
+    rows = equity_samples_repo().list_rows(sources=("live",), since=since)
+    return [(row["at"], row["at"] + EQUITY_SPAN) for row in rows]
 
 
@@ -127,8 +221,20 @@
 
 
+def cpu_report(minutes: float, path: str, data_dir: str, log_dir: str) -> dict:
+    windows = sample_cpu(minutes, path)
+    if not windows:
+        return cpu_summary([], [], [])
+    first = when(windows[0]["start"])
+    lines = [line for line in log_lines(log_dir, "bot") if line[0] >= first - timedelta(hours=1)]
+    return cpu_summary(windows, scan_spans(_telemetry(data_dir), lines),
+                       equity_spans(first - timedelta(minutes=1)))
+
+
 def _parser() -> argparse.ArgumentParser:
     parser = argparse.ArgumentParser(description="Production headroom report (v281), read-only.")
     parser.add_argument("--since", type=when, help="ISO, UTC, inclusive")
     parser.add_argument("--until", type=when, help="ISO, UTC, exclusive")
+    parser.add_argument("--cpu-minutes", type=float, help="sample the container's CPU; 0 = report the file only")
+    parser.add_argument("--cpu-file", default="/tmp/headroom_cpu.jsonl", help="finished windows, one JSON per line")
     parser.add_argument("--data-dir", default="data")
     parser.add_argument("--log-dir", default="logs")
@@ -139,7 +245,14 @@
     parser = _parser()
     args = parser.parse_args(argv)
-    if args.since is None or args.until is None:
+    if (args.since is None) != (args.until is None):
         parser.error("--since and --until go together")
-    print(json.dumps(range_report(args.since, args.until, args.data_dir, args.log_dir), indent=1))
+    if args.since is None and args.cpu_minutes is None:
+        parser.error("give --since and --until, --cpu-minutes, or both")
+    out = {}
+    if args.cpu_minutes is not None:          # first: the range may end after the sampling
+        out["cpu"] = cpu_report(args.cpu_minutes, args.cpu_file, args.data_dir, args.log_dir)
+    if args.since is not None:
+        out = {**range_report(args.since, args.until, args.data_dir, args.log_dir), **out}
+    print(json.dumps(out, indent=1))
     return 0
 
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_headroom_report.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, and the gate reports nothing new.

- [ ] **Step 5: Commit**

```bash
git add scripts/perf/headroom_report.py tests/scripts/test_headroom_report.py
git commit -m "feat(v281): headroom report samples the bot's CPU between scans"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-10: `owed_notices` timed on the replica

**Model:** sonnet — one measurement with a stop rule.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` (`## Results`)

**Interfaces:**
- Consumes: `PlanRepository.owing_notices(*, conn=None) -> list[dict]` (V281-1); `swing_db.local_url(database) -> str`.
- Produces: `### owed_notices on the replica` in the spec's Results. Over 50 ms, V281-11 does not start.

**Rules:**
- The statement is taken from the repository method as it runs, never retyped: a retyped query can be a different one.
- The replica is on the development machine, not the VM. Record that beside the number.
- No index and no migration here, whatever the result.

- [ ] **Step 1: Bring the replica up to date**

Run `/replicate-prod-db`, unless this session already did.
Expected: a `MATCH` or `DRIFT` verdict for `swingbot_prod_replica`. On `MISMATCH` or `FAIL`, stop and report the line.

- [ ] **Step 2: Write the timing script into the session's scratchpad**

It is a one-off and is not committed. Save it as `<scratchpad>/time_owing_notices.py`:

```python
"""EXPLAIN (ANALYZE, BUFFERS) of PlanRepository.owing_notices on the local replica."""
import sys

import sqlalchemy as sa

sys.path.insert(0, ".")
from scripts.dev import swing_db                                    # noqa: E402
from swingbot.core.db.repositories.plans import PlanRepository      # noqa: E402

engine = sa.create_engine(swing_db.local_url("swingbot_prod_replica"))      # never print this URL
seen = []
sa.event.listen(engine, "before_cursor_execute",
                lambda _c, _cur, statement, params, _ctx, _many: seen.append((statement, params)))
with engine.connect() as conn:
    owing = PlanRepository().owing_notices(conn=conn)
    statement, params = seen[-1]
    total, size = conn.execute(sa.text("SELECT count(*), pg_size_pretty(sum(length(doc::text))) FROM plans")).one()
    print(f"plans={total} doc_text={size} returned={len(owing)}")
    for run in range(1, 6):
        explain = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement
        plan = conn.exec_driver_sql(explain, params).scalar_one()[0]
        top = plan["Plan"]
        print(f"run={run} execution_ms={plan['Execution Time']:.1f} planning_ms={plan['Planning Time']:.1f} "
              f"node={top['Node Type']} hit={top['Shared Hit Blocks']} read={top['Shared Read Blocks']}")
```

- [ ] **Step 3: Run it from the checkout root**

Run: `python <scratchpad>/time_owing_notices.py`
Expected: one `plans=` line with the replica's row count (1,546 on 2026-12-22, more now), then five `run=` lines.
A `plans=0` means the wrong database: stop.

- [ ] **Step 4: Decide**

The figure is the **slowest `execution_ms` of runs 2 to 5**; run 1 may be reading from disk and is only recorded.

- 50 ms or less: go on.
- Over 50 ms: write Step 5's section with the numbers, commit it, and stop. The controller asks the partner with
  `AskUserQuestion` whether to add a partial index (a migration, so a change of scope) or to accept the time.

- [ ] **Step 5: Record it in the spec**

In `## Results`, replace the line `Filled at close-out.` with this, every `<...>` filled from the output:

```markdown
### `owed_notices` on the replica

Measured <YYYY-MM-DD> on the local replica (development machine, not the VM), `EXPLAIN (ANALYZE, BUFFERS)`:
<plans> plans, <doc_text> of JSON text, <returned> rows returned.

| Reading | Value |
|---|---|
| Execution, first run | <ms> ms |
| Execution, slowest of four warm runs | <ms> ms (limit 50 ms) |
| Buffers, last run | <hit> hit, <read> read |
| Decision | <no index / asked the partner> |
```

- [ ] **Step 6: Commit**

```bash
git add docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md
git commit -m "docs(v281): owed_notices timed on the replica"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-11: Release 1, plan and trade reads

**Model:** sonnet — a fixed release sequence; every production step waits for the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`
- Modify: `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: V281-1 to V281-10, with V281-5b and V281-9b, all reviewed; the report's JSON keys.
- Produces: the "before" figures and the release 1 figures that V281-19 compares with; the go-ahead for merging phase 2.

**Rules:**
- **The controller runs this task, not an unattended implementer.** Steps marked PARTNER need a yes in that session.
- `D0` is the "before" day, `D1` the first full session after the push. Both are full NYSE days: not a weekend, holiday
  (1 January) or early close. The session is 14:30-21:00 UTC in winter.
- A reading with a deploy inside its session (`deploys` not empty) mixes two versions. Take the next day instead.
- Read-only means read-only. The CPU sampler's only write is its own file in the bot container's `/tmp`.

- [ ] **Step 1: Sample the bot's CPU over the D0 session**

At 14:30 UTC on D0, from the checkout that has V281-9b, as a background command (it runs 380 minutes):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --cpu-minutes 380 --cpu-file /tmp/headroom_v281_before.jsonl" < scripts/perf/headroom_report.py
```

Expected: `cpu: n/415 windows (p%)` on stderr about every 55 s, then the JSON object.
If the connection drops, run the same command again: it carries on from the file. If the session is over by then, use
`--cpu-minutes 0` to report what is on file. A deploy recreates the container and removes the file; then D0 moves on a day.

- [ ] **Step 2: Read the rest of D0**

After 21:00 UTC, with D0's date in both stamps:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <D0>T14:30Z --until <D0>T21:00Z" < scripts/perf/headroom_report.py
```

Check before using it: `deploys` is `[]`, and `log_starts.bot` and `log_starts.refresher` are earlier than `since`.

The monitor's warnings, one line per kind with its count:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<D0> (14:[345]|1[5-9]|20).*\[(WARNING|ERROR)\].*(trade_monitor|plan_manager)' logs/bot.log*" \
  | sed -E 's/^[^ ]+ [^ ]+ //; s/\[s-[0-9a-z]+\]/[-]/; s/[0-9]+(\.[0-9]+)?/N/g' | sort | uniq -c | sort -rn
```

The lowest `MemAvailable` of the session (`<DD>` is the day of the month; `kbavail` is the third column):

```bash
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
```

Keep all four outputs for Step 8. Memory is a baseline only: release 1 has no memory work.

- [ ] **Step 3: Merge phase 1 to `main`**

Follow the `worktree-lifecycle` skill (another session may have moved `main`). Phase 2 commits stay on their branch.
If the merge had conflicts, rerun the narrow test file of each file that conflicted, then `python scripts/dev/complexity_gate.py`.

- [ ] **Step 4: Bump the bot by a patch, then regenerate the history**

The number is computed from `VERSION.json` as it is on `main` now:

```bash
python - <<'PY'
import datetime, json, pathlib
path = pathlib.Path("VERSION.json")
doc = json.loads(path.read_text(encoding="utf-8"))
major, minor, patch = doc["bot"].split(".")
doc["bot"] = f"{major}.{minor}.{int(patch) + 1}"
doc["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
print(doc["bot"])
PY
BOT=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add VERSION.json
git commit -m "release(bot): $BOT -- the scan and the monitor read only the plan and trade rows they need (v281, release 1)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): $BOT -- the scan and the monitor read only the plan and trade rows they need (v281, release 1)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
```

Expected: `0 failed`. The bump is committed before the regeneration: the generator reads `git log`. `ui` does not change.

- [ ] **Step 5: PARTNER — ask for the push**

After 21:00 UTC (US close). First list what the push would carry, other sessions' commits included:

```bash
git fetch origin
git log --oneline origin/main..main
```

Ask with `AskUserQuestion`: the commit list, the new bot version, "code only, no migration, rollback with `/rollback`".
Only after a yes:

```bash
git push origin main
```

- [ ] **Step 6: Watch CI and the deploy**

```bash
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. Red: read the failing tests (`gh run view <id> --log-failed`), fix and rerun each alone,
commit; a new push needs a new yes. A failed **deploy job** touches production: stop and tell the partner.

Green: check that the new version runs and the monitor ticks:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps bot admin refresher && docker compose exec -T bot cat VERSION.json && docker compose logs --since 15m bot 2>&1 | grep -E 'ERROR|Traceback|trade_monitor' | tail -20"
```

Expected: three healthy containers, Step 4's bot version, no traceback. Anything wrong with plans, stops or closes: run the
`prod-incident` skill at once and offer the partner the rollback (`scripts/ops/rollback_code.sh`, through `/rollback`).

- [ ] **Step 7: Read D1**

Repeat Steps 1 and 2 over the D1 session, with `<D1>` in every date and `--cpu-file /tmp/headroom_v281_release1.jsonl`.

- [ ] **Step 8: Record both readings in the spec**

Append to `## Results`, every `<...>` filled:

```markdown
### Release 1: plan and trade reads

Bot <version>, deployed <timestamp> UTC. Full regular sessions, `scripts/perf/headroom_report.py`.

| Reading | Before (<D0>) | After (<D1>) |
|---|---|---|
| Bot CPU between scans, mean cores (windows) | <mean> (<n>) | <mean> (<n>) |
| Same, windows with an equity sample | <mean> (<n>) | <mean> (<n>) |
| Scans | <n> | <n> |
| Scan p50 / p95 | <s> / <s> | <s> / <s> |
| Crawl p50 | <s> | <s> |
| Analysis p50 | <s> | <s> |
| `cancel_precision`, session only: builds / seconds | <n> / <s> | <n> / <s> |
| Lowest `MemAvailable` | <MB> | <MB> |
| Kinds of monitor warning not seen before | — | <none, or each one quoted> |
```

- [ ] **Step 9: Decide**

- **CPU between scans ≤ 0.05:** the bar is met for release 1. V281-19 still judges it on the final code.
- **CPU above 0.05:** ask the partner with both columns: carry on with phase 2, or look for the remaining load first.
  Do not change code under this task.
- **A new kind of monitor warning:** phase 2 waits. Find its cause (`prod-incident`), or roll back with the partner's yes.
- Crawl, `cancel_precision` and memory are not expected to move: their work ships in release 2.

- [ ] **Step 10: Open phase 2 and commit**

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Release 1 read back (<D1>):** bot <version>, CPU between scans <before> -> <after> of a core, scan p95 <before> -> <after> s,
    new monitor warnings: <none/list>. Phase 2 <may merge / waits for the partner: reason>.
```

```bash
git add docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md
git commit -m "docs(v281): release 1 read back over one full session"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.
