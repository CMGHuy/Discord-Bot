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
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
from admin_browser_probe import LoginFailed, default_env_path, load_credentials  # noqa: E402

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


ROUTES = {"trades": "/trades", "back-to-dashboard": "/dashboard", "risk": "/risk",
          "analytics-overview": "/insights/analytics", "dashboard-idle-60s": "/dashboard"}
CONTENT = "main.workspace sb-async .content"
SEEN = "data-v249-seen"  # set on the old page's content before a step navigates
FRESH = f"{CONTENT}:not([{SEEN}])"
CONTENT_TIMEOUT_MS = 60_000
# Of the nine Analytics tabs only Cancels renders sb-async, so the others are ready when an
# element that exists only once the tab's data has arrived is visible. The elements are tag
# scoped (a tab switch builds them anew), so they need no SEEN mark. A panel or a bare tab
# is not enough: both mount before the data, and the waterfall always draws its total bar.
_OVERVIEW = "sb-overview-tab:has(sb-histogram li) sb-time-series .plot"
READY = {
    "analytics-overview": _OVERVIEW,
    "analytics-return-overview": _OVERVIEW,
    "analytics-attribution": "sb-attribution-tab:has(sb-waterfall rect.bar:not([data-tone=total])) "
                             "sb-heat-grid tbody tr",
    "analytics-execution": "sb-execution-tab:has(sb-share-bar .seg) sb-override-fidelity-panel :is(dl.tiles, .empty)",
    "analytics-edge": "sb-edge-tab:has(sb-line-chart path.series) sb-histogram li",
    "analytics-pipeline": "sb-pipeline-tab sb-histogram li",
    "analytics-tuning": "sb-tuning-tab sb-panel .panel",      # a form: usable as soon as it is drawn
    "analytics-partials": "sb-partials-tab :is(.kpis, sb-empty-state .empty)",
    "analytics-benchmark": "sb-benchmark-tab section.today",
}
QUIET_S = 1.5
QUIET_CAP_S = 60.0
IDLE_WINDOW_S = 60


class _Calls:
    """GET /api/v1 calls the page starts, timed from the step's mark."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.t0 = clock()
        self.calls: dict[int, dict] = {}

    def mark(self) -> None:
        self.t0, self.calls = self._clock(), {}

    def now_ms(self) -> float:
        return round((self._clock() - self.t0) * 1000, 1)

    def on_request(self, request) -> None:
        if request.method == "GET" and is_api_request(request.url):
            self.calls[id(request)] = {"end_ms": None, "bytes": 0}

    def on_finished(self, request) -> None:
        call = self.calls.get(id(request))
        if call is None:
            return
        call["end_ms"] = self.now_ms()
        try:
            call["bytes"] = int(request.sizes()["responseBodySize"])
        except Exception:  # noqa: BLE001 -- a closed page loses the size, never the call
            call["bytes"] = 0

    def on_failed(self, request) -> None:
        call = self.calls.get(id(request))
        if call is not None:
            call["end_ms"] = self.now_ms()

    def in_flight(self) -> int:
        return sum(1 for call in self.calls.values() if call["end_ms"] is None)

    def facts(self) -> dict:
        ends = [call["end_ms"] for call in self.calls.values() if call["end_ms"] is not None]
        return {"idle_ms": max(ends) if ends else 0.0, "requests": len(self.calls),
                "api_bytes": sum(call["bytes"] for call in self.calls.values())}


# ---------------------------------------------------------------- browser side

def _wait_quiet(page, calls: _Calls) -> bool:
    """Wait for QUIET_S without a call in flight; False if the cap leaves one still loading."""
    quiet_since, deadline = None, time.monotonic() + QUIET_CAP_S
    while time.monotonic() < deadline:
        page.wait_for_timeout(100)
        if calls.in_flight():
            quiet_since = None
        elif quiet_since is None:
            quiet_since = time.monotonic()
        elif time.monotonic() - quiet_since >= QUIET_S:
            return True
    return not calls.in_flight()


def _act(page, base: str, step: str) -> str | None:
    """Start the step; returns the URL to wait away from, or None when there is no URL
    change to wait for (the cold load, or a step already on its route).

    pushState changes the URL before the router swaps the view, so the content already
    on screen is marked first and only unmarked content counts as the step's own."""
    if step == "cold-dashboard":
        page.goto(f"{base}/dashboard", wait_until="commit")
        return None
    before = page.url
    if step in ROUTES and urlsplit(before).path == ROUTES[step]:
        return None                      # already there (idle step): nothing new will render
    page.evaluate("([s, a]) => document.querySelectorAll(s).forEach(e => e.setAttribute(a, ''))", [CONTENT, SEEN])
    if step in ROUTES:
        page.evaluate("p => { history.pushState({}, '', p); dispatchEvent(new PopStateEvent('popstate')); }",
                      ROUTES[step])
    else:
        page.get_by_role("tab", name=TAB_STEPS[step], exact=True).click()
    return before


