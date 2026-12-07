"""v259 V259-1: the intraday reader's bar layer (spec § 1 rules 1-6)."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from swingbot.core.market import intraday_trend as it

TODAY = date(2026, 11, 25)          # a Wednesday, full session
EARLY = date(2026, 11, 27)          # Friday after Thanksgiving: 13:00 close
HOLIDAY = date(2026, 11, 26)        # Thanksgiving


def day_bars(day, closes, *, volume=1000.0, spread=0.5, start=time(9, 30)):
    """Bars for one day starting at ``start``; High/Low straddle Close, so the
    typical price equals the close and VWAP is a volume-weighted mean of closes."""
    idx = pd.date_range(datetime.combine(day, start), periods=len(closes), freq="15min")
    c = np.asarray(closes, dtype="float64")
    vol = np.broadcast_to(np.asarray(volume, dtype="float64"), c.shape).copy()
    return pd.DataFrame({"Open": c, "High": c + spread, "Low": c - spread, "Close": c,
                         "Volume": vol}, index=idx)


def session_days(n, end):
    """The ``n`` NYSE sessions ending at ``end`` (inclusive), oldest first."""
    days, day = [], end
    while len(days) < n:
        if it.session_hours(day) is not None:
            days.append(day)
        day -= timedelta(days=1)
    return days[::-1]


def bars_per_session(day):
    hours = it.session_hours(day)
    return int((hours.close - hours.open) / it.INTERVAL)


def history(n, end, close_of):
    """``n`` full sessions ending at ``end``; ``close_of(session_no, bar_no)`` sets closes."""
    frames = [day_bars(d, [close_of(s, b) for b in range(bars_per_session(d))])
              for s, d in enumerate(session_days(n, end))]
    return pd.concat(frames)


def flat_history(n, end, level=100.0):
    return history(n, end, lambda s, b: level)


def test_frozen_constants_are_the_spec():
    assert it.INTERVAL == timedelta(minutes=15)
    assert (it.EMA_FAST, it.EMA_SLOW, it.CONFIRM_BARS, it.OPENING_BARS) == (9, 21, 2, 2)
    assert (it.STALE_MINUTES, it.HISTORY_SESSIONS, it.MIN_HISTORY_BARS) == (30, 10, 63)
    assert (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS) == (
        "UP", "DOWN", "NEUTRAL", "UNKNOWN", "OFF_HOURS")
    assert (it.REASON_SHORT_HISTORY, it.REASON_STALE, it.REASON_OFF_HOURS) == (
        "short_history", "stale", "off_hours")


def test_session_hours_normal_early_close_holiday_and_weekend():
    normal = it.session_hours(TODAY)
    assert (normal.day, normal.open, normal.close) == (
        TODAY, datetime(2026, 11, 25, 9, 30), datetime(2026, 11, 25, 16, 0))
    assert it.session_hours(EARLY).close == datetime(2026, 11, 27, 13, 0)
    assert it.session_hours(HOLIDAY) is None
    assert it.session_hours(date(2026, 11, 28)) is None      # Saturday
    with pytest.raises(dataclasses.FrozenInstanceError):
        normal.close = normal.open


def test_result_types_are_frozen():
    trend = it.IntradayTrend(it.NEUTRAL, None, None, None, None, None, None, None)
    flip = it.Flip(datetime(2026, 11, 25, 10, 30), it.NEUTRAL, it.UP, 101.0, 100.5, 100.4, 100.2)
    for obj, field in ((trend, "state"), (flip, "to_state")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, field, it.DOWN)


def test_an_unclosed_bar_is_dropped():
    bars = day_bars(TODAY, [100, 101, 102, 103])           # starts 09:30 .. 10:15
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 10, 20))
    assert list(kept.index.strftime("%H:%M")) == ["09:30", "09:45", "10:00"]
    at_close = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 10, 30))
    assert len(at_close) == 4                                # 10:15 + 15 min == now -> closed


def test_bars_outside_the_session_are_dropped():
    pre = day_bars(TODAY, [99, 99], start=time(9, 0))       # 09:00, 09:15
    regular = day_bars(TODAY, [100] * 26)                    # 09:30 .. 15:45
    post = day_bars(TODAY, [101, 101], start=time(16, 0))
    kept = it.usable_bars(pd.concat([pre, regular, post]), now_et=datetime(2026, 11, 25, 20, 0))
    assert kept.index.min() == datetime(2026, 11, 25, 9, 30)
    assert kept.index.max() == datetime(2026, 11, 25, 15, 45)
    assert len(kept) == 26


def test_early_close_drops_bars_from_13_00():
    bars = day_bars(EARLY, [100] * 20)                       # 09:30 .. 14:15
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 27, 18, 0))
    assert kept.index.max() == datetime(2026, 11, 27, 12, 45)
    assert len(kept) == 14


def test_holiday_bars_are_dropped():
    bars = day_bars(HOLIDAY, [100] * 4)
    assert it.usable_bars(bars, now_et=datetime(2026, 11, 26, 18, 0)).empty


def test_history_is_trimmed_to_the_last_ten_sessions():
    bars = flat_history(14, TODAY)
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 17, 0))
    sessions = sorted(set(kept.index.date))
    assert sessions == session_days(10, TODAY)


def test_none_and_empty_input_give_an_empty_frame():
    for frame in (None, day_bars(TODAY, [])):
        out = it.usable_bars(frame, now_et=datetime(2026, 11, 25, 11, 0))
        assert out.empty and list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_tz_aware_input_or_clock_raises():
    bars = day_bars(TODAY, [100, 101])
    aware = bars.tz_localize("America/New_York")
    with pytest.raises(ValueError):
        it.usable_bars(aware, now_et=datetime(2026, 11, 25, 11, 0))
    with pytest.raises(ValueError):
        it.usable_bars(bars, now_et=pd.Timestamp("2026-11-25 11:00", tz="America/New_York"))


def test_vwap_uses_typical_price_and_resets_each_session():
    first = pd.DataFrame({"Open": [100.0, 102.0], "High": [103.0, 104.0], "Low": [99.0, 101.0],
                          "Close": [101.0, 102.5], "Volume": [1000.0, 3000.0]},
                         index=pd.date_range("2026-11-24 09:30", periods=2, freq="15min"))
    second = day_bars(TODAY, [110.0], volume=500.0)
    table = it.bar_table(pd.concat([first, second]))
    tp0, tp1 = (103 + 99 + 101) / 3, (104 + 101 + 102.5) / 3
    assert table["vwap"].iloc[0] == pytest.approx(tp0)
    assert table["vwap"].iloc[1] == pytest.approx((tp0 * 1000 + tp1 * 3000) / 4000)
    assert table["vwap"].iloc[2] == pytest.approx(110.0)        # reset at the new session
    assert list(table["session"]) == [date(2026, 11, 24)] * 2 + [TODAY]
    assert list(table["bar_no"]) == [0, 1, 0]


def test_zero_volume_leaves_vwap_missing_and_the_raw_state_neutral():
    table = it.bar_table(day_bars(TODAY, [100, 101, 102, 103], volume=0.0))
    assert table["vwap"].isna().all()
    assert set(table["raw"]) == {it.NEUTRAL}


def test_emas_are_pandas_ewm_without_adjust_across_sessions():
    table = it.bar_table(pd.concat([day_bars(date(2026, 11, 24), [10.0]), day_bars(TODAY, [20.0])]))
    assert list(table["ema_fast"]) == pytest.approx([10.0, 12.0])          # alpha 2/10
    assert list(table["ema_slow"]) == pytest.approx([10.0, 10.0 + 10.0 / 11.0])  # alpha 2/22


@pytest.mark.parametrize("close, vwap, fast, slow, bar_no, raw", [
    (101.0, 100.0, 100.5, 100.2, 2, "UP"),
    (99.0, 100.0, 100.1, 100.4, 2, "DOWN"),
    (101.0, 100.0, 100.1, 100.4, 2, "NEUTRAL"),     # close above VWAP, EMAs down
    (99.0, 100.0, 100.5, 100.2, 2, "NEUTRAL"),      # close below VWAP, EMAs up
    (100.0, 100.0, 100.5, 100.2, 2, "NEUTRAL"),     # close on VWAP
    (101.0, 100.0, 100.3, 100.3, 2, "NEUTRAL"),     # EMAs equal
    (101.0, float("nan"), 100.5, 100.2, 2, "NEUTRAL"),  # no VWAP
    (101.0, 100.0, 100.5, 100.2, 0, "NEUTRAL"),     # opening window, bar 1
    (99.0, 100.0, 100.1, 100.4, 1, "NEUTRAL"),      # opening window, bar 2
])
def test_raw_state_table(close, vwap, fast, slow, bar_no, raw):
    row = pd.DataFrame({"Close": [close], "vwap": [vwap], "ema_fast": [fast],
                        "ema_slow": [slow], "bar_no": [bar_no]})
    assert list(it._raw_states(row)) == [raw]


def test_a_rising_session_reads_up_after_the_opening_window():
    bars = pd.concat([flat_history(9, date(2026, 11, 24)),
                      day_bars(TODAY, [100, 100.5, 101, 101.5, 102])])
    table = it.bar_table(it.usable_bars(bars, now_et=datetime(2026, 11, 25, 11, 0)))
    today = table[table["session"] == TODAY]
    assert list(today["raw"]) == ["NEUTRAL", "NEUTRAL", "UP", "UP", "UP"]
    flat = table[table["session"] != TODAY]
    assert set(flat["raw"]) == {it.NEUTRAL}
