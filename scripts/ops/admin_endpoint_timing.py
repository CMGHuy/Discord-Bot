"""Read-only timing of the admin's profiled endpoints (v205 V205-1; v250 adds --set analytics|all and the view column).

Runs INSIDE the admin container, against the app in-process through Flask's
test client, so the number is the server's own work with no network or
gunicorn queueing in it:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin \
        python - --month 2026-11 --date 2026-11-03 --runs 2" < scripts/ops/admin_endpoint_timing.py

(once deployed: ``docker compose exec -T admin python scripts/ops/admin_endpoint_timing.py``).

GET requests only, authenticated with HTTP Basic from the container's own
ADMIN_USERNAME/ADMIN_PASSWORD; neither is ever printed. Importing
swingbot.admin.app starts no thread (the SSE listener starts on the first
subscriber), and a GET does exactly what a browser's page load does.

The db columns come from the ``Server-Timing`` header v205 adds (V205-3):
``total;dur=<ms>, db;dur=<ms>;desc="<n> statements"``. Before that ships
they print ``-``. The ``view`` column is v250's prebuilt-view state and
prints ``-`` until the server emits ``view;desc=<state>``.
"""
from __future__ import annotations

import argparse
import base64
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
_HEADER = "| Endpoint | Path | Run | Status | ms | Bytes | db ms | Statements | view |"
_RULE = "|---|---|---|---|---|---|---|---|---|"
_SUMMARY_HEADER = "| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |"
_SUMMARY_RULE = "|---|---|---|---|---|---|---|"
SETS = ("pinned", "analytics", "all")


def endpoints(month: str, day: str) -> dict[str, str]:
    """Endpoint name -> path. These names are the ones every v205 task uses."""
    return {
        "dashboard": "/api/v1/dashboard",
        "dashboard_today": "/api/v1/dashboard?mode=today",
        "trades": "/api/v1/trades",
        "trades_open": "/api/v1/trades?status=open",
        "live": "/api/v1/live",
        "calendar_month": f"/api/v1/calendar/pnl?month={month}",
        "calendar_day": f"/api/v1/calendar/pnl/day?date={day}",
        "calendar_sparklines": f"/api/v1/calendar/pnl/day/sparklines?date={day}",
    }


def analytics_endpoints() -> dict[str, str]:
    """v250: the routes spec v250 § Why names, plus the Dashboard. Names match
    tests/admin_perf/analytics_endpoints.ANALYTICS_ENDPOINTS."""
    dims = {f"analytics_by_dimension_{d}": f"/api/v1/analytics/by-dimension?dim={d}"
            for d in ("strategy", "horizon", "direction", "dow")}
    return {
        "analytics_performance": "/api/v1/analytics/performance",
        "analytics_equity_curve": "/api/v1/analytics/equity-curve",
        **dims,
        "analytics_heat_grid": "/api/v1/analytics/heat-grid",
        "analytics_strategies": "/api/v1/analytics/strategies",
        "analytics_calibration": "/api/v1/analytics/calibration",
        "analytics_exit_quality": "/api/v1/analytics/exit-quality",
        "analytics_partials": "/api/v1/analytics/partials",
        "analytics_override_fidelity": "/api/v1/analytics/override-fidelity",
        "analytics_variance_band": "/api/v1/analytics/variance-band",
        "cancel_precision": "/api/v1/cancel-precision",
        "equity_candles_mtm": "/api/v1/equity/candles?tf=1D&basis=mtm",
        "dashboard": "/api/v1/dashboard",
    }


def endpoint_set(name: str, month: str, day: str) -> dict[str, str]:
    """``pinned`` = the eight v205 paths, ``analytics`` = v250's, ``all`` = both."""
    sets = {"pinned": lambda: endpoints(month, day), "analytics": analytics_endpoints,
            "all": lambda: {**endpoints(month, day), **analytics_endpoints()}}
    return sets[name]()


def _metric(params: list[str]) -> dict:
    """``dur=<float>`` and ``desc="<n> statements"`` of one header entry."""
    entry: dict = {}
    for param in params:
        key, _, value = param.partition("=")
        try:
            if key == "dur":
                entry["dur"] = float(value)
            elif key == "desc":
                entry["statements"] = int(value.strip('"').split(" ")[0])
        except ValueError:
            continue
    return entry


_DUR_METRICS = ("total", "db", "app")
_SNAP_STATES = ("hit", "miss", "off")
_STATE_METRICS = ("snap", "view")      # v218 snapshot state, v250 prebuilt-view state


def _snap_desc(params: list[str]) -> str | None:
    """The ``desc`` of a ``snap``/``view`` entry when it is one of the three states."""
    for param in params:
        key, _, value = param.partition("=")
        if key == "desc" and value.strip('"') in _SNAP_STATES:
            return value.strip('"')
    return None


