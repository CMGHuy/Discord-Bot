import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import states, zigzag
from swingbot.core.backtesting.trend_audit.zigzag import Leg

U, D, N = states.UP, states.DOWN, states.NEUTRAL
PATH = [100, 105, 111, 104, 99, 100, 112, 110]


def test_constants():
    assert zigzag.EPS == 1e-12
    assert zigzag.GENERAL_PCT == 0.10
    assert zigzag.LENGTH_GROUPS == ("<20", "20-60", ">60")


def test_legs_reverse_at_10pct_from_the_extreme():
    assert zigzag.zigzag_legs(PATH, 0.10) == [Leg(0, 2, U), Leg(2, 4, D), Leg(4, 7, U)]


def test_labels_cover_every_position_and_position_zero_takes_the_first_leg():
    legs = zigzag.zigzag_legs(PATH, 0.10)
    assert zigzag.leg_labels(legs, len(PATH)) == [U, U, U, D, D, U, U, U]
    assert zigzag.leg_positions(legs, len(PATH)) == [0, 0, 0, 1, 1, 2, 2, 2]


def test_leg_positions_stops_at_n():
    legs = [Leg(0, 2, U), Leg(2, 4, D)]
    assert zigzag.leg_positions(legs, 4) == [0, 0, 0, 1]


def test_the_reversal_threshold_is_inclusive():
    assert zigzag.zigzag_legs([100, 90, 95], 0.10) == [Leg(0, 2, D)]


# At pct 0.20 both 120/100 - 1 and 1 - 80/100 compute just below 0.2.
def test_an_exact_rise_then_an_exact_fall_both_count():
    assert zigzag.zigzag_legs([100, 120, 96], 0.20) == [Leg(0, 1, U), Leg(1, 2, D)]


def test_an_exact_fall_then_an_exact_rise_both_count():
    assert zigzag.zigzag_legs([100, 80, 96], 0.20) == [Leg(0, 1, D), Leg(1, 2, U)]


def test_the_first_direction_may_come_after_position_one():
    assert zigzag.zigzag_legs([100, 95, 111], 0.10) == [Leg(0, 2, U)]
    assert zigzag.zigzag_legs([100, 105, 89], 0.10) == [Leg(0, 2, D)]


def test_a_tie_keeps_the_earlier_extreme():
    assert zigzag.zigzag_legs([100, 111, 111, 99], 0.10) == [Leg(0, 1, U), Leg(1, 3, D)]


def test_a_tie_keeps_the_earlier_low():
    assert zigzag.zigzag_legs([100, 89, 89, 101], 0.10) == [Leg(0, 1, D), Leg(1, 3, U)]


def test_a_series_that_never_moves_pct_is_one_leg_by_sign():
    assert zigzag.zigzag_legs([100, 101, 99], 0.10) == [Leg(0, 2, D)]
    assert zigzag.zigzag_legs([100, 99, 101], 0.10) == [Leg(0, 2, U)]
    assert zigzag.zigzag_legs([100, 105, 100], 0.10) == [Leg(0, 2, N)]


def test_short_inputs_have_no_legs():
    assert zigzag.zigzag_legs([], 0.10) == []
    assert zigzag.zigzag_legs([100], 0.10) == []
    assert zigzag.leg_labels([], 2) == [N, N]
    assert zigzag.leg_labels([], 0) == []


@pytest.mark.parametrize("n,group", [(0, "<20"), (19, "<20"), (20, "20-60"),
                                     (60, "20-60"), (61, ">60")])
def test_length_group_boundaries(n, group):
    assert zigzag.length_group(n) == group


def test_general_swings_frame():
    idx = pd.bdate_range("2001-01-02", periods=len(PATH), name="Date")
    got = zigzag.general_swings(pd.Series(PATH, index=idx, dtype="float64"))
    assert got.index.equals(idx)
    assert list(got.columns) == ["truth", "swing_len", "length_group"]
    assert list(got["truth"]) == [U, U, U, D, D, U, U, U]
    assert list(got["swing_len"]) == [2, 2, 2, 2, 2, 3, 3, 3]
    assert got["swing_len"].dtype == "int64"
    assert set(got["length_group"]) == {"<20"}


def test_general_swings_long_leg_groups():
    up = [100 * 1.005 ** i for i in range(70)]
    closes = pd.Series(up + [up[-1] * 0.85], index=pd.bdate_range("2001-01-02", periods=71))
    got = zigzag.general_swings(closes)
    assert got["length_group"].iloc[0] == ">60"
    assert got["length_group"].iloc[-1] == "<20"


def test_general_swings_uses_the_given_pct():
    closes = pd.Series([100.0, 111.0, 99.0], index=pd.bdate_range("2001-01-02", periods=3))
    assert list(zigzag.general_swings(closes, 0.50)["truth"]) == [D, D, D]
    assert list(zigzag.general_swings(closes)["truth"]) == [U, U, D]


def test_general_swings_needs_two_closes():
    with pytest.raises(ValueError):
        zigzag.general_swings(pd.Series([100.0], index=pd.bdate_range("2001-01-02", periods=1)))


def test_general_swings_accepts_exactly_two_closes():
    closes = pd.Series([100.0, 111.0], index=pd.bdate_range("2001-01-02", periods=2))
    assert list(zigzag.general_swings(closes)["truth"]) == [U, U]
