# v250 — Part 1: baseline goldens, production profile and read scope

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md)
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — Goal, Global Constraints, Parallelisation, the task ledger and the Handoff decisions live there and bind every task below.

Tasks: V250-1 (characterization goldens), V250-2 (before-profile and churn probe on production), V250-3 (read scope on every analytics route; by-dimension loads plans once).

Every task runs in the plan's worktree (`.claude/worktrees/<plan worktree>`), never the main tree; every command below is run from that worktree's root.

# Phase A — baseline and read scope

### Task V250-1: Characterization goldens for every route the plan touches

**Model:** sonnet — test-only fixture and golden recording over existing patterns (`test_golden_endpoints.py`), no production code.

**Files:**
- Create: `tests/admin_perf/analytics_endpoints.py`
- Create: `tests/admin_perf/test_analytics_goldens.py`
- Create: `tests/admin_perf/golden/<name>.json`, one per `ANALYTICS_ENDPOINTS` entry (17 files, written by the recorder, never by hand)

**Interfaces:**
- Consumes: `tests/admin_perf/golden_book.py` (`trades()`, `plans()`, `bars()`, `_trade`, `freeze`, `golden_path`, `mask`, `MASK`, `CALLERS`, `CLOCK_MODULES`), `tests/admin_perf/record_golden.write_golden`, conftest fixtures `golden_seed`, `logged_in`, `admin_app`; `tests/store_seed.seed_store`; `tests/helpers.make_ohlcv`; `tests/planning/test_plan_engine_model._plan`; `swingbot.core.planning.plan_engine.{PlanStatus, plan_to_dict, record_transition}`; `equity_samples_repo().upsert_many`; seams `swingbot.admin.api_v1.cancel_precision._bar_loader` / `.reset_memo()` and `swingbot.admin.api_v1.analytics._closed_book` (all verified on `main`).
- Produces (later tasks import these; names final):
  - `ANALYTICS_ENDPOINTS: dict[str, str]` — the 17 names below → URL with query.
  - `BAND_EDGE_POINTERS: dict[str, tuple[str, ...]]`, `CLOCK_POINTERS: dict[str, tuple[str, ...]]` — JSON-pointer patterns; a `*` segment matches every key of a dict or every index of a list.
  - `expand(payload, pattern: str) -> list[str]`, `masked(name: str, payload)`.
  - Fixtures `analytics_seed`, `analytics_clock`, `analytics_probe_clock`; other test modules pull them in with `from tests.admin_perf.analytics_endpoints import analytics_clock, analytics_seed  # noqa: F401`.

Why: spec § B7.11 — no golden exists for `/analytics/*`, cancel-precision, variance-band or the candles. They are recorded here from the **unchanged** tree, before V250-3 touches a route (index Handoff 2). `golden_seed` alone cannot reach variance-band's `MIN_DAYS = 100`, so `_closed_book` is monkeypatched with a 130-trading-day book; cancel-precision gets twelve cancelled and four filled plans with deterministic bars, so both band routes really draw their bootstraps; two extra closed trades give `dim=strategy` three rows (V250-3's one-plan-load test needs N > 1).

- [ ] **Step 1: Sync the local replica**

Run `/replicate-prod-db` (the goldens seed through the stores against the shared `swing-db` container, port 56789; `.env` credentials are read in-script, never printed).

- [ ] **Step 2: Write the helper module**

Create `tests/admin_perf/analytics_endpoints.py`:

