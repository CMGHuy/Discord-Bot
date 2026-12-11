"""Automatic market-data cache refresh.

Keeps market_data/{timeframe}/{TICKER}.csv current for the training
timeframes (monthly, weekly, daily, hourly) while the bot is running.

Design notes:
  - **Incremental by default.** A symbol that already has a CSV only fetches
    bars newer than its last row; a cold symbol gets the deepest history
    Yahoo will serve for that timeframe (full history for daily and coarser).
  - **Staleness-gated.** Each timeframe declares how often it is worth
    re-fetching -- refetching monthly candles every hour is pure waste --
    so a loop tick usually does nothing and costs no network.
  - **Never raises into the caller.** This runs on a bot task loop; one bad
    symbol or a rate-limited window must not kill the loop. Every failure is
    counted and logged, and the run continues.
  - **Blocking.** Contains no asyncio; the bot calls it via asyncio.to_thread
    so the event loop keeps serving Discord while it works.
"""
import logging
import os
import time
from datetime import date, datetime, timezone

import pandas as pd

from swingbot.core.infra.retry import with_retry
from swingbot.core.infra.swallowed import swallowed
# Tolerances live in adjustments.py (v171 one home): 1% basis-mismatch
# tolerance, a 3-bar minimum overlap (the warm path overlaps one bar by
# construction, so it never rescales history), and a 0.5% dispersion bound (a
# real split moves every overlapping bar by an identical factor).
from swingbot.core.marketdata.adjustments import (
    ADJUSTMENT_MISMATCH_TOLERANCE, MIN_OVERLAP_BARS, _ADJUSTMENT_RATIO_DISPERSION,
    merge_adjusted)
from swingbot import config
from swingbot.core.marketdata import spot_metals, yf_safe
from swingbot.core.marketdata import freshness_dates
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.base import is_alpaca_eligible
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.marketdata.data_store import (
    DATA_DIR,
    TRAINING_TIMEFRAMES,
    _align_tz,
    _coarse_wall_naive,
    _default_ranged_fetch,
    atomic_write_csv,
    cache_path,
    fetch_interval_data,
    load_from_disk,
    refuse_spot_write,
    timeframe_name,
    yf_interval,
)
from swingbot.core.marketdata.tz_index import utc_for_write

log = logging.getLogger(__name__)

# How often each timeframe is worth re-fetching. A new monthly candle only
# closes twelve times a year; an hourly one closes every session hour.
REFRESH_HOURS = {
    "monthly": 24.0,
    "weekly": 24.0,
    "daily": 12.0,
    "hourly": 4.0,
    # v87: archived forward for a future entry-timing measurement. Yahoo
    # serves these for ~60 days only, so 24h leaves ~59 days of slack before
    # a missed refresh loses bars. Stated rather than inherited from
    # DEFAULT_REFRESH_HOURS. 1min is deliberately absent (not archived).
    "15min": 24.0,
    "5min": 24.0,
}
DEFAULT_REFRESH_HOURS = 24.0

# Transient-fault retry (see swingbot.core.infra.retry.with_retry -- provider
# depth caps are NOT retried; they are a refusal, not a fault).
RETRY_ATTEMPTS = 3
RETRY_BASE_DELAY = 2.0

# A symbol/timeframe that failed every attempt is re-tried this soon rather
# than waiting out its normal staleness window, so the bot keeps chipping at
# genuine gaps for as long as it runs.
FAILED_RETRY_HOURS = 0.5

# v271 § 2: after this many empty provider replies in a row, a date-stale
# daily file is retried on the normal daily cadence instead of every
# EMPTY_REPLY_RETRY_MINUTES -- a few calls a day, not one per 30 min.
EMPTY_REPLY_BACKOFF_AFTER = 3

# Bytes read from the end of a CSV to find its last bar.
_TAIL_BYTES = 4096


def load_state() -> dict:
    """Per-(symbol,timeframe) coverage + failure record. Survives restarts so
    an unresolved gap keeps being retried across bot sessions. At stage
    `market_data_state:db` it lives in its table, which starts empty (v116:
    ephemeral, no import) -- an empty map only means every gap is retried on
    its normal staleness window once."""
    try:
        from swingbot.core.db.repositories.market_data_state import market_data_state_repo
        return market_data_state_repo().load()
    except Exception as exc:            # never let bookkeeping break a refresh
        swallowed(log, "marketdata.load_state", exc, "could not read market-data state: %s", exc,
                  exc_info=True)
        return {}


