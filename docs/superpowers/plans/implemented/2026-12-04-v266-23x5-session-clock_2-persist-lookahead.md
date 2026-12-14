# v266 — One 23/5 session clock, part 2: persist rule and the lookahead cut

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V266-3..V266-5: the daily cache persists bar D only after D's regular
close plus `SIP_DELAY` (instead of "dated before the calendar today"), and
the scan's `completed_frame` drops every bar dated after the last completed
regular close, which closes the 00:00-09:30 New York window in which a
D+1-dated bar of partial overnight prints reached the strategies. V266-5 pins
the cut with a truncation parity test against a replay of the frame cut at D.

Neither task depends on part 1: both use the existing
`session.last_regular_close` (holiday- and early-close-aware), and the cut is
independent of `SESSION_MODEL`.

# Phase 1 — Pre-launch: persist rule and lookahead

### Task V266-3: Persist rule: shared `SIP_DELAY`, `last_persistable`, `write_daily(now=)`

**Model:** opus — the one writer of both daily caches; a wrong cut silently persists a partial bar, and the `today`/`now` contract below is what V266-3b, V266-12 and V266-14 build on.

Split for size: this task adds the rule and the writer's `now=`; V266-3b
threads `now` through `delta_update`/`full_refetch` (the production callers).
After this task alone every existing caller still passes `today=` and keeps
the old cut, so the tree is green and behaviour is unchanged in production.

**Files:**
- Modify: `swingbot/core/marketdata/providers/base.py` (add `SIP_DELAY` below the `SOURCE_*` constants)
- Modify: `swingbot/core/marketdata/providers/alpaca_provider.py` (drop the local `SIP_DELAY = timedelta(minutes=16)` at line 20; import it from `base`)
- Modify: `swingbot/core/marketdata/daily_delta.py` (imports; module docstring `write` rule; `_today_ny` :91; `_next_meta` :244; `write_daily` :269)
- Create: `tests/marketdata/test_persist_rule.py` (suite `market-data`; `tests/marketdata/` is already in it, no `suites.toml` edit)

**Interfaces:**
- Consumes: `session.last_regular_close(now=None) -> dt.datetime` (exists, `swingbot/core/market/session.py:261`; UTC-aware result, holiday- and early-close-aware, a naive `now` read as New York); `base.NY` (exists).
- Produces (final; `scripts/data/fetch_alpaca_history.py:41` and `scripts/data/alpaca_history/update.py:24` keep importing `alpaca_provider.SIP_DELAY`):
  - `base.SIP_DELAY = timedelta(minutes=16)`; `alpaca_provider.SIP_DELAY is base.SIP_DELAY`.
  - `daily_delta._utc_now() -> datetime` — the module clock (tests pin it); `_today_ny()` now reads it.
  - `daily_delta._clock(today: date | None, now: datetime | None) -> tuple[date, datetime | None]` — `now` given → `(today or now's New York date, aware now)` (naive `now` = New York); `today` alone → `(today, None)`; neither → `(_utc_now()'s New York date, _utc_now())`. V266-3b calls it.
  - `daily_delta.last_persistable(*, now: datetime | None = None, today: date | None = None) -> date` — `now` given: the New York date of `session.last_regular_close(now - SIP_DELAY)`; `today` alone: `today - 1 day`; neither: the module clock.
  - `daily_delta.write_daily(ticker, fresh, *, basis, full, today=None, now: datetime | None = None, anchor_checked=None)` — persists bars dated `<= last_persistable`; `_next_meta(..., vendor=None, through: date | None = None)` cuts `last_verified` at the same date.

- [ ] **Step 1: Write the failing test**

Create `tests/marketdata/test_persist_rule.py` (V266-3b appends its `delta_update`/`full_refetch` cases to this file):

