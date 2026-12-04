# v266 — One 23/5 session clock, RTH-only daily bars — Part 3: provider dating, guard rules, 30-minute bins

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch, ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff live there and bind every task below.

Tasks V266-6..V266-8. V266-6 makes the Alpaca provider drop daily rows dated
on a non-trading day (the Sunday bar the 21:00 open creates) and judge print
freshness by `session.is_market_live`. V266-7 creates the pure guard rules in
`swingbot/core/marketdata/rth_guard.py` (rebuild a day's bar from 30-minute
bins with the closing cross, compare each field in the window today's SIP
daily bar is measured to use, bucket a mismatch).
V266-8 serves all-session 30-minute bins from the provider and the router and
adds `screen_new_bars`, which part 5 (V266-12) calls inside `write_daily`.

Consumed from earlier parts: `session.is_market_live(now)` (V266-2, part 1);
`base.SIP_DELAY` imported by `alpaca_provider` (V266-3, part 2) — after V266-3
the provider's import block reads
`from swingbot.core.marketdata.providers.base import (NY, SIP_DELAY, to_alpaca_symbol, to_yf_daily, to_yf_hourly)`;
the code below only adds names to that block.

All tests here live in `tests/marketdata/` (suite `market-data`); no new test
directory, so `tests/suites.toml` is untouched.

---

# Phase 1 — pre-launch set (provider and guard core)

### Task V266-6: Alpaca provider: drop non-trading-dated daily rows, live tape by `is_market_live`

**Model:** sonnet — two small provider edits with a fixed contract, but existing parametrized verdict tables flip under the new default and must be re-pinned exactly.

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_provider.py` (`_tape_is_live` at line 78; new `_trading_days_only` and `_daily_frames` directly below it; `daily_bars` line 115, `daily_bars_between` line 120; `_price_verdict` docstring)
- Modify: `tests/marketdata/test_alpaca_provider.py` (import `config`; pin two existing tests to `SESSION_MODEL=rth`; new dating and 23x5 verdict tests)
- Modify: `tests/marketdata/test_providers_base.py` (pin `to_yf_daily` keeping a Sunday row)

**Interfaces:**
- Consumes: `session.is_market_live(now: datetime | None = None) -> bool` (V266-2); `session.NYSE_HOLIDAYS` (exists, `session.py:120`); `config.SESSION_MODEL` (V266-1, monkeypatched in tests); `base.to_yf_daily` (unchanged).
- Produces:
  - `alpaca_provider._trading_days_only(df: pd.DataFrame) -> pd.DataFrame` — naive `Date` index in, only the rows dated on a trading day (`weekday < 5 and date not in NYSE_HOLIDAYS`, the `is_tape_open` rule) out; empty in, empty out.
  - `alpaca_provider._daily_frames(raw: dict) -> dict` — `{ticker: to_yf_daily(df)}` with `_trading_days_only` applied and tickers whose frame ends up empty removed. Both `daily_bars` and `daily_bars_between` return through it (part 6, V266-13, adds the rebuild branch next to it).
  - `alpaca_provider._tape_is_live(now)` returns `session.is_market_live(now)`: under `SESSION_MODEL=23x5` an old print in the night session (21:00-04:00) is an old print (re-asked from yfinance), in `pause` (20:00-21:00) the last print is served; under `rth` the verdicts are exactly today's.

**Why here, not in `to_yf_daily`:** the v162 training store
(`scripts/data/alpaca_history/fetch.py:29`, `_CONVERTERS["daily"]`) converts
with `to_yf_daily`; its output must stay byte-identical (Global Constraints,
Dating). The Handoff supersedes the spec's Tests line "`to_yf_daily` drops a
Sunday-dated row": the provider drops it, `to_yf_daily` keeps it, and this
task tests both.

- [ ] **Step 1: Write the failing provider tests**

In `tests/marketdata/test_alpaca_provider.py`, add `from swingbot import config` below the existing `import pytest` line, then append at the end of the file:

```python


#: --- v266: non-trading-dated daily rows never leave the provider ------------------
#: Alpaca stamps a daily bar 04:00Z (EDT) / 05:00Z (EST) = 00:00 New York. Under
#: 23/5 the Sunday 21:00 open can produce a Sunday-dated bar (Monday's overnight
#: prints); Thanksgiving 2026-11-26 is a full holiday.

def _daily_rows(symbol, stamps):
    return {symbol: [{"t": t, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 100}
                     for t in stamps]}


_WEEK = ("2026-09-24T04:00:00Z",      # Thu
         "2026-09-25T04:00:00Z",      # Fri
         "2026-09-27T04:00:00Z")      # Sun -- overnight prints dated by calendar


def test_daily_bars_drops_a_sunday_dated_row_and_keeps_friday():
    out = _prov(FakeClient(bars=_daily_rows("AAPL", _WEEK))).daily_bars(["AAPL"], "1y")
    assert list(out["AAPL"].index) == [pd.Timestamp("2026-09-24"), pd.Timestamp("2026-09-25")]
    assert out["AAPL"].index.name == "Date"


def test_daily_bars_between_drops_a_sunday_dated_row():
    from datetime import date
    out = _prov(FakeClient(bars=_daily_rows("AAPL", _WEEK))).daily_bars_between(
        ["AAPL"], date(2026, 9, 24), date(2026, 9, 28))
    assert list(out["AAPL"].index) == [pd.Timestamp("2026-09-24"), pd.Timestamp("2026-09-25")]


def test_daily_bars_drops_a_holiday_dated_row():
    stamps = ("2026-11-25T05:00:00Z", "2026-11-26T05:00:00Z", "2026-11-27T05:00:00Z")
    out = _prov(FakeClient(bars=_daily_rows("AAPL", stamps))).daily_bars(["AAPL"], "1y")
    assert list(out["AAPL"].index) == [pd.Timestamp("2026-11-25"), pd.Timestamp("2026-11-27")]


def test_a_symbol_with_only_a_sunday_row_is_absent():
    bars = {**_barset(["AAPL"]), **_daily_rows("MSFT", ("2026-09-27T04:00:00Z",))}
    out = _prov(FakeClient(bars=bars)).daily_bars(["AAPL", "MSFT"], "1y")
    assert set(out) == {"AAPL"}


def test_trading_days_only_keeps_values_and_handles_empty():
    idx = pd.DatetimeIndex(["2026-09-25", "2026-09-26", "2026-09-28"], name="Date")
    df = pd.DataFrame({"Close": [1.0, 2.0, 3.0]}, index=idx)
    kept = ap._trading_days_only(df)
    assert list(kept.index) == [pd.Timestamp("2026-09-25"), pd.Timestamp("2026-09-28")]
    assert list(kept["Close"]) == [1.0, 3.0]
    empty = ap._trading_days_only(df.iloc[0:0])
    assert empty.empty and list(empty.columns) == ["Close"]


#: --- v266: liveness follows the phase clock ------------------------------------------
#: From 2026-11-01 ET is UTC-5. Tue 2026-11-10 / Wed 2026-11-11 are full sessions
#: (Veterans Day is not an NYSE holiday); Wed 2026-11-25 is the eve of
#: Thanksgiving (full holiday Thu 2026-11-26); Fri 2026-11-27 closes at 13:00.