```python
"""v250 V250-1: the routes v250 touches, the book their goldens are recorded from, and masks.

Recorded ONCE from the unchanged tree (ADMIN_PERF_RECORD=1). Every later v250 task keeps
these bodies byte-identical except BAND_EDGE_POINTERS (resampled band edges, spec § B6
Resampling) and CLOCK_POINTERS (wall-clock fields a stored view replaces with its build
time, spec § B1). A pointer segment `*` matches every key of a dict or index of a list.
A failing golden means the code is fixed, never the golden."""
from __future__ import annotations

import datetime as _dt
import importlib
import sys
from decimal import Decimal

import pytest

from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict, record_transition
from tests.admin_perf import golden_book as gb
from tests.helpers import make_ohlcv
from tests.planning.test_plan_engine_model import _plan as _model_plan
from tests.store_seed import seed_store

ANALYTICS_ENDPOINTS: dict[str, str] = {
    "analytics_performance": "/api/v1/analytics/performance",
    # The SPA's 30d preset on FROZEN_NOW (frontend analytics.store.ts presetRange: today - 29 days).
    "analytics_performance_30d": "/api/v1/analytics/performance?from=2026-10-06&to=2026-11-04",
    "analytics_equity_curve": "/api/v1/analytics/equity-curve",
    "analytics_by_dimension_strategy": "/api/v1/analytics/by-dimension?dim=strategy",
    "analytics_by_dimension_horizon": "/api/v1/analytics/by-dimension?dim=horizon",
    "analytics_by_dimension_direction": "/api/v1/analytics/by-dimension?dim=direction",
    "analytics_by_dimension_dow": "/api/v1/analytics/by-dimension?dim=dow",
    "analytics_heat_grid": "/api/v1/analytics/heat-grid",
    "analytics_strategies": "/api/v1/analytics/strategies",
    "analytics_calibration": "/api/v1/analytics/calibration",
    "analytics_exit_quality": "/api/v1/analytics/exit-quality",
    "analytics_partials": "/api/v1/analytics/partials",
    "analytics_override_fidelity": "/api/v1/analytics/override-fidelity",
    "analytics_variance_band": "/api/v1/analytics/variance-band",
    "cancel_precision": "/api/v1/cancel-precision",
    "equity_candles_mtm": "/api/v1/equity/candles?tf=1D&basis=mtm",
    "equity_candles_realized": "/api/v1/equity/candles?tf=1D&basis=realized",
}

_CI_FIELDS = ("precision_ci", "net_r_ci")
BAND_EDGE_POINTERS: dict[str, tuple[str, ...]] = {
    "analytics_variance_band": (
        "/horizons/*/run/p95_lo", "/horizons/*/run/p95_hi",
        "/horizons/*/drawdown/p95_lo", "/horizons/*/drawdown/p95_hi", "/expr/ci"),
    "cancel_precision": tuple(
        f"{block}/{field}" for block in ("/headline/*", "/baseline", "/cards/*", "/splits/*/*")
        for field in _CI_FIELDS),
}
CLOCK_POINTERS: dict[str, tuple[str, ...]] = {
    "cancel_precision": ("/generated_at",),
    "equity_candles_mtm": ("/as_of",),
    "equity_candles_realized": ("/as_of",),
}

#: golden_book's clock modules plus the routes only these goldens reach.
#: test_clock_modules_cover_every_clock_read names any module missing here.
ANALYTICS_CLOCK_MODULES: tuple[str, ...] = gb.CLOCK_MODULES + (
    "swingbot.admin.api_v1.analytics",
    "swingbot.admin.api_v1.cancel_precision",
    "swingbot.admin.api_v1.equity",
)
#: Imported lazily by the routes; loaded before freezing so the probe sees their clock reads.
LAZY_MODULES: tuple[str, ...] = (
    "swingbot.core.analytics.cancel_precision", "swingbot.core.analytics.cancel_rows",
    "swingbot.core.analytics.variance_band", "swingbot.core.analytics.override_fidelity",
    "swingbot.core.analytics.override_verdict", "swingbot.core.analytics.override_io",
    "swingbot.core.analytics.partials", "swingbot.core.analytics.exit_quality",
    "swingbot.core.analytics.runner_path", "swingbot.core.tracking.equity",
    "swingbot.core.tracking.equity_candles",
)


# --- masks -------------------------------------------------------------------

def _children(prefix: str, node, part: str) -> list[tuple[str, object]]:
    if isinstance(node, dict):
        keys = list(node) if part == "*" else [part] if part in node else []
        return [(f"{prefix}/{key}", node[key]) for key in keys]
    if isinstance(node, list):
        wanted = range(len(node)) if part == "*" else (
            [int(part)] if part.isdigit() and int(part) < len(node) else [])
        return [(f"{prefix}/{index}", node[index]) for index in wanted]
    return []


def expand(payload, pattern: str) -> list[str]:
    """The concrete pointers ``pattern`` names in ``payload``; [] when none exists."""
    found: list[tuple[str, object]] = [("", payload)]
    for part in pattern.split("/")[1:]:
        found = [child for prefix, node in found for child in _children(prefix, node, part)]
    return [pointer for pointer, _ in found]


def masked(name: str, payload):
    """``payload`` with every band-edge and clock pointer of ``name`` replaced by gb.MASK."""
    patterns = BAND_EDGE_POINTERS.get(name, ()) + CLOCK_POINTERS.get(name, ())
    return gb.mask(payload, [p for pattern in patterns for p in expand(payload, pattern)])


# --- the book ------------------------------------------------------------------

_R_CYCLE = (1.5, -1.0, -1.0, 2.0, -1.0, 0.5)
FLAT = (100.0, 100.5, 99.5, 100.0)
TRIGGER = (104.0, 106.0, 104.0, 105.0)
STOP_HIT = (100.0, 101.0, 94.0, 95.0)
TP_HIT = (105.0, 121.0, 105.0, 120.0)
CANCELLED_N = 12
FILLED_WEEKS = (0, 3, 6, 9)


def variance_book(days: int = 130) -> list[dict]:
    """One closed trade per weekday from Mon 2026-01-05 (130 days = 26 ISO weeks),
    the shape of tests/admin/test_api_v1_analytics_variance_band.py `_book`."""
    out, day = [], _dt.date(2026, 1, 5)
    while len(out) < days:
        if day.weekday() < 5:
            i, r = len(out), _R_CYCLE[len(out) % len(_R_CYCLE)]
            out.append({"id": f"vb-t{i}", "ticker": "AAPL", "direction": "bullish",
                        "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
                        "status": "win" if r > 0 else "loss",
                        "closed_at": f"{day.isoformat()}T15:00:00+00:00",
                        "plan_id": f"vb-p{i}", "shares": 10.0, "horizon_key": "4w", "ledger": "main"})
        day += _dt.timedelta(days=1)
    return out


def _uuid(kind: str, i: int) -> str:
    return f"{kind * 8}-{kind * 4}-4{kind * 3}-8{kind * 3}-{i:012d}"


def _monday(week: int) -> _dt.date:
    return _dt.date(2026, 8, 3) + _dt.timedelta(weeks=week)


def _stamp(day: _dt.date) -> str:
    return f"{day.isoformat()}T15:00:00+00:00"


def _base(plan_id: str, ticker: str, day: _dt.date, **extra):
    return _model_plan(plan_id=plan_id, ticker=ticker,
                       created_at=f"{(day - _dt.timedelta(days=1)).isoformat()}T08:00:00+00:00",
                       entry_type="stop_entry", trigger_price=105.0, stop_loss=95.0, tp1=120.0,
                       horizon_key="2w", **extra)


def _cancel_plan(i: int) -> dict:
    plan = _base(_uuid("c", i), f"CPC{i:02d}", _monday(i), stop_ceiling_pct=2.0)
    record_transition(plan, PlanStatus.CANCELLED, reason="invalidated" if i % 3 else "expired",
                      at=_stamp(_monday(i)))
    return plan_to_dict(plan)


def _filled_plan(week: int) -> dict:
    day = _monday(week)
    plan = _base(_uuid("f", week), f"CPF{week:02d}", day)
    record_transition(plan, PlanStatus.ACTIVE, at=_stamp(day))
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at=_stamp(day + _dt.timedelta(days=2)))
    return plan_to_dict(plan)


def cancel_plans() -> list[dict]:
    """Twelve cancelled plans, one per ISO week from 2026-08-03, and four filled ones."""
    return [_cancel_plan(i) for i in range(CANCELLED_N)] + [_filled_plan(w) for w in FILLED_WEEKS]


def _frame(week: int, outcome):
    start = (_monday(week) - _dt.timedelta(days=4)).isoformat()      # the Thursday before
    return make_ohlcv([FLAT, FLAT, FLAT, TRIGGER, outcome] + [FLAT] * 9, start=start)


def cancel_bars() -> dict:
    """Cancel i was right (stop hit after the trigger) unless i % 4 == 1 (TP hit)."""
    frames = {f"CPC{i:02d}": _frame(i, TP_HIT if i % 4 == 1 else STOP_HIT) for i in range(CANCELLED_N)}
    frames.update({f"CPF{w:02d}": _frame(w, TP_HIT if w % 2 else STOP_HIT) for w in FILLED_WEEKS})
    return frames


def extra_trades() -> list[dict]:
    """Two closed trades under other strategies, so dim=strategy has three rows."""
    fib = gb._trade("v250-t7-fib-win", "AAPL", status="win", entry=100.0, shares=10,
                    closed_at="2026-10-28T15:00:00+00:00", exit_price=106.0, pnl=60.0)
    rsi = gb._trade("v250-t8-rsi-loss", "SAP.DE", status="loss", entry=200.0, shares=5,
                    closed_at="2026-10-30T15:00:00+00:00", exit_price=192.0, pnl=-40.0)
    return [{**fib, "strategy": "Fibonacci", "source": "strategy"},
            {**rsi, "strategy": "RSI", "source": "strategy", "horizon_key": "2w"}]


def equity_rows() -> list[dict]:
    def row(at: str, value: int, source: str = "live") -> dict:
        return {"at": at, "realized_balance": Decimal(value), "unrealized_pnl": Decimal(0),
                "equity": Decimal(value), "open_n": 0, "skipped_n": 0, "source": source,
                "kind": "point",
                "backfill_run": "r1@bars-asof-2026-10-30" if source == "backfill" else None}
    return [row("2026-10-30T13:30:00+00:00", 9900, "backfill"),
            row("2026-10-30T20:00:00+00:00", 9920, "backfill"),
            row("2026-11-02T14:35:00+00:00", 9950), row("2026-11-02T20:55:00+00:00", 10010),
            row("2026-11-03T14:35:00+00:00", 10020), row("2026-11-03T20:55:00+00:00", 10080)]


# --- fixtures --------------------------------------------------------------------

@pytest.fixture
def analytics_seed(golden_seed, monkeypatch):
    """golden_seed plus the v250 extras; the band routes see their own books."""
    from swingbot.admin.api_v1 import analytics, cancel_precision
    from swingbot.core.db.repositories.equity_samples import equity_samples_repo
    seed_store("plans", gb.plans() + cancel_plans())
    seed_store("trades", gb.trades() + extra_trades())
    equity_samples_repo().upsert_many(equity_rows())
    frames = {**gb.bars(), **cancel_bars()}
    monkeypatch.setattr(cancel_precision, "_bar_loader", lambda ticker: frames.get(ticker))
    monkeypatch.setattr(analytics, "_closed_book", variance_book)
    cancel_precision.reset_memo()
    yield golden_seed
    cancel_precision.reset_memo()


def _load_lazy() -> None:
    for name in LAZY_MODULES:
        importlib.import_module(name)


@pytest.fixture
def analytics_clock(admin_app, monkeypatch):
    _load_lazy()
    gb.freeze(monkeypatch, [importlib.import_module(n) for n in ANALYTICS_CLOCK_MODULES])


@pytest.fixture
def analytics_probe_clock(admin_app, monkeypatch):
    _load_lazy()
    gb.freeze(monkeypatch, [m for n, m in list(sys.modules.items()) if n.startswith("swingbot.") and m])
    gb.CALLERS.clear()
```

