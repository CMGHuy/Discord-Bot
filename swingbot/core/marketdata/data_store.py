"""
Local historical data cache.

Downloads OHLCV data at any supported interval and saves it to disk under
market_data/{timeframe}/{TICKER}.csv -- grouped by candle timeframe
("monthly", "weekly", "daily", "hourly", "15min", ...) so a training run can
point at one folder and get every symbol at that granularity, rather than
walking 500+ per-ticker directories.

Callers may pass EITHER the semantic folder name ("hourly") or the yfinance
interval code ("1h"/"60m") anywhere an `interval` is accepted -- both resolve
to the same folder, so existing call sites did not have to change.

IMPORTANT -- Yahoo Finance's real intraday depth limits (not a choice we're
making, this is what their API actually allows):
  - 1m               : only the trailing ~30 days, max 7 days per request
  - 2m/5m/15m/30m/90m : only the trailing ~60 days
  - 60m/1h            : only the trailing ~730 days (~2 years)
  - 1d and coarser     : full history

There is no way to get "1-minute candles for the whole history" of a stock
from Yahoo Finance -- that data isn't available for free anywhere at that
granularity going back years. `download_and_cache('1m')` pulls the maximum
Yahoo actually has (~30 days) and says so plainly in the result.
"""
import contextlib
import logging
import os
import time
import threading
from collections import OrderedDict
from uuid import uuid4
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

from swingbot import config
from swingbot.core.infra.jsonio import _replace_with_retry
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import spot_metals, yf_safe
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.ticker_utils import candidate_symbols
from swingbot.core.marketdata.adjustments import merge_adjusted
from swingbot.core.marketdata.tz_index import is_intraday, to_naive_utc, to_utc_index, utc_for_write

log = logging.getLogger(__name__)

DATA_DIR = "market_data"
#: v171 D4: the alpaca-all daily cache (one basis per file); only
#: daily_delta.write_daily writes it.
ALPACA_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca")
#: v266: the alpaca-rth daily cache (RTH_BAR_SOURCE=rebuild), in its own folder
#: so switching back to "provider" finds the alpaca-all files untouched; only
#: daily_delta.write_daily writes it.
ALPACA_RTH_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca_rth")

# Semantic timeframe -> the yfinance interval code and Yahoo's real depth.
# folder    = subdirectory under market_data/ (what training runs point at)
# interval  = the code actually sent to yfinance
# max_days  = how far back Yahoo will serve this interval at all (None = full)
# chunk_days= max span allowed in one request (chunk to cover max_days)
TIMEFRAMES = {
    "monthly": {"interval": "1mo", "max_days": None, "chunk_days": None},
    "weekly":  {"interval": "1wk", "max_days": None, "chunk_days": None},
    "daily":   {"interval": "1d",  "max_days": None, "chunk_days": None},
    "hourly":  {"interval": "1h",  "max_days": 730,  "chunk_days": 730},
    "90min":   {"interval": "90m", "max_days": 60,   "chunk_days": 60},
    "30min":   {"interval": "30m", "max_days": 60,   "chunk_days": 60},
    "15min":   {"interval": "15m", "max_days": 60,   "chunk_days": 60},
    "5min":    {"interval": "5m",  "max_days": 60,   "chunk_days": 60},
    "2min":    {"interval": "2m",  "max_days": 60,   "chunk_days": 60},
    "1min":    {"interval": "1m",  "max_days": 30,   "chunk_days": 7},
}

# The four the bot auto-refreshes: the only ones with enough depth to train
# on. Everything below hourly is capped at 30-60 days by Yahoo and is for
# live entry timing, not history.
TRAINING_TIMEFRAMES = ("monthly", "weekly", "daily", "hourly")

