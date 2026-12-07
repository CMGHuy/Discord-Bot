"""v259: live SPY 15-minute bars from Yahoo for the intraday trend reader
(spec § 1 Live input).

The router serves only 1h bars through Alpaca, and Alpaca's 15-minute SIP
delay would exceed the reader's STALE_MINUTES, so live 15-minute bars are
Yahoo bars. This adapter calls `yf_safe.download` under the shared layer's
intraday lease (spec v171 D1) and bypasses `data_store.get_intraday`, whose
4-hour freshness gate would serve stale bars.

Returns naive America/New_York bar-START frames (the v162 store convention)
or None. It never raises: the reader turns None into UNKNOWN / stale.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import pandas as pd

from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import session
from swingbot.core.marketdata import yf_safe
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters, layer
from swingbot.core.marketdata.shared.kinds import PROVIDER_YF, DataKind

log = logging.getLogger(__name__)

SYMBOL = "SPY"
LIVE_PERIOD_DAYS = 15
TIMEOUT_SECONDS = 10          # yfinance's own default request timeout
LOCK_WAIT_SECONDS = 20.0      # never queue behind another download for longer
INTERVAL = timedelta(minutes=15)
COLUMNS = ("Open", "High", "Low", "Close", "Volume")
NEW_YORK = "America/New_York"

#: {"frame": DataFrame, "newest": naive NY start of the newest bar that was
#: already closed when it was fetched}. Empty until the first good fetch.
_memo: dict = {}


def clear_memo() -> None:
    _memo.clear()


def _naive_new_york(raw) -> pd.DataFrame | None:
    if raw is None or getattr(raw, "empty", True):
        return None
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    if any(column not in frame.columns for column in COLUMNS):
        return None
    frame = frame[list(COLUMNS)].astype("float64").dropna(subset=["Close"])
    index = pd.DatetimeIndex(frame.index)
    if index.tz is not None:
        index = index.tz_convert(NEW_YORK).tz_localize(None)
    frame.index = index
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    frame.index.name = "Datetime"
    return frame if len(frame) else None


def download_spy_15m(period_days: int, *, download=None) -> pd.DataFrame | None:
    """One bounded, single-flight Yahoo call for SPY 15-minute bars; None on any failure."""
    fetch = download or yf_safe.download
    try:
        asker = router.current_asker()
        with layer.lease(DataKind.INTRADAY_BARS, f"{SYMBOL}:15m", asker=asker,
                         deadline_s=LOCK_WAIT_SECONDS):
            raw = fetch(SYMBOL, period=f"{period_days}d", interval="15m", auto_adjust=False,
                        prepost=False, progress=False, timeout=TIMEOUT_SECONDS,
                        lock_timeout=LOCK_WAIT_SECONDS)
            counters.count(PROVIDER_YF, DataKind.INTRADAY_BARS, asker, "fetched")
        return _naive_new_york(raw)
    except Exception as exc:  # noqa: BLE001 -- DownloadBusy, BudgetDeferred, network, parse
        swallowed(log, "marketdata.spy_intraday.download", exc,
                  "SPY 15m download failed (%s: %s); the intraday trend reads stale",
                  type(exc).__name__, exc, exc_info=True)
        return None


def _session_bounds(day: date) -> tuple[datetime, datetime] | None:
    if day.weekday() >= 5 or day in session.NYSE_HOLIDAYS:
        return None
    return (datetime.combine(day, session.RTH_OPEN),
            datetime.combine(day, session.session_close(day)))


def _floor(moment: datetime) -> datetime:
    return moment.replace(minute=moment.minute - moment.minute % 15, second=0, microsecond=0)


def _expected_newest(now_et: datetime) -> datetime | None:
    """Start of the newest regular-session bar already closed at ``now_et``."""
    day = now_et.date()
    for _ in range(14):
        bounds = _session_bounds(day)
        if bounds is not None and bounds[0] + INTERVAL <= now_et:
            return _floor(min(now_et, bounds[1])) - INTERVAL
        day -= timedelta(days=1)
    return None


def _newest_closed(frame: pd.DataFrame, now_et: datetime) -> datetime | None:
    closed = frame.index[frame.index + INTERVAL <= now_et]
    return closed[-1].to_pydatetime() if len(closed) else None


def _memo_fresh(now_et: datetime) -> bool:
    newest = _memo.get("newest")
    if newest is None:
        return False
    expected = _expected_newest(now_et)
    return expected is None or newest >= expected


def fetch_spy_15m(now_et: datetime, *, download=None) -> pd.DataFrame | None:
    """The live frame for the reader at ``now_et`` (naive NY), memoised by the
    newest closed bar actually returned. None when the fetch fails."""
    if now_et.tzinfo is not None:
        raise ValueError("now_et must be a naive America/New_York datetime")
    if _memo_fresh(now_et):
        return _memo["frame"]
    frame = download_spy_15m(LIVE_PERIOD_DAYS, download=download)
    if frame is None:
        return None
    _memo.update(frame=frame, newest=_newest_closed(frame, now_et))
    return frame
