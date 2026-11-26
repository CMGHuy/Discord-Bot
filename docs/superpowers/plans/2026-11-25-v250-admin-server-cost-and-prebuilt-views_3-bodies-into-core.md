# v250 — Part 3: the prebuilt bodies move into core

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md)
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — Goal, Global Constraints, Parallelisation, the task ledger and the Handoff decisions live there and bind every task below.

Tasks: V250-8 (by-dimension and heat-grid bodies), V250-9 (variance-band, exit-quality and cancel-precision bodies), V250-10 (Dashboard ledger blocks and live overlay).

Why this part exists: the refresher may not import `swingbot.admin` (Global Constraints), so every body Phase B prebuilds must live in `swingbot/core/analytics/` before V250-12's registry can name it as a builder. Each task is a behaviour-preserving move: the routes keep parameter validation and call the core body; every characterization golden V250-1 recorded, and the eight frozen goldens, stay byte-identical. A failing golden means the code is fixed, never the golden.

State this part starts from (parts 1 and 2 merged): every analytics GET and `cancel-precision` carry `@single_flight.flight` above `@read_scope` (Handoff 16); `analytics._soak_for(strategy, plans=None)` and `analytics._plans_once()` exist (V250-3); `cancel_precision._interval` uses `week_cluster_bootstrap_sums` (V250-4); `variance_band._outer_p95s` is chunked (V250-5). None of that changes here: a moved body keeps calling the same core functions.

Every task runs in the plan's worktree (`.claude/worktrees/<plan worktree>`), never the main tree; every command below is run from that worktree's root.

# Phase B — bodies into core

### Task V250-8: By-dimension and heat-grid bodies move into core

**Model:** opus — splits two legacy functions (complexity 33 and 16) into helpers under 15 with five goldens held byte-identical.

**Files:**
- Create: `swingbot/core/analytics/view_bodies.py`
- Modify: `swingbot/admin/api_v1/analytics.py` (`_soak_for`; `_plans_once` removed; `analytics_by_dimension`, `analytics_heat_grid` bodies)
- Modify: `scripts/dev/complexity_baseline.json` (via `--update` only)
- Test: `tests/analytics/test_view_bodies_dimension.py` (create)

**Interfaces:**
- Consumes: `page_bodies._all_trades`, `.to_account_currency`, `.missing_count`, `scope.select/closed_only/echo` (exist); V250-3's `analytics._soak_for` and `_plans_once`.
- Produces (ledger contract, used by V250-12): `view_bodies.by_dimension_body(scope: BookScope, dim: str, *, all_raw: list[dict] | None = None, plans: list | None = None) -> dict`; `view_bodies.heat_grid_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict`; `view_bodies.soak_for(strategy: str, plans: list) -> tuple[dict, Any]`. `analytics._soak_for(strategy, plans=None)` stays as a thin alias (`analytics_soak` and `tests/admin/test_v144_pooled_readers.py` call it). `by_dimension_body` raises `ValueError` on a `dim` outside `aggregate.DIMENSIONS`; the route still validates first and answers 400.

Rules: today's route code, regrouped into helpers only. by-dimension still converts before `select`; heat-grid converts nothing. Lazy imports stay inside the function that needs them, so the patches tests use (`strategy_soak.soak_verdict`, `registry.get_badge`) keep working. Key order stays as today.

- [ ] **Step 1: Write the failing tests**

Create `tests/analytics/test_view_bodies_dimension.py`:

```python
"""v250 V250-8: by-dimension and heat-grid bodies live in core, reading only what they are given."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from swingbot.core.analytics import page_bodies, view_bodies
from swingbot.core.analytics.aggregate import MIN_CELL_N
from swingbot.core.analytics.scope import BookScope
from swingbot.core.market.strategy_types import HORIZONS, live_horizons
from swingbot.core.tracking.performance import primary_strategy_label

H = list(HORIZONS)


def _trade(n, *, strategy="RSI Divergence", horizon="1m", status="win", exit_price=110.0):
    return {"id": f"t{n:04d}", "ticker": "AAPL", "strategy": strategy, "source": "strategy",
            "horizon_key": horizon, "direction": "bullish", "status": status, "ledger": "main",
            "entry": 100.0, "stop_loss": 95.0, "exit_price": exit_price, "shares": 10,
            "realized_pnl_amount": round((exit_price - 100.0) * 10, 2), "legs": [],
            "opened_at": "2026-08-01T10:00:00+00:00",
            "closed_at": f"2026-08-{1 + n % 28:02d}T15:00:00+00:00"}


def _plan(strategy, origin=None):
    return SimpleNamespace(source="strategy", strategy=strategy, origin=origin)


@pytest.fixture
def isolated(monkeypatch):
    """No store, registry, soak or FX read unless a test opts back in."""
    from swingbot.core.planning.plan_store import PlanStore
    from swingbot.core.tracking.performance import TradeLog
    monkeypatch.setattr(TradeLog, "get_trades", lambda *a, **k: pytest.fail("all_raw was given"))
    monkeypatch.setattr(PlanStore, "all", lambda self: pytest.fail("plans were given"))
    monkeypatch.setattr(page_bodies, "to_account_currency",
                        lambda rows: [{**r, "fx_missing": False} for r in rows])
    monkeypatch.setattr("swingbot.core.backtesting.registry.get_badge",
                        lambda kind, name: SimpleNamespace(status="WEAK"))
    monkeypatch.setattr("swingbot.core.edge.strategy_soak.soak_verdict",
                        lambda plans, badge: {"pass": bool(plans), "n_closed": len(plans),
                                              "clauses": []})
    return monkeypatch


def test_core_bodies_never_import_admin_or_refresher():
    tree = ast.parse(Path("swingbot/core/analytics/view_bodies.py").read_text(encoding="utf-8"))
    names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
             for alias in node.names]
    names += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not [n for n in names if n.startswith(("swingbot.admin", "swingbot.refresher"))]


def test_by_strategy_reads_only_what_it_is_given(isolated):
    book = [_trade(i, strategy="A") for i in range(3)] + [_trade(10 + i, strategy="B") for i in range(2)]
    plans = [_plan("A"), _plan("A"), _plan("A", origin="next_session"), _plan("B")]
    body = view_bodies.by_dimension_body(BookScope(), "strategy", all_raw=book, plans=plans)
    labels = [primary_strategy_label(t) for t in book]
    assert [r["key"] for r in body["rows"]] == sorted(set(labels), key=lambda k: (-labels.count(k), k))
    assert {r["badge"] for r in body["rows"]} == {"WEAK"}
    assert body["n"] == 5 and body["fx_missing_count"] == 0 and body["min_cell_n"] == MIN_CELL_N
    assert body["as_of"] == max(t["closed_at"][:10] for t in book)


def test_strategy_rows_load_plans_once_when_not_given(isolated):
    from swingbot.core.planning.plan_store import PlanStore
    calls = []
    isolated.setattr(PlanStore, "all", lambda self: calls.append(1) or [_plan("A")])
    book = [_trade(1, strategy="A"), _trade(2, strategy="B"), _trade(3, strategy="C")]
    view_bodies.by_dimension_body(BookScope(), "strategy", all_raw=book)
    assert len(calls) == 1


def test_a_non_strategy_dimension_never_loads_plans(isolated):
    body = view_bodies.by_dimension_body(BookScope(), "direction", all_raw=[_trade(1)])
    assert [r["key"] for r in body["rows"]] == ["bullish"]
    assert "soak" not in body["rows"][0] and "badge" not in body["rows"][0]


def test_horizon_rows_follow_horizon_order_and_drop_unknown_keys(isolated):
    book = [_trade(1, horizon=H[2]), _trade(2, horizon="bogus"), _trade(3, horizon=H[0])]
    body = view_bodies.by_dimension_body(BookScope(), "horizon", all_raw=book)
    assert [r["key"] for r in body["rows"]] == [H[0], H[2]]
    assert body["as_of"] == max(book[0]["closed_at"][:10], book[2]["closed_at"][:10])


def test_rates_are_null_under_the_cell_floor_and_set_at_it(isolated):
    book = [_trade(i, strategy="A", status="win" if i % 2 else "loss",
                   exit_price=110.0 if i % 2 else 95.0) for i in range(MIN_CELL_N)]
    book.append(_trade(500, strategy="B"))
    rows = view_bodies.by_dimension_body(BookScope(), "direction", all_raw=book)["rows"]
    assert rows[0]["exp_r"] is not None and rows[0]["win_rate"] is not None
    by_key = {r["key"]: r for r in view_bodies.by_dimension_body(
        BookScope(), "strategy", all_raw=book, plans=[])["rows"]}
    thin = by_key[primary_strategy_label(book[-1])]
    assert thin["exp_r"] is None and thin["win_rate"] is None
    assert thin["soak"] is None                      # n_closed 0


def test_an_unknown_dimension_is_a_value_error(isolated):
    with pytest.raises(ValueError):
        view_bodies.by_dimension_body(BookScope(), "nope", all_raw=[])


def test_heat_grid_folds_thin_strategies_and_reads_only_what_it_is_given(isolated):
    cols = list(live_horizons())
    book = [_trade(i, strategy="A", horizon=cols[0]) for i in range(MIN_CELL_N)]
    book += [_trade(900, strategy="B", horizon=cols[0]), _trade(901, strategy="C", horizon="bogus")]
    body = view_bodies.heat_grid_body(BookScope(), all_raw=book)
    assert body["rows"] == [primary_strategy_label(book[0])] and body["cols"] == cols
    assert len(body["cells"]) == len(cols)
    assert (body["cells"][0]["r"], body["cells"][0]["c"], body["cells"][0]["n"]) == (0, 0, MIN_CELL_N)
    assert body["cells"][0]["win_rate"] == 100.0
    assert body["folded"]["n_strategies"] == 1
    assert body["folded"]["cells"][0]["n"] == 1 and body["folded"]["cells"][0]["exp_r"] is None
    assert body["n"] == len(book)


def test_soak_for_keeps_regular_strategy_plans_only(isolated):
    seen = {}
    isolated.setattr("swingbot.core.edge.strategy_soak.soak_verdict",
                     lambda plans, badge: seen.setdefault("plans", plans))
    plans = [_plan("A"), _plan("A", origin="next_session"), _plan("B"),
             SimpleNamespace(source="confluence", strategy="A", origin=None)]
    _verdict, badge = view_bodies.soak_for("A", plans)
    assert seen["plans"] == [plans[0]] and badge.status == "WEAK"
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_view_bodies_dimension.py -q`
Expected: FAIL at collection, `ImportError: cannot import name 'view_bodies'`.

