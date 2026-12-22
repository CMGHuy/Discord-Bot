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


#: --- the guard: attribution (V266-7b) -------------------------------------------------------

#: The baseline for a flat all-day frame: rth prices, 04:00-20:00 volume (32 bins).
FLAT_GUARD = {**FLAT_RTH, "Volume": 32000.0}
CLEAN = ((), ())


def _premarket_to_evening(day=DAY):
    """Today's tape before launch: no bin between 20:00 and 04:00."""
    return _bins(day, start="04:00", end="19:30")


def test_attribution_spans_follow_the_spec():
    night, evening = (-1, g.TAPE_CLOSE, 0, g.TAPE_OPEN), (0, g.TAPE_CLOSE, 1, g._MIDNIGHT)
    assert g.ATTRIBUTION_SPANS == {
        "Open": ((-1, g.TAPE_CLOSE, 0, g.RTH_OPEN),), "High": (night, evening),
        "Low": (night, evening), "Close": (evening,), "Volume": (night, evening)}
    assert g.VOLUME_HOLD_PCT == 0.05


def test_guard_bar_is_the_rth_bar_with_0400_to_2000_volume():
    bins = _set(_set(_bins(), "02:00", High=105.0, Volume=9000.0), "16:00", Open=100.2)
    assert g.guard_bar(bins, DAY) == {**FLAT_GUARD, "Close": 100.2}   # 02:00 never counts


def test_guard_bar_and_attribute_bar_are_none_without_regular_bins():
    bins = _bins(start="04:00", end="09:00")
    assert g.guard_bar(bins, DAY) is None and g.attribute_bar(FLAT_GUARD, bins, DAY) is None
    assert g.guard_bar(_bins().iloc[0:0], DAY) is None


@pytest.mark.parametrize("close, inside", [
    (100.0, True), (100.4, True), (99.46, True), (100.54, True),
    (99.44, False), (100.56, False), (float("nan"), False),
])
def test_close_in_range_widens_each_edge_by_its_tolerance(close, inside):
    assert g.close_in_range(close, FLAT_GUARD) is inside


def test_a_clean_bar_and_the_official_prints_are_clean():
    assert g.attribute_bar(FLAT_GUARD, _two_days(), DAY) == CLEAN
    official = {**FLAT_GUARD, "Open": 100.3, "Close": 100.4}   # inside the 09:30 bin / RTH range
    assert g.attribute_bar(official, _two_days(), DAY) == CLEAN


@pytest.mark.parametrize("hhmm, day, verdict", [
    ("22:00", PREV, "held"), ("02:00", DAY, "held"),             # the trade date's 20:00-04:00
    ("22:00", DAY, "held"),                                      # the calendar day's own evening
    ("18:00", DAY, "unexplained"), (None, None, "unexplained"),  # after-hours only / no print
])
def test_a_high_is_held_only_when_it_is_the_extreme_of_a_span_outside_0400_to_2000(hhmm, day, verdict):
    bins = _two_days()
    if hhmm:
        _set(bins, hhmm, day, High=105.0)
    held, unexplained = g.attribute_bar({**FLAT_GUARD, "High": 105.0}, bins, DAY)
    assert (held, unexplained) == ((("High",), ()) if verdict == "held" else ((), ("High",)))


@pytest.mark.parametrize("value, rth, night", [      # production 2026-12-14: Yahoo agreed with each value
    (105.662, 105.065, 106.40), (12.915, 12.649, 13.05), (155.712, 155.46, 156.90)])
def test_a_high_the_night_merely_traded_past_is_not_held(value, rth, night):
    """A leaked bar carries the night's own extreme; a night that went further proves no leak."""
    bins = _bins(PREV, price=rth - 0.5)
    bins = pd.concat([bins, _bins(DAY, price=rth - 0.5)])
    _set(bins, "22:00", PREV, High=night)
    provider = {"Open": rth - 0.5, "High": value, "Low": rth - 1.0, "Close": rth - 0.5, "Volume": 32000.0}
    assert g.attribute_bar(provider, bins, DAY) == ((), ("High",))


