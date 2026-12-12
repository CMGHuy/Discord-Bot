"""v262 shadow comparator (MARKETDATA_ASYNC=shadow): the scan's sync answers
against the async path's uncached network refetch of the same symbols.

Frame rule: only completed bars (interval ended at or before the earlier of
the two fetch times) are hashed; the bar still in progress is checked for
containment (the later fetch's high >= the earlier's, low <=, volume >=).
Price rule (V262-12b): the same quote time must match exactly in price and
source; a different time must share a source class and differ by at most
PRICE_TOLERANCE, and is uncomparable when the sync path fell back to
yfinance or the two times are over MAX_SKEW_S apart. A side without quote_at
is read on trade_at, and both missing is uncomparable, never a match.

Counts drain into the scan telemetry's async_diffs; offending pairs, tally
rows and cold-sample rows go to a rotating logs/async_shadow.jsonl.
Removed with the sync path by V262-26."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, time as dtime, timezone
from logging.handlers import RotatingFileHandler

import pandas as pd

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata.providers.base import (
    NY, SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_OLD_PRINT, SOURCE_SPOT, SOURCE_SPOT_SCALED, SOURCE_YF)

SHADOW_LOG_PATH = os.path.join(config.LOG_DIR, "async_shadow.jsonl")
COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
ROUND_DP = 6
SHADOW_MAX_BYTES = 20 * 1024 * 1024
SHADOW_BACKUPS = 3
PRICE_TOLERANCE = 0.005
#: Quotes further apart than this saw different markets: not judged (2026-12-12).
MAX_SKEW_S = 5.0
#: The sync path answered with a substitute for Alpaca: not the same request.
_SYNC_FELL_BACK = frozenset({SOURCE_FALLBACK, SOURCE_OLD_PRINT})
COLD_SAMPLE_AT = dtime(15, 0)
TALLY_KEYS = ("frame_pairs_cache", "frame_pairs_fetched", "frame_diffs", "frame_diffs_cache",
              "containment",
              "price_pairs_same", "price_diffs", "divergent", "uncomparable", "denied")
LOGGED_VERDICTS = frozenset({"diff", "containment", "divergent"})

_STEP = {"1d": pd.Timedelta(days=1), "1h": pd.Timedelta(hours=1)}
#: (column, sign): the later fetch's value minus the earlier's, times sign, must not be negative.
_GROWS = (("High", 1), ("Low", -1), ("Volume", 1))

_CLASS = {SOURCE_ALPACA: "alpaca", SOURCE_YF: "yfinance", SOURCE_FALLBACK: "yfinance",
          SOURCE_OLD_PRINT: "yfinance", SOURCE_SPOT: "spot", SOURCE_SPOT_SCALED: "spot"}
_FRAME_KEYS = {"diff": ("frame_diffs",), "containment": ("containment",)}
_PRICE_KEYS = {"same": ("price_pairs_same",), "diff": ("price_pairs_same", "price_diffs"),
               "divergent": ("divergent",), "uncomparable": ("uncomparable",), "match": ()}

_WRITERS: dict[str, RotatingFileHandler] = {}
_WRITERS_LOCK = threading.Lock()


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


@dataclass(frozen=True)
class QuotePoint:
    price: float | None
    source: str | None
    quote_at: datetime | None
    trade_at: datetime | None

    def at(self) -> datetime | None:
        """The time this side is compared on: quote_at, else trade_at."""
        return self.quote_at or self.trade_at


def source_class(label: str | None) -> str | None:
    """alpaca / yfinance / spot; None for cache, stale, none or no label."""
    if label and label.startswith("alpaca"):
        return "alpaca"
    return _CLASS.get(label)


def _same_time(sync: QuotePoint, shadow: QuotePoint) -> tuple[str, str | None]:
    if sync.price != shadow.price:
        return "diff", "price"
    if source_class(sync.source) is not None and sync.source != shadow.source:
        return "diff", "source"
    return "same", None


def _not_comparable(sync: QuotePoint, shadow: QuotePoint) -> str | None:
    """Why two quotes with different times cannot be judged, or None."""
    if source_class(sync.source) is None:
        return "sync_unclassed"
    if sync.source in _SYNC_FELL_BACK:
        return "sync_fell_back"
    if abs((sync.at() - shadow.at()).total_seconds()) > MAX_SKEW_S:
        return "times_apart"
    return None


def _verdict(sync: QuotePoint, shadow: QuotePoint) -> tuple[str, str | None]:
    if shadow.price is None:
        return "uncomparable", "shadow_unpriced"
    if sync.at() is None or shadow.at() is None:
        return "uncomparable", "no_time"
    if sync.at() == shadow.at():
        return _same_time(sync, shadow)
    reason = _not_comparable(sync, shadow)
    if reason:
        return "uncomparable", reason
    if source_class(sync.source) != source_class(shadow.source):
        return "divergent", "source_class"
    if abs(sync.price - shadow.price) > PRICE_TOLERANCE * abs(shadow.price):
        return "divergent", "price"
    return "match", None


def _side(point: QuotePoint) -> dict:
    at = point.at()
    return {"price": point.price, "source": point.source, "at": at.isoformat() if at else None}


def compare_quotes(ticker: str, sync: QuotePoint, shadow: QuotePoint) -> dict | None:
    """One price row, or None when the sync path served no price (nothing to compare)."""
    if sync.price is None:
        return None
    verdict, reason = _verdict(sync, shadow)
    return {"kind": "price", "ticker": ticker, "verdict": verdict, "reason": reason,
            "sync": _side(sync), "shadow": _side(shadow)}


def _keys(row: dict) -> tuple[str, ...]:
    kind, verdict = row.get("kind"), row.get("verdict")
    if kind == "denied":
        return ("denied",)
    if kind == "price":
        return _PRICE_KEYS.get(verdict, ())
    if kind == "frame" and verdict == "pair":
        return (f"frame_pairs_{row.get('bucket')}",)
    if kind != "frame":
        return ()
    if verdict == "diff" and row.get("bucket") == "cache":
        return ("frame_diffs_cache",)
    return _FRAME_KEYS.get(verdict, ())


class ShadowTally:
    """Thread-safe counts: recorded on the md_loop thread, drained by the scan."""

    def __init__(self):
        self._lock = threading.Lock()
        self._counts = dict.fromkeys(TALLY_KEYS, 0)

    def record(self, diff_or_pair: dict) -> None:
        with self._lock:
            for key in _keys(diff_or_pair):
                if key in self._counts:
                    self._counts[key] += 1

    def snapshot_and_clear(self) -> dict:
        with self._lock:
            counts, self._counts = self._counts, dict.fromkeys(TALLY_KEYS, 0)
        return counts


def _writer(path: str) -> RotatingFileHandler:
    with _WRITERS_LOCK:
        handler = _WRITERS.get(path)
        if handler is None:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            handler = RotatingFileHandler(path, maxBytes=SHADOW_MAX_BYTES, backupCount=SHADOW_BACKUPS,
                                          encoding="utf-8", delay=True)
            handler.setFormatter(logging.Formatter("%(message)s"))
            _WRITERS[path] = handler
        return handler


def append_log(rows: list[dict], path: str | None = None) -> None:
    """One JSON line per row, stamped `at` (UTC), rotated 20 MB x 3 (cache_shadow's pattern)."""
    if not rows:
        return
    handler = _writer(path or SHADOW_LOG_PATH)
    at = datetime.now(timezone.utc).isoformat()
    for row in rows:
        line = json.dumps({"at": at, **row}, default=str, sort_keys=True)
        handler.handle(logging.makeLogRecord({"msg": line, "levelno": logging.INFO, "levelname": "INFO"}))


def close_writers() -> None:
    with _WRITERS_LOCK:
        for handler in _WRITERS.values():
            handler.close()
        _WRITERS.clear()


def session_key(now: datetime) -> str:
    """The ET trading date `now` falls on, ISO."""
    return session.now_et(now).date().isoformat()


def cold_sample_due(now: datetime, last_session: str | None) -> bool:
    """True once per NYSE regular session, from COLD_SAMPLE_AT (15:00 ET) to the close."""
    if not session.is_nyse_regular_session(now):
        return False
    return session.now_et(now).time() >= COLD_SAMPLE_AT and session_key(now) != last_session
