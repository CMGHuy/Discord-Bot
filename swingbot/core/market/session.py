"""US regular-trading-hours calendar for the live plan manager."""
from __future__ import annotations

import datetime as dt
import bisect
import functools
from collections.abc import Iterable
from typing import NamedTuple
from zoneinfo import ZoneInfo

from swingbot import config

US_MARKET_TZ = ZoneInfo("America/New_York")
# The operator's clock: the scan session window, the dashboard's "today", the
# daily retrospective and the account's day boundary all read it. Defined once
# so no two surfaces can disagree about when a day starts.
BERLIN_TZ = ZoneInfo("Europe/Berlin")

# The open is inclusive and the close is exclusive.
RTH_OPEN = dt.time(9, 30)
RTH_CLOSE = dt.time(16, 0)

# The full US tape, premarket through after-hours. Wider than RTH, and
# NOT the same question: RTH asks "is the regular session running", this
# asks "is there a live tape at all, such that a quote reflects something
# that actually just traded".
TAPE_OPEN = dt.time(4, 0)
TAPE_CLOSE = dt.time(20, 0)


def now_et(now: dt.datetime | None = None) -> dt.datetime:
    """Return ``now`` (or the current moment) as an aware ET datetime."""
    if now is None:
        return dt.datetime.now(US_MARKET_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=US_MARKET_TZ)
    return now.astimezone(US_MARKET_TZ)


def now_berlin(now: dt.datetime | None = None) -> dt.datetime:
    """Return ``now`` (or the current moment) as an aware Berlin datetime."""
    if now is None:
        return dt.datetime.now(BERLIN_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=BERLIN_TZ)
    return now.astimezone(BERLIN_TZ)


def is_regular_session(now: dt.datetime | None = None) -> bool:
    """Return whether ``now`` falls in Mon-Fri 09:30 <= t < 16:00 ET."""
    et = now_et(now)
    if et.weekday() >= 5:
        return False
    return RTH_OPEN <= et.time() < RTH_CLOSE


def is_tape_open(now: dt.datetime | None = None) -> bool:
    """Return whether a live US tape exists at ``now`` -- Mon-Fri
    04:00 <= t < 20:00 ET, excluding NYSE full-day closures.

    The question this answers is "would a quote taken right now reflect a
    trade that actually just happened?", which is NOT the same as
    `is_regular_session` (narrower: the regular session only) nor the
    inverse of `is_quiet_hours` (wider, and anchored to the operator's
    Berlin clock rather than to the market at all).

    It exists because those two are not interchangeable and one caller
    learned that expensively (2026-09-14): the plan manager's poll window
    became "not quiet hours", which in Berlin terms starts 08:00 -- 02:00
    ET, two hours before any tape exists. `get_current_price` uses
    `prepost=True` and happily returns YESTERDAY's last after-hours print
    at 02:00 ET, with no way for the caller to tell it apart from a live
    one. Anything that records "this is what the tape was doing" has to
    ask this, not the poll window.
    """
    et = now_et(now)
    if et.weekday() >= 5 or et.date() in NYSE_HOLIDAYS:
        return False
    return TAPE_OPEN <= et.time() < TAPE_CLOSE


# The after-hours session ends 17:00 ET on an early-close day (v260 B5).
EARLY_CLOSE_TAPE_CLOSE = dt.time(17, 0)


def is_extended_session_open(now: dt.datetime | None = None) -> bool:
    """Whether the US extended session (pre-market through after-hours) is
    open at ``now`` -- the window the yfinance 1m fallback can answer in.

    Holiday- and early-close-aware, unlike `is_tape_open`: on an early-close
    day the window ends 17:00 ET. The calendar covers sessions through
    ``NYSE_LAST_YEAR_COVERED``."""
    et = now_et(now)
    d = et.date()
    if et.weekday() >= 5 or not nyse_calendar().is_session(d):
        return False
    close = EARLY_CLOSE_TAPE_CLOSE if is_early_close(d) else TAPE_CLOSE
    return TAPE_OPEN <= et.time() < close


