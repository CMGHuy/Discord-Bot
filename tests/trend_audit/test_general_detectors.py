"""v270 V270-6: general detectors G0-G4 on synthetic SPY/VIX frames."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research import regime_base_rates as rbr
from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep
from tests.regime.test_regime_base_rates import CODES, SEQ, _frames

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def _spy(closes, start="1995-01-02"):
    c = np.asarray(closes, dtype="float64")
    idx = pd.bdate_range(start, periods=len(c), name="Date")
    return pd.DataFrame({"Open": c, "High": c + 1.0, "Low": c - 1.0, "Close": c,
                         "Volume": 1e6}, index=idx)


def _vix(values, index):
    v = np.broadcast_to(np.asarray(values, dtype="float64"), (len(index),)).copy()
    return pd.DataFrame({"Open": v, "High": v, "Low": v, "Close": v, "Volume": 0.0},
                        index=index)


def test_constants_are_the_spec():
    assert gd.WINDOW_BARS == br.MIN_BARS + 40 == rbr.WINDOW_BARS
    assert (gd.SLOPE_LAG, gd.G1_TREND, gd.G1_FAST) == (5, 50, 20)
    assert (gd.G2_DOWN, gd.G2_UP) == (0.10, 0.05)
    assert (gd.G3_SMA, gd.G3_VIX_DOWN, gd.G3_VIX_UP) == (50, 25.0, 20.0)
    assert (gd.G4_FAST, gd.G4_SLOW) == (50, 200)
    assert gd.GENERAL_DETECTORS == ("G0", "G1", "G2", "G3", "G4")
    assert gd.GATED_GENERAL == ("G1", "G3", "G4")
    assert gd.HAS_UP == {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}


@pytest.mark.parametrize("with_vix", [True, False])
def test_g0_reproduces_v244_labels_and_episodes(with_vix):
    spy, vix = _frames(320)
    vix = vix if with_vix else None
    days = rbr.label_series(spy, vix)
    keys = gd.g0_keys(spy, vix)
    assert [ts.date() for ts in keys.index] == [d.session_date for d in days]
    assert list(keys) == [ep.episode_key(d.state, d.stress) for d in days]
    assert gd.g0_episodes(keys) == rbr.episodes(days)


def test_g0_keys_for_chosen_sessions():
    spy, vix = _frames(300)
    full = gd.g0_keys(spy, vix)
    pick = [spy.index[0], spy.index[250], spy.index[299]]
    got = gd.g0_keys(spy, vix, sessions=pick)
    assert list(got.index) == pick
    assert got.iloc[0] == ep.UNKNOWN_KEY
    assert list(got.iloc[1:]) == [full[spy.index[250]], full[spy.index[299]]]
    with pytest.raises(KeyError):
        gd.g0_keys(spy, vix, sessions=[pd.Timestamp("1980-01-02")])


def test_g0_key_at_position_zero_never_calls_classify(monkeypatch):
    spy, vix = _frames(300)
    calls = []
    monkeypatch.setattr(br, "classify", lambda *a, **k: calls.append(k) or None)
    got = gd.g0_keys(spy, vix, sessions=[spy.index[0]])
    assert list(got) == [ep.UNKNOWN_KEY] and calls == []


def test_g0_state_mapping():
    assert [gd.g0_state(k) for k in (ep.BEAR_KEY, ep.CORRECTION_KEY, ep.CORRECTION_STRESS_KEY,
                                     ep.NORMAL_KEY, ep.UNKNOWN_KEY)] == [D, D, D, N, X]
    with pytest.raises(KeyError):
        gd.g0_state("SIDEWAYS")


def test_g0_states_maps_a_series_and_keeps_its_index():
    idx = pd.bdate_range("2001-01-02", periods=3)
    keys = pd.Series([ep.BEAR_KEY, ep.NORMAL_KEY, ep.UNKNOWN_KEY], index=idx, dtype=object)
    got = gd.g0_states(keys)
    assert got.index.equals(idx)
    assert list(got) == [D, N, X]


def test_g0_confirmed_state_is_the_current_episode_as_of_each_day():
    idx = pd.bdate_range("2008-01-02", periods=len(SEQ))
    keys = pd.Series([ep.episode_key(*CODES[c]) for c in SEQ], index=idx, dtype=object)
    got = gd.confirmed("G0", keys)
    days = [(ts.date(), k) for ts, k in keys.items()]
    for i, ts in enumerate(idx):
        current = ep.current_episode(days[: i + 1])
        assert got[ts] == (X if current is None else gd.g0_state(current.key)), ts
    assert list(got.iloc[:2]) == [X, N]
    assert got.name == "G0"


def test_g0_unknown_key_does_not_reset_the_confirmed_episode():
    idx = pd.bdate_range("2008-01-02", periods=4)
    keys = pd.Series([ep.BEAR_KEY, ep.BEAR_KEY, ep.UNKNOWN_KEY, ep.BEAR_KEY],
                     index=idx, dtype=object)
    assert list(gd.confirmed("G0", keys)) == [X, D, D, D]


def test_g1_is_unknown_until_fifty_bars_then_reads_the_trend():
    rising, falling, flat = (gd.g1_raw(_spy(c)) for c in (
        np.linspace(100, 200, 80), np.linspace(200, 100, 80), np.full(80, 100.0)))
    assert set(rising.iloc[:50]) == {X}
    assert (rising.iloc[50], falling.iloc[50], flat.iloc[50]) == (U, D, N)
    assert rising.index.equals(_spy(np.ones(80)).index)


@pytest.mark.parametrize("spike, tail, above", [(55, 120.0, True), (70, 100.0, False)])
def test_g1_needs_both_conditions(spike, tail, above):
    # Flat 100, a 5-bar spike of 150, then a flat tail: at s=79 the close is above
    # SMA50 while SMA20 falls, or below SMA50 while SMA20 is flat. Neither is a state.
    closes = np.concatenate([np.full(spike, 100.0), np.full(5, 150.0),
                             np.full(76 - spike, tail)])
    c = pd.Series(closes)
    trend, fast = c.rolling(50).mean(), c.rolling(20).mean()
    assert bool(c[79] > trend[79]) is above and bool(c[79] < trend[79]) is not above
    assert fast[79] <= fast[74] if above else fast[79] >= fast[74]
    assert gd.g1_raw(_spy(closes)).iloc[80] == N


def test_a_label_never_reads_its_own_session():
    spy = _spy(np.linspace(100, 200, 80))
    crashed = spy.copy()
    crashed.iloc[60, crashed.columns.get_loc("Close")] = 1.0
    for raw in (gd.g1_raw, gd.g2_raw, gd.g4_raw):
        a, b = raw(spy), raw(crashed)
        assert a.iloc[:61].equals(b.iloc[:61])
    assert gd.g1_raw(crashed).iloc[61] == D
    assert gd.g2_raw(crashed).iloc[61] == D


def test_g2_drawdown_boundaries_are_inclusive():
    raw = gd.g2_raw(_spy([100.0, 95.0, 90.0, 92.0, 96.0]))
    assert list(raw) == [X, U, U, D, N]


def test_g2_a_nan_close_reads_unknown_at_the_next_session_only():
    raw = gd.g2_raw(_spy([100.0, np.nan, 90.0, 95.0]))
    assert list(raw) == [X, U, X, D]


def test_g1_and_g4_read_unknown_after_a_nan_close():
    closes = np.linspace(100, 200, 230)
    closes[210] = np.nan
    spy = _spy(closes)
    assert gd.g1_raw(spy).iloc[211] == X
    assert gd.g4_raw(spy).iloc[211] == X


def test_g3_needs_the_vix_bar_dated_s():
    spy = _spy(np.linspace(200, 100, 70))
    assert gd.g3_raw(spy, _vix(30.0, spy.index)).iloc[55] == D
    assert gd.g3_raw(spy, _vix(30.0, spy.index)).iloc[54] == X
    assert gd.g3_raw(spy, _vix(25.0, spy.index)).iloc[60] == D
    assert gd.g3_raw(spy, _vix(22.0, spy.index)).iloc[60] == N
    up = _spy(np.linspace(100, 200, 70))
    assert gd.g3_raw(up, _vix(19.9, up.index)).iloc[60] == U
    assert gd.g3_raw(up, _vix(20.0, up.index)).iloc[60] == N
    holey = _vix(30.0, spy.index).drop(spy.index[59])
    got = gd.g3_raw(spy, holey)
    assert (got.iloc[60], got.iloc[61]) == (X, D)
    assert set(gd.g3_raw(spy, None)) == {X}


def test_g3_needs_the_sma_slope_matching_the_vix_side():
    up = _spy(np.linspace(100, 200, 70))
    down = _spy(np.linspace(200, 100, 70))
    assert gd.g3_raw(up, _vix(30.0, up.index)).iloc[60] == N
    assert gd.g3_raw(down, _vix(15.0, down.index)).iloc[60] == N


def test_g3_a_duplicated_vix_date_keeps_the_last_bar():
    spy = _spy(np.linspace(200, 100, 70))
    vix = _vix(30.0, spy.index)
    dup = _vix(10.0, spy.index[[59]])
    got = gd.g3_raw(spy, pd.concat([dup, vix]))
    assert got.iloc[60] == D
    got = gd.g3_raw(spy, pd.concat([vix, dup]))
    assert got.iloc[60] == N


def test_g4_is_the_two_hundred_day_rule():
    rising, falling = gd.g4_raw(_spy(np.linspace(100, 200, 230))), \
        gd.g4_raw(_spy(np.linspace(200, 100, 230)))
    assert set(rising.iloc[:200]) == {X}
    assert (rising.iloc[200], falling.iloc[200]) == (U, D)


@pytest.mark.parametrize("start, end, jump", [(100, 200, 120.0), (200, 100, 180.0)])
def test_g4_needs_both_conditions(start, end, jump):
    # A long trend then a sharp reversal: the close crosses SMA200 while SMA50 has not.
    closes = np.concatenate([np.linspace(start, end, 220), np.full(6, jump)])
    c = pd.Series(closes)
    close, slow, fast = c[224], c.rolling(200).mean()[224], c.rolling(50).mean()[224]
    assert (close < slow < fast) or (fast < slow < close)
    assert gd.g4_raw(_spy(closes)).iloc[225] == N


def test_g1_to_g4_confirm_over_two_sessions_and_unknown_resets():
    idx = pd.bdate_range("2000-01-03", periods=6)
    raw = pd.Series([X, U, U, D, X, U], index=idx, dtype=object)
    for det in ("G1", "G2", "G3", "G4"):
        got = gd.confirmed(det, raw)
        assert list(got) == [X, X, U, U, X, X]
        assert got.index.equals(idx) and got.name == det


def test_raw_labels_name_and_select_sessions():
    spy, vix = _frames(300)
    pick = list(spy.index[250:255])
    for det in ("G1", "G2", "G3", "G4"):
        full = gd.raw_labels(det, spy, vix)
        assert full.name == det and full.index.equals(spy.index)
        got = gd.raw_labels(det, spy, vix, sessions=pick)
        assert list(got.index) == pick
        assert list(got) == list(full.loc[pick])
    assert list(gd.raw_labels("G0", spy, vix, sessions=pick)) == \
        list(gd.g0_keys(spy, vix, sessions=pick))


def test_raw_labels_dispatch_reads_the_module_function_at_call_time(monkeypatch):
    spy, vix = _frames(260)
    leaky = pd.Series(U, index=spy.index, dtype=object)
    monkeypatch.setattr(gd, "g1_raw", lambda frame: leaky)
    assert set(gd.raw_labels("G1", spy, vix)) == {U}


def test_general_states_cover_the_frame_and_selected_sessions():
    spy, vix = _frames(300)
    for det in gd.GENERAL_DETECTORS:
        got = gd.general_states(det, spy, vix)
        assert got.index.equals(spy.index)
        assert set(got) <= {U, D, N, X}
    g0 = gd.general_states("G0", spy, vix)
    assert set(g0.iloc[: br.MIN_BARS]) == {X}
    assert U not in set(g0)
    pick = list(spy.index[250:260])
    assert list(gd.general_states("G4", spy, vix, sessions=pick).index) == pick


def test_general_states_g0_is_the_confirmed_episode_state():
    spy, vix = _frames(300)
    keys = gd.g0_keys(spy, vix)
    got = gd.general_states("G0", spy, vix)
    assert list(got.iloc[br.MIN_BARS:]) == list(gd.confirmed("G0", keys))


def test_unknown_detector_is_refused():
    spy, vix = _frames(260)
    with pytest.raises(ValueError):
        gd.raw_labels("G9", spy, vix)
    with pytest.raises(ValueError):
        gd.confirmed("D0", pd.Series([], dtype=object))
