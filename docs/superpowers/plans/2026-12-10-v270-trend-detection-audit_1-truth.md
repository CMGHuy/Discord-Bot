# v270 part 1: package skeleton, sessions and the hindsight truths

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

This part builds the measurement package `swingbot/core/backtesting/trend_audit/`
(`ta` below): its window constants and seeds, the shared state vocabulary and
2-bar/2-session confirmation, the SPY-daily session list with coverage and the
2018+ half-day cross-check, and both hindsight truths (the re-armed drawdown
episodes plus the 10% swing labels on the general side; the seeded 0.4%
session zigzag on the intraday side). Nothing here reads production data, the
database or any detector: the truth modules are pure functions over a frame
that later scripts load. All tests live in `tests/trend_audit/`.

Shared test idiom: every test file imports the package as
`from swingbot.core.backtesting import trend_audit as ta` and its modules as
`from swingbot.core.backtesting.trend_audit import <module>`.

# Phase 1: Package and sessions

### Task V270-1: Package skeleton, constants, state vocabulary and confirmation; test dir joins a suite

**Model:** sonnet — small pure helpers with a parity oracle already in the code

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/__init__.py`
- Create: `swingbot/core/backtesting/trend_audit/states.py`
- Create: `tests/trend_audit/__init__.py` (empty)
- Create: `tests/trend_audit/test_states.py`
- Modify: `tests/suites.toml` (`[suites.backtesting-l-z]`, lines 68-70)

**Interfaces:**
- Consumes: `swingbot.core.market.intraday_trend` (`UP`, `DOWN`, `NEUTRAL`,
  `UNKNOWN`, `CONFIRM_BARS`, `_changes` in the test only);
  `swingbot.core.backtesting.instrument.stats.WEEK_BOOTSTRAP_SEED`.
- Produces: `ta.END = date(2023, 12, 31)`, `ta.GENERAL_START = date(1993, 12, 13)`,
  `ta.INTRADAY_START = date(2016, 1, 4)`, `ta.SEED = 42`, `ta.RESAMPLES = 10_000`;
  `states.UP/DOWN/NEUTRAL/UNKNOWN` (the strings `"UP"`, `"DOWN"`, `"NEUTRAL"`,
  `"UNKNOWN"`); `states.CONFIRM = 2`;
  `states.confirm(raw: Sequence[str], *, bars: int = CONFIRM, start: str = UNKNOWN, unknown_resets: bool = True) -> list[str]`
  (element i = the confirmed state after `raw[i]`);
  `states.confirm_by_session(raw: pd.Series, session: pd.Series, *, bars: int = CONFIRM) -> pd.Series`
  (restarts NEUTRAL at each session's first bar, v259 rule 7);
  `states.state_before(after: pd.Series, session: pd.Series, *, first: str = NEUTRAL) -> pd.Series`
  (state at bar t = `after[t-1]` inside the session; a session's first bar = `first`).

**Confirmation rule (fixed, matches `intraday_trend._changes`):** a run counter
tracks how many consecutive raw values equal the current raw value. When the run
reaches `bars` and the raw value differs from the confirmed state, the confirmed
state becomes that raw value. With `unknown_resets=True` an `UNKNOWN` raw value
sets the confirmed state to `UNKNOWN` at once (warm-up or a gap needs no
confirmation to stop a call); the next known state then needs `bars`
consecutive bars of its own. With `unknown_resets=False`, `UNKNOWN` is a state
like any other and needs `bars` bars too.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_states.py`

```python
from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def test_window_constants_and_seeds():
    assert ta.END == date(2023, 12, 31)
    assert ta.GENERAL_START == date(1993, 12, 13)
    assert ta.INTRADAY_START == date(2016, 1, 4)
    assert ta.SEED == 42 == stats.WEEK_BOOTSTRAP_SEED
    assert ta.RESAMPLES == 10_000


def test_state_vocabulary_is_imported_from_v259():
    assert (U, D, N, X) == ("UP", "DOWN", "NEUTRAL", "UNKNOWN")
    assert (U, D, N, X) == (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN)
    assert states.CONFIRM == 2 == it.CONFIRM_BARS


def test_confirm_needs_two_consecutive_bars():
    assert states.confirm([U, U, D, U, D, D], start=N) == [N, U, U, U, U, D]


def test_confirm_start_state_holds_until_a_run_completes():
    assert states.confirm([U, D, U]) == [X, X, X]
    assert states.confirm([]) == []


def test_unknown_resets_at_once_and_the_next_state_needs_a_full_run():
    assert states.confirm([U, U, X, U, U]) == [X, U, X, X, U]


def test_unknown_without_reset_needs_a_run_like_any_state():
    got = states.confirm([U, U, X, U, X, X], start=N, unknown_resets=False)
    assert got == [N, U, U, U, U, X]


def test_confirm_bars_parameter():
    assert states.confirm([D, D, D], start=N, bars=3) == [N, N, D]


@pytest.mark.parametrize("raws", [
    [N, N, U, U, U, D, N, N, D, D],
    [U, D, U, D, U, U, N],
    [D, D, D, D],
    [N],
])
def test_confirm_change_points_equal_intraday_trend_changes(raws):
    got = states.confirm(raws, start=N, unknown_resets=False)
    changes, prev = [], N
    for i, state in enumerate(got):
        if state != prev:
            changes.append((i, prev, state))
        prev = state
    assert changes == it._changes(raws)


def _frame():
    idx = pd.date_range("2020-01-02 09:30", periods=4, freq="15min").append(
        pd.date_range("2020-01-03 09:30", periods=3, freq="15min"))
    session = pd.Series([date(2020, 1, 2)] * 4 + [date(2020, 1, 3)] * 3, index=idx)
    raw = pd.Series([U, U, U, D, U, D, D], index=idx)
    return raw, session


def test_confirm_by_session_restarts_neutral_each_session():
    raw, session = _frame()
    got = states.confirm_by_session(raw, session)
    assert list(got) == [N, U, U, U, N, N, D]
    assert got.index.equals(raw.index)


def test_state_before_shifts_inside_the_session_only():
    raw, session = _frame()
    after = states.confirm_by_session(raw, session)
    got = states.state_before(after, session)
    assert list(got) == [N, N, U, U, N, N, N]
    assert list(states.state_before(after, session, first=X)) == [X, N, U, U, X, N, N]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_states.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'swingbot.core.backtesting.trend_audit'`.

- [ ] **Step 3: Create `swingbot/core/backtesting/trend_audit/__init__.py`**

