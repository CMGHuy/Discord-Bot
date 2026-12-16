"""v267 § 2: half-tick tolerance, one strict-through rule for live and replay."""
from __future__ import annotations

import itertools

import pytest

from swingbot.core.backtesting.instrument import fills
from swingbot.core.planning import gap_reclaim, lifecycle
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2

DIRECTIONS = ("bullish", "bearish")
ON_GRID = (98.99, 99.0, 99.99, 100.0, 100.01, 101.0)


def _plan(direction, *, trigger=100.0, strict=True):
    stop = 95.0 if direction == "bullish" else 105.0
    return TradePlanV2(
        plan_id="p1", ticker="T", created_at="2026-12-01", source="strategy",
        strategy="Probe", horizon_key="2w", direction=direction,
        entry_type="limit", trigger_price=trigger, entry_price=None, expiry_bars=3,
        stop_loss=stop, tp1=110.0 if direction == "bullish" else 90.0, tp1_fraction=0.5,
        tp2=None, breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
        quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
        status=PlanStatus.PENDING, status_history=[], limit_strict_fill=strict)


@pytest.mark.parametrize("price, tick", [
    (1.0, 0.01), (250.0, 0.01), (0.9999, 0.0001), (0.5, 0.0001)])
def test_tick_size_is_the_reg_nms_grid(price, tick):
    assert fills.tick_size(price) == tick
    assert fills.half_tick(price) == tick / 2


def test_gap_reclaim_tick_for_is_the_same_grid():
    for price in (0.42, 0.9999, 1.0, 37.5, 512.0):
        assert gap_reclaim.tick_for(price) == fills.tick_size(price)


def test_a_touch_at_the_limit_is_not_through():
    assert not fills.limit_through(100.0, 100.0, "buy")
    assert not fills.limit_through(100.0, 100.0, "sell")


def test_one_tick_beyond_is_through():
    assert fills.limit_through(99.99, 100.0, "buy")
    assert fills.limit_through(100.01, 100.0, "sell")
    assert not fills.limit_through(100.01, 100.0, "buy")
    assert not fills.limit_through(99.99, 100.0, "sell")


def test_float_noise_at_the_level_is_not_through():
    noisy_below = 100.0 - 1e-9
    noisy_above = 100.0 + 1e-9
    assert not fills.limit_through(noisy_below, 100.0, "buy")
    assert not fills.limit_through(noisy_above, 100.0, "sell")
    # 0.1 + 0.2 style noise on a sub-dollar grid
    assert not fills.limit_through(0.30000000000000004 - 1e-12, 0.3, "buy")
    assert fills.limit_through(0.2999, 0.3, "buy")


def test_unknown_side_raises():
    with pytest.raises(ValueError):
        fills.limit_through(99.0, 100.0, "bullish")


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_stop_reached_counts_the_touch_and_noise(direction):
    stop = 95.0
    beyond = 94.0 if direction == "bullish" else 96.0
    safe = 95.01 if direction == "bullish" else 94.99
    noisy = stop + 1e-9 if direction == "bullish" else stop - 1e-9
    assert fills.stop_reached(stop, stop, direction)
    assert fills.stop_reached(beyond, stop, direction)
    assert fills.stop_reached(noisy, stop, direction)
    assert not fills.stop_reached(safe, stop, direction)


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_strict_replay_and_live_rules_agree_under_float_noise(direction):
    """The live/counterfactual parity the spec's Tolerance test asks for."""
    plan = _plan(direction)
    noise = (-1e-9, 0.0, 1e-9)
    for base, eps in itertools.product(ON_GRID, noise):
        price = base + eps
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        side = "buy" if direction == "bullish" else "sell"
        replay = fills.entry_touched("limit", direction, high, low, 100.0, strict=True)
        live_v1 = lifecycle.limit_hit(plan, high, low)
        live_print = fills.limit_through(price, 100.0, side)
        assert replay == live_v1 == live_print


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_on_grid_strict_results_are_unchanged(direction):
    """Byte-identical on the cent grid: the old strict rule `low < level`."""
    for price in ON_GRID:
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        old = low < 100.0 if direction == "bullish" else high > 100.0
        assert fills.entry_touched("limit", direction, high, low, 100.0, strict=True) == old
        assert lifecycle.limit_hit(_plan(direction), high, low) == old


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_non_strict_touch_keeps_todays_rule(direction):
    plan = _plan(direction, strict=False)
    for price in ON_GRID + (100.0 - 1e-9, 100.0 + 1e-9):
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        old = low <= 100.0 if direction == "bullish" else high >= 100.0
        assert lifecycle.limit_hit(plan, high, low) == old
        assert fills.entry_touched("limit", direction, high, low, 100.0) == old
