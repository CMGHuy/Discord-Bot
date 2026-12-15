# v273 part 5 — Events report, docs, release and the two switch-on sessions

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff decisions apply.

This part measures and ships the work of parts 1-4. V273-14 rewrites `scripts/reports/early_post_report.py` as a reader of the v261 events file of one New York session. It reports both alert clocks, the open-window split, clamped, fallback and `level_mismatch` counts, scan duration p50, `SCAN_WORKERS` and the worker RSS, and prints the spec's pre-registered pass rules. It never reads the v263 shadow file. V273-15 documents the four switches, the read-back and the rollback order. V273-16 releases with both switches `off`. V273-17 and V273-18 each turn one switch on for one full NYSE weekday session through `mirror-prod`, read it after 02:00 Berlin, and record the verdict in the spec's `## Results`. V273-17 and V273-18 run on `main` after the deploy and never in a worktree. No task here runs the full suite; CI runs it after the push.

---

# Phase 5 — Report, docs, release, rollout

### Task V273-14: Events report: both clocks per NY session

**Model:** sonnet — a whole-file rewrite of a small report against fixed event fields, with exact-value tests.

**Files:**
- Modify, or Create if V263-24 already deleted it: `scripts/reports/early_post_report.py` (whole file, written with `Write`)
- Modify, or Create if V263-24 already deleted it: `tests/scanning/test_early_post_report.py` (whole file; it stays in the `scanning-early-post` suite through its `test_early*` glob, no `suites.toml` edit)

**The V263-24 edge (index § Parallelisation).** V263-24 (v263 part 8, still pending) deletes both files above together with the shadow dry run, because today's report reads only `logs/early_post_shadow.jsonl`. This task rewrites both files whole as a reader of the v261 events file. The new report never imports `early_shadow` and never opens the shadow file, so the shadow can go without it. Preferred order: V263-24 first, then this task, whose full-file `Write` recreates the two files. If this task merges first, the controller drops the two report deletions (and the `early_post_report` part of its absence grep) from V263-24 before V263-24 runs. Never run both in the same worktree batch. Check which case holds before Step 1: `git ls-files scripts/reports/early_post_report.py swingbot/core/scanning/early_shadow.py`.

This task builds the numbers and the JSON/text output. V273-14b adds the pass rules and the `--previous` comparison (split for the 20 KB cap).

**Interfaces:**
- Consumes: the event line head from `swingbot/core/infra/events.py::build_line` (`ts` as an aware ISO string, `event`, `container`, `pid`, `scan_id`); `events.file_name(d) -> "events-<date>.jsonl"`, `events.ny_date(ts) -> date`, `events.NY`; `config.EVENTS_DIR` (`config.py:70`); `swingbot.core.infra.percentiles.percentile(values, q) -> float | None` (linear interpolation, rounded to 3 places, ignores None/bool/non-finite, None when empty). Event fields: `alert.simple_posted` (`ticker`, `horizon`, `direction`, `simple_signal_to_post_s`, `clamped`; V273-4); `alert.posted` (`signal_to_post_s`, the five `alerts.POSTED_STAGE_KEYS`, `clamped`; extras `fallback`, `level_mismatch` from V273-7, absent on v263-path posts); `scan.finished` (`duration_s`; extras `scan_workers`, `render_worker_rss_mb` from V273-10).
- Produces (V273-14b, V273-17, V273-18):
  - `early_post_report.load_session(events_dir: str, day: date) -> list[dict]` — the object lines of `events-<day>.jsonl`; `[]` without the file; blank, non-JSON and non-object lines are skipped.
  - `early_post_report.session_report(lines: list[dict]) -> dict` — keys `alerts`, `simple_posts`, `simple_signal_to_post_s`, `signal_to_post_s` (each `{"n", "p50", "p90"}`), `open_window` (the same two clocks, 09:30 ≤ NY time < 10:00), `stages_p50`, `clamped`, `fallback`, `fallback_pct`, `level_mismatch`, `duplicate_simple_keys`, `scans`, `scan_duration_s_p50`, `scan_workers`, `render_worker_rss_mb_max`.
  - `early_post_report.main(argv=None) -> int` — `--date`, `--events-dir`, `--json`; exit 1 when the day has no events file. Private helpers V273-14b edits: `_parser()`, `_print_report(r)`, `_fmt(value)`.

- [ ] **Step 1: Write the failing tests.** Replace `tests/scanning/test_early_post_report.py` whole (the old `compare`/shadow tests go with the shadow input):

```python
"""v273 V273-14: one NY session's alert clocks from the v261 events file."""
import inspect
import json
from datetime import date

import pytest

from scripts.reports import early_post_report as rep
from swingbot.core.infra import events

DAY = date(2026, 12, 16)      # a Wednesday; New York is UTC-5 in December
PREV = date(2026, 12, 15)


def _line(event, ts, **fields):
    return {"ts": ts, "event": event, "container": "bot", "pid": 1, "scan_id": "s1", **fields}


def _simple(ts, ticker, seconds, *, clamped=False, horizon="2w"):
    return _line("alert.simple_posted", ts, ticker=ticker, horizon=horizon, direction="bullish",
                 simple_signal_to_post_s=seconds, clamped=clamped)


def _posted(ts, ticker, seconds, *, clamped=False, fallback=False, level_mismatch=False, **stages):
    return _line("alert.posted", ts, ticker=ticker, horizon="2w", direction="bullish",
                 signal_to_post_s=seconds, scan_start_to_post_s=seconds + 60.0,
                 clamped=clamped, fallback=fallback, level_mismatch=level_mismatch, **stages)


def _scan(ts, duration, **extra):
    return _line("scan.finished", ts, duration_s=duration, tickers=92, phases_s={},
                 alerts=1, errors=0, **extra)


LINES = [
    _scan("2026-12-16T14:20:00.000+00:00", 100.0, scan_workers=4, render_worker_rss_mb=210.5),
    _simple("2026-12-16T14:35:00.000+00:00", "AAPL", 6.0),          # 09:35 ET: open window
    _posted("2026-12-16T14:36:00.000+00:00", "AAPL", 25.0, render_queue_s=1.0, render_s=8.0,
            render_pickle_s=0.2, embed_s=1.0, simple_to_full_s=19.0),
    _simple("2026-12-16T15:10:00.000+00:00", "MSFT", 12.0),         # 10:10 ET: outside it
    _posted("2026-12-16T15:11:00.000+00:00", "MSFT", 28.0, fallback=True, render_queue_s=3.0,
            render_s=10.0, render_pickle_s=0.4, embed_s=1.0, simple_to_full_s=16.0),
    _scan("2026-12-16T15:40:00.000+00:00", 120.0, scan_workers=4, render_worker_rss_mb=230.0),
    _simple("2026-12-16T16:00:00.000+00:00", "NVDA", 20.0),
    _posted("2026-12-16T16:01:00.000+00:00", "NVDA", 40.0, clamped=True),   # no stage fields
    _scan("2026-12-16T16:40:00.000+00:00", 110.0),                          # no v273 extras
    _line("scan.started", "2026-12-16T16:41:00.000+00:00"),
]


def test_both_clocks_carry_n_p50_and_p90():
    out = rep.session_report(LINES)
    assert out["simple_signal_to_post_s"] == {"n": 3, "p50": 12.0, "p90": 18.4}
    assert out["signal_to_post_s"] == {"n": 3, "p50": 28.0, "p90": 37.6}
    assert (out["alerts"], out["simple_posts"]) == (3, 3)


def test_the_open_window_keeps_0930_to_1000_et_only():
    assert rep.session_report(LINES)["open_window"] == {
        "simple_signal_to_post_s": {"n": 1, "p50": 6.0, "p90": 6.0},
        "signal_to_post_s": {"n": 1, "p50": 25.0, "p90": 25.0}}


@pytest.mark.parametrize("ts, inside", [
    ("2026-12-16T14:30:00.000+00:00", True), ("2026-12-16T14:59:59.999+00:00", True),
    ("2026-12-16T15:00:00.000+00:00", False), ("2026-12-16T14:29:59.999+00:00", False),
    ("not a time", False), (None, False)])
def test_the_open_window_bounds(ts, inside):
    assert rep._in_open_window({"ts": ts}) is inside


def test_stages_counts_and_scan_numbers():
    out = rep.session_report(LINES)
    assert out["stages_p50"] == {"render_queue_s": 2.0, "render_s": 9.0, "render_pickle_s": 0.3,
                                 "embed_s": 1.0, "simple_to_full_s": 17.5}
    assert (out["clamped"], out["fallback"], out["fallback_pct"]) == (1, 1, 33.33)
    assert (out["level_mismatch"], out["duplicate_simple_keys"]) == (0, 0)
    assert (out["scans"], out["scan_duration_s_p50"]) == (3, 110.0)
    assert (out["scan_workers"], out["render_worker_rss_mb_max"]) == (4, 230.0)


def test_the_stage_keys_are_the_alert_posted_stage_keys():
    from swingbot.commands.scanning import alerts
    assert rep.STAGE_KEYS == alerts.POSTED_STAGE_KEYS


def test_a_second_simple_post_for_one_key_and_a_level_mismatch_are_counted():
    lines = LINES + [_simple("2026-12-16T17:00:00.000+00:00", "AAPL", 5.0),
                     _simple("2026-12-16T17:00:00.000+00:00", "MSFT", 5.0, horizon="4w"),
                     _posted("2026-12-16T17:01:00.000+00:00", "TSLA", 9.0, level_mismatch=True)]
    out = rep.session_report(lines)
    assert (out["duplicate_simple_keys"], out["level_mismatch"]) == (1, 1)   # AAPL 2w only


def test_an_empty_session():
    out = rep.session_report([])
    assert (out["alerts"], out["fallback_pct"], out["scans"]) == (0, 0.0, 0)
    assert out["signal_to_post_s"] == {"n": 0, "p50": None, "p90": None}
    assert out["scan_duration_s_p50"] is None and out["scan_workers"] is None
    assert out["render_worker_rss_mb_max"] is None


def _write(tmp_path, day, lines, head=""):
    path = tmp_path / events.file_name(day)
    path.write_text(head + "".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return str(tmp_path)


def test_load_session_reads_the_ny_day_file_and_skips_bad_lines(tmp_path):
    folder = _write(tmp_path, DAY, LINES[:2], head="not json\n\n[1, 2]\n")
    assert rep.load_session(folder, DAY) == LINES[:2]
    assert rep.load_session(folder, PREV) == []


def test_main_prints_json_for_the_day(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["date"] == "2026-12-16" and out["alerts"] == 3
    assert out["signal_to_post_s"] == {"n": 3, "p50": 28.0, "p90": 37.6}


def test_main_prints_the_text_report(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16"]) == 0
    text = capsys.readouterr().out.splitlines()
    assert "simple_signal_to_post_s: p50 12.0 s, p90 18.4 s (n=3)" in text
    assert "signal_to_post_s: p50 28.0 s, p90 37.6 s (n=3)" in text
    assert "open window 09:30-10:00 ET: simple p50 6.0 s (n=1); full p50 25.0 s (n=1)" in text
    assert "fallback: 1 of 3 (33.33%)" in text


def test_main_without_a_file_returns_1(tmp_path, capsys):
    assert rep.main(["--events-dir", str(tmp_path), "--date", "2026-12-16"]) == 1
    assert "no events for 2026-12-16" in capsys.readouterr().out


def test_a_malformed_date_is_an_argparse_error(tmp_path):
    with pytest.raises(SystemExit):
        rep.main(["--events-dir", str(tmp_path), "--date", "16.12.2026"])


def test_the_report_never_reads_the_v263_shadow_file():
    source = inspect.getsource(rep)
    assert "early_shadow" not in source and "SHADOW_PATH" not in source
```

