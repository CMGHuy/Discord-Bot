"""Cache-first, bounded data acquisition helpers for scanning."""
import logging
import multiprocessing
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .scan_run import ScanProgress

from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, wait as _futures_wait
from datetime import date, datetime, timezone
from functools import partial

from swingbot import config
from swingbot.core.infra.logsetup import scan_context, scan_id_var, with_current_context
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.swallowed import swallowed
# `get_current_price` is re-exported: scan_run.py calls it as
# `fetch.get_current_price`, so it is used even though nothing here calls it.
from swingbot.core.marketdata.data import get_current_price  # noqa: F401
from swingbot.core.marketdata.data import (
    get_current_price_batch, get_daily_data, get_daily_data_batch, price_batch_quote_times,
    price_batch_sources,
)
from swingbot.core.marketdata import data_refresh, data_store, spot_metals, universe
from swingbot.core.marketdata import daily_delta, freshness_dates, yf_safe
from swingbot.core.marketdata.history_splice import splice_cached_history
from swingbot.core.marketdata.providers.base import (
    PRICE_SOURCES, SOURCE_CACHE, SOURCE_STALE,
)
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.marketdata.ticker_utils import candidate_symbols

from . import async_shadow, fetch_async, runstate


log = logging.getLogger(__name__)

#: v106 soak telemetry for the current scan, reset by reset_fetch_stats()
#: at scan start and read into the telemetry row at scan end.
#: cold_fetch_s: wall time of each get_daily_data_batch call, timed INSIDE
#: the worker (the call itself, not process spawn). price_sources: which
#: provider answered each ticker of the live-price batch ("none" = no price).
#: v260: `cache` = served by the shared layer without a fetch in this call,
#: `stale` = the last-good fallback; `none` = no price at all.
_fetch_stats: dict = {"cold_fetch_s": [], "price_sources": {}}
_PRICE_SOURCE_KEYS = PRICE_SOURCES + (SOURCE_CACHE, SOURCE_STALE, "none")


def reset_fetch_stats() -> None:
    _fetch_stats["cold_fetch_s"] = []
    _fetch_stats["price_sources"] = dict.fromkeys(_PRICE_SOURCE_KEYS, 0)


def fetch_stats() -> dict:
    return {"cold_fetch_s": list(_fetch_stats["cold_fetch_s"]),
            "price_sources": dict(_fetch_stats["price_sources"])}


#: v262: ages (s) of the last _fetch_live_prices call's timestamped quotes, for
#: quotes.summary. A quote with no time has unknown age and is left out here
#: (the freshness rules count it stale, V262-15).
_last_quote_ages: list = []


def live_quote_ages() -> list:
    return list(_last_quote_ages)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment) -> str | None:
    return moment.isoformat() if moment is not None else None


def _take_quote_times(sources: dict) -> dict:
    """Pops the worker's {ticker: iso | None} quote times (v262) and parses them."""
    raw = sources.pop("__quote_at__", None) or {}
    return {t: datetime.fromisoformat(v) if v else None for t, v in raw.items()}


def _ages(times: dict, now: datetime) -> list:
    """Seconds since each timestamped quote, clamped at 0; unknown times skipped."""
    return [max(0.0, (now - ts).total_seconds()) for ts in times.values() if ts is not None]


def _timed_daily_batch(tickers: list, period: str) -> tuple:
    """Worker body for a cold chunk: the batch plus its own wall time."""
    started = time.monotonic()
    frames = get_daily_data_batch(tickers, period)
    return frames, round(time.monotonic() - started, 3)


def _cold_chunk(chunk: list, period: str, timeout: int) -> dict:
    """One bounded cold batch; records its in-worker wall time when it ran.

    v262: with MARKETDATA_ASYNC=on the batch takes the async path instead
    (Alpaca on md_loop, yfinance for the rest in a spawned process). Every
    cold batch of the scan passes here -- the crawl, the delta chunk's
    failure fallback and both _fetch_frames sites -- so this is the one
    routing point for them."""
    if fetch_async.async_on():
        return _async_cold_chunk(chunk, period)
    result, elapsed = _run_bounded(
        _timed_daily_batch, (chunk, period), timeout,
        label=f"Crawl: cold-fetch batch of {len(chunk)} ticker(s)") or ({}, None)
    if elapsed is not None:
        _fetch_stats["cold_fetch_s"].append(elapsed)
    return result or {}


def _async_cold_chunk(chunk: list, period: str) -> dict:
    """v262: one cold batch through fetch_async.daily_frames, timed in this
    thread (there is no spawn to leave out of the figure)."""
    started = time.monotonic()
    try:
        frames = fetch_async.daily_frames(chunk, period)
    except Exception as exc:  # _run_bounded's catch-all: a failed batch is empty, never a dead scan
        swallowed(log, "scan.async_cold_chunk", exc,
                  "Crawl: async cold-fetch batch of %d ticker(s) failed: %s", len(chunk), exc,
                  level=logging.ERROR, exc_info=True)
        return {}
    _fetch_stats["cold_fetch_s"].append(round(time.monotonic() - started, 3))
    return frames or {}


