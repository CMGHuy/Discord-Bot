"""v106 Alpaca market-data provider (alpaca-py). Bars: SIP, >=16 min old,
fully adjusted. Live: last trade on the configured feed, never its volume.
Every failure is an AlpacaMiss so the router can fall back per symbol."""
import logging
from datetime import datetime, time as dtime, timedelta, timezone

import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockSnapshotRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from swingbot.core.market import session
from swingbot.core.marketdata import rth_guard
from swingbot.core.marketdata.providers.base import (
    BAR_BASIS_ATTR, BASIS_ALPACA_RTH, CLOSE_APPROX_ATTR, NY, SIP_DELAY, rth_bar_source,
    to_alpaca_symbol, to_yf_daily, to_yf_hourly)
from swingbot.core.marketdata.shared.kinds import QuoteDetail

log = logging.getLogger(__name__)

HISTORY_FLOOR = datetime(2016, 1, 1, tzinfo=timezone.utc)
_PERIOD_DAYS = {"1d": 5, "5d": 7, "1mo": 31, "3mo": 92, "6mo": 183, "1y": 366,
                "2y": 731, "5y": 1827, "10y": 3653}
INTRADAY_DAYS = 700
ROWS_PER_PAGE = 10_000      # Alpaca bars page size; a request past it paginates serially

#: v162 history store timeframes -> Alpaca bar size. Native 1Hour bars are
#: clock-aligned and never used: hourly is rebuilt from 30-minute bars.
#: `1min` is the v267 live intra-poll read (minute_bars), never stored.
HISTORY_TIMEFRAMES = {
    "15min": TimeFrame(15, TimeFrameUnit.Minute),
    "30min": TimeFrame(30, TimeFrameUnit.Minute),
    "1d": TimeFrame.Day,
    "1min": TimeFrame.Minute,
}


_RAW_COLS = ["t", "o", "h", "l", "c", "v"]
_FRAME_COLS = ["open", "high", "low", "close", "volume"]


def _frames_from_raw(raw: dict) -> dict:
    """{alpaca symbol: frame} from a raw_data=True bars response, in the shape
    BarSet.df.xs(symbol) had: lowercase OHLCV columns over a tz-aware UTC
    index. Every symbol's timestamps are parsed in one vectorised pass."""
    symbols = [s for s, bars in raw.items() if bars]
    if not symbols:
        return {}
    flat = pd.DataFrame.from_records([b for s in symbols for b in raw[s]], columns=_RAW_COLS)
    index = pd.DatetimeIndex(pd.to_datetime(flat["t"], utc=True, format="ISO8601"), name="timestamp")
    values = flat[_RAW_COLS[1:]].to_numpy(dtype="float64")
    out, start = {}, 0
    for symbol in symbols:
        end = start + len(raw[symbol])
        out[symbol] = pd.DataFrame(values[start:end], columns=_FRAME_COLS, index=index[start:end])
        start = end
    return out


_YF_COLS = ["Open", "High", "Low", "Close", "Volume"]


def _ny_bins(df: pd.DataFrame) -> pd.DataFrame:
    """v266: a raw 30-minute frame as yf columns over a New York tz-aware
    index, every session kept (the guard picks its own window)."""
    out = pd.DataFrame(df[_FRAME_COLS].to_numpy(dtype="float64"), columns=_YF_COLS,
                       index=pd.DatetimeIndex(df.index).tz_convert(NY))
    out.index.name = "Datetime"
    return out


class AlpacaMiss(Exception):
    """Alpaca could not answer; the router falls back to yfinance."""


class AlpacaAuthError(AlpacaMiss):
    """401/403 -- the router latches its breaker until the keys change."""


def _start_for(period: str, now: datetime) -> datetime:
    days = _PERIOD_DAYS.get(period)
    return HISTORY_FLOOR if days is None else max(HISTORY_FLOOR, now - timedelta(days=days))


#: v266 RTH_BAR_SOURCE=rebuild: 30-minute rows per symbol-day a rebuilt daily
#: request also reads (46 live bins under 23/5, rounded up, as the router's
#: HALFHOUR_ROWS_PER_DAY).
REBUILD_ROWS_PER_DAY = 48


def rows_per_symbol(days: int) -> int:
    """Rows one symbol's daily request over ``days`` calendar days reads: its
    daily bars, times the 30-minute bins per day under RTH_BAR_SOURCE=rebuild
    (the rebuild fetches those bins in the same call)."""
    rows = days * 252 // 365 + 10
    return rows * REBUILD_ROWS_PER_DAY if rth_bar_source() == "rebuild" else rows


