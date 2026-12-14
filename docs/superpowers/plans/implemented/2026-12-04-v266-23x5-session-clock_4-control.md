# v266 — One 23/5 session clock, RTH-only daily bars — Part 4: write-path screen and control measurement

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch, ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff live there and bind every task below.

Tasks V266-8b, V266-9, V266-9b and V266-10. V266-8b adds
`rth_guard.screen_new_bars`, which part 5 (V266-12) calls inside `write_daily`
(moved here from part 3, which passed 1500 lines; its tests live in
`tests/marketdata/`, suite `market-data`). V266-9 writes
`scripts/ops/rth_guard_check.py`: for each watchlist ticker and source it
judges the provider's daily bars as the guard does (`rth_guard.attribute_bar`),
reports held and unexplained fields separately, buckets each by the window that
explains it, and checkpoints one JSONL row per ticker x source. V266-10 runs it **before 2026-12-06 21:00 New York (2026-12-07 02:00
UTC)**, locally with `.env`'s Alpaca keys (controller decision, index
Handoff), checks that nothing is held before launch, records the unexplained
counts, and writes the spec's `## Results`.

### Task V266-8b: `rth_guard.screen_new_bars`: hold every bar from the first held field

**Model:** sonnet — a pure screen over the V266-7b attribution with a fully specified hold-the-tail rule and an injected fetch; every branch is pinned by a test.