def _price_batch_with_sources(tickers: list) -> tuple:
    """Worker body for a live-price chunk: the prices plus which provider
    answered each -- the router's record lives in this worker process, so it
    has to travel back with the result.

    v171: the worker's D9 counter rows ride back under sources["__counts__"]
    -- this process exits after the call.
    v260: the label is the layer Entry's (price_batch_sources, same thread as
    the pricing call); the router's record only when no label was recorded
    (MARKETDATA_LAYER=off).
    v262: each priced ticker's quote time (ISO, None = unknown age) rides back
    under sources["__quote_at__"]."""
    from swingbot.core.marketdata.providers import router
    from swingbot.core.marketdata.shared import counters
    prices = get_current_price_batch(tickers)
    labels = price_batch_sources()
    sources = {t: labels.get(t) or router.last_source(t) or "none" for t in prices}
    times = price_batch_quote_times()
    sources["__quote_at__"] = {t: _iso(times.get(t)) for t in prices}
    sources["__counts__"] = counters.snapshot_and_clear()
    return prices, sources


def _merge_worker_counts(sources: dict) -> None:
    from swingbot.core.marketdata.shared import counters
    counters.merge(sources.pop("__counts__", []))


def _record_price_sources(chunk: list, sources: dict) -> None:
    counts = _fetch_stats["price_sources"]
    for ticker in chunk:
        key = sources.get(ticker, "none")
        bucket = key if key in _PRICE_SOURCE_KEYS else "none"
        counts[bucket] = counts.get(bucket, 0) + 1


def _sync_live_chunk(chunk: list, timeout: int) -> tuple:
    """One live-price chunk in the spawned worker (today's path)."""
    result, sources = _run_bounded(
        _price_batch_with_sources, (chunk,), timeout,
        label=f"Crawl: live-price batch of {len(chunk)} ticker(s)") or ({}, {})
    _merge_worker_counts(sources)
    return result or {}, sources, _take_quote_times(sources)


def _async_live_chunk(chunk: list, timeout: int) -> tuple:
    """v262: the non-spot tickers on the async path (this thread, md_loop for
    Alpaca); spot keeps the spawned worker, since a spot quote can reach
    yfinance in-process."""
    spot, plain = spot_metals.split_spot(chunk)
    try:
        prices, sources, times = (dict(part) for part in fetch_async.live_prices(plain))
    except Exception as exc:  # _run_bounded's catch-all: a failed chunk is unpriced, never a dead scan
        swallowed(log, "scan.async_live_chunk", exc,
                  "Crawl: async live-price batch of %d ticker(s) failed: %s", len(plain), exc,
                  level=logging.ERROR, exc_info=True)
        prices, sources, times = {}, {}, {}
    if spot:
        more = _sync_live_chunk(spot, timeout)
        for into, part in zip((prices, sources, times), more):
            into.update(part)
    return prices, sources, times


def _live_chunk(chunk: list, timeout: int) -> tuple:
    """(prices, {ticker: label}, {ticker: quote time}) for one chunk; the path
    is chosen per chunk, so a mid-scan sync fallback applies at once."""
    if fetch_async.async_on():
        return _async_live_chunk(chunk, timeout)
    return _sync_live_chunk(chunk, timeout)


def _shadow_points(result: dict, labels: dict, times: dict) -> dict:
    """v262 shadow: one chunk's served quotes as comparator points (price, label,
    served time); {} unless MARKETDATA_ASYNC=shadow. Deleted by V262-26."""
    if not fetch_async.shadow_on():
        return {}
    return {t: async_shadow.QuotePoint(float(p), labels.get(t), times.get(t), None)
            for t, p in result.items()}


class LRUFrames(OrderedDict):
    """Frame store with an explicit capacity for one complete scan.

    The crawl passes ``max_frames=len(tickers)``. A scan must retain every
    fetched frame: an eviction would otherwise look like a data failure to
    later analysis and open-trade monitoring.

    get() is overridden alongside __getitem__: CPython's dict.get() calls
    into the C-level hash table directly and does NOT dispatch through a
    subclass's __getitem__ override, and this module reads frames almost
    exclusively via `fresh_data.get(ticker)`, never `fresh_data[ticker]` --
    without this override, recency would only ever update on insert, and
    eviction would silently degrade to FIFO instead of LRU."""
    def __init__(self, max_frames: int = 200):
        super().__init__()
        self.max_frames = max_frames

    def __getitem__(self, key):
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value

    def get(self, key, default=None):
        if key in self:
            return self[key]
        return default

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > self.max_frames:
            self.popitem(last=False)
def _chunked(items: list, size: int) -> list:
    """Splits `items` into consecutive slices of at most `size` each."""
    size = max(1, int(size))
    return [items[i:i + size] for i in range(0, len(items), size)]