def test_a_low_the_night_merely_traded_past_is_not_held():
    bins = _set(_two_days(), "23:00", PREV, Low=94.0)
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, bins, DAY) == ((), ("Low",))


def test_a_high_below_the_rth_high_is_unexplained():
    assert g.attribute_bar({**FLAT_GUARD, "High": 100.0}, _two_days(), DAY) == ((), ("High",))


def test_a_low_is_held_only_when_it_is_the_extreme_of_a_span_outside_0400_to_2000():
    bins = _set(_two_days(), "23:00", PREV, Low=95.0)
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, bins, DAY) == (("Low",), ())
    evening = _set(_two_days(), "23:00", DAY, Low=95.0)
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, evening, DAY) == (("Low",), ())
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, _two_days(), DAY) == ((), ("Low",))


def test_an_open_outside_the_0930_bin_is_held_only_when_premarket_or_overnight_explains_it():
    provider = {**FLAT_GUARD, "Open": 101.0}
    assert g.attribute_bar(provider, _two_days(), DAY) == ((), ("Open",))
    assert g.attribute_bar(provider, _set(_two_days(), "08:00", High=101.2), DAY) == (("Open",), ())
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", PREV, High=101.2), DAY) == (("Open",), ())


def test_a_close_outside_the_range_is_held_only_when_a_bin_after_2000_explains_it():
    provider = {**FLAT_GUARD, "Close": 101.7}
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", High=101.8), DAY) == (("Close",), ())
    assert g.attribute_bar(provider, _two_days(), DAY) == ((), ("Close",))
    # the evening before is not "after 20:00" of this day
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", PREV, High=101.8), DAY) == ((), ("Close",))


@pytest.mark.parametrize("volume, verdict", [
    (32000.0 * 1.019, None),            # within 2 %
    (32000.0 * 1.04, "unexplained"),    # a 4 % surplus: under 5 %, the second smoke's case
    (14000.0, "unexplained"),           # a shortfall is never held
    (48000.0, "held"),                  # the trade date's 20:00-04:00 (16 bins) leaked in
    (40000.0, "held"),                  # the day's own 20:00-24:00 (8 bins) leaked in
    (36000.0, "unexplained"),           # 4000 surplus: not above half of either span
])
def test_volume_is_held_only_when_one_outside_span_carries_a_large_surplus(volume, verdict):
    held, unexplained = g.attribute_bar({**FLAT_GUARD, "Volume": volume}, _two_days(), DAY)
    expected = {None: CLEAN, "held": (("Volume",), ()), "unexplained": ((), ("Volume",))}[verdict]
    assert (held, unexplained) == expected


def test_volume_needs_the_overnight_bins_to_carry_the_surplus():
    one_day = _bins()                   # each span holds 8 bins: 00:00-03:30 and 20:00-23:30
    assert g.attribute_bar({**FLAT_GUARD, "Volume": 40000.0}, one_day, DAY) == (("Volume",), ())
    assert g.attribute_bar({**FLAT_GUARD, "Volume": 41000.0}, one_day, DAY) == ((), ("Volume",))


def test_nothing_can_be_held_before_launch():
    provider = {"Open": 101.0, "High": 105.0, "Low": 90.0, "Close": 103.0, "Volume": 40000.0}
    assert g.attribute_bar(provider, _premarket_to_evening(), DAY) == ((), g.FIELDS)


def test_a_nan_field_is_unexplained_never_held():
    assert g.attribute_bar({**FLAT_GUARD, "Low": float("nan")}, _two_days(), DAY) == ((), ("Low",))


