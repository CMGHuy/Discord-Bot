# v262 — Async fetch path and quote freshness, part 4b: shadow soak report

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md) § Switch and shadow soak, § Rollout
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind the task below. The log rows it reads are defined in part 4 ([`_4-shadow-soak.md`](2026-12-03-v262-async-fetch-and-quote-freshness_4-shadow-soak.md), V262-12b and V262-13 / V262-13b).

This part turns the shadow log into the go/no-go for `MARKETDATA_ASYNC=on` (spec Rollout step 2). V262-25 runs it on production after the 5-session soak; V262-26 deletes it with the comparator.

---

# Phase 4b: Soak report

### Task V262-14: Shadow soak report with the switch criteria and power floor

**Model:** opus — it turns the soak log into the go/no-go for `MARKETDATA_ASYNC=on`; a session or power rule read too loosely licenses a switch the evidence does not support.

**Files:**
- Create: `scripts/reports/async_shadow_report.py`
- Create: `tests/reports/__init__.py` (empty) and `tests/reports/test_async_shadow_report.py`
- Modify: `tests/suites.toml` (`tests/reports/` joins the `tooling` suite)

**Interfaces:**
- Consumes: `async_shadow.SHADOW_LOG_PATH`, `SHADOW_BACKUPS`, `TALLY_KEYS`, `LOGGED_VERDICTS` (V262-12 / V262-12b); the log rows V262-13 / V262-13b write: `{"at", "kind": "tally", <nine counts>}` per scan, `{"at", "kind": "cold_sample", "session", "tickers", "pairs", "diffs"}` per session, and one row per offending pair (`verdict` in `LOGGED_VERDICTS`); `session.now_et(now)` (`swingbot/core/market/session.py:30`).
- Produces (index ledger, V262-14): `evaluate(rows, *, min_sessions=5, min_pairs=200) -> dict` with keys `verdict` (`"switch"|"extend"|"fail"`), `reasons` (list of str), `full_sessions` (list of ET dates), `sessions` (per-session dicts), `totals` (the nine counts), `examples` (up to 20 offending rows). Also `load_rows(path) -> list[dict]`, `since_filter(rows, first) -> list[dict]`, `render(result) -> str`, `main(argv=None) -> int` (exit 0 switch, 1 extend, 2 fail). V262-25 runs it on production; V262-26 deletes it.

**Rules** (spec § Switch and shadow soak; Global Constraints):
- Counts come only from `tally` rows, summed per ET session (`at` converted to New York). Offending rows are listed as examples; one logged after the last drain (not yet tallied) still fails the soak.
- **fail** when any of `frame_diffs`, `containment`, `price_diffs`, `divergent` is above 0 over the rows read.
- Otherwise **extend** when there are fewer than 5 full sessions, fewer than 200 `frame_pairs_fetched`, or fewer than 200 `price_pairs_same`; `uncomparable`, `denied`, `frame_pairs_cache` and matching different-time pairs never count towards power.
- A **full session** is a weekday ET date with a tally row at or before 10:00 ET, one at or after 15:30 ET, and a `cold_sample` row with `pairs` above 0.
- Else **switch**. The thresholds are the spec's and have no command-line override (`backtest-methodology.md`: never shrink `N` to pass). `--since YYYY-MM-DD` restarts the count after a fix, so earlier sessions (and their diffs) are left out.

- [ ] **Step 1: Register the test directory** — create the empty `tests/reports/__init__.py`, and in `tests/suites.toml` change the `tooling` suite's paths to:

```toml
paths = ["tests/scripts/", "tests/reports/"]
```

(V262-23 later adds `tests/reports/test_alpaca_headroom.py`; whichever of the two tasks lands first creates the directory and this entry, and the other skips this step.)

- [ ] **Step 2: Write the failing tests** — `tests/reports/test_async_shadow_report.py`

