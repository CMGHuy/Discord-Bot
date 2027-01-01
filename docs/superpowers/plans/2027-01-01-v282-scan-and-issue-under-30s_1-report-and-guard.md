# v282 — Scan and issue a trade in under 30 seconds, part 1: the report and the guard

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [_0-index](2027-01-01-v282-scan-and-issue-under-30s_0-index.md): goal, global constraints, parallelisation, ledger, handoff.

Tasks: V282-1 and V282-1c (the goal report), V282-1b (the alert's own scan clock), V282-2 and V282-2b (the
linear guard). V282-1c and V282-2b are splits of their ledger rows. The report tasks and the guard tasks share
no file; inside each pair the order is fixed. None of them needs the database.

# Phase A, part 1: the report and the guard

### Task V282-1: The goal report, its figures

**Model:** sonnet — new script, no product code; pure functions over recorded rows

**Files:**
- Create: `scripts/perf/scan_goal_report.py`
- Create: `tests/scripts/test_scan_goal_report.py`

**Interfaces:**
- Consumes: `swingbot.core.infra.percentiles.percentile(values, q)` (linear, ignores `None`, rounds to 3).
- Produces: `when(stamp) -> datetime`, `in_range(rows, key, since, until) -> list[dict]`,
  `goal_report(rows, lines, min_tickers=115) -> dict` with the ledger's keys except `verdicts` (V282-1c adds it).

What the row fields mean, so that nothing is guessed:

- A telemetry row's `signals` is the number of scenarios found. Busy = 10 or more, quiet = 0; 1-9 is neither.
- The first scan of the range always fills the cache (a new day changes every prefix), so the hit share starts
  with the second one. With the cache off the counters are `null`, and the share is `None`, not 0.
- `warming` is V282-13's sorted list of tickers. Older rows do not have it.
- The script repeats `when` from `headroom_report.py` on purpose: it arrives on stdin and must run on an image
  that holds neither script.

- [ ] **Step 1: Write the failing tests** in `tests/scripts/test_scan_goal_report.py`

```python
"""v282 V282-1: the read-only report over every telemetry bar of the spec."""
from scripts.perf import scan_goal_report as sg

SINCE, UNTIL = sg.when("2026-12-31T14:30Z"), sg.when("2026-12-31T21:00Z")


def _at(clock):
    return f"2026-12-31T{clock}+00:00"


def _scan(clock, duration=20.0, *, tickers=115, signals=0, analysis=10.0, **extra):
    return {"at": _at(clock), "duration_s": duration, "tickers": tickers, "signals": signals,
            "phases_s": {"crawl": 6.0, "live_prices": 3.0, "enrichment": 2.0, "analysis": analysis}, **extra}


def _simple(clock, seconds, **extra):
    return {"ts": _at(clock), "event": "alert.simple_posted", "scan_start_to_simple_s": seconds, **extra}


def test_the_range_is_half_open_and_small_scans_and_markers_are_left_out():
    rows = [_scan("14:29:59", 999.0), _scan("14:30:00", 20.0), _scan("15:00:00", 30.0),
            _scan("15:01:00", 999.0, tickers=114), {"type": "deploy", "at": _at("15:02:00")},
            _scan("21:00:00", 999.0), {"tickers": 115, "duration_s": 999.0}]
    report = sg.goal_report(sg.in_range(rows, "at", SINCE, UNTIL), [])
    assert report["scans"] == {"n": 2, "duration_p50_s": 25.0, "duration_p95_s": 29.5, "crawl_p50_s": 6.0,
                               "live_prices_p50_s": 3.0, "enrichment_p50_s": 2.0, "analysis_p50_s": 10.0}


def test_min_tickers_is_an_argument():
    assert sg.goal_report([_scan("15:00:00", tickers=40)], [], 40)["scans"]["n"] == 1


def test_an_empty_session_has_no_figures():
    report = sg.goal_report([], [])
    assert report["scans"]["n"] == 0 and report["scans"]["duration_p50_s"] is None
    assert report["by_scenarios"]["diff_s"] is None and report["simple"] == {"n": 0, "p50_s": None, "p90_s": None}
    assert report["cache"] == {"hit_share_after_first": None, "evictions": 0, "entries_max": None}
    assert report["rss_mb_max"] is None and report["deploys"] == []


def test_a_scan_without_phases_still_counts():
    bare = {"at": _at("15:00:00"), "duration_s": 5.0, "tickers": 115}
    scans = sg.goal_report([bare], [])["scans"]
    assert scans["n"] == 1 and scans["crawl_p50_s"] is None


def test_a_deploy_inside_the_range_is_named():
    marker = {"type": "deploy", "at": _at("18:00:00"), "component": "bot", "sha": "abc", "bot": "9.9.9"}
    assert sg.goal_report([marker], [])["deploys"] == [
        {"at": "2026-12-31T18:00:00+00:00", "component": "bot", "sha": "abc"}]


def _mixed(busy, quiet, busy_analysis=14.0):
    return ([_scan(f"15:{n:02d}:00", signals=10 + n, analysis=busy_analysis) for n in range(busy)]
            + [_scan(f"16:{n:02d}:00", signals=0) for n in range(quiet)]
            + [_scan("17:00:00", signals=9, analysis=500.0)])           # neither kind


def test_busy_scans_are_compared_with_empty_ones():
    assert sg.goal_report(_mixed(5, 4), [])["by_scenarios"] == {
        "busy_n": 5, "busy_p50_s": 14.0, "quiet_n": 4, "quiet_p50_s": 10.0, "diff_s": 4.0}
    assert sg.goal_report(_mixed(0, 4), [])["by_scenarios"]["diff_s"] is None


def test_the_cache_share_leaves_the_first_scan_out_but_counts_its_evictions():
    rows = [_scan("14:30:00", cache_hits=0, cache_misses=345, cache_evictions=7, cache_entries=345),
            _scan("14:40:00", cache_hits=300, cache_misses=45, cache_evictions=0, cache_entries=340),
            _scan("14:50:00", cache_hits=345, cache_misses=0, cache_evictions=1, cache_entries=None)]
    assert sg.goal_report(rows, [])["cache"] == {"hit_share_after_first": 0.9348, "evictions": 8,
                                                 "entries_max": 345}


def test_a_cache_that_never_hits_is_zero_and_a_cache_that_is_off_is_none():
    thrash = [_scan(f"15:0{n}:00", cache_hits=0, cache_misses=327) for n in range(2)]
    off = [_scan(f"15:0{n}:00", cache_hits=None, cache_misses=None) for n in range(2)]
    assert sg.goal_report(thrash, [])["cache"]["hit_share_after_first"] == 0.0
    assert sg.goal_report(off, [])["cache"]["hit_share_after_first"] is None


def test_the_alert_clocks_skip_nulls_and_lines_from_before_v282():
    lines = [_simple(f"15:0{n}:00", value) for n, value in enumerate([20.0, 22.0, 24.0, 26.0, 28.0, None])]
    lines += [{"ts": _at("15:10:00"), "event": "alert.simple_posted", "simple_signal_to_post_s": 9.0},
              {"ts": _at("15:11:00"), "event": "alert.posted", "scan_start_to_post_s": 103.8}]
    report = sg.goal_report([], lines)
    assert report["simple"] == {"n": 5, "p50_s": 24.0, "p90_s": 27.2}
    assert report["posted"] == {"n": 1, "p50_s": 103.8, "p90_s": 103.8}


def test_warming_scans_are_read_with_and_without_the_field():
    ten = [f"N{n}" for n in range(10)]
    rows = [_scan("15:00:00"), _scan("16:00:00", 25.0, warming=ten), _scan("16:05:00", 22.0, warming=ten[:3]),
            _scan("16:10:00", 90.0, warming=[])]
    assert sg.goal_report(rows, [])["warming"] == {"scans": 2, "tickers": 10, "duration_p50_s": 23.5,
                                                   "duration_max_s": 25.0}
    assert sg.goal_report(rows[:1], [])["warming"] == {"scans": 0, "tickers": 0, "duration_p50_s": None,
                                                       "duration_max_s": None}


def test_rss_is_the_largest_known_reading():
    rows = [_scan("15:00:00", rss_mb=None), _scan("15:01:00", rss_mb=710.5), _scan("15:02:00", rss_mb=702.0)]
    assert sg.goal_report(rows, [])["rss_mb_max"] == 710.5
```