- [ ] **Step 3: Write the core module**

Create `swingbot/core/analytics/view_bodies.py`:

```python
"""v250 (spec § B2, § B7): request bodies Phase B also prebuilds, moved unchanged from
the admin routes (the refresher may not import ``swingbot.admin``). Scope and first reads
arrive as arguments; routes validate parameters, V250-12's registry builds from here.
Nothing here imports the admin package or the refresher."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from swingbot.core.analytics import page_bodies
from swingbot.core.analytics.scope import BookScope, closed_only, echo, select
from swingbot.core.tracking.performance import TradeLog

#: by-dimension's rate fields, in body order: key -> `metrics` function name.
_RATES: tuple[tuple[str, str], ...] = (
    ("exp_r", "expectancy_r"), ("win_rate", "win_rate"), ("profit_factor", "profit_factor"),
    ("avg_win_r", "avg_win_r"), ("avg_loss_r", "avg_loss_r"),
)


def _book(all_raw: list[dict] | None) -> list[dict]:
    """The caller's already-read book, else every trade in every ledger."""
    return page_bodies._all_trades(TradeLog()) if all_raw is None else all_raw


def soak_for(strategy: str, plans: list) -> tuple[dict, Any]:
    """The strategy's soak verdict and badge over the regular strategy plans in ``plans``."""
    from swingbot.core.backtesting.registry import get_badge
    from swingbot.core.edge.strategy_soak import soak_verdict
    from swingbot.core.tracking.origin import is_regular
    picked = [plan for plan in plans
              if plan.source == "strategy" and plan.strategy == strategy and is_regular(plan)]
    badge = get_badge("strategy", strategy)
    return soak_verdict(picked, badge), badge


def _plans_once(plans: list | None) -> Callable[[], list]:
    """``plans``, else ``PlanStore().all()`` read on first call only (V250-3)."""
    box: list[list] = [] if plans is None else [plans]

    def load() -> list:
        if not box:
            from swingbot.core.planning.plan_store import PlanStore
            box.append(PlanStore().all())
        return box[0]

    return load


def _dimension_groups(scoped: list[dict], dim: str) -> dict:
    from swingbot.core.analytics.aggregate import group_by
    from swingbot.core.market.strategy_types import HORIZONS
    from swingbot.core.tracking.performance import primary_strategy_label
    if dim == "strategy":            # the real per-trade label, as before
        groups: dict[str, list[dict]] = {}
        for t in scoped:
            groups.setdefault(primary_strategy_label(t), []).append(t)
        return groups
    if dim == "horizon":
        return {k: v for k, v in group_by(scoped, dim).items() if k in HORIZONS}
    return group_by(scoped, dim)


def _dimension_keys(groups: dict, dim: str) -> list:
    from swingbot.core.market.strategy_types import HORIZONS
    if dim == "horizon":
        order = {h: i for i, h in enumerate(HORIZONS)}
        return sorted(groups, key=lambda k: order.get(k, len(order)))
    if dim == "month":
        return sorted(groups)
    return sorted(groups, key=lambda k: (-len(groups[k]), str(k)))


def _dimension_row(key, trades: list[dict]) -> dict:
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.analytics.risk_metrics import max_drawdown_r
    ordered = sorted(trades, key=lambda t: t.get("closed_at") or "")
    rs = [r for t in ordered if (r := m.r_multiple(t)) is not None]
    thin = len(trades) < MIN_CELL_N
    return {
        "key": str(key), "n": len(trades),
        "wins": sum(1 for t in trades if t.get("status") == "win"),
        "losses": sum(1 for t in trades if t.get("status") == "loss"),
        **{field: None if thin else getattr(m, fn)(trades) for field, fn in _RATES},
        "total_r": (round(sum(rs), 4) if rs else None),
        "total_pnl": round(sum(float(t.get("realized_pnl_amount") or 0.0) for t in trades), 2),
        "max_drawdown_r": max_drawdown_r(rs),
    }


def _soak_cell(strategy: str, plans: list) -> dict | None:
    verdict, _ = soak_for(strategy, plans)
    return {"pass": verdict["pass"], "n_closed": verdict["n_closed"],
            "clauses": verdict["clauses"]} if verdict["n_closed"] else None


def by_dimension_body(scope: BookScope, dim: str, *, all_raw: list[dict] | None = None,
                      plans: list | None = None) -> dict:
    """``/analytics/by-dimension``'s body (the route's docstring states the contract)."""
    from swingbot.core.analytics.aggregate import DIMENSIONS, MIN_CELL_N
    from swingbot.core.backtesting.registry import get_badge
    if dim not in DIMENSIONS:
        raise ValueError(f"dim must be one of {list(DIMENSIONS)}, got {dim!r}")
    scoped = select(page_bodies.to_account_currency(closed_only(_book(all_raw))), scope)
    groups = _dimension_groups(scoped, dim)
    load_plans = _plans_once(plans)
    rows = []
    for key in _dimension_keys(groups, dim):
        row = _dimension_row(key, groups[key])
        if dim == "strategy":
            row["badge"] = get_badge("strategy", key).status
            row["soak"] = _soak_cell(key, load_plans())
        rows.append(row)
    dated = [t["closed_at"][:10] for trades in groups.values() for t in trades if t.get("closed_at")]
    return {"rows": rows, "as_of": max(dated) if dated else None,
            "min_cell_n": MIN_CELL_N, "fx_missing_count": page_bodies.missing_count(scoped),
            **echo(scope, len(scoped))}


def _heat_cell(trades: list[dict]) -> dict:
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    thin = len(trades) < MIN_CELL_N
    return {"n": len(trades),
            "exp_r": None if thin else m.expectancy_r(trades),
            "win_rate": None if thin else m.win_rate(trades)}


def _by_strategy(scoped: list[dict]) -> dict[str, list[dict]]:
    from swingbot.core.market.strategy_types import HORIZONS
    from swingbot.core.tracking.performance import primary_strategy_label
    by_strategy: dict[str, list[dict]] = {}
    for trade in scoped:
        if trade.get("horizon_key") in HORIZONS:
            by_strategy.setdefault(primary_strategy_label(trade), []).append(trade)
    return by_strategy


def _in_column(trades: list[dict], horizon: str) -> list[dict]:
    return [trade for trade in trades if trade.get("horizon_key") == horizon]


def _folded(by_strategy: dict[str, list[dict]], fat: list[str], cols: list[str]) -> dict:
    names = [strategy for strategy in by_strategy if strategy not in fat]
    trades = [trade for strategy in names for trade in by_strategy[strategy]]
    return {"n_strategies": len(names),
            "cells": [{"c": column, **_heat_cell(_in_column(trades, horizon))}
                      for column, horizon in enumerate(cols)]}


def heat_grid_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/heat-grid``'s body (the route's docstring states the contract)."""
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.market.strategy_types import live_horizons
    scoped = select(closed_only(_book(all_raw)), scope)
    cols = list(live_horizons())
    by_strategy = _by_strategy(scoped)
    fat = sorted((s for s, trades in by_strategy.items() if len(trades) >= MIN_CELL_N),
                 key=lambda s: (-len(by_strategy[s]), s))
    cells = [{"r": row, "c": column, **_heat_cell(_in_column(by_strategy[strategy], horizon))}
             for row, strategy in enumerate(fat) for column, horizon in enumerate(cols)]
    return {"rows": fat, "cols": cols, "cells": cells,
            "folded": _folded(by_strategy, fat, cols), "min_cell_n": MIN_CELL_N,
            **echo(scope, len(scoped))}
```

