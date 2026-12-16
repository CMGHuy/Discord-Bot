from datetime import date, datetime

import pandas as pd
import pytest

from scripts.data import check_history_store as chs
from swingbot.core.backtesting.trend_audit import sessions
from swingbot.core.market import intraday_trend as it

D1, D2, D3 = date(2016, 1, 4), date(2016, 1, 5), date(2016, 1, 6)


def _bars(day: date, n: int, first: str = "09:30") -> pd.DataFrame:
    idx = pd.date_range(f"{day.isoformat()} {first}", periods=n, freq="15min")
    closes = [100.0 + i for i in range(n)]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes,
                         "Close": closes, "Volume": [1000.0] * n}, index=idx)


def test_bar_constants_match_the_history_store_check():
    assert sessions.FULL_BARS == 26 == chs.RTH_15MIN_FULL
    assert sessions.HALF_BARS == 14 == chs.RTH_15MIN_HALF
    assert sessions.HALF_DAY_CHECK_FROM == date(2018, 1, 1)


def test_spy_sessions_are_the_daily_bar_dates_inside_the_window():
    idx = pd.bdate_range("2015-12-30", "2016-01-08", name="Date")
    daily = pd.DataFrame({"Close": range(len(idx))}, index=idx)
    got = sessions.spy_sessions(daily, D1, date(2016, 1, 7))
    assert got == [D1, D2, D3, date(2016, 1, 7)]


def test_bar_counts_per_session_day():
    bars = pd.concat([_bars(D1, 26), _bars(D2, 14)])
    assert sessions.bar_counts(bars) == {D1: 26, D2: 14}


def test_audit_sessions_mark_half_days_and_drop_empty_days():
    got = sessions.audit_sessions([D1, D2, D3], {D1: 26, D2: 14})
    assert [s.day for s in got] == [D1, D2]
    full, half = got
    assert (full.open, full.close, full.bars, full.half) == (
        datetime(2016, 1, 4, 9, 30), datetime(2016, 1, 4, 16, 0), 26, False)
    assert (half.close, half.bars, half.half) == (datetime(2016, 1, 5, 13, 0), 14, True)
    assert half.hours() == it.SessionHours(D2, datetime(2016, 1, 5, 9, 30),
                                           datetime(2016, 1, 5, 13, 0))


def test_session_bars_trim_to_the_session_close_and_number_bars():
    half = sessions.AuditSession(D2, datetime(2016, 1, 5, 9, 30),
                                 datetime(2016, 1, 5, 13, 0), 14, True)
    full = sessions.AuditSession(D1, datetime(2016, 1, 4, 9, 30),
                                 datetime(2016, 1, 4, 16, 0), 26, False)
    raw = pd.concat([_bars(D2, 16), _bars(D3, 26), _bars(D1, 26)])
    got = sessions.session_bars(raw, [full, half])
    assert list(got.columns) == [*it.OHLCV, "session", "bar_no"]
    assert got.index.is_monotonic_increasing
    day2 = got[got["session"] == D2]
    assert len(day2) == 14 and day2.index[-1] == pd.Timestamp("2016-01-05 12:45")
    assert list(day2["bar_no"]) == list(range(14))
    assert D3 not in set(got["session"])
    assert len(got[got["session"] == D1]) == 26


def test_session_bars_keep_a_mid_session_gap_without_renumbering_across_days():
    full = sessions.AuditSession(D1, datetime(2016, 1, 4, 9, 30),
                                 datetime(2016, 1, 4, 16, 0), 25, False)
    raw = _bars(D1, 26).drop(pd.Timestamp("2016-01-04 11:00"))
    got = sessions.session_bars(raw, [full])
    assert len(got) == 25 and got["bar_no"].iloc[-1] == 24