```python
"""v270 trend detection audit: hindsight truths, detector adapters and the
staged scoring of the general (SPY daily) and intraday (SPY 15-minute) trend
detectors.

Research tooling only -- no live module imports this package. Every stage reads
no bar dated after END (2023-12-31): 2024-2025 is VALIDATION and 2026 the
holdout. See docs/superpowers/specs/2026-12-10-v270-trend-detection-audit-design.md.
"""
from datetime import date

from swingbot.core.backtesting.instrument import stats as _stats

END = date(2023, 12, 31)
GENERAL_START = date(1993, 12, 13)
INTRADAY_START = date(2016, 1, 4)
SEED = _stats.WEEK_BOOTSTRAP_SEED
RESAMPLES = 10_000
```

- [ ] **Step 4: Create `swingbot/core/backtesting/trend_audit/states.py`**

```python
"""State vocabulary and the 2-bar / 2-session confirmation shared by every
detector adapter. The strings and CONFIRM come from v259's intraday_trend so
the audit can never drift from the live vocabulary."""
from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from swingbot.core.market import intraday_trend as _it

UP, DOWN, NEUTRAL, UNKNOWN = _it.UP, _it.DOWN, _it.NEUTRAL, _it.UNKNOWN
CONFIRM = _it.CONFIRM_BARS


def confirm(raw: Sequence[str], *, bars: int = CONFIRM, start: str = UNKNOWN,
            unknown_resets: bool = True) -> list[str]:
    """Confirmed state after each raw value (see the module rule above)."""
    confirmed, run_state, run, out = start, None, 0, []
    for value in raw:
        run = run + 1 if value == run_state else 1
        run_state = value
        if value == UNKNOWN and unknown_resets:
            confirmed = UNKNOWN
        elif run >= bars and value != confirmed:
            confirmed = value
        out.append(confirmed)
    return out


def _by_session(series: pd.Series, session: pd.Series, fn) -> pd.Series:
    parts = [fn(group) for _, group in series.groupby(session.to_numpy(), sort=False)]
    if not parts:
        return pd.Series([], index=series.index, dtype=object)
    return pd.concat(parts).reindex(series.index).astype(object)


def confirm_by_session(raw: pd.Series, session: pd.Series, *,
                       bars: int = CONFIRM) -> pd.Series:
    """`confirm` restarted at NEUTRAL at each session's first bar."""
    return _by_session(raw, session, lambda g: pd.Series(
        confirm(list(g), bars=bars, start=NEUTRAL, unknown_resets=False),
        index=g.index, dtype=object))


def state_before(after: pd.Series, session: pd.Series, *,
                 first: str = NEUTRAL) -> pd.Series:
    """The state known at bar t's start: the confirmed state after bar t-1 of
    the same session; a session's first bar reads `first`."""
    return _by_session(after, session, lambda g: g.shift(1, fill_value=first))
```

`confirm_by_session` passes `unknown_resets=False` because v259 rule 7 has no
UNKNOWN raw value inside a session; adapters that need the reset call `confirm`
per session themselves. `series.groupby(session.to_numpy(), sort=False)` keeps
each bar on its own session even when two sessions are not contiguous.

- [ ] **Step 5: Add the test directory to the `backtesting-l-z` suite** in `tests/suites.toml`

```toml
[suites.backtesting-l-z]
description = "backtesting top-level files test_l* .. test_z*, minus test_s* (validate_component, v131/v139 witnesses); v270 trend audit (tests/trend_audit/)"
paths = ["tests/backtesting/test_[l-r]*.py", "tests/backtesting/test_[t-z]*.py", "tests/trend_audit/"]
```

