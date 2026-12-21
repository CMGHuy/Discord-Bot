"""v262: the scan's async market-data glue (index Contracts, V262-9).

The scan thread calls these. Alpaca requests run on md_loop (one asyncio loop
per process, never the Discord loop) through the router's and data's hooks,
so cache reads, leases, write-back, old-print handling, fallback labels and
counters stay one code path; only the network call is swapped. yfinance never
runs in this process on the async path: the router's yfinance fallback is
handed bounded callables that run top-level workers through
fetch._run_bounded (a spawned process). The bounded call lives here, in
scanning, so marketdata never imports scanning.

Spot metals are never priced here (a spot quote can reach yfinance in
process); fetch keeps sending them to the spawned worker.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from swingbot import config
from swingbot.core.marketdata import daily_delta, md_loop, spot_metals
from swingbot.core.marketdata.async_mode import effective_mode
from swingbot.core.marketdata.data import (
    get_current_price_batch, get_daily_data_batch, price_batch_quote_times, price_batch_sources)
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.providers.alpaca_provider import ROWS_PER_PAGE, symbols_per_request
from swingbot.core.marketdata.providers.base import SOURCE_ALPACA
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker
from swingbot.core.scanning import async_shadow

log = logging.getLogger(__name__)

#: {(loop generation, asker, key id, live feed): AsyncAlpaca}. Read and written
#: only inside the coroutines, on the md_loop thread, so it needs no lock. A
#: client never outlives its loop: its HTTP/2 pool belongs to that loop.
_clients: dict = {}


def async_on() -> bool:
    """The scan takes the async path: mode `on`, and no sync fallback yet in
    this scan (two md_loop restarts turn it on until the next begin_scan)."""
    return effective_mode() == "on" and not md_loop.sync_fallback()


def shadow_on() -> bool:
    return effective_mode() == "shadow"


def reset_clients() -> None:
    """Tests: forget every cached client."""
    _clients.clear()


def _deadline(key: str, default: int) -> float:
    return float(getattr(config, key, default))


def _client(asker: Asker):
    """This loop's AsyncAlpaca for `asker`, built on first use. None, never
    cached, when the sync router has no active Alpaca provider."""
    generation = md_loop.generation()
    for stale in [k for k in _clients if k[0] != generation]:
        del _clients[stale]      # its loop is gone; the HTTP/2 pool died with it
    key = (generation, asker, config.ALPACA_API_KEY_ID, config.ALPACA_DATA_FEED_LIVE)
    client = _clients.get(key)
    if client is None:
        client = alpaca_async.from_config(gate=md_loop.gate_for(PROVIDER_ALPACA, asker),
                                          slot=md_loop.slot)
        if client is not None:
            _clients[key] = client
    return client


#: ask_quotes' coroutine answer when no Alpaca provider is active -- a
#: configuration, not a failure, so `on_fail` never fires for it.
_NO_PROVIDER = object()


def ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN,
               on_fail=None, deadline_s=None) -> tuple[dict, frozenset]:
    """router.latest_quotes' `ask` hook: AsyncAlpaca.latest_<kind>_answers on
    md_loop. A deadline, a failure or no active provider answers
    ({}, frozenset()) -- every symbol unpriced, none an old print -- so the
    router's yfinance fallback takes them, as after a sync AlpacaMiss.
    v263: `on_fail()` runs on a deadline or failure only (the stop monitor's
    v184 flag); `deadline_s` overrides the md_loop deadline (the monitor
    leaves its yfinance fallback time). None, the scan's default for both,
    changes nothing."""
    symbols = list(wanted)
    age = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)

    async def call():
        client = _client(asker)
        if client is None:
            return _NO_PROVIDER
        return await getattr(client, f"latest_{kind}_answers")(symbols, age)

    limit = _deadline("LIVE_PRICE_TIMEOUT_SECONDS", 60) if deadline_s is None else float(deadline_s)
    got = md_loop.run(call, limit, f"async {kind} answers x{len(symbols)}")
    if got is None and on_fail is not None:
        on_fail()
    if got is None or got is _NO_PROVIDER:
        return {}, frozenset()
    answers, old = got
    return dict(answers or {}), frozenset(old or ())


def _batch_results(got: list) -> list:
    """gather(return_exceptions=True) results: a raised batch is None."""
    failed = [r for r in got if isinstance(r, BaseException)]
    if failed:
        log.info("async daily bars: %d of %d batch(es) failed (%s)", len(failed), len(got), failed[0])
    return [None if isinstance(r, BaseException) else (r or {}) for r in got]


def ask_bars(batches: list[list[str]], period: str, *, asker: Asker = Asker.SCAN) -> list:
    """router.daily_bars' `ask_bars` hook: every batch's AsyncAlpaca.daily_bars
    gathered on md_loop (the md_loop slot caps requests in flight). A failed
    batch is None, as _attempt_many answers it; a deadline makes them all None."""
    jobs = [list(b) for b in batches]

    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await asyncio.gather(*(client.daily_bars(b, period) for b in jobs),
                                    return_exceptions=True)

    got = md_loop.run(call, _deadline("COLD_FETCH_TIMEOUT_SECONDS", 180),
                      f"async daily bars x{len(jobs)} batch(es)")
    if got is None:
        return [None] * len(jobs)
    return _batch_results(list(got))


def _yf_quote_worker(tickers: list) -> tuple:
    """Spawned-process body: yfinance quotes plus this child's D9 counter rows."""
    from swingbot.core.marketdata import data
    return data._yf_quote_details(list(tickers)), counters.snapshot_and_clear()


