"""Admin data-layer timing (v249 V249-1/V249-1b): before/after numbers for page memory.

Logs into the admin with Playwright and walks STEPS at phone (390x844) and
desktop (1440x900), one fresh browser context per run, recording per step:
time to content, idle (last /api/v1 call finished), request count and API
bytes. Spec: docs/superpowers/specs/2026-11-25-v249-admin-client-data-layer-design.md
sections 6 and 7 (Ops and ownership).

    python scripts/dev/admin_data_layer_timing.py --base-url https://bomeo-capital.com --out .superpowers/v249-timing/<run> [--runs 3] [--widths phone,desktop] [--steps risk,analytics-cancels] [--allow-any-hour]

READ-ONLY: every non-GET page request to /api/v1/ is aborted (the login goes
through the context's API client, not the page). Credentials come from `.env`
inside this process and are never printed. Against production it refuses to
start outside 23:15-07:00 UTC on a weekday unless --allow-any-hour. Each
finished (width, run) is appended to DIR/runs.jsonl in one write and skipped
on restart. The top half is pure and unit-tested; Playwright is imported lazily.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ANALYTICS_TABS = ("Overview", "Attribution", "Execution", "Edge", "Pipeline", "Tuning",
                  "Partials", "Cancels", "Benchmark")
TAB_STEPS = {**{f"analytics-{label.lower()}": label for label in ANALYTICS_TABS[1:]},
             "analytics-return-overview": "Overview"}
OTHER_TAB_STEPS = tuple(f"analytics-{label.lower()}" for label in ANALYTICS_TABS[1:])
STEPS: tuple[str, ...] = ("cold-dashboard", "trades", "back-to-dashboard", "risk", "analytics-overview",
                          *OTHER_TAB_STEPS,
                          "analytics-return-overview", "dashboard-idle-60s")
WIDTHS = {"phone": (390, 844), "desktop": (1440, 900)}
PRODUCTION_HOST = "bomeo-capital.com"
ROWS_FILE, SUMMARY_FILE = "runs.jsonl", "summary.md"
FIELDS = ("ttc_ms", "idle_ms", "requests", "api_bytes")


def is_api_request(url: str) -> bool:
    """A counted call: under /api/v1/ and not the SSE stream."""
    path = urlsplit(url).path
    return path.startswith("/api/v1/") and path.rstrip("/") != "/api/v1/events"


def _add_prerequisites(names: set[str]) -> None:
    """Add the steps the selected ones need to start from the right page."""
    names.add("cold-dashboard")                       # every run starts with a loaded app
    if "back-to-dashboard" in names:
        names.add("trades")                           # there is nothing to go back from otherwise
    if "analytics-return-overview" in names and names.isdisjoint(OTHER_TAB_STEPS):
        names.add(OTHER_TAB_STEPS[0])                 # returning needs another tab to leave
    if any(name in TAB_STEPS for name in names):
        names.add("analytics-overview")               # a tab is clicked inside Analytics


def select_steps(text: str) -> tuple[str, ...]:
    """`--steps`: known names only, in STEPS order, with the walk's prerequisites added."""
    names = {name.strip() for name in text.split(",") if name.strip()}
    unknown = sorted(names - set(STEPS))
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown step(s) {unknown}; known: {list(STEPS)}")
    _add_prerequisites(names)
    return tuple(step for step in STEPS if step in names)


def widths_arg(text: str) -> tuple[str, ...]:
    """`--widths`: names from WIDTHS, comma separated."""
    names = tuple(name.strip() for name in text.split(",") if name.strip())
    if not names or any(name not in WIDTHS for name in names):
        raise argparse.ArgumentTypeError(f"widths must be from {list(WIDTHS)}")
    return names


def off_hours(now: datetime) -> bool:
    """23:15-07:00 UTC on a weekday: after the US close, clear of the 22:40 UTC jobs."""
    now = now.astimezone(timezone.utc)
    minutes = now.hour * 60 + now.minute
    return now.weekday() < 5 and (minutes >= 23 * 60 + 15 or minutes < 7 * 60)


def is_production(base_url: str) -> bool:
    return (urlsplit(base_url).hostname or "").endswith(PRODUCTION_HOST)


def load_rows(path: Path) -> list[dict]:
    """Every complete JSONL row; a line cut off by a crash is skipped."""
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _ends_mid_line(path: Path) -> bool:
    """True for a non-empty file whose last line a crash cut off."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with path.open("rb") as fh:
        fh.seek(-1, os.SEEK_END)
        return fh.read(1) != b"\n"


def append_rows(path: Path, rows: list[dict]) -> None:
    """One write per finished run, so a crash never leaves half a run looking done.
    A cut-off last line is closed first, so the first new row is not glued to it."""
    lead = "\n" if _ends_mid_line(path) else ""
    with path.open("a", encoding="utf-8") as fh:
        fh.write(lead + "".join(json.dumps(row) + "\n" for row in rows))


def done_runs(rows: list[dict], steps: tuple[str, ...]) -> set[tuple[str, int]]:
    """(width, run) pairs with every selected step on disk: a restart skips them."""
    seen: dict[tuple[str, int], set[str]] = {}
    for row in rows:
        seen.setdefault((row["width"], row["run"]), set()).add(row["step"])
    return {key for key, got in seen.items() if set(steps) <= got}


def pending_runs(done: set[tuple[str, int]], widths: tuple[str, ...], runs: int) -> list[tuple[str, int]]:
    return [(width, run) for run in range(1, runs + 1) for width in widths if (width, run) not in done]


def _median(values: list) -> float | None:
    known = [value for value in values if value is not None]
    return round(statistics.median(known), 1) if known else None


def _latest(rows: list[dict]) -> list[dict]:
    """The last row per (step, width, run): a re-measured run replaces the earlier one."""
    return list({(row["step"], row["width"], row["run"]): row for row in rows}.values())


def summarise(rows: list[dict]) -> list[dict]:
    """Median per step x width (a None is left out), in STEPS then WIDTHS order."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in _latest(rows):
        groups.setdefault((row["step"], row["width"]), []).append(row)
    step_at = {step: i for i, step in enumerate(STEPS)}
    width_at = {width: i for i, width in enumerate(WIDTHS)}
    keys = sorted(groups, key=lambda k: (step_at.get(k[0], len(step_at)), width_at.get(k[1], len(width_at))))
    return [{"step": step, "width": width, "runs": len(groups[(step, width)]),
             **{field: _median([row.get(field) for row in groups[(step, width)]]) for field in FIELDS}}
            for step, width in keys]


def _cell(summary: list[dict], step: str, field: str) -> str:
    found = {row["width"]: row[field] for row in summary if row["step"] == step}
    return " / ".join("—" if found.get(width) is None else f"{found[width]:.0f}" for width in WIDTHS)


def render_markdown(summary: list[dict]) -> str:
    """The spec's baseline table: one row per step, phone / desktop in each cell."""
    lines = ["| Step | Time to content ms | Idle ms | Req | API bytes |", "|---|---|---|---|---|"]
    for step in (s for s in STEPS if any(row["step"] == s for row in summary)):
        lines.append(f"| {step} | " + " | ".join(_cell(summary, step, field) for field in FIELDS) + " |")
    return "\n".join(lines) + "\n"


def progress(done: int, total: int) -> str:
    return f"{100 * done // total if total else 100}%"
