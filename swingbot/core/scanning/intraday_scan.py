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
from collections.abc import Callable, Mapping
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
STAGE = "intraday_trend"
_RECORDED_STAGES = (STAGE, "trade_decision")


def intraday_mode() -> str:
    mode = str(getattr(config, "INTRADAY_TREND_MODE", "off") or "off").strip().lower()
    return mode if mode in MODES else "off"


def _utc(naive_ny: datetime) -> datetime:
    return naive_ny.replace(tzinfo=US_MARKET_TZ).astimezone(timezone.utc)


# Each guarded step below logs and returns None on failure, so a store step never
# costs the pass its trend. One handler per step: swallowed() tags are literals.
_FAILED = "intraday: %s failed: %s"


def _bars(fetch: Callable, now_et: datetime):
    try:
        return fetch(now_et)
    except Exception as exc:
        swallowed(log, "scan.intraday.fetch", exc, _FAILED, "scan.intraday.fetch", exc)
        return None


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


def _prior_holds(rows: list) -> dict:
    """First mode-on hold per (ticker, direction, strategy), unless its latest row is a release."""
    first, released = {}, set()
    for row in rows:                                   # holds_on: ordered by held_at
        if row["mode"] != "on":
            continue
        key = (row["ticker"], row["direction"], row["strategy"])
        if row["reason"] == ig.REASON_RELEASED:
            released.add(key)
            continue
        released.discard(key)
        first.setdefault(key, ig.HoldRef(row["held_at"], float(row["entry"]), float(row["stop"])))
    return {key: ref for key, ref in first.items() if key not in released}


def _load_prior(session, repo) -> dict:
    return {} if session is None else _prior_holds(repo.holds_on(session.day))


def _guarded_flips_found(bars, session, now_et: datetime) -> list:
    try:
        return _todays_flips(bars, session, now_et)
    except Exception as exc:
        swallowed(log, "scan.intraday.flips_found", exc, _FAILED, "scan.intraday.flips_found", exc)
        return []


def _guarded_write_flips(found: list, session, now: datetime, switches: tuple, repo) -> None:
    try:
        _write_flips(found, session, now, switches, repo)
    except Exception as exc:
        swallowed(log, "scan.intraday.flips", exc, _FAILED, "scan.intraday.flips", exc)


def _guarded_prior(session, repo) -> dict:
    try:
        return _load_prior(session, repo)
    except Exception as exc:
        swallowed(log, "scan.intraday.holds", exc, _FAILED, "scan.intraday.holds", exc)
        return {}


def _build(now: datetime, mode: str, fetch: Callable, flips_repo, holds_repo) -> ig.IntradayContext:
    now_et = now.astimezone(US_MARKET_TZ).replace(tzinfo=None)
    session = it.session_hours(now_et.date())
    bars = _bars(fetch, now_et)
    trend = it.classify(bars, now_et=now_et, session=session)
    long_on, short_on = bool(config.INTRADAY_TREND_LONG), bool(config.INTRADAY_TREND_SHORT)
    found = _guarded_flips_found(bars, session, now_et) or []
    _guarded_write_flips(found, session, now, (mode, long_on, short_on), flips_repo)
    prior = _guarded_prior(session, holds_repo) or {}
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=now, session_date=None if session is None else session.day,
                              prior_holds=prior)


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


def _row_kind(plan, ctx: ig.IntradayContext, decision: ig.Decision) -> tuple[str, str] | None:
    """(reason, mode) of the row this decision earns; None when it earns none."""
    if decision.action == ig.HOLD:
        return decision.reason, "on"
    if decision.would_hold:
        return decision.reason, "shadow"      # in mode on, a disabled direction is shadow
    if ig.hold_key(plan) in ctx.prior_holds:
        return ig.REASON_RELEASED, "on"
    return None


def _record(plan, ctx: ig.IntradayContext, decision: ig.Decision, sector, repo) -> bool:
    kind = _row_kind(plan, ctx, decision)
    if kind is None or ctx.session_date is None:
        return False
    row = {"session_date": ctx.session_date, "held_at": ctx.now, "ticker": plan.ticker,
           "direction": plan.direction, "strategy": plan.strategy, "horizon": plan.horizon_key,
           "reason": kind[0], "mode": kind[1], "sector": sector,
           "entry": float(plan.trigger_price), "stop": float(plan.stop_loss),
           "computed_at": ctx.now}
    try:
        return bool((repo or intraday_holds_repo()).insert(row))
    except Exception as exc:
        swallowed(log, "scan.intraday.hold_row", exc, _FAILED, "scan.intraday.hold_row", exc)
        return False


def gate_plan(plan, ctx: ig.IntradayContext | None, *, sector: str | None,
              repo=None) -> ig.Decision:
    """Decide, stamp and record one attached plan; ctx None (off) -> PASS, nothing touched."""
    decision = ig.decide_for(plan, ctx)
    if ctx is None:
        return decision
    ig.stamp_plan(plan, ctx, decision)
    _record(plan, ctx, decision, sector, repo)
    return decision


def record_verdict(verdict, ctx: ig.IntradayContext | None, *, sector_of: Mapping) -> bool:
    """The DB half of a qualify verdict qualify.py already decided and stamped."""
    item = getattr(verdict, "item", None)
    decision = getattr(item, "intraday_decision", None)
    plan = getattr(item, "plan_v2", None)
    if ctx is None or decision is None or plan is None:
        return False
    # Accepted has no stage. A plan rejected later at trade_decision (already open) was
    # decided first, exactly as the base lane writes its row before the open-trade check.
    if getattr(verdict, "stage", STAGE) not in _RECORDED_STAGES:
        return False
    return _record(plan, ctx, decision, (sector_of or {}).get(plan.ticker), None)