def _yf_daily_worker(tickers: list, period: str) -> tuple:
    """Spawned-process body: yfinance daily frames plus this child's counter rows."""
    from swingbot.core.marketdata import data
    return data._yf_daily_batch(list(tickers), period), counters.snapshot_and_clear()


def _bounded(worker, args: tuple, timeout_key: str, default: int, label: str):
    """worker(*args) in a spawned process (fetch._run_bounded); its counter
    rows merged here. None on failure or timeout."""
    from swingbot.core.scanning import fetch
    got = fetch._run_bounded(worker, args, int(getattr(config, timeout_key, default)), label=label)
    if got is None:
        return None
    result, rows = got
    counters.merge(rows)
    return result


def bounded_yf_quotes(tickers: list[str], *, on_fail=None) -> dict:
    """The router's quote `yf_fetch` on the async path: a spawned process.
    v263: `on_fail()` runs when the worker fails or times out (not on an
    empty answer); None, the scan's default, changes nothing."""
    tickers = list(tickers)
    got = _bounded(_yf_quote_worker, (tickers,), "LIVE_PRICE_TIMEOUT_SECONDS", 60,
                   f"yfinance quotes for {len(tickers)} ticker(s)")
    if got is None and on_fail is not None:
        on_fail()
    return got or {}


def bounded_yf_daily(tickers: list[str], period: str) -> dict:
    """The router's daily `yf_fetch` on the async path: a spawned process."""
    tickers = list(tickers)
    return _bounded(_yf_daily_worker, (tickers, period), "COLD_FETCH_TIMEOUT_SECONDS", 180,
                    f"yfinance daily bars for {len(tickers)} ticker(s)") or {}


def live_prices(tickers: list[str]) -> tuple[dict, dict, dict]:
    """(prices, source labels, quote times) for the non-spot `tickers`, on the
    async path. Labels as the sync worker builds them (V260-8): the layer's
    label, else the router's record, else "none". Times are each served
    quote's own time (None: unknown age)."""
    _, plain = spot_metals.split_spot(list(tickers))
    if not plain:
        return {}, {}, {}
    prices = get_current_price_batch(plain, ask=ask_quotes, yf_fetch=bounded_yf_quotes)
    labels, stamped = price_batch_sources(), price_batch_quote_times()
    sources = {t: labels.get(t) or router.last_source(t) or "none" for t in prices}
    return prices, sources, {t: stamped.get(t) for t in prices}


