# v266 — One 23/5 session clock, RTH-only daily bars — Part 4: control measurement

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch, ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff live there and bind every task below.

Tasks V266-9 and V266-10. V266-9 writes `scripts/ops/rth_guard_check.py`: for
each watchlist ticker and source it compares the provider's daily bars with
30-minute bins the way the guard does (each field in its SIP window, Close by
range), buckets every mismatch by the window that explains it, and checkpoints one JSONL row per ticker x
source. V266-10 runs it **before 2026-12-06 21:00 New York (2026-12-07 02:00
UTC)**, locally with `.env`'s Alpaca keys (controller decision, index
Handoff), confirms or amends `rth_guard.FIELD_WINDOWS` by a fixed decision table, and
writes the spec's `## Results`.

### Task V266-9: Control measurement script: per-day comparison and summary

**Model:** sonnet — a new script over the pure `rth_guard` rules with every comparison rule already fixed; the care is in the reach, the non-trading rows and the per-field windows, which the tests pin.

**Files:**
- Create: `scripts/ops/rth_guard_check.py` (comparison and summary half; V266-9b appends the checkpointed run, the fetch and the CLI)
- Create: `tests/scripts/test_rth_guard_check.py` (suite `tooling`; V266-9b appends to it)

**Interfaces:**
- Consumes: `rth_guard.guard_bar`, `compare_guard`, `FIELD_WINDOWS` (read per call, as a module attribute), `rebuild_bar`, `compare_bar`, `bucketing`, `WINDOWS`, `FIELDS` (V266-7, V266-7b); `session.NYSE_HOLIDAYS`, `session.US_MARKET_TZ` (exist, pre-v266).
- Produces (consumed by V266-9b, V266-10, V266-22):
  - `check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *, source: str, since: date | None) -> dict` — row keys `ticker, source, checked, mismatches, non_trading_dates, unchecked`. A day is checked as the guard checks it: `compare_guard(bar, guard_bar(bins, day, field_windows=FIELD_WINDOWS))`. `mismatches`: `[{date, fields, bucketing, field_windows}]` (`fields` from `compare_guard`; `field_windows` = per failing field, the first window in `WINDOWS` order whose rebuild matches that field alone, else `"unexplained"`; an addition inside the ledger's mismatch entry, it shows a split verdict such as prices in `rth` and Volume in `extended`). `non_trading_dates`: ISO dates of daily rows on a non-trading day (listed, never checked). `unchecked`: `[{date, reason}]`, reasons `no-daily`, `no-bins` (whole pair, `date: None`), `no-rth-bins` (that day), and from V266-9b `fetch-failed` (with `error`) and `not-alpaca-eligible`.
  - `summarise(rows: list[dict]) -> dict` — `{"guard", "sources": {source: {pairs, checked, mismatch_days, mismatch_tickers, fields, bucketing, field_windows, non_trading_dates, unchecked, last_mismatch}}, "clean"}` (`guard` = a copy of `FIELD_WINDOWS`); `clean` needs at least one checked day and no mismatch day.
  - Constants `SOURCES = ("alpaca", "yfinance")`, `NO_DAILY`, `NO_BINS`, `NO_RTH_BINS`, `FETCH_FAILED`, `NOT_ELIGIBLE`.

**Rules:**
- A day is checked only inside the bins' reach: on or after the New York date of the first bin plus 4 hours (a 20:00 bin opens the next day, the `trade_date` window), and on or after `since`. Days before the reach are skipped silently (outside `INTRADAY_DAYS`, the spec claims nothing about them).
- A trading day is `weekday < 5 and d not in NYSE_HOLIDAYS` (the rule `rth_guard` uses).
- The script imports only names on the pre-v266 image plus the pure `rth_guard` module (Architecture, Handoff); V266-9b's test pins the whole import list.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_rth_guard_check.py` (the `ast`, `json` and `datetime` imports serve V266-9b's tests):