# Every accepted spelling -> canonical folder name. Both the semantic name
# and the yfinance code resolve here, so old call sites passing "1h"/"1d"
# keep working unchanged.
_TIMEFRAME_ALIASES = {}
for _name, _cfg in TIMEFRAMES.items():
    _TIMEFRAME_ALIASES[_name] = _name
    _TIMEFRAME_ALIASES[_cfg["interval"]] = _name
_TIMEFRAME_ALIASES["60m"] = "hourly"   # Yahoo's other spelling of 1h

# Back-compat: keyed by BOTH spellings so `!download 1h` and `!download
# hourly` both validate. Values carry the same max_days/chunk_days shape
# this module has always exposed.
INTERVAL_CONFIG = {
    alias: TIMEFRAMES[canonical]
    for alias, canonical in _TIMEFRAME_ALIASES.items()
}


def timeframe_name(interval: str) -> str:
    """Canonical folder name for any accepted interval spelling."""
    key = str(interval).strip().lower()
    name = _TIMEFRAME_ALIASES.get(key)
    if name is None:
        raise ValueError(
            f"Unsupported interval '{interval}'. Use a timeframe name "
            f"({', '.join(TIMEFRAMES)}) or a yfinance code "
            f"({', '.join(c['interval'] for c in TIMEFRAMES.values())})."
        )
    return name


def yf_interval(interval: str) -> str:
    """The code to actually send to yfinance for any accepted spelling."""
    return TIMEFRAMES[timeframe_name(interval)]["interval"]


def safe_symbol(ticker: str) -> str:
    """Filesystem-safe filename stem. Mirrors backtest_cache.cache_path's
    scheme so `GC=F` lands as GC_F.csv in both caches, not a stray folder."""
    return ticker.upper().strip().replace("=", "_").replace("^", "_").replace("/", "_")


def chunk_windows(max_days: int, chunk_days: int, now: datetime = None):
    """
    Pure helper (no network) that yields (start, end) datetime windows
    covering the last `max_days`, each no wider than `chunk_days`, newest
    first. Split out for easy testing.
    """
    now = now or datetime.now(timezone.utc)
    floor = now - timedelta(days=max_days)
    windows = []
    chunk_end = now
    while chunk_end > floor:
        chunk_start = max(chunk_end - timedelta(days=chunk_days), floor)
        windows.append((chunk_start, chunk_end))
        chunk_end = chunk_start
    return windows


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df


def _chunked_fetch(ticker: str, interval: str, max_days: int, chunk_days: int) -> pd.DataFrame:
    frames = []
    for start, end in chunk_windows(max_days, chunk_days):
        df = yf_safe.download(ticker, start=start, end=end, interval=interval, progress=False, auto_adjust=True)
        if df is not None and not df.empty:
            frames.append(_normalize_columns(df))
    if not frames:
        return pd.DataFrame()
    combined = pd.concat(frames).sort_index()
    combined = combined[~combined.index.duplicated(keep="first")]
    return combined


def _capped_attempts(max_days: int):
    """Request shapes for a depth-capped interval, widest first.

    `period=<max_days>d` empirically returns MORE than max_days of calendar
    history (Yahoo serves ~max_days of *trading* days), so it is tried first.
    But for a symbol that listed inside the window yfinance clamps the start
    to the listing date and Yahoo rejects the whole request -- so an
    explicitly in-window start/end is the fallback that makes recent
    listings work at all.
    """
    now = datetime.now(timezone.utc)
    safe_start = now - timedelta(days=max_days - 2)
    return [
        {"period": f"{max_days}d"},
        {"start": safe_start.strftime("%Y-%m-%d"), "end": now.strftime("%Y-%m-%d")},
    ]