- [ ] **Step 2: Run them, they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_scan_goal_report.py`
Expected: a collection error, `cannot import name 'scan_goal_report'`.

- [ ] **Step 3: Write `scripts/perf/scan_goal_report.py`**

```python
"""Every telemetry bar of the "scan and issue under 30 s" spec in one read-only report (v282, § Acceptance).

Usage, piped into the bot container, which mounts data/ and logs/:
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
        --since 2026-12-31T14:30Z --until 2026-12-31T21:00Z" < scripts/perf/scan_goal_report.py

--since/--until (half-open, UTC): one regular session. Scans of --min-tickers or
more (115) come from the scan telemetry, alerts from the daily event files.
MemAvailable is in neither: it is read the way V281-19 reads it.

Prints one JSON object on stdout. Changes no application state. It imports only
modules that the image deployed before v282 has, so it also reads the "before" column.
"""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.getcwd())      # run as a file from the repo root; on stdin it is there already

from swingbot.core.infra.percentiles import percentile  # noqa: E402

BUSY_SIGNALS = 10


def when(stamp: str) -> datetime:
    """An ISO stamp as an aware UTC datetime ("Z" and naive accepted)."""
    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def in_range(rows: list[dict], key: str, since: datetime, until: datetime) -> list[dict]:
    return [row for row in rows if row.get(key) and since <= when(row[key]) < until]


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def goal_scans(rows: list[dict], min_tickers: int) -> list[dict]:
    return [row for row in rows if _number(row.get("duration_s")) and (row.get("tickers") or 0) >= min_tickers]


def _phase_p50(scans: list[dict], name: str) -> float | None:
    return percentile([(row.get("phases_s") or {}).get(name) for row in scans], 50)


def scan_summary(scans: list[dict]) -> dict:
    durations = [row["duration_s"] for row in scans]
    return {"n": len(scans), "duration_p50_s": percentile(durations, 50),
            "duration_p95_s": percentile(durations, 95),
            **{f"{name}_p50_s": _phase_p50(scans, name)
               for name in ("crawl", "live_prices", "enrichment", "analysis")}}


def scenario_summary(scans: list[dict]) -> dict:
    """Analysis p50 of scans with BUSY_SIGNALS scenarios or more, minus scans with none."""
    busy = [row for row in scans if (row.get("signals") or 0) >= BUSY_SIGNALS]
    quiet = [row for row in scans if row.get("signals") == 0]
    busy_p50, quiet_p50 = _phase_p50(busy, "analysis"), _phase_p50(quiet, "analysis")
    diff = None if busy_p50 is None or quiet_p50 is None else round(busy_p50 - quiet_p50, 3)
    return {"busy_n": len(busy), "busy_p50_s": busy_p50, "quiet_n": len(quiet),
            "quiet_p50_s": quiet_p50, "diff_s": diff}


def cache_summary(scans: list[dict]) -> dict:
    """The first scan of the range fills the cache (new day, new prefixes) and is left out of the share."""
    later = scans[1:]
    hits = sum(row.get("cache_hits") or 0 for row in later)
    reads = hits + sum(row.get("cache_misses") or 0 for row in later)
    entries = [row["cache_entries"] for row in scans if _number(row.get("cache_entries"))]
    return {"hit_share_after_first": round(hits / reads, 4) if reads else None,
            "evictions": sum(row.get("cache_evictions") or 0 for row in scans),
            "entries_max": max(entries, default=None)}


def warming_summary(scans: list[dict]) -> dict:
    """Scans that left new tickers out. Rows from before v282 carry no `warming`."""
    warm = [row for row in scans if row.get("warming")]
    durations = [row["duration_s"] for row in warm]
    return {"scans": len(warm), "tickers": len({ticker for row in warm for ticker in row["warming"]}),
            "duration_p50_s": percentile(durations, 50), "duration_max_s": max(durations, default=None)}


def alert_summary(lines: list[dict], name: str, field: str) -> dict:
    """An alert whose clock is null (a restart, a line from before v282) is not counted."""
    values = [line[field] for line in lines if line.get("event") == name and _number(line.get(field))]
    return {"n": len(values), "p50_s": percentile(values, 50), "p90_s": percentile(values, 90)}


def goal_report(rows: list[dict], lines: list[dict], min_tickers: int = 115) -> dict:
    """The report over telemetry rows and event lines already cut to the range."""
    scans = goal_scans(rows, min_tickers)
    rss = [row["rss_mb"] for row in scans if _number(row.get("rss_mb"))]
    return {"scans": scan_summary(scans), "by_scenarios": scenario_summary(scans),
            "cache": cache_summary(scans),
            "simple": alert_summary(lines, "alert.simple_posted", "scan_start_to_simple_s"),
            "posted": alert_summary(lines, "alert.posted", "scan_start_to_post_s"),
            "warming": warming_summary(scans), "rss_mb_max": max(rss, default=None),
            # Any deploy inside the range means the reading mixes two versions.
            "deploys": [{key: row.get(key) for key in ("at", "component", "sha")}
                        for row in rows if row.get("type") == "deploy"]}
```

- [ ] **Step 4: Run them, they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_scan_goal_report.py`
Expected: 11 passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/perf/scan_goal_report.py tests/scripts/test_scan_goal_report.py
git commit -m "feat(v282): goal report figures from telemetry and events"
```

### Task V282-1c: The goal report, its verdicts and command line

**Model:** sonnet — pass or miss against fixed bars, plus file reading; no product code

**Files:**
- Modify: `scripts/perf/scan_goal_report.py` (created by V282-1)
- Modify: `tests/scripts/test_scan_goal_report.py` (created by V282-1)

**Interfaces:**
- Consumes: V282-1's `when`, `in_range`, `goal_report`; `telemetry_rows(since, *, data_dir=None)`, which opens the
  monthly archives and does not filter rows; `events.ny_date(ts)`, `events.is_weekend(day)`, `events.file_name(day)`.
- Produces: the CLI of the ledger, and `verdicts`: bar name -> `{value, bar, verdict}`. Names: `duration_p50_s`,
  `duration_p95_s`, `crawl_p50_s`, `live_prices_p50_s`, `scenario_diff_s`, `cache_hit_share`, `simple_p50_s`,
  `simple_p90_s`, `warming_over_p50_s`. V282-16, V282-18, V282-25 and V282-27 read them.

Rules fixed here:

- Every bar includes its edge ("at most", "at least"). No figure, or too few samples, is `WAIT`, never `MISS`.
- `warming_over_p50_s` takes the **slowest** scan that left tickers out, minus the session p50, and needs 10
  distinct tickers. The "before" figure (3,019.6 s) was also one slowest scan.
- `MemAvailable` has no verdict here: neither source holds it.
- `missing_event_files` names weekday files that do not exist. Only ten weekdays are kept, and "no file" must not
  read as "no alerts".

- [ ] **Step 1: Write the failing tests.** In `tests/scripts/test_scan_goal_report.py` replace the import line
  and add `ROOT` above `SINCE`:

```python
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.perf import scan_goal_report as sg

ROOT = Path(__file__).resolve().parents[2]
```

and append:

```python
# --- the bars -----------------------------------------------------------------------------

def _verdicts(rows, lines=()):
    return {name: row["verdict"] for name, row in sg.goal_report(rows, list(lines))["verdicts"].items()}


def test_an_empty_session_waits_on_every_bar():
    assert set(_verdicts([]).values()) == {"WAIT"} and len(_verdicts([])) == 9