def prioritise_symbols(symbols, priority_symbols=()) -> list[str]:
    """Return unique symbols with explicitly important ones first.

    A time-bounded refresh must make useful progress before it reaches its
    deadline.  Keeping the rest of the watchlist in its existing order avoids
    changing ordinary warm-cache behaviour; this only changes which cache
    files are reached first during a backlog.
    """
    ordered: dict[str, str] = {}
    for symbol in symbols:
        text = str(symbol).strip()
        if text:
            ordered.setdefault(text.upper(), text)
    important = []
    for symbol in priority_symbols:
        key = str(symbol).strip().upper()
        if key in ordered and key not in important:
            important.append(key)
    return [ordered[key] for key in important] + [
        symbol for key, symbol in ordered.items() if key not in important
    ]


def save_state(state: dict) -> None:
    try:
        from swingbot.core.db.repositories.market_data_state import market_data_state_repo
        market_data_state_repo().save(state)
    except Exception as exc:            # never let bookkeeping break a refresh
        swallowed(log, "marketdata.save_state", exc, "could not save market-data state: %s", exc,
                  exc_info=True)


def _key(symbol: str, timeframe: str) -> str:
    return f"{symbol.upper()}|{timeframe}"


def is_stale(symbol: str, timeframe: str, base_dir: str = DATA_DIR,
             max_age_hours: float = None, state: dict = None, *,
             as_of=None, date_check: bool = False) -> bool:
    """True when this symbol/timeframe is missing or old enough to re-fetch.

    A record that failed its last attempt becomes eligible again after
    FAILED_RETRY_HOURS instead of its normal (much longer) staleness window,
    so transient outages get chipped away at while the bot runs rather than
    waiting a full day.

    v271 § 2: an empty provider reply still touches the file, so its mtime
    alone can call a daily file fresh while its last bar is days old. With
    `date_check=True`, a daily file and FRESHNESS_BY_DATE "on", the file is
    also stale when its last bar's date is behind the expected session and
    its mtime is at least `_date_retry_hours` old. `as_of=None` means now
    (live callers only). The admin watchlist keeps `date_check=False`: a page
    view must neither read a file's tail nor trigger a fetch.
    """
    tf = timeframe_name(timeframe)
    path = cache_path(symbol, tf, base_dir=base_dir)
    if not os.path.exists(path):
        return True
    if max_age_hours is None:
        max_age_hours = REFRESH_HOURS.get(tf, DEFAULT_REFRESH_HOURS)
        if state is not None:
            rec = state.get(_key(symbol, tf))
            if rec and rec.get("last_status") == "failed":
                max_age_hours = min(max_age_hours, FAILED_RETRY_HOURS)
    if (time.time() - os.path.getmtime(path)) / 3600.0 >= max_age_hours:
        return True
    if not (date_check and tf == "daily" and config.FRESHNESS_BY_DATE == "on"):
        return False
    return _date_stale(symbol, path, state, as_of)


def _tail_bar_date(path: str) -> date | None:
    """The market date of a CSV's last bar, read from its last 4 KiB.

    None for a header-only file, an unparsable first field or an OSError.
    """
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - _TAIL_BYTES))
            tail = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = [ln for ln in tail.splitlines() if ln.strip()]
    if not lines:
        return None
    field = lines[-1].split(",", 1)[0].strip()
    try:
        ts = pd.Timestamp(field)
    except (ValueError, TypeError):
        return None
    return None if pd.isna(ts) else freshness_dates.bar_date(ts)


def _date_retry_hours(state: dict | None, symbol: str) -> float:
    """How long a date-stale daily file waits between fetch attempts."""
    rec = (state or {}).get(_key(symbol, "daily")) or {}
    if rec.get("empty_replies", 0) >= EMPTY_REPLY_BACKOFF_AFTER:
        return REFRESH_HOURS["daily"]
    return config.EMPTY_REPLY_RETRY_MINUTES / 60.0


