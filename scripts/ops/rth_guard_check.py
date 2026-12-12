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
            f"checked {row['checked']}, held {len(row['held'])}, unexplained {len(row['unexplained'])}")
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
    print(f"window {start}..{end}: {'CLEAN' if summary['clean'] else 'HELD'}")
    for source, s in summary["sources"].items():
        print(f"  {source}: {s['pairs']} pairs, {s['checked']} days checked, "
              f"{s['held']['days']} held days {s['held']['fields']}, "
              f"{s['unexplained']['days']} unexplained days {s['unexplained']['fields']}")
    return 0 if summary["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
