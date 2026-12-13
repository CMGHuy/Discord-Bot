# v266 — One 23/5 session clock, RTH-only daily bars — Part 3: provider dating, guard rules, 30-minute bins

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch, ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff live there and bind every task below.

Tasks V266-6..V266-8 (V266-8b, `screen_new_bars`, is in part 4). V266-6 makes the Alpaca provider drop daily rows dated
on a non-trading day (the Sunday bar the 21:00 open creates) and judge print
freshness by `session.is_market_live`. V266-7 creates the pure guard rules in
`swingbot/core/marketdata/rth_guard.py` (rebuild a day's bar from 30-minute
bins with the closing cross, compare with tolerance, bucket a mismatch) and,
in V266-7b, the guard's attribution: a field is held only when prints outside
its baseline window explain its discrepancy.
V266-8 serves all-session 30-minute bins from the provider and the router.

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

**Files:**
- Create: `swingbot/core/marketdata/rth_guard.py`
- Create: `tests/marketdata/test_rth_guard.py` (suite `market-data`)

**Interfaces:**
- Consumes (all present at HEAD 353531b3, so `scripts/ops/rth_guard_check.py` in part 4 runs against the deployed image): `session.NYSE_HOLIDAYS`, `session.RTH_OPEN` (09:30), `session.TAPE_OPEN` (04:00), `session.TAPE_CLOSE` (20:00), `session.US_MARKET_TZ`, `session.session_close(d) -> dt.time` (13:00 on early-close days). No V266-2 name (`_is_trading_day`, `session_phase`) is imported here.
This task carries the rebuild and measurement half of the ledger row; the guard's attribution (`ATTRIBUTION_SPANS`, `guard_bar`, `close_in_range`, `attribute_bar`) is in **V266-7b** directly below (split at 20 KB, never compressed). The module docstring written here already describes both halves.

- Produces (final, consumed by V266-7b, V266-8b, V266-9, V266-10, V266-12, V266-13, V266-22):
  - Constants `TICK = 0.01`, `PRICE_TOL_PCT = 0.0005`, `VOLUME_TOL_PCT = 0.02`, `WINDOWS = ("rth", "extended", "calendar", "trade_date")`, `FIELDS = ("Open", "High", "Low", "Close", "Volume")`. There is **no** `GUARD_WINDOW` (V266-7b adds the attribution rules).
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

