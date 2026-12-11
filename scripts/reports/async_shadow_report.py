"""v262: the async shadow soak report (spec § Switch and shadow soak).

    python scripts/reports/async_shadow_report.py [--log PATH] [--since YYYY-MM-DD] [--json]

Reads logs/async_shadow.jsonl and its rotated backups, sums the per-scan
`tally` rows per ET session and applies the switch criteria: 0 completed-bar
frame diffs, 0 containment violations, 0 same-quote_at price diffs and
0 divergent diffs; at least 200 fetched frame pairs and 200 same-quote_at
price pairs; at least 5 full weekday sessions (scan tallies from 10:00 to
15:30 ET plus a cold sample that compared something).

Frame diffs block only in the fetched bucket (two uncached fetches). A cache
bucket diff is the cached bar against the vendor's bar today, which the vendor
may have revised since it was cached: counted in fr.cdif, never blocking.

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


def _parse(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) else None


def load_rows(path: str) -> list[dict]:
    """Every JSON-object line of the log and its backups, oldest first; bad lines skipped."""
    rows = []
    for name in log_paths(path):
        with open(name, encoding="utf-8") as fh:
            rows.extend(row for row in map(_parse, fh) if row is not None)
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
    # A tally written before the cache split counted both buckets in frame_diffs;
    # its fetched diffs are still caught from their logged rows (_offending).
    mixed = "frame_diffs_cache" not in row
    for key in async_shadow.TALLY_KEYS:
        if not (mixed and key == "frame_diffs"):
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


def _totals(days: dict) -> dict:
    return {key: sum(d[key] for d in days.values()) for key in async_shadow.TALLY_KEYS}


def _full_sessions(days: dict) -> list[str]:
    return [key for key, day in sorted(days.items()) if _full(day)]


def _cache_diff(row: dict) -> bool:
    return row.get("verdict") == "diff" and row.get("bucket") == "cache"


def _offending(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("verdict") in async_shadow.LOGGED_VERDICTS and not _cache_diff(r)]


def evaluate(rows: list[dict], *, min_sessions: int = 5, min_pairs: int = 200) -> dict:
    """The soak verdict over `rows` (spec § Switch and shadow soak)."""
    days = _days(rows)
    totals, full, examples = _totals(days), _full_sessions(days), _offending(rows)
    failures = _failures(totals, examples)
    short = _shortfalls(totals, len(full), min_sessions, min_pairs)
    verdict = "fail" if failures else ("extend" if short else "switch")
    return {"verdict": verdict, "reasons": failures or short, "full_sessions": full,
            "sessions": [_public(day) for _, day in sorted(days.items())], "totals": totals,
            "examples": examples[:MAX_EXAMPLES]}


_COLS = (("frame_pairs_cache", "fr.cache"), ("frame_pairs_fetched", "fr.fetch"),
         ("frame_diffs", "fr.diff"), ("frame_diffs_cache", "fr.cdif"),
         ("containment", "contain"), ("price_pairs_same", "px.same"),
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