- [ ] **Step 4: Point the routes at it**

In `swingbot/admin/api_v1/analytics.py`:

1. Change `from swingbot.core.analytics import admin_snapshots, page_bodies` to `from swingbot.core.analytics import admin_snapshots, page_bodies, view_bodies`.
2. Replace V250-3's `_soak_for` with the alias below and delete V250-3's `_plans_once` (its only caller moves to core):

```python
def _soak_for(strategy: str, plans: list | None = None):
    """v250: alias of ``view_bodies.soak_for``; None loads every plan here."""
    if plans is None:
        from swingbot.core.planning.plan_store import PlanStore
        plans = PlanStore().all()
    return view_bodies.soak_for(strategy, plans)
```

3. Keep `analytics_by_dimension`'s decorators and its whole docstring; replace everything after the docstring with:

```python
    from swingbot.core.analytics.aggregate import DIMENSIONS

    scope = _scope(extra=("dim",))
    dim = (request.args.get("dim") or "").strip()
    if dim not in DIMENSIONS:
        raise ApiError("invalid", f"dim must be one of {list(DIMENSIONS)}, got {dim!r}", 400)
    return jsonify(view_bodies.by_dimension_body(scope, dim))
```

4. Keep `analytics_heat_grid`'s decorators and docstring; replace everything after the docstring with:

```python
    return jsonify(view_bodies.heat_grid_body(_scope()))
```

5. `git grep -n "_plans_once" swingbot/ tests/` must match only `view_bodies.py`; if `tests/admin_perf/test_analytics_loads.py` names `analytics._plans_once`, repoint it to `view_bodies._plans_once` and commit it with the routes.

- [ ] **Step 5: Run the new tests**

Run: `python -m pytest tests/analytics/test_view_bodies_dimension.py -q`
Expected: PASS (9 tests).

- [ ] **Step 6: Prove every body is unchanged**

Run `/replicate-prod-db` first unless this session already synced.
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_loads.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py`
Run: `python -m pytest tests/admin/test_api_v1_analytics.py tests/admin/test_api_analytics.py tests/admin/test_v144_pooled_readers.py tests/admin/test_api_v1_money.py -q`
Expected: PASS, `0 failed`, `0 xfailed`. A failing golden means the code is fixed, never the golden.

- [ ] **Step 7: Complexity gate and baseline shrink**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass; every function in `view_bodies.py` under 15.
Run: `python scripts/dev/complexity_gate.py --update`
Run: `git diff scripts/dev/complexity_baseline.json`
Expected: only the `analytics_by_dimension` (33) and `analytics_heat_grid` (16) lines removed; on any other change restore the file and remove just those two lines by hand.

- [ ] **Step 8: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add swingbot/core/analytics/view_bodies.py tests/analytics/test_view_bodies_dimension.py
git commit -m "refactor(v250): by-dimension and heat-grid bodies live in core (V250-8)"
git add swingbot/admin/api_v1/analytics.py scripts/dev/complexity_baseline.json
git commit -m "refactor(v250): analytics routes call the core by-dimension and heat-grid bodies (V250-8)"
```