The numbers: p90 of [6, 12, 20] is 12 + 8 × 0.8 = 18.4; of [25, 28, 40] it is 28 + 12 × 0.8 = 37.6. The NVDA post has no stage fields (a v263-path post), so the stage p50s come from two values each.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_report.py`
Expected: FAIL. On today's report, `rep.session_report`, `rep.load_session`, `rep._in_open_window` and `rep.STAGE_KEYS` raise `AttributeError`, `--date`/`--events-dir` are unknown arguments, and the shadow test fails on `early_shadow` in the source. If V263-24 already deleted the report, collection fails with `ImportError` instead.

- [ ] **Step 3: Write the report.** Replace `scripts/reports/early_post_report.py` whole:

```python
"""v273 V273-14: one New York session's alert clocks, read from the v261 events file.

Reports both clocks (simple and full), the 09:30-10:00 ET open-window split,
per-stage p50s, the clamped, fallback and level_mismatch counts, scan duration
p50, SCAN_WORKERS and the chart worker's RSS. It reads only the events file;
the v263 shadow dry run is not an input (V263-24 removes it).

    python scripts/reports/early_post_report.py [--date YYYY-MM-DD] [--events-dir DIR] [--json]

On the VM:
  bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <day>"
"""
import argparse
import json
import math
import os
import sys
from collections import Counter
from datetime import date, datetime, time as dtime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from swingbot import config  # noqa: E402
from swingbot.core.infra import events  # noqa: E402
from swingbot.core.infra.percentiles import percentile  # noqa: E402

#: The open burst, when resting orders are placed (reported, not judged).
OPEN_WINDOW = (dtime(9, 30), dtime(10, 0))
#: alerts.POSTED_STAGE_KEYS, kept local so the report never imports discord.
STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s", "simple_to_full_s")


def load_session(events_dir: str, day: date) -> list[dict]:
    """The object lines of one NY day's events file; [] without the file."""
    path = os.path.join(events_dir, events.file_name(day))
    if not os.path.exists(path):
        return []
    lines = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict):
                lines.append(line)
    return lines


def _of(lines: list[dict], name: str) -> list[dict]:
    return [line for line in lines if line.get("event") == name]


def _numbers(values) -> list[float]:
    return [v for v in values
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]


def _clock(lines: list[dict], field: str) -> dict:
    values = _numbers(line.get(field) for line in lines)
    return {"n": len(values), "p50": percentile(values, 50), "p90": percentile(values, 90)}


def _clocks(simple: list[dict], posted: list[dict]) -> dict:
    return {"simple_signal_to_post_s": _clock(simple, "simple_signal_to_post_s"),
            "signal_to_post_s": _clock(posted, "signal_to_post_s")}


def _in_open_window(line: dict) -> bool:
    try:
        ts = datetime.fromisoformat(line.get("ts"))
    except (TypeError, ValueError):
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return OPEN_WINDOW[0] <= ts.astimezone(events.NY).time() < OPEN_WINDOW[1]


def _window(lines: list[dict]) -> list[dict]:
    return [line for line in lines if _in_open_window(line)]


def _true(lines: list[dict], field: str) -> int:
    return sum(1 for line in lines if line.get(field) is True)


def _duplicate_simple_keys(simple: list[dict]) -> int:
    keys = Counter((x.get("ticker"), x.get("horizon"), x.get("direction")) for x in simple)
    return sum(1 for count in keys.values() if count > 1)


def _alert_numbers(simple: list[dict], posted: list[dict]) -> dict:
    alerts, fallback = len(posted), _true(posted, "fallback")
    return {"alerts": alerts, "simple_posts": len(simple), **_clocks(simple, posted),
            "open_window": _clocks(_window(simple), _window(posted)),
            "stages_p50": {key: percentile((x.get(key) for x in posted), 50) for key in STAGE_KEYS},
            "clamped": _true(simple + posted, "clamped"), "fallback": fallback,
            "fallback_pct": round(100 * fallback / alerts, 2) if alerts else 0.0,
            "level_mismatch": _true(posted, "level_mismatch"),
            "duplicate_simple_keys": _duplicate_simple_keys(simple)}


def _scan_numbers(scans: list[dict]) -> dict:
    rss = _numbers(x.get("render_worker_rss_mb") for x in scans)
    workers = [x["scan_workers"] for x in scans if x.get("scan_workers") is not None]
    return {"scans": len(scans),
            "scan_duration_s_p50": percentile((x.get("duration_s") for x in scans), 50),
            "scan_workers": workers[-1] if workers else None,
            "render_worker_rss_mb_max": max(rss) if rss else None}


