"""One UTC parse for the root ``market_data/`` intraday cache.

The root intraday cache stores UTC (``+00:00``) rows and reads naive stamps as
UTC; daily, weekly and monthly frames stay naive and are never converted (the
separate v162 history store under ``data/market_data/`` keeps naive New York
and does not use this module).
"""
from __future__ import annotations

import pandas as pd

COARSE_INTERVALS = frozenset({"daily", "weekly", "monthly", "1d", "1wk", "1mo"})


def to_utc_index(index) -> pd.DatetimeIndex:
    """Tz-aware UTC index from any offsets, strings or naive stamps (naive = UTC)."""
    return pd.DatetimeIndex(pd.to_datetime(index, utc=True), name=getattr(index, "name", None))


def to_naive_utc(index) -> pd.DatetimeIndex:
    """UTC wall-clock index with the zone dropped."""
    return to_utc_index(index).tz_localize(None)


def is_intraday(interval: str) -> bool:
    """True for any interval that is not daily, weekly or monthly."""
    return str(interval).strip().lower() not in COARSE_INTERVALS


def utc_for_write(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Copy of an intraday frame re-indexed to UTC; coarse or empty frames pass through."""
    if df is None or df.empty or not is_intraday(interval):
        return df
    out = df.copy()
    out.index = to_utc_index(df.index)
    return out
