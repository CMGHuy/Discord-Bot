from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def test_window_constants_and_seeds():
    assert ta.END == date(2023, 12, 31)
    assert ta.GENERAL_START == date(1993, 12, 13)
    assert ta.INTRADAY_START == date(2016, 1, 4)
    assert ta.SEED == 42 == stats.WEEK_BOOTSTRAP_SEED
    assert ta.RESAMPLES == 10_000


def test_state_vocabulary_is_imported_from_v259():
    assert (U, D, N, X) == ("UP", "DOWN", "NEUTRAL", "UNKNOWN")
    assert (U, D, N, X) == (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN)
    assert states.CONFIRM == 2 == it.CONFIRM_BARS


def test_confirm_needs_two_consecutive_bars():
    assert states.confirm([U, U, D, U, D, D], start=N) == [N, U, U, U, U, D]


def test_confirm_start_state_holds_until_a_run_completes():
    assert states.confirm([U, D, U]) == [X, X, X]
    assert states.confirm([]) == []


def test_unknown_resets_at_once_and_the_next_state_needs_a_full_run():
    assert states.confirm([U, U, X, U, U]) == [X, U, X, X, U]


def test_unknown_without_reset_needs_a_run_like_any_state():
    got = states.confirm([U, U, X, U, X, X], start=N, unknown_resets=False)
    assert got == [N, U, U, U, U, X]


def test_confirm_bars_parameter():
    assert states.confirm([D, D, D], start=N, bars=3) == [N, N, D]


@pytest.mark.parametrize("raws", [
    [N, N, U, U, U, D, N, N, D, D],
    [U, D, U, D, U, U, N],
    [D, D, D, D],
    [N],
])
def test_confirm_change_points_equal_intraday_trend_changes(raws):
    got = states.confirm(raws, start=N, unknown_resets=False)
    changes, prev = [], N
    for i, state in enumerate(got):
        if state != prev:
            changes.append((i, prev, state))
        prev = state
    assert changes == it._changes(raws)


def _frame():
    idx = pd.date_range("2020-01-02 09:30", periods=4, freq="15min").append(
        pd.date_range("2020-01-03 09:30", periods=3, freq="15min"))
    session = pd.Series([date(2020, 1, 2)] * 4 + [date(2020, 1, 3)] * 3, index=idx)
    raw = pd.Series([U, U, U, D, U, D, D], index=idx)
    return raw, session


def test_confirm_by_session_restarts_neutral_each_session():
    raw, session = _frame()
    got = states.confirm_by_session(raw, session)
    assert list(got) == [N, U, U, U, N, N, D]
    assert got.index.equals(raw.index)


def test_state_before_shifts_inside_the_session_only():
    raw, session = _frame()
    after = states.confirm_by_session(raw, session)
    got = states.state_before(after, session)
    assert list(got) == [N, N, U, U, N, N, N]
    assert list(states.state_before(after, session, first=X)) == [X, N, U, U, X, N, N]