def is_quiet_hours(now: dt.datetime | None = None) -> bool:
    """Return whether ``now`` falls in the overnight window the v70
    extended-hours exit check never runs in: ``config.QUIET_HOURS_START_BERLIN``
    through ``config.QUIET_HOURS_END_BERLIN`` Berlin time, plus every hour of
    Saturday and Sunday (also Berlin-local).

    This is the operator's own overnight window, not a market-hours concept
    -- deliberately Berlin-anchored (unlike ``is_regular_session``, which is
    genuinely ET because the NYSE calendar is) so it lines up with when the
    operator is actually awake to catch a stop/target breach. Since the
    window (23:00-08:00 Berlin by default) sits entirely outside 09:30-16:00
    ET on both ends, it never overlaps the regular session either way.

    The bounds are read from ``config`` rather than passed in, the same way
    ``plan_manager`` already reads ``config.INTRADAY_RTH_ONLY`` directly.
    The window always runs START -> midnight -> END, so a START earlier than
    END (e.g. 8 and 23) means "quiet all day" and switches plan monitoring
    off entirely. That is the honest reading of an inverted window, not a
    bug to special-case.
    """
    berlin = now_berlin(now)
    if berlin.weekday() >= 5:
        return True
    start = dt.time(config.QUIET_HOURS_START_BERLIN, 0)
    end = dt.time(config.QUIET_HOURS_END_BERLIN, 0)
    t = berlin.time()
    return t >= start or t < end


def session_date(now: dt.datetime | None = None) -> str:
    """Return the ET calendar date used to stamp a plan."""
    return now_et(now).date().isoformat()


def market_today(now: dt.datetime | None = None) -> dt.date:
    """Today's ET calendar date -- the clock plan `created_at`, earnings and
    macro-event dates are all in. Use it instead of `date.today()`, which
    reads the container's UTC clock and runs a day ahead of ET from 20:00 ET
    (19:00 under EST) until midnight."""
    return now_et(now).date()


#: NYSE full-day closures from 2018 through 2030.  Weekend holidays are
#: represented by their observed weekday (except Saturday New Year's Day,
#: which NYSE does not observe).  Keep this in agreement with opex's subset.
NYSE_HOLIDAYS: frozenset[dt.date] = frozenset(dt.date.fromisoformat(d) for d in (
    "2018-01-01", "2018-01-15", "2018-02-19", "2018-03-30", "2018-05-28", "2018-07-04", "2018-09-03", "2018-11-22", "2018-12-05", "2018-12-25",
    "2019-01-01", "2019-01-21", "2019-02-18", "2019-04-19", "2019-05-27", "2019-07-04", "2019-09-02", "2019-11-28", "2019-12-25",
    "2020-01-01", "2020-01-20", "2020-02-17", "2020-04-10", "2020-05-25", "2020-07-03", "2020-09-07", "2020-11-26", "2020-12-25",
    "2021-01-01", "2021-01-18", "2021-02-15", "2021-04-02", "2021-05-31", "2021-07-05", "2021-09-06", "2021-11-25", "2021-12-24",
    "2022-01-17", "2022-02-21", "2022-04-15", "2022-05-30", "2022-06-20", "2022-07-04", "2022-09-05", "2022-11-24", "2022-12-26",
    "2023-01-02", "2023-01-16", "2023-02-20", "2023-04-07", "2023-05-29", "2023-06-19", "2023-07-04", "2023-09-04", "2023-11-23", "2023-12-25",
    "2024-01-01", "2024-01-15", "2024-02-19", "2024-03-29", "2024-05-27", "2024-06-19", "2024-07-04", "2024-09-02", "2024-11-28", "2024-12-25",
    "2025-01-01", "2025-01-09", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19", "2025-07-04", "2025-09-01", "2025-11-27", "2025-12-25",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25",
    "2029-01-01", "2029-01-15", "2029-02-19", "2029-03-30", "2029-05-28", "2029-06-19", "2029-07-04", "2029-09-03", "2029-11-22", "2029-12-25",
    "2030-01-01", "2030-01-21", "2030-02-18", "2030-04-19", "2030-05-27", "2030-06-19", "2030-07-04", "2030-09-02", "2030-11-28", "2030-12-25",
))
NYSE_FIRST_DATE = dt.date(2018, 1, 1)
NYSE_LAST_YEAR_COVERED = 2030