def test_session_bars_drop_bars_before_the_session_open():
    full = sessions.AuditSession(D1, datetime(2016, 1, 4, 9, 30),
                                 datetime(2016, 1, 4, 16, 0), 26, False)
    raw = _bars(D1, 28, first="09:00")
    got = sessions.session_bars(raw, [full])
    assert len(got) == 26
    assert got.index[0] == pd.Timestamp("2016-01-04 09:30")
    assert got["bar_no"].iloc[0] == 0
    assert got.index[-1] == pd.Timestamp("2016-01-04 15:45")


def test_coverage_lists_missing_and_short_sessions_per_year():
    expected = [D1, D2, D3, date(2017, 1, 3), date(2017, 1, 4)]
    counts = {D1: 26, D2: 20, date(2017, 1, 3): 14, date(2017, 1, 4): 26}
    rows = sessions.coverage(expected, counts,
                             expected_bars=(sessions.FULL_BARS, sessions.HALF_BARS))
    assert [r.year for r in rows] == [2016, 2017]
    y16, y17 = rows
    assert (y16.expected, y16.present, y16.missing, y16.short) == (3, 2, (D3,), ((D2, 20),))
    assert (y17.expected, y17.present, y17.missing, y17.short) == (2, 2, (), ())
    assert y16.to_dict() == {"year": 2016, "expected": 3, "present": 2,
                             "missing": ["2016-01-06"], "short": [["2016-01-05", 20]]}


def test_coverage_daily_default_expects_one_bar():
    rows = sessions.coverage([D1, D2], {D1: 1})
    assert rows[0].missing == (D2,) and rows[0].short == ()


def test_coverage_stops_only_past_the_missing_limit():
    two = sessions.CoverageYear(2016, 252, 250, (D1, D2), ())
    three = sessions.CoverageYear(2017, 251, 248, (date(2017, 1, 3),) * 3, ())
    assert sessions.coverage_stops([two]) == []
    assert sessions.coverage_stops([two, three]) == ["2017: 3 sessions missing (max 2)"]
    assert sessions.coverage_stops([two], max_missing=1) == ["2016: 2 sessions missing (max 1)"]


def _session(day: date, bars: int) -> sessions.AuditSession:
    return sessions.audit_sessions([day], {day: bars})[0]


def test_half_day_mismatches_check_2018_and_later_against_is_early_close():
    black_friday = date(2018, 11, 23)
    monday = date(2018, 11, 26)
    good = [_session(black_friday, 14), _session(monday, 26)]
    assert sessions.half_day_mismatches(good) == []
    bad = [_session(black_friday, 26), _session(monday, 14)]
    assert sessions.half_day_mismatches(bad) == [
        "2018-11-23: 26 RTH bars reads half=False, is_early_close=True",
        "2018-11-26: 14 RTH bars reads half=True, is_early_close=False",
    ]


def test_half_day_check_never_calls_the_calendar_before_2018(monkeypatch):
    def guarded(day):
        assert day >= date(2018, 1, 1), day
        return False
    monkeypatch.setattr(sessions._session, "is_early_close", guarded)
    assert sessions.half_day_mismatches([_session(date(2017, 11, 24), 26)]) == []


def test_trim_early_close_drops_post_13_00_bars_only_on_half_days():
    black_friday, monday = date(2018, 11, 23), date(2018, 11, 26)
    frame = pd.concat([_bars(black_friday, 26), _bars(monday, 26)])
    out = sessions.trim_early_close(frame)
    counts = sessions.bar_counts(out)
    assert counts == {black_friday: 14, monday: 26}
    assert out.loc[str(black_friday)].index[-1].strftime("%H:%M") == "12:45"
    assert sessions.audit_sessions([black_friday, monday], counts)[0].half is True


def test_trim_early_close_covers_years_before_2018_and_keeps_a_frame_without_half_days():
    assert sessions.bar_counts(sessions.trim_early_close(_bars(date(2017, 11, 24), 26))) == {
        date(2017, 11, 24): 14}
    plain = _bars(D1, 26)
    assert sessions.trim_early_close(plain) is plain
