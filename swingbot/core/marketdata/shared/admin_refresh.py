"""v201: the one contract the refresher, the request door and the SPA payloads share.

Cadences and staleness thresholds are read from ``swingbot.config`` at call
time, so a hot reload takes effect on the next cycle. Imports nothing but
config, datetime and the session clock. v204 adds the snapshot staleness
kind, cadence and key shapes. v266 keys every lookup on the six session
phases (``session.session_phase``) plus the legacy three-state ``extended``;
an unknown phase reads the ``closed`` values, and ``closed``/``pause`` are
never stale.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from swingbot import config
from swingbot.core.market import session

#: Refresh-queue priorities: lower runs first.
PRIORITY_USER = 0
PRIORITY_FRESH_HINT = 1
PRIORITY_MISSING = 2

QUEUE_KIND_QUOTE = "quote"
QUEUE_KIND_SNAPSHOT = "snapshot"

HEARTBEAT_KEY = "refresher"
QUEUE_RETENTION_S = 3600

_CADENCE_ATTR = {
    session.PHASE_OVERNIGHT: "ADMIN_REFRESH_OVERNIGHT_S",
    session.PHASE_PREMARKET: "ADMIN_REFRESH_PREMARKET_S",
    session.PHASE_REGULAR: "ADMIN_REFRESH_REGULAR_S",
    session.PHASE_AFTERHOURS: "ADMIN_REFRESH_AFTERHOURS_S",
    session.PHASE_PAUSE: "ADMIN_REFRESH_PAUSE_S",
    session.PHASE_CLOSED: "ADMIN_REFRESH_CLOSED_S",
    session.SESSION_EXTENDED: "ADMIN_REFRESH_EXTENDED_S",   # legacy three-state key
}
_STALE_KINDS = ("price", "snapshot")
#: closed and pause have no entry: never stale (labelled closed).
_STALE_ATTR = {
    ("price", session.PHASE_OVERNIGHT): "ADMIN_STALE_PRICE_OVERNIGHT_S",
    ("price", session.PHASE_PREMARKET): "ADMIN_STALE_PRICE_PREMARKET_S",
    ("price", session.PHASE_REGULAR): "ADMIN_STALE_PRICE_REGULAR_S",
    ("price", session.PHASE_AFTERHOURS): "ADMIN_STALE_PRICE_AFTERHOURS_S",
    ("price", session.SESSION_EXTENDED): "ADMIN_STALE_PRICE_EXTENDED_S",
    ("snapshot", session.PHASE_OVERNIGHT): "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S",
    ("snapshot", session.PHASE_PREMARKET): "ADMIN_STALE_SNAPSHOT_PREMARKET_S",
    ("snapshot", session.PHASE_REGULAR): "ADMIN_STALE_SNAPSHOT_REGULAR_S",
    ("snapshot", session.PHASE_AFTERHOURS): "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S",
    ("snapshot", session.SESSION_EXTENDED): "ADMIN_STALE_SNAPSHOT_EXTENDED_S",
}


def refresher_on() -> bool:
    return config.ADMIN_REFRESHER == "on" and config.MARKETDATA_LAYER == "on"


def _phase_value(table: dict, phase) -> float:
    """``table[phase]``'s config value; an unknown phase reads the closed key (v266 § 2)."""
    attr = table.get(phase) or table[session.PHASE_CLOSED]
    return float(getattr(config, attr))


def cadence_s(phase: str) -> float:
    """Seconds between refresher cycles in ``phase`` (a session phase or legacy state)."""
    return _phase_value(_CADENCE_ATTR, phase)


def stale_after_s(kind: str, phase: str) -> float | None:
    """Absolute threshold; None when closed, paused or unknown (never stale)."""
    if kind not in _STALE_KINDS:
        raise ValueError(f"unknown staleness kind {kind!r}")
    attr = _STALE_ATTR.get((kind, phase))
    return None if attr is None else float(getattr(config, attr))


def heartbeat_stalled(beat_at: datetime | None, cadence: float,
                      now: datetime | None = None) -> bool:
    if beat_at is None:
        return True
    now = now or datetime.now(timezone.utc)
    return (now - beat_at).total_seconds() > 3 * float(cadence)


def quote_mark_key(symbol: str) -> str:
    return f"quote:{str(symbol).upper().strip()}"