The guard asks attribution, not reconstruction (spec section 3): SIP daily
bars cannot be rebuilt exactly from bins (official open and close, volume the
bins exclude), so a field is held only when prints from outside its baseline
window explain its discrepancy (attribute_bar, ATTRIBUTION_SPANS); any other
discrepancy is unexplained: logged and counted, never held.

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
    windows); the guard attributes instead (attribute_bar, below)."""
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

### Task V266-7b: `rth_guard` attribution: hold a field only when outside prints explain it

**Model:** sonnet — a pure addition over V266-7's rebuild with every rule fixed by spec § 3 (amended at b2c6642c and 3de27ff8); the care is in the five per-field verdicts and the spans, which the tests pin one by one.

Second half of the V266-7 ledger row (split at 20 KB). Needs V266-7 (same file; `rebuild_bar`, `_off`, `_wall`, `_at`, `_MIDNIGHT`, `price_tolerance`, `FIELDS`, `VOLUME_TOL_PCT`).

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (append the guard section at the end of the module)
- Modify: `tests/marketdata/test_rth_guard.py` (append)

**Interfaces:**
- Consumes: `rth_guard.rebuild_bar`, `_wall`, `_at`, `_MIDNIGHT`, `price_tolerance`, `FIELDS`, `VOLUME_TOL_PCT`, and the session names V266-7 imports (`RTH_OPEN`, `TAPE_OPEN`, `TAPE_CLOSE`, `session_close`); the test helpers `_bins`, `_set`, `_two_days`, `FLAT_RTH`, `DAY`, `PREV` from V266-7's test file.
- Produces (final, consumed by V266-8b, V266-9, V266-10, V266-12, V266-13, V266-22):
  - `HELD = "held"`, `UNEXPLAINED = "unexplained"`, `VOLUME_HOLD_PCT = 0.05`.
  - `ATTRIBUTION_SPANS: dict[str, tuple[tuple[int, time, int, time], ...]]` — per field, the spans (each: start day offset, start time, end day offset, end time; New York wall clock relative to the day; start inclusive, end exclusive) whose prints hold the field when one of them explains it: Open `((-1, 20:00, 0, 09:30),)` (overnight and premarket); High, Low and Volume `((-1, 20:00, 0, 04:00), (0, 20:00, 1, 00:00))` (both spans outside 04:00-20:00: the trade date's night and the calendar day's own evening, because Alpaca's bucketing is unmeasured); Close `((0, 20:00, 1, 00:00),)` (after 20:00 of the day). There is no `GUARD_WINDOW` and no `FIELD_WINDOWS`.
  - `guard_bar(bins: pd.DataFrame, day: date) -> dict[str, float] | None` — the baseline bar: the `rth` rebuild with Volume summed over 04:00-20:00; `None` without a regular-session bin. Its Close is the 16:00 cross bin's Open, the rebuild kill switch's fallback (V266-13).
  - `close_in_range(close: float, reference: Mapping[str, float]) -> bool` — `reference Low - price_tolerance(Low) <= close <= reference High + price_tolerance(High)`; NaN → `False` (also V266-13's Close check).
  - `attribute_bar(provider: Mapping[str, float], bins: pd.DataFrame, day: date) -> tuple[tuple[str, ...], tuple[str, ...]] | None` — `(held, unexplained)`, each in `FIELDS` order, every discrepant field in exactly one; `((), ())` when clean; `None` when the bins hold no regular-session bin for `day`.
  - Test constants `FLAT_GUARD = {**FLAT_RTH, "Volume": 32000.0}` and `CLEAN = ((), ())` in `tests/marketdata/test_rth_guard.py` (V266-8b's screen tests use `FLAT_GUARD`).

**The guard rules (Global Constraints, Guard attribution; spec § 3 Guard):**
the guard asks *did prints from outside the field's baseline window reach the
daily bar?* SIP dailies cannot be rebuilt exactly from bins (official open and
close; volume the bins exclude), so a field is **held** only when its
discrepancy is explained by its `ATTRIBUTION_SPANS` window, and otherwise is
**unexplained** (logged and counted by V266-12, never held). "Explains a price"
means some bin of the span has `Low - tol <= value <= High + tol`.
- **Open:** clean inside the 09:30 bin's Low-High (± tolerance; an official
  opening print is). Outside it: held when an overnight or premarket bin
  explains it, else unexplained.
- **High:** clean within tolerance of the RTH high. Held when above it **and**
  a bin of either span (20:00 the evening before to 04:00, or the day's own
  20:00-24:00) reaches it (`>= value - tol`); any other difference
  (including a High below the RTH high) is unexplained. **Low** mirrors it.
- **Close:** clean inside the RTH Low-High range (`close_in_range`). Outside it:
  held when a bin after 20:00 of the day explains it (a calendar-day late
  print), else unexplained.
- **Volume:** clean within 2 % of the 04:00-20:00 sum. Held when the surplus
  exceeds `max(5 % of that sum, half the span's volume)` **and** the span's
  volume is at least the surplus, for one of the same two spans judged on its
  own (never their sum, which would halve the test's reach); any other
  difference (a small surplus, a shortfall) is unexplained.
- NaN in any provider field is unexplained, never held. Before launch no
  20:00-04:00 bin exists, so only an Open explained by premarket can be held.
- `compare_bar` (exact, every field) stays the measurement compare: `bucketing`
  and the check script's per-field windows use it, never the write path.

- [ ] **Step 1: Write the failing tests**

Append to `tests/marketdata/test_rth_guard.py`:

```python
#: --- the guard: attribution (V266-7b) -------------------------------------------------------

#: The baseline for a flat all-day frame: rth prices, 04:00-20:00 volume (32 bins).
FLAT_GUARD = {**FLAT_RTH, "Volume": 32000.0}
CLEAN = ((), ())


def _premarket_to_evening(day=DAY):
    """Today's tape before launch: no bin between 20:00 and 04:00."""
    return _bins(day, start="04:00", end="19:30")


def test_attribution_spans_follow_the_spec():
    night, evening = (-1, g.TAPE_CLOSE, 0, g.TAPE_OPEN), (0, g.TAPE_CLOSE, 1, g._MIDNIGHT)
    assert g.ATTRIBUTION_SPANS == {
        "Open": ((-1, g.TAPE_CLOSE, 0, g.RTH_OPEN),), "High": (night, evening),
        "Low": (night, evening), "Close": (evening,), "Volume": (night, evening)}
    assert g.VOLUME_HOLD_PCT == 0.05