def session_report(lines: list[dict]) -> dict:
    """Every number the rollout verdict records, for one session's lines."""
    simple, posted = _of(lines, "alert.simple_posted"), _of(lines, "alert.posted")
    return {**_alert_numbers(simple, posted), **_scan_numbers(_of(lines, "scan.finished"))}


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


def _clock_text(clock: dict) -> str:
    return f"p50 {_fmt(clock['p50'])} s, p90 {_fmt(clock['p90'])} s (n={clock['n']})"


def _window_text(window: dict) -> str:
    simple, full = window["simple_signal_to_post_s"], window["signal_to_post_s"]
    return (f"open window 09:30-10:00 ET: simple p50 {_fmt(simple['p50'])} s (n={simple['n']}); "
            f"full p50 {_fmt(full['p50'])} s (n={full['n']})")


def _print_report(r: dict) -> None:
    print(f"session {r['date']}: {r['alerts']} alerts, {r['simple_posts']} simple posts, "
          f"{r['scans']} scans")
    print(f"simple_signal_to_post_s: {_clock_text(r['simple_signal_to_post_s'])}")
    print(f"signal_to_post_s: {_clock_text(r['signal_to_post_s'])}")
    print(_window_text(r["open_window"]))
    print("stages p50: " + ", ".join(f"{k} {_fmt(v)}" for k, v in r["stages_p50"].items()))
    print(f"clamped: {r['clamped']}; level_mismatch: {r['level_mismatch']}; "
          f"duplicate simple keys: {r['duplicate_simple_keys']}")
    print(f"fallback: {r['fallback']} of {r['alerts']} ({r['fallback_pct']}%)")
    print(f"scan duration p50: {_fmt(r['scan_duration_s_p50'])} s; "
          f"SCAN_WORKERS {_fmt(r['scan_workers'])}; "
          f"worker RSS max {_fmt(r['render_worker_rss_mb_max'])} MB")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="v273 alert clocks for one NY session")
    p.add_argument("--date", type=date.fromisoformat, default=None,
                   help="NY session date (default: today in New York)")
    p.add_argument("--events-dir", default=None, help="default: config.EVENTS_DIR")
    p.add_argument("--json", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    events_dir = args.events_dir or config.EVENTS_DIR
    day = args.date or events.ny_date(datetime.now(timezone.utc))
    lines = load_session(events_dir, day)
    if not lines:
        print(f"no events for {day.isoformat()} in {events_dir}")
        return 1
    report = {"date": day.isoformat(), **session_report(lines)}
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`date.fromisoformat` raises `ValueError` on `16.12.2026`, so argparse exits with status 2, which the `SystemExit` test pins.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_report.py`
Expected: PASS, 0 failed, 0 xfailed.

Run: `python scripts/dev/complexity_gate.py`
Expected: nothing reported for `scripts/reports/early_post_report.py`.

Run: `git grep -n "early_shadow\|SHADOW_PATH" -- scripts/reports/early_post_report.py tests/scanning/test_early_post_report.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/early_post_report.py tests/scanning/test_early_post_report.py
git commit -m "feat(v273): early_post_report reads one NY session's events, both alert clocks (V273-14)"
```

### Task V273-14b: Events report: the pre-registered pass rules and the previous session

**Model:** sonnet — five threshold checks against the spec's verbatim numbers, a second-file read, exact-string tests.

**Files:**
- Modify: `scripts/reports/early_post_report.py` (module docstring usage line; new constants after the imports; new `_verdict`, `_rule_1`, `_rule_2`, `_rule_5`, `verdicts`, `_previous_p50`; `_print_report`, `_parser` and `main` replaced as shown)
- Modify: `tests/scanning/test_early_post_report.py` (append the tests below)

**Interfaces:**
- Consumes: V273-14's `load_session`, `session_report`, `_fmt`, `_clock_text`, `_window_text`, `LINES`, `_scan`, `_write`, `DAY`, `PREV` (test module).
- Produces (V273-17, V273-18):
  - `early_post_report.verdicts(report: dict) -> dict[str, str]` — keys `rule_1`, `rule_2`, `rule_3_events`, `rule_4`, `rule_5`; values `PASS`/`FAIL`, rule 5 `PASS (+x.xx %)`/`FAIL (+x.xx %)` or `n/a (no --previous session)`; under 5 alerts only `{"session": "NOT JUDGED (<n> alerts, fewer than 5)"}`.
  - `main` gains `--previous YYYY-MM-DD`; the report gains `previous_scan_duration_s_p50` and `verdicts`.

The rules, verbatim from spec § Rollout (pre-registered 2026-12-15, before any data): a session with fewer than 5 alerts is not judged. (1) `simple_signal_to_post_s` p50 ≤ 15 s and p90 ≤ 30 s. (2) `signal_to_post_s` p50 ≤ 30 s. (3) 0 alerts posted without a stored plan and paper trade, 0 rows with two simple posts, 0 `level_mismatch`. (4) fallback posts ≤ 5 % of the session's alerts. (5) scan duration p50 no more than 10 % above the previous full weekday's. The report judges the events part of rule 3 (`level_mismatch`, a second `alert.simple_posted` for one ticker/horizon/direction). The stored-plan and paper-trade part is a read-only `psql` check in V273-17 Step 7. Which rules a session is judged on (1, 3, 4, 5 or 2, 3, 4, 5) is the rollout task's call; the report prints them all. A clock with `n == 0` fails its rule, because a switched-on session that posted alerts but no simple post is a failure, not a pass.

- [ ] **Step 1: Write the failing tests.** Append to `tests/scanning/test_early_post_report.py`:

```python
def _judged(**over):
    base = {"alerts": 6, "simple_signal_to_post_s": {"n": 6, "p50": 15.0, "p90": 30.0},
            "signal_to_post_s": {"n": 6, "p50": 30.0, "p90": 50.0}, "level_mismatch": 0,
            "duplicate_simple_keys": 0, "fallback_pct": 5.0, "scan_duration_s_p50": 110.0,
            "previous_scan_duration_s_p50": 100.0}
    return {**base, **over}


def test_the_pass_rules_hold_at_their_exact_limits():
    assert rep.verdicts(_judged()) == {"rule_1": "PASS", "rule_2": "PASS", "rule_3_events": "PASS",
                                       "rule_4": "PASS", "rule_5": "PASS (+10.00 %)"}


@pytest.mark.parametrize("over, rule, verdict", [
    ({"simple_signal_to_post_s": {"n": 6, "p50": 15.1, "p90": 20.0}}, "rule_1", "FAIL"),
    ({"simple_signal_to_post_s": {"n": 6, "p50": 10.0, "p90": 30.5}}, "rule_1", "FAIL"),
    ({"simple_signal_to_post_s": {"n": 0, "p50": None, "p90": None}}, "rule_1", "FAIL"),
    ({"signal_to_post_s": {"n": 6, "p50": 30.2, "p90": 40.0}}, "rule_2", "FAIL"),
    ({"signal_to_post_s": {"n": 0, "p50": None, "p90": None}}, "rule_2", "FAIL"),
    ({"level_mismatch": 1}, "rule_3_events", "FAIL"),
    ({"duplicate_simple_keys": 1}, "rule_3_events", "FAIL"),
    ({"fallback_pct": 5.01}, "rule_4", "FAIL"),
    ({"scan_duration_s_p50": 111.0}, "rule_5", "FAIL (+11.00 %)"),
    ({"scan_duration_s_p50": 90.0}, "rule_5", "PASS (-10.00 %)"),
    ({"previous_scan_duration_s_p50": None}, "rule_5", "n/a (no --previous session)"),
    ({"scan_duration_s_p50": None}, "rule_5", "n/a (no --previous session)"),
])
def test_each_rule_fails_on_its_own_number(over, rule, verdict):
    assert rep.verdicts(_judged(**over))[rule] == verdict


def test_fewer_than_five_alerts_is_not_judged():
    assert rep.verdicts(_judged(alerts=4)) == {"session": "NOT JUDGED (4 alerts, fewer than 5)"}


def test_main_reads_the_previous_session_for_rule_5(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    _write(tmp_path, PREV, [_scan("2026-12-15T15:00:00.000+00:00", 100.0)])
    argv = ["--events-dir", folder, "--date", "2026-12-16", "--previous", "2026-12-15", "--json"]
    assert rep.main(argv) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["previous_scan_duration_s_p50"] == 100.0
    assert out["verdicts"] == {"session": "NOT JUDGED (3 alerts, fewer than 5)"}


def test_main_without_previous_reports_none(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["previous_scan_duration_s_p50"] is None


def test_the_text_report_prints_each_rule_and_the_psql_pointer(tmp_path, capsys):
    six = LINES + [_line("alert.posted", f"2026-12-16T18:0{i}:00.000+00:00", ticker=f"T{i}",
                         horizon="2w", direction="bullish", signal_to_post_s=20.0,
                         scan_start_to_post_s=80.0, clamped=False) for i in range(3)]
    folder = _write(tmp_path, DAY, six)
    _write(tmp_path, PREV, [_scan("2026-12-15T15:00:00.000+00:00", 100.0)])
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--previous", "2026-12-15"]) == 0
    text = capsys.readouterr().out.splitlines()
    assert "scan duration p50: 110.0 s (previous 100.0 s); SCAN_WORKERS 4; worker RSS max 230.0 MB" in text
    assert "rule_1: PASS" in text            # simple p50 12.0 s, p90 18.4 s
    assert "rule_4: FAIL" in text            # 1 fallback of 6 alerts = 16.67 %
    assert "rule_5: PASS (+10.00 %)" in text
    assert "rule 3 (stored plan and paper trade): read-only psql check, not in the events" in text
```

Six alerts (three from `LINES`, three added) make the session judged; one fallback of six is 16.67 %, so rule 4 fails; scan p50 110 s against a previous 100 s is +10.00 %, exactly at the limit, so rule 5 passes.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_report.py`
Expected: FAIL — `rep.verdicts` raises `AttributeError`; `--previous` is an unknown argument (argparse exits 2); the JSON has no `previous_scan_duration_s_p50`. V273-14's tests still pass.

- [ ] **Step 3: Implement.** In `scripts/reports/early_post_report.py`, change the docstring's usage line to:

```text
    python scripts/reports/early_post_report.py [--date YYYY-MM-DD] [--previous YYYY-MM-DD]
                                                [--events-dir DIR] [--json]
```

and its second paragraph's last sentence to: "It reads only the events file and prints the spec's pre-registered pass rules (2026-12-15); the v263 shadow dry run is not an input (V263-24 removes it)."

Add after the imports, above `OPEN_WINDOW`:

```python
#: Spec § Rollout, pass rules pre-registered 2026-12-15 (before any data).
MIN_ALERTS = 5
SIMPLE_P50_S, SIMPLE_P90_S = 15.0, 30.0
FULL_P50_S = 30.0
FALLBACK_PCT = 5.0
SCAN_SLOWDOWN_PCT = 10.0
```

Add after `session_report`:

```python
def _verdict(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def _rule_1(report: dict) -> bool:
    clock = report["simple_signal_to_post_s"]
    return clock["n"] > 0 and clock["p50"] <= SIMPLE_P50_S and clock["p90"] <= SIMPLE_P90_S


def _rule_2(report: dict) -> bool:
    clock = report["signal_to_post_s"]
    return clock["n"] > 0 and clock["p50"] <= FULL_P50_S


def _rule_5(report: dict) -> str:
    previous, current = report.get("previous_scan_duration_s_p50"), report.get("scan_duration_s_p50")
    if not previous or current is None:
        return "n/a (no --previous session)"
    pct = round(100 * (current / previous - 1), 2)
    return f"{_verdict(pct <= SCAN_SLOWDOWN_PCT)} ({pct:+.2f} %)"


def verdicts(report: dict) -> dict[str, str]:
    """Pass rules 1, 2, 3 (events part), 4 and 5; a thin session is not judged."""
    if report["alerts"] < MIN_ALERTS:
        return {"session": f"NOT JUDGED ({report['alerts']} alerts, fewer than {MIN_ALERTS})"}
    clean = report["level_mismatch"] == 0 and report["duplicate_simple_keys"] == 0
    return {"rule_1": _verdict(_rule_1(report)), "rule_2": _verdict(_rule_2(report)),
            "rule_3_events": _verdict(clean),
            "rule_4": _verdict(report["fallback_pct"] <= FALLBACK_PCT),
            "rule_5": _rule_5(report)}


def _previous_p50(events_dir: str, day: date | None) -> float | None:
    if day is None:
        return None
    return session_report(load_session(events_dir, day))["scan_duration_s_p50"]
```

Replace the last `print` of `_print_report` (the `scan duration p50` line) with:

```python
    print(f"scan duration p50: {_fmt(r['scan_duration_s_p50'])} s "
          f"(previous {_fmt(r['previous_scan_duration_s_p50'])} s); "
          f"SCAN_WORKERS {_fmt(r['scan_workers'])}; "
          f"worker RSS max {_fmt(r['render_worker_rss_mb_max'])} MB")
    for rule, verdict in r["verdicts"].items():
        print(f"{rule}: {verdict}")
    print("rule 3 (stored plan and paper trade): read-only psql check, not in the events")
```

In `_parser`, add after the `--date` argument:

```python
    p.add_argument("--previous", type=date.fromisoformat, default=None,
                   help="the previous full weekday, for rule 5's scan-duration comparison")
```

In `main`, replace the line `report = {"date": day.isoformat(), **session_report(lines)}` with:

```python
    report = {"date": day.isoformat(), **session_report(lines),
              "previous_scan_duration_s_p50": _previous_p50(events_dir, args.previous)}
    report["verdicts"] = verdicts(report)
```

A `--previous` day without a file gives `None`, so rule 5 prints `n/a (no --previous session)` rather than inventing a baseline.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_report.py`
Expected: PASS, 0 failed, 0 xfailed (V273-14's tests unchanged; `test_main_prints_the_text_report` still finds its four lines).

Run: `python scripts/dev/complexity_gate.py`
Expected: nothing reported for `scripts/reports/early_post_report.py` (`verdicts` and `_print_report` stay under 6).

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/early_post_report.py tests/scanning/test_early_post_report.py
git commit -m "feat(v273): early_post_report prints the pre-registered pass rules and the rule-5 baseline (V273-14b)"
```

### Task V273-15: Docs: switch table, rollback order, lifecycle notes

**Model:** haiku — documentation text given verbatim below, placed at named anchors, checked by grep.

**Needs:** V273-13b and V273-14b merged into the plan's branch (the docs name their behaviour and the report's flags).

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` — the v263 section's read-back bullet that names the shadow report (under `### v263 early alerts and stream monitor rollout`, today :1055-1059), and a new section `### v273 simple-first alerts and chart render process rollout` inserted directly before `### v266 session clock and RTH-only daily bars`.
- Modify: `docs/deploy/LIFECYCLE_NOTIFICATIONS.md` — a new `## Alert rows with simple-first (v273)` section directly before `## Rollback`, and a closing paragraph in `## Rollback` after the **v263 `alert` rows** paragraph.
- Modify, only if `guide_sources.py` names it in Step 3: `docs/guide/03-pipeline.md` (and any other chapter it names). Not in the ledger row; the close-out rule for guide `sources:` applies to this plan's diff.
- `.env.example` is not edited here: V273-1 added the four keys. Step 4 only checks them.

**Interfaces:**
- Consumes: the four config keys and their defaults (V273-1: `ALERT_SIMPLE_FIRST` `off`, `ALERT_FULL_HOLD_S` `120`, `CHART_RENDER_PROCESS` `off`, `CHART_RENDER_TIMEOUT_S` `20`; the hold floor `2 × CHART_RENDER_TIMEOUT_S + 30`); payload keys `full_pending` (V273-3) and `simple_done_at` (V273-5); the tick count `reheld` (V273-5); the report flags `--date`, `--previous` (V273-14, V273-14b); `scan.finished` extras `scan_workers`, `render_worker_rss_mb` (V273-10).
- Produces: the `DEPLOY_HETZNER.md` v273 switch table whose rows V273-17 and V273-18 update.

- [ ] **Step 1: Rewrite the v263 shadow-report bullet.** In `docs/deploy/DEPLOY_HETZNER.md`, under `Session read-back (read-only):` in the v263 section, replace the bullet that starts `- Early posting against the shadow end-of-scan set` (four lines, ending `(V263-24).`) with:

```markdown
- Alert clocks for one NY session (v273: read from the events file, never the shadow file):
  `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <YYYY-MM-DD> --previous <previous weekday>"`.
  The shadow end-of-scan set (`logs/early_post_shadow.jsonl`) is removed one
  release after the `ALERT_EARLY_POST` verdict (V263-24); the report stays.
```

If V263-24 has already removed or rewritten that bullet, put this bullet where it stood and leave V263-24's own text untouched.

- [ ] **Step 2: Add the v273 rollout section.** Insert directly before the line `### v266 session clock and RTH-only daily bars`:

````markdown
### v273 simple-first alerts and chart render process rollout

| Flag | Default | Production value | Set |
|---|---|---|---|
| `ALERT_SIMPLE_FIRST` | `off` | `off` | with the v273 release (V273-16) |
| `CHART_RENDER_PROCESS` | `off` | `off` | with the v273 release (V273-16) |
| `ALERT_FULL_HOLD_S` | `120` | default, never set in `.env` | — |
| `CHART_RENDER_TIMEOUT_S` | `20` | default, never set in `.env` | — |

All four are `.env` keys (admin section "Scanning & Session"), hot-reloaded on SIGHUP.
`ALERT_SIMPLE_FIRST` is read once per scan, so a scan already running keeps
the order it started with. `CHART_RENDER_PROCESS` is read per render call.
`ALERT_SIMPLE_FIRST=on` needs `ALERT_EARLY_POST=on`; without it the bot
logs one warning per config load and posts as before. `ALERT_FULL_HOLD_S`
below `2 × CHART_RENDER_TIMEOUT_S + 30` is raised to `max(120, floor)` with
one warning naming the floor.

What each switch does:
- `ALERT_SIMPLE_FIRST=on`: once the plan is stored and the paper trade is
  logged, the simple alert posts to the simple-alerts channel (cooldown
  recorded there). The full alert with its chart follows silently from the
  same stored plan when the `alert-finisher` thread fills it. A full part
  not filled within `ALERT_FULL_HOLD_S` posts the plan's fallback embed
  without a chart (`fallback` on `alert.posted`).
- `CHART_RENDER_PROCESS=on`: alert charts render in one spawned worker
  process (bot container only) instead of the scan's threads. A render past
  `CHART_RENDER_TIMEOUT_S` (counted from the job's start) is killed, the pool
  is recreated, and that chart renders in-thread. After 3 failures in one
  scan the rest of that scan renders in-thread. A SIGHUP that turns the
  switch off shuts the worker down. The worker's RSS is on every
  `scan.finished` event (`render_worker_rss_mb`), beside `scan_workers`.

One switch per full NYSE weekday session, in order: `ALERT_SIMPLE_FIRST`
(V273-17), then `CHART_RENDER_PROCESS` (V273-18). Set and unset each through
`mirror-prod`, then update the row above and commit:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST on && docker compose kill -s HUP bot"`.
Read each session after 02:00 Berlin (20:00 New York), when the day's
events file is complete. The pass rules are pre-registered in the v273 spec
(§ Rollout). A session with fewer than 5 alerts is not judged, and the next
weekday is the session.

Session read-back (read-only):
- Config: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.ALERT_FULL_HOLD_S, c.CHART_RENDER_TIMEOUT_S, c.SCAN_WORKERS)\""`.
- Clocks and rules: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <YYYY-MM-DD> --previous <previous weekday>"`.
- Rows still waiting for their full part:
  `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc->>'kind' = 'alert' AND doc->'payload'->>'full_pending' = 'true'\""`.

Rollback, in this order:
1. Both switches `off` first (`env_set.py` + `docker compose kill -s HUP bot`).
   New rows then go through the v263 two-phase path.
2. Wait until the pending-full count above is 0. That takes at most
   `ALERT_FULL_HOLD_S` after the last early scan.
3. Only then roll the code back with `scripts/ops/rollback_code.sh`
   (code-only, v220; `/rollback`) to a v263-or-newer image. Older images block
   `alert` rows (LIFECYCLE_NOTIFICATIONS.md § Rollback). A v263-era image that
   meets a leftover `full_pending` row posts its stored simple embed and the
   plan's fallback full embed without a chart: degraded, not lost. Step 2
   exists to avoid that.
````

- [ ] **Step 3: Lifecycle notes.** In `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`, insert directly before `## Rollback`:

```markdown
## Alert rows with simple-first (v273)

With `ALERT_SIMPLE_FIRST=on` (and `ALERT_EARLY_POST=on`) an `alert` row has
three phases. The stub is written as in v263. The simple fill stores the
simple embed and sets `full_pending: true`, which makes the row due at once.
Delivery then posts only the simple alert, records the symbol cooldown, and
re-holds the row (outcome `reheld` in the tick log) with `simple_done_at` set
and its attempt count lowered by one, so the hold never counts toward
`ALERT_MAX_ATTEMPTS`. The full fill stores the full embed and the chart path
and clears `full_pending`. The next claim posts the full alert silently, with
no second simple post and no second cooldown record. A row still
`full_pending` when its `ALERT_FULL_HOLD_S` hold expires posts the plan's
fallback embed without a chart. A plan that ends between the two posts is
acknowledged stale; its own lifecycle message is delivered as usual. A
re-held row counts as pending in the health panel, so an oldest-pending age
up to `ALERT_FULL_HOLD_S` is normal while this switch is on. A row without
`full_pending` (any v263 row) takes the v263 path unchanged.
```

Then append to `## Rollback`, after the **v263 `alert` rows** paragraph:

```markdown
**v273 `full_pending` rows.** Before any image rollback, set
`ALERT_SIMPLE_FIRST=off` and wait until no undelivered `alert` row has
`full_pending: true` (DEPLOY_HETZNER.md § v273 simple-first alerts and chart
render process rollout gives the read-only count). A v263-era image that
meets such a row posts its stored simple embed and the plan's fallback full
embed without a chart.
```

- [ ] **Step 4: Check the guide and `.env.example`.** On the plan's branch run:

```bash
python scripts/dev/guide_sources.py "$(git merge-base main HEAD)..HEAD"
git grep -n "^ALERT_SIMPLE_FIRST=off\|^ALERT_FULL_HOLD_S=120\|^CHART_RENDER_PROCESS=off\|^CHART_RENDER_TIMEOUT_S=20" -- .env.example
```

Expected: the second command prints four lines (V273-1). A missing one is a V273-1 defect: stop and report it, do not add it here.

For each chapter the first command names, read its paragraph about the touched source and decide whether a reader sees a change. `docs/guide/03-pipeline.md` lists `scan_run.py:run_scan`. If it is named, add this sentence at the end of the paragraph that starts `The plan is posted with its chart, and a paper trade is opened from it.`:

```markdown
With simple-first posting switched on, the short text version reaches the simple-alerts channel first, as soon as the plan is stored and its paper trade logged, and the full alert with its chart follows, usually within a minute. Both come from the same stored plan, so the levels never differ.
```

Then set that chapter's front-matter `reviewed_for:` to the bot version V273-16 will release: read `VERSION.json` now and take the next minor of its `bot` line (`2.24.1` today gives `2.25.0`; use whatever the file says at the time). Any other chapter it names whose text stays true gets only the `reviewed_for:` change. If the command names no chapter, write `guide: no reader-visible change` in the commit body below.

- [ ] **Step 5: Verify**

```bash
git grep -n "### v273 simple-first alerts and chart render process rollout" -- docs/deploy/DEPLOY_HETZNER.md
git grep -n "## Alert rows with simple-first (v273)\|v273 \`full_pending\` rows" -- docs/deploy/LIFECYCLE_NOTIFICATIONS.md
git grep -n "early_post_report.py --since" -- docs/deploy/DEPLOY_HETZNER.md
```

Expected: one hit, two hits, no hit (the old `--since` read-back is gone; the new report has no such flag). Check that the new section sits directly above `### v266` (`git grep -n "^### v2[67]" -- docs/deploy/DEPLOY_HETZNER.md` lists `v263`, `v273`, `v266`, `v267` in that order).

- [ ] **Step 6: Commit**

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/deploy/LIFECYCLE_NOTIFICATIONS.md
git add docs/guide/03-pipeline.md   # only if Step 4 changed it
git commit -m "docs(v273): simple-first and render-process switch table, rollback order, alert-row phases (V273-15)"
```

### Task V273-16: Release: bump per `Bump:`, deploy with both switches off

**Model:** haiku — a version bump, a regenerated file and read-only checks, all named below.

**Needs:** every code and docs task (V273-1 … V273-15, with the split ids V273-7b, 9b, 12b, 13b and 14b) merged to `main`, CI green on that merge. This task runs on `main`, not in a worktree.

**Files:**
- Modify: `VERSION.json` (the `bot` line and `bot_updated` only)
- Modify: `swingbot/admin/version_history.json` (regenerated, never hand-edited; the ledger's `version_history.json`)

**Interfaces:**
- Consumes: the index header `**Bump:** bot minor`; `scripts/dev/build_version_matrix.py`.
- Produces: the release that V273-17 and V273-18 switch on. The plan's `/close-out` later finds this release already made and does **not** bump again (record it in the Handoff, Step 7).

- [ ] **Step 1: Resolve the bump from disk.** Read `VERSION.json` now, never this plan or memory. `Bump: bot minor` raises the middle number of `bot` and zeroes the last (`2.24.1` today gives `2.25.0`; if another release landed first, bump from whatever the file says). The `ui` line and `ui_updated` stay as they are. Set `bot_updated` to Berlin local time in the existing `YYYY-MM-DD HH-MM-SS` format. Git Bash has no timezone data, so take `date -u +"%Y-%m-%d %H-%M-%S"` and add one hour (CET, winter).

- [ ] **Step 2: Check the matrix test still holds before regenerating**

Run: `python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py`
Expected: PASS, 0 failed, 0 xfailed.

- [ ] **Step 3: Commit the bump alone**

```bash
git add VERSION.json
git commit -m "release(bot): <new version> -- simple-first alerts and the chart render process, both switches off (v273)"
```

- [ ] **Step 4: Regenerate and commit the history as its own next commit**

```bash
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): <new version> -- simple-first alerts and the chart render process, both switches off (v273)"
```

Then run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_versions.py`
Expected: PASS, 0 failed, 0 xfailed.

- [ ] **Step 5: Confirm production keeps both switches off (read-only).** The defaults are `off` and V273-1 never sets them in `.env`, but a hand edit would change that:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -c '^ALERT_SIMPLE_FIRST=on\|^CHART_RENDER_PROCESS=on' .env; grep '^ALERT_EARLY_POST=' .env"
```

Expected: `0`, then `ALERT_EARLY_POST=on` (V263-22's switch). A non-zero count means someone set a v273 switch early: ask the partner before deploying. `ALERT_EARLY_POST` not `on` means V273-17's switch would do nothing (the bot warns and posts as before), so tell the partner now.

- [ ] **Step 6: Deploy.** Ask the partner with `AskUserQuestion`, one question: "Push main and deploy the v273 release (<new version>) with both switches off?" Options: "Push and deploy now (Recommended)", "Later today", "Not now". Only on the first answer push `main` (`git push origin main`; CI builds and deploys, `docs/deploy/DEPLOY_HETZNER.md`). Watch the run until it is green and fix any failing test alone (CLAUDE.md § pipeline watch). Then read back:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep '\"bot\"' VERSION.json && docker compose ps bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.ALERT_FULL_HOLD_S, c.CHART_RENDER_TIMEOUT_S, c.SCAN_WORKERS)\""
```

Expected: `"bot": "<new version>"` (the host checkout the deploy reset to), the bot container running, then `on off off 120 20 <workers>`. After the first scheduled scan of the next session, the newest `scan.finished` line carries `scan_workers` and `render_worker_rss_mb: null` (worker off):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep '\"scan.finished\"' logs/events/events-<NY date>.jsonl | tail -1"
```

Anything else means the release is not live or the switches are not off: stop and report.

- [ ] **Step 7: Handoff and commit.** Append the next numbered item to the index's `## Handoff` (`docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md`):

```markdown
15. **V273-16 release (<date>): bot <new version>, deployed <UTC time>, both v273 switches `off`.** The release commits are <sha bump> and <sha history>; `/close-out` does not bump again. V273-17 is next.
```

```bash
git add docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md
git commit -m "docs(v273): release <new version> deployed with both switches off (V273-16)"
```

### Task V273-17: Rollout 1: `ALERT_SIMPLE_FIRST=on`, verdict on rules 1, 3, 4, 5

**Model:** sonnet — a production switch through `mirror-prod` and a verdict read off fixed, pre-registered numbers, with the write-up given as a template.

**Needs:** V273-16 deployed (index Handoff item 15), both v273 switches `off`, `ALERT_EARLY_POST=on` on production. This task changes no code and runs on `main`.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-15-v273-simple-first-alerts-design.md` (`## Results`: the placeholder line `_Filled after each switch-on session._` is replaced by this task's subsection; V273-18 appends below it)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `ALERT_SIMPLE_FIRST` row of the v273 table, V273-15) — the `mirror-prod` record of the `.env` flip
- Modify: `docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` (`## Handoff`: one new item; not in the ledger row)
- Scratch, never committed: `<scratchpad>/v273_integrity.sql`

**Interfaces:**
- Consumes: `scripts/reports/early_post_report.py` with `--date`, `--previous` and its `verdicts` keys `rule_1`, `rule_3_events`, `rule_4`, `rule_5` (V273-14, V273-14b); the queue table `manual_close_notify` (`doc->>'kind'`, `doc->'payload'->>'plan_id'`, `doc->>'delivered_message_id'`, `delivered_at`), `plans.plan_id`, `trades.doc->>'plan_id'`; payload key `simple_done_at` (V273-5).
- Produces: the verdict `PASS` or `FAIL` in the spec's Results and the index Handoff. V273-18 starts only from a recorded `PASS`.

**Pass rules (spec § Rollout, pre-registered 2026-12-15, verbatim numbers).** This session is judged on rules 1, 3, 4 and 5; all four must hold:
1. `simple_signal_to_post_s` p50 ≤ **15 s** and p90 ≤ **30 s** (report `rule_1`).
3. Integrity: **0** alerts posted without a stored plan and paper trade (Step 2's query, both counts), **0** rows with two simple posts and **0** `level_mismatch` (report `rule_3_events`).
4. Fallback-embed posts ≤ **5 %** of the session's alerts (report `rule_4`).
5. Scan duration p50 no more than **10 %** above the previous full weekday's (report `rule_5`, with `--previous` = the last full weekday before the session, which ran with `ALERT_SIMPLE_FIRST=off`).

A session with fewer than 5 alerts is not judged (the report prints `NOT JUDGED`); the switch stays on and the next weekday is the session. Rule 2 (`signal_to_post_s` p50 ≤ 30 s) is reported here but judged only in V273-18, with both switches on. The open-window split is reported, never judged. A FAIL turns the switch back `off` through `mirror-prod`, and the Results record why.

- [ ] **Step 1: Confirm the release (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep '\"bot\"' VERSION.json && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.ALERT_FULL_HOLD_S, c.SCAN_WORKERS)\"; ls logs/events | tail -3"
```

Expected: the V273-16 version (or newer), `on off off 120 <workers>`, and the last weekday's events file. Anything else: stop.

- [ ] **Step 2: Write the integrity query** to `<scratchpad>/v273_integrity.sql`:

```sql
-- V273-17/18 scratch (never committed): rule 3's stored-plan and paper-trade part, read-only.
-- psql -v day=YYYY-MM-DD -f -   (day = the NY session date)
SELECT count(*) AS posted,
       count(*) FILTER (WHERE p.plan_id IS NULL) AS no_stored_plan,
       count(*) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM trades t
           WHERE t.doc->>'plan_id' = q.doc->'payload'->>'plan_id')) AS no_paper_trade,
       count(*) FILTER (WHERE q.doc->'payload' ? 'simple_done_at') AS simple_first_rows
