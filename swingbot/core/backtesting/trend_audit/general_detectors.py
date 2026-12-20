"""v270 general (SPY daily) trend detectors G0-G4 (spec Part 1 § Detectors).

Each label for session D reads bars <= s, s = the session before D. G0 is
v239's bear_regime.classify windowed exactly as v244's study windows it
(scripts/research/regime_base_rates.py:_label_at) and confirmed with
regime_episodes' 2-session rule. G1-G4 are vectorised: indicators on the
whole frame, then shift(1) so the value at D is the value at s. Never imports
a truth module."""
from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import peaks, states
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep

WINDOW_BARS = br.MIN_BARS + 40
SLOPE_LAG = 5
G1_TREND, G1_FAST = 50, 20
G2_DOWN, G2_UP = 0.10, 0.05
G3_SMA, G3_VIX_DOWN, G3_VIX_UP = 50, 25.0, 20.0
G4_FAST, G4_SLOW = 50, 200
GENERAL_DETECTORS = ("G0", "G1", "G2", "G3", "G4")
GATED_GENERAL = ("G1", "G3", "G4")
HAS_UP = {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}
_G0_STATE = {ep.BEAR_KEY: states.DOWN, ep.CORRECTION_KEY: states.DOWN,
             ep.CORRECTION_STRESS_KEY: states.DOWN, ep.NORMAL_KEY: states.NEUTRAL,
             ep.UNKNOWN_KEY: states.UNKNOWN}


def _g0_day(spy: pd.DataFrame, vix: pd.DataFrame | None, i: int) -> br.RegimeDay:
    """D = spy.index[i], labelled from the WINDOW_BARS bars ending at s = index[i - 1]
    (restates v244's ``_label_at``; ``swingbot/`` never imports ``scripts/``)."""
    lo = max(0, i - WINDOW_BARS)
    first, s = spy.index[lo], spy.index[i - 1]
    return br.classify(spy.iloc[lo:i], None if vix is None else vix.loc[first:s],
                       last_session=s.date(), session_date=spy.index[i].date(),
                       spy_provider="yfinance", vix_provider="yfinance")


def _positions(index: pd.DatetimeIndex, sessions: Sequence[pd.Timestamp]) -> np.ndarray:
    wanted = pd.DatetimeIndex(sessions)
    pos = index.get_indexer(wanted)
    if (pos < 0).any():
        missing = list(wanted[pos < 0])
        raise KeyError(f"not a session of the frame: {missing}")
    return pos


def g0_keys(spy: pd.DataFrame, vix: pd.DataFrame | None, *,
            sessions: Sequence[pd.Timestamp] | None = None) -> pd.Series:
    """Episode key per D; default D = ``spy.index[br.MIN_BARS:]`` (v244's range)."""
    pos = np.arange(br.MIN_BARS, len(spy)) if sessions is None else _positions(spy.index, sessions)
    keys = []
    for i in pos:
        if i == 0:
            keys.append(ep.UNKNOWN_KEY)
            continue
        day = _g0_day(spy, vix, int(i))
        keys.append(ep.episode_key(day.state, day.stress))
    return pd.Series(keys, index=spy.index[pos], dtype=object, name="G0")


def g0_state(key: str) -> str:
    """BEAR / CORRECTION / CORRECTION_STRESS -> DOWN, NORMAL -> NEUTRAL, UNKNOWN -> UNKNOWN."""
    return _G0_STATE[key]


def g0_states(keys: pd.Series) -> pd.Series:
    return keys.map(g0_state).astype(object)


def g0_episodes(keys: pd.Series) -> list[ep.Episode]:
    return ep.confirmed_episodes([(ts.date(), k) for ts, k in keys.items()])


def _at_s(series: pd.Series) -> pd.Series:
    """The value at D is the value at s, the session before."""
    return series.astype("float64").shift(1)


def _three_state(up: pd.Series, down: pd.Series, known: pd.Series) -> pd.Series:
    out = np.select([~known.to_numpy(), up.to_numpy(), down.to_numpy()],
                    [states.UNKNOWN, states.UP, states.DOWN], default=states.NEUTRAL)
    return pd.Series(out, index=up.index, dtype=object)