- [ ] **Step 3: Write the tests**

Create `tests/admin_perf/test_analytics_goldens.py`:

```python
"""v250 V250-1: characterization goldens for every route v250 touches, recorded from
the unchanged tree. Later tasks pass these unchanged (band-edge and clock pointers masked)."""
import json
import os

import pytest

from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf import golden_book as gb
from tests.admin_perf import record_golden
from tests.admin_perf.analytics_endpoints import (  # noqa: F401
    analytics_clock, analytics_probe_clock, analytics_seed)

NAMES = list(ae.ANALYTICS_ENDPOINTS)


def _get(client, name):
    response = client.get(ae.ANALYTICS_ENDPOINTS[name])
    assert response.status_code == 200, (name, response.status_code, response.get_data()[:300])
    return response.get_json()


def test_expand_walks_dicts_and_lists_and_skips_what_is_missing():
    payload = {"h": [{"run": {"lo": 1}}, {"run": {"lo": 2}}], "x": {"a": {"ci": 1}, "b": {"ci": None}}}
    assert ae.expand(payload, "/h/*/run/lo") == ["/h/0/run/lo", "/h/1/run/lo"]
    assert ae.expand(payload, "/x/*/ci") == ["/x/a/ci", "/x/b/ci"]
    assert ae.expand(payload, "/h/1/run/lo") == ["/h/1/run/lo"]
    assert ae.expand(payload, "/x/a/missing") == [] and ae.expand(payload, "/h/5/run") == []


def test_masked_hides_band_edges_and_clock_fields_only():
    payload = {"generated_at": "t0", "baseline": {"precision": 0.5, "precision_ci": [0.1, 0.9],
                                                  "net_r_ci": None, "n": 4}}
    out = ae.masked("cancel_precision", payload)
    assert out == {"generated_at": gb.MASK, "baseline": {"precision": 0.5, "precision_ci": gb.MASK,
                                                         "net_r_ci": gb.MASK, "n": 4}}
    assert payload["generated_at"] == "t0"                     # the caller's payload is untouched
    assert ae.masked("analytics_heat_grid", payload) == payload


def test_every_masked_name_is_an_endpoint():
    assert set(ae.BAND_EDGE_POINTERS) | set(ae.CLOCK_POINTERS) <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_clock_modules_cover_every_clock_read(name, analytics_seed, analytics_probe_clock, logged_in):
    gb.CALLERS.clear()                                  # the login read the clock too
    _get(logged_in, name)
    readers = {caller for caller in gb.CALLERS if caller.startswith("swingbot.")}
    assert readers <= set(ae.ANALYTICS_CLOCK_MODULES), sorted(readers - set(ae.ANALYTICS_CLOCK_MODULES))


@pytest.mark.parametrize("name", NAMES)
def test_every_mask_pattern_names_a_field(name, analytics_seed, analytics_clock, logged_in):
    live = _get(logged_in, name)
    for pattern in ae.BAND_EDGE_POINTERS.get(name, ()) + ae.CLOCK_POINTERS.get(name, ()):
        assert ae.expand(live, pattern), (name, pattern)


def test_both_band_routes_really_draw_their_bootstraps(analytics_seed, analytics_clock, logged_in):
    band = _get(logged_in, "analytics_variance_band")
    assert band["status"] == "ok" and band["expr"]["ci"] is not None
    assert all(h["run"]["p95_lo"] is not None for h in band["horizons"])
    precision = _get(logged_in, "cancel_precision")
    assert precision["headline"]["all"]["n"] > 0
    assert precision["headline"]["all"]["precision_ci"] is not None
    assert precision["baseline"]["n"] > 0


def test_the_strategy_view_has_more_than_one_row(analytics_seed, analytics_clock, logged_in):
    rows = _get(logged_in, "analytics_by_dimension_strategy")["rows"]
    assert len(rows) >= 3, [r["key"] for r in rows]


@pytest.mark.parametrize("name", ["analytics_variance_band", "cancel_precision"])
def test_band_bodies_repeat_exactly(name, analytics_seed, analytics_clock, logged_in):
    from swingbot.admin.api_v1 import cancel_precision
    first = _get(logged_in, name)
    cancel_precision.reset_memo()
    assert _get(logged_in, name) == first


@pytest.mark.parametrize("name", NAMES)
def test_route_matches_its_characterization_golden(name, analytics_seed, analytics_clock, logged_in):
    live = _get(logged_in, name)
    if os.environ.get("ADMIN_PERF_RECORD") == "1":
        record_golden.write_golden(name, live)
    golden = json.loads(gb.golden_path(name).read_text(encoding="utf-8"))
    assert ae.masked(name, live) == ae.masked(name, golden)
```

- [ ] **Step 4: Run everything but the golden comparison**

Run: `python -m pytest tests/admin_perf/test_analytics_goldens.py -n 0 -q -k "not characterization_golden"`
Expected: PASS. If `test_clock_modules_cover_every_clock_read` names a module, add exactly that module to `ANALYTICS_CLOCK_MODULES` (never to `golden_book.CLOCK_MODULES`) and re-run. If a band or strategy assertion fails, fix the fixture book (frames, dates, reasons), never production code, until it holds. If a route answers 500 on the seeded book, stop and return `BLOCKED:` with the traceback: the characterization must come from unchanged code.

- [ ] **Step 5: Record the goldens once, from the unchanged tree**

Run: `ADMIN_PERF_RECORD=1 python -m pytest tests/admin_perf/test_analytics_goldens.py -n 0 -q -k characterization_golden`
Expected: PASS, and `git status --short tests/admin_perf/golden/` lists exactly 17 new files (`analytics_*.json`, `cancel_precision.json`, `equity_candles_*.json`) and **no modified file** (the eight frozen goldens are untouched; `write_golden` never overwrites).

- [ ] **Step 6: Re-run without the recorder, twice, plus the frozen goldens**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py` (twice)
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py`
Expected: PASS all three runs, `0 failed`, `0 xfailed`.

