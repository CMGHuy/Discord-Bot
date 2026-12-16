# v272 — Security hardening, part 2b: measured request-budget defaults

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Task V272-7, split out of part 2 (`2026-12-11-v272-security-hardening_2-headers-budget.md`)
at write time because that file reached the 1500-line cap. Spec A5: "Values come
from a plan task that measures the SPA's real polling per screen and sets the
budget at a multiple of it." This task measures, records the numbers in
`docs/security/request-budget.md`, and makes the shipped defaults equal what was
measured, with a test that keeps them equal. All work happens in the plan
worktree `.claude/worktrees/v272-security-hardening`.

# Phase A5 — Request budget (continued)

### Task V272-7: The SPA polling measurement tool

**Model:** sonnet — pure counting functions plus a Playwright loop modelled on `admin_browser_probe.py`.

(Split at write time for the 20 KB task cap: the measured run and the shipped default are V272-7b, directly below.)

**Files:**
- Create: `scripts/dev/measure_spa_polling.py`
- Create: `tests/scripts/test_measure_spa_polling.py` (tooling suite)

**Interfaces:**
- Consumes: `scripts/ops/admin_browser_probe.py::ROUTES` (the 12 screens the v206 probe walks, `"calendar/{date}"` among them) and `::default_env_path() -> Path`; python-dotenv's `dotenv_values`.
- Produces: `measure_spa_polling.per_minute(events: list[dict]) -> dict[str, int]` (per screen, the peak number of `/api/v1` responses in any 60 s window; `[]` → `{}`); `measure_spa_polling.recommend(per_screen: Mapping[str, int], factor: int = 3) -> int` (`max(120, ceil(factor × peak / 50) × 50)`; empty → `ValueError`); `render_markdown(per_screen, budget, meta) -> str` (carries the line `**Budget:** <B> requests per 60 s`); `parse_budget_line(text: str) -> tuple[int, int] | None`; `screens() -> list[str]` (`ROUTES` + `"sprint"`); `slug(screen) -> str`; `LoginFailed`; `main(argv=None, *, runner=None, env_path=None) -> int` (0 ok, 1 login failed, 2 a 429 distorted the run). V272-7b runs it and adds the defaults-consistency test to this test file.

How the number is made (spec A5: the budget is "a multiple of" the real polling):
- **Event:** one `/api/v1` response the page received, with screen, seconds since that screen's load began, path and status. The `/api/v1/events` connect counts, because the budget counts it.
- **Screen:** each `ROUTES` entry is loaded fresh and left open for `--dwell` s (default 90), so the load burst and the steady polling both fall inside some 60 s window. The extra screen `sprint` clicks through every route `--sprint-dwell` s apart (default 3): the fastest honest navigation.
- **Per minute** is the highest count in any 60 s sliding window, the same window the budget uses. **Budget** = factor 3 × the busiest screen, rounded up to 50, never under 120. Factor 3 covers the partner's own tabs (about three at once) and the retry storm after a deploy.
- **Checkpointed** (a full run is about 20 minutes): each finished screen goes to `<out>/screens/<slug>.json` as it completes and a rerun skips it. A `%` line prints per screen.
- **Guard:** any 429 means the instance's own budget throttled the SPA. The script then exits 2 and writes no doc.

- [ ] **Step 1: Write the failing test**

Create `tests/scripts/test_measure_spa_polling.py`:

