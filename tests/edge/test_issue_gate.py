"""v267 spec § 3 / Handoff 3-4: heat at issue counts resting plans; a breach is a rejection."""
import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.edge import ext_brake, issue_gate

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


@pytest.fixture(autouse=True)
def caps(monkeypatch):
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)


def _trade(ticker, risk_pct, plan_id=None):
    return {"ticker": ticker, "risk_pct": risk_pct, "plan_id": plan_id, "status": "open"}


def _plan(plan_id, ticker="AAA", status="PENDING", **kw):
    return SimpleNamespace(plan_id=plan_id, ticker=ticker, status=status, **kw)


def _twin_frames(*tickers):
    close = 100.0 + np.cumsum(np.sin(np.arange(120)))     # identical series: corr 1.0
    frame = pd.DataFrame({"Close": close}, index=pd.bdate_range("2026-06-01", periods=120))
    return {t: frame.copy() for t in tickers}


def test_resting_rows_are_pending_plans_without_a_trade_row():
    rows = issue_gate.resting_rows([_trade("BBB", 1.0, plan_id="p2")],
                                   [_plan("p1"), _plan("p2", "BBB"), _plan("p3", status="ACTIVE")], 1.0)
    assert rows == [{"ticker": "AAA", "plan_id": "p1", "risk_pct": 1.0, "resting": True}]


def test_pending_plan_with_placeholder_counts_once():
    book = [_trade("AAA", 5.0, plan_id="p1")]          # the placeholder row of PENDING p1
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=[_plan("p1")]) is None


def test_resting_plans_breach_portfolio_heat():
    book = [_trade("AAA", 1.5), _trade("BBB", 1.5)]
    two = [_plan("r1", "CCC"), _plan("r2", "DDD")]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=two) is None   # 3+2+1 = 6
    three = [*two, _plan("r3", "EEE")]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book,
                                      plans=three) == issue_gate.PORTFOLIO_HEAT == "portfolio heat"


def test_resting_plans_count_in_correlated_heat():
    frames = _twin_frames("AAA", "BBB")
    two = [_plan("r1", "AAA"), _plan("r2", "AAA")]
    assert issue_gate.issue_rejection("BBB", frames, CFG, open_trades=[], plans=two) is None   # 2+1 = 3
    three = [*two, _plan("r3", "AAA")]
    assert issue_gate.issue_rejection("BBB", frames, CFG, open_trades=[],
                                      plans=three) == issue_gate.CORRELATED_HEAT == "correlated heat"


def test_the_candidate_is_counted_at_the_account_risk_pct():
    book = [_trade("AAA", 4.5)]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=[]) is None
    assert issue_gate.issue_rejection("ZZZ", {}, {**CFG, "risk_pct": 2.0}, open_trades=book,
                                      plans=[]) == "portfolio heat"


def test_an_empty_book_issues():
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=[], plans=[]) is None


@pytest.mark.parametrize("effective", [True, False])
def test_stamp_issue_records_the_effective_switch(monkeypatch, effective):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: effective)
    plan = _plan("p1", ext_eligible=None)
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is effective


def test_stamp_issue_never_rewrites_a_stamped_plan(monkeypatch):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: pytest.fail("re-read the switch"))
    plan = _plan("p1", ext_eligible=False)
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is False


def test_stamp_issue_sets_the_field_on_a_plan_without_it(monkeypatch):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: True)
    plan = SimpleNamespace(plan_id="p1")
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is True


def test_log_rejection_wording(caplog):
    with caplog.at_level(logging.INFO, logger="swingbot.core.edge.issue_gate"):
        issue_gate.log_rejection("AAA", "portfolio heat")
    assert "AAA: plan rejected (portfolio heat) -- not stored, not posted" in caplog.text