def _date_stale(symbol: str, path: str, state: dict | None, as_of) -> bool:
    """True when the file's last bar is date-stale and its retry window has
    passed. Any error reads as not stale: the refresher never dies on one
    bad file."""
    try:
        last = _tail_bar_date(path)
        if last is None:
            return False
        now = as_of or datetime.now(timezone.utc)
        if not freshness_dates.date_is_stale(last, now, us_listed=is_alpaca_eligible(symbol)):
            return False
        age_hours = (time.time() - os.path.getmtime(path)) / 3600.0
        return age_hours >= _date_retry_hours(state, symbol)
    except Exception as exc:
        swallowed(log, "marketdata.date_stale", exc, level=logging.DEBUG)
        return False


_PRICE_COLUMNS = ["Open", "High", "Low", "Close"]


def _adjustment_ratio(existing, fresh, symbol: str, timeframe: str):
    """Detects a stock split/dividend that landed between refreshes.

    yfinance's auto_adjust re-derives EVERY historical bar's price from the
    ticker's FULL corporate-action history each time it's called -- a split
    or dividend that lands between two refreshes changes `fresh`'s prices
    for dates `existing` already has on disk, not just new ones. Compares
    the two on their overlapping dates (median ratio, robust to the odd
    stale/rounding-off bar) and returns the fresh/existing ratio if they
    disagree by more than a real adjustment ever would from EOD noise
    alone, else None (no adjustment change -- the common case, every scan).
    """
    common = existing.index.intersection(fresh.index)
    if len(common) < MIN_OVERLAP_BARS:
        # Too little overlap to tell a corporate action from ordinary price
        # movement. Doing nothing is always safe: the merge below still takes
        # `fresh`'s values for the dates they share, so a real split is picked
        # up by the next full-depth (cold or forced) refresh instead.
        return None
    ratios = (fresh.loc[common, "Close"] / existing.loc[common, "Close"]).dropna()
    ratios = ratios[ratios > 0]
    if ratios.empty:
        return None
    ratio = float(ratios.median())
    if abs(ratio - 1.0) <= ADJUSTMENT_MISMATCH_TOLERANCE:
        return None
    spread = float((ratios / ratio - 1.0).abs().max())
    if spread > _ADJUSTMENT_RATIO_DISPERSION:
        log.warning(
            "%s/%s: prices disagree on %d overlapping bar(s) but NOT uniformly "
            "(median ratio %.4f, worst bar %.2f%% away from it) -- that is "
            "drifting prices or an already two-basis archive, not a corporate "
            "action, so cached bars are left untouched",
            symbol, timeframe, len(common), ratio, spread * 100)
        return None
    log.warning(
        "%s/%s: adjustment-basis mismatch detected on %d overlapping bar(s) "
        "(fresh/cached price ratio %.4f) -- re-scaling %d cached bar(s) to "
        "the new basis before merging (split/dividend since the last refresh?)",
        symbol, timeframe, len(common), ratio, len(existing))
    return ratio


def _merge_save(existing, fresh, symbol: str, timeframe: str,
                base_dir: str) -> tuple:
    """UNION existing with fresh and write atomically. Returns (df, added).

    Never overwrites: bars already on disk survive even when the provider
    stops serving them. This is what lets the archive grow deeper than the
    provider's window over time -- a plain save_to_disk() here would let a
    shallower response silently destroy accumulated history.

    Before unioning, re-scales `existing`'s price columns to `fresh`'s
    adjustment basis if `_adjustment_ratio` finds they've diverged (v56) --
    without this, a split/dividend between refreshes left every bar BEFORE
    the overlap on the old basis while bars AT/AFTER it took the new one,
    producing a single-bar cliff at the seam. universe.data_quality_issues'
    own ">40% bar without volume spike (bad split adjust?)" check exists
    for exactly this artifact, and it was firing live in production
    2026-08-24 -- this is the actual bad-split-adjust it was warning about,
    not a false positive. Volume is deliberately left unscaled: the quality
    check and every live consumer of these frames key off price move (and
    a volume RATIO, not an absolute value), so a volume-only split factor
    isn't needed to fix the observed symptom and isn't worth the extra risk
    of getting split-vs-dividend volume conventions wrong here.

    v260: intraday rows are written in UTC (tz_index.utc_for_write);
    daily and coarser exactly as before.
    """
    refuse_spot_write(symbol)
    if existing is None or len(existing) == 0:
        merged, added = fresh, len(fresh)
    else:
        existing = _coarse_wall_naive(existing, timeframe)
        fresh = _coarse_wall_naive(fresh, timeframe)
        # Count on aligned indexes: a naive fresh bar never equals its
        # tz-aware UTC twin on disk (both naive -> unchanged, daily).
        seen, fresh_cmp = _align_tz(existing, fresh)
        before = set(seen.index)
        merged = merge_adjusted(existing, fresh, symbol, timeframe, _align_tz)
        added = sum(1 for i in fresh_cmp.index if i not in before)

    path = cache_path(symbol, timeframe, base_dir=base_dir)
    atomic_write_csv(utc_for_write(merged, timeframe), path)   # atomic: a crash mid-write can't truncate
    return merged, added


