"""v259 V259-2: classify and flips (spec § 1 rules 3, 5, 7-9)."""
from __future__ import annotations

import math
from datetime import date, datetime

import pandas as pd
import pytest

from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import (
    EARLY, TODAY, day_bars, flat_history, history, session_days)

YESTERDAY = date(2026, 11, 24)
SESSION = it.session_hours(TODAY)
CHOPPY = [100, 100, 100.5, 101, 101.5, 102, 101.5, 101, 100.5, 100, 99.5, 99, 98.5, 98,
          98.5, 99, 99.5, 100, 100.5, 101, 101.5, 101, 101, 101, 101, 101]


def at(hh, mm, day=TODAY):
    return datetime(day.year, day.month, day.day, hh, mm)


def with_today(closes, **kw):
    """Nine flat sessions at 100, then today's closes from 09:30."""
    return pd.concat([flat_history(9, YESTERDAY), day_bars(TODAY, closes, **kw)])


def test_a_steady_rise_confirms_up_at_10_30():
    bars = with_today([100, 100, 100.5, 101, 101.5, 102])
    trend = it.classify(bars, now_et=at(11, 0), session=SESSION)
    assert (trend.state, trend.since, trend.reason) == (it.UP, at(10, 30), None)
    assert (trend.raw_state, trend.last_bar_close) == (it.UP, at(11, 0))
    table = it.bar_table(it.usable_bars(bars, now_et=at(11, 0)))
    assert trend.vwap == pytest.approx(table["vwap"].iloc[-1])
    assert (trend.ema_fast, trend.ema_slow) == pytest.approx(
        (table["ema_fast"].iloc[-1], table["ema_slow"].iloc[-1]))


def test_a_steady_fall_confirms_down_at_10_30():
    trend = it.classify(with_today([100, 100, 99.5, 99, 98.5]), now_et=at(10, 45), session=SESSION)
    assert (trend.state, trend.since) == (it.DOWN, at(10, 30))


def test_one_raw_bar_is_not_enough():
    trend = it.classify(with_today([100, 100, 100.5]), now_et=at(10, 15), session=SESSION)
    assert (trend.state, trend.since, trend.raw_state) == (it.NEUTRAL, None, it.UP)


def test_a_one_bar_spike_never_flips_up():
    bars = with_today([100] * 6 + [101] + [100] * 10)           # spike bar closes 11:15
    trend = it.classify(bars, now_et=at(11, 30), session=SESSION)
    assert (trend.state, trend.since) == (it.NEUTRAL, None)
    assert all(f.to_state != it.UP for f in it.flips(bars, SESSION))


def test_the_opening_window_cannot_confirm_a_state():
    trend = it.classify(with_today([100, 103]), now_et=at(10, 0), session=SESSION)
    assert (trend.state, trend.raw_state) == (it.NEUTRAL, it.NEUTRAL)


def test_an_unclosed_last_bar_changes_nothing():
    closed = with_today([100, 100, 100.5, 101, 101.5, 102])               # last starts 10:45
    forming = pd.concat([closed, day_bars(TODAY, [40.0], start=at(11, 0).time())])
    now = at(11, 10)
    assert it.classify(forming, now_et=now, session=SESSION) == it.classify(
        closed, now_et=now, session=SESSION)


def test_ten_and_two_hundred_sessions_read_the_same():
    long = history(200, TODAY, lambda s, b: 100 + 2 * math.sin((s * 26 + b) / 7))
    short = long[long.index >= pd.Timestamp(session_days(10, TODAY)[0])]
    now = at(14, 7)
    assert it.classify(long, now_et=now, session=SESSION) == it.classify(
        short, now_et=now, session=SESSION)
    assert it.flips(long, SESSION) == it.flips(short, SESSION)


@pytest.mark.parametrize("session, now", [
    (None, at(11, 0)),
    (SESSION, at(9, 29)),
    (SESSION, at(16, 0)),
    (SESSION, at(18, 30)),
    (it.session_hours(EARLY), at(13, 0, EARLY)),
    (it.session_hours(date(2026, 11, 28)), at(11, 0, date(2026, 11, 28))),   # Saturday -> None
])
def test_off_hours(session, now):
    trend = it.classify(with_today([100] * 26), now_et=now, session=session)
    assert trend == it.IntradayTrend(it.OFF_HOURS, None, None, None, None, None, None,
                                     it.REASON_OFF_HOURS)


def test_an_early_close_session_is_open_until_13_00():
    early = it.session_hours(EARLY)
    bars = pd.concat([flat_history(9, date(2026, 11, 25)), day_bars(EARLY, [100] * 13)])
    trend = it.classify(bars, now_et=at(12, 59, EARLY), session=early)
    assert trend.state == it.NEUTRAL and trend.reason is None