Second half of the V266-8 ledger row (split at 20 KB). Needs V266-7 and V266-7b (the rules) and V266-8 (`router.halfhour_bins`, the default fetch).

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (widen the session import by `now_et`; add `dataclass`/`Callable` imports; append the screen section; the docstring's last line)
- Modify: `tests/marketdata/test_rth_guard.py`

**Interfaces:**
- Consumes: `rth_guard.attribute_bar`, `FIELDS` (V266-7b, V266-7; the tests also use `FLAT_GUARD` (V266-7b), `FLAT_RTH`, `_bins`, `_set` (V266-7) from the test file); `router.halfhour_bins(tickers, start, end) -> dict | None` (V266-8, imported lazily; it serves bins from 20:00 the evening before `start` to midnight after `end`, which covers every attribution span); `alpaca_provider.INTRADAY_DAYS` (exists, 700; imported lazily); `session.now_et` (exists at HEAD 353531b3, `session.py:30`).
- Produces (final; V266-12 calls `screen_new_bars` inside `write_daily` and passes its result to `record_result`):
  - `rth_guard.UNCHECKED_NO_PROVIDER = "no-provider"`, `rth_guard.UNCHECKED_FETCH_FAILED = "fetch-failed"`.
  - `rth_guard.Mismatch(ticker: str, day: date, fields: tuple[str, ...])` — frozen dataclass.
  - `rth_guard.GuardResult(kept: pd.DataFrame, mismatches: tuple[Mismatch, ...] = (), unchecked: str | None = None, unexplained: tuple[Mismatch, ...] = ())` — frozen dataclass, `eq=False` (it holds a DataFrame). `mismatches` carries **held** fields only (at most one day: the first held one); `unexplained` carries one `Mismatch` per checked day with unexplained fields (the tally is its length), for logging and counting, never for holding.
  - `rth_guard.screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None, now: datetime, fetch: Callable[[list[str], date, date], dict | None] | None = None) -> GuardResult`. There is no `window` or `field_windows` keyword.

**`screen_new_bars` rules (Global Constraints, Guard attribution and Guard placement):**
- `closed` is the frame `write_daily` is about to persist (naive `Date` index, yf columns, already cut by the persist rule). A row is **new** when dated after `after` (`None`: every row is new). New rows dated before `now_et(now).date() - INTRADAY_DAYS` pass unchecked; the rest are **checkable**. No checkable row: `GuardResult(kept=closed)`, and `fetch` is not called.
- One fetch per call: `fetch([ticker], first_checkable_day, last_checkable_day)`; `fetch=None` means the lazy `router.halfhour_bins`.
- Fetch returned `None` (no active Alpaca provider): `kept=closed`, `unchecked="no-provider"`.
- Fetch returned no frame for `ticker` (`{}`, ticker missing, empty frame): every checkable row and everything after it is held: `kept` = rows dated before the first checkable day, `unchecked="fetch-failed"`.
- Checkable days in date order, each judged by `attribute_bar(closed row, bins, day)`: `None` (no regular bin for the day) holds that day and every later row, `unchecked="fetch-failed"`; unexplained fields append `Mismatch(ticker, day, unexplained)` and the screen goes on; the first day with a held field holds that day and every later row, `mismatches=(Mismatch(ticker, day, held),)`. The unexplained found so far travel with every result. The cache therefore never gains a hole; the next cycle retries.
- Logging and the heartbeat counter are not here: V266-12's `record_result` handles them (held and unexplained alike are logged and counted, spec § 3).

- [ ] **Step 1: Write the failing screen tests**

Append to `tests/marketdata/test_rth_guard.py`:

```python
#: --- screen_new_bars (V266-8b) ----------------------------------------------------------
from datetime import datetime, timezone

D1, D2, D3 = date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15)   # Tue, Wed, Thu
NOW = datetime(2026, 10, 15, 21, 0, tzinfo=timezone.utc)                    # 17:00 ET Thu


def _daily(rows):
    return pd.DataFrame(list(rows.values()),
                        index=pd.DatetimeIndex([pd.Timestamp(d) for d in rows], name="Date"),
                        columns=list(g.FIELDS))


def _week_bins(days=(D1, D2, D3)):
    return pd.concat([_bins(d) for d in days])


class _Fetch:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, tickers, start, end):
        self.calls.append((list(tickers), start, end))
        return self.answer


def _clean():
    return _daily({d: FLAT_GUARD for d in (D1, D2, D3)})


def test_screen_keeps_clean_new_bars_and_fetches_only_the_new_span():
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, _clean())
    assert res.mismatches == () and res.unchecked is None
    assert fetch.calls == [(["AAPL"], D2, D3)]


def test_screen_accepts_an_official_close_inside_the_range():
    closed = _daily({D3: {**FLAT_GUARD, "Close": 100.42}})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == ()


def test_screen_holds_every_bar_from_the_first_held_field():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    fetch = _Fetch({"AAPL": _set(_week_bins(), "02:00", D2, High=105.0)})   # overnight print
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),) and res.unexplained == ()
    assert res.unchecked is None and fetch.calls == [(["AAPL"], D1, D3)]


def test_screen_reports_an_unexplained_field_and_keeps_the_bar():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_RTH})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == ()
    assert res.unexplained == (g.Mismatch("AAPL", D2, ("High",)), g.Mismatch("AAPL", D3, ("Volume",)))


def test_screen_keeps_the_unexplained_days_before_a_held_one():
    closed = _daily({D1: {**FLAT_GUARD, "Volume": 34000.0}, D2: {**FLAT_GUARD, "High": 105.0}})
    bins = _set(_week_bins(), "22:00", D1, High=105.0)                      # D2's overnight
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),)
    assert res.unexplained == (g.Mismatch("AAPL", D1, ("Volume",)),)


def test_screen_checks_only_the_reachable_part_of_a_mixed_write():
    old = date(2024, 10, 15)
    closed = _daily({old: FLAT_GUARD, D3: {**FLAT_GUARD, "Close": 101.0}})   # outside 99.5-100.5
    fetch = _Fetch({"AAPL": _set(_week_bins(), "21:00", D3, High=101.2)})    # a late print explains it
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(old)]
    assert res.mismatches == (g.Mismatch("AAPL", D3, ("Close",)),)
    assert fetch.calls == [(["AAPL"], D3, D3)]


def test_screen_without_a_provider_passes_everything_unchecked():
    res = g.screen_new_bars("AAPL", _clean(), after=None, now=NOW, fetch=_Fetch(None))
    pd.testing.assert_frame_equal(res.kept, _clean())
    assert res.mismatches == () and res.unchecked == g.UNCHECKED_NO_PROVIDER


@pytest.mark.parametrize("answer", [{}, {"MSFT": _week_bins()}, {"AAPL": _week_bins().iloc[0:0]}])
def test_screen_failed_fetch_holds_every_new_bar(answer):
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=_Fetch(answer))
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == () and res.unchecked == g.UNCHECKED_FETCH_FAILED


def test_screen_holds_from_a_day_the_bins_do_not_cover():
    fetch = _Fetch({"AAPL": _week_bins((D2,))})
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D1), now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(D1), pd.Timestamp(D2)]
    assert res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_screen_passes_bars_older_than_intraday_reach_unchecked():
    old = date(2024, 10, 15)                       # > INTRADAY_DAYS (700) before NOW
    closed = _daily({old: {**FLAT_GUARD, "High": 999.0}})
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, closed)
    assert fetch.calls == [] and res.unchecked is None


def test_screen_with_nothing_new_does_not_fetch():
    fetch = _Fetch({"AAPL": _week_bins()})
    for closed, after in ((_clean(), pd.Timestamp(D3)), (_clean().iloc[0:0], None)):
        res = g.screen_new_bars("AAPL", closed, after=after, now=NOW, fetch=fetch)
        pd.testing.assert_frame_equal(res.kept, closed)
    assert fetch.calls == []


def test_screen_default_fetch_is_the_router(monkeypatch):
    from swingbot.core.marketdata.providers import router
    fake = _Fetch({"AAPL": _week_bins()})
    monkeypatch.setattr(router, "halfhour_bins", fake)
    res = g.screen_new_bars("AAPL", _clean(), after=pd.Timestamp(D2), now=NOW)
    assert fake.calls == [(["AAPL"], D3, D3)] and res.unchecked is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — the screen tests with
`AttributeError: module 'swingbot.core.marketdata.rth_guard' has no attribute 'screen_new_bars'`
(also `Mismatch`, `UNCHECKED_*`). The V266-7/V266-7b tests still pass.

- [ ] **Step 3: Add the screen to `rth_guard.py`**

In `swingbot/core/marketdata/rth_guard.py`, change the imports to:

```python
from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from swingbot.core.market.session import (
    NYSE_HOLIDAYS, RTH_OPEN, TAPE_CLOSE, TAPE_OPEN, US_MARKET_TZ, now_et, session_close)
```

(`now_et` exists at HEAD 353531b3, `session.py:30`, so the pre-deploy import
contract holds.) Then append at the end of the module:

```python
#: --- v266 V266-8b: the screen the write path runs --------------------------------------

UNCHECKED_NO_PROVIDER = "no-provider"
UNCHECKED_FETCH_FAILED = "fetch-failed"


@dataclass(frozen=True)
class Mismatch:
    ticker: str
    day: dt.date
    fields: tuple[str, ...]


@dataclass(frozen=True, eq=False)       # holds a DataFrame: no field-wise ==
class GuardResult:
    kept: pd.DataFrame
    mismatches: tuple[Mismatch, ...] = ()       # held fields only: at most one day
    unchecked: str | None = None
    unexplained: tuple[Mismatch, ...] = ()      # logged and counted, never held


def _default_fetch(tickers: list[str], start: dt.date, end: dt.date) -> dict | None:
    # Lazy: the rules above stay importable without the router (check script).
    from swingbot.core.marketdata.providers import router
    return router.halfhour_bins(tickers, start, end)


def _reach(now: dt.datetime) -> dt.date:
    """The oldest date the guard can check: Alpaca's intraday reach."""
    from swingbot.core.marketdata.providers.alpaca_provider import INTRADAY_DAYS
    return now_et(now).date() - dt.timedelta(days=INTRADAY_DAYS)


def _checkable_days(closed: pd.DataFrame, after, now: dt.datetime) -> list[dt.date]:
    if closed is None or closed.empty:
        return []
    idx = pd.DatetimeIndex(closed.index)
    mask = idx >= pd.Timestamp(_reach(now))
    if after is not None:
        mask &= idx > pd.Timestamp(after)
    return [ts.date() for ts in idx[mask]]


def _before(closed: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    return closed.loc[pd.DatetimeIndex(closed.index) < pd.Timestamp(day)]


def _screen_days(ticker: str, closed: pd.DataFrame, bins: pd.DataFrame,
                 days: list[dt.date]) -> GuardResult:
    unexplained = []
    for day in days:
        verdict = attribute_bar(closed.loc[pd.Timestamp(day)], bins, day)
        if verdict is None:
            return GuardResult(kept=_before(closed, day), unchecked=UNCHECKED_FETCH_FAILED,
                               unexplained=tuple(unexplained))
        held, odd = verdict
        if odd:
            unexplained.append(Mismatch(ticker, day, odd))
        if held:
            return GuardResult(kept=_before(closed, day), mismatches=(Mismatch(ticker, day, held),),
                               unexplained=tuple(unexplained))
    return GuardResult(kept=closed, unexplained=tuple(unexplained))


def screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None,
                    now: dt.datetime,
                    fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None) -> GuardResult:
    """Screen the rows of ``closed`` dated after ``after`` by attribute_bar: the
    first day with a held field (or no bins) and every later row are held out
    of ``kept``, so the cache never gains a hole; unexplained fields are only
    reported. Rows older than Alpaca's intraday reach pass unchecked."""
    days = _checkable_days(closed, after, now)
    if not days:
        return GuardResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], days[0], days[-1])
    if got is None:
        return GuardResult(kept=closed, unchecked=UNCHECKED_NO_PROVIDER)
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return GuardResult(kept=_before(closed, days[0]), unchecked=UNCHECKED_FETCH_FAILED)
    return _screen_days(ticker, closed, bins, days)
```

Also update the last line of the module docstring from
`The fetch and the screen live below the rules (V266-8).` to the two lines
`The screen (screen_new_bars) lives below the rules; its default fetch is` /
`router.halfhour_bins, imported lazily.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py tests/marketdata/test_provider_router.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_rth_guard.py`: 72 tests).

- [ ] **Step 5: Prove the import contract still holds**

Run: `git grep -n "^from swingbot\|^import swingbot" swingbot/core/marketdata/rth_guard.py`
Expected: exactly one line, the `swingbot.core.market.session` import (the
router and provider imports are inside `_default_fetch` and `_reach`).

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`screen_new_bars` is radon complexity 6, `_screen_days` 5).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard.screen_new_bars holds every bar from the first held field, reports unexplained ones"
```

