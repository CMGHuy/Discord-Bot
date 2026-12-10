"""v262: the async Alpaca market-data client (httpx, HTTP/2, keep-alive).

Runs on the market-data loop (md_loop), never the Discord loop. Same answers
as the sync AlpacaProvider: bars go through the same `_frames_from_raw` and
`to_yf_daily`; snapshots are parsed into alpaca-py's own models and judged by
the sync provider's verdict code. Every failure is an AlpacaMiss (auth:
AlpacaAuthError; a denied budget token: BudgetDenied), so the router's
fallback logic is unchanged. Two injected callables keep this module free of
loop and budget policy: `gate(kind)` (a budget token, awaited before each
request) and `slot()` (the concurrency limit around each request).
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from datetime import datetime, timezone
from typing import AsyncContextManager, Awaitable, Callable

import httpx
import pandas as pd
from alpaca.data.enums import DataFeed

from swingbot import config
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.providers.alpaca_provider import (
    ROWS_PER_PAGE, SIP_DELAY, AlpacaAuthError, AlpacaMiss, _frames_from_raw, _start_for)
from swingbot.core.marketdata.providers.base import to_alpaca_symbol, to_yf_daily
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA

DATA_URL = "https://data.alpaca.markets"
BARS_URL = f"{DATA_URL}/v2/stocks/bars"
CONNECT_TIMEOUT_S = 3.0
READ_TIMEOUT_S = 10.0
MAX_PAGES = 100            # a token that never ends is a miss, not a hang
_CALL_KIND = {"bars": "bars", "snapshots": "quotes"}   # provider.call kinds, as the router emits them


class BudgetDenied(AlpacaMiss):
    """The shared budget refused this request's token; nothing was sent."""


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _default_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        http2=True,
        timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
        limits=httpx.Limits(max_connections=8, max_keepalive_connections=8, keepalive_expiry=30.0))


def _with_status(exc: AlpacaMiss, status: int) -> AlpacaMiss:
    exc.status_code = status
    return exc


def _checked(resp: httpx.Response, url: str) -> dict:
    status = resp.status_code
    if status in (401, 403):
        raise _with_status(AlpacaAuthError(f"{url}: HTTP {status}"), status)
    if status >= 400:
        raise _with_status(AlpacaMiss(f"{url}: HTTP {status}"), status)
    body = resp.json()
    if not isinstance(body, dict):
        raise AlpacaMiss(f"{url}: unexpected body {type(body).__name__}")
    return body


def _as_miss(exc: Exception, url: str) -> AlpacaMiss:
    if isinstance(exc, AlpacaMiss):
        return exc
    miss = AlpacaMiss(f"{url}: {type(exc).__name__}: {exc}")
    miss.__cause__ = exc          # set now: outcome_of reads the cause before the raise
    return miss


class AsyncAlpaca:
    def __init__(self, key_id: str, secret: str, live_feed: str = "iex", *,
                 client: httpx.AsyncClient | None = None,
                 now: Callable[[], datetime] | None = None,
                 gate: Callable[[str], Awaitable[bool]] | None = None,
                 slot: Callable[[], AsyncContextManager] | None = None):
        self._owns_client = client is None
        self._client = client if client is not None else _default_client()
        self._headers = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}
        self._live_feed = DataFeed(live_feed.lower()).value
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._gate = gate
        self._slot = slot or contextlib.nullcontext

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, url: str, params: dict, kind: str, symbols: int) -> dict:
        """One HTTP request: budget token, then the slot, then the call.
        Emits one provider.call per request actually sent, a cancelled one
        included; latency_ms excludes the wait for the slot."""
        if self._gate is not None and not await self._gate(kind):
            raise BudgetDenied(f"alpaca {kind}: shared budget denied")
        started, sending = time.monotonic(), False
        try:
            async with self._slot():
                started, sending = time.monotonic(), True
                resp = await self._client.get(url, params=params, headers=self._headers)
            body = _checked(resp, url)
        except asyncio.CancelledError:
            if sending:   # cancelled while queueing for the slot: nothing was sent
                call_events.emit_call(PROVIDER_ALPACA, _CALL_KIND[kind], symbols,
                                      started, "timeout", None)
            raise
        except (httpx.HTTPError, ValueError, AlpacaMiss) as exc:
            miss = _as_miss(exc, url)
            self._emit(kind, symbols, started, miss, None)
            if miss is exc:
                raise
            raise miss from exc
        payload = body.get("bars") if kind == "bars" else body
        self._emit(kind, symbols, started, None, payload)
        return body

    @staticmethod
    def _emit(kind, symbols, started, exc, result) -> None:
        call_events.emit_call(PROVIDER_ALPACA, _CALL_KIND[kind], symbols, started,
                              call_events.outcome_of(exc, result, late=False),
                              call_events.http_status(exc))

    async def _paged_bars(self, params: dict, symbols: int) -> dict:
        """Every page of one bars request, concatenated per symbol: the
        endpoint pages by total bars, so a symbol can span pages."""
        raw: dict = {}
        token = None
        for _ in range(MAX_PAGES):
            page = dict(params, page_token=token) if token else params
            body = await self._get(BARS_URL, page, "bars", symbols)
            for symbol, bars in (body.get("bars") or {}).items():
                raw.setdefault(symbol, []).extend(bars or [])
            token = body.get("next_page_token")
            if not token:
                return raw
        raise AlpacaMiss(f"bars: more than {MAX_PAGES} pages")

    async def _bars(self, tickers, timeframe: str, start: datetime) -> dict:
        end = self._now() - SIP_DELAY            # one clamp for the whole batch
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        params = {"symbols": ",".join(by_symbol), "timeframe": timeframe,
                  "start": _iso(start), "end": _iso(end), "adjustment": "all",
                  "feed": "sip", "limit": ROWS_PER_PAGE}
        raw = await self._paged_bars(params, len(by_symbol))
        return {by_symbol[s]: df for s, df in _frames_from_raw(raw).items() if s in by_symbol}

    async def daily_bars(self, tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
        """Same keys, columns and values as AlpacaProvider.daily_bars. One
        batch: callers split with symbols_per_request, as the router does."""
        raw = await self._bars(tickers, "1Day", _start_for(period, self._now()))
        return {t: to_yf_daily(df) for t, df in raw.items() if not df.empty}


def from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None:
    """An AsyncAlpaca on the configured keys and live feed, or None whenever
    the sync router has no active Alpaca provider (disabled, no keys, or a
    breaker open) -- the async path never routes around the breaker."""
    from swingbot.core.marketdata.providers import router
    if router._active_provider() is None:
        return None
    return AsyncAlpaca(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY,
                       config.ALPACA_DATA_FEED_LIVE, client=client, gate=gate, slot=slot)