```python
"""scripts/ops/rth_guard_check.py: comparison, checkpoint and summary logic --
no network (fetch and eligibility are injected)."""
import ast
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.marketdata import rth_guard as g

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import rth_guard_check as chk  # noqa: E402

NY = "America/New_York"
WED, THU, FRI, SUN = date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 18)


def _bins(*days, start="04:00", end="19:30"):
    frames = []
    for d in days:
        idx = pd.date_range(f"{d} {start}", f"{d} {end}", freq="30min", tz=NY)
        frames.append(pd.DataFrame({"Open": 100.0, "High": 100.5, "Low": 99.5,
                                    "Close": 100.0, "Volume": 1000.0}, index=idx))
    return pd.concat(frames)


def _daily(bars):
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in bars], name="Date")
    return pd.DataFrame(list(bars.values()), index=idx, columns=list(g.FIELDS), dtype="float64")


def _clean(bins, *days):
    return _daily({d: g.guard_bar(bins, d) for d in days})


def test_clean_days_are_checked_and_match():
    bins = _bins(THU, FRI)
    assert chk.check_ticker("AAPL", _clean(bins, THU, FRI), bins, source="alpaca", since=None) == {
        "ticker": "AAPL", "source": "alpaca", "checked": 2, "mismatches": [],
        "non_trading_dates": [], "unchecked": []}


def test_an_evening_high_is_a_mismatch_bucketed_extended():
    bins = _bins(THU)
    bins.loc[pd.Timestamp(f"{THU} 18:00", tz=NY), "High"] = 105.0
    daily = _daily({THU: g.rebuild_bar(bins, THU, window="extended")})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["mismatches"] == [{"date": "2026-10-15", "fields": ["High"],
                                  "bucketing": "extended",
                                  "field_windows": {"High": "extended"}}]


def test_the_official_close_passes_inside_the_range_and_fails_outside_it():
    bins = _bins(THU)
    daily = _clean(bins, THU)
    daily.loc[pd.Timestamp(THU), "Close"] = 100.4         # off the 16:00 cross print, inside 99.5-100.5
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["mismatches"] == []
    daily.loc[pd.Timestamp(THU), "Close"] = 103.0
    (m,) = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["mismatches"]
    assert m["fields"] == ["Close"] and m["bucketing"] == "unexplained"
    assert m["field_windows"] == {"Close": "unexplained"}


def test_a_per_field_verdict_names_the_window_that_explains_the_field():
    bins = _bins(THU)
    daily = _daily({THU: {**g.guard_bar(bins, THU), "Volume": g.rebuild_bar(bins, THU)["Volume"]}})
    (m,) = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["mismatches"]
    assert m["fields"] == ["Volume"] and m["field_windows"] == {"Volume": "rth"}
    assert m["bucketing"] == "rth"


def test_a_sunday_row_is_listed_not_checked():
    bins = _bins(THU, FRI)
    daily = pd.concat([_clean(bins, THU), _daily({SUN: g.guard_bar(bins, THU)})])
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1 and row["non_trading_dates"] == ["2026-10-18"]


def test_since_and_the_bins_reach_limit_the_checked_days():
    bins = _bins(THU, FRI)
    daily = _daily({WED: g.guard_bar(_bins(WED), WED), **{d: g.guard_bar(bins, d) for d in (THU, FRI)}})
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["checked"] == 2
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=FRI)["checked"] == 1


def test_a_bin_from_2000_the_evening_before_opens_that_days_reach():
    bins = pd.concat([_bins(WED, start="20:00", end="20:00"), _bins(THU)])
    assert chk._first_day(bins) == THU


def test_a_day_without_regular_bins_is_unchecked():
    bins = pd.concat([_bins(THU), _bins(FRI, end="09:00")])
    daily = _daily({THU: g.guard_bar(bins, THU), FRI: g.guard_bar(bins, THU)})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1
    assert row["unchecked"] == [{"date": "2026-10-16", "reason": "no-rth-bins"}]


@pytest.mark.parametrize("daily, bins, reason", [
    (None, "bins", "no-daily"), ("empty", "bins", "no-daily"), ("daily", None, "no-bins")])
def test_missing_daily_or_bins_leaves_the_pair_unchecked(daily, bins, reason):
    b = _bins(THU)
    frames = {"bins": b, "daily": _clean(b, THU), "empty": _clean(b, THU).iloc[0:0], None: None}
    row = chk.check_ticker("AAPL", frames[daily], frames[bins], source="alpaca", since=None)
    assert row["checked"] == 0 and row["unchecked"] == [{"date": None, "reason": reason}]


def test_the_field_windows_are_read_per_call(monkeypatch):
    bins = _bins(THU)
    daily = _daily({THU: g.rebuild_bar(bins, THU)})        # RTH volume
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["mismatches"]
    monkeypatch.setattr(g, "FIELD_WINDOWS", {**g.FIELD_WINDOWS, "Volume": "rth"})
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["mismatches"] == []


def _r(ticker, source, checked, mismatches=(), non_trading=(), unchecked=()):
    return {"ticker": ticker, "source": source, "checked": checked, "mismatches": list(mismatches),
            "non_trading_dates": list(non_trading), "unchecked": list(unchecked)}


def test_summarise_counts_per_source():
    rows = [
        _r("A", "alpaca", 10, [{"date": "2026-10-15", "fields": ["High", "Volume"],
                                "bucketing": "extended",
                                "field_windows": {"High": "extended", "Volume": "extended"}}],
           ["2026-10-18"]),
        _r("B", "alpaca", 5, unchecked=[{"date": None, "reason": "not-alpaca-eligible"}]),
        _r("A", "yfinance", 9, [{"date": "2026-10-16", "fields": ["Volume"], "bucketing": "unexplained"}]),
    ]
    out = chk.summarise(rows)
    assert out["guard"] == g.FIELD_WINDOWS and out["clean"] is False
    assert out["sources"]["alpaca"] == {
        "pairs": 2, "checked": 15, "mismatch_days": 1, "mismatch_tickers": ["A"],
        "fields": {"High": 1, "Volume": 1}, "bucketing": {"extended": 1},
        "field_windows": {"High": {"extended": 1}, "Volume": {"extended": 1}},
        "non_trading_dates": 1, "unchecked": {"not-alpaca-eligible": 1},
        "last_mismatch": "2026-10-15"}
    assert out["sources"]["yfinance"]["bucketing"] == {"unexplained": 1}


def test_clean_needs_a_checked_day():
    assert chk.summarise([])["clean"] is False
    assert chk.summarise([_r("A", "alpaca", 3)])["clean"] is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: collection error, `ModuleNotFoundError: No module named 'rth_guard_check'`.

- [ ] **Step 3: Write the comparison half of the script**

Create `scripts/ops/rth_guard_check.py` (the docstring already documents the
CLI V266-9b adds; `argparse`, `json`, `Path`, `last_regular_close`,
`FETCH_FAILED`, `NOT_ELIGIBLE` and `_EVENING` are used by V266-9b):

```python
#!/usr/bin/env python3
"""v266 control measurement: do daily bars pass the RTH guard's per-field
comparison with 30-minute bins (closing cross included)?

  python scripts/ops/rth_guard_check.py --out logs/v266-control/rows.jsonl \
      [--summary logs/v266-control/summary.json] [--tickers A,B] [--days N] \
      [--since YYYY-MM-DD] [--sources alpaca,yfinance]

One JSONL row per ticker x source, appended as each pair finishes; a restart
skips finished pairs and retries fetch-failed ones. Sources:
  alpaca    Alpaca SIP daily bars vs bins, both Adjustment.ALL (same pass);
  yfinance  yfinance auto_adjust=False dailies vs bins at Adjustment.SPLIT
            (both split-adjusted only, so a dividend never false-alarms).
Every day is compared as the guard compares it (rth_guard.guard_bar and
compare_guard under rth_guard.FIELD_WINDOWS, read per call; Close by range)
and each mismatch is bucketed (rth_guard.bucketing). Imports only names on the
pre-v266 image plus the pure rth_guard module. Exit 0 when at least one day
was checked and no day mismatched, 1 otherwise. Never prints a credential.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from swingbot.core.market.session import (  # noqa: E402
    NYSE_HOLIDAYS, US_MARKET_TZ, last_regular_close)
from swingbot.core.marketdata import rth_guard  # noqa: E402

SOURCES = ("alpaca", "yfinance")
NO_DAILY = "no-daily"
NO_BINS = "no-bins"
NO_RTH_BINS = "no-rth-bins"
FETCH_FAILED = "fetch-failed"
NOT_ELIGIBLE = "not-alpaca-eligible"
_EVENING = dt.time(20, 0)
_REACH_SHIFT = pd.Timedelta(hours=4)     # a 20:00 bin opens the next day's reach


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _row(ticker: str, source: str) -> dict:
    return {"ticker": ticker, "source": source, "checked": 0, "mismatches": [],
            "non_trading_dates": [], "unchecked": []}


def _skip(row: dict, reason: str, error: str | None = None) -> dict:
    entry = {"date": None, "reason": reason}
    if error:
        entry["error"] = error
    row["unchecked"].append(entry)
    return row


def _first_day(bins: pd.DataFrame) -> dt.date:
    idx = pd.DatetimeIndex(bins.index)
    wall = idx.tz_convert(US_MARKET_TZ).tz_localize(None) if idx.tz is not None else idx
    return (wall.min() + _REACH_SHIFT).date()


def _field_windows(bar: dict, bins: pd.DataFrame, day: dt.date, fields) -> dict[str, str]:
    """Per failing field, the first window (WINDOWS order) whose rebuild matches
    that field alone: a split verdict (prices rth, Volume extended) shows here."""
    rebuilt = {w: rth_guard.rebuild_bar(bins, day, window=w) for w in rth_guard.WINDOWS}
    return {f: next((w for w, r in rebuilt.items()
                     if r is not None and f not in rth_guard.compare_bar(bar, r)), "unexplained")
            for f in fields}


def _check_day(row: dict, day: dt.date, bar: dict, bins: pd.DataFrame, windows: dict) -> None:
    iso = day.isoformat()
    if not _is_trading_day(day):
        row["non_trading_dates"].append(iso)
        return
    reference = rth_guard.guard_bar(bins, day, field_windows=windows)
    if reference is None:
        row["unchecked"].append({"date": iso, "reason": NO_RTH_BINS})
        return
    row["checked"] += 1
    fields = rth_guard.compare_guard(bar, reference)
    if fields:
        row["mismatches"].append({"date": iso, "fields": list(fields),
                                  "bucketing": rth_guard.bucketing(bar, bins, day),
                                  "field_windows": _field_windows(bar, bins, day, fields)})


def check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *,
                 source: str, since: dt.date | None) -> dict:
    """One row: every daily bar from ``since`` within the bins' reach compared
    with its guard_bar under rth_guard.FIELD_WINDOWS; non-trading-dated rows listed."""
    row = _row(ticker, source)
    if daily is None or daily.empty:
        return _skip(row, NO_DAILY)
    if bins is None or bins.empty:
        return _skip(row, NO_BINS)
    windows, first = dict(rth_guard.FIELD_WINDOWS), _first_day(bins)
    for stamp, values in daily.sort_index().iterrows():
        day = pd.Timestamp(stamp).date()
        if day >= first and (since is None or day >= since):
            bar = {f: float(values[f]) for f in rth_guard.FIELDS}
            _check_day(row, day, bar, bins, windows)
    return row


def _tally(rows: list[dict]):
    fields, buckets, reasons = Counter(), Counter(), Counter()
    per_field: dict[str, Counter] = {}
    for row in rows:
        for m in row["mismatches"]:
            fields.update(m["fields"])
            buckets[m["bucketing"]] += 1
            for f, w in m.get("field_windows", {}).items():
                per_field.setdefault(f, Counter())[w] += 1
        reasons.update(u["reason"] for u in row["unchecked"])
    return fields, buckets, reasons, per_field


def _source_summary(rows: list[dict]) -> dict:
    fields, buckets, reasons, per_field = _tally(rows)
    dates = [m["date"] for r in rows for m in r["mismatches"]]
    return {"pairs": len(rows), "checked": sum(r["checked"] for r in rows),
            "mismatch_days": len(dates),
            "mismatch_tickers": sorted(r["ticker"] for r in rows if r["mismatches"]),
            "fields": dict(fields), "bucketing": dict(buckets),
            "field_windows": {f: dict(c) for f, c in sorted(per_field.items())},
            "non_trading_dates": sum(len(r["non_trading_dates"]) for r in rows),
            "unchecked": dict(reasons), "last_mismatch": max(dates, default=None)}


def summarise(rows: list[dict]) -> dict:
    """Per-source counts; clean = at least one day checked and none mismatched."""
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row["source"], []).append(row)
    sources = {s: _source_summary(rs) for s, rs in sorted(by_source.items())}
    checked = sum(s["checked"] for s in sources.values())
    return {"guard": dict(rth_guard.FIELD_WINDOWS), "sources": sources,
            "clean": checked > 0 and all(s["mismatch_days"] == 0 for s in sources.values())}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: PASS (14 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax and complexity check**

Run: `python -m py_compile scripts/ops/rth_guard_check.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (largest function `check_ticker`, radon complexity 10).

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rth_guard_check.py tests/scripts/test_rth_guard_check.py
git commit -m "feat(v266): rth_guard_check -- per-day guard comparison, per-field windows, summary"
```

### Task V266-9b: Control measurement script: checkpointed run, fetch, CLI

**Model:** sonnet — glue around V266-9's pure core: a JSONL checkpoint, the Alpaca and yfinance fetch with matched adjustments, and argparse; every path is injectable and tested without network.

**Files:**
- Modify: `scripts/ops/rth_guard_check.py` (append after `summarise`)
- Modify: `tests/scripts/test_rth_guard_check.py` (append)

**Interfaces:**
- Consumes: `check_ticker`, `summarise`, `_row`, `_skip`, `SOURCES`, `FETCH_FAILED`, `NOT_ELIGIBLE`, `_EVENING` (V266-9); `AlpacaProvider(key_id, secret, live_feed)` and `AlpacaProvider._bars(tickers, timeframe, start, end=None, *, adjustment=Adjustment.ALL)` (exist; `_bars` clamps `end` to now - `SIP_DELAY`, returns `{ticker: frame}` with lowercase `open..volume` over a tz-aware UTC index); `alpaca_provider.INTRADAY_DAYS` (700); `providers.base.to_yf_daily`, `providers.base.is_alpaca_eligible`; `yf_safe.download(*args, **kwargs)`; `watchlist.load_watchlist()` (Postgres); `session.last_regular_close(now=None) -> datetime` (UTC); `config.ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY`, `ALPACA_DATA_FEED_LIVE` (the `scripts/ops/data_sources_check.py::_alpaca_provider` pattern).
- Produces (consumed by V266-10, V266-22):
  - CLI `python scripts/ops/rth_guard_check.py [--tickers A,B] [--days N] [--since YYYY-MM-DD] [--sources alpaca,yfinance] --out PATH [--summary PATH]`; `--days` defaults to `INTRADAY_DAYS`; no `--tickers` means `load_watchlist()`. Exit 0 when `clean`, 1 otherwise, 2 on a usage error (argparse).
  - The summary JSON is `summarise(rows)` plus `window: [start, end]` (ISO) and `tickers` (count).
  - `run(tickers, sources, out: Path, fetch, *, since=None, eligible=None, log=print) -> list[dict]`; `fetch(ticker, source) -> (daily | None, bins | None)`; `load_rows(path) -> list[dict]` (last row per pair, a line cut by a kill skipped); `finished_pairs(rows) -> set[tuple[str, str]]` (a `fetch-failed` row is not finished, so a restart retries it); `check_window(now, days, since) -> (start, end)` with `end` = the New York date of `last_regular_close(now)`; `make_fetch(provider, start, end)`.

**Rules:**
- Sources and adjustments: `alpaca` = Alpaca SIP daily bars and 30-minute bins, both `Adjustment.ALL` (same pass, same adjustment); `yfinance` = `yf_safe.download(..., auto_adjust=False)` dailies against bins at `Adjustment.SPLIT` (both split-adjusted only), so a dividend never false-alarms on either source.
- Bins reach back to 20:00 New York the evening before `start` (the `trade_date` window, as `AlpacaProvider.halfhour_bins` does); daily frames are cut at `end`, so a forming session never enters the comparison.
- Every finished pair is appended and `fsync`ed before the next starts (long-run rule); progress lines carry `[i/n pct%]`.
- A non-eligible ticker (`is_alpaca_eligible` false: spot metals, non-US suffixes) gets one `not-alpaca-eligible` row and no fetch; a fetch exception gets a `fetch-failed` row with `error: "<ExcType>: <msg>"` and is retried on restart. Nothing prints a credential.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_rth_guard_check.py`:

```python

class _Fetch:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, ticker, source):
        self.calls.append((ticker, source))
        if ticker in self.fail:
            raise RuntimeError("boom")
        bins = _bins(THU)
        return _clean(bins, THU), bins


def test_run_checkpoints_each_pair_and_a_restart_skips_finished_ones(tmp_path):
    out, lines, fetch = tmp_path / "rows.jsonl", [], _Fetch()
    rows = chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, fetch,
                   eligible=lambda t: True, log=lines.append)
    assert len(rows) == 4 and len(out.read_text().splitlines()) == 4
    assert lines[-1].startswith("[4/4 100%] MSFT yfinance")
    again = _Fetch()
    assert len(chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, again,
                       eligible=lambda t: True, log=lines.append)) == 4
    assert again.calls == []


def test_a_failed_fetch_is_retried_and_an_ineligible_ticker_is_not(tmp_path):
    out = tmp_path / "rows.jsonl"
    first = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, _Fetch(fail={"MSFT"}),
                    eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    failed = next(r for r in first if r["ticker"] == "MSFT")
    assert failed["unchecked"] == [{"date": None, "reason": "fetch-failed", "error": "RuntimeError: boom"}]
    retry = _Fetch()
    rows = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, retry,
                   eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    assert retry.calls == [("MSFT", "alpaca")]
    by = {r["ticker"]: r for r in rows}
    assert by["MSFT"]["checked"] == 1
    assert by["SAP.DE"]["unchecked"] == [{"date": None, "reason": "not-alpaca-eligible"}]


def test_a_line_cut_by_a_kill_is_ignored(tmp_path):
    out = tmp_path / "rows.jsonl"
    out.write_text(json.dumps(_r("A", "alpaca", 3)) + "\n" + '{"ticker": "MS', encoding="utf-8")
    assert chk.load_rows(out) == [_r("A", "alpaca", 3)]
    assert chk.load_rows(tmp_path / "missing.jsonl") == []


@pytest.mark.parametrize("now, since, expected", [
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), None, (date(2026, 10, 6), FRI)),
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), date(2026, 10, 12), (date(2026, 10, 12), FRI)),
    (datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc), None, (date(2026, 10, 5), THU)),
])
def test_check_window_ends_at_the_last_completed_session(now, since, expected):
    assert chk.check_window(now, 10, since) == expected


def test_main_writes_the_summary_and_exits_1_on_a_mismatch(tmp_path, capsys):
    bins = _bins(THU)
    bad = _daily({THU: {**g.guard_bar(bins, THU), "High": 105.0}})
    out, summary = tmp_path / "rows.jsonl", tmp_path / "summary.json"
    code = chk.main(["--tickers", "aapl", "--sources", "alpaca", "--days", "10",
                     "--out", str(out), "--summary", str(summary)],
                    fetch=lambda t, s: (bad, bins), now=datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc))
    data = json.loads(summary.read_text())
    assert code == 1 and data["sources"]["alpaca"]["mismatch_days"] == 1
    assert data["window"] == ["2026-10-06", "2026-10-16"] and data["tickers"] == 1
    assert "MISMATCHES" in capsys.readouterr().out


def test_main_rejects_an_unknown_source(tmp_path):
    with pytest.raises(SystemExit):
        chk.main(["--sources", "iex", "--out", str(tmp_path / "x.jsonl")], fetch=lambda t, s: (None, None))


def test_frame_adapters_give_yf_columns_on_a_naive_date_index():
    idx = pd.DatetimeIndex(["2026-10-15", "2026-10-16"])
    cols = pd.MultiIndex.from_product([["Adj Close", *g.FIELDS], ["AAPL"]])
    yf = chk._yf_frame(pd.DataFrame(1.0, index=idx, columns=cols))
    assert list(yf.columns) == list(g.FIELDS) and yf.index.name == "Date"
    assert chk._yf_frame(None) is None and chk._yf_frame(pd.DataFrame()) is None
    raw = pd.DataFrame({"open": [1], "high": [2], "low": [0], "close": [1], "volume": [5],
                        "trade_count": [3]}, index=pd.DatetimeIndex(["2026-10-15 13:30"], tz="UTC"))
    assert list(chk._bins_frame(raw).columns) == list(g.FIELDS)
    assert chk._bins_frame(None) is None


ALLOWED = {
    ("swingbot.core.market.session", "NYSE_HOLIDAYS"), ("swingbot.core.market.session", "US_MARKET_TZ"),
    ("swingbot.core.market.session", "last_regular_close"), ("swingbot.core.marketdata", "rth_guard"),
    ("swingbot.core.marketdata", "yf_safe"), ("swingbot", "config"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "AlpacaProvider"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "INTRADAY_DAYS"),
    ("swingbot.core.marketdata.providers.base", "is_alpaca_eligible"),
    ("swingbot.core.marketdata.providers.base", "to_yf_daily"),
    ("swingbot.core.marketdata.watchlist", "load_watchlist"),
}


def test_the_script_imports_only_pre_v266_names_and_the_pure_guard():
    tree = ast.parse((ROOT / "scripts" / "ops" / "rth_guard_check.py").read_text(encoding="utf-8"))
    used = {(n.module, a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
            and (n.module or "").startswith("swingbot") for a in n.names}
    assert used and used <= ALLOWED
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: FAIL — `AttributeError: module 'rth_guard_check' has no attribute 'run'` (and `load_rows`, `check_window`, `main`, `_yf_frame`); the import-contract test already passes (V266-9 imports only allowed names).

- [ ] **Step 3: Append the run, fetch and CLI**

Append to the end of `scripts/ops/rth_guard_check.py` (after `summarise`):

```python


def load_rows(path: Path) -> list[dict]:
    """The checkpoint's rows, last row per (ticker, source); a cut line is skipped."""
    if not path.exists():
        return []
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and "ticker" in row and "source" in row:
            rows[(row["ticker"], row["source"])] = row
    return list(rows.values())