@pytest.mark.parametrize("now, expected", [
    (_utc(2026, 11, 10, 8, 59), _OLD),     # 03:59 ET Tue, overnight session (dated Tue)
    (_utc(2026, 11, 10, 9, 0), _OLD),      # 04:00 ET, pre-market
    (_utc(2026, 11, 10, 14, 30), _MISS),   # 09:30 ET, regular session
    (_utc(2026, 11, 10, 21, 0), _OLD),     # 16:00 ET, after-hours
    (_utc(2026, 11, 11, 0, 59), _OLD),     # 19:59 ET
    (_utc(2026, 11, 11, 1, 0), _HIT),      # 20:00 ET, maintenance pause
    (_utc(2026, 11, 11, 1, 59), _HIT),     # 20:59 ET, still pause
    (_utc(2026, 11, 11, 2, 0), _OLD),      # 21:00 ET, overnight (dated Wed)
    (_utc(2026, 11, 11, 7, 0), _OLD),      # 02:00 ET Wed, overnight
    (_utc(2026, 11, 14, 2, 0), _HIT),      # Fri 21:00 ET, week closed
    (_utc(2026, 11, 16, 1, 59), _HIT),     # Sun 20:59 ET, closed
    (_utc(2026, 11, 16, 2, 0), _OLD),      # Sun 21:00 ET, overnight (dated Mon)
    (_utc(2026, 11, 26, 1, 0), _HIT),      # Wed 20:00 ET before Thanksgiving: closed
    (_utc(2026, 11, 26, 2, 0), _HIT),      # Wed 21:00 ET before Thanksgiving: closed
    (_utc(2026, 11, 27, 2, 0), _OLD),      # Thanksgiving 21:00 ET, overnight (dated Fri)
    (_utc(2026, 11, 27, 18, 30), _OLD),    # 13:30 ET on the early-close day, after-hours
    (_utc(2026, 11, 26, 17, 0), _HIT),     # 12:00 ET on a full holiday
])
def test_price_verdict_for_an_hour_old_trade_under_23x5(now, expected, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    prov = ap.AlpacaProvider("k", "s", "iex", client=FakeClient(), now=lambda: now)
    snap = _snap(190.0, now - pd.Timedelta(hours=1))
    assert prov._price_verdict(snap, now, 300) == expected


def test_latest_quotes_overnight_old_print_is_a_miss_under_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    mon_night = datetime(2026, 11, 9, 7, 0, tzinfo=timezone.utc)         # 02:00 ET, night session
    q = _at(mon_night, 10)
    assert q.price is None and q.trade_at is None        # router re-asks yfinance
    assert q.quote_at == mon_night


def test_tape_is_live_is_the_phase_clock(monkeypatch):
    seen = []
    monkeypatch.setattr(ap.session, "is_market_live", lambda now: seen.append(now) or True)
    now = _utc(2026, 11, 10, 8, 0)
    assert ap._tape_is_live(now) is True and seen == [now]
```

`_utc`, `_HIT`, `_OLD`, `_MISS`, `_snap`, `_at`, `_qsnap` and `_barset` already
exist in the file (defined above it, around lines 7-300); the appended block
sits after all of them.

- [ ] **Step 2: Pin the two existing pre-v266 verdict tests to `SESSION_MODEL=rth`**

Both tests encode today's clock, where 20:00-04:00 has no tape. Under the new
default (`23x5`) the night session is live, so they would flip. Under `rth`
they must hold unchanged: that is the spec's "rth reproduces today" proof for
the provider. Edit only the signature and add one line each.

Replace

```python
def test_latest_quotes_overnight_old_print_is_kept():
    mon_night = datetime(2026, 11, 9, 7, 0, tzinfo=timezone.utc)         # 02:00 ET, no tape
    assert _at(mon_night, 10).price == 190.0
```

with

```python
def test_latest_quotes_overnight_old_print_is_kept(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")                   # pre-v266 clock
    mon_night = datetime(2026, 11, 9, 7, 0, tzinfo=timezone.utc)         # 02:00 ET, no tape
    assert _at(mon_night, 10).price == 190.0
```

and replace

```python
def test_price_verdict_for_an_hour_old_trade(now, expected):
    prov = ap.AlpacaProvider("k", "s", "iex", client=FakeClient(), now=lambda: now)
```

with

```python
def test_price_verdict_for_an_hour_old_trade(now, expected, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")                   # pre-v266 clock
    prov = ap.AlpacaProvider("k", "s", "iex", client=FakeClient(), now=lambda: now)
```

leaving its parametrize table untouched. Every other existing test in the file
stays as it is: `test_old_trade_ok_outside_session` (Saturday), the
premarket/after-hours tests at 08:46 and 17:30 ET and
`test_price_verdict_fresh_trade_is_a_hit_at_any_time` give the same verdict
under both models.

- [ ] **Step 3: Pin `to_yf_daily` keeping a Sunday row**

Append to `tests/marketdata/test_providers_base.py`:

```python


def test_to_yf_daily_keeps_a_non_trading_dated_row():
    """v266: the provider drops non-trading-dated rows; to_yf_daily, which
    the v162 training store converts with, keeps every row unchanged."""
    idx = pd.DatetimeIndex(["2026-09-25 04:00", "2026-09-27 04:00"], tz="UTC", name="timestamp")
    raw = pd.DataFrame({"open": [1.0, 2.0], "high": [2.0, 3.0], "low": [0.5, 1.5],
                        "close": [1.5, 2.5], "volume": [100.0, 200.0]}, index=idx)
    out = base.to_yf_daily(raw)
    assert list(out.index) == [pd.Timestamp("2026-09-25"), pd.Timestamp("2026-09-27")]
    assert list(out["Close"]) == [1.5, 2.5]
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py`
Expected: FAIL — the three dating tests and `test_a_symbol_with_only_a_sunday_row_is_absent`
keep the Sunday/holiday row, `test_trading_days_only_keeps_values_and_handles_empty`
fails with `AttributeError: module ... has no attribute '_trading_days_only'`,
`test_price_verdict_for_an_hour_old_trade_under_23x5` fails on the 03:59, 21:00,
02:00, Sunday 21:00 and Thanksgiving 21:00 rows (`(190.0, False) != (None, True)`),
`test_latest_quotes_overnight_old_print_is_a_miss_under_23x5` and
`test_tape_is_live_is_the_phase_clock` fail. The two re-pinned tests pass.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_providers_base.py`
Expected: PASS (the new test pins existing behaviour).

- [ ] **Step 5: Implement liveness and dating in the provider**

In `swingbot/core/marketdata/providers/alpaca_provider.py`, replace `_tape_is_live` (lines 78-83) with:

```python
def _tape_is_live(now: datetime) -> bool:
    """A live US session (v266: session.is_market_live -- overnight, pre-market,
    regular, after-hours; holiday aware). Inside it an old IEX print is not
    served: in the regular session it is a miss, in every other live phase an
    old print (v223), both re-asked from yfinance. Outside it (weekend, holiday,
    the 20:00-21:00 pause) the last print IS the latest one. Under
    SESSION_MODEL=rth this is the pre-v266 04:00-20:00 tape."""
    return session.is_market_live(now)


def _trading_days_only(df: pd.DataFrame) -> pd.DataFrame:
    """v266: drop daily rows dated on a non-trading day. A Sunday-dated bar is
    Monday's overnight session bucketed by calendar day; it never reaches a
    consumer. Kept here, not in base.to_yf_daily, whose output the v162
    training store depends on unchanged."""
    idx = pd.DatetimeIndex(df.index)
    holidays = pd.DatetimeIndex(sorted(session.NYSE_HOLIDAYS))
    keep = (idx.weekday < 5) & ~idx.normalize().isin(holidays)
    return df.loc[keep]


def _daily_frames(raw: dict) -> dict:
    """{ticker: yf-shaped daily frame} on trading days only; a ticker left
    with no row is absent, like a ticker Alpaca returned nothing for."""
    frames = {t: _trading_days_only(to_yf_daily(df)) for t, df in raw.items() if not df.empty}
    return {t: df for t, df in frames.items() if not df.empty}
```

Replace the `return` line of `daily_bars` (line 118) and of
`daily_bars_between` (line 127), both currently
`return {t: to_yf_daily(df) for t, df in raw.items() if not df.empty}`, with:

```python
        return _daily_frames(raw)
```

`_price_verdict` keeps its body: it already calls `_tape_is_live(now)` and
keeps `session.is_nyse_regular_session(now)` for the miss-versus-old-print
split. Update its docstring so it stays true; replace

```
        tape is live. An old one while the tape is live is an old print
        outside the NYSE regular session (pre-market, after-hours, the
        afternoon of an early close) and a miss inside it, so a frozen
```

with

```
        session is live. An old one while a session is live is an old print
        outside the NYSE regular session (overnight, pre-market, after-hours,
        the afternoon of an early close) and a miss inside it, so a frozen
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py tests/marketdata/test_providers_base.py tests/marketdata/test_provider_router.py`
Expected: PASS, `0 failed`, `0 xfailed`.

Run: `python scripts/dev/testrun.py file tests/scout/test_live_replay_reconcile.py tests/scout/test_reconcile_raw_bars.py`
Expected: PASS (they fake `daily_bars_between`; the signature is unchanged).

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/providers/alpaca_provider.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (each new function is complexity 1-2).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_provider.py tests/marketdata/test_alpaca_provider.py tests/marketdata/test_providers_base.py
git commit -m "feat(v266): Alpaca provider drops non-trading-dated daily rows and judges prints by is_market_live"
```

### Task V266-7: `rth_guard` core: rebuild, compare, tolerance, bucketing

**Model:** sonnet — a new pure module with every rule fixed by the Global Constraints; the care is in the closing-cross and window arithmetic, which the tests pin bin by bin.

This task carries the rebuild and measurement half of the ledger row; the per-field guard compare (`FIELD_WINDOWS`, `guard_bar`, `close_in_range`, `compare_guard`) is in **V266-7b** directly below (split at 20 KB, never compressed). The module docstring written here already describes both halves.

**Files:**
- Create: `swingbot/core/marketdata/rth_guard.py`
- Create: `tests/marketdata/test_rth_guard.py` (suite `market-data`)

**Interfaces:**
- Consumes (all present at HEAD 353531b3, so `scripts/ops/rth_guard_check.py` in part 4 runs against the deployed image): `session.NYSE_HOLIDAYS`, `session.RTH_OPEN` (09:30), `session.TAPE_OPEN` (04:00), `session.TAPE_CLOSE` (20:00), `session.US_MARKET_TZ`, `session.session_close(d) -> dt.time` (13:00 on early-close days). No V266-2 name (`_is_trading_day`, `session_phase`) is imported here.
- Produces (final, consumed by V266-7b, V266-8b, V266-9, V266-10, V266-12, V266-13, V266-22):
  - Constants `TICK = 0.01`, `PRICE_TOL_PCT = 0.0005`, `VOLUME_TOL_PCT = 0.02`, `WINDOWS = ("rth", "extended", "calendar", "trade_date")`, `FIELDS = ("Open", "High", "Low", "Close", "Volume")`. There is **no** `GUARD_WINDOW` (V266-7b adds the per-field `FIELD_WINDOWS`).
  - `price_tolerance(price: float) -> float` = `max(TICK, PRICE_TOL_PCT * abs(price))`.
  - `rebuild_bar(bins: pd.DataFrame, day: date, *, window: str = "rth") -> dict[str, float] | None` — `bins`: 30-minute bars, tz-aware index (any zone; read on the New York wall clock), yf columns `Open..Volume`, each bin stamped at its start. `None` when the window holds no bin (for `rth`: no bin in 09:30 to the close). Unknown window: `ValueError`.
  - `compare_bar(provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> tuple[str, ...]` — exact compare (every field within tolerance), failing fields in `FIELDS` order, `()` when clean; a NaN on either side fails. Measurement only (bucketing, the check script's per-field windows).
  - `rebuild_frame(bins: pd.DataFrame, *, window: str = "rth") -> pd.DataFrame` — one row per trading day the bins reach, naive `Date` index, columns `FIELDS`, float64, sorted; empty frame with those columns when nothing rebuilds.
  - `bucketing(provider: Mapping[str, float], bins: pd.DataFrame, day: date) -> str` — the first window in `WINDOWS` order whose rebuild compares clean under `compare_bar`, else `"unexplained"`.

**The rules (Global Constraints):**
- `rth`: bins stamped from 09:30 up to and including the bin stamped
  `session_close(day)` (the closing-cross bin). O = Open of the first body bin
  (the 09:30 bin when it exists); C = Open of the close-stamped bin (the cross
  print), else Close of the last earlier bin; H = max(High of the bins before
  the close bin, C); L = min(Low of those bins, C); V = sum of Volume over all
  included bins, close bin included. The close bin's own High/Low are
  after-hours prints and never count.
- `extended` = bins 04:00 <= t < 20:00 of `day`; `calendar` = 00:00 <= t < 24:00
  of `day`; `trade_date` = 20:00 of the previous calendar day <= t < 20:00 of
  `day`. O first Open, H max, L min, C last Close, V sum.
- Tolerance: a price field fails when `abs(provider - rebuilt) > max(0.01, 0.0005 * abs(rebuilt))`;
  Volume fails when `abs(provider - rebuilt) > 0.02 * rebuilt`.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_rth_guard.py`:

```python
"""v266 rth_guard rules: rebuild a day's bar from 30-minute bins (closing cross
included), compare each field of the provider's daily bar in its measured SIP
window, bucket a mismatch."""
from datetime import date

import pandas as pd
import pytest

from swingbot.core.marketdata import rth_guard as g

NY = "America/New_York"
DAY = date(2026, 10, 15)       # Thursday, full session (EDT)
PREV = date(2026, 10, 14)
EARLY = date(2026, 11, 27)     # Friday after Thanksgiving, 13:00 close


def _bins(day=DAY, start="00:00", end="23:30", price=100.0, volume=1000.0):
    idx = pd.date_range(f"{day} {start}", f"{day} {end}", freq="30min", tz=NY)
    return pd.DataFrame({"Open": price, "High": price + 0.5, "Low": price - 0.5,
                         "Close": price, "Volume": volume}, index=idx)


def _ts(hhmm, day=DAY):
    return pd.Timestamp(f"{day} {hhmm}", tz=NY)


def _set(bins, hhmm, day=DAY, **values):
    for field, value in values.items():
        bins.loc[_ts(hhmm, day), field] = value
    return bins


def _two_days():
    return pd.concat([_bins(PREV), _bins(DAY)])


FLAT_RTH = {"Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.0, "Volume": 14000.0}


#: --- rebuild: rth -----------------------------------------------------------------

def test_rth_rebuild_of_a_flat_day_counts_13_body_bins_and_the_cross_bin():
    assert g.rebuild_bar(_bins(), DAY) == FLAT_RTH


def test_rth_close_is_the_cross_print_and_an_extreme_there_counts():
    bins = _set(_bins(), "16:00", Open=103.0, High=104.0, Low=99.0)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Close"] == 103.0 and bar["High"] == 103.0     # 16:00 bin High is after-hours
    assert bar["Low"] == 99.5 and bar["Volume"] == 14000.0
    assert g.compare_bar(dict(bar), bar) == ()                 # a clean bar passes


def test_rth_open_and_low_come_from_the_0930_bin_not_premarket():
    bins = _set(_set(_bins(), "09:30", Open=99.0, Low=98.0), "09:00", Low=90.0)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Open"] == 99.0 and bar["Low"] == 98.0
    provider = {**FLAT_RTH, "Open": 99.0, "Low": 98.0}
    assert g.compare_bar(provider, bar) == ()


def test_rth_without_a_close_bin_takes_the_last_body_close():
    bins = _set(_bins(end="15:30"), "15:30", Close=100.3)
    bar = g.rebuild_bar(bins, DAY)
    assert bar["Close"] == 100.3 and bar["Volume"] == 13000.0


def test_rth_on_an_early_close_day_ends_at_the_1300_cross():
    bins = _set(_set(_bins(EARLY), "13:00", EARLY, Open=101.0), "15:30", EARLY, High=110.0)
    bar = g.rebuild_bar(bins, EARLY)
    assert bar == {"Open": 100.0, "High": 101.0, "Low": 99.5, "Close": 101.0, "Volume": 8000.0}


def test_rebuild_is_none_without_regular_bins_or_any_bins():
    assert g.rebuild_bar(_bins(start="04:00", end="09:00"), DAY) is None
    assert g.rebuild_bar(_bins().iloc[0:0], DAY) is None


def test_rebuild_reads_a_utc_index_on_the_new_york_clock():
    bins = _bins()
    bins.index = bins.index.tz_convert("UTC")
    assert g.rebuild_bar(bins, DAY) == FLAT_RTH


def test_unknown_window_raises():
    with pytest.raises(ValueError):
        g.rebuild_bar(_bins(), DAY, window="session")
    with pytest.raises(ValueError):
        g.rebuild_frame(_bins(), window="session")


#: --- rebuild: measurement windows -----------------------------------------------------

def test_extended_window_is_0400_to_2000():
    bar = g.rebuild_bar(_set(_bins(), "04:00", Open=98.0), DAY, window="extended")
    assert bar["Open"] == 98.0 and bar["Volume"] == 32000.0


def test_calendar_window_is_the_whole_calendar_day():
    bar = g.rebuild_bar(_set(_bins(), "02:00", High=105.0), DAY, window="calendar")
    assert bar["High"] == 105.0 and bar["Volume"] == 48000.0


def test_trade_date_window_starts_at_2000_the_evening_before():
    bins = _set(_two_days(), "22:00", PREV, High=107.0)
    bar = g.rebuild_bar(bins, DAY, window="trade_date")
    assert bar["High"] == 107.0 and bar["Volume"] == 48000.0
    assert g.rebuild_bar(bins, DAY, window="calendar")["High"] == 100.5


#: --- exact compare (measurement) and tolerance ---------------------------------------

def test_price_tolerance_is_a_tick_or_five_basis_points():
    assert g.price_tolerance(10.0) == 0.01
    assert g.price_tolerance(100.0) == pytest.approx(0.05)
    assert g.price_tolerance(-200.0) == pytest.approx(0.1)


@pytest.mark.parametrize("field, value, fails", [
    ("Close", 100.04, False), ("Close", 100.06, True),
    ("Open", 99.96, False), ("Open", 99.94, True),
    ("Volume", 14000.0 * 1.019, False), ("Volume", 14000.0 * 1.021, True),
    ("Volume", 14000.0 * 0.979, True),
    ("Low", float("nan"), True),
])
def test_compare_bar_tolerance(field, value, fails):
    assert g.compare_bar({**FLAT_RTH, field: value}, FLAT_RTH) == ((field,) if fails else ())


#: --- rebuild_frame ---------------------------------------------------------------------

def test_rebuild_frame_rth_has_trading_days_only():
    fri, sun = date(2026, 10, 16), date(2026, 10, 18)
    bins = pd.concat([_bins(fri), _bins(sun, start="21:00", end="23:30")])
    out = g.rebuild_frame(bins)
    assert list(out.index) == [pd.Timestamp(fri)] and out.index.name == "Date"
    assert list(out.columns) == list(g.FIELDS) and out.index.tz is None
    assert out.loc[pd.Timestamp(fri)].to_dict() == FLAT_RTH


def test_rebuild_frame_trade_date_puts_sunday_night_on_monday():
    fri, sun, mon = date(2026, 10, 16), date(2026, 10, 18), date(2026, 10, 19)
    bins = pd.concat([_bins(fri), _bins(sun, start="21:00", end="23:30")])
    out = g.rebuild_frame(bins, window="trade_date")
    assert list(out.index) == [pd.Timestamp(fri), pd.Timestamp(mon)]
    assert out.loc[pd.Timestamp(mon), "Volume"] == 6000.0      # Sunday 21:00-23:30 bins


def test_rebuild_frame_of_nothing_is_an_empty_typed_frame():
    out = g.rebuild_frame(_bins().iloc[0:0])
    assert out.empty and list(out.columns) == list(g.FIELDS) and out.index.name == "Date"


#: --- bucketing -------------------------------------------------------------------------

@pytest.mark.parametrize("window", ["rth", "extended", "calendar", "trade_date"])
def test_bucketing_names_the_window_that_explains_the_provider_bar(window):
    bins = _set(_set(_two_days(), "22:00", PREV, High=107.0), "02:00", High=105.0)
    provider = g.rebuild_bar(bins, DAY, window=window)
    assert g.bucketing(provider, bins, DAY) == window


def test_bucketing_unexplained():
    assert g.bucketing({**FLAT_RTH, "High": 200.0}, _two_days(), DAY) == "unexplained"
```

Why the bucketing table is unambiguous: with the 02:00 High of 105 and the
previous evening's 22:00 High of 107, the four windows give Volume 14000,
32000, 48000, 48000 and High 100.5, 100.5, 105, 107, so exactly one window
matches each provider bar.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.marketdata.rth_guard'`.

- [ ] **Step 3: Create the module**

Create `swingbot/core/marketdata/rth_guard.py`:

```python
"""v266 RTH guard: rebuild a day's bar from 30-minute bins and compare it with
the provider's daily bar, so a daily bar carrying overnight or evening prints
never reaches the alpaca-all cache.

Each field is compared in the window today's SIP daily bar is measured to use
(spec section 3, control run 2026-12-04, FIELD_WINDOWS): Open, High and Low
equal the rth rebuild; Volume equals the extended (04:00-20:00) sum; Close is
the official close, which no bin reproduces, so it only has to lie inside the
reference bar's Low-High range (a leaked evening close is caught when it falls
outside it).

The rth rebuild keeps the bin stamped at the official close (16:00, 13:00 on
an early close): its Open is the closing-cross print, where ETFs often set
their extreme. base.to_yf_hourly drops that bin (between_time 09:30-15:59),
so it is never used here. The windows also serve measurement
(scripts/ops/rth_guard_check.py) and name how a provider bucketed its prints.

This module imports only pandas, the stdlib and session names that exist on
the image deployed before v266, so the check script runs before the deploy.
The fetch and the screen live below the rules (V266-8)."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

import pandas as pd

from swingbot.core.market.session import (
    NYSE_HOLIDAYS, RTH_OPEN, TAPE_CLOSE, TAPE_OPEN, US_MARKET_TZ, session_close)

TICK = 0.01
PRICE_TOL_PCT = 0.0005
VOLUME_TOL_PCT = 0.02
WINDOWS = ("rth", "extended", "calendar", "trade_date")
FIELDS = ("Open", "High", "Low", "Close", "Volume")

_MIDNIGHT = dt.time(0, 0)
#: window -> (start day offset, start time, end day offset, end time), New York
#: wall clock relative to ``day``; start inclusive, end exclusive.
_SPANS = {
    "extended": (0, TAPE_OPEN, 0, TAPE_CLOSE),
    "calendar": (0, _MIDNIGHT, 1, _MIDNIGHT),
    "trade_date": (-1, TAPE_CLOSE, 0, TAPE_CLOSE),
}
#: Wall-clock shift that puts every bin of a window on its day's date when
#: grouping (trade_date: 20:00 the evening before belongs to the next day).
_GROUP_SHIFT = {"trade_date": pd.Timedelta(hours=4)}


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _check_window(window: str) -> None:
    if window not in WINDOWS:
        raise ValueError(f"unknown rth_guard window {window!r}; expected one of {WINDOWS}")


def price_tolerance(price: float) -> float:
    """One tick or 0.05 % of the price, whichever is larger."""
    return max(TICK, PRICE_TOL_PCT * abs(float(price)))


def _wall(bins: pd.DataFrame) -> pd.DatetimeIndex:
    """The bins' stamps as naive New York wall-clock times (DST-safe)."""
    idx = pd.DatetimeIndex(bins.index)
    return idx.tz_convert(US_MARKET_TZ).tz_localize(None) if idx.tz is not None else idx


def _at(day: dt.date, offset: int, t: dt.time) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime.combine(day + dt.timedelta(days=offset), t))


def _ohlcv(frame: pd.DataFrame) -> dict[str, float] | None:
    if frame.empty:
        return None
    return {"Open": float(frame["Open"].iloc[0]), "High": float(frame["High"].max()),
            "Low": float(frame["Low"].min()), "Close": float(frame["Close"].iloc[-1]),
            "Volume": float(frame["Volume"].sum())}


def _rebuild_rth(frame: pd.DataFrame, wall: pd.DatetimeIndex, day: dt.date) -> dict[str, float] | None:
    close_at = _at(day, 0, session_close(day))
    body = frame.loc[(wall >= _at(day, 0, RTH_OPEN)) & (wall < close_at)]
    if body.empty:
        return None
    cross = frame.loc[wall == close_at]
    close = float(cross["Open"].iloc[0]) if not cross.empty else float(body["Close"].iloc[-1])
    return {"Open": float(body["Open"].iloc[0]),
            "High": max(float(body["High"].max()), close),
            "Low": min(float(body["Low"].min()), close),
            "Close": close,
            "Volume": float(body["Volume"].sum()) + float(cross["Volume"].sum())}


def rebuild_bar(bins: pd.DataFrame, day: dt.date, *, window: str = "rth") -> dict[str, float] | None:
    """``day``'s bar rebuilt from 30-minute ``bins`` in ``window``; None when the
    window holds no bin (rth: no bin from 09:30 to the close)."""
    _check_window(window)
    if bins is None or bins.empty:
        return None
    frame = bins.sort_index()
    wall = _wall(frame)
    if window == "rth":
        return _rebuild_rth(frame, wall, day)
    d0, t0, d1, t1 = _SPANS[window]
    return _ohlcv(frame.loc[(wall >= _at(day, d0, t0)) & (wall < _at(day, d1, t1))])


def _off(field: str, provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> bool:
    want, got = float(rebuilt[field]), float(provider[field])
    tol = VOLUME_TOL_PCT * abs(want) if field == "Volume" else price_tolerance(want)
    return not abs(got - want) <= tol          # NaN on either side fails


def compare_bar(provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> tuple[str, ...]:
    """Exact compare: the fields of ``provider`` outside tolerance of ``rebuilt``,
    in FIELDS order. Measurement only (bucketing, the check script's per-field
    windows); the guard compares per field (compare_guard, below)."""
    return tuple(field for field in FIELDS if _off(field, provider, rebuilt))


def _frame(rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows.values()), index=pd.DatetimeIndex(list(rows), name="Date"),
                        columns=list(FIELDS), dtype="float64").sort_index()


def rebuild_frame(bins: pd.DataFrame, *, window: str = "rth") -> pd.DataFrame:
    """One rebuilt row per trading day the bins reach, naive Date index."""
    _check_window(window)
    if bins is None or bins.empty:
        return _frame({})
    frame = bins.sort_index()
    keys = (_wall(frame) + _GROUP_SHIFT.get(window, pd.Timedelta(0))).normalize()
    rows = {}
    for key, group in frame.groupby(keys):
        day = key.date()
        bar = rebuild_bar(group, day, window=window) if _is_trading_day(day) else None
        if bar is not None:
            rows[pd.Timestamp(day)] = bar
    return _frame(rows)


def bucketing(provider: Mapping[str, float], bins: pd.DataFrame, day: dt.date) -> str:
    """The first window (WINDOWS order) whose rebuild explains ``provider``
    exactly (compare_bar), else "unexplained"."""
    for window in WINDOWS:
        rebuilt = rebuild_bar(bins, day, window=window)
        if rebuilt is not None and not compare_bar(provider, rebuilt):
            return window
    return "unexplained"
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: PASS (28 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Prove the import contract**

The module must import only pandas, the stdlib and pre-v266 `session` names:

Run: `git grep -n "^from\|^import" swingbot/core/marketdata/rth_guard.py`
Expected: exactly `from __future__ import annotations`, `import datetime as dt`,
`from collections.abc import Mapping`, `import pandas as pd` and the one
`from swingbot.core.market.session import (...)` line naming
`NYSE_HOLIDAYS, RTH_OPEN, TAPE_CLOSE, TAPE_OPEN, US_MARKET_TZ, session_close`;
then `git show 353531b3:swingbot/core/market/session.py | grep -c "^NYSE_HOLIDAYS\|^RTH_OPEN\|^TAPE_CLOSE\|^TAPE_OPEN\|^US_MARKET_TZ\|^def session_close"`
prints `6`.

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (the largest function, `rebuild_frame`, is radon complexity 6).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard rules -- RTH rebuild with the closing cross, tolerance compare, bucketing"
```

### Task V266-7b: `rth_guard` per-field guard: `FIELD_WINDOWS`, `guard_bar`, `close_in_range`, `compare_guard`

**Model:** sonnet — a pure addition over V266-7's rebuild with every rule fixed by spec § 3 (amended at de53ccdc); the care is in the Close range edges and the per-call read of `FIELD_WINDOWS`, which the tests pin.

Second half of the V266-7 ledger row (split at 20 KB). Needs V266-7 (same file; `rebuild_bar`, `_off`, `price_tolerance`, `FIELDS`, `WINDOWS`).

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (append the guard section at the end of the module)
- Modify: `tests/marketdata/test_rth_guard.py` (append)

**Interfaces:**
- Consumes: `rth_guard.rebuild_bar`, `_off`, `price_tolerance`, `FIELDS`, `WINDOWS` (V266-7); the test helpers `_bins`, `_set`, `FLAT_RTH`, `DAY` from V266-7's test file.
- Produces (final, consumed by V266-8b, V266-9, V266-10, V266-12, V266-13, V266-22):
  - `FIELD_WINDOWS = {"Open": "rth", "High": "rth", "Low": "rth", "Close": "rth", "Volume": "extended"}` — module attribute, read per call (never bound at import by a caller); V266-10 confirms it or amends one non-Close value.
  - `guard_bar(bins: pd.DataFrame, day: date, *, field_windows: Mapping[str, str] | None = None) -> dict[str, float] | None` — the guard's reference bar: each field from its window's `rebuild_bar` (`None` → `FIELD_WINDOWS` read now); `None` when a window it needs holds no bin; an unknown window raises `ValueError` (from `rebuild_bar`). Its `Close` is the approximate close (the 16:00 cross bin's Open), the kill switch's fallback (V266-13).
  - `close_in_range(close: float, reference: Mapping[str, float]) -> bool` — `reference Low - price_tolerance(Low) <= close <= reference High + price_tolerance(High)`; NaN → `False`.
  - `compare_guard(provider: Mapping[str, float], reference: Mapping[str, float]) -> tuple[str, ...]` — the fields the guard rejects, `FIELDS` order: Close when not `close_in_range`, every other field by `compare_bar`'s tolerance (`_off`).
  - Test constant `FLAT_GUARD = {**FLAT_RTH, "Volume": 32000.0}` in `tests/marketdata/test_rth_guard.py` (V266-8b's screen tests use it).

**The guard rules (Global Constraints, Guard comparison; spec § 3 Guard):**
each field is compared against the window today's SIP daily bar is measured to
use (control run 2026-12-04, the spec's `## Results`), price tolerance
`max(1 tick, 0.05 % of price)`, volume 2 %:
- **Open, High, Low:** equal to the `rth` rebuild (09:30-16:00, the 16:00 cross included).
- **Close:** the official close, which no bin reproduces (the 16:00 bin's Open
  missed it by up to 0.46 %). It must lie inside the reference bar's Low-High
  range, each edge widened by its price tolerance. A leaked calendar-day close
  (a late-evening print) is caught when it falls outside that range.
- **Volume:** equal to the sum of the `extended` (04:00-20:00) bins. Overnight
  volume leaking in shows as a surplus; RTH-only volume as a shortfall.
- `compare_bar` (exact, every field) stays the measurement compare: `bucketing`
  and the check script's per-field windows use it, never the write path.

- [ ] **Step 1: Write the failing tests**

Append to `tests/marketdata/test_rth_guard.py`:

```python
#: --- the guard: per-field SIP windows (V266-7b) -------------------------------------------

#: The guard's reference for a flat all-day frame: rth prices, 04:00-20:00 volume (32 bins).
FLAT_GUARD = {**FLAT_RTH, "Volume": 32000.0}


def test_field_windows_baseline_is_the_2026_12_04_control_run():
    assert g.FIELD_WINDOWS == {"Open": "rth", "High": "rth", "Low": "rth", "Close": "rth",
                               "Volume": "extended"}
    assert set(g.FIELD_WINDOWS) == set(g.FIELDS) and set(g.FIELD_WINDOWS.values()) <= set(g.WINDOWS)


def test_guard_bar_takes_prices_from_rth_and_volume_from_0400_to_2000():
    bins = _set(_set(_bins(), "02:00", High=105.0, Volume=9000.0), "16:00", Open=100.2)
    assert g.guard_bar(bins, DAY) == {**FLAT_GUARD, "Close": 100.2}   # 02:00 never counts


def test_guard_bar_follows_the_field_windows_it_is_given():
    windows = {**g.FIELD_WINDOWS, "Volume": "calendar"}
    assert g.guard_bar(_bins(), DAY, field_windows=windows)["Volume"] == 48000.0


def test_guard_bar_reads_field_windows_per_call(monkeypatch):
    monkeypatch.setattr(g, "FIELD_WINDOWS", {**g.FIELD_WINDOWS, "Volume": "rth"})
    assert g.guard_bar(_bins(), DAY) == FLAT_RTH


def test_guard_bar_is_none_without_regular_bins():
    assert g.guard_bar(_bins(start="04:00", end="09:00"), DAY) is None
    assert g.guard_bar(_bins().iloc[0:0], DAY) is None


@pytest.mark.parametrize("close, inside", [
    (100.0, True), (100.4, True), (99.46, True), (100.54, True),
    (99.44, False), (100.56, False), (float("nan"), False),
])
def test_close_in_range_widens_each_edge_by_its_tolerance(close, inside):
    assert g.close_in_range(close, FLAT_GUARD) is inside


def test_the_official_close_inside_the_range_passes_the_guard():
    provider = {**FLAT_GUARD, "Close": 100.4}                   # off the cross print by 0.4
    assert g.compare_guard(provider, g.guard_bar(_bins(), DAY)) == ()
    assert g.compare_bar(provider, g.rebuild_bar(_bins(), DAY)) == ("Close", "Volume")


@pytest.mark.parametrize("volume, fails", [
    (32000.0, False), (32000.0 * 1.019, False), (32000.0 * 0.981, False),
    (14000.0, True),                                            # RTH-only volume
    (48000.0, True),                                            # overnight volume leaking in
])
def test_guard_volume_is_the_0400_to_2000_sum(volume, fails):
    provider = {**FLAT_GUARD, "Volume": volume}
    assert g.compare_guard(provider, g.guard_bar(_bins(), DAY)) == (("Volume",) if fails else ())


def test_guard_flags_an_injected_overnight_high():
    bins = _set(_bins(), "02:00", High=105.0)
    reference = g.guard_bar(bins, DAY)
    assert reference == FLAT_GUARD                              # the 02:00 print is not RTH
    assert g.compare_guard({**FLAT_GUARD, "High": 105.0}, reference) == ("High",)


def test_guard_flags_an_injected_evening_close_outside_the_range():
    provider = {**FLAT_GUARD, "High": 101.7, "Close": 101.7}   # an 18:00 print as the close
    assert g.compare_guard(provider, g.guard_bar(_bins(), DAY)) == ("High", "Close")
    assert g.compare_guard({**FLAT_GUARD, "Close": 101.7}, g.guard_bar(_bins(), DAY)) == ("Close",)


def test_guard_passes_across_a_dividend_when_both_sides_share_the_adjustment():
    factor = 0.98
    bins = _bins()
    bins[["Open", "High", "Low", "Close"]] *= factor
    provider = {f: v * factor if f != "Volume" else v for f, v in FLAT_GUARD.items()}
    assert g.compare_guard(provider, g.guard_bar(bins, DAY)) == ()
    # an unadjusted side against an adjusted one is exactly what same-pass avoids
    assert g.compare_guard(FLAT_GUARD, g.guard_bar(bins, DAY)) == ("Open", "High", "Low", "Close")


def test_guard_bar_rejects_an_unknown_window():
    with pytest.raises(ValueError):
        g.guard_bar(_bins(), DAY, field_windows={**g.FIELD_WINDOWS, "Volume": "session"})
```

`FLAT_GUARD`'s 32000 is the 32 bins 04:00-19:30 of V266-7's flat all-day
frame; the Close edges are `99.5 - 0.04975` and `100.5 + 0.05025`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — the new tests with
`AttributeError: module 'swingbot.core.marketdata.rth_guard' has no attribute 'FIELD_WINDOWS'`
(also `guard_bar`, `close_in_range`, `compare_guard`). The V266-7 tests still pass.

- [ ] **Step 3: Append the guard section**

Append at the end of `swingbot/core/marketdata/rth_guard.py` (after `bucketing`):

```python
#: --- the guard: each field in its measured SIP window (V266-7b) -----------------------

#: The window each field of today's SIP daily bar is measured to use (control
#: run 2026-12-04, spec ## Results). Read per call; V266-10 confirms it or
#: amends one non-Close value. Close's window only feeds the reference bar's
#: approximate close (the cross print); the guard checks Close by range.
FIELD_WINDOWS = {"Open": "rth", "High": "rth", "Low": "rth", "Close": "rth",
                 "Volume": "extended"}


def guard_bar(bins: pd.DataFrame, day: dt.date, *,
              field_windows: Mapping[str, str] | None = None) -> dict[str, float] | None:
    """The guard's reference bar for ``day``: each field from its window's
    rebuild (``field_windows``, default FIELD_WINDOWS read now). None when a
    window it needs holds no bin. Its Close is the approximate close (the
    cross print), the value the rebuild kill switch falls back to."""
    windows = FIELD_WINDOWS if field_windows is None else field_windows
    rebuilt = {}
    for window in dict.fromkeys(windows[f] for f in FIELDS):
        bar = rebuild_bar(bins, day, window=window)
        if bar is None:
            return None
        rebuilt[window] = bar
    return {f: rebuilt[windows[f]][f] for f in FIELDS}


def close_in_range(close: float, reference: Mapping[str, float]) -> bool:
    """True when ``close`` lies inside the reference bar's Low-High range, each
    edge widened by its price tolerance. NaN is never in range."""
    low, high = float(reference["Low"]), float(reference["High"])
    return low - price_tolerance(low) <= float(close) <= high + price_tolerance(high)


def _rejects(field: str, provider: Mapping[str, float], reference: Mapping[str, float]) -> bool:
    if field == "Close":
        return not close_in_range(provider["Close"], reference)
    return _off(field, provider, reference)


def compare_guard(provider: Mapping[str, float], reference: Mapping[str, float]) -> tuple[str, ...]:
    """The fields of ``provider`` the guard rejects against ``reference`` (a
    guard_bar), in FIELDS order: Close outside the reference range, any other
    field outside tolerance."""
    return tuple(field for field in FIELDS if _rejects(field, provider, reference))
```

No import changes: `Mapping` and `pd` are already imported by V266-7.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: PASS (50 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`guard_bar` is radon complexity 6, `compare_guard` 3, `_rejects` 2).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard per-field guard -- Open/High/Low in RTH, Close by range, Volume 04:00-20:00"
```

### Task V266-8: 30-minute bins in provider and router; `screen_new_bars`

**Model:** sonnet — two bounded additions on the established `daily_bars_between` pattern (ranged SIP request, page-sized batches, source tag); the window and `None`-versus-`{}` contract is fixed below.

This task carries the fetch half of the ledger row; `screen_new_bars`, `Mismatch` and `GuardResult` are in **V266-8b** directly below (split at 20 KB, never compressed).

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_provider.py` (new module helper `_ny_bins` below `_frames_from_raw`; new method `AlpacaProvider.halfhour_bins` after `intraday_bars`)
- Modify: `swingbot/core/marketdata/providers/router.py` (new `HALFHOUR_ROWS_PER_DAY` and `halfhour_bins` after `daily_bars_between`, line 478)
- Modify: `tests/marketdata/test_alpaca_provider.py`, `tests/marketdata/test_provider_router.py`

**Interfaces:**
- Consumes: `AlpacaProvider._bars(tickers, timeframe, start, end=None, *, adjustment=Adjustment.ALL)` (exists; clamps `end` to now - `SIP_DELAY`); router `_active_provider()`, `_attempt_many(method, batches, *args)`, `_tag(frames, source)`, `spot_metals.split_spot`, `is_alpaca_eligible`, `ROWS_PER_PAGE`, `SOURCE_ALPACA` (all exist).
- Produces (final; V266-8b's default fetch, V266-9/V266-10 and V266-13 call these):
  - `AlpacaProvider.halfhour_bins(self, tickers, start: date, end: date, *, adjustment=Adjustment.ALL) -> dict[str, pd.DataFrame]` — SIP, every session, 30-minute bins from **20:00 New York the evening before `start`** (so the `trade_date` window of `start` is covered) to midnight after `end`; frames with yf columns `Open..Volume`, float64, New York tz-aware index named `Datetime`, each bin stamped at its start; tickers with no bin are absent.
  - `router.HALFHOUR_ROWS_PER_DAY = 48`; `router.halfhour_bins(tickers, start: date, end: date) -> dict[str, pd.DataFrame] | None` — `None` when no Alpaca provider is active (the guard then passes bars unchecked); otherwise the Alpaca-eligible tickers' frames tagged `attrs["source"] = SOURCE_ALPACA`; a failed batch leaves its tickers absent (`{}` when all failed). Spot and ineligible symbols are never fetched. No yfinance fallback. A batch holds `ROWS_PER_PAGE // (((end - start).days + 2) * 48)` symbols (the `+ 2` covers the evening before and the inclusive end).

- [ ] **Step 1: Write the failing provider test**

Append to `tests/marketdata/test_alpaca_provider.py`:

```python


#: --- v266: all-session 30-minute bins for the RTH guard ------------------------------

def test_halfhour_bins_serves_every_session_on_the_new_york_clock():
    from datetime import date
    stamps = ("2026-09-24T00:00:00Z",   # 20:00 ET Sep 23: the first bin asked for
              "2026-09-24T13:30:00Z",   # 09:30 ET
              "2026-09-24T20:00:00Z",   # 16:00 ET, the closing-cross bin
              "2026-09-25T02:00:00Z")   # 22:00 ET Sep 24, night session
    c = FakeClient(bars={"AAPL": [{"t": t, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 10}
                                  for t in stamps]})
    out = _prov(c).halfhour_bins(["AAPL"], date(2026, 9, 24), date(2026, 9, 24))
    req = c.requests[0]
    assert str(req.feed.value) == "sip" and str(req.adjustment.value) == "all"
    assert str(req.timeframe) == "30Min"
    # alpaca-py converts to UTC and drops tzinfo: 20:00 EDT Sep 23 .. 00:00 EDT Sep 25
    assert req.start == datetime(2026, 9, 24, 0, 0)
    assert req.end == datetime(2026, 9, 25, 4, 0)
    df = out["AAPL"]
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert df.index.name == "Datetime" and str(df.index.tz) == "America/New_York"
    assert [str(t) for t in df.index] == ["2026-09-23 20:00:00-04:00", "2026-09-24 09:30:00-04:00",
                                          "2026-09-24 16:00:00-04:00", "2026-09-24 22:00:00-04:00"]


def test_halfhour_bins_passes_a_requested_adjustment_and_drops_empty_symbols():
    from datetime import date
    c = FakeClient(bars={**_barset(["AAPL"]), "MSFT": []})
    out = _prov(c).halfhour_bins(["AAPL", "MSFT"], date(2026, 9, 24), date(2026, 9, 25),
                                 adjustment=ap.Adjustment.RAW)
    assert str(c.requests[0].adjustment.value) == "raw"
    assert set(out) == {"AAPL"}
```

- [ ] **Step 2: Write the failing router tests**

In `tests/marketdata/test_provider_router.py`, add a method to `FakeProvider`
directly after its `daily_bars_between` method:

```python
    def halfhour_bins(self, tickers, start, end):
        self._maybe(); self.halfhour = (list(tickers), start, end)
        return {t: _df() for t in tickers if t in self.daily}
```

and append at the end of the file:

```python


#: --- v266: all-session 30-minute bins for the RTH guard ------------------------------

def test_halfhour_bins_is_alpaca_only_and_tagged(enabled, monkeypatch):
    from datetime import date
    prov = FakeProvider(daily={"AAPL"}); _use(monkeypatch, prov)
    out = router.halfhour_bins(["AAPL", "SAP.DE", "XAUUSD"], date(2026, 10, 14), date(2026, 10, 15))
    assert set(out) == {"AAPL"} and out["AAPL"].attrs["source"] == "alpaca"
    assert prov.halfhour == (["AAPL"], date(2026, 10, 14), date(2026, 10, 15))


def test_halfhour_bins_without_a_provider_is_none(monkeypatch):
    from datetime import date
    monkeypatch.setattr(config, "ALPACA_ENABLED", False); router.reset()
    prov = FakeProvider(daily={"AAPL"}); _use(monkeypatch, prov)
    assert router.halfhour_bins(["AAPL"], date(2026, 10, 14), date(2026, 10, 15)) is None
    assert prov.calls == 0


def test_halfhour_bins_failed_fetch_is_empty_not_none(enabled, monkeypatch):
    from datetime import date
    _use(monkeypatch, FakeProvider(daily={"AAPL"}, exc=AlpacaMiss("boom")))
    assert router.halfhour_bins(["AAPL"], date(2026, 10, 14), date(2026, 10, 15)) == {}


def test_halfhour_bins_batches_fit_one_page(enabled, monkeypatch):
    from datetime import date
    prov = FakeProvider(daily={"AAPL"}); _use(monkeypatch, prov)
    seen = []
    monkeypatch.setattr(router, "_attempt_many",
                        lambda method, batches, *args: seen.append((method, batches, args)) or [])
    tickers = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(120)]
    router.halfhour_bins(tickers, date(2026, 10, 1), date(2026, 10, 1))
    method, batches, args = seen[0]
    per = router.ROWS_PER_PAGE // (2 * router.HALFHOUR_ROWS_PER_DAY)   # one day + the evening before
    assert method == "halfhour_bins" and args == (date(2026, 10, 1), date(2026, 10, 1))
    assert max(len(b) for b in batches) == per and sum(len(b) for b in batches) == 120
```

(`TAA`..`TEP` are five-letter-or-shorter upper-case symbols that
`is_alpaca_eligible` treats as equities through `asset_class.classify`; if
`classify` rejects any of them, the test's `sum(...) == 120` names it.)

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py tests/marketdata/test_provider_router.py`
Expected: FAIL — `AttributeError: 'AlpacaProvider' object has no attribute 'halfhour_bins'` and
`AttributeError: module 'swingbot.core.marketdata.providers.router' has no attribute 'halfhour_bins'`
(the batch test also on `HALFHOUR_ROWS_PER_DAY`). Every pre-existing test still passes.

- [ ] **Step 4: Add `halfhour_bins` to the provider**

In `swingbot/core/marketdata/providers/alpaca_provider.py`, directly below `_frames_from_raw`, add:

```python


_YF_COLS = ["Open", "High", "Low", "Close", "Volume"]


def _ny_bins(df: pd.DataFrame) -> pd.DataFrame:
    """v266: a raw 30-minute frame as yf columns over a New York tz-aware
    index, every session kept (the guard picks its own window)."""
    out = pd.DataFrame(df[_FRAME_COLS].to_numpy(dtype="float64"), columns=_YF_COLS,
                       index=pd.DatetimeIndex(df.index).tz_convert(NY))
    out.index.name = "Datetime"
    return out
```

and in `class AlpacaProvider`, directly after `intraday_bars`, add:

```python
    def halfhour_bins(self, tickers, start, end, *, adjustment=Adjustment.ALL):
        """v266 RTH guard: every session's 30-minute bins for New York dates
        start..end, from 20:00 the evening before ``start`` (the trade_date
        window) to midnight after ``end``. SIP, ``adjustment`` (default ALL,
        the daily bars' own adjustment, so a dividend never false-alarms);
        New York tz-aware index, yf columns, each bin stamped at its start."""
        lo = datetime.combine(start - timedelta(days=1), dtime(20, 0), tzinfo=NY)
        hi = datetime.combine(end + timedelta(days=1), dtime(0, 0), tzinfo=NY)
        raw = self._bars(tickers, TimeFrame(30, TimeFrameUnit.Minute),
                         lo.astimezone(timezone.utc), hi.astimezone(timezone.utc),
                         adjustment=adjustment)
        return {t: _ny_bins(df) for t, df in raw.items() if not df.empty}
```

(`dtime`, `timedelta`, `timezone`, `NY`, `TimeFrame`, `TimeFrameUnit` and
`Adjustment` are already imported in this module.)

- [ ] **Step 5: Add `halfhour_bins` to the router**

In `swingbot/core/marketdata/providers/router.py`, directly after `daily_bars_between` (ends at the `return _tag(got, SOURCE_ALPACA)` line), add:

```python


#: v266: 30-minute bins per symbol-day under 23/5 (46 live bins, rounded up).
HALFHOUR_ROWS_PER_DAY = 48


def halfhour_bins(tickers, start, end):
    """v266 RTH guard: all-session 30-minute bins, New York dates start..end
    (the provider adds the evening before ``start``). None when no Alpaca
    provider is active, so the guard passes bars unchecked; a failed batch
    leaves its tickers absent, so the guard holds their bars. Alpaca-only:
    spot and non-eligible symbols are never fetched, nothing falls back."""
    _, tickers = spot_metals.split_spot(tickers)
    if _active_provider() is None:
        return None
    wanted = [t for t in tickers if is_alpaca_eligible(t)]
    n = max(1, ROWS_PER_PAGE // (((end - start).days + 2) * HALFHOUR_ROWS_PER_DAY))
    batches = [wanted[i:i + n] for i in range(0, len(wanted), n)]
    got = {}
    for part in _attempt_many("halfhour_bins", batches, start, end):
        got.update(part or {})
    return _tag(got, SOURCE_ALPACA)
```

Each batch takes a bucket token and runs under the bulk deadline
(`_attempt_many`), so the guard's fetches are paced by the same limiter as
every other Alpaca bar call.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py tests/marketdata/test_provider_router.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/providers/router.py swingbot/core/marketdata/providers/alpaca_provider.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`router.halfhour_bins` is complexity 5).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_provider.py swingbot/core/marketdata/providers/router.py tests/marketdata/test_alpaca_provider.py tests/marketdata/test_provider_router.py
git commit -m "feat(v266): all-session 30-minute bins in the Alpaca provider and the router"
```

### Task V266-8b: `rth_guard.screen_new_bars`: hold every bar from the first mismatch

**Model:** sonnet — a pure screen over the V266-7 rules with a fully specified hold-the-tail rule and an injected fetch; every branch is pinned by a test.

Second half of the V266-8 ledger row (split at 20 KB). Needs V266-7 and V266-7b (the rules) and V266-8 (`router.halfhour_bins`, the default fetch).

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (widen the session import by `now_et`; add `dataclass`/`Callable` imports; append the screen section; the docstring's last line)
- Modify: `tests/marketdata/test_rth_guard.py`

**Interfaces:**
- Consumes: `rth_guard.guard_bar`, `compare_guard`, `FIELD_WINDOWS`, `FIELDS` (V266-7b; the tests also use `FLAT_GUARD` (V266-7b), `FLAT_RTH`, `_bins`, `_set` (V266-7) from the test file); `router.halfhour_bins(tickers, start, end) -> dict | None` (V266-8, imported lazily); `alpaca_provider.INTRADAY_DAYS` (exists, 700; imported lazily); `session.now_et` (exists at HEAD 353531b3, `session.py:30`).
- Produces (final; V266-12 calls `screen_new_bars` inside `write_daily` and passes its result to `record_result`):
  - `rth_guard.UNCHECKED_NO_PROVIDER = "no-provider"`, `rth_guard.UNCHECKED_FETCH_FAILED = "fetch-failed"`.
  - `rth_guard.Mismatch(ticker: str, day: date, fields: tuple[str, ...])` — frozen dataclass; `fields` come from `compare_guard`.
  - `rth_guard.GuardResult(kept: pd.DataFrame, mismatches: tuple[Mismatch, ...] = (), unchecked: str | None = None)` — frozen dataclass, `eq=False` (it holds a DataFrame).
  - `rth_guard.screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None, now: datetime, fetch: Callable[[list[str], date, date], dict | None] | None = None, field_windows: Mapping[str, str] | None = None) -> GuardResult`.

**`screen_new_bars` rules (Global Constraints, Guard comparison and Guard placement):**
- `closed` is the frame `write_daily` is about to persist (naive `Date` index, yf columns, already cut by the persist rule). A row is **new** when dated after `after` (`None`: every row is new). New rows dated before `now_et(now).date() - INTRADAY_DAYS` pass unchecked; the rest are **checkable**. No checkable row: `GuardResult(kept=closed)`, and `fetch` is not called.
- One fetch per call: `fetch([ticker], first_checkable_day, last_checkable_day)`; `fetch=None` means the lazy `router.halfhour_bins`. `field_windows=None` means the module's `FIELD_WINDOWS`, read at call time (V266-10 may amend it).
- Each checkable day is compared as `compare_guard(closed row, guard_bar(bins, day, field_windows=...))`: Open/High/Low against the RTH rebuild, Volume against 04:00-20:00, Close inside the reference range.
- Fetch returned `None` (no active Alpaca provider): `kept=closed`, `unchecked="no-provider"`.
- Fetch returned no frame for `ticker` (`{}`, ticker missing, empty frame): every checkable row and everything after it is held: `kept` = rows dated before the first checkable day, `unchecked="fetch-failed"`.
- Checkable days in date order: a day whose `guard_bar` is `None` (no bin for it) holds that day and every later row, `unchecked="fetch-failed"`; the first day whose `compare_guard` is non-empty holds that day and every later row, `mismatches=(Mismatch(ticker, day, fields),)`. The cache therefore never gains a hole; the next cycle retries.
- Logging and the heartbeat counter are not here: V266-12's `record_result` handles them.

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
    assert res.mismatches == ()


def test_screen_holds_every_bar_from_the_first_mismatch():
    closed = _daily({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(D1)]
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),)
    assert res.unchecked is None and fetch.calls == [(["AAPL"], D1, D3)]


def test_screen_holds_rth_only_volume():
    closed = _daily({D3: FLAT_RTH})                     # 09:30-16:00 volume, not 04:00-20:00
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    assert res.kept.empty and res.mismatches == (g.Mismatch("AAPL", D3, ("Volume",)),)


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


def test_screen_checks_only_the_reachable_part_of_a_mixed_write():
    old = date(2024, 10, 15)
    closed = _daily({old: FLAT_GUARD, D3: {**FLAT_GUARD, "Close": 101.0}})   # outside 99.5-100.5
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_new_bars("AAPL", closed, after=None, now=NOW, fetch=fetch)
    assert list(res.kept.index) == [pd.Timestamp(old)]
    assert res.mismatches == (g.Mismatch("AAPL", D3, ("Close",)),)
    assert fetch.calls == [(["AAPL"], D3, D3)]


def test_screen_with_nothing_new_does_not_fetch():
    fetch = _Fetch({"AAPL": _week_bins()})
    for closed, after in ((_clean(), pd.Timestamp(D3)), (_clean().iloc[0:0], None)):
        res = g.screen_new_bars("AAPL", closed, after=after, now=NOW, fetch=fetch)
        pd.testing.assert_frame_equal(res.kept, closed)
    assert fetch.calls == []


def test_screen_reads_the_field_windows_per_call(monkeypatch):
    closed = _daily({D3: {**FLAT_GUARD, "Volume": 48000.0}})     # whole calendar day
    bins = _week_bins()
    assert g.screen_new_bars("AAPL", closed, after=None, now=NOW,
                             fetch=_Fetch({"AAPL": bins})).mismatches != ()
    calendar = {**g.FIELD_WINDOWS, "Volume": "calendar"}
    monkeypatch.setattr(g, "FIELD_WINDOWS", calendar)
    assert g.screen_new_bars("AAPL", closed, after=None, now=NOW,
                             fetch=_Fetch({"AAPL": bins})).mismatches == ()
    monkeypatch.setattr(g, "FIELD_WINDOWS", {**calendar, "Volume": "extended"})
    assert g.screen_new_bars("AAPL", closed, after=None, now=NOW, field_windows=calendar,
                             fetch=_Fetch({"AAPL": bins})).mismatches == ()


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
    mismatches: tuple[Mismatch, ...] = ()
    unchecked: str | None = None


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
                 days: list[dt.date], field_windows: Mapping[str, str] | None) -> GuardResult:
    for day in days:
        reference = guard_bar(bins, day, field_windows=field_windows)
        if reference is None:
            return GuardResult(kept=_before(closed, day), unchecked=UNCHECKED_FETCH_FAILED)
        fields = compare_guard(closed.loc[pd.Timestamp(day)], reference)
        if fields:
            return GuardResult(kept=_before(closed, day),
                               mismatches=(Mismatch(ticker, day, fields),))
    return GuardResult(kept=closed)


def screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None,
                    now: dt.datetime,
                    fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                    field_windows: Mapping[str, str] | None = None) -> GuardResult:
    """Screen the rows of ``closed`` dated after ``after`` against their
    guard_bar (each field in its SIP window, Close by range); the first failing
    (or uncheckable) day and every later row are held out of ``kept``, so the
    cache never gains a hole. Rows older than Alpaca's intraday reach pass
    unchecked."""
    days = _checkable_days(closed, after, now)
    if not days:
        return GuardResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], days[0], days[-1])
    if got is None:
        return GuardResult(kept=closed, unchecked=UNCHECKED_NO_PROVIDER)
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return GuardResult(kept=_before(closed, days[0]), unchecked=UNCHECKED_FETCH_FAILED)
    return _screen_days(ticker, closed, bins, days, field_windows)
```

Also update the last line of the module docstring from
`The fetch and the screen live below the rules (V266-8).` to the two lines
`The screen (screen_new_bars) lives below the rules; its default fetch is` /
`router.halfhour_bins, imported lazily.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py tests/marketdata/test_provider_router.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_rth_guard.py`: 64 tests).

- [ ] **Step 5: Prove the import contract still holds**

Run: `git grep -n "^from swingbot\|^import swingbot" swingbot/core/marketdata/rth_guard.py`
Expected: exactly one line, the `swingbot.core.market.session` import (the
router and provider imports are inside `_default_fetch` and `_reach`).

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`screen_new_bars` is radon complexity 6, `_screen_days` 4).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard.screen_new_bars holds every bar from the first mismatch"
```

