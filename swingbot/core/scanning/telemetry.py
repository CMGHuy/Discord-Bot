"""Append-only scan telemetry, slowdown detection and provider health."""
import datetime as dt
import json as _json
import os

from swingbot import config
from swingbot.core.infra.telemetry_archive import LIVE_NAME, archive_signature, telemetry_rows
from swingbot.core.marketdata.providers.base import (
    SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_OLD_PRINT)
from swingbot.core.marketdata import freshness_dates


TELEMETRY_PATH = os.path.join(config.DATA_DIR, "scan_telemetry.jsonl")


def log_scan_telemetry(stats: dict, path: str | None = None) -> None:
    """Append one scan row, including optional ``phases_s`` timing details.

    The compact append-only history feeds ``scan_slowdown()`` and the admin
    scan-health display.  Phase timings are intentionally raw numbers rather
    than a second derived view so operators can identify whether crawl,
    pricing, enrichment, analysis, or alert finalisation regressed.
    """
    import datetime as dt
    row = {"at": dt.datetime.now(dt.timezone.utc).isoformat(), **stats}
    with open(path or TELEMETRY_PATH, "a", encoding="utf-8") as f:
        f.write(_json.dumps(row) + "\n")
    from swingbot.core.db import notify
    notify.publish("scan")


def _loads_or_none(line: str):
    try:
        return _json.loads(line)
    except ValueError:
        return None


def _tail(path: str, n: int) -> list:
    """Rows of the last `n` lines; blank and malformed lines (a torn append) are skipped."""
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()[-n:]
    rows = (_loads_or_none(l) for l in lines if l.strip())
    return [row for row in rows if row is not None]


def _has_older_months(path: str) -> bool:
    """True when `path` is the live stream and a rotation left files beside it."""
    if os.path.basename(path) != LIVE_NAME:
        return False
    return any(name != LIVE_NAME for name, _mtime, _size in archive_signature(os.path.dirname(path)))


def _previous_month_start(now: dt.datetime) -> dt.datetime:
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (first - dt.timedelta(days=1)).replace(day=1)


def recent_telemetry(n: int = 50, path: str | None = None) -> list:
    """The last `n` telemetry rows, in file order.

    An explicit `path` reads that file only. The default live file, when it
    holds fewer than `n` rows and a monthly rotation has left archives beside
    it (the first days of a month), is topped up through `telemetry_rows` from
    the previous month's archive on, so slowdown detection keeps its history.
    """
    target = path or TELEMETRY_PATH
    try:
        rows = _tail(target, n)
    except OSError:
        rows = []
    if path is not None or len(rows) >= n or not _has_older_months(target):
        return rows
    try:
        since = _previous_month_start(dt.datetime.now(dt.timezone.utc))
        return telemetry_rows(since, data_dir=os.path.dirname(target))[-n:]
    except OSError:
        return rows


def recent_scan_telemetry(n: int = 50, path: str | None = None) -> list:
    """The last ``n`` SCAN rows only. The file also carries rows with no
    ``duration_s`` -- deploy_marker.py's ``{"type": "deploy"}`` markers --
    and a reader that indexes ``duration_s`` must never see those."""
    rows = [r for r in recent_telemetry(n + 50, path=path)
            if isinstance(r, dict) and isinstance(r.get("duration_s"), (int, float))]
    return rows[-n:]


def scan_slowdown(path: str | None = None) -> bool:
    """True when the latest logged scan took more than 2x the median of
    the prior 20 -- a real slowdown, not noise from a single slow ticker."""
    rows = recent_scan_telemetry(21, path=path)
    if len(rows) < 6:
        return False
    import statistics
    prior = [r["duration_s"] for r in rows[:-1]]
    return rows[-1]["duration_s"] > 2 * statistics.median(prior)


# --- v148 O4: provider degradation metrics ------------------------------------