def finished_pairs(rows: list[dict]) -> set[tuple[str, str]]:
    return {(r["ticker"], r["source"]) for r in rows
            if not any(u["reason"] == FETCH_FAILED for u in r["unchecked"])}


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _alpaca_eligible(ticker: str) -> bool:
    from swingbot.core.marketdata.providers.base import is_alpaca_eligible
    return is_alpaca_eligible(ticker)


def _pair(ticker, source, fetch, since, eligible) -> dict:
    if not eligible(ticker):
        return _skip(_row(ticker, source), NOT_ELIGIBLE)
    try:
        daily, bins = fetch(ticker, source)
    except Exception as exc:
        return _skip(_row(ticker, source), FETCH_FAILED, f"{type(exc).__name__}: {exc}")
    return check_ticker(ticker, daily, bins, source=source, since=since)


def run(tickers, sources, out: Path, fetch, *, since=None, eligible=None, log=print) -> list[dict]:
    """Check every unfinished (ticker, source) pair, appending each row as it
    finishes; returns the checkpoint's rows."""
    eligible = eligible or _alpaca_eligible
    done = finished_pairs(load_rows(out))
    todo = [(t, s) for t in tickers for s in sources if (t, s) not in done]
    for i, (ticker, source) in enumerate(todo, 1):
        row = _pair(ticker, source, fetch, since, eligible)
        _append(out, row)
        log(f"[{i}/{len(todo)} {100 * i // len(todo)}%] {ticker} {source}: "
            f"checked {row['checked']}, mismatches {len(row['mismatches'])}")
    return load_rows(out)