```python
"""v266 V266-3/3b: the daily cache persists bar D only after D's regular close
plus SIP_DELAY (early close included), never "dated before the calendar
today". `today=` alone keeps the old rule, so every pre-v266 test still runs
under the cut it was written for."""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import alpaca_provider, base
from tests.marketdata.daily_fakes import Market

ET = session.US_MARKET_TZ
T0, T1 = date(2026, 9, 30), date(2026, 10, 16)     # T1: Friday, the fake market's last bar


def _et(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ET)


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "DELTA_WINDOW_MAX_DAYS", 30)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(dd, "basis_for", lambda t: dd.BASIS_ALPACA)
    data_store.clear_normalized_frame_cache()


def _last_cached(ticker="AAPL"):
    return dd.read_daily(ticker, dd.BASIS_ALPACA).index.max()


def _frame_through(day: date, n: int = 60) -> pd.DataFrame:
    """The fake market's last `n` bars re-dated onto the NYSE sessions ending on `day`."""
    days = session.nyse_calendar().sessions(day - timedelta(days=120), day)[-n:]
    frame = Market().frame(dd.BASIS_ALPACA, T1).iloc[-n:].copy()
    frame.index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    frame.attrs["source"] = base.SOURCE_ALPACA
    return frame


def test_sip_delay_is_shared_by_base_and_the_alpaca_provider():
    assert base.SIP_DELAY == timedelta(minutes=16)
    assert alpaca_provider.SIP_DELAY is base.SIP_DELAY


@pytest.mark.parametrize("now, through", [
    (_et(2026, 10, 15, 22), date(2026, 10, 15)),          # 22:00 on D-1: bar D refused
    (_et(2026, 10, 16, 2), date(2026, 10, 15)),           # overnight prints dated D
    (_et(2026, 10, 16, 15), date(2026, 10, 15)),          # inside D's session
    (_et(2026, 10, 16, 16, 15), date(2026, 10, 15)),      # close + 15 min: SIP still delayed
    (_et(2026, 10, 16, 16, 16), date(2026, 10, 16)),      # close + SIP_DELAY: bar D persists
    (_et(2026, 10, 17, 12), date(2026, 10, 16)),          # Saturday
    (_et(2026, 10, 19, 8), date(2026, 10, 16)),           # Monday pre-market
    (_et(2026, 11, 26, 12), date(2026, 11, 25)),          # Thanksgiving (holiday)
    (_et(2026, 11, 27, 13, 15), date(2026, 11, 25)),      # early close + 15 min
    (_et(2026, 11, 27, 13, 16), date(2026, 11, 27)),      # early close + SIP_DELAY
    (datetime(2026, 10, 16, 20, 16, tzinfo=timezone.utc), date(2026, 10, 16)),  # UTC clock, 16:16 EDT
])
def test_last_persistable_follows_the_regular_close_plus_sip_delay(now, through):
    assert dd.last_persistable(now=now) == through


@pytest.mark.parametrize("today, through", [
    (date(2026, 10, 16), date(2026, 10, 15)),
    (date(2026, 10, 19), date(2026, 10, 18)),             # the old calendar rule, unchanged
])
def test_today_alone_keeps_the_old_before_today_rule(today, through):
    assert dd.last_persistable(today=today) == through


def test_now_wins_over_today():
    assert dd.last_persistable(now=_et(2026, 10, 16, 16, 30), today=date(2026, 10, 16)) == date(2026, 10, 16)


def test_no_argument_reads_the_module_clock(monkeypatch):
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 16, 30).astimezone(timezone.utc))
    assert dd.last_persistable() == date(2026, 10, 16)
    assert dd._today_ny() == date(2026, 10, 16)


@pytest.mark.parametrize("now, last", [
    (_et(2026, 10, 15, 22), "2026-10-15"),                # refuses bar D at 22:00 on D-1
    (_et(2026, 10, 16, 15), "2026-10-15"),                # refuses bar D at 15:00 on D
    (_et(2026, 10, 16, 16, 30), "2026-10-16"),            # accepts it after close + SIP_DELAY
])
def test_write_daily_cuts_at_the_persistable_bar(now, last):
    fresh = Market().frame(dd.BASIS_ALPACA, T1)           # holds a bar dated 2026-10-16
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=now)
    assert out.index.max() == pd.Timestamp(last) == _last_cached()
    meta = dd.read_meta("AAPL", dd.BASIS_ALPACA)
    assert meta.last_verified == last
    assert meta.last_full_fetch == now.date().isoformat()   # today = the New York date of `now`


@pytest.mark.parametrize("now, last", [
    (_et(2026, 11, 27, 12), "2026-11-25"),                # before the 13:00 close: half-day bar held
    (_et(2026, 11, 27, 13, 20), "2026-11-27"),            # after the early close + SIP_DELAY
])
def test_write_daily_honours_the_early_close(now, last):
    dd.write_daily("AAPL", _frame_through(date(2026, 11, 27)), basis=dd.BASIS_ALPACA, full=True, now=now)
    assert _last_cached() == pd.Timestamp(last)


@pytest.mark.parametrize("now", [_et(2026, 10, 14, 9, 30), _et(2026, 10, 15, 12), _et(2026, 10, 16, 15, 59)])
def test_now_and_today_paths_agree_inside_the_regular_session(now):
    fresh = Market().frame(dd.BASIS_ALPACA, T1)
    by_now = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=now)
    by_today = dd.write_daily("MSFT", fresh, basis=dd.BASIS_ALPACA, full=True, today=now.date())
    pd.testing.assert_frame_equal(by_now, by_today)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) == dd.read_meta("MSFT", dd.BASIS_ALPACA)


def test_write_daily_without_a_clock_runs_the_close_based_rule(monkeypatch):
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 16, 30).astimezone(timezone.utc))
    dd.write_daily("AAPL", Market().frame(dd.BASIS_ALPACA, T1), basis=dd.BASIS_ALPACA, full=True)
    assert _last_cached() == pd.Timestamp("2026-10-16")
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_full_fetch == "2026-10-16"


def test_a_naive_now_is_read_as_new_york():
    fresh = Market().frame(dd.BASIS_ALPACA, T1)
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=datetime(2026, 10, 16, 16, 30))
    assert _last_cached() == pd.Timestamp("2026-10-16")
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_full_fetch == "2026-10-16"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py`
Expected: FAIL — `AttributeError` on `base.SIP_DELAY` and `dd.last_persistable`; the `write_daily(..., now=...)` cases fail with `TypeError: ... unexpected keyword argument 'now'`.

- [ ] **Step 3: Move `SIP_DELAY` to `base.py`**

In `swingbot/core/marketdata/providers/base.py`, add `from datetime import timedelta` after `import re`, and directly below the `SOURCE_SPOT_SCALED = "spot-scaled"` line add:

```python
#: v106/v266: the free SIP tape is delayed; a bar is requested, and a daily bar
#: persisted, only once it is this old. Shared by the Alpaca provider (request
#: end clamp) and daily_delta's persist rule (bar D after D's close + SIP_DELAY).
SIP_DELAY = timedelta(minutes=16)
```

In `swingbot/core/marketdata/providers/alpaca_provider.py`, delete the line `SIP_DELAY = timedelta(minutes=16)` (line 20) and widen the `base` import so the name stays importable from this module:

```python
from swingbot.core.marketdata.providers.base import (
    NY, SIP_DELAY, to_alpaca_symbol, to_yf_daily, to_yf_hourly)
```

`timedelta` stays imported in `alpaca_provider.py` (other helpers use it).

- [ ] **Step 4: Add the clock and `last_persistable` to `daily_delta.py`**

Imports: change `from datetime import date, datetime, timedelta` to `from datetime import date, datetime, timedelta, timezone`; add `from swingbot.core.market import session` directly after `from swingbot import config`; widen the base import to:

```python
from swingbot.core.marketdata.providers.base import (
    NY, SIP_DELAY, SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_YF, is_alpaca_eligible)
```

(`session` imports only `swingbot.config`, so there is no import cycle.)

Replace `_today_ny` (line 91) with:

```python
def _utc_now() -> datetime:
    """The module clock; tests pin this one name."""
    return datetime.now(timezone.utc)


def _today_ny() -> date:
    return _utc_now().astimezone(NY).date()


def _clock(today: date | None, now: datetime | None) -> tuple[date, datetime | None]:
    """(today, now) for one call. `now` given: today defaults to its New York
    date (a naive `now` is New York time, as in session.py). `today` alone:
    (today, None), the pre-v266 "dated before today" rule. Neither: the module
    clock, so production runs the close-based rule."""
    if now is not None:
        now = now if now.tzinfo is not None else now.replace(tzinfo=NY)
        return (today or now.astimezone(NY).date()), now
    if today is not None:
        return today, None
    now = _utc_now()
    return now.astimezone(NY).date(), now


def last_persistable(*, now: datetime | None = None, today: date | None = None) -> date:
    """v266: the newest bar date the daily cache may persist. With `now`: the New
    York date of the last regular close (early close included, holidays
    skipped) at least SIP_DELAY old, so bar D persists only once D's closing
    prints are on the delayed tape, and never while overnight prints dated D
    are still arriving. With `today` alone: the day before `today` (the
    pre-v266 rule). Neither: the module clock."""
    if now is None and today is not None:
        return today - timedelta(days=1)
    now = now if now is not None else _utc_now()
    return session.last_regular_close(now - SIP_DELAY).astimezone(NY).date()
```