- [ ] **Step 7: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add tests/admin_perf/analytics_endpoints.py tests/admin_perf/test_analytics_goldens.py
git commit -m "test(v250): analytics characterization book, masks and golden tests (V250-1)"
git add tests/admin_perf/golden/analytics_*.json tests/admin_perf/golden/cancel_precision.json tests/admin_perf/golden/equity_candles_*.json
git commit -m "test(v250): record analytics characterization goldens from unchanged code (V250-1)"
```

### Task V250-2: Before-profile on production

**Model:** sonnet — a small read-only ops-script extension with pure-function tests, then a scripted production run through the SSH wrapper.

**Files:**
- Modify: `scripts/ops/admin_endpoint_timing.py`
- Modify: `tests/scripts/test_admin_endpoint_timing.py`
- Modify: `docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md` (new `## Results (Phase A)` section at the end, `### Before` table)

**Interfaces:**
- Consumes: `tests/admin_perf/analytics_endpoints.ANALYTICS_ENDPOINTS` (V250-1).
- Produces: `admin_endpoint_timing.analytics_endpoints() -> dict[str, str]` — `ANALYTICS_ENDPOINTS` minus `analytics_performance_30d` and `equity_candles_realized`, plus `dashboard`; `endpoint_set(name: str, month: str, day: str) -> dict[str, str]`; CLI `--set {pinned,analytics,all}` (default `pinned`, so `golden_book.ENDPOINTS` and every v205 caller are unchanged); each row and the table carry `view`, parsed from Server-Timing `view;desc=<hit|miss|off>` (`-` when absent; V250-15 emits it); `summarise(rows) -> list[dict]`, `format_summary(rows) -> str` (per-endpoint medians). The spec's `## Results (Phase A)` / `### Before` table, which V250-7 compares against.

Why: spec § A5 — a per-endpoint server-time profile on production, off-hours, before A1–A4 land; it closes v206's unbuilt "Plan 4: analytics outliers, profiling first" for the § Why endpoints. (SPLIT from the ledger's V250-2: the churn probe is V250-2b.)

- [ ] **Step 1: Write the failing timing tests**

Append to `tests/scripts/test_admin_endpoint_timing.py`:

```python
from tests.admin_perf.analytics_endpoints import ANALYTICS_ENDPOINTS  # noqa: E402


def test_analytics_set_is_the_characterization_routes_plus_the_dashboard():
    paths = timing.analytics_endpoints()
    expected = set(ANALYTICS_ENDPOINTS) - {"analytics_performance_30d", "equity_candles_realized"}
    assert set(paths) == expected | {"dashboard"}
    for name in expected:
        assert paths[name] == ANALYTICS_ENDPOINTS[name], name
    assert paths["dashboard"] == "/api/v1/dashboard"


def test_endpoint_sets():
    pinned = timing.endpoint_set("pinned", "2026-11", "2026-11-03")
    assert pinned == timing.endpoints("2026-11", "2026-11-03")
    assert timing.endpoint_set("analytics", "2026-11", "2026-11-03") == timing.analytics_endpoints()
    both = timing.endpoint_set("all", "2026-11", "2026-11-03")
    assert set(both) == set(pinned) | set(timing.analytics_endpoints()) and len(both) == 23


def test_parse_reads_the_view_state_and_drops_an_unknown_one():
    parsed = timing.parse_server_timing('total;dur=5.0, snap;desc=off, view;desc=hit')
    assert parsed["view"] == {"desc": "hit"} and parsed["snap"] == {"desc": "off"}
    assert "view" not in timing.parse_server_timing("view;desc=maybe")


def test_rows_and_table_carry_the_view_column():
    client = _Client(_Response(header='total;dur=5.0, view;desc=miss'))
    rows = timing.time_endpoints(client, {}, {"cancel_precision": "/api/v1/cancel-precision"}, runs=1)
    assert rows[0]["view"] == "miss"
    table = timing.format_table(rows)
    assert table.splitlines()[0].endswith("| view |")
    assert table.rstrip().endswith("| miss |")


def test_summary_takes_the_median_of_the_runs():
    rows = [{"name": "dashboard", "ms": ms, "app_ms": app, "statements": 9, "bytes": 100, "view": None}
            for ms, app in ((10.0, 8.0), (30.0, None), (20.0, 12.0))]
    [row] = timing.summarise(rows)
    assert (row["runs"], row["median_ms"], row["median_app_ms"], row["statements"]) == (3, 20.0, 10.0, 9)
    assert "| dashboard | 3 | 20.0 | 10.0 | 9 | 100 | - |" in timing.format_summary(rows)


def test_main_with_the_analytics_set_times_exactly_those_paths(monkeypatch, capsys):
    client = _Client(_Response())
    monkeypatch.setattr(timing, "_client", lambda: client)
    monkeypatch.setenv("ADMIN_USERNAME", "partner")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    assert timing.main(["--set", "analytics", "--runs", "1"]) == 0
    assert [c[0] for c in client.calls] == list(timing.analytics_endpoints().values())
    assert "median ms" in capsys.readouterr().out
```

Run: `python scripts/dev/testrun.py file tests/scripts/test_admin_endpoint_timing.py`
Expected: FAIL (`AttributeError: ... has no attribute 'analytics_endpoints'`).

- [ ] **Step 2: Extend the timing script**

In `scripts/ops/admin_endpoint_timing.py`: `import statistics` beside the other imports; widen the table constants; add the set functions after `endpoints`; table-drive the state entries; carry `view` in rows; add the summary; add `--set`. Exact changes:

```python
_HEADER = "| Endpoint | Path | Run | Status | ms | Bytes | db ms | Statements | view |"
_RULE = "|---|---|---|---|---|---|---|---|---|"
_SUMMARY_HEADER = "| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |"
_SUMMARY_RULE = "|---|---|---|---|---|---|---|"
SETS = ("pinned", "analytics", "all")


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
```

Replace `_SNAP_STATES` usage in `parse_server_timing` so `snap` and `view` share one branch:

```python
_STATE_METRICS = ("snap", "view")      # v218 snapshot state, v250 prebuilt-view state
```
and in `parse_server_timing` replace the `elif bits[0] == "snap" ...` branch with:
```python
        elif bits[0] in _STATE_METRICS and (state := _snap_desc(bits[1:])) is not None:
            parsed[bits[0]] = {"desc": state}
```
In `time_endpoints` add `"view": timing.get("view", {}).get("desc")` to the row dict. In `format_table` end the row f-string with `f"| {_cell(r['db_ms'])} | {_cell(r['statements'])} | {_cell(r.get('view'))} |"`. Add:

```python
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
```
In `_parse` add `parser.add_argument("--set", choices=SETS, default="pinned", dest="endpoint_set")`. In `main` time `endpoint_set(args.endpoint_set, args.month, args.date)` instead of `endpoints(...)`, and print `format_table(rows)`, a blank line, then `format_summary(rows)`. Update the module docstring's first line to "Read-only timing of the admin's profiled endpoints (v205 V205-1; v250 adds --set analytics|all and the view column)."

Run: `python scripts/dev/testrun.py file tests/scripts/test_admin_endpoint_timing.py`
Expected: PASS (the eight-call and `| - | - |` assertions of the old tests still hold).


- [ ] **Step 3: Commit the script**

```bash
git add scripts/ops/admin_endpoint_timing.py tests/scripts/test_admin_endpoint_timing.py
git commit -m "feat(v250): endpoint timing gains the analytics set, view column and medians (V250-2)"
```