# E47 follow-up, confirmed live on production 2026-08-25: the default
# ProcessPoolExecutor start method on Linux is 'fork', which clones the
# parent's entire memory -- including yfinance 0.2.66's process-wide
# singleton curl_cffi session (libcurl/OpenSSL handles, connection state,
# internal locks) the instant it has been touched even once by the parent
# (any earlier _fetch_one_ticker/get_current_price call, or the background
# market_data_refresh loop, all running in this same long-lived process).
# libcurl and OpenSSL are not fork-safe once used -- glibc's own malloc
# arena locks aren't guaranteed safe across fork() either when other
# threads are alive, and this process always has some (asyncio's default
# to_thread executor, map_tickers' ThreadPoolExecutor). Every worker forked
# after that point crashed on startup with a libc.so.6 segfault (`dmesg`:
# identical faulting address/instruction pointer every time), which
# concurrent.futures surfaces as BrokenProcessPool ("A process in the
# process pool was terminated abruptly") -- not the timeout-kill path
# below, a completely different failure that happened to look similar in
# the logs. With v55's batched fetch (one fork per whole chunk, not per
# ticker) a single crashed fork now fails 10-15+ tickers at once, which is
# what pushed E47's data_fail_frac over the 20% kill-switch threshold on
# every single scan. 'spawn' starts each worker as a brand-new interpreter
# with no inherited C-level state, eliminating the hazard at the root
# instead of chasing it fork-by-fork; the extra ~1-2s interpreter startup
# per chunk is cheap against COLD_FETCH_TIMEOUT_SECONDS' 180s budget. This
# is a no-op on Windows dev machines, which only ever had 'spawn' to begin
# with (no fork() at all) -- exactly why this never reproduced off Linux.
_SPAWN_CTX = multiprocessing.get_context("spawn")


def _counted_call(scan_id: str, fn, *args):
    """Run fn(*args) and return (result, the swallowed counts it produced).

    _run_bounded submits this in place of fn (v148 O5). A spawned child starts
    with an empty swallowed counter, so its snapshot() is exactly that child's
    delta, carried back with the result the way price_sources already is. Run
    in the parent process -- the in-process fake pools in tests/scanning/ --
    the counts already landed in the parent's own counter, so it returns {}
    rather than count them twice. Module-level so spawn can pickle it.

    v261: the child starts with every contextvar at its default, so the
    parent's scan id travels as the first argument and fn runs under it; the
    parent path leaves the var alone because it is already set there.
    """
    if multiprocessing.parent_process() is None:
        return fn(*args), {}
    with scan_context(scan_id):
        result = fn(*args)
    return result, swallowed_mod.snapshot()


def _run_bounded(fn, args: tuple, timeout_seconds: float, label: str):
    """Runs fn(*args) in a single-process pool with a hard wall-clock
    budget. Returns fn's result, or None if the budget is exceeded (or fn
    itself raised).

    A PROCESS, not a thread -- two independent reasons stacked on top of
    each other. First, the pinned yfinance 0.2.66 builds download() on a
    shared, non-reentrant module global (_DFS); a separate process has its
    own interpreter and memory, so nothing here can ever race a concurrent
    caller's _DFS the way a ThreadPoolExecutor once did (see this module's
    own docstring -- two real watchlist tickers once had their price data
    swapped this way). Second -- why the budget exists at all -- a stalled
    DNS lookup or a fork-inherited lock can wedge a worker past whatever
    timeout `fn` itself was given, with no exception and no CPU use; only a
    killed OS process is a reliable ceiling. Confirmed live on production
    2026-08-24: a single stuck cold fetch froze session_scan, and every
    tick behind it, for 2+ hours (d251cef fixed this for the per-ticker
    pool it used to bound; this helper generalizes that same wait-then-kill
    mechanism to one future per batched call instead of one per ticker).

    mp_context=_SPAWN_CTX (E47 follow-up, 2026-08-25): see that constant's
    own comment -- 'fork' (the Linux default) crashes on startup here.

    shutdown(wait=False) alone only cancels futures that never started --
    it does not stop one mid-flight, so a still-running worker is force-
    killed outright.

    v148 O5: fn runs inside _counted_call, which hands back (result, the
    child's swallowed counts). Those counts are merged here on success only:
    a raising or killed child loses its own counts (its log lines remain),
    and both failure paths below are counted under "scan.run_bounded" in
    this, the parent, process. The return shape is unchanged for every
    caller -- fn's own result, or None. v261 also passes the parent's
    scan_id_var, so the child's log lines and events carry the scan id.
    """
    with ProcessPoolExecutor(max_workers=1, mp_context=_SPAWN_CTX) as pool:
        future = pool.submit(_counted_call, scan_id_var.get(), fn, *args)
        done, _ = _futures_wait([future], timeout=timeout_seconds)
        if future in done:
            try:
                result, counts = future.result()
            except Exception as exc:
                swallowed(log, "scan.run_bounded", exc, "%s failed: %s", label, exc,
                          level=logging.ERROR, exc_info=True)
                return None
            swallowed_mod.merge(counts)
            return result
        swallowed(log, "scan.run_bounded", TimeoutError(label),
                  "%s did not finish within %ss -- killing the worker process and "
                  "treating this as a failed fetch", label, timeout_seconds,
                  level=logging.ERROR)
        for proc in pool._processes.values():
            proc.kill()
        # wait=True (v56, was False): confirmed live on production 2026-08-24
        # that wait=False lets this function return with the pool's manager
        # thread still alive in the background -- unjoined, since Executor's
        # own __exit__ shutdown(wait=True) call on the way out of the `with`
        # block is a no-op by then (this shutdown() already cleared
        # _executor_manager_thread/_processes to None, which is exactly what
        # that second call's own guards check). A NEW ProcessPoolExecutor
        # created by the very next _run_bounded call then fork()s while that
        # orphaned thread is still running -- and every subsequent call that
        # scan pass failed instantly with "process ... terminated abruptly"
        # (15 tickers' cold-fetch fallback, the live-price batch, and the
        # sector-ETF fetch all failed in the same few seconds). The worker
        # is already SIGKILLed above, so the manager thread notices via its
        # sentinel almost immediately -- wait=True here joins that thread
        # before returning, so it can no longer be alive at the next call's
        # fork() point. This is NOT the same risk shutdown()'s wait=True
        # normally carries (blocking on a live, possibly-still-hung worker):
        # that worker is already dead.
        pool.shutdown(wait=True, cancel_futures=True)
        return None