def check_window(now, days: int, since: dt.date | None) -> tuple[dt.date, dt.date]:
    """(start, end) New York dates: end = the last completed regular session."""
    end = last_regular_close(now).astimezone(US_MARKET_TZ).date()
    start = end - dt.timedelta(days=days)
    return (max(start, since) if since else start), end


def _utc(day: dt.date, t: dt.time = dt.time(0, 0)) -> dt.datetime:
    return dt.datetime.combine(day, t, tzinfo=US_MARKET_TZ).astimezone(dt.timezone.utc)


def _bins_frame(raw):
    if raw is None or raw.empty:
        return None
    return raw.rename(columns=str.capitalize)[list(rth_guard.FIELDS)].astype("float64")


def _yf_frame(frame):
    if frame is None or frame.empty:
        return None
    if isinstance(frame.columns, pd.MultiIndex):
        frame = frame.copy()
        frame.columns = frame.columns.get_level_values(0)
    out = frame[list(rth_guard.FIELDS)].astype("float64")
    idx = pd.DatetimeIndex(out.index)
    out.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    out.index.name = "Date"
    return out


def make_fetch(provider, start: dt.date, end: dt.date):
    """fetch(ticker, source) -> (daily, bins) over start..end; bins reach back
    to 20:00 the evening before ``start`` (the trade_date window)."""
    from alpaca.data.enums import Adjustment
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    from swingbot.core.marketdata import yf_safe
    from swingbot.core.marketdata.providers.base import to_yf_daily
    half_hour = TimeFrame(30, TimeFrameUnit.Minute)
    lo, hi = _utc(start), _utc(end + dt.timedelta(days=1))
    bins_lo = _utc(start - dt.timedelta(days=1), _EVENING)

    def alpaca_daily(ticker):
        raw = provider._bars([ticker], TimeFrame.Day, lo, hi, adjustment=Adjustment.ALL).get(ticker)
        return None if raw is None or raw.empty else to_yf_daily(raw)

    def yf_daily(ticker):
        return _yf_frame(yf_safe.download(
            ticker, start=start.isoformat(), end=(end + dt.timedelta(days=1)).isoformat(),
            interval="1d", auto_adjust=False, progress=False, threads=False))

    daily_of = {"alpaca": (alpaca_daily, Adjustment.ALL), "yfinance": (yf_daily, Adjustment.SPLIT)}

    def fetch(ticker, source):
        get_daily, adjustment = daily_of[source]
        raw = provider._bars([ticker], half_hour, bins_lo, hi, adjustment=adjustment).get(ticker)
        daily = get_daily(ticker)
        return (None if daily is None else daily.loc[:pd.Timestamp(end)]), _bins_frame(raw)
    return fetch


