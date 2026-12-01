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


def test_month_rows_run_chronologically_never_by_count(isolated):
    """dim=month is not prebuilt but still served by this body: oldest month first."""
    def closed_in(n, month):
        return {**_trade(n), "closed_at": f"2026-{month:02d}-10T15:00:00+00:00"}
    book = ([closed_in(i, 9) for i in range(3)] + [closed_in(10, 7)]
            + [closed_in(20 + i, 8) for i in range(2)])
    body = view_bodies.by_dimension_body(BookScope(), "month", all_raw=book)
    assert [r["key"] for r in body["rows"]] == ["2026-07", "2026-08", "2026-09"]
    assert [r["n"] for r in body["rows"]] == [1, 2, 3]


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
