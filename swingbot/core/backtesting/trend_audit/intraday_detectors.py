"""v270 intraday (SPY 15-minute) trend detectors (spec Part 2 § Detectors).

Input `bars` is sessions.session_bars output: naive America/New_York bar-start
index, sorted, OHLCV + `session` (date). A state at bar t is the state known at
t's start (bars closed by t, never bar t). D0 reproduces v259's
intraday_trend.classify vectorised; d0_parity proves it on 2018+ sessions.
Never imports a truth module."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.sessions import AuditSession
from swingbot.core.market import intraday_trend as it

PARITY_FROM = date(2018, 1, 1)
PARITY_MARGIN = timedelta(days=40)
_STALE = timedelta(minutes=it.STALE_MINUTES)


def session_vwap(bars: pd.DataFrame) -> pd.Series:
    """Cumulative typical-price VWAP per session; NaN while its volume is 0."""
    key = bars["session"].to_numpy()
    typical = (bars["High"] + bars["Low"] + bars["Close"]) / 3.0
    cum_pv = (typical * bars["Volume"]).groupby(key).cumsum()
    cum_v = bars["Volume"].groupby(key).cumsum()
    return (cum_pv / cum_v.where(cum_v > 0)).astype("float64")


def _d0_raw(bars: pd.DataFrame) -> pd.Series:
    """v259 raw per bar, EMAs over the 10 present sessions ending at its own."""
    frames = {day: g[list(it.OHLCV)] for day, g in bars.groupby("session", sort=False)}
    days, parts = list(frames), []
    for k, day in enumerate(days):
        lo = max(0, k - it.HISTORY_SESSIONS + 1)
        table = it.bar_table(pd.concat([frames[d] for d in days[lo:k + 1]]))
        parts.append(table.loc[frames[day].index, "raw"])
    return pd.concat(parts).reindex(bars.index).astype(object)


def _states_from_raw(raw: pd.Series, bars: pd.DataFrame) -> pd.Series:
    """Confirmed state known at each bar's start, NEUTRAL at a session open."""
    after = states.confirm_by_session(raw, bars["session"])
    return states.state_before(after, bars["session"], first=states.NEUTRAL)


def _in_session_position(bars: pd.DataFrame) -> pd.Series:
    return bars.groupby("session", sort=False).cumcount()


def _short_history(bars: pd.DataFrame) -> np.ndarray:
    """classify's closed-bar count in its 10-session window is under 63."""
    counts = bars.groupby("session", sort=False).size()
    ten = counts.rolling(it.HISTORY_SESSIONS, min_periods=1).sum().shift(1, fill_value=0)
    nine = counts.rolling(it.HISTORY_SESSIONS - 1, min_periods=1).sum().shift(1, fill_value=0)
    pos = _in_session_position(bars)
    available = np.where(pos == 0, bars["session"].map(ten),
                         bars["session"].map(nine) + pos)
    return available < it.MIN_HISTORY_BARS


def _opens(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series:
    opens = bars["session"].map({s.day: s.open for s in sessions})
    missing = opens.isna()
    if missing.any():
        day = bars["session"][missing].iloc[0]
        raise ValueError(f"bars hold a session missing from sessions: {day}")
    return pd.to_datetime(opens)


def _stale(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> np.ndarray:
    starts = pd.Series(bars.index, index=bars.index)
    prev_close = starts.groupby(bars["session"].to_numpy()).shift(1) + it.INTERVAL
    first = prev_close.isna()
    late_open = starts >= _opens(bars, sessions) + it.OPENING_BARS * it.INTERVAL
    gap = (starts - prev_close) > _STALE
    return np.asarray((first & late_open) | (~first & gap))


def d0_states(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series:
    """v259 classify's state at each bar's start, vectorised (name "D0")."""
    if bars.empty:
        return pd.Series([], index=bars.index, dtype=object, name="D0")
    before = _states_from_raw(_d0_raw(bars), bars)
    unknown = _stale(bars, sessions) | _short_history(bars)
    return pd.Series(np.where(unknown, states.UNKNOWN, before),
                     index=bars.index, dtype=object, name="D0")


def d0_parity(bars_rth: pd.DataFrame, bars: pd.DataFrame,
              sessions: Sequence[AuditSession],
              sample: Sequence[AuditSession]) -> list[str]:
    """One line per bar of the sample days where D0 differs from classify."""
    early = [s.day.isoformat() for s in sample if s.day < PARITY_FROM]
    if early:
        raise ValueError(
            f"classify needs session_hours, valid from 2018 only; sample holds {early}")
    got = d0_states(bars, sessions)
    return [line for s in sample for line in _parity_day(bars_rth, bars, got, s)]


def _parity_day(bars_rth: pd.DataFrame, bars: pd.DataFrame, got: pd.Series,
                s: AuditSession) -> list[str]:
    hours = it.session_hours(s.day)
    window = bars_rth.loc[pd.Timestamp(s.day - PARITY_MARGIN):pd.Timestamp(s.close)]
    out = []
    for t in bars.index[bars["session"] == s.day]:
        want = it.classify(window, now_et=t.to_pydatetime(), session=hours).state
        if got[t] != want:
            out.append(f"{t:%Y-%m-%d %H:%M}: d0 {got[t]} != classify {want}")
    return out