@pytest.mark.parametrize("duration, p50, p95", [(25.0, "PASS", "PASS"), (25.1, "MISS", "PASS"),
                                                (30.1, "MISS", "MISS")])
def test_the_duration_bars_include_their_edge(duration, p50, p95):
    got = _verdicts([_scan("15:00:00", duration)])
    assert (got["duration_p50_s"], got["duration_p95_s"]) == (p50, p95)


def test_the_phase_bars():
    slow = _scan("15:00:00")
    slow["phases_s"] = {"crawl": 8.1, "live_prices": 4.0}
    got = _verdicts([slow])
    assert (got["crawl_p50_s"], got["live_prices_p50_s"]) == ("MISS", "PASS")


@pytest.mark.parametrize("busy, quiet, analysis, verdict", [
    (5, 5, 14.0, "PASS"), (5, 5, 14.1, "MISS"), (4, 5, 99.0, "WAIT"), (5, 4, 99.0, "WAIT"), (0, 5, 99.0, "WAIT")])
def test_the_scenario_bar_needs_five_scans_of_each_kind(busy, quiet, analysis, verdict):
    assert _verdicts(_mixed(busy, quiet, analysis))["scenario_diff_s"] == verdict


@pytest.mark.parametrize("hits, misses, verdict", [(90, 10, "PASS"), (89, 11, "MISS"), (None, None, "WAIT")])
def test_the_cache_bar_is_a_floor(hits, misses, verdict):
    rows = [_scan(f"15:0{n}:00", cache_hits=hits, cache_misses=misses) for n in range(2)]
    assert _verdicts(rows)["cache_hit_share"] == verdict


def test_the_alert_bars_need_five_alerts():
    lines = [_simple(f"15:0{n}:00", value) for n, value in enumerate([20.0, 22.0, 24.0, 26.0, 40.0])]
    five, four = _verdicts([], lines), _verdicts([], lines[:4])
    assert (five["simple_p50_s"], five["simple_p90_s"]) == ("PASS", "MISS")
    assert (four["simple_p50_s"], four["simple_p90_s"]) == ("WAIT", "WAIT")


@pytest.mark.parametrize("tickers, duration, verdict", [(10, 25.0, "PASS"), (10, 25.1, "MISS"), (9, 90.0, "WAIT")])
def test_the_new_ticker_bar_reads_the_slowest_scan_that_left_tickers_out(tickers, duration, verdict):
    rows = [_scan(f"15:{n:02d}:00", 20.0) for n in range(9)]
    rows.append(_scan("16:00:00", duration, warming=[f"N{n}" for n in range(tickers)]))
    assert sg.goal_report(rows, [])["verdicts"]["warming_over_p50_s"] == {
        "value": round(duration - 20.0, 3), "bar": 5.0, "verdict": verdict}


# --- files and the command line -------------------------------------------------------------

def test_events_are_read_by_new_york_day_and_absent_files_are_named(tmp_path):
    late = {**_simple("15:00:00", 1.0), "ts": "2027-01-01T02:00:00+00:00"}       # 21:00 ET on the 31st
    (tmp_path / "events-2026-12-31.jsonl").write_text(
        "\n".join([json.dumps(_simple("15:00:00", 20.0)), json.dumps(late), "[1]", '{"ts": "2026-']),
        encoding="utf-8")
    lines, missing = sg.read_events(str(tmp_path), SINCE, sg.when("2027-01-01T03:00Z"))
    assert [line["scan_start_to_simple_s"] for line in lines] == [20.0, 1.0] and missing == []
    assert sg.read_events(str(tmp_path), SINCE, UNTIL)[0] == lines[:1]
    # Wednesday to Sunday: the weekend never has a file.
    _, missing = sg.read_events(str(tmp_path), sg.when("2026-12-30T14:30Z"), sg.when("2027-01-03T21:00Z"))
    assert missing == ["events-2026-12-30.jsonl", "events-2027-01-01.jsonl"]


def _files(tmp_path):
    data, logs = tmp_path / "data", tmp_path / "events"
    data.mkdir()
    logs.mkdir()
    (data / "scan_telemetry.jsonl").write_text(
        "\n".join(json.dumps(row) for row in [_scan("14:00:00", 999.0), _scan("15:00:00", 20.0)]) + "\n",
        encoding="utf-8")
    (logs / "events-2026-12-31.jsonl").write_text(json.dumps(_simple("15:00:20", 18.0)) + "\n", encoding="utf-8")
    return ["--since", "2026-12-31T14:30Z", "--until", "2026-12-31T21:00Z",
            "--data-dir", str(data), "--events-dir", str(logs)]


def test_main_prints_one_json_object(tmp_path, capsys):
    assert sg.main(_files(tmp_path)) == 0
    out = json.loads(capsys.readouterr().out)
    assert list(out) == ["since", "until", "missing_event_files", "scans", "by_scenarios", "cache", "simple",
                         "posted", "warming", "rss_mb_max", "deploys", "verdicts"]
    assert out["scans"]["n"] == 1 and out["simple"]["n"] == 1 and out["missing_event_files"] == []


