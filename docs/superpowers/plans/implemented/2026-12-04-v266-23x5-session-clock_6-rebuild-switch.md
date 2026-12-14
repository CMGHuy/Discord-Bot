# v266 — One 23/5 session clock, RTH-only daily bars — Part 6: the bar-side kill switch (`RTH_BAR_SOURCE=rebuild`, basis `alpaca-rth`)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md) (§ 3, "Bar-side kill switch, ready before launch"; Tests; Rollout)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff apply to every task below.

Tasks: V266-13 (the switch in `providers/base.py`, `rth_guard.guard_frame`),
V266-13b (the Alpaca provider rebuilds daily bars; rebuild-aware batch sizes),
V266-14 (the `alpaca-rth` cache basis in `daily_delta`: folder, routing, no
cross-cache writes), V266-14b (a switch is one logged full refetch; the
yfinance fallback covers `alpaca-rth`). Both ledger rows were split at writing
time: V266-13 into the pure rule and the provider wiring, V266-14 because it
passed 20 KB; the index ledger carries all four rows.

What the switch does once `RTH_BAR_SOURCE=rebuild` is set (spec § 3):

- The Alpaca provider's `daily_bars` and `daily_bars_between` fetch the daily
  bars **and** the same dates' 30-minute bins (same adjustment) and return
  bars in today's measured basis: Open, High, Low from the regular-session
  bins with the closing cross, Volume from the 04:00-20:00 bins
  (`rth_guard.guard_bar`'s rules, vectorised as `rth_guard.guard_frame`),
  Close = the provider's daily close when `rth_guard.close_in_range` holds,
  else the 16:00 bin's Open. High and Low widen to the Close (the rebuild rule
  `H = max(.., C)`), so a bar never closes outside its own range.
- **`close_approx` is carried in the frame's `attrs`**, not as a column:
  `attrs["close_approx"]` (`base.CLOSE_APPROX_ATTR`) is a tuple of ISO dates
  whose Close fell back to the cross Open, and the provider logs
  `rth rebuild <ticker>: close_approx on <N> day(s), last <YYYY-MM-DD>` at
  INFO. The caches hold OHLCV only (`daily_delta._ohlcv` drops `attrs` and
  extra columns), so a column would never reach them; the log line is the
  durable trace. Changing the cache schema is out of scope.
- Every rebuilt frame carries `attrs["bar_basis"] = "alpaca-rth"`.
  `daily_delta` routes Alpaca symbols to basis `alpaca-rth`, cached under
  `market_data/daily_alpaca_rth/`, and refuses to write a frame across the two
  Alpaca caches either way. The switch makes that cache cold, so each symbol
  is refetched once (logged `full refetch (basis-switch)`); no window is ever
  compared against an `alpaca-all` bar, so there is no overlap-mismatch storm.
  Switching back finds the untouched `alpaca-all` file.
- **Rebuilt `alpaca-rth` bars are not guard-screened** (controller decision,
  2026-12-04): they are built from the same 30-minute bins the guard would
  attribute against, so the screen would be circular. `_guarded` already
  screens `alpaca-all` only (V266-12c); V266-14 pins it and says so in its
  docstring.

**Cost of the switch (known, accepted for a kill switch):** the full refetch
reads 30-minute bins over `DEFAULT_HISTORY_PERIOD` (`10y` today: about
80-115k rows, 8-12 pages per symbol). `symbols_per_request` and
`router.daily_bars_between` count those rows under `rebuild`, so a batch is
one symbol for the full history and a few for a delta window, each inside the
router's bulk deadline (`ALPACA_BARS_TIMEOUT_SECONDS`). A batch that still
misses is a miss: the symbol is served from yfinance for that call
(`yfinance-fallback`, never written to `alpaca-rth`) and retried next cycle,
so the cold cache fills over a few cycles at worst. `guard_frame` over ten
years of bins takes about 0.2 s per symbol (plan-time measurement).

# Phase 1 — Pre-launch set (kill switch)

### Task V266-13: `RTH_BAR_SOURCE` in `providers/base.py` and `rth_guard.guard_frame`

**Model:** opus — the vectorised rebuild must equal `guard_bar` day by day (closing cross, early close, missing cross, DST, weekend bins); a silent divergence would write a wrong basis into the kill-switch cache.

Needs V266-1 (`config.RTH_BAR_SOURCE`, select `provider`/`rebuild`) and V266-7b (`guard_bar`, `close_in_range`, the `rth_guard` helpers `_frame`, `_wall`, `_is_trading_day`, `FIELDS`).

**Files:**
- Modify: `swingbot/core/marketdata/providers/base.py` (import `config`; the switch constants and `rth_bar_source` after `PRICE_SOURCES`)
- Modify: `swingbot/core/marketdata/rth_guard.py` (`_offset`, `_keyed`, `guard_frame` directly after `close_in_range`)
- Create: `tests/marketdata/test_rth_rebuild_provider.py`

**Interfaces:**
- Consumes: `config.RTH_BAR_SOURCE` (V266-1); `rth_guard.guard_bar(bins, day)`, `rth_guard._frame(rows)`, `rth_guard._wall(bins)`, `rth_guard._is_trading_day(d)`, `rth_guard.FIELDS`, the session names `RTH_OPEN`, `TAPE_OPEN`, `TAPE_CLOSE`, `session_close` already imported by `rth_guard` (V266-7, V266-7b); test helpers `DAY` (2026-10-15), `PREV` (2026-10-14), `EARLY` (2026-11-27, 13:00 close), `FLAT_GUARD`, `_bins(day=DAY, start="00:00", end="23:30", price=100.0, volume=1000.0)`, `_set(bins, hhmm, day=DAY, **values)` from `tests/marketdata/test_rth_guard.py` (V266-7, V266-7b).
- Produces:
  - `base.BASIS_ALPACA_RTH = "alpaca-rth"`, `base.BAR_BASIS_ATTR = "bar_basis"`, `base.CLOSE_APPROX_ATTR = "close_approx"` (attrs key: tuple of ISO dates whose Close is the cross Open), `base.RTH_BAR_SOURCES = ("provider", "rebuild")`.
  - `base.rth_bar_source() -> str` — `config.RTH_BAR_SOURCE` read per call; unknown or unset → `"provider"`.
  - `rth_guard.guard_frame(bins: pd.DataFrame | None) -> pd.DataFrame` — `guard_bar` for every trading day the bins reach, one vectorised pass; naive `Date` index, `FIELDS` columns, float64; a row only for a day with a regular-session bin; empty frame (same columns) for `None`, empty or bins without a regular bin.

`guard_frame` exists because the rebuild (V266-13b) runs the guard's rules
over up to ten years of bins per symbol, inside the router's bulk deadline;
calling `guard_bar` once per day (each call re-filters the whole frame) is
quadratic. It keeps `guard_bar`'s rules exactly and is pinned against it.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_rth_rebuild_provider.py`:

```python
"""v266 V266-13/13b: the bar-side kill switch RTH_BAR_SOURCE=rebuild -- the
switch itself, rth_guard.guard_frame (guard_bar for every day in one pass),
and the Alpaca provider building daily bars in the measured basis."""
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import rth_guard as g
from swingbot.core.marketdata.providers import base
from tests.marketdata.test_rth_guard import DAY, EARLY, FLAT_GUARD, PREV, _bins, _set

FRI = date(2026, 10, 16)       # no closing-cross bin in its bins below
SAT = date(2026, 10, 17)       # weekend prints: no trading day
MON = date(2026, 10, 19)       # premarket only: no regular-session bin


#: --- the switch -------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [("provider", "provider"), ("rebuild", "rebuild"),
                                             ("REBUILD", "provider"), ("", "provider"),
                                             (None, "provider")])
def test_rth_bar_source_reads_config_per_call(monkeypatch, value, expected):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", value, raising=False)
    assert base.rth_bar_source() == expected


def test_rth_bar_source_without_the_field_is_provider(monkeypatch):
    monkeypatch.delattr(config, "RTH_BAR_SOURCE", raising=False)
    assert base.rth_bar_source() == "provider"


def test_basis_names_are_fixed():
    assert (base.BASIS_ALPACA_RTH, base.BAR_BASIS_ATTR, base.CLOSE_APPROX_ATTR) == (
        "alpaca-rth", "bar_basis", "close_approx")


#: --- guard_frame ------------------------------------------------------------------

def _mixed_bins() -> pd.DataFrame:
    day = _set(_set(_set(_bins(DAY), "16:00", Open=101.0), "11:00", High=103.0, Low=97.0),
               "02:00", High=110.0)                       # the night print stays out
    day = _set(day, "21:00", Volume=99999.0)              # the evening volume stays out
    early = _set(_bins(EARLY), "13:00", EARLY, Open=99.0)       # 13:00 is the cross on an early close
    return pd.concat([_bins(PREV), day, _bins(FRI, end="15:30"), _bins(SAT),
                      _bins(MON, start="04:00", end="09:00"), early])


def test_guard_frame_equals_guard_bar_day_by_day():
    bins = _mixed_bins()
    frame = g.guard_frame(bins)
    assert [ts.date() for ts in frame.index] == [PREV, DAY, FRI, EARLY]
    assert frame.index.name == "Date" and list(frame.columns) == list(g.FIELDS)
    for ts, row in frame.iterrows():
        assert row.to_dict() == pytest.approx(g.guard_bar(bins, ts.date()))


def test_guard_frame_rules_on_the_mixed_day():
    frame = g.guard_frame(_mixed_bins())
    assert frame.loc[pd.Timestamp(PREV)].to_dict() == FLAT_GUARD
    assert frame.loc[pd.Timestamp(DAY)].to_dict() == {
        "Open": 100.0, "High": 103.0, "Low": 97.0, "Close": 101.0, "Volume": 32000.0}
    assert frame.loc[pd.Timestamp(FRI), "Close"] == 100.0           # last body Close, no cross
    early = frame.loc[pd.Timestamp(EARLY)]
    assert (early["Close"], early["Low"]) == (99.0, 99.0)


def test_guard_frame_is_the_same_on_a_utc_index():
    bins = _mixed_bins()
    pd.testing.assert_frame_equal(g.guard_frame(bins.tz_convert("UTC")), g.guard_frame(bins))


@pytest.mark.parametrize("bins", [None, _bins().iloc[:0], _bins(MON, start="04:00", end="09:00")])
def test_guard_frame_without_a_regular_bin_is_empty(bins):
    frame = g.guard_frame(bins)
    assert frame.empty and list(frame.columns) == list(g.FIELDS)
```

`FRI`'s bins end at 15:30 (no cross bin: Close is the last body Close),
`SAT` is a weekend day with prints (no trading day), `MON` has premarket bins
only (no regular-session bin). The `_set(..., "13:00", EARLY, ...)` call names
its day: `_set` defaults to `DAY`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_rebuild_provider.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.providers.base' has no attribute 'rth_bar_source'` (and `BASIS_ALPACA_RTH`), and `AttributeError: module 'swingbot.core.marketdata.rth_guard' has no attribute 'guard_frame'`.

- [ ] **Step 3: Add the switch to `providers/base.py`**

In `swingbot/core/marketdata/providers/base.py`, add the config import above
the `asset_class` import, so the import block reads:

```python
import re
from zoneinfo import ZoneInfo

import pandas as pd

from swingbot import config
from swingbot.core.marketdata.asset_class import classify
```

(`swingbot.config` imports nothing from `swingbot`, so there is no cycle.)
Directly after the `PRICE_SOURCES = (...)` line, add:

```python
#: v266 bar-side kill switch (config.RTH_BAR_SOURCE, read per call). Under
#: "rebuild" the Alpaca provider builds daily bars from 30-minute bins and tags
#: each frame attrs[BAR_BASIS_ATTR] = BASIS_ALPACA_RTH; daily_delta keeps those
#: frames in their own cache and refuses them anywhere else.
BASIS_ALPACA_RTH = "alpaca-rth"
BAR_BASIS_ATTR = "bar_basis"
#: attrs key on a rebuilt frame: the ISO dates whose Close is the 16:00 cross
#: bin's Open because the provider's daily close fell outside the RTH range.
#: In memory only (the caches hold OHLCV); the provider logs it at INFO.
CLOSE_APPROX_ATTR = "close_approx"
RTH_BAR_SOURCES = ("provider", "rebuild")


def rth_bar_source() -> str:
    """config.RTH_BAR_SOURCE read per call (SIGHUP-safe); unknown or unset is
    "provider", today's bars."""
    value = getattr(config, "RTH_BAR_SOURCE", "provider")
    return value if value in RTH_BAR_SOURCES else "provider"
```

- [ ] **Step 4: Add `guard_frame` to `rth_guard.py`**

In `swingbot/core/marketdata/rth_guard.py`, directly after `close_in_range`
(V266-7b) and before `_span`, add:

```python
def _offset(t: dt.time) -> pd.Timedelta:
    return pd.Timedelta(hours=t.hour, minutes=t.minute)


def _keyed(frame: pd.DataFrame, keys: pd.DatetimeIndex, mask, keep: str) -> pd.DataFrame:
    """One row per key among the masked rows of the sorted ``frame``: the
    first (keep="first") or the last (keep="last"), indexed by its key."""
    sub, k = frame.loc[mask], keys[mask]
    pick = ~k.duplicated(keep=keep)
    out = sub.loc[pick]
    out.index = k[pick]
    return out


def guard_frame(bins: pd.DataFrame) -> pd.DataFrame:
    """guard_bar for every trading day the bins reach, in one vectorised pass:
    naive ``Date`` index, FIELDS columns, a row only for a day with a
    regular-session bin. Equal to guard_bar(bins, day) day by day (finite
    bins); the rebuild kill switch runs it over years of bins, where one
    guard_bar call per day is too slow."""
    if bins is None or bins.empty:
        return _frame({})
    frame = bins.sort_index()
    wall = _wall(frame)
    days = wall.normalize()
    tod = wall - days
    closes = {d: _offset(session_close(d.date())) for d in days.unique()}
    close_at = pd.TimedeltaIndex(days.map(closes))
    body = (tod >= _offset(RTH_OPEN)) & (tod < close_at)
    extended = (tod >= _offset(TAPE_OPEN)) & (tod < _offset(TAPE_CLOSE))
    grouped = frame.loc[body].groupby(days[body])
    out = pd.DataFrame({"Open": _keyed(frame, days, body, "first")["Open"],
                        "High": grouped["High"].max(), "Low": grouped["Low"].min()})
    last = _keyed(frame, days, body, "last")["Close"]
    cross = _keyed(frame, days, tod == close_at, "first")["Open"].reindex(out.index)
    close = cross.where(cross.notna(), last)
    out["High"] = out["High"].where(out["High"] >= close, close)
    out["Low"] = out["Low"].where(out["Low"] <= close, close)
    out["Close"] = close
    out["Volume"] = frame.loc[extended].groupby(days[extended])["Volume"].sum().reindex(out.index)
    out = out.loc[[_is_trading_day(d.date()) for d in out.index], list(FIELDS)].astype("float64")
    out.index = pd.DatetimeIndex(out.index, name="Date")
    return out
```