def parse_server_timing(header: str | None) -> dict[str, dict]:
    """``total``/``db``/``app`` durations (``db`` with its statements) and the
    ``snap`` (v218) and ``view`` (v250) states; foreign entries (Cloudflare's
    ``cfExtPri``) and anything unreadable are left out, so an older server simply
    lacks the new keys."""
    parsed: dict[str, dict] = {}
    for part in (header or "").split(","):
        bits = [bit.strip() for bit in part.split(";")]
        if bits[0] in _DUR_METRICS:
            entry = _metric(bits[1:])
            if "dur" in entry:
                parsed[bits[0]] = entry
        elif bits[0] in _STATE_METRICS and (state := _snap_desc(bits[1:])) is not None:
            parsed[bits[0]] = {"desc": state}
    return parsed


def time_endpoints(client, headers: dict, paths: dict[str, str], *, runs: int = 2) -> list[dict]:
    """Every path ``runs`` times, in order: wall ms, status, bytes, db ms, statements."""
    rows = []
    for run in range(1, runs + 1):
        for name, path in paths.items():
            started = time.perf_counter()
            response = client.get(path, headers=headers)
            elapsed_ms = (time.perf_counter() - started) * 1000
            timing = parse_server_timing(response.headers.get("Server-Timing"))
            db = timing.get("db", {})
            rows.append({"name": name, "path": path, "run": run,
                         "status": response.status_code, "ms": round(elapsed_ms, 1),
                         "bytes": len(response.get_data()),
                         "db_ms": db.get("dur"), "statements": db.get("statements"),
                         "app_ms": timing.get("app", {}).get("dur"),
                         "snap": timing.get("snap", {}).get("desc"),
                         "view": timing.get("view", {}).get("desc")})
    return rows


def _cell(value) -> str:
    return "-" if value is None else str(value)


def format_table(rows: list[dict]) -> str:
    lines = [_HEADER, _RULE]
    for r in rows:
        lines.append(f"| {r['name']} | `{r['path']}` | {r['run']} | {r['status']} | {r['ms']} "
                     f"| {r['bytes']} | {_cell(r['db_ms'])} | {_cell(r['statements'])} | {_cell(r.get('view'))} |")
    return "\n".join(lines) + "\n"


def _median(values) -> float | None:
    present = [v for v in values if v is not None]
    return round(statistics.median(present), 1) if present else None


def summarise(rows: list[dict]) -> list[dict]:
    """One row per endpoint, in first-seen order: medians over its runs."""
    by_name: dict[str, list[dict]] = {}
    for row in rows:
        by_name.setdefault(row["name"], []).append(row)
    return [{"name": name, "runs": len(runs), "median_ms": _median(r["ms"] for r in runs),
             "median_app_ms": _median(r["app_ms"] for r in runs),
             "statements": _median(r["statements"] for r in runs),
             "bytes": runs[-1]["bytes"], "view": runs[-1].get("view")}
            for name, runs in by_name.items()]


def format_summary(rows: list[dict]) -> str:
    lines = [_SUMMARY_HEADER, _SUMMARY_RULE]
    for s in summarise(rows):
        statements = _cell(None if s["statements"] is None else int(s["statements"]))
        lines.append(f"| {s['name']} | {s['runs']} | {_cell(s['median_ms'])} | {_cell(s['median_app_ms'])} "
                     f"| {statements} | {s['bytes']} | {_cell(s['view'])} |")
    return "\n".join(lines) + "\n"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    berlin = _now().astimezone(BERLIN)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--month", default=berlin.strftime("%Y-%m"), help="YYYY-MM (default: Berlin month)")
    parser.add_argument("--date", default=berlin.date().isoformat(), help="YYYY-MM-DD (default: Berlin date)")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--set", choices=SETS, default="pinned", dest="endpoint_set")
    return parser.parse_args(argv)


def _ensure_repo_on_path() -> None:
    """``python scripts/ops/x.py`` puts scripts/ops on sys.path, not the repo root.

    Under ``python -`` (stdin, as in the admin container) ``__file__`` is "<stdin>", not a
    file: there is no checkout to add, and the app root is already importable.
    """
    here = globals().get("__file__")
    if here and Path(here).is_file():
        root = str(Path(here).resolve().parents[2])
        if root not in sys.path:
            sys.path.insert(0, root)


def _client():
    _ensure_repo_on_path()
    from swingbot.admin.app import app
    return app.test_client()


def _auth_headers(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    username, password = os.environ.get("ADMIN_USERNAME"), os.environ.get("ADMIN_PASSWORD")
    if not username or not password:
        print("ADMIN_USERNAME/ADMIN_PASSWORD are not set in this environment", file=sys.stderr)
        return 2
    paths = endpoint_set(args.endpoint_set, args.month, args.date)
    rows = time_endpoints(_client(), _auth_headers(username, password), paths, runs=args.runs)
    print(format_table(rows))     # print's own newline is the blank line before the summary
    print(format_summary(rows), end="")
    return 0 if all(r["status"] == 200 for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