def test_the_script_runs_from_stdin_as_on_production(tmp_path):
    source = (ROOT / "scripts" / "perf" / "scan_goal_report.py").read_text(encoding="utf-8")
    done = subprocess.run([sys.executable, "-", *_files(tmp_path)], input=source, cwd=ROOT, encoding="utf-8",
                          capture_output=True, timeout=120, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["scans"]["n"] == 1


@pytest.mark.parametrize("argv", [[], ["--since", "2026-12-31T14:30Z"],
                                  ["--since", "2026-12-31T21:00Z", "--until", "2026-12-31T14:30Z"]])
def test_a_missing_or_reversed_range_is_refused(argv):
    with pytest.raises(SystemExit) as stop:
        sg.main(argv)
    assert stop.value.code == 2
```

- [ ] **Step 2: Run them, the new ones fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_scan_goal_report.py`
Expected: V282-1's 11 pass; the rest fail on the missing `verdicts`, `read_events` or `main` (the stdin test on empty output).

- [ ] **Step 3: Implement.** Replace the imports of `scripts/perf/scan_goal_report.py` with:

```python
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())      # run as a file from the repo root; on stdin it is there already

from swingbot.core.infra import events  # noqa: E402
from swingbot.core.infra.percentiles import percentile  # noqa: E402
from swingbot.core.infra.telemetry_archive import telemetry_rows  # noqa: E402
```

Replace the line `BUSY_SIGNALS = 10` with:

```python
#: The spec's acceptance table, fixed on 2027-01-01 before any data.
DURATION_P50_S, DURATION_P95_S = 25.0, 30.0
CRAWL_P50_S, LIVE_PRICES_P50_S = 8.0, 4.0
SCENARIO_DIFF_S = 4.0
CACHE_HIT_SHARE = 0.90
SIMPLE_P50_S, SIMPLE_P90_S = 25.0, 30.0
WARMING_OVER_P50_S = 5.0
#: Fewer than this and the bar waits for the next session.
MIN_SCANS_OF_A_KIND, MIN_ALERTS, MIN_WARMING_TICKERS = 5, 5, 10
BUSY_SIGNALS = 10
```

Insert above `goal_report`:

```python
def _verdict(value: float | None, bar: float, *, enough: bool = True, at_least: bool = False) -> dict:
    if value is None or not enough:
        return {"value": value, "bar": bar, "verdict": "WAIT"}
    passed = value >= bar if at_least else value <= bar
    return {"value": value, "bar": bar, "verdict": "PASS" if passed else "MISS"}


def verdicts(report: dict) -> dict:
    scans, kinds, simple, warm = (report[k] for k in ("scans", "by_scenarios", "simple", "warming"))
    p50, slowest = scans["duration_p50_s"], warm["duration_max_s"]
    over = None if p50 is None or slowest is None else round(slowest - p50, 3)
    alerts = simple["n"] >= MIN_ALERTS
    return {
        "duration_p50_s": _verdict(p50, DURATION_P50_S),
        "duration_p95_s": _verdict(scans["duration_p95_s"], DURATION_P95_S),
        "crawl_p50_s": _verdict(scans["crawl_p50_s"], CRAWL_P50_S),
        "live_prices_p50_s": _verdict(scans["live_prices_p50_s"], LIVE_PRICES_P50_S),
        "scenario_diff_s": _verdict(kinds["diff_s"], SCENARIO_DIFF_S,
                                    enough=min(kinds["busy_n"], kinds["quiet_n"]) >= MIN_SCANS_OF_A_KIND),
        "cache_hit_share": _verdict(report["cache"]["hit_share_after_first"], CACHE_HIT_SHARE, at_least=True),
        "simple_p50_s": _verdict(simple["p50_s"], SIMPLE_P50_S, enough=alerts),
        "simple_p90_s": _verdict(simple["p90_s"], SIMPLE_P90_S, enough=alerts),
        "warming_over_p50_s": _verdict(over, WARMING_OVER_P50_S, enough=warm["tickers"] >= MIN_WARMING_TICKERS),
    }


def read_events(events_dir: str, since: datetime, until: datetime) -> tuple[list[dict], list[str]]:
    """(lines in the range, names of absent weekday files). Files are named by New York
    day and only the last ten weekdays are kept: an absent one is not "no alerts"."""
    lines, missing = [], []
    day, last = events.ny_date(since), events.ny_date(until - timedelta(microseconds=1))
    while day <= last:
        path = os.path.join(events_dir, events.file_name(day))
        if os.path.exists(path):
            lines.extend(_json_lines(path))
        elif not events.is_weekend(day):
            missing.append(events.file_name(day))
        day += timedelta(days=1)
    return in_range(lines, "ts", since, until), missing


def _json_lines(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            try:
                line = json.loads(raw)
            except ValueError:           # the line being written right now
                continue
            if isinstance(line, dict):
                out.append(line)
    return out
```

Replace `goal_report` (it now ends with the verdicts) and append the command line below it:

```python
def goal_report(rows: list[dict], lines: list[dict], min_tickers: int = 115) -> dict:
    """The report over telemetry rows and event lines already cut to the range."""
    scans = goal_scans(rows, min_tickers)
    rss = [row["rss_mb"] for row in scans if _number(row.get("rss_mb"))]
    report = {"scans": scan_summary(scans), "by_scenarios": scenario_summary(scans),
              "cache": cache_summary(scans),
              "simple": alert_summary(lines, "alert.simple_posted", "scan_start_to_simple_s"),
              "posted": alert_summary(lines, "alert.posted", "scan_start_to_post_s"),
              "warming": warming_summary(scans), "rss_mb_max": max(rss, default=None),
              # Any deploy inside the range means the reading mixes two versions.
              "deploys": [{key: row.get(key) for key in ("at", "component", "sha")}
                          for row in rows if row.get("type") == "deploy"]}
    return {**report, "verdicts": verdicts(report)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scan and issue goal report (v282), read-only.")
    parser.add_argument("--since", type=when, required=True, help="ISO, UTC, inclusive")
    parser.add_argument("--until", type=when, required=True, help="ISO, UTC, exclusive")
    parser.add_argument("--min-tickers", type=int, default=115)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--events-dir", default=os.path.join("logs", "events"))
    return parser


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.since >= args.until:
        parser.error("--since must be before --until")
    rows = in_range(telemetry_rows(args.since, data_dir=args.data_dir), "at", args.since, args.until)
    lines, missing = read_events(args.events_dir, args.since, args.until)
    print(json.dumps({"since": args.since.isoformat(), "until": args.until.isoformat(),
                      "missing_event_files": missing, **goal_report(rows, lines, args.min_tickers)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run them, they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_scan_goal_report.py`
Expected: 34 passed.

Run: `python scripts/perf/scan_goal_report.py --since 2026-12-31T14:30Z --until 2026-12-31T21:00Z`
Expected: one JSON object and exit code 0. On the dev machine the figures are empty or from local scans.

- [ ] **Step 5: Commit**

```bash
git add scripts/perf/scan_goal_report.py tests/scripts/test_scan_goal_report.py
git commit -m "feat(v282): goal report verdicts and command line"
```

### Task V282-1b: The alert's own scan clock

**Model:** sonnet — one new event field through a small registry, its exact-field tests named here

**Files:**
- Modify: `swingbot/core/scanning/scan_events.py` (the registry at 25-29, `note_analysed` 43-52, `analysed_at` 55-61)
- Modify: `swingbot/commands/scanning/alerts.py` (`_emit_simple_posted`, 291-300)
- Modify: `swingbot/core/infra/event_catalogue.py` (the `alert.simple_posted` row)
- Modify: `tests/commands/test_latency_events_v273.py`, `tests/infra/test_event_catalogue.py`

**Interfaces:**
- Consumes: `scan_run._note_analysed` already calls `note_analysed(plan_id, at)` inside the alert's own scan, after
  `mark_scan_started()`. Neither call changes.
- Produces: `scan_events.scan_started_for(plan_id: str) -> float | None`, and the required field
  `scan_start_to_simple_s` (float >= 0 or `null`) on `alert.simple_posted`. V282-1's report reads the field.
  `_emit_simple_posted(plan, *, analysed_at)` keeps its signature.

Why the existing clock does not do: `seconds_since_scan_start` measures from the **last** scan started. With
simple-first on, the delivery side can post an alert after the next scan has begun, and the figure would then be
too small. The start is kept in the same registry entry as the analysed stamp, so both are evicted together and
the bound of 500 holds. After a bot restart between the two writes the field is `null` (Handoff 4). Leave
`alert.posted` and its `scan_start_to_post_s` alone.

- [ ] **Step 1: Write the failing tests.**

In `tests/infra/test_event_catalogue.py` the `SPEC` row becomes:

```python
    "alert.simple_posted": {"ticker", "horizon", "direction", "simple_signal_to_post_s",
                            "clamped",                                   # v273
                            "scan_start_to_simple_s"},                   # v282
```

In `tests/commands/test_latency_events_v273.py`, `test_the_simple_posted_row_is_catalogued` becomes:

```python
def test_the_simple_posted_row_is_catalogued():
    assert event_catalogue.CATALOGUE["alert.simple_posted"] == frozenset(
        {"ticker", "horizon", "direction", "simple_signal_to_post_s", "clamped",
         "scan_start_to_simple_s"})                                     # v282
```

`test_the_simple_post_emits_its_own_clock` becomes:

```python
def test_the_simple_post_emits_its_own_clock(emitted, at_1010):
    alerts._emit_simple_posted(PLAN, analysed_at=1003.5)
    assert emitted == [("alert.simple_posted", {"ticker": "AAPL", "horizon": "2w",
                                                "direction": "bullish",
                                                "simple_signal_to_post_s": 6.5,
                                                "scan_start_to_simple_s": None,   # v282: no scan noted
                                                "clamped": False})]
```

and above the line `# --- stages through _post_alert and _deliver_alert ---…` insert:

```python
# --- v282: the alert's own scan clock --------------------------------------------------

def _note_in_scan(monkeypatch, plan_id, *, started, analysed):
    monkeypatch.setattr(scan_events, "_started_at", started)
    scan_events.note_analysed(plan_id, analysed)


def test_the_simple_post_counts_from_the_start_of_its_own_scan(emitted, at_1010, monkeypatch):
    _note_in_scan(monkeypatch, "v273-p1", started=990.0, analysed=1003.5)
    monkeypatch.setattr(scan_events, "_started_at", 1005.0)            # a later scan has begun
    alerts._emit_simple_posted(PLAN, analysed_at=1003.5)
    fields = emitted[0][1]
    assert fields["scan_start_to_simple_s"] == 20.0 and fields["simple_signal_to_post_s"] == 6.5


def test_a_scan_start_in_the_future_reads_zero(emitted, at_1010, monkeypatch):
    _note_in_scan(monkeypatch, "v273-p1", started=1012.0, analysed=1003.5)
    alerts._emit_simple_posted(PLAN, analysed_at=1003.5)
    assert emitted[0][1]["scan_start_to_simple_s"] == 0.0


def test_each_plan_keeps_its_own_scan_start_and_the_read_does_not_consume_it(monkeypatch):
    _note_in_scan(monkeypatch, "p1", started=100.0, analysed=130.0)
    _note_in_scan(monkeypatch, "p2", started=400.0, analysed=420.0)
    assert [scan_events.scan_started_for(p) for p in ("p1", "p2", "p1")] == [100.0, 400.0, 100.0]
    assert scan_events.analysed_at("p1") == 130.0                       # the v263 stamp is unchanged


def test_an_unknown_plan_or_a_process_without_a_scan_has_no_scan_start(monkeypatch):
    _note_in_scan(monkeypatch, "p1", started=None, analysed=130.0)
    assert scan_events.scan_started_for("p1") is None and scan_events.analysed_at("p1") == 130.0
    assert [scan_events.scan_started_for(p) for p in ("nope", "", None)] == [None, None, None]


def test_the_scan_start_is_forgotten_with_its_analysed_stamp(monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", 50.0)
    for n in range(scan_events._ANALYSED_MAX + 1):
        scan_events.note_analysed(f"p{n}", 60.0)
    assert scan_events.scan_started_for("p0") is None and scan_events.scan_started_for("p1") == 50.0
```

- [ ] **Step 2: Run them, they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v273.py`
Expected: 7 failed (the two changed tests and the five new ones), with `scan_start_to_simple_s` missing or
`has no attribute 'scan_started_for'`.

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: 1 failed, `test_the_catalogue_is_exactly_the_spec_table`.

- [ ] **Step 3: Implement.**

`swingbot/core/infra/event_catalogue.py`:

```python
    "alert.simple_posted": frozenset({"ticker", "horizon", "direction",
                                      "simple_signal_to_post_s", "clamped",        # v273
                                      "scan_start_to_simple_s"}),                  # v282
```

`swingbot/core/scanning/scan_events.py`: replace the comment above `_ANALYSED_MAX`:

```python
#: v263: plan_id -> (wall-clock time its frame was analysed, v282: start of that scan or
#: None); newest last. In memory only, so a restart empties it (the outbox payload carries
#: the first stamp; the scan start is then unknown).
```

and replace `note_analysed` and `analysed_at` with:

```python
def note_analysed(plan_id: str, at: float) -> None:
    """Remember when `plan_id`'s frame was analysed (`time.time()`). Thread-safe,
    bounded to the newest `_ANALYSED_MAX` ids. It runs inside the plan's own scan,
    so that scan's start is kept beside the stamp (v282)."""
    if not plan_id or at is None:
        return
    with _analysed_lock:
        _analysed[plan_id] = (float(at), _started_at)
        _analysed.move_to_end(plan_id)
        while len(_analysed) > _ANALYSED_MAX:
            _analysed.popitem(last=False)


def analysed_at(plan_id: str) -> float | None:
    """The stamp noted for `plan_id`, or None. The read does not consume it: a
    retried send must find it again."""
    return _noted(plan_id)[0]


def scan_started_for(plan_id: str) -> float | None:
    """When the scan that analysed `plan_id` started (`time.time()`), or None. Unlike
    `seconds_since_scan_start` it never reads a later scan's start. Not consumed."""
    return _noted(plan_id)[1]


def _noted(plan_id: str) -> tuple[float | None, float | None]:
    if not plan_id:
        return None, None
    with _analysed_lock:
        return _analysed.get(plan_id, (None, None))
```

`swingbot/commands/scanning/alerts.py`: replace `_emit_simple_posted` with:

```python
def _scan_start_to_now_s(plan) -> float | None:
    """Seconds since the start of the plan's OWN scan (v282), None when this process
    did not note it. Never negative."""
    started = scan_events.scan_started_for(getattr(plan, "plan_id", None))
    return None if started is None else round(max(0.0, time.time() - started), 3)


def _emit_simple_posted(plan, *, analysed_at: float | None) -> None:
    """v273: one `alert.simple_posted` per simple-first mirror Discord accepted;
    simple_signal_to_post_s is frame analysed -> that ack, scan_start_to_simple_s (v282)
    the start of the alert's own scan -> that ack. Plan-less: nothing."""
    if plan is None:
        return
    seconds, clamped = _signal_clock(plan, analysed_at)
    events.emit("alert.simple_posted", ticker=getattr(plan, "ticker", None),
                horizon=getattr(plan, "horizon_key", None),
                direction=getattr(plan, "direction", None),
                simple_signal_to_post_s=seconds,
                scan_start_to_simple_s=_scan_start_to_now_s(plan), clamped=clamped)
```

- [ ] **Step 4: Run them, they pass; so do the registry's other readers, unedited**

Run each:

```bash
python scripts/dev/testrun.py file tests/commands/test_latency_events_v273.py
python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py
python scripts/dev/testrun.py file tests/commands/test_latency_events_v263.py
python scripts/dev/testrun.py file tests/scanning/test_scan_events.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_report.py
python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py
```

Expected: 0 failed in every file.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/scan_events.py swingbot/commands/scanning/alerts.py \
  swingbot/core/infra/event_catalogue.py tests/commands/test_latency_events_v273.py tests/infra/test_event_catalogue.py
git commit -m "feat(v282): simple alerts report seconds since their own scan began"
```

### Task V282-2: The guard converts the bins once per call

**Model:** opus — a price-integrity rule is restructured with its verdicts pinned

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py`
- Create: `tests/marketdata/test_rth_guard_linear.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces, private to the module, for V282-2b: `_Bins(frame, wall)`, `_read_bins(bins) -> _Bins`,
  `_day_slice(bins: _Bins, day) -> _Bins`; `_judge`, `_screen_days` and `_judge_rewrites` take a `_Bins`.
- Unchanged: the signature and result of `rebuild_bar`, `rebuild_frame`, `guard_bar`, `guard_frame`,
  `attribute_bar`, `screen_new_bars`, `screen_rewritten_bars`, `screen_write`, `bucketing`, `compare_bar`.

Today each rule sorts and converts the whole history for every judged day. Two properties keep the result
identical, and both are easy to break:

- **Sort once, never again.** Duplicate stamps may sort in any order, but one sort of the same input always gives
  the same one. Slices of sorted bins are not re-sorted.
- **The wall clock is not monotonic.** On the November Sunday 01:00 and 01:30 come twice. `searchsorted` still works
  because both edges of a slice (20:00 and midnight) lie outside that hour: every bin before an edge is smaller
  than it, every bin after it is not. Do not use `_day_slice` with other edges, and do not "fix" it by sorting `wall`.

`guard_frame` and `rebuild_frame` are not on the scan's judging path and keep their code.

- [ ] **Step 1: Write the tests.** The `_old_*` functions are a frozen copy of today's rules; never point them at
  the module's new helpers. Create `tests/marketdata/test_rth_guard_linear.py`:

```python
"""v282 V282-2: one screening call sorts and converts the bins once, and judges each
day on its own slice. The `_old_*` functions are the rules as they stood before
(every rule converting the whole history itself), frozen here as the reference."""
import random
from datetime import date, datetime, time, timedelta

import pandas as pd
import pytest

from swingbot.core.market.session import session_close
from swingbot.core.marketdata import rth_guard as g

NY = "America/New_York"
SPRING, AUTUMN = date(2026, 3, 9), date(2026, 11, 2)          # Mondays after the clock changes
HALF, CHRISTMAS_EVE = date(2026, 11, 27), date(2026, 12, 24)  # 13:00 closes
PLAIN = date(2026, 10, 15)
DAYS = (SPRING, AUTUMN, HALF, CHRISTMAS_EVE, PLAIN, date(2026, 3, 8), date(2026, 11, 1))


# --- the frozen old rules --------------------------------------------------------------

def _old_between(bins, day, span):
    frame = bins.sort_index()
    idx = pd.DatetimeIndex(frame.index)
    wall = idx.tz_convert(NY).tz_localize(None) if idx.tz is not None else idx
    d0, t0, d1, t1 = span
    start = pd.Timestamp(datetime.combine(day + timedelta(days=d0), t0))
    end = pd.Timestamp(datetime.combine(day + timedelta(days=d1), t1))
    return frame.loc[(wall >= start) & (wall < end)]


def _old_guard(bins, day):
    close = session_close(day)
    body = _old_between(bins, day, (0, time(9, 30), 0, close))
    if body.empty:
        return None
    half_hour_later = (datetime.combine(day, close) + timedelta(minutes=1)).time()
    cross = _old_between(bins, day, (0, close, 0, half_hour_later))
    last = float(cross["Open"].iloc[0]) if not cross.empty else float(body["Close"].iloc[-1])
    extended = _old_between(bins, day, (0, time(4, 0), 0, time(20, 0)))
    return {"Open": float(body["Open"].iloc[0]), "High": max(float(body["High"].max()), last),
            "Low": min(float(body["Low"].min()), last), "Close": last,
            "Volume": float(extended["Volume"].sum())}


def _old_open(value, bins, day, outside):
    first = _old_between(bins, day, (0, time(9, 30), 0, session_close(day))).iloc[0]
    if g._in_range(value, float(first["Low"]), float(first["High"])):
        return None
    return g.HELD if any(g._traded_at(value, span) for span in outside) else g.UNEXPLAINED


def _old_attribute(bar, bins, day):
    reference = _old_guard(bins, day)
    if reference is None:
        return None
    verdicts = {}
    for field in g.FIELDS:
        outside = [_old_between(bins, day, span) for span in g.ATTRIBUTION_SPANS[field]]
        value = float(bar[field])
        verdicts[field] = (_old_open(value, bins, day, outside) if field == "Open"
                           else g._VERDICTS[field](value, reference, None, day, outside))
    return (tuple(f for f in g.FIELDS if verdicts[f] == g.HELD),
            tuple(f for f in g.FIELDS if verdicts[f] == g.UNEXPLAINED))


# --- random bins and bars ----------------------------------------------------------------

def _tape(rng, first, last, *, tz="UTC", gaps=0.08, twins=0.04, shuffled=True):
    """30-minute bins from `first` to `last` (New York dates): some missing, some
    twice with different values, in no order."""
    stamps = pd.date_range(f"{first} 00:00", f"{last} 23:30", freq="30min", tz=NY)
    stamps = [ts for ts in stamps if rng.random() >= gaps]
    stamps += [ts for ts in stamps if rng.random() < twins]
    if shuffled:
        rng.shuffle(stamps)
    rows = []
    for _ in stamps:
        low, width = rng.uniform(95, 105), rng.uniform(0.1, 2.0)
        rows.append((low + width * rng.random(), low + width, low, low + width * rng.random(),
                     float(rng.randrange(100, 20000))))
    index = pd.DatetimeIndex(stamps)
    index = index.tz_convert(tz) if tz else index.tz_localize(None)
    return pd.DataFrame(rows, columns=list(g.FIELDS), index=index)


def _provider_bar(rng, bins, day):
    """The reference bar with random fields moved onto a leak, a random print or NaN."""
    bar = _old_guard(bins, day) or dict.fromkeys(g.FIELDS, 100.0)
    nights = [s for s in (_old_between(bins, day, span) for span in g.ATTRIBUTION_SPANS["High"]) if len(s)]
    for field in g.FIELDS:
        roll = rng.random()
        if roll < 0.35 and nights:
            night = rng.choice(nights)
            bar[field] = {"High": night["High"].max(), "Low": night["Low"].min(),
                          "Volume": bar["Volume"] + 0.9 * night["Volume"].sum(),
                          "Open": night["Open"].iloc[0], "Close": night["Close"].iloc[-1]}[field]
        elif roll < 0.45:
            bar[field] = bar[field] * rng.uniform(0.9, 1.1)
        elif roll < 0.48:
            bar[field] = float("nan")
    return {field: float(value) for field, value in bar.items()}


# --- parity --------------------------------------------------------------------------------

@pytest.mark.parametrize("day", DAYS, ids=str)
def test_every_verdict_equals_the_old_one_on_random_bins(day):
    rng = random.Random(day.toordinal())
    seen = set()
    for _ in range(40):
        bins = _tape(rng, day - timedelta(days=4), day + timedelta(days=2))
        bar = _provider_bar(rng, bins, day)
        verdict = g.attribute_bar(bar, bins, day)
        assert verdict == _old_attribute(bar, bins, day)
        assert g.guard_bar(bins, day) == _old_guard(bins, day)
        seen |= {bool(verdict[0]), 2 + bool(verdict[1])}
    assert seen == {0, 1, 2, 3}          # held, not held, unexplained and explained all occurred


def test_naive_bins_are_read_as_new_york_time():
    rng = random.Random(7)
    for _ in range(20):
        bins = _tape(rng, PLAIN - timedelta(days=3), PLAIN + timedelta(days=1), tz=None)
        bar = _provider_bar(rng, bins, PLAIN)
        assert g.attribute_bar(bar, bins, PLAIN) == _old_attribute(bar, bins, PLAIN)


def test_a_day_without_regular_bins_or_without_any_bins_has_no_verdict():
    bins = _tape(random.Random(1), PLAIN - timedelta(days=3), PLAIN - timedelta(days=1))
    bar = dict.fromkeys(g.FIELDS, 100.0)
    assert g.attribute_bar(bar, bins, PLAIN) is None
    assert g.attribute_bar(bar, None, PLAIN) is None
    assert g.attribute_bar(bar, bins.iloc[0:0], PLAIN) is None


# --- cost: count conversions and the bins read, never time ----------------------------------

@pytest.fixture
def conversions(monkeypatch):
    calls, real = [], pd.DatetimeIndex.tz_convert
    monkeypatch.setattr(pd.DatetimeIndex, "tz_convert",
                        lambda self, tz: calls.append(len(self)) or real(self, tz))
    return calls


def test_one_verdict_converts_the_bins_once(conversions):
    bins = _tape(random.Random(4), PLAIN - timedelta(days=30), PLAIN)
    bar = _old_guard(bins, PLAIN)
    conversions.clear()
    assert g.attribute_bar(bar, bins, PLAIN) == ((), ())
    assert conversions == [len(bins)]


@pytest.mark.parametrize("day", DAYS, ids=str)
def test_a_day_slice_holds_every_bin_from_2000_the_day_before_to_midnight(day):
    bins = _tape(random.Random(5), day - timedelta(days=3), day + timedelta(days=3), gaps=0.0)
    near = g._day_slice(g._read_bins(bins), day)
    want = _old_between(bins, day, (-1, time(20, 0), 1, time(0, 0)))
    pd.testing.assert_frame_equal(near.frame, want)
    assert len(near.wall) == len(want) <= 70           # 28 hours of half hours, twins included
```

- [ ] **Step 2: Run them: parity passes on today's code, the cost tests fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard_linear.py`
Expected: 9 passed, 8 failed. The nine parity tests must pass **before** the change: that shows the frozen copy is
today's behaviour. `test_one_verdict_converts_the_bins_once` counts many conversions; the seven slice tests have no
`_day_slice`. If a parity test fails here, stop and report it: do not edit the reference.

- [ ] **Step 3: Implement** in `swingbot/core/marketdata/rth_guard.py`

Insert below `_wall`:

```python
@dataclass(frozen=True, eq=False)       # holds a DataFrame: no field-wise ==
class _Bins:
    """Sorted bins beside their New York wall clock, so the clock is converted once."""
    frame: pd.DataFrame
    wall: pd.DatetimeIndex

    def between(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.frame.loc[(self.wall >= start) & (self.wall < end)]


def _read_bins(bins: pd.DataFrame) -> _Bins:
    frame = bins.sort_index()
    return _Bins(frame, _wall(frame))


def _day_slice(bins: _Bins, day: dt.date) -> _Bins:
    """The bins any rule reads for ``day``: 20:00 the calendar day before to
    midnight. A binary search is safe although the wall clock steps back at the
    end of daylight saving: the repeated hour (01:00-02:00) lies wholly on one
    side of both edges."""
    lo = bins.wall.searchsorted(_at(day, -1, TAPE_CLOSE))
    hi = bins.wall.searchsorted(_at(day, 1, _MIDNIGHT))
    return _Bins(bins.frame.iloc[lo:hi], bins.wall[lo:hi])
```

Replace `_rebuild_rth`, and replace `rebuild_bar` with `_rebuild` and `rebuild_bar`:

```python
def _rebuild_rth(bins: _Bins, day: dt.date) -> dict[str, float] | None:
    close_at = _at(day, 0, session_close(day))
    body = bins.between(_at(day, 0, RTH_OPEN), close_at)
    if body.empty:
        return None
    cross = bins.frame.loc[bins.wall == close_at]
    close = float(cross["Open"].iloc[0]) if not cross.empty else float(body["Close"].iloc[-1])
    return {"Open": float(body["Open"].iloc[0]),
            "High": max(float(body["High"].max()), close),
            "Low": min(float(body["Low"].min()), close),
            "Close": close,
            "Volume": float(body["Volume"].sum()) + float(cross["Volume"].sum())}


def _rebuild(bins: _Bins, day: dt.date, window: str) -> dict[str, float] | None:
    if window == "rth":
        return _rebuild_rth(bins, day)
    return _ohlcv(_span(bins, day, _SPANS[window]))


def rebuild_bar(bins: pd.DataFrame, day: dt.date, *, window: str = "rth") -> dict[str, float] | None:
    """``day``'s bar rebuilt from 30-minute ``bins`` in ``window``; None when the
    window holds no bin (rth: no bin from 09:30 to the close)."""
    _check_window(window)
    if bins is None or bins.empty:
        return None
    return _rebuild(_read_bins(bins), day, window)
```

Replace `guard_bar` with:

```python
def _guard(bins: _Bins, day: dt.date) -> dict[str, float] | None:
    rth = _rebuild(bins, day, "rth")
    if rth is None:
        return None
    return {**rth, "Volume": _rebuild(bins, day, "extended")["Volume"]}


def guard_bar(bins: pd.DataFrame, day: dt.date) -> dict[str, float] | None:
    """The baseline bar for ``day``: the rth rebuild with Volume summed over
    04:00-20:00 (today's SIP basis). None without a regular-session bin. Its
    Close is the approximate close (the cross print), the value the rebuild
    kill switch falls back to."""
    if bins is None or bins.empty:
        return None
    return _guard(_read_bins(bins), day)
```

Replace `_span` and `_open_verdict`:

```python
def _span(bins: _Bins, day: dt.date, span: tuple) -> pd.DataFrame:
    d0, t0, d1, t1 = span
    return bins.between(_at(day, d0, t0), _at(day, d1, t1))


def _open_verdict(value, reference, bins: _Bins, day, outside: list) -> str | None:
    first = bins.between(_at(day, 0, RTH_OPEN), _at(day, 0, session_close(day))).iloc[0]
    if _in_range(value, float(first["Low"]), float(first["High"])):
        return None
    return HELD if any(_traded_at(value, span) for span in outside) else UNEXPLAINED
```

In `_high_verdict`, `_low_verdict`, `_close_verdict` and `_volume_verdict` rename the unused parameter `frame` to
`bins`; their bodies do not change. Replace `attribute_bar` with:

```python
def _attribute(provider: Mapping[str, float], bins: _Bins,
               day: dt.date) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """attribute_bar on bins already read: the day is judged on its own slice."""
    near = _day_slice(bins, day)
    reference = _guard(near, day)
    if reference is None:
        return None
    verdicts = {f: _VERDICTS[f](float(provider[f]), reference, near, day,
                                [_span(near, day, s) for s in ATTRIBUTION_SPANS[f]])
                for f in FIELDS}
    return (tuple(f for f in FIELDS if verdicts[f] == HELD),
            tuple(f for f in FIELDS if verdicts[f] == UNEXPLAINED))


def attribute_bar(provider: Mapping[str, float], bins: pd.DataFrame,
                  day: dt.date) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """``(held, unexplained)`` fields of ``provider``'s bar for ``day``, each in
    FIELDS order: held when prints from one of the field's ATTRIBUTION_SPANS
    explain its discrepancy, unexplained for any other discrepancy. None when
    ``bins`` hold no regular-session bin for ``day``."""
    if bins is None or bins.empty:
        return None
    return _attribute(provider, _read_bins(bins), day)
```

In `_judge` change the type of `bins` to `_Bins` and its first statement to
`verdict = _attribute(bar, bins, day)`. In `_screen_days` and `_judge_rewrites` change the type of `bins` to
`_Bins`. Their two callers read the bins once:

```python
    # the last line of screen_new_bars
    return _screen_days(ticker, closed, _read_bins(bins), days, confirm)

    # in screen_rewritten_bars
    held, odd, confirmed, unchecked = _judge_rewrites(ticker, closed, _read_bins(bins), days, confirm)
```

- [ ] **Step 4: Run them, they pass; the guard's other tests pass unedited**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_rth_guard_linear.py
python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_guard.py
python scripts/dev/testrun.py file tests/marketdata/test_rth_rebuild_provider.py
python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py
python scripts/dev/complexity_gate.py
```

Expected: 17 passed in the first file, 0 failed in the others, and `VERDICT: PASS` from the gate.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard_linear.py
git commit -m "perf(v282): rth guard judges each day on its own slice"
```

### Task V282-2b: One write screens its bins with one conversion

**Model:** opus — the write path's all-or-nothing screen is restructured with its verdicts pinned

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py`
- Modify: `tests/marketdata/test_rth_guard_linear.py` (created by V282-2)

**Interfaces:**
- Consumes: V282-2's `_Bins`, `_read_bins`, and `_screen_days` / `_judge_rewrites` on a `_Bins`.
- Produces: `screen_write` with one fetch and one `tz_convert` of the bins, however many days it judges. Public
  signatures and results do not change. V282-13's inline fetches and the refresher (V282-11) both go through it.

After V282-2, `screen_write` still converts twice: once inside `screen_new_bars`, once inside
`screen_rewritten_bars`. Keep these three behaviours of today's `screen_write`:

- The rewritten days are recomputed on `new.kept`, not on `closed`: a held new bar shortens the frame first.
- With no new day the first result is a plain `GuardResult(kept=closed)`, with no `unchecked`, even when the fetch
  failed. The same holds for the second result with no rewritten day.
- Nothing new and nothing changed fetches nothing.

- [ ] **Step 1: Write the failing tests.** In `tests/marketdata/test_rth_guard_linear.py` add `timezone` to the
  `datetime` import and append:

```python
# --- the write path's screen -------------------------------------------------------------

NOW = datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc)