class SessionCalendar:
    """An ordered run of trading sessions."""

    def __init__(self, sessions: Iterable[dt.date]):
        self._sessions = tuple(sorted(set(sessions)))
        if not self._sessions:
            raise ValueError("SessionCalendar needs at least one session")

    @classmethod
    def from_bar_index(cls, index) -> "SessionCalendar":
        import pandas as pd
        return cls(ts.date() for ts in pd.DatetimeIndex(index))

    def __len__(self) -> int:
        return len(self._sessions)

    @property
    def first(self) -> dt.date:
        return self._sessions[0]

    @property
    def last(self) -> dt.date:
        return self._sessions[-1]

    def sessions(self, start: dt.date, end: dt.date) -> list[dt.date]:
        return list(self._sessions[bisect.bisect_left(self._sessions, start):bisect.bisect_right(self._sessions, end)])

    def is_session(self, d: dt.date) -> bool:
        i = bisect.bisect_left(self._sessions, d)
        return i < len(self._sessions) and self._sessions[i] == d

    def position_on_or_after(self, d: dt.date) -> int | None:
        i = bisect.bisect_left(self._sessions, d)
        return i if i < len(self._sessions) else None

    def position_on_or_before(self, d: dt.date) -> int | None:
        i = bisect.bisect_right(self._sessions, d) - 1
        return i if i >= 0 else None

    def session_on_or_after(self, d: dt.date) -> dt.date | None:
        i = self.position_on_or_after(d)
        return None if i is None else self._sessions[i]

    def next_session(self, d: dt.date) -> dt.date | None:
        i = bisect.bisect_right(self._sessions, d)
        return self._sessions[i] if i < len(self._sessions) else None

    def sessions_between(self, asof: dt.date, target: dt.date) -> int | None:
        a, b = self.position_on_or_before(asof), self.position_on_or_after(target)
        return None if a is None or b is None else b - a

    def session_after(self, d: dt.date, n: int) -> dt.date | None:
        """The session ``n`` sessions after the session on or before ``d``.

        ``n = 0`` is that session itself. None when ``n`` is negative, when
        ``d`` lies outside the calendar, or when the result runs past it.
        v151: a plan's expiry day and time-exit day are bar counts from a
        session, read here as dates.
        """
        if n < 0 or d < self.first or d > self.last:
            return None
        i = self.position_on_or_before(d)
        if i is None or i + n >= len(self._sessions):
            return None
        return self._sessions[i + n]


EARLY_CLOSE = dt.time(13, 0)


def is_early_close(d: dt.date) -> bool:
    """NYSE 13:00 ET half-day, derived from the standard rules (a minimal model,
    not an exchange feed): the Friday after Thanksgiving; Dec 24 and Jul 3 when
    they are trading days. A Jul 3 / Dec 24 that is a full holiday is already
    out of NYSE_HOLIDAYS, and a Jul 3 session implies Jul 4 falls Tue-Fri."""
    if d.weekday() >= 5 or d in NYSE_HOLIDAYS:
        return False
    if (d.month, d.day) in ((12, 24), (7, 3)):
        return True
    thanksgiving = d - dt.timedelta(days=1)
    return d.weekday() == 4 and d.month == 11 and thanksgiving.weekday() == 3 \
        and 22 <= thanksgiving.day <= 28