def test_an_adjustment_mismatch_is_never_held():
    factor = 0.98
    bins = _two_days()
    bins[["Open", "High", "Low", "Close"]] *= factor
    adjusted = {f: v * factor if f != "Volume" else v for f, v in FLAT_GUARD.items()}
    assert g.attribute_bar(adjusted, bins, DAY) == CLEAN
    assert g.attribute_bar(FLAT_GUARD, bins, DAY) == ((), ("Open", "High", "Low", "Close"))


#: --- screen_new_bars (V266-8b) ----------------------------------------------------------
from datetime import datetime, timezone

D1, D2, D3 = date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15)   # Tue, Wed, Thu
NOW = datetime(2026, 10, 15, 21, 0, tzinfo=timezone.utc)                    # 17:00 ET Thu


def _daily(rows):
    return pd.DataFrame(list(rows.values()),
                        index=pd.DatetimeIndex([pd.Timestamp(d) for d in rows], name="Date"),
                        columns=list(g.FIELDS))


def _week_bins(days=(D1, D2, D3)):
    return pd.concat([_bins(d) for d in days])


class _Fetch:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, tickers, start, end):
        self.calls.append((list(tickers), start, end))
        return self.answer


def _clean():
    return _daily({d: FLAT_GUARD for d in (D1, D2, D3)})


def test_screen_keeps_clean_new_bars_and_fetches_only_the_new_span():
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, _clean())
    assert res.mismatches == () and res.unchecked is None
    assert fetch.calls == [(["AAPL"], D2, D3)]


def test_screen_accepts_an_official_close_inside_the_range():
    closed = _daily({D3: {**FLAT_GUARD, "Close": 100.42}})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == ()


def test_screen_holds_every_bar_from_the_first_held_field():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    fetch = _Fetch({"AAPL": _set(_week_bins(), "02:00", D2, High=105.0)})   # overnight print
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),) and res.unexplained == ()
    assert res.unchecked is None and fetch.calls == [(["AAPL"], D1, D3)]


def test_screen_reports_an_unexplained_field_and_keeps_the_bar():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_RTH})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == ()
    assert res.unexplained == (g.Mismatch("AAPL", D2, ("High",)), g.Mismatch("AAPL", D3, ("Volume",)))


def test_screen_keeps_the_unexplained_days_before_a_held_one():
    closed = _daily({D1: {**FLAT_GUARD, "Volume": 34000.0}, D2: {**FLAT_GUARD, "High": 105.0}})
    bins = _set(_week_bins(), "22:00", D1, High=105.0)                      # D2's overnight
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),)
    assert res.unexplained == (g.Mismatch("AAPL", D1, ("Volume",)),)


def test_screen_checks_only_the_reachable_part_of_a_mixed_write():
    old = date(2024, 10, 15)
    closed = _daily({old: FLAT_GUARD, D3: {**FLAT_GUARD, "Close": 101.0}})   # outside 99.5-100.5
    fetch = _Fetch({"AAPL": _set(_week_bins(), "21:00", D3, High=101.2)})    # a late print explains it
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(old)]
    assert res.mismatches == (g.Mismatch("AAPL", D3, ("Close",)),)
    assert fetch.calls == [(["AAPL"], D3, D3)]


def test_screen_without_a_provider_passes_everything_unchecked():
    res = g.screen_new_bars("AAPL", _clean(), after=None, now=NOW, fetch=_Fetch(None))
    pd.testing.assert_frame_equal(res.kept, _clean())
    assert res.mismatches == () and res.unchecked == g.UNCHECKED_NO_PROVIDER


@pytest.mark.parametrize("answer", [{}, {"MSFT": _week_bins()}, {"AAPL": _week_bins().iloc[0:0]}])
def test_screen_failed_fetch_holds_every_new_bar(answer):
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=_Fetch(answer))
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == () and res.unchecked == g.UNCHECKED_FETCH_FAILED


