"""v250 V250-17: fingerprint ETags on the prebuilt analytics routes (spec B4)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from flask import request
import pytest
from werkzeug.datastructures import MultiDict

from swingbot import config
from swingbot.admin import build_identity, principals
from swingbot.admin.api_v1 import analytics, cancel_precision, conditional as cond, prebuilt_read, single_flight
from swingbot.core.analytics import admin_snapshots, fingerprints, page_bodies, view_bodies
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.db.repositories.admin_users import admin_users_repo
from swingbot.core.infra import store_generation, store_snapshot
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
    monkeypatch.setattr(pv, "bars_kept", lambda: True)    # the refresher runs beside the admin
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
    was = store_generation.connected()
    store_generation.set_connected(False)
    try:
        assert _tag(etag_on.get(HEAT))
    finally:                       # module-global: never leak a disconnected listener to the next test
        store_generation.set_connected(was)


def test_cancel_precision_outside_the_prebuilt_set_carries_no_tag(etag_on, monkeypatch):
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", False)
    monkeypatch.setattr(admin_snapshots, "SNAPSHOT_ROUTES",
                        admin_snapshots.SNAPSHOT_ROUTES - {"analytics.cancel_precision"})
    _untagged(etag_on.get("/api/v1/cancel-precision", headers={"If-None-Match": "*"}))


META_URLS = {"/api/v1/analytics/performance": "analytics.performance:main",
             "/api/v1/analytics/equity-curve?ledger=weak": "analytics.equity_curve:weak"}


def _as_of_feed(monkeypatch) -> dict:
    """``analytics._fx_as_of`` answering ``feed["as_of"]``; ``feed["calls"]`` counts the calls."""
    feed = {"as_of": "2026-11-03", "calls": 0}

    def as_of(tickers):
        list(tickers)
        feed["calls"] += 1
        return feed["as_of"]
    monkeypatch.setattr(analytics, "_fx_as_of", as_of)
    return feed


@pytest.mark.parametrize("stored", [False, True], ids=["miss", "hit"])
@pytest.mark.parametrize("url", list(META_URLS))
def test_a_moved_fx_as_of_gives_a_meta_route_a_200_with_a_new_tag(etag_on, monkeypatch, url, stored):
    """Final fix F3: the tag covers the market_meta.as_of the body carries (no fingerprint does)."""
    feed = _as_of_feed(monkeypatch)
    if stored:
        spec = next(s for s in pv.views() if s.key == META_URLS[url])
        res = pv.build_view(spec)
        admin_snapshot_repo().put(spec.key, res.doc, res.inputs, stale_inputs=False,
                                  computed_at=datetime.fromisoformat(res.inputs["computed_at"]))
    first = etag_on.get(url)
    tag = _tag(first)
    assert first.get_json()["market_meta"]["as_of"] == "2026-11-03" and feed["calls"] == 1
    assert etag_on.get(url, headers={"If-None-Match": tag}).status_code == 304
    feed["as_of"] = "2026-11-04"                      # a new FX bar day in the pair file
    second = etag_on.get(url, headers={"If-None-Match": tag})
    assert _tag(second) != tag
    assert second.get_json()["market_meta"]["as_of"] == "2026-11-04"
    assert feed["calls"] == 3, "the body's as_of was computed apart from the tag's"


def test_a_route_without_market_meta_never_computes_as_of_for_its_tag(etag_on, monkeypatch):
    feed = _as_of_feed(monkeypatch)
    tag = _tag(etag_on.get(HEAT))
    assert etag_on.get(HEAT, headers={"If-None-Match": tag}).status_code == 304
    assert feed["calls"] == 0


def test_with_the_refresher_off_cancel_precision_is_todays_untagged_read(etag_on, monkeypatch):
    """Final fix F7b: nothing rewrites the bars row then, so its view is treated as absent."""
    monkeypatch.setattr(pv, "bars_kept", lambda: False)

    def boom(*_a, **_kw):
        raise AssertionError("a stored cancel-precision view was read with the refresher off")
    monkeypatch.setattr(prebuilt_read, "admin_snapshot_repo", boom)
    response = etag_on.get("/api/v1/cancel-precision", headers={"If-None-Match": "*"})
    _untagged(response)
    assert response.headers["Server-Timing"].endswith("view;desc=off")


def test_etag_inputs_name_the_view_or_nothing(etag_on, admin_app):
    with admin_app.test_request_context("/api/v1/analytics/by-dimension?dim=dow"):
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict({"dim": "nope"})) == ()
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict()) == ()
        assert prebuilt_read.etag_inputs("analytics.journal", MultiDict()) == ()
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict({"dim": "dow"}))[0] == \
            "analytics.by_dimension"


# --- v250 V250-17b: the fingerprint in the memo and flight keys -------------------------------

CANCEL, STRATEGIES = "/api/v1/cancel-precision", "/api/v1/analytics/strategies"


def _flight_keys(monkeypatch) -> list[str]:
    """Every single-flight key, in request order; the real flight still runs."""
    keys: list[str] = []
    real = single_flight.run

    def run(key, compute):
        keys.append(key)
        return real(key, compute)
    monkeypatch.setattr(single_flight, "run", run)
    return keys


def _move_bars() -> None:
    """A refresher bar write: moves the bars fingerprint and nothing the memo key reads."""
    now = datetime.now(timezone.utc)
    assert admin_snapshot_repo().put(
        fingerprints.BARS_ROW_KEY, {"tickers": 1},
        {"computed_at": now.isoformat(), "signature": uuid.uuid4().hex, "tickers": 1},
        computed_at=now, stale_inputs=False)


def test_a_bars_write_rebuilds_the_cancel_precision_memo(etag_on, monkeypatch):
    """Hole 1 (preflight F2): the memo ignored bars and account, which the view declares."""
    builds: list[int] = []
    real = view_bodies.cancel_precision_body

    def counted(**kw):
        builds.append(1)
        return real(**kw)
    monkeypatch.setattr(view_bodies, "cancel_precision_body", counted)
    first = _tag(etag_on.get(CANCEL))
    _move_bars()
    assert _tag(etag_on.get(CANCEL, headers={"If-None-Match": first})) != first
    assert len(builds) == 2, "a memoised body was served under the newer fingerprint's tag"


def test_a_request_after_an_input_moved_never_joins_the_older_flight(etag_on, admin_app, monkeypatch):
    """Hole 2 (preflight F1): flights are joined by key, so the key must carry the tag's fingerprint."""
    keys = _flight_keys(monkeypatch)
    first = _tag(etag_on.get(HEAT))
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-17b-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    assert _tag(etag_on.get(HEAT)) != first and len(keys) == 2
    assert keys[0] != keys[1], "a newer request would join the older leader's flight"
    spec = next(s for s in pv.views() if s.key == "analytics.heat_grid")
    with admin_app.test_request_context(HEAT):
        live = prebuilt_read.live_view_fingerprint(spec)
    assert keys[1].endswith(f"#fp={live}")