def session_close(d: dt.date) -> dt.time:
    """Official regular-session close (ET) of session ``d``."""
    return EARLY_CLOSE if is_early_close(d) else RTH_CLOSE


def is_nyse_regular_session(now: dt.datetime | None = None) -> bool:
    """NYSE regular session at ``now``: a weekday, not in NYSE_HOLIDAYS, and
    RTH_OPEN <= t < session_close(d) in ET. Holiday- and half-day-aware,
    unlike is_regular_session (and unlike bot_core.in_session, the Berlin
    scan window). v184: the stop-monitor stamp's ``market_open``."""
    et = now_et(now)
    d = et.date()
    if et.weekday() >= 5 or d in NYSE_HOLIDAYS:
        return False
    return RTH_OPEN <= et.time() < session_close(d)


SESSION_REGULAR = "regular"
SESSION_EXTENDED = "extended"
SESSION_CLOSED = "closed"


def session_state(now: dt.datetime | None = None) -> str:
    """v201: the refresher's clock. Regular = NYSE regular session (holiday and
    half-day aware); extended = the rest of the live tape; closed otherwise."""
    if is_nyse_regular_session(now):
        return SESSION_REGULAR
    if is_tape_open(now):
        return SESSION_EXTENDED
    return SESSION_CLOSED


def last_regular_close(now: dt.datetime | None = None) -> dt.datetime:
    """v201: the UTC instant the latest NYSE session closed at or before now."""
    et = now_et(now)
    day = et.date()
    for _ in range(14):
        if day.weekday() < 5 and day not in NYSE_HOLIDAYS:
            close = dt.datetime.combine(day, session_close(day), tzinfo=US_MARKET_TZ)
            if close <= et:
                return close.astimezone(dt.timezone.utc)
        day -= dt.timedelta(days=1)
    raise ValueError(f"no NYSE session closed in the 14 days before {et.isoformat()}")


@functools.lru_cache(maxsize=1)
def nyse_calendar() -> SessionCalendar:
    """Every NYSE session covered by the frozen holiday table."""
    day, end = NYSE_FIRST_DATE, dt.date(NYSE_LAST_YEAR_COVERED, 12, 31)
    sessions = []
    while day <= end:
        if day.weekday() < 5 and day not in NYSE_HOLIDAYS:
            sessions.append(day)
        day += dt.timedelta(days=1)
    return SessionCalendar(sessions)



# --- v266: the 23/5 phase clock ---------------------------------------------
# Additive: nothing above changes meaning. session_state stays the three-state
# admin/frontend contract and is_tape_open stays 04:00-20:00 (the 2026-09-14
# gap-fill lesson); v267 moves the planning callers deliberately.

PHASE_OVERNIGHT = "overnight"
PHASE_PREMARKET = "premarket"
PHASE_REGULAR = "regular"
PHASE_AFTERHOURS = "afterhours"
PHASE_PAUSE = "pause"
PHASE_CLOSED = "closed"
PHASES: tuple[str, ...] = (PHASE_OVERNIGHT, PHASE_PREMARKET, PHASE_REGULAR,
                           PHASE_AFTERHOURS, PHASE_PAUSE, PHASE_CLOSED)
LIVE_PHASES: frozenset[str] = frozenset(
    {PHASE_OVERNIGHT, PHASE_PREMARKET, PHASE_REGULAR, PHASE_AFTERHOURS})

MIDNIGHT = dt.time(0, 0)
OVERNIGHT_OPEN = dt.time(21, 0)
DEFAULT_SESSION_MODEL = "23x5"


class SessionWindow(NamedTuple):
    """One row of the phase table, New York wall clock.

    ``start`` is inclusive and ``end`` exclusive; ``end == MIDNIGHT`` means
    the end of the calendar day. ``RTH_CLOSE`` in either bound stands for
    ``session_close(day)``, so an early close moves the regular/after-hours
    edge to 13:00. The window exists only when the day ``trade_offset`` days
    after the calendar day is a trading day and, for every phase except
    ``overnight``, the calendar day itself too. For a live phase that day is
    the trade date; ``pause`` has none.
    """

    phase: str
    start: dt.time
    end: dt.time
    trade_offset: int