def daily_frames(tickers: list[str], period: str) -> dict:
    """get_daily_data_batch on the async path: Alpaca on md_loop, yfinance for
    the rest in a spawned process."""
    return get_daily_data_batch(list(tickers), period, ask_bars=ask_bars, yf_fetch=bounded_yf_daily)


def _between_batches(tickers: list, start, end) -> list:
    """router.daily_bars_between's batching: as many symbols per request as
    one page of `rows` bars each holds."""
    rows = (end - start).days * 252 // 365 + 10
    n = max(1, ROWS_PER_PAGE // rows)
    return [tickers[i:i + n] for i in range(0, len(tickers), n)]


def _ask_between(batches: list, start, end, asker: Asker) -> list:
    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await asyncio.gather(*(client.daily_bars_between(b, start, end) for b in batches),
                                    return_exceptions=True)

    got = md_loop.run(call, _deadline("COLD_FETCH_TIMEOUT_SECONDS", 180),
                      f"async ranged daily bars x{len(batches)} batch(es)")
    return [None] * len(batches) if got is None else _batch_results(list(got))


def delta_window(tickers: list, start, end, *, asker: Asker = Asker.SCAN) -> dict:
    """daily_delta.provider_window's alpaca-all answer on md_loop: ranged bars
    for the Alpaca-routable tickers (router.split_alpaca: eligible, provider
    active, breaker closed), tagged alpaca, filtered and counted with
    daily_delta's own helpers so the counter rows match the sync worker's."""
    tickers = list(tickers)
    wanted, _ = router.split_alpaca(spot_metals.split_spot(tickers)[1])
    got: dict = {}
    if wanted:
        for part in _ask_between(_between_batches(wanted, start, end), start, end, asker):
            got.update(part or {})
    for df in got.values():
        df.attrs["source"] = SOURCE_ALPACA
    got = daily_delta._alpaca_only(got)
    daily_delta._count(PROVIDER_ALPACA, len(tickers), len(got))
    return got


def delta_full(tickers: list, *, asker: Asker = Asker.SCAN) -> dict:
    """daily_delta.provider_full's alpaca-all answer with the async bars hook:
    router.daily_bars with no yfinance, Alpaca-sourced frames only."""
    tickers = list(tickers)
    frames = router.daily_bars(tickers, config.DEFAULT_HISTORY_PERIOD, lambda ts, p: {},
                               ask_bars=lambda batches, period: ask_bars(batches, period, asker=asker))
    got = daily_delta._alpaca_only(frames)
    daily_delta._count(PROVIDER_ALPACA, len(tickers), len(got))
    return got


#: Counts since the last scan telemetry row; drained by shadow_telemetry().
_tally = async_shadow.ShadowTally()
#: Sync frame sources the Alpaca-only shadow is compared against: cache/delta, alpaca.
_COMPARABLE = (None, "cache", SOURCE_ALPACA)
_cold_lock = threading.Lock()
_cold_state: dict = {"session": None}
_compare_lock = threading.Lock()
_compare_executor: ThreadPoolExecutor | None = None


def reset_shadow() -> None:
    """Tests: drop the counts and forget the session's cold sample."""
    _tally.snapshot_and_clear()
    with _cold_lock:
        _cold_state["session"] = None


def _record(rows: list) -> None:
    for row in rows:
        _tally.record(row)
    async_shadow.append_log([r for r in rows if r.get("verdict") in async_shadow.LOGGED_VERDICTS])


def _logged(future) -> None:
    """A shadow comparison that raised is logged, never silently dropped."""
    if not future.cancelled() and future.exception() is not None:
        log.warning("async shadow: comparison failed: %r", future.exception())


def _submit(call, label: str) -> None:
    md_loop.submit(call, label).add_done_callback(_logged)


async def _guarded(make, what: str):
    """make()'s answer; None after a denied token (counted, never retried) or a
    failed request (logged, uncounted)."""
    try:
        return await make()
    except alpaca_async.BudgetDenied:
        _tally.record({"kind": "denied", "what": what})
    except alpaca_async.AlpacaMiss as exc:
        log.info("async shadow: %s refetch failed (%s) -- skipped", what, exc)
    return None


def _shadow_point(detail) -> async_shadow.QuotePoint:
    """The shadow side as the scan's price path stamps it: the print and its
    time (trade_at, else quote_at), labelled as the router labels Alpaca."""
    if detail is None or detail.price is None:
        return async_shadow.QuotePoint(None, None, None, None)
    return async_shadow.QuotePoint(float(detail.price), SOURCE_ALPACA,
                                   detail.trade_at or detail.quote_at, None)


def _quote_rows(wanted: list, sync_points: dict, details: dict) -> list:
    rows = (async_shadow.compare_quotes(t, sync_points[t], _shadow_point(details.get(t))) for t in wanted)
    return [row for row in rows if row is not None]


def shadow_quotes(sync_points: dict) -> None:
    """The scan's served quotes against an uncached Alpaca snapshot at
    Asker.SCAN_SHADOW, on md_loop; the scan never waits. No-op unless shadow."""
    if not shadow_on():
        return
    wanted, _ = router.split_alpaca(sorted(t for t, p in sync_points.items() if p.price is not None))
    if not wanted:
        return
    age = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)
    points = {t: sync_points[t] for t in wanted}   # the scan may reuse its dict

    async def call():
        client = _client(Asker.SCAN_SHADOW)
        if client is None:
            return
        got = await _guarded(lambda: client.latest_quote_answers(wanted, age), "quotes")
        if got is not None:
            _record(_quote_rows(wanted, points, got[0] or {}))

    _submit(call, f"async shadow quotes x{len(wanted)}")