def test_guard_bar_is_the_rth_bar_with_0400_to_2000_volume():
    bins = _set(_set(_bins(), "02:00", High=105.0, Volume=9000.0), "16:00", Open=100.2)
    assert g.guard_bar(bins, DAY) == {**FLAT_GUARD, "Close": 100.2}   # 02:00 never counts


def test_guard_bar_and_attribute_bar_are_none_without_regular_bins():
    bins = _bins(start="04:00", end="09:00")
    assert g.guard_bar(bins, DAY) is None and g.attribute_bar(FLAT_GUARD, bins, DAY) is None
    assert g.guard_bar(_bins().iloc[0:0], DAY) is None


@pytest.mark.parametrize("close, inside", [
    (100.0, True), (100.4, True), (99.46, True), (100.54, True),
    (99.44, False), (100.56, False), (float("nan"), False),
])
def test_close_in_range_widens_each_edge_by_its_tolerance(close, inside):
    assert g.close_in_range(close, FLAT_GUARD) is inside


def test_a_clean_bar_and_the_official_prints_are_clean():
    assert g.attribute_bar(FLAT_GUARD, _two_days(), DAY) == CLEAN
    official = {**FLAT_GUARD, "Open": 100.3, "Close": 100.4}   # inside the 09:30 bin / RTH range
    assert g.attribute_bar(official, _two_days(), DAY) == CLEAN


@pytest.mark.parametrize("hhmm, day, verdict", [
    ("22:00", PREV, "held"), ("02:00", DAY, "held"),             # the trade date's 20:00-04:00
    ("22:00", DAY, "held"),                                      # the calendar day's own evening
    ("18:00", DAY, "unexplained"), (None, None, "unexplained"),  # after-hours only / no print
])
def test_a_high_is_held_only_when_a_bin_outside_0400_to_2000_reaches_it(hhmm, day, verdict):
    bins = _two_days()
    if hhmm:
        _set(bins, hhmm, day, High=105.0)
    held, unexplained = g.attribute_bar({**FLAT_GUARD, "High": 105.0}, bins, DAY)
    assert (held, unexplained) == ((("High",), ()) if verdict == "held" else ((), ("High",)))


def test_a_high_below_the_rth_high_is_unexplained():
    assert g.attribute_bar({**FLAT_GUARD, "High": 100.0}, _two_days(), DAY) == ((), ("High",))


def test_a_low_is_held_only_when_a_bin_outside_0400_to_2000_reaches_it():
    bins = _set(_two_days(), "23:00", PREV, Low=95.0)
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, bins, DAY) == (("Low",), ())
    evening = _set(_two_days(), "23:00", DAY, Low=95.0)
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, evening, DAY) == (("Low",), ())
    assert g.attribute_bar({**FLAT_GUARD, "Low": 95.0}, _two_days(), DAY) == ((), ("Low",))


def test_an_open_outside_the_0930_bin_is_held_only_when_premarket_or_overnight_explains_it():
    provider = {**FLAT_GUARD, "Open": 101.0}
    assert g.attribute_bar(provider, _two_days(), DAY) == ((), ("Open",))
    assert g.attribute_bar(provider, _set(_two_days(), "08:00", High=101.2), DAY) == (("Open",), ())
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", PREV, High=101.2), DAY) == (("Open",), ())


def test_a_close_outside_the_range_is_held_only_when_a_bin_after_2000_explains_it():
    provider = {**FLAT_GUARD, "Close": 101.7}
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", High=101.8), DAY) == (("Close",), ())
    assert g.attribute_bar(provider, _two_days(), DAY) == ((), ("Close",))
    # the evening before is not "after 20:00" of this day
    assert g.attribute_bar(provider, _set(_two_days(), "21:00", PREV, High=101.8), DAY) == ((), ("Close",))


@pytest.mark.parametrize("volume, verdict", [
    (32000.0 * 1.019, None),            # within 2 %
    (32000.0 * 1.04, "unexplained"),    # a 4 % surplus: under 5 %, the second smoke's case
    (14000.0, "unexplained"),           # a shortfall is never held
    (48000.0, "held"),                  # the trade date's 20:00-04:00 (16 bins) leaked in
    (40000.0, "held"),                  # the day's own 20:00-24:00 (8 bins) leaked in
    (36000.0, "unexplained"),           # 4000 surplus: not above half of either span
])
def test_volume_is_held_only_when_one_outside_span_carries_a_large_surplus(volume, verdict):
    held, unexplained = g.attribute_bar({**FLAT_GUARD, "Volume": volume}, _two_days(), DAY)
    expected = {None: CLEAN, "held": (("Volume",), ()), "unexplained": ((), ("Volume",))}[verdict]
    assert (held, unexplained) == expected


