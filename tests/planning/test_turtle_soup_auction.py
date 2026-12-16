"""v267 § 1: Turtle Soup is a market-on-open order filled at the 09:30 auction."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.market.strategy_types import TURTLE_SOUP
from swingbot.core.planning import builders, exit_sim, gap_reclaim
from swingbot.core.planning.plan_engine import PlanStatus
from tests.helpers import make_ohlcv
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_market_open import _Log, _env, _tr

SUNDAY_NIGHT = dt.datetime(2026, 12, 6, 21, 30, tzinfo=US_MARKET_TZ)
MONDAY_OPEN = dt.datetime(2026, 12, 7, 9, 31, tzinfo=US_MARKET_TZ)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", True)
    monkeypatch.setattr(config, "GAP_RECLAIM_ATR", 0.5)


def _soup(**kw):
    base = dict(source="strategy", strategy=TURTLE_SOUP, entry_type="market",
                trigger_price=100.0, entry_price=100.0, stop_loss=98.25, tp1=103.0,
                tp1_fraction=1.0, tp2=None, created_at="2026-12-04",
                status=PlanStatus.PENDING, stop_ceiling_pct=10.0)
    base.update(kw)
    return _plan(**base)


def _settled(plan):
    builders._settle_market_entry(plan, None, 0, plan.created_at)   # df unused on these paths
    return plan


@pytest.mark.parametrize("knob", [True, False])
def test_turtle_soup_waits_for_the_auction_under_23x5(monkeypatch, knob):
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", knob)
    plan = _settled(_soup())
    assert (plan.status, plan.waits_next_open, plan.entry_price) == (PlanStatus.PENDING, True, None)
    assert (plan.reclaim_atr, plan.reclaim_level) == (None, None)
    assert gap_reclaim.waits_for_open(plan) is True
    assert gap_reclaim.auction_entry_applies(plan) is True
    assert gap_reclaim.next_open_applies(plan) is False


def test_the_rth_model_keeps_the_fill_at_build(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    plan = _settled(_soup())
    assert (plan.status, plan.entry_price, plan.waits_next_open) == (PlanStatus.ACTIVE, 100.0, None)
    assert plan.status_history[-1]["reason"] == "market_entry"
    assert gap_reclaim.auction_entry_applies(plan) is False


def test_other_market_plans_keep_todays_settlement(monkeypatch):
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", False)
    plan = _settled(_soup(strategy="Fibonacci"))
    assert plan.status == PlanStatus.ACTIVE
    assert gap_reclaim.auction_entry_applies(plan) is False


def test_limit_and_stop_entries_pass_through():
    plan = _settled(_soup(entry_type="limit", entry_price=None))
    assert (plan.status, plan.waits_next_open) == (PlanStatus.PENDING, None)


@pytest.mark.parametrize("open_price, decision", [
    (99.0, gap_reclaim.FILL_OPEN),                 # beyond a stamped X: still no reclaim wait
    (98.0, gap_reclaim.OPEN_THROUGH_STOP),
    (200.0, gap_reclaim.RISK_CAP),
])
def test_decide_at_open_never_rests_turtle_soup_for_a_reclaim(open_price, decision):
    plan = _settled(_soup())
    plan.reclaim_level = 99.5
    assert gap_reclaim.decide_at_open(plan, open_price) == decision


def test_a_confluence_plan_with_the_same_level_still_rests():
    plan = _soup(source="confluence", strategy="S/R Confluence", waits_next_open=True,
                 entry_price=None, reclaim_level=99.5)
    assert gap_reclaim.decide_at_open(plan, 99.0) == gap_reclaim.RECLAIM_WAIT


def test_the_live_plan_fills_at_the_first_regular_poll_of_the_deciding_session():
    log = _Log()
    store, mgr = _env(_settled(_soup()), [101.0, 101.0], trade_log=log)
    assert _tr(mgr.poll(now=SUNDAY_NIGHT)) == []
    events = mgr.poll(now=MONDAY_OPEN)
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 101.0
    assert store.get("p1").status_history[-1]["reason"] == "next_open_fill"
    assert ("fill", "p1", 101.0) in log.calls


def test_an_auction_open_through_the_stop_cancels():
    store, mgr = _env(_settled(_soup()), [98.0])
    assert _tr(mgr.poll(now=MONDAY_OPEN)) == ["cancelled_open_through_stop"]


def test_the_replay_is_unchanged_for_a_waiting_turtle_soup_plan(monkeypatch):
    df = make_ohlcv([100.0, (101.0, 104.0, 100.5, 103.5), 103.0, 103.0])
    waiting = _settled(_soup())
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    filled = _settled(_soup())
    assert exit_sim._market_exit(df, 0, waiting, False, 10) == \
        exit_sim._market_exit(df, 0, filled, False, 10)