SNAPSHOT_RISK = "risk"
SNAPSHOT_ANALYTICS = "analytics.snapshot"
#: scope.LEDGERS, restated so marketdata imports nothing from analytics (pinned by test).
_LEDGERS = ("main", "weak", "both")
_SNAPSHOT_CADENCE_ATTR = {
    session.PHASE_OVERNIGHT: "ADMIN_SNAPSHOT_OVERNIGHT_S",
    session.PHASE_PREMARKET: "ADMIN_SNAPSHOT_PREMARKET_S",
    session.PHASE_REGULAR: "ADMIN_SNAPSHOT_REGULAR_S",
    session.PHASE_AFTERHOURS: "ADMIN_SNAPSHOT_AFTERHOURS_S",
    session.PHASE_PAUSE: "ADMIN_SNAPSHOT_PAUSE_S",
    session.PHASE_CLOSED: "ADMIN_SNAPSHOT_CLOSED_S",
    session.SESSION_EXTENDED: "ADMIN_SNAPSHOT_EXTENDED_S",   # legacy three-state key
}
_MONTH = r"\d{4}-(?:0[1-9]|1[0-2])"
_LEDGER = "|".join(_LEDGERS)
PRESETS = ("30d", "90d", "ytd")
#: aggregate.DIMENSIONS' prebuilt subset and dashboard_ledger.LEDGER_MODES, restated (pinned by test).
_DIMS = ("strategy", "horizon", "direction", "dow")
_MODES = ("active", "today", "all")
SIG_DAILY_BARS = "sig.daily_bars"
_SNAPSHOT_KEY = re.compile(
    rf"(?:risk|analytics\.snapshot"
    rf"|analytics\.(?:performance|equity_curve):(?:{_LEDGER})(?::(?:{'|'.join(PRESETS)}))?"
    rf"|analytics\.by_dimension:(?:{'|'.join(_DIMS)})"
    rf"|analytics\.(?:heat_grid|variance_band|exit_quality|cancel_precision)"
    rf"|dashboard\.ledger:(?:{'|'.join(_MODES)})|sig\.daily_bars|calendar\.pnl:{_MONTH})")
_MARK_PREFIX = "snapshot:"


def snapshot_cadence_s(phase: str) -> float:
    """Seconds between snapshot rebuilds in ``phase``; unknown -> the closed cadence."""
    return _phase_value(_SNAPSHOT_CADENCE_ATTR, phase)


def snapshot_mark_timeout_s() -> float:
    return float(config.ADMIN_SNAPSHOT_BUDGET_S) + 30.0


def _checked_ledger(ledger: str) -> str:
    if ledger not in _LEDGERS:
        raise ValueError(f"unknown ledger {ledger!r}")
    return ledger


def performance_key(ledger: str) -> str:
    return f"analytics.performance:{_checked_ledger(ledger)}"


def equity_curve_key(ledger: str) -> str:
    return f"analytics.equity_curve:{_checked_ledger(ledger)}"


def calendar_key(month: str) -> str:
    if not re.fullmatch(_MONTH, str(month)):
        raise ValueError(f"not a YYYY-MM month: {month!r}")
    return f"calendar.pnl:{month}"


def is_snapshot_key(key) -> bool:
    return isinstance(key, str) and _SNAPSHOT_KEY.fullmatch(key) is not None


def view_key(route: str, variant: str = "") -> str:
    """A prebuilt view's snapshot key: ``route`` or ``route:variant``."""
    key = f"{route}:{variant}" if variant else route
    if not is_snapshot_key(key):
        raise ValueError(f"not a prebuilt view key: {key!r}")
    return key


def snapshot_mark_key(key: str) -> str:
    if not is_snapshot_key(key):
        raise ValueError(f"not a snapshot key: {key!r}")
    return _MARK_PREFIX + key


def snapshot_key_of(mark_key: str) -> str | None:
    if not isinstance(mark_key, str) or not mark_key.startswith(_MARK_PREFIX):
        return None
    key = mark_key[len(_MARK_PREFIX):]
    return key if is_snapshot_key(key) else None


def calendar_months(now: datetime | None = None) -> tuple[str, str]:
    d = session.now_et(now).date()
    return (f"{d:%Y-%m}", f"{d.replace(day=1) - timedelta(days=1):%Y-%m}")