def _provider():
    from swingbot import config
    from swingbot.core.marketdata.providers.alpaca_provider import AlpacaProvider
    if not config.ALPACA_API_KEY_ID:
        raise SystemExit("ALPACA_API_KEY_ID is not set")
    return AlpacaProvider(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY,
                          config.ALPACA_DATA_FEED_LIVE)


def _tickers(arg: str | None) -> list[str]:
    if arg:
        return [t.strip().upper() for t in arg.split(",") if t.strip()]
    from swingbot.core.marketdata.watchlist import load_watchlist
    return load_watchlist()


def _parse(argv):
    from swingbot.core.marketdata.providers.alpaca_provider import INTRADAY_DAYS
    ap = argparse.ArgumentParser(description="v266 RTH guard control measurement")
    ap.add_argument("--tickers", help="comma list (default: the watchlist)")
    ap.add_argument("--days", type=int, default=INTRADAY_DAYS)
    ap.add_argument("--since", type=dt.date.fromisoformat)
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--summary", type=Path)
    args = ap.parse_args(argv)
    args.sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    bad = [s for s in args.sources if s not in SOURCES]
    if bad:
        ap.error(f"unknown source(s) {bad}; expected {SOURCES}")
    return args


def main(argv=None, *, fetch=None, now=None) -> int:
    args = _parse(argv)
    start, end = check_window(now, args.days, args.since)
    tickers = _tickers(args.tickers)
    fetch = fetch or make_fetch(_provider(), start, end)
    summary = summarise(run(tickers, args.sources, args.out, fetch, since=args.since))
    summary.update(window=[start.isoformat(), end.isoformat()], tickers=len(tickers))
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(f"window {start}..{end}, guard windows {summary['guard']}: "
          f"{'CLEAN' if summary['clean'] else 'MISMATCHES'}")
    for source, s in summary["sources"].items():
        print(f"  {source}: {s['pairs']} pairs, {s['checked']} days checked, "
              f"{s['mismatch_days']} mismatch days, bucketing {s['bucketing']}")
    return 0 if summary["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: PASS (24 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax, complexity and a usage smoke**

Run: `python -m py_compile scripts/ops/rth_guard_check.py && python scripts/dev/complexity_gate.py && python scripts/ops/rth_guard_check.py --help`
Expected: no output from `py_compile`; no gate regression (largest function `check_ticker`, radon complexity 10; `load_rows`, 7); `--help` lists `--tickers --days --since --sources --out --summary`. No network call is made here: the live run is V266-10.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rth_guard_check.py tests/scripts/test_rth_guard_check.py
git commit -m "feat(v266): rth_guard_check -- checkpointed run, matched-adjustment fetch, CLI"
```

### Task V266-10: Pre-launch control run; confirm or amend `FIELD_WINDOWS`; record Results

**Model:** sonnet — an operational run with a fixed decision table; the only code change is one dictionary value and its test pin, in one branch of the table.

**Deadline:** before **2026-12-06 21:00 New York = 2026-12-07 02:00 UTC** (the first overnight session). Runs **locally** with `.env`'s Alpaca keys (index Handoff, controller decision 2026-12-04), not inside the production container; production is touched read-only, once, for the watchlist.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (new `### Control run, pre-launch` subsection at the end of the existing `## Results`, directly above `## Sources`)
- Modify (case B only): `swingbot/core/marketdata/rth_guard.py` (one `FIELD_WINDOWS` value and its comment)
- Modify (case B only): `tests/marketdata/test_rth_guard.py` (append the pin)
- Not committed: `logs/v266-control/` (gitignored: tickers, rows, summaries, run log)

**Interfaces:**
- Consumes: the `scripts/ops/rth_guard_check.py` CLI and its summary JSON (`guard`, per-source `fields`, `field_windows`; V266-9, V266-9b); `rth_guard.FIELD_WINDOWS`, `WINDOWS` (V266-7).
- Produces: the confirmed (cases A, C1) or amended (case B) `rth_guard.FIELD_WINDOWS`, consumed by V266-12 (the write-path guard). Case C2 produces no value: the task returns `BLOCKED:` and V266-12 waits for the partner.

**What is already settled.** The spec (§ 3, amended at de53ccdc after the
writer's first smoke) makes the per-field windows the baseline: Open, High and
Low against the RTH bins, Close inside their Low-High range (the official
close), Volume against the 04:00-20:00 bins. The first smoke's finding (SIP
Volume = the 04:00-20:00 window on 42/42 days, Close off the 16:00 bin's Open on
8/42, SPY/AAPL/QQQ) is that baseline, so it is **case A, not a reason to ask
the partner**. This run confirms the baseline on the whole watchlist or amends
it; only a residual mismatch beyond it goes to the partner.

**Plan-time evidence under the amended rules (plan amendment smoke, 2026-12-04, not a substitute for this run):**
8 tickers (SPY, AAPL, QQQ, MSFT, NVDA, IWM, TSLA, GLD), Alpaca only,
2026-11-13..2026-12-03, 112 days checked: SPY and QQQ clean; **19/112 mismatch
days**, every `field_windows` entry `unexplained`. Open on 9 (MSFT 4, TSLA 5):
the daily Open is the official opening print, up to 0.66 off the 09:30 bin's
Open (MSFT 2026-12-03: 470.31 vs 469.70) and inside that bin's Low-High.
Volume on 10 (AAPL, MSFT, IWM, GLD): the daily volume is 2.1-4.4 % above the
04:00-20:00 sum, always a surplus. High on 1 (NVDA 2026-11-17: 157.94 vs
157.21). Unless the partner amends the spec's per-field rules first, expect
**case C2** below.

- [ ] **Step 1: Check the deadline and the preconditions**

Run from the plan worktree's root:

```bash
date -u +%Y-%m-%dT%H:%MZ
git log --oneline -5 -- scripts/ops/rth_guard_check.py swingbot/core/marketdata/rth_guard.py
python -c "from swingbot import config; print(bool(config.ALPACA_API_KEY_ID), bool(config.ALPACA_API_SECRET_KEY))"
```

Expected: a time before `2026-12-07T02:00Z`; the V266-7, V266-9 and V266-9b
commits listed; `True True` (the worktree has no `.env`; `config` falls back
to `load_dotenv()`, which finds the main checkout's; only booleans are
printed, never a value). Past the deadline, or `False` anywhere: stop and
return `BLOCKED:` with the line that failed.

- [ ] **Step 2: Read the production watchlist (read-only)**

`scripts/ops/ssh-hetzner.sh` is uncommitted, so call the main checkout's copy:

```bash
mkdir -p logs/v266-control
printf '%s\n' 'from swingbot.core.marketdata.watchlist import load_watchlist' 'print(",".join(load_watchlist()))' \
  | bash /e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" \
  | tail -n 1 > logs/v266-control/tickers.txt
tr ',' '\n' < logs/v266-control/tickers.txt | grep -c .
```

Expected: one comma-separated line; the count is the production watchlist
size (non-zero). Zero or an error: stop, `BLOCKED:` with the error.

- [ ] **Step 3: Smoke the script on two tickers**

```bash
python scripts/ops/rth_guard_check.py --tickers SPY,AAPL --days 10 \
  --out logs/v266-control/smoke.jsonl --summary logs/v266-control/smoke.json; echo "exit $?"
```

Expected: a `window <start>..<end>, guard windows {'Open': 'rth', ..., 'Volume': 'extended'}: ...`
line, two source lines and `exit 0` or `exit 1` (1 = mismatches, a
measurement, not an error). A traceback, or every row `fetch-failed` with an
auth error: stop, `BLOCKED:`.

- [ ] **Step 4: Full run (background, checkpointed)**

Start it with `run_in_background: true` and wait for the exit notification
(no polling):

```bash
python scripts/ops/rth_guard_check.py --tickers "$(cat logs/v266-control/tickers.txt)" \
  --out logs/v266-control/rows.jsonl --summary logs/v266-control/summary.json \
  > logs/v266-control/run.log 2>&1; echo "exit $?" >> logs/v266-control/run.log
```

Then `tail -n 4 logs/v266-control/run.log`. Interrupted, or rows left
`fetch-failed` (an Alpaca hiccup, a yfinance `BudgetDeferred`): run the same
command again; finished pairs are skipped and failed ones retried. yfinance
rows still `fetch-failed` after one retry are recorded as such in Results;
they never block this task.

- [ ] **Step 5: Read the verdict figures**

```bash
python - <<'EOF'
import datetime as dt, json, sys
from pathlib import Path
sys.path.insert(0, "scripts/ops")
import rth_guard_check as chk
s = json.loads(Path("logs/v266-control/summary.json").read_text())
cut = (dt.date.fromisoformat(s["window"][1]) - dt.timedelta(days=30)).isoformat()
rows = chk.load_rows(Path("logs/v266-control/rows.jsonl"))
print("window", s["window"], "guard", s["guard"], "tickers", s["tickers"], "clean", s["clean"])
for src, v in s["sources"].items():
    recent = sum(1 for r in rows if r["source"] == src for m in r["mismatches"] if m["date"] >= cut)
    share = v["mismatch_days"] / v["checked"] if v["checked"] else 0.0
    print(src, "checked", v["checked"], "mismatch_days", v["mismatch_days"], f"share {share:.2%}", "recent30", recent)
    print("  fields", v["fields"], "bucketing", v["bucketing"], "last", v["last_mismatch"])
    print("  field_windows", v["field_windows"], "unchecked", v["unchecked"], "non_trading", v["non_trading_dates"])
EOF
```

(Case B's confirm run: the same snippet with `summary-confirm.json` and
`rows-confirm.jsonl`.)

- [ ] **Step 6: Decide by the table (the `alpaca` source alone decides; first matching row wins, top to bottom)**

| Case | Condition on the `alpaca` line | Action |
|---|---|---|
| A | `mismatch_days == 0` | the per-field baseline is confirmed; `FIELD_WINDOWS` unchanged; go to Step 9 |
| C1 | share <= 0.5 % **and** `recent30 == 0` | baseline confirmed (the guard screens only new bars, so old mismatches never hold a write); Step 9 |
| B | share >= 50 %, `fields` names exactly one field `F` other than `Close`, **and** one window `W` other than `FIELD_WINDOWS[F]` holds >= 90 % of `field_windows[F]` | SIP dailies measure `F` over `W`: amend that one value, Steps 7 and 8, then 9 |
| C2 | anything else: a residual beyond the baseline (Close outside the RTH range past C1, several fields, scattered or recent mismatches, `field_windows` `unexplained`) | no code change; Steps 9 and 10, then return `BLOCKED:` |

The `yfinance` line never changes `FIELD_WINDOWS` (the write-path guard
screens `alpaca-all` only, Handoff); its figures go to Results for V266-22's
router decision. Do not tune a tolerance, the Close range or a rebuild rule
here: in case C2 the fix changes the spec's per-field rules (and V266-7,
V266-8b, V266-12) and is the partner's call. Close is never amended to a
window: it is checked by range, so a Close residual is always C2.

