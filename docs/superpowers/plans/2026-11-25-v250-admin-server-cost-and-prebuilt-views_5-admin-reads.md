# v250 — Part 5: the admin reads stored views by fingerprint

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B3, § B4, § B6 (Build correctness, Tests and goldens), § B7.1, .7, .9, .13; § Testing B3, B4.
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 10, 12, 16, 18, 19, 20) bind every task here.

Tasks: V250-15 (stored-view read path), V250-16 (Dashboard on stored ledger blocks), V250-17 (fingerprint ETags). Created by earlier tasks and used here, by module attribute so tests can patch them:

- `swingbot/core/analytics/fingerprints.py` (V250-11): `read_all()`, `combine(inputs, live, scope_token="")`, `scope_token(scope, *, berlin_date)`, `prebuilt_on()`.
- `swingbot/core/analytics/prebuilt_views.py` (V250-12): `ViewSpec`, `views()`, `view_for(route, *, scope=None, variant="")`, `build_view(spec, *, read=...)`, `CANCEL_PRECISION_PREBUILT`. A built row's `inputs` carries `fingerprint`, `fingerprints`, `tickers`, `view`; `doc["generated_at"]` is the build time when the body has one.
- `swingbot/admin/api_v1/single_flight.py` (V250-6): `flight`, `request_key()`, `reset()`; decorator order `@api_v1.route` / `@require_auth` / (`@conditional`) / `@single_flight.flight` / `@read_scope`.
- `swingbot/core/analytics/view_bodies.py` (V250-8/9) and `dashboard_ledger.py` (V250-10); `dashboard.live_overlay`, `compose`, `_ledger` (V250-10).

Three decisions this part takes inside the ledger's contracts (recorded for the controller):