def _fetch_one_ticker(ticker: str) -> tuple:
    """Single-ticker fetch, module-level so it stays picklable for
    _run_bounded(). No longer the primary cold-fetch path (v55:
    _fetch_cold_frames batches instead) -- kept as the candidate_symbols()-
    aliasing fallback for a ticker whose batch slice came back empty, since
    a batched get_daily_data_batch() call only ever tries a ticker's
    literal symbol.

    Returns (ticker, DataFrame|None). Never raises -- a worker that raised
    would surface as a BrokenProcessPool and take down whatever else
    _run_bounded is protecting alongside it.
    """
    try:
        return ticker, get_daily_data(ticker, period=config.DEFAULT_HISTORY_PERIOD)
    except Exception as exc:
        swallowed(log, "scan.fetch_one_ticker", exc, "Crawl: error fetching data for %s: %s",
                  ticker, exc, level=logging.ERROR, exc_info=True)
        return ticker, None


def _with_cached_depth(ticker: str, live):
    """A cold ticker's live frame is shallow (Alpaca reaches back to 2016, a
    2y period to 2y) while its STALE cache file still holds the full archive.
    Splice the cache's older bars under the live frame (live wins on overlap,
    nothing after the live frame's first bar is taken from the cache, the
    partial today bar stays last) so levels/long-horizon strategies see the
    same depth as the cache-first path. Any cache problem -> the live frame."""
    if live is None:
        return None
    try:
        cached = data_store.load_normalized(ticker, "daily")
        return splice_cached_history(live, cached, ticker)
    except Exception as exc:
        swallowed(log, "scan.with_cached_depth", exc, "Crawl: cache splice skipped for %s (%s)",
                  ticker, exc, level=logging.DEBUG)
        return live


def _fetch_cold_frames(tickers: list, progress: "ScanProgress" = None) -> list:
    """v55: fetch the cache misses via batched, chunked, bounded calls.

    Every cold ticker -- any count -- goes through one or more batched
    get_daily_data_batch() calls (BATCH_FETCH_CHUNK_SIZE tickers per call,
    default covers today's whole watchlist in one chunk) instead of a
    per-ticker call. Each chunk runs through _run_bounded(), so a stalled
    chunk is killed and treated as a failed fetch for every ticker in it
    rather than wedging the crawl -- COLD_FETCH_TIMEOUT_SECONDS now bounds
    one batched chunk instead of one ticker's fetch.

    A ticker absent from its chunk's batch result (the whole chunk failed,
    or just that ticker's own slice was empty) falls back to the single-
    ticker _fetch_one_ticker(), which -- unlike the batch path -- also
    tries candidate_symbols() aliasing. In steady state this remainder is
    empty or near-empty.

    Returns order-preserving (ticker, DataFrame|None) pairs -- the same
    contract this function has always had.
    """
    if not tickers:
        return []

    period = config.DEFAULT_HISTORY_PERIOD
    chunk_size = int(getattr(config, "BATCH_FETCH_CHUNK_SIZE", 100))
    timeout = int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180))
    resolved: dict = {}
    remainder: list = []

    for chunk in _chunked(tickers, chunk_size):
        if runstate.is_stop_requested():
            if progress is not None:
                progress.stopped = True
            break
        result = _cold_chunk(chunk, period, timeout)
        for ticker in chunk:
            if ticker in result:
                resolved[ticker] = result[ticker]
            else:
                remainder.append(ticker)
        if progress is not None:
            progress.done += len(chunk)
            progress.current_ticker = chunk[-1]

    for ticker in remainder:
        if runstate.is_stop_requested():
            if progress is not None:
                progress.stopped = True
            break
        _, df = _run_bounded(
            _fetch_one_ticker, (ticker,), timeout,
            label=f"Crawl: cold-fetch fallback for {ticker}") or (ticker, None)
        resolved[ticker] = df

    return [(t, _with_cached_depth(t, resolved.get(t))) for t in tickers]


def _spot_daily_worker(ticker: str, period: str) -> tuple:
    """v109 worker body for one spot symbol: its spot-scaled frame, or None
    plus the reason the router recorded -- that record lives in this worker
    process, so it travels back with the result (the same shape as
    _price_batch_with_sources)."""
    from swingbot.core.marketdata.providers import router
    df = get_daily_data_batch([ticker], period).get(ticker)
    if df is not None:
        return df, ""
    return None, router.spot_miss_reason(ticker) or "no spot frame"


def _log_spot_outcome(ticker: str, df, reason: str) -> None:
    """The scan's one line per spot symbol: the ratio its levels are drawn at
    (so an alert reconciles with the futures chart), or why it was skipped."""
    if df is None:
        log.info("%s: skipping new-signal scan -- spot quote unavailable (%s)", ticker, reason)
        return
    a = df.attrs
    log.info("%s: spot ratio %.5f (spot %.2f / %s %.2f)", ticker, a["spot_ratio"],
             a["spot_price"], a["spot_underlying"], a["futures_price"])


