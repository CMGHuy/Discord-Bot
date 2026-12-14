"""v270 V270-9: noise after a cut never moves a label at or before it."""
from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import lookahead as la
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import history
from tests.regime.test_regime_base_rates import _frames
from tests.trend_audit.test_intraday_d0 import intraday_fixture

U, D = states.UP, states.DOWN
PKG = Path(gd.__file__).parent
# D0 rebuilds v259's bar table per context day (~0.15 s a call, every bar a cut).
INTRADAY = [pytest.param(d, marks=pytest.mark.slow) if d == "D0" else d
            for d in idet.INTRADAY_DETECTORS]


def test_constants():
    assert (la.NOISE_SEED, la.NOISE_SIGMA) == (42, 0.05)
    assert la.CONTEXT_SESSIONS == it.HISTORY_SESSIONS + 1


def test_noise_keeps_the_past_and_other_columns_and_is_seeded():
    _, _, bars = intraday_fixture()
    cut = bars.index[100]
    after = la.noise_after(bars, cut, inclusive=False)
    pd.testing.assert_frame_equal(after.iloc[:101], bars.iloc[:101])
    assert (after["Close"].iloc[101:] != bars["Close"].iloc[101:]).all()
    assert (after["Volume"].iloc[101:] != bars["Volume"].iloc[101:]).all()
    assert after["Volume"].iloc[:101].equals(bars["Volume"].iloc[:101])
    assert after[["session", "bar_no"]].equals(bars[["session", "bar_no"]])
    assert (after["High"] >= after[["Open", "Close"]].max(axis=1)).all()
    assert (after["Low"] <= after[["Open", "Close"]].min(axis=1)).all()
    inclusive = la.noise_after(bars, cut, inclusive=True)
    assert inclusive["Close"].iloc[100] != bars["Close"].iloc[100]
    assert inclusive.equals(la.noise_after(bars, cut, inclusive=True))
    assert not inclusive.equals(la.noise_after(bars, cut, inclusive=True, seed=7))
    assert la.noise_after(bars, bars.index[-1], inclusive=False).equals(bars)


def test_general_cuts():
    spy, _ = _frames(320)
    cuts = la.general_cuts(spy.index, n=6)
    assert cuts == sorted(set(cuts)) and len(cuts) == 6
    assert all(spy.index.get_loc(c) >= gd.WINDOW_BARS for c in cuts)
    assert cuts == la.general_cuts(spy.index, n=6)
    with pytest.raises(ValueError, match="need 6"):
        la.general_cuts(spy.index[:265], n=6)


