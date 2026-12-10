"""NG11 — GET /api/v1/analytics/*.

Backs the four Analytics tabs (spec v14 Decision 6). The load-bearing
assertion is `test_performance_carries_the_six_relocated_metrics`: spec 3
moved wins, losses, avg realised P&L, best trade, worst trade and avg
holding period off the Dashboard header on the promise that they would be
one click away, and if they never actually arrive here that trade was a
straight loss.
"""
import json
import logging

import pytest

from tests.admin.api_v1_contract import NULLABLE_NUMBER, NULLABLE_STR, assert_error, assert_shape
from tests.admin.test_api_v1_trades import _trade
from tests.store_seed import seed_store

_LOGIN = {"username": "admin", "password": "admin"}

_PATHS = [
    "/api/v1/analytics/snapshot",
    "/api/v1/analytics/performance",
    "/api/v1/analytics/heat-grid",
    "/api/v1/analytics/strategies",
    "/api/v1/analytics/calibration",
    "/api/v1/analytics/registry",
    "/api/v1/analytics/plans",
]


@pytest.fixture
def seed(admin_app, tmp_path):
    def _seed(trades=()):
        seed_store("trades", list(trades))
    return _seed


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


@pytest.mark.parametrize("path", _PATHS)
def test_every_analytics_route_requires_auth(client, path):
    assert_error(client.get(path), "auth", 401)


@pytest.mark.parametrize("path", _PATHS)
def test_every_analytics_route_works_on_an_empty_store(seed, logged_in, path):
    """A fresh install has no trades and no snapshot. Every tab must render
    rather than 500 -- the snapshot self-heals on the request."""
    seed()
    assert logged_in.get(path).status_code == 200


def test_performance_carries_the_six_relocated_metrics(seed, logged_in):
    seed(trades=[
        _trade("aaaaaaaaaaaaaaaa", plan_id=None, status="win"),
        _trade("bbbbbbbbbbbbbbbb", plan_id=None, status="loss"),
    ])
    relocated = logged_in.get("/api/v1/analytics/performance").get_json()["relocated"]
    assert_shape(relocated, {
        "wins": NULLABLE_NUMBER,
        "losses": NULLABLE_NUMBER,
        "avg_realized_pct": NULLABLE_NUMBER,
        "best_trade_pct": NULLABLE_NUMBER,
        "worst_trade_pct": NULLABLE_NUMBER,
        "avg_holding_days": NULLABLE_NUMBER,
    }, where="relocated")
    assert relocated["wins"] == 1
    assert relocated["losses"] == 1


def test_performance_top_level_shape(seed, logged_in):
    """The NG11 contract, extended by SR54's range-scoped blocks and by v94 D5.

    `win_rate` and `expectancy_r` now follow the `BookScope` population like
    every other block (spec v94 D5) rather than staying all-time -- see
    `tests/admin/test_api_analytics.py` for the range-narrowing assertions.
    """
    seed()
    assert_shape(logged_in.get("/api/v1/analytics/performance").get_json(), {
        "totals": dict, "relocated": dict, "win_rate": NULLABLE_NUMBER, "win_rate_n": int,
        "expectancy_r": NULLABLE_NUMBER, "expectancy_n": int, "by_confidence": dict,
        # v93 -- the weak ledger's own separate, never-summed record (weak_summary()).
        "weak": dict,
        "range": dict, "derived": dict, "distributions": dict,
        "rolling_returns": list, "holding_period_split": list, "risk_reward_split": list,
        "calendar": list, "cumulative_by_strategy": dict, "benchmark": dict,
        # v94 D5/D9 -- BookScope echo and the two rolling series.
        "rolling_wr": list, "rolling_exp_r": list, "scope": dict, "n": int,
        "weak": dict,
        # v94 T1 -- the Overview tab's Streaks row.
        "streaks": dict,
        # v189 D6 -- the label basis beside the win rate.
        "scratch_n": int, "unscored_n": int, "label_basis_since": NULLABLE_STR,
        # v194 B7 -- rows left out of the money figures for want of an FX rate.
        "fx_missing_count": int,
        "market_meta": dict,
    })


