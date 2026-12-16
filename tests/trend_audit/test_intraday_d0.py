"""v270 V270-7: D0 equals intraday_trend.classify at every bar."""
from __future__ import annotations

import dataclasses
import math
from datetime import date, datetime, time

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import EARLY, TODAY, day_bars, history

X = states.UNKNOWN
GAP_DAY = date(2026, 11, 20)        # its first three bars (09:30-10:00) are missing
LAST_BASE = date(2026, 11, 24)


def wave(s, b):
    return 100.0 + 2.0 * math.sin((s * 26 + b) / 7.0)


def intraday_fixture():
    """(bars_rth, sessions, bars): 12 full sessions to 2026-11-24, TODAY with
    11:00-11:30 missing, and the EARLY half day (14 bars, 13:00 close)."""
    raw = pd.concat([history(12, LAST_BASE, wave),
                     day_bars(TODAY, [wave(12, b) for b in range(26)]),
                     day_bars(EARLY, [wave(13, b) for b in range(14)])])
    drop = [datetime.combine(TODAY, time(11, m)) for m in (0, 15, 30)]
    drop += [datetime.combine(GAP_DAY, time(9, 30)) + i * it.INTERVAL for i in range(3)]
    raw = raw.drop(pd.DatetimeIndex(drop))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return raw, sessions, tas.session_bars(raw, sessions)


def boundary_fixture():
    """(bars_rth, sessions, bars): 12 sessions to 2026-11-24. Session 0 ends on
    a 1e15 spike, sessions 1-9 keep their first 5 bars, session 11 lacks
    09:30-09:45 (first bar at open + 30 min) and 12:00-12:15 (a 30-min gap)."""
    raw = history(12, LAST_BASE, wave)
    days = sorted(set(raw.index.date))
    raw.loc[raw.index[raw.index.date == days[0]][-1], ["Open", "High", "Low", "Close"]] = 1e15
    stub = [t for d in days[1:10] for t in raw.index[raw.index.date == d][5:]]
    stub += [datetime.combine(days[11], time(h, m)) for h, m in ((9, 30), (9, 45), (12, 0), (12, 15))]
    raw = raw.drop(pd.DatetimeIndex(stub))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return raw, sessions, tas.session_bars(raw, sessions)


def test_d0_window_and_boundaries_match_classify():
    raw, sessions, bars = boundary_fixture()
    got = idet.d0_states(bars, sessions)
    tenth, last = sessions[10].day, sessions[11].day
    assert got[datetime.combine(tenth, time(9, 30))] == states.NEUTRAL   # 26 + 9 x 5 = 71 closed
    assert got[datetime.combine(tenth, time(9, 45))] == X                # 9 x 5 + 1 = 46 closed
    assert got[datetime.combine(last, time(10, 0))] == X                 # no bar by open + 30 min
    assert got[datetime.combine(last, time(12, 30))] != X                # exactly 30 min: not stale
    assert idet.d0_parity(raw, bars, sessions, sessions[10:]) == []      # spike outside the window


def test_each_session_reads_ema_over_up_to_ten_present_sessions(monkeypatch):
    _, sessions, bars = intraday_fixture()
    seen, real = [], it.bar_table
    monkeypatch.setattr(it, "bar_table", lambda b: seen.append(len(set(b.index.date))) or real(b))
    idet.d0_states(bars, sessions)
    assert seen == [min(k + 1, it.HISTORY_SESSIONS) for k in range(len(sessions))]


def test_constants():
    assert idet.PARITY_FROM == date(2018, 1, 1)
    assert idet.PARITY_MARGIN.days == 40


def test_session_vwap_equals_bar_table_and_is_nan_without_volume():
    _, _, bars = intraday_fixture()
    want = it.bar_table(bars[list(it.OHLCV)])["vwap"]
    pd.testing.assert_series_equal(idet.session_vwap(bars), want, check_names=False)
    quiet = bars.copy()
    quiet.loc[quiet["session"] == TODAY, "Volume"] = 0.0
    assert idet.session_vwap(quiet)[quiet["session"] == TODAY].isna().all()


def test_d0_equals_classify_at_every_bar_of_every_session():
    raw, sessions, bars = intraday_fixture()
    assert len(sessions) == 14
    assert idet.d0_parity(raw, bars, sessions, sessions) == []


def test_d0_unknowns_are_classify_stale_and_short_history():
    _, sessions, bars = intraday_fixture()
    got = idet.d0_states(bars, sessions)
    assert got.index.equals(bars.index) and got.name == "D0"
    assert got[datetime.combine(TODAY, time(11, 45))] == X              # 45 min since the last close
    assert got[datetime.combine(TODAY, time(10, 45))] != X
    assert got[datetime.combine(GAP_DAY, time(10, 15))] == X            # no bar of today by 10:00
    third = bars.index[bars["session"] == sessions[2].day]
    assert got[third[10]] == X and got[third[11]] != X                  # 52 + 11 = 63 closed bars
    assert set(got[bars["session"] == sessions[0].day]) == {X}


def test_a_session_opens_neutral_and_the_half_day_ends_at_13_00():
    _, sessions, bars = intraday_fixture()
    got = idet.d0_states(bars, sessions)
    early = got[bars["session"] == EARLY]
    assert len(early) == 14 and early.index[-1] == datetime.combine(EARLY, time(12, 45))
    assert early.iloc[0] == states.NEUTRAL


def test_parity_reports_a_mismatch(monkeypatch):
    raw, sessions, bars = intraday_fixture()
    monkeypatch.setattr(idet, "_d0_raw", lambda b: pd.Series(states.UP, index=b.index, dtype=object))
    out = idet.d0_parity(raw, bars, sessions, sessions[-2:])
    assert out and out[0].startswith(f"{TODAY:%Y-%m-%d} ")
    assert "d0 UP != classify" in out[0]


def test_parity_refuses_a_day_before_2018():
    raw, sessions, bars = intraday_fixture()
    old = dataclasses.replace(sessions[0], day=date(2017, 6, 1))
    with pytest.raises(ValueError, match="2018"):
        idet.d0_parity(raw, bars, sessions, [old])


def test_no_bars_and_unknown_sessions():
    _, sessions, bars = intraday_fixture()
    empty = idet.d0_states(bars.iloc[:0], sessions)
    assert empty.empty and empty.dtype == object
    with pytest.raises(ValueError, match="session"):
        idet.d0_states(bars, [s for s in sessions if s.day != TODAY])