FROM manual_close_notify q
LEFT JOIN plans p ON p.plan_id = q.doc->'payload'->>'plan_id'
WHERE q.doc->>'kind' = 'alert'
  AND q.doc->>'delivered_message_id' ~ '^[0-9]+$'
  AND (q.delivered_at AT TIME ZONE 'America/New_York')::date = :'day'::date;
```

Only rows Discord accepted count (`delivered_message_id` is a numeric message ID; `held` and other non-posts are excluded). An `alert` row exists only for an early post, so end-of-scan alerts are outside this check, as they are outside the switch.

- [ ] **Step 3: Dry-run both on the last full weekday (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <last weekday> --previous <weekday before it>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<last weekday> -f -" < "<scratchpad>/v273_integrity.sql"
```

Expected: the report prints its lines with `0 simple posts` (switch off) and a `signal_to_post_s` n above 0 if early alerts posted; the query prints one row with `no_stored_plan` and `no_paper_trade` at 0 and `simple_first_rows` 0. A non-zero integrity count here predates v273: record it as the baseline and tell the partner before going on. A traceback or SQL error means a name above is wrong: fix the scratch file, never production.

- [ ] **Step 4: Ask the partner.** `AskUserQuestion`, one question with these options:
  - "Turn `ALERT_SIMPLE_FIRST` on for the `<date>` session (Recommended)"
  - "Pick another weekday"
  - "Not now"

  The session must be a full NYSE weekday: skip half days (Christmas Eve, the day after Thanksgiving) and days with a planned deploy. Any answer except the first ends the task for now; nothing is recorded.