def _time_to_content(page, calls: _Calls, before: str | None, ready: str = FRESH) -> float | None:
    try:
        if before is not None:
            page.wait_for_function("u => location.href !== u", arg=before, timeout=CONTENT_TIMEOUT_MS)
        page.locator(ready).first.wait_for(state="visible", timeout=CONTENT_TIMEOUT_MS)
    except Exception:  # noqa: BLE001 -- never rendered is recorded as None, never dropped
        return None
    return calls.now_ms()


def _measure(page, calls: _Calls, base: str, step: str) -> dict:
    calls.mark()
    ttc = _time_to_content(page, calls, _act(page, base, step), READY.get(step, FRESH))
    settled = _wait_quiet(page, calls)
    if step != "dashboard-idle-60s":
        return _load_row(ttc, settled, calls)
    calls.mark()                                      # the 60 s idle window starts once settled
    page.wait_for_timeout(IDLE_WINDOW_S * 1000)
    return {"ttc_ms": None, **calls.facts(), "idle_ms": IDLE_WINDOW_S * 1000}


def _load_row(ttc: float | None, settled: bool, calls: _Calls) -> dict:
    """A step that never rendered has no numbers: its counts would include whatever ran during
    the timeout. A step still loading at the quiet cap has no idle time."""
    if ttc is None:
        return dict.fromkeys(FIELDS)
    facts = calls.facts()
    if not settled:
        facts["idle_ms"] = None
    return {"ttc_ms": ttc, **facts}


def _guard_writes(context, aborted: list[int]) -> None:
    def handle(route) -> None:
        if route.request.method in ("GET", "HEAD"):
            route.continue_()
            return
        aborted[0] += 1
        route.abort()
    context.route("**/api/v1/**", handle)


def _login(browser, base: str, credentials: tuple[str, str]) -> dict:
    context = browser.new_context(service_workers="block")
    try:
        user, password = credentials
        try:
            response = context.request.post(f"{base}/api/v1/session", data={"username": user, "password": password})
        except Exception as exc:  # network/TLS: the type only, its text may echo the request
            raise LoginFailed(f"request error: {type(exc).__name__}") from None
        if response.status != 200:
            raise LoginFailed(f"HTTP {response.status}")
        return context.storage_state()
    finally:
        context.close()


def _run_once(browser, storage: dict, base: str, width: str, run: int, steps, aborted) -> list[dict]:
    w, h = WIDTHS[width]
    context = browser.new_context(viewport={"width": w, "height": h}, storage_state=storage,
                                  service_workers="block")
    try:
        _guard_writes(context, aborted)
        page, calls = context.new_page(), _Calls()
        page.on("request", calls.on_request)
        page.on("requestfinished", calls.on_finished)
        page.on("requestfailed", calls.on_failed)
        return [{"step": step, "width": width, "run": run, **_measure(page, calls, base, step)} for step in steps]
    finally:
        context.close()


def run_browser(args, credentials: tuple[str, str], rows_path: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright  # lazy: not a declared dependency
    except ImportError:
        raise LoginFailed("playwright is not installed") from None
    todo = pending_runs(done_runs(load_rows(rows_path), args.steps), args.widths, args.runs)
    total, base, aborted = len(args.widths) * args.runs, args.base_url.rstrip("/"), [0]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            storage = _login(browser, base, credentials)
            for i, (width, run) in enumerate(todo, start=1):
                append_rows(rows_path, _run_once(browser, storage, base, width, run, args.steps, aborted))
                print(f"timing: {progress(total - len(todo) + i, total)} {width} run {run} saved", flush=True)
        finally:
            browser.close()
    print(f"timing: non-GET requests aborted: {aborted[0]}")


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Admin data-layer timing (v249).")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--out", required=True, type=Path, help="directory for runs.jsonl and summary.md")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--widths", type=widths_arg, default=tuple(WIDTHS))
    parser.add_argument("--steps", type=select_steps, default=STEPS)
    parser.add_argument("--allow-any-hour", action="store_true", help="skip the production off-hours guard")
    return parser.parse_args(argv)


def main(argv=None, *, runner=None, env_path=None, now=None) -> int:
    args = parse_args(argv)
    if is_production(args.base_url) and not args.allow_any_hour \
            and not off_hours(now or datetime.now(timezone.utc)):
        print("timing: production runs only 23:15-07:00 UTC on a weekday", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    rows_path = args.out / ROWS_FILE
    try:
        (runner or run_browser)(args, load_credentials(env_path or default_env_path()), rows_path)
    except LoginFailed as exc:
        print(f"timing: login failed: {exc}; nothing measured", file=sys.stderr)
        return 2
    table = render_markdown(summarise(load_rows(rows_path)))
    (args.out / SUMMARY_FILE).write_text(table, encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