def _write(rng, first, last):
    """(closed, cached, bins): provider bars for each weekday, the first half cached and partly changed."""
    bins = _tape(rng, first - timedelta(days=1), last)
    days = [ts.date() for ts in pd.bdate_range(first, last) if _old_guard(bins, ts.date())]
    leaky = {day for day in days if rng.random() < 0.1}
    rows = [_provider_bar(rng, bins, day) if day in leaky else _old_guard(bins, day) for day in days]
    closed = pd.DataFrame(rows, index=pd.DatetimeIndex(days, name="Date"), columns=list(g.FIELDS))
    cached = closed.iloc[:len(days) // 2].copy()
    cached.loc[[rng.random() < 0.3 for _ in cached.index], "Volume"] += 500.0
    return closed, cached, bins


def _as_tuple(result):
    return (list(result.kept.index), result.mismatches, result.unchecked, result.unexplained,
            result.confirmed, getattr(result, "rewritten", None))


def test_screen_write_equals_the_old_judging_on_random_writes(monkeypatch):
    new_judge, seen = g._judge, set()
    for seed in range(10):
        closed, cached, bins = _write(random.Random(seed), date(2026, 10, 19), date(2026, 11, 30))

        def old_judge(ticker, bar, _bins, day, confirm, raw=bins):
            verdict = _old_attribute(bar, raw, day)
            return None if verdict is None else (*verdict, ())

        answers = []
        for judge in (new_judge, old_judge):
            monkeypatch.setattr(g, "_judge", judge)
            answers.append([_as_tuple(r) for r in g.screen_write(
                "AAPL", closed, cached, now=NOW, fetch=lambda *a: {"AAPL": bins})])
        assert answers[0] == answers[1]
        seen |= {bool(answers[0][0][1]), 2 + bool(answers[0][1][1])}
    assert seen == {0, 1, 2, 3}          # new and rewritten bars were each held at least once, and not


@pytest.mark.parametrize("first", [date(2026, 11, 16), date(2026, 6, 1)], ids=["two weeks", "six months"])
def test_one_screen_write_converts_the_bins_once_whatever_the_history(conversions, first):
    bins = _tape(random.Random(3), first - timedelta(days=1), date(2026, 11, 30), gaps=0.0)
    closed = g.guard_frame(bins)                                   # clean bars: nothing stops the screen early
    closed = closed.loc[closed.index >= pd.Timestamp(first)]
    cached = closed.iloc[:len(closed) // 2].assign(Volume=1.0)     # every cached bar is rewritten
    conversions.clear()
    new, rewritten = g.screen_write("AAPL", closed, cached, now=NOW, fetch=lambda *a: {"AAPL": bins})
    assert conversions == [len(bins)]
    assert len(rewritten.kept) == len(closed) and rewritten.rewritten == len(cached)
    assert new.unchecked is None and new.mismatches == ()


def test_a_write_without_bins_converts_nothing(conversions):
    closed = pd.DataFrame([dict.fromkeys(g.FIELDS, 100.0)],
                          index=pd.DatetimeIndex(["2026-11-30"], name="Date"))
    for answer in (None, {}, {"AAPL": None}, {"AAPL": closed.iloc[0:0]}):
        g.screen_write("AAPL", closed, None, now=NOW, fetch=lambda *a, got=answer: got)
    assert conversions == []
```

- [ ] **Step 2: Run them, two fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard_linear.py`
Expected: 19 passed, 2 failed: both cases of `test_one_screen_write_converts_the_bins_once_whatever_the_history`, with
two conversions instead of one.

- [ ] **Step 3: Implement** in `swingbot/core/marketdata/rth_guard.py`

Insert below `_default_fetch`:

```python
def _fetch_bins(fetch, ticker: str, start: dt.date, end: dt.date) -> tuple[_Bins | None, str | None]:
    """(bins, why there are none) of one fetch; the bins are sorted and converted here, once."""
    got = (fetch or _default_fetch)([ticker], start, end)
    if got is None:
        return None, UNCHECKED_NO_PROVIDER
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return None, UNCHECKED_FETCH_FAILED
    return _read_bins(bins), None
```

Replace `screen_new_bars` with:

```python
def _screen_new(ticker: str, closed: pd.DataFrame, days: list[dt.date],
                got: tuple[_Bins | None, str | None], confirm: Confirm | None) -> GuardResult:
    """screen_new_bars over ``days`` from an answer of _fetch_bins."""
    bins, unchecked = got
    if unchecked == UNCHECKED_NO_PROVIDER:
        return GuardResult(kept=closed, unchecked=unchecked)
    if unchecked:
        return GuardResult(kept=_before(closed, days[0]), unchecked=unchecked)
    return _screen_days(ticker, closed, bins, days, confirm)


def screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None,
                    now: dt.datetime,
                    fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                    confirm: Confirm | None = None) -> GuardResult:
    """Screen the rows of ``closed`` dated after ``after`` by attribute_bar: the
    first day with a held field (or no bins) and every later row are held out
    of ``kept``, so the cache never gains a hole; unexplained fields are only
    reported, and a held day ``confirm`` agrees with is kept. Rows older than
    Alpaca's intraday reach pass unchecked."""
    days = _checkable_days(closed, after, now)
    if not days:
        return GuardResult(kept=closed)
    return _screen_new(ticker, closed, days, _fetch_bins(fetch, ticker, days[0], days[-1]), confirm)
```

Replace `screen_rewritten_bars` with:

```python
def _screen_rewritten(ticker: str, closed: pd.DataFrame, days: list[dt.date],
                      got: tuple[_Bins | None, str | None], confirm: Confirm | None) -> RewriteResult:
    """screen_rewritten_bars over ``days`` from an answer of _fetch_bins."""
    bins, unchecked = got
    if unchecked == UNCHECKED_NO_PROVIDER:
        return RewriteResult(kept=closed, unchecked=unchecked, rewritten=len(days))
    if unchecked:
        return RewriteResult(kept=closed.iloc[0:0], unchecked=unchecked, rewritten=len(days))
    held, odd, confirmed, unchecked = _judge_rewrites(ticker, closed, bins, days, confirm)
    kept = closed.iloc[0:0] if held or unchecked else closed
    return RewriteResult(kept=kept, mismatches=held, unchecked=unchecked, unexplained=odd,
                         confirmed=confirmed, rewritten=len(days))


def screen_rewritten_bars(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                          now: dt.datetime,
                          fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                          confirm: Confirm | None = None) -> RewriteResult:
    """Re-screen the rows of ``closed`` that rewrite a cached bar inside the
    reach with different values (a full or overlap-mismatch refetch). All or
    nothing: one held day, one day without bins, or a failed fetch empties
    ``kept``, so the write persists nothing and the whole cached frame stays;
    re-adjusted and unadjusted bars never mix. No provider: the rewrite lands."""
    days = _rewritten_days(closed, cached, now)
    if not days:
        return RewriteResult(kept=closed)
    return _screen_rewritten(ticker, closed, days, _fetch_bins(fetch, ticker, days[0], days[-1]), confirm)
```

Replace `screen_write` with:

```python
def screen_write(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                 now: dt.datetime,
                 fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                 confirm: Confirm | None = None) -> tuple[GuardResult, RewriteResult]:
    """(new, rewritten) for one write, from one fetch: new bars are the rows
    after ``cached``'s last bar (screen_new_bars), rewritten bars the changed
    cached ones (screen_rewritten_bars over new.kept). Persist ``rewritten.kept``."""
    after = None if cached is None or cached.empty else pd.DatetimeIndex(cached.index).max()
    fresh, changed = _checkable_days(closed, after, now), _rewritten_days(closed, cached, now)
    if not fresh and not changed:
        return GuardResult(kept=closed), RewriteResult(kept=closed)
    got = _fetch_bins(fetch, ticker, min(fresh + changed), max(fresh + changed))
    new = _screen_new(ticker, closed, fresh, got, confirm) if fresh else GuardResult(kept=closed)
    changed = _rewritten_days(new.kept, cached, now)
    if not changed:
        return new, RewriteResult(kept=new.kept)
    return new, _screen_rewritten(ticker, new.kept, changed, got, confirm)
```

- [ ] **Step 4: Run them, they pass; the guard's other tests pass unedited**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_rth_guard_linear.py
python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_guard.py
python scripts/dev/complexity_gate.py
```

Expected: 21 passed in the first file, 0 failed in the others, and `VERDICT: PASS` from the gate.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard_linear.py
git commit -m "perf(v282): one conversion of the bins per daily write"
```