```python
"""V272-7: measuring the SPA's /api/v1 rate and the budget it implies."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import measure_spa_polling as mp  # noqa: E402


def _events(screen, times, status=200):
    return [{"screen": screen, "at_s": t, "path": "/api/v1/x", "status": status} for t in times]


def test_per_minute_is_the_peak_in_any_60_s_window():
    events = _events("dashboard", [0, 10, 20, 59.9]) + _events("trades", [0, 30, 61])
    assert mp.per_minute(events) == {"dashboard": 4, "trades": 2}


def test_per_minute_of_nothing_is_empty():
    assert mp.per_minute([]) == {}


def test_recommend_is_factor_times_the_peak_rounded_up_to_50():
    assert mp.recommend({"dashboard": 40, "sprint": 90}) == 300  # 3 * 90 = 270 -> 300
    assert mp.recommend({"dashboard": 40}, factor=5) == 200
    assert mp.recommend({"dashboard": 100}) == 300  # exact multiples stay


def test_recommend_never_goes_under_the_floor():
    assert mp.recommend({"dashboard": 1}) == mp.MIN_BUDGET == 120


def test_recommend_refuses_an_empty_measurement():
    with pytest.raises(ValueError):
        mp.recommend({})


def test_the_doc_line_round_trips():
    meta = {"date": "2026-12-16", "base": "http://localhost:1234", "dwell_s": 90.0,
            "sprint_dwell_s": 3.0, "factor": 3}
    text = mp.render_markdown({"dashboard": 40, "sprint": 90}, 300, meta)
    assert mp.parse_budget_line(text) == (300, 60)
    assert "| `sprint` | 90 |" in text
    assert mp.parse_budget_line("no budget here") is None


def test_screens_are_the_probe_routes_plus_the_sprint_and_slugs_are_file_safe():
    screens = mp.screens()
    assert screens[-1] == mp.SPRINT and len(screens) == len(mp.probe.ROUTES) + 1
    assert mp.slug("calendar/{date}") == "calendar_date_"
    assert len({mp.slug(s) for s in screens}) == len(screens)


def _env(tmp_path):
    path = tmp_path / ".env"
    path.write_text("ADMIN_USERNAME=admin\nADMIN_PASSWORD=pw\n", encoding="utf-8")
    return path


def _runner(status=200, stop_after=None):
    def run(args, credentials, todo):
        assert credentials == ("admin", "pw")
        for n, screen in enumerate(todo):
            if stop_after is not None and n == stop_after:
                raise RuntimeError("browser died")
            yield {"screen": screen, "events": _events(screen, [float(i) for i in range(10)], status)}
    return run


def _argv(tmp_path, doc):
    return ["--out", str(tmp_path / "run"), "--doc", str(doc), "--dwell", "1"]


def test_main_measures_every_screen_and_writes_the_doc(tmp_path, capsys):
    doc = tmp_path / "budget.md"
    assert mp.main(_argv(tmp_path, doc), runner=_runner(), env_path=_env(tmp_path)) == 0
    assert mp.parse_budget_line(doc.read_text(encoding="utf-8")) == (120, 60)  # 3 * 10 -> floor
    assert len(list((tmp_path / "run" / "screens").glob("*.json"))) == len(mp.screens())
    assert (tmp_path / "run" / "polling.json").is_file()
    assert "recommended budget: 120 requests per 60 s" in capsys.readouterr().out


def test_a_crash_keeps_finished_screens_and_a_rerun_skips_them(tmp_path):
    doc, env = tmp_path / "budget.md", _env(tmp_path)
    with pytest.raises(RuntimeError):
        mp.main(_argv(tmp_path, doc), runner=_runner(stop_after=2), env_path=env)
    assert len(list((tmp_path / "run" / "screens").glob("*.json"))) == 2
    seen = []

    def rest(args, credentials, todo):
        seen.extend(todo)
        yield from _runner()(args, credentials, todo)
    assert mp.main(_argv(tmp_path, doc), runner=rest, env_path=env) == 0
    assert seen == mp.screens()[2:]


def test_a_finished_run_measures_nothing_again(tmp_path):
    doc, env = tmp_path / "budget.md", _env(tmp_path)
    mp.main(_argv(tmp_path, doc), runner=_runner(), env_path=env)

    def must_not_run(args, credentials, todo):
        raise AssertionError(f"re-measured {todo}")
    assert mp.main(_argv(tmp_path, doc), runner=must_not_run, env_path=env) == 0


def test_a_throttled_run_exits_2_and_writes_no_doc(tmp_path):
    doc = tmp_path / "budget.md"
    assert mp.main(_argv(tmp_path, doc), runner=_runner(status=429), env_path=_env(tmp_path)) == 2
    assert not doc.exists()


def test_a_login_failure_exits_1(tmp_path):
    def refused(args, credentials, todo):
        raise mp.LoginFailed("HTTP 401")
        yield  # pragma: no cover -- a generator, like the real runner
    assert mp.main(_argv(tmp_path, tmp_path / "d.md"), runner=refused, env_path=_env(tmp_path)) == 1


def test_missing_credentials_exit_1_without_running(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ADMIN_USERNAME=admin\n", encoding="utf-8")

    def must_not_run(args, credentials, todo):
        raise AssertionError("ran without credentials")
    assert mp.main(_argv(tmp_path, tmp_path / "d.md"), runner=must_not_run, env_path=env) == 1
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scripts/test_measure_spa_polling.py`
Expected: collection error, `ModuleNotFoundError: No module named 'measure_spa_polling'`.