In the module docstring, replace the `write` rule lines

```text
  write    only bars dated before today; a union (merge_adjusted for a delta,
           _union_full for a full fetch), never shallower than the file.
```

with

```text
  write    only bars dated on or before last_persistable: bar D once D's
           regular close (early close included) is SIP_DELAY old (v266); with
           only `today` given, bars dated before today. A union (merge_adjusted
           for a delta, _union_full for a full fetch), never shallower than the file.
```

- [ ] **Step 5: Cut the writer and its sidecar at `last_persistable`**

`_next_meta` (line 244) gains a trailing keyword and its cut (the rest of the function is unchanged):

```python
def _next_meta(prev: DailyMeta | None, merged: pd.DataFrame, basis: str, full: bool,
               today: date, anchor_checked: str | None,
               vendor: pd.DataFrame | None = None, through: date | None = None) -> DailyMeta | None:
    cut = through if through is not None else today - timedelta(days=1)
    closed = merged[merged.index <= pd.Timestamp(cut)]
    last_verified = closed.index.max().date().isoformat() if not closed.empty else None
```

`write_daily` (line 269) becomes:

```python
def write_daily(ticker: str, fresh: pd.DataFrame, *, basis: str, full: bool,
                today: date | None = None, now: datetime | None = None,
                anchor_checked: str | None = None) -> pd.DataFrame | None:
    """The one writer of both daily caches. Persists `fresh`'s bars dated on or
    before last_persistable (v266: after their regular close + SIP_DELAY when
    `now` is given or read from the clock; before `today` when only `today` is
    given) as a union with the file, under the key's lease, then the sidecar.
    Returns the persisted frame."""
    data_store.refuse_spot_write(ticker)
    _check_source(ticker, fresh, basis)
    today, now = _clock(today, now)
    through = last_persistable(now=now, today=today)
    closed = _ohlcv(fresh)
    closed = closed[closed.index <= pd.Timestamp(through)]
    if closed.empty and not full:
        return read_daily(ticker, basis)
    with layer.lease(DataKind.DAILY_BARS, ticker, asker=Asker.BACKGROUND,
                     deadline_s=_LEASE_DEADLINE_S) as held:
        if not held:
            counters.warn_fail_open("daily-write", RuntimeError("lease not held"))
        existing = read_daily(ticker, basis)
        if full:
            merged = _union_full(existing, closed, ticker)
        else:
            merged = merge_adjusted(existing, closed, ticker, "daily", data_store._align_tz)
        if merged is None or merged.empty:
            return existing
        data_store.atomic_write_csv(merged, cache_file(ticker, basis))
        meta = _next_meta(read_meta(ticker, basis), merged, basis, full, today, anchor_checked,
                          vendor=closed, through=through)
        if meta is not None:
            _write_meta(ticker, basis, meta)
    return merged
```

`_apply_delta`, `_write_full`, `delta_update` and `full_refetch` are V266-3b's;
leave them untouched here (they pass `today=`, so the old cut still holds for them).

- [ ] **Step 6: Run the tests to verify they pass, with the writer's existing tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py tests/marketdata/test_daily_delta.py tests/marketdata/test_daily_delta_parity.py tests/scanning/test_crawl_delta_path.py`
Expected: PASS, 0 failed.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py tests/history_store/test_update.py`
Expected: PASS (`ap.SIP_DELAY` and `cli.SIP_DELAY` still resolve through the re-export).

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/daily_delta.py swingbot/core/marketdata/providers/base.py swingbot/core/marketdata/providers/alpaca_provider.py scripts/data/fetch_alpaca_history.py scripts/data/alpaca_history/update.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`write_daily` gains no branch; `_clock` is 4).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/providers/base.py swingbot/core/marketdata/providers/alpaca_provider.py swingbot/core/marketdata/daily_delta.py tests/marketdata/test_persist_rule.py
git commit -m "feat(v266): last_persistable and write_daily(now=) -- bar D after its close plus SIP_DELAY"
```

### Task V266-3b: Persist rule in `delta_update` and `full_refetch` (`now=` through the splice)

**Model:** opus — the production entry points switch to the close-based cut; `now` threads through five private helpers, and two existing fixtures that pinned only `_today_ny` must be re-pinned or they silently run on the wall clock.

Second half of V266-3 (split for size). After this task the scan
(`scanning/fetch.py:454`) and the stop monitor (`plan_manager.py:513`), which
pass neither `today` nor `now`, persist bar D only after D's close plus
`SIP_DELAY`.