- [ ] **Step 4: Take the before-profile on production, off-hours (read-only)**

Off-hours = US market closed (after 22:30 Berlin, or a weekend). Compute Berlin time from `date -u` (Git Bash has no timezone data). The output carries timings only:

```bash
mkdir -p logs/v250-profile
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --set all --runs 3" \
  < scripts/ops/admin_endpoint_timing.py > logs/v250-profile/before.md
tail -n 30 logs/v250-profile/before.md
```
Run it with the Bash tool's `timeout: 600000` (some routes take ~20 s × 3 runs). Expected: exit 0, every status 200, a summary table of 23 rows.


- [ ] **Step 5: Record the before table in the spec**

Append to the spec (the file under **Files**):

```markdown
## Results (Phase A)

### Before (V250-2, <YYYY-MM-DD HH:MM> Berlin, production, off-hours, in-process server time, median of 3)

<paste the summary table from logs/v250-profile/before.md: Endpoint | Runs | median ms | median app ms | median statements | Bytes | view>
```

- [ ] **Step 6: Commit the results**

```bash
git add docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md
git commit -m "docs(v250): Phase A before-profile on production (V250-2)"
```

### Task V250-2b: Churn probe on production

**Model:** sonnet — one read-only ops script with pure-function tests, then two scripted production snapshots through the SSH wrapper.

**Files:**
- Create: `scripts/ops/v250_churn_probe.py`
- Create: `tests/scripts/test_v250_churn_probe.py`
- Modify: `docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md` (`### Churn probe` under the `## Results (Phase A)` section V250-2 added)

**Interfaces:**
- Consumes: `PlanStore().records()`; `swingbot.core.db.engine.get_engine()`; `swingbot.core.marketdata.daily_delta.{basis_for, cache_file, meta_path}` (verified on `main`); the spec section from V250-2.
- Produces: `v250_churn_probe.churn_digest(rows: Iterable[dict], fields: tuple[str, ...] | None = None) -> str`; `filled_digests(records) -> dict[str, list[str]]`; `snapshot() -> dict`; `compare(a: dict, b: dict) -> dict[str, str]`; `format_verdicts(result) -> str`. Spec lines (exact, read by V250-11..V250-13): `filled-plans churn: yes|no`, `non-open trades churn: yes|no`, `bar writes move mtime_ns: yes|no`, `cancel-precision prebuilt: yes|no`.

Why: spec § B6 and § B7.8 make three fingerprint premises "measure first". Index Handoff 5 maps the verdicts: `filled-plans churn: no` → cancel-precision prebuilt (`CANCEL_PRECISION_PREBUILT = True` in V250-12), `yes` → Phase A only; `non-open trades churn: yes` → `BLOCKED:` to the partner; `bar writes move mtime_ns: no` → V250-13 adds `st_ctime_ns`. (SPLIT from the ledger's V250-2.)

- [ ] **Step 1: Write the failing churn-probe tests**

Create `tests/scripts/test_v250_churn_probe.py`:

```python
"""scripts/ops/v250_churn_probe.py: digests only, and the four verdicts (v250 V250-2)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import v250_churn_probe as probe  # noqa: E402


def _plan(pid, status="ACTIVE", stop=95.0, filled=True, **extra):
    history = [{"status": "ACTIVE", "at": "2026-11-02T15:00:00+00:00"}] if filled else []
    return {"plan_id": pid, "ticker": "AAPL", "status": status, "stop_loss": stop, "tp1": 120.0,
            "status_history": history, "quality_breakdown": [], **extra}


def _snap(open_d="o1", filled=None, trades=None, bars=None):
    return {"taken_at": "t", "open_plans": open_d, "filled": filled or {}, "trades": trades or {},
            "bars": bars or {}}


def test_digest_is_stable_projected_and_key_order_free():
    a = probe.churn_digest([{"x": 1, "y": 2}])
    assert a == probe.churn_digest([{"y": 2, "x": 1}]) and len(a) == 64
    assert probe.churn_digest([{"x": 1, "y": 2}], ("x",)) == probe.churn_digest([{"x": 1, "y": 9}], ("x",))
    assert probe.churn_digest([{"x": 1}]) != probe.churn_digest([{"x": 2}])


def test_filled_digests_cover_filled_plans_on_the_read_fields_only():
    out = probe.filled_digests([_plan("a"), _plan("b", filled=False, status="PENDING")])
    assert set(out) == {"a"} and out["a"][0] == "ACTIVE"
    moved = probe.filled_digests([_plan("a", quality_breakdown=["x"])])
    assert moved["a"] == out["a"]                                # an unread field is ignored
    assert probe.filled_digests([_plan("a", stop=96.0)])["a"] != out["a"]


def test_no_change_gives_no_churn():
    s = _snap(filled={"a": ["ACTIVE", "d"]}, trades={"t": ["win", "d"]})
    v = probe.compare(s, _snap(open_d="o2", filled={"a": ["ACTIVE", "d"]}, trades={"t": ["win", "d"]}))
    assert v["scan between snapshots"] == "yes"
    assert (v["filled-plans churn"], v["non-open trades churn"]) == ("no", "no")
    assert v["bar writes move mtime_ns"] == "unknown"


def test_a_same_status_change_is_churn_a_status_change_is_not():
    a = _snap(filled={"p": ["ACTIVE", "d1"], "q": ["ACTIVE", "d1"]})
    b = _snap(filled={"p": ["ACTIVE", "d2"], "q": ["CLOSED", "d3"]})
    assert probe.compare(a, b)["filled-plans churn"] == "yes"
    assert probe.compare(a, _snap(filled={"q": ["CLOSED", "d3"]}))["filled-plans churn"] == "no"


def test_a_newly_closed_trade_is_not_churn_a_rewritten_one_is():
    a = _snap(trades={"t1": ["win", "d"]})
    assert probe.compare(a, _snap(trades={"t1": ["win", "d"], "t2": ["loss", "e"]}))["non-open trades churn"] == "no"
    assert probe.compare(a, _snap(trades={"t1": ["win", "d2"]}))["non-open trades churn"] == "yes"


def test_bar_verdicts():
    a = _snap(bars={"f": [1, 10, "h1"], "g": [5, 10, "h1"]})
    assert probe.compare(a, _snap(bars={"f": [2, 11, "h2"], "g": [5, 10, "h1"]}))["bar writes move mtime_ns"] == "yes"
    assert probe.compare(a, _snap(bars={"f": [1, 10, "h2"]}))["bar writes move mtime_ns"] == "no"


def test_snapshot_holds_digests_never_values(monkeypatch, tmp_path):
    bar = tmp_path / "AAPL.csv"
    bar.write_text("Date,Close\n2026-11-03,104.0\n", encoding="utf-8")
    monkeypatch.setattr(probe, "_plan_records", lambda: [_plan("a", stop=123.456)])
    monkeypatch.setattr(probe, "_closed_trade_bodies", lambda: [("t1", "win", '{"exit_price": 987.65}')])
    monkeypatch.setattr(probe, "_bar_paths", lambda tickers: [str(bar), str(tmp_path / "missing.json")])
    text = json.dumps(probe.snapshot())
    assert "123.456" not in text and "987.65" not in text and "104.0" not in text
    snap = json.loads(text)
    assert set(snap["filled"]) == {"a"} and snap["trades"]["t1"][0] == "win"
    assert snap["bars"][str(tmp_path / "missing.json")] is None


def test_compare_cli_prints_the_exact_verdict_lines(tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(_snap(trades={"t": ["win", "d"]})), encoding="utf-8")
    b.write_text(json.dumps(_snap(open_d="o2", trades={"t": ["win", "d"]})), encoding="utf-8")
    assert probe.main(["--compare", str(a), str(b)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "filled-plans churn: no" in lines and "non-open trades churn: no" in lines
    assert "scan between snapshots: yes" in lines and "bar writes move mtime_ns: unknown" in lines
```

Run: `python scripts/dev/testrun.py file tests/scripts/test_v250_churn_probe.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'v250_churn_probe'`).

