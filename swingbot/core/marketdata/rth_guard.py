"""v266 RTH guard: rebuild a day's bar from 30-minute bins and compare it with
the provider's daily bar, so a daily bar carrying overnight or evening prints
never reaches the alpaca-all cache.

The guard asks attribution, not reconstruction (spec section 3): SIP daily
bars cannot be rebuilt exactly from bins (official open and close, volume the
bins exclude), so a field is held only when prints from outside its baseline
window explain its discrepancy (attribute_bar, ATTRIBUTION_SPANS); any other
discrepancy is unexplained: logged and counted, never held.

The rth rebuild keeps the bin stamped at the official close (16:00, 13:00 on
an early close): its Open is the closing-cross print, where ETFs often set
their extreme. base.to_yf_hourly drops that bin (between_time 09:30-15:59),
so it is never used here. The windows also serve measurement
(scripts/ops/rth_guard_check.py) and name how a provider bucketed its prints.

This module imports only pandas, the stdlib and session names that exist on
the image deployed before v266, so the check script runs before the deploy.
The fetch and the screen live below the rules (V266-8)."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

import pandas as pd

from swingbot.core.market.session import (
    NYSE_HOLIDAYS, RTH_OPEN, TAPE_CLOSE, TAPE_OPEN, US_MARKET_TZ, session_close)

TICK = 0.01
PRICE_TOL_PCT = 0.0005
VOLUME_TOL_PCT = 0.02
WINDOWS = ("rth", "extended", "calendar", "trade_date")
FIELDS = ("Open", "High", "Low", "Close", "Volume")

_MIDNIGHT = dt.time(0, 0)
#: window -> (start day offset, start time, end day offset, end time), New York
#: wall clock relative to ``day``; start inclusive, end exclusive.
_SPANS = {
    "extended": (0, TAPE_OPEN, 0, TAPE_CLOSE),
    "calendar": (0, _MIDNIGHT, 1, _MIDNIGHT),
    "trade_date": (-1, TAPE_CLOSE, 0, TAPE_CLOSE),
}
#: Wall-clock shift that puts every bin of a window on its day's date when
#: grouping (trade_date: 20:00 the evening before belongs to the next day).
_GROUP_SHIFT = {"trade_date": pd.Timedelta(hours=4)}


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _check_window(window: str) -> None:
    if window not in WINDOWS:
        raise ValueError(f"unknown rth_guard window {window!r}; expected one of {WINDOWS}")


def price_tolerance(price: float) -> float:
    """One tick or 0.05 % of the price, whichever is larger."""
    return max(TICK, PRICE_TOL_PCT * abs(float(price)))


def _wall(bins: pd.DataFrame) -> pd.DatetimeIndex:
    """The bins' stamps as naive New York wall-clock times (DST-safe)."""
    idx = pd.DatetimeIndex(bins.index)
    return idx.tz_convert(US_MARKET_TZ).tz_localize(None) if idx.tz is not None else idx


def _at(day: dt.date, offset: int, t: dt.time) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime.combine(day + dt.timedelta(days=offset), t))


def _ohlcv(frame: pd.DataFrame) -> dict[str, float] | None:
    if frame.empty:
        return None
    return {"Open": float(frame["Open"].iloc[0]), "High": float(frame["High"].max()),
            "Low": float(frame["Low"].min()), "Close": float(frame["Close"].iloc[-1]),
            "Volume": float(frame["Volume"].sum())}


def _rebuild_rth(frame: pd.DataFrame, wall: pd.DatetimeIndex, day: dt.date) -> dict[str, float] | None:
    close_at = _at(day, 0, session_close(day))
    body = frame.loc[(wall >= _at(day, 0, RTH_OPEN)) & (wall < close_at)]
    if body.empty:
        return None
    cross = frame.loc[wall == close_at]
    close = float(cross["Open"].iloc[0]) if not cross.empty else float(body["Close"].iloc[-1])
    return {"Open": float(body["Open"].iloc[0]),
            "High": max(float(body["High"].max()), close),
            "Low": min(float(body["Low"].min()), close),
            "Close": close,
            "Volume": float(body["Volume"].sum()) + float(cross["Volume"].sum())}


def rebuild_bar(bins: pd.DataFrame, day: dt.date, *, window: str = "rth") -> dict[str, float] | None:
    """``day``'s bar rebuilt from 30-minute ``bins`` in ``window``; None when the
    window holds no bin (rth: no bin from 09:30 to the close)."""
    _check_window(window)
    if bins is None or bins.empty:
        return None
    frame = bins.sort_index()
    wall = _wall(frame)
    if window == "rth":
        return _rebuild_rth(frame, wall, day)
    d0, t0, d1, t1 = _SPANS[window]
    return _ohlcv(frame.loc[(wall >= _at(day, d0, t0)) & (wall < _at(day, d1, t1))])


def _off(field: str, provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> bool:
    want, got = float(rebuilt[field]), float(provider[field])
    tol = VOLUME_TOL_PCT * abs(want) if field == "Volume" else price_tolerance(want)
    return not abs(got - want) <= tol          # NaN on either side fails


def compare_bar(provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> tuple[str, ...]:
    """Exact compare: the fields of ``provider`` outside tolerance of ``rebuilt``,
    in FIELDS order. Measurement only (bucketing, the check script's per-field
    windows); the guard attributes instead (attribute_bar, below)."""
    return tuple(field for field in FIELDS if _off(field, provider, rebuilt))


def _frame(rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows.values()), index=pd.DatetimeIndex(list(rows), name="Date"),
                        columns=list(FIELDS), dtype="float64").sort_index()


def rebuild_frame(bins: pd.DataFrame, *, window: str = "rth") -> pd.DataFrame:
    """One rebuilt row per trading day the bins reach, naive Date index."""
    _check_window(window)
    if bins is None or bins.empty:
        return _frame({})
    frame = bins.sort_index()
    keys = (_wall(frame) + _GROUP_SHIFT.get(window, pd.Timedelta(0))).normalize()
    rows = {}
    for key, group in frame.groupby(keys):
        day = key.date()
        bar = rebuild_bar(group, day, window=window) if _is_trading_day(day) else None
        if bar is not None:
            rows[pd.Timestamp(day)] = bar
    return _frame(rows)


def bucketing(provider: Mapping[str, float], bins: pd.DataFrame, day: dt.date) -> str:
    """The first window (WINDOWS order) whose rebuild explains ``provider``
    exactly (compare_bar), else "unexplained"."""
    for window in WINDOWS:
        rebuilt = rebuild_bar(bins, day, window=window)
        if rebuilt is not None and not compare_bar(provider, rebuilt):
            return window
    return "unexplained"