def fetch_interval_data(ticker: str, interval: str = "1d") -> pd.DataFrame:
    cfg = TIMEFRAMES[timeframe_name(interval)]
    code = cfg["interval"]

    tried = []
    for candidate in candidate_symbols(ticker):
        tried.append(candidate)
        try:
            if cfg["max_days"] is None:
                df = yf_safe.download(candidate, period="max", interval=code,
                                 progress=False, auto_adjust=True)
            elif cfg["chunk_days"] >= cfg["max_days"]:
                df = None
                for kwargs in _capped_attempts(cfg["max_days"]):
                    df = yf_safe.download(candidate, interval=code, progress=False,
                                     auto_adjust=True, **kwargs)
                    if df is not None and not df.empty:
                        break
            else:
                df = _chunked_fetch(candidate, code, cfg["max_days"], cfg["chunk_days"])
        except Exception as exc:
            swallowed(log, "marketdata.fetch_interval.candidate", exc, level=logging.DEBUG)
            continue
        if df is not None and not df.empty:
            return _normalize_columns(df)

    raise ValueError(f"No {interval} data returned for '{ticker}'. Tried: {', '.join(tried)}.")


def cache_path(ticker: str, interval: str, base_dir: str = DATA_DIR) -> str:
    """market_data/{timeframe}/{TICKER}.csv -- grouped by candle timeframe."""
    d = os.path.join(base_dir, timeframe_name(interval))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{safe_symbol(ticker)}.csv")


def refuse_spot_write(ticker: str) -> None:
    """v109 cache rule: a spot metal's frame is its future's bars x a live
    ratio. Cached under XAUUSD it would freeze one day's ratio into every
    later read -- so only the raw future is ever cached, under its own name."""
    if spot_metals.is_spot_metal(ticker):
        raise ValueError(
            f"'{ticker}' is spot-scaled and never cached -- cache "
            f"{spot_metals.underlying(ticker)} instead")


