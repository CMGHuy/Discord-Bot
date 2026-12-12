"""v266 rth_guard rules: rebuild a day's bar from 30-minute bins (closing cross
included), compare each field of the provider's daily bar in its measured SIP
window, bucket a mismatch."""
from datetime import date

import pandas as pd
import pytest

from swingbot.core.marketdata import rth_guard as g

NY = "America/New_York"
DAY = date(2026, 10, 15)       # Thursday, full session (EDT)
PREV = date(2026, 10, 14)
EARLY = date(2026, 11, 27)     # Friday after Thanksgiving, 13:00 close


def _bins(day=DAY, start="00:00", end="23:30", price=100.0, volume=1000.0):
    idx = pd.date_range(f"{day} {start}", f"{day} {end}", freq="30min", tz=NY)
    return pd.DataFrame({"Open": price, "High": price + 0.5, "Low": price - 0.5,
                         "Close": price, "Volume": volume}, index=idx)


def _ts(hhmm, day=DAY):
    return pd.Timestamp(f"{day} {hhmm}", tz=NY)


def _set(bins, hhmm, day=DAY, **values):
    for field, value in values.items():
        bins.loc[_ts(hhmm, day), field] = value
    return bins


def _two_days():
    return pd.concat([_bins(PREV), _bins(DAY)])


FLAT_RTH = {"Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.0, "Volume": 14000.0}


#: --- rebuild: rth -----------------------------------------------------------------

def test_rth_rebuild_of_a_flat_day_counts_13_body_bins_and_the_cross_bin():
    assert g.rebuild_bar(_bins(), DAY) == FLAT_RTH


def test_rth_close_is_the_cross_print_and_an_extreme_there_counts():
    bins = _set(_bins(), "16:00", Open=103.0, High=104.0, Low=99.0)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Close"] == 103.0 and bar["High"] == 103.0     # 16:00 bin High is after-hours
    assert bar["Low"] == 99.5 and bar["Volume"] == 14000.0
    assert g.compare_bar(dict(bar), bar) == ()                 # a clean bar passes


def test_rth_open_and_low_come_from_the_0930_bin_not_premarket():
    bins = _set(_set(_bins(), "09:30", Open=99.0, Low=98.0), "09:00", Low=90.0)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Open"] == 99.0 and bar["Low"] == 98.0
    provider = {**FLAT_RTH, "Open": 99.0, "Low": 98.0}
    assert g.compare_bar(provider, bar) == ()


def test_rth_without_a_close_bin_takes_the_last_body_close():
    bins = _set(_bins(end="15:30"), "15:30", Close=100.3)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Close"] == 100.3 and bar["Volume"] == 13000.0


def test_rth_on_an_early_close_day_ends_at_the_1300_cross():
    bins = _set(_set(_bins(EARLY), "13:00", EARLY, Open=101.0), "15:30", EARLY, High=110.0)
    bar = g.rebuild_bar(bins, EARLY)
    assert bar == {"Open": 100.0, "High": 101.0, "Low": 99.5, "Close": 101.0, "Volume": 8000.0}


def test_rebuild_is_none_without_regular_bins_or_any_bins():
    assert g.rebuild_bar(_bins(start="04:00", end="09:00"), DAY) is None
    assert g.rebuild_bar(_bins().iloc[0:0], DAY) is None


def test_rebuild_reads_a_utc_index_on_the_new_york_clock():
    bins = _bins()
    bins.index = bins.index.tz_convert("UTC")
    assert g.rebuild_bar(bins, DAY) == FLAT_RTH


def test_unknown_window_raises():
    with pytest.raises(ValueError):
        g.rebuild_bar(_bins(), DAY, window="session")
    with pytest.raises(ValueError):
        g.rebuild_frame(_bins(), window="session")


#: --- rebuild: measurement windows -----------------------------------------------------

def test_extended_window_is_0400_to_2000():
    bar = g.rebuild_bar(_set(_bins(), "04:00", Open=98.0), DAY, window="extended")
    assert bar["Open"] == 98.0 and bar["Volume"] == 32000.0


def test_calendar_window_is_the_whole_calendar_day():
    bar = g.rebuild_bar(_set(_bins(), "02:00", High=105.0), DAY, window="calendar")
    assert bar["High"] == 105.0 and bar["Volume"] == 48000.0


def test_trade_date_window_starts_at_2000_the_evening_before():
    bins = _set(_two_days(), "22:00", PREV, High=107.0)
    bar = g.rebuild_bar(bins, DAY, window="trade_date")
    assert bar["High"] == 107.0 and bar["Volume"] == 48000.0
    assert g.rebuild_bar(bins, DAY, window="calendar")["High"] == 100.5


#: --- exact compare (measurement) and tolerance ---------------------------------------

def test_price_tolerance_is_a_tick_or_five_basis_points():
    assert g.price_tolerance(10.0) == 0.01
    assert g.price_tolerance(100.0) == pytest.approx(0.05)
    assert g.price_tolerance(-200.0) == pytest.approx(0.1)


@pytest.mark.parametrize("field, value, fails", [
    ("Close", 100.04, False), ("Close", 100.06, True),
    ("Open", 99.96, False), ("Open", 99.94, True),
    ("Volume", 14000.0 * 1.019, False), ("Volume", 14000.0 * 1.021, True),
    ("Volume", 14000.0 * 0.979, True),
    ("Low", float("nan"), True),
])
def test_compare_bar_tolerance(field, value, fails):
    assert g.compare_bar({**FLAT_RTH, field: value}, FLAT_RTH) == ((field,) if fails else ())


#: --- rebuild_frame ---------------------------------------------------------------------

def test_rebuild_frame_rth_has_trading_days_only():
    fri, sun = date(2026, 10, 16), date(2026, 10, 18)
    bins = pd.concat([_bins(fri), _bins(sun, start="21:00", end="23:30")])
    out = g.rebuild_frame(bins)
    assert list(out.index) == [pd.Timestamp(fri)] and out.index.name == "Date"
    assert list(out.columns) == list(g.FIELDS) and out.index.tz is None
    assert out.loc[pd.Timestamp(fri)].to_dict() == FLAT_RTH


def test_rebuild_frame_trade_date_puts_sunday_night_on_monday():
    fri, sun, mon = date(2026, 10, 16), date(2026, 10, 18), date(2026, 10, 19)
    bins = pd.concat([_bins(fri), _bins(sun, start="21:00", end="23:30")])
    out = g.rebuild_frame(bins, window="trade_date")
    assert list(out.index) == [pd.Timestamp(fri), pd.Timestamp(mon)]
    assert out.loc[pd.Timestamp(mon), "Volume"] == 6000.0      # Sunday 21:00-23:30 bins


def test_rebuild_frame_of_nothing_is_an_empty_typed_frame():
    out = g.rebuild_frame(_bins().iloc[0:0])
    assert out.empty and list(out.columns) == list(g.FIELDS) and out.index.name == "Date"


#: --- bucketing -------------------------------------------------------------------------

@pytest.mark.parametrize("window", ["rth", "extended", "calendar", "trade_date"])
def test_bucketing_names_the_window_that_explains_the_provider_bar(window):
    bins = _set(_set(_two_days(), "22:00", PREV, High=107.0), "02:00", High=105.0)
    provider = g.rebuild_bar(bins, DAY, window=window)
    assert g.bucketing(provider, bins, DAY) == window


def test_bucketing_unexplained():
    assert g.bucketing({**FLAT_RTH, "High": 200.0}, _two_days(), DAY) == "unexplained"