### Task V250-9: Variance-band, exit-quality and cancel-precision bodies move into core

**Model:** sonnet — three short, already-pure route bodies move behind the established `view_bodies` pattern; the patchable seams stay where the tests and V250-1's fixture expect them.

**Files:**
- Modify: `swingbot/core/analytics/view_bodies.py` (append)
- Modify: `swingbot/admin/api_v1/analytics.py` (`analytics_variance_band`, `analytics_exit_quality` bodies)
- Modify: `swingbot/admin/api_v1/cancel_precision.py` (`_bar_loader` delegates; the route calls the core body)
- Modify: `tests/admin/test_api_v1_cancel_precision.py` (patch target only, and only if Step 6 shows a moved target; expected: no change)
- Test: `tests/analytics/test_view_bodies_misc.py` (create)

**Interfaces:**
- Consumes: V250-8's `view_bodies._book(all_raw)`; `variance_band.variance_band(closed)`, `cancel_precision.precision_payload(plans, loader, *, generated_at)`, `exit_quality`, `metrics`, `JournalStore` (exist).
- Produces (ledger contract, used by V250-12): `view_bodies.variance_band_body(*, all_raw: list[dict] | None = None) -> dict`; `view_bodies.exit_quality_body(scope: BookScope | None = None, *, all_raw: list[dict] | None = None) -> dict` (no argument = the default scope, `BookScope()`, which equals `parse_scope({})`); `view_bodies.cancel_precision_body(*, generated_at: str, plans: list[dict] | None = None, loader: Callable | None = None) -> dict`; `view_bodies.bar_loader(ticker: str)`.
- Additive to the ledger signatures: `exit_quality_body`'s optional `scope`/`all_raw` and `cancel_precision_body`'s optional `plans`/`loader`. Every ledger call shape (`exit_quality_body()`, `cancel_precision_body(generated_at=...)`) still works; the extra parameters let the routes keep their seams.

Seams that must keep working: `analytics._closed_book` (monkeypatched by `tests/admin/test_api_v1_analytics_variance_band.py` and V250-1's `analytics_seed`) stays in the admin module and the route passes its result in as `all_raw`; `cancel_precision._bar_loader` (monkeypatched by the cancel-precision tests and `analytics_seed`) stays in the admin module, is looked up at call time and passed in as `loader`; `cancel_precision._MEMO`/`_memo_key`/`reset_memo` are unchanged. `variance_band_body` applies `closed_only` itself (idempotent on `_closed_book()`'s already-closed list), so the refresher can pass the raw book.

- [ ] **Step 1: Write the failing tests**

Create `tests/analytics/test_view_bodies_misc.py`:

```python
"""v250 V250-9: variance-band, exit-quality and cancel-precision bodies in core."""
from __future__ import annotations

import pytest

from swingbot.core.analytics import view_bodies
from swingbot.core.analytics.scope import BookScope
from tests.analytics.test_view_bodies_dimension import _trade


@pytest.fixture
def no_trade_log(monkeypatch):
    from swingbot.core.tracking.performance import TradeLog
    monkeypatch.setattr(TradeLog, "get_trades", lambda *a, **k: pytest.fail("all_raw was given"))
    return monkeypatch


def test_variance_band_gets_the_closed_book_only(no_trade_log):
    seen = {}
    no_trade_log.setattr("swingbot.core.analytics.variance_band.variance_band",
                         lambda closed: seen.setdefault("ids", [t["id"] for t in closed]) and {"ok": 1})
    book = [_trade(1), {**_trade(2), "status": "open", "closed_at": None},
            {**_trade(3), "ledger": "weak", "status": "closed"}]
    assert view_bodies.variance_band_body(all_raw=book) == {"ok": 1}
    assert seen["ids"] == ["t0001", "t0003"]                  # every ledger, no open trade


def test_variance_band_reads_the_book_when_not_given(monkeypatch):
    from swingbot.core.tracking.performance import TradeLog
    calls = []
    monkeypatch.setattr(TradeLog, "get_trades",
                        lambda self, **k: calls.append(k) or [_trade(1)])
    monkeypatch.setattr("swingbot.core.analytics.variance_band.variance_band", lambda closed: closed)
    assert [t["id"] for t in view_bodies.variance_band_body()] == ["t0001"]
    assert calls == [{"status": None, "limit": None, "ledger": None}]


def _entries(*trade_ids):
    return [{"trade_id": tid, "mfe_r": 1.5, "mae_r": -0.4, "r_realized": 1.0} for tid in trade_ids]


def _coverage(entries):
    from swingbot.core.analytics import exit_quality as eq
    return eq.coverage(entries)


def test_exit_quality_joins_journal_entries_to_the_scoped_trades(no_trade_log):
    from swingbot.core.analytics.journal import JournalStore
    no_trade_log.setattr(JournalStore, "entries",
                         lambda self, cohort=None: _entries("t0001", "t0002", "other"))
    book = [_trade(1), _trade(2, status="loss", exit_price=95.0),
            {**_trade(3), "ledger": "weak"}, {**_trade(4), "status": "open", "closed_at": None}]
    body = view_bodies.exit_quality_body(all_raw=book)
    assert body["n"] == 2 and body["scope"]["ledger"] == "main"      # default scope: main ledger
    assert len(body["hold_points"]) <= 2
    assert body["coverage"] == _coverage(_entries("t0001", "t0002"))      # "other" dropped
    assert set(body) >= {"exit_reasons", "unmapped_reasons", "hold_by_outcome", "hold_points",
                         "efficiency", "mae", "scatter", "coverage", "excursion", "min_cell_n"}


def test_exit_quality_follows_the_scope_it_is_given(no_trade_log):
    from swingbot.core.analytics.journal import JournalStore
    no_trade_log.setattr(JournalStore, "entries", lambda self, cohort=None: [])
    book = [_trade(1), {**_trade(3), "ledger": "weak"}]
    assert view_bodies.exit_quality_body(BookScope(ledger="both"), all_raw=book)["n"] == 2
    assert view_bodies.exit_quality_body(BookScope(ledger="weak"), all_raw=book)["n"] == 1


def test_cancel_precision_forwards_what_it_is_given(monkeypatch):
    from swingbot.core.planning.plan_store import PlanStore
    monkeypatch.setattr(PlanStore, "records", lambda self: pytest.fail("plans were given"))
    seen = {}

    def payload(plans, loader, *, generated_at):
        seen.update(plans=plans, loader=loader, generated_at=generated_at)
        return {"generated_at": generated_at}

    monkeypatch.setattr("swingbot.core.analytics.cancel_precision.precision_payload", payload)
    loader = lambda ticker: None  # noqa: E731
    body = view_bodies.cancel_precision_body(generated_at="G", plans=[{"plan_id": "p"}], loader=loader)
    assert body == {"generated_at": "G"}
    assert seen == {"plans": [{"plan_id": "p"}], "loader": loader, "generated_at": "G"}


def test_cancel_precision_defaults_to_the_plan_store_and_the_core_loader(monkeypatch):
    from swingbot.core.planning.plan_store import PlanStore
    calls = []
    monkeypatch.setattr(PlanStore, "records", lambda self: calls.append(1) or [{"plan_id": "p"}])
    seen = {}
    monkeypatch.setattr("swingbot.core.analytics.cancel_precision.precision_payload",
                        lambda plans, loader, *, generated_at: seen.update(loader=loader) or {})
    view_bodies.cancel_precision_body(generated_at="G")
    assert calls == [1] and seen["loader"] is view_bodies.bar_loader


def test_bar_loader_skips_spot_metals_and_reads_daily_bars(monkeypatch):
    from swingbot.core.marketdata import daily_delta
    sentinel = object()
    monkeypatch.setattr(daily_delta, "read_daily",
                        lambda ticker: pytest.fail("spot metal read") if ticker == "XAUUSD" else sentinel)
    assert view_bodies.bar_loader("XAUUSD") is None
    assert view_bodies.bar_loader("AAPL") is sentinel
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_view_bodies_misc.py -q`
Expected: FAIL, `AttributeError: module 'swingbot.core.analytics.view_bodies' has no attribute 'variance_band_body'` (and the same for the other three names).