(`market-signals` holds 1042 of the 1200 cap; the index's Handoff records the choice.)

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_states.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/testrun.py file tests/dev/test_suites.py`
Expected: PASS (the new directory belongs to exactly one suite).
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/__init__.py swingbot/core/backtesting/trend_audit/states.py tests/trend_audit/__init__.py tests/trend_audit/test_states.py tests/suites.toml
git commit -m "feat(v270): trend audit package skeleton, states and confirmation"
```

### Task V270-2: Sessions from SPY daily bars, audit session hours, coverage and the 2018+ half-day check

**Model:** opus — session boundaries decide every intraday label and the pre-2018 half-day rule is unverified data handling

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/sessions.py`
- Create: `tests/trend_audit/test_sessions.py`

**Interfaces:**
- Consumes: `swingbot.core.market.intraday_trend` (`SessionHours`, `INTERVAL`,
  `OHLCV`); `swingbot.core.market.session.is_early_close` (only for days
  ≥ 2018-01-01); the test pins `scripts/data/check_history_store.py`
  `RTH_15MIN_FULL`/`RTH_15MIN_HALF`.
- Produces: `sessions.FULL_BARS = 26`, `sessions.HALF_BARS = 14`,
  `sessions.HALF_DAY_CHECK_FROM = date(2018, 1, 1)`;
  `@dataclass(frozen=True) AuditSession(day: date, open: datetime, close: datetime, bars: int, half: bool)`
  with `hours() -> intraday_trend.SessionHours`;
  `spy_sessions(spy_daily: pd.DataFrame, start: date, end: date) -> list[date]`;
  `bar_counts(bars_rth: pd.DataFrame) -> dict[date, int]`;
  `audit_sessions(days: Sequence[date], counts: Mapping[date, int]) -> list[AuditSession]`
  (days with 0 bars omitted);
  `session_bars(bars_rth: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.DataFrame`
  (OHLCV floats + `session` (date, object) + `bar_no` (int64, 0-based); keeps
  bars with `open <= t` and `t + 15min <= close`; sorted naive New York index);
  `@dataclass(frozen=True) CoverageYear(year: int, expected: int, present: int, missing: tuple[date, ...], short: tuple[tuple[date, int], ...])`
  with `to_dict() -> dict` (`{"year", "expected", "present", "missing": [iso], "short": [[iso, n]]}`);
  `coverage(expected_days: Sequence[date], counts: Mapping[date, int], *, expected_bars: tuple[int, ...] = (1,)) -> list[CoverageYear]`;
  `coverage_stops(rows: Sequence[CoverageYear], *, max_missing: int = 2) -> list[str]`;
  `half_day_mismatches(sessions: Sequence[AuditSession]) -> list[str]`.

**Rules (spec, Corrections from the code brief):** the session list is the
dates of SPY's daily bars, never the NYSE calendar (`session.NYSE_HOLIDAYS`
starts in 2018). A session is a half day when its RTH 15-minute count is
exactly `HALF_BARS`; it then closes 13:00, otherwise 16:00; it always opens
09:30. `session_hours` is never called. `half_day_mismatches` checks the count
rule against `session.is_early_close` for days ≥ 2018-01-01 only, so a store
that kept bars after 13:00 on a half day (Review Focus 2) shows up as a
mismatch and Stage 0 (V270-17) stops. `coverage` lists, per calendar year of
`expected_days`, the expected days absent from `counts` (or with 0 bars) as
`missing`, and the present days whose count is not in `expected_bars` as
`short`. The general side calls it with the default `(1,)` (one daily bar),
the intraday side with `(FULL_BARS, HALF_BARS)`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_sessions.py`

```python
from datetime import date, datetime

import pandas as pd
import pytest

from scripts.data import check_history_store as chs
from swingbot.core.backtesting.trend_audit import sessions
from swingbot.core.market import intraday_trend as it

D1, D2, D3 = date(2016, 1, 4), date(2016, 1, 5), date(2016, 1, 6)


def _bars(day: date, n: int, first: str = "09:30") -> pd.DataFrame:
    idx = pd.date_range(f"{day.isoformat()} {first}", periods=n, freq="15min")
    closes = [100.0 + i for i in range(n)]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes,
                         "Close": closes, "Volume": [1000.0] * n}, index=idx)


def test_bar_constants_match_the_history_store_check():
    assert sessions.FULL_BARS == 26 == chs.RTH_15MIN_FULL
    assert sessions.HALF_BARS == 14 == chs.RTH_15MIN_HALF
    assert sessions.HALF_DAY_CHECK_FROM == date(2018, 1, 1)


def test_spy_sessions_are_the_daily_bar_dates_inside_the_window():
    idx = pd.bdate_range("2015-12-30", "2016-01-08", name="Date")
    daily = pd.DataFrame({"Close": range(len(idx))}, index=idx)
    got = sessions.spy_sessions(daily, D1, date(2016, 1, 7))
    assert got == [D1, D2, D3, date(2016, 1, 7)]


def test_bar_counts_per_session_day():
    bars = pd.concat([_bars(D1, 26), _bars(D2, 14)])
    assert sessions.bar_counts(bars) == {D1: 26, D2: 14}


def test_audit_sessions_mark_half_days_and_drop_empty_days():
    got = sessions.audit_sessions([D1, D2, D3], {D1: 26, D2: 14})
    assert [s.day for s in got] == [D1, D2]
    full, half = got
    assert (full.open, full.close, full.bars, full.half) == (
        datetime(2016, 1, 4, 9, 30), datetime(2016, 1, 4, 16, 0), 26, False)
    assert (half.close, half.bars, half.half) == (datetime(2016, 1, 5, 13, 0), 14, True)
    assert half.hours() == it.SessionHours(D2, datetime(2016, 1, 5, 9, 30),
                                           datetime(2016, 1, 5, 13, 0))


def test_session_bars_trim_to_the_session_close_and_number_bars():
    half = sessions.AuditSession(D2, datetime(2016, 1, 5, 9, 30),
                                 datetime(2016, 1, 5, 13, 0), 14, True)
    full = sessions.AuditSession(D1, datetime(2016, 1, 4, 9, 30),
                                 datetime(2016, 1, 4, 16, 0), 26, False)
    raw = pd.concat([_bars(D2, 16), _bars(D3, 26), _bars(D1, 26)])
    got = sessions.session_bars(raw, [full, half])
    assert list(got.columns) == [*it.OHLCV, "session", "bar_no"]
    assert got.index.is_monotonic_increasing
    day2 = got[got["session"] == D2]
    assert len(day2) == 14 and day2.index[-1] == pd.Timestamp("2016-01-05 12:45")
    assert list(day2["bar_no"]) == list(range(14))
    assert D3 not in set(got["session"])
    assert len(got[got["session"] == D1]) == 26


def test_session_bars_keep_a_mid_session_gap_without_renumbering_across_days():
    full = sessions.AuditSession(D1, datetime(2016, 1, 4, 9, 30),
                                 datetime(2016, 1, 4, 16, 0), 25, False)
    raw = _bars(D1, 26).drop(pd.Timestamp("2016-01-04 11:00"))
    got = sessions.session_bars(raw, [full])
    assert len(got) == 25 and got["bar_no"].iloc[-1] == 24


def test_coverage_lists_missing_and_short_sessions_per_year():
    expected = [D1, D2, D3, date(2017, 1, 3), date(2017, 1, 4)]
    counts = {D1: 26, D2: 20, date(2017, 1, 3): 14, date(2017, 1, 4): 26}
    rows = sessions.coverage(expected, counts,
                             expected_bars=(sessions.FULL_BARS, sessions.HALF_BARS))
    assert [r.year for r in rows] == [2016, 2017]
    y16, y17 = rows
    assert (y16.expected, y16.present, y16.missing, y16.short) == (3, 2, (D3,), ((D2, 20),))
    assert (y17.expected, y17.present, y17.missing, y17.short) == (2, 2, (), ())
    assert y16.to_dict() == {"year": 2016, "expected": 3, "present": 2,
                             "missing": ["2016-01-06"], "short": [["2016-01-05", 20]]}


def test_coverage_daily_default_expects_one_bar():
    rows = sessions.coverage([D1, D2], {D1: 1})
    assert rows[0].missing == (D2,) and rows[0].short == ()


def test_coverage_stops_only_past_the_missing_limit():
    two = sessions.CoverageYear(2016, 252, 250, (D1, D2), ())
    three = sessions.CoverageYear(2017, 251, 248, (date(2017, 1, 3),) * 3, ())
    assert sessions.coverage_stops([two]) == []
    assert sessions.coverage_stops([two, three]) == ["2017: 3 sessions missing (max 2)"]
    assert sessions.coverage_stops([two], max_missing=1) == ["2016: 2 sessions missing (max 1)"]


def _session(day: date, bars: int) -> sessions.AuditSession:
    return sessions.audit_sessions([day], {day: bars})[0]


def test_half_day_mismatches_check_2018_and_later_against_is_early_close():
    black_friday = date(2018, 11, 23)
    monday = date(2018, 11, 26)
    good = [_session(black_friday, 14), _session(monday, 26)]
    assert sessions.half_day_mismatches(good) == []
    bad = [_session(black_friday, 26), _session(monday, 14)]
    assert sessions.half_day_mismatches(bad) == [
        "2018-11-23: 26 RTH bars reads half=False, is_early_close=True",
        "2018-11-26: 14 RTH bars reads half=True, is_early_close=False",
    ]


def test_half_day_check_never_calls_the_calendar_before_2018(monkeypatch):
    def guarded(day):
        assert day >= date(2018, 1, 1), day
        return False
    monkeypatch.setattr(sessions._session, "is_early_close", guarded)
    assert sessions.half_day_mismatches([_session(date(2017, 11, 24), 26)]) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_sessions.py`
Expected: FAIL with `ImportError: cannot import name 'sessions'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/sessions.py`**

```python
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
```

`spy_sessions` reads only the index, so the caller cuts the daily frame to
`ta.END` first; `bar_counts` is fed bars already cut to `ta.END` by the script
(V270-17). `session_bars` keeps a mid-session gap as a gap (the next bar takes
the next `bar_no`); D0 reads it as stale exactly as `classify` would (V270-7).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_sessions.py`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/sessions.py tests/trend_audit/test_sessions.py
git commit -m "feat(v270): audit sessions from SPY daily bars, coverage and half-day check"
```

# Phase 2: General truth

### Task V270-3: Causal running peak (re-arm / ATH) and drawdown truth episodes

**Model:** opus — the truth every general metric is scored against, with re-arm and threshold-boundary subtleties

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/peaks.py`
- Create: `swingbot/core/backtesting/trend_audit/general_truth.py`
- Create: `tests/trend_audit/test_general_truth.py`

**Interfaces:**
- Consumes: nothing from earlier tasks beyond the package (V270-1).
- Produces: `peaks.TRIGGER = 0.10`, `peaks.REARM = 0.20`, `peaks.EPS = 1e-12`;
  `peaks.running_peak(closes: pd.Series, *, rearm: float | None = REARM, trigger: float = TRIGGER) -> pd.Series`
  (float64, same index; value at t uses closes ≤ t only; `rearm=None` = running
  all-time high); `general_truth.BEAR_DEPTH = 0.20`,
  `general_truth.CORRECTION_DEPTH = 0.10`, `general_truth.ANCHORS = ("rearm", "ath")`;
  `@dataclass(frozen=True) TruthEpisode(kind: str, peak: date, trough: date, end: date | None, peak_close: float, trough_close: float, depth: float, sessions: int)`
  (`kind` is `"bear"` or `"correction"`; `end` is the session the peak is
  replaced, None = still open at the series end; `sessions` = trough position −
  peak position) with `to_dict() -> dict` (dates ISO, `end` None stays None);
  `drawdown_episodes(closes: pd.Series, *, anchor: str = "rearm") -> list[TruthEpisode]`;
  `scored_episodes(episodes: Sequence[TruthEpisode], start: date, end: date) -> list[TruthEpisode]`
  (complete: `end` not None, `peak >= start`, `trough <= end`). G2 (V270-6)
  calls `running_peak` on bars ≤ s; it is causal, so sharing it leaks nothing.

**Running peak rule (spec, Truth; panel re-arm):** the peak is the highest close
so far. A close at or above the peak sets a new peak and ends any episode. An
episode opens once the close is ≥ `trigger` (10%) below the peak. Inside an
episode the trough is the lowest close since the peak; a close ≥ `rearm` (20%)
above that trough re-arms: that close becomes the new peak even below the old
high, and later higher closes raise it. With `rearm=None` there is no re-arm
(the all-time-high table, descriptive only). Thresholds are inclusive, compared
with `EPS` slack so that a fall from 100 to 80 is a bear despite
`1 - 80/100 == 0.19999999999999996`.

**Episodes:** the series splits into peak segments. A new segment starts at
position 0, at every close ≥ the previous running peak, and wherever the running
peak changes value (a re-arm). A segment's peak is its first close, its trough
the first lowest close inside it, `end` the first session of the next segment
(None for the last segment). A segment whose depth `1 - trough/peak` is
≥ `BEAR_DEPTH` is a bear, ≥ `CORRECTION_DEPTH` a correction, else no episode.
`scored_episodes` drops open episodes and episodes peaking before the window
(Review Focus 3); they are still listed by the caller.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_general_truth.py`

```python
from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_truth as gt
from swingbot.core.backtesting.trend_audit import peaks

PATH = [100, 110, 120, 107, 95, 105, 115, 110, 103, 118, 130]


def _closes(values, start="2000-01-03") -> pd.Series:
    idx = pd.bdate_range(start, periods=len(values), name="Date")
    return pd.Series([float(v) for v in values], index=idx, name="Close")


def test_constants():
    assert (peaks.TRIGGER, peaks.REARM, peaks.EPS) == (0.10, 0.20, 1e-12)
    assert (gt.BEAR_DEPTH, gt.CORRECTION_DEPTH) == (0.20, 0.10)
    assert gt.ANCHORS == ("rearm", "ath")


def test_running_peak_rearms_after_a_20pct_rally_from_the_trough():
    got = peaks.running_peak(_closes(PATH))
    assert list(got) == [100, 110, 120, 120, 120, 120, 115, 115, 115, 118, 130]


def test_running_peak_ath_never_rearms():
    got = peaks.running_peak(_closes(PATH), rearm=None)
    assert list(got) == [100, 110, 120, 120, 120, 120, 120, 120, 120, 120, 130]


def test_a_19pct_rally_does_not_rearm_and_20pct_does():
    got = peaks.running_peak(_closes([100, 70, 83, 84.1, 80]))
    assert list(got) == [100, 100, 100, 84.1, 84.1]


def test_running_peak_is_causal():
    closes = _closes(PATH)
    full = peaks.running_peak(closes)
    for cut in range(1, len(PATH)):
        part = peaks.running_peak(closes.iloc[:cut])
        assert list(part) == list(full.iloc[:cut])


def test_running_peak_rejects_nan():
    with pytest.raises(ValueError):
        peaks.running_peak(_closes([100, float("nan"), 90]))


def test_rearm_episodes_split_a_bear_and_a_later_correction():
    bear, corr = gt.drawdown_episodes(_closes(PATH))
    assert (bear.kind, bear.peak, bear.trough, bear.end) == (
        "bear", date(2000, 1, 5), date(2000, 1, 7), date(2000, 1, 11))
    assert (bear.peak_close, bear.trough_close, bear.sessions) == (120.0, 95.0, 2)
    assert bear.depth == pytest.approx(1 - 95 / 120)
    assert (corr.kind, corr.peak, corr.trough, corr.end) == (
        "correction", date(2000, 1, 11), date(2000, 1, 13), date(2000, 1, 14))
    assert (corr.peak_close, corr.trough_close, corr.sessions) == (115.0, 103.0, 2)


def test_ath_episodes_merge_into_one_bear():
    (only,) = gt.drawdown_episodes(_closes(PATH), anchor="ath")
    assert (only.kind, only.peak, only.trough, only.end) == (
        "bear", date(2000, 1, 5), date(2000, 1, 7), date(2000, 1, 17))


def test_unknown_anchor_is_rejected():
    with pytest.raises(ValueError):
        gt.drawdown_episodes(_closes(PATH), anchor="max")


@pytest.mark.parametrize("trough,kind", [(80, "bear"), (90, "correction"), (91, None)])
def test_depth_thresholds_are_inclusive(trough, kind):
    got = gt.drawdown_episodes(_closes([100, trough, 101]))
    assert [e.kind for e in got] == ([kind] if kind else [])


def test_an_equal_high_ends_the_episode():
    (ep,) = gt.drawdown_episodes(_closes([100, 85, 100, 95]))
    assert (ep.kind, ep.end) == ("correction", date(2000, 1, 5))


def test_open_episode_has_no_end_and_is_not_scored():
    eps = gt.drawdown_episodes(_closes([100, 120, 90, 95]))
    assert [(e.kind, e.end) for e in eps] == [("bear", None)]
    assert gt.scored_episodes(eps, date(1990, 1, 1), date(2030, 1, 1)) == []
    assert eps[0].to_dict() == {
        "kind": "bear", "peak": "2000-01-04", "trough": "2000-01-05", "end": None,
        "peak_close": 120.0, "trough_close": 90.0, "depth": pytest.approx(0.25),
        "sessions": 1}


def test_scored_episodes_drop_peaks_before_start_and_troughs_after_end():
    bear, corr = gt.drawdown_episodes(_closes(PATH))
    assert gt.scored_episodes([bear, corr], date(2000, 1, 1), date(2000, 12, 31)) == [bear, corr]
    assert gt.scored_episodes([bear, corr], date(2000, 1, 6), date(2000, 12, 31)) == [corr]
    assert gt.scored_episodes([bear, corr], date(2000, 1, 1), date(2000, 1, 12)) == [bear]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_truth.py`
Expected: FAIL with `ImportError: cannot import name 'general_truth'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/peaks.py`**

```python
"""The causal running peak shared by the drawdown truth and G2. The value at
t reads closes <= t only, so a detector may call it on bars <= s."""
from __future__ import annotations

import numpy as np
import pandas as pd

TRIGGER = 0.10
REARM = 0.20
EPS = 1e-12


def _step(v: float, peak, trough, in_episode: bool, rearm: float, trigger: float):
    if peak is None or v >= peak:
        return v, v, False
    trough = min(trough, v)
    if in_episode and v / trough - 1.0 >= rearm - EPS:
        return v, v, False
    return peak, trough, in_episode or (1.0 - trough / peak >= trigger - EPS)


def running_peak(closes: pd.Series, *, rearm: float | None = REARM,
                 trigger: float = TRIGGER) -> pd.Series:
    values = closes.to_numpy(dtype="float64")
    if np.isnan(values).any():
        raise ValueError("running_peak: NaN close in the series")
    if rearm is None:
        return pd.Series(np.maximum.accumulate(values) if len(values) else values,
                         index=closes.index, dtype="float64")
    out = np.empty_like(values)
    peak, trough, in_episode = None, None, False
    for i, v in enumerate(values):
        peak, trough, in_episode = _step(float(v), peak, trough, in_episode, rearm, trigger)
        out[i] = peak
    return pd.Series(out, index=closes.index, dtype="float64")
```

- [ ] **Step 4: Implement `swingbot/core/backtesting/trend_audit/general_truth.py`**

```python
"""Hindsight drawdown truth on SPY closes: bear (>= 20%) and correction
(>= 10%, < 20%) episodes from a running peak that re-arms after a 20% rally
(primary) or from the all-time high (descriptive sensitivity table)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import peaks

BEAR_DEPTH = 0.20
CORRECTION_DEPTH = 0.10
ANCHORS = ("rearm", "ath")


@dataclass(frozen=True)
class TruthEpisode:
    kind: str
    peak: date
    trough: date
    end: date | None
    peak_close: float
    trough_close: float
    depth: float
    sessions: int

    def to_dict(self) -> dict:
        return {"kind": self.kind, "peak": self.peak.isoformat(),
                "trough": self.trough.isoformat(),
                "end": self.end.isoformat() if self.end else None,
                "peak_close": self.peak_close, "trough_close": self.trough_close,
                "depth": self.depth, "sessions": self.sessions}


def _kind(depth: float) -> str | None:
    if depth >= BEAR_DEPTH - peaks.EPS:
        return "bear"
    if depth >= CORRECTION_DEPTH - peaks.EPS:
        return "correction"
    return None


def _segment_starts(values: np.ndarray, peak: np.ndarray) -> list[int]:
    return [0] + [i for i in range(1, len(values))
                  if values[i] >= peak[i - 1] or peak[i] != peak[i - 1]]


def drawdown_episodes(closes: pd.Series, *, anchor: str = "rearm") -> list[TruthEpisode]:
    if anchor not in ANCHORS:
        raise ValueError(f"anchor must be one of {ANCHORS}, got {anchor!r}")
    if closes.empty:
        return []
    values = closes.to_numpy(dtype="float64")
    peak = peaks.running_peak(closes, rearm=peaks.REARM if anchor == "rearm" else None)
    days = list(pd.DatetimeIndex(closes.index).date)
    starts = _segment_starts(values, peak.to_numpy())
    out = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(values)
        t = s + int(np.argmin(values[s:e]))
        depth = 1.0 - values[t] / values[s]
        kind = _kind(depth)
        if kind:
            out.append(TruthEpisode(kind, days[s], days[t], days[e] if e < len(values) else None,
                                    float(values[s]), float(values[t]), float(depth), t - s))
    return out


def scored_episodes(episodes: Sequence[TruthEpisode], start: date, end: date) -> list[TruthEpisode]:
    return [e for e in episodes if e.end is not None and e.peak >= start and e.trough <= end]
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_truth.py`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/peaks.py swingbot/core/backtesting/trend_audit/general_truth.py tests/trend_audit/test_general_truth.py
git commit -m "feat(v270): causal running peak and drawdown truth episodes"
```

### Task V270-4: Zigzag legs and labels; general 10% swings with length groups

**Model:** sonnet — a textbook zigzag with every rule pinned below and hand-checked fixtures

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/zigzag.py`
- Create: `tests/trend_audit/test_zigzag.py`

**Interfaces:**
- Consumes: `states.UP/DOWN/NEUTRAL` (V270-1). It does not import `peaks`, so
  it runs beside V270-3; its own `EPS` carries the same value.
- Produces: `zigzag.EPS = 1e-12`; `@dataclass(frozen=True) zigzag.Leg(start: int, end: int, direction: str)`
  (covers positions `(start, end]`; `direction` UP or DOWN, NEUTRAL only for a
  series that never moved `pct` and ends exactly where it started);
  `zigzag_legs(values: Sequence[float], pct: float) -> list[Leg]` (fewer than 2
  values → `[]`); `leg_positions(legs: Sequence[Leg], n: int) -> list[int]`
  (index into `legs` per position; position 0 takes leg 0; consumed by V270-5);
  `leg_labels(legs: Sequence[Leg], n: int) -> list[str]` (position 0 takes the
  first leg's direction; no legs → `[NEUTRAL] * n`);
  `GENERAL_PCT = 0.10`; `LENGTH_GROUPS = ("<20", "20-60", ">60")`;
  `length_group(n: int) -> str`;
  `general_swings(closes: pd.Series, pct: float = GENERAL_PCT) -> pd.DataFrame`
  (index = `closes.index`; columns `truth` (str), `swing_len` (int64, the
  session count `end - start` of the position's leg), `length_group` (str)).

**Zigzag rule (spec, Truth: "a swing reverses when price moves pct against it
from its extreme"):** the first leg starts at position 0 and takes its direction
the first time a value is ≥ `pct` above or below `values[0]`; that value is the
leg's extreme. In an UP leg a higher value moves the extreme (a tie keeps the
earlier one); a value ≥ `pct` below the extreme closes the leg at the extreme
and starts a DOWN leg there, whose extreme is the current value. DOWN mirrors
it. The last leg runs from the last pivot to the last position with the
in-progress direction (its move from the last confirmed extreme). A series
that never moves `pct` from its first value is one leg whose direction is the
sign of last − first (NEUTRAL on a tie). Thresholds are inclusive, tested as
`x / ref - 1 >= pct - EPS` (up) and `1 - x / ref >= pct - EPS` (down).

Swing lengths (spec, "under 20, 20–60, and over 60 sessions"): `< 20` →
`"<20"`, `20..60` → `"20-60"`, `> 60` → `">60"`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_zigzag.py`

```python
import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import states, zigzag
from swingbot.core.backtesting.trend_audit.zigzag import Leg

U, D, N = states.UP, states.DOWN, states.NEUTRAL
PATH = [100, 105, 111, 104, 99, 100, 112, 110]


def test_constants():
    assert zigzag.EPS == 1e-12
    assert zigzag.GENERAL_PCT == 0.10
    assert zigzag.LENGTH_GROUPS == ("<20", "20-60", ">60")


def test_legs_reverse_at_10pct_from_the_extreme():
    assert zigzag.zigzag_legs(PATH, 0.10) == [Leg(0, 2, U), Leg(2, 4, D), Leg(4, 7, U)]


def test_labels_cover_every_position_and_position_zero_takes_the_first_leg():
    legs = zigzag.zigzag_legs(PATH, 0.10)
    assert zigzag.leg_labels(legs, len(PATH)) == [U, U, U, D, D, U, U, U]
    assert zigzag.leg_positions(legs, len(PATH)) == [0, 0, 0, 1, 1, 2, 2, 2]


def test_the_reversal_threshold_is_inclusive():
    assert zigzag.zigzag_legs([100, 90, 95], 0.10) == [Leg(0, 2, D)]


def test_a_tie_keeps_the_earlier_extreme():
    assert zigzag.zigzag_legs([100, 111, 111, 99], 0.10) == [Leg(0, 1, U), Leg(1, 3, D)]


def test_a_series_that_never_moves_pct_is_one_leg_by_sign():
    assert zigzag.zigzag_legs([100, 101, 99], 0.10) == [Leg(0, 2, D)]
    assert zigzag.zigzag_legs([100, 105, 100], 0.10) == [Leg(0, 2, N)]


def test_short_inputs_have_no_legs():
    assert zigzag.zigzag_legs([], 0.10) == []
    assert zigzag.zigzag_legs([100], 0.10) == []
    assert zigzag.leg_labels([], 2) == [N, N]
    assert zigzag.leg_labels([], 0) == []


@pytest.mark.parametrize("n,group", [(0, "<20"), (19, "<20"), (20, "20-60"),
                                     (60, "20-60"), (61, ">60")])
def test_length_group_boundaries(n, group):
    assert zigzag.length_group(n) == group


def test_general_swings_frame():
    idx = pd.bdate_range("2001-01-02", periods=len(PATH), name="Date")
    got = zigzag.general_swings(pd.Series(PATH, index=idx, dtype="float64"))
    assert got.index.equals(idx)
    assert list(got.columns) == ["truth", "swing_len", "length_group"]
    assert list(got["truth"]) == [U, U, U, D, D, U, U, U]
    assert list(got["swing_len"]) == [2, 2, 2, 2, 2, 3, 3, 3]
    assert set(got["length_group"]) == {"<20"}


def test_general_swings_long_leg_groups():
    up = [100 * 1.005 ** i for i in range(70)]
    closes = pd.Series(up + [up[-1] * 0.85], index=pd.bdate_range("2001-01-02", periods=71))
    got = zigzag.general_swings(closes)
    assert got["length_group"].iloc[0] == ">60"
    assert got["length_group"].iloc[-1] == "<20"


def test_general_swings_needs_two_closes():
    with pytest.raises(ValueError):
        zigzag.general_swings(pd.Series([100.0], index=pd.bdate_range("2001-01-02", periods=1)))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_zigzag.py`
Expected: FAIL with `ImportError: cannot import name 'zigzag'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/zigzag.py`**

```python
"""Hindsight zigzag legs: the general 10% swing truth on daily closes and the
building block of the intraday 0.4% session truth (intraday_truth.py)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UP

EPS = 1e-12
GENERAL_PCT = 0.10
LENGTH_GROUPS = ("<20", "20-60", ">60")


@dataclass(frozen=True)
class Leg:
    start: int
    end: int
    direction: str


def _rose(x: float, ref: float, pct: float) -> bool:
    return x / ref - 1.0 >= pct - EPS


def _fell(x: float, ref: float, pct: float) -> bool:
    return 1.0 - x / ref >= pct - EPS


def _first_direction(v: list[float], i: int, pct: float) -> str | None:
    if _rose(v[i], v[0], pct):
        return UP
    if _fell(v[i], v[0], pct):
        return DOWN
    return None


def _in_leg(v, i, pct, pivot, direction, ext, legs):
    """One step inside an established leg; returns (pivot, direction, ext)."""
    x, e = v[i], v[ext]
    beyond = x > e if direction == UP else x < e
    if beyond:
        return pivot, direction, i
    reversed_ = _fell(x, e, pct) if direction == UP else _rose(x, e, pct)
    if reversed_:
        legs.append(Leg(pivot, ext, direction))
        return ext, DOWN if direction == UP else UP, i
    return pivot, direction, ext


def _sign(first: float, last: float) -> str:
    return UP if last > first else DOWN if last < first else NEUTRAL


def zigzag_legs(values: Sequence[float], pct: float) -> list[Leg]:
    v = [float(x) for x in values]
    if len(v) < 2:
        return []
    legs: list[Leg] = []
    pivot, direction, ext = 0, None, 0
    for i in range(1, len(v)):
        if direction is None:
            direction = _first_direction(v, i, pct)
            ext = i
        else:
            pivot, direction, ext = _in_leg(v, i, pct, pivot, direction, ext, legs)
    legs.append(Leg(pivot, len(v) - 1, direction or _sign(v[0], v[-1])))
    return legs


def leg_positions(legs: Sequence[Leg], n: int) -> list[int]:
    out = [0] * n
    for k, leg in enumerate(legs):
        for p in range(leg.start + 1, min(leg.end, n - 1) + 1):
            out[p] = k
    return out


def leg_labels(legs: Sequence[Leg], n: int) -> list[str]:
    if not legs:
        return [NEUTRAL] * n
    return [legs[k].direction for k in leg_positions(legs, n)]


def length_group(n: int) -> str:
    if n < 20:
        return LENGTH_GROUPS[0]
    return LENGTH_GROUPS[1] if n <= 60 else LENGTH_GROUPS[2]


def general_swings(closes: pd.Series, pct: float = GENERAL_PCT) -> pd.DataFrame:
    if len(closes) < 2:
        raise ValueError("general_swings needs at least two closes")
    legs = zigzag_legs(closes.to_numpy(dtype="float64"), pct)
    pos = leg_positions(legs, len(closes))
    lengths = [legs[k].end - legs[k].start for k in pos]
    return pd.DataFrame({"truth": [legs[k].direction for k in pos],
                         "swing_len": pd.Series(lengths, dtype="int64").to_numpy(),
                         "length_group": [length_group(n) for n in lengths]},
                        index=closes.index)
```

(`ext = i` while `direction` is still None is harmless: once a direction is
set, `i` is the extreme, since every earlier value stayed inside `pct`.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_zigzag.py`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/zigzag.py tests/trend_audit/test_zigzag.py
git commit -m "feat(v270): zigzag legs and general 10% swing labels"
```

# Phase 3: Intraday truth

### Task V270-5: Intraday truth: seeded 0.4% session zigzag, turns, per-session table

**Model:** opus — session seeding, turn definition and leg ids are the contract every intraday metric scores against

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/intraday_truth.py`
- Create: `tests/trend_audit/test_intraday_truth.py`

**Interfaces:**
- Consumes: `zigzag.Leg`, `zigzag.zigzag_legs`, `zigzag.leg_positions` (V270-4);
  `states.UP/DOWN/NEUTRAL` (V270-1); the `sessions.session_bars` frame shape
  (V270-2): OHLCV floats + `session` (date) + `bar_no` (int64), sorted naive
  New York bar-start index.
- Produces: `intraday_truth.ZIGZAG_PCT = 0.004`;
  `intraday_truth.VOL_GROUPS = ("low", "mid", "high")`;
  `session_legs(closes: Sequence[float], prior_close: float, pct: float = ZIGZAG_PCT) -> list[Leg]`
  (position 0 = the seed, bar k of the session = position k + 1);
  `truth_frame(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame`
  (index = bar start; columns `truth` (UP/DOWN, NEUTRAL only for a flat
  session), `leg_id` (int64, unique across the frame, increasing in time),
  `leg_len` (int64, bars in the leg, counting the seed step), `turn` (bool),
  `session` (date), `bar_no` (int64));
  `session_table(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame`
  (index `session` date; columns `range_pct` (float), `vol_group` (one of
  `VOL_GROUPS`, None when fewer than 3 sessions), `coarse` (UP/DOWN/NEUTRAL,
  prior close → last close), `open_to_close` (UP/DOWN/NEUTRAL, first bar's Open
  → last close), `legs` (int64));
  `prior_closes(bars: pd.DataFrame) -> dict[date, float]` (last close of the
  previous session present in `bars`; the first session has none).

**Rules (spec, Truth (hindsight); panel technical-analyst):** each session's
zigzag runs on `[prior_close, close_0, close_1, ...]` with `ZIGZAG_PCT`, so an
opening gap is the first leg and a gap-and-go day is an UP day; no leg crosses
the close. Each bar takes its leg's direction; the final open leg keeps the
direction of its move from the last confirmed extreme (`zigzag_legs` rule).
A **turn** is the first bar of every leg except the session's first leg: the
bar where the truth direction changes inside a session. A session's first bar
is never a turn, even when its direction differs from the previous session's
last bar. Sessions absent from `prior_close` are omitted from both frames
(the scoring window's first session has no seed). `range_pct` = (session high
max − low min) / prior close; `vol_group` splits `range_pct` into terciles over
the rows of the table it is computed on (rank with `method="first"` so ties
cannot collapse a bin); the groups are descriptive, gates use pooled figures.
`prior_closes` uses the previous session present in `bars`; Stage 0's coverage
stop (≤ 2 missing sessions a year) keeps a skipped day rare.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_intraday_truth.py`

```python
from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_truth as itr
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.zigzag import Leg

U, D, N = states.UP, states.DOWN, states.NEUTRAL
Z, A, B = date(2019, 12, 31), date(2020, 1, 2), date(2020, 1, 3)
A_CLOSES = [100.5, 100.6, 100.55, 100.1]
B_CLOSES = [100.2, 100.6, 100.7]


def _session(day: date, closes: list[float]) -> pd.DataFrame:
    idx = pd.date_range(f"{day.isoformat()} 09:30", periods=len(closes), freq="15min")
    frame = pd.DataFrame({"Open": [closes[0], *closes[:-1]],
                          "High": [c + 0.05 for c in closes],
                          "Low": [c - 0.05 for c in closes],
                          "Close": closes, "Volume": [1000.0] * len(closes)},
                         index=idx, dtype="float64")
    frame["session"] = pd.Series([day] * len(closes), index=idx, dtype=object)
    frame["bar_no"] = pd.Series(range(len(closes)), index=idx, dtype="int64")
    return frame


def _bars() -> pd.DataFrame:
    return pd.concat([_session(Z, [100.2, 100.0]), _session(A, A_CLOSES),
                      _session(B, B_CLOSES)])


def test_constants():
    assert itr.ZIGZAG_PCT == 0.004
    assert itr.VOL_GROUPS == ("low", "mid", "high")


def test_the_opening_gap_is_the_first_leg():
    assert itr.session_legs(A_CLOSES, 100.0) == [Leg(0, 2, U), Leg(2, 4, D)]


def test_prior_closes_take_the_previous_session_last_close():
    assert itr.prior_closes(_bars()) == {A: 100.0, B: 100.1}


def test_truth_frame_labels_turns_and_leg_ids():
    got = itr.truth_frame(_bars(), {A: 100.0, B: 100.1})
    assert list(got.columns) == ["truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
    assert set(got["session"]) == {A, B}
    a, b = got[got["session"] == A], got[got["session"] == B]
    assert list(a["truth"]) == [U, U, D, D]
    assert list(a["leg_id"]) == [0, 0, 1, 1]
    assert list(a["leg_len"]) == [2, 2, 2, 2]
    assert list(a["turn"]) == [False, False, True, False]
    assert list(a["bar_no"]) == [0, 1, 2, 3]
    assert list(b["truth"]) == [U, U, U]
    assert list(b["leg_id"]) == [2, 2, 2]
    assert list(b["leg_len"]) == [3, 3, 3]
    assert list(b["turn"]) == [False, False, False]
    assert got.index.is_monotonic_increasing
    assert got["turn"].dtype == bool and got["leg_id"].dtype == "int64"


def test_a_session_without_a_prior_close_is_omitted():
    got = itr.truth_frame(_bars(), {B: 100.1})
    assert set(got["session"]) == {B} and list(got["leg_id"]) == [0, 0, 0]


def test_empty_bars_give_empty_frames():
    empty = _bars().iloc[0:0]
    assert list(itr.truth_frame(empty, {}).columns) == [
        "truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
    assert itr.truth_frame(empty, {}).empty
    assert list(itr.session_table(empty, {}).columns) == [
        "range_pct", "vol_group", "coarse", "open_to_close", "legs"]
    assert itr.prior_closes(empty) == {}


def test_session_table_directions_ranges_and_terciles():
    table = itr.session_table(_bars(), {Z: 99.0, A: 100.0, B: 100.1})
    assert list(table.index) == [Z, A, B]
    assert list(table.columns) == ["range_pct", "vol_group", "coarse", "open_to_close", "legs"]
    assert table.loc[A, "range_pct"] == pytest.approx(0.6 / 100.0)
    assert table.loc[B, "range_pct"] == pytest.approx(0.6 / 100.1)
    assert (table.loc[A, "coarse"], table.loc[A, "open_to_close"]) == (U, D)
    assert (table.loc[B, "coarse"], table.loc[B, "open_to_close"]) == (U, U)
    assert (table.loc[A, "legs"], table.loc[B, "legs"]) == (2, 1)
    assert list(table["vol_group"]) == ["low", "high", "mid"]


def test_vol_group_is_none_below_three_sessions():
    table = itr.session_table(_bars(), {A: 100.0, B: 100.1})
    assert list(table["vol_group"]) == [None, None]


def test_a_flat_session_is_neutral():
    flat = _session(A, [100.0, 100.0])
    got = itr.truth_frame(flat, {A: 100.0})
    assert list(got["truth"]) == [N, N]
    assert itr.session_table(flat, {A: 100.0}).loc[A, "coarse"] == N
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_truth.py`
Expected: FAIL with `ImportError: cannot import name 'intraday_truth'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/intraday_truth.py`**

```python
"""Hindsight intraday truth: a 0.4% zigzag on 15-minute closes per session,
seeded at the prior session's close so an opening gap is the first leg; no leg
runs past the close. Imported by the metrics and scripts, never by a detector."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

import pandas as pd

from swingbot.core.backtesting.trend_audit import zigzag
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UP

ZIGZAG_PCT = 0.004
VOL_GROUPS = ("low", "mid", "high")
TRUTH_COLUMNS = ["truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
TABLE_COLUMNS = ["range_pct", "vol_group", "coarse", "open_to_close", "legs"]


def session_legs(closes: Sequence[float], prior_close: float,
                 pct: float = ZIGZAG_PCT) -> list[zigzag.Leg]:
    return zigzag.zigzag_legs([float(prior_close), *(float(c) for c in closes)], pct)


def _direction(start: float, end: float) -> str:
    return UP if end > start else DOWN if end < start else NEUTRAL


def prior_closes(bars: pd.DataFrame) -> dict[date, float]:
    last = bars.groupby("session", sort=True)["Close"].last()
    return {last.index[k]: float(last.iloc[k - 1]) for k in range(1, len(last))}


def _session_truth(group: pd.DataFrame, seed: float, first_id: int):
    legs = session_legs(group["Close"].to_numpy(), seed)
    pos = zigzag.leg_positions(legs, len(group) + 1)[1:]
    turn = [k > 0 and (i == 0 or pos[i - 1] != k) for i, k in enumerate(pos)]
    part = pd.DataFrame({
        "truth": [legs[k].direction for k in pos],
        "leg_id": [first_id + k for k in pos],
        "leg_len": [legs[k].end - legs[k].start for k in pos],
        "turn": turn,
        "session": group["session"].to_numpy(),
        "bar_no": group["bar_no"].to_numpy(),
    }, index=group.index)
    return part, first_id + len(legs)


def _empty_truth() -> pd.DataFrame:
    return pd.DataFrame({"truth": pd.Series(dtype=object), "leg_id": pd.Series(dtype="int64"),
                         "leg_len": pd.Series(dtype="int64"), "turn": pd.Series(dtype=bool),
                         "session": pd.Series(dtype=object), "bar_no": pd.Series(dtype="int64")},
                        index=pd.DatetimeIndex([]))


def truth_frame(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame:
    parts, next_id = [], 0
    for day, group in bars.groupby("session", sort=True):
        if day in prior_close:
            part, next_id = _session_truth(group.sort_index(), prior_close[day], next_id)
            parts.append(part)
    if not parts:
        return _empty_truth()
    out = pd.concat(parts).sort_index()
    return out.astype({"leg_id": "int64", "leg_len": "int64", "turn": bool, "bar_no": "int64"})


def _vol_groups(range_pct: pd.Series) -> list:
    if len(range_pct) < 3:
        return [None] * len(range_pct)
    bins = pd.qcut(range_pct.rank(method="first"), 3, labels=list(VOL_GROUPS))
    return [str(v) for v in bins]


def session_table(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame:
    rows = []
    for day, g in bars.groupby("session", sort=True):
        if day not in prior_close:
            continue
        seed = float(prior_close[day])
        rows.append({"session": day,
                     "range_pct": float(g["High"].max() - g["Low"].min()) / seed,
                     "coarse": _direction(seed, float(g["Close"].iloc[-1])),
                     "open_to_close": _direction(float(g["Open"].iloc[0]),
                                                 float(g["Close"].iloc[-1])),
                     "legs": len(session_legs(g["Close"].to_numpy(), seed))})
    if not rows:
        return pd.DataFrame(columns=TABLE_COLUMNS, index=pd.Index([], name="session"))
    table = pd.DataFrame(rows).set_index("session")
    table["vol_group"] = pd.Series(_vol_groups(table["range_pct"]), index=table.index, dtype=object)
    table["legs"] = table["legs"].astype("int64")
    return table[TABLE_COLUMNS]
```

`groupby("session", sort=True)` is per date, so the turn, leg and seed logic
never sees two sessions at once (no swing runs past the close).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_truth.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/intraday_truth.py tests/trend_audit/test_intraday_truth.py
git commit -m "feat(v270): seeded 0.4% intraday session truth and session table"
```