- [ ] **Step 5: Flip the switch through `mirror-prod`** before that day's first scheduled scan, at the latest the Berlin evening before. Invoke the `mirror-prod` skill first, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST on && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST)\" && docker compose logs --since 2m bot 2>&1 | grep -c 'needs ALERT_EARLY_POST=on\|below its floor'"
```

Expected: `on on`, and a count of 0 (neither V273-1 warning: "ALERT_SIMPLE_FIRST=on needs ALERT_EARLY_POST=on" nor the hold floor). Set the `ALERT_SIMPLE_FIRST` row of the DEPLOY_HETZNER v273 table to `on` with the UTC time (`date -u`) and "V273-17, session <date>", then commit on `main`:

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v273): ALERT_SIMPLE_FIRST=on on production for the <date> session"
```

- [ ] **Step 6: First-scan check (read-only)**, after the session's first scheduled scan that posted an alert:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -c '\"alert.simple_posted\"' logs/events/events-<date>.jsonl; docker compose logs --since 2h bot 2>&1 | grep -c 'StoreWriteHalt\|scan.early_post.finisher\|simple_send_failed\|level_mismatch\|Traceback'"
```

Expected: at least one `alert.simple_posted`, and 0 for the second count. A `StoreWriteHalt`, a `scan.early_post.finisher*` swallow, a `Traceback` from the `alert-finisher` thread, or any `level_mismatch` means: switch back `off` now as in Step 9 and record a FAIL with the log lines. One `simple_send_failed` is a Discord send error that the retry covers; note it and go on.

- [ ] **Step 7: Read the session** after 02:00 Berlin (20:00 New York), when the tape is closed and the day's events file is complete:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <date> --previous <previous full weekday>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <date> --previous <previous full weekday> --json" > "<scratchpad>/v273_<date>.json"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<date> -f -" < "<scratchpad>/v273_integrity.sql"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<previous full weekday> -f -" < "<scratchpad>/v273_integrity.sql"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 30h bot 2>&1 | grep -c 'scan.early_post.finisher\|simple_send_failed\|level_mismatch\|StoreWriteHalt'"
```

