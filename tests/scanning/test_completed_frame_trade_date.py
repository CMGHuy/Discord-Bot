"""v266 V266-4: completed_frame keeps only bars dated on or before the last
completed regular close. Under 23/5 the in-memory forming bar can be dated
D+1 from 21:00 on D; the old "today's bar, 09:30-16:00 only" rule let it
through between 00:00 and 09:30 on D+1 (lookahead into the next session).
November 2026: Mon 11-23 = D, Tue 11-24 = D+1, Thu 11-26 Thanksgiving,
Fri 11-27 closes at 13:00."""
import datetime as dt
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.scanning import regime_calendar as rc
from swingbot.core.scanning import strategy_pass as sp

ET = session.US_MARKET_TZ
D, D1, D2 = date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 25)


def _et(month, day, hour, minute=0):
    return dt.datetime(2026, month, day, hour, minute, tzinfo=ET)


def _frame(end: date, extra: tuple = (), tz=None) -> pd.DataFrame:
    """NYSE sessions 2026-09-01..end, then `extra` dates (forming or stray bars)."""
    days = session.nyse_calendar().sessions(date(2026, 9, 1), end) + list(extra)
    index = pd.DatetimeIndex([pd.Timestamp(d) for d in days], name="Date")
    if tz:
        index = index.tz_localize(tz)
    closes = [100.0 + i for i in range(len(index))]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [1e6] * len(index)}, index=index)


def _old_completed(df, now):
    """The pre-v266 predicate, kept here only to pin RTH parity."""
    if df.index[-1].date().isoformat() == session.session_date(now) and session.is_regular_session(now):
        return df.iloc[:-1]
    return df


def _last(df) -> date:
    return df.index[-1].date()


@pytest.mark.parametrize("frame_end, extra, now, last", [
    (D, (D1,), _et(11, 23, 22), D),               # 22:00 on D: overnight bar dated D+1 dropped
    (D, (D1,), _et(11, 24, 2), D),                # 02:00 on D+1: the old rule kept it (lookahead)
    (D, (D1,), _et(11, 24, 8), D),                # 08:00 on D+1, pre-market
    (D, (D1,), _et(11, 24, 11), D),               # in D+1's session: forming bar dropped (as before)
    (D1, (), _et(11, 24, 16), D1),                # at D+1's close: completed
    (D1, (), _et(11, 24, 16, 30), D1),            # after the close
    (D, (D1, D2), _et(11, 24, 2), D),             # every trailing bar after D goes, not just one
    (date(2026, 11, 27), (), _et(11, 27, 14), date(2026, 11, 27)),   # half-day, after 13:00: kept
    (date(2026, 11, 27), (), _et(11, 27, 12), date(2026, 11, 25)),   # half-day, before 13:00
    (date(2026, 11, 20), (date(2026, 11, 23),), _et(11, 22, 21, 30), date(2026, 11, 20)),  # Sunday open
    (date(2026, 11, 20), (date(2026, 11, 21),), _et(11, 21, 12), date(2026, 11, 20)),      # stray Saturday
    (date(2026, 11, 25), (date(2026, 11, 26),), _et(11, 26, 12), date(2026, 11, 25)),      # on the holiday
])
def test_completed_frame_cuts_at_the_last_regular_close(frame_end, extra, now, last):
    df = _frame(frame_end, extra)
    out = sp.completed_frame(df, now)
    assert _last(out) == last
    pd.testing.assert_frame_equal(out, df.loc[pd.DatetimeIndex(df.index).date <= last])
    pd.testing.assert_frame_equal(out, rc.cut_completed(df, now))


@pytest.mark.parametrize("model", ["23x5", "rth"])
def test_the_cut_ignores_session_model(monkeypatch, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model, raising=False)
    assert _last(sp.completed_frame(_frame(D, (D1,)), _et(11, 24, 2))) == D


@pytest.mark.parametrize("now", [_et(11, 23, 9, 30), _et(11, 23, 12), _et(11, 23, 15, 59),
                                 _et(11, 24, 9, 30), _et(11, 24, 15, 59)])
@pytest.mark.parametrize("frame_end", [date(2026, 11, 20), D, D1])
def test_inside_the_regular_session_the_cut_equals_the_old_rule(now, frame_end):
    df = _frame(frame_end)
    df = df[pd.DatetimeIndex(df.index).date <= now.date()]
    pd.testing.assert_frame_equal(sp.completed_frame(df, now), _old_completed(df, now))


def test_nothing_dropped_returns_the_same_object():
    df = _frame(D)
    assert sp.completed_frame(df, _et(11, 23, 17)) is df


@pytest.mark.parametrize("df", [None, pd.DataFrame({"Close": []})])
def test_nothing_to_cut_is_returned_unchanged(df):
    assert sp.completed_frame(df, _et(11, 24, 2)) is df


def test_a_tz_aware_index_is_cut_by_its_wall_date():
    naive, aware = _frame(D, (D1,)), _frame(D, (D1,), tz="UTC")
    now = _et(11, 24, 2)
    assert list(sp.completed_frame(aware, now).index.date) == list(sp.completed_frame(naive, now).index.date)


def test_a_utc_clock_is_read_in_new_york():
    now = dt.datetime(2026, 11, 24, 7, 0, tzinfo=dt.timezone.utc)      # 02:00 ET on D+1
    assert _last(sp.completed_frame(_frame(D, (D1,)), now)) == D
