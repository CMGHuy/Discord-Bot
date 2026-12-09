#!/usr/bin/env python3
"""Plain-text view of the v261 events summary.

Usage: events_report.py [--days N] [--date YYYY-MM-DD] [--json] [--events-dir DIR]

On the VM:
  bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --days 10"
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from swingbot.core.infra import events_summary  # noqa: E402


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _iso_date(text: str) -> str:
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {text!r}")
    return text


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Operator report over the events summary.")
    p.add_argument("--days", type=_positive_int, default=1,
                   help="how many of the newest event files to read; any positive integer "
                        "(the admin Events tab offers only 1, 5 and 10)")
    p.add_argument("--date", type=_iso_date, default=None,
                   help="read only this NY trading date's file; overrides --days")
    p.add_argument("--json", action="store_true", help="print the raw summary as JSON")
    p.add_argument("--events-dir", default=str(REPO / "logs" / "events"))
    return p


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    if not rows:
        return ["  none"]
    widths = [max(len(str(r[i])) for r in [headers, *rows]) for i in range(len(headers))]

    def line(cells):
        return "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()

    return [line(headers), line(["-" * w for w in widths]), *[line(r) for r in rows]]


def _pairs(mapping: dict) -> str:
    return " ".join(f"{k}={v}" for k, v in mapping.items()) or "-"


def _providers(s: dict) -> list[str]:
    rows = [[p["provider"], p["kind"], _fmt(p["calls"]), _fmt(p["latency_ms_p50"]),
             _fmt(p["latency_ms_p95"]), _pairs(p["outcomes"])] for p in s["providers"]]
    return _table(["provider", "kind", "calls", "p50_ms", "p95_ms", "outcomes"], rows)


def _ratelimits(s: dict) -> list[str]:
    rows = [[r["service"], r["endpoint"], _fmt(r["hits"])] for r in s["ratelimits"]]
    return _table(["service", "endpoint", "hits"], rows)


def _budget(s: dict) -> list[str]:
    rows = [[r["operation"], _fmt(r["count"])] for r in s["budget_failed_open"]]
    return _table(["operation", "count"], rows)


def _freshness(s: dict) -> list[str]:
    f = s["freshness"]
    row = [_fmt(f["scans"]), _fmt(f["age_s_p50"]), _fmt(f["age_s_p95"]),
           _fmt(f["missing"]), _pairs(f["by_source"])]
    return _table(["scans", "age_p50_s", "age_p95_s", "missing", "by_source"], [row])


def _scan(s: dict) -> list[str]:
    sc = s["scan"]
    head = _table(["scans", "duration_p50_s", "duration_p90_s"],
                  [[_fmt(sc["scans"]), _fmt(sc["duration_s_p50"]), _fmt(sc["duration_s_p90"])]])
    phases = _table(["phase", "p50_s", "p90_s"],
                    [[p["phase"], _fmt(p["p50"]), _fmt(p["p90"])] for p in sc["phases"]])
    return [*head, "", *phases]


def _latency(s: dict) -> list[str]:
    rows = [[name, _fmt(s["latency"][key]["n"]), _fmt(s["latency"][key]["p50"]),
             _fmt(s["latency"][key]["p90"])]
            for name, key in (("signal_to_post", "signal_to_post_s"),
                              ("touch_to_detect", "touch_to_detect_s"))]
    return _table(["metric", "n", "p50_s", "p90_s"], rows)


def _errors(s: dict) -> list[str]:
    rows = [[_fmt(e["count"]), e["exc_type"], e["logger"], _fmt(e["last_seen"]), e["message"]]
            for e in s["errors"]]
    return _table(["count", "exc_type", "logger", "last_seen", "message"], rows)


_BLOCKS = (("Providers", _providers), ("Rate limits", _ratelimits),
           ("Budget fail-open", _budget), ("Quote freshness", _freshness),
           ("Scan", _scan), ("Latency", _latency), ("Top errors", _errors))


def _header(summary: dict) -> list[str]:
    lines = ["Event files: " + (", ".join(summary["files"]) or "none")]
    if summary["files_failed"]:
        lines.append("Unreadable files: " + ", ".join(summary["files_failed"]))
    lines.append(f"Lines skipped: {summary['lines_skipped']}")
    return lines


def render(summary: dict) -> str:
    blocks = ["\n".join(_header(summary))]
    for title, build in _BLOCKS:
        blocks.append("\n".join([title, *build(summary)]))
    return "\n\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    summary = events_summary.summarize(args.events_dir, days=args.days, date=args.date)
    print(json.dumps(summary, indent=2) if args.json else render(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