def _crawl_spot(tickers: list, progress: "ScanProgress" = None) -> dict:
    """v109: spot metals skip the disk cache (a scaled frame is never cached)
    and the cold path's single-ticker fallback (candidate_symbols() would
    alias XAUUSD to UNSCALED GC=F). One bounded worker per symbol; the
    outcome is logged here, in the scan's own process. A skipped symbol is
    simply absent -- _scan_one's existing "no frame" path, never futures."""
    period = config.DEFAULT_HISTORY_PERIOD
    timeout = int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180))
    out: dict = {}
    for ticker in tickers:
        if runstate.is_stop_requested():
            break
        df, reason = _run_bounded(
            _spot_daily_worker, (ticker, period), timeout,
            label=f"Crawl: spot fetch for {ticker}") or (None, "spot fetch failed or timed out")
        _log_spot_outcome(ticker, df, reason)
        if df is not None:
            out[ticker] = df
        if progress is not None:
            progress.done += 1
            progress.current_ticker = ticker
    return out


def _delta_provider_worker(op: str, tickers: list[str], start: date | None, end: date | None,
                           basis: str, asker_name: str) -> tuple[dict, list, float]:
    """v171 D3 worker body: one provider call for the delta crawl ("window" or
    "full"), at the asker's budget tier. A deferred budget is a miss ({}).
    The worker's D9 counter rows and its own wall time ride back with the
    frames -- this process exits after the call."""
    from swingbot.core.marketdata.providers import router
    started = time.monotonic()
    with router.asker_scope(Asker[asker_name]):
        try:
            if op == "full":
                frames = daily_delta.provider_full(tickers, basis)
            else:
                frames = daily_delta.provider_window(tickers, start, end, basis)
        except yf_safe.BudgetDeferred as exc:
            log.info("Crawl: delta %s (%s) deferred (%s)", op, basis, exc)
            frames = {}
    return frames or {}, counters.snapshot_and_clear(), round(time.monotonic() - started, 3)


def _bounded_delta_call(op: str, tickers, start: date | None, end: date | None,
                        basis: str) -> dict:
    """One delta provider call in a bounded worker. A timed-out or failed
    worker is {} -- delta_update's miss: a warm symbol keeps its cached
    frame, a cold one is absent this scan. Only `full` calls are recorded as
    cold-fetch time, so that telemetry keeps its meaning."""
    timeout = int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180))
    tickers = list(tickers)
    got = _run_bounded(
        _delta_provider_worker, (op, tickers, start, end, basis, Asker.SCAN.name), timeout,
        label=f"Crawl: delta {op} ({basis}) for {len(tickers)} ticker(s)")
    if got is None:
        return {}
    frames, rows, elapsed = got
    counters.merge(rows)
    if op == "full":
        _fetch_stats["cold_fetch_s"].append(elapsed)
    return frames or {}


def _async_alpaca_basis(basis: str) -> bool:
    """v262: the alpaca-all basis takes the async path; the yfinance basis
    keeps the spawned worker (yfinance never runs in this process)."""
    return basis == daily_delta.BASIS_ALPACA and fetch_async.async_on()


def _delta_window_fetch(tickers, start: date, end: date, basis: str) -> dict:
    if _async_alpaca_basis(basis):
        return fetch_async.delta_window(list(tickers), start, end)
    return _bounded_delta_call("window", tickers, start, end, basis)


def _async_delta_full(tickers) -> dict:
    """The full fetch on the async path, timed like _bounded_delta_call's."""
    started = time.monotonic()
    frames = fetch_async.delta_full(list(tickers))
    _fetch_stats["cold_fetch_s"].append(round(time.monotonic() - started, 3))
    return frames


def _delta_full_fetch(tickers, basis: str) -> dict:
    if _async_alpaca_basis(basis):
        return _async_delta_full(tickers)
    return _bounded_delta_call("full", tickers, None, None, basis)


def _delta_chunk(chunk: list, progress: "ScanProgress" = None) -> dict:
    """One chunk through daily_delta.delta_update, keyed by the caller's
    ticker strings. A raising chunk degrades to today's cold path (which
    keeps its own progress), never to missing frames."""
    try:
        got = daily_delta.delta_update(chunk, asker=Asker.SCAN, fetch_window=_delta_window_fetch,
                                       fetch_full=_delta_full_fetch)
    except Exception as exc:
        swallowed(log, "scan.fetch.delta_chunk", exc,
                  "Crawl (delta): chunk of %d ticker(s) failed -- falling back to the cold path",
                  len(chunk), level=logging.ERROR, exc_info=True)
        return {t: df for t, df in _fetch_cold_frames(chunk, progress) if df is not None}
    if progress is not None:
        progress.done += len(chunk)
        progress.current_ticker = chunk[-1]
    out = {}
    as_of = daily_delta._today_ny()
    for ticker in chunk:
        df = got.get(str(ticker).upper().strip())
        if df is not None:
            _warn_if_stale(ticker, df, as_of)
            out[ticker] = df
    return out


def _warn_if_stale(ticker: str, df, as_of: date) -> None:
    """A window miss serves the cached frame with no age limit (D3); say so
    when its last bar misses a session it should hold. The scan guard (v271)
    acts on the same verdict."""
    if df.empty or df.attrs.get("source"):
        return
    hit = freshness_dates.stale_dates(ticker, df, as_of)
    if hit:
        last, expected = hit
        log.warning("Crawl (delta): %s served from cache with last bar %s, older than the expected "
                    "session %s -- the window fetch missed", ticker, last, expected)