- [ ] **Step 3: Append the bodies to the core module**

Append to `swingbot/core/analytics/view_bodies.py`:

```python
def variance_band_body(*, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/variance-band``'s body (v175): the whole closed book, every ledger, no
    scope -- the band does not follow the Analytics scope bar."""
    from swingbot.core.analytics import variance_band as vb
    return vb.variance_band(closed_only(_book(all_raw)))


def exit_quality_body(scope: BookScope | None = None, *, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/exit-quality``'s body (spec v94 D8; the route's docstring states the
    contract). No scope = the default view, ``BookScope()``."""
    from swingbot.core.analytics import exit_quality as eq
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.analytics.journal import JournalStore
    from swingbot.core.tracking.origin import ALL
    scope = BookScope() if scope is None else scope
    scoped = select(closed_only(_book(all_raw)), scope)
    # Observations for the strip plot, capped so a long-lived book cannot turn an
    # analytics view into a bulk export.
    hold_points = [
        {"outcome": m.resolve_outcome(trade), "days": round(days, 4)}
        for trade in scoped
        if (days := m._holding_days(trade)) is not None
    ][:2000]
    ids = {trade.get("id") for trade in scoped}
    entries = [entry for entry in JournalStore().entries(cohort=ALL) if entry.get("trade_id") in ids]
    # v228: aggregates use trusted entries only; coverage describes every scoped entry.
    trusted = [entry for entry in entries if eq.is_trusted(entry)]
    return {"exit_reasons": m.exit_reason_split(scoped),
            "unmapped_reasons": m.unmapped_exit_reasons(scoped),
            "hold_by_outcome": m.hold_by_outcome(scoped),
            "hold_points": hold_points,
            "efficiency": eq.efficiency_histogram(trusted),
            "mae": eq.mae_histogram(trusted),
            "scatter": eq.mfe_mae_points(trusted),
            "coverage": eq.coverage(entries),
            "excursion": eq.excursion_summary(entries),
            "min_cell_n": MIN_CELL_N,
            **echo(scope, len(scoped))}


def bar_loader(ticker: str):
    """Daily bars for cancel-precision's replay (v188): ``daily_delta.read_daily``, which
    follows the scan's Alpaca/yfinance basis; spot metals have no file."""
    from swingbot.core.marketdata import daily_delta, spot_metals
    if spot_metals.is_spot_metal(ticker):
        return None
    return daily_delta.read_daily(ticker)


def cancel_precision_body(*, generated_at: str, plans: list[dict] | None = None,
                          loader: Callable | None = None) -> dict:
    """``/cancel-precision``'s body (v188). ``plans`` defaults to ``PlanStore().records()``
    and ``loader`` to ``bar_loader``; the admin route passes its patchable seams."""
    from swingbot.core.analytics.cancel_precision import precision_payload
    if plans is None:
        from swingbot.core.planning.plan_store import PlanStore
        plans = PlanStore().records()
    return precision_payload(plans, bar_loader if loader is None else loader,
                             generated_at=generated_at)
```

- [ ] **Step 4: Point the routes at it**

In `swingbot/admin/api_v1/analytics.py`, keep both routes' decorators and docstrings and replace what follows each docstring.

`analytics_exit_quality`:

```python
    return jsonify(view_bodies.exit_quality_body(_scope()))
```

`analytics_variance_band` (`_closed_book` stays exactly as it is):

```python
    if request.args:
        raise ApiError("invalid", f"unknown parameter {sorted(request.args)[0]!r}; allowed: []", 400)
    return jsonify(view_bodies.variance_band_body(all_raw=_closed_book()))
```

In `swingbot/admin/api_v1/cancel_precision.py`, add `from swingbot.core.analytics import view_bodies` after `from flask import jsonify, request`, replace `_bar_loader` with:

```python
def _bar_loader(ticker: str):
    """The route's patchable seam (tests, V250-1's fixture); v250: ``view_bodies.bar_loader``."""
    return view_bodies.bar_loader(ticker)
```

and in the route replace the lazy `precision_payload` import and the compute with:

```python
    key = _memo_key()
    if key not in _MEMO:
        payload = view_bodies.cancel_precision_body(
            generated_at=dt.datetime.now(dt.timezone.utc).isoformat(),
            plans=_load_plans(), loader=_bar_loader)
        _MEMO.clear()
        _MEMO[key] = payload
    return jsonify(_MEMO[key])
```

`_bar_loader` is passed by global-name lookup at call time, so a test's `monkeypatch.setattr(module, "_bar_loader", ...)` still reaches the replay. Update the module docstring's first paragraph to end: "The body lives in `core/analytics/view_bodies.py` (v250) so the refresher can prebuild it."

- [ ] **Step 5: Run the new tests**

Run: `python -m pytest tests/analytics/test_view_bodies_misc.py tests/analytics/test_view_bodies_dimension.py -q`
Expected: PASS.

- [ ] **Step 6: Prove every body is unchanged**

Run `/replicate-prod-db` first unless this session already synced.
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_single_flight.py`
Run: `python -m pytest tests/admin/test_api_v1_cancel_precision.py tests/admin/test_api_v1_analytics_variance_band.py tests/admin/test_api_v1_analytics.py -q`
Run: `python -m pytest tests/analytics/test_cancel_precision.py tests/analytics/test_cancel_precision_resampling.py tests/analytics/test_variance_band_resampling.py -q`
Expected: PASS everywhere, `0 failed`, `0 xfailed`; the `analytics_variance_band`, `analytics_exit_quality` and `cancel_precision` goldens match (band edges and `generated_at` masked as V250-1 recorded them). If a cancel-precision test fails because it patched a name that moved (only `precision_payload` inside the route could), change that test's patch target to `swingbot.core.analytics.cancel_precision.precision_payload` and nothing else in the test. A failing golden means the code is fixed, never the golden.

- [ ] **Step 7: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass; the four new functions and the three changed routes well under 15, no baseline entry grows.

- [ ] **Step 8: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add swingbot/core/analytics/view_bodies.py tests/analytics/test_view_bodies_misc.py
git commit -m "refactor(v250): variance-band, exit-quality and cancel-precision bodies live in core (V250-9)"
git add swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py
git commit -m "refactor(v250): routes call the core variance-band, exit-quality and cancel-precision bodies (V250-9)"
```