### Task V266-9: Control measurement script: per-day comparison and summary

**Model:** sonnet — a new script over the pure `rth_guard` rules with every comparison rule already fixed; the care is in the reach, the non-trading rows and the per-field windows, which the tests pin.

**Files:**
- Create: `scripts/ops/rth_guard_check.py` (comparison and summary half; V266-9b appends the checkpointed run, the fetch and the CLI)
- Create: `tests/scripts/test_rth_guard_check.py` (suite `tooling`; V266-9b appends to it)

**Interfaces:**
- Consumes: `rth_guard.attribute_bar` (V266-7b); `rebuild_bar`, `compare_bar`, `bucketing`, `WINDOWS`, `FIELDS` (V266-7); `session.NYSE_HOLIDAYS`, `session.US_MARKET_TZ` (exist, pre-v266).
- Produces (consumed by V266-9b, V266-10, V266-22):
  - `check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *, source: str, since: date | None) -> dict` — row keys `ticker, source, checked, held, unexplained, non_trading_dates, unchecked`. Each checked day is judged by `attribute_bar(bar, bins, day)`. `held` and `unexplained`: `[{date, fields, bucketing, field_windows}]` (`fields` from `attribute_bar`; `field_windows` = per failing field, the first window in `WINDOWS` order whose rebuild matches that field alone, else `"unexplained"`; an addition inside the ledger's mismatch entry, it shows a split verdict such as prices in `rth` and Volume in `extended`). `non_trading_dates`: ISO dates of daily rows on a non-trading day (listed, never checked). `unchecked`: `[{date, reason}]`, reasons `no-daily`, `no-bins` (whole pair, `date: None`), `no-rth-bins` (that day), and from V266-9b `fetch-failed` (with `error`) and `not-alpaca-eligible`.
  - `summarise(rows: list[dict]) -> dict` — `{"sources": {source: {pairs, checked, held, unexplained, non_trading_dates, unchecked}}, "clean"}`; `held` and `unexplained` are each `{days, tickers, fields, bucketing, field_windows, last}`; `clean` needs at least one checked day and no held day (unexplained fields never make a run unclean).
  - Constants `SOURCES = ("alpaca", "yfinance")`, `NO_DAILY`, `NO_BINS`, `NO_RTH_BINS`, `FETCH_FAILED`, `NOT_ELIGIBLE`.

**Rules:**
- A day is checked only inside the bins' reach: on or after the New York date of the first bin plus 4 hours (a 20:00 bin opens the next day, the `trade_date` window), and on or after `since`. Days before the reach are skipped silently (outside `INTRADAY_DAYS`, the spec claims nothing about them).
- A trading day is `weekday < 5 and d not in NYSE_HOLIDAYS` (the rule `rth_guard` uses).
- The script imports only names on the pre-v266 image plus the pure `rth_guard` module (Architecture, Handoff); V266-9b's test pins the whole import list.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_rth_guard_check.py` (the `ast`, `json` and `datetime` imports serve V266-9b's tests):