def _close(spy: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(spy["Close"], errors="coerce")


def g1_raw(spy: pd.DataFrame) -> pd.Series:
    """UP: C > SMA50 and SMA20 rising over SLOPE_LAG; DOWN mirrored; read at s."""
    c = _close(spy)
    fast = c.rolling(G1_FAST).mean()
    trend, lag = c.rolling(G1_TREND).mean(), fast.shift(SLOPE_LAG)
    c, trend, fast, lag = (_at_s(x) for x in (c, trend, fast, lag))
    known = c.notna() & trend.notna() & fast.notna() & lag.notna()
    return _three_state((c > trend) & (fast > lag), (c < trend) & (fast < lag), known)


def g2_raw(spy: pd.DataFrame) -> pd.Series:
    """Drawdown from the causal running peak, read at s; a NaN close reads UNKNOWN."""
    c = _close(spy)
    ratio = _at_s(c / peaks.running_peak(c.dropna()))
    return _three_state(ratio >= 1 - G2_UP, ratio <= 1 - G2_DOWN, ratio.notna())


def _vix_at(spy: pd.DataFrame, vix: pd.DataFrame | None) -> pd.Series:
    """^VIX close on the exact SPY date (never forward-filled), NaN where absent."""
    if vix is None:
        return pd.Series(np.nan, index=spy.index, dtype="float64")
    close = pd.to_numeric(vix["Close"], errors="coerce").astype("float64")
    close = close[~close.index.duplicated(keep="last")]
    return close.reindex(spy.index)


def g3_raw(spy: pd.DataFrame, vix: pd.DataFrame | None) -> pd.Series:
    """DOWN: VIX >= 25 and SMA50 falling; UP: VIX < 20 and SMA50 rising; read at s."""
    sma = _close(spy).rolling(G3_SMA).mean()
    sma, lag, v = (_at_s(x) for x in (sma, sma.shift(SLOPE_LAG), _vix_at(spy, vix)))
    known = sma.notna() & lag.notna() & v.notna()
    return _three_state((v < G3_VIX_UP) & (sma > lag), (v >= G3_VIX_DOWN) & (sma < lag), known)


def g4_raw(spy: pd.DataFrame) -> pd.Series:
    """UP: C > SMA200 and SMA50 > SMA200; DOWN mirrored; read at s."""
    c = _close(spy)
    fast, slow = c.rolling(G4_FAST).mean(), c.rolling(G4_SLOW).mean()
    c, fast, slow = (_at_s(x) for x in (c, fast, slow))
    known = c.notna() & fast.notna() & slow.notna()
    return _three_state((c > slow) & (fast > slow), (c < slow) & (fast < slow), known)


# The lambdas read module globals at call time, so a test can patch a raw rule in.
_RAW: dict[str, Callable[[pd.DataFrame, pd.DataFrame | None], pd.Series]] = {
    "G1": lambda spy, vix: g1_raw(spy), "G2": lambda spy, vix: g2_raw(spy),
    "G3": lambda spy, vix: g3_raw(spy, vix), "G4": lambda spy, vix: g4_raw(spy)}


def _check(detector: str) -> None:
    if detector not in GENERAL_DETECTORS:
        raise ValueError(f"unknown general detector {detector!r}; one of {GENERAL_DETECTORS}")


def raw_labels(detector: str, spy: pd.DataFrame, vix: pd.DataFrame | None, *,
               sessions: Sequence[pd.Timestamp] | None = None) -> pd.Series:
    """G0: episode keys; G1-G4: raw states, selected to ``sessions`` when given."""
    _check(detector)
    if detector == "G0":
        return g0_keys(spy, vix, sessions=sessions)
    raw = _RAW[detector](spy, vix).rename(detector)
    return raw if sessions is None else raw.loc[pd.DatetimeIndex(sessions)]


def confirmed(detector: str, raw: pd.Series) -> pd.Series:
    """Confirmed states on ``raw``'s index (G0 confirms the episode key first)."""
    _check(detector)
    if detector == "G0":
        keys = states.confirm(list(raw), bars=ep.CONFIRM_SESSIONS, start=states.UNKNOWN,
                              unknown_resets=False)
        out = g0_states(pd.Series(keys, index=raw.index, dtype=object))
    else:
        out = pd.Series(states.confirm(list(raw)), index=raw.index, dtype=object)
    return out.rename(detector)


def general_states(detector: str, spy: pd.DataFrame, vix: pd.DataFrame | None, *,
                   sessions: Sequence[pd.Timestamp] | None = None) -> pd.Series:
    """Confirmed states on ``spy.index`` (or ``sessions``), UNKNOWN where unlabelled."""
    got = confirmed(detector, raw_labels(detector, spy, vix, sessions=sessions))
    target = spy.index if sessions is None else pd.DatetimeIndex(sessions)
    return got.reindex(target, fill_value=states.UNKNOWN)