def atomic_write_csv(df: pd.DataFrame, path: str) -> None:
    """v171 D1: the one CSV writer. A unique temp name per call (pid + uuid), so
    two writers whose lease failed open never share a temp file; os.replace
    (with jsonio's Windows retry) makes readers see the old or the new file,
    never a torn one, and invalidates load_normalized's signature memo."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{uuid4().hex}.tmp"
    try:
        df.to_csv(tmp)
        _replace_with_retry(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def save_to_disk(df: pd.DataFrame, ticker: str, interval: str, base_dir: str = DATA_DIR) -> str:
    refuse_spot_write(ticker)
    path = cache_path(ticker, interval, base_dir)
    atomic_write_csv(utc_for_write(df, interval), path)
    return path


def load_from_disk(ticker: str, interval: str, base_dir: str = DATA_DIR) -> pd.DataFrame | None:
    path = cache_path(ticker, interval, base_dir)
    if not os.path.exists(path):
        return None
    return _utc_intraday(pd.read_csv(path, index_col=0, parse_dates=True), interval)


def _utc_intraday(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """v260 B1: an intraday frame whose index read_csv left as offset strings
    (mixed DST offsets) or tz-aware comes back on a UTC DatetimeIndex. Naive
    intraday and every daily/weekly/monthly frame pass through untouched."""
    if not is_intraday(interval) or df.empty:
        return df
    if isinstance(df.index, pd.DatetimeIndex) and df.index.tz is None:
        return df
    try:
        df.index = to_utc_index(df.index)
    except (ValueError, TypeError):
        return df      # _normalize_cached's swallowed branch reports it
    return df


OHLCV_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

# The disk cache is the cross-process authority, but parsing a full-history
# CSV for every warm scan became a measurable CPU and I/O cost as the
# watchlist grew.  Keep a bounded process-local copy keyed by the file's
# identity.  Returning a defensive copy is deliberate: scan enrichment adds
# columns to frames, and exposing this shared object would let one scan alter
# the next scan's input.
# v264: the cap follows the scanned watchlist -- three frames per ticker,
# never below the old fixed 256. run_scan sets it at scan start through
# set_normalized_frame_cache_capacity(frame_cache_capacity(n)).
FRAME_CACHE_FLOOR = 256
FRAME_CACHE_PER_TICKER = 3
_NORMALIZED_FRAME_CACHE_MAX = FRAME_CACHE_FLOOR
_normalized_frame_cache: OrderedDict[tuple[str, tuple[int, int, int]], pd.DataFrame] = OrderedDict()
_normalized_frame_cache_lock = threading.Lock()
_normalized_frame_cache_hits = 0
_normalized_frame_cache_misses = 0


def _frame_signature(path: str) -> tuple[int, int, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns)


def clear_normalized_frame_cache() -> None:
    """Drop process-local parsed frames; primarily useful for tests/ops."""
    global _normalized_frame_cache_hits, _normalized_frame_cache_misses
    with _normalized_frame_cache_lock:
        _normalized_frame_cache.clear()
        _normalized_frame_cache_hits = 0
        _normalized_frame_cache_misses = 0


def normalized_frame_cache_stats() -> dict[str, int]:
    """A cheap snapshot for scan telemetry and operational diagnostics."""
    with _normalized_frame_cache_lock:
        return {"entries": len(_normalized_frame_cache),
                "hits": _normalized_frame_cache_hits,
                "misses": _normalized_frame_cache_misses,
                "capacity": _NORMALIZED_FRAME_CACHE_MAX}


def frame_cache_capacity(n_tickers: int) -> int:
    """v264: how many parsed frames to keep for a scan of `n_tickers` symbols."""
    return max(FRAME_CACHE_FLOOR, FRAME_CACHE_PER_TICKER * max(0, int(n_tickers)))


def set_normalized_frame_cache_capacity(capacity: int) -> int:
    """v264: set the cap; evict least-recently-used frames above it.

    Growing only raises the cap (nothing is evicted). Returns the number of
    frames evicted. A capacity below 1 is clamped to 1.
    """
    global _NORMALIZED_FRAME_CACHE_MAX
    with _normalized_frame_cache_lock:
        _NORMALIZED_FRAME_CACHE_MAX = max(1, int(capacity))
        return _evict_over_capacity()


def _evict_over_capacity() -> int:
    """Drop the oldest frames until the cache fits its cap. Caller holds the lock."""
    evicted = 0
    while len(_normalized_frame_cache) > _NORMALIZED_FRAME_CACHE_MAX:
        _normalized_frame_cache.popitem(last=False)
        evicted += 1
    return evicted


def _cached_normalized_frame(path: str, signature: tuple[int, int, int]) -> pd.DataFrame | None:
    global _normalized_frame_cache_hits, _normalized_frame_cache_misses
    key = (os.path.abspath(path), signature)
    with _normalized_frame_cache_lock:
        frame = _normalized_frame_cache.get(key)
        if frame is None:
            _normalized_frame_cache_misses += 1
            return None
        _normalized_frame_cache_hits += 1
        _normalized_frame_cache.move_to_end(key)
        return frame.copy(deep=True)


def _remember_normalized_frame(path: str, signature: tuple[int, int, int], frame: pd.DataFrame) -> None:
    key = (os.path.abspath(path), signature)
    with _normalized_frame_cache_lock:
        _normalized_frame_cache[key] = frame.copy(deep=True)
        _normalized_frame_cache.move_to_end(key)
        _evict_over_capacity()


def load_normalized(ticker: str, interval: str, base_dir: str = DATA_DIR) -> pd.DataFrame | None:
    """v47: load_from_disk() plus the shape guarantees a live download gives.

    The cache-first scan (core/scanning/engine.py:_crawl_latest_data) feeds
    these frames to exactly the same consumers a fresh yf.download() frame
    reaches -- market_context.attach(), refresh_rs_cache(), every indicator in
    _scan_one. A to_csv/read_csv round-trip does NOT preserve dtype or index
    tz-awareness (see `_align_tz` below), so
    normalizing here is what makes "read the cache instead of fetching" a
    throughput change rather than a behaviour change.

    Returns None for missing, unreadable or unusable files -- every caller
    already treats a missing frame as "no data for this ticker this scan", so a
    corrupt CSV degrades to a cache miss instead of killing the scan.
    """
    path = cache_path(ticker, interval, base_dir=base_dir)
    signature = _frame_signature(path)
    if signature is None:
        return None
    cached = _cached_normalized_frame(path, signature)
    if cached is not None:
        return cached

    try:
        df = load_from_disk(ticker, interval, base_dir=base_dir)
    except Exception as exc:
        swallowed(log, "marketdata.load_normalized.read", exc, "cache read failed for %s/%s: %s",
                  ticker, interval, exc, exc_info=True)
        return None
    df = _normalize_cached(df, f"{ticker}/{interval}")
    if df is None:
        return None

    # Capture the signature after parsing.  If a refresh atomically replaced
    # the file while it was read, don't retain a frame under the old identity;
    # the next caller will read the new file instead.
    after_read = _frame_signature(path)
    if after_read == signature:
        _remember_normalized_frame(path, signature, df)
    return df.copy(deep=True)


def _normalize_cached(df: pd.DataFrame | None, label: str) -> pd.DataFrame | None:
    """The shape guarantees of load_normalized: OHLCV float64 over a tz-naive UTC,
    de-duplicated, sorted DatetimeIndex. None for an empty or unusable frame."""
    if df is None or df.empty:
        return None
    df = _normalize_columns(df)
    if not all(c in df.columns for c in OHLCV_COLUMNS):
        log.warning("cached frame for %s is missing OHLCV columns (has %s)",
                    label, list(df.columns))
        return None
    df = df[OHLCV_COLUMNS].astype("float64")

    if not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is not None:
        try:
            df.index = to_naive_utc(df.index)      # v260: the UTC instant, never the wall clock
        except Exception as exc:
            swallowed(log, "marketdata.load_normalized.index", exc,
                      "cached frame for %s has an unparseable index: %s",
                      label, exc, exc_info=True)
            return None
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return None if df.empty else df


def load_normalized_file(path: str, label: str = "") -> pd.DataFrame | None:
    """v171 D4: load_normalized for any CSV path (the daily_alpaca cache has no
    timeframe folder), with the same normalisation and signature memo."""
    signature = _frame_signature(path)
    if signature is None:
        return None
    cached = _cached_normalized_frame(path, signature)
    if cached is not None:
        return cached
    try:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    except Exception as exc:
        swallowed(log, "marketdata.load_normalized.read_csv", exc, "cache read failed for %s: %s",
                  label or path, exc, exc_info=True)
        return None
    df = _normalize_cached(df, label or path)
    if df is None:
        return None
    if _frame_signature(path) == signature:
        _remember_normalized_frame(path, signature, df)
    return df.copy(deep=True)


def download_and_cache(ticker: str, interval: str = "daily", base_dir: str = DATA_DIR) -> dict:
    tf = timeframe_name(interval)
    df = fetch_interval_data(ticker, tf)
    path = save_to_disk(df, ticker, tf, base_dir)
    cfg = TIMEFRAMES[tf]
    return {
        "ticker": ticker,
        "interval": interval,
        "timeframe": tf,
        "rows": len(df),
        "start": str(df.index.min()),
        "end": str(df.index.max()),
        "path": path,
        "max_days_available": cfg["max_days"],  # None means full history
    }


def _default_ranged_fetch(symbol: str, start, interval: str = "1d") -> "pd.DataFrame | None":
    try:
        # yfinance's start= only accepts a bare date -- str() on a Timestamp
        # with a time/tz component (as every intraday `last` index value has,
        # e.g. "2026-07-24 19:30:00+00:00") produces a string yfinance's own
        # date parser can't consume. It doesn't raise: it prints "1 Failed
        # download" and hands back an empty frame, which this function then
        # (correctly, but silently) treats as "nothing new" -- so every warm
        # incremental refresh at an intraday interval was a silent no-op.
        # Normalizing to a date-only string here fetches from the start of
        # that calendar day; any bars already cached get de-duped by the
        # caller's index-based merge, so the coarser start costs nothing.
        start_date = pd.Timestamp(start).strftime("%Y-%m-%d")
        df = yf_safe.download(symbol, start=start_date, interval=yf_interval(interval),
                         auto_adjust=True, progress=False)
        if df is None or df.empty:
            return None
        return _normalize_columns(df)
    except Exception as exc:  # network flake: skip symbol this run
        swallowed(log, "marketdata.ranged_fetch", exc, "ranged fetch %s failed: %s", symbol, exc,
                  exc_info=True)
        return None


def update_cache(symbols: list, interval: str = "1d", base_dir: str = DATA_DIR,
                 fetch_fn=None) -> dict:
    """Incremental cache update: fetch only bars newer than each CSV's
    last date; atomic replace so a crash mid-write never corrupts a file."""
    # Interval is bound here rather than threaded through the call: injected
    # fetch_fn's are (symbol, start) two-arg callables and must stay that way.
    symbols = spot_metals.cache_symbols(symbols)   # v109: cache the future, never the spot name
    fetch = fetch_fn or (lambda symbol, start: _default_ranged_fetch(symbol, start, interval))
    result = {}
    for symbol in symbols:
        existing = load_from_disk(symbol, interval, base_dir=base_dir)
        if existing is None or existing.empty:
            fresh = fetch(symbol, "2018-06-01")
            if fresh is None or fresh.empty:
                result[symbol] = 0
                continue
            save_to_disk(fresh, symbol, interval, base_dir=base_dir)
            result[symbol] = len(fresh)
            continue
        last = existing.index.max()
        # Keep as a Timestamp (not `.date()`): fetch_fn implementations may
        # compare `start` against a DatetimeIndex, and pandas raises
        # TypeError comparing datetime64 to a bare `datetime.date`.
        # `_default_ranged_fetch` stringifies this fine for yfinance either way.
        # Re-fetch a small overlap so a split/dividend adjustment can be
        # proven before old and fresh bars are unioned.
        fresh = fetch(symbol, last - pd.Timedelta(days=3))
        if fresh is None or fresh.empty:
            result[symbol] = 0
            continue
        existing, fresh = _coarse_wall_naive(existing, interval), _coarse_wall_naive(fresh, interval)
        added = len(fresh.index.difference(existing.index))
        merged = merge_adjusted(existing, fresh, symbol, interval, _align_tz)
        path = cache_path(symbol, interval, base_dir=base_dir)
        atomic_write_csv(utc_for_write(merged, interval), path)
        result[symbol] = added
    return result


INTRADAY_MAX_AGE_SECONDS = 4 * 3600


def _align_tz(a, b):
    """The one `_align_tz` (v260): two naive frames pass through (daily, and
    `daily_delta`); otherwise both become UTC, the cache's convention, so a
    union never keeps two wall clocks. Inputs are never mutated."""
    try:
        if a.index.tz is None and b.index.tz is None:
            return a, b
    except AttributeError:
        return a, b
    a, b = a.copy(), b.copy()
    a.index, b.index = to_utc_index(a.index), to_utc_index(b.index)
    return a, b


def _coarse_wall_naive(frame, interval: str):
    """Daily-and-coarser frames merge on naive wall dates (pre-v260 behaviour,
    byte-identical daily files): a tz-aware coarse index drops its zone and
    keeps its wall time. Intraday frames, naive frames and None pass through."""
    if frame is None or is_intraday(interval):
        return frame
    if isinstance(frame.index, pd.DatetimeIndex) and frame.index.tz is not None:
        frame = frame.copy()
        frame.index = frame.index.tz_localize(None)
    return frame


def get_intraday(symbol: str, interval: str = "1h", base_dir: str = DATA_DIR,
                 fetch_fn=None) -> "pd.DataFrame | None":
    """Cached 1h bars for the E29 entry-timing annotation. NEVER required:
    every caller must treat None as 'no intraday data, stay neutral'.

    market_data/hourly/{TICKER}.csv is also maintained by data_refresh.py's
    background loop, which builds it up to Yahoo's ~3-year intraday ceiling.
    A stale-cache refetch here only ever asks for ~700 days, so it MUST union
    with whatever is already on disk rather than replace it -- a plain
    save_to_disk() once wiped years of that archived history out from under
    the background loop the moment this ran first.
    """
    if spot_metals.is_spot_metal(symbol):
        return _spot_intraday(symbol, interval, base_dir, fetch_fn)
    path = cache_path(symbol, interval, base_dir=base_dir)
    if _intraday_fresh(path):
        return load_from_disk(symbol, interval, base_dir=base_dir)
    if config.MARKETDATA_LAYER == "off":
        return _fetch_merge_intraday(symbol, interval, base_dir, fetch_fn)
    return _intraday_under_lease(symbol, interval, base_dir, fetch_fn, path)


def _intraday_fresh(path: str) -> bool:
    return os.path.exists(path) and time.time() - os.path.getmtime(path) < INTRADAY_MAX_AGE_SECONDS


def _intraday_provider(symbol: str) -> str:
    from swingbot.core.marketdata.providers.base import is_alpaca_eligible
    from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, PROVIDER_YF
    return PROVIDER_ALPACA if config.ALPACA_ENABLED and is_alpaca_eligible(symbol) else PROVIDER_YF


def _intraday_under_lease(symbol, interval, base_dir, fetch_fn, path):
    """v171: single-flight the stale-file refetch; the other holder's fresh file is read, not refetched."""
    from swingbot.core.marketdata.shared import counters, layer
    from swingbot.core.marketdata.shared.kinds import DataKind
    asker = router.current_asker()
    with layer.lease(DataKind.INTRADAY_BARS, f"{symbol}:{interval}", asker=asker):
        if _intraday_fresh(path):
            return load_from_disk(symbol, interval, base_dir=base_dir)
        out = _fetch_merge_intraday(symbol, interval, base_dir, fetch_fn)
        counters.count(_intraday_provider(symbol), DataKind.INTRADAY_BARS, asker, "fetched")
        return out