def refresh_symbol(symbol: str, timeframe: str, base_dir: str = DATA_DIR,
                   force: bool = False, state: dict = None) -> dict:
    """Bring one symbol/timeframe up to date. Returns a result dict with
    status 'full' | 'incremental' | 'fresh' | 'failed'.

    Transient failures are retried with backoff. Whatever is already on
    disk is always preserved -- see _merge_save.
    """
    tf = timeframe_name(timeframe)
    out = {"symbol": symbol, "timeframe": tf, "rows": 0, "added": 0}

    # Staleness is decided from the file's mtime BEFORE anything is parsed: a
    # fresh pair is the common case (hundreds per tick) and must cost no CSV
    # read. "unchanged" tells _record to keep the stored coverage record rather
    # than re-reading the file to rebuild it.
    if not force and not is_stale(symbol, tf, base_dir=base_dir, state=state,
                                  date_check=True):
        return {**out, "status": "fresh", "unchanged": True}

    existing = load_from_disk(symbol, tf, base_dir=base_dir)
    have = 0 if existing is None else len(existing)

    # Cold, or forced: pull the deepest history this timeframe allows.
    # NOTE force no longer discards `existing` -- it re-pulls full depth and
    # merges, so a forced refresh can only ever ADD bars.
    if have == 0 or force:
        try:
            df = with_retry(fetch_interval_data, symbol, tf,
                            attempts=RETRY_ATTEMPTS, base_delay=RETRY_BASE_DELAY,
                            label=f"{symbol}/{tf} full")
        except Exception as exc:
            swallowed(log, "marketdata.refresh_symbol.full", exc,
                      "refresh %s/%s failed after retries: %s", symbol, tf, exc, exc_info=True)
            return {**out, "status": "failed", "rows": have, "error": str(exc)[:200]}
        merged, added = _merge_save(existing, df, symbol, tf, base_dir)
        return {**out, "status": "full" if have == 0 else "incremental",
                "rows": len(merged), "added": added}

    # Warm: fetch only what is newer than the last cached bar.
    last = existing.index.max()
    try:
        fresh = with_retry(_default_ranged_fetch, symbol, last, tf,
                           attempts=RETRY_ATTEMPTS, base_delay=RETRY_BASE_DELAY,
                           label=f"{symbol}/{tf} incremental")
    except Exception as exc:
        swallowed(log, "marketdata.refresh_symbol.incremental", exc,
                  "incremental %s/%s failed after retries: %s", symbol, tf, exc, exc_info=True)
        return {**out, "status": "failed", "rows": have, "error": str(exc)[:200]}

    return _apply_incremental(symbol, tf, base_dir, existing, fresh, out)