def test_screen_holds_from_a_day_the_bins_do_not_cover():
    fetch = _Fetch({"AAPL": _week_bins((D2,))})
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(D1), pd.Timestamp(D2)]
    assert res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_screen_passes_bars_older_than_intraday_reach_unchecked():
    old = date(2024, 10, 15)                       # > INTRADAY_DAYS (700) before NOW
    closed = _daily({old: {**FLAT_GUARD, "High": 999.0}})
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, closed)
    assert fetch.calls == [] and res.unchecked is None


def test_screen_with_nothing_new_does_not_fetch():
    fetch = _Fetch({"AAPL": _week_bins()})
    for closed, after in ((_clean(), pd.Timestamp(D3)), (_clean().iloc[0:0], None)):
        res = g.screen_new_bars("AAPL", closed, after=after, now=NOW, fetch=fetch)
        pd.testing.assert_frame_equal(res.kept, closed)
    assert fetch.calls == []


def test_screen_default_fetch_is_the_router(monkeypatch):
    from swingbot.core.marketdata.providers import router
    fake = _Fetch({"AAPL": _week_bins()})
    monkeypatch.setattr(router, "halfhour_bins", fake)
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D2), now=NOW)
    assert fake.calls == [(["AAPL"], D3, D3)] and res.unchecked is None


#: --- the write path: rewritten bars, one fetch (V266-12) ----------------------------------

def _changed(**rows):
    """_clean() with some days' fields replaced: _changed(D2={"Volume": 32100.0})."""
    days = {D1: "D1", D2: "D2", D3: "D3"}
    return _daily({d: {**FLAT_GUARD, **rows.get(name, {})} for d, name in days.items()})


#: A dividend-style re-adjustment: every price 1 % lower, the bins re-adjusted alike.
REBASED = {"Open": 99.0, "High": 99.5, "Low": 98.5, "Close": 99.0, "Volume": 32000.0}


def _rebased_bins():
    return pd.concat([_bins(d, price=99.0) for d in (D1, D2, D3)])


def test_rewritten_days_are_the_changed_cached_bars_inside_the_reach():
    old = date(2024, 10, 15)                                   # > INTRADAY_DAYS before NOW
    cached = _daily({old: FLAT_GUARD, D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _daily({old: {**FLAT_GUARD, "High": 120.0}, D1: FLAT_GUARD,
                     D2: {**FLAT_GUARD, "Volume": 32100.0}, D3: FLAT_GUARD})
    assert g._rewritten_days(closed, cached, NOW) == [D2]     # old: out of reach; D1 same; D3 new
    assert g._rewritten_days(closed, None, NOW) == []
    noise = _daily({D1: {**FLAT_GUARD, "Close": 100.0 + 1e-12}})
    assert g._rewritten_days(noise, cached, NOW) == []         # float noise is not a rewrite


def test_a_clean_rewrite_lands_and_fetches_only_the_changed_span():
    closed = _changed(D2={"Volume": 32100.0})
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == () and res.unchecked is None
    assert res.rewritten == 1 and fetch.calls == [(["AAPL"], D2, D2)]


def test_a_clean_re_adjustment_of_every_bar_lands():
    closed = _daily({d: REBASED for d in (D1, D2, D3)})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _rebased_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.rewritten == 3 and res.mismatches == () and res.unexplained == ()


def test_one_held_bar_of_a_re_adjustment_keeps_all_three_cached():
    closed = _daily({D1: REBASED, D2: {**REBASED, "High": 104.0}, D3: REBASED})
    bins = _set(_rebased_bins(), "02:00", D2, High=104.0)     # D2's night explains the High
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert res.kept.empty                                       # all or nothing: never mix bases
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),)
    assert res.rewritten == 3 and res.unchecked is None