_DAY_WINDOWS: tuple[SessionWindow, ...] = (
    SessionWindow(PHASE_PREMARKET, TAPE_OPEN, RTH_OPEN, 0),
    SessionWindow(PHASE_REGULAR, RTH_OPEN, RTH_CLOSE, 0),
    SessionWindow(PHASE_AFTERHOURS, RTH_CLOSE, TAPE_CLOSE, 0),
)

#: Phase tables per SESSION_MODEL, rows in clock order. "rth" is the pre-v266
#: clock: 20:00-04:00 falls through to closed.
SESSION_WINDOWS: dict[str, tuple[SessionWindow, ...]] = {
    "23x5": (
        SessionWindow(PHASE_OVERNIGHT, MIDNIGHT, TAPE_OPEN, 0),
        *_DAY_WINDOWS,
        SessionWindow(PHASE_PAUSE, TAPE_CLOSE, OVERNIGHT_OPEN, 1),
        SessionWindow(PHASE_OVERNIGHT, OVERNIGHT_OPEN, MIDNIGHT, 1),
    ),
    "rth": _DAY_WINDOWS,
}


def session_model() -> str:
    """The active phase table, read from config on every call (hot reload)."""
    model = str(getattr(config, "SESSION_MODEL", DEFAULT_SESSION_MODEL)).lower()
    return model if model in SESSION_WINDOWS else DEFAULT_SESSION_MODEL


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _bound(t: dt.time, day: dt.date) -> dt.time:
    return session_close(day) if t == RTH_CLOSE else t


def _contains(window: SessionWindow, day: dt.date, t: dt.time) -> bool:
    start, end = _bound(window.start, day), _bound(window.end, day)
    return start <= t and (end == MIDNIGHT or t < end)


def _window_open(window: SessionWindow, day: dt.date) -> bool:
    if not _is_trading_day(day + dt.timedelta(days=window.trade_offset)):
        return False
    return window.phase == PHASE_OVERNIGHT or _is_trading_day(day)


def _current_window(now: dt.datetime | None) -> tuple[SessionWindow | None, dt.date]:
    et = now_et(now)
    day, t = et.date(), et.time()
    for window in SESSION_WINDOWS[session_model()]:
        if _contains(window, day, t):
            return (window if _window_open(window, day) else None), day
    return None, day


def session_phase(now: dt.datetime | None = None) -> str:
    """v266: overnight | premarket | regular | afterhours | pause | closed."""
    window, _day = _current_window(now)
    return window.phase if window is not None else PHASE_CLOSED


def session_label(now: dt.datetime | None = None) -> str:
    """The one session word for quote stamps and labels (v267 § 5): the v266
    phase under 23x5; under rth today's "regular" / "pre-market" /
    "after-hours" / "closed", byte-identical to the two copies it replaced
    (plan_manager._session_label, rebuild.session_label)."""
    if session_model() == "23x5":
        return session_phase(now)
    if is_regular_session(now):
        return "regular"
    if not is_tape_open(now):
        return "closed"
    return "pre-market" if now_et(now).time() < RTH_OPEN else "after-hours"


def trade_date(now: dt.datetime | None = None) -> dt.date | None:
    """v266: the trade date a print at ``now`` carries; None in pause/closed.

    A night-session print after 21:00 carries the next calendar day. No
    existing caller uses this yet (v267 migrates the planning callers)."""
    window, day = _current_window(now)
    if window is None or window.phase not in LIVE_PHASES:
        return None
    return day + dt.timedelta(days=window.trade_offset)


def is_market_live(now: dt.datetime | None = None) -> bool:
    """v266: a live session (overnight, premarket, regular, afterhours)."""
    return session_phase(now) in LIVE_PHASES