def test_stale_when_the_newest_bar_is_more_than_30_minutes_old():
    bars = with_today([100] * 5)                                  # newest closes 10:45
    assert it.classify(bars, now_et=at(11, 15), session=SESSION).state == it.NEUTRAL
    stale = it.classify(bars, now_et=at(11, 16), session=SESSION)
    assert (stale.state, stale.reason, stale.last_bar_close) == (
        it.UNKNOWN, it.REASON_STALE, at(10, 45))


def test_no_bar_today_is_stale_only_after_the_opening_window():
    bars = flat_history(9, YESTERDAY)
    early = it.classify(bars, now_et=at(9, 59), session=SESSION)
    assert (early.state, early.since, early.reason) == (it.NEUTRAL, None, None)
    late = it.classify(bars, now_et=at(10, 0), session=SESSION)
    assert (late.state, late.reason) == (it.UNKNOWN, it.REASON_STALE)


def test_no_bars_at_all_reads_stale():
    trend = it.classify(None, now_et=at(11, 0), session=SESSION)
    assert (trend.state, trend.reason, trend.last_bar_close) == (it.UNKNOWN, it.REASON_STALE, None)


def test_short_history_boundary_is_63_closed_bars():
    bars = pd.concat([flat_history(2, YESTERDAY), day_bars(TODAY, [100] * 11)])   # 52 + 11
    short = it.classify(bars, now_et=at(12, 0), session=SESSION)                  # 62 closed
    assert (short.state, short.reason) == (it.UNKNOWN, it.REASON_SHORT_HISTORY)
    enough = it.classify(bars, now_et=at(12, 15), session=SESSION)                # 63 closed
    assert (enough.state, enough.reason) == (it.NEUTRAL, None)


def test_zero_volume_today_reads_neutral_without_vwap():
    trend = it.classify(with_today([100, 100, 101, 102, 103], volume=0.0),
                        now_et=at(10, 45), session=SESSION)
    assert (trend.state, trend.vwap) == (it.NEUTRAL, None)


def test_tz_aware_input_raises_even_off_hours():
    aware = with_today([100] * 4).tz_localize("America/New_York")
    with pytest.raises(ValueError):
        it.classify(aware, now_et=at(11, 0), session=None)
    with pytest.raises(ValueError):
        it.classify(with_today([100] * 4), now_et=pd.Timestamp("2026-11-25 11:00", tz="UTC"),
                    session=SESSION)


def test_flips_on_a_choppy_session_chain_and_start_neutral():
    found = it.flips(with_today(CHOPPY), SESSION)
    assert [(f.at, f.from_state, f.to_state) for f in found] == [
        (at(10, 30), it.NEUTRAL, it.UP), (at(12, 0), it.UP, it.NEUTRAL),
        (at(12, 45), it.NEUTRAL, it.DOWN), (at(14, 15), it.DOWN, it.NEUTRAL),
        (at(15, 0), it.NEUTRAL, it.UP)]
    assert found[0].from_state == it.NEUTRAL
    assert (found[0].at, found[0].to_state) == (at(10, 30), it.UP)
    for before, after in zip(found, found[1:]):
        assert after.from_state == before.to_state and after.at > before.at
    assert all(f.to_state != f.from_state for f in found)


def test_flips_equal_classify_at_every_bar_close():
    bars = with_today(CHOPPY)
    seen, state = [], it.NEUTRAL
    for close in pd.date_range(at(9, 45), at(15, 45), freq="15min"):
        trend = it.classify(bars, now_et=close.to_pydatetime(), session=SESSION)
        if trend.state != state:
            seen.append((close.to_pydatetime(), state, trend.state))
            state = trend.state
    assert [(f.at, f.from_state, f.to_state) for f in it.flips(bars, SESSION)] == seen


def test_flips_carry_the_confirming_bar_values():
    bars = with_today([100, 100, 100.5, 101, 101.5])
    (flip,) = it.flips(bars, SESSION)
    table = it.bar_table(it.usable_bars(bars, now_et=at(10, 30)))
    assert flip == it.Flip(at(10, 30), it.NEUTRAL, it.UP, 101.0, table["vwap"].iloc[-1],
                           table["ema_fast"].iloc[-1], table["ema_slow"].iloc[-1])


def test_a_change_confirmed_at_the_session_close_is_not_a_flip():
    bars = with_today([100] * 24 + [101, 102])        # confirms on the 15:45 bar (closes 16:00)
    assert it.flips(bars, SESSION) == []


def test_no_flips_under_short_history_or_without_today():
    short = pd.concat([flat_history(1, YESTERDAY), day_bars(TODAY, [100, 100, 101, 102, 103])])
    assert it.flips(short, SESSION) == []
    assert it.flips(flat_history(9, YESTERDAY), SESSION) == []