**Files:**
- Modify: `swingbot/core/marketdata/daily_delta.py` (`_apply_delta` :449, `_splice_warm` :465, `_write_full` :496, `_full_basis` :504, `_delta_basis` :535, `delta_update` :548, `full_refetch` :565 — line numbers before V266-3's insertions; find them by name)
- Modify: `tests/marketdata/test_persist_rule.py` (append the entry-point cases)
- Modify: `tests/marketdata/test_daily_delta.py` (`test_full_refetch_logs_anchor_drift` :185 pins `_utc_now` instead of `_today_ny`)
- Modify: `tests/scanning/test_crawl_delta_path.py` (fixture `market` :30 pins `_utc_now` instead of `_today_ny`)

The two existing test edits are not in the ledger row: they pin `dd._today_ny`
alone, which after this task no longer pins the persist cut (`_clock` reads
`_utc_now`). Pinning `_utc_now` at 10:00 New York on their date reproduces
exactly the cut they ran under before (bars dated before that date).

**Interfaces:**
- Consumes (V266-3): `daily_delta._clock(today, now) -> tuple[date, datetime | None]`, `daily_delta.last_persistable(*, now=None, today=None) -> date`, `daily_delta.write_daily(..., today=None, now=None, anchor_checked=None)`, `daily_delta._utc_now()`.
- Produces (final; V266-12 and V266-14 build on these signatures):
  - `delta_update(tickers, *, asker, today=None, now: datetime | None = None, fetch_window=None, fetch_full=None)`
  - `full_refetch(tickers, *, asker, today=None, now: datetime | None = None, fetch_full=None, fetch_window=None)`
  - Private chain, each with a trailing `now: datetime | None = None`: `_apply_delta(ticker, basis, cached, fresh, meta, today, anchor_checked, now=None)`, `_splice_warm(basis, warm, cached, metas, today, fw, now=None)`, `_write_full(ticker, basis, fresh, today, now=None)`, `_full_basis(basis, targets, cached, today, fw, ff, now=None)`, `_delta_basis(basis, group, today, fw, ff, now=None)`.
  - `_with_forming`, `_cold_reason`, `_anchor_closes`, `_mark_anchor_checked` keep `today` only (the forming bar stays keyed on the calendar `today`).

- [ ] **Step 1: Write the failing test**

Append to `tests/marketdata/test_persist_rule.py`, and add
`from swingbot.core.marketdata.shared.kinds import Asker` to its imports
(after the `providers` import):

```python
def _seed(m: Market) -> None:
    window, full = m.providers(T0)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T0, fetch_window=window, fetch_full=full)


@pytest.mark.parametrize("now, last", [
    (_et(2026, 10, 16, 10), "2026-10-15"),
    (_et(2026, 10, 16, 16, 30), "2026-10-16"),
])
def test_delta_update_passes_now_to_the_writer(now, last):
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    got = dd.delta_update(["AAPL"], asker=Asker.SCAN, now=now, fetch_window=window, fetch_full=full)["AAPL"]
    assert _last_cached() == pd.Timestamp(last)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_verified == last
    assert got.index[-1] == pd.Timestamp(T1)              # the forming bar, in memory, keyed on today


def test_a_second_delta_after_the_close_writes_nothing_new():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    now = _et(2026, 10, 16, 16, 30)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=now, fetch_window=window, fetch_full=full)
    before = dd.read_daily("AAPL", dd.BASIS_ALPACA)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 16, 17), fetch_window=window,
                    fetch_full=full)
    pd.testing.assert_frame_equal(dd.read_daily("AAPL", dd.BASIS_ALPACA), before)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_verified == "2026-10-16"


def test_delta_update_without_a_clock_runs_the_close_based_rule(monkeypatch):
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 16, 30).astimezone(timezone.utc))
    dd.delta_update(["AAPL"], asker=Asker.SCAN, fetch_window=window, fetch_full=full)
    assert _last_cached() == pd.Timestamp("2026-10-16")


def test_delta_update_with_today_alone_keeps_the_old_cut():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=window, fetch_full=full)
    assert _last_cached() == pd.Timestamp("2026-10-15")


def test_full_refetch_passes_now_to_the_writer():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    dd.full_refetch(["AAPL"], asker=Asker.BACKGROUND, now=_et(2026, 10, 16, 16, 30),
                    fetch_full=full, fetch_window=window)
    assert _last_cached() == pd.Timestamp("2026-10-16")


def test_a_cold_alpaca_miss_falls_back_to_yfinance_under_the_same_cut():
    m = Market(missing={("full", dd.BASIS_ALPACA)})
    window, full = m.providers(T1)
    got = dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 16, 10),
                          fetch_window=window, fetch_full=full)["AAPL"]
    assert got.attrs["source"] == base.SOURCE_FALLBACK
    assert dd.read_daily("AAPL", dd.BASIS_YF).index.max() == pd.Timestamp("2026-10-15")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py`
Expected: FAIL — the `now=` cases raise `TypeError: delta_update() got an unexpected keyword argument 'now'` (and the same for `full_refetch`); `test_delta_update_without_a_clock_runs_the_close_based_rule` fails with the last cached bar at `2026-10-15`, because `delta_update` still derives `today` and passes `today=` (the old cut). The V266-3 cases and `test_delta_update_with_today_alone_keeps_the_old_cut` pass.

- [ ] **Step 3: Thread `now` through the splice**

In `swingbot/core/marketdata/daily_delta.py`, `_apply_delta` becomes:

```python
def _apply_delta(ticker: str, basis: str, cached: pd.DataFrame, fresh: pd.DataFrame,
                 meta: DailyMeta, today: date, anchor_checked: bool,
                 now: datetime | None = None) -> pd.DataFrame:
    """Write only when the window holds a persistable bar newer than
    last_verified; otherwise only the sidecar, and only when the anchor was checked."""
    idx = fresh.index
    through = last_persistable(now=now, today=today)
    newer = (idx > pd.Timestamp(meta.last_verified)) & (idx <= pd.Timestamp(through))
    stamp = today.isoformat() if anchor_checked else None
    if newer.any():
        persisted = write_daily(ticker, fresh, basis=basis, full=False, today=today, now=now,
                                anchor_checked=stamp)
    else:
        if anchor_checked:
            _mark_anchor_checked(ticker, basis, today)
        persisted = cached
    return _with_forming(persisted, fresh, today)
```

In each of the next four functions only the signature and the one call shown
change (a trailing `now` defaulting to `None`, passed positionally like
`today`); every other line stays as it is:

```python
def _splice_warm(basis: str, warm: list[str], cached: dict, metas: dict, today: date,
                 fw, now: datetime | None = None) -> tuple[dict, dict]:
    ...
        out[t] = _apply_delta(t, basis, cached[t], fresh, metas[t], today, t in anchors, now)


def _write_full(ticker: str, basis: str, fresh: pd.DataFrame, today: date,
                now: datetime | None = None) -> pd.DataFrame:
    before = read_meta(ticker, basis)
    persisted = write_daily(ticker, fresh, basis=basis, full=True, today=today, now=now)
    ...


def _full_basis(basis: str, targets: list[str], cached: dict, today: date, fw, ff,
                now: datetime | None = None) -> dict:
    ...
            out[t] = _write_full(t, basis, fresh, today, now)
    ...
        for t, frame in _delta_basis(BASIS_YF, cold_miss, today, fw, ff, now).items():


def _delta_basis(basis: str, group: list[str], today: date, fw, ff,
                 now: datetime | None = None) -> dict:
    ...
    out, refused = _splice_warm(basis, warm, cached, metas, today, fw, now) if warm else ({}, {})
    ...
        out.update(_full_basis(basis, targets, cached, today, fw, ff, now))
```

- [ ] **Step 4: The two public entry points read the clock once**

```python
def delta_update(tickers, *, asker: Asker, today: date | None = None, now: datetime | None = None,
                 fetch_window=None, fetch_full=None) -> dict[str, pd.DataFrame]:
    """Daily frames for `tickers` (upper-cased keys): each cache brought up to
    date by a proven delta, or a full refetch where the delta is refused.
    `now` (or the module clock when neither `now` nor `today` is given) sets
    the persist cut; `today` keys the window and the in-memory forming bar."""
    fw = fetch_window or provider_window
    ff = fetch_full or provider_full
    today, now = _clock(today, now)
    with router.asker_scope(asker):
        try:
            out = {}
            for basis, group in _by_basis(_plain(tickers)).items():
                out.update(_delta_basis(basis, group, today, fw, ff, now))
            return out
        finally:
            counters.flush()


def full_refetch(tickers, *, asker: Asker, today: date | None = None, now: datetime | None = None,
                 fetch_full=None, fetch_window=None) -> dict[str, pd.DataFrame]:
    """A full refetch of every symbol on its own basis (the weekly re-anchor);
    logs each symbol whose anchor_close moved. `now`/`today` as delta_update."""
    fw = fetch_window or provider_window
    ff = fetch_full or provider_full
    today, now = _clock(today, now)
    with router.asker_scope(asker):
        try:
            out = {}
            for basis, group in _by_basis(_plain(tickers)).items():
                cached = {t: read_daily(t, basis) for t in group}
                out.update(_full_basis(basis, group, cached, today, fw, ff, now))
            return out
        finally:
            counters.flush()
```

- [ ] **Step 5: Re-pin the two fixtures that pinned `_today_ny`**

`tests/marketdata/test_daily_delta.py`: change `from datetime import date` to
`from datetime import date, datetime, timezone`, and in
`test_full_refetch_logs_anchor_drift` replace

```python
    monkeypatch.setattr(dd, "_today_ny", lambda: T0)
```

with

```python
    monkeypatch.setattr(dd, "_utc_now", lambda: datetime(2026, 9, 30, 14, 0, tzinfo=timezone.utc))  # 10:00 ET on T0
```

`tests/scanning/test_crawl_delta_path.py`: change `from datetime import date`
to `from datetime import date, datetime, timezone`, and in the `market`
fixture replace

```python
    monkeypatch.setattr(dd, "_today_ny", lambda: TODAY)
```

with

```python
    monkeypatch.setattr(dd, "_utc_now", lambda: datetime(2026, 10, 16, 14, 0, tzinfo=timezone.utc))  # 10:00 ET on TODAY
```

(`fetch.py:465` calls `daily_delta._today_ny()`, which reads the pinned
`_utc_now` since V266-3, so the crawl's stale-before date is still `TODAY`'s.)

- [ ] **Step 6: Run the tests to verify they pass, with every caller's tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py tests/marketdata/test_daily_delta.py tests/marketdata/test_daily_delta_parity.py tests/scanning/test_crawl_delta_path.py`
Expected: PASS, 0 failed.

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/daily_delta.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (no branch added to any changed function).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/daily_delta.py tests/marketdata/test_persist_rule.py tests/marketdata/test_daily_delta.py tests/scanning/test_crawl_delta_path.py
git commit -m "feat(v266): delta_update and full_refetch persist on the close-based cut"
```

### Task V266-4: `completed_frame` drops every bar after the last completed regular close

**Model:** opus — a NO-LOOKAHEAD predicate shared by every live signal, gate and sizing call site (`strategy_pass`, `analyze`, `plan_manager`, `compression_context`, `short_reference`, `short_candidates`, `rejection_recorder`); a wrong cut either leaks the next session or hides a completed bar.

**Files:**
- Modify: `swingbot/core/scanning/strategy_pass.py` (import at line 30; `completed_frame` :33-39)
- Create: `tests/scanning/test_completed_frame_trade_date.py` (suite of `tests/scanning/`, already registered; no `suites.toml` edit)
- Modify: `tests/regime/test_regime_calendar.py` (`test_a_half_day_bar_counts_as_completed_after_the_early_close` :69-74 pins the old half-day drop; it flips)
- Modify: `swingbot/core/scanning/regime_calendar.py` (module docstring lines 9-12 describe the old helper; text only)

The last two files are not in the ledger row: the test pins the old
behaviour this task removes (with the new predicate patched in, it was the
only failure seen in a partial run over `tests/scanning`, `tests/regime`,
`tests/market`, `tests/backtesting` and `tests/planning`; Step 5 runs every
caller's test file), and the docstring
would otherwise state the opposite of the code.

**Interfaces:**
- Consumes: `session.last_regular_close(now=None) -> dt.datetime` (exists, `session.py:261`; UTC-aware, holiday-aware, a half-day closes at 13:00; a naive `now` is New York); `session.US_MARKET_TZ` (exists).
- Produces (final; V266-5 pins it): `completed_frame(df: pd.DataFrame, now) -> pd.DataFrame` — same signature; keeps the leading rows dated `<=` the New York date of `last_regular_close(now)`, drops every trailing row after it (not just one); returns `df` itself when nothing is dropped and `df` unchanged when it is `None` or empty. Independent of `SESSION_MODEL`. Equals `regime_calendar.cut_completed(df, now)` on a sorted index.

Why: `daily_delta._with_forming` (:401) attaches, in memory, every provider
bar dated on or after the calendar today. Under the 23/5 tape a bar dated
D+1 holds partial overnight prints from 21:00 on D. The old rule dropped a
today-dated last bar only while `is_regular_session(now)`, so between 00:00
and 09:30 on D+1 (and on weekends, for a stray bar) that bar reached the
strategies: lookahead into the next session. Inside the regular session the
new rule equals the old one; it differs outside it, and on a half-day after
13:00, where the completed bar is now kept (as `regime_calendar` already does).

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_completed_frame_trade_date.py`:

```python
"""v266 V266-4: completed_frame keeps only bars dated on or before the last
completed regular close. Under 23/5 the in-memory forming bar can be dated
D+1 from 21:00 on D; the old "today's bar, 09:30-16:00 only" rule let it
through between 00:00 and 09:30 on D+1 (lookahead into the next session).
November 2026: Mon 11-23 = D, Tue 11-24 = D+1, Thu 11-26 Thanksgiving,
Fri 11-27 closes at 13:00."""
import datetime as dt
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.scanning import regime_calendar as rc
from swingbot.core.scanning import strategy_pass as sp

ET = session.US_MARKET_TZ
D, D1, D2 = date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 25)


def _et(month, day, hour, minute=0):
    return dt.datetime(2026, month, day, hour, minute, tzinfo=ET)


def _frame(end: date, extra: tuple = (), tz=None) -> pd.DataFrame:
    """NYSE sessions 2026-09-01..end, then `extra` dates (forming or stray bars)."""
    days = session.nyse_calendar().sessions(date(2026, 9, 1), end) + list(extra)
    index = pd.DatetimeIndex([pd.Timestamp(d) for d in days], name="Date")
    if tz:
        index = index.tz_localize(tz)
    closes = [100.0 + i for i in range(len(index))]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [1e6] * len(index)}, index=index)


def _old_completed(df, now):
    """The pre-v266 predicate, kept here only to pin RTH parity."""
    if df.index[-1].date().isoformat() == session.session_date(now) and session.is_regular_session(now):
        return df.iloc[:-1]
    return df


def _last(df) -> date:
    return df.index[-1].date()


@pytest.mark.parametrize("frame_end, extra, now, last", [
    (D, (D1,), _et(11, 23, 22), D),               # 22:00 on D: overnight bar dated D+1 dropped
    (D, (D1,), _et(11, 24, 2), D),                # 02:00 on D+1: the old rule kept it (lookahead)
    (D, (D1,), _et(11, 24, 8), D),                # 08:00 on D+1, pre-market
    (D, (D1,), _et(11, 24, 11), D),               # in D+1's session: forming bar dropped (as before)
    (D1, (), _et(11, 24, 16), D1),                # at D+1's close: completed
    (D1, (), _et(11, 24, 16, 30), D1),            # after the close
    (D, (D1, D2), _et(11, 24, 2), D),             # every trailing bar after D goes, not just one
    (date(2026, 11, 27), (), _et(11, 27, 14), date(2026, 11, 27)),   # half-day, after 13:00: kept
    (date(2026, 11, 27), (), _et(11, 27, 12), date(2026, 11, 25)),   # half-day, before 13:00
    (date(2026, 11, 20), (date(2026, 11, 23),), _et(11, 22, 21, 30), date(2026, 11, 20)),  # Sunday open
    (date(2026, 11, 20), (date(2026, 11, 21),), _et(11, 21, 12), date(2026, 11, 20)),      # stray Saturday
    (date(2026, 11, 25), (date(2026, 11, 26),), _et(11, 26, 12), date(2026, 11, 25)),      # on the holiday
])
def test_completed_frame_cuts_at_the_last_regular_close(frame_end, extra, now, last):
    df = _frame(frame_end, extra)
    out = sp.completed_frame(df, now)
    assert _last(out) == last
    pd.testing.assert_frame_equal(out, df.loc[pd.DatetimeIndex(df.index).date <= last])
    pd.testing.assert_frame_equal(out, rc.cut_completed(df, now))


@pytest.mark.parametrize("model", ["23x5", "rth"])
def test_the_cut_ignores_session_model(monkeypatch, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model, raising=False)
    assert _last(sp.completed_frame(_frame(D, (D1,)), _et(11, 24, 2))) == D


@pytest.mark.parametrize("now", [_et(11, 23, 9, 30), _et(11, 23, 12), _et(11, 23, 15, 59),
                                 _et(11, 24, 9, 30), _et(11, 24, 15, 59)])
@pytest.mark.parametrize("frame_end", [date(2026, 11, 20), D, D1])
def test_inside_the_regular_session_the_cut_equals_the_old_rule(now, frame_end):
    df = _frame(frame_end)
    df = df[pd.DatetimeIndex(df.index).date <= now.date()]
    pd.testing.assert_frame_equal(sp.completed_frame(df, now), _old_completed(df, now))


def test_nothing_dropped_returns_the_same_object():
    df = _frame(D)
    assert sp.completed_frame(df, _et(11, 23, 17)) is df


@pytest.mark.parametrize("df", [None, pd.DataFrame({"Close": []})])
def test_nothing_to_cut_is_returned_unchanged(df):
    assert sp.completed_frame(df, _et(11, 24, 2)) is df


def test_a_tz_aware_index_is_cut_by_its_wall_date():
    naive, aware = _frame(D, (D1,)), _frame(D, (D1,), tz="UTC")
    now = _et(11, 24, 2)
    assert list(sp.completed_frame(aware, now).index.date) == list(sp.completed_frame(naive, now).index.date)


def test_a_utc_clock_is_read_in_new_york():
    now = dt.datetime(2026, 11, 24, 7, 0, tzinfo=dt.timezone.utc)      # 02:00 ET on D+1
    assert _last(sp.completed_frame(_frame(D, (D1,)), now)) == D
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_completed_frame_trade_date.py`
Expected: FAIL — the 22:00/02:00/08:00, Sunday-open, stray-Saturday, half-day-after-13:00 and two-trailing-bar cases (the old rule keeps a bar dated after the last close outside the session, drops at most one bar, and drops the half-day bar until 16:00) , `test_the_cut_ignores_session_model` and `test_a_utc_clock_is_read_in_new_york`; the in-session, holiday, RTH parity, identity and empty cases pass.

- [ ] **Step 3: Replace the predicate**

In `swingbot/core/scanning/strategy_pass.py`, change line 30

```python
from swingbot.core.market.session import is_regular_session, session_date
```

to

```python
from swingbot.core.market.session import US_MARKET_TZ, last_regular_close
```

(`is_regular_session` and `session_date` have no other use in this module.)
Replace `completed_frame` (lines 33-39) with:

```python
def completed_frame(df: pd.DataFrame, now) -> pd.DataFrame:
    """Only bars dated on or before the last completed regular close (v266).

    The scan's frame may end in in-memory forming bars: daily_delta._with_forming
    attaches every provider bar dated on or after the calendar today, and under
    the 23/5 tape a bar dated the NEXT trade date holds partial overnight prints
    from 21:00. Every trailing bar dated after the New York date of
    session.last_regular_close(now) is dropped (holiday-aware; a half-day
    completes at 13:00). Inside the regular session this equals the pre-v266
    rule (drop today's bar); outside it the old rule kept a bar dated after the
    last close (lookahead). Independent of SESSION_MODEL. Returns `df` itself
    when nothing is dropped."""
    if df is None or len(df) == 0:
        return df
    last = last_regular_close(now).astimezone(US_MARKET_TZ).date()
    dates = pd.DatetimeIndex(df.index).date
    keep = len(df)
    while keep and dates[keep - 1] > last:
        keep -= 1
    return df if keep == len(df) else df.iloc[:keep]
```

- [ ] **Step 4: Flip the one test that pinned the old half-day drop**

In `tests/regime/test_regime_calendar.py`, replace the body of
`test_a_half_day_bar_counts_as_completed_after_the_early_close`:

```python
def test_a_half_day_bar_counts_as_completed_after_the_early_close():
    df = _frame(date(2026, 11, 27))
    now = _et(11, 27, 14)
    pd.testing.assert_frame_equal(rc.cut_completed(df, now), df)
    # v266: completed_frame applies the same cut, so it keeps the half-day bar too
    pd.testing.assert_frame_equal(completed_frame(df, now), df)
```

In `swingbot/core/scanning/regime_calendar.py`, replace the docstring lines

```text
cut_completed keeps only bars dated on or before s. It does not call
strategy_pass.completed_frame: that helper is weekday 09:30-16:00 only, so
between 13:00 and 16:00 on a half-day it would drop the session's completed
bar. On a regular day the two cuts agree (tests/regime/test_regime_calendar.py).
```

with

```text
cut_completed keeps only bars dated on or before s. Since v266
strategy_pass.completed_frame applies the same cut (last_regular_close), so
the two agree everywhere, half-days included
(tests/regime/test_regime_calendar.py, tests/scanning/test_completed_frame_trade_date.py).
```

- [ ] **Step 5: Run the tests to verify they pass, with every caller's tests**

Run: `python scripts/dev/testrun.py file tests/scanning/test_completed_frame_trade_date.py tests/regime/test_regime_calendar.py tests/scanning/test_strategy_pass_frame.py tests/market/test_compression_short_entry.py tests/backtesting/test_headroom_parity.py tests/backtesting/test_pullback_dryup_parity.py`
Expected: PASS, 0 failed.

Run: `python scripts/dev/testrun.py file tests/scanning/test_v245_scan_one_golden.py tests/planning/test_plan_manager_structure_exit.py tests/scanning/test_horizon_scenarios_atr_band.py tests/scanning/test_risk_notice_snapshot.py`
Expected: PASS, 0 failed.

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/scanning/strategy_pass.py swingbot/core/scanning/regime_calendar.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`completed_frame` is 4).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/strategy_pass.py swingbot/core/scanning/regime_calendar.py tests/scanning/test_completed_frame_trade_date.py tests/regime/test_regime_calendar.py
git commit -m "fix(v266): completed_frame drops every bar after the last regular close (overnight lookahead)"
```

### Task V266-5: Truncation parity: overnight-era scans equal a replay cut at D

**Model:** opus — a NO-LOOKAHEAD parity proof across the live call order (`_with_forming` → `market_context.attach` → `completed_frame` → `strategy_signals` / `run_strategy_pass`); a failure here is a real leak to report, never a test to loosen.

**Files:**
- Create: `tests/scanning/test_overnight_truncation_parity.py` (suite of `tests/scanning/`, already registered; no `suites.toml` edit)

Test-only task: it pins V266-4's predicate through the real live call order
and proves the replay side never calls `completed_frame`. Where the live
scan gets each piece: the stock and SPY frames come from
`daily_delta._with_forming` (via `scanning/fetch.py`), `scan_run.py:797`
attaches SPY context to the **raw** frame before any cut, and
`strategy_pass.run_strategy_pass` (:351) cuts with `completed_frame` and asks
`strategy_signals` with the raw SPY frame. The replay reads the same frame
cut at D (`backtest_scenarios`/`strategy_engine` index bar t; no caller of
`completed_frame` under `swingbot/core/backtesting/`).

**Interfaces:**
- Consumes: `strategy_pass.completed_frame(df, now)` (V266-4); `strategy_pass.strategy_signals(df_completed, horizon_key, *, spy_df) -> list[tuple[str, str]]` (exists, :50); `strategy_pass.run_strategy_pass(tickers, fresh_data, *, now, horizons, spy_df, regimes, rs_combined_of, mode, live_allow, trade_log, plan_store, ...)` (exists, :335; `regimes=None` skips the regime lookup); `strategy_pass._emit_signal`, `strategy_pass._shadow_step`, `strategy_pass.swallowed` (module names, patched); `daily_delta._with_forming(persisted, provider_frame, today) -> pd.DataFrame` (exists, :401); `market_context.attach(df, *, spy_df)` (exists, `swingbot/core/market/market_context.py:88`); `session.nyse_calendar().sessions(start, end) -> list[date]` (exists); `tests.scanning.test_engine_v2_plans._structured_df()` (exists, 180 bars with real level structure); `tests.helpers.make_ohlcv(closes, *, start=..., spread=..., volume=...)` (exists).
- Produces: nothing consumed later.

- [ ] **Step 1: Write the test**

Create `tests/scanning/test_overnight_truncation_parity.py`:

```python
"""v266 V266-5: truncation parity (NO-LOOKAHEAD). A scan at 22:00 on D, at
02:00 and 08:00 on D+1 (pre-market), and after an early close, each fed the
frame daily_delta._with_forming builds from a provider frame that already
holds a D+1-dated partial overnight bar, sees exactly the bars, the SPY
context and the signals of a replay of the frame cut at D. A failure here is
a lookahead leak: report it, never loosen the test."""
import datetime as dt
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import market_context, session
from swingbot.core.marketdata import daily_delta as dd
from swingbot.core.scanning import strategy_pass as sp
from tests.helpers import make_ohlcv
from tests.scanning.test_engine_v2_plans import _structured_df

