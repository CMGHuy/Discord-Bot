"""Measured deployment windows and the telemetry that can honestly support them."""
from __future__ import annotations

import bisect
import statistics
import subprocess
from datetime import datetime

from swingbot import config
from swingbot.core.infra.deploy_marker import read_markers
from swingbot.core.infra.telemetry_archive import archive_signature, cached_telemetry_rows


def _version(marker: dict) -> str | None:
    return marker.get("bot") if marker.get("component") == "bot" else marker.get("ui")


def _git_tags() -> list[tuple[str, str]]:
    """Release tags, newest first. Containers without git simply have none."""
    try:
        output = subprocess.check_output(
            ["git", "for-each-ref", "--format=%(refname:short)|%(creatordate:iso-strict)", "refs/tags"],
            cwd=config._PROJECT_ROOT, text=True, stderr=subprocess.DEVNULL,
        )
        return [tuple(line.split("|", 1)) for line in output.splitlines() if "|" in line]
    except Exception:
        return []


def windows() -> list[dict]:
    """One window per deployed version, newest first, per component only."""
    grouped: dict[str, list[dict]] = {"bot": [], "admin": []}
    for marker in read_markers():
        component = marker.get("component")
        if component in grouped and _version(marker) and marker.get("at"):
            grouped[component].append(marker)

    result: list[dict] = []
    for component, rows in grouped.items():
        changes: list[dict] = []
        for row in sorted(rows, key=lambda item: item["at"]):
            if not changes or _version(changes[-1]) != _version(row):
                changes.append(row)
        for index, row in enumerate(changes):
            result.append({
                "component": component, "version": _version(row), "sha": row.get("sha"),
                "from": row["at"], "to": changes[index + 1]["at"] if index + 1 < len(changes) else None,
                "source": "marker",
            })

    if not result:
        for tag, at in _git_tags():
            result.append({"component": "bot", "version": tag.removeprefix("v"), "sha": None,
                           "from": at, "to": None, "source": "backfill"})
    return sorted(result, key=lambda row: row["from"], reverse=True)


# /versions asks for one window per release (~180) and the history spans the
# live file plus up to six monthly archives, so it is read once per
# (DATA_DIR, archive_signature) and kept sorted by `at`; each window is then a
# bisect, not a re-read (it took 30-90 s per request in prod). A changed live
# file (every scan appends) rebuilds it from cached_telemetry_rows, which keeps
# the parsed archives and re-reads only the live file and a rotation leftover.
_SCAN_CACHE: dict = {"key": None, "ats": [], "rows": []}


def _scan_rows(rows: list[dict]) -> list[dict]:
    """Scan rows (no deploy markers) with a non-empty string `at`, sorted by it."""
    kept = [row for row in rows
            if row.get("type") != "deploy" and isinstance(row.get("at"), str) and row["at"]]
    return sorted(kept, key=lambda row: row["at"])


def _sorted_scan_rows() -> tuple[list[str], list[dict]]:
    """Scan rows with a string `at`, sorted by it, plus the parallel `at` list."""
    data_dir = config.DATA_DIR
    try:
        key = (data_dir, archive_signature(data_dir))
        if _SCAN_CACHE["key"] != key:
            rows = _scan_rows(cached_telemetry_rows(data_dir))
            _SCAN_CACHE.update(key=key, ats=[row["at"] for row in rows], rows=rows)
    except OSError:
        return [], []
    return _SCAN_CACHE["ats"], _SCAN_CACHE["rows"]


def _window_rows(window: dict) -> list[dict]:
    """Rows with window["from"] <= at < window["to"] (no upper bound when to is None)."""
    ats, rows = _sorted_scan_rows()
    start = bisect.bisect_left(ats, window["from"])
    end = len(ats) if window["to"] is None else bisect.bisect_left(ats, window["to"])
    return rows[start:max(start, end)]


def telemetry_for(window: dict) -> dict:
    """Measured scan timing; unsupported telemetry is explicitly nullable."""
    rows = _window_rows(window)
    durations = [row.get("duration_s") for row in rows if isinstance(row.get("duration_s"), (int, float))]
    days = {row["at"][:10] for row in rows}
    return {
        "uptime_pct": None,
        "error_rate": None,
        "median_scan_sec": float(statistics.median(durations)) if durations else None,
        "n_days": len(days),
    }
