"""Audit sessions: the SPY daily bar dates, 09:30 opens, 16:00 closes or 13:00
on a session holding exactly HALF_BARS RTH 15-minute bars. The NYSE calendar in
swingbot.core.market.session starts in 2018, so it is consulted only by the
2018+ half-day cross-check."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

import pandas as pd

from swingbot.core.market import intraday_trend as _it
from swingbot.core.market import session as _session

FULL_BARS = 26
HALF_BARS = 14
HALF_DAY_CHECK_FROM = date(2018, 1, 1)
OPEN_TIME, FULL_CLOSE, HALF_CLOSE = time(9, 30), time(16, 0), time(13, 0)


@dataclass(frozen=True)
class AuditSession:
    day: date
    open: datetime
    close: datetime
    bars: int
    half: bool

    def hours(self) -> _it.SessionHours:
        return _it.SessionHours(self.day, self.open, self.close)


@dataclass(frozen=True)
class CoverageYear:
    year: int
    expected: int
    present: int
    missing: tuple[date, ...]
    short: tuple[tuple[date, int], ...]

    def to_dict(self) -> dict:
        return {"year": self.year, "expected": self.expected, "present": self.present,
                "missing": [d.isoformat() for d in self.missing],
                "short": [[d.isoformat(), n] for d, n in self.short]}


def spy_sessions(spy_daily: pd.DataFrame, start: date, end: date) -> list[date]:
    days = sorted(set(pd.DatetimeIndex(spy_daily.index).date))
    return [d for d in days if start <= d <= end]


def bar_counts(bars_rth: pd.DataFrame) -> dict[date, int]:
    days = pd.Series(pd.DatetimeIndex(bars_rth.index).date)
    return {d: int(n) for d, n in days.value_counts(sort=False).sort_index().items()}


def trim_early_close(bars_rth: pd.DataFrame) -> pd.DataFrame:
    """Drop the bars starting at or after 13:00 on early-close days. The history
    store keeps every 09:30-15:45 clock bar, and the ones after a half-day's
    close are thin extended-hours prints, not regular-session bars. The rule
    (`is_early_close`) is applied to every year: it needs the holiday set only
    for days that carry no bars at all."""
    idx = pd.DatetimeIndex(bars_rth.index)
    early = {d for d in set(idx.date) if _session.is_early_close(d)}
    if not early:
        return bars_rth
    late = idx.time >= HALF_CLOSE
    return bars_rth[~(pd.Series(idx.date).isin(early).to_numpy() & late)]


def audit_sessions(days: Sequence[date], counts: Mapping[date, int]) -> list[AuditSession]:
    out = []
    for day in days:
        n = int(counts.get(day, 0))
        if n <= 0:
            continue
        half = n == HALF_BARS
        out.append(AuditSession(day, datetime.combine(day, OPEN_TIME),
                                datetime.combine(day, HALF_CLOSE if half else FULL_CLOSE),
                                n, half))
    return out


def session_bars(bars_rth: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.DataFrame:
    by_day = {s.day: s for s in sessions}
    frame = bars_rth[list(_it.OHLCV)].astype("float64").sort_index()
    days = pd.Series(pd.DatetimeIndex(frame.index).date, index=frame.index)
    known = days.isin(list(by_day)).to_numpy()
    frame, days = frame[known], days[known]
    opens = pd.DatetimeIndex(days.map(lambda d: by_day[d].open))
    closes = pd.DatetimeIndex(days.map(lambda d: by_day[d].close))
    keep = (frame.index >= opens) & (frame.index + _it.INTERVAL <= closes)
    out = frame[keep].copy()
    out["session"] = pd.Series(out.index.date, index=out.index, dtype=object)
    out["bar_no"] = out.groupby("session").cumcount().astype("int64")
    return out


def coverage(expected_days: Sequence[date], counts: Mapping[date, int], *,
             expected_bars: tuple[int, ...] = (1,)) -> list[CoverageYear]:
    years: dict[int, list[date]] = {}
    for day in sorted(set(expected_days)):
        years.setdefault(day.year, []).append(day)
    return [_coverage_year(year, days, counts, expected_bars)
            for year, days in years.items()]


def _coverage_year(year, days, counts, expected_bars) -> CoverageYear:
    missing = tuple(d for d in days if int(counts.get(d, 0)) <= 0)
    short = tuple((d, int(counts[d])) for d in days
                  if int(counts.get(d, 0)) > 0 and int(counts[d]) not in expected_bars)
    return CoverageYear(year, len(days), len(days) - len(missing), missing, short)


def coverage_stops(rows: Sequence[CoverageYear], *, max_missing: int = 2) -> list[str]:
    return [f"{r.year}: {len(r.missing)} sessions missing (max {max_missing})"
            for r in rows if len(r.missing) > max_missing]


def half_day_mismatches(sessions: Sequence[AuditSession]) -> list[str]:
    out = []
    for s in sessions:
        if s.day < HALF_DAY_CHECK_FROM:
            continue
        expected = _session.is_early_close(s.day)
        if s.half != expected:
            out.append(f"{s.day.isoformat()}: {s.bars} RTH bars reads "
                       f"half={s.half}, is_early_close={expected}")
    return out