def test_an_unexplained_rewrite_lands_and_is_reported():
    closed = _changed(D2={"High": 105.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == (g.Mismatch("AAPL", D2, ("High",)),)


@pytest.mark.parametrize("answer", [{}, {"MSFT": _week_bins()}, {"AAPL": _week_bins().iloc[0:0]}])
def test_a_failed_fetch_keeps_the_whole_cached_frame(answer):
    closed = _changed(D2={"Volume": 32100.0}, D3={"Low": 99.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch(answer))
    assert res.kept.empty and res.rewritten == 2
    assert res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_a_rewrite_without_a_provider_lands_unchecked():
    closed = _changed(D2={"Volume": 32100.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch(None))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.unchecked == g.UNCHECKED_NO_PROVIDER


def test_a_rewritten_day_the_bins_miss_keeps_the_whole_cached_frame():
    closed = _changed(D1={"Volume": 32100.0}, D2={"Volume": 32100.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _week_bins((D2,))}))
    assert res.kept.empty and res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_screen_write_fetches_once_for_new_and_rewritten_bars():
    cached = _daily({D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _changed(D1={"Volume": 32100.0})                   # D1 rewritten, D3 new
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", closed, cached, now=NOW, fetch=fetch)
    assert fetch.calls == [(["AAPL"], D1, D3)]
    pd.testing.assert_frame_equal(rewritten.kept, closed)
    assert new.mismatches == rewritten.mismatches == ()
    assert new.unchecked is None and rewritten.unchecked is None


def test_screen_write_a_held_rewrite_also_holds_the_new_bars():
    cached = _daily({D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _changed(D1={"High": 105.0})                       # D3 is new and clean
    bins = _set(_week_bins(), "02:00", D1, High=105.0)
    new, rewritten = g.screen_write("AAPL", closed, cached, now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert new.mismatches == () and list(new.kept.index) == list(closed.index)
    assert rewritten.kept.empty and rewritten.mismatches == (g.Mismatch("AAPL", D1, ("High",)),)


def test_screen_write_with_nothing_new_or_changed_does_not_fetch():
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", _clean(), _clean(), now=NOW, fetch=fetch)
    assert fetch.calls == []
    pd.testing.assert_frame_equal(rewritten.kept, _clean())
    assert new.unchecked is None and rewritten.unchecked is None


def test_screen_write_on_a_cold_cache_screens_every_reachable_row():
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", _clean(), None, now=NOW, fetch=fetch)
    assert fetch.calls == [(["AAPL"], D1, D3)]
    pd.testing.assert_frame_equal(rewritten.kept, _clean())


#: --- record_result: log lines and heartbeat counters (V266-12b) -------------------------
import logging


class _Repo:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []

    def add_rth_guard_mismatches(self, n, *, conn=None):
        if self.exc is not None:
            raise self.exc
        self.calls.append(("held", n))

    def add_rth_guard_unexplained(self, n, *, conn=None):
        self.calls.append(("unexplained", n))


@pytest.fixture
def repo(monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    fake = _Repo()
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo", lambda: fake)
    return fake


def _guard_lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == g.__name__]


def test_record_result_logs_held_at_warning_and_unexplained_at_info(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    res = g.GuardResult(kept=_clean(), mismatches=(g.Mismatch("AAPL", D2, ("High", "Volume")),),
                        unexplained=(g.Mismatch("AAPL", D1, ("Volume",)), g.Mismatch("AAPL", D3, ("Open",))))
    g.record_result(res, "AAPL")
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High,Volume"),
        (logging.INFO, "rth_guard unexplained AAPL 2026-10-13 Volume"),
        (logging.INFO, "rth_guard unexplained AAPL 2026-10-15 Open")]
    assert repo.calls == [("held", 1), ("unexplained", 2)]


def test_record_result_of_a_held_rewrite_adds_one_summary_line(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    res = g.RewriteResult(kept=_clean().iloc[0:0], rewritten=3,
                          mismatches=(g.Mismatch("AAPL", D1, ("Low",)), g.Mismatch("AAPL", D3, ("High",))))
    g.record_result(res, "AAPL", rewrite=True)
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-13 Low (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-15 High (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 3 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == [("held", 2)]


def test_record_result_marks_a_failed_fetch(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    g.record_result(g.GuardResult(kept=_clean(), unchecked=g.UNCHECKED_FETCH_FAILED), "AAPL")
    g.record_result(g.RewriteResult(kept=_clean().iloc[0:0], unchecked=g.UNCHECKED_FETCH_FAILED, rewritten=2),
                    "AAPL", rewrite=True)
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard fetch-failed AAPL: new bars held until the next write"),
        (logging.WARNING, "rth_guard fetch-failed AAPL: rewritten bars keep their cached values"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 2 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == []                                     # a failed fetch is not a held field


def test_record_result_of_a_clean_or_unchecked_screen_is_silent(repo, caplog):
    caplog.set_level(logging.DEBUG, logger=g.__name__)
    for res in (g.GuardResult(kept=_clean()), g.RewriteResult(kept=_clean(), rewritten=2),
                g.GuardResult(kept=_clean(), unchecked=g.UNCHECKED_NO_PROVIDER)):
        g.record_result(res, "AAPL", rewrite=isinstance(res, g.RewriteResult))
    assert [line for line in _guard_lines(caplog) if line[0] >= logging.INFO] == []
    assert repo.calls == []


def test_a_counter_failure_is_swallowed(monkeypatch, caplog):
    from swingbot.core.db.repositories import market_refresh
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo",
                        lambda: _Repo(exc=RuntimeError("db down")))
    g.record_result(g.GuardResult(kept=_clean(), mismatches=(g.Mismatch("AAPL", D2, ("High",)),)), "AAPL")
    assert any(getattr(r, "swallowed_tag", None) == "marketdata.rth_guard.count" for r in caplog.records)


#: --- the second opinion: another provider's bar for the same day ---------------------------
class _Opinion:
    def __init__(self, bar):
        self.bar, self.calls = bar, []

    def __call__(self, ticker, day, agrees):
        self.calls.append((ticker, day))
        return self.bar is not None and agrees(self.bar)


def _held_high():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    return closed, _Fetch({"AAPL": _set(_week_bins(), "02:00", D2, High=105.0)})


def test_a_held_field_the_second_opinion_confirms_is_kept_and_reported():
    closed, fetch = _held_high()
    ask = _Opinion({**FLAT_GUARD, "High": 105.0})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch, confirm=ask)
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.confirmed == (g.Mismatch("AAPL", D2, ("High",)),)
    assert ask.calls == [("AAPL", D2)]               # clean days are never asked about


@pytest.mark.parametrize("bar", [None, {**FLAT_GUARD}, {**FLAT_GUARD, "High": float("nan")}, {}])
def test_an_absent_or_disagreeing_second_opinion_keeps_the_hold(bar):
    closed, fetch = _held_high()
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch, confirm=_Opinion(bar))
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),) and res.confirmed == ()


def test_every_held_field_must_be_confirmed():
    bad = {**FLAT_GUARD, "High": 105.0, "Volume": 48000.0}
    closed = _daily({D2: bad})
    fetch = _Fetch({"AAPL": _set(_week_bins(), "02:00", D2, High=105.0)})
    half = _Opinion({**bad, "Volume": 32000.0})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch, confirm=half)
    assert res.kept.empty and res.mismatches[0].fields == ("High", "Volume")


@pytest.mark.parametrize("other, agrees", [(29_673_700, True), (28_101_509, False)])
def test_volume_agrees_within_two_percent(other, agrees):
    """MSTR 2026-12-15: 29,661,112 against Yahoo's 29,673,700, rebuilt 28,101,509."""
    assert g.bars_agree({"Volume": 29_661_112}, {"Volume": other}, ("Volume",)) is agrees


def test_a_confirmed_rewrite_lands():
    cached = _clean()
    closed, fetch = _held_high()
    res = g.screen_rewritten_bars("AAPL", closed, cached, now=NOW, fetch=fetch,
                                  confirm=_Opinion({**FLAT_GUARD, "High": 105.0}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.confirmed == (g.Mismatch("AAPL", D2, ("High",)),)
