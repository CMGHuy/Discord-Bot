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
from datetime import date, datetime, timedelta, timezone
from typing import AsyncContextManager, Awaitable, Callable

import httpx
import pandas as pd
from alpaca.data.enums import DataFeed
from alpaca.data.models.snapshots import Snapshot

from swingbot import config
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.providers.alpaca_provider import (
    ROWS_PER_PAGE, SIP_DELAY, AlpacaAuthError, AlpacaMiss, AlpacaProvider, _frames_from_raw,
    _start_for)
from swingbot.core.marketdata.providers.base import to_alpaca_symbol, to_yf_daily
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, QuoteDetail

DATA_URL = "https://data.alpaca.markets"
BARS_URL = f"{DATA_URL}/v2/stocks/bars"
SNAPSHOTS_URL = f"{DATA_URL}/v2/stocks/snapshots"
_NO_HTTP = object()        # the verdict provider is never asked to fetch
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


def snapshot_from_json(symbol: str, raw: dict) -> Snapshot:
    """alpaca-py's own model, built exactly as its client builds it
    (parse_obj_as_symbol_dict -> Snapshot(symbol, raw_data))."""
    return Snapshot(symbol, raw)


def _record_verdict(ok: bool, auth: bool = False, exc=None) -> None:
    """The sync router's breaker verdict for one request actually sent (spec:
    the async path never routes around the breaker, so it must also feed it).
    The router imports are lazy: router imports this package's provider."""
    from swingbot.core.marketdata.providers import router
    router._record_verdict(ok, auth=auth, reason=router._reason(exc) if exc is not None else "")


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
        # One verdict path (spec): the sync provider's _detail/_price_verdict
        # judge every snapshot. A placeholder client means no alpaca-py HTTP
        # client is built; this provider never fetches.
        self._verdicts = AlpacaProvider(key_id, secret, live_feed, client=_NO_HTTP, now=self._now)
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
            _record_verdict(False, auth=isinstance(miss, AlpacaAuthError), exc=miss)
            if miss is exc:
                raise
            raise miss from exc
        payload = body.get("bars") if kind == "bars" else body
        self._emit(kind, symbols, started, None, payload)
        _record_verdict(True)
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

    async def _bars(self, tickers, timeframe: str, start: datetime, end: datetime | None = None) -> dict:
        latest = self._now() - SIP_DELAY          # one clamp for the whole batch
        end = latest if end is None else min(end, latest)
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

    async def daily_bars_between(self, tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]:
        """Same keys, columns and values as AlpacaProvider.daily_bars_between
        (Adjustment.ALL): bars dated start..end inclusive, end clamped to
        now - SIP_DELAY."""
        lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
        hi = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
        raw = await self._bars(tickers, "1Day", lo, hi)
        return {t: to_yf_daily(df) for t, df in raw.items() if not df.empty}

    async def _snapshots(self, tickers) -> tuple[list, datetime]:
        """One snapshots request: ([(our ticker, Snapshot), ...], now)."""
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        params = {"symbols": ",".join(by_symbol), "feed": self._live_feed}
        body = await self._get(SNAPSHOTS_URL, params, "snapshots", len(by_symbol))
        try:
            pairs = [(by_symbol[s], snapshot_from_json(s, raw))
                     for s, raw in body.items() if s in by_symbol and raw is not None]
        except ValueError as exc:            # pydantic ValidationError is a ValueError
            raise AlpacaMiss(f"snapshot parse failed: {exc}") from exc
        return pairs, self._now()

    async def latest_quote_answers(self, tickers: list[str], max_trade_age_s: float
                                   ) -> tuple[dict[str, QuoteDetail], frozenset[str]]:
        """Same shape and values as AlpacaProvider.latest_quote_answers."""
        pairs, now = await self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            detail, old_print = self._verdicts._detail(ticker, snap, now, max_trade_age_s)
            if detail is not None:
                out[ticker] = detail
            if old_print:
                old.add(ticker)
        return out, frozenset(old)

    async def latest_price_answers(self, tickers: list[str], max_trade_age_s: float
                                   ) -> tuple[dict[str, float], frozenset[str]]:
        """Same shape and values as AlpacaProvider.latest_price_answers."""
        pairs, now = await self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            price, old_print = self._verdicts._price_verdict(snap, now, max_trade_age_s)
            if price is not None:
                out[ticker] = price
            elif old_print:
                old.add(ticker)
        return out, frozenset(old)


def from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None:
    """An AsyncAlpaca on the configured keys and live feed, or None whenever
    the sync router has no active Alpaca provider (disabled, no keys, or a
    breaker open) -- the async path never routes around the breaker."""
    from swingbot.core.marketdata.providers import router
    if router._active_provider() is None:
        return None
    return AsyncAlpaca(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY,
                       config.ALPACA_DATA_FEED_LIVE, client=client, gate=gate, slot=slot)