- [ ] **Step 2: Write the probe**

Create `scripts/ops/v250_churn_probe.py`:

```python
"""v250 V250-2: read-only churn probe for the fingerprint premises (spec § B6, § B7.8).

Take a snapshot inside the admin container, again after a scan and a daily-bar refresh,
then compare the two locally:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin \
        python - --snapshot" < scripts/ops/v250_churn_probe.py > logs/v250-churn/a.json
    python scripts/ops/v250_churn_probe.py --compare logs/v250-churn/a.json logs/v250-churn/b.json

A snapshot holds sha256 digests and file stats only, never a field value. It runs
SELECTs, a store read and os.stat/file reads; it writes nothing."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

#: The plan fields cancel_rows.filled_rows reads (plus first_active_at from status_history).
FILLED_FIELDS = ("plan_id", "ticker", "strategy", "horizon_key", "direction", "source", "origin",
                 "created_at", "trigger_price", "stop_loss", "tp1", "badge", "stop_ceiling_pct",
                 "first_active_at")
OPEN_PLAN_STATUSES = ("PENDING", "ACTIVE", "PARTIAL")


def churn_digest(rows: Iterable[dict], fields: tuple[str, ...] | None = None) -> str:
    """sha256 hex over ``rows`` in the given order, each projected on ``fields`` when given."""
    digest = hashlib.sha256()
    for row in rows:
        picked = row if fields is None else {f: row.get(f) for f in fields}
        digest.update(json.dumps(picked, sort_keys=True, default=str).encode("utf-8") + b"\n")
    return digest.hexdigest()


def _first_active_at(record: dict) -> str | None:
    return next((e.get("at") for e in record.get("status_history") or []
                 if str(e.get("status")) == "ACTIVE"), None)


def filled_digests(records: list[dict]) -> dict[str, list[str]]:
    """plan_id -> [status, digest] for every filled plan (an ACTIVE entry in its history)."""
    out = {}
    for record in records:
        first = _first_active_at(record)
        if first is not None:
            row = {**record, "first_active_at": first}
            out[str(record["plan_id"])] = [str(record.get("status")), churn_digest([row], FILLED_FIELDS)]
    return out


def open_digest(records: list[dict]) -> str:
    rows = sorted((r for r in records if str(r.get("status")) in OPEN_PLAN_STATUSES),
                  key=lambda r: str(r["plan_id"]))
    return churn_digest(rows)


def _ensure_repo_on_path() -> None:
    here = globals().get("__file__")
    if here and Path(here).is_file():
        root = str(Path(here).resolve().parents[2])
        if root not in sys.path:
            sys.path.insert(0, root)


def _plan_records() -> list[dict]:
    from swingbot.core.planning.plan_store import PlanStore
    return PlanStore().records()


def _closed_trade_bodies() -> list[tuple[str, str, str]]:
    """(trade_id, status, whole row minus updated_at) of every non-open trade (V218-1)."""
    import sqlalchemy as sa

    from swingbot.core.db import engine
    query = sa.text("SELECT trade_id, status, (to_jsonb(t) - 'updated_at')::text FROM trades t "
                    "WHERE status <> 'open' ORDER BY trade_id")
    with engine.get_engine().connect() as conn:
        return [(str(a), str(b), str(c)) for a, b, c in conn.execute(query)]


def _bar_paths(tickers: Iterable[str]) -> list[str]:
    from swingbot.core.marketdata import daily_delta
    paths = []
    for ticker in sorted(set(tickers)):
        basis = daily_delta.basis_for(ticker)
        paths += [daily_delta.cache_file(ticker, basis), str(daily_delta.meta_path(ticker, basis))]
    return paths


def file_state(path: str) -> list | None:
    """[mtime_ns, size, sha256 of the content], or None when the file does not exist."""
    try:
        stat = os.stat(path)
        content = Path(path).read_bytes()
    except FileNotFoundError:
        return None
    return [stat.st_mtime_ns, stat.st_size, hashlib.sha256(content).hexdigest()]


def snapshot() -> dict:
    records = _plan_records()
    return {"taken_at": datetime.now(timezone.utc).isoformat(), "open_plans": open_digest(records),
            "filled": filled_digests(records),
            "trades": {tid: [status, hashlib.sha256(body.encode("utf-8")).hexdigest()]
                       for tid, status, body in _closed_trade_bodies()},
            "bars": {p: file_state(p) for p in _bar_paths(str(r.get("ticker")) for r in records)}}


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _bars_verdict(a: dict, b: dict) -> str:
    both = [f for f in b if f in a and a[f] is not None and b[f] is not None]
    rewritten = [f for f in both if a[f][2] != b[f][2]]
    if not rewritten:
        return "unknown"
    return _yes(all(a[f][0] != b[f][0] for f in rewritten))


def compare(a: dict, b: dict) -> dict[str, str]:
    filled = [p for p, (status, d) in b["filled"].items()
              if p in a["filled"] and a["filled"][p][0] == status and a["filled"][p][1] != d]
    trades = [t for t, entry in b["trades"].items() if t in a["trades"] and a["trades"][t] != entry]
    return {"scan between snapshots": _yes(a["open_plans"] != b["open_plans"]),
            "filled-plans churn": _yes(bool(filled)),
            "non-open trades churn": _yes(bool(trades)),
            "bar writes move mtime_ns": _bars_verdict(a["bars"], b["bars"]),
            "detail": f"{len(filled)} filled plans and {len(trades)} non-open trades changed"}


def format_verdicts(result: dict[str, str]) -> str:
    return "".join(f"{key}: {value}\n" for key, value in result.items())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot", action="store_true")
    group.add_argument("--compare", nargs=2, metavar=("A", "B"))
    args = parser.parse_args(argv)
    if args.snapshot:
        _ensure_repo_on_path()
        print(json.dumps(snapshot(), sort_keys=True))
        return 0
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
    print(format_verdicts(compare(a, b)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python scripts/dev/testrun.py file tests/scripts/test_v250_churn_probe.py`
Expected: PASS. Then `python scripts/dev/complexity_gate.py` — Expected: no new offender.


- [ ] **Step 3: Commit the probe**

```bash
git add scripts/ops/v250_churn_probe.py tests/scripts/test_v250_churn_probe.py
git commit -m "feat(v250): read-only churn probe for the fingerprint premises (V250-2b)"
```

- [ ] **Step 4: Run the churn probe across a scan and a bar refresh (read-only)**