ET = session.US_MARKET_TZ
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
HORIZON_KEYS = ("2w", "4w", "3m")
REPO = Path(__file__).resolve().parents[2]

#: (D: last completed session, D+1: the next trade date, the scan instant)
CASES = [
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 23, 22, 0, tzinfo=ET), id="22:00-on-D"),
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 24, 2, 0, tzinfo=ET), id="02:00-on-D+1"),
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 24, 8, 0, tzinfo=ET), id="08:00-on-D+1"),
    pytest.param(date(2026, 11, 27), date(2026, 11, 30), dt.datetime(2026, 11, 27, 14, 0, tzinfo=ET), id="early-close"),
]


def _on_sessions(values: pd.DataFrame, end: date) -> pd.DataFrame:
    """`values` re-dated onto the NYSE sessions ending on `end` (no holiday rows)."""
    days = session.nyse_calendar().sessions(date(2025, 1, 2), end)[-len(values):]
    out = values[OHLCV].iloc[-len(days):].astype("float64").copy()
    out.index = pd.DatetimeIndex([pd.Timestamp(d) for d in days], name="Date")
    out.attrs = {}
    return out


def _stock(end: date) -> pd.DataFrame:
    return _on_sessions(_structured_df(), end)


def _spy(end: date) -> pd.DataFrame:
    closes = 400.0 * np.cumprod(np.full(180, 1.0005))
    return _on_sessions(make_ohlcv(list(closes), spread=0.006), end)