Add `tests/admin/test_api_v1_cancel_precision.py` to the second commit only if Step 6 changed it.

### Task V250-10: Dashboard splits into stored ledger blocks and a live overlay

**Model:** opus — exact float sums across a stored/live split under two frozen goldens.

**Files:**
- Create: `swingbot/core/analytics/dashboard_ledger.py`
- Modify: `swingbot/admin/api_v1/dashboard.py`
- Modify: `tests/admin/test_api_v1_dashboard.py` (two tests of the deleted stats path removed)
- Test: `tests/analytics/test_dashboard_ledger.py` (create), `tests/admin_perf/test_dashboard_compose.py` (create)

**Interfaces:**
- Produces: the ledger row's names exactly; `live_overlay` gains a keyword-only `window` (for `range`); core helpers as in Step 4.

Decisions: **Handoff 11** -- realized and expectancy are order-dependent float sums over closed trades and open trades' banked legs, so blocks store legs, never sums; `compose` merges both back into book order. **Handoff 7** -- `stats` was never returned and reads no market data: deleted with `_scope_trades`.

- [ ] **Step 1: Write the failing core tests**

Create `tests/analytics/test_dashboard_ledger.py`:

```python
"""v250 V250-10: Dashboard ledger blocks."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from swingbot.core.analytics import dashboard_ledger as dl
from swingbot.core.analytics import metrics as m
from swingbot.core.analytics import page_bodies
from swingbot.core.marketdata import fx_convert
from swingbot.core.tracking.performance import expand_realized_legs

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
TODAY, YESTERDAY = "2026-11-04T10:00:00+00:00", "2026-11-03T10:00:00+00:00"
LATE = "2026-11-04T23:30:00+00:00"                 # 5 November in Berlin
ALL = lambda _stamp: True  # noqa: E731


def _t(tid, day, *, status="win", closed_at=TODAY, exit_price=101.0, amount=10.0,
       ticker="AAPL", ledger="main", legs=()):
    return {"id": tid, "ticker": ticker, "direction": "bullish", "entry": 100.0,
            "stop_loss": 90.0, "exit_price": exit_price, "shares": 10, "status": status,
            "opened_at": f"2026-10-{day:02d}T10:00:00+00:00", "closed_at": closed_at,
            "realized_pnl_amount": amount, "ledger": ledger, "legs": list(legs), "plan_id": None}


def _book():
    runner = _t("B", 2, status="open", closed_at=None, exit_price=None, amount=None,
                legs=[{"fraction": 0.5, "exit_price": 110.0, "r": 1.0, "closed_at": TODAY}])
    return [_t("A", 1), runner, _t("C", 3, status="loss", exit_price=97.0, amount=-30.0),
            _t("D", 4, exit_price=102.0, amount=20.0, ticker="ASML.AS"),
            _t("E", 5, closed_at=YESTERDAY, exit_price=103.0), _t("W", 6, ledger="weak")]


@pytest.fixture(autouse=True)
def fake_fx(monkeypatch):
    def convert(rows):          # ASML.AS has no rate
        return [{**r, "fx_missing": r["ticker"] == "ASML.AS",
                 "realized_pnl_amount": None if r["ticker"] == "ASML.AS" else r["realized_pnl_amount"]}
                for r in rows]
    monkeypatch.setattr(page_bodies, "to_account_currency", convert)
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: NOW.date())


def _ids(legs):
    return [(leg["id"], leg["i"]) for leg in legs]


def test_blocks_hold_only_trades_that_are_no_longer_open():
    block = dl.ledger_blocks("all", all_raw=_book(), now=NOW)
    assert block["mode"] == "all"
    assert _ids(block["main"]) == [("A", 0), ("C", 0), ("D", 0), ("E", 0)]
    assert _ids(block["weak"]) == [("W", 0)]
    assert _ids(block["today_main"]) == [("A", 0), ("C", 0), ("D", 0)]


def test_today_and_active_keep_the_berlin_day_and_range_is_never_stored():
    book = _book() + [_t("L", 7, closed_at=LATE)]
    for mode in ("today", "active"):
        block = dl.ledger_blocks(mode, all_raw=book)              # now -> berlin_today()
        assert _ids(block["main"]) == [("A", 0), ("C", 0), ("D", 0)]
        assert "today_main" not in block
    with pytest.raises(ValueError):
        dl.ledger_blocks("range", all_raw=[])


def test_legs_reduce_to_exactly_todays_realized_and_chips():
    rows = [t for t in _book() if t["ledger"] == "main"]
    parts = [part for t in rows for part in expand_realized_legs(t)]
    legs = dl.leg_records(rows, ALL)
    assert dl.realized_from_legs(legs) == dl.realized_closed(parts)
    assert dl.realized_closed(parts)["fx_missing_count"] == 1
    rs = m.r_multiples(parts)
    assert dl.chips_from_legs(legs) == {
        "win_rate": m.win_rate(parts),
        "win_rate_n": sum(1 for t in parts if t.get("status") in ("win", "loss")),
        "expectancy_r": m.expectancy_r(parts), "expectancy_n": len(rs),
        "payoff_ratio": m.payoff_ratio_from_rs(rs)}


def test_a_stored_block_merges_with_live_legs_into_todays_order():
    book = _book()
    main = [t for t in book if t["ledger"] == "main"]
    stored = json.loads(json.dumps(dl.ledger_blocks("all", all_raw=book, now=NOW)["main"],
                                   allow_nan=False))
    live = dl.leg_records([t for t in main if t["status"] == "open"], ALL)
    merged = dl.merge_legs(stored, live, {t["id"]: n for n, t in enumerate(book)})
    assert merged == dl.leg_records(main, ALL)
    assert _ids(merged) == [("A", 0), ("B", 0), ("C", 0), ("D", 0), ("E", 0)]


def test_the_module_imports_no_admin_and_reads_no_clock():
    source = Path("swingbot/core/analytics/dashboard_ledger.py").read_text(encoding="utf-8")
    for banned in ("swingbot.admin", "swingbot.refresher", ".now(", "utcnow"):
        assert banned not in source
```

- [ ] **Step 2: Write the failing route tests**

Create `tests/admin_perf/test_dashboard_compose.py`:

```python
"""v250 V250-10: /dashboard = compose(ledger, overlay)."""
from __future__ import annotations

import json

import pytest

from swingbot.core.analytics import dashboard_ledger as dl
from swingbot.core.analytics import metrics as m
from swingbot.core.tracking.ledger import is_main, is_weak
from swingbot.core.tracking.performance import TradeLog
from tests.admin_perf import golden_book as gb
from tests.store_seed import seed_store

KEYS = ["account_balance", "open_pnl_pct", "open_pnl_amount", "open_trades", "avg_confidence",
        "market_meta", "heat_enforced_pct", "risk_of_loss_pct", "risk_of_loss_amount",
        "risk_cap_pct", "win_rate", "win_rate_n", "expectancy_r", "expectancy_n",
        "payoff_ratio", "equity_30d", "position_premium", "lifecycle", "default_expiry_bars",
        "scope", "realized", "fx_missing_count", "realized_weak"]


@pytest.fixture
def runner_book(golden_seed):
    runner = gb._trade("v250-open-runner", "AAPL", status="open", entry=100.0, shares=10,
                       legs=[{"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "reason": "tp1",
                              "closed_at": "2026-11-04T09:00:00+00:00"}])
    runner["opened_at"] = "2026-10-20T14:00:00+00:00"
    seed_store("trades", gb.trades() + [runner])
    return golden_seed


def _rows():
    return TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []


def _reference(mode: str) -> dict:
    from swingbot.admin.api_v1.dashboard import _realized_parts
    rows = _rows()
    main = [t for t in rows if is_main(t)]
    parts = _realized_parts(main, mode)
    rs = m.r_multiples(parts)
    ref = {"win_rate": m.win_rate(parts),
           "win_rate_n": sum(1 for t in parts if t.get("status") in ("win", "loss")),
           "expectancy_r": m.expectancy_r(parts), "expectancy_n": len(rs),
           "payoff_ratio": m.payoff_ratio_from_rs(rs), "realized": dl.realized_closed(parts),
           "realized_weak": dl.realized_closed(_realized_parts([t for t in rows if is_weak(t)], mode))}
    if mode == "all":
        ref["today"] = dl.realized_closed(_realized_parts(main, "today"))
    return json.loads(json.dumps(ref))


@pytest.mark.parametrize("mode", ["active", "today", "all"])
def test_the_route_equals_todays_formula(mode, runner_book, frozen_clock, logged_in):
    body = logged_in.get(f"/api/v1/dashboard?mode={mode}").get_json()
    ref = _reference(mode)
    if mode == "all":
        assert body["today"]["realized"] == ref.pop("today")
    assert {key: body[key] for key in ref} == ref
    assert "v250-open-runner" in {t["id"] for t in _rows()}


def test_compose_keeps_todays_key_order_and_a_stored_block_composes_the_same(
        admin_app, runner_book, frozen_clock):
    from swingbot.admin.api_v1 import dashboard as api
    from swingbot.core.infra import read_memo
    with admin_app.test_request_context("/api/v1/dashboard?mode=all"), read_memo.scope():
        rows = _rows()
        ledger = dl.ledger_blocks("all", all_raw=rows)
        overlay = api.live_overlay("all", rows)
        body = api.compose(ledger, overlay)
        stored = api.compose(json.loads(json.dumps(ledger, allow_nan=False)), overlay)
    assert list(body) == KEYS + ["today"]
    assert json.dumps(stored, sort_keys=True) == json.dumps(body, sort_keys=True)
```

- [ ] **Step 3: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_dashboard_ledger.py tests/admin_perf/test_dashboard_compose.py -n 0 -q`
Expected: FAIL, `ModuleNotFoundError: No module named 'swingbot.core.analytics.dashboard_ledger'`.

- [ ] **Step 4: Write the core module**

Create `swingbot/core/analytics/dashboard_ledger.py`:

```python
"""v250 V250-10 (spec § B7.1): the Dashboard's ledger blocks -- per mode, a leg per
realized part of every non-open trade (main, weak, today's main). Float sums depend on
order (Handoff 11): legs are stored, never sums; the admin merges stored and live legs
into book order and reduces them here. No admin import; "today" is fx_convert's."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone

from swingbot.core.analytics import page_bodies
from swingbot.core.marketdata import fx_convert
from swingbot.core.tracking.performance import TradeLog, closed_pnl_pct, expand_realized_legs

LEDGER_MODES = ("active", "today", "all")
#: v217 P3-a: modes also carrying today's block.
TODAY_BLOCK_MODES = ("all", "range")
Keep = Callable[[str | None], bool]


def berlin_date(now: datetime | None = None) -> date:
    return fx_convert.berlin_today() if now is None else now.astimezone(fx_convert.FX_DAY_TZ).date()


def is_on(iso_ts: str | None, day: date) -> bool:
    """admin ``is_today_berlin``'s rule, day passed in."""
    if not iso_ts:
        return False
    try:
        stamp = datetime.fromisoformat(iso_ts)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(fx_convert.FX_DAY_TZ).date() == day
    except Exception:
        return False


def mode_keep(mode: str, day: date) -> Keep:
    if mode == "all":
        return lambda _stamp: True
    return lambda stamp: is_on(stamp, day)


def _leg(key: tuple, part: dict, money: dict) -> dict:
    from swingbot.core.analytics import metrics as m
    return {"id": key[0], "i": key[1], "status": part.get("status"), "r": m.r_multiple(part),
            "amount": money.get("realized_pnl_amount"), "pct": closed_pnl_pct(part),
            "fx_missing": bool(money.get("fx_missing"))}


def leg_records(trades: list[dict], keep: Keep) -> list[dict]:
    """Legs of realized parts closing under ``keep``, trade then leg order."""
    keyed = [((trade.get("id"), i), part) for trade in trades
             for i, part in enumerate(expand_realized_legs(trade)) if keep(part.get("closed_at"))]
    money = page_bodies.to_account_currency([part for _key, part in keyed])
    return [_leg(key, part, conv) for (key, part), conv in zip(keyed, money)]


def scoped_blocks(all_raw: list[dict], mode: str, keep: Keep, today_keep: Keep | None = None) -> dict:
    from swingbot.core.tracking.ledger import is_main, is_weak
    closed = [t for t in all_raw if t.get("status") != "open"]
    main = [t for t in closed if is_main(t)]
    block = {"mode": mode, "main": leg_records(main, keep),
             "weak": leg_records([t for t in closed if is_weak(t)], keep)}
    if today_keep is not None:
        block["today_main"] = leg_records(main, today_keep)
    return block


def ledger_blocks(mode: str, *, all_raw: list[dict] | None = None,
                  now: datetime | None = None) -> dict:
    if mode not in LEDGER_MODES:
        raise ValueError(f"mode must be one of {LEDGER_MODES}, got {mode!r}")
    if all_raw is None:
        all_raw = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    day = berlin_date(now)
    today_keep = mode_keep("today", day) if mode in TODAY_BLOCK_MODES else None
    return scoped_blocks(all_raw, mode, mode_keep(mode, day), today_keep)


def merge_legs(stored: list[dict], live: list[dict], order: dict) -> list[dict]:
    """``order``: trade id -> book index."""
    last = len(order)
    return sorted([*stored, *live], key=lambda leg: (order.get(leg["id"], last), leg["i"]))


