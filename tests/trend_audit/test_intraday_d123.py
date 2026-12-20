"""v270 V270-8: intraday detectors D1-D3 and the dispatch."""
from __future__ import annotations

from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import TODAY, day_bars
from tests.trend_audit.test_intraday_d0 import GAP_DAY, intraday_fixture

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
YESTERDAY = date(2026, 11, 24)


def build(*frames):
    raw = pd.concat(frames)
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return tas.session_bars(raw, sessions), sessions


def at(hh, mm, day=TODAY):
    return datetime.combine(day, time(hh, mm))


def test_constants_and_registry():
    assert idet.D2_BAND == 0.25
    assert idet.OPENING_BARS == 2 == it.OPENING_BARS
    assert idet.INTRADAY_DETECTORS == ("D0", "D1", "D2", "D3")
    assert idet.GATED_INTRADAY == ("D1", "D2", "D3")


def test_d1_confirms_a_steady_rise_at_10_30_and_is_unknown_before_10_00():
    bars, sessions = build(day_bars(TODAY, [100, 100, 100.5, 101, 101.5, 102]))
    got = idet.d1_states(bars, sessions)
    assert [got[at(9, 30)], got[at(9, 45)], got[at(10, 0)], got[at(10, 30)]] == [X, X, N, U]
    assert got.name == "D1"


def test_d1_carries_nothing_over_from_the_previous_session():
    today = day_bars(TODAY, [100, 100, 100.5, 101, 101.5, 102, 101.8, 101.5])
    falling = day_bars(YESTERDAY, list(np.linspace(130, 100, 26)))
    alone = idet.d1_states(*build(today))
    after = idet.d1_states(*build(falling, today))
    assert after[after.index.date == TODAY].equals(alone)
    d0 = idet.d0_states(*build(falling, today))
    assert set(d0) == {X}                      # D0 still lacks history; D1 never needs it


def test_d2_band_up_and_down():
    up_bars, up_s = build(day_bars(TODAY, [100, 100, 100, 104, 104, 104]))
    dn_bars, dn_s = build(day_bars(TODAY, [100, 100, 100, 96, 96, 96]))
    up, down = idet.d2_states(up_bars, up_s), idet.d2_states(dn_bars, dn_s)
    assert (up[at(10, 30)], up[at(10, 45)]) == (N, U)
    assert (down[at(10, 30)], down[at(10, 45)]) == (N, D)


def test_d2_is_neutral_without_volume_or_range():
    flat, flat_s = build(day_bars(TODAY, [100.0] * 8, spread=0.0))
    quiet, quiet_s = build(day_bars(TODAY, [100, 100, 100, 104, 104, 104], volume=0.0))
    assert set(idet.d2_states(flat, flat_s)) == {N}
    assert set(idet.d2_states(quiet, quiet_s)) == {N}


def test_d3_breaks_the_opening_range_only_above_vwap():
    bars, sessions = build(day_bars(TODAY, [100, 100, 101, 101.2, 101.4, 101.6]))
    got = idet.d3_states(bars, sessions)
    assert [got[at(9, 30)], got[at(9, 45)], got[at(10, 0)], got[at(10, 30)]] == [X, X, N, U]
    heavy, heavy_s = build(day_bars(TODAY, [100, 100, 103, 103, 100.8, 100.8, 100.8],
                                    volume=[1000, 1000, 5000, 5000, 1000, 1000, 1000]))
    got = idet.d3_states(heavy, heavy_s)
    assert (got[at(10, 30)], got[at(11, 0)]) == (U, N)     # 100.8 > range high 100.5, < VWAP


def test_d3_without_opening_bars_reads_neutral():
    bars, sessions = build(day_bars(TODAY, list(np.linspace(100, 104, 8)), start=time(10, 0)))
    assert set(idet.d3_states(bars, sessions)) == {N}