- [ ] **Step 3: Write the script**

Create `scripts/dev/measure_spa_polling.py`:

```python
"""Measure the admin SPA's real /api/v1 request rate per screen (v272 A5).

    python scripts/dev/measure_spa_polling.py --out .superpowers/v272-polling \
        [--base http://localhost:1234] [--dwell 90] [--sprint-dwell 3] [--factor 3] \
        [--doc docs/security/request-budget.md]

Signs in with .env's ADMIN_USERNAME / ADMIN_PASSWORD (read here, never
printed), loads each screen the v206 probe walks (admin_browser_probe.ROUTES)
fresh, stays --dwell seconds and records every /api/v1 response the page gets,
the event-stream connect included. A last "sprint" screen clicks through every
route --sprint-dwell seconds apart. A screen's rate is its peak count in any
60 s window; the budget is --factor times the busiest, rounded up to a
multiple of 50, never under 120. Writes <out>/polling.json and the doc.

Each finished screen is saved to <out>/screens/<slug>.json as it completes; a
rerun skips the screens already there (a full run is about 20 minutes). Exit 2,
and no doc, when any response was a 429: the instance's own budget throttled
the SPA (run it with ADMIN_REQUEST_BUDGET_ENABLED=false).

A Part A tool: it signs in with the password alone, before v272 Part C adds a
second factor. Playwright is imported lazily (not a declared dependency).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import admin_browser_probe as probe  # noqa: E402  (ROUTES, default_env_path)

API_PREFIX = "/api/v1"
WINDOW_S = 60.0
FACTOR = 3
MIN_BUDGET = 120
ROUND_TO = 50
SPRINT = "sprint"
VIEWPORT = {"width": 1440, "height": 900}
DEFAULT_DOC = ROOT / "docs" / "security" / "request-budget.md"
_BUDGET_LINE = re.compile(r"^\*\*Budget:\*\* (\d+) requests per (\d+) s\b", re.M)


class LoginFailed(Exception):
    """No session: carries a reason, never a credential."""


def _peak(stamps: list[float], window_s: float = WINDOW_S) -> int:
    ordered, best, start = sorted(stamps), 0, 0
    for end, at in enumerate(ordered):
        while at - ordered[start] >= window_s:
            start += 1
        best = max(best, end - start + 1)
    return best


def per_minute(events: list[dict]) -> dict[str, int]:
    """Per screen, the most /api/v1 responses inside any 60 s window."""
    by_screen: dict[str, list[float]] = {}
    for event in events:
        by_screen.setdefault(event["screen"], []).append(float(event["at_s"]))
    return {screen: _peak(stamps) for screen, stamps in sorted(by_screen.items())}


def recommend(per_screen: Mapping[str, int], factor: int = FACTOR) -> int:
    if not per_screen:
        raise ValueError("no screens measured")
    raw = factor * max(per_screen.values())
    return max(MIN_BUDGET, math.ceil(raw / ROUND_TO) * ROUND_TO)


def render_markdown(per_screen: Mapping[str, int], budget: int, meta: Mapping) -> str:
    lines = [
        "# Admin request budget (v272 A5)", "",
        "Measured by `scripts/dev/measure_spa_polling.py`. Spec A5 sets the budget at a",
        f"multiple of the SPA's real polling: factor {meta['factor']} times the busiest screen,",
        f"rounded up to a multiple of {ROUND_TO}, never under {MIN_BUDGET}.", "",
        f"**Budget:** {budget} requests per {int(WINDOW_S)} s", "",
        f"Run {meta['date']} against `{meta['base']}`, signed in as the admin, viewport",
        f"1440x900, {meta['dwell_s']} s per screen; `sprint` visits every screen",
        f"{meta['sprint_dwell_s']} s apart.", "",
        "| Screen | Peak /api/v1 responses in any 60 s |", "|---|---|",
    ]
    lines += [f"| `{screen}` | {count} |" for screen, count in per_screen.items()]
    lines += ["", "Re-measure after any change to the SPA's polling or live-push code, and change",
              "`ADMIN_REQUEST_BUDGET` in `swingbot/config.py` and `.env.example` with this file",
              "(`tests/scripts/test_measure_spa_polling.py` keeps the three equal).", ""]
    return "\n".join(lines)


def parse_budget_line(text: str) -> tuple[int, int] | None:
    match = _BUDGET_LINE.search(text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def screens() -> list[str]:
    return list(probe.ROUTES) + [SPRINT]


def slug(screen: str) -> str:
    return re.sub(r"[^A-Za-z0-9-]+", "_", screen)


def load_done(out: Path) -> dict[str, dict]:
    done = {}
    for path in sorted((out / "screens").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        done[record["screen"]] = record
    return done


def save_screen(out: Path, record: dict) -> None:
    folder = out / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{slug(record['screen'])}.json"
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record), encoding="utf-8")
    tmp.replace(target)


def load_credentials(env_path: Path) -> tuple[str, str]:
    """ADMIN_USERNAME / ADMIN_PASSWORD from .env. Never printed, logged or written."""
    from dotenv import dotenv_values
    env = dotenv_values(env_path) if Path(env_path).is_file() else {}
    user, password = env.get("ADMIN_USERNAME"), env.get("ADMIN_PASSWORD")
    if not user or not password:
        raise LoginFailed("ADMIN_USERNAME or ADMIN_PASSWORD missing from .env")
    return user, password


def _login(context, base: str, credentials: tuple[str, str]) -> None:
    user, password = credentials
    try:
        response = context.request.post(f"{base}/api/v1/session",
                                        data={"username": user, "password": password})
    except Exception as exc:  # noqa: BLE001 -- report the type only; its text may echo the request
        raise LoginFailed(f"request error: {type(exc).__name__}") from None
    if response.status != 200:
        raise LoginFailed(f"HTTP {response.status}")
    if not context.request.get(f"{base}/api/v1/session").json().get("authenticated"):
        raise LoginFailed("session cookie not kept -- run the instance with ADMIN_COOKIE_SECURE=false")


def _note(events: list[dict], screen: str, t0: float, response) -> None:
    path = urlsplit(response.url).path
    if path.startswith(API_PREFIX):
        events.append({"screen": screen, "at_s": round(time.monotonic() - t0, 3),
                       "path": path, "status": response.status})


def _measure(context, base: str, screen: str, args) -> dict:
    """One screen (or the sprint) in a fresh page; returns its record."""
    events: list[dict] = []
    page = context.new_page()
    t0 = time.monotonic()
    page.on("response", lambda response: _note(events, screen, t0, response))
    routes = list(probe.ROUTES) if screen == SPRINT else [screen]
    dwell = args.sprint_dwell if screen == SPRINT else args.dwell
    for route in routes:
        try:
            page.goto(f"{base}/{route.format(date=args.date)}", wait_until="load", timeout=90_000)
        except Exception as exc:  # noqa: BLE001 -- a slow page still counts its calls
            print(f"measure: {route} did not load ({type(exc).__name__})", file=sys.stderr)
        page.wait_for_timeout(int(dwell * 1000))
    page.close()
    return {"screen": screen, "events": events}


def run_browser(args, credentials: tuple[str, str], todo: list[str]) -> Iterator[dict]:
    try:
        from playwright.sync_api import sync_playwright  # lazy: not a declared dependency
    except ImportError:
        raise LoginFailed("playwright is not installed") from None
    base = args.base.rstrip("/")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport=VIEWPORT, service_workers="block")
            _login(context, base, credentials)
            for screen in todo:
                yield _measure(context, base, screen, args)
        finally:
            browser.close()


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Measure the admin SPA's /api/v1 rate (v272 A5).")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base", default="http://localhost:1234")
    parser.add_argument("--dwell", type=float, default=90.0)
    parser.add_argument("--sprint-dwell", type=float, default=3.0)
    parser.add_argument("--factor", type=int, default=FACTOR)
    parser.add_argument("--doc", type=Path, default=DEFAULT_DOC)
    parser.add_argument("--date", default=date.today().isoformat(), help="day for calendar/{date}")
    return parser.parse_args(argv)


def _report(args, done: Mapping[str, dict]) -> int:
    events = [event for record in done.values() for event in record["events"]]
    throttled = sum(1 for event in events if event.get("status") == 429)
    if throttled:
        print(f"measure: {throttled} response(s) were 429 -- the instance's own budget "
              "throttled the SPA; rerun it with ADMIN_REQUEST_BUDGET_ENABLED=false", file=sys.stderr)
        return 2
    per_screen = per_minute(events)
    budget = recommend(per_screen, args.factor)
    meta = {"date": args.date, "base": args.base, "dwell_s": args.dwell,
            "sprint_dwell_s": args.sprint_dwell, "factor": args.factor}
    (args.out / "polling.json").write_text(
        json.dumps({"per_screen": per_screen, "budget": budget, "meta": meta}, indent=2), encoding="utf-8")
    args.doc.parent.mkdir(parents=True, exist_ok=True)
    args.doc.write_text(render_markdown(per_screen, budget, meta), encoding="utf-8")
    for screen, count in per_screen.items():
        print(f"{screen}: {count}/min")
    print(f"recommended budget: {budget} requests per {int(WINDOW_S)} s")
    return 0


def main(argv=None, *, runner=None, env_path=None) -> int:
    args = parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    done = load_done(args.out)
    todo = [screen for screen in screens() if screen not in done]
    try:
        if todo:
            credentials = load_credentials(env_path or probe.default_env_path())
            for record in (runner or run_browser)(args, credentials, todo):
                save_screen(args.out, record)
                done[record["screen"]] = record
                print(f"measure: {record['screen']} ({100 * len(done) // len(screens())}%)")
    except LoginFailed as exc:
        print(f"measure: login failed ({exc})", file=sys.stderr)
        return 1
    return _report(args, done)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_measure_spa_polling.py`