The report's `rule_1`, `rule_3_events`, `rule_4` and `rule_5` lines and the query's two counts are the numbers of record. `rule_2` is copied into the Results as reported.

- [ ] **Step 8: Write the Results.** In the spec, replace `_Filled after each switch-on session._` with this subsection, every `<>` filled from Step 7:

```markdown
### Rollout step 2: `ALERT_SIMPLE_FIRST=on`, <date> (V273-17)

Switch on <UTC time> (mirror commit <sha>), NY session <date>, bot <version>.
`ALERT_FULL_HOLD_S` <s>; `SCAN_WORKERS` <w>; worker RSS n/a (`CHART_RENDER_PROCESS=off`).

| Measure | Value | Target | Result |
|---|---|---|---|
| `simple_signal_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | p50 ≤ 15 s and p90 ≤ 30 s (rule 1) | <PASS/FAIL> |
| `signal_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | p50 ≤ 30 s (rule 2, judged in V273-18) | — |
| Open window 09:30–10:00 ET: simple p50 (n); full p50 (n) | <s> s (<n>); <s> s (<n>) | reported, not judged | — |
| Stage p50s: render_queue / render / render_pickle / embed / simple_to_full | <a> / <b> / <c> / <d> / <e> s | reported | — |
| Posted without stored plan; without paper trade | <a>; <b> (previous weekday <a'>; <b'>) | 0; 0 (rule 3) | <PASS/FAIL> |
| Two simple posts for one key; `level_mismatch` | <k>; <m> | 0; 0 (rule 3) | <PASS/FAIL> |
| Fallback posts | <f> of <n> (<pct> %) | ≤ 5 % (rule 4) | <PASS/FAIL> |
| Scan duration p50 against <previous full weekday> | <x> s vs <y> s (<+z> %) | ≤ +10 % (rule 5) | <PASS/FAIL> |
| Clamped clocks | <c> | reported | — |
| Finisher / simple-phase log lines | <count> | 0 expected | — |

**Verdict: <PASS | FAIL>.** <One sentence naming the deciding numbers.>
```

  On FAIL, add one paragraph: which rule failed, by how much, which stage p50 carries the time (the spec records per-stage timings to show where a miss lands), and the time and mirror commit of the switch back to `off`. Whatever the verdict, add one sentence comparing the open-window simple p50 with the session's: that is the burst when resting orders are placed.

