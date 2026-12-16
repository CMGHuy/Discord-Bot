"""Market and signal columns for the Watchlist, built in one batch each.

Spec v85 D33 (market) / D34 (signal). The rule that shapes this module: **one
batch call for the whole watchlist, never one call per row.** A ninety-symbol
watchlist rendered with a per-row fetch is ninety network round trips on
every page view, and the cache (D33) / the plan store (D34) already holds
every number this page needs.

`as_of` is the date of the bar the figures came from, not the time the request
was served. A page that prints "as of now" over Friday's close on a Sunday is
the failure this field exists to prevent.

**The Signal column is the bot's own opinion, not a price derivative.** The
bot does not persist a per-symbol score -- its opinion IS the live plan set.
A PENDING plan is a setup the scanner found and is waiting to trigger; an
ACTIVE/PARTIAL plan is one it is already working. `build_signals` does not
run a scan (minutes of work) -- it reads the plan set PlanStore already holds
(a dictionary lookup), the same source `/analytics/plans` reads.
"""

from __future__ import annotations

import copy
import logging
import threading
from collections import OrderedDict

import pandas as pd

from swingbot import config
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.session import session_date
from swingbot.core.marketdata import data_refresh, data_store
from swingbot.core.marketdata.data import (
    get_daily_data_batch,
    is_priced_session_active,
    is_us_market_active,
    peek_cached_batch_price,
    warm_batch_price_cache_background,
)
from swingbot.core.marketdata.providers import router
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_store import PlanStore

#: ACTIVE-family beats PENDING regardless of score; within a tier, the
#: highest quality_score wins. CLOSED/CANCELLED plans are not "live" and are
#: absent from this map entirely, so they never enter the comparison.
_TIER = {PlanStatus.PENDING: 0, PlanStatus.ACTIVE: 1, PlanStatus.PARTIAL: 1}

#: Trading-day offsets for the three change columns. 5 and 21 are a week and a
#: month of *business* days, which is what the cache is indexed by -- calendar
#: arithmetic here would silently straddle holidays.
_WINDOWS = {"change_1d_pct": 1, "change_1w_pct": 5, "change_1m_pct": 21}

_SPARK_BARS = 30

# Watchlist refreshes arrive more often than a scan changes its plan set.  The
# plans table is the cross-process version source: a bot write changes its
# version, producing a new signature and invalidating this admin-local
# projection without a second signalling channel.  Keep the cache deliberately
# small because each value is only a lightweight JSON-ready read model.
_SIGNAL_CACHE_MAX = 32
_signal_cache: OrderedDict[tuple[tuple[str, ...], tuple], dict[str, dict]] = OrderedDict()
_signal_cache_lock = threading.Lock()


def _plans_signature() -> tuple | None:
    """Cross-process version token for the plans table (None when the
    database is unreachable, so the cache is skipped rather than stale).

    v218: the trades generation (bumped on every plans NOTIFY by the admin's
    snapshot listener) joins the table version, because a write can commit
    under an older updated_at stamp and leave version() unchanged."""
    try:
        from swingbot.core.db.repositories.plans import plans_repo
        from swingbot.core.infra import store_generation
        return ("db", *plans_repo().version(), store_generation.generation("trades"))
    except Exception:
        return None


def clear_signal_cache() -> None:
    """Drop cached watchlist plan projections; useful to tests and operators."""
    with _signal_cache_lock:
        _signal_cache.clear()


def _cached_signals(tickers: tuple[str, ...], signature: tuple) -> dict[str, dict] | None:
    key = (tickers, signature)
    with _signal_cache_lock:
        result = _signal_cache.get(key)
        if result is None:
            return None
        _signal_cache.move_to_end(key)
        return copy.deepcopy(result)


def _remember_signals(tickers: tuple[str, ...], signature: tuple, result: dict[str, dict]) -> None:
    key = (tickers, signature)
    with _signal_cache_lock:
        _signal_cache[key] = copy.deepcopy(result)
        _signal_cache.move_to_end(key)
        while len(_signal_cache) > _SIGNAL_CACHE_MAX:
            _signal_cache.popitem(last=False)


def _pct_change(closes: pd.Series, back: int) -> float | None:
    """Percentage change over `back` bars, or None when history is too short.

    None, never 0.0: a symbol listed three days ago has no one-month change,
    and 0.0 would claim it was flat.
    """
    if len(closes) <= back:
        return None
    prev = float(closes.iloc[-1 - back])
    if prev == 0:
        return None
    return round((float(closes.iloc[-1]) / prev - 1.0) * 100.0, 2)


def _empty_row() -> dict:
    return {
        "price": None,
        "price_source": None,
        "price_age_s": None,
        "price_as_of": None,
        "as_of": None,
        "change_1d_pct": None,
        "change_1w_pct": None,
        "change_1m_pct": None,
        "spark": [],
    }


