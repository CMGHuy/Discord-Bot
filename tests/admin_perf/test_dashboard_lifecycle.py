"""v250 V250-20/V250-21: the Dashboard's lifecycle strips read their inputs once per request and
never rank or serialise plans (spec § B7.16). Bodies stay byte-identical: the goldens in
test_golden_endpoints.py and test_today_block.py pin them."""
from __future__ import annotations

import importlib

import pytest

PATHS = ("/api/v1/dashboard", "/api/v1/dashboard?mode=today", "/api/v1/dashboard?mode=all")


def _boom(*_args, **_kwargs):
    raise AssertionError("the Dashboard ranked or serialised the plans")


def test_plan_counts_equal_the_plans_board_counts(golden_seed, frozen_clock):
    queries = importlib.import_module("swingbot.admin.queries")
    from swingbot.core.planning.plan_store import PlanStore
    counts = queries.plan_counts(PlanStore().all())
    assert counts == queries._plan_rows()["counts"]
    assert list(counts) == list(queries._ALL_PLAN_STATUSES)


@pytest.mark.parametrize("path", PATHS)
def test_the_lifecycle_counts_never_rank_or_serialise_plans(golden_seed, frozen_clock, logged_in,
                                                            monkeypatch, path):
    before = logged_in.get(path).get_json()
    monkeypatch.setattr("swingbot.admin.queries._ranked_plan_rows", _boom)
    monkeypatch.setattr("swingbot.admin.queries.plan_to_dict", _boom)
    after = logged_in.get(path).get_json()
    assert after["lifecycle"] != {}
    assert after == before


def test_mode_all_reads_the_lifecycle_inputs_once(golden_seed, frozen_clock, logged_in, monkeypatch):
    queries = importlib.import_module("swingbot.admin.queries")
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    real_counts, real_marks = queries.plan_counts, trades_api.lifecycle_marks
    seen: list[str] = []
    monkeypatch.setattr(queries, "plan_counts", lambda plans: seen.append("counts") or real_counts(plans))
    monkeypatch.setattr(trades_api, "lifecycle_marks",
                        lambda trades: seen.append("marks") or real_marks(trades))
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert sorted(seen) == ["counts", "marks"]
    assert body["lifecycle"] != {} and body["today"]["lifecycle"] != {}


def test_a_failing_lifecycle_read_blanks_both_strips_and_nothing_else(golden_seed, frozen_clock,
                                                                      logged_in, monkeypatch):
    whole = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    monkeypatch.setattr("swingbot.admin.api_v1.trades.lifecycle_marks", _boom)
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert body["lifecycle"] == {} and body["today"]["lifecycle"] == {}
    rest = ("lifecycle", "today")
    assert {k: v for k, v in body.items() if k not in rest} == {k: v for k, v in whole.items() if k not in rest}
    assert body["today"]["realized"] == whole["today"]["realized"]


@pytest.mark.parametrize("path", PATHS)
def test_the_dashboard_never_builds_the_closed_table_rows(golden_seed, frozen_clock, logged_in,
                                                          monkeypatch, path):
    before = logged_in.get(path).get_json()
    monkeypatch.setattr("swingbot.admin.api_v1.trades.build_rows", _boom)
    after = logged_in.get(path).get_json()
    assert after["lifecycle"] != {}
    assert after == before