def test_volume_needs_the_overnight_bins_to_carry_the_surplus():
    one_day = _bins()                   # each span holds 8 bins: 00:00-03:30 and 20:00-23:30
    assert g.attribute_bar({**FLAT_GUARD, "Volume": 40000.0}, one_day, DAY) == (("Volume",), ())
    assert g.attribute_bar({**FLAT_GUARD, "Volume": 41000.0}, one_day, DAY) == ((), ("Volume",))


def test_nothing_can_be_held_before_launch():
    provider = {"Open": 101.0, "High": 105.0, "Low": 90.0, "Close": 103.0, "Volume": 40000.0}
    assert g.attribute_bar(provider, _premarket_to_evening(), DAY) == ((), g.FIELDS)


def test_a_nan_field_is_unexplained_never_held():
    assert g.attribute_bar({**FLAT_GUARD, "Low": float("nan")}, _two_days(), DAY) == ((), ("Low",))


def test_an_adjustment_mismatch_is_never_held():
    factor = 0.98
    bins = _two_days()
    bins[["Open", "High", "Low", "Close"]] *= factor
    adjusted = {f: v * factor if f != "Volume" else v for f, v in FLAT_GUARD.items()}
    assert g.attribute_bar(adjusted, bins, DAY) == CLEAN
    assert g.attribute_bar(FLAT_GUARD, bins, DAY) == ((), ("Open", "High", "Low", "Close"))
```

The numbers: in `_two_days()` the 04:00-20:00 sum is 32 bins (32000), the
trade date's night span holds PREV 20:00-23:30 plus DAY 00:00-03:30 (16 bins,
16000) and the day's own evening DAY 20:00-23:30 (8 bins, 8000). 48000 is a
surplus of 16000 > `max(1600, 8000)` carried by the night span, so held; 40000
is a surplus of 8000 > `max(1600, 4000)` carried by the evening span, so held;
36000 (surplus 4000) is not above half of either span, so unexplained. With
`_bins()` alone each span holds 8000, so 40000 is held and 41000 (surplus 9000,
more than either span carries) is not. The Close edges are
`99.5 - 0.04975` and `100.5 + 0.05025`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — the new tests with
`AttributeError: module 'swingbot.core.marketdata.rth_guard' has no attribute 'ATTRIBUTION_SPANS'`
(also `guard_bar`, `close_in_range`, `attribute_bar`). The V266-7 tests still pass.

- [ ] **Step 3: Append the guard section**

Append at the end of `swingbot/core/marketdata/rth_guard.py` (after `bucketing`):

```python
#: --- the guard: attribute each field's discrepancy (V266-7b) ------------------------------

HELD = "held"
UNEXPLAINED = "unexplained"
#: Volume is held only past this surplus over the 04:00-20:00 sum (and past half
#: the 20:00-04:00 bins' volume, which must carry the surplus).
VOLUME_HOLD_PCT = 0.05
#: field -> the spans whose prints, when one of them explains the field's
#: discrepancy, hold the bar. A span is (start day offset, start time, end day
#: offset, end time), New York wall clock relative to the day; start inclusive,
#: end exclusive. High, Low and Volume take both spans outside 04:00-20:00
#: because Alpaca's bucketing is unmeasured (spec section 3).
_TRADE_DATE_NIGHT = (-1, TAPE_CLOSE, 0, TAPE_OPEN)    # 20:00 the evening before -> 04:00
_SAME_DAY_EVENING = (0, TAPE_CLOSE, 1, _MIDNIGHT)     # the calendar day's own 20:00-24:00
ATTRIBUTION_SPANS = {
    "Open": ((-1, TAPE_CLOSE, 0, RTH_OPEN),),         # overnight and premarket
    "High": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
    "Low": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
    "Close": (_SAME_DAY_EVENING,),                    # after 20:00: a calendar-day late print
    "Volume": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
}


def guard_bar(bins: pd.DataFrame, day: dt.date) -> dict[str, float] | None:
    """The baseline bar for ``day``: the rth rebuild with Volume summed over
    04:00-20:00 (today's SIP basis). None without a regular-session bin. Its
    Close is the approximate close (the cross print), the value the rebuild
    kill switch falls back to."""
    rth = rebuild_bar(bins, day)
    if rth is None:
        return None
    return {**rth, "Volume": rebuild_bar(bins, day, window="extended")["Volume"]}