def test_the_flight_key_carries_the_fingerprint_the_tag_hashed(etag_on, admin_app):
    with admin_app.test_request_context(HEAT):
        assert prebuilt_read.tag_fingerprint() is None
        before = single_flight.request_key()
        inputs = prebuilt_read.etag_inputs("analytics.heat_grid", request.args)
        assert prebuilt_read.tag_fingerprint() == inputs[2]
        assert single_flight.request_key() == f"{before}#fp={inputs[2]}"


def test_the_memo_key_ends_with_the_live_view_fingerprint_and_the_read_path(etag_on, admin_app):
    spec = pv.view_for("analytics.cancel_precision")
    with admin_app.test_request_context(CANCEL):
        key = cancel_precision._memo_key()
        assert len(key) == 5 and key[3] == prebuilt_read.live_view_fingerprint(spec)
        assert key[4] is False                      # no tagged miss in this context


def test_with_the_switch_off_both_keys_are_todays(etag_on, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    keys = _flight_keys(monkeypatch)

    def boom(**_kw):
        raise AssertionError("fingerprints read with the switch off")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    assert etag_on.get(HEAT).status_code == 200 and etag_on.get(CANCEL).status_code == 200
    assert keys[0].startswith("api_v1.analytics_heat_grid?#") and keys[1].startswith("api_v1.cancel_precision?#")
    assert all("#fp=" not in k and not k.endswith("#fresh") for k in keys)
    assert [len(k) for k in cancel_precision._MEMO] == [3]


@pytest.mark.parametrize("url, headers", [(HEAT, {"X-Swingbot-Fresh": "1"}),
                                          ("/api/v1/analytics/performance?strategy=RSI", {}),
                                          (STRATEGIES, {})])
def test_a_request_without_a_fingerprint_tag_keeps_todays_flight_key(etag_on, monkeypatch, url, headers):
    keys = _flight_keys(monkeypatch)
    response = etag_on.get(url, headers=headers)
    assert response.status_code == 200 and "ETag" not in response.headers
    assert len(keys) == 1 and "#fp=" not in keys[0]
    assert keys[0].endswith("#fresh") == bool(headers)


def test_a_failing_fingerprint_read_fails_nothing_and_is_read_once(etag_on, monkeypatch):
    keys = _flight_keys(monkeypatch)
    reads: list[int] = []

    def boom(**_kw):
        reads.append(1)
        raise RuntimeError("db down")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    for url in (CANCEL, HEAT):
        reads.clear()
        response = etag_on.get(url)
        assert response.status_code == 200 and "ETag" not in response.headers, url
        assert reads == [1], url
    assert all("#fp=" not in k for k in keys)
    assert [k[3] for k in cancel_precision._MEMO] == [None]


@pytest.mark.parametrize("url", [CANCEL, HEAT])
def test_the_keys_cost_no_fingerprint_read_beyond_the_tags(etag_on, monkeypatch, url):
    reads: list[int] = []
    real = fingerprints.read_all

    def read_all(**kw):
        reads.append(1)
        return real(**kw)
    monkeypatch.setattr(fingerprints, "read_all", read_all)
    _tag(etag_on.get(url))
    assert reads == [1]


# --- v250 V250-17c: a tagged miss reads past the store snapshot ------------------------------


@pytest.fixture
def notify_late(etag_on, monkeypatch):
    """The snapshot on and vouched for, with a V218-1 write in flight: neither the NOTIFY
    generation nor the (count, max(updated_at)) versions move when the database does."""
    was = store_generation.connected()
    monkeypatch.setattr(config, "ADMIN_STORE_SNAPSHOT", "on", raising=False)
    monkeypatch.setattr(store_generation, "token", lambda: (0, 0, 0))
    monkeypatch.setattr(store_snapshot, "_query_versions", lambda: ("v218-1", "unmoved"))
    store_snapshot.reset()
    store_generation.set_connected(True)
    yield etag_on
    store_snapshot.reset()
    store_generation.set_connected(was)


def _books_seen(monkeypatch) -> list[int]:
    """The length of the trades book each body build loaded."""
    seen: list[int] = []
    real = page_bodies._all_trades

    def all_trades(tl):
        rows = real(tl)
        seen.append(len(rows))
        return rows
    monkeypatch.setattr(page_bodies, "_all_trades", all_trades)
    return seen


def _no_direct(monkeypatch) -> None:
    def boom():
        raise AssertionError("read past the snapshot outside a fingerprint-tagged miss")
    monkeypatch.setattr(store_snapshot, "read_direct", boom)


def test_a_tagged_miss_reads_past_a_snapshot_the_notify_has_not_reached(notify_late, monkeypatch):
    seen = _books_seen(monkeypatch)
    first = _tag(notify_late.get(HEAT))
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-17c-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    second = notify_late.get(HEAT, headers={"If-None-Match": first})
    assert _tag(second) != first
    assert seen == [seen[0], seen[0] + 1], "the old book was served under the new fingerprint's tag"
    assert "snap;desc=off" in second.headers["Server-Timing"]


def test_a_tagged_cancel_precision_miss_never_reuses_a_body_read_through_the_snapshot(notify_late, monkeypatch):
    counts: list[int] = []
    real = view_bodies.cancel_precision_body

    def counted(**kw):
        counts.append(len(kw["plans"]))
        return real(**kw)
    monkeypatch.setattr(view_bodies, "cancel_precision_body", counted)
    fresh = {"X-Swingbot-Fresh": "1"}
    _untagged(notify_late.get(CANCEL, headers=fresh))      # the snapshot now holds today's plans
    seed_store("plans", gb.plans() + ae.cancel_plans())
    _untagged(notify_late.get(CANCEL, headers=fresh))      # fresh: through the snapshot, as before
    _tag(notify_late.get(CANCEL))
    assert counts[1] == counts[0], "a forced-fresh request stopped reading through the snapshot"
    assert len(counts) == 3 and counts[2] > counts[0],         "a tagged miss reused a memoised body built from the snapshot's plans"


@pytest.mark.parametrize("url, headers", [(HEAT, {"X-Swingbot-Fresh": "1"}),
                                          ("/api/v1/analytics/performance?strategy=RSI", {}),
                                          (STRATEGIES, {})])
def test_an_untagged_request_still_reads_through_the_snapshot(notify_late, monkeypatch, url, headers):
    _no_direct(monkeypatch)
    response = notify_late.get(url, headers=headers)
    _untagged(response)
    assert "snap;desc=off" not in response.headers["Server-Timing"]


def test_a_hit_and_the_switch_off_never_read_past_the_snapshot(notify_late, monkeypatch):
    spec = next(s for s in pv.views() if s.key == "analytics.heat_grid")
    res = pv.build_view(spec)
    admin_snapshot_repo().put(spec.key, res.doc, res.inputs, stale_inputs=False,
                              computed_at=datetime.fromisoformat(res.inputs["computed_at"]))
    _no_direct(monkeypatch)
    hit = notify_late.get(HEAT)
    assert _tag(hit) and hit.headers["Server-Timing"].endswith("view;desc=hit")
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    _untagged(notify_late.get(HEAT))


@pytest.mark.parametrize("url", list(META_URLS))
def test_a_tagged_meta_miss_loads_the_trades_book_once_and_past_the_snapshot(notify_late, monkeypatch, url):
    """The tag's as_of tickers and the computed body share one direct load (V250-19 fix)."""
    from swingbot.core.tracking import performance
    loads: list[bool] = []
    real = performance._load_trade_records

    def counted(*args, **kwargs):
        loads.append(store_snapshot.reading_direct())
        return real(*args, **kwargs)
    monkeypatch.setattr(performance, "_load_trade_records", counted)
    _tag(notify_late.get(url))
    assert loads == [True]


# --- v269 V269-2: the composite dims= tag ----------------------------------------------------

DIMS = "/api/v1/analytics/by-dimension?dims=strategy,dow"
DIMS_REVERSED = "/api/v1/analytics/by-dimension?dims=dow,strategy"


def test_a_dims_request_answers_a_bodiless_304(etag_on):
    tag = _tag(etag_on.get(DIMS))
    again = etag_on.get(DIMS, headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.get_data() == b""
    assert again.headers["ETag"] == tag


def test_a_dims_request_after_one_view_moved_gets_a_new_tag(etag_on):
    """Anti-goal 1: a tag that matches while one block's view moved would be a stale 304."""
    tag = _tag(etag_on.get(DIMS))
    seed_store("plans", gb.plans() + ae.cancel_plans())        # moves the strategy view's fingerprint
    assert etag_on.get(STRATEGY).status_code == 200
    moved = etag_on.get(DIMS, headers={"If-None-Match": tag})
    assert _tag(moved) != tag
    assert set(moved.get_json()["blocks"]) == {"strategy", "dow"}


def test_dims_order_is_part_of_the_tag(etag_on):
    forward, reverse = _tag(etag_on.get(DIMS)), _tag(etag_on.get(DIMS_REVERSED))
    assert forward != reverse
    assert list(etag_on.get(DIMS_REVERSED).get_json()["blocks"]) == ["dow", "strategy"]
    assert etag_on.get(DIMS, headers={"If-None-Match": forward}).status_code == 304
    assert etag_on.get(DIMS_REVERSED, headers={"If-None-Match": forward}).status_code == 200


def test_one_unreadable_dims_view_leaves_the_request_untagged(etag_on, monkeypatch):
    keys = _flight_keys(monkeypatch)
    real = prebuilt_read.live_view_fingerprint

    def flaky(spec):
        if spec.key.endswith(":dow"):
            raise RuntimeError("fingerprint unreadable")
        return real(spec)
    monkeypatch.setattr(prebuilt_read, "live_view_fingerprint", flaky)
    response = etag_on.get(DIMS, headers={"If-None-Match": "*"})
    assert response.status_code == 200
    _untagged(response)
    assert all("#fp=" not in k for k in keys), keys


@pytest.mark.parametrize("url, headers", [
    (DIMS, {"X-Swingbot-Fresh": "1"}),
    ("/api/v1/analytics/by-dimension?dims=strategy,dow&ledger=weak", {}),   # no view covers this scope
])
def test_a_dims_request_no_view_serves_carries_no_tag(notify_late, monkeypatch, url, headers):
    _no_direct(monkeypatch)
    response = notify_late.get(url, headers={**headers, "If-None-Match": "*"})
    _untagged(response)
    assert response.status_code == 200
    assert "snap;desc=off" not in response.headers["Server-Timing"]


@pytest.mark.parametrize("query", ["dims=strategy,tier", "dims=", "dim=strategy&dims=dow"])
def test_an_invalid_dims_request_is_a_400_without_a_tag(etag_on, query):
    response = etag_on.get(f"/api/v1/analytics/by-dimension?{query}", headers={"If-None-Match": "*"})
    assert response.status_code == 400
    _untagged(response)


@pytest.mark.parametrize("query", ["dims=strategy&foo=1", "dims=strategy&horizon=x"])
def test_a_dims_request_with_a_bad_scope_names_no_views(etag_on, query):
    args = MultiDict(pair.split("=") for pair in query.split("&"))
    assert prebuilt_read._request_views("analytics.by_dimension", args) is None
    response = etag_on.get(f"/api/v1/analytics/by-dimension?{query}", headers={"If-None-Match": "*"})
    assert response.status_code == 400
    _untagged(response)


def test_the_dims_flight_key_carries_the_joined_fingerprint(etag_on, admin_app, monkeypatch):
    keys = _flight_keys(monkeypatch)
    _tag(etag_on.get(DIMS))
    with admin_app.test_request_context(DIMS):
        assert prebuilt_read.etag_inputs("analytics.by_dimension", MultiDict({"dims": "strategy,tier"})) == ()
        assert prebuilt_read.tag_fingerprint() is None
        specs = prebuilt_read._request_views("analytics.by_dimension", request.args)
        assert [s.key for s in specs] == ["analytics.by_dimension:strategy", "analytics.by_dimension:dow"]
        inputs = prebuilt_read.etag_inputs("analytics.by_dimension", request.args)
        joined = "+".join(prebuilt_read.live_view_fingerprint(s) for s in specs)
        assert inputs[0] == "analytics.by_dimension" and inputs[2] == joined
        assert prebuilt_read.tag_fingerprint() == joined
    assert keys[0].endswith(f"#fp={joined}")
    seed_store("trades", gb.trades() + [gb._trade(
        "v269-2-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    _tag(etag_on.get(DIMS))
    assert keys[1] != keys[0], "a newer dims request would join the older leader's flight"


def test_a_tagged_dims_miss_block_reads_past_the_snapshot_and_a_hit_block_is_served(notify_late, monkeypatch):
    spec = next(s for s in pv.views() if s.key == "analytics.by_dimension:strategy")
    res = pv.build_view(spec)
    admin_snapshot_repo().put(spec.key, res.doc, res.inputs, stale_inputs=False,
                              computed_at=datetime.fromisoformat(res.inputs["computed_at"]))
    direct: list[bool] = []
    real = view_bodies.scoped_closed

    def scoped_closed(scope, **kw):
        direct.append(store_snapshot.reading_direct())
        return real(scope, **kw)
    monkeypatch.setattr(view_bodies, "scoped_closed", scoped_closed)
    response = notify_late.get(DIMS)
    _tag(response)
    blocks = response.get_json()["blocks"]
    assert set(blocks) == {"strategy", "dow"} and not any("error" in b for b in blocks.values())
    assert direct == [True], "the dow miss block's shared trade load read through the snapshot"
    assert "snap;desc=off" in response.headers["Server-Timing"]


# --- v269 V269-3: a partly failed dims= body is never tagged ----------------------------------

FIXED_BLOCK = {"error": {"code": "dimension_failed", "message": "This breakdown could not be computed."}}


def _dow_fails(monkeypatch) -> None:
    real = view_bodies._dimension_groups

    def flaky(scoped, dim):
        if dim == "dow":
            raise ValueError("relation trades_v2 does not exist")
        return real(scoped, dim)
    monkeypatch.setattr(view_bodies, "_dimension_groups", flaky)


def test_a_dims_body_with_an_error_block_is_never_tagged(etag_on, monkeypatch):
    whole = etag_on.get(DIMS)
    _tag(whole)
    assert cond.PARTIAL_HEADER not in whole.headers
    _dow_fails(monkeypatch)
    for _ in range(2):                         # the panel's Retry is a 200 again, never a 304
        response = etag_on.get(DIMS)
        assert response.status_code == 200 and "ETag" not in response.headers
        assert response.headers[cond.PARTIAL_HEADER] == "1"
        assert response.get_json()["blocks"]["dow"] == FIXED_BLOCK
        assert "trades_v2" not in response.get_data(as_text=True)


def test_a_flight_follower_of_a_partial_body_is_never_tagged(etag_on, monkeypatch):
    """`etagged` sits above `flight`: a follower replays the leader's frozen response with its own `g`."""
    _dow_fails(monkeypatch)
    led: list = []
    real = single_flight.run

    def run(key, compute):
        if not led:
            led.append(real(key, compute))
        return led[0]                          # every later request joins the first one's flight
    monkeypatch.setattr(single_flight, "run", run)
    leader, follower = etag_on.get(DIMS), etag_on.get(DIMS)
    for response in (leader, follower):
        assert response.status_code == 200 and "ETag" not in response.headers
        assert response.headers[cond.PARTIAL_HEADER] == "1"
    assert len(led) == 1