def _grid(s):
    return [pd.Timestamp(s.open + k * it.INTERVAL)
            for k in range((s.close - s.open) // it.INTERVAL)]


def test_intraday_cuts_are_every_bar_start_of_n_sessions():
    # Partner-approved 2026-12-13: every scheduled bar start of a chosen session
    # is a cut, gap bars and the half day included.
    _, sessions, _ = intraday_fixture()
    cuts = la.intraday_cuts(sessions, n=4)
    assert cuts == sorted(set(cuts))
    assert cuts == [c for s in sessions[it.HISTORY_SESSIONS:] for c in _grid(s)]
    assert sorted(len(_grid(s)) for s in sessions[it.HISTORY_SESSIONS:]) == [14, 26, 26, 26]
    two = la.intraday_cuts(sessions, n=2)
    assert len({c.date() for c in two}) == 2 and two == la.intraday_cuts(sessions, n=2)
    assert set(two) <= set(cuts)
    with pytest.raises(ValueError, match="need 5"):
        la.intraday_cuts(sessions, n=5)


@pytest.mark.parametrize("detector", gd.GENERAL_DETECTORS)
def test_no_general_detector_reads_past_the_cut(detector):
    spy, vix = _frames(320)
    assert la.general_failures(detector, spy, vix, la.general_cuts(spy.index, n=4)) == []


@pytest.mark.parametrize("detector", INTRADAY)
def test_no_intraday_detector_reads_past_the_cut(detector):
    _, sessions, bars = intraday_fixture()
    cuts = la.intraday_cuts(sessions, n=4)
    assert la.intraday_failures(detector, bars, sessions, cuts) == []


def test_a_general_detector_reading_the_next_close_is_caught(monkeypatch):
    spy, vix = _frames(320)
    spy = spy.assign(Close=np.linspace(100, 200, 320))
    monkeypatch.setattr(gd, "g1_raw", lambda frame: pd.Series(
        np.where(frame["Close"].shift(-1) > frame["Close"], U, D), index=frame.index, dtype=object))
    out = la.general_failures("G1", spy, vix, la.general_cuts(spy.index, n=4))
    assert out and out[0].startswith("G1 cut ")


def test_an_intraday_detector_reading_its_own_bar_is_caught(monkeypatch):
    raw = history(14, date(2026, 11, 24), lambda s, b: 100.0 + 0.5 * (s * 26 + b))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    bars = tas.session_bars(raw, sessions)
    monkeypatch.setitem(idet._STATES, "D2", lambda b, s: pd.Series(
        np.where(b["Close"] >= b["Close"].cummax(), U, D), index=b.index, dtype=object))
    out = la.intraday_failures("D2", bars, sessions, la.intraday_cuts(sessions, n=4))
    assert out and out[0].startswith("D2 cut ")


def test_a_general_detector_reading_its_own_close_is_caught_at_the_cut(monkeypatch):
    # Kills an exclusive general noise: only the cut bar's own close can move this label.
    spy, vix = _frames(320)
    spy = spy.assign(Close=np.linspace(100, 200, 320))
    monkeypatch.setattr(gd, "g1_raw", lambda frame: pd.Series(
        np.where(frame["Close"] > frame["Close"].shift(1), U, D), index=frame.index, dtype=object))
    cuts = la.general_cuts(spy.index, n=4)
    out = la.general_failures("G1", spy, vix, cuts)
    assert any(f"raw label at {cuts[0]:%Y-%m-%d} changed" in line for line in out)


def test_general_failures_without_vix():
    spy, _ = _frames(320)
    assert la.general_failures("G1", spy, None, la.general_cuts(spy.index, n=2)) == []


def test_noise_with_no_kept_rows_centres_on_100_and_skips_absent_columns():
    frame = pd.DataFrame({"Close": np.full(50, 1000.0)},
                         index=pd.bdate_range("2024-01-01", periods=50))
    out = la.noise_after(frame, frame.index[0], inclusive=True)
    assert list(out.columns) == ["Close"]
    assert out["Close"].between(100 * np.exp(-0.3), 100 * np.exp(0.3)).all()


def _state_after_bar(after, session, *, first=states.NEUTRAL):
    """The off-by-one leak: the confirmed state after bar t, not before it."""
    return after


@pytest.mark.parametrize("seed", [42, 7, 2026])
@pytest.mark.parametrize("detector", INTRADAY)
def test_an_intraday_state_after_its_own_bar_is_caught(monkeypatch, detector, seed):
    _, sessions, bars = intraday_fixture()
    monkeypatch.setattr(states, "state_before", _state_after_bar)
    cuts = la.intraday_cuts(sessions, n=4, seed=seed)
    out = la.intraday_failures(detector, bars, sessions, cuts, seed=seed)
    assert out and out[0].startswith(f"{detector} cut ")


def test_a_general_detector_reading_vix_on_the_day_is_caught(monkeypatch):
    # Kills an unperturbed VIX: this leak reads nothing but VIX at D.
    spy, vix = _frames(320)
    monkeypatch.setattr(gd, "g3_raw", lambda s, v: pd.Series(
        np.where(v["Close"].reindex(s.index) >= 20.0, D, U), index=s.index, dtype=object))
    out = la.general_failures("G3", spy, vix, la.general_cuts(spy.index, n=4))
    assert out and out[0].startswith("G3 cut ")


def test_an_intraday_cut_on_no_session_names_the_cut():
    _, sessions, bars = intraday_fixture()
    cut = pd.Timestamp("2030-01-02 10:00")
    with pytest.raises(ValueError, match="2030-01-02 10:00"):
        la.intraday_failures("D1", bars, sessions, [cut])


@pytest.mark.parametrize("module", ["general_detectors.py", "intraday_detectors.py"])
def test_detectors_import_no_truth_and_no_script(module):
    tree = ast.parse((PKG / module).read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [f"{n.module}.{a.name}" for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) for a in n.names]
    banned = ("general_truth", "zigzag", "intraday_truth", "scripts")
    assert not [n for n in names if any(b in n for b in banned)]
