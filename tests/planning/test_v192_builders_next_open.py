"""V192-5: with MARKET_ENTRY_NEXT_OPEN on, both builders leave market plans PENDING
with no entry price and the next-open marker; GAP_RECLAIM_ATR > 0 adds a_t and X
from bars through the creating bar. Knob off is pinned by the V192-1 plan golden."""
import types

import pytest

from swingbot import config
from swingbot.core.backtesting.backtest import ALL_STRATEGIES
from swingbot.core.market.strategy_types import TURTLE_SOUP
from swingbot.core.planning.builders import build_confluence_plan, build_strategy_plan
from tests.backtesting.test_v74_fixture import load_v74_fixture
from tests.helpers import make_ohlcv

V192_KEYS = {"reclaim_atr", "reclaim_level", "reclaim_session", "waits_next_open"}
#: dict keys the knob is allowed to change on a market plan
WAITING_KEYS = {"plan_id", "status", "status_history", "entry_price"} | V192_KEYS


@pytest.fixture
def knobs(monkeypatch):
    def set_(next_open, g):
        monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", next_open)
        monkeypatch.setattr(config, "GAP_RECLAIM_ATR", g)
    return set_


def _wavy(entry, n=60):
    """Bars whose ATR14 is real (H - L = 10% of the price) and flat closes at `entry`.
    The 5% half-range keeps the 104 / 96 targets inside the 20-bar range, so
    scenario_is_breakout leaves the plan a market plan, not a stop entry."""
    return make_ohlcv([entry] * n, spread=0.05)


def _confluence(direction="bullish", entry=100.0, stop=98.4, target=104.0, df=None):
    if direction == "bearish":
        stop, target = 2 * entry - stop, 2 * entry - target
    scenario = types.SimpleNamespace(direction=direction, entry=entry, stop_loss=stop,
                                     take_profit=target, target_sources=["Rolling S/R"],
                                     stop_sources=["Rolling S/R"])
    return build_confluence_plan(scenario, df if df is not None else _wavy(entry), ticker="XYZ",
                                 horizon_key="4w", primary_strategy="S/R Confluence")


def _strategy_pairs(limit=8):
    """(index, strategy, direction, knob-off plan, knob-on plan) over the v74 AAPL frame."""
    df = load_v74_fixture()["AAPL"]
    strategies = tuple(ALL_STRATEGIES) + (() if TURTLE_SOUP in ALL_STRATEGIES else (TURTLE_SOUP,))
    pairs = []
    for index in range(120, len(df), 11):
        for strategy in strategies:
            for direction in ("bullish", "bearish"):
                with pytest.MonkeyPatch.context() as mp:
                    mp.setattr(config, "MARKET_ENTRY_NEXT_OPEN", False)
                    mp.setattr(config, "GAP_RECLAIM_ATR", 0.0)
                    off = build_strategy_plan(df, index, ticker="AAPL", strategy=strategy,
                                              horizon_key="4w", direction=direction)
                    mp.setattr(config, "MARKET_ENTRY_NEXT_OPEN", True)
                    mp.setattr(config, "GAP_RECLAIM_ATR", 0.25)
                    on = build_strategy_plan(df, index, ticker="AAPL", strategy=strategy,
                                             horizon_key="4w", direction=direction)
                if off is not None:
                    pairs.append((index, strategy, direction, off, on))
            if sum(1 for p in pairs if p[3].entry_type == "market") >= limit:
                return df, pairs
    return df, pairs


@pytest.mark.invariant
@pytest.mark.slow
def test_strategy_stamp_ignores_bars_after_the_creating_bar(knobs):
    """NO-LOOKAHEAD: the builder's a_t and X are unchanged when every bar after t moves."""
    knobs(True, 0.25)
    df, pairs = _strategy_pairs(limit=1)
    index, strategy, direction, _off, on = next(p for p in pairs if p[4].waits_next_open)
    moved = df.copy()
    moved.iloc[index + 1:, moved.columns.get_loc("High")] *= 1.5
    moved.iloc[index + 1:, moved.columns.get_loc("Low")] *= 0.5
    again = build_strategy_plan(moved, index, ticker="AAPL", strategy=strategy,
                                horizon_key="4w", direction=direction)
    assert (again.reclaim_atr, again.reclaim_level) == (on.reclaim_atr, on.reclaim_level)