def _fetch_merge_intraday(symbol, interval, base_dir, fetch_fn):
    def _default_fetch(sym, iv):
        def _yf(s, i):
            df = yf_safe.download(s, period="700d", interval=i,
                                  auto_adjust=True, progress=False)
            return _normalize_columns(df) if df is not None and not df.empty else None
        return router.intraday_bars(sym, iv, _yf)

    try:
        df = (fetch_fn or _default_fetch)(symbol, interval)
    except Exception as exc:
        swallowed(log, "marketdata.get_intraday", exc, "intraday fetch %s failed: %s", symbol, exc,
                  exc_info=True)
        df = None
    if df is None or df.empty:
        return load_from_disk(symbol, interval, base_dir=base_dir)  # stale > nothing

    existing = load_from_disk(symbol, interval, base_dir=base_dir)
    if existing is None or existing.empty:
        merged = df
    else:
        merged = merge_adjusted(existing, df, symbol, interval, _align_tz)
    save_to_disk(merged, symbol, interval, base_dir=base_dir)
    return merged


def _spot_intraday(symbol: str, interval: str, base_dir: str, fetch_fn):
    """v109: the future's cached/fetched intraday bars (cached under ITS
    name), rescaled on read. None when the spot ratio is unavailable -- the
    E29 annotation treats None as neutral, never as unscaled futures."""
    raw = get_intraday(spot_metals.underlying(symbol), interval,
                       base_dir=base_dir, fetch_fn=fetch_fn)
    df, _ = spot_metals.scale_underlying(symbol, raw)
    return df