def _frame_sources(frames: dict) -> dict:
    return {t: df.attrs.get("source") for t, df in frames.items() if df is not None}


def _frame_jobs(sync_frames: dict, sync_sources: dict) -> list:
    wanted, _ = router.split_alpaca(sorted(t for t, df in sync_frames.items() if df is not None))
    return [t for t in wanted if sync_sources.get(t) in _COMPARABLE]


async def _shadow_bars(client, tickers: list, period: str) -> dict:
    n = symbols_per_request(period)
    batches = [tickers[i:i + n] for i in range(0, len(tickers), n)]
    parts = await asyncio.gather(*(_guarded(lambda b=b: client.daily_bars(b, period), "bars")
                                   for b in batches))
    fresh: dict = {}
    for part in parts:
        fresh.update(part or {})
    return fresh


def _frame_rows(frames: dict, sources: dict, fresh: dict, sync_at: datetime, cold: bool) -> list:
    async_at = datetime.now(timezone.utc)
    rows = []
    for ticker in sorted(set(fresh) & set(frames)):
        rows.extend(async_shadow.compare_frames(
            ticker, frames[ticker], fresh[ticker], sync_at=sync_at, async_at=async_at,
            interval="1d", sync_source=sources[ticker]))
    return [{**row, "cold": True} for row in rows] if cold else rows


def _cold_row(rows: list, tickers: int) -> dict:
    return {"kind": "cold_sample", "session": async_shadow.session_key(datetime.now(timezone.utc)),
            "tickers": tickers, "pairs": sum(r["verdict"] == "pair" for r in rows),
            "diffs": sum(r["verdict"] in async_shadow.LOGGED_VERDICTS for r in rows)}


