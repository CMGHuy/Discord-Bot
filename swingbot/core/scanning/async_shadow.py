"""v262 shadow comparator (MARKETDATA_ASYNC=shadow): the scan's sync answers
against the async path's uncached network refetch of the same symbols.

Frame rule: only completed bars (interval ended at or before the earlier of
the two fetch times) are hashed; the bar still in progress is checked for
containment (the later fetch's high >= the earlier's, low <=, volume >=).
Price rule (V262-12b): the same quote time must match exactly in price and
source; a different time must share a source class and differ by at most
PRICE_TOLERANCE; a side without quote_at is read on trade_at, and both
missing is uncomparable, never a match.

Counts drain into the scan telemetry's async_diffs; offending pairs, tally
rows and cold-sample rows go to a rotating logs/async_shadow.jsonl.
Removed with the sync path by V262-26."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime

import pandas as pd

from swingbot import config
from swingbot.core.marketdata.providers.base import NY

SHADOW_LOG_PATH = os.path.join(config.LOG_DIR, "async_shadow.jsonl")
COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
ROUND_DP = 6

_STEP = {"1d": pd.Timedelta(days=1), "1h": pd.Timedelta(hours=1)}
#: (column, sign): the later fetch's value minus the earlier's, times sign, must not be negative.
_GROWS = (("High", 1), ("Low", -1), ("Volume", 1))


def _naive_ny(index) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index)
    return idx.tz_convert(NY).tz_localize(None) if idx.tz is not None else idx


def _normalised(df) -> pd.DataFrame:
    """OHLCV as float64 rounded to ROUND_DP, on a naive New York index, sorted."""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([]), dtype="float64")
    out = df.reindex(columns=COLUMNS).astype("float64").round(ROUND_DP)
    out.index = _naive_ny(df.index)
    return out.sort_index()


def completed_bars(df, cutoff: datetime, interval: str) -> pd.DataFrame:
    """The bars whose interval ended at or before `cutoff` (aware). A naive
    index is New York wall time; a daily bar ends at the next midnight ET."""
    out = _normalised(df)
    if out.empty:
        return out
    starts = out.index.tz_localize(NY, ambiguous="NaT", nonexistent="shift_forward")
    return out[(starts + _STEP[interval]) <= cutoff]


def frame_hash(df) -> str:
    """sha256 over the OHLCV rows and their dates (values rounded to ROUND_DP)."""
    rows = pd.util.hash_pandas_object(_normalised(df), index=True).to_numpy()
    return hashlib.sha256(rows.tobytes()).hexdigest()


def _overlap(a: pd.DataFrame, b: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Both frames from the later of their first bars: extra history on one side is not a diff."""
    if a.empty or b.empty:
        return a.iloc[:0], b.iloc[:0]
    start = max(a.index[0], b.index[0])
    return a[a.index >= start], b[b.index >= start]


def _same_value(x, y) -> bool:
    return bool((pd.isna(x) and pd.isna(y)) or x == y)


def _first_diff(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    joined = a.join(b, how="outer", lsuffix="_sync", rsuffix="_async")
    found = {"first_diff_at": None, "columns": [], "bars_sync": len(a), "bars_async": len(b)}
    for at, row in joined.iterrows():
        cols = [c for c in COLUMNS if not _same_value(row[f"{c}_sync"], row[f"{c}_async"])]
        if cols:
            return {**found, "first_diff_at": at.isoformat(), "columns": cols}
    return found


def _shrank(before, after, sign: int) -> bool:
    if pd.isna(before) or pd.isna(after):
        return False
    return (after - before) * sign < 0


def _containment(a, b, cutoff, interval, async_later: bool) -> dict | None:
    """The newest bar in progress on both sides, checked earlier -> later."""
    live_a = a[~a.index.isin(completed_bars(a, cutoff, interval).index)]
    live_b = b[~b.index.isin(completed_bars(b, cutoff, interval).index)]
    common = live_a.index.intersection(live_b.index)
    if common.empty:
        return None
    bar = common[-1]
    earlier, later = (live_a.loc[bar], live_b.loc[bar]) if async_later else (live_b.loc[bar], live_a.loc[bar])
    fields = [col for col, sign in _GROWS if _shrank(earlier[col], later[col], sign)]
    return {"bar": bar.isoformat(), "fields": fields} if fields else None


def compare_frames(ticker, sync_df, async_df, *, sync_at, async_at, interval, sync_source) -> list[dict]:
    """[pair row, then a diff and/or containment row]; [] when either side is empty.
    sync_source None or "cache" (served off the cache or the delta splice) is
    the cache bucket, any provider tag the fetched bucket."""
    a, b = _overlap(_normalised(sync_df), _normalised(async_df))
    if a.empty or b.empty:
        return []
    base = {"kind": "frame", "ticker": ticker, "interval": interval,
            "bucket": "cache" if sync_source in (None, "cache") else "fetched",
            "sync_source": sync_source or "cache"}
    cutoff = min(sync_at, async_at)
    rows = [{**base, "verdict": "pair"}]
    done_a, done_b = completed_bars(a, cutoff, interval), completed_bars(b, cutoff, interval)
    if frame_hash(done_a) != frame_hash(done_b):
        rows.append({**base, "verdict": "diff", **_first_diff(done_a, done_b)})
    broken = _containment(a, b, cutoff, interval, async_at >= sync_at)
    if broken:
        rows.append({**base, "verdict": "containment", **broken})
    return rows
