"""V192-13: the live scan builds a waiting market plan with a_t and X from
completed bars and the alert time stamped."""
import datetime as dt
from types import SimpleNamespace

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import gap_reclaim as gr
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.scanning import engine
from tests.helpers import make_ohlcv

AFTER_CLOSE = dt.datetime(2026, 10, 13, 16, 30, tzinfo=US_MARKET_TZ)
INTRADAY = dt.datetime(2026, 10, 13, 12, 0, tzinfo=US_MARKET_TZ)


@pytest.fixture(autouse=True)
def v2_on(monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(config, "CLAMP_STOP_TO_HARD_CAP", True)
    monkeypatch.setattr(config, "MIN_RISK_REWARD_RATIO", 1.5)
    monkeypatch.setattr(config, "MAX_RISK_REWARD_RATIO", 2.5)


@pytest.fixture
def knobs(monkeypatch):
    def set_(next_open, g):
        monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", next_open)
        monkeypatch.setattr(config, "GAP_RECLAIM_ATR", g)
    return set_


def _frame(n=60):
    """Bars ending Tuesday 2026-10-13, ATR14 real (H - L = 5% of the price, so
    a_t = 5 and X = E -/+ 1.25 sits inside the 1.5 stop). The 20-bar high (102.5)
    and low (97.5) stay beyond the scenario target, so the plan is a market plan,
    not a breakout stop entry."""
    df = make_ohlcv([100.0] * n, spread=0.025)
    df.index = pd.bdate_range(end="2026-10-13", periods=n)
    return df


def _scenario(direction="bullish"):
    stop, target = (98.5, 102.4) if direction == "bullish" else (101.5, 97.6)
    return SimpleNamespace(direction=direction, entry=100.0, stop_loss=stop, take_profit=target,
                           target_sources=["EMA21"], stop_sources=["Rolling support"])


def _attach(df, now, direction="bullish"):
    item = SimpleNamespace(plan_v2=None)
    engine.attach_plan_v2(item, _scenario(direction), df, "AAPL", "4w", level_map=None,
                          issued_at=now.isoformat(), now=now)
    return item.plan_v2


@pytest.mark.invariant
@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_after_the_close_the_scan_builds_a_waiting_plan_from_bar_t(knobs, direction):
    knobs(True, 0.25)
    df = _frame()
    plan = _attach(df, AFTER_CLOSE, direction)
    assert plan.status == PlanStatus.PENDING and plan.entry_price is None
    assert gr.waits_for_open(plan) and plan.issued_at == AFTER_CLOSE.isoformat()
    a_t = gr.atr_at(df, len(df) - 1)
    assert plan.reclaim_atr == a_t
    assert plan.reclaim_level == gr.reclaim_level_for(plan.trigger_price, a_t, 0.25, direction)


@pytest.mark.invariant
def test_intraday_the_forming_bar_never_reaches_a_t(knobs):
    knobs(True, 0.25)
    df = _frame()
    plan = _attach(df, INTRADAY)
    assert plan.reclaim_atr == gr.atr_at(df.iloc[:-1], len(df) - 2)
    moved = df.copy()
    moved.iloc[-1, moved.columns.get_loc("High")] *= 1.3     # the forming bar's range moves
    moved.iloc[-1, moved.columns.get_loc("Low")] *= 0.8
    again = _attach(moved, INTRADAY)
    assert (again.reclaim_atr, again.reclaim_level) == (plan.reclaim_atr, plan.reclaim_level)