```python
"""v262 V262-14: the async shadow soak report -- switch criteria, power floor,
full sessions, rotated logs, exit codes."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from swingbot.core.scanning import async_shadow as sh

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("async_shadow_report",
                                               ROOT / "scripts/reports/async_shadow_report.py")
rpt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rpt)

WEEK = (7, 8, 9, 10, 11)                     # Mon 7 .. Fri 11 Dec 2026 (EST, UTC-5)


def _at(day, hhmm_utc):
    return f"2026-12-{day:02d}T{hhmm_utc}:00+00:00"


def _tally(day, hhmm_utc, **counts):
    return {"at": _at(day, hhmm_utc), "kind": "tally", **dict.fromkeys(sh.TALLY_KEYS, 0), **counts}


def _session(day, fetched=45, same=25, cold_pairs=90, first="14:40", last="20:50", **extra):
    """Two tallies (09:40 and 15:50 ET by default) and the 15:02 ET cold sample."""
    return [_tally(day, first, frame_pairs_fetched=fetched, price_pairs_same=same, **extra),
            _tally(day, last, frame_pairs_fetched=fetched, price_pairs_same=same),
            {"at": _at(day, "20:02"), "kind": "cold_sample", "session": f"2026-12-{day:02d}",
             "tickers": 90, "pairs": cold_pairs, "diffs": 0}]


def _soak(days=WEEK, **kw):
    return [row for day in days for row in _session(day, **kw)]


def test_five_clean_powered_full_sessions_switch():
    result = rpt.evaluate(_soak())
    assert result["verdict"] == "switch" and result["reasons"] == []
    assert result["full_sessions"] == [f"2026-12-{d:02d}" for d in WEEK]
    assert (result["totals"]["frame_pairs_fetched"], result["totals"]["price_pairs_same"]) == (450, 250)


@pytest.mark.parametrize("key", ["frame_diffs", "containment", "price_diffs", "divergent"])
def test_any_diff_fails_however_much_power(key):
    rows = _soak()
    rows[4][key] = 1
    result = rpt.evaluate(rows)
    assert result["verdict"] == "fail" and result["reasons"] == [f"{key} = 1"]


def test_the_power_floor_extends_a_clean_soak():
    result = rpt.evaluate(_soak(same=10))                     # 100 same-quote_at pairs
    assert result["verdict"] == "extend"
    assert result["reasons"] == ["same-quote_at price pairs 100 < 200"]


def test_uncomparable_denied_and_cache_pairs_are_never_power():
    rows = _soak(fetched=0, same=0, uncomparable=500, denied=9, frame_pairs_cache=900)
    result = rpt.evaluate(rows)
    assert result["verdict"] == "extend"
    assert result["reasons"] == ["fetched frame pairs 0 < 200", "same-quote_at price pairs 0 < 200"]


def test_only_full_weekday_sessions_with_a_cold_sample_count():
    rows = (_soak(days=(7, 8, 9))
            + _session(10, first="16:00")                     # first tally 11:00 ET
            + _session(11, last="20:20")                      # last tally 15:20 ET
            + _session(14, cold_pairs=0)                      # cold sample answered nothing
            + [r for r in _session(15) if r["kind"] == "tally"]   # no cold sample
            + _session(12))                                   # Saturday
    result = rpt.evaluate(rows)
    assert result["full_sessions"] == ["2026-12-07", "2026-12-08", "2026-12-09"]
    assert result["verdict"] == "extend" and result["reasons"] == ["full sessions 3 < 5"]
    flags = {s["session"]: s["full"] for s in result["sessions"]}
    assert flags["2026-12-10"] is False and flags["2026-12-12"] is False


def test_an_offending_row_not_yet_tallied_still_fails():
    rows = _soak() + [{"at": _at(11, "20:55"), "kind": "frame", "verdict": "diff", "ticker": "AAPL"}]
    result = rpt.evaluate(rows)
    assert result["verdict"] == "fail"
    assert result["reasons"] == ["1 offending row(s) logged but not yet tallied"]
    assert result["examples"][0]["ticker"] == "AAPL"


def test_since_leaves_earlier_sessions_and_their_diffs_out():
    rows = _session(4, frame_diffs=2) + _soak()
    assert rpt.evaluate(rows)["verdict"] == "fail"
    kept = rpt.since_filter(rows, "2026-12-07")
    assert rpt.evaluate(kept)["verdict"] == "switch" and rpt.since_filter(rows, None) == rows


def test_load_rows_reads_the_backups_oldest_first_and_skips_bad_lines(tmp_path):
    path = tmp_path / "async_shadow.jsonl"
    for name, kind in ((f"{path}.2", "a"), (f"{path}.1", "b"), (str(path), "c")):
        Path(name).write_text(json.dumps({"kind": kind}) + "\nnot json\n", encoding="utf-8")
    assert [r["kind"] for r in rpt.load_rows(str(path))] == ["a", "b", "c"]
    assert rpt.load_rows(str(tmp_path / "missing.jsonl")) == []


@pytest.mark.parametrize("rows,code,verdict", [
    (_soak(), 0, "switch"), (_soak(same=10), 1, "extend"), (_soak(divergent=1), 2, "fail")])
def test_main_exit_code_and_json(tmp_path, capsys, rows, code, verdict):
    path = tmp_path / "async_shadow.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert rpt.main(["--log", str(path), "--json"]) == code
    assert json.loads(capsys.readouterr().out)["verdict"] == verdict


def test_render_names_the_verdict_reasons_and_each_session():
    text = rpt.render(rpt.evaluate(_soak(same=10)))
    assert text.splitlines()[0] == "Async shadow soak: EXTEND"
    assert "same-quote_at price pairs 100 < 200" in text
    assert all(f"2026-12-{d:02d}" in text for d in WEEK)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_async_shadow_report.py`