Expected: all pass, `0 failed`.
Run: `python scripts/dev/complexity_gate.py`
Expected: passes (every function is A/B).

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/measure_spa_polling.py tests/scripts/test_measure_spa_polling.py
git commit -m "feat(dev): measure the SPA's /api/v1 rate per screen (V272-7)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-7b: Measure the SPA and ship the budget default

**Model:** sonnet — runs V272-7's tool on a local instance and copies one measured number into three places, guarded by a test.

(Split from V272-7 at write time for the 20 KB task cap; runs after V272-7 and V272-6, with V272-5's build.)

**Files:**
- Create: `docs/security/request-budget.md` (written by the script from the real run)
- Modify: `tests/scripts/test_measure_spa_polling.py` (one consistency test)
- Modify: `swingbot/config.py` (the `ADMIN_REQUEST_BUDGET` Field's `default`, added by V272-1)
- Modify: `.env.example` (the `ADMIN_REQUEST_BUDGET=` line, added by V272-1)
- Also modify `tests/admin_security/test_internal_fields.py` (created by V272-1): its literal pin `... .default) == 600`; not in the ledger row, but it pins the value this task changes

**Interfaces:**
- Consumes: V272-7's `measure_spa_polling.main` / `parse_budget_line`; V272-6's budget (switched off on the measuring instance); V272-5's build (`frontend/dist/frontend/browser`); `config.FIELDS` (`Field.key`, `Field.default: str`).
- Produces: `docs/security/request-budget.md` with the line `**Budget:** <B> requests per 60 s` and the per-screen table; the defaults `ADMIN_REQUEST_BUDGET = <B>` (measured), `ADMIN_REQUEST_BUDGET_WINDOW_S = 60` (unchanged); the test that keeps doc, Field and `.env.example` equal. V272-21 reads the doc at rollout.

- [ ] **Step 1: Write the failing consistency test**

Append to `tests/scripts/test_measure_spa_polling.py`:

```python
def test_the_shipped_defaults_are_the_measured_budget():
    """V272-7b: docs/security/request-budget.md, the Field default and
    .env.example agree. Re-measure and change all three together."""
    from swingbot import config

    doc = ROOT / "docs" / "security" / "request-budget.md"
    measured = mp.parse_budget_line(doc.read_text(encoding="utf-8"))
    assert measured is not None, "request-budget.md has no **Budget:** line"
    budget, window = measured
    fields = {f.key: f for f in config.FIELDS}
    assert int(fields["ADMIN_REQUEST_BUDGET"].default) == budget
    assert int(fields["ADMIN_REQUEST_BUDGET_WINDOW_S"].default) == window
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert f"ADMIN_REQUEST_BUDGET={budget}" in lines
    assert f"ADMIN_REQUEST_BUDGET_WINDOW_S={window}" in lines
```

(`.env.example` is checked out with CRLF on Windows; `splitlines()` keeps the test line-ending-proof.)

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/scripts/test_measure_spa_polling.py::test_the_shipped_defaults_are_the_measured_budget -v`
Expected: FAIL with `FileNotFoundError` (no `docs/security/request-budget.md` yet).

- [ ] **Step 3: Measure on a local instance**

1. Run `/replicate-prod-db` (the shared `swing-db` replica, port 56789) so every screen has production-shaped data to poll for.
2. Serve the current build: `cd frontend && npx ng build`, then `cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/`. A stale `static/app` would measure yesterday's polling.
3. Start the admin from the worktree in the background, with the budget off and the cookie insecure for plain-HTTP localhost: `ADMIN_REQUEST_BUDGET_ENABLED=false ADMIN_COOKIE_SECURE=false python admin_ui.py` (`run_in_background`; note its PID). It logs in through `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`, which stay unprinted. `load_dotenv(override=True)` means a key set in `.env` itself beats the shell. If that happens, the script says so (exit 2 for a 429, or login failure "session cookie not kept"): set the key in the local `.env` for the run and restore it afterwards.
4. Run in the background: `python scripts/dev/measure_spa_polling.py --out .superpowers/v272-polling --dwell 90`. Expected: one `measure: <screen> (N%)` line per screen, then one `<screen>: N/min` line each and `recommended budget: <B> requests per 60 s`. It writes `docs/security/request-budget.md`. If it stops part-way, run the same command again: finished screens are skipped.
5. Stop the admin process you started, by its PID.

If `<B>` is above 2000, stop and report the per-screen table to the controller: that would point to a polling bug on some screen, not a budget to ship.

- [ ] **Step 4: Ship the measured default**

With `<B>` the printed budget (the same number as the doc's `**Budget:**` line):
- `swingbot/config.py`: in the `ADMIN_REQUEST_BUDGET` Field, set `default="<B>"` and append ` Default measured in docs/security/request-budget.md.` to its `help`.
- `.env.example`: the line becomes `ADMIN_REQUEST_BUDGET=<B>`.
- `tests/admin_security/test_internal_fields.py`: the pin `config._cast(by_key["ADMIN_REQUEST_BUDGET"], by_key["ADMIN_REQUEST_BUDGET"].default) == 600` becomes `== <B>`.
- `ADMIN_REQUEST_BUDGET_WINDOW_S` stays `60` everywhere.

Read the doc once: it must name the date, the base URL (`http://localhost:1234`), the factor and every screen, and hold no credential or `.env` value.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_measure_spa_polling.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: `0 failed` each.

- [ ] **Step 6: Commit**

```bash
git add docs/security/request-budget.md swingbot/config.py .env.example tests/scripts/test_measure_spa_polling.py tests/admin_security/test_internal_fields.py
git commit -m "chore(admin): request budget default from the measured SPA polling (V272-7b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

