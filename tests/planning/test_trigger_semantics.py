import types

import pytest

from swingbot.core.planning.plan_engine import (
    fill_price,
    pending_expired,
    pending_invalidated,
    trigger_hit,
)


def _plan(**kw):
    base = dict(direction="bullish", trigger_price=100.0, stop_loss=95.0, expiry_bars=5)
    base.update(kw)
    return types.SimpleNamespace(**base)


# ---------------------------------------------------------------------------
# trigger_hit
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("direction", "bar_high", "bar_low", "expected"), [
    pytest.param("bullish", 100.5, 99.0, True, id="bullish_true_when_high_exceeds_trigger"),
    pytest.param("bullish", 100.0, 99.0, True, id="bullish_boundary_equality_counts_as_hit"),
    pytest.param("bullish", 99.9, 99.0, False, id="bullish_false_when_high_below_trigger"),
    pytest.param("bearish", 101.0, 99.5, True, id="bearish_true_when_low_below_trigger"),
    pytest.param("bearish", 101.0, 100.0, True, id="bearish_boundary_equality_counts_as_hit"),
    pytest.param("bearish", 101.0, 100.1, False, id="bearish_false_when_low_above_trigger"),
])
def test_trigger_hit(direction, bar_high, bar_low, expected):
    """Merged (v268) from the six test_trigger_hit_<direction>_* tests: a bar
    hits the trigger when its high (bullish) or low (bearish) reaches it,
    boundary equality included."""
    plan = _plan(direction=direction, trigger_price=100.0)
    assert trigger_hit(plan, bar_high=bar_high, bar_low=bar_low) is expected


# ---------------------------------------------------------------------------
# fill_price
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("direction", "bar_open", "expected"), [
    pytest.param("bullish", 101.0, 101.0, id="bullish_gap_above_trigger_fills_at_open"),
    pytest.param("bullish", 99.0, 100.0, id="bullish_open_below_trigger_fills_at_trigger"),
    pytest.param("bullish", 100.0, 100.0, id="bullish_open_equals_trigger"),
    pytest.param("bearish", 99.0, 99.0, id="bearish_gap_below_trigger_fills_at_open"),
    pytest.param("bearish", 101.0, 100.0, id="bearish_open_above_trigger_fills_at_trigger"),
    pytest.param("bearish", 100.0, 100.0, id="bearish_open_equals_trigger"),
])
def test_fill_price(direction, bar_open, expected):
    """Merged (v268) from the six test_fill_price_<direction>_* tests: a gap
    through the trigger fills at the open, otherwise at the trigger."""
    plan = _plan(direction=direction, trigger_price=100.0)
    assert fill_price(plan, bar_open=bar_open) == expected


# ---------------------------------------------------------------------------
# pending_expired
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("bars_since_created", "expected"), [
    pytest.param(4, False, id="false_before_expiry"),
    pytest.param(5, False, id="false_at_exact_expiry_boundary"),
    pytest.param(6, True, id="true_past_expiry"),
])
def test_pending_expired(bars_since_created, expected):
    """Merged (v268) from test_pending_expired_false_before_expiry,
    test_pending_expired_false_at_exact_expiry_boundary and
    test_pending_expired_true_past_expiry."""
    plan = _plan(expiry_bars=5)
    assert pending_expired(plan, bars_since_created=bars_since_created) is expected


# ---------------------------------------------------------------------------
# pending_invalidated
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("direction", "stop_loss", "bar_close", "expected"), [
    pytest.param("bullish", 95.0, 95.5, False, id="bullish_false_above_stop"),
    pytest.param("bullish", 95.0, 95.0, True, id="bullish_boundary_equality_counts_as_invalidated"),
    pytest.param("bullish", 95.0, 94.5, True, id="bullish_true_below_stop"),
    pytest.param("bearish", 105.0, 104.5, False, id="bearish_false_below_stop"),
    pytest.param("bearish", 105.0, 105.0, True, id="bearish_boundary_equality_counts_as_invalidated"),
    pytest.param("bearish", 105.0, 105.5, True, id="bearish_true_above_stop"),
])
def test_pending_invalidated(direction, stop_loss, bar_close, expected):
    """Merged (v268) from the six test_pending_invalidated_<direction>_* tests:
    a close at or through the stop invalidates a pending plan."""
    plan = _plan(direction=direction, stop_loss=stop_loss)
    assert pending_invalidated(plan, bar_close=bar_close) is expected
