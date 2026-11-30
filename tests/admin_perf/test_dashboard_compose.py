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

WEAK_RUNNER = "v250-open-weak-runner"   # its leg banks on the frozen day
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
    weak_runner = gb._trade(WEAK_RUNNER, "AAPL", status="open", entry=100.0, shares=10,
                            legs=[{"fraction": 0.5, "exit_price": 108.0, "r": 1.6, "reason": "tp1",
                                   "closed_at": "2026-11-04T10:00:00+00:00"}])
    weak_runner["ledger"] = "weak"
    seed_store("trades", gb.trades() + [runner, weak_runner])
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
    from swingbot.admin.api_v1.dashboard import _realized_parts
    weak_closed = _realized_parts([t for t in _rows() if is_weak(t) and t["id"] != WEAK_RUNNER], mode)
    assert body["realized_weak"]["n"] == len(weak_closed) + 1   # the open weak leg counts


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