def test_performance_streaks_are_scoped(seed, logged_in):
    """A scope that excludes some trades must not count a streak that runs
    across the excluded ones -- streaks should read the same scoped `closed`
    list as every other block on this route, not the unscoped book."""
    seed(trades=[
        # Three wins outside the scope (2w horizon), then two wins and a
        # loss inside it (4w horizon). Unscoped, the win streak spanning
        # both horizons would be 5; scoped to horizon=4w it must be 2.
        _closed("a" * 16, status="win", horizon_key="2w", closed_at="2026-08-01T15:00:00+00:00"),
        _closed("b" * 16, status="win", horizon_key="2w", closed_at="2026-08-02T15:00:00+00:00"),
        _closed("c" * 16, status="win", horizon_key="2w", closed_at="2026-08-03T15:00:00+00:00"),
        _closed("d" * 16, status="win", horizon_key="4w", closed_at="2026-08-04T15:00:00+00:00"),
        _closed("e" * 16, status="win", horizon_key="4w", closed_at="2026-08-05T15:00:00+00:00"),
        _closed("f" * 16, status="loss", horizon_key="4w", closed_at="2026-08-06T15:00:00+00:00"),
    ])
    unscoped = logged_in.get("/api/v1/analytics/performance").get_json()["streaks"]
    assert unscoped["best_win_streak"] == 5

    scoped = logged_in.get("/api/v1/analytics/performance?horizon=4w").get_json()["streaks"]
    assert scoped["best_win_streak"] == 2
    assert scoped["worst_loss_streak"] == 1


def _closed(trade_id, *, status="win", closed_at="2026-08-04T15:00:00+00:00", **over):
    t = _trade(trade_id, plan_id=None, status=status)
    t["closed_at"] = closed_at
    t.update(over)
    return t


def test_heat_grid_folds_thin_strategies_and_nulls_thin_cells(seed, logged_in):
    fat = [
        _closed(f"{i:016d}", strategy="MACD", horizon_key="4w",
                closed_at=f"2026-08-{(i % 28) + 1:02d}T15:00:00+00:00")
        for i in range(21)
    ]
    thin = [_closed("z" * 16, strategy="Volume Profile", horizon_key="4w")]
    seed(trades=fat + thin)

    body = logged_in.get("/api/v1/analytics/heat-grid").get_json()
    assert body["rows"] == ["MACD"] and body["cols"][0] == "2w"
    macd_4w = next(cell for cell in body["cells"]
                   if cell["r"] == 0 and body["cols"][cell["c"]] == "4w")
    assert macd_4w["n"] == 21 and macd_4w["win_rate"] == 100.0
    assert body["folded"]["n_strategies"] == 1
    other_4w = next(cell for cell in body["folded"]["cells"]
                    if body["cols"][cell["c"]] == "4w")
    assert other_4w["n"] == 1 and other_4w["win_rate"] is None
    assert body["n"] == 22 and body["min_cell_n"] == 20


def test_performance_is_scoped_and_echoes_scope(seed, logged_in):
    # `_trade`'s default horizon_key ("1m") isn't in the real HORIZONS
    # vocabulary (2w/4w/2m.../9m -- strategy_types.py), so the in-scope
    # trades are pinned to "4w" here rather than the brief's "1m", which
    # `_scope()`'s validation would reject as an unknown horizon.
    seed(trades=[
        _closed("a" * 16, closed_at="2026-07-10T15:00:00+00:00", horizon_key="4w"),
        _closed("b" * 16, status="loss", horizon_key="4w"),
        _closed("c" * 16, horizon_key="2w"),
    ])
    body = logged_in.get("/api/v1/analytics/performance?from=2026-08-01&horizon=4w").get_json()
    assert body["scope"] == {"from": "2026-08-01", "to": None, "ledger": "main",
                             "strategy": None, "horizon": "4w", "direction": None}
    assert body["n"] == 1
    assert body["win_rate_n"] == 1 and body["win_rate"] == 0.0
    assert body["rolling_wr"] == [] and body["rolling_exp_r"] == []
    assert body["totals"]["closed"] == 1


@pytest.mark.parametrize("urls", [
    pytest.param(("/api/v1/analytics/performance?ledger=shadow",
                  "/api/v1/analytics/performance?bogus=1"), id="performance_rejects_bad_scope"),
    pytest.param(("/api/v1/analytics/cohort",
                  "/api/v1/analytics/cohort?origin=regular"), id="cohort_rejects_a_missing_or_unknown_origin"),
])
def test_analytics_rejects_a_bad_query(logged_in, urls):
    """Merged (v268) from test_performance_rejects_bad_scope and, from
    test_api_v1_analytics_cohort.py, test_rejects_a_missing_or_unknown_origin."""
    for url in urls:
        assert_error(logged_in.get(url), "invalid", 400)