Expected: FAIL — collection error, `FileNotFoundError` for `scripts/reports/async_shadow_report.py`.

- [ ] **Step 4: Implement** — create `scripts/reports/async_shadow_report.py`

```python
"""v262: the async shadow soak report (spec § Switch and shadow soak).

    python scripts/reports/async_shadow_report.py [--log PATH] [--since YYYY-MM-DD] [--json]

Reads logs/async_shadow.jsonl and its rotated backups, sums the per-scan
`tally` rows per ET session and applies the switch criteria: 0 completed-bar
frame diffs, 0 containment violations, 0 same-quote_at price diffs and
0 divergent diffs; at least 200 fetched frame pairs and 200 same-quote_at
price pairs; at least 5 full weekday sessions (scan tallies from 10:00 to
15:30 ET plus a cold sample that compared something).

Verdict SWITCH (exit 0), EXTEND (exit 1: clean but short of power or
sessions), FAIL (exit 2: any diff). The thresholds are the spec's and have no
override; --since restarts the count after a fix. Deleted by V262-26.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.market import session  # noqa: E402
from swingbot.core.scanning import async_shadow  # noqa: E402

FULL_FROM = dtime(10, 0)
FULL_TO = dtime(15, 30)
BLOCKING = ("frame_diffs", "containment", "price_diffs", "divergent")
EXIT = {"switch": 0, "extend": 1, "fail": 2}
MAX_EXAMPLES = 20


def log_paths(path: str) -> list[str]:
    """The rotated backups oldest first (path.3 .. path.1), then path; existing ones only."""
    backups = [f"{path}.{i}" for i in range(async_shadow.SHADOW_BACKUPS, 0, -1)]
    return [p for p in backups + [path] if os.path.exists(p)]


def load_rows(path: str) -> list[dict]:
    rows = []
    for name in log_paths(path):
        with open(name, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows


def _et(row: dict) -> datetime | None:
    try:
        return session.now_et(datetime.fromisoformat(row["at"]))
    except (KeyError, TypeError, ValueError):
        return None


def _session_of(row: dict) -> str | None:
    et = _et(row)
    return et.date().isoformat() if et else None


def since_filter(rows: list[dict], first: str | None) -> list[dict]:
    """The rows of ET sessions on or after `first` (all rows when None)."""
    if not first:
        return list(rows)
    return [r for r in rows if (_session_of(r) or "") >= first]


def _new_day(key: str) -> dict:
    return {"session": key, "first": None, "last": None, "cold_pairs": 0,
            **dict.fromkeys(async_shadow.TALLY_KEYS, 0)}


def _add_tally(day: dict, row: dict, at: dtime) -> None:
    for key in async_shadow.TALLY_KEYS:
        day[key] += int(row.get(key) or 0)
    day["first"] = min(day["first"] or at, at)
    day["last"] = max(day["last"] or at, at)


def _days(rows: list[dict]) -> dict:
    days: dict = {}
    for row in rows:
        et = _et(row)
        if et is None or row.get("kind") not in ("tally", "cold_sample"):
            continue
        day = days.setdefault(et.date().isoformat(), _new_day(et.date().isoformat()))
        if row["kind"] == "tally":
            _add_tally(day, row, et.time())
        else:
            day["cold_pairs"] += int(row.get("pairs") or 0)
    return days


def _full(day: dict) -> bool:
    if date.fromisoformat(day["session"]).weekday() >= 5 or day["cold_pairs"] <= 0:
        return False
    return day["first"] is not None and day["first"] <= FULL_FROM and day["last"] >= FULL_TO


def _public(day: dict) -> dict:
    out = {**day, "full": _full(day)}
    out["first"] = day["first"].strftime("%H:%M") if day["first"] else None
    out["last"] = day["last"].strftime("%H:%M") if day["last"] else None
    return out


def _failures(totals: dict, examples: list) -> list[str]:
    failures = [f"{key} = {totals[key]}" for key in BLOCKING if totals[key]]
    if examples and not failures:
        failures.append(f"{len(examples)} offending row(s) logged but not yet tallied")
    return failures


def _shortfalls(totals: dict, n_full: int, min_sessions: int, min_pairs: int) -> list[str]:
    out = []
    if n_full < min_sessions:
        out.append(f"full sessions {n_full} < {min_sessions}")
    if totals["frame_pairs_fetched"] < min_pairs:
        out.append(f"fetched frame pairs {totals['frame_pairs_fetched']} < {min_pairs}")
    if totals["price_pairs_same"] < min_pairs:
        out.append(f"same-quote_at price pairs {totals['price_pairs_same']} < {min_pairs}")
    return out


def evaluate(rows: list[dict], *, min_sessions: int = 5, min_pairs: int = 200) -> dict:
    """The soak verdict over `rows` (spec § Switch and shadow soak)."""
    days = _days(rows)
    totals = {key: sum(d[key] for d in days.values()) for key in async_shadow.TALLY_KEYS}
    full = [key for key, day in sorted(days.items()) if _full(day)]
    examples = [r for r in rows if r.get("verdict") in async_shadow.LOGGED_VERDICTS]
    failures = _failures(totals, examples)
    short = _shortfalls(totals, len(full), min_sessions, min_pairs)
    verdict = "fail" if failures else ("extend" if short else "switch")
    return {"verdict": verdict, "reasons": failures or short, "full_sessions": full,
            "sessions": [_public(day) for _, day in sorted(days.items())], "totals": totals,
            "examples": examples[:MAX_EXAMPLES]}


_COLS = (("frame_pairs_cache", "fr.cache"), ("frame_pairs_fetched", "fr.fetch"),
         ("frame_diffs", "fr.diff"), ("containment", "contain"), ("price_pairs_same", "px.same"),
         ("price_diffs", "px.diff"), ("divergent", "diverg"), ("uncomparable", "uncomp"),
         ("denied", "denied"), ("cold_pairs", "cold"))


def _line(label: str, full: str, values: dict) -> str:
    return f"{label:<11} {full:<5} " + " ".join(f"{values.get(key, 0):>8}" for key, _ in _COLS)


def render(result: dict) -> str:
    lines = [f"Async shadow soak: {result['verdict'].upper()}"]
    lines += [f"  - {reason}" for reason in result["reasons"]]
    lines.append(f"{'session':<11} {'full':<5} " + " ".join(f"{name:>8}" for _, name in _COLS))
    lines += [_line(d["session"], "yes" if d["full"] else "no", d) for d in result["sessions"]]
    lines.append(_line("total", str(len(result["full_sessions"])), result["totals"]))
    lines += [f"  {json.dumps(row, sort_keys=True)}" for row in result["examples"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v262 async shadow soak report")
    parser.add_argument("--log", default=async_shadow.SHADOW_LOG_PATH)
    parser.add_argument("--since", help="first ET session counted, YYYY-MM-DD (restart after a fix)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = evaluate(since_filter(load_rows(args.log), args.since))
    print(json.dumps(result, indent=2, default=str) if args.json else render(result))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/reports/test_async_shadow_report.py` — Expected: PASS (15 passed).
- `python scripts/dev/testrun.py file tests/dev/test_suites.py` — Expected: PASS (`tests/reports/` belongs to exactly one suite).
- `python scripts/dev/complexity_gate.py` — Expected: no function in the script at or above 15.

- [ ] **Step 6: Commit**

```bash
git add scripts/reports/async_shadow_report.py tests/reports/__init__.py tests/reports/test_async_shadow_report.py tests/suites.toml
git commit -m "feat(reports): v262 async shadow soak report -- switch criteria, power floor, full sessions (V262-14)"
```