def _partial(frame: pd.DataFrame, day: date) -> pd.DataFrame:
    """A D+1-dated bar of partial overnight prints, far outside the frame's range:
    if it reached a level, an indicator or the SPY context, the result would move."""
    last = float(frame["Close"].iloc[-1])
    return pd.DataFrame({"Open": [last], "High": [last * 1.2], "Low": [last * 0.8],
                         "Close": [last * 1.15], "Volume": [5e6]},
                        index=pd.DatetimeIndex([pd.Timestamp(day)], name="Date"))


def _live(persisted: pd.DataFrame, nxt: date, now: dt.datetime) -> pd.DataFrame:
    """What the scan is handed: _with_forming over the persisted bars and a provider
    frame that ends in the partial D+1 bar, keyed on the calendar today."""
    provider = pd.concat([persisted, _partial(persisted, nxt)])
    provider.attrs["source"] = "alpaca"
    return dd._with_forming(persisted, provider, now.astimezone(ET).date())


def _old_completed(df, now):
    """The pre-v266 predicate, kept here only to show where it leaked."""
    if df.index[-1].date().isoformat() == session.session_date(now) and session.is_regular_session(now):
        return df.iloc[:-1]
    return df


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_fixture_really_hands_the_scan_a_d_plus_1_bar(d, nxt, now):
    live = _live(_stock(d), nxt, now)
    assert live.index[-1] == pd.Timestamp(nxt)
    assert live.index[-2] == pd.Timestamp(d)


