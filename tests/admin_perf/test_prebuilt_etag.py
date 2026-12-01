"""v250 V250-17: fingerprint ETags on the prebuilt analytics routes (spec B4)."""
from __future__ import annotations

from datetime import datetime

import pytest
from werkzeug.datastructures import MultiDict

from swingbot import config
from swingbot.admin import build_identity, principals
from swingbot.admin.api_v1 import cancel_precision, conditional as cond, prebuilt_read, single_flight
from swingbot.core.analytics import admin_snapshots, view_bodies
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.db.repositories.admin_users import admin_users_repo
from swingbot.core.infra import store_generation
from swingbot.core.marketdata import fx_convert
from tests.admin.conftest import VIEWER_PASSWORD, VIEWER_USERNAME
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


def test_a_viewer_never_revalidates_the_admins_tag(etag_on):
    admin_tag = _tag(etag_on.get(HEAT))
    admin_users_repo().create_user(VIEWER_USERNAME, principals.hash_password(VIEWER_PASSWORD))
    login = etag_on.post("/api/v1/session",
                         json={"username": VIEWER_USERNAME, "password": VIEWER_PASSWORD})
    assert login.status_code == 200, login.get_json()
    assert _tag(etag_on.get(HEAT, headers={"If-None-Match": admin_tag})) != admin_tag


def test_a_new_build_gives_a_200_with_a_new_tag(etag_on, monkeypatch):
    tag = _tag(etag_on.get(HEAT))
    monkeypatch.setattr(build_identity, "build_version", lambda: "ffffffffffffffff|swing-bot:next")
    assert _tag(etag_on.get(HEAT, headers={"If-None-Match": tag})) != tag


@pytest.mark.parametrize("url", URLS)
def test_an_unauthenticated_request_gets_a_401_without_a_tag(etag_on, admin_app, url):
    response = admin_app.test_client().get(url, headers={"If-None-Match": "*"})
    assert response.status_code == 401, response.status_code
    assert "ETag" not in response.headers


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