def test_d1_to_d3_survive_gaps_and_the_half_day():
    _, sessions, bars = intraday_fixture()
    opening = pd.Series(bars.index.time, index=bars.index) < time(10, 0)
    for det in idet.GATED_INTRADAY:
        got = idet.intraday_states(det, bars, sessions)
        assert got.index.equals(bars.index) and got.name == det
        assert set(got[~opening]) <= {U, D, N}
        assert got[at(11, 45)] != X and got[datetime.combine(GAP_DAY, time(10, 15))] != X


def test_dispatch_matches_the_functions_and_refuses_unknown_ids():
    _, sessions, bars = intraday_fixture()
    for det, fn in zip(idet.INTRADAY_DETECTORS,
                       (idet.d0_states, idet.d1_states, idet.d2_states, idet.d3_states)):
        assert idet.intraday_states(det, bars, sessions).equals(fn(bars, sessions))
    with pytest.raises(ValueError):
        idet.intraday_states("G1", bars, sessions)


# --- edges: each condition below is pinned by a value on its boundary ---


def test_empty_bars_give_empty_named_series():
    bars, sessions = build(day_bars(TODAY, [100, 101]))
    empty = bars.iloc[:0]
    for det in idet.GATED_INTRADAY:
        got = idet.intraday_states(det, empty, sessions)
        assert got.empty and got.name == det and got.dtype == object


def test_opening_window_is_the_first_two_bar_starts_after_the_open():
    bars, sessions = build(day_bars(TODAY, [100, 100, 100, 100]))
    got = list(idet._opening(bars, sessions))
    assert got == [True, True, False, False]        # 10:00 is exactly open + 30 min


def test_opening_window_follows_the_session_open_not_the_first_bar():
    bars, sessions = build(day_bars(TODAY, [100, 100, 100], start=time(9, 45)))
    assert list(idet._opening(bars, sessions)) == [True, False, False]


def test_d1_and_d3_mark_unknown_by_clock_when_the_first_bar_is_late():
    bars, sessions = build(day_bars(TODAY, [100, 100, 100.5, 101, 101.5], start=time(9, 45)))
    for det in ("D1", "D3"):
        got = idet.intraday_states(det, bars, sessions)
        assert got[at(9, 45)] == X and got[at(10, 0)] == N


def test_d1_ema_restarts_each_session():
    bars, _ = build(day_bars(YESTERDAY, [130, 120, 110]), day_bars(TODAY, [100, 101, 102]))
    key = bars["session"].to_numpy()
    ema = idet._session_ema(bars["Close"].astype("float64"), key, it.EMA_FAST)
    assert ema[at(9, 30)] == 100.0 and ema[at(9, 30, YESTERDAY)] == 130.0


def test_d1_uses_spans_9_and_21_with_adjust():
    closes = [100, 100, 101, 103, 104, 106, 107, 109]
    bars, sessions = build(day_bars(TODAY, closes))
    c = pd.Series(closes, dtype="float64")
    fast, slow = (c.ewm(span=s, adjust=True).mean() for s in (9, 21))
    key = bars["session"].to_numpy()
    close = bars["Close"].astype("float64")
    np.testing.assert_allclose(idet._session_ema(close, key, it.EMA_FAST), fast)
    np.testing.assert_allclose(idet._session_ema(close, key, it.EMA_SLOW), slow)


def test_d1_falling_session_confirms_down():
    bars, sessions = build(day_bars(TODAY, [100, 100, 99.5, 99, 98.5, 98]))
    assert idet.d1_states(bars, sessions)[at(10, 30)] == D


def test_d2_band_lower_edge_is_strict():
    # bar 3: rng 101 - 99.5 = 1.5, vwap 400.5 / 4 = 100.125 -> threshold exactly
    # 100.5 = the close: NEUTRAL. Bar 4 (102) is UP, so UP confirms one bar later.
    bars, sessions = build(day_bars(TODAY, [100, 100, 100, 100.5, 102, 102, 102]))
    up = idet.d2_states(bars, sessions)
    assert (up[at(10, 45)], up[at(11, 0)]) == (N, U)
    dn_bars, dn_s = build(day_bars(TODAY, [100, 100, 100, 99.5, 98, 98, 98]))
    down = idet.d2_states(dn_bars, dn_s)
    assert (down[at(10, 45)], down[at(11, 0)]) == (N, D)


