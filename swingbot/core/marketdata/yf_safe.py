"""Process-wide serialisation of ``yfinance.download``.

The pinned yfinance 0.2.66 builds ``download()`` on module globals
(``shared._DFS``/``shared._ERRORS``) that every call resets and then fills.
Two threads downloading at once in the same process corrupt each other's
results. Production showed three distinct symptoms:
"dictionary changed size during iteration", "No objects to concatenate",
and a frame carrying another ticker's columns. That last one flattened to
duplicate ``Open``/``High`` columns and 500'd ``/api/v1/market/chart``.
scanning/fetch.py avoids the race for the scan by downloading in spawned
processes. Every in-process caller (price batches, the admin chart,
data_store, the backtest cache) goes through ``download`` here instead.

The upstream fix landed in yfinance 1.4.0. Drop this lock only after
upgrading past that and re-verifying.

``yf.download`` is looked up at call time, so tests that monkeypatch
``yfinance.download`` still intercept every call.

Every download emits one ``provider.call`` event (v261). A rate limit is read
from ``shared._ERRORS`` because yfinance never raises it.
"""
import logging
import threading
import time

import yfinance as yf

from swingbot import config
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.budget import BudgetDeferred  # noqa: F401
from swingbot.core.marketdata.shared.kinds import PROVIDER_YF
from swingbot.core.marketdata.yf_log_filter import install_yf_noise_filter

log = logging.getLogger(__name__)
install_yf_noise_filter()

_DOWNLOAD_LOCK = threading.Lock()


class DownloadBusy(RuntimeError):
    """The download lock could not be taken inside the caller's wait limit.

    Expected under load, not a fault: the caller renders without the data and
    the next refresh retries. `no_retry` stops `with_retry` multiplying the
    wait by its attempt count.
    """
    no_retry = True


#: Wait limit applied when a caller passes none. `None` (every process but the
#: admin web process, v132) means wait as long as it takes -- the scanner and
#: backtests must never lose a download to a busy lock.
_default_lock_timeout: float | None = None


def set_default_lock_timeout(seconds: float | None) -> None:
    global _default_lock_timeout
    _default_lock_timeout = seconds


def _take_yf_token() -> None:
    """v171 D6, `on` mode only: one yfinance token per download at the
    caller's tier. Tiers 1-3 (stops, re-quote, scan) are never denied."""
    if config.MARKETDATA_LAYER != "on":
        return
    from swingbot.core.marketdata.providers.router import current_asker  # lazy: router imports data paths
    asker = current_asker()
    if budget.take(PROVIDER_YF, asker) or asker.priority <= 3:
        return
    raise BudgetDeferred(f"yfinance budget short for {asker.value}")


_INTRADAY_INTERVALS = frozenset({"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"})


def _rate_limited(before) -> bool:
    """True when this call replaced yfinance's error dict with a rate-limit entry."""
    current = getattr(getattr(yf, "shared", None), "_ERRORS", None)
    if current is before or not isinstance(current, dict):
        return False
    return any("YFRateLimitError" in str(v) or "Rate limited" in str(v)
               for v in current.values())


def _download_kind(kwargs: dict) -> str:
    return "intraday" if kwargs.get("interval", "1d") in _INTRADAY_INTERVALS else "bars"


def _ticker_count(args: tuple, kwargs: dict) -> int:
    tickers = kwargs.get("tickers", args[0] if args else None)
    if isinstance(tickers, str):
        return len(tickers.replace(",", " ").split())
    if isinstance(tickers, (list, tuple, set)):
        return len(tickers)
    return 0


def _emit_download(args, kwargs, started, exc, frame, *, limited) -> None:
    outcome = "ratelimited" if limited else call_events.outcome_of(exc, frame, late=False)
    call_events.emit_call(PROVIDER_YF, _download_kind(kwargs), _ticker_count(args, kwargs),
                          started, outcome, call_events.http_status(exc))
    if outcome == "ratelimited":
        call_events.emit_ratelimit("yfinance", "download", call_events.retry_after(exc))


def _timed_download(args: tuple, kwargs: dict):
    before = getattr(getattr(yf, "shared", None), "_ERRORS", None)
    started = time.monotonic()
    try:
        frame = yf.download(*args, **kwargs)
    except Exception as exc:
        _emit_download(args, kwargs, started, exc, None, limited=False)
        raise
    _emit_download(args, kwargs, started, None, frame, limited=_rate_limited(before))
    return frame


def download(*args, lock_timeout: float | None = None, **kwargs):
    _take_yf_token()
    limit = lock_timeout if lock_timeout is not None else _default_lock_timeout
    if not _DOWNLOAD_LOCK.acquire(timeout=-1 if limit is None else limit):
        raise DownloadBusy(f"yfinance download lock busy for {limit:g}s")
    try:
        frame = _timed_download(args, kwargs)
    finally:
        _DOWNLOAD_LOCK.release()
    if frame is None or getattr(frame, "empty", False):
        log.debug("yfinance download returned no rows: tickers=%r",
                  kwargs.get("tickers", args[0] if args else None))
    return frame