def _needs_alias(ticker: str) -> bool:
    """True when the literal symbol may not be the instrument (SPX, BTC,
    EURUSD...): only the legacy path tries candidate_symbols() aliases, and
    the delta caches must never hold another instrument's bars."""
    return len(candidate_symbols(ticker)) > 1


def _crawl_aliased(tickers: list, progress: "ScanProgress" = None) -> dict:
    """Aliased tickers take exactly the flag-off route: the fresh
    market_data/daily cache, else today's cold path with its alias fallback."""
    out, cold = {}, []
    for ticker in tickers:
        df = _load_cached_daily(ticker)
        if df is None:
            cold.append(ticker)
            continue
        out[ticker] = df
        if progress is not None:
            progress.done += 1
            progress.current_ticker = ticker
    for ticker, df in (_fetch_cold_frames(cold, progress) if cold else []):
        if df is not None:
            out[ticker] = df
    return out


def _crawl_delta(tickers: list[str], progress: "ScanProgress" = None) -> dict:
    """v171 D3 crawl (DAILY_DELTA_FETCH on): the two single-basis daily caches
    brought up to date by one batched window per basis, provider calls in
    bounded workers, the splice and the write-back of cold frames in this
    process. Spot metals keep _crawl_spot. A frame carrying attrs["source"]
    came from a full fetch this scan (cold-fetched); a delta-served frame has
    no attrs, so the scan counts it as cache."""
    results = LRUFrames(max_frames=len(tickers))
    started = time.monotonic()
    spot, plain = spot_metals.split_spot(tickers)
    aliased = [t for t in plain if _needs_alias(t)]
    chunk_size = int(getattr(config, "BATCH_FETCH_CHUNK_SIZE", 100))
    jobs = [partial(_delta_chunk, chunk, progress)
            for chunk in _chunked([t for t in plain if t not in aliased], chunk_size)]
    jobs.append(partial(_crawl_aliased, aliased, progress))
    for job in jobs:
        if runstate.is_stop_requested():
            log.info("Crawl (delta): stop requested -- ending early (%d/%d ticker(s) resolved so far)",
                     len(results), len(tickers))
            if progress is not None:
                progress.stopped = True
            return results
        results.update(job())
    cold = sum(1 for df in results.values() if df.attrs.get("source"))
    results.update(_crawl_spot(spot, progress))
    log.info("Crawl (delta) complete in %.1fs: %d/%d ticker(s) resolved (%d cold-fetched)",
             time.monotonic() - started, len(results), len(tickers), cold)
    return results


def _load_cached_daily(ticker: str):
    """v47: today's daily bar from market_data/daily/{TICKER}.csv, or None.

    None means "cold" -- missing, stale, or unreadable -- and the caller
    fetches it instead. `market_data_refresh` (commands/scanning.py) already
    keeps this cache warm for exactly load_watchlist(), so in steady state this
    is the path every ticker takes and the scan makes no network calls at all.

    Staleness reuses data_refresh.is_stale() rather than reimplementing it: it
    already handles "file missing" and takes an explicit max_age_hours, so the
    scan's freshness bar (SCAN_CACHE_MAX_AGE_HOURS, 6h) stays independent of
    the background loop's own 12h daily refetch cadence.
    """
    try:
        if data_refresh.is_stale(ticker, "daily",
                                 max_age_hours=config.SCAN_CACHE_MAX_AGE_HOURS,
                                 date_check=True):
            return None
        return data_store.load_normalized(ticker, "daily")
    except Exception as exc:
        swallowed(log, "scan.load_cached_daily", exc,
                  "Crawl: cache lookup failed for %s (%s) -- treating as cold", ticker, exc,
                  level=logging.DEBUG)
        return None