- [ ] **Step 9: Act on the verdict.**
  - **PASS:** the switch stays `on`; the DEPLOY_HETZNER row stays `on` with its date and "V273-17 PASS".
  - **FAIL:** invoke `mirror-prod` again, then `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST off && docker compose kill -s HUP bot"`. Read it back as in Step 5 (expect `on off`), then wait until the pending-full count of DEPLOY_HETZNER § v273 is 0, and set the row to `off` with the time and "V273-17 FAIL". V273-18 then waits: ask the partner whether to fix and repeat this task first.
  - **Not judged (under 5 alerts):** append one line to the Results subsection, "<date>: <n> alerts, not judged; next session <date>", and repeat Steps 6-8 on the next full weekday with the same switch.

- [ ] **Step 10: Handoff and commit.** Append the next numbered item to the index's `## Handoff`:

```markdown
16. **V273-17 verdict (<date>): <PASS | FAIL>.** `ALERT_SIMPLE_FIRST` is <on | off> on production since <UTC time>. <The deciding numbers in one line: simple p50/p90, fallback %, scan p50 change, integrity counts.> V273-18 is <next | waiting for a fix>.
```

```bash
git add docs/superpowers/specs/2026-12-15-v273-simple-first-alerts-design.md docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v273): rollout step 2 results, ALERT_SIMPLE_FIRST verdict <PASS|FAIL>"
```

### Task V273-18: Rollout 2: `CHART_RENDER_PROCESS=on`, verdict on rules 2, 3, 4, 5

**Model:** sonnet — the second production switch through `mirror-prod`, judged the same way as V273-17 with the worker's RSS recorded.

**Needs:** V273-17's verdict `PASS` recorded (index Handoff item 16), so `ALERT_SIMPLE_FIRST=on` stays on and rule 2 is judged with both switches on, as the spec requires. After a V273-17 FAIL this task does not start until the partner decides (V273-17 Step 9). This task changes no code and runs on `main`. It reuses `<scratchpad>/v273_integrity.sql` from V273-17 Step 2; if the scratchpad was cleared, write it again from there.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-15-v273-simple-first-alerts-design.md` (`## Results`: a new subsection appended below V273-17's)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `CHART_RENDER_PROCESS` row of the v273 table)
- Modify: `docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` (`## Handoff`: one new item; not in the ledger row)

