"""v271 § 0: one staleness definition for telemetry, crawl warning, scan guard and refresher."""
import datetime as dt

import pandas as pd
import pytest

from swingbot.core.marketdata import freshness_dates as fd

TUE_AFTER_MLK = dt.date(2026, 1, 20)      # Mon 2026-01-19 is an NYSE holiday
FRI = dt.date(2026, 1, 16)


def _frame(*days, tz=None):
    index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    if tz:
        index = index.tz_localize(tz)
    return pd.DataFrame({"Close": [1.0] * len(index)}, index=index)


def test_expected_session_skips_the_holiday_and_the_weekend():
    assert fd.expected_session(TUE_AFTER_MLK) == FRI
    assert fd.expected_session(dt.date(2026, 1, 24)) == dt.date(2026, 1, 23)   # Saturday
    assert fd.expected_session(dt.date(2026, 1, 25)) == dt.date(2026, 1, 23)   # Sunday


def test_expected_session_reads_the_new_york_date_of_an_aware_moment():
    # 03:00 UTC on the 21st is 22:00 ET on the 20th
    as_of = dt.datetime(2026, 1, 21, 3, 0, tzinfo=dt.timezone.utc)
    assert fd.as_of_date(as_of) == TUE_AFTER_MLK
    assert fd.expected_session(as_of) == FRI


def test_expected_session_is_none_outside_the_frozen_calendar():
    assert fd.expected_session(dt.date(2035, 6, 5)) is None


def test_a_fresh_us_frame_is_not_stale():
    assert not fd.frame_is_stale(_frame("2026-01-15", "2026-01-16"), TUE_AFTER_MLK, us_listed=True)


def test_one_session_behind_is_stale_for_a_us_listing():
    assert fd.frame_is_stale(_frame("2026-01-14", "2026-01-15"), TUE_AFTER_MLK, us_listed=True)
    assert fd.stale_dates("AAPL", _frame("2026-01-15"), TUE_AFTER_MLK) == (dt.date(2026, 1, 15), FRI)


def test_weekend_and_holiday_scans_never_mark_friday_stale():
    friday = _frame("2026-01-15", "2026-01-16")
    for day in (dt.date(2026, 1, 17), dt.date(2026, 1, 18), dt.date(2026, 1, 19), TUE_AFTER_MLK):
        assert not fd.frame_is_stale(friday, day, us_listed=True), day


def test_after_close_the_session_that_just_closed_may_still_be_missing():
    # 17:00 ET on Wednesday the 21st: the 21st's bar is not required yet
    as_of = dt.datetime(2026, 1, 21, 22, 0, tzinfo=dt.timezone.utc)
    assert not fd.frame_is_stale(_frame("2026-01-16", "2026-01-20"), as_of, us_listed=True)


@pytest.mark.parametrize("last, stale", [("2026-01-13", False), ("2026-01-12", True)])
def test_non_us_listing_gets_three_sessions_of_tolerance(last, stale):
    # sessions after the 13th up to the 16th: 14, 15, 16 -> 3, not stale; after the 12th -> 4
    assert fd.frame_is_stale(_frame(last), TUE_AFTER_MLK, us_listed=False) is stale


@pytest.mark.parametrize("ticker, us", [("SAP.DE", False), ("EURUSD=X", False), ("GC=F", False)])
def test_stale_dates_uses_the_non_us_rule_for_non_us_tickers(ticker, us):
    assert fd.stale_dates(ticker, _frame("2026-01-13"), TUE_AFTER_MLK) is None


def test_utc_midnight_index_is_read_as_the_new_york_date():
    frame = _frame("2026-01-16 00:00", tz="UTC")     # 19:00 ET on the 15th
    assert fd.last_bar_date(frame) == dt.date(2026, 1, 15)
    assert fd.frame_is_stale(frame, TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(_frame("2026-01-16 21:00", tz="UTC"), TUE_AFTER_MLK, us_listed=True)


def test_empty_none_and_non_datetime_frames_are_never_stale():
    assert not fd.frame_is_stale(None, TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(_frame(), TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(pd.DataFrame({"Close": [1.0]}), TUE_AFTER_MLK, us_listed=True)
    assert fd.last_bar_date(None) is None


def test_outside_the_calendar_nothing_is_stale():
    assert not fd.frame_is_stale(_frame("2034-01-02"), dt.date(2035, 6, 5), us_listed=True)


def test_verdict_ignores_bars_after_as_of_truncation_invariant():
    # A gapped frame: bars stop on the 13th, resume on the 26th.
    days = list(pd.bdate_range("2026-01-02", "2026-01-13")) + list(pd.bdate_range("2026-01-26", "2026-02-06"))
    full = _frame(*days)
    for as_of in pd.bdate_range("2026-01-05", "2026-02-06"):
        day = as_of.date()
        cut = full.loc[: pd.Timestamp(day)]
        for us in (True, False):
            assert fd.frame_is_stale(cut, day, us_listed=us) == fd.frame_is_stale(full, day, us_listed=us), (day, us)
    assert fd.frame_is_stale(full, dt.date(2026, 1, 16), us_listed=True)   # the gap is seen, not the future bars


# --- missing sessions: a hole inside the history -----------------------------------

def test_a_forming_bar_after_a_held_day_does_not_hide_the_hole():
    # QCOM 2026-12-22: history to Fri 11 Dec, then today's forming bar
    frame = _frame("2026-12-10", "2026-12-11", "2026-12-22")
    as_of = dt.datetime(2026, 12, 22, 15, 0, tzinfo=dt.timezone.utc)
    assert fd.stale_dates("QCOM", frame, as_of) is None                 # the last bar looks fresh
    assert fd.missing_sessions("QCOM", frame, as_of) == [dt.date(2026, 12, d) for d in (14, 15, 16, 17, 18, 21)]


def test_holidays_weekends_and_today_are_not_missing():
    assert fd.missing_sessions("AAPL", _frame("2026-01-15", "2026-01-16"), TUE_AFTER_MLK) == []


def test_sessions_before_the_first_bar_or_the_lookback_are_not_missing():
    assert fd.missing_sessions("NEW", _frame("2026-01-16"), TUE_AFTER_MLK) == []
    old = pd.bdate_range("2025-10-01", "2026-01-16")
    frame = _frame(*[d for d in old if d != pd.Timestamp("2025-10-15")])
    assert fd.missing_sessions("AAPL", frame, TUE_AFTER_MLK) == []


def test_non_us_empty_and_out_of_calendar_frames_have_no_missing_sessions():
    holed = _frame("2026-01-12", "2026-01-16")
    assert fd.missing_sessions("SAP.DE", holed, TUE_AFTER_MLK) == []
    assert fd.missing_sessions("AAPL", None, TUE_AFTER_MLK) == []
    assert fd.missing_sessions("AAPL", holed, dt.date(2035, 6, 5)) == []
    assert fd.missing_sessions("AAPL", holed, TUE_AFTER_MLK) == [dt.date(2026, 1, d) for d in (13, 14, 15)]


def test_bars_after_as_of_are_ignored():
    assert fd.missing_sessions("AAPL", _frame("2026-01-15", "2026-01-21"), TUE_AFTER_MLK) == [FRI]