No import changes: `dt`, `pd`, `RTH_OPEN`, `TAPE_OPEN`, `TAPE_CLOSE` and
`session_close` are already imported (V266-7). Notes on exactness:
`_keyed` takes the first and last rows by position (`.iloc[0]`/`.iloc[-1]` in
`guard_bar`), not `groupby().first()`, which would skip NaN; High/Low widen to
the Close with `where`, the vectorised `max(.., close)`/`min(.., close)`;
Volume is the 04:00-20:00 sum, as `guard_bar` replaces the rth Volume.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_rebuild_provider.py tests/marketdata/test_rth_guard.py tests/marketdata/test_providers_base.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_rth_rebuild_provider.py`: 13 tests, checked in a plan-time harness over the V266-7/7b code).

- [ ] **Step 6: Import contract, syntax and complexity**

Run: `git grep -n "^from\|^import" swingbot/core/marketdata/rth_guard.py`
Expected: the same import lines as before this task (no new import).

Run: `python -m py_compile swingbot/core/marketdata/providers/base.py swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (radon at plan time: `guard_frame` 5, `_keyed` 1, `rth_bar_source` 2).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/providers/base.py swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_rebuild_provider.py
git commit -m "feat(v266): RTH_BAR_SOURCE switch and rth_guard.guard_frame (guard_bar for every day in one pass)"
```

### Task V266-13b: The Alpaca provider rebuilds daily bars under `RTH_BAR_SOURCE=rebuild`

**Model:** opus — wires the rebuild into the one provider path every daily-bar consumer reads (`daily_delta` and `data.py` through the router): the Close rule, the `attrs` tags, the per-call switch and the batch sizes that keep a ten-year refetch inside the bulk deadline all have to hold together.

Second of two tasks from the V266-13 row. Needs V266-13 (`rth_bar_source`, `BASIS_ALPACA_RTH`, `BAR_BASIS_ATTR`, `CLOSE_APPROX_ATTR`, `guard_frame`), V266-6 (`_daily_frames`, both daily methods return through it) and V266-8 (`AlpacaProvider.halfhour_bins`, `router.halfhour_bins`).

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_provider.py` (imports; `REBUILD_ROWS_PER_DAY`, `rows_per_symbol` and `symbols_per_request`; `rebuild_daily` after `_daily_frames`; `daily_bars`, `daily_bars_between`, new `_rebuilt`)
- Modify: `swingbot/core/marketdata/providers/router.py` (import `rows_per_symbol`; `daily_bars_between`'s batch size)
- Modify: `tests/marketdata/test_rth_rebuild_provider.py`

**Interfaces:**
- Consumes: V266-13's names above; `alpaca_provider._daily_frames(raw) -> dict` (V266-6); `AlpacaProvider.halfhour_bins(self, tickers, start: date, end: date, *, adjustment=Adjustment.ALL) -> dict[str, pd.DataFrame]` (V266-8; New York tz-aware bins from 20:00 the evening before `start` to midnight after `end`); `rth_guard.close_in_range(close, reference)` (V266-7b). Test helpers `FakeProvider`, `_use` and the `enabled` fixture from `tests/marketdata/test_provider_router.py` (exist; V266-8 adds `FakeProvider.halfhour_bins`).
- Produces:
  - `alpaca_provider.REBUILD_ROWS_PER_DAY = 48`; `alpaca_provider.rows_per_symbol(days: int) -> int` (rows one symbol's daily request over `days` calendar days reads; times 48 under `rebuild`); `alpaca_provider.symbols_per_request(period, now=None)` keeps its signature and its `provider` values.
  - `alpaca_provider.rebuild_daily(daily: pd.DataFrame, bins: pd.DataFrame | None, ticker: str = "") -> pd.DataFrame` — the measured-basis frame, `attrs == {"bar_basis": "alpaca-rth", "close_approx": (<ISO dates>,)}`.
  - Under `rebuild`, `AlpacaProvider.daily_bars` and `daily_bars_between` return rebuilt frames (a ticker without bins is absent); under `provider` they are byte-identical to V266-6's. `router.daily_bars`/`daily_bars_between` keep the `bar_basis` attr (`_tag` sets `source` only); V266-14 routes on it.

- [ ] **Step 1: Write the failing tests**

In `tests/marketdata/test_rth_rebuild_provider.py`, replace the import block
(from `from datetime import date` to the `tests.marketdata.test_rth_guard`
line) with:

```python
import logging
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import rth_guard as g
from swingbot.core.marketdata.providers import alpaca_provider as ap, base, router
from tests.marketdata.test_provider_router import FakeProvider, _use, enabled  # noqa: F401 (fixture)
from tests.marketdata.test_rth_guard import DAY, EARLY, FLAT_GUARD, PREV, _bins, _set
```

and append at the end of the file:

```python


#: --- the provider rebuild (V266-13b) ---------------------------------------------

NOW = datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc)      # Fri 11:00 ET


def _raw_day(day, **values):
    """One raw daily bar stamped 00:00 New York (04:00Z in October)."""
    bar = {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 32000.0, **values}
    return {"t": f"{day}T04:00:00Z", **bar}


def _raw_bins(frame):
    return [{"t": ts.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"), "o": r.Open,
             "h": r.High, "l": r.Low, "c": r.Close, "v": r.Volume} for ts, r in frame.iterrows()]


class _Client:
    """Answers a daily request with ``daily`` and a 30-minute one with ``bins``."""
    def __init__(self, daily, bins):
        self.daily, self.bins, self.requests = daily, bins, []

    def get_stock_bars(self, req):
        self.requests.append(req)
        return self.daily if str(req.timeframe) == "1Day" else self.bins


def _prov(client):
    return ap.AlpacaProvider("k", "s", "iex", client=client, now=lambda: NOW)


@pytest.fixture
def rebuild(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)


def _leaky(**daily):
    """DAY's bins with a night High and evening volume, and a provider bar
    that took both (High 110, Volume 40000)."""
    bins = _set(_set(_bins(DAY), "02:00", High=110.0), "21:00", Volume=8000.0)
    vendor = {"o": 99.9, "h": 110.0, "c": 100.02, "v": 40000.0, **daily}
    return _Client({"AAPL": [_raw_day(DAY, **vendor)]}, {"AAPL": _raw_bins(bins)})


def test_provider_mode_serves_the_vendor_bar_with_one_request(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    c = _leaky()
    df = _prov(c).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY), "High"] == 110.0 and len(c.requests) == 1
    assert base.BAR_BASIS_ATTR not in df.attrs


def test_rebuild_takes_ohl_from_rth_bins_and_volume_from_the_day_session(rebuild):
    c = _leaky()
    df = _prov(c).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY)].to_dict() == {
        "Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.02, "Volume": 32000.0}
    assert df.attrs == {"bar_basis": "alpaca-rth", "close_approx": ()}
    daily_req, bins_req = c.requests
    assert str(daily_req.timeframe) == "1Day" and str(bins_req.timeframe) == "30Min"
    assert {str(r.feed.value) for r in c.requests} == {"sip"}
    assert {str(r.adjustment.value) for r in c.requests} == {"all"}


def test_a_close_outside_the_rth_range_takes_the_cross_and_is_flagged(rebuild, caplog):
    caplog.set_level(logging.INFO, logger=ap.__name__)
    df = _prov(_leaky(c=104.0)).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY), "Close"] == 100.0           # the 16:00 bin's Open
    assert df.attrs["close_approx"] == ("2026-10-15",)
    assert "rth rebuild AAPL: close_approx on 1 day(s), last 2026-10-15" in caplog.messages


def test_a_close_just_past_the_high_is_kept_and_widens_the_high(rebuild):
    df = _prov(_leaky(c=100.53)).daily_bars(["AAPL"], "1mo")["AAPL"]   # tolerance 0.05025
    row = df.loc[pd.Timestamp(DAY)]
    assert (row["Close"], row["High"]) == (100.53, 100.53) and df.attrs["close_approx"] == ()


def test_days_and_tickers_without_regular_bins_are_absent(rebuild):
    bins = pd.concat([_bins(PREV, start="04:00", end="09:00"), _bins(DAY)])
    c = _Client({"AAPL": [_raw_day(PREV), _raw_day(DAY)], "MSFT": [_raw_day(DAY)]},
                {"AAPL": _raw_bins(bins)})
    out = _prov(c).daily_bars(["AAPL", "MSFT"], "1mo")
    assert set(out) == {"AAPL"} and [ts.date() for ts in out["AAPL"].index] == [DAY]


def test_daily_bars_between_rebuilds_with_the_requested_adjustment(rebuild):
    c = _leaky()
    out = _prov(c).daily_bars_between(["AAPL"], DAY, DAY, adjustment=ap.Adjustment.RAW)
    assert out["AAPL"].attrs["bar_basis"] == "alpaca-rth"
    assert out["AAPL"].loc[pd.Timestamp(DAY), "High"] == 100.5
    assert {str(r.adjustment.value) for r in c.requests} == {"raw"}
    assert c.requests[1].start == datetime(2026, 10, 15, 0, 0)    # 20:00 ET the evening before


def test_the_switch_is_read_on_every_call(monkeypatch):
    prov = _prov(_leaky())
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    assert base.BAR_BASIS_ATTR not in prov.daily_bars(["AAPL"], "1mo")["AAPL"].attrs
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    assert prov.daily_bars(["AAPL"], "1mo")["AAPL"].attrs["bar_basis"] == "alpaca-rth"


def test_symbols_per_request_counts_the_bins_under_rebuild(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    assert ap.symbols_per_request("2y", NOW) == 19                    # unchanged
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    assert ap.symbols_per_request("10y", NOW) == 1
    assert ap.symbols_per_request("1mo", NOW) == 6                   # (21 + 10) * 48 = 1488 rows


def test_router_between_batches_count_the_bins_under_rebuild(enabled, monkeypatch):
    _use(monkeypatch, FakeProvider(daily={"AAPL"}))
    seen = []
    monkeypatch.setattr(router, "_attempt_many",
                        lambda method, batches, *args: seen.append(batches) or [])
    tickers = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(120)]
    start, end = date(2026, 9, 16), date(2026, 10, 16)               # 30 days
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    router.daily_bars_between(tickers, start, end)
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    router.daily_bars_between(tickers, start, end)
    plain, rebuilt = seen
    assert len(plain) == 1 and len(plain[0]) == 120
    assert max(len(b) for b in rebuilt) == ap.ROWS_PER_PAGE // ap.rows_per_symbol(30)
    assert sum(len(b) for b in rebuilt) == 120
```

`_leaky()` is a day whose provider bar took a night High (110) and evening
volume (40000) while its bins show both outside 04:00-20:00; the rebuild must
answer the bins' basis. The router test lists 120 symbols (`TAA`..`TEP`, as
V266-8's batch test) over a 30-day window: one batch under `provider`, six per
batch under `rebuild` (`(20 + 10) * 48 = 1440` rows).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_rebuild_provider.py`
Expected: FAIL — the rebuild tests serve the vendor bar (`High == 110.0`, one request, no `bar_basis`), `AttributeError: ... has no attribute 'REBUILD_ROWS_PER_DAY'`/`'rows_per_symbol'`, and the router still packs 120 symbols into one batch under `rebuild`. The V266-13 tests and `test_provider_mode_serves_the_vendor_bar_with_one_request` pass.

- [ ] **Step 3: Provider imports and rebuild-aware batch size**

In `swingbot/core/marketdata/providers/alpaca_provider.py`, the base import
(as V266-3 left it) becomes, with the `rth_guard` import above it:

```python
from swingbot.core.marketdata import rth_guard
from swingbot.core.marketdata.providers.base import (
    BAR_BASIS_ATTR, BASIS_ALPACA_RTH, CLOSE_APPROX_ATTR, NY, SIP_DELAY, rth_bar_source,
    to_alpaca_symbol, to_yf_daily, to_yf_hourly)
```

(`rth_guard` imports only the stdlib, pandas and `session` at module level;
it reaches the router lazily, so `router -> alpaca_provider -> rth_guard` has
no cycle.) Replace the whole `symbols_per_request` function with:

```python
#: v266 RTH_BAR_SOURCE=rebuild: 30-minute rows per symbol-day a rebuilt daily
#: request also reads (46 live bins under 23/5, rounded up, as the router's
#: HALFHOUR_ROWS_PER_DAY).
REBUILD_ROWS_PER_DAY = 48


def rows_per_symbol(days: int) -> int:
    """Rows one symbol's daily request over ``days`` calendar days reads: its
    daily bars, times the 30-minute bins per day under RTH_BAR_SOURCE=rebuild
    (the rebuild fetches those bins in the same call)."""
    rows = days * 252 // 365 + 10
    return rows * REBUILD_ROWS_PER_DAY if rth_bar_source() == "rebuild" else rows


def symbols_per_request(period: str, now: datetime = None) -> int:
    """Symbols whose daily bars for `period` fit one 10k-row page (v106 T13a);
    v266: under RTH_BAR_SOURCE=rebuild the 30-minute bins count too."""
    now = now or datetime.now(timezone.utc)
    return max(1, ROWS_PER_PAGE // rows_per_symbol((now - _start_for(period, now)).days))
```

- [ ] **Step 4: `rebuild_daily`**

Directly after `_daily_frames` (V266-6), add:

```python
def rebuild_daily(daily: pd.DataFrame, bins: pd.DataFrame | None, ticker: str = "") -> pd.DataFrame:
    """v266 RTH_BAR_SOURCE=rebuild: the provider's daily frame rebuilt in the
    measured basis from the same pass's 30-minute ``bins``. Open, High, Low
    from the regular-session bins with the closing cross, Volume over
    04:00-20:00 (rth_guard.guard_frame); Close = the provider's close when it
    lies inside that RTH range (rth_guard.close_in_range), else the 16:00
    cross bin's Open, that date listed in attrs[CLOSE_APPROX_ATTR]. High and
    Low widen to the Close, as in the rebuild rule. A day without a
    regular-session bin is dropped. Tagged attrs[BAR_BASIS_ATTR] = BASIS_ALPACA_RTH."""
    guard = rth_guard.guard_frame(bins)
    days = daily.index.intersection(guard.index)
    out = guard.loc[days].copy()
    vendor = daily.loc[days, "Close"].astype("float64")
    ok = pd.Series([rth_guard.close_in_range(c, {"Low": lo, "High": hi})
                    for c, lo, hi in zip(vendor, out["Low"], out["High"])], index=days, dtype=bool)
    out["Close"] = vendor.where(ok, out["Close"])
    out["High"] = out[["High", "Close"]].max(axis=1)
    out["Low"] = out[["Low", "Close"]].min(axis=1)
    approx = tuple(ts.date().isoformat() for ts in days[~ok.to_numpy()])
    out.attrs = {BAR_BASIS_ATTR: BASIS_ALPACA_RTH, CLOSE_APPROX_ATTR: approx}
    if approx:
        log.info("rth rebuild %s: close_approx on %d day(s), last %s", ticker, len(approx), approx[-1])
    return out
```

- [ ] **Step 5: The two daily methods**

In `class AlpacaProvider`, replace `daily_bars` and `daily_bars_between` (both
end in `return _daily_frames(raw)` since V266-6) with the following, which
also adds `_rebuilt` directly after them:

```python
    def daily_bars(self, tickers, period):
        now = self._now()
        start = _start_for(period, now)
        frames = _daily_frames(self._bars(tickers, TimeFrame.Day, start))
        if rth_bar_source() != "rebuild":
            return frames
        return self._rebuilt(frames, start.astimezone(NY).date(), now.astimezone(NY).date(),
                             Adjustment.ALL)

    def daily_bars_between(self, tickers, start, end, *, adjustment=Adjustment.ALL):
        """v171 D4: daily bars dated start..end (inclusive), SIP, Adjustment.ALL.
        v232: ``adjustment`` (default ALL, unchanged) lets the live-replay
        reconciliation ask for RAW and SPLIT bars; nothing else passes it.
        v266: under RTH_BAR_SOURCE=rebuild the bars are rebuilt (_rebuilt)."""
        lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
        hi = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
        frames = _daily_frames(self._bars(tickers, TimeFrame.Day, lo, hi, adjustment=adjustment))
        if rth_bar_source() != "rebuild":
            return frames
        return self._rebuilt(frames, start, end, adjustment)

    def _rebuilt(self, frames, start, end, adjustment):
        """v266 RTH_BAR_SOURCE=rebuild: each daily frame rebuilt from 30-minute
        bins of the same dates and adjustment (rebuild_daily). A ticker whose
        bins did not come back, or that keeps no day, is absent: a miss."""
        if not frames:
            return {}
        bins = self.halfhour_bins(list(frames), start, end, adjustment=adjustment)
        out = {t: rebuild_daily(daily, bins.get(t), t) for t, daily in frames.items()}
        return {t: df for t, df in out.items() if not df.empty}
```

The switch is read once per call, so one call never mixes bases; `start` for
`daily_bars` is the request's own start (`_start_for`), in New York dates.

- [ ] **Step 6: Router batch size for ranged daily bars**

In `swingbot/core/marketdata/providers/router.py`, the `alpaca_provider`
import becomes:

```python
from swingbot.core.marketdata.providers.alpaca_provider import (
    ROWS_PER_PAGE, AlpacaAuthError, AlpacaMiss, AlpacaProvider, rows_per_symbol,
    symbols_per_request)
```

and in `daily_bars_between` replace

```python
    rows = (end - start).days * 252 // 365 + 10
    n = max(1, ROWS_PER_PAGE // rows)
```

with

```python
    n = max(1, ROWS_PER_PAGE // rows_per_symbol((end - start).days))   # v266: bins count under rebuild
```

(`router.daily_bars` already sizes its batches with `symbols_per_request`,
which now counts the bins.) Under `provider` both sizes are unchanged, so
`tests/marketdata/test_alpaca_provider.py::test_symbols_per_request_fits_one_page`
and the router's batch tests pass untouched.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_rebuild_provider.py tests/marketdata/test_alpaca_provider.py tests/marketdata/test_provider_router.py tests/marketdata/test_data_alpaca_routing.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_rth_rebuild_provider.py`: 22 tests, checked in the plan-time harness).

- [ ] **Step 8: Syntax and complexity**

Run: `python -m py_compile swingbot/core/marketdata/providers/alpaca_provider.py swingbot/core/marketdata/providers/router.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (radon at plan time: `rebuild_daily` 4, `_rebuilt` 5, `rows_per_symbol` 2, `daily_bars` 2, `daily_bars_between` 2).

- [ ] **Step 9: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_provider.py swingbot/core/marketdata/providers/router.py tests/marketdata/test_rth_rebuild_provider.py
git commit -m "feat(v266): RTH_BAR_SOURCE=rebuild -- the Alpaca provider builds daily bars from RTH bins"
```

### Task V266-14: The `alpaca-rth` cache basis in `daily_delta`: folder, routing, no cross-cache writes

**Model:** opus — routes every Alpaca symbol to a third single-basis cache on a hot-reloaded switch: the folder, the source/basis refusal both ways, the fetch filters and the not-screened rule decide whether the switch fills a clean cache or corrupts one.

First of two tasks from the V266-14 row (split at writing time over 20 KB; V266-14b names the switch on the cold path). Needs V266-13 (`BASIS_ALPACA_RTH`, `BAR_BASIS_ATTR`, `rth_bar_source`), V266-13b (the provider serves tagged frames) and V266-12c (`_guarded`, the same `write_daily` lines).

**Files:**
- Modify: `swingbot/core/marketdata/data_store.py` (`ALPACA_RTH_DAILY_DIR` after `ALPACA_DAILY_DIR`)
- Modify: `swingbot/core/marketdata/daily_delta.py` (module docstring's cache list; base import; `_SOURCES`, `_ALPACA_BASES`; `basis_for`, `_alpaca_dir`, `cache_file`; `_bar_basis_ok`, `_check_source`; `_guarded` docstring; `_alpaca_only`, `provider_window`, `provider_full`)
- Create: `tests/marketdata/test_daily_delta_rth_basis.py`

**Interfaces:**
- Consumes: `base.BASIS_ALPACA_RTH`, `base.BAR_BASIS_ATTR`, `base.rth_bar_source()` (V266-13); `write_daily(..., today=None, now=None, anchor_checked=None)` (V266-3); `_guarded(ticker, closed, basis, now)` (V266-12c); `router.halfhour_bins` (V266-8, monkeypatched). Test helpers `Market`, `PRICE` from `tests/marketdata/daily_fakes.py` (exist; `Market.frame(basis, as_of, start=None, end=None)` tags `source="alpaca"` only for `BASIS_ALPACA`).
- Produces:
  - `data_store.ALPACA_RTH_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca_rth")`.
  - `daily_delta.BASIS_ALPACA_RTH` (re-exported from `base`); `daily_delta._ALPACA_BASES = (BASIS_ALPACA, BASIS_ALPACA_RTH)`.
  - `basis_for(ticker)` → `"alpaca-rth"` for an Alpaca symbol under `rebuild`, read per call; `cache_file(ticker, "alpaca-rth")` → `market_data/daily_alpaca_rth/<SYM>_daily.csv` (sidecar beside it).
  - `_check_source` raises `ValueError("... cannot be written to the <basis> cache")` for a frame tagged `bar_basis="alpaca-rth"` aimed at any other cache and for an untagged frame aimed at `alpaca-rth`.
  - `_alpaca_only(frames, basis=BASIS_ALPACA)`; `provider_window`/`provider_full` keep only frames of the asked Alpaca basis (a frame of the other one is a miss).

Why nothing else changes: a switch never compares an `alpaca-rth` window
with an `alpaca-all` bar, because the two live in different files; the cold
`alpaca-rth` file takes one full refetch, after which its own deltas and
overlap checks run on its own bars. `needs_full_refetch` keeps its `event`
rule for yfinance only. Readers that go through `basis_for`/`cache_file`
(`read_daily`, `analytics.fingerprints.bars_signature`,
`scripts/ops/v250_churn_probe.py`) follow the switch with no edit; the admin's
`freshness.page_daily` reads the yfinance file only, as before.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_daily_delta_rth_basis.py`:

```python
"""v266 V266-14/14b: the alpaca-rth cache basis (RTH_BAR_SOURCE=rebuild) in
daily_delta: its own folder, routing by the switch per call, frames never
crossing the two Alpaca caches, no guard screen for rebuilt bars, and one
full refetch on a switch (no overlap-mismatch storm)."""
import os
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import router
from tests.marketdata.daily_fakes import PRICE, Market

T0, T1 = date(2026, 9, 30), date(2026, 10, 16)
RTH, ALL = dd.BASIS_ALPACA_RTH, dd.BASIS_ALPACA


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "DELTA_WINDOW_MAX_DAYS", 30)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(config, "ALPACA_ENABLED", True)
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    data_store.clear_normalized_frame_cache()


def _switch(monkeypatch, value):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", value, raising=False)


def _rebuilt(df):
    """A provider frame as the rebuild serves it: tagged, prices 1 % off the
    alpaca-all bars (so any cross-cache overlap check would mismatch)."""
    out = df.copy()
    out[PRICE] = out[PRICE] * 1.01
    out.attrs = {"source": "alpaca", "bar_basis": RTH, "close_approx": ()}
    return out


def test_basis_for_follows_the_switch_on_every_call(monkeypatch):
    assert dd.basis_for("AAPL") == ALL
    _switch(monkeypatch, "rebuild")
    assert dd.basis_for("AAPL") == RTH and dd.basis_for("SAP.DE") == dd.BASIS_YF
    monkeypatch.setattr(config, "ALPACA_ENABLED", False)
    assert dd.basis_for("AAPL") == dd.BASIS_YF


def test_alpaca_rth_has_its_own_folder_and_sidecar():
    assert data_store.ALPACA_RTH_DAILY_DIR == os.path.join("market_data", "daily_alpaca_rth")
    assert dd.cache_file("aapl", RTH) == os.path.join("market_data", "daily_alpaca_rth", "AAPL_daily.csv")
    assert dd.meta_path("AAPL", RTH).endswith(os.path.join("daily_alpaca_rth", "AAPL_daily.meta.json"))
    assert dd.cache_file("AAPL", ALL) == os.path.join("market_data", "daily_alpaca", "AAPL_daily.csv")


def test_frames_never_cross_the_two_alpaca_caches():
    plain = Market().frame(ALL, T1)
    rebuilt = _rebuilt(plain)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-all cache"):
        dd.write_daily("AAPL", rebuilt, basis=ALL, full=True, today=T1)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-rth cache"):
        dd.write_daily("AAPL", plain, basis=RTH, full=True, today=T1)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-rth cache"):
        dd.write_daily("AAPL", Market().frame(dd.BASIS_YF, T1), basis=RTH, full=True, today=T1)
    out = dd.write_daily("AAPL", rebuilt, basis=RTH, full=True, today=T1)
    assert out.index.max() == pd.Timestamp("2026-10-15")
    assert dd.read_meta("AAPL", RTH).basis == RTH
    assert not os.path.exists(dd.cache_file("AAPL", ALL))


def test_provider_fetchers_keep_only_frames_of_the_asked_basis(monkeypatch):
    plain = Market().frame(ALL, T1)
    answer = {"AAPL": _rebuilt(plain), "MSFT": plain}
    monkeypatch.setattr(router, "daily_bars_between", lambda tickers, start, end: dict(answer))
    monkeypatch.setattr(router, "daily_bars", lambda tickers, period, yf_fetch: dict(answer))
    assert set(dd.provider_window(["AAPL", "MSFT"], T0, T1, RTH)) == {"AAPL"}
    assert set(dd.provider_window(["AAPL", "MSFT"], T0, T1, ALL)) == {"MSFT"}
    assert set(dd.provider_full(["AAPL", "MSFT"], RTH)) == {"AAPL"}
    assert set(dd.provider_full(["AAPL", "MSFT"], ALL)) == {"MSFT"}


def test_rebuilt_bars_are_never_guard_screened(monkeypatch):
    calls = []
    monkeypatch.setattr(router, "halfhour_bins", lambda tickers, start, end: calls.append(list(tickers)))
    now = datetime(2026, 10, 16, 21, 0, tzinfo=timezone.utc)        # Fri 17:00 ET: Oct 16 persistable
    plain = Market().frame(ALL, T1)
    dd.write_daily("AAPL", _rebuilt(plain), basis=RTH, full=True, now=now)
    assert calls == [] and dd.read_daily("AAPL", RTH).index.max() == pd.Timestamp(T1)
    dd.write_daily("AAPL", plain, basis=ALL, full=True, now=now)   # control: alpaca-all is screened
    assert calls == [["AAPL"]]
```

The guard test's control write proves the fake `router.halfhour_bins` is the
one `_guarded` would call (it returns `None`: no provider, bars pass
unchecked).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_rth_basis.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.daily_delta' has no attribute 'BASIS_ALPACA_RTH'` at import.

- [ ] **Step 3: The cache folder**

In `swingbot/core/marketdata/data_store.py`, directly after the
`ALPACA_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca")` line, add:

```python
#: v266: the alpaca-rth daily cache (RTH_BAR_SOURCE=rebuild), in its own folder
#: so switching back to "provider" finds the alpaca-all files untouched; only
#: daily_delta.write_daily writes it.
ALPACA_RTH_DAILY_DIR = os.path.join(DATA_DIR, "daily_alpaca_rth")
```

- [ ] **Step 4: Basis names, routing and paths in `daily_delta`**

In `swingbot/core/marketdata/daily_delta.py`, the module docstring's first
lines

```text
Two caches, one basis per file, frames never cross:
  * ``alpaca-all``: ``market_data/daily_alpaca/<SYM>_daily.csv``, Alpaca SIP
    daily bars, ``Adjustment.ALL``, for every symbol the scan routes to Alpaca.
```

become

```text
Three caches, one basis per file, frames never cross:
  * ``alpaca-all``: ``market_data/daily_alpaca/<SYM>_daily.csv``, Alpaca SIP
    daily bars, ``Adjustment.ALL``, for every symbol the scan routes to Alpaca.
  * ``alpaca-rth`` (v266, ``RTH_BAR_SOURCE=rebuild``):
    ``market_data/daily_alpaca_rth/<SYM>_daily.csv``, the Alpaca provider's
    daily bars rebuilt from 30-minute bins (frames tagged
    ``attrs["bar_basis"] = "alpaca-rth"``), for every Alpaca symbol while the
    switch is on. Switching back finds the alpaca-all file untouched.
```

The base import becomes:

```python
from swingbot.core.marketdata.providers.base import (
    BAR_BASIS_ATTR, BASIS_ALPACA_RTH, NY, SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_YF,
    is_alpaca_eligible, rth_bar_source)
```

Replace the `_SOURCES = {...}` line with:

```python
#: v266: alpaca-rth (RTH_BAR_SOURCE=rebuild) is a third single-basis cache, fed
#: only by frames the provider tagged attrs[BAR_BASIS_ATTR] = BASIS_ALPACA_RTH.
_SOURCES = {BASIS_ALPACA: {SOURCE_ALPACA}, BASIS_ALPACA_RTH: {SOURCE_ALPACA},
            BASIS_YF: {SOURCE_YF, SOURCE_FALLBACK}}
_ALPACA_BASES = (BASIS_ALPACA, BASIS_ALPACA_RTH)
```

Replace `basis_for` and `cache_file` with:

```python
def basis_for(ticker: str) -> str:
    """The cache this symbol lives in: the one the scan routes it to. v266:
    an Alpaca symbol under RTH_BAR_SOURCE=rebuild lives in alpaca-rth (read
    per call, so a SIGHUP flips the next fetch)."""
    if config.ALPACA_ENABLED and is_alpaca_eligible(ticker):
        return BASIS_ALPACA_RTH if rth_bar_source() == "rebuild" else BASIS_ALPACA
    return BASIS_YF


def _alpaca_dir(basis: str) -> str | None:
    return {BASIS_ALPACA: data_store.ALPACA_DAILY_DIR,
            BASIS_ALPACA_RTH: data_store.ALPACA_RTH_DAILY_DIR}.get(basis)


def cache_file(ticker: str, basis: str) -> str:
    folder = _alpaca_dir(basis)
    if folder is not None:
        return os.path.join(folder, f"{data_store.safe_symbol(ticker)}_daily.csv")
    return data_store.cache_path(ticker, "daily")
```

- [ ] **Step 5: Frames never cross the two Alpaca caches**

Replace `_check_source` with:

```python
def _bar_basis_ok(frame: pd.DataFrame, basis: str) -> bool:
    """v266: a rebuilt frame (attrs bar_basis alpaca-rth) belongs in the
    alpaca-rth cache only, and that cache takes nothing else (known-traps:
    never write a frame across caches)."""
    return (frame.attrs.get(BAR_BASIS_ATTR) == BASIS_ALPACA_RTH) == (basis == BASIS_ALPACA_RTH)


def _check_source(ticker: str, fresh: pd.DataFrame, basis: str) -> None:
    src = fresh.attrs.get("source")
    if src not in _SOURCES[basis] or not _bar_basis_ok(fresh, basis):
        raise ValueError(f"{ticker}: a {src!r} frame (bar_basis {fresh.attrs.get(BAR_BASIS_ATTR)!r}) "
                         f"cannot be written to the {basis} cache")
```

The message keeps `cannot be written`, which
`tests/marketdata/test_daily_delta_parity.py` matches. Replace `_guarded`'s
docstring (V266-12c) with the following; its body is unchanged, because
`if basis != BASIS_ALPACA` already lets `alpaca-rth` through unscreened:

```python
    """v266: the RTH guard, before the lease (its 30-minute fetch never runs
    under it). alpaca-all only: new bars from the first held field on are
    dropped; a held rewrite empties the frame, so the whole cached frame
    stays. Logs and counts. alpaca-rth bars are never screened: they are
    rebuilt from the guard's own 30-minute bins, so attribution would be
    circular (controller decision, 2026-12-04)."""
```

Replace `_alpaca_only`, `provider_window` and `provider_full` with:

```python
def _alpaca_only(frames: dict, basis: str = BASIS_ALPACA) -> dict:
    """The Alpaca frames that belong in ``basis``' cache. A frame of the other
    Alpaca basis (RTH_BAR_SOURCE flipped between basis_for and the fetch) is
    a miss here, never a write."""
    return {t: df for t, df in frames.items()
            if df.attrs.get("source") == SOURCE_ALPACA and _bar_basis_ok(df, basis)}


def provider_window(tickers: list[str], start: date, end: date, basis: str) -> dict[str, pd.DataFrame]:
    if basis in _ALPACA_BASES:
        got = _alpaca_only(router.daily_bars_between(tickers, start, end), basis)
        provider = PROVIDER_ALPACA
    else:
        got = _yf_frames(tickers, start=start.isoformat(), end=(end + timedelta(days=1)).isoformat())
        provider = PROVIDER_YF
    _count(provider, len(tickers), len(got))
    return got


def provider_full(tickers: list[str], basis: str) -> dict[str, pd.DataFrame]:
    if basis in _ALPACA_BASES:
        frames = router.daily_bars(tickers, config.DEFAULT_HISTORY_PERIOD, lambda ts, p: {})
        got, provider = _alpaca_only(frames, basis), PROVIDER_ALPACA
    else:
        got, provider = _yf_frames(tickers, period="max"), PROVIDER_YF
    _count(provider, len(tickers), len(got))
    return got
```

- [ ] **Step 6: Run the tests to verify they pass, with the writer's existing tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_rth_basis.py tests/marketdata/test_daily_delta.py tests/marketdata/test_daily_delta_parity.py tests/marketdata/test_daily_delta_guard.py tests/marketdata/test_persist_rule.py tests/admin_snapshots/test_bars_signature.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_daily_delta_rth_basis.py`: 5 tests; it and the first four files checked in the plan-time harness).

- [ ] **Step 7: Syntax and complexity**

Run: `python -m py_compile swingbot/core/marketdata/daily_delta.py swingbot/core/marketdata/data_store.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (radon at plan time: `_alpaca_only` 4, `basis_for` 4, `_check_source` 3, `cache_file` 2, `provider_window` 2, `provider_full` 2).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/data_store.py swingbot/core/marketdata/daily_delta.py tests/marketdata/test_daily_delta_rth_basis.py
git commit -m "feat(v266): alpaca-rth cache basis -- own folder, switch routing, no cross-cache writes"
```

### Task V266-14b: A switch is one full refetch per symbol: `basis-switch` and the `alpaca-rth` fallback

**Model:** sonnet — two small, fully specified changes on the cold path (a named reason, one widened condition), pinned by multi-cycle scenarios over the existing fakes.

Second of two tasks from the V266-14 row. Needs V266-14 (`BASIS_ALPACA_RTH` in `daily_delta`, `_ALPACA_BASES`, `cache_file` for `alpaca-rth`, the test file and its helpers `_switch`, `_rebuilt`, `RTH`, `ALL`, `T0`, `T1`) and V266-3b (`_full_basis`/`_delta_basis` with the trailing `now`).

**Files:**
- Modify: `swingbot/core/marketdata/daily_delta.py` (docstring `cold`/`misses` rules; `_SIBLING`; `_switched`, `_cold_reason`; one line each in `_delta_basis` and `_full_basis`)
- Modify: `tests/marketdata/test_daily_delta_rth_basis.py`

**Interfaces:**
- Consumes: V266-14's names above; `delta_update(tickers, *, asker, today=None, now=None, fetch_window=None, fetch_full=None)` (V266-3b); `_log_refusals` (exists: logs `daily delta <T> (<basis>): full refetch (<reason>)`, DEBUG for `"cold"` only, INFO otherwise). Test helpers `Market.providers(as_of) -> (window, full)` (records `m.calls`; `m.missing` answers `{}`) from `tests/marketdata/daily_fakes.py`; `Asker` from `swingbot.core.marketdata.shared.kinds`.
- Produces: `daily_delta._SIBLING = {BASIS_ALPACA: BASIS_ALPACA_RTH, BASIS_ALPACA_RTH: BASIS_ALPACA}`; `daily_delta._switched(ticker: str, basis: str) -> bool`; `daily_delta._cold_reason(ticker, df, meta, basis, today) -> str | None` (ticker added, first; `"basis-switch"` for a missing file whose sibling Alpaca basis has one); `_full_basis` serves a cold miss of either Alpaca basis from the yfinance basis (`yfinance-fallback`).

What it proves: switching `RTH_BAR_SOURCE` to `rebuild` costs one full
refetch per symbol, logged at INFO as `full refetch (basis-switch)` (a plain
`cold` file stays at DEBUG), never an overlap check against the `alpaca-all`
bars; switching back finds the `alpaca-all` file warm (no second refetch);
and a rebuild that misses on a cold symbol serves yfinance for that call
instead of nothing, writing no `alpaca-rth` file, so the next cycle retries.

- [ ] **Step 1: Write the failing tests**

In `tests/marketdata/test_daily_delta_rth_basis.py`, add `import logging`
above `import os`, and
`from swingbot.core.marketdata.shared.kinds import Asker` below the
`providers import router` line. Then append at the end of the file:

```python


#: --- the switch on the cold path (V266-14b) ---------------------------------------

LOG = "swingbot.core.marketdata.daily_delta"


def _fakes(m, as_of):
    """Market's window/full fakes; an alpaca-rth request answers rebuilt frames."""
    window, full = m.providers(as_of)

    def tag(frames, basis):
        return {t: _rebuilt(df) for t, df in frames.items()} if basis == RTH else frames
    return (lambda t, s, e, b: tag(window(t, s, e, b), b)), (lambda t, b: tag(full(t, b), b))


def _fulls(m):
    return [c for c in m.calls if c[0] == "full"]


def _close(df, day="2026-10-15"):
    return float(df.loc[pd.Timestamp(day), "Close"])


def test_switching_to_rebuild_refetches_once_and_never_compares_caches(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=LOG)
    m = Market()
    dd.write_daily("AAPL", m.frame(ALL, T0), basis=ALL, full=True, today=T0)
    seeded = dd.read_daily("AAPL", ALL)
    before = os.stat(dd.cache_file("AAPL", ALL)).st_mtime_ns
    _switch(monkeypatch, "rebuild")
    fw, ff = _fakes(m, T1)
    first = dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=fw, fetch_full=ff)
    second = dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=fw, fetch_full=ff)
    assert _fulls(m) == [("full", RTH, ("AAPL",))]
    assert (LOG, logging.INFO,
            "daily delta AAPL (alpaca-rth): full refetch (basis-switch)") in caplog.record_tuples
    assert not any("overlap" in r.getMessage() for r in caplog.records)
    assert _close(dd.read_daily("AAPL", RTH)) == pytest.approx(_close(m.frame(ALL, T1)) * 1.01)
    pd.testing.assert_frame_equal(first["AAPL"], second["AAPL"], check_freq=False)
    assert os.stat(dd.cache_file("AAPL", ALL)).st_mtime_ns == before
    pd.testing.assert_frame_equal(dd.read_daily("AAPL", ALL), seeded, check_freq=False)


def test_switching_back_finds_the_alpaca_all_cache_warm(monkeypatch):
    m = Market()
    dd.write_daily("AAPL", m.frame(ALL, T0), basis=ALL, full=True, today=T0)
    _switch(monkeypatch, "rebuild")
    fw, ff = _fakes(m, T1)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=fw, fetch_full=ff)
    _switch(monkeypatch, "provider")
    out = dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=fw, fetch_full=ff)
    assert _fulls(m) == [("full", RTH, ("AAPL",))]                  # no second refetch
    assert dd.read_daily("AAPL", ALL).index.max() == pd.Timestamp("2026-10-15")
    assert _close(out["AAPL"]) == pytest.approx(_close(m.frame(ALL, T1)))


def test_a_cold_alpaca_rth_miss_falls_back_to_yfinance_for_this_call(monkeypatch):
    _switch(monkeypatch, "rebuild")
    m = Market()
    m.missing.add(("full", RTH))
    fw, ff = _fakes(m, T1)
    out = dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=fw, fetch_full=ff)
    assert out["AAPL"].attrs["source"] == "yfinance-fallback"
    assert not os.path.exists(dd.cache_file("AAPL", RTH))
```

The `alpaca-rth` fakes serve the Market series 1 % off the `alpaca-all` bars,
so a window compared across the two caches would fail the overlap check
(`DELTA_OVERLAP_TOLERANCE = 1e-4`): the absence of any `overlap` log line is
the "no storm" proof.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_rth_basis.py`
Expected: FAIL — `test_switching_to_rebuild_refetches_once_and_never_compares_caches` (the reason is logged as `cold` at DEBUG, not `basis-switch` at INFO) and `test_a_cold_alpaca_rth_miss_falls_back_to_yfinance_for_this_call` (`KeyError: 'AAPL'`: the cold miss is served nothing). `test_switching_back_finds_the_alpaca_all_cache_warm` already passes after V266-14 (it pins the rollback); the V266-14 tests pass.

- [ ] **Step 3: Document the two rules**

In the module docstring of `swingbot/core/marketdata/daily_delta.py`, in the
`cold` rule, `no CSV -> "cold";` becomes
`no CSV -> "cold" ("basis-switch" when the other Alpaca basis has a file);`
and in the `misses` rule, `a cold\n           alpaca-all full miss` becomes
`a cold\n           Alpaca (alpaca-all or alpaca-rth) full miss` (rewrap the
lines to the docstring's width).

- [ ] **Step 4: The cold path names the switch**

Directly below `_ALPACA_BASES` (V266-14), add:

```python
#: the other Alpaca basis: its file existing makes a cold file a basis switch.
_SIBLING = {BASIS_ALPACA: BASIS_ALPACA_RTH, BASIS_ALPACA_RTH: BASIS_ALPACA}
```

Replace `_cold_reason` with:

```python
def _switched(ticker: str, basis: str) -> bool:
    """v266: a cold Alpaca file whose sibling basis has one -- RTH_BAR_SOURCE
    just moved this symbol, so its one full refetch is logged at INFO."""
    sibling = _SIBLING.get(basis)
    return sibling is not None and os.path.exists(cache_file(ticker, sibling))


def _cold_reason(ticker: str, df, meta: DailyMeta | None, basis: str, today: date) -> str | None:
    if df is None:
        return "basis-switch" if _switched(ticker, basis) else "cold"
    if meta is None or not meta.last_verified:
        return "no-meta"
    if meta.basis != basis:
        return "basis"
    if delta_window(meta, today) is None:
        return "window-cap"
    return None
```

In `_delta_basis`, the reasons line becomes

```python
    reasons = {t: _cold_reason(t, cached[t], metas[t], basis, today) for t in group}
```

(`_delta_basis` is the only caller: `git grep -n "_cold_reason(" swingbot tests` shows the definition and this line only.)

- [ ] **Step 5: The yfinance fallback covers both Alpaca bases**

In `_full_basis` (as V266-3b left it) replace

```python
    if basis == BASIS_ALPACA and cold_miss:
```

with

```python
    if basis in _ALPACA_BASES and cold_miss:
```

Then check that no other basis test was missed:

Run: `git grep -nE "== BASIS_ALPACA([^_]|$)" swingbot/core/marketdata/daily_delta.py`
Expected: no output (`_guarded`'s `if basis != BASIS_ALPACA` screens `alpaca-all` only, on purpose).

- [ ] **Step 6: Run the tests to verify they pass, with the delta's existing tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_rth_basis.py tests/marketdata/test_daily_delta.py tests/marketdata/test_daily_delta_parity.py tests/marketdata/test_daily_delta_guard.py tests/scanning/test_crawl_delta_path.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_daily_delta_rth_basis.py`: 8 tests, checked in the plan-time harness).

- [ ] **Step 7: Syntax and complexity**

Run: `python -m py_compile swingbot/core/marketdata/daily_delta.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (radon at plan time: `_cold_reason` 7, `_switched` 2; `_full_basis` unchanged).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/daily_delta.py tests/marketdata/test_daily_delta_rth_basis.py
git commit -m "feat(v266): a RTH_BAR_SOURCE switch is one logged full refetch; cold alpaca-rth misses fall back to yfinance"
```