def fallback_rate(source_counts: list[dict]) -> float | None:
    """yfinance-fallback over everything Alpaca was asked for (hits + misses),
    pooled across `source_counts` -- daily-frame and live-price count dicts
    alike. None when Alpaca was asked for nothing (disabled, or its breaker
    open throughout). The one formula behind each scan's
    ``provider_fallback_rate`` and the Risk page's pooled rate (v106).
    v223: yfinance-old-print is in neither term -- an old IEX print outside
    the regular session is neither an Alpaca hit nor an Alpaca failure."""
    hits = sum(int(d.get(SOURCE_ALPACA, 0)) for d in source_counts)
    misses = sum(int(d.get(SOURCE_FALLBACK, 0)) for d in source_counts)
    return misses / (hits + misses) if hits + misses else None


def old_print_rate(price_sources: dict | None) -> float | None:
    """v223: old IEX prints re-asked from yfinance, as a share of live-price
    asks -- yfinance-old-print / (alpaca + yfinance-fallback +
    yfinance-old-print), over `price_sources` only (daily frames are never
    old prints). None when that sum is 0 or there is no count dict. Display
    only: nothing alerts on it."""
    if not isinstance(price_sources, dict):
        return None
    old = int(price_sources.get(SOURCE_OLD_PRINT, 0))
    asked = old + sum(int(price_sources.get(k, 0)) for k in (SOURCE_ALPACA, SOURCE_FALLBACK))
    return old / asked if asked else None


def _is_empty(df) -> bool:
    return df is None or df.empty


def _stale_tickers(tickers: list, frames: dict, today: dt.date) -> list[str] | None:
    """Tickers whose frame misses a session it should hold (v271 shared rule);
    None when the calendar cannot say."""
    if freshness_dates.expected_session(today) is None:
        return None
    return sorted(t for t in tickers if freshness_dates.stale_dates(t, frames.get(t), today))


#: A ticker is named in `missing_days` from this many missing sessions on: one can
#: be a late provider, two means the bar was still refused a session later.
MISSING_DAYS_WARN_SESSIONS = 2


def _missing_days(tickers: list, frames: dict, today: dt.date) -> dict[str, str] | None:
    """{ticker: first missing session} for the tickers whose daily history misses
    MISSING_DAYS_WARN_SESSIONS or more; None when the calendar cannot say."""
    if freshness_dates.expected_session(today) is None:
        return None
    out = {}
    for ticker in sorted(tickers):
        missing = freshness_dates.missing_sessions(ticker, frames.get(ticker), today)
        if len(missing) >= MISSING_DAYS_WARN_SESSIONS:
            out[ticker] = missing[0].isoformat()
    return out


def provider_health(tickers: list, frames: dict, data_sources: dict | None,
                    price_sources: dict | None, today: dt.date) -> dict:
    """v148 O4: one scan's provider degradation, seven telemetry-row fields.

    `today` is the ET market date (``market_today()``), never
    ``date.today()``. `frames` is the scan's ticker -> frame dict, whose
    values may be None.

    - ``provider_fallback_rate``: :func:`fallback_rate` over this scan's
      `data_sources` + `price_sources`. Blind to a price chunk whose child was
      killed on timeout (it lands in the ``none`` bucket); that shows as the
      ``scan.run_bounded`` swallowed count instead.
    - ``old_print_rate``: :func:`old_print_rate` over `price_sources` only
      (v223), labelled "of live-price asks" wherever it is shown.
    - ``empty_symbols`` / ``empty_rate``: tickers with no frame or an empty one.
    - ``stale_symbols``: frames whose last bar misses a session they should
      contain (`freshness_dates`, § 0 of v271); `stale_frame_tickers` names
      them; the stale-frame ops notice (v271) reads both. None / [] when the
      calendar cannot say.
    - ``missing_days``: :func:`_missing_days`, read by the missing-days ops
      notice (`ops_watch.check_missing_days`).
    """
    rate = fallback_rate([d for d in (data_sources, price_sources) if isinstance(d, dict)])
    old = old_print_rate(price_sources)
    stale = _stale_tickers(tickers, frames, today)
    empty = sum(1 for ticker in tickers if _is_empty(frames.get(ticker)))
    return {
        "provider_fallback_rate": None if rate is None else round(rate, 4),
        "old_print_rate": None if old is None else round(old, 4),
        "empty_symbols": empty,
        "empty_rate": round(empty / len(tickers), 4) if tickers else None,
        "stale_symbols": None if stale is None else len(stale),
        "stale_frame_tickers": stale or [],
        "missing_days": _missing_days(tickers, frames, today),
    }