**Interfaces:**
- Consumes: `scripts/reports/early_post_report.py` `--date`, `--previous`, `verdicts` keys `rule_2`, `rule_3_events`, `rule_4`, `rule_5`, and `render_worker_rss_mb_max`, `scan_workers`, `stages_p50` (V273-14, V273-14b); `scan.finished` extra `render_worker_rss_mb` (V273-10); the integrity query (V273-17 Step 2).
- Produces: the final rollout verdict; the plan is then ready for `/close-out` (no bump: V273-16 released it).

**Pass rules (spec § Rollout, pre-registered 2026-12-15, verbatim numbers).** This session is judged on rules 2, 3, 4 and 5; all four must hold:
2. `signal_to_post_s` p50 ≤ **30 s**, with both switches on (report `rule_2`).
3. Integrity: **0** alerts posted without a stored plan and paper trade (the query's two counts), **0** rows with two simple posts and **0** `level_mismatch` (report `rule_3_events`).
4. Fallback-embed posts ≤ **5 %** of the session's alerts (report `rule_4`).
5. Scan duration p50 no more than **10 %** above the previous full weekday's (report `rule_5`; `--previous` is the last full weekday before this session).

Fewer than 5 alerts: not judged, the switch stays on, the next weekday is the session. Rule 1 is reported (a regression of the simple clock is worth a sentence) but not judged here. The worker RSS is recorded beside the verdict; the 400 MB line belongs to the next spec, so an RSS above it is reported, not a FAIL. A FAIL turns `CHART_RENDER_PROCESS` back `off` through `mirror-prod`; `ALERT_SIMPLE_FIRST` keeps V273-17's verdict.

- [ ] **Step 1: Confirm the state (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.CHART_RENDER_TIMEOUT_S, c.ALERT_FULL_HOLD_S, c.SCAN_WORKERS)\"; grep '\"scan.finished\"' logs/events/events-<last weekday>.jsonl | tail -1"
```

Expected: `on on off 20 120 <workers>`, and a `scan.finished` line with `render_worker_rss_mb` null. Anything else: stop.

- [ ] **Step 2: Ask the partner.** `AskUserQuestion`, one question with these options:
  - "Turn `CHART_RENDER_PROCESS` on for the `<date>` session (Recommended)"
  - "Pick another weekday"
  - "Not now"

  A full NYSE weekday only: no half day, no planned deploy. Any answer except the first ends the task for now; nothing is recorded.

- [ ] **Step 3: Flip the switch through `mirror-prod`** before that day's first scheduled scan, at the latest the Berlin evening before. Invoke the `mirror-prod` skill first, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py CHART_RENDER_PROCESS on && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS)\" && docker compose logs --since 2m bot 2>&1 | grep -c 'below its floor'"
```

Expected: `on on` and 0. The worker starts lazily on the first render, so no process exists yet. Set the `CHART_RENDER_PROCESS` row of the DEPLOY_HETZNER v273 table to `on` with the UTC time (`date -u`) and "V273-18, session <date>", then commit on `main`:

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v273): CHART_RENDER_PROCESS=on on production for the <date> session"
```

- [ ] **Step 4: First-scan check (read-only)**, after the session's first scheduled scan that posted an alert:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep '\"scan.finished\"' logs/events/events-<date>.jsonl | tail -1; docker compose ps bot; docker compose logs --since 2h bot 2>&1 | grep -c 'StoreWriteHalt\|Traceback\|scan.run_scan.chart_job\|scan.early_post.finisher'"
```

Expected: `render_worker_rss_mb` is a number (the worker rendered), the bot container is up and not restarting, and the count is 0. A `Traceback`, a `StoreWriteHalt`, a restarting or OOM-killed bot container: switch back `off` now as in Step 7 and record a FAIL with the lines. A single render timeout that fell back in-thread is the designed path: note it and go on.

- [ ] **Step 5: Read the session** after 02:00 Berlin (20:00 New York):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <date> --previous <previous full weekday>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <date> --previous <previous full weekday> --json" > "<scratchpad>/v273_<date>.json"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<date> -f -" < "<scratchpad>/v273_integrity.sql"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 30h bot 2>&1 | grep -c 'scan.run_scan.chart_job\|scan.early_post.finisher\|level_mismatch\|StoreWriteHalt'"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h '\"scan.finished\"' logs/events/events-<date>.jsonl | grep -o '\"render_worker_rss_mb\":[0-9.null]*' | sort | uniq -c | tail -5"
```

The report's `rule_2`, `rule_3_events`, `rule_4`, `rule_5` lines and the query's two counts are the numbers of record. The last command shows the RSS spread across the session's scans.

- [ ] **Step 6: Write the Results.** Append below V273-17's subsection in the spec's `## Results`, every `<>` filled from Step 5:

```markdown
### Rollout step 3: `CHART_RENDER_PROCESS=on`, <date> (V273-18)

Switch on <UTC time> (mirror commit <sha>), NY session <date>, bot <version>, `ALERT_SIMPLE_FIRST=on` since <V273-17 date>.
`CHART_RENDER_TIMEOUT_S` <t>; `ALERT_FULL_HOLD_S` <s>; `SCAN_WORKERS` <w>; worker RSS max <rss> MB (400 MB line: next spec).

| Measure | Value | Target | Result |
|---|---|---|---|
| `signal_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | p50 ≤ 30 s, both switches on (rule 2) | <PASS/FAIL> |
| `simple_signal_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | rule 1, judged in V273-17 | — |
| Open window 09:30–10:00 ET: simple p50 (n); full p50 (n) | <s> s (<n>); <s> s (<n>) | reported, not judged | — |
| Stage p50s: render_queue / render / render_pickle / embed / simple_to_full | <a> / <b> / <c> / <d> / <e> s | reported | — |
| Posted without stored plan; without paper trade | <a>; <b> | 0; 0 (rule 3) | <PASS/FAIL> |
| Two simple posts for one key; `level_mismatch` | <k>; <m> | 0; 0 (rule 3) | <PASS/FAIL> |
| Fallback posts | <f> of <n> (<pct> %) | ≤ 5 % (rule 4) | <PASS/FAIL> |
| Scan duration p50 against <previous full weekday> | <x> s vs <y> s (<+z> %) | ≤ +10 % (rule 5) | <PASS/FAIL> |
| Clamped clocks | <c> | reported | — |
| Chart-job / finisher log lines | <count> | 0 expected | — |

**Verdict: <PASS | FAIL>.** <One sentence naming the deciding numbers.>
```

  On FAIL, add one paragraph: which rule failed, by how much, what the stage p50s show (`render_queue_s` against `render_s` separates waiting from rendering), and the time and mirror commit of the switch back to `off`. Whatever the verdict, add one sentence comparing `render_s` p50 with V273-17's session, which rendered in-thread.

- [ ] **Step 7: Act on the verdict.**
  - **PASS:** the switch stays `on`; the DEPLOY_HETZNER row stays `on` with its date and "V273-18 PASS".
  - **FAIL:** invoke `mirror-prod` again, then `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py CHART_RENDER_PROCESS off && docker compose kill -s HUP bot"`. The SIGHUP shuts the worker down (V273-10). Read it back as in Step 3 (expect `on off`), then set the row to `off` with the time and "V273-18 FAIL".
  - **Not judged (under 5 alerts):** append "<date>: <n> alerts, not judged; next session <date>" to the subsection and repeat Steps 4-6 on the next full weekday.

- [ ] **Step 8: Handoff and commit.** Append the next numbered item to the index's `## Handoff`:

```markdown
17. **V273-18 verdict (<date>): <PASS | FAIL>.** `CHART_RENDER_PROCESS` is <on | off> on production since <UTC time>. <signal_to_post_s p50, fallback %, scan p50 change, worker RSS max, integrity counts.> The plan is ready for `/close-out` (no bump: V273-16 released it).
```

```bash
git add docs/superpowers/specs/2026-12-15-v273-simple-first-alerts-design.md docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v273): rollout step 3 results, CHART_RENDER_PROCESS verdict <PASS|FAIL>"
```
