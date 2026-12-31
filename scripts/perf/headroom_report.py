"""Production headroom in one read-only report (v281, spec § Acceptance).

Usage, piped into the bot container, which mounts data/ and every process's log:
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
        --since 2026-01-05T14:30Z --until 2026-01-05T21:00Z" < scripts/perf/headroom_report.py

--since/--until (half-open, UTC): scan phases from the scan telemetry,
`cancel_precision` builds from refresher.log, heap trims from the three logs.

Prints one JSON object on stdout. Changes no application state.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import statistics
import sys
from datetime import datetime, timezone

try:  # the container's own readers; the script arrives on stdin and must also load elsewhere
    from swingbot.core.infra.telemetry_archive import telemetry_rows
except ImportError:
    telemetry_rows = None

PROCESSES = ("bot", "refresher", "admin")

# logsetup.LOG_FORMAT. The containers run in UTC, so asctime is UTC.
_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) \[\w+\] \[([^\]]+)\] \S+: (.*)$")
_PREBUILT = re.compile(r"prebuilt view=(\S+) ms=(\d+) fingerprint=(\S+) outcome=\S+")
_TRIM = re.compile(r"heap trim process=(\w+) before_mb=[\d.]+ after_mb=[\d.]+ returned_mb=(-?[\d.]+) ms=(\d+)")


def when(stamp: str) -> datetime:
    """An ISO stamp as an aware UTC datetime ("Z" and naive accepted)."""
    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _median(values: list) -> float | None:
    return round(statistics.median(values), 3) if values else None


def _nearest(values: list, q: float) -> float | None:
    """Nearest-rank percentile, as analysis_phase_report._p90."""
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)] if values else None


def log_lines(log_dir: str, process: str) -> list[tuple[datetime, str, str]]:
    """(time, scan id, message) of one process's log and its rotations, by time.
    A traceback line carries no stamp and is skipped."""
    out = []
    for path in glob.glob(os.path.join(log_dir, process + ".log*")):
        with open(path, encoding="utf-8", errors="replace") as handle:
            for match in filter(None, map(_LINE.match, handle)):
                stamp, millis, scan_id, message = match.groups()
                out.append((when(f"{stamp}.{millis}"), scan_id, message))
    return sorted(out, key=lambda line: line[0])


def scan_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row.get("at") and "duration_s" in row]


def scan_summary(rows: list[dict], since: datetime, until: datetime) -> dict:
    scans = [row for row in scan_rows(rows) if since <= when(row["at"]) < until]

    def phase(name: str) -> list[float]:
        values = ((row.get("phases_s") or {}).get(name) for row in scans)
        return [value for value in values if value is not None]

    durations = [row["duration_s"] for row in scans]
    return {"n": len(scans), "crawl_p50_s": _median(phase("crawl")),
            "analysis_p50_s": _median(phase("analysis")),
            "scan_p50_s": _median(durations), "scan_p95_s": _nearest(durations, 0.95)}


def deploys_in(rows: list[dict], since: datetime, until: datetime) -> list[dict]:
    """Deploy markers inside the range. Any one means the reading mixes two versions."""
    return [{key: row.get(key) for key in ("at", "component", "sha")} for row in rows
            if row.get("type") == "deploy" and row.get("at") and since <= when(row["at"]) < until]


def _matches(pattern: re.Pattern, lines, since: datetime, until: datetime) -> list[tuple]:
    found = (pattern.search(message) for at, _scan, message in lines if since <= at < until)
    return [match.groups() for match in found if match]


def cancel_precision_summary(lines, since: datetime, until: datetime) -> dict:
    """Every build counts, whatever its outcome: the CPU was spent."""
    builds = [(int(ms), fingerprint) for view, ms, fingerprint in _matches(_PREBUILT, lines, since, until)
              if view == "analytics.cancel_precision"]
    return {"builds": len(builds), "fingerprints": len({f for _ms, f in builds if f != "-"}),
            "ms": sum(ms for ms, _f in builds)}


def trim_summary(lines, since: datetime, until: datetime) -> dict:
    """{process: n, median MB returned, p95 ms}; a process without a trim is absent."""
    by_process: dict[str, list[tuple[float, int]]] = {}
    for process, returned, ms in _matches(_TRIM, lines, since, until):
        by_process.setdefault(process, []).append((float(returned), int(ms)))
    return {process: {"n": len(trims), "returned_mb_median": _median([mb for mb, _ms in trims]),
                      "ms_p95": _nearest([ms for _mb, ms in trims], 0.95)}
            for process, trims in sorted(by_process.items())}


def _telemetry(data_dir: str) -> list[dict]:
    if telemetry_rows is None:
        raise SystemExit("run this in the bot container or from the repo root: swingbot is not importable")
    return telemetry_rows(data_dir=data_dir)


def range_report(since: datetime, until: datetime, data_dir: str, log_dir: str) -> dict:
    logs = {process: log_lines(log_dir, process) for process in PROCESSES}
    rows = _telemetry(data_dir)
    every_line = [line for lines in logs.values() for line in lines]
    return {"since": since.isoformat(), "until": until.isoformat(),
            # Logs rotate by size: a first line later than `since` means the counts are partial.
            "log_starts": {process: lines[0][0].isoformat() if lines else None for process, lines in logs.items()},
            "deploys": deploys_in(rows, since, until),
            "scans": scan_summary(rows, since, until),
            "cancel_precision": cancel_precision_summary(logs["refresher"], since, until),
            "heap_trim": trim_summary(every_line, since, until)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Production headroom report (v281), read-only.")
    parser.add_argument("--since", type=when, help="ISO, UTC, inclusive")
    parser.add_argument("--until", type=when, help="ISO, UTC, exclusive")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--log-dir", default="logs")
    return parser


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.since is None or args.until is None:
        parser.error("--since and --until go together")
    print(json.dumps(range_report(args.since, args.until, args.data_dir, args.log_dir), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