def _apply_incremental(symbol: str, tf: str, base_dir: str, existing, fresh,
                       out: dict) -> dict:
    """The warm tail after the fetch, shared by the per-symbol and the batched
    path so they cannot drift."""
    have = len(existing)
    if fresh is None or len(fresh) == 0:
        # Nothing new, but touch the file so a closed market doesn't make
        # every tick re-request the same empty window.
        os.utime(cache_path(symbol, tf, base_dir=base_dir), None)
        return {**out, "status": "fresh", "rows": have}

    merged, added = _merge_save(existing, fresh, symbol, tf, base_dir)
    if added == 0:
        os.utime(cache_path(symbol, tf, base_dir=base_dir), None)
        return {**out, "status": "fresh", "rows": len(merged)}
    return {**out, "status": "incremental", "rows": len(merged), "added": added}


def _record(state: dict, symbol: str, tf: str, r: dict, base_dir: str) -> None:
    """Update the persistent coverage/failure record for one pair.

    v271: `empty_replies` counts consecutive empty replies on a date-stale daily file (`_note_empty_reply`); `is_stale` backs off on it.
    """
    k = _key(symbol, tf)
    rec = dict(state.get(k) or {})
    rec["last_status"] = r["status"]
    rec["last_attempt"] = int(time.time())
    if r.get("unchanged"):
        # Inside its staleness window: nothing was fetched or read, so the
        # stored rows/earliest/latest are still the truth. Re-parsing the CSV
        # here cost the whole refresh budget on a mostly-fresh watchlist.
        rec["fail_count"] = 0
        rec.pop("last_error", None)
        rec["last_success"] = rec["last_attempt"]
    elif r["status"] == "failed":
        rec["fail_count"] = int(rec.get("fail_count", 0)) + 1
        rec["last_error"] = str(r.get("error", ""))[:200]
    else:
        rec["fail_count"] = 0
        rec.pop("last_error", None)
        rec["last_success"] = rec["last_attempt"]
        rec["rows"] = r.get("rows", 0)
        # Earliest bar we hold. Tracked because it is the ONLY evidence that
        # the archive is outgrowing the provider's window: it should stay put
        # (or move earlier) forever, and a later value is worth an alert.
        #
        # The alert must still adopt the new value as the baseline (rather
        # than freezing `rec["earliest"]` at the old one forever) -- production
        # bug 2026-08-24: get_intraday() once overwrote instead of merged
        # (fixed in 2b67124), permanently truncating dozens of tickers'
        # hourly archives. Freezing the baseline here meant every refresh
        # tick since kept re-comparing against a 2016 earliest the archive
        # can now never reach again (Yahoo doesn't serve it), so the SAME
        # already-reported, already-fixed-going-forward loss logged an ERROR
        # every 4 hours forever instead of once. The same freeze would also
        # misfire on a legitimate, benign cause: a near-boundary archive's
        # front edge eroding a few days as Yahoo's rolling intraday window
        # advances over time is not a bug and must not re-alert forever
        # either. Adopting the new value each time means a regression is
        # reported exactly once per new drop, and a genuinely worse repeat
        # regression (past the newly-adopted floor) still alerts correctly.
        try:
            df = load_from_disk(symbol, tf, base_dir=base_dir)
            if df is not None and len(df):
                earliest = str(df.index.min())[:10]
                prev = rec.get("earliest")
                if prev and earliest > prev:
                    log.error(
                        "COVERAGE REGRESSION %s/%s: earliest bar moved %s -> %s "
                        "(history was lost, not merged)", symbol, tf, prev, earliest)
                rec["earliest"] = earliest
                rec["latest"] = str(df.index.max())[:10]
        except Exception as exc:
            swallowed(log, "marketdata.record_coverage", exc, level=logging.DEBUG)
    _note_empty_reply(rec, symbol, tf, r, base_dir)
    state[k] = rec


def _note_empty_reply(rec: dict, symbol: str, tf: str, r: dict, base_dir: str) -> None:
    """Maintain rec["empty_replies"]: consecutive empty replies on a date-stale daily file."""
    if tf != "daily" or r.get("unchanged") or r["status"] == "failed":
        return
    if r.get("added", 0) > 0:
        rec["empty_replies"] = 0
        return
    last = _tail_bar_date(cache_path(symbol, tf, base_dir=base_dir))
    stale = last is not None and freshness_dates.date_is_stale(
        last, datetime.now(timezone.utc), us_listed=is_alpaca_eligible(symbol))
    rec["empty_replies"] = int(rec.get("empty_replies", 0)) + 1 if stale else 0


