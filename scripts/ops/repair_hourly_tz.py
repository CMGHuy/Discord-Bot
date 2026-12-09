#!/usr/bin/env python3
"""v260 B1: rewrite non-UTC intraday cache CSVs to UTC.

yfinance-written intraday files under ``market_data/<tf>/`` hold New York
offsets, mixing ``-04:00`` / ``-05:00`` across a DST change; the cache's
convention is UTC. Readers and writers already handle both shapes, so this
script rewrites the files written before the fix, once.

  --dry-run     (default) count the files that are not UTC, change nothing
  --apply       copy each to ``<file>.bak``, then rewrite it as UTC (sorted,
                one row per instant)
  --purge-bak   delete the ``*.csv.bak`` files once the production check passes

Only intraday timeframe folders are touched; daily/weekly/monthly and folders
outside ``data_store.TIMEFRAMES`` (e.g. ``_quarantine/``) never are. Output is
counts only, never a ticker or path.

Run on the VM (V260-17, through mirror-prod):

    docker compose cp scripts/ops/repair_hourly_tz.py bot:/tmp/repair_hourly_tz.py
    docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --dry-run
    docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --apply
    # once the production check passes:
    docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --purge-bak
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import warnings
from datetime import timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from swingbot.core.marketdata import data_store  # noqa: E402
from swingbot.core.marketdata.tz_index import is_intraday, to_utc_index  # noqa: E402


def _intraday_dirs(base_dir: str) -> list[tuple[str, str]]:
    """(timeframe, folder) for each existing intraday timeframe folder, sorted."""
    found = [(tf, os.path.join(base_dir, tf)) for tf in data_store.TIMEFRAMES if is_intraday(tf)]
    return sorted((tf, folder) for tf, folder in found if os.path.isdir(folder))


def _csv_paths(folder: str) -> list[str]:
    return sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".csv"))


def _read(path: str) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.read_csv(path, index_col=0, parse_dates=True)


def _is_non_utc(index: pd.Index) -> bool:
    if len(index) == 0:
        return False
    if not isinstance(index, pd.DatetimeIndex):
        return True
    return index.tz is not None and index.tz.utcoffset(index[0]) != timedelta(0)


def find_non_utc(base_dir: str, skipped: list[str] | None = None) -> list[str]:
    """Sorted intraday CSVs whose index is mixed-offset or not UTC."""
    hits: list[str] = []
    for _tf, folder in _intraday_dirs(base_dir):
        for path in _csv_paths(folder):
            try:
                index = _read(path).index
            except (ValueError, OSError):
                if skipped is not None:
                    skipped.append(path)
                continue
            if _is_non_utc(index):
                hits.append(path)
    return sorted(hits)


def repair(path: str) -> None:
    """Back the file up to ``.bak``, then rewrite it as sorted, de-duplicated UTC."""
    shutil.copy2(path, path + ".bak")
    df = _read(path)
    df.index = to_utc_index(df.index)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    data_store.atomic_write_csv(df, path)


def purge_bak(base_dir: str) -> int:
    """Delete every ``*.csv.bak`` in the intraday folders; returns the count."""
    count = 0
    for _tf, folder in _intraday_dirs(base_dir):
        for name in os.listdir(folder):
            if name.endswith(".csv.bak"):
                os.remove(os.path.join(folder, name))
                count += 1
    return count


def _summary(base_dir: str, hits: list[str]) -> str:
    if not hits:
        return "non-UTC intraday files: 0 (none)"
    parts = []
    for tf, folder in _intraday_dirs(base_dir):
        k = sum(1 for p in hits if os.path.dirname(p) == folder)
        if k:
            parts.append(f"{tf}={k}")
    return f"non-UTC intraday files: {len(hits)} ({', '.join(parts)})"


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="count only (default)")
    mode.add_argument("--apply", action="store_true", help="rewrite to UTC, keep .bak")
    mode.add_argument("--purge-bak", action="store_true", help="delete the .bak files")
    ap.add_argument("--base-dir", default=data_store.DATA_DIR)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.purge_bak:
        print(f"deleted {purge_bak(args.base_dir)} .bak files")
        return 0
    skipped: list[str] = []
    hits = find_non_utc(args.base_dir, skipped)
    print(_summary(args.base_dir, hits))
    if skipped:
        print(f"unreadable, skipped: {len(skipped)}")
    if args.apply:
        for path in hits:
            repair(path)
        print(f"repaired {len(hits)} intraday files; .bak kept beside each")
    return 0


if __name__ == "__main__":
    sys.exit(main())