def _in_range(value: float, low: float, high: float) -> bool:
    return low - price_tolerance(low) <= value <= high + price_tolerance(high)


def close_in_range(close: float, reference: Mapping[str, float]) -> bool:
    """True when ``close`` lies inside the reference bar's Low-High range, each
    edge widened by its price tolerance. NaN is never in range."""
    return _in_range(float(close), float(reference["Low"]), float(reference["High"]))


def _span(frame: pd.DataFrame, day: dt.date, span: tuple) -> pd.DataFrame:
    d0, t0, d1, t1 = span
    wall = _wall(frame)
    return frame.loc[(wall >= _at(day, d0, t0)) & (wall < _at(day, d1, t1))]


def _traded_at(value: float, outside: pd.DataFrame) -> bool:
    """Some bin of ``outside`` traded at ``value``, within tolerance (NaN never)."""
    tol = price_tolerance(value)
    return bool(((outside["Low"] - tol <= value) & (value <= outside["High"] + tol)).any())


def _open_verdict(value, reference, frame, day, outside: list) -> str | None:
    wall = _wall(frame)
    body = frame.loc[(wall >= _at(day, 0, RTH_OPEN)) & (wall < _at(day, 0, session_close(day)))]
    first = body.iloc[0]
    if _in_range(value, float(first["Low"]), float(first["High"])):
        return None
    return HELD if any(_traded_at(value, span) for span in outside) else UNEXPLAINED


def _high_verdict(value, reference, frame, day, outside) -> str | None:
    high = float(reference["High"])
    if abs(value - high) <= price_tolerance(high):
        return None
    # an empty span's max is NaN, which never reaches
    reached = value > high and any(float(span["High"].max()) >= value - price_tolerance(value)
                                   for span in outside)
    return HELD if reached else UNEXPLAINED


def _low_verdict(value, reference, frame, day, outside) -> str | None:
    low = float(reference["Low"])
    if abs(value - low) <= price_tolerance(low):
        return None
    reached = value < low and any(float(span["Low"].min()) <= value + price_tolerance(value)
                                  for span in outside)
    return HELD if reached else UNEXPLAINED


def _close_verdict(value, reference, frame, day, outside) -> str | None:
    if close_in_range(value, reference):
        return None
    return HELD if any(_traded_at(value, span) for span in outside) else UNEXPLAINED


def _volume_verdict(value, reference, frame, day, outside) -> str | None:
    base = float(reference["Volume"])
    if abs(value - base) <= VOLUME_TOL_PCT * abs(base):
        return None
    surplus = value - base
    nights = (float(span["Volume"].sum()) for span in outside)     # each span on its own
    held = any(surplus > max(VOLUME_HOLD_PCT * base, 0.5 * night) and night >= surplus
               for night in nights)
    return HELD if held else UNEXPLAINED


_VERDICTS = {"Open": _open_verdict, "High": _high_verdict, "Low": _low_verdict,
             "Close": _close_verdict, "Volume": _volume_verdict}


def attribute_bar(provider: Mapping[str, float], bins: pd.DataFrame,
                  day: dt.date) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """``(held, unexplained)`` fields of ``provider``'s bar for ``day``, each in
    FIELDS order: held when prints from one of the field's ATTRIBUTION_SPANS
    explain its discrepancy, unexplained for any other discrepancy. None when
    ``bins`` hold no regular-session bin for ``day``."""
    reference = guard_bar(bins, day)
    if reference is None:
        return None
    frame = bins.sort_index()
    verdicts = {f: _VERDICTS[f](float(provider[f]), reference, frame, day,
                                [_span(frame, day, s) for s in ATTRIBUTION_SPANS[f]])
                for f in FIELDS}
    return (tuple(f for f in FIELDS if verdicts[f] == HELD),
            tuple(f for f in FIELDS if verdicts[f] == UNEXPLAINED))
```

No import changes: `Mapping`, `pd`, `RTH_OPEN`, `TAPE_OPEN`, `TAPE_CLOSE` and
`session_close` are already imported by V266-7.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: PASS (58 tests), `0 failed`, `0 xfailed`.

- [ ] **Step 5: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`attribute_bar` is radon complexity 8, every `_*_verdict` at most 6).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard attribution -- hold a field only when prints outside its window explain it"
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
