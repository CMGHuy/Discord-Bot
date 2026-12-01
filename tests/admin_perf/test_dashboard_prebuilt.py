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
    seed_store("trades", [_runner(LEG_1, LEG_2)])      # the open runner only: no closed row is rewritten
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


def test_a_stored_leg_whose_trade_the_book_still_shows_open_is_a_miss(dash, monkeypatch):
    """Final fix F6: a book read through a lagging snapshot shows a trade open whose closed legs
    the stored row holds; composing both would count its banked legs twice."""
    from swingbot.admin.api_v1 import dashboard
    url = "/api/v1/dashboard?mode=all"
    stored = store_ledger("all")
    closed_id = stored.doc["main"][0]["id"]
    real = dashboard.TradeLog

    class Lagging(real):
        def get_trades(self, *a, **kw):
            rows = super().get_trades(*a, **kw)
            return [{**t, "status": "open"} if t.get("id") == closed_id else t for t in rows]
    monkeypatch.setattr(dashboard, "TradeLog", Lagging)
    state, body = _get(dash, url)
    assert state == "miss"
    assert _get(dash, url, **FRESH) == ("miss", body)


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
