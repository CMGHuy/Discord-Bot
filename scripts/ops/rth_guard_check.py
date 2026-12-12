#!/usr/bin/env python3
"""v266 control measurement: would the RTH guard hold any daily bar, and which
fields differ from the 30-minute bins without an outside print to explain them?

  python scripts/ops/rth_guard_check.py --out logs/v266-control/rows.jsonl \
      [--summary logs/v266-control/summary.json] [--tickers A,B] [--days N] \
      [--since YYYY-MM-DD] [--sources alpaca,yfinance]

One JSONL row per ticker x source, appended as each pair finishes; a restart
skips finished pairs and retries fetch-failed ones. Sources:
  alpaca    Alpaca SIP daily bars vs bins, both Adjustment.ALL (same pass);
  yfinance  yfinance auto_adjust=False dailies vs bins at Adjustment.SPLIT
            (both split-adjusted only, so a dividend never false-alarms).
Every day is judged as the guard judges it (rth_guard.attribute_bar): held
fields and unexplained fields are reported separately, each bucketed
(rth_guard.bucketing) with per-field windows. Imports only names on the
pre-v266 image plus the pure rth_guard module. Exit 0 when at least one day
was checked and no field was held, 1 otherwise. Never prints a credential.
"""
from __future__ import annotations

import argparse  # noqa: F401
import datetime as dt
import json  # noqa: F401
import os
import sys
from collections import Counter
from pathlib import Path  # noqa: F401

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from swingbot.core.market.session import (  # noqa: E402
    NYSE_HOLIDAYS, US_MARKET_TZ, last_regular_close)  # noqa: F401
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
    return {"ticker": ticker, "source": source, "checked": 0, "held": [], "unexplained": [],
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


def _entry(iso: str, fields, bar: dict, bins: pd.DataFrame, day: dt.date) -> dict:
    return {"date": iso, "fields": list(fields), "bucketing": rth_guard.bucketing(bar, bins, day),
            "field_windows": _field_windows(bar, bins, day, fields)}


def _check_day(row: dict, day: dt.date, bar: dict, bins: pd.DataFrame) -> None:
    iso = day.isoformat()
    if not _is_trading_day(day):
        row["non_trading_dates"].append(iso)
        return
    verdict = rth_guard.attribute_bar(bar, bins, day)
    if verdict is None:
        row["unchecked"].append({"date": iso, "reason": NO_RTH_BINS})
        return
    row["checked"] += 1
    for kind, fields in zip(("held", "unexplained"), verdict):
        if fields:
            row[kind].append(_entry(iso, fields, bar, bins, day))


def check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *,
                 source: str, since: dt.date | None) -> dict:
    """One row: every daily bar from ``since`` within the bins' reach compared
    by rth_guard.attribute_bar; non-trading-dated rows listed."""
    row = _row(ticker, source)
    if daily is None or daily.empty:
        return _skip(row, NO_DAILY)
    if bins is None or bins.empty:
        return _skip(row, NO_BINS)
    first = _first_day(bins)
    for stamp, values in daily.sort_index().iterrows():
        day = pd.Timestamp(stamp).date()
        if day >= first and (since is None or day >= since):
            bar = {f: float(values[f]) for f in rth_guard.FIELDS}
            _check_day(row, day, bar, bins)
    return row


def _kind_summary(rows: list[dict], kind: str) -> dict:
    """Counts for one kind of finding (held or unexplained) across rows."""
    fields, buckets = Counter(), Counter()
    per_field: dict[str, Counter] = {}
    for m in (m for row in rows for m in row[kind]):
        fields.update(m["fields"])
        buckets[m["bucketing"]] += 1
        for f, w in m.get("field_windows", {}).items():
            per_field.setdefault(f, Counter())[w] += 1
    dates = [m["date"] for row in rows for m in row[kind]]
    return {"days": len(dates), "tickers": sorted(r["ticker"] for r in rows if r[kind]),
            "fields": dict(fields), "bucketing": dict(buckets),
            "field_windows": {f: dict(c) for f, c in sorted(per_field.items())},
            "last": max(dates, default=None)}


def _source_summary(rows: list[dict]) -> dict:
    return {"pairs": len(rows), "checked": sum(r["checked"] for r in rows),
            "held": _kind_summary(rows, "held"), "unexplained": _kind_summary(rows, "unexplained"),
            "non_trading_dates": sum(len(r["non_trading_dates"]) for r in rows),
            "unchecked": dict(Counter(u["reason"] for r in rows for u in r["unchecked"]))}


def summarise(rows: list[dict]) -> dict:
    """Per-source counts; clean = at least one day checked and no field held
    (unexplained fields never make a run unclean)."""
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row["source"], []).append(row)
    sources = {s: _source_summary(rs) for s, rs in sorted(by_source.items())}
    checked = sum(s["checked"] for s in sources.values())
    return {"sources": sources,
            "clean": checked > 0 and all(s["held"]["days"] == 0 for s in sources.values())}