```python
"""scripts/ops/rth_guard_check.py: comparison, checkpoint and summary logic --
no network (fetch and eligibility are injected)."""
import ast
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.marketdata import rth_guard as g

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import rth_guard_check as chk  # noqa: E402

NY = "America/New_York"
WED, THU, FRI, SUN = date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 18)


def _bins(*days, start="04:00", end="19:30"):
    frames = []
    for d in days:
        idx = pd.date_range(f"{d} {start}", f"{d} {end}", freq="30min", tz=NY)
        frames.append(pd.DataFrame({"Open": 100.0, "High": 100.5, "Low": 99.5,
                                    "Close": 100.0, "Volume": 1000.0}, index=idx))
    return pd.concat(frames)


def _daily(bars):
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in bars], name="Date")
    return pd.DataFrame(list(bars.values()), index=idx, columns=list(g.FIELDS), dtype="float64")


def _clean(bins, *days):
    return _daily({d: g.guard_bar(bins, d) for d in days})


def _overnight_high(price=105.0):
    """THU bins plus WED 20:00-23:30 (THU's trade-date overnight), one print at ``price``."""
    bins = pd.concat([_bins(WED, start="20:00", end="23:30"), _bins(THU)])
    bins.loc[pd.Timestamp(f"{WED} 22:00", tz=NY), "High"] = price
    return bins


def test_clean_days_are_checked_and_match():
    bins = _bins(THU, FRI)
    assert chk.check_ticker("AAPL", _clean(bins, THU, FRI), bins, source="alpaca", since=None) == {
        "ticker": "AAPL", "source": "alpaca", "checked": 2, "held": [], "unexplained": [],
        "non_trading_dates": [], "unchecked": []}


def test_an_overnight_high_is_held():
    bins = _overnight_high()
    daily = _daily({THU: {**g.guard_bar(bins, THU), "High": 105.0}})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["unexplained"] == []
    assert row["held"] == [{"date": "2026-10-15", "fields": ["High"], "bucketing": "unexplained",
                            "field_windows": {"High": "trade_date"}}]


def test_an_evening_high_is_unexplained_not_held():
    bins = _bins(THU)
    bins.loc[pd.Timestamp(f"{THU} 18:00", tz=NY), "High"] = 105.0
    daily = _daily({THU: g.rebuild_bar(bins, THU, window="extended")})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == []
    assert row["unexplained"] == [{"date": "2026-10-15", "fields": ["High"], "bucketing": "extended",
                                   "field_windows": {"High": "extended"}}]


def test_the_official_close_inside_the_range_is_clean_and_outside_it_unexplained():
    bins = _bins(THU)
    daily = _clean(bins, THU)
    daily.loc[pd.Timestamp(THU), "Close"] = 100.4         # off the 16:00 cross print, inside 99.5-100.5
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == [] and row["unexplained"] == []
    daily.loc[pd.Timestamp(THU), "Close"] = 103.0
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == [] and [m["fields"] for m in row["unexplained"]] == [["Close"]]


def test_held_and_unexplained_fields_of_one_day_are_reported_separately():
    bins = _overnight_high()
    guard = g.guard_bar(bins, THU)
    daily = _daily({THU: {**guard, "High": 105.0, "Volume": guard["Volume"] * 1.04}})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert [m["fields"] for m in row["held"]] == [["High"]]
    assert [m["fields"] for m in row["unexplained"]] == [["Volume"]]
    assert row["unexplained"][0]["field_windows"] == {"Volume": "unexplained"}


def test_a_sunday_row_is_listed_not_checked():
    bins = _bins(THU, FRI)
    daily = pd.concat([_clean(bins, THU), _daily({SUN: g.guard_bar(bins, THU)})])
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1 and row["non_trading_dates"] == ["2026-10-18"]


def test_since_and_the_bins_reach_limit_the_checked_days():
    bins = _bins(THU, FRI)
    daily = _daily({WED: g.guard_bar(_bins(WED), WED), **{d: g.guard_bar(bins, d) for d in (THU, FRI)}})
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["checked"] == 2
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=FRI)["checked"] == 1


def test_a_bin_from_2000_the_evening_before_opens_that_days_reach():
    bins = pd.concat([_bins(WED, start="20:00", end="20:00"), _bins(THU)])
    assert chk._first_day(bins) == THU


def test_a_day_without_regular_bins_is_unchecked():
    bins = pd.concat([_bins(THU), _bins(FRI, end="09:00")])
    daily = _daily({THU: g.guard_bar(bins, THU), FRI: g.guard_bar(bins, THU)})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1
    assert row["unchecked"] == [{"date": "2026-10-16", "reason": "no-rth-bins"}]


@pytest.mark.parametrize("daily, bins, reason", [
    (None, "bins", "no-daily"), ("empty", "bins", "no-daily"), ("daily", None, "no-bins")])
def test_missing_daily_or_bins_leaves_the_pair_unchecked(daily, bins, reason):
    b = _bins(THU)
    frames = {"bins": b, "daily": _clean(b, THU), "empty": _clean(b, THU).iloc[0:0], None: None}
    row = chk.check_ticker("AAPL", frames[daily], frames[bins], source="alpaca", since=None)
    assert row["checked"] == 0 and row["unchecked"] == [{"date": None, "reason": reason}]


def _r(ticker, source, checked, held=(), unexplained=(), non_trading=(), unchecked=()):
    return {"ticker": ticker, "source": source, "checked": checked, "held": list(held),
            "unexplained": list(unexplained), "non_trading_dates": list(non_trading),
            "unchecked": list(unchecked)}


def test_summarise_counts_held_and_unexplained_per_source():
    rows = [
        _r("A", "alpaca", 10,
           held=[{"date": "2026-10-15", "fields": ["High"], "bucketing": "unexplained",
                  "field_windows": {"High": "trade_date"}}],
           unexplained=[{"date": "2026-10-16", "fields": ["Volume"], "bucketing": "unexplained",
                         "field_windows": {"Volume": "unexplained"}}],
           non_trading=["2026-10-18"]),
        _r("B", "alpaca", 5, unchecked=[{"date": None, "reason": "not-alpaca-eligible"}]),
        _r("A", "yfinance", 9, unexplained=[{"date": "2026-10-16", "fields": ["Open"],
                                             "bucketing": "unexplained"}]),
    ]
    out = chk.summarise(rows)
    assert out["clean"] is False and set(out) == {"sources", "clean"}
    assert out["sources"]["alpaca"] == {
        "pairs": 2, "checked": 15,
        "held": {"days": 1, "tickers": ["A"], "fields": {"High": 1}, "bucketing": {"unexplained": 1},
                 "field_windows": {"High": {"trade_date": 1}}, "last": "2026-10-15"},
        "unexplained": {"days": 1, "tickers": ["A"], "fields": {"Volume": 1},
                        "bucketing": {"unexplained": 1},
                        "field_windows": {"Volume": {"unexplained": 1}}, "last": "2026-10-16"},
        "non_trading_dates": 1, "unchecked": {"not-alpaca-eligible": 1}}
    assert out["sources"]["yfinance"]["held"]["days"] == 0
    assert out["sources"]["yfinance"]["unexplained"]["fields"] == {"Open": 1}


def test_clean_needs_a_checked_day_and_ignores_unexplained_fields():
    assert chk.summarise([])["clean"] is False
    assert chk.summarise([_r("A", "alpaca", 3)])["clean"] is True
    odd = [{"date": "2026-10-16", "fields": ["Volume"], "bucketing": "unexplained"}]
    assert chk.summarise([_r("A", "alpaca", 3, unexplained=odd)])["clean"] is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: collection error, `ModuleNotFoundError: No module named 'rth_guard_check'`.

- [ ] **Step 3: Write the comparison half of the script**

Create `scripts/ops/rth_guard_check.py` (the docstring already documents the
CLI V266-9b adds; `argparse`, `json`, `Path`, `last_regular_close`,
`FETCH_FAILED`, `NOT_ELIGIBLE` and `_EVENING` are used by V266-9b):

```python
#!/usr/bin/env python3
"""v266 control measurement: would the RTH guard hold any daily bar, and which
fields differ from the 30-minute bins without an outside print to explain them?

  python scripts/ops/rth_guard_check.py --out logs/v266-control/rows.jsonl \
      [--summary logs/v266-control/summary.json] [--tickers A,B] [--days N] \
      [--since YYYY-MM-DD] [--sources alpaca,yfinance]

One JSONL row per ticker x source, appended as each pair finishes; a restart
skips finished pairs and retries fetch-failed ones. Sources:
  alpaca    Alpaca SIP daily bars vs bins, both Adjustment.ALL (same pass);
  yfinance  yfinance auto_adjust=False dailies vs bins at Adjustment.SPLIT
            (both split-adjusted only, so a dividend never false-alarms).
Every day is judged as the guard judges it (rth_guard.attribute_bar): held
fields and unexplained fields are reported separately, each bucketed
(rth_guard.bucketing) with per-field windows. Imports only names on the
pre-v266 image plus the pure rth_guard module. Exit 0 when at least one day
was checked and no field was held, 1 otherwise. Never prints a credential.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from swingbot.core.market.session import (  # noqa: E402
    NYSE_HOLIDAYS, US_MARKET_TZ, last_regular_close)
from swingbot.core.marketdata import rth_guard  # noqa: E402

SOURCES = ("alpaca", "yfinance")
NO_DAILY = "no-daily"
NO_BINS = "no-bins"
NO_RTH_BINS = "no-rth-bins"
FETCH_FAILED = "fetch-failed"
NOT_ELIGIBLE = "not-alpaca-eligible"
_EVENING = dt.time(20, 0)
_REACH_SHIFT = pd.Timedelta(hours=4)     # a 20:00 bin opens the next day's reach


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _row(ticker: str, source: str) -> dict:
    return {"ticker": ticker, "source": source, "checked": 0, "held": [], "unexplained": [],
            "non_trading_dates": [], "unchecked": []}


def _skip(row: dict, reason: str, error: str | None = None) -> dict:
    entry = {"date": None, "reason": reason}
    if error:
        entry["error"] = error
    row["unchecked"].append(entry)
    return row


def _first_day(bins: pd.DataFrame) -> dt.date:
    idx = pd.DatetimeIndex(bins.index)
    wall = idx.tz_convert(US_MARKET_TZ).tz_localize(None) if idx.tz is not None else idx
    return (wall.min() + _REACH_SHIFT).date()


def _field_windows(bar: dict, bins: pd.DataFrame, day: dt.date, fields) -> dict[str, str]:
    """Per failing field, the first window (WINDOWS order) whose rebuild matches
    that field alone: a split verdict (prices rth, Volume extended) shows here."""
    rebuilt = {w: rth_guard.rebuild_bar(bins, day, window=w) for w in rth_guard.WINDOWS}
    return {f: next((w for w, r in rebuilt.items()
                     if r is not None and f not in rth_guard.compare_bar(bar, r)), "unexplained")
            for f in fields}


def _entry(iso: str, fields, bar: dict, bins: pd.DataFrame, day: dt.date) -> dict:
    return {"date": iso, "fields": list(fields), "bucketing": rth_guard.bucketing(bar, bins, day),
            "field_windows": _field_windows(bar, bins, day, fields)}


def _check_day(row: dict, day: dt.date, bar: dict, bins: pd.DataFrame) -> None:
    iso = day.isoformat()
    if not _is_trading_day(day):
        row["non_trading_dates"].append(iso)
        return
    verdict = rth_guard.attribute_bar(bar, bins, day)
    if verdict is None:
        row["unchecked"].append({"date": iso, "reason": NO_RTH_BINS})
        return
    row["checked"] += 1
    for kind, fields in zip(("held", "unexplained"), verdict):
        if fields:
            row[kind].append(_entry(iso, fields, bar, bins, day))


def check_ticker(ticker: str, daily: pd.DataFrame, bins: pd.DataFrame, *,
                 source: str, since: dt.date | None) -> dict:
    """One row: every daily bar from ``since`` within the bins' reach compared
    by rth_guard.attribute_bar; non-trading-dated rows listed."""
    row = _row(ticker, source)
    if daily is None or daily.empty:
        return _skip(row, NO_DAILY)
    if bins is None or bins.empty:
        return _skip(row, NO_BINS)
    first = _first_day(bins)
    for stamp, values in daily.sort_index().iterrows():
        day = pd.Timestamp(stamp).date()
        if day >= first and (since is None or day >= since):
            bar = {f: float(values[f]) for f in rth_guard.FIELDS}
            _check_day(row, day, bar, bins)
    return row


def _kind_summary(rows: list[dict], kind: str) -> dict:
    """Counts for one kind of finding (held or unexplained) across rows."""
    fields, buckets = Counter(), Counter()
    per_field: dict[str, Counter] = {}
    for m in (m for row in rows for m in row[kind]):
        fields.update(m["fields"])
        buckets[m["bucketing"]] += 1
        for f, w in m.get("field_windows", {}).items():
            per_field.setdefault(f, Counter())[w] += 1
    dates = [m["date"] for row in rows for m in row[kind]]
    return {"days": len(dates), "tickers": sorted(r["ticker"] for r in rows if r[kind]),
            "fields": dict(fields), "bucketing": dict(buckets),
            "field_windows": {f: dict(c) for f, c in sorted(per_field.items())},
            "last": max(dates, default=None)}


def _source_summary(rows: list[dict]) -> dict:
    return {"pairs": len(rows), "checked": sum(r["checked"] for r in rows),
            "held": _kind_summary(rows, "held"), "unexplained": _kind_summary(rows, "unexplained"),
            "non_trading_dates": sum(len(r["non_trading_dates"]) for r in rows),
            "unchecked": dict(Counter(u["reason"] for r in rows for u in r["unchecked"]))}


def summarise(rows: list[dict]) -> dict:
    """Per-source counts; clean = at least one day checked and no field held
    (unexplained fields never make a run unclean)."""
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row["source"], []).append(row)
    sources = {s: _source_summary(rs) for s, rs in sorted(by_source.items())}
    checked = sum(s["checked"] for s in sources.values())
    return {"sources": sources,
            "clean": checked > 0 and all(s["held"]["days"] == 0 for s in sources.values())}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: PASS (14 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax and complexity check**

Run: `python -m py_compile scripts/ops/rth_guard_check.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (largest function `check_ticker`, radon complexity 10).

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rth_guard_check.py tests/scripts/test_rth_guard_check.py
git commit -m "feat(v266): rth_guard_check -- per-day attribution, held vs unexplained, summary"
```

### Task V266-9b: Control measurement script: checkpointed run, fetch, CLI

**Model:** sonnet — glue around V266-9's pure core: a JSONL checkpoint, the Alpaca and yfinance fetch with matched adjustments, and argparse; every path is injectable and tested without network.

**Files:**
- Modify: `scripts/ops/rth_guard_check.py` (append after `summarise`)
- Modify: `tests/scripts/test_rth_guard_check.py` (append)

**Interfaces:**
- Consumes: `check_ticker`, `summarise`, `_row`, `_skip`, `SOURCES`, `FETCH_FAILED`, `NOT_ELIGIBLE`, `_EVENING` (V266-9); `AlpacaProvider(key_id, secret, live_feed)` and `AlpacaProvider._bars(tickers, timeframe, start, end=None, *, adjustment=Adjustment.ALL)` (exist; `_bars` clamps `end` to now - `SIP_DELAY`, returns `{ticker: frame}` with lowercase `open..volume` over a tz-aware UTC index); `alpaca_provider.INTRADAY_DAYS` (700); `providers.base.to_yf_daily`, `providers.base.is_alpaca_eligible`; `yf_safe.download(*args, **kwargs)`; `watchlist.load_watchlist()` (Postgres); `session.last_regular_close(now=None) -> datetime` (UTC); `config.ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY`, `ALPACA_DATA_FEED_LIVE` (the `scripts/ops/data_sources_check.py::_alpaca_provider` pattern).
- Produces (consumed by V266-10, V266-22):
  - CLI `python scripts/ops/rth_guard_check.py [--tickers A,B] [--days N] [--since YYYY-MM-DD] [--sources alpaca,yfinance] --out PATH [--summary PATH]`; `--days` defaults to `INTRADAY_DAYS`; no `--tickers` means `load_watchlist()`. Exit 0 when `clean`, 1 otherwise, 2 on a usage error (argparse).
  - The summary JSON is `summarise(rows)` plus `window: [start, end]` (ISO) and `tickers` (count).
  - `run(tickers, sources, out: Path, fetch, *, since=None, eligible=None, log=print) -> list[dict]`; `fetch(ticker, source) -> (daily | None, bins | None)`; `load_rows(path) -> list[dict]` (last row per pair, a line cut by a kill skipped); `finished_pairs(rows) -> set[tuple[str, str]]` (a `fetch-failed` row is not finished, so a restart retries it); `check_window(now, days, since) -> (start, end)` with `end` = the New York date of `last_regular_close(now)`; `make_fetch(provider, start, end)`.

**Rules:**
- Sources and adjustments: `alpaca` = Alpaca SIP daily bars and 30-minute bins, both `Adjustment.ALL` (same pass, same adjustment); `yfinance` = `yf_safe.download(..., auto_adjust=False)` dailies against bins at `Adjustment.SPLIT` (both split-adjusted only), so a dividend never false-alarms on either source.
- Bins reach back to 20:00 New York the evening before `start` (the `trade_date` window, as `AlpacaProvider.halfhour_bins` does); daily frames are cut at `end`, so a forming session never enters the comparison.
- Every finished pair is appended and `fsync`ed before the next starts (long-run rule); progress lines carry `[i/n pct%]`.
- A non-eligible ticker (`is_alpaca_eligible` false: spot metals, non-US suffixes) gets one `not-alpaca-eligible` row and no fetch; a fetch exception gets a `fetch-failed` row with `error: "<ExcType>: <msg>"` and is retried on restart. Nothing prints a credential.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_rth_guard_check.py`:

```python
class _Fetch:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, ticker, source):
        self.calls.append((ticker, source))
        if ticker in self.fail:
            raise RuntimeError("boom")
        bins = _bins(THU)
        return _clean(bins, THU), bins


def test_run_checkpoints_each_pair_and_a_restart_skips_finished_ones(tmp_path):
    out, lines, fetch = tmp_path / "rows.jsonl", [], _Fetch()
    rows = chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, fetch,
                   eligible=lambda t: True, log=lines.append)
    assert len(rows) == 4 and len(out.read_text().splitlines()) == 4
    assert lines[-1].startswith("[4/4 100%] MSFT yfinance")
    again = _Fetch()
    assert len(chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, again,
                       eligible=lambda t: True, log=lines.append)) == 4
    assert again.calls == []


def test_a_failed_fetch_is_retried_and_an_ineligible_ticker_is_not(tmp_path):
    out = tmp_path / "rows.jsonl"
    first = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, _Fetch(fail={"MSFT"}),
                    eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    failed = next(r for r in first if r["ticker"] == "MSFT")
    assert failed["unchecked"] == [{"date": None, "reason": "fetch-failed", "error": "RuntimeError: boom"}]
    retry = _Fetch()
    rows = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, retry,
                   eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    assert retry.calls == [("MSFT", "alpaca")]
    by = {r["ticker"]: r for r in rows}
    assert by["MSFT"]["checked"] == 1
    assert by["SAP.DE"]["unchecked"] == [{"date": None, "reason": "not-alpaca-eligible"}]


def test_a_line_cut_by_a_kill_is_ignored(tmp_path):
    out = tmp_path / "rows.jsonl"
    out.write_text(json.dumps(_r("A", "alpaca", 3)) + "\n" + '{"ticker": "MS', encoding="utf-8")
    assert chk.load_rows(out) == [_r("A", "alpaca", 3)]
    assert chk.load_rows(tmp_path / "missing.jsonl") == []


@pytest.mark.parametrize("now, since, expected", [
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), None, (date(2026, 10, 6), FRI)),
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), date(2026, 10, 12), (date(2026, 10, 12), FRI)),
    (datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc), None, (date(2026, 10, 5), THU)),
])
def test_check_window_ends_at_the_last_completed_session(now, since, expected):
    assert chk.check_window(now, 10, since) == expected


def test_main_writes_the_summary_and_exits_1_on_a_held_field(tmp_path, capsys):
    bins = _overnight_high()
    bad = _daily({THU: {**g.guard_bar(bins, THU), "High": 105.0}})
    out, summary = tmp_path / "rows.jsonl", tmp_path / "summary.json"
    code = chk.main(["--tickers", "aapl", "--sources", "alpaca", "--days", "10",
                     "--out", str(out), "--summary", str(summary)],
                    fetch=lambda t, s: (bad, bins), now=datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc))
    data = json.loads(summary.read_text())
    assert code == 1 and data["sources"]["alpaca"]["held"]["days"] == 1
    assert data["window"] == ["2026-10-06", "2026-10-16"] and data["tickers"] == 1
    assert "HELD" in capsys.readouterr().out


def test_main_rejects_an_unknown_source(tmp_path):
    with pytest.raises(SystemExit):
        chk.main(["--sources", "iex", "--out", str(tmp_path / "x.jsonl")], fetch=lambda t, s: (None, None))


def test_frame_adapters_give_yf_columns_on_a_naive_date_index():
    idx = pd.DatetimeIndex(["2026-10-15", "2026-10-16"])
    cols = pd.MultiIndex.from_product([["Adj Close", *g.FIELDS], ["AAPL"]])
    yf = chk._yf_frame(pd.DataFrame(1.0, index=idx, columns=cols))
    assert list(yf.columns) == list(g.FIELDS) and yf.index.name == "Date"
    assert chk._yf_frame(None) is None and chk._yf_frame(pd.DataFrame()) is None
    raw = pd.DataFrame({"open": [1], "high": [2], "low": [0], "close": [1], "volume": [5],
                        "trade_count": [3]}, index=pd.DatetimeIndex(["2026-10-15 13:30"], tz="UTC"))
    assert list(chk._bins_frame(raw).columns) == list(g.FIELDS)
    assert chk._bins_frame(None) is None


ALLOWED = {
    ("swingbot.core.market.session", "NYSE_HOLIDAYS"), ("swingbot.core.market.session", "US_MARKET_TZ"),
    ("swingbot.core.market.session", "last_regular_close"), ("swingbot.core.marketdata", "rth_guard"),
    ("swingbot.core.marketdata", "yf_safe"), ("swingbot", "config"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "AlpacaProvider"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "INTRADAY_DAYS"),
    ("swingbot.core.marketdata.providers.base", "is_alpaca_eligible"),
    ("swingbot.core.marketdata.providers.base", "to_yf_daily"),
    ("swingbot.core.marketdata.watchlist", "load_watchlist"),
}


def test_the_script_imports_only_pre_v266_names_and_the_pure_guard():
    tree = ast.parse((ROOT / "scripts" / "ops" / "rth_guard_check.py").read_text(encoding="utf-8"))
    used = {(n.module, a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
            and (n.module or "").startswith("swingbot") for a in n.names}
    assert used and used <= ALLOWED
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: FAIL — `AttributeError: module 'rth_guard_check' has no attribute 'run'` (and `load_rows`, `check_window`, `main`, `_yf_frame`); the import-contract test already passes (V266-9 imports only allowed names).

- [ ] **Step 3: Append the run, fetch and CLI**

Append to the end of `scripts/ops/rth_guard_check.py` (after `summarise`):

```python
def load_rows(path: Path) -> list[dict]:
    """The checkpoint's rows, last row per (ticker, source); a cut line is skipped."""
    if not path.exists():
        return []
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and "ticker" in row and "source" in row:
            rows[(row["ticker"], row["source"])] = row
    return list(rows.values())