@pytest.mark.parametrize("d, nxt, now", CASES[1:3])
def test_the_old_rule_leaked_the_partial_bar_before_the_open(d, nxt, now):
    assert _old_completed(_live(_stock(d), nxt, now), now).index[-1] == pd.Timestamp(nxt)


@pytest.mark.parametrize("model", ["23x5", "rth"])
@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_completed_live_frame_is_the_replay_frame(monkeypatch, d, nxt, now, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model, raising=False)
    replay = _stock(d)
    pd.testing.assert_frame_equal(sp.completed_frame(_live(replay, nxt, now), now), replay)


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_context_attached_before_the_cut_equals_the_replay_context(d, nxt, now):
    """scan_run attaches SPY context to the raw frame, then the pass cuts it."""
    stock, spy = _stock(d), _spy(d)
    live = sp.completed_frame(market_context.attach(_live(stock, nxt, now), spy_df=_live(spy, nxt, now)), now)
    replay = market_context.attach(stock, spy_df=spy)
    pd.testing.assert_frame_equal(live, replay)


@pytest.mark.parametrize("horizon", HORIZON_KEYS)
@pytest.mark.parametrize("d, nxt, now", CASES)
def test_live_signals_equal_the_replay_signals(d, nxt, now, horizon):
    """The real entry rules over the live inputs (cut stock, raw SPY) and the replay inputs."""
    stock, spy = _stock(d), _spy(d)
    live = sp.strategy_signals(sp.completed_frame(_live(stock, nxt, now), now), horizon,
                               spy_df=_live(spy, nxt, now))
    replay = sp.strategy_signals(stock, horizon, spy_df=spy)
    assert live == replay