Snapshot A before the US open (about 15:00 Berlin), snapshot B after the US close and the daily-bar refresh (about 23:30 Berlin), then compare locally:

```bash
mkdir -p logs/v250-churn
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --snapshot" \
  < scripts/ops/v250_churn_probe.py > logs/v250-churn/a.json
# ... later, after the close and the bar refresh ...
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --snapshot" \
  < scripts/ops/v250_churn_probe.py > logs/v250-churn/b.json
python scripts/ops/v250_churn_probe.py --compare logs/v250-churn/a.json logs/v250-churn/b.json
```
Expected: `scan between snapshots: yes` and a `bar writes move mtime_ns` verdict other than `unknown`. On `no`/`unknown`, take B again later (B against the same A); never invent a verdict.


- [ ] **Step 5: Record the verdicts in the spec**

Append under the spec's `## Results (Phase A)` section (after V250-2's `### Before` table):

```markdown
### Churn probe (V250-2b, A <YYYY-MM-DD HH:MM> -> B <YYYY-MM-DD HH:MM> Berlin)

- filled-plans churn: <yes|no>
- non-open trades churn: <yes|no>
- bar writes move mtime_ns: <yes|no>
- cancel-precision prebuilt: <yes if filled-plans churn is no, else no> (index Handoff 5)
- detail: <the probe's detail line>
```
If `non-open trades churn: yes`, still record it, commit, and return `BLOCKED: non-open trades churn between snapshots -- the trades fingerprint premise (spec § B7.1) fails; how should the trades fingerprint change?` (index Handoff 5).

- [ ] **Step 6: Commit the verdicts**

```bash
git add docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md
git commit -m "docs(v250): Phase A churn verdicts from production (V250-2b)"
```

### Task V250-3: Read scope on every analytics route; by-dimension loads plans once

**Model:** sonnet — decorator placement and one helper on a pinned route set, guarded by the V250-1 goldens and existing route tests.

**Files:**
- Modify: `swingbot/admin/api_v1/analytics.py` (import; `@read_scope` on all 16 `/analytics/*` GETs; `_soak_for`; new `_plans_once`; one line in `analytics_by_dimension`)
- Modify: `swingbot/admin/api_v1/cancel_precision.py` (import; `@read_scope` on `cancel_precision`)
- Modify: `swingbot/admin/api_v1/equity.py` (import; `@read_scope` on `equity_candles_view`)
- Modify: `tests/admin_perf/test_read_scope_routes.py` (`SCOPED`, one renamed test, one new test, docstring)
- Create: `tests/admin_perf/test_analytics_loads.py`
- Not modified: `tests/admin_perf/test_conditional_routes.py` (it imports `_WRITES` and `_api_rules`, neither of which changes)

**Interfaces:**
- Consumes: `swingbot.admin.api_v1.read_scope.read_scope` / `READ_SCOPE_ATTR` (exists); V250-1's `tests/admin_perf/analytics_endpoints` (`ANALYTICS_ENDPOINTS`, fixtures `analytics_seed`, `analytics_clock`); conftest `frozen_snapshot`, `logged_in`.
- Produces: `_soak_for(strategy: str, plans: list | None = None)` (V250-8 moves its body to core as `soak_for(strategy, plans)` and keeps this name as a thin alias); `_plans_once() -> Callable[[], list]`; `SCOPED` = the six v205 views + every `/api/v1/analytics/*` GET + `api_v1.cancel_precision` + `api_v1.equity_candles_view`; test `test_every_analytics_get_carries_read_scope`.

Why: spec § A1 — `store_snapshot.read` serves only inside a read memo, so every `TradeLog._all()`/`PlanStore` call on an analytics route re-loads and re-parses the whole table (`performance_body` about eight times). § A2 — `dim=strategy` calls `_soak_for` per row, each a full `PlanStore().all()` (with the memo on, still one TradePlanV2 parse of every plan per row). Decorator order follows `dashboard.py`: `@api_v1.route` / `@require_auth` / `@read_scope`.

Complexity: `analytics_by_dimension` is 33 in `scripts/dev/complexity_baseline.json` and must not grow, so the "load plans once" branch lives in `_plans_once`, not in the route; the route gains one plain assignment.

- [ ] **Step 1: Write the failing route-set test**

In `tests/admin_perf/test_read_scope_routes.py`, replace the first docstring line with `"""v205 V205-9 / v250 V250-3: the read memo is on for the read views and every analytics GET, never a write.` and replace the `SCOPED` assignment with:

```python
_V205_VIEWS = {"api_v1.dashboard", "api_v1.list_trades", "api_v1.get_live", "api_v1.calendar_pnl",
               "api_v1.calendar_pnl_day", "api_v1.calendar_pnl_day_sparklines"}
#: v250 V250-3 (spec § A1): every /api/v1/analytics/* GET, by Flask endpoint name.
ANALYTICS_GETS = {f"api_v1.{name}" for name in (
    "analytics_snapshot", "analytics_soak", "analytics_performance", "analytics_equity_curve",
    "analytics_by_dimension", "analytics_heat_grid", "analytics_journal", "analytics_strategies",
    "analytics_exit_quality", "analytics_partials", "analytics_override_fidelity",
    "analytics_cohort", "analytics_calibration", "analytics_variance_band",
    "analytics_registry", "analytics_plans")}
SCOPED = _V205_VIEWS | ANALYTICS_GETS | {"api_v1.cancel_precision", "api_v1.equity_candles_view"}
```

Rename `test_exactly_the_six_read_views_carry_it` to `test_exactly_the_read_views_carry_it` (body unchanged) and add below it:

```python
def test_every_analytics_get_carries_read_scope(admin_app):
    """A new /analytics/* GET without @read_scope fails here (spec § A1 route coverage)."""
    gets = [(rule, view) for rule, view in _api_rules()
            if rule.rule.startswith("/api/v1/analytics/") and "GET" in rule.methods]
    assert len(gets) >= len(ANALYTICS_GETS)
    missing = sorted(rule.rule for rule, view in gets if not getattr(view, rs.READ_SCOPE_ATTR, False))
    assert missing == []
```

- [ ] **Step 2: Write the failing load-count tests**

Create `tests/admin_perf/test_analytics_loads.py`:

```python
"""v250 V250-3 (spec § A1, § A2): every analytics route loads each store at most once per
request, by-dimension parses plans once however many strategies it shows, and no
analytics route writes into a record the store snapshot shares across requests."""
import pytest

from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf.analytics_endpoints import analytics_clock, analytics_seed  # noqa: F401

NAMES = list(ae.ANALYTICS_ENDPOINTS)


def _store_loads(client, url, monkeypatch) -> list[str]:
    """The repository class of every list_all during one GET of ``url``."""
    from swingbot.core.db.repositories.base import Repository
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        calls.append(type(self).__name__)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Repository, "list_all", counting)
    try:
        response = client.get(url)
    finally:
        monkeypatch.setattr(Repository, "list_all", real)
    assert response.status_code == 200, (url, response.status_code, response.get_data()[:300])
    return calls


@pytest.fixture
def plan_parses(monkeypatch):
    """One entry per PlanStore.all() call (each parses every plan into a TradePlanV2)."""
    from swingbot.core.planning import plan_store
    calls: list[int] = []
    real = plan_store.PlanStore.all

    def counting(self, *args, **kwargs):
        calls.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(plan_store.PlanStore, "all", counting)
    return calls


@pytest.mark.parametrize("name", NAMES)
def test_each_store_loads_at_most_once_per_analytics_request(name, analytics_seed, analytics_clock,
                                                             logged_in, monkeypatch):
    calls = _store_loads(logged_in, ae.ANALYTICS_ENDPOINTS[name], monkeypatch)
    assert calls.count("PlanRepository") <= 1, calls
    # TradeLog._all (read_memo.TRADES) and account._sum_realized_pnl (TRADE_ROWS) are two loads.
    assert calls.count("TradeRepository") <= 2, calls


def test_the_strategy_view_parses_plans_once_for_every_strategy(analytics_seed, analytics_clock,
                                                                logged_in, plan_parses):
    body = logged_in.get(ae.ANALYTICS_ENDPOINTS["analytics_by_dimension_strategy"]).get_json()
    assert len(body["rows"]) >= 3
    assert len(plan_parses) == 1


def test_other_dimensions_parse_no_plans(analytics_seed, analytics_clock, logged_in, plan_parses):
    assert logged_in.get(ae.ANALYTICS_ENDPOINTS["analytics_by_dimension_horizon"]).status_code == 200
    assert plan_parses == []


def test_soak_for_uses_the_given_plans_and_loads_none(admin_app, monkeypatch):
    from swingbot.admin.api_v1 import analytics
    from swingbot.core.planning import plan_store
    monkeypatch.setattr(plan_store.PlanStore, "all", lambda self: pytest.fail("no load when plans are given"))
    verdict, _badge = analytics._soak_for("Fibonacci", [])
    assert verdict["n_closed"] == 0


def test_plans_once_loads_on_first_call_only(admin_app, plan_parses):
    from swingbot.admin.api_v1 import analytics
    load = analytics._plans_once()
    assert plan_parses == []
    assert load() is load()
    assert len(plan_parses) == 1


@pytest.mark.parametrize("name", NAMES)
def test_no_analytics_route_writes_into_a_shared_record(name, analytics_seed, analytics_clock,
                                                        frozen_snapshot, logged_in):
    for _ in range(2):                                  # cold, then served from the snapshot
        response = logged_in.get(ae.ANALYTICS_ENDPOINTS[name])
        assert response.status_code == 200, (name, response.get_data()[:300])
```

- [ ] **Step 3: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_analytics_loads.py -n 0 -q`
Expected: FAIL — `test_exactly_the_read_views_carry_it` and `test_every_analytics_get_carries_read_scope` (no analytics route is marked), `test_each_store_loads_at_most_once_per_analytics_request[analytics_performance]` (several `TradeRepository` loads), `test_the_strategy_view_parses_plans_once_for_every_strategy` (3 parses), `test_soak_for_uses_the_given_plans_and_loads_none` (`TypeError`: one positional argument), `test_plans_once_loads_on_first_call_only` (`AttributeError`).

- [ ] **Step 4: Implement**

In `swingbot/admin/api_v1/analytics.py` add `from .read_scope import read_scope` after `from .auth import require_auth`, and add `@read_scope` on its own line directly under `@require_auth` on each of the 16 routes: `analytics_snapshot`, `analytics_soak`, `analytics_performance`, `analytics_equity_curve`, `analytics_by_dimension`, `analytics_heat_grid`, `analytics_journal`, `analytics_strategies`, `analytics_exit_quality`, `analytics_partials`, `analytics_override_fidelity`, `analytics_cohort`, `analytics_calibration`, `analytics_variance_band`, `analytics_registry`, `analytics_plans`. For example:

```python
@api_v1.route("/analytics/performance", methods=["GET"])
@require_auth
@read_scope
def analytics_performance():
```

Replace `_soak_for` and add `_plans_once` right below it:

```python
def _soak_for(strategy: str, plans: list | None = None):
    """The strategy's soak verdict and badge. ``plans`` is every plan, already loaded by the
    caller (V250-3: by-dimension loads once for all its rows); None loads them here."""
    from swingbot.core.backtesting.registry import get_badge
    from swingbot.core.edge.strategy_soak import soak_verdict
    from swingbot.core.planning.plan_store import PlanStore
    from swingbot.core.tracking.origin import is_regular
    if plans is None:
        plans = PlanStore().all()
    picked = [plan for plan in plans
              if plan.source == "strategy" and plan.strategy == strategy and is_regular(plan)]
    badge = get_badge("strategy", strategy)
    return soak_verdict(picked, badge), badge


def _plans_once() -> Callable[[], list]:
    """A loader that reads ``PlanStore().all()`` on its first call only, so a route that may
    need plans for many rows parses them once, and not at all when no row needs them."""
    box: list[list] = []

    def load() -> list:
        if not box:
            from swingbot.core.planning.plan_store import PlanStore
            box.append(PlanStore().all())
        return box[0]

    return load
```

In `analytics_by_dimension`, add `plans = _plans_once()` on the line before `rows = []`, and change `verdict, _ = _soak_for(key)` to `verdict, _ = _soak_for(key, plans())`. Nothing else in the route changes.

In `swingbot/admin/api_v1/cancel_precision.py` add `from .read_scope import read_scope` after `from .auth import require_auth` and decorate the route:

```python
@api_v1.route("/cancel-precision", methods=["GET"])
@require_auth
@read_scope
def cancel_precision():
```

In `swingbot/admin/api_v1/equity.py` add `from .read_scope import read_scope` after `from .auth import require_auth` and decorate the route:

```python
@api_v1.route("/equity/candles", methods=["GET"])
@require_auth
@read_scope
def equity_candles_view():
```

- [ ] **Step 5: Run the new tests**

Run: `python -m pytest tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_analytics_loads.py -n 0 -q`
Expected: PASS. If a route still exceeds a load bound, find the reader (print `traceback.format_stack()` inside the counting fake for that route) and route it through the memoised store call it bypasses; if that needs a file outside **Files**, return `BLOCKED:` naming the reader. If `test_no_analytics_route_writes_into_a_shared_record` raises `TypeError` for a route, the scope exposed a reader that mutates a shared record: copy the record at the writing site (behaviour-preserving, proven by the goldens in Step 6), add that file to the commit and name it in the commit message.

- [ ] **Step 6: Prove every body is unchanged**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_memo_isolation.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_conditional_routes.py`
Run: `python -m pytest tests/admin/test_api_v1_analytics.py tests/admin/test_api_v1_cancel_precision.py tests/admin/test_api_v1_equity.py tests/admin/test_api_v1_analytics_variance_band.py tests/admin/test_v144_pooled_readers.py -q`
Expected: PASS everywhere, `0 failed`, `0 xfailed`. A failing golden means the code is fixed, never the golden.

- [ ] **Step 7: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass; `analytics_by_dimension` still 33, `_soak_for` and `_plans_once` well under 15.

- [ ] **Step 8: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_analytics_loads.py
git commit -m "test(v250): every analytics GET is read-scoped and loads each store once (V250-3)"
git add swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py swingbot/admin/api_v1/equity.py
git commit -m "perf(v250): read scope on every analytics route; by-dimension parses plans once (V250-3)"
```