def _crawl_latest_data(tickers: list, progress: "ScanProgress" = None) -> dict:
    """
    Phase 1 of every scan: fetches the latest daily OHLCV data for every
    ticker in `tickers` BEFORE any analysis runs. This is the only place
    a scan fetches price data from -- build_level_map(), build_scenarios(),
    confidence scoring, etc. downstream never fetch anything themselves,
    they only ever see what this function already pulled fresh.

    v47: cache-first. A ticker whose market_data/daily/{TICKER}.csv is
    present and fresher than SCAN_CACHE_MAX_AGE_HOURS is served from disk and
    never reaches the fetch path at all -- `market_data_refresh` already keeps
    that cache warm for exactly load_watchlist(), so in steady state the whole
    crawl costs no network. Only genuine misses (the "cold" list) are fetched,
    and everything below is about them.

    Cold tickers are fetched ONE AT A TIME, sequentially -- deliberately NOT a
    concurrent thread pool. This used to run through a bounded
    ThreadPoolExecutor for speed, but yfinance's `download()` (which
    get_daily_data() calls) is built on a shared module-level global
    (`_DFS`) that earlier yfinance releases -- including 0.2.66, the
    version this project is pinned to -- write to non-reentrantly; the
    upstream fix ("Make yf.download() reentrant by removing shared
    module globals", yfinance changelog 1.4.0) only landed in the 1.x
    line, a major-version jump this project deliberately hasn't taken
    (see requirements.txt's pinning rationale). Calling it from several
    threads at once let two different tickers' downloads clobber each
    other's data mid-flight: two real watchlist tickers scanned 2 seconds
    apart in the same concurrent batch were once logged as open trades
    with byte-identical entry/stop/target/confidence values -- one
    ticker's real price data got attributed to the other. Sequential
    fetching is slower for a large watchlist, but for a paper-trading
    bot that posts real alerts and logs real trade records, correctness
    beats speed here -- this can be revisited if/when yfinance is
    upgraded past 1.4.0 and re-verified thread-safe.

    Returns {ticker: DataFrame} for tickers that fetched successfully.
    A ticker whose fetch failed is simply absent from the result (the
    caller logs and skips it downstream) -- one bad ticker never aborts
    the crawl for the rest of the watchlist.

    Checks runstate.is_stop_requested() once per ticker and ends the crawl early
    (returning whatever was fetched so far) if a stop was requested --
    see the module-level _STOP_FILE docstring above for why this is
    file-based and only checked at per-ticker checkpoints, not instant.

    v171: with DAILY_DELTA_FETCH on, `_crawl_delta` replaces everything below
    (two single-basis caches plus a batched window; cold frames written back).
    """
    if progress is not None:
        progress.stage = "crawling data"
        progress.total = len(tickers)
        progress.done = 0
        progress.current_ticker = None
    if config.DAILY_DELTA_FETCH:
        return _crawl_delta(tickers, progress)

    results = LRUFrames(max_frames=len(tickers))
    started = time.monotonic()

    spot, plain = spot_metals.split_spot(tickers)
    cold = []
    warm = 0
    for ticker in plain:
        if runstate.is_stop_requested():
            log.info("Crawl: stop requested -- ending early (%d/%d ticker(s) resolved so far)",
                      len(results), len(tickers))
            if progress is not None:
                progress.stopped = True
            return results
        df = _load_cached_daily(ticker)
        if df is not None:
            results[ticker] = df
            warm += 1
            if progress is not None:
                progress.done += 1
                progress.current_ticker = ticker
            continue
        cold.append(ticker)

    for ticker, df in _fetch_cold_frames(cold, progress):
        if df is not None:
            results[ticker] = df
    results.update(_crawl_spot(spot, progress))

    elapsed = time.monotonic() - started
    log.info("Crawl complete in %.1fs: %d/%d ticker(s) resolved (%d from cache, %d fetched)",
              elapsed, len(results), len(tickers), warm, len(cold))
    return results


SHORT_CRAWL_CHUNK = 20


def _crawl_bounded(symbols, *, max_symbols: int, budget_s: float,
                   chunk: int = SHORT_CRAWL_CHUNK, clock=time.monotonic) -> tuple[dict, str | None]:
    """V118-4: cache-first crawl of the SHORT extra lane's symbols, bounded.

    At most `max_symbols` are queued, resolved `chunk` at a time through the
    same `_crawl_latest_data` the base scan uses (cache first, then the bounded
    cold pool), and the deadline is checked BETWEEN chunks. A spent budget, a
    stop request or a failed chunk ends only this queue and is named in the
    returned reason ("budget_exhausted" / "stopped" / "fetch_failed", else
    None); frames already resolved are kept. Never reorders or touches the base
    crawl -- the caller runs it after the base alerts were sent.
    """
    queue = list(symbols)[:max(0, int(max_symbols))]
    deadline = clock() + budget_s
    frames: dict = {}
    for batch in _chunked(queue, chunk):
        if runstate.is_stop_requested():
            return frames, "stopped"
        if clock() >= deadline:
            log.info("SHORT crawl: budget spent -- %d/%d symbol(s) resolved", len(frames), len(queue))
            return frames, "budget_exhausted"
        try:
            frames.update(_crawl_latest_data(batch, None))
        except Exception as exc:
            swallowed(log, "scan.crawl_bounded", exc,
                      "SHORT crawl: chunk of %d failed -- ending the extra queue", len(batch),
                      exc_info=True)
            return frames, "fetch_failed"
    return frames, None


def _fetch_live_prices(tickers: list, progress: "ScanProgress" = None) -> dict:
    """v55: Phase 1b of every scan -- one batched live-price fetch (chunked)
    for the WHOLE watchlist, not just cold tickers: a warm daily-bar cache
    says nothing about today's live (incl. pre/post-market) price. Runs
    through the same bounded process pool as the cold OHLCV fetch
    (_run_bounded), so a stalled chunk can never hang the scan the way the
    old analyze-phase loop's unbounded per-ticker get_current_price() calls
    could -- LIVE_PRICE_TIMEOUT_SECONDS bounds one batched chunk.

    Returns {ticker: price} for tickers whose chunk resolved. A ticker
    absent from the result falls back to today's daily close in _scan_one,
    exactly as a live-price fetch failure has always degraded.

    v262: with MARKETDATA_ASYNC=on each chunk's non-spot tickers are priced on
    the async path (fetch_async.live_prices); the quote ages of the
    timestamped answers are kept for live_quote_ages().

    v262: in MARKETDATA_ASYNC=shadow the served quotes are handed to
    fetch_async.shadow_quotes after the last chunk (non-blocking).
    """
    _last_quote_ages.clear()
    if not tickers:
        return {}
    chunk_size = int(getattr(config, "BATCH_FETCH_CHUNK_SIZE", 100))
    timeout = int(getattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60))
    started = time.monotonic()
    prices: dict = {}
    points: dict = {}
    for chunk in _chunked(tickers, chunk_size):
        if runstate.is_stop_requested():
            if progress is not None:
                progress.stopped = True
            break
        result, sources, times = _live_chunk(chunk, timeout)
        points.update(_shadow_points(result, sources, times))
        _record_price_sources(chunk, sources)
        _last_quote_ages.extend(_ages(times, _utcnow()))
        if result:
            prices.update(result)
    fetch_async.shadow_quotes(points)   # v262: no-op unless shadow
    log.info("Live-price fetch complete in %.1fs: %d/%d ticker(s) resolved",
              time.monotonic() - started, len(prices), len(tickers))
    return prices