- [ ] **Step 7 (case B only): Amend the one value and pin it**

In `swingbot/core/marketdata/rth_guard.py`, in the `FIELD_WINDOWS` literal,
replace field `F`'s value with the window name `W` from Step 6 (the example
below is Volume in `trade_date`) and add one comment line above it:

```python
#: Amended by the V266-10 control run (spec ## Results): Volume in trade_date.
FIELD_WINDOWS = {"Open": "rth", "High": "rth", "Low": "rth", "Close": "rth",
                 "Volume": "trade_date"}
```

The V266-7/V266-8b tests were written for the 2026-12-04 baseline (`FLAT_GUARD`
and several screen tests rely on it), so append to
`tests/marketdata/test_rth_guard.py` (same `F` and `W` in the pin):

```python
#: --- V266-10: the amended per-field windows ------------------------------------------

BASELINE_FIELD_WINDOWS = {"Open": "rth", "High": "rth", "Low": "rth", "Close": "rth",
                          "Volume": "extended"}
SETTLED_FIELD_WINDOWS = dict(g.FIELD_WINDOWS)      #: read at import, before the fixture below


@pytest.fixture(autouse=True)
def _rule_tests_run_on_the_baseline(monkeypatch):
    """The rule and screen tests above were written for the 2026-12-04
    baseline; the control run amended one field, which only the pin asserts."""
    monkeypatch.setattr(g, "FIELD_WINDOWS", dict(BASELINE_FIELD_WINDOWS))


def test_field_windows_are_the_control_run_verdict():
    assert SETTLED_FIELD_WINDOWS == {**BASELINE_FIELD_WINDOWS, "Volume": "trade_date"}
    assert SETTLED_FIELD_WINDOWS["Close"] == "rth"
    assert set(SETTLED_FIELD_WINDOWS.values()) <= set(g.WINDOWS)
```

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
and `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: both PASS, `0 failed`, `0 xfailed`. Note for the controller in the
report: V266-12's tests must pass `field_windows=` explicitly or carry the same
autouse baseline pin.

- [ ] **Step 8 (case B only): Confirm under the amended windows**

Again with `run_in_background: true`:

```bash
python scripts/ops/rth_guard_check.py --tickers "$(cat logs/v266-control/tickers.txt)" --sources alpaca \
  --out logs/v266-control/rows-confirm.jsonl --summary logs/v266-control/summary-confirm.json; echo "exit $?"