def test_d2_band_uses_session_range_not_prior_session():
    wide = day_bars(YESTERDAY, [100, 200, 50])
    bars, sessions = build(wide, day_bars(TODAY, [100, 100, 100, 104, 104, 104]))
    alone = idet.d2_states(*build(day_bars(TODAY, [100, 100, 100, 104, 104, 104])))
    got = idet.d2_states(bars, sessions)
    assert got[got.index.date == TODAY].equals(alone)


def test_d2_zero_range_absorbs_vwap_rounding():
    # flat 100.1 bars: VWAP rounds to 100.1 - 1.4e-14 on bars 0-3 (UP without the
    # guard) and flat 100.15 rounds above (DOWN); only rng > 0 keeps both NEUTRAL.
    bars, sessions = build(day_bars(TODAY, [100.1] * 6, spread=0.0))
    assert (idet.session_vwap(bars) < bars["Close"]).iloc[:4].all()
    assert set(idet.d2_states(bars, sessions)) == {N}
    bars, sessions = build(day_bars(TODAY, [100.15] * 6, spread=0.0))
    assert (idet.session_vwap(bars) > bars["Close"]).iloc[:4].all()
    assert set(idet.d2_states(bars, sessions)) == {N}


def test_d2_starts_each_session_neutral():
    bars, sessions = build(day_bars(YESTERDAY, [100, 100, 100, 104, 104, 104]),
                           day_bars(TODAY, [100, 100, 100]))
    assert idet.d2_states(bars, sessions)[at(9, 30)] == N


def test_d3_breaks_down_below_range_and_vwap():
    bars, sessions = build(day_bars(TODAY, [100, 100, 99, 98.8, 98.6, 98.4]))
    got = idet.d3_states(bars, sessions)
    assert got[at(10, 30)] == D


def test_d3_break_below_the_range_needs_close_below_vwap():
    heavy, heavy_s = build(day_bars(TODAY, [100, 100, 97, 97, 99.2, 99.2, 99.2],
                                    volume=[1000, 1000, 5000, 5000, 1000, 1000, 1000]))
    got = idet.d3_states(heavy, heavy_s)
    assert (got[at(10, 30)], got[at(11, 0)]) == (D, N)     # 99.2 < range low 99.5, > VWAP


def test_d3_close_at_range_high_is_not_a_break():
    # range high 100.5; closes exactly 100.5 sit above VWAP but not above the high.
    bars, sessions = build(day_bars(TODAY, [100, 100, 100.5, 100.5, 100.5, 100.5]))
    assert set(idet.d3_states(bars, sessions)[[at(10, 30), at(10, 45)]]) == {N}
    dn, dn_s = build(day_bars(TODAY, [100, 100, 99.5, 99.5, 99.5, 99.5]))
    assert set(idet.d3_states(dn, dn_s)[[at(10, 30), at(10, 45)]]) == {N}


def test_d3_range_ignores_bars_after_10_00():
    # a 10:00 spike to 110 must not lift the range high; later 101 closes still break.
    bars, sessions = build(day_bars(TODAY, [100, 100, 101, 101, 101, 101],
                                    volume=[1000, 1000, 1, 1000, 1000, 1000]))
    bars.loc[at(10, 0), "High"] = 110.0
    assert idet.d3_states(bars, sessions)[at(10, 45)] == U


def test_d3_range_is_per_session():
    high_open = day_bars(YESTERDAY, [120, 120, 120])
    bars, sessions = build(high_open, day_bars(TODAY, [100, 100, 101, 101.2, 101.4, 101.6]))
    assert idet.d3_states(bars, sessions)[at(10, 30)] == U