def test_performance_window_balance_is_the_real_unscoped_account_balance(seed, tmp_path, logged_in):
    """A scoped request must not compute `window_balance` from just the
    scoped subset's own P&L -- there is exactly one real pooled account
    balance, with no per-strategy meaning (metrics.balance_at's docstring).

    Two strategies: MACD closes $500 and RSI closes $200, both before the
    `from` cutoff, then RSI closes $300 after it. Scoping to `?strategy=RSI`
    drops the MACD trade and the early RSI trade from `scoped`/`closed`, but
    `window_balance` -- the base for `total_return_pct` -- must still count
    BOTH pre-cutoff closes (base 1000 + 500 + 200 = 1700), not just RSI's
    own pre-cutoff close (a buggy 1000 + 0 = 1000, since the only RSI trade
    before the cutoff was itself excluded by the date filter along with
    MACD's). 300 realised on top of 1700 is +17.6471%; on top of the buggy
    1000 it would read as +30%.
    """
    seed_store("account", {
        "base_balance": 1000.0, "balance": 1000.0, "risk_pct": 1.0,
        "max_position_pct": 20.0, "sizing_mode": "risk_pct", "balance_history": [],
    })
    seed(trades=[
        _closed("a" * 16, strategy="MACD", opened_at="2024-01-01T10:00:00+00:00",
                closed_at="2024-01-05T15:00:00+00:00", realized_pnl_amount=500.0),
        _closed("b" * 16, strategy="RSI", opened_at="2024-01-02T10:00:00+00:00",
                closed_at="2024-01-06T15:00:00+00:00", realized_pnl_amount=200.0),
        _closed("c" * 16, strategy="RSI", opened_at="2024-02-01T10:00:00+00:00",
                closed_at="2024-02-05T15:00:00+00:00", realized_pnl_amount=300.0),
    ])
    body = logged_in.get("/api/v1/analytics/performance?from=2024-01-10&strategy=RSI").get_json()
    assert body["n"] == 1   # only trade c is in scope (RSI, closed on/after the cutoff)
    assert body["derived"]["total_return_pct"] == pytest.approx(17.6471)


def test_calibration_shape(seed, logged_in):
    seed()
    body = logged_in.get("/api/v1/analytics/calibration").get_json()
    assert_shape(body, {"deciles": list, "levels": list, "drift": list,
                        "live_loss_watch": dict, "scope": str})
    assert_shape(body["live_loss_watch"], {"rows": list, "counts": dict}, where="live_loss_watch")


def test_exit_quality_is_scoped_and_echoes(seed, logged_in):
    seed(trades=[
        _closed("a" * 16),
        _closed("b" * 16, closed_at="2026-07-01T15:00:00+00:00"),
    ])
    body = logged_in.get("/api/v1/analytics/exit-quality?from=2026-08-01").get_json()
    assert body["n"] == 1 and body["scope"]["from"] == "2026-08-01"
    assert body["hold_by_outcome"]["n_winners"] == 1
    assert body["hold_points"] == [{"outcome": "win", "days": pytest.approx(3.2083)}]
    assert body["min_cell_n"] == 20