```

Expected: the confirm summary's `guard` carries `F: W` and its Step 5 figures
meet case A or C1. Otherwise revert Step 7
(`git checkout -- swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py`)
and treat the run as case C2.

- [ ] **Step 9: Write the spec's Results**

Render the table from `summary.json` (the run that decided; case B names the
confirm figures in its verdict):

```bash
python - <<'EOF'
import json
from pathlib import Path
s = json.loads(Path("logs/v266-control/summary.json").read_text())
print("| Source | Pairs | Days checked | Mismatch days | Mismatch tickers | Fields | Bucketing | Per-field windows | Non-trading rows | Unchecked | Last mismatch |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
for src, v in s["sources"].items():
    print(f"| {src} | {v['pairs']} | {v['checked']} | {v['mismatch_days']} | {len(v['mismatch_tickers'])} | "
          f"{v['fields']} | {v['bucketing']} | {v['field_windows']} | {v['non_trading_dates']} | "
          f"{v['unchecked']} | {v['last_mismatch']} |")
EOF
```

The spec already has a `## Results` section (the 2026-12-04 control paragraph
that set the baseline). Add this subsection at its end, directly above the
`## Sources` heading, filling each `<...>` from Steps 1-8 (the run's UTC time,
the ticker count, the window, the figures):

