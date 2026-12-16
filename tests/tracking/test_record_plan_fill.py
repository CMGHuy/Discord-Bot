"""TradeLog.record_plan_fill: moving a stop_entry plan's placeholder trade
(logged by scan_run.py at scan-detection time, while the plan is still
PENDING) onto its real fill price -- without creating a second trade record.

Production incident, 2026-09-10: QCOM's stop_entry plan got a placeholder
trade at detection time (entry=trigger price) and PlanManager._on_event's
"filled" handler then called log_trade() AGAIN at actual fill, leaving two
open trades sharing one plan_id. close_plan_trade() only ever finds and
closes the first; the second -- the one the admin UI actually displays, since
its plan/trade join keeps the LAST trade per plan_id -- never closed, no
matter how far price ran past its stop.
"""
import json

import pytest




def test_record_plan_fill_updates_the_placeholder_in_place(tlog):
    trade_id = tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")

    result_id = tlog.record_plan_fill("p1", 174.72)

    assert result_id == trade_id
    open_trades = [t for t in tlog.get_trades(status=None, limit=None)
                   if t.get("plan_id") == "p1"]
    assert len(open_trades) == 1, (
        "record_plan_fill must UPDATE the existing placeholder, never add a "
        "second trade record for the same plan_id"
    )
    assert open_trades[0]["entry"] == 174.72
    assert open_trades[0]["status"] == "open"


def test_record_plan_fill_keeps_the_shares_fixed_at_issue(tlog):
    tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")
    before = dict(next(t for t in tlog.get_trades(status=None, limit=None)
                       if t["plan_id"] == "p1"))

    tlog.record_plan_fill("p1", 172.0)

    after = next(t for t in tlog.get_trades(status=None, limit=None)
                 if t["plan_id"] == "p1")
    assert after["shares"] == before["shares"], "v267: shares are fixed at issue"
    assert after["entry"] == 172.0
    assert after["position_value"] == pytest.approx(before["shares"] * 172.0, abs=0.01)
    assert after.get("sizing_mode") == before.get("sizing_mode")


def test_a_placeholder_without_shares_is_sized_from_the_fill(tlog):
    tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")
    placeholder = next(t for t in tlog.get_trades(status=None, limit=None) if t["plan_id"] == "p1")
    tlog._db_upsert({**placeholder, "shares": 0})

    tlog.record_plan_fill("p1", 174.72)

    after = next(t for t in tlog.get_trades(status=None, limit=None) if t["plan_id"] == "p1")
    assert after["shares"] > 0


def test_record_plan_fill_returns_none_when_no_placeholder_exists(tlog):
    assert tlog.record_plan_fill("nonexistent-plan", 100.0) is None


def test_record_plan_fill_ignores_an_already_closed_trade(tlog):
    trade_id = tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")
    tlog.close_plan_trade("p1", {"fraction": 1.0, "exit_price": 171.0,
                                  "r": -1.0, "reason": "loss"}, "loss")

    assert tlog.record_plan_fill("p1", 174.72) is None
    closed = next(t for t in tlog.get_trades(status=None, limit=None)
                 if t["id"] == trade_id)
    assert closed["status"] == "loss"
    assert closed["entry"] == 174.5   # untouched