def _cached_daily(ticker: str) -> pd.DataFrame | None:
    """The same market_data/daily/{TICKER}.csv cache scanning/fetch.py's
    _crawl_latest_data already reads (same is_stale/load_normalized pair,
    same SCAN_CACHE_MAX_AGE_HOURS freshness bar) -- not reimplemented
    independently, just read from here too. `market_data_refresh`
    (commands/scanning.py) already keeps this warm for exactly
    load_watchlist()'s tickers, so in steady state this function costs no
    network at all. None means cold (missing, stale, or unreadable); the
    caller batch-fetches only the tickers this returns None for.

    Added 2026-09-14: build_market_rows used to call get_daily_data_batch
    for the WHOLE watchlist on every single page view -- a live 6-month
    download for ~75 tickers, unconditionally, which was the watchlist's
    reported slow-load cause. Checking the warm cache first turns most
    page views into zero network calls instead of one large one.
    """
    try:
        if data_refresh.is_stale(ticker, "daily", max_age_hours=config.SCAN_CACHE_MAX_AGE_HOURS):
            return None
        return data_store.load_normalized(ticker, "daily")
    except Exception:
        return None


def _disk_frames(symbols: list[str]) -> dict:
    """v201: daily frames off disk at any age; errors dropped, never refreshed."""
    frames: dict = {}
    for sym in symbols:
        try:
            df = data_store.load_normalized(sym, "daily")
        except Exception as exc:
            swallowed(logging.getLogger(__name__), "ops.watchlist_rows.disk_frames", exc,
                      "disk frame for %s unreadable: %s", sym, exc, level=logging.DEBUG)
            continue
        if df is not None:
            frames[sym] = df
    return frames


def _cold_frames(cold: list[str]) -> dict:
    """Frames for symbols the warm cache lacks: the shared layer when on, else today's batch."""
    from swingbot.core.marketdata.shared import admin_refresh
    if admin_refresh.refresher_on():
        return _disk_frames(cold)
    from swingbot.admin import freshness
    if freshness.layer_on():
        return freshness.page_daily(cold, period="6mo")
    return get_daily_data_batch(cold, period="6mo")


def build_market_rows(tickers: list[str]) -> dict[str, dict]:
    """Price, changes and a 30-bar sparkline for every ticker, keyed by symbol.

    Every requested symbol gets a row. A symbol the cache has nothing for gets
    a row of nulls rather than being dropped -- the Watchlist must still list
    it, and an omitted row would read as "removed from the watchlist".
    """
    if not tickers:
        return {}

    cached = {t: _cached_daily(t) for t in tickers}
    cold = [t for t, df in cached.items() if df is None]
    # Still one batch call, never one per row -- just for whichever subset
    # (often none, in steady state) the warm cache didn't already cover.
    fetched = _cold_frames(cold) if cold else {}
    frames = {**{t: df for t, df in cached.items() if df is not None}, **fetched}

    live, quotes = _overlay(tickers)
    return {symbol: _stamp(_market_row(symbol, frames.get(symbol), live.get(symbol)),
                           quotes.get(symbol))
            for symbol in tickers}


def _overlay(tickers: list[str]):
    """(live prices, their quotes). Layer off/count: today's overlay, no quotes."""
    from swingbot.core.marketdata.shared import admin_refresh
    if admin_refresh.refresher_on():
        return _door_overlay(tickers)
    from swingbot.admin import freshness
    if not freshness.layer_on():
        return _live_overlay(tickers), {}
    return _layer_overlay(tickers)


def _door_overlay(tickers: list[str]):
    """v201, refresher on: cached quotes through the never-fetch door. A
    closed market shows the last close, as today, and enqueues nothing."""
    if not is_us_market_active():
        return {}, {}
    from swingbot.admin import market_values
    quotes = market_values.read_quotes(tickers)
    return {t: q.price for t, q in quotes.items() if q.price is not None}, quotes


def _layer_overlay(tickers: list[str]):
    """v171: prices from the shared quote cache, cache-only on the request
    (the under-1-second contract); symbols missing or older than the page's
    window (every symbol on a fresh reload) warm in the background. v267: not
    overnight -- no feed it warms from prices that session (see
    data.is_priced_session_active)."""
    from swingbot.admin import freshness
    if not is_priced_session_active():
        return {}, {}
    entries = freshness.cached_quotes(list(tickers))
    window = freshness.page_window_s()
    stale = [t for t in tickers if t not in entries or entries[t].age_s() > window]
    if stale:
        freshness.warm_quotes_background(stale)
    quotes = {t: e.value for t, e in entries.items() if e.value.price}
    return {t: q.price for t, q in quotes.items()}, quotes


_SOURCE_PREFIXES = (("alpaca", "alpaca"), ("yfinance", "yfinance"))


def _quote_provider(source: str) -> str | None:
    """Today's price_source values for a layer quote's source label."""
    for prefix, name in _SOURCE_PREFIXES:
        if source.startswith(prefix):
            return name
    return None