```markdown
### Control run, pre-launch (V266-10, <YYYY-MM-DD HH:MM> UTC)

Run locally from the plan worktree with `.env`'s Alpaca keys, loaded inside
the script and never printed (controller decision 2026-12-04: copying files
into the production container is not read-only access, and the market data
is the same from either machine). Tickers: the production watchlist, read
through `scripts/ops/ssh-hetzner.sh` (<N> symbols). Window <start>..<end>
New York (`INTRADAY_DAYS`), compared as the guard compares
(`rth_guard.FIELD_WINDOWS = <guard>`, Close by range). `alpaca` = SIP dailies
vs 30-minute bins, both `Adjustment.ALL`; `yfinance` = `auto_adjust=False`
dailies vs bins at `Adjustment.SPLIT`. Rows: `logs/v266-control/rows.jsonl`
(local, not committed).

<the rendered table>

**Verdict (case <A|B|C1|C2>):** <the sentence for the case, below>

**yfinance:** <mismatch days>/<checked>, fields <fields>, per-field windows
<field_windows>; input to V266-22's router decision, never to `FIELD_WINDOWS`.
```

Verdict sentence per case, with the run's figures:
- A: "Every checked Alpaca SIP daily bar passes the per-field guard (Open/High/Low = RTH bins, Close inside their range, Volume = 04:00-20:00 bins); the baseline is confirmed, so a post-launch mismatch is attributable to overnight prints."
- C1: "<n> historical mismatch days (<share>), none in the last 30 days; the baseline is confirmed; the guard screens only new bars, so these never hold a write."
- B: "Alpaca SIP daily `<F>` is measured over `<W>`, not `<old>` (<share> of checked days, <pct> of its per-field windows); `FIELD_WINDOWS["<F>"]` is now `"<W>"`; the confirm run found <n> mismatch days."
- C2: "Residual mismatches beyond the per-field baseline (fields <fields>, per-field windows <field_windows>). `FIELD_WINDOWS` unchanged: as specified, the guard would hold these tickers' new bars (V266-12). Returned to the partner before V266-12."

- [ ] **Step 10: Commit**

Cases A, C1, C2:

```bash
git add docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
git commit -m "docs(v266): pre-launch control run results -- case <A|C1|C2>, FIELD_WINDOWS <confirmed|unchanged>"
```

Case B adds the amended value and its pin to the same commit:

```bash
git add docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): amend FIELD_WINDOWS from the pre-launch control run (case B)"
```

Report: the case, the `alpaca` and `yfinance` lines from Step 5, and the
resulting `FIELD_WINDOWS`. **Case C2 reports `BLOCKED:`** with those lines:
the controller asks the partner how the guard treats the residual fields
before V266-12 starts.