def finished_pairs(rows: list[dict]) -> set[tuple[str, str]]:
    return {(r["ticker"], r["source"]) for r in rows
            if not any(u["reason"] == FETCH_FAILED for u in r["unchecked"])}


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _alpaca_eligible(ticker: str) -> bool:
    from swingbot.core.marketdata.providers.base import is_alpaca_eligible
    return is_alpaca_eligible(ticker)


def _pair(ticker, source, fetch, since, eligible) -> dict:
    if not eligible(ticker):
        return _skip(_row(ticker, source), NOT_ELIGIBLE)
    try:
        daily, bins = fetch(ticker, source)
    except Exception as exc:
        return _skip(_row(ticker, source), FETCH_FAILED, f"{type(exc).__name__}: {exc}")
    return check_ticker(ticker, daily, bins, source=source, since=since)


def run(tickers, sources, out: Path, fetch, *, since=None, eligible=None, log=print) -> list[dict]:
    """Check every unfinished (ticker, source) pair, appending each row as it
    finishes; returns the checkpoint's rows."""
    eligible = eligible or _alpaca_eligible
    done = finished_pairs(load_rows(out))
    todo = [(t, s) for t in tickers for s in sources if (t, s) not in done]
    for i, (ticker, source) in enumerate(todo, 1):
        row = _pair(ticker, source, fetch, since, eligible)
        _append(out, row)
        log(f"[{i}/{len(todo)} {100 * i // len(todo)}%] {ticker} {source}: "
            f"checked {row['checked']}, held {len(row['held'])}, unexplained {len(row['unexplained'])}")
    return load_rows(out)