def symbols_per_request(period: str, now: datetime = None) -> int:
    """Symbols whose daily bars for `period` fit one 10k-row page (v106 T13a);
    v266: under RTH_BAR_SOURCE=rebuild the 30-minute bins count too."""
    now = now or datetime.now(timezone.utc)
    return max(1, ROWS_PER_PAGE // rows_per_symbol((now - _start_for(period, now)).days))


def _tape_is_live(now: datetime) -> bool:
    """A live US session (v266: session.is_market_live -- overnight, pre-market,
    regular, after-hours; holiday aware). Inside it an old IEX print is not
    served: in the regular session it is a miss, in every other live phase an
    old print (v223), both re-asked from yfinance. Outside it (weekend, holiday,
    the 20:00-21:00 pause) the last print IS the latest one. Under
    SESSION_MODEL=rth this is the pre-v266 04:00-20:00 tape."""
    return session.is_market_live(now)


def _trading_days_only(df: pd.DataFrame) -> pd.DataFrame:
    """v266: drop daily rows dated on a non-trading day. A Sunday-dated bar is
    Monday's overnight session bucketed by calendar day; it never reaches a
    consumer. Kept here, not in base.to_yf_daily, whose output the v162
    training store depends on unchanged."""
    idx = pd.DatetimeIndex(df.index)
    holidays = pd.DatetimeIndex(sorted(session.NYSE_HOLIDAYS))
    keep = (idx.weekday < 5) & ~idx.normalize().isin(holidays)
    return df.loc[keep]


def _daily_frames(raw: dict) -> dict:
    """{ticker: yf-shaped daily frame} on trading days only; a ticker left
    with no row is absent, like a ticker Alpaca returned nothing for."""
    frames = {t: _trading_days_only(to_yf_daily(df)) for t, df in raw.items() if not df.empty}
    return {t: df for t, df in frames.items() if not df.empty}


def rebuild_daily(daily: pd.DataFrame, bins: pd.DataFrame | None, ticker: str = "") -> pd.DataFrame:
    """v266 RTH_BAR_SOURCE=rebuild: the provider's daily frame rebuilt in the
    measured basis from the same pass's 30-minute ``bins``. Open, High, Low
    from the regular-session bins with the closing cross, Volume over
    04:00-20:00 (rth_guard.guard_frame); Close = the provider's close when it
    lies inside that RTH range (rth_guard.close_in_range), else the 16:00
    cross bin's Open, that date listed in attrs[CLOSE_APPROX_ATTR]. High and
    Low widen to the Close, as in the rebuild rule. A day without a
    regular-session bin is dropped. Tagged attrs[BAR_BASIS_ATTR] = BASIS_ALPACA_RTH."""
    guard = rth_guard.guard_frame(bins)
    days = daily.index.intersection(guard.index)
    out = guard.loc[days].copy()
    vendor = daily.loc[days, "Close"].astype("float64")
    ok = pd.Series([rth_guard.close_in_range(c, {"Low": lo, "High": hi})
                    for c, lo, hi in zip(vendor, out["Low"], out["High"])], index=days, dtype=bool)
    out["Close"] = vendor.where(ok, out["Close"])
    out["High"] = out[["High", "Close"]].max(axis=1)
    out["Low"] = out[["Low", "Close"]].min(axis=1)
    approx = tuple(ts.date().isoformat() for ts in days[~ok.to_numpy()])
    out.attrs = {BAR_BASIS_ATTR: BASIS_ALPACA_RTH, CLOSE_APPROX_ATTR: approx}
    if approx:
        log.info("rth rebuild %s: close_approx on %d day(s), last %s", ticker, len(approx), approx[-1])
    return out


class AlpacaProvider:
    def __init__(self, key_id: str, secret: str, live_feed: str = "iex", *,
                 client=None, now=None):
        self._client = client or StockHistoricalDataClient(key_id, secret)
        # Bars come back as raw dicts (v106 T13b): alpaca-py's model path
        # (Bar objects, then BarSet.df) costs ~0.45 s of GIL-bound CPU per
        # 10k-row page, which serialises the router's parallel batches.
        # An injected client serves both roles.
        self._bars_client = client or StockHistoricalDataClient(key_id, secret, raw_data=True)
        self._live_feed = DataFeed(live_feed.lower())
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _call(self, method, req, client=None):
        try:
            return getattr(client or self._client, method)(req)
        except Exception as exc:
            if getattr(exc, "status_code", None) in (401, 403):
                raise AlpacaAuthError(str(exc)) from exc
            raise AlpacaMiss(str(exc)) from exc

    def _bars(self, tickers, timeframe, start, end=None, *, adjustment=Adjustment.ALL):
        latest = self._now() - SIP_DELAY
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        req = StockBarsRequest(symbol_or_symbols=list(by_symbol), timeframe=timeframe,
                               start=start, end=latest if end is None else min(end, latest),
                               feed=DataFeed.SIP, adjustment=adjustment)
        raw = self._call("get_stock_bars", req, self._bars_client) or {}
        return {by_symbol[s]: df for s, df in _frames_from_raw(raw).items() if s in by_symbol}

    def daily_bars(self, tickers, period):
        now = self._now()
        start = _start_for(period, now)
        frames = _daily_frames(self._bars(tickers, TimeFrame.Day, start))
        if rth_bar_source() != "rebuild":
            return frames
        return self._rebuilt(frames, start.astimezone(NY).date(), now.astimezone(NY).date(),
                             Adjustment.ALL)

    def daily_bars_between(self, tickers, start, end, *, adjustment=Adjustment.ALL):
        """v171 D4: daily bars dated start..end (inclusive), SIP, Adjustment.ALL.
        v232: ``adjustment`` (default ALL, unchanged) lets the live-replay
        reconciliation ask for RAW and SPLIT bars; nothing else passes it.
        v266: under RTH_BAR_SOURCE=rebuild the bars are rebuilt (_rebuilt)."""
        lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
        hi = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
        frames = _daily_frames(self._bars(tickers, TimeFrame.Day, lo, hi, adjustment=adjustment))
        if rth_bar_source() != "rebuild":
            return frames
        return self._rebuilt(frames, start, end, adjustment)

    def _rebuilt(self, frames, start, end, adjustment):
        """v266 RTH_BAR_SOURCE=rebuild: each daily frame rebuilt from 30-minute
        bins of the same dates and adjustment (rebuild_daily). A ticker whose
        bins did not come back, or that keeps no day, is absent: a miss."""
        if not frames:
            return {}
        bins = self.halfhour_bins(list(frames), start, end, adjustment=adjustment)
        out = {t: rebuild_daily(daily, bins.get(t), t) for t, daily in frames.items()}
        return {t: df for t, df in out.items() if not df.empty}

    def intraday_bars(self, ticker, interval):
        if interval != "1h":
            return None
        start = self._now() - timedelta(days=INTRADAY_DAYS)
        raw = self._bars([ticker], TimeFrame(30, TimeFrameUnit.Minute), start)
        df = raw.get(ticker)
        return None if df is None or df.empty else to_yf_hourly(df)

    def halfhour_bins(self, tickers, start, end, *, adjustment=Adjustment.ALL):
        """v266 RTH guard: every session's 30-minute bins for New York dates
        start..end, from 20:00 the evening before ``start`` (the trade_date
        window) to midnight after ``end``. SIP, ``adjustment`` (default ALL,
        the daily bars' own adjustment, so a dividend never false-alarms);
        New York tz-aware index, yf columns, each bin stamped at its start."""
        lo = datetime.combine(start - timedelta(days=1), dtime(20, 0), tzinfo=NY)
        hi = datetime.combine(end + timedelta(days=1), dtime(0, 0), tzinfo=NY)
        raw = self._bars(tickers, TimeFrame(30, TimeFrameUnit.Minute),
                         lo.astimezone(timezone.utc), hi.astimezone(timezone.utc),
                         adjustment=adjustment)
        return {t: _ny_bins(df) for t, df in raw.items() if not df.empty}

    def history_bars(self, ticker, timeframe, start, end):
        """v162: one symbol's raw bars over [start, end] for the history store.

        SIP feed, Adjustment.ALL, `end` clamped to now - SIP_DELAY (the free
        plan's delay). alpaca-py pages inside the one call, so callers bound
        memory by asking for one calendar year at a time. Returns the raw
        frame (lowercase open..volume, tz-aware UTC index) or None when there
        are no bars. Live callers keep using _bars; this method is research-only.
        """
        bar_size = HISTORY_TIMEFRAMES.get(timeframe)
        if bar_size is None:
            raise ValueError(f"unknown history timeframe {timeframe!r}; "
                             f"expected one of {sorted(HISTORY_TIMEFRAMES)}")
        end = min(end, self._now() - SIP_DELAY)
        if start >= end:
            return None
        symbol = to_alpaca_symbol(ticker)
        req = StockBarsRequest(symbol_or_symbols=[symbol], timeframe=bar_size,
                               start=start, end=end,
                               feed=DataFeed.SIP, adjustment=Adjustment.ALL)
        raw = self._call("get_stock_bars", req, self._bars_client) or {}
        df = _frames_from_raw(raw).get(symbol)
        return None if df is None or df.empty else df

    def minute_bars(self, ticker, start, end):
        """v267 spec § 2: one symbol's 1-minute bars over [start, end], for the
        live poll path.

        The configured live feed, because SIP bars are 16 min late on the free
        plan (so `end` is not clamped); Adjustment.RAW, because the levels are
        compared with live prints. Returns None when there are no bars.
        """
        symbol = to_alpaca_symbol(ticker)
        req = StockBarsRequest(symbol_or_symbols=[symbol],
                               timeframe=HISTORY_TIMEFRAMES["1min"],
                               start=start, end=end,
                               feed=self._live_feed, adjustment=Adjustment.RAW)
        raw = self._call("get_stock_bars", req, self._bars_client) or {}
        df = _frames_from_raw(raw).get(symbol)
        return None if df is None or df.empty else df

    def _price_verdict(self, snap, now, max_age_s):
        """(price, old_print) for one snapshot -- the one place a trade is
        classified (v223). A positive trade is a hit when fresh or when no
        session is live. An old one while a session is live is an old print
        outside the NYSE regular session (overnight, pre-market, after-hours,
        the afternoon of an early close) and a miss inside it, so a frozen
        regular-hours feed still counts as an Alpaca failure. No trade or a
        non-positive price is a miss."""
        trade = getattr(snap, "latest_trade", None)
        if trade is None or not trade.price or trade.price <= 0:
            return None, False
        if (now - trade.timestamp).total_seconds() <= max_age_s or not _tape_is_live(now):
            return float(trade.price), False
        return None, not session.is_nyse_regular_session(now)

    def _fresh_price(self, snap, now, max_age_s):
        return self._price_verdict(snap, now, max_age_s)[0]

    def _quote_sides(self, snap):
        """(bid, ask, quote_at) from the snapshot's latest quote; a missing or
        non-positive side is None, and quote_at is None unless both sides exist."""
        quote = getattr(snap, "latest_quote", None)
        if quote is None:
            return None, None, None
        bid = float(quote.bid_price) if quote.bid_price and quote.bid_price > 0 else None
        ask = float(quote.ask_price) if quote.ask_price and quote.ask_price > 0 else None
        return bid, ask, (quote.timestamp if bid and ask else None)

    def _detail(self, ticker, snap, now, max_age_s):
        """(QuoteDetail or None, old_print). An old print with no two-sided
        quote has no detail but keeps its old_print flag."""
        price, old_print = self._price_verdict(snap, now, max_age_s)
        bid, ask, quote_at = self._quote_sides(snap)
        if price is None and quote_at is None:
            return None, old_print
        trade_at = snap.latest_trade.timestamp if price is not None else None
        return QuoteDetail(symbol=ticker, price=price, trade_at=trade_at, bid=bid, ask=ask,
                           quote_at=quote_at, source=f"alpaca-{self._live_feed.value}"), old_print

    def _snapshots(self, tickers):
        """One get_stock_snapshot call: ([(our ticker, snap), ...], now)."""
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        req = StockSnapshotRequest(symbol_or_symbols=list(by_symbol), feed=self._live_feed)
        snaps = self._call("get_stock_snapshot", req) or {}
        pairs = [(by_symbol[sym], snap) for sym, snap in snaps.items() if sym in by_symbol]
        return pairs, self._now()

    def latest_quote_answers(self, tickers, max_trade_age_s):
        """v223: (details, old-print tickers) from one snapshot call. A pure
        return value: the provider is shared across quote threads."""
        pairs, now = self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            detail, old_print = self._detail(ticker, snap, now, max_trade_age_s)
            if detail is not None:
                out[ticker] = detail
            if old_print:
                old.add(ticker)
        return out, frozenset(old)

    def latest_quotes(self, tickers, max_trade_age_s):
        return self.latest_quote_answers(tickers, max_trade_age_s)[0]

    def latest_price_answers(self, tickers, max_trade_age_s):
        """v223: (prices, old-print tickers) from one snapshot call."""
        pairs, now = self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            price, old_print = self._price_verdict(snap, now, max_trade_age_s)
            if price is not None:
                out[ticker] = price
            elif old_print:
                old.add(ticker)
        missing = [t for t in tickers if t not in out and t not in old]
        if missing:
            log.debug("Alpaca snapshot: no fresh price for %s", ", ".join(missing[:10]))
        return out, frozenset(old)

    def latest_prices(self, tickers, max_trade_age_s):
        return self.latest_price_answers(tickers, max_trade_age_s)[0]
