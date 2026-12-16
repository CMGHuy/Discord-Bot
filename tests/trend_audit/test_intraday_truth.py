from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_truth as itr
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.zigzag import Leg

U, D, N = states.UP, states.DOWN, states.NEUTRAL
Z, A, B = date(2019, 12, 31), date(2020, 1, 2), date(2020, 1, 3)
A_CLOSES = [100.5, 100.6, 100.55, 100.1]
B_CLOSES = [100.2, 100.6, 100.7]


def _session(day: date, closes: list[float]) -> pd.DataFrame:
    idx = pd.date_range(f"{day.isoformat()} 09:30", periods=len(closes), freq="15min")
    frame = pd.DataFrame({"Open": [closes[0], *closes[:-1]],
                          "High": [c + 0.05 for c in closes],
                          "Low": [c - 0.05 for c in closes],
                          "Close": closes, "Volume": [1000.0] * len(closes)},
                         index=idx, dtype="float64")
    frame["session"] = pd.Series([day] * len(closes), index=idx, dtype=object)
    frame["bar_no"] = pd.Series(range(len(closes)), index=idx, dtype="int64")
    return frame


def _bars() -> pd.DataFrame:
    return pd.concat([_session(Z, [100.2, 100.0]), _session(A, A_CLOSES),
                      _session(B, B_CLOSES)])


def test_constants():
    assert itr.ZIGZAG_PCT == 0.004
    assert itr.VOL_GROUPS == ("low", "mid", "high")


def test_the_opening_gap_is_the_first_leg():
    assert itr.session_legs(A_CLOSES, 100.0) == [Leg(0, 2, U), Leg(2, 4, D)]


def test_prior_closes_take_the_previous_session_last_close():
    assert itr.prior_closes(_bars()) == {A: 100.0, B: 100.1}


def test_truth_frame_labels_turns_and_leg_ids():
    got = itr.truth_frame(_bars(), {A: 100.0, B: 100.1})
    assert list(got.columns) == ["truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
    assert set(got["session"]) == {A, B}
    a, b = got[got["session"] == A], got[got["session"] == B]
    assert list(a["truth"]) == [U, U, D, D]
    assert list(a["leg_id"]) == [0, 0, 1, 1]
    assert list(a["leg_len"]) == [2, 2, 2, 2]
    assert list(a["turn"]) == [False, False, True, False]
    assert list(a["bar_no"]) == [0, 1, 2, 3]
    assert list(b["truth"]) == [U, U, U]
    assert list(b["leg_id"]) == [2, 2, 2]
    assert list(b["leg_len"]) == [3, 3, 3]
    assert list(b["turn"]) == [False, False, False]
    assert got.index.is_monotonic_increasing
    assert got["turn"].dtype == bool and got["leg_id"].dtype == "int64"


def test_a_session_without_a_prior_close_is_omitted():
    got = itr.truth_frame(_bars(), {B: 100.1})
    assert set(got["session"]) == {B} and list(got["leg_id"]) == [0, 0, 0]


def test_empty_bars_give_empty_frames():
    empty = _bars().iloc[0:0]
    assert list(itr.truth_frame(empty, {}).columns) == [
        "truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
    assert itr.truth_frame(empty, {}).empty
    assert list(itr.session_table(empty, {}).columns) == [
        "range_pct", "vol_group", "coarse", "open_to_close", "legs"]
    assert itr.prior_closes(empty) == {}


def test_session_table_directions_ranges_and_terciles():
    table = itr.session_table(_bars(), {Z: 99.0, A: 100.0, B: 100.1})
    assert list(table.index) == [Z, A, B]
    assert list(table.columns) == ["range_pct", "vol_group", "coarse", "open_to_close", "legs"]
    assert table.loc[A, "range_pct"] == pytest.approx(0.6 / 100.0)
    assert table.loc[B, "range_pct"] == pytest.approx(0.6 / 100.1)
    assert (table.loc[A, "coarse"], table.loc[A, "open_to_close"]) == (U, D)
    assert (table.loc[B, "coarse"], table.loc[B, "open_to_close"]) == (U, U)
    assert (table.loc[A, "legs"], table.loc[B, "legs"]) == (2, 1)
    assert list(table["vol_group"]) == ["low", "high", "mid"]


def test_vol_group_is_none_below_three_sessions():
    table = itr.session_table(_bars(), {A: 100.0, B: 100.1})
    assert list(table["vol_group"]) == [None, None]


def test_tied_ranges_still_fill_every_tercile():
    days = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)]
    bars = pd.concat([_session(d, [100.0, 100.2]) for d in days])
    table = itr.session_table(bars, {d: 100.0 for d in days})
    assert table["range_pct"].nunique() == 1
    assert list(table["vol_group"]) == ["low", "mid", "high"]


def test_a_flat_session_is_neutral():
    flat = _session(A, [100.0, 100.0])
    got = itr.truth_frame(flat, {A: 100.0})
    assert list(got["truth"]) == [N, N]
    assert itr.session_table(flat, {A: 100.0}).loc[A, "coarse"] == N
