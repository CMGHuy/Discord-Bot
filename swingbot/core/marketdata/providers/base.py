"""v106 provider contract: which symbols Alpaca may serve, and the frame
shapes every provider must hand back -- identical to what the yfinance path
returns today, so no consumer can tell the sources apart."""
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from swingbot import config
from swingbot.core.marketdata.asset_class import classify

NY = ZoneInfo("America/New_York")
SOURCE_ALPACA = "alpaca"
SOURCE_YF = "yfinance"
SOURCE_FALLBACK = "yfinance-fallback"
#: v223: Alpaca's last IEX trade is older than ALPACA_MAX_TRADE_AGE_SECONDS
#: while the tape is open outside the regular session, so yfinance was asked
#: on purpose. Not an Alpaca failure: telemetry.fallback_rate never counts it.
SOURCE_OLD_PRINT = "yfinance-old-print"
SOURCE_SPOT = "spot"                 # v109: gold-api.com live spot quote
SOURCE_SPOT_SCALED = "spot-scaled"   # v109: futures bars x live spot ratio
#: v106/v266: the free SIP tape is delayed; a bar is requested, and a daily bar
#: persisted, only once it is this old. Shared by the Alpaca provider (request
#: end clamp) and daily_delta's persist rule (bar D after D's close + SIP_DELAY).
SIP_DELAY = timedelta(minutes=16)
#: v260 B2: a live price the shared layer served without fetching it in this
#: call (hit, shared-wait, budget-deferred), and one answered by the in-process
#: last-good fallback. Scan telemetry labels only -- never a router tag, so
#: neither is in PRICE_SOURCES and neither enters a fallback / old-print rate.
SOURCE_CACHE = "cache"
SOURCE_STALE = "stale"

#: v223: every tag the live-price router path writes to last_source for an
#: Alpaca-eligible or plain-yfinance ticker. fetch's price buckets are built
#: from it, so a new tag can never fall silently into "none".
PRICE_SOURCES = (SOURCE_ALPACA, SOURCE_YF, SOURCE_FALLBACK, SOURCE_OLD_PRINT)

#: v266 bar-side kill switch (config.RTH_BAR_SOURCE, read per call). Under
#: "rebuild" the Alpaca provider builds daily bars from 30-minute bins and tags
#: each frame attrs[BAR_BASIS_ATTR] = BASIS_ALPACA_RTH; daily_delta keeps those
#: frames in their own cache and refuses them anywhere else.
BASIS_ALPACA_RTH = "alpaca-rth"
BAR_BASIS_ATTR = "bar_basis"
#: attrs key on a rebuilt frame: the ISO dates whose Close is the 16:00 cross
#: bin's Open because the provider's daily close fell outside the RTH range.
#: In memory only (the caches hold OHLCV); the provider logs it at INFO.
CLOSE_APPROX_ATTR = "close_approx"
RTH_BAR_SOURCES = ("provider", "rebuild")


def rth_bar_source() -> str:
    """config.RTH_BAR_SOURCE read per call (SIGHUP-safe); unknown or unset is
    "provider", today's bars."""
    value = getattr(config, "RTH_BAR_SOURCE", "provider")
    return value if value in RTH_BAR_SOURCES else "provider"

_US_SHAPE = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$")
_COLS = {"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}


def is_alpaca_eligible(ticker: str) -> bool:
    t = (ticker or "").upper().strip()
    if not _US_SHAPE.match(t):
        return False
    return classify(t) in {"equity", "etf"}


def to_alpaca_symbol(ticker: str) -> str:
    return ticker.upper().strip().replace("-", ".")


def _yf_columns(df: pd.DataFrame) -> pd.DataFrame:
    return df[list(_COLS)].rename(columns=_COLS).astype("float64")


def to_yf_daily(df: pd.DataFrame) -> pd.DataFrame:
    out = _yf_columns(df)
    out.index = pd.DatetimeIndex(df.index).tz_convert(NY).normalize().tz_localize(None)
    out.index.name = "Date"
    return out


def to_yf_hourly(df30: pd.DataFrame) -> pd.DataFrame:
    frame = _yf_columns(df30)
    frame.index = pd.DatetimeIndex(df30.index).tz_convert(NY)
    frame = frame.between_time("09:30", "15:59")
    out = frame.resample("60min", origin="start_day", offset="30min",
                         label="left", closed="left").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    out = out.dropna(subset=["Open"])
    out.index.name = "Datetime"
    return out


def to_store_intraday(df: pd.DataFrame) -> pd.DataFrame:
    """v162 history store: raw Alpaca intraday bars (UTC) as naive
    America/New_York wall-clock bars labelled at the bar start, index
    `Datetime`. Every session is kept (04:00-20:00 ET); readers filter.
    A naive input index is taken as UTC. Duplicates (a year window's
    inclusive end) keep the last bar."""
    out = _yf_columns(df)
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    out.index = idx.tz_convert(NY).tz_localize(None)
    out.index.name = "Datetime"
    out = out[~out.index.duplicated(keep="last")]
    return out.sort_index()


def to_store_hourly(df30: pd.DataFrame) -> pd.DataFrame:
    """v162 history store: `to_yf_hourly` (09:30-anchored, regular hours,
    the last bar 15:30-16:00 is a half-hour) with the New York index made
    naive. Wall-clock times are kept as they are."""
    out = to_yf_hourly(df30)
    out.index = pd.DatetimeIndex(out.index).tz_localize(None)
    out.index.name = "Datetime"
    return out