def _chunk_frames(raw, symbols: list[str]) -> dict:
    """Per-symbol frames out of a group_by="ticker" download. A single-ticker
    reply may come back flat; symbols missing from the reply are omitted."""
    if len(symbols) == 1 and getattr(raw.columns, "nlevels", 1) == 1:
        return {symbols[0]: raw.dropna(how="all")}
    frames = {}
    for symbol in symbols:
        try:
            frames[symbol] = raw[symbol].dropna(how="all")
        except KeyError:
            continue
    return frames


def _since(frame, last_date: str):
    """Rows dated on or after `last_date`. Compared as date strings: cached
    intraday indexes may be tz-aware, naive or object."""
    keep = [str(i)[:10] >= last_date for i in frame.index]
    return frame[keep]


def _due_pairs(symbols, tf: str, base_dir: str, state) -> list[str]:
    """Warm and stale: a CSV exists and its window has passed (mtime, plus the
    v271 data-date rule for daily files)."""
    return [s for s in symbols
            if os.path.exists(cache_path(s, tf, base_dir=base_dir))
            and is_stale(s, tf, base_dir=base_dir, state=state, date_check=True)]


def _load_chunk(symbols: list[str], tf: str, base_dir: str) -> dict:
    loaded = {}
    for symbol in symbols:
        existing = load_from_disk(symbol, tf, base_dir=base_dir)
        if existing is not None and len(existing):
            loaded[symbol] = existing
    return loaded


def _refresh_timeframe_batch(symbols: list[str], timeframe: str, base_dir: str, *,
                             state, force: bool) -> dict[str, dict]:
    """One multi-ticker yfinance download for the warm, stale pairs among
    `symbols`; results shaped like refresh_symbol's, plus "batched": True.
    A whole-batch failure returns {} so those pairs take refresh_symbol."""
    tf = timeframe_name(timeframe)
    if force:
        return {}
    loaded = _load_chunk(_due_pairs(symbols, tf, base_dir, state), tf, base_dir)
    if not loaded:
        return {}
    lasts = {s: str(df.index.max())[:10] for s, df in loaded.items()}
    try:
        raw = yf_safe.download(" ".join(loaded), start=min(lasts.values()),
                               interval=yf_interval(tf), group_by="ticker",
                               auto_adjust=True, progress=False)
        frames = _chunk_frames(raw, list(loaded))
    except yf_safe.BudgetDeferred:
        return {s: {"symbol": s, "timeframe": tf, "rows": len(df), "added": 0,
                    "status": "failed", "error": "budget-deferred", "batched": True}
                for s, df in loaded.items()}
    except Exception as exc:
        swallowed(log, "marketdata.refresh_batch", exc,
                  "batched refresh %s of %d symbol(s) failed: %s", tf, len(loaded), exc,
                  exc_info=True)
        return {}
    results = {}
    for s, frame in frames.items():
        try:
            results[s] = _apply_incremental(
                s, tf, base_dir, loaded[s], _since(frame, lasts[s]),
                {"symbol": s, "timeframe": tf, "rows": 0, "added": 0, "batched": True})
        except Exception as exc:   # omitted: refresh_symbol and its guard take the pair
            swallowed(log, "marketdata.refresh_batch.apply", exc,
                      "batched merge %s/%s failed: %s", s, tf, exc, exc_info=True)
    return results


def _prefetch(symbols, tf: str, base_dir: str, *, state, force: bool, started: float,
              deadline_seconds) -> dict[str, dict]:
    """Batched results for one timeframe; {} with the layer off or on force."""
    if config.MARKETDATA_LAYER == "off" or force:
        return {}
    due = _due_pairs(symbols, tf, base_dir, state)   # so every chunk is full
    size = max(1, int(config.BATCH_FETCH_CHUNK_SIZE))
    results: dict[str, dict] = {}
    with router.asker_scope(Asker.BACKGROUND):
        for i in range(0, len(due), size):
            if deadline_seconds is not None and time.monotonic() - started >= deadline_seconds:
                break
            results.update(_refresh_timeframe_batch(
                due[i:i + size], tf, base_dir, state=state, force=force))
    return results


