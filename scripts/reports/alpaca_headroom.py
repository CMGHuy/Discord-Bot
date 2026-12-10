"""v262 V262-23: Alpaca and yfinance headroom from the v261 event files.

    python scripts/reports/alpaca_headroom.py [--events DIR] [--days 5] [--tickers 150]
                                              [--scans-per-min 1.0] [--json]

Per provider and kind: calls per scan per watchlist ticker (bot-container
provider.call lines inside a scan's window, from its scan.finished line),
scaled linearly to --tickers (an upper bound) and --scans-per-min (default 1:
a scan's fetches finish inside a minute, so one scan is the worst minute).
Also the measured account-wide peak in any 60 s window, and the budget
defaults the spec's rule gives. Exit 2 when the files hold no scan.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot import config  # noqa: E402

GOAL_PCT = 50.0          # spec Goal 2: peak Alpaca use <= 50 % of the plan
ALPACA_LIMIT = 200       # free plan, requests per minute
ALPACA_CEILING = 180     # 90 % of the plan: the shared bucket never claims the whole window
YF_CEILING = 60          # no published yfinance limit: today's per-IP cap, never raised here
_KEYS = {"alpaca": "ALPACA_BUDGET_PER_MINUTE", "yfinance": "YF_BUDGET_PER_MINUTE"}


def headroom(calls_per_scan: dict, scans_per_min: float, tickers: int, limit: int) -> dict:
    """calls_per_scan: kind -> calls per scan per watchlist ticker."""
    by_kind = {k: round(v * tickers * scans_per_min, 1) for k, v in sorted(calls_per_scan.items())}
    per_min = round(sum(by_kind.values()), 1)
    use_pct = round(100.0 * per_min / limit, 1)
    return {"tickers": tickers, "scans_per_min": scans_per_min, "limit": limit, "by_kind": by_kind,
            "per_min": per_min, "use_pct": use_pct, "within_goal": use_pct <= GOAL_PCT}


def recommend_budget(per_min: float, *, current: int, ceiling: int) -> int:
    """Twice the worst minute, rounded up to 10, never below today, never above the ceiling."""
    return min(ceiling, max(current, int(math.ceil(2 * per_min / 10.0)) * 10))


def _ts(row: dict) -> float | None:
    try:
        return datetime.fromisoformat(row["ts"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def _parse(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) and row.get("event") in ("provider.call", "scan.finished") else None


def load_events(events_dir, days: int) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(Path(events_dir).glob("events-*.jsonl"))[-days:]:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            row = _parse(line)
            if row is not None:
                rows.append(row)
    return rows


def _ticker_count(value) -> int:
    return len(value) if isinstance(value, (list, tuple)) else int(value or 0)


def scan_windows(rows: list[dict]) -> list[tuple[float, float, int]]:
    """(start, end, tickers) per scan.finished line, sorted by start."""
    out = []
    for row in rows:
        end, n = _ts(row), _ticker_count(row.get("tickers"))
        if row.get("event") == "scan.finished" and end is not None and n > 0:
            out.append((end - float(row.get("duration_s") or 0.0), end, n))
    return sorted(out)


def _in_a_window(t: float, starts: list, windows: list) -> bool:
    i = bisect.bisect_right(starts, t) - 1
    return i >= 0 and t <= windows[i][1]


def _is_bot_call(row: dict, provider: str) -> bool:
    return row.get("event") == "provider.call" and row.get("provider") == provider and row.get("container") == "bot"


def per_ticker_rates(rows: list[dict], provider: str) -> dict:
    windows = scan_windows(rows)
    total = sum(n for _, _, n in windows)
    if not total:
        return {}
    starts, counts = [w[0] for w in windows], Counter()
    for row in rows:
        if not _is_bot_call(row, provider):
            continue
        t = _ts(row)
        if t is not None and _in_a_window(t, starts, windows):
            counts[row.get("kind") or "?"] += 1
    return {k: round(n / total, 4) for k, n in sorted(counts.items())}


def peak_per_minute(rows: list[dict], provider: str) -> int:
    times = sorted(t for t in (_ts(r) for r in rows
                               if r.get("event") == "provider.call" and r.get("provider") == provider)
                   if t is not None)
    best, lo = 0, 0
    for hi, t in enumerate(times):
        while t - times[lo] >= 60.0:
            lo += 1
        best = max(best, hi - lo + 1)
    return best


def _default(key: str) -> int:
    return int(float(next(f for f in config.FIELDS if f.key == key).default))


def report(rows: list[dict], *, tickers: int, scans_per_min: float) -> dict:
    rep: dict = {"scans": len(scan_windows(rows))}
    for provider, limit, ceiling in (("alpaca", ALPACA_LIMIT, ALPACA_CEILING), ("yfinance", YF_CEILING, YF_CEILING)):
        row = headroom(per_ticker_rates(rows, provider), scans_per_min, tickers, limit)
        row["peak_per_min"] = peak_per_minute(rows, provider)
        row["budget"] = recommend_budget(max(row["per_min"], row["peak_per_min"]),
                                         current=_default(_KEYS[provider]), ceiling=ceiling)
        rep[provider] = row
    return rep


def render(rep: dict) -> str:
    alpaca = rep["alpaca"]
    lines = [f"Headroom at {alpaca['tickers']} tickers, {alpaca['scans_per_min']} scan(s)/min "
             f"(from {rep['scans']} scans)", "",
             "| Provider | Kind | Calls/min | Limit | Use |", "|---|---|---|---|---|"]
    for provider in ("alpaca", "yfinance"):
        row = rep[provider]
        lines += [f"| {provider} | {kind} | {n} | | |" for kind, n in row["by_kind"].items()]
        lines.append(f"| {provider} | total | {row['per_min']} | {row['limit']} | {row['use_pct']} % |")
    lines += ["", f"Measured peak in any 60 s: alpaca {alpaca['peak_per_min']}, "
                  f"yfinance {rep['yfinance']['peak_per_min']}. Goal 2 (<= {GOAL_PCT:.0f} %): "
                  f"{'met' if alpaca['within_goal'] else 'NOT met'}.",
              f"Defaults: ALPACA_BUDGET_PER_MINUTE={alpaca['budget']}, "
              f"YF_BUDGET_PER_MINUTE={rep['yfinance']['budget']}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", default=getattr(config, "EVENTS_DIR", "logs/events"))
    parser.add_argument("--days", type=int, default=5)
    parser.add_argument("--tickers", type=int, default=150)
    parser.add_argument("--scans-per-min", type=float, default=1.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = load_events(args.events, args.days)
    rep = report(rows, tickers=args.tickers, scans_per_min=args.scans_per_min)
    if not rep["scans"]:
        print(f"no scan.finished lines in {args.events} (last {args.days} file(s))", file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=2, sort_keys=True) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