def shadow_frames(sync_frames: dict, sync_sources: dict, period: str, sync_at: datetime,
                  *, cold: bool = False) -> None:
    """The scan's daily frames against an uncached async Alpaca refetch at
    Asker.SCAN_SHADOW, on md_loop; the scan never waits. Only Alpaca-eligible
    frames served off the cache or fetched from Alpaca are compared, and they
    are copied first. cold=True tags the rows and writes the cold_sample row.
    No-op unless shadow."""
    if not shadow_on():
        return
    jobs = _frame_jobs(sync_frames, sync_sources)
    if not jobs:
        return
    frames = {t: sync_frames[t].copy() for t in jobs}
    sources = {t: sync_sources.get(t) for t in jobs}

    async def call():
        client = _client(Asker.SCAN_SHADOW)
        if client is None:
            return
        fresh = await _shadow_bars(client, jobs, period)
        # Seconds of CPU for a full watchlist: off the loop thread, or its
        # heartbeat goes stale and md_loop restarts the loop (prod, 2026-12-11).
        await asyncio.get_running_loop().run_in_executor(
            _compare_pool(), _compare_and_record, frames, sources, fresh, sync_at, cold, len(jobs))

    _submit(call, f"async shadow frames x{len(jobs)}{' (cold sample)' if cold else ''}")


def _compare_and_record(frames: dict, sources: dict, fresh: dict, sync_at: datetime,
                        cold: bool, tickers: int) -> None:
    rows = _frame_rows(frames, sources, fresh, sync_at, cold)
    _record(rows)
    if cold:
        async_shadow.append_log([_cold_row(rows, tickers)])


def _compare_pool() -> ThreadPoolExecutor:
    """One worker: shadow frame comparisons run one at a time, never on md_loop."""
    global _compare_executor
    with _compare_lock:
        if _compare_executor is None:
            _compare_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="md-shadow-compare")
        return _compare_executor


def shadow_telemetry() -> dict:
    """{"async_diffs": counts since the last row} in shadow mode, also logged as
    a tally row (V262-14 sums them); {} in off and on."""
    if not shadow_on():
        return {}
    counts = _tally.snapshot_and_clear()
    async_shadow.append_log([{"kind": "tally", **counts}])
    return {"async_diffs": counts}


def _spawn_cold(fn, *args) -> None:
    threading.Thread(target=fn, args=args, name="async-shadow-cold", daemon=True).start()


def _shadow_cold_batch(tickers: list, period: str, asker_name: str) -> tuple:
    """Worker body for the cold sample's sync side: the cold crawl's batch at
    `asker_name`'s budget tier (the spawned process starts at Asker.SCAN, so
    the tier rides in by name, as the delta crawl's worker does)."""
    from swingbot.core.scanning import fetch
    with router.asker_scope(Asker[asker_name]):
        return fetch._timed_daily_batch(tickers, period)


def _cold_sample(tickers: list, period: str) -> None:
    """The session's forced cold sample: the sync path's uncached batch (a
    spawned process, as a cold crawl runs it, at tier 5 Asker.SCAN_SHADOW)
    against the async refetch. Every pair lands in the fetched bucket."""
    from swingbot.core.scanning import fetch
    sync_at = datetime.now(timezone.utc)
    got = fetch._run_bounded(_shadow_cold_batch, (list(tickers), period, Asker.SCAN_SHADOW.name),
                             int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180)),
                             label=f"async shadow: cold sample of {len(tickers)} ticker(s)")
    frames = (got or ({}, None))[0] or {}
    shadow_frames(frames, _frame_sources(frames), period, sync_at, cold=True)


def _claim_cold_sample(now: datetime) -> bool:
    with _cold_lock:
        if not async_shadow.cold_sample_due(now, _cold_state["session"]):
            return False
        _cold_state["session"] = async_shadow.session_key(now)
        return True


def shadow_crawl(tickers: list, frames: dict, sync_at: datetime, *, now: datetime | None = None) -> None:
    """After the base crawl: its frames to shadow_frames and, once per session
    from 15:00 ET, the forced cold sample on a daemon thread (the scan never
    waits). No-op unless shadow."""
    if not shadow_on():
        return
    period = config.DEFAULT_HISTORY_PERIOD
    shadow_frames(frames, _frame_sources(frames), period, sync_at)
    wanted, _ = router.split_alpaca(list(tickers))
    if wanted and _claim_cold_sample(now or datetime.now(timezone.utc)):
        _spawn_cold(_cold_sample, wanted, period)