def _refresh_one(prefetched: dict, symbol: str, tf: str, base_dir: str, force: bool,
                 state) -> dict:
    return prefetched.get(symbol) or refresh_symbol(
        symbol, tf, base_dir=base_dir, force=force, state=state)


def _pause(r: dict, seconds: float) -> None:
    """Per-symbol pacing is pointless for a pair that cost no request of its own."""
    if not r.get("batched"):
        time.sleep(seconds)


def refresh_all(symbols, timeframes=TRAINING_TIMEFRAMES, base_dir: str = DATA_DIR,
                force: bool = False, sleep_seconds: float = 0.0,
                on_progress=None, state: dict = None,
                persist_state: bool = True, deadline_seconds: float = None) -> dict:
    """Refresh every (symbol, timeframe) pair. Never raises.

    deadline_seconds: once this many wall-clock seconds have elapsed since
    the call began, stop starting new refreshes and return what's done so
    far -- whatever pairs weren't reached simply carry their existing
    staleness into the next scheduled tick, nothing is lost or undone.
    None (the default) is unbounded, for scripts/tests that want a complete
    pass. The live background loop (market_data_refresh in
    commands/scanning.py) always passes one: an unbounded sweep is what let
    it run long enough, under a large stale backlog or a slow/rate-limited
    provider, to starve the Discord gateway heartbeat and drop the bot's
    connection.
    """
    symbols = spot_metals.cache_symbols(symbols)   # v109: refresh GC=F for XAUUSD, never XAUUSD
    timeframes = [timeframe_name(t) for t in timeframes]
    summary = {tf: {"full": 0, "incremental": 0, "fresh": 0, "failed": 0,
                    "added": 0} for tf in timeframes}
    failures = []
    if state is None:
        state = load_state() if persist_state else {}

    started = time.monotonic()
    deadline_hit = False
    for tf in timeframes:
        if deadline_hit:
            break
        prefetched = _prefetch(symbols, tf, base_dir, state=state, force=force,
                               started=started, deadline_seconds=deadline_seconds)
        for symbol in symbols:
            if deadline_seconds is not None and time.monotonic() - started >= deadline_seconds:
                deadline_hit = True
                break
            try:
                r = _refresh_one(prefetched, symbol, tf, base_dir, force, state)
            except Exception as exc:      # belt-and-braces: loop must survive
                swallowed(log, "marketdata.refresh_all.pair", exc, "refresh %s/%s crashed: %s",
                          symbol, tf, exc, exc_info=True)
                r = {"symbol": symbol, "timeframe": tf, "status": "failed",
                     "rows": 0, "added": 0, "error": str(exc)[:200]}
            bucket = summary[tf]
            bucket[r["status"]] = bucket.get(r["status"], 0) + 1
            bucket["added"] += r.get("added", 0)
            if r["status"] == "failed":
                failures.append((symbol, tf, r.get("error", "")))
            _record(state, symbol, tf, r, base_dir)
            if on_progress:
                try:
                    on_progress(r)
                except Exception as exc:
                    swallowed(log, "marketdata.refresh_all.on_progress", exc, level=logging.DEBUG)
            if sleep_seconds and r["status"] not in ("fresh", "skipped"):
                _pause(r, sleep_seconds)

    if persist_state:
        save_state(state)
    return {"summary": summary, "failures": failures, "state": state,
            "deadline_hit": deadline_hit}


def pending_gaps(state: dict = None) -> list:
    """Pairs whose last attempt failed -- what the loop keeps retrying."""
    state = load_state() if state is None else state
    return [(k.split("|")[0], k.split("|")[1], rec.get("fail_count", 0),
             rec.get("last_error", ""))
            for k, rec in sorted(state.items())
            if rec.get("last_status") == "failed"]


def summary_line(result: dict) -> str:
    """One-line log summary of a refresh_all result."""
    parts = []
    for tf, s in result["summary"].items():
        touched = s["full"] + s["incremental"]
        if touched or s["failed"]:
            parts.append(f"{tf}: {touched} updated (+{s['added']} bars)"
                         + (f", {s['failed']} failed" if s["failed"] else ""))
    return "; ".join(parts) if parts else "all timeframes already fresh"
