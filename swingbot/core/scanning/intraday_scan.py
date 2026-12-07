"""v259: the intraday trend pass -- every wiring decision of the gate (spec §§ 1-3).

Once per scan pass, beside regime_scan.regime_for_pass(): `off` builds nothing
and fetches nothing. Else SPY 15-minute bars are fetched (spy_intraday,
memoised), classified at the pass time, every confirmed flip of today's
session is written once (its capped simple-channel notice enqueued in the
same transaction), and today's mode-on holds are loaded as prior holds. The
result is one immutable IntradayContext every call site shares.

Never raises: a failed fetch reads UNKNOWN, a failed store step is logged and
skipped, and any other failure returns None, which every call site treats as
off. `gate_plan` / `record_verdict` (V259-10b) are the DB half; qualify.py
stays pure (it decides and stamps), so the replay runs it with no store.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from swingbot import config
from swingbot.core.db.repositories.intraday_trend import intraday_flips_repo, intraday_holds_repo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import intraday_trend as it
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.marketdata import spy_intraday
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_notices

log = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")


def intraday_mode() -> str:
    mode = str(getattr(config, "INTRADAY_TREND_MODE", "off") or "off").strip().lower()
    return mode if mode in MODES else "off"


def _utc(naive_ny: datetime) -> datetime:
    return naive_ny.replace(tzinfo=US_MARKET_TZ).astimezone(timezone.utc)


def _guarded(tag: str, fn: Callable, *args):
    """fn(*args), or None after logging: a store step never costs the pass its trend."""
    try:
        return fn(*args)
    except Exception as exc:
        swallowed(log, tag, exc, "intraday: %s failed: %s", tag, exc)
        return None


def _bars(fetch: Callable, now_et: datetime):
    return _guarded("scan.intraday.fetch", fetch, now_et)


def _notice_mode(to_state: str, mode: str, long_on: bool, short_on: bool) -> str:
    """'on' only when the side the flip holds (either side, for NEUTRAL) is enabled in mode
    on; else 'shadow' -- in mode on a disabled direction behaves as shadow (spec § 2)."""
    enabled = {it.DOWN: long_on, it.UP: short_on}.get(to_state, long_on or short_on)
    return "on" if mode == "on" and enabled else "shadow"


def _flip_row(flip: it.Flip, session: it.SessionHours, now: datetime) -> dict:
    return {"session_date": session.day, "flipped_at": _utc(flip.at),
            "from_state": flip.from_state, "to_state": flip.to_state, "spy_close": flip.close,
            "vwap": flip.vwap, "ema_fast": flip.ema_fast, "ema_slow": flip.ema_slow,
            "computed_at": now}


def _write_flips(found: list, session: it.SessionHours, now: datetime, switches: tuple,
                 repo) -> int:
    """Offer every flip to the write-once table; returns how many this pass stored."""
    won = 0
    for flip in found:
        row = _flip_row(flip, session, now)
        notice = intraday_notices.notice_for(row, mode=_notice_mode(flip.to_state, *switches))
        won += bool(repo.insert_flip(row, notice_for=notice))
    return won


def _todays_flips(bars, session, now_et: datetime) -> list:
    if bars is None or session is None:
        return []
    # flips() clocks at the session close; the cut keeps a forming bar out.
    return it.flips(it.usable_bars(bars, now_et=now_et), session)


def _build(now: datetime, mode: str, fetch: Callable, flips_repo, holds_repo) -> ig.IntradayContext:
    now_et = now.astimezone(US_MARKET_TZ).replace(tzinfo=None)
    session = it.session_hours(now_et.date())
    bars = _bars(fetch, now_et)
    trend = it.classify(bars, now_et=now_et, session=session)
    long_on, short_on = bool(config.INTRADAY_TREND_LONG), bool(config.INTRADAY_TREND_SHORT)
    found = _guarded("scan.intraday.flips_found", _todays_flips, bars, session, now_et) or []
    _guarded("scan.intraday.flips", _write_flips, found, session, now, (mode, long_on, short_on),
             flips_repo)
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=now, session_date=None if session is None else session.day)


def context_for_pass(now: datetime | None = None, *, fetch=None, flips_repo=None,
                     holds_repo=None) -> ig.IntradayContext | None:
    """The pass's intraday snapshot; None under off (nothing fetched) or on any failure."""
    mode = intraday_mode()
    if mode == "off":
        return None
    try:
        if now is not None and now.tzinfo is None:
            raise ValueError("the pass clock must be timezone-aware")
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        return _build(stamp, mode, fetch or spy_intraday.fetch_spy_15m,
                      flips_repo or intraday_flips_repo(), holds_repo or intraday_holds_repo())
    except Exception as exc:
        swallowed(log, "scan.intraday.pass", exc,
                  "intraday pass failed; scanning without it: %s", exc, exc_info=True)
        return None
