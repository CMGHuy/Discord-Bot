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
    monkeypatch.setattr(pv, "bars_kept", lambda: True)    # the refresher runs beside the admin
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


def _count_loads(monkeypatch) -> list[str]:
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        calls.append(type(self).__name__)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Repository, "list_all", counting)
    return calls


def test_a_dims_block_with_a_live_stored_view_is_that_view(views_on, monkeypatch):
    """v249 V249-2: each `dims=` block goes through the single form's `serve`."""
    _store(CASES["/api/v1/analytics/by-dimension?dim=strategy"])
    single = views_on.get("/api/v1/analytics/by-dimension?dim=strategy")
    assert _view(single) == "hit"
    calls = _count_loads(monkeypatch)
    response = views_on.get("/api/v1/analytics/by-dimension?dims=strategy")
    assert response.status_code == 200
    assert response.get_json()["blocks"]["strategy"] == single.get_json()
    assert "TradeRepository" not in calls, calls              # every block a hit: no trade load


def test_a_dims_request_mixing_hits_and_computed_blocks_loads_the_trades_once(views_on, monkeypatch):
    _store(CASES["/api/v1/analytics/by-dimension?dim=strategy"])
    calls = _count_loads(monkeypatch)
    response = views_on.get("/api/v1/analytics/by-dimension?dims=strategy,horizon,direction,dow",
                            headers=FRESH)
    assert response.status_code == 200
    assert set(response.get_json()["blocks"]) == {"strategy", "horizon", "direction", "dow"}
    assert calls.count("TradeRepository") == 1, calls
    calls.clear()
    response = views_on.get("/api/v1/analytics/by-dimension?dims=strategy,horizon,direction,dow")
    assert response.status_code == 200
    assert calls.count("TradeRepository") == 1, calls     # strategy a hit, the rest computed once


def test_a_failing_trade_load_leaves_a_stored_hit_block_whole(views_on, monkeypatch):
    _store(CASES["/api/v1/analytics/by-dimension?dim=strategy"])
    single = views_on.get("/api/v1/analytics/by-dimension?dim=strategy").get_json()
    attempts: list[object] = []

    def broken(scope, **_kw):
        attempts.append(scope)
        raise RuntimeError("db down")

    monkeypatch.setattr(view_bodies, "scoped_closed", broken)
    response = views_on.get("/api/v1/analytics/by-dimension?dims=strategy,horizon,dow")
    assert response.status_code == 200
    blocks = response.get_json()["blocks"]
    assert blocks["strategy"] == single
    failed = {"error": {"code": "dimension_failed", "message": "This breakdown could not be computed."}}
    assert blocks["horizon"] == failed and blocks["dow"] == failed
    assert "db down" not in response.get_data(as_text=True)
    assert len(attempts) == 1, attempts


@pytest.mark.parametrize("dims, state", [
    ("strategy", "hit"),
    ("strategy,dow", "miss"),          # a computed block after a hit
    ("dow,strategy", "miss"),          # the hit last never hides the computed block
    ("dow,horizon", "miss"),
])
def test_a_dims_request_reports_one_combined_view_state(views_on, dims, state):
    _store(CASES["/api/v1/analytics/by-dimension?dim=strategy"])
    assert _view(views_on.get(f"/api/v1/analytics/by-dimension?dims={dims}")) == state


@pytest.mark.parametrize("states, combined", [
    (["hit", "hit"], "hit"),
    (["off", "off"], "off"),
    (["miss", "miss"], "miss"),
    (["hit", "miss"], "miss"),
    (["miss", "hit"], "miss"),
    (["hit", "off"], "miss"),
    (["off", "hit"], "miss"),
    (["off", "miss"], "miss"),
    (["hit", ""], "hit"),               # a block that never reached serve says nothing
    (["", ""], ""),
])
def test_combine_view_states_rule(admin_app, states, combined):
    with admin_app.test_request_context("/api/v1/analytics/by-dimension?dims=strategy"):
        assert prebuilt_read.combine_view_states(states) == combined
        assert prebuilt_read.request_view_state() == combined


def test_take_view_state_returns_and_clears(admin_app, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    with admin_app.test_request_context("/api/v1/analytics/heat-grid"):
        assert prebuilt_read.take_view_state() == ""
        prebuilt_read.serve("analytics.heat_grid", lambda: {})
        assert prebuilt_read.take_view_state() == "off"
        assert prebuilt_read.request_view_state() == ""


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


def test_the_stored_read_never_loads_a_whole_row_to_compare_fingerprints(views_on, monkeypatch):
    """Final fix F7a: one conditional read; a moved input never loads the stored doc."""
    from swingbot.core.db.repositories.admin_snapshots import AdminSnapshotRepository
    url = "/api/v1/analytics/heat-grid"
    _store(CASES[url])

    def boom(*_a, **_kw):
        raise AssertionError("the admin loaded a whole stored row to compare fingerprints")
    monkeypatch.setattr(AdminSnapshotRepository, "read", boom)
    reads: list[str] = []
    real = AdminSnapshotRepository.read_if_fingerprint

    def counted(self, key, fingerprint, **kw):
        reads.append(key)
        return real(self, key, fingerprint, **kw)
    monkeypatch.setattr(AdminSnapshotRepository, "read_if_fingerprint", counted)
    assert _view(views_on.get(url)) == "hit" and reads == [CASES[url]]
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-f7a-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    assert _view(views_on.get(url)) == "miss" and reads == [CASES[url]] * 2


def test_forced_fresh_takes_the_miss_path_over_a_live_row(views_on):
    _store("analytics.heat_grid")
    assert _view(views_on.get("/api/v1/analytics/heat-grid", headers=FRESH)) == "miss"
    assert _view(views_on.get("/api/v1/analytics/heat-grid")) == "hit"


@pytest.mark.parametrize("url", ["/api/v1/analytics/performance?strategy=RSI",
                                 "/api/v1/analytics/by-dimension?dim=strategy&ledger=weak",
                                 "/api/v1/analytics/heat-grid?direction=bullish"])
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


def test_a_failing_row_read_is_a_miss_never_an_error(views_on, monkeypatch):
    _store("analytics.heat_grid")

    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(prebuilt_read, "admin_snapshot_repo", boom)
    assert _view(views_on.get("/api/v1/analytics/heat-grid")) == "miss"


def test_one_request_reads_the_fingerprints_once(admin_app, monkeypatch):
    reads: list[int] = []

    def read_all():
        reads.append(1)
        return {name: name for name in fingerprints.FINGERPRINTS}
    monkeypatch.setattr(fingerprints, "read_all", read_all)
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    by_key = {s.key: s for s in pv.views()}
    heat, band = by_key["analytics.heat_grid"], by_key["analytics.variance_band"]
    with admin_app.test_request_context("/api/v1/analytics/heat-grid"):
        assert prebuilt_read.request_view_state() == ""      # never called serve
        first = prebuilt_read.live_view_fingerprint(heat)
        assert prebuilt_read.live_view_fingerprint(heat) == first
        assert prebuilt_read.live_view_fingerprint(band) != first
    assert reads == [1]


def test_generated_at_is_the_build_time_on_a_hit_and_the_compute_time_on_a_miss(views_on, monkeypatch):
    miss = views_on.get("/api/v1/cancel-precision").get_json()
    monkeypatch.setattr(admin_snapshots, "_now", lambda: gb.FROZEN_NOW - dt.timedelta(minutes=5))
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