def check_window(now, days: int, since: dt.date | None) -> tuple[dt.date, dt.date]:
    """(start, end) New York dates: end = the last completed regular session."""
    end = last_regular_close(now).astimezone(US_MARKET_TZ).date()
    start = end - dt.timedelta(days=days)
    return (max(start, since) if since else start), end


def _utc(day: dt.date, t: dt.time = dt.time(0, 0)) -> dt.datetime:
    return dt.datetime.combine(day, t, tzinfo=US_MARKET_TZ).astimezone(dt.timezone.utc)


def _bins_frame(raw):
    if raw is None or raw.empty:
        return None
    return raw.rename(columns=str.capitalize)[list(rth_guard.FIELDS)].astype("float64")


def _yf_frame(frame):
    if frame is None or frame.empty:
        return None
    if isinstance(frame.columns, pd.MultiIndex):
        frame = frame.copy()
        frame.columns = frame.columns.get_level_values(0)
    out = frame[list(rth_guard.FIELDS)].astype("float64")
    idx = pd.DatetimeIndex(out.index)
    out.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    out.index.name = "Date"
    return out


def make_fetch(provider, start: dt.date, end: dt.date):
    """fetch(ticker, source) -> (daily, bins) over start..end; bins reach back
    to 20:00 the evening before ``start`` (the trade_date window)."""
    from alpaca.data.enums import Adjustment
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    from swingbot.core.marketdata import yf_safe
    from swingbot.core.marketdata.providers.base import to_yf_daily
    half_hour = TimeFrame(30, TimeFrameUnit.Minute)
    lo, hi = _utc(start), _utc(end + dt.timedelta(days=1))
    bins_lo = _utc(start - dt.timedelta(days=1), _EVENING)

    def alpaca_daily(ticker):
        raw = provider._bars([ticker], TimeFrame.Day, lo, hi, adjustment=Adjustment.ALL).get(ticker)
        return None if raw is None or raw.empty else to_yf_daily(raw)

    def yf_daily(ticker):
        return _yf_frame(yf_safe.download(
            ticker, start=start.isoformat(), end=(end + dt.timedelta(days=1)).isoformat(),
            interval="1d", auto_adjust=False, progress=False, threads=False))

    daily_of = {"alpaca": (alpaca_daily, Adjustment.ALL), "yfinance": (yf_daily, Adjustment.SPLIT)}

    def fetch(ticker, source):
        get_daily, adjustment = daily_of[source]
        raw = provider._bars([ticker], half_hour, bins_lo, hi, adjustment=adjustment).get(ticker)
        daily = get_daily(ticker)
        return (None if daily is None else daily.loc[:pd.Timestamp(end)]), _bins_frame(raw)
    return fetch