1. **A forced-fresh request never joins a normal flight (Handoff 16's open choice).** `single_flight.request_key()` gains a `#fresh` suffix when `X-Swingbot-Fresh: 1` is sent, so a timing run's miss is a real compute. This adds `single_flight.py` and one test in `test_single_flight.py` to V250-15's files; the key's signature and every V250-6 assertion are unchanged, and no other task reads the key.
2. **`view;desc` states.** `hit` = stored body served; `miss` = a registry view exists for the request but its row is absent, stale, unreadable or bypassed by `X-Swingbot-Fresh: 1`; `off` = the switch is off or no view matches the request's scope/variant (a filtered scope). A request that never reaches `serve` (every other route, a single-flight waiter) carries no `view` token, which V250-2's parser reports as `-`.
3. **`ADMIN_PREBUILT_VIEWS=off` is exactly the pre-v250 read**, including v204's `default_view_body` path for the ledger-only performance and equity-curve rows (V250-12's `builders()` with the switch off is also today's), so the switch is a true rollback.

---

# Phase B — admin reads

### Task V250-15: Admin serves stored views by fingerprint

**Model:** sonnet — one small read-path module over contracts the ledger fixes, routes swapped to call it, deterministic route tests.

**Files:**
- Create: `swingbot/admin/api_v1/prebuilt_read.py`
- Modify: `swingbot/admin/api_v1/analytics.py` (`analytics_performance`, `analytics_equity_curve`, `analytics_by_dimension`, `analytics_heat_grid`, `analytics_exit_quality`, `analytics_variance_band` bodies only)
- Modify: `swingbot/admin/api_v1/cancel_precision.py` (route body only; `_MEMO`, `_memo_key`, `_bar_loader` stay)
- Modify: `swingbot/admin/request_timing.py` (`server_timing` gains `view=""`; `_finish` passes it)
- Modify: `swingbot/admin/api_v1/single_flight.py` (`request_key` `#fresh` suffix — part decision 1)
- `scripts/ops/admin_endpoint_timing.py`: **no change** — V250-2 already parses the final `view;desc=<hit|miss|off>` token this task emits (Step 6 runs its test to prove it).
- Create: `tests/admin_perf/test_prebuilt_read.py`
- Modify: `tests/admin_perf/test_single_flight.py`, `tests/admin_perf/test_server_timing.py` (one test appended to each)

**Interfaces:**
- Consumes: V250-11 `fingerprints.read_all/combine/scope_token/prebuilt_on`; V250-12 `prebuilt_views.view_for/views/build_view/ViewSpec/CANCEL_PRECISION_PREBUILT`; V250-6 `single_flight.request_key/reset`; V250-8/9 `view_bodies.*_body`, `view_bodies.bar_loader`; existing `analytics.default_view_body(route, key, compute)`, `analytics.request_market_meta(*, fx_missing, tickers, refreshing=False, error=None)`, `analytics._ledger_default_key(route, scope)`, `analytics._fx_as_of(tickers)`, `admin_snapshot_repo().read(key) -> dict | None` (`swingbot/core/db/repositories/admin_snapshots.py`), `freshness.FRESH_HEADER` (`swingbot/admin/freshness.py:34`).
- Produces (V250-16 and V250-17 rely on these; names final):
  - `serve(route: str, compute: Callable[[], dict], *, scope: BookScope | None = None, variant: str = "") -> dict`
  - `live_view_fingerprint(spec: ViewSpec) -> str` — memoised per request on `flask.g` (one `read_all()` per request, one `combine` per view key).
  - `request_view_state() -> str` — `"hit" | "miss" | "off"`, `""` when the request never called `serve`.
  - `META_ROUTES = frozenset({"analytics.performance", "analytics.equity_curve"})` — the routes whose body carries a request `market_meta`.

Why: spec § B3 (serve the stored body when the live fingerprint equals the row's, else compute on request and never write), § B6 (zero trade/plan loads on a hit; `generated_at` = build time on a hit, compute time on a miss; any `asof` live), § B7.7 (read with `admin_snapshot_repo().read`, never `market_values.read_snapshot`, which enqueues refreshes), Handoff 10 (a hit's `market_meta` from `inputs["tickers"]`).

- [ ] **Step 1: Write the failing route tests**

Run `/replicate-prod-db` first unless this session already synced. Create `tests/admin_perf/test_prebuilt_read.py`:

```python
"""v250 V250-15: the admin serves a stored view when its fingerprint is live (spec B3, B6)."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from swingbot import config
from swingbot.admin.api_v1 import analytics, cancel_precision, prebuilt_read, single_flight
from swingbot.core.analytics import admin_snapshots, fingerprints, view_bodies
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.db.repositories.base import Repository
from swingbot.core.marketdata import fx_convert
from tests.admin_perf import golden_book as gb
from tests.admin_perf.analytics_endpoints import analytics_clock  # noqa: F401
from tests.store_seed import seed_store

DAY = gb.FROZEN_NOW.date()           # 2026-11-04, the 30d preset below ends on it
FRESH = {"X-Swingbot-Fresh": "1"}
CASES = {
    "/api/v1/analytics/performance": "analytics.performance:main",
    "/api/v1/analytics/performance?ledger=weak": "analytics.performance:weak",
    "/api/v1/analytics/performance?from=2026-10-06&to=2026-11-04": "analytics.performance:main:30d",
    "/api/v1/analytics/equity-curve?ledger=both": "analytics.equity_curve:both",
    "/api/v1/analytics/by-dimension?dim=strategy": "analytics.by_dimension:strategy",
    "/api/v1/analytics/by-dimension?dim=dow": "analytics.by_dimension:dow",
    "/api/v1/analytics/heat-grid": "analytics.heat_grid",
    "/api/v1/analytics/exit-quality": "analytics.exit_quality",
    "/api/v1/analytics/variance-band": "analytics.variance_band",
    "/api/v1/cancel-precision": "analytics.cancel_precision",
}
LOADERS = {"TradeRepository", "PlanRepository", "JournalRepository"}


@pytest.fixture
def views_on(golden_seed, analytics_clock, logged_in, monkeypatch):
    """Switch on, cancel-precision prebuilt, one bar source for the builder and the route."""
    frames = gb.bars()
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: DAY)
    monkeypatch.setattr(view_bodies, "bar_loader", lambda ticker: frames.get(ticker))
    monkeypatch.setattr(admin_snapshots, "SNAPSHOT_ROUTES",
                        admin_snapshots.SNAPSHOT_ROUTES | {"analytics.cancel_precision"})
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", True)
    single_flight.reset()
    cancel_precision.reset_memo()
    yield logged_in
    single_flight.reset()
    cancel_precision.reset_memo()


def _store(key: str):
    """Act as the refresher: build the view and write its row."""
    spec = next(s for s in pv.views() if s.key == key)
    res = pv.build_view(spec)
    assert admin_snapshot_repo().put(key, res.doc, res.inputs, stale_inputs=False,
                                     computed_at=dt.datetime.fromisoformat(res.inputs["computed_at"]))
    return res


def _view(response) -> str:
    assert response.status_code == 200, response.get_data(as_text=True)[:300]
    header = response.headers["Server-Timing"]
    return header.rsplit("view;desc=", 1)[1] if "view;desc=" in header else "-"


def _canonical(response) -> str:
    body = response.get_json()
    body.pop("generated_at", None)           # cancel-precision's clock field (pinned below)
    return json.dumps(body)


@pytest.mark.parametrize("url", list(CASES))
def test_a_live_fingerprint_serves_the_stored_body_equal_to_the_computed_one(views_on, url):
    miss = views_on.get(url)
    assert _view(miss) == "miss"
    assert admin_snapshot_repo().read(CASES[url]) is None          # the miss path never writes
    _store(CASES[url])
    hit = views_on.get(url)
    assert _view(hit) == "hit"
    assert _canonical(hit) == _canonical(miss)


@pytest.mark.parametrize("url", ["/api/v1/analytics/performance",
                                 "/api/v1/analytics/by-dimension?dim=strategy",
                                 "/api/v1/cancel-precision"])
def test_a_hit_loads_no_trade_plan_or_journal_table(views_on, url, monkeypatch):
    _store(CASES[url])
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        calls.append(type(self).__name__)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Repository, "list_all", counting)
    assert _view(views_on.get(url)) == "hit"
    assert not LOADERS & set(calls), calls


def test_a_moved_input_takes_the_miss_path_and_leaves_the_row_alone(views_on):
    url = "/api/v1/analytics/performance"
    stored = _store(CASES[url])
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-late-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    response = views_on.get(url)
    assert _view(response) == "miss"
    served = {k: v for k, v in response.get_json().items() if k != "market_meta"}
    assert served != stored.doc                                    # the new close is in the body
    row = admin_snapshot_repo().read(CASES[url])
    assert row["inputs"]["fingerprint"] == stored.inputs["fingerprint"]   # never rewritten


def test_forced_fresh_takes_the_miss_path_over_a_live_row(views_on):
    _store("analytics.heat_grid")
    assert _view(views_on.get("/api/v1/analytics/heat-grid", headers=FRESH)) == "miss"
    assert _view(views_on.get("/api/v1/analytics/heat-grid")) == "hit"


@pytest.mark.parametrize("url", ["/api/v1/analytics/performance?strategy=RSI",
                                 "/api/v1/analytics/by-dimension?dim=strategy&ledger=weak",
                                 "/api/v1/analytics/heat-grid?direction=long"])
def test_a_scope_without_a_view_reads_no_fingerprint(views_on, url, monkeypatch):
    def boom(**_kw):
        raise AssertionError("fingerprints read for a request no view serves")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    assert _view(views_on.get(url)) == "off"


def test_the_switch_off_is_todays_read_and_touches_no_stored_view(views_on, monkeypatch):
    _store("analytics.heat_grid")
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")

    def boom(*_a, **_kw):
        raise AssertionError("stored-view read with the switch off")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    monkeypatch.setattr(prebuilt_read, "admin_snapshot_repo", boom)
    assert _view(views_on.get("/api/v1/analytics/heat-grid")) == "off"
    assert _view(views_on.get("/api/v1/analytics/performance")) == "off"


def test_a_failing_fingerprint_read_is_a_miss_never_an_error(views_on, monkeypatch):
    _store("analytics.heat_grid")

    def boom(**_kw):
        raise RuntimeError("db down")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    assert _view(views_on.get("/api/v1/analytics/heat-grid")) == "miss"


def test_generated_at_is_the_build_time_on_a_hit_and_the_compute_time_on_a_miss(views_on):
    miss = views_on.get("/api/v1/cancel-precision").get_json()
    stored = _store("analytics.cancel_precision")
    cancel_precision.reset_memo()
    hit = views_on.get("/api/v1/cancel-precision").get_json()
    assert hit["generated_at"] == stored.inputs["computed_at"]
    assert miss["generated_at"] != stored.inputs["computed_at"]
    assert dt.datetime.fromisoformat(miss["generated_at"]).tzinfo is not None


def test_a_hits_market_meta_is_computed_live_from_the_stored_tickers(views_on, monkeypatch):
    stored = _store("analytics.performance:main")
    seen: list[list[str]] = []

    def as_of(tickers):
        seen.append(list(tickers))
        return "2026-11-04-live"
    monkeypatch.setattr(analytics, "_fx_as_of", as_of)
    response = views_on.get("/api/v1/analytics/performance")
    assert _view(response) == "hit"
    assert response.get_json()["market_meta"]["as_of"] == "2026-11-04-live"
    assert seen == [stored.inputs["tickers"]]
```

Append to `tests/admin_perf/test_single_flight.py`:

```python
def test_a_forced_fresh_request_never_joins_a_normal_flight(admin_app, sf):
    url = "/api/v1/analytics/heat-grid"
    with admin_app.test_request_context(url):
        normal = sf.request_key()
    with admin_app.test_request_context(url, headers={"X-Swingbot-Fresh": "1"}):
        fresh = sf.request_key()
    assert fresh == normal + "#fresh"
```

Append to `tests/admin_perf/test_server_timing.py`:

```python
def test_the_view_state_is_the_last_token_only_when_a_view_was_read():
    tally = request_timing.SqlTally(statements=3, db_s=0.01234)
    base = request_timing.server_timing(1.23456, tally, "off")
    assert request_timing.server_timing(1.23456, tally, "off", "") == base
    assert request_timing.server_timing(1.23456, tally, "off", "hit") == base + ", view;desc=hit"
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_prebuilt_read.py -n 0 -q`
Expected: FAIL — `ImportError: cannot import name 'prebuilt_read' from 'swingbot.admin.api_v1'`.

- [ ] **Step 3: Write `swingbot/admin/api_v1/prebuilt_read.py`**

Module docstring: spec § B3 in two sentences, the three states of part decision 2, "only the refresher writes `admin_snapshots` rows; this module never writes", and "reads with `admin_snapshot_repo().read`, never `market_values.read_snapshot` (B7.7)". Import `admin_snapshot_repo` at module level (the switch-off test patches `prebuilt_read.admin_snapshot_repo`); call `fingerprints` and `prebuilt_views` by module attribute; import `analytics` lazily inside the helpers (it imports this module). `flask.g` keys: `_G_LIVE = "_v250_live_fingerprints"`, `_G_VIEWS = "_v250_view_fingerprints"`, `_G_STATE = "_v250_view_state"`. Each function < 15:

```python
def live_view_fingerprint(spec: ViewSpec) -> str:
    """The view's live fingerprint: the value build_view stamps (V250-12 step 4)."""
    memo = g.setdefault(_G_VIEWS, {})
    if spec.key not in memo:
        live = g.get(_G_LIVE)
        if live is None:
            live = fingerprints.read_all()
            setattr(g, _G_LIVE, live)
        memo[spec.key] = fingerprints.combine(
            spec.inputs, live, fingerprints.scope_token(spec.scope, berlin_date=live["berlin_date"]))
    return memo[spec.key]


def _stored(spec: ViewSpec) -> dict | None:
    """The row when its fingerprint is live, else None; a failing read is a miss."""
    try:
        row = admin_snapshot_repo().read(spec.key)
        if row is None or (row.get("inputs") or {}).get("fingerprint") != live_view_fingerprint(spec):
            return None
    except Exception as exc:
        swallowed(log, "ops.admin.prebuilt.read", exc)
        return None
    return row


def serve(route: str, compute: Callable[[], dict], *, scope: BookScope | None = None,
          variant: str = "") -> dict:
    if not fingerprints.prebuilt_on():
        setattr(g, _G_STATE, "off")
        return _legacy(route, scope, compute)
    spec = prebuilt_views.view_for(route, scope=scope, variant=variant)
    row = None
    if spec is not None and request.headers.get(FRESH_HEADER) != "1":
        row = _stored(spec)
    if row is None:
        setattr(g, _G_STATE, "off" if spec is None else "miss")
        return _computed(route, compute)
    setattr(g, _G_STATE, "hit")
    return _served(route, row)
```

The three small helpers:

- `_legacy(route, scope, compute)` — today's read: `compute()` for a route outside `META_ROUTES`; else `analytics.default_view_body(route, analytics._ledger_default_key(route, scope), compute)`.
- `_computed(route, compute)` — `compute()` outside `META_ROUTES`; else `analytics.default_view_body(route, None, compute)` (key `None` skips v204's stored read and stamps the request `market_meta` with `refreshing=False`, exactly as a hit does).
- `_served(route, row)` — `row["doc"]` outside `META_ROUTES`; else `{**row["doc"], "market_meta": analytics.request_market_meta(fx_missing=int(row["doc"].get("fx_missing_count") or 0), tickers=row["inputs"].get("tickers") or [])}` (Handoff 10: no table load; `_fx_as_of` runs live).

`request_view_state() -> str`: `g.get(_G_STATE, "")`.

- [ ] **Step 4: Route the prebuilt bodies through `serve`**

`analytics.py`: `from . import prebuilt_read` beside the other relative imports; keep every decorator and docstring; replace only each body's compute/return:

```python
# analytics_performance
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.performance", lambda: _performance_body(scope), scope=scope))

# analytics_equity_curve
    scope = _scope()
    body = prebuilt_read.serve("analytics.equity_curve", lambda: _equity_curve_body(scope), scope=scope)
    body.pop("benchmark", None)   # keep the existing comment above this line
    return jsonify(body)

# analytics_by_dimension: the return after the dim check
    return jsonify(prebuilt_read.serve("analytics.by_dimension",
                                       lambda: view_bodies.by_dimension_body(scope, dim),
                                       scope=scope, variant=dim))

# analytics_heat_grid
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.heat_grid", lambda: view_bodies.heat_grid_body(scope),
                                       scope=scope))

# analytics_exit_quality
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.exit_quality",
                                       lambda: view_bodies.exit_quality_body(scope), scope=scope))

# analytics_variance_band: after the args check
    return jsonify(prebuilt_read.serve("analytics.variance_band",
                                       lambda: view_bodies.variance_band_body(all_raw=_closed_book())))
```

`default_view_body` and `_stored_view` stay (the switch-off and miss paths call them). `cancel_precision.py`: `from . import prebuilt_read`; move today's memo block into `def _computed() -> dict:` (fills `_MEMO` exactly as today and returns `_MEMO[key]`), and the route returns `jsonify(prebuilt_read.serve("analytics.cancel_precision", _computed))` after its args check. With `CANCEL_PRECISION_PREBUILT` false, `view_for` finds no view and the route answers exactly as today (`off`).

- [ ] **Step 5: Server-Timing and the fresh flight key**

`request_timing.py`: `server_timing(total_s, tally, snap="off", view="")` appends `f", view;desc={view}"` only when `view` is non-empty (docstring names the token and V250-15); `_finish` passes `_view_state()`, a new helper shaped like `_snap_state`: lazy `from swingbot.admin.api_v1.prebuilt_read import request_view_state`, any exception swallowed at DEBUG as `ops.request_timing.view_state`, returning `""`.

`single_flight.py`: `request_key()` appends `"#fresh"` when `request.headers.get(FRESH_HEADER) == "1"` (import `FRESH_HEADER` from `swingbot.admin.freshness`); docstring: "a forced-fresh request never joins a normal request's build (V250-15)".

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_single_flight.py tests/admin_perf/test_server_timing.py -n 0 -q`, then `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`, `python scripts/dev/testrun.py file tests/admin_perf/test_read_scope_routes.py` and `python scripts/dev/testrun.py file tests/scripts/test_admin_endpoint_timing.py`
Expected: all PASS; the goldens are unchanged (their fixtures leave no stored row, so every analytics route takes the miss path, whose body is today's). An equality failure in the first test means the builder and the route read different inputs: fix the route or the body, never the test; if a builder reads a table no fingerprint covers, return `BLOCKED:` naming it. A hit that loads `TradeRepository` means something in the route reads trades before `serve`. A GET that writes a fingerprinted table (e.g. a `quote_currencies` row) makes every hit test miss: name the writer in a `BLOCKED:`. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/prebuilt_read.py swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py tests/admin_perf/test_prebuilt_read.py
git commit -m "feat(v250): admin serves prebuilt views by live fingerprint"
git add swingbot/admin/request_timing.py swingbot/admin/api_v1/single_flight.py tests/admin_perf/test_server_timing.py tests/admin_perf/test_single_flight.py
git commit -m "feat(v250): view state in Server-Timing; fresh requests build alone"
```

### Task V250-16: Dashboard composes stored ledger blocks with the live overlay

**Model:** sonnet — a one-function swap onto V250-15's `serve` with the composition already proven by V250-10; the tests reuse V250-10's fixtures.

**Files:**
- Modify: `swingbot/admin/api_v1/dashboard.py` (`_ledger` only, plus the `prebuilt_read` import)
- Modify (created by V250-10, whose Files block lists it as `Test: ... (create)`): `tests/admin_perf/test_dashboard_compose.py` (`store_ledger` helper; `test_the_route_equals_todays_formula` parametrised over how the ledger is served)
- Create: `tests/admin_perf/test_dashboard_prebuilt.py`

**Interfaces:**
- Consumes: V250-15 `prebuilt_read.serve(route, compute, *, scope=None, variant="")` and the `view;desc` token; V250-12 `prebuilt_views.view_for("dashboard.ledger", variant=mode)`, `build_view`; V250-10 `dashboard_ledger.ledger_blocks(mode, *, all_raw=None, now=None)`, `dashboard._ledger(mode, window, all_raw)`, `live_overlay`, `compose`, and the `runner_book` fixture / `_rows()` / `_reference(mode)` in `tests/admin_perf/test_dashboard_compose.py`.
- Produces: no new production symbol. Test helper `store_ledger(mode: str) -> SnapshotResult` in `tests/admin_perf/test_dashboard_compose.py` (builds `dashboard.ledger:<mode>` with `build_view` and writes it, as the refresher would).

Why: spec § B3 ("the Dashboard composes its stored ledger blocks with per-request open P&L, `market_meta` and today's FX"), § B7.1 (scale-out legs of still-open trades stay live overlay), § Testing B3 ("Dashboard composition equals today's body for the same inputs"), Handoff 18 (swap only when `window is None`: `range` is never stored; a hit still loads trades for the overlay, served from the store snapshot).

- [ ] **Step 1: Extend the V250-10 composition test**

In `tests/admin_perf/test_dashboard_compose.py` add the imports `datetime as dt`, `from swingbot import config`, `from swingbot.core.analytics import prebuilt_views as pv`, `from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo`, and the helper below `_rows()`:

```python
def store_ledger(mode: str):
    """Act as the refresher for one Dashboard mode (V250-12's dashboard.ledger:<mode>)."""
    spec = pv.view_for("dashboard.ledger", variant=mode)
    assert spec is not None and spec.key == f"dashboard.ledger:{mode}"
    res = pv.build_view(spec)
    assert admin_snapshot_repo().put(spec.key, res.doc, res.inputs, stale_inputs=False,
                                     computed_at=dt.datetime.fromisoformat(res.inputs["computed_at"]))
    return res
```

Replace `test_the_route_equals_todays_formula` with the same assertions under three ways of serving the ledger:

```python
@pytest.mark.parametrize("serving", ["off", "miss", "hit"])
@pytest.mark.parametrize("mode", ["active", "today", "all"])
def test_the_route_equals_todays_formula(mode, serving, runner_book, frozen_clock, logged_in,
                                         monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off" if serving == "off" else "on",
                        raising=False)
    if serving == "hit":
        store_ledger(mode)
    response = logged_in.get(f"/api/v1/dashboard?mode={mode}")
    assert response.headers["Server-Timing"].endswith(f"view;desc={serving}")
    body = response.get_json()
    ref = _reference(mode)
    if mode == "all":
        assert body["today"]["realized"] == ref.pop("today")
    assert {key: body[key] for key in ref} == ref
    assert "v250-open-runner" in {t["id"] for t in _rows()}
```

- [ ] **Step 2: Write the prebuilt Dashboard tests**

Run `/replicate-prod-db` first unless this session already synced. Create `tests/admin_perf/test_dashboard_prebuilt.py`:

```python
"""v250 V250-16: /dashboard serves its stored ledger blocks with a live overlay (spec B3, B7.1)."""
from __future__ import annotations

import json

import pytest

from swingbot import config
from swingbot.admin.api_v1 import prebuilt_read
from swingbot.core.analytics import dashboard_ledger as dl
from swingbot.core.analytics import fingerprints
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from tests.admin_perf import golden_book as gb
from tests.admin_perf.test_dashboard_compose import runner_book, store_ledger  # noqa: F401
from tests.store_seed import seed_store

FRESH = {"X-Swingbot-Fresh": "1"}
RANGE = ("/api/v1/dashboard?mode=range&from=2026-10-01T04:00:00%2B00:00"   # New York midnights,
         "&to=2026-11-05T05:00:00%2B00:00")                                    # the SPA's shape


@pytest.fixture
def dash(runner_book, frozen_clock, logged_in, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    return logged_in


def _get(client, url: str, **headers) -> tuple[str, str]:
    """(view state or '-', canonical body)."""
    response = client.get(url, headers=headers)
    assert response.status_code == 200, response.get_data(as_text=True)[:300]
    header = response.headers["Server-Timing"]
    state = header.rsplit("view;desc=", 1)[1] if "view;desc=" in header else "-"
    return state, json.dumps(response.get_json())


def _runner(*legs: dict) -> dict:
    runner = gb._trade("v250-open-runner", "AAPL", status="open", entry=100.0, shares=10, legs=list(legs))
    runner["opened_at"] = "2026-10-20T14:00:00+00:00"
    return runner


LEG_1 = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "reason": "tp1",
         "closed_at": "2026-11-04T09:00:00+00:00"}
LEG_2 = {"fraction": 0.25, "exit_price": 115.0, "r": 3.0, "reason": "tp2",
         "closed_at": "2026-11-04T11:00:00+00:00"}


@pytest.mark.parametrize("mode", ["active", "today", "all"])
def test_a_hit_is_byte_equal_to_the_computed_body(dash, mode):
    url = f"/api/v1/dashboard?mode={mode}"
    state, computed = _get(dash, url)
    assert state == "miss"
    store_ledger(mode)
    assert _get(dash, url) == ("hit", computed)


def test_a_hit_never_rebuilds_the_ledger_blocks(dash, monkeypatch):
    _state, computed = _get(dash, "/api/v1/dashboard?mode=all")
    store_ledger("all")

    def boom(*_a, **_kw):
        raise AssertionError("ledger blocks rebuilt on a hit")
    monkeypatch.setattr(dl, "ledger_blocks", boom)
    assert _get(dash, "/api/v1/dashboard?mode=all") == ("hit", computed)


def test_a_new_scale_out_leg_of_an_open_trade_shows_on_a_hit(dash):
    store_ledger("all")
    _state, before = _get(dash, "/api/v1/dashboard?mode=all")
    seed_store("trades", gb.trades() + [_runner(LEG_1, LEG_2)])      # open trade: not fingerprinted
    state, after = _get(dash, "/api/v1/dashboard?mode=all")
    assert state == "hit"
    assert json.loads(after)["realized"] != json.loads(before)["realized"]
    assert _get(dash, "/api/v1/dashboard?mode=all", **FRESH) == ("miss", after)


def test_a_new_close_takes_the_miss_path_and_leaves_the_row_alone(dash):
    stored = store_ledger("all")
    seed_store("trades", gb.trades() + [_runner(LEG_1), gb._trade(
        "v250-late-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    state, body = _get(dash, "/api/v1/dashboard?mode=all")
    assert state == "miss"
    assert _get(dash, "/api/v1/dashboard?mode=all", **FRESH)[1] == body
    row = admin_snapshot_repo().read("dashboard.ledger:all")
    assert row["inputs"]["fingerprint"] == stored.inputs["fingerprint"]


def test_range_is_never_stored_and_reads_no_fingerprint(dash, monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("range read a stored view")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    monkeypatch.setattr(prebuilt_read, "admin_snapshot_repo", boom)
    assert _get(dash, RANGE)[0] == "-"


def test_the_switch_off_reads_no_stored_view(dash, monkeypatch):
    store_ledger("active")
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")

    def boom(*_a, **_kw):
        raise AssertionError("stored-view read with the switch off")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    monkeypatch.setattr(prebuilt_read, "admin_snapshot_repo", boom)
    assert _get(dash, "/api/v1/dashboard?mode=active")[0] == "off"
```


- [ ] **Step 3: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_dashboard_prebuilt.py tests/admin_perf/test_dashboard_compose.py -n 0 -q`
Expected: FAIL — every `hit` case reports `view;desc` absent (`-`) or `miss`, because `_ledger` never calls `serve`.

- [ ] **Step 4: Serve the ledger blocks through `serve`**

In `swingbot/admin/api_v1/dashboard.py` add `from . import prebuilt_read` beside the other relative imports and change only `_ledger`:

```python
def _ledger(mode: str, window: ClosedWindow | None, all_raw: list[dict]) -> dict:
    """Stored blocks when the refresher's row is live (v250 V250-16), else today's compute.
    ``range`` is never stored: its window is the caller's."""
    if window is None:
        return prebuilt_read.serve("dashboard.ledger",
                                   lambda: dl.ledger_blocks(mode, all_raw=all_raw), variant=mode)
    return dl.scoped_blocks(all_raw, mode, _keep(mode, window), dl.mode_keep("today", dl.berlin_date()))
```

`dashboard()`, `live_overlay` and `compose` are untouched: a hit's JSON-decoded ledger composes exactly like a computed one (V250-10's `test_compose_keeps_todays_key_order_and_a_stored_block_composes_the_same`). The route keeps `@read_scope` and is not single-flight (its overlay changes with every quote).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/admin_perf/test_dashboard_prebuilt.py tests/admin_perf/test_dashboard_compose.py -n 0 -q`, then `python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py`, `python scripts/dev/testrun.py file tests/admin_perf/test_budgets.py` and `python scripts/dev/testrun.py file tests/admin/test_api_v1_dashboard.py`
Expected: all PASS. The frozen `dashboard`/`dashboard_today` goldens are byte-identical (no stored row in their fixtures: the miss path is V250-10's compose). `test_budgets` asserts `<=`: the Dashboard now runs the fingerprint statement and the row read on top of today's work. If `dashboard`/`dashboard_today` exceed their statement budget, return `BLOCKED:` with the measured counts (its docstring says only the probe edits `BUDGETS`; the controller decides) — never raise a budget in this task. A hit that differs from the computed body means a ledger block reads an input outside `trades, fx, berlin_date`: return `BLOCKED:` naming it. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/dashboard.py tests/admin_perf/test_dashboard_compose.py tests/admin_perf/test_dashboard_prebuilt.py
git commit -m "feat(v250): dashboard serves stored ledger blocks under its live overlay"
```

### Task V250-17: Fingerprint ETags and 304s on the prebuilt analytics routes

**Model:** sonnet — an alternate input function threaded through an existing decorator, a pinned route set extended, deterministic 304 tests.

**Files:**
- Modify: `swingbot/admin/api_v1/conditional.py` (`conditional`/`compute_etag` gain `inputs_fn`; `_prebuilt_eligible`; docstring)
- Modify: `swingbot/admin/api_v1/prebuilt_read.py` (`etag_inputs`, `admit_all`, `etagged`)
- Modify: `swingbot/admin/api_v1/analytics.py`, `swingbot/admin/api_v1/cancel_precision.py` (one decorator line per prebuilt route)
- Modify: `tests/admin_perf/test_conditional_routes.py` (`ROUTE_KEYS`/`CONDITIONAL` extended, docstring)
- Create: `tests/admin_perf/test_prebuilt_etag.py`

**Interfaces:**
- Consumes: V250-15 `prebuilt_read.live_view_fingerprint(spec)` (memoised on `flask.g`, so the tag's fingerprint read is the one `serve` reuses); V250-12 `prebuilt_views.view_for`; V250-11 `fingerprints.prebuilt_on()`; existing `conditional.normalised_query`, `conditional._principal`, `build_identity.build_version()`, `scope.parse_scope/reject_unknown/ScopeError`, `aggregate.DIMENSIONS`; V250-1 `tests/admin_perf/analytics_endpoints.cancel_plans()`.
- Produces (final):
  - `conditional(route_key: str, admit: Callable[[MultiDict], bool], *, inputs_fn: Callable[[str, Mapping], tuple] | None = None)` — with `inputs_fn`, eligibility is `_prebuilt_eligible()` (switch on, no `X-Swingbot-Fresh: 1`; independent of `ADMIN_STORE_SNAPSHOT` and the listener, Handoff 12) and an empty tuple means "no tag".
  - `prebuilt_read.etag_inputs(route_key: str, args: Mapping) -> tuple` — `(route_key, build_version, live view fingerprint, normalised query, principal)`, or `()` when no registry view serves the request.
  - `prebuilt_read.admit_all(args) -> bool` (always `True`) and `prebuilt_read.etagged(route_key: str)` = `conditional(route_key, admit_all, inputs_fn=etag_inputs)`.
  - Dashboard excluded (its overlay changes with every quote), documented in `test_conditional_routes.py`'s `EXCLUDED`, which already lists it.

Why: spec § B4 (the view's fingerprint in place of the generation inputs, so a re-request of an unchanged view gets a 304; v249's background refreshes rely on it; Dashboard excluded or its overlay inputs in the tag — this plan excludes it), § B7.13 (the pinned ETag route set is extended in the same commit), § Testing B4 (304 on unchanged, 200 after a change). A tag keyed on the fingerprint holds on a hit and on a miss alike: both bodies are functions of the same fingerprinted inputs (V250-15's equality test), so a browser's copy from a miss may be revalidated after the row lands.

- [ ] **Step 1: Write the failing ETag tests**

Run `/replicate-prod-db` first unless this session already synced. Create `tests/admin_perf/test_prebuilt_etag.py`:

```python
"""v250 V250-17: fingerprint ETags on the prebuilt analytics routes (spec B4)."""
from __future__ import annotations

from datetime import datetime

import pytest
from werkzeug.datastructures import MultiDict

from swingbot import config
from swingbot.admin.api_v1 import cancel_precision, conditional as cond, prebuilt_read, single_flight
from swingbot.core.analytics import admin_snapshots, view_bodies
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.infra import store_generation
from swingbot.core.marketdata import fx_convert
from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf import golden_book as gb
from tests.admin_perf.analytics_endpoints import analytics_clock  # noqa: F401
from tests.store_seed import seed_store

URLS = ["/api/v1/analytics/performance", "/api/v1/analytics/equity-curve?ledger=weak",
        "/api/v1/analytics/by-dimension?dim=strategy", "/api/v1/analytics/heat-grid",
        "/api/v1/analytics/exit-quality", "/api/v1/analytics/variance-band", "/api/v1/cancel-precision"]
HEAT, STRATEGY = "/api/v1/analytics/heat-grid", "/api/v1/analytics/by-dimension?dim=strategy"


@pytest.fixture
def etag_on(golden_seed, analytics_clock, logged_in, monkeypatch):
    frames = gb.bars()
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: gb.FROZEN_NOW.date())
    monkeypatch.setattr(view_bodies, "bar_loader", lambda ticker: frames.get(ticker))
    monkeypatch.setattr(admin_snapshots, "SNAPSHOT_ROUTES",
                        admin_snapshots.SNAPSHOT_ROUTES | {"analytics.cancel_precision"})
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", True)
    single_flight.reset()
    cancel_precision.reset_memo()
    yield logged_in
    single_flight.reset()
    cancel_precision.reset_memo()


def _tag(response) -> str:
    assert response.status_code == 200, response.get_data(as_text=True)[:300]
    tag = response.headers.get("ETag")
    assert tag and tag.startswith('W/"'), dict(response.headers)
    assert response.headers["Cache-Control"] == cond.CACHE_CONTROL
    return tag


def _untagged(response) -> None:
    assert response.status_code in (200, 400), response.status_code
    assert "ETag" not in response.headers


@pytest.mark.parametrize("url", URLS)
def test_an_unchanged_view_answers_a_bodiless_304(etag_on, url):
    tag = _tag(etag_on.get(url))
    again = etag_on.get(url, headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.get_data() == b""
    assert again.headers["ETag"] == tag


def test_a_close_gives_a_200_with_a_new_tag(etag_on):
    tag = _tag(etag_on.get(HEAT))
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-etag-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    assert _tag(etag_on.get(HEAT, headers={"If-None-Match": tag})) != tag


def test_a_plan_change_moves_only_the_views_that_read_plans(etag_on):
    heat, strategy = _tag(etag_on.get(HEAT)), _tag(etag_on.get(STRATEGY))
    seed_store("plans", gb.plans() + ae.cancel_plans())     # terminal plans: the plans fingerprint
    assert etag_on.get(HEAT, headers={"If-None-Match": heat}).status_code == 304
    assert _tag(etag_on.get(STRATEGY, headers={"If-None-Match": strategy})) != strategy


def test_a_miss_tag_still_matches_once_the_row_has_landed(etag_on):
    tag = _tag(etag_on.get(HEAT))
    spec = next(s for s in pv.views() if s.key == "analytics.heat_grid")
    res = pv.build_view(spec)
    admin_snapshot_repo().put(spec.key, res.doc, res.inputs, stale_inputs=False,
                              computed_at=datetime.fromisoformat(res.inputs["computed_at"]))
    assert etag_on.get(HEAT, headers={"If-None-Match": tag}).status_code == 304


def test_a_304_opens_no_flight_and_builds_nothing(etag_on, monkeypatch):
    tag = _tag(etag_on.get(HEAT))

    def boom(*_a, **_kw):
        raise AssertionError("a 304 reached the build")
    monkeypatch.setattr(single_flight, "run", boom)
    monkeypatch.setattr(view_bodies, "heat_grid_body", boom)
    assert etag_on.get(HEAT, headers={"If-None-Match": tag}).status_code == 304


@pytest.mark.parametrize("url", ["/api/v1/analytics/performance?strategy=RSI",
                                 "/api/v1/analytics/by-dimension?dim=strategy&ledger=weak",
                                 "/api/v1/analytics/by-dimension", "/api/v1/analytics/variance-band?x=1"])
def test_a_request_no_view_serves_carries_no_tag(etag_on, url):
    _untagged(etag_on.get(url, headers={"If-None-Match": "*"}))


@pytest.mark.parametrize("setup", ["switch_off", "fresh"])
def test_a_bypassed_request_carries_no_tag(etag_on, monkeypatch, setup):
    headers = {"If-None-Match": "*"}
    if setup == "switch_off":
        monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    else:
        headers["X-Swingbot-Fresh"] = "1"
    _untagged(etag_on.get(HEAT, headers=headers))


def test_the_tag_ignores_the_store_snapshot_switch_and_listener(etag_on, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_STORE_SNAPSHOT", "off", raising=False)
    store_generation.set_connected(False)
    assert _tag(etag_on.get(HEAT))


def test_cancel_precision_outside_the_prebuilt_set_carries_no_tag(etag_on, monkeypatch):
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", False)
    monkeypatch.setattr(admin_snapshots, "SNAPSHOT_ROUTES",
                        admin_snapshots.SNAPSHOT_ROUTES - {"analytics.cancel_precision"})
    _untagged(etag_on.get("/api/v1/cancel-precision", headers={"If-None-Match": "*"}))


def test_etag_inputs_name_the_view_or_nothing(etag_on, admin_app):
    with admin_app.test_request_context("/api/v1/analytics/by-dimension?dim=dow"):
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict({"dim": "nope"})) == ()
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict()) == ()
        assert prebuilt_read.etag_inputs("analytics.journal", MultiDict()) == ()
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict({"dim": "dow"}))[0] == \
            "analytics.by_dimension"
```

In `tests/admin_perf/test_conditional_routes.py` replace the two pins and extend the module docstring with one sentence ("v250 V250-17 adds the prebuilt analytics views, tagged by their fingerprint; the Dashboard stays excluded because its overlay changes with every quote"):

```python
PREBUILT_ROUTE_KEYS = {
    "api_v1.analytics_performance": "analytics.performance",
    "api_v1.analytics_equity_curve": "analytics.equity_curve",
    "api_v1.analytics_by_dimension": "analytics.by_dimension",
    "api_v1.analytics_heat_grid": "analytics.heat_grid",
    "api_v1.analytics_exit_quality": "analytics.exit_quality",
    "api_v1.analytics_variance_band": "analytics.variance_band",
    "api_v1.cancel_precision": "analytics.cancel_precision",
}
ROUTE_KEYS = {"api_v1.list_trades": "trades", **PREBUILT_ROUTE_KEYS}
CONDITIONAL = set(ROUTE_KEYS)
```

`EXCLUDED` keeps `api_v1.dashboard` first; add the comment `# the Dashboard: live overlay, never tagged (v250 V250-17, spec B4)` above it.

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_conditional_routes.py -n 0 -q`
Expected: FAIL — `AttributeError: module 'swingbot.admin.api_v1.prebuilt_read' has no attribute 'etag_inputs'`, and `test_exactly_the_audited_views_are_conditional` names the seven missing endpoints.

- [ ] **Step 3: Thread `inputs_fn` through `conditional.py`**

Add a docstring paragraph: "v250: a view given `inputs_fn` is tagged from `inputs_fn(route_key, request.args)` instead (the prebuilt views' fingerprint, `prebuilt_read.etag_inputs`); it is eligible whenever `ADMIN_PREBUILT_VIEWS` is on and no `X-Swingbot-Fresh: 1` was sent, whatever the store-snapshot switch and listener say, and an empty tuple means no tag." Then:

```python
def _prebuilt_eligible() -> bool:
    from swingbot.admin.freshness import FRESH_HEADER
    from swingbot.core.analytics import fingerprints
    return fingerprints.prebuilt_on() and request.headers.get(FRESH_HEADER) != "1"


def _tag_inputs(route_key: str, args: MultiDict, inputs_fn) -> tuple | None:
    """The tuple the tag hashes, or None for no tag."""
    if inputs_fn is None:
        return etag_inputs(route_key, args) if _eligible() else None
    if not _prebuilt_eligible():
        return None
    return inputs_fn(route_key, args) or None
```

`compute_etag(route_key, args, inputs_fn=None)` hashes `_tag_inputs(...)` inside its existing `try` (a `None` returns `None`; any exception is still swallowed as `ops.admin.etag.compute`). `conditional(route_key, admit, *, inputs_fn=None)` passes `inputs_fn` to `compute_etag`; nothing else in the wrapper changes, so `trades` behaves exactly as before.

- [ ] **Step 4: Write `etag_inputs` in `prebuilt_read.py`**

Imports: `from swingbot.admin import build_identity`, `from swingbot.admin.api_v1 import conditional` (module; `conditional` does not import `prebuilt_read`), `from swingbot.core.analytics.aggregate import DIMENSIONS`, `from swingbot.core.analytics.scope import ScopeError, parse_scope, reject_unknown`. Constants: `_NO_ARG_ROUTES = frozenset({"analytics.variance_band", "analytics.cancel_precision"})`, `_SCOPED_ROUTES = frozenset({"analytics.performance", "analytics.equity_curve", "analytics.by_dimension", "analytics.heat_grid", "analytics.exit_quality"})`. Each function < 15:

```python
def _request_view(route_key: str, args) -> ViewSpec | None:
    """The registry view this request's route and query name, as the route resolves it."""
    if route_key in _NO_ARG_ROUTES:
        return None if args else prebuilt_views.view_for(route_key)
    if route_key not in _SCOPED_ROUTES:
        return None
    dim = (args.get("dim") or "").strip() if route_key == "analytics.by_dimension" else ""
    if route_key == "analytics.by_dimension" and dim not in DIMENSIONS:
        return None                      # view_for("", ...) would match the first dim's view
    try:
        reject_unknown(args, ("dim",) if dim else ())
        scope = parse_scope(args)
    except ScopeError:
        return None
    return prebuilt_views.view_for(route_key, scope=scope, variant=dim)


def etag_inputs(route_key: str, args) -> tuple:
    spec = _request_view(route_key, args)
    if spec is None:
        return ()
    return (route_key, build_identity.build_version(), live_view_fingerprint(spec),
            conditional.normalised_query(args), conditional._principal())
```

`admit_all(_args) -> bool` returns `True`; `etagged(route_key: str)` returns `conditional.conditional(route_key, admit_all, inputs_fn=etag_inputs)`. `build_version()` keeps a deploy that changes only admin-side code (outside `code_token()`'s directories) from answering 304 with an old body.

- [ ] **Step 5: Decorate the seven routes**

Insert `@prebuilt_read.etagged("<route key>")` between `@require_auth` and `@single_flight.flight` (Handoff 16's order) on `analytics_performance` (`"analytics.performance"`), `analytics_equity_curve` (`"analytics.equity_curve"`), `analytics_by_dimension` (`"analytics.by_dimension"`), `analytics_heat_grid` (`"analytics.heat_grid"`), `analytics_exit_quality` (`"analytics.exit_quality"`), `analytics_variance_band` (`"analytics.variance_band"`) in `analytics.py`, and `cancel_precision` (`"analytics.cancel_precision"`) in `cancel_precision.py`. The Dashboard gets none.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_conditional_routes.py tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_single_flight.py -n 0 -q`, then `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py` and `python scripts/dev/testrun.py file tests/admin_perf/test_trades_conditional_audit.py`
Expected: all PASS; every trades ETag test is unchanged. A 304 test that gets 200 twice with two tags means a GET moved a fingerprinted input or the clock reached `read_all` unfrozen: find the writer, never loosen the test. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/conditional.py swingbot/admin/api_v1/prebuilt_read.py swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_conditional_routes.py
git commit -m "feat(v250): fingerprint ETags and 304s on the prebuilt analytics routes"
```