def test_exit_quality_rejects_non_scope_parameters(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/exit-quality?bins=3"), "invalid", 400)


def test_journal_is_scoped_and_keeps_lessons_param(seed, logged_in):
    seed(trades=[_closed("a" * 16)])
    body = logged_in.get("/api/v1/analytics/journal?lessons=2&direction=bearish").get_json()
    assert body["n"] == 0 and body["entries_n"] == 0
    assert body["scope"]["direction"] == "bearish"
    assert_error(logged_in.get("/api/v1/analytics/journal?lessons=0"), "invalid", 400)


def test_plans_shape(seed, logged_in):
    seed()
    assert_shape(logged_in.get("/api/v1/analytics/plans").get_json(), {
        "funnel": dict, "in_flight": int, "fill_rate": dict,
        "badges": dict, "confidence_levels": dict, "scope": str,
    })


def test_all_time_routes_say_so(seed, logged_in):
    seed()
    assert logged_in.get("/api/v1/analytics/calibration").get_json()["scope"] == "all-time"
    assert logged_in.get("/api/v1/analytics/plans").get_json()["scope"] == "all-time"


def test_one_query_string_one_population(seed, logged_in):
    seed(trades=[
        _closed("a" * 16, horizon_key="4w"),
        _closed("b" * 16, direction="bearish", horizon_key="4w"),
        _closed("c" * 16, closed_at="2026-07-01T15:00:00+00:00", horizon_key="4w"),
    ])
    query = "from=2026-08-01&direction=bullish"
    paths = {
        name: f"/api/v1/analytics/{name}?{query}"
        for name in ("performance", "equity-curve", "heat-grid", "exit-quality", "journal", "strategies")
    }
    paths["by-dimension"] = f"/api/v1/analytics/by-dimension?dim=horizon&{query}"
    ns = {
        name: logged_in.get(path).get_json()["n"]
        for name, path in paths.items()
    }
    assert set(ns.values()) == {1}, ns


def test_plans_serves_the_lifecycle_aggregation_over_real_plans(logged_in, monkeypatch):
    """`seed()`'s plans.json is always empty (it exists to seed trades); this
    checks the route actually forwards PlanStore().all() through
    _plan_lifecycle rather than an empty list, by patching PlanStore at its
    origin module -- the same target the route itself resolves lazily. """
    import swingbot.core.planning.plan_store as plan_store_mod

    class FakePlan:
        def __init__(self, status, badge, confidence_level):
            self.status = status
            self.status_history = []
            self.created_at = "2026-01-01"
            self.badge = badge
            self.confidence_level = confidence_level

    class FakeStore:
        def all(self):
            return [
                FakePlan("PENDING", "VALIDATED", 5),
                FakePlan("PENDING", "WEAK", 1),
            ]

    monkeypatch.setattr(plan_store_mod, "PlanStore", FakeStore)
    body = logged_in.get("/api/v1/analytics/plans").get_json()
    assert body["funnel"]["posted"] == 2
    assert body["in_flight"] == 2
    assert body["badges"] == {"VALIDATED": 1, "WEAK": 1}
    assert body["confidence_levels"] == {"5": 1, "1": 1}


def test_strategies_ships_series_not_svg(seed, logged_in):
    """The Jinja page renders this same data as an inline SVG. Sub-project 3
    owns how a sparkline looks, so the SPA gets numbers."""
    seed()
    body = logged_in.get("/api/v1/analytics/strategies").get_json()
    assert_shape(body, {"strategies": list, "registry_scope": str,
                        "contribution": list, "cumulative": dict, "scope": dict, "n": int})
    assert "heatmap" not in body and body["registry_scope"] == "all-time"
    for row in body["strategies"]:
        assert "sparkline_svg" not in row
        assert isinstance(row["win_rate_series"], list)


def test_strategies_carries_scoped_contribution_and_cumulative_and_no_heatmap(seed, logged_in):
    seed(trades=[
        _closed("a" * 16, strategy="MACD"),
        _closed("b" * 16, strategy="MACD", status="loss", exit_price=98.0,
                closed_at="2026-08-05T15:00:00+00:00"),
    ])
    body = logged_in.get("/api/v1/analytics/strategies").get_json()
    assert "heatmap" not in body and body["registry_scope"] == "all-time"
    macd = next(row for row in body["contribution"] if row["strategy"] == "MACD")
    assert macd["n"] == 2
    assert [point["date"] for point in body["cumulative"]["MACD"]] == ["2026-08-04", "2026-08-05"]
    assert body["n"] == 2


def test_snapshot_fresh_param_is_accepted(seed, logged_in):
    seed()
    assert logged_in.get("/api/v1/analytics/snapshot?fresh=1").status_code == 200


def test_equity_curve_carries_currency_and_percent_and_scope(seed, logged_in):
    seed(trades=[
        _closed("a" * 16, closed_at="2026-08-02T15:00:00+00:00", realized_pnl_amount=70.0),
        _closed("b" * 16, status="loss", closed_at="2026-08-03T15:00:00+00:00",
                exit_price=98.0, realized_pnl_amount=-30.0),
    ])
    body = logged_in.get("/api/v1/analytics/equity-curve?ledger=both").get_json()
    assert [p["cum_pnl"] for p in body["points"]] == [70.0, 40.0]
    assert all(isinstance(p["cum_pct"], (int, float)) or p["cum_pct"] is None for p in body["points"])
    assert body["scope"]["ledger"] == "both" and body["n"] == 2
    assert "benchmark" not in body


def test_the_dead_spy_overlay_is_gone():
    """v208: the Benchmark tab replaces the removed SPY overlay."""
    from swingbot.admin.api_v1 import analytics

    assert not hasattr(analytics, "_index_benchmark")


def test_by_dimension_accepts_every_dimension_and_nulls_thin_rates(seed, logged_in):
    seed(trades=[_closed("a" * 16), _closed("b" * 16, status="loss", direction="bearish")])
    for dim in ("strategy", "horizon", "badge", "confidence", "direction", "dow", "month", "ticker", "source",
                "confluence", "rs_quintile"):
        body = logged_in.get(f"/api/v1/analytics/by-dimension?dim={dim}").get_json()
        assert body["min_cell_n"] == 20 and body["n"] == 2, dim
        for row in body["rows"]:
            assert row["n"] < 20
            assert row["win_rate"] is None and row["exp_r"] is None and row["avg_win_r"] is None, (dim, row)
            assert isinstance(row["total_pnl"], (int, float))


def test_by_dimension_is_scoped(seed, logged_in):
    seed(trades=[_closed("a" * 16), _closed("b" * 16, direction="bearish")])
    body = logged_in.get("/api/v1/analytics/by-dimension?dim=direction&direction=bearish").get_json()
    assert [r["key"] for r in body["rows"]] == ["bearish"] and body["n"] == 1


def test_by_dimension_rejects_unknown_dim(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/by-dimension?dim=tier"), "invalid", 400)


def test_by_dimension_strategy_rows_carry_soak_key(seed, logged_in):
    """v93 Task 13 attaches `soak` to every dim=strategy row; this rewrite
    must not drop it. No plans are seeded, so the value itself is None
    (verdict['n_closed'] == 0) -- what matters here is that the key
    survived the rewrite, not its computed meaning."""
    seed(trades=[_closed("a" * 16)])
    row = logged_in.get("/api/v1/analytics/by-dimension?dim=strategy").get_json()["rows"][0]
    assert "soak" in row


# ---------------------------------------------------------------------------
# v249 V249-2: ?dims= -- several dimensions in one request, trades scoped once
# ---------------------------------------------------------------------------
_FOUR = ("strategy", "horizon", "direction", "dow")


def _dims_book():
    """Three closes; `c` has a horizon outside HORIZONS, so only the horizon
    block drops it -- its as_of differs from the other blocks'."""
    return [
        _closed("a" * 16, strategy="MACD", horizon_key="4w"),
        _closed("b" * 16, status="loss", direction="bearish", strategy="RSI Divergence", horizon_key="2w",
                closed_at="2026-08-05T15:00:00+00:00"),
        _closed("c" * 16, horizon_key="legacy", closed_at="2026-08-06T15:00:00+00:00"),
    ]


@pytest.mark.parametrize("scope", ["", "&direction=bullish"])
def test_dims_equals_the_four_single_calls_block_for_block(seed, logged_in, scope):
    seed(trades=_dims_book())
    response = logged_in.get(f"/api/v1/analytics/by-dimension?dims={','.join(_FOUR)}{scope}")
    assert response.status_code == 200
    blocks = response.get_json()["blocks"]
    assert set(blocks) == set(_FOUR)
    for dim in _FOUR:
        assert blocks[dim] == logged_in.get(f"/api/v1/analytics/by-dimension?dim={dim}{scope}").get_json(), dim


def test_dims_keeps_as_of_per_block_and_collapses_duplicates(seed, logged_in):
    seed(trades=_dims_book())
    body = logged_in.get("/api/v1/analytics/by-dimension?dims=horizon,horizon,%20dow").get_json()
    assert set(body["blocks"]) == {"horizon", "dow"}
    assert body["blocks"]["horizon"]["as_of"] == "2026-08-05"   # the legacy-horizon close is dropped here only
    assert body["blocks"]["dow"]["as_of"] == "2026-08-06"
    assert body["blocks"]["dow"]["n"] == 3


def test_dims_loads_and_scopes_the_closed_trades_once(seed, logged_in, monkeypatch):
    from swingbot.core.tracking.performance import TradeLog

    seed(trades=_dims_book())
    calls = []
    original = TradeLog.get_trades

    def counting(self, *args, **kwargs):
        calls.append(kwargs.get("status"))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TradeLog, "get_trades", counting)
    assert logged_in.get(f"/api/v1/analytics/by-dimension?dims={','.join(_FOUR)}").status_code == 200
    assert len(calls) == 1, f"get_trades called {len(calls)} times: {calls}"


def _failing_for(monkeypatch, failing):
    from swingbot.core.analytics import view_bodies

    real = view_bodies._dimension_groups

    def flaky(scoped, dim):
        if dim in failing:
            raise ValueError(f"no {dim}")
        return real(scoped, dim)

    monkeypatch.setattr(view_bodies, "_dimension_groups", flaky)


def test_dims_answers_a_failing_dimension_with_its_own_error_block(seed, logged_in, monkeypatch, caplog):
    seed(trades=_dims_book())
    _failing_for(monkeypatch, {"dow"})
    caplog.set_level(logging.ERROR, logger="swingbot.admin.api_v1.analytics")
    response = logged_in.get("/api/v1/analytics/by-dimension?dims=strategy,dow")
    assert response.status_code == 200
    blocks = response.get_json()["blocks"]
    assert blocks["dow"] == {"error": {"code": "dimension_failed",
                                       "message": "This breakdown could not be computed."}}
    assert [row["key"] for row in blocks["strategy"]["rows"]]          # the other block is whole
    text = response.get_data(as_text=True)
    assert "ValueError" not in text and "no dow" not in text
    assert "no dow" in caplog.text and "Traceback" in caplog.text      # the server keeps the detail


def test_dims_a_failing_trade_load_is_tried_once_and_is_a_500(seed, logged_in, monkeypatch):
    from swingbot.core.analytics import view_bodies

    seed(trades=_dims_book())
    attempts = []

    def broken(scope, **_kw):
        attempts.append(scope)
        raise RuntimeError("db down")

    monkeypatch.setattr(view_bodies, "scoped_closed", broken)
    response = logged_in.get("/api/v1/analytics/by-dimension?dims=strategy,horizon,dow")
    assert_error(response, "dimension_failed", 500)
    assert response.get_json()["error"]["message"] == "every dimension failed: strategy, horizon, dow"
    assert "db down" not in response.get_data(as_text=True)
    assert "RuntimeError" not in response.get_data(as_text=True)
    assert len(attempts) == 1, attempts             # the failure is remembered, never retried per block


def test_dims_is_a_500_when_every_dimension_fails(seed, logged_in, monkeypatch):
    seed(trades=_dims_book())
    _failing_for(monkeypatch, {"strategy", "dow"})
    response = logged_in.get("/api/v1/analytics/by-dimension?dims=strategy,dow")
    assert_error(response, "dimension_failed", 500)
    assert "ValueError" not in response.get_data(as_text=True)


@pytest.mark.parametrize("query", [
    "dims=strategy,tier",              # an unknown name fails the whole request
    "dims=",                           # an empty list
    "dims=%20,%20",                    # only blanks
    "dim=strategy&dims=horizon",       # both forms at once
])
def test_dims_rejects_unknown_empty_or_mixed(logged_in, query):
    assert_error(logged_in.get(f"/api/v1/analytics/by-dimension?{query}"), "invalid", 400)


def test_dims_requires_auth(client):
    assert_error(client.get("/api/v1/analytics/by-dimension?dims=strategy"), "auth", 401)


def test_dims_still_rejects_an_unknown_parameter(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/by-dimension?dims=strategy&bogus=1"), "invalid", 400)


# ---------------------------------------------------------------------------
# v164 LW5: the live loss watch on /analytics/calibration
# ---------------------------------------------------------------------------
_LIVE_LOSS_ROW = {
    "source": str, "strategy": str, "horizon": NULLABLE_STR,
    "live_n": int, "live_wr": NULLABLE_NUMBER, "live_expr": NULLABLE_NUMBER,
    "bound_upper": NULLABLE_NUMBER, "alert": bool,
    "registry_status": NULLABLE_STR, "registry_window_kind": NULLABLE_STR,
    "registry_run_date": NULLABLE_STR, "registry_expr": NULLABLE_NUMBER,
}


def _served_watch():
    """A real watch from the real producer, so the contract is pinned on what
    calibration.live_loss_watch emits rather than on a hand-made dict."""
    from swingbot.core.analytics import calibration

    def row(horizon):
        return {"source": "confluence", "strategy": "ALL", "horizon": horizon, "status": "WEAK",
                "n": 300, "win_rate": 52.0, "expectancy_r": -0.05,
                "window": "2024-01-01..2025-12-31", "run_date": "2026-05-01"}
    trade = {"status": "loss", "direction": "bullish", "entry": 100.0, "stop_loss": 95.0,
             "exit_price": 95.0, "opened_at": "2026-10-20T10:00:00+00:00",
             "source": "confluence", "strategy": "S/R Confluence", "horizon_key": "4w"}
    return calibration.live_loss_watch([trade], [row("4w"), row(None)], n_resamples=200)


def test_calibration_serves_the_live_loss_watch(seed, logged_in, monkeypatch):
    import swingbot.admin.api_v1.analytics as analytics_api
    from swingbot.core.analytics import calibration

    seed()
    watch = _served_watch()
    snapshot = {"calibration": {"deciles": [], "levels": [], "drift": [], "live_loss_watch": watch}}
    monkeypatch.setattr(analytics_api, "_snapshot", lambda fresh=False: snapshot)

    body = logged_in.get("/api/v1/analytics/calibration").get_json()

    assert body["live_loss_watch"] == watch
    rows = body["live_loss_watch"]["rows"]
    assert [r["horizon"] for r in rows] == ["4w", None]       # Deviation 5: pooled row last
    for i, row in enumerate(rows):
        assert_shape(row, _LIVE_LOSS_ROW, where=f"live_loss_watch.rows[{i}]")
    assert set(body["live_loss_watch"]["counts"]) == set(calibration.WATCH_COUNT_KEYS)


def test_calibration_serves_an_empty_watch_from_a_pre_deploy_snapshot(seed, logged_in, monkeypatch):
    import swingbot.admin.api_v1.analytics as analytics_api

    seed()
    snapshot = {"calibration": {"deciles": [], "levels": [], "drift": []}}   # cached before v164
    monkeypatch.setattr(analytics_api, "_snapshot", lambda fresh=False: snapshot)

    body = logged_in.get("/api/v1/analytics/calibration").get_json()

    assert body["live_loss_watch"] == {"rows": [], "counts": {}}
    assert body["drift"] == [] and body["scope"] == "all-time"


def _journal_entry(trade_id, *, source, hold, efficiency, mfe=2.0, mae=0.4):
    return {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI Divergence",
            "horizon_key": "1m", "direction": "bullish", "outcome": "win",
            "r_realized": 1.0, "mfe_r": mfe, "mae_r": mae,
            "exit_efficiency": efficiency, "holding_days": hold,
            "excursion_source": source, "tags": [], "auto_lesson": None, "note": "",
            "opened_at": "2026-08-01T14:00:00+00:00",
            "closed_at": "2026-08-04T15:00:00+00:00",
            "created_at": "2026-08-04T15:00:01+00:00"}


def test_exit_quality_aggregates_trusted_entries_and_reports_the_exclusion(seed, logged_in):
    seed(trades=[_closed("a" * 16), _closed("b" * 16), _closed("c" * 16)])
    seed_store("journal", [
        _journal_entry("a" * 16, source="5min", hold=0.2, efficiency=0.9),
        _journal_entry("b" * 16, source="daily", hold=0.3, efficiency=0.1),   # excluded
        _journal_entry("c" * 16, source="daily", hold=3.0, efficiency=0.5),
    ])
    body = logged_in.get("/api/v1/analytics/exit-quality").get_json()

    assert body["excursion"] == {"sources": {"5min": 1, "daily": 2},
                                 "included": 2, "excluded": 1, "total": 3}
    assert body["efficiency"]["n"] == 2
    assert body["efficiency"]["median"] == pytest.approx(0.7)
    assert body["mae"]["n"] == 2
    assert sorted(p["excursion_source"] for p in body["scatter"]) == ["5min", "daily"]
    # Coverage still describes every scoped entry, excluded ones included.
    assert body["coverage"]["mfe_r"]["total"] == 3


def test_exit_quality_on_an_empty_book_reports_an_empty_excursion_block(seed, logged_in):
    seed()
    body = logged_in.get("/api/v1/analytics/exit-quality").get_json()
    assert body["excursion"] == {"sources": {}, "included": 0, "excluded": 0, "total": 0}
    assert body["efficiency"] == {"bins": [], "n": 0, "median": None}
    assert body["scatter"] == []
