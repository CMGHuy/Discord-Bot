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

from swingbot import config
from swingbot.core.marketdata import daily_delta, md_loop, spot_metals
from swingbot.core.marketdata.async_mode import effective_mode
from swingbot.core.marketdata.data import (
    get_current_price_batch, get_daily_data_batch, price_batch_quote_times, price_batch_sources)
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.providers.alpaca_provider import ROWS_PER_PAGE
from swingbot.core.marketdata.providers.base import SOURCE_ALPACA
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker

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
    key = (md_loop.generation(), asker, config.ALPACA_API_KEY_ID, config.ALPACA_DATA_FEED_LIVE)
    client = _clients.get(key)
    if client is None:
        client = alpaca_async.from_config(gate=md_loop.gate_for(PROVIDER_ALPACA, asker),
                                          slot=md_loop.slot)
        if client is not None:
            _clients[key] = client
    return client


def ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN) -> tuple[dict, frozenset]:
    """router.latest_quotes' `ask` hook: AsyncAlpaca.latest_<kind>_answers on
    md_loop. A deadline, a failure or no active provider answers
    ({}, frozenset()) -- every symbol unpriced, none an old print -- so the
    router's yfinance fallback takes them, as after a sync AlpacaMiss."""
    symbols = list(wanted)
    age = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)

    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await getattr(client, f"latest_{kind}_answers")(symbols, age)

    got = md_loop.run(call, _deadline("LIVE_PRICE_TIMEOUT_SECONDS", 60),
                      f"async {kind} answers x{len(symbols)}")
    if got is None:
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


def bounded_yf_quotes(tickers: list[str]) -> dict:
    """The router's quote `yf_fetch` on the async path: a spawned process."""
    tickers = list(tickers)
    return _bounded(_yf_quote_worker, (tickers,), "LIVE_PRICE_TIMEOUT_SECONDS", 60,
                    f"yfinance quotes for {len(tickers)} ticker(s)") or {}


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