def _etf_symbol_of_sector() -> dict:
    """v34 Task 5 fix: the sector-name -> SPDR ETF symbol resolution,
    factored out so both `_sector_etfs_for_tickers` (which ETFs does this
    watchlist need fetched) and `_apply_sector_rs` (was THIS ticker's own
    sector ETF actually among the frames fetched this scan) share one
    mapping instead of each inverting etfs.json's {symbol: sector} on its
    own.

    Static-file lookup only, no network -- sp500.json's `sector` strings
    and etfs.json's `sector` strings come from the same GICS-style
    vocabulary (e.g. "Information Technology", "Financials"), so inverting
    the ETF file's {symbol: sector} into {sector: symbol} is enough to
    translate a ticker's sector into the SPDR ETF that tracks it, with no
    separate translation table to maintain.
    """
    etf_of_symbol = universe.sector_map("etfs")          # {ETF symbol: sector}
    return {sector: sym for sym, sector in etf_of_symbol.items()}


def _sector_etfs_for_tickers(tickers: list) -> tuple:
    """v34 Task 5: which sector ETFs does this watchlist touch?

    Returns (sector_of_ticker, needed_etf_symbols):
      - sector_of_ticker: {ticker: sector} for every ticker sp500.json
        knows about (its own universe file, not the watchlist -- unrelated
        tickers just won't be looked up). A ticker sp500.json doesn't have
        (delisted, newly added, ETF-only watchlist, ...) is simply absent
        -- the caller's `.get()` treats that the same as "unknown sector".
      - needed_etf_symbols: the distinct, sorted list of ETF symbols to
        fetch -- sorted only for deterministic test/log output, order
        carries no meaning downstream.
    """
    sector_of_ticker = universe.sector_map("sp500")
    etf_symbol_of_sector = _etf_symbol_of_sector()
    needed = sorted({
        etf_symbol_of_sector[sector_of_ticker[t]]
        for t in tickers
        if sector_of_ticker.get(t) in etf_symbol_of_sector
    })
    return sector_of_ticker, needed


def _fetch_frames(symbols: list) -> dict:
    """Cache-first resolution for a small side-list of symbols (sector ETFs,
    currently at most the 11 SPDR sector funds in etfs.json).

    v47: warm symbols come from market_data/daily/*.csv and cost no network;
    the cold remainder goes through _fetch_cold_frames, which batches this
    small a list (11 symbols) into a single call (v55). A symbol whose
    fetch fails is simply absent from the result, exactly like
    _crawl_latest_data."""
    frames = {}
    cold = []
    for symbol in symbols:
        df = _load_cached_daily(symbol)
        if df is not None:
            frames[symbol] = df
        else:
            cold.append(symbol)
    for symbol, df in _fetch_cold_frames(cold):
        if df is not None:
            frames[symbol] = df
    return frames


def _daily_frame_for(symbol: str):
    """v47: cache-first single-symbol daily frame, for the regime benchmark.

    Returns None on a cache miss whose fetch also failed -- callers already
    treat that as "unavailable this scan"."""
    df = _load_cached_daily(symbol)
    if df is not None:
        return df
    try:
        return _with_cached_depth(symbol, get_daily_data(symbol, period=config.DEFAULT_HISTORY_PERIOD))
    except Exception as exc:
        swallowed(log, "scan.daily_frame_for", exc, "Could not resolve daily frame for %s: %s",
                  symbol, exc, exc_info=True)
        return None


def map_tickers(fn, tickers: list, workers: int | None = None) -> list:
    """Order-preserving, error-isolated parallel map for the scan loop.
    The per-ticker work is pandas/numpy-heavy (releases the GIL in C) so
    threads give real speedup without multiprocessing's pickling pain.

    Unlike _crawl_latest_data (network-bound, kept strictly sequential --
    see that function's docstring for the yfinance thread-safety reason),
    this is for the ANALYZE phase only, which never touches yfinance --
    it's safe to parallelize.
    """
    n = workers if workers is not None else getattr(config, "SCAN_WORKERS", 4)

    def safe(t):
        try:
            return fn(t)
        except Exception as exc:
            swallowed(log, "scan.map_tickers", exc, "scan worker failed for %s", t,
                      level=logging.ERROR, exc_info=True)
            return None

    if n <= 1 or len(tickers) <= 1:
        return [safe(t) for t in tickers]
    # v111 audit: ThreadPoolExecutor threads start in an empty context, so
    # without the wrap every worker line would log scan id "-". Spawned
    # ProcessPoolExecutor children (_run_bounded, the cold fetch) cannot
    # inherit a ContextVar at all; their outcome is logged by this process.
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(with_current_context(safe), tickers))