def _provider():
    from swingbot import config
    from swingbot.core.marketdata.providers.alpaca_provider import AlpacaProvider
    if not config.ALPACA_API_KEY_ID:
        raise SystemExit("ALPACA_API_KEY_ID is not set")
    return AlpacaProvider(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY,
                          config.ALPACA_DATA_FEED_LIVE)


def _tickers(arg: str | None) -> list[str]:
    if arg:
        return [t.strip().upper() for t in arg.split(",") if t.strip()]
    from swingbot.core.marketdata.watchlist import load_watchlist
    return load_watchlist()


def _parse(argv):
    from swingbot.core.marketdata.providers.alpaca_provider import INTRADAY_DAYS
    ap = argparse.ArgumentParser(description="v266 RTH guard control measurement")
    ap.add_argument("--tickers", help="comma list (default: the watchlist)")
    ap.add_argument("--days", type=int, default=INTRADAY_DAYS)
    ap.add_argument("--since", type=dt.date.fromisoformat)
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--summary", type=Path)
    args = ap.parse_args(argv)
    args.sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    bad = [s for s in args.sources if s not in SOURCES]
    if bad:
        ap.error(f"unknown source(s) {bad}; expected {SOURCES}")
    return args


def main(argv=None, *, fetch=None, now=None) -> int:
    args = _parse(argv)
    start, end = check_window(now, args.days, args.since)
    tickers = _tickers(args.tickers)
    fetch = fetch or make_fetch(_provider(), start, end)
    summary = summarise(run(tickers, args.sources, args.out, fetch, since=args.since))
    summary.update(window=[start.isoformat(), end.isoformat()], tickers=len(tickers))
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(f"window {start}..{end}: {'CLEAN' if summary['clean'] else 'HELD'}")
    for source, s in summary["sources"].items():
        print(f"  {source}: {s['pairs']} pairs, {s['checked']} days checked, "
              f"{s['held']['days']} held days {s['held']['fields']}, "
              f"{s['unexplained']['days']} unexplained days {s['unexplained']['fields']}")
    return 0 if summary["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_guard_check.py`
Expected: PASS (24 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax, complexity and a usage smoke**

Run: `python -m py_compile scripts/ops/rth_guard_check.py && python scripts/dev/complexity_gate.py && python scripts/ops/rth_guard_check.py --help`
Expected: no output from `py_compile`; no gate regression (largest function `check_ticker`, radon complexity 10; `load_rows`, 7); `--help` lists `--tickers --days --since --sources --out --summary`. No network call is made here: the live run is V266-10.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rth_guard_check.py tests/scripts/test_rth_guard_check.py
git commit -m "feat(v266): rth_guard_check -- checkpointed run, matched-adjustment fetch, CLI"
```

### Task V266-10: Pre-launch control run: zero held, unexplained counts recorded

**Model:** sonnet — an operational run with a two-row decision table and no code change.

**Deadline:** before **2026-12-06 21:00 New York = 2026-12-07 02:00 UTC** (the first overnight session). Runs **locally** with `.env`'s Alpaca keys (index Handoff, controller decision 2026-12-04), not inside the production container; production is touched read-only, once, for the watchlist.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (new `### Control run, pre-launch` subsection at the end of the existing `## Results`, directly above `## Sources`)
- Not committed: `logs/v266-control/` (gitignored: tickers, rows, summary, run log)

**Interfaces:**
- Consumes: the `scripts/ops/rth_guard_check.py` CLI and its summary JSON (per source `held` and `unexplained`, each `{days, tickers, fields, bucketing, field_windows, last}`; V266-9, V266-9b); `rth_guard.attribute_bar`, `ATTRIBUTION_SPANS` (V266-7b).
- Produces: the pre-launch verdict V266-12 waits for: case A (zero held) unblocks V266-12; case B returns `BLOCKED:` (a guard bug) and V266-12 waits. No code value changes in either case.

**What this run can and cannot show.** The guard holds a field only when
prints outside its baseline window explain the discrepancy (spec § 3, amended
at b2c6642c and 3de27ff8). Before launch no 20:00-04:00 print exists, so nothing should be
held: a clean run shows only that the guard does not false-alarm; the first
post-launch run (V266-22) is the real test. Unexplained fields are expected
(official open and close, volume the bins exclude) and are recorded, never a
reason to stop.

**Plan-time evidence (plan amendment smoke, 2026-12-04, not a substitute for this run):**
8 tickers (SPY, AAPL, QQQ, MSFT, NVDA, IWM, TSLA, GLD), Alpaca only,
2026-11-13..2026-12-03, 112 days checked, under the attribution rules: **0 held
days**; 11 unexplained days: Volume on 10 (AAPL, MSFT, IWM, GLD, 2.1-4.4 %
above the 04:00-20:00 sum) and High on 1 (NVDA 2026-11-17). The official opens
(MSFT, TSLA) lie inside the 09:30 bin and are clean. Expect **case A**.

- [ ] **Step 1: Check the deadline and the preconditions**

Run from the plan worktree's root:

```bash
date -u +%Y-%m-%dT%H:%MZ
git log --oneline -5 -- scripts/ops/rth_guard_check.py swingbot/core/marketdata/rth_guard.py
python -c "from swingbot import config; print(bool(config.ALPACA_API_KEY_ID), bool(config.ALPACA_API_SECRET_KEY))"
```

Expected: a time before `2026-12-07T02:00Z`; the V266-7, V266-7b, V266-9 and
V266-9b commits listed; `True True` (the worktree has no `.env`; `config`
falls back to `load_dotenv()`, which finds the main checkout's; only booleans
are printed, never a value). Past the deadline, or `False` anywhere: stop and
return `BLOCKED:` with the line that failed.

- [ ] **Step 2: Read the production watchlist (read-only)**

`scripts/ops/ssh-hetzner.sh` is uncommitted, so call the main checkout's copy:

```bash
mkdir -p logs/v266-control
printf '%s\n' 'from swingbot.core.marketdata.watchlist import load_watchlist' 'print(",".join(load_watchlist()))' \
  | bash /e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" \
  | tail -n 1 > logs/v266-control/tickers.txt
tr ',' '\n' < logs/v266-control/tickers.txt | grep -c .
```

Expected: one comma-separated line; the count is the production watchlist
size (non-zero). Zero or an error: stop, `BLOCKED:` with the error.

- [ ] **Step 3: Smoke the script on two tickers**

```bash
python scripts/ops/rth_guard_check.py --tickers SPY,AAPL --days 10 \
  --out logs/v266-control/smoke.jsonl --summary logs/v266-control/smoke.json; echo "exit $?"
```

Expected: a `window <start>..<end>: CLEAN` (or `HELD`) line, two source lines
(`... held days {...}, ... unexplained days {...}`) and `exit 0` (`exit 1` =
a held field: go on, Step 6 decides). A traceback, or every row
`fetch-failed` with an auth error: stop, `BLOCKED:`.

- [ ] **Step 4: Full run (background, checkpointed)**

Start it with `run_in_background: true` and wait for the exit notification
(no polling):

```bash
python scripts/ops/rth_guard_check.py --tickers "$(cat logs/v266-control/tickers.txt)" \
  --out logs/v266-control/rows.jsonl --summary logs/v266-control/summary.json \
  > logs/v266-control/run.log 2>&1; echo "exit $?" >> logs/v266-control/run.log
```

Then `tail -n 4 logs/v266-control/run.log`. Interrupted, or rows left
`fetch-failed` (an Alpaca hiccup, a yfinance `BudgetDeferred`): run the same
command again; finished pairs are skipped and failed ones retried. yfinance
rows still `fetch-failed` after one retry are recorded as such in Results;
they never block this task.

- [ ] **Step 5: Read the verdict figures**

```bash
python - <<'EOF'
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts/ops")
import rth_guard_check as chk
s = json.loads(Path("logs/v266-control/summary.json").read_text())
print("window", s["window"], "tickers", s["tickers"], "clean", s["clean"])
for src, v in s["sources"].items():
    print(src, "pairs", v["pairs"], "checked", v["checked"], "non_trading", v["non_trading_dates"],
          "unchecked", v["unchecked"])
    for kind in ("held", "unexplained"):
        k = v[kind]
        print(f"  {kind}: days {k['days']}, tickers {len(k['tickers'])}, fields {k['fields']}, "
              f"windows {k['field_windows']}, last {k['last']}")
for r in chk.load_rows(Path("logs/v266-control/rows.jsonl")):
    for m in r["held"]:
        print("HELD", r["source"], r["ticker"], m["date"], m["fields"], m["field_windows"])
EOF
```

- [ ] **Step 6: Decide by the table (the `alpaca` source alone decides)**

| Case | Condition on the `alpaca` line | Action |
|---|---|---|
| A | `held: days 0` | the guard does not false-alarm; Steps 7 and 8; report done |
| B | `held: days` > 0 | a guard bug (nothing can be explained by 20:00-04:00 prints before launch); Steps 7 and 8, then return `BLOCKED:` with every `HELD` line |

Unexplained counts never change the case, whatever their size. The `yfinance`
line never changes the case either (the write-path guard screens `alpaca-all`
only, Handoff); its figures go to Results for V266-22's router decision. Do
not tune a tolerance, a span or `VOLUME_HOLD_PCT` here: a case B fix changes
`rth_guard` (V266-7b) and is the controller's call.

- [ ] **Step 7: Write the spec's Results**

Render the table from `summary.json`:

```bash
python - <<'EOF'
import json
from pathlib import Path
s = json.loads(Path("logs/v266-control/summary.json").read_text())
print("| Source | Pairs | Days checked | Held days | Held fields | Unexplained days | Unexplained tickers | Unexplained fields | Unexplained per-field windows | Non-trading rows | Unchecked |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
for src, v in s["sources"].items():
    h, u = v["held"], v["unexplained"]
    print(f"| {src} | {v['pairs']} | {v['checked']} | {h['days']} | {h['fields']} | {u['days']} | "
          f"{len(u['tickers'])} | {u['fields']} | {u['field_windows']} | {v['non_trading_dates']} | {v['unchecked']} |")
EOF
```

The spec already has a `## Results` section (the control paragraph and the
second smoke). Add this subsection at its end, directly above the
`## Sources` heading, filling each `<...>` from Steps 1-6:

```markdown
### Control run, pre-launch (V266-10, <YYYY-MM-DD HH:MM> UTC)

Run locally from the plan worktree with `.env`'s Alpaca keys, loaded inside
the script and never printed (controller decision 2026-12-04: copying files
into the production container is not read-only access, and the market data
is the same from either machine). Tickers: the production watchlist, read
through `scripts/ops/ssh-hetzner.sh` (<N> symbols). Window <start>..<end>
New York (`INTRADAY_DAYS`), judged as the guard judges (`rth_guard.attribute_bar`).
`alpaca` = SIP dailies vs 30-minute bins, both `Adjustment.ALL`; `yfinance` =
`auto_adjust=False` dailies vs bins at `Adjustment.SPLIT`. Rows:
`logs/v266-control/rows.jsonl` (local, not committed).

<the rendered table>

**Verdict (case <A|B>):** <the sentence for the case, below>

**yfinance:** <held days> held, <unexplained days>/<checked> unexplained,
fields <fields>; input to V266-22's router decision, never to the guard.
```

Verdict sentence per case, with the run's figures:
- A: "No Alpaca field was held on <checked> checked days: the guard does not false-alarm before launch. <n> days carry unexplained fields (<fields>), logged and counted in production, never held; they are the pre-launch baseline V266-22 compares against."
- B: "<n> Alpaca days had a held field before launch (<fields>), which no 20:00-04:00 print can explain: a guard bug. Returned to the controller before V266-12."

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
git commit -m "docs(v266): pre-launch control run results -- case <A|B>, <n> held, <m> unexplained days"
```

Report: the case, the `alpaca` and `yfinance` lines from Step 5. **Case B
reports `BLOCKED:`** with every `HELD` line: the controller fixes the guard
before V266-12 starts.