def _stamp(row: dict, quote) -> dict:
    """Age and provider of the layer quote behind a row's live price."""
    from swingbot.admin import market_values
    if isinstance(quote, market_values.MarketQuote):
        return _stamp_door(row, quote)
    if quote is None or row["price"] is None:
        return row
    from swingbot.admin import freshness
    row["price_age_s"], row["price_as_of"] = freshness.quote_age(quote)
    row["price_source"] = _quote_provider(quote.source)
    return row


def _stamp_door(row: dict, quote) -> dict:
    """v201: the door's row quote fields, and the provider behind a live price."""
    from swingbot.admin import market_values
    row.update(market_values.quote_fields(quote))
    if row["price"] is not None and quote.price is not None:
        row["price_source"] = _quote_provider(quote.source or "")
    return row


def _live_overlay(tickers: list[str]) -> dict[str, float]:
    """Cached intraday quotes while a priced session runs, {} otherwise (v267:
    not overnight, which no feed it warms from prices)."""
    if not is_priced_session_active():
        return {}
    try:
        live = peek_cached_batch_price(list(tickers)) or {}
    except Exception:
        # An intraday overlay is a nicety. Losing it must not lose the
        # closes, which are the page's actual content.
        live = {}
    cold = [t for t in tickers if t not in live]
    if cold:
        # Cache-only above, never a live Yahoo call on this request
        # (test_api_v1_watchlist.py's under-1s contract) -- warm the
        # cache in the background so the next page view (or the next
        # scheduled poll) sees the live quote instead of paying for it.
        warm_batch_price_cache_background(cold)
    return live


def _market_row(symbol: str, frame, live_price: float | None) -> dict:
    """One build_market_rows row: a row of nulls when the frame has no
    closes, otherwise price (live overlay or last close), as_of, the
    change windows and the sparkline."""
    if frame is None or getattr(frame, "empty", True) or "Close" not in frame:
        return _empty_row()
    closes = frame["Close"].dropna()
    if closes.empty:
        return _empty_row()

    row = _empty_row()
    has_live = live_price is not None
    row["price"] = round(float(live_price if has_live else closes.iloc[-1]), 4)
    # v106: which provider served the live quote; a cached close has none.
    row["price_source"] = router.last_source(symbol) if has_live else None
    # as_of names the bar the PRICE came from (module docstring) -- when
    # price is the live intraday overlay rather than the cached close,
    # the bar date must say so too, or a mid-day tick reads as stamped
    # with yesterday's close (the daily cache often hasn't rolled yet).
    row["as_of"] = session_date() if has_live else str(pd.Timestamp(closes.index[-1]).date())
    for field, back in _WINDOWS.items():
        row[field] = _pct_change(closes, back)
    row["spark"] = [round(float(v), 4) for v in closes.iloc[-_SPARK_BARS:]]
    return row


def _empty_signal() -> dict:
    # score is None, never 0 -- 0 would read as "confirmed low-quality setup"
    # rather than "the scanner has no opinion on this symbol at all".
    return {"state": "none", "score": None, "horizon": None, "strategy": None}


def build_signals(tickers: list[str]) -> dict[str, dict]:
    """The bot's own verdict for every ticker, keyed by symbol.

    Reads the whole live plan set with one `PlanStore().all()` call, never
    one per symbol. Per ticker: an ACTIVE-family plan (ACTIVE or PARTIAL)
    always outranks a PENDING one regardless of score; among same-tier
    candidates the highest `quality_score` wins. A ticker with only a
    CLOSED/CANCELLED plan, or no plan at all, reads as `state: "none"`,
    `score: None`.
    """
    if not tickers:
        return {}

    ticker_key = tuple(tickers)
    signature = _plans_signature()
    if signature is not None:
        cached = _cached_signals(ticker_key, signature)
        if cached is not None:
            return cached

    wanted = set(tickers)
    best: dict[str, object] = {}
    for plan in PlanStore().all():
        if plan.ticker not in wanted or plan.status not in _TIER:
            continue
        current = best.get(plan.ticker)
        if current is None or (
            (_TIER[plan.status], plan.quality_score)
            > (_TIER[current.status], current.quality_score)
        ):
            best[plan.ticker] = plan

    signals: dict[str, dict] = {t: _empty_signal() for t in tickers}
    for ticker, plan in best.items():
        signals[ticker] = {
            "state": "active" if plan.status in (PlanStatus.ACTIVE, PlanStatus.PARTIAL) else "pending",
            "score": plan.quality_score,
            "horizon": plan.horizon_key,
            "strategy": plan.strategy,
        }

    if signature is not None:
        # Re-check after reading: never publish a projection read from an old
        # file under a newer file version.
        after_read = _plans_signature()
        if after_read == signature:
            _remember_signals(ticker_key, signature, signals)
    return signals