def realized_from_legs(legs: list[dict]) -> dict:
    amounts = [leg["amount"] for leg in legs if isinstance(leg["amount"], (int, float))]
    pcts = [leg["pct"] for leg in legs if leg["pct"] is not None]
    return {
        "amount": round(sum(amounts), 2) if amounts else None,
        "pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
        "n": len(legs),
        "wins": sum(1 for leg in legs if leg["status"] == "win"),
        "losses": sum(1 for leg in legs if leg["status"] == "loss"),
        "fx_missing_count": sum(1 for leg in legs if leg["fx_missing"]),
    }


def chips_from_legs(legs: list[dict]) -> dict:
    """expectancy_r: ``metrics.expectancy_r``'s arithmetic."""
    from swingbot.core.analytics import metrics as m
    rs = [leg["r"] for leg in legs if leg["r"] is not None]
    return {"win_rate": m.win_rate(legs),
            "win_rate_n": sum(1 for leg in legs if leg["status"] in ("win", "loss")),
            "expectancy_r": (sum(rs) / len(rs)) if rs else None,
            "expectancy_n": len(rs),
            "payoff_ratio": m.payoff_ratio_from_rs(rs)}
```

Then move the admin `_realized` here, verbatim, as `def realized_closed(trades: list[dict]) -> dict:` (`closed` renamed `trades`), substituting only `to_account_currency(` -> `page_bodies.to_account_currency(`, `dash.closed_pnl(t)` -> `closed_pnl_pct(t)`, `missing_count(` -> `page_bodies.missing_count(`.

- [ ] **Step 5: Split the route**

In `swingbot/admin/api_v1/dashboard.py`:

1. Import `dashboard_ledger as dl` from `swingbot.core.analytics`; `.money` now imports only `convert_amount`.
2. Delete `_scope_trades`, `_today_block`, `_today_field`; put `_realized = dl.realized_closed` where `_realized` stood and `_TODAY_BLOCK_MODES = dl.TODAY_BLOCK_MODES` for the tuple (tests import both names). `_realized_parts` stays.
3. Replace `dashboard()`'s body (keep its three decorators) and add the helpers after it:

```python
def dashboard():
    mode = _scope()
    window = _parse_range_window(mode)
    all_raw = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    return jsonify(compose(_ledger(mode, window, all_raw), live_overlay(mode, all_raw, window=window)))


def _keep(mode: str, window: ClosedWindow | None):
    if window is not None:
        return lambda stamp: closed_in_window(stamp, window)
    return dl.mode_keep(mode, dl.berlin_date())


def _ledger(mode: str, window: ClosedWindow | None, all_raw: list[dict]) -> dict:
    if window is None:
        return dl.ledger_blocks(mode, all_raw=all_raw)
    return dl.scoped_blocks(all_raw, mode, _keep(mode, window), dl.mode_keep("today", dl.berlin_date()))


def live_overlay(mode: str, all_raw: list[dict], *, window: ClosedWindow | None = None) -> dict:
    """Live part of the body; ``_`` keys feed ``compose`` only."""
    from swingbot.core.tracking.ledger import is_main, is_weak
    account_cfg = dash.load_account_config()
    open_figures = _open_figures(all_raw, account_cfg)
    open_missing = open_figures.pop("_fx_missing")
    still_open = [t for t in all_raw if t.get("status") == "open"]
    main_open = [t for t in still_open if is_main(t)]
    keep = _keep(mode, window)
    overlay = {
        "account_balance": account_cfg.get("balance"), **open_figures, **_risk_figures(all_raw),
        "equity_30d": _equity_30d(),
        "position_premium": dash.build_sizing_note(account_cfg),
        "lifecycle": _lifecycle_counts(mode, all_raw, window),
        "default_expiry_bars": DEFAULT_EXPIRY_BARS,
        "scope": _scope_echo(mode, window),
        "_open_missing": open_missing,
        "_order": {t.get("id"): n for n, t in enumerate(all_raw)},
        "_legs": {"main": dl.leg_records(main_open, keep),
                  "weak": dl.leg_records([t for t in still_open if is_weak(t)], keep)},
    }
    if mode in _TODAY_BLOCK_MODES:
        overlay["_legs"]["today_main"] = dl.leg_records(main_open, dl.mode_keep("today", dl.berlin_date()))
        overlay["_today_lifecycle"] = _lifecycle_counts("today", all_raw)
    return overlay


#: Overlay keys served after the chips.
_TAIL = ("equity_30d", "position_premium", "lifecycle", "default_expiry_bars", "scope")


def compose(ledger: dict, overlay: dict) -> dict:
    """Ledger and overlay must share a mode."""
    legs = {name: dl.merge_legs(ledger.get(name, []), live, overlay["_order"])
            for name, live in overlay["_legs"].items()}
    realized = dl.realized_from_legs(legs["main"])
    head = {k: v for k, v in overlay.items() if not k.startswith("_") and k not in _TAIL}
    body = {**head, **dl.chips_from_legs(legs["main"]), **{k: overlay[k] for k in _TAIL},
            "realized": realized,
            "fx_missing_count": overlay["_open_missing"] + realized["fx_missing_count"],
            "realized_weak": dl.realized_from_legs(legs["weak"])}
    if "today_main" in legs:
        body["today"] = {"realized": dl.realized_from_legs(legs["today_main"]),
                         "lifecycle": overlay["_today_lifecycle"]}
    return body
```

4. In `tests/admin/test_api_v1_dashboard.py` delete `test_range_scopes_the_trades_get_stats_reads` and `test_scope_trades_never_falls_through_to_today`: they pin the deleted `stats`/`_scope_trades` path, which fed no response field. Range scoping of every served figure stays pinned by the `test_range_*` realised-parts and lifecycle tests beside them.

- [ ] **Step 6: Run the new tests**

Run `/replicate-prod-db` first unless this session already synced.
Run: `python -m pytest tests/analytics/test_dashboard_ledger.py tests/admin_perf/test_dashboard_compose.py -n 0 -q`
Expected: PASS.

- [ ] **Step 7: Prove the body is unchanged**

Run: `python -m pytest tests/admin_perf/test_golden_endpoints.py tests/admin_perf/test_snapshot_goldens.py tests/admin_perf/test_today_block.py tests/admin_perf/test_budgets.py tests/admin_perf/test_memo_isolation.py tests/admin_perf/test_fx_day.py -q`
Run: `python -m pytest tests/admin/test_api_v1_dashboard.py tests/admin/test_risk_of_loss_api.py tests/admin/test_api_v1_money.py tests/admin_snapshots/test_sparkline_and_snapshot_route.py -q`
Expected: PASS, `0 failed`, `0 xfailed`, both Dashboard goldens byte-identical. A failing golden means the code is fixed, never the golden.

- [ ] **Step 8: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: pass.

- [ ] **Step 9: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add swingbot/core/analytics/dashboard_ledger.py tests/analytics/test_dashboard_ledger.py
git commit -m "feat(v250): Dashboard ledger blocks as per-leg records of non-open trades (V250-10)"
git add swingbot/admin/api_v1/dashboard.py tests/admin_perf/test_dashboard_compose.py tests/admin/test_api_v1_dashboard.py
git commit -m "refactor(v250): /dashboard composes ledger blocks with a live overlay (V250-10)"
```