def _pass_emits(monkeypatch, frame: pd.DataFrame, spy: pd.DataFrame, now: dt.datetime) -> list:
    seen = []
    monkeypatch.setattr(sp, "_emit_signal", lambda result, df, **kw: seen.append(
        (kw["strategy"], kw["direction"], kw["horizon"], kw["bar_date"], len(df), df.index[-1])))
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    # A probe signal on every horizon: the real rules fire nothing on this fixture's
    # last bar, and an empty list on both sides would prove nothing.
    monkeypatch.setattr(sp, "strategy_signals", lambda df, horizon, *, spy_df: [("Probe", "bullish")])
    monkeypatch.setattr(sp, "swallowed", lambda *a, **k: pytest.fail(f"strategy pass swallowed: {a[2:]}"))
    sp.run_strategy_pass(["T"], {"T": frame}, now=now, horizons=list(HORIZON_KEYS), spy_df=spy,
                         regimes=None, rs_combined_of=lambda t: None, mode="shadow",
                         live_allow=set(), trade_log=None, plan_store=None)
    return seen


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_strategy_pass_emits_what_a_replay_at_d_emits(monkeypatch, d, nxt, now):
    """run_strategy_pass cuts the raw frame itself; every emit must sit on bar D."""
    stock, spy = _stock(d), _spy(d)
    after_close = dt.datetime(d.year, d.month, d.day, 17, 0, tzinfo=ET)    # replay: D is complete, nothing later exists
    live = _pass_emits(monkeypatch, _live(stock, nxt, now), _live(spy, nxt, now), now)
    replay = _pass_emits(monkeypatch, stock, spy, after_close)
    assert live == replay
    assert len(live) == len(HORIZON_KEYS)
    assert all(bar_date == d.isoformat() and last == pd.Timestamp(d) for _, _, _, bar_date, _, last in live)


def test_replay_never_calls_completed_frame():
    """The replay indexes bar t of a frame cut at t; it never needs the live cut."""
    hits = [str(p.relative_to(REPO)) for p in (REPO / "swingbot" / "core" / "backtesting").rglob("*.py")
            if "completed_frame" in p.read_text(encoding="utf-8")]
    assert hits == []
```

- [ ] **Step 2: Run the test**

Run: `python scripts/dev/testrun.py file tests/scanning/test_overnight_truncation_parity.py`
Expected: PASS, 0 failed (V266-4 is merged first: Parallelisation names the edge).

If any parity case fails, **stop and report it** (`BLOCKED:` with the case id
and the first differing column or signal). Do not change the fixture or the
assertion. A failing `test_context_attached_before_the_cut...` or
`test_live_signals...` while `test_the_completed_live_frame_is_the_replay_frame`
passes means the SPY context reads past its own row (a second leak through
`market_context`), which is outside this task's files.

- [ ] **Step 3: Prove the test bites**

`test_the_old_rule_leaked_the_partial_bar_before_the_open` already shows the
old predicate keeps the D+1 bar at 02:00 and 08:00. Check the parity tests
themselves catch a leak by running them once with the cut disabled. Apply this
throwaway edit, run, and revert:

```bash
python - <<'EOF'
import pathlib
p = pathlib.Path("swingbot/core/scanning/strategy_pass.py")
s = p.read_text(encoding="utf-8")
p.write_text(s.replace("    while keep and dates[keep - 1] > last:", "    while False and dates[keep - 1] > last:"), encoding="utf-8")
EOF
python scripts/dev/testrun.py file tests/scanning/test_overnight_truncation_parity.py
git checkout -- swingbot/core/scanning/strategy_pass.py
```

Expected: the middle command FAILS `test_the_completed_live_frame_is_the_replay_frame`, `test_context_attached_before_the_cut_equals_the_replay_context` and `test_the_strategy_pass_emits_what_a_replay_at_d_emits` for every case (the pass emits on bar D+1); `git diff --stat swingbot/core/scanning/strategy_pass.py` afterwards prints nothing.

- [ ] **Step 4: Run the neighbouring parity tests**

Run: `python scripts/dev/testrun.py file tests/scanning/test_overnight_truncation_parity.py tests/scanning/test_completed_frame_trade_date.py tests/backtesting/test_headroom_parity.py`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add tests/scanning/test_overnight_truncation_parity.py
git commit -m "test(v266): overnight-era scans equal a replay cut at D (truncation parity)"
```

