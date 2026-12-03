# v259 Plan A, part 1: reader and live input

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

This part builds the pure intraday trend reader (`swingbot/core/market/intraday_trend.py`), the live Yahoo SPY 15-minute adapter (`swingbot/core/marketdata/spy_intraday.py`) and the Yahoo-vs-v162-store vendor agreement script. Nothing here touches the scan, the database or Discord; later parts consume these names exactly as the index's Contracts section fixes them.

# Phase 1: The pure reader

### Task V259-1: Reader bars: constants, session hours, usable bars, VWAP, EMAs, raw states

**Model:** opus — the no-lookahead boundary and the session trim every later number rests on

**Files:**
- Create: `swingbot/core/market/intraday_trend.py`
- Create: `tests/market/test_intraday_trend_bars.py` (suite `market-signals`, which owns `tests/market/`)

**Interfaces:**
- Consumes: `swingbot.core.market.session` — `RTH_OPEN` (`time(9, 30)`), `NYSE_HOLIDAYS`, `session_close(d) -> time` (13:00 on an early close). Existing, unchanged.
- Produces (index Contracts, final): `INTERVAL`, `EMA_FAST`, `EMA_SLOW`, `CONFIRM_BARS`, `OPENING_BARS`, `STALE_MINUTES`, `HISTORY_SESSIONS`, `MIN_HISTORY_BARS` (= 63), the state names `UP DOWN NEUTRAL UNKNOWN OFF_HOURS`, `REASON_SHORT_HISTORY REASON_STALE REASON_OFF_HOURS`, `SessionHours`, `session_hours(day)`, `IntradayTrend`, `Flip`, `usable_bars(bars_15m, *, now_et)`, `bar_table(bars)`; private `_raw_states(table)` and `_require_naive(index, now_et)` for V259-2.
- Test builders other tasks import from this test module: `day_bars(day, closes, *, volume=1000.0, spread=0.5, start=time(9, 30))`, `session_days(n, end)`, `history(n, end, close_of)`, `flat_history(n, end, level=100.0)`.

The reader is pure: no network, no store, no wall clock. Bars arrive with a **naive America/New_York bar-start** index (the v162 store convention). `usable_bars` is the no-lookahead boundary: a bar starting at `t` survives only when `t + 15 min <= now_et`, only when it sits inside its own session (open inclusive; the bar must close at or before the session close, so 13:00 on an early close), and only in the last `HISTORY_SESSIONS` sessions present. `usable_bars(None, ...)` returns an empty frame (the adapter's failure value, V259-3), so `classify` (V259-2) can report it as stale. Session hours come from `session.py`, never from `history_store._regular_hours` (it ignores early closes).

- [ ] **Step 1: Write the failing test**

Create `tests/market/test_intraday_trend_bars.py`:

```python
"""v259 V259-1: the intraday reader's bar layer (spec § 1 rules 1-6)."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from swingbot.core.market import intraday_trend as it

TODAY = date(2026, 11, 25)          # a Wednesday, full session
EARLY = date(2026, 11, 27)          # Friday after Thanksgiving: 13:00 close
HOLIDAY = date(2026, 11, 26)        # Thanksgiving


def day_bars(day, closes, *, volume=1000.0, spread=0.5, start=time(9, 30)):
    """Bars for one day starting at ``start``; High/Low straddle Close, so the
    typical price equals the close and VWAP is a volume-weighted mean of closes."""
    idx = pd.date_range(datetime.combine(day, start), periods=len(closes), freq="15min")
    c = np.asarray(closes, dtype="float64")
    vol = np.broadcast_to(np.asarray(volume, dtype="float64"), c.shape).copy()
    return pd.DataFrame({"Open": c, "High": c + spread, "Low": c - spread, "Close": c,
                         "Volume": vol}, index=idx)


def session_days(n, end):
    """The ``n`` NYSE sessions ending at ``end`` (inclusive), oldest first."""
    days, day = [], end
    while len(days) < n:
        if it.session_hours(day) is not None:
            days.append(day)
        day -= timedelta(days=1)
    return days[::-1]


def bars_per_session(day):
    hours = it.session_hours(day)
    return int((hours.close - hours.open) / it.INTERVAL)


def history(n, end, close_of):
    """``n`` full sessions ending at ``end``; ``close_of(session_no, bar_no)`` sets closes."""
    frames = [day_bars(d, [close_of(s, b) for b in range(bars_per_session(d))])
              for s, d in enumerate(session_days(n, end))]
    return pd.concat(frames)


def flat_history(n, end, level=100.0):
    return history(n, end, lambda s, b: level)


def test_frozen_constants_are_the_spec():
    assert it.INTERVAL == timedelta(minutes=15)
    assert (it.EMA_FAST, it.EMA_SLOW, it.CONFIRM_BARS, it.OPENING_BARS) == (9, 21, 2, 2)
    assert (it.STALE_MINUTES, it.HISTORY_SESSIONS, it.MIN_HISTORY_BARS) == (30, 10, 63)
    assert (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS) == (
        "UP", "DOWN", "NEUTRAL", "UNKNOWN", "OFF_HOURS")
    assert (it.REASON_SHORT_HISTORY, it.REASON_STALE, it.REASON_OFF_HOURS) == (
        "short_history", "stale", "off_hours")


def test_session_hours_normal_early_close_holiday_and_weekend():
    normal = it.session_hours(TODAY)
    assert (normal.day, normal.open, normal.close) == (
        TODAY, datetime(2026, 11, 25, 9, 30), datetime(2026, 11, 25, 16, 0))
    assert it.session_hours(EARLY).close == datetime(2026, 11, 27, 13, 0)
    assert it.session_hours(HOLIDAY) is None
    assert it.session_hours(date(2026, 11, 28)) is None      # Saturday
    with pytest.raises(dataclasses.FrozenInstanceError):
        normal.close = normal.open


def test_result_types_are_frozen():
    trend = it.IntradayTrend(it.NEUTRAL, None, None, None, None, None, None, None)
    flip = it.Flip(datetime(2026, 11, 25, 10, 30), it.NEUTRAL, it.UP, 101.0, 100.5, 100.4, 100.2)
    for obj, field in ((trend, "state"), (flip, "to_state")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, field, it.DOWN)


def test_an_unclosed_bar_is_dropped():
    bars = day_bars(TODAY, [100, 101, 102, 103])           # starts 09:30 .. 10:15
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 10, 20))
    assert list(kept.index.strftime("%H:%M")) == ["09:30", "09:45", "10:00"]
    at_close = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 10, 30))
    assert len(at_close) == 4                                # 10:15 + 15 min == now -> closed


def test_bars_outside_the_session_are_dropped():
    pre = day_bars(TODAY, [99, 99], start=time(9, 0))       # 09:00, 09:15
    regular = day_bars(TODAY, [100] * 26)                    # 09:30 .. 15:45
    post = day_bars(TODAY, [101, 101], start=time(16, 0))
    kept = it.usable_bars(pd.concat([pre, regular, post]), now_et=datetime(2026, 11, 25, 20, 0))
    assert kept.index.min() == datetime(2026, 11, 25, 9, 30)
    assert kept.index.max() == datetime(2026, 11, 25, 15, 45)
    assert len(kept) == 26


def test_early_close_drops_bars_from_13_00():
    bars = day_bars(EARLY, [100] * 20)                       # 09:30 .. 14:15
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 27, 18, 0))
    assert kept.index.max() == datetime(2026, 11, 27, 12, 45)
    assert len(kept) == 14


def test_holiday_bars_are_dropped():
    bars = day_bars(HOLIDAY, [100] * 4)
    assert it.usable_bars(bars, now_et=datetime(2026, 11, 26, 18, 0)).empty


def test_history_is_trimmed_to_the_last_ten_sessions():
    bars = flat_history(14, TODAY)
    kept = it.usable_bars(bars, now_et=datetime(2026, 11, 25, 17, 0))
    sessions = sorted(set(kept.index.date))
    assert sessions == session_days(10, TODAY)


def test_none_and_empty_input_give_an_empty_frame():
    for frame in (None, day_bars(TODAY, [])):
        out = it.usable_bars(frame, now_et=datetime(2026, 11, 25, 11, 0))
        assert out.empty and list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_tz_aware_input_or_clock_raises():
    bars = day_bars(TODAY, [100, 101])
    aware = bars.tz_localize("America/New_York")
    with pytest.raises(ValueError):
        it.usable_bars(aware, now_et=datetime(2026, 11, 25, 11, 0))
    with pytest.raises(ValueError):
        it.usable_bars(bars, now_et=pd.Timestamp("2026-11-25 11:00", tz="America/New_York"))


def test_vwap_uses_typical_price_and_resets_each_session():
    first = pd.DataFrame({"Open": [100.0, 102.0], "High": [103.0, 104.0], "Low": [99.0, 101.0],
                          "Close": [101.0, 102.5], "Volume": [1000.0, 3000.0]},
                         index=pd.date_range("2026-11-24 09:30", periods=2, freq="15min"))
    second = day_bars(TODAY, [110.0], volume=500.0)
    table = it.bar_table(pd.concat([first, second]))
    tp0, tp1 = (103 + 99 + 101) / 3, (104 + 101 + 102.5) / 3
    assert table["vwap"].iloc[0] == pytest.approx(tp0)
    assert table["vwap"].iloc[1] == pytest.approx((tp0 * 1000 + tp1 * 3000) / 4000)
    assert table["vwap"].iloc[2] == pytest.approx(110.0)        # reset at the new session
    assert list(table["session"]) == [date(2026, 11, 24)] * 2 + [TODAY]
    assert list(table["bar_no"]) == [0, 1, 0]


def test_zero_volume_leaves_vwap_missing_and_the_raw_state_neutral():
    table = it.bar_table(day_bars(TODAY, [100, 101, 102, 103], volume=0.0))
    assert table["vwap"].isna().all()
    assert set(table["raw"]) == {it.NEUTRAL}


def test_emas_are_pandas_ewm_without_adjust_across_sessions():
    table = it.bar_table(pd.concat([day_bars(date(2026, 11, 24), [10.0]), day_bars(TODAY, [20.0])]))
    assert list(table["ema_fast"]) == pytest.approx([10.0, 12.0])          # alpha 2/10
    assert list(table["ema_slow"]) == pytest.approx([10.0, 10.0 + 10.0 / 11.0])  # alpha 2/22


@pytest.mark.parametrize("close, vwap, fast, slow, bar_no, raw", [
    (101.0, 100.0, 100.5, 100.2, 2, "UP"),
    (99.0, 100.0, 100.1, 100.4, 2, "DOWN"),
    (101.0, 100.0, 100.1, 100.4, 2, "NEUTRAL"),     # close above VWAP, EMAs down
    (99.0, 100.0, 100.5, 100.2, 2, "NEUTRAL"),      # close below VWAP, EMAs up
    (100.0, 100.0, 100.5, 100.2, 2, "NEUTRAL"),     # close on VWAP
    (101.0, 100.0, 100.3, 100.3, 2, "NEUTRAL"),     # EMAs equal
    (101.0, float("nan"), 100.5, 100.2, 2, "NEUTRAL"),  # no VWAP
    (101.0, 100.0, 100.5, 100.2, 0, "NEUTRAL"),     # opening window, bar 1
    (99.0, 100.0, 100.1, 100.4, 1, "NEUTRAL"),      # opening window, bar 2
])
def test_raw_state_table(close, vwap, fast, slow, bar_no, raw):
    row = pd.DataFrame({"Close": [close], "vwap": [vwap], "ema_fast": [fast],
                        "ema_slow": [slow], "bar_no": [bar_no]})
    assert list(it._raw_states(row)) == [raw]


def test_a_rising_session_reads_up_after_the_opening_window():
    bars = pd.concat([flat_history(9, date(2026, 11, 24)),
                      day_bars(TODAY, [100, 100.5, 101, 101.5, 102])])
    table = it.bar_table(it.usable_bars(bars, now_et=datetime(2026, 11, 25, 11, 0)))
    today = table[table["session"] == TODAY]
    assert list(today["raw"]) == ["NEUTRAL", "NEUTRAL", "UP", "UP", "UP"]
    flat = table[table["session"] != TODAY]
    assert set(flat["raw"]) == {it.NEUTRAL}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/market/test_intraday_trend_bars.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.market.intraday_trend'`.

- [ ] **Step 3: Write the implementation**

Create `swingbot/core/market/intraday_trend.py`:

```python
"""v259: the intraday market trend reader (spec § 1).

Pure: no network, store or wall clock. Bars arrive as SPY 15-minute bars with
a naive America/New_York bar-START index (the v162 store convention); only the
live adapter (`marketdata/spy_intraday.py`) converts timezones. The live scan
and the Plan B replay call the same functions, so they read the same trend.

The frozen constants below are pinned by tests/market/test_intraday_trend_bars.py;
changing any is not a new idea (spec § 4.4).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from swingbot.core.market import session as _session

INTERVAL = timedelta(minutes=15)
EMA_FAST = 9
EMA_SLOW = 21
CONFIRM_BARS = 2
OPENING_BARS = 2
STALE_MINUTES = 30
HISTORY_SESSIONS = 10
#: Fewer closed bars than this -> UNKNOWN, reason short_history (rule 5).
MIN_HISTORY_BARS = EMA_SLOW * 3

UP, DOWN, NEUTRAL, UNKNOWN, OFF_HOURS = "UP", "DOWN", "NEUTRAL", "UNKNOWN", "OFF_HOURS"
REASON_SHORT_HISTORY, REASON_STALE, REASON_OFF_HOURS = "short_history", "stale", "off_hours"

OHLCV = ("Open", "High", "Low", "Close", "Volume")


@dataclass(frozen=True)
class SessionHours:
    day: date
    open: datetime            # naive America/New_York
    close: datetime           # naive America/New_York; 13:00 on an early close


@dataclass(frozen=True)
class IntradayTrend:
    state: str                # UP | DOWN | NEUTRAL | UNKNOWN | OFF_HOURS
    since: datetime | None    # naive NY bar close the current state was confirmed
    last_bar_close: datetime | None
    vwap: float | None
    ema_fast: float | None
    ema_slow: float | None
    raw_state: str | None     # this bar's unconfirmed reading
    reason: str | None        # None, or REASON_*


@dataclass(frozen=True)
class Flip:
    at: datetime              # naive NY close of the confirming bar
    from_state: str
    to_state: str
    close: float
    vwap: float | None
    ema_fast: float
    ema_slow: float


def session_hours(day: date) -> SessionHours | None:
    """The NYSE regular session of ``day`` (early closes end at 13:00), or None
    on a weekend or a full-day holiday."""
    if day.weekday() >= 5 or day in _session.NYSE_HOLIDAYS:
        return None
    return SessionHours(day=day,
                        open=datetime.combine(day, _session.RTH_OPEN),
                        close=datetime.combine(day, _session.session_close(day)))


def _require_naive(index, now_et: datetime) -> None:
    if getattr(index, "tz", None) is not None:
        raise ValueError("bars_15m must carry a naive America/New_York index; "
                         "the live adapter converts, the reader never does")
    if getattr(now_et, "tzinfo", None) is not None:
        raise ValueError("now_et must be a naive America/New_York datetime")


def _frame(bars_15m: pd.DataFrame | None) -> pd.DataFrame:
    """OHLCV floats on a sorted, de-duplicated DatetimeIndex; None -> empty."""
    if bars_15m is None:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in OHLCV},
                            index=pd.DatetimeIndex([]))
    out = bars_15m[list(OHLCV)].astype("float64")
    out.index = pd.DatetimeIndex(out.index)
    out = out[~out.index.duplicated(keep="last")]
    return out.sort_index()


def _session_mask(index: pd.DatetimeIndex) -> np.ndarray:
    """True for bars that open at or after their session's open and close at or
    before its close; False on non-session days."""
    days = index.normalize()
    hours = {d: session_hours(d.date()) for d in days.unique()}
    opens = pd.DatetimeIndex(days.map({d: h.open if h else pd.NaT for d, h in hours.items()}))
    closes = pd.DatetimeIndex(days.map({d: h.close if h else pd.NaT for d, h in hours.items()}))
    return np.asarray((index >= opens) & (index + INTERVAL <= closes))


def _last_sessions(frame: pd.DataFrame) -> pd.DataFrame:
    days = frame.index.normalize()
    keep = days.unique()[-HISTORY_SESSIONS:]
    return frame[days.isin(keep)]


def usable_bars(bars_15m: pd.DataFrame | None, *, now_et: datetime) -> pd.DataFrame:
    """Closed bars only (rule 1), inside each session's open-close (rule 2),
    from the last HISTORY_SESSIONS sessions present (rule 3)."""
    frame = _frame(bars_15m)
    _require_naive(frame.index, now_et)
    if frame.empty:
        return frame
    frame = frame[frame.index + INTERVAL <= now_et]
    frame = frame[_session_mask(frame.index)]
    return _last_sessions(frame)


def _raw_states(table: pd.DataFrame) -> pd.Series:
    """Rule 6: UP when close > VWAP and fast > slow, DOWN when both below,
    else NEUTRAL; the first OPENING_BARS bars of a session are NEUTRAL.
    A missing VWAP compares False both ways, so it reads NEUTRAL."""
    up = (table["Close"] > table["vwap"]) & (table["ema_fast"] > table["ema_slow"])
    down = (table["Close"] < table["vwap"]) & (table["ema_fast"] < table["ema_slow"])
    opening = table["bar_no"] < OPENING_BARS
    raw = np.select([opening.to_numpy(), up.to_numpy(), down.to_numpy()],
                    [NEUTRAL, UP, DOWN], default=NEUTRAL)
    return pd.Series(raw, index=table.index, dtype=object)


def bar_table(bars: pd.DataFrame) -> pd.DataFrame:
    """``usable_bars`` output plus session, vwap (rule 4), ema_fast/ema_slow
    (rule 5), bar_no (0-based inside its session) and raw (rule 6)."""
    out = bars.copy()
    days = out.index.normalize()
    out["session"] = pd.Series(out.index.date, index=out.index, dtype=object)
    typical = (out["High"] + out["Low"] + out["Close"]) / 3.0
    cum_pv = (typical * out["Volume"]).groupby(days).cumsum()
    cum_v = out["Volume"].groupby(days).cumsum()
    out["vwap"] = (cum_pv / cum_v.where(cum_v > 0)).astype("float64")
    out["ema_fast"] = out["Close"].ewm(span=EMA_FAST, adjust=False).mean()
    out["ema_slow"] = out["Close"].ewm(span=EMA_SLOW, adjust=False).mean()
    out["bar_no"] = out.groupby(days).cumcount().astype("int64")
    out["raw"] = _raw_states(out)
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/market/test_intraday_trend_bars.py`
Expected: PASS. If `days.map(dict)` returns an object index on the installed pandas, keep the `pd.DatetimeIndex(...)` wrap; the NaT entries must compare False.

- [ ] **Step 5: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (every function here is well under 15).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/market/intraday_trend.py tests/market/test_intraday_trend_bars.py
git commit -m "feat(v259): intraday trend reader bar layer -- session hours, closed bars, VWAP, EMAs, raw states"
```

### Task V259-2: Reader states: `classify` and `flips`

**Model:** opus — confirmation, staleness and off-hours rules decide every hold, and live/replay must read them identically

**Files:**
- Modify: `swingbot/core/market/intraday_trend.py` (append below `bar_table`)
- Create: `tests/market/test_intraday_trend_classify.py`

**Interfaces:**
- Consumes (V259-1): `usable_bars`, `bar_table`, `_require_naive`, `SessionHours`, `session_hours`, `IntradayTrend`, `Flip`, the constants and state/reason names; test builders `day_bars`, `session_days`, `history`, `flat_history`, `TODAY`, `EARLY` from `tests.market.test_intraday_trend_bars`.
- Produces (index Contracts, final):
  - `classify(bars_15m: pd.DataFrame | None, *, now_et: datetime, session: SessionHours | None) -> IntradayTrend`. `None` bars are accepted (the adapter's failure value) and read as `UNKNOWN`/`stale` once the opening window has passed.
  - `flips(bars_15m: pd.DataFrame, session: SessionHours) -> list[Flip]`, ordered by `at`.

Rule order inside `classify` (spec § 1 rules 7–9): tz check first (raises `ValueError`), then **off hours** (`session` None, `now_et < open` or `now_et >= close` → `OFF_HOURS`/`off_hours`), then **stale** (today's newest closed bar closed more than `STALE_MINUTES` before `now_et`, or no bar for today once `open + OPENING_BARS × INTERVAL` has passed → `UNKNOWN`/`stale`), then **short history** (fewer than `MIN_HISTORY_BARS` closed bars in the trimmed frame → `UNKNOWN`/`short_history`), then the confirmed state. Inside the opening window with no bar yet the reader is not stale: the confirmed state is the session's starting `NEUTRAL`.

Confirmation (rule 7) starts every session at `NEUTRAL`; a raw state becomes the confirmed state once it holds on `CONFIRM_BARS` consecutive closed bars of the session. `since` is the close of the confirming bar, or None while the session's starting `NEUTRAL` still stands.

`flips()` walks one session with the session close as its clock, so it sees every bar of that session and no later one. Two rules keep it equal to calling `classify` at each bar close (pinned by a parity test). A change confirmed while the trimmed frame still has fewer than `MIN_HISTORY_BARS` bars is not a flip, because `classify` reads `UNKNOWN` then. A change confirmed by the bar that closes at the session close is not a flip either, because `classify` reads `OFF_HOURS` at that instant. A live caller that holds a frame with Yahoo's still-forming bar must pass `usable_bars(frame, now_et=now)` to `flips()`. `flips()` only knows the session close, and that is V259-10's job.

- [ ] **Step 1: Write the failing test**

Create `tests/market/test_intraday_trend_classify.py`:

```python
"""v259 V259-2: classify and flips (spec § 1 rules 3, 5, 7-9)."""
from __future__ import annotations

import math
from datetime import date, datetime

import pandas as pd
import pytest

from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import (
    EARLY, TODAY, day_bars, flat_history, history, session_days)

YESTERDAY = date(2026, 11, 24)
SESSION = it.session_hours(TODAY)
CHOPPY = [100, 100, 100.5, 101, 101.5, 102, 101.5, 101, 100.5, 100, 99.5, 99, 98.5, 98,
          98.5, 99, 99.5, 100, 100.5, 101, 101.5, 101, 101, 101, 101, 101]


def at(hh, mm, day=TODAY):
    return datetime(day.year, day.month, day.day, hh, mm)


def with_today(closes, **kw):
    """Nine flat sessions at 100, then today's closes from 09:30."""
    return pd.concat([flat_history(9, YESTERDAY), day_bars(TODAY, closes, **kw)])


def test_a_steady_rise_confirms_up_at_10_30():
    bars = with_today([100, 100, 100.5, 101, 101.5, 102])
    trend = it.classify(bars, now_et=at(11, 0), session=SESSION)
    assert (trend.state, trend.since, trend.reason) == (it.UP, at(10, 30), None)
    assert (trend.raw_state, trend.last_bar_close) == (it.UP, at(11, 0))
    table = it.bar_table(it.usable_bars(bars, now_et=at(11, 0)))
    assert trend.vwap == pytest.approx(table["vwap"].iloc[-1])
    assert (trend.ema_fast, trend.ema_slow) == pytest.approx(
        (table["ema_fast"].iloc[-1], table["ema_slow"].iloc[-1]))


def test_a_steady_fall_confirms_down_at_10_30():
    trend = it.classify(with_today([100, 100, 99.5, 99, 98.5]), now_et=at(10, 45), session=SESSION)
    assert (trend.state, trend.since) == (it.DOWN, at(10, 30))


def test_one_raw_bar_is_not_enough():
    trend = it.classify(with_today([100, 100, 100.5]), now_et=at(10, 15), session=SESSION)
    assert (trend.state, trend.since, trend.raw_state) == (it.NEUTRAL, None, it.UP)


def test_a_one_bar_spike_never_flips_up():
    bars = with_today([100] * 6 + [101] + [100] * 10)           # spike bar closes 11:15
    trend = it.classify(bars, now_et=at(11, 30), session=SESSION)
    assert (trend.state, trend.since) == (it.NEUTRAL, None)
    assert all(f.to_state != it.UP for f in it.flips(bars, SESSION))


def test_the_opening_window_cannot_confirm_a_state():
    trend = it.classify(with_today([100, 103]), now_et=at(10, 0), session=SESSION)
    assert (trend.state, trend.raw_state) == (it.NEUTRAL, it.NEUTRAL)


def test_an_unclosed_last_bar_changes_nothing():
    closed = with_today([100, 100, 100.5, 101, 101.5, 102])               # last starts 10:45
    forming = pd.concat([closed, day_bars(TODAY, [40.0], start=at(11, 0).time())])
    now = at(11, 10)
    assert it.classify(forming, now_et=now, session=SESSION) == it.classify(
        closed, now_et=now, session=SESSION)


def test_ten_and_two_hundred_sessions_read_the_same():
    long = history(200, TODAY, lambda s, b: 100 + 2 * math.sin((s * 26 + b) / 7))
    short = long[long.index >= pd.Timestamp(session_days(10, TODAY)[0])]
    now = at(14, 7)
    assert it.classify(long, now_et=now, session=SESSION) == it.classify(
        short, now_et=now, session=SESSION)
    assert it.flips(long, SESSION) == it.flips(short, SESSION)


@pytest.mark.parametrize("session, now", [
    (None, at(11, 0)),
    (SESSION, at(9, 29)),
    (SESSION, at(16, 0)),
    (SESSION, at(18, 30)),
    (it.session_hours(EARLY), at(13, 0, EARLY)),
    (it.session_hours(date(2026, 11, 28)), at(11, 0, date(2026, 11, 28))),   # Saturday -> None
])
def test_off_hours(session, now):
    trend = it.classify(with_today([100] * 26), now_et=now, session=session)
    assert trend == it.IntradayTrend(it.OFF_HOURS, None, None, None, None, None, None,
                                     it.REASON_OFF_HOURS)


def test_an_early_close_session_is_open_until_13_00():
    early = it.session_hours(EARLY)
    bars = pd.concat([flat_history(9, date(2026, 11, 25)), day_bars(EARLY, [100] * 13)])
    trend = it.classify(bars, now_et=at(12, 59, EARLY), session=early)
    assert trend.state == it.NEUTRAL and trend.reason is None


def test_stale_when_the_newest_bar_is_more_than_30_minutes_old():
    bars = with_today([100] * 5)                                  # newest closes 10:45
    assert it.classify(bars, now_et=at(11, 15), session=SESSION).state == it.NEUTRAL
    stale = it.classify(bars, now_et=at(11, 16), session=SESSION)
    assert (stale.state, stale.reason, stale.last_bar_close) == (
        it.UNKNOWN, it.REASON_STALE, at(10, 45))


def test_no_bar_today_is_stale_only_after_the_opening_window():
    bars = flat_history(9, YESTERDAY)
    early = it.classify(bars, now_et=at(9, 59), session=SESSION)
    assert (early.state, early.since, early.reason) == (it.NEUTRAL, None, None)
    late = it.classify(bars, now_et=at(10, 0), session=SESSION)
    assert (late.state, late.reason) == (it.UNKNOWN, it.REASON_STALE)


def test_no_bars_at_all_reads_stale():
    trend = it.classify(None, now_et=at(11, 0), session=SESSION)
    assert (trend.state, trend.reason, trend.last_bar_close) == (it.UNKNOWN, it.REASON_STALE, None)


def test_short_history_boundary_is_63_closed_bars():
    bars = pd.concat([flat_history(2, YESTERDAY), day_bars(TODAY, [100] * 11)])   # 52 + 11
    short = it.classify(bars, now_et=at(12, 0), session=SESSION)                  # 62 closed
    assert (short.state, short.reason) == (it.UNKNOWN, it.REASON_SHORT_HISTORY)
    enough = it.classify(bars, now_et=at(12, 15), session=SESSION)                # 63 closed
    assert (enough.state, enough.reason) == (it.NEUTRAL, None)


def test_zero_volume_today_reads_neutral_without_vwap():
    trend = it.classify(with_today([100, 100, 101, 102, 103], volume=0.0),
                        now_et=at(10, 45), session=SESSION)
    assert (trend.state, trend.vwap) == (it.NEUTRAL, None)


def test_tz_aware_input_raises_even_off_hours():
    aware = with_today([100] * 4).tz_localize("America/New_York")
    with pytest.raises(ValueError):
        it.classify(aware, now_et=at(11, 0), session=None)
    with pytest.raises(ValueError):
        it.classify(with_today([100] * 4), now_et=pd.Timestamp("2026-11-25 11:00", tz="UTC"),
                    session=SESSION)


def test_flips_on_a_choppy_session_chain_and_start_neutral():
    found = it.flips(with_today(CHOPPY), SESSION)
    assert [(f.at, f.from_state, f.to_state) for f in found] == [
        (at(10, 30), it.NEUTRAL, it.UP), (at(12, 0), it.UP, it.NEUTRAL),
        (at(12, 45), it.NEUTRAL, it.DOWN), (at(14, 15), it.DOWN, it.NEUTRAL),
        (at(15, 0), it.NEUTRAL, it.UP)]
    assert found[0].from_state == it.NEUTRAL
    assert (found[0].at, found[0].to_state) == (at(10, 30), it.UP)
    for before, after in zip(found, found[1:]):
        assert after.from_state == before.to_state and after.at > before.at
    assert all(f.to_state != f.from_state for f in found)


def test_flips_equal_classify_at_every_bar_close():
    bars = with_today(CHOPPY)
    seen, state = [], it.NEUTRAL
    for close in pd.date_range(at(9, 45), at(15, 45), freq="15min"):
        trend = it.classify(bars, now_et=close.to_pydatetime(), session=SESSION)
        if trend.state != state:
            seen.append((close.to_pydatetime(), state, trend.state))
            state = trend.state
    assert [(f.at, f.from_state, f.to_state) for f in it.flips(bars, SESSION)] == seen


def test_flips_carry_the_confirming_bar_values():
    bars = with_today([100, 100, 100.5, 101, 101.5])
    (flip,) = it.flips(bars, SESSION)
    table = it.bar_table(it.usable_bars(bars, now_et=at(10, 30)))
    assert flip == it.Flip(at(10, 30), it.NEUTRAL, it.UP, 101.0, table["vwap"].iloc[-1],
                           table["ema_fast"].iloc[-1], table["ema_slow"].iloc[-1])


def test_a_change_confirmed_at_the_session_close_is_not_a_flip():
    bars = with_today([100] * 24 + [101, 102])        # confirms on the 15:45 bar (closes 16:00)
    assert it.flips(bars, SESSION) == []


def test_no_flips_under_short_history_or_without_today():
    short = pd.concat([flat_history(1, YESTERDAY), day_bars(TODAY, [100, 100, 101, 102, 103])])
    assert it.flips(short, SESSION) == []
    assert it.flips(flat_history(9, YESTERDAY), SESSION) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/market/test_intraday_trend_classify.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.market.intraday_trend' has no attribute 'classify'`.

- [ ] **Step 3: Write the implementation**

Append to `swingbot/core/market/intraday_trend.py`:

```python
def _num(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _bar_close(table: pd.DataFrame, i: int) -> datetime:
    return (table.index[i] + INTERVAL).to_pydatetime()


def _changes(raws: list[str]) -> list[tuple[int, str, str]]:
    """Rule 7 over one session's raw states: (bar position, from, to) each time
    a raw state has held CONFIRM_BARS consecutive bars and differs from the
    confirmed state. The confirmed state starts the session NEUTRAL."""
    confirmed, run_state, run, out = NEUTRAL, None, 0, []
    for i, raw in enumerate(raws):
        run = run + 1 if raw == run_state else 1
        run_state = raw
        if run >= CONFIRM_BARS and raw != confirmed:
            out.append((i, confirmed, raw))
            confirmed = raw
    return out


def _quiet(state: str, reason: str, table: pd.DataFrame | None = None) -> IntradayTrend:
    last = None if table is None or table.empty else _bar_close(table, -1)
    return IntradayTrend(state, None, last, None, None, None, None, reason)


def _is_off_hours(now_et: datetime, session: SessionHours | None) -> bool:
    return session is None or not session.open <= now_et < session.close


def _stale(today: pd.DataFrame, now_et: datetime, session: SessionHours) -> bool:
    """Rule 9. No bar for today is stale only once the opening window has passed."""
    if today.empty:
        return now_et >= session.open + OPENING_BARS * INTERVAL
    return now_et - _bar_close(today, -1) > timedelta(minutes=STALE_MINUTES)


def _confirmed(table: pd.DataFrame, today: pd.DataFrame) -> IntradayTrend:
    changes = _changes(list(today["raw"]))
    state, since = NEUTRAL, None
    if changes:
        i, _, state = changes[-1]
        since = _bar_close(today, i)
    last = table.iloc[-1]
    current = today.iloc[-1] if len(today) else None
    return IntradayTrend(
        state=state, since=since, last_bar_close=_bar_close(table, -1),
        vwap=None if current is None else _num(current["vwap"]),
        ema_fast=float(last["ema_fast"]), ema_slow=float(last["ema_slow"]),
        raw_state=None if current is None else str(current["raw"]), reason=None)


def classify(bars_15m: pd.DataFrame | None, *, now_et: datetime,
             session: SessionHours | None) -> IntradayTrend:
    """The confirmed intraday trend at ``now_et`` (spec § 1). ``None`` bars --
    the live adapter's failure value -- read as stale inside the session."""
    _require_naive(getattr(bars_15m, "index", None), now_et)
    if _is_off_hours(now_et, session):
        return _quiet(OFF_HOURS, REASON_OFF_HOURS)
    table = bar_table(usable_bars(bars_15m, now_et=now_et))
    today = table[table["session"] == session.day]
    if _stale(today, now_et, session):
        return _quiet(UNKNOWN, REASON_STALE, table)
    if len(table) < MIN_HISTORY_BARS:
        return _quiet(UNKNOWN, REASON_SHORT_HISTORY, table)
    return _confirmed(table, today)


def _flip(today: pd.DataFrame, i: int, before: str, after: str) -> Flip:
    row = today.iloc[i]
    return Flip(at=_bar_close(today, i), from_state=before, to_state=after,
                close=float(row["Close"]), vwap=_num(row["vwap"]),
                ema_fast=float(row["ema_fast"]), ema_slow=float(row["ema_slow"]))


def flips(bars_15m: pd.DataFrame, session: SessionHours) -> list[Flip]:
    """Every confirmed change in ``session``, as ``classify`` would have seen
    it at each bar close. Skips a change confirmed under short history or by
    the bar closing at the session close (classify reads UNKNOWN / OFF_HOURS
    there). The clock is the session close: a live caller passes
    ``usable_bars(frame, now_et=now)`` so a still-forming bar never counts."""
    table = bar_table(usable_bars(bars_15m, now_et=session.close))
    today = table[table["session"] == session.day]
    offset = len(table) - len(today)
    out = []
    for i, before, after in _changes(list(today["raw"])):
        if offset + i + 1 < MIN_HISTORY_BARS or _bar_close(today, i) >= session.close:
            continue
        out.append(_flip(today, i, before, after))
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/market/test_intraday_trend_classify.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/market/test_intraday_trend_bars.py`
Expected: PASS (unchanged).

- [ ] **Step 5: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`flips`, `classify` and `_changes` each stay below 6).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/market/intraday_trend.py tests/market/test_intraday_trend_classify.py
git commit -m "feat(v259): intraday trend classify and flips -- 2-bar confirmation, stale, off hours, short history"
```

# Phase 2: Live input and the vendor check

### Task V259-3: Live SPY 15-minute adapter

**Model:** sonnet — a thin adapter with a fixed contract; the care is in the memo key and the timezone

**Files:**
- Create: `swingbot/core/marketdata/spy_intraday.py`
- Create: `tests/marketdata/test_spy_intraday.py` (suite `market-data`, which owns `tests/marketdata/`)

**Interfaces:**
- Consumes: `swingbot.core.marketdata.yf_safe.download(*args, lock_timeout=None, **kwargs)` (raises `DownloadBusy`, `BudgetDeferred`), `swingbot.core.market.session` (`RTH_OPEN`, `NYSE_HOLIDAYS`, `session_close`). Existing, unchanged. No dependency on V259-1/V259-2: this task runs in parallel with them.
- Produces (index Contracts, final): `SYMBOL = "SPY"`, `LIVE_PERIOD_DAYS = 15`, `download_spy_15m(period_days, *, download=None) -> pd.DataFrame | None`, `fetch_spy_15m(now_et, *, download=None) -> pd.DataFrame | None`, `clear_memo() -> None`. Also `TIMEOUT_SECONDS = 10` and `LOCK_WAIT_SECONDS = 20.0` (module constants; V259-4 calls `download_spy_15m(60)` for the vendor check).

Spec § 1 Live input:

- The router serves only `1h` through Alpaca, so live SPY 15-minute bars come from **Yahoo**, through `yf_safe.download`. The adapter does **not** go through `data_store.get_intraday`, whose 4-hour freshness gate would serve hours-old bars.
- **Timezone:** Yahoo's tz-aware index (America/New_York, sometimes UTC) becomes **naive America/New_York bar starts**. `fetch_spy_15m` refuses a tz-aware `now_et` with `ValueError`, the same rule as the reader.
- **Memo:** the memo is keyed by the newest bar actually returned *that was already closed at fetch time*. Yahoo also returns the still-forming bar, and keying on that bar would serve its partial values after it closes. A call re-asks Yahoo when the newest closed bar expected at `now_et` (regular session, early closes included) is newer than that key. A provider that is a minute late is therefore asked again on the next scan, and nothing is re-fetched off hours or overnight.
- **Failure:** any exception, an empty frame or missing columns gives None. It never raises and never blocks: one call with yfinance's normal `timeout=10` and a 20-second wait at most for the process-wide download lock. A failure keeps the old memo key, so the next scan asks again. It never serves the old frame; the reader turns None into `UNKNOWN`/`stale` (V259-2).
- `auto_adjust=False`: the live tape's own prices. The reader needs no dividend adjustment, since VWAP resets daily and the EMAs only compare with each other.

- [ ] **Step 1: Write the failing test**

Create `tests/marketdata/test_spy_intraday.py`:

```python
"""v259 V259-3: the live SPY 15-minute adapter (spec § 1 Live input)."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest

from swingbot.core.marketdata import spy_intraday as si
from swingbot.core.marketdata.yf_safe import BudgetDeferred, DownloadBusy

TODAY = date(2026, 11, 25)
EARLY = date(2026, 11, 27)          # 13:00 close


@pytest.fixture(autouse=True)
def _fresh_memo():
    si.clear_memo()
    yield
    si.clear_memo()


def at(hh, mm, day=TODAY):
    return datetime(day.year, day.month, day.day, hh, mm)


def yahoo(first, last, *, tz="America/New_York", multi=True):
    """A yfinance-shaped frame: tz-aware bar-start index, (Price, Ticker) columns."""
    idx = pd.date_range(first, last, freq="15min").tz_localize(tz)
    n = len(idx)
    frame = pd.DataFrame({"Open": [100.0] * n, "High": [101.0] * n, "Low": [99.0] * n,
                          "Close": [100.5] * n, "Volume": [1e6] * n}, index=idx)
    if multi:
        frame.columns = pd.MultiIndex.from_product([frame.columns, ["SPY"]],
                                                   names=["Price", "Ticker"])
    return frame


class FakeDownload:
    """Returns (or raises) the queued items in order; the last one repeats."""

    def __init__(self, *items):
        self.items = list(items)
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, BaseException):
            raise item
        return item


def test_constants():
    assert (si.SYMBOL, si.LIVE_PERIOD_DAYS, si.TIMEOUT_SECONDS, si.LOCK_WAIT_SECONDS) == (
        "SPY", 15, 10, 20.0)


def test_one_bounded_yahoo_call_for_spy_15m():
    fake = FakeDownload(yahoo(at(9, 30), at(10, 0)))
    si.download_spy_15m(15, download=fake)
    (args, kwargs), = fake.calls
    assert args == ("SPY",)
    assert kwargs == {"period": "15d", "interval": "15m", "auto_adjust": False,
                      "prepost": False, "progress": False, "timeout": 10, "lock_timeout": 20.0}


def test_yahoo_new_york_index_becomes_naive_new_york():
    frame = si.download_spy_15m(15, download=FakeDownload(yahoo(at(9, 30), at(10, 0))))
    assert frame.index.tz is None
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45)),
                                 pd.Timestamp(at(10, 0))]
    assert list(frame.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert frame.index.name == "Datetime"
    assert all(dtype == "float64" for dtype in frame.dtypes)


def test_a_utc_index_converts_to_new_york_wall_clock():
    utc = yahoo(datetime(2026, 11, 25, 14, 30), datetime(2026, 11, 25, 14, 45), tz="UTC",
                multi=False)
    frame = si.download_spy_15m(15, download=FakeDownload(utc))
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45))]   # EST


def test_duplicates_keep_the_last_row_and_the_index_is_sorted():
    raw = yahoo(at(9, 30), at(10, 0), multi=False)
    dup = raw.iloc[[2, 0, 1, 1]].copy()
    dup.iloc[3, dup.columns.get_loc("Close")] = 111.0
    frame = si.download_spy_15m(15, download=FakeDownload(dup))
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45)),
                                 pd.Timestamp(at(10, 0))]
    assert frame.loc[pd.Timestamp(at(9, 45)), "Close"] == 111.0


@pytest.mark.parametrize("outcome", [
    DownloadBusy("lock busy"),
    BudgetDeferred("budget short"),
    RuntimeError("network down"),
    None,
    pd.DataFrame(),
    pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex([at(9, 30)])),   # missing columns
])
def test_any_failure_gives_none(outcome):
    assert si.download_spy_15m(15, download=FakeDownload(outcome)) is None


def test_fetch_reuses_the_memo_until_the_next_bar_is_due():
    fake = FakeDownload(yahoo(at(9, 30), at(11, 0)))       # 11:00 bar still forming at 11:05
    first = si.fetch_spy_15m(at(11, 5), download=fake)
    assert si.fetch_spy_15m(at(11, 10), download=fake) is first
    assert len(fake.calls) == 1
    si.fetch_spy_15m(at(11, 15), download=fake)             # the 11:00 bar has now closed
    assert len(fake.calls) == 2


def test_a_late_provider_is_asked_again_on_the_next_scan():
    fake = FakeDownload(yahoo(at(9, 30), at(10, 45)), yahoo(at(9, 30), at(11, 0)))
    si.fetch_spy_15m(at(11, 16), download=fake)             # no 11:00 bar yet
    si.fetch_spy_15m(at(11, 20), download=fake)
    assert len(fake.calls) == 2


def test_nothing_is_refetched_off_hours_or_before_the_first_bar_closes():
    fake = FakeDownload(yahoo(at(9, 30), at(15, 45)))
    si.fetch_spy_15m(at(16, 5), download=fake)
    si.fetch_spy_15m(at(19, 0), download=fake)
    si.fetch_spy_15m(at(9, 40, date(2026, 11, 26)), download=fake)    # Thanksgiving
    si.fetch_spy_15m(at(9, 40, EARLY), download=fake)                 # first bar not closed yet
    assert len(fake.calls) == 1
    si.fetch_spy_15m(at(9, 45, EARLY), download=fake)
    assert len(fake.calls) == 2


def test_an_early_close_stops_expecting_bars_at_13_00():
    fake = FakeDownload(yahoo(at(9, 30, EARLY), at(12, 45, EARLY)))
    si.fetch_spy_15m(at(13, 5, EARLY), download=fake)
    si.fetch_spy_15m(at(14, 30, EARLY), download=fake)
    assert len(fake.calls) == 1


def test_a_failure_returns_none_and_the_next_scan_asks_again():
    good = yahoo(at(9, 30), at(11, 0))
    fake = FakeDownload(good, RuntimeError("down"), good)
    assert si.fetch_spy_15m(at(11, 5), download=fake) is not None
    assert si.fetch_spy_15m(at(11, 15), download=fake) is None
    assert si.fetch_spy_15m(at(11, 16), download=fake) is not None
    assert len(fake.calls) == 3


def test_clear_memo_forces_a_new_call():
    fake = FakeDownload(yahoo(at(9, 30), at(11, 0)))
    si.fetch_spy_15m(at(11, 5), download=fake)
    si.clear_memo()
    si.fetch_spy_15m(at(11, 6), download=fake)
    assert len(fake.calls) == 2


def test_a_tz_aware_clock_is_refused():
    with pytest.raises(ValueError):
        si.fetch_spy_15m(pd.Timestamp("2026-11-25 11:05", tz="America/New_York"),
                         download=FakeDownload(yahoo(at(9, 30), at(11, 0))))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_spy_intraday.py`
Expected: FAIL — `ImportError: cannot import name 'spy_intraday'`.

- [ ] **Step 3: Write the implementation**

Create `swingbot/core/marketdata/spy_intraday.py`:

```python
"""v259: live SPY 15-minute bars from Yahoo for the intraday trend reader
(spec § 1 Live input).

The router serves only 1h bars through Alpaca, and Alpaca's 15-minute SIP
delay would exceed the reader's STALE_MINUTES, so live 15-minute bars are
Yahoo bars. This adapter calls `yf_safe.download` directly and bypasses
`data_store.get_intraday`, whose 4-hour freshness gate would serve stale bars.

Returns naive America/New_York bar-START frames (the v162 store convention)
or None. It never raises: the reader turns None into UNKNOWN / stale.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import pandas as pd

from swingbot.core.market import session
from swingbot.core.marketdata import yf_safe

log = logging.getLogger(__name__)

SYMBOL = "SPY"
LIVE_PERIOD_DAYS = 15
TIMEOUT_SECONDS = 10          # yfinance's own default request timeout
LOCK_WAIT_SECONDS = 20.0      # never queue behind another download for longer
INTERVAL = timedelta(minutes=15)
COLUMNS = ("Open", "High", "Low", "Close", "Volume")
NEW_YORK = "America/New_York"

#: {"frame": DataFrame, "newest": naive NY start of the newest bar that was
#: already closed when it was fetched}. Empty until the first good fetch.
_memo: dict = {}


def clear_memo() -> None:
    _memo.clear()


def _naive_new_york(raw) -> pd.DataFrame | None:
    if raw is None or getattr(raw, "empty", True):
        return None
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    if any(column not in frame.columns for column in COLUMNS):
        return None
    frame = frame[list(COLUMNS)].astype("float64").dropna(subset=["Close"])
    index = pd.DatetimeIndex(frame.index)
    if index.tz is not None:
        index = index.tz_convert(NEW_YORK).tz_localize(None)
    frame.index = index
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    frame.index.name = "Datetime"
    return frame if len(frame) else None


def download_spy_15m(period_days: int, *, download=None) -> pd.DataFrame | None:
    """One bounded Yahoo call for SPY 15-minute bars; None on any failure."""
    fetch = download or yf_safe.download
    try:
        raw = fetch(SYMBOL, period=f"{period_days}d", interval="15m", auto_adjust=False,
                    prepost=False, progress=False, timeout=TIMEOUT_SECONDS,
                    lock_timeout=LOCK_WAIT_SECONDS)
        return _naive_new_york(raw)
    except Exception as exc:  # noqa: BLE001 -- DownloadBusy, BudgetDeferred, network, parse
        log.warning("SPY 15m download failed (%s: %s); the intraday trend reads stale",
                    type(exc).__name__, exc)
        return None


def _session_bounds(day: date) -> tuple[datetime, datetime] | None:
    if day.weekday() >= 5 or day in session.NYSE_HOLIDAYS:
        return None
    return (datetime.combine(day, session.RTH_OPEN),
            datetime.combine(day, session.session_close(day)))


def _floor(moment: datetime) -> datetime:
    return moment.replace(minute=moment.minute - moment.minute % 15, second=0, microsecond=0)


def _expected_newest(now_et: datetime) -> datetime | None:
    """Start of the newest regular-session bar already closed at ``now_et``."""
    day = now_et.date()
    for _ in range(14):
        bounds = _session_bounds(day)
        if bounds is not None and bounds[0] + INTERVAL <= now_et:
            return _floor(min(now_et, bounds[1])) - INTERVAL
        day -= timedelta(days=1)
    return None


def _newest_closed(frame: pd.DataFrame, now_et: datetime) -> datetime | None:
    closed = frame.index[frame.index + INTERVAL <= now_et]
    return closed[-1].to_pydatetime() if len(closed) else None


def _memo_fresh(now_et: datetime) -> bool:
    newest = _memo.get("newest")
    if newest is None:
        return False
    expected = _expected_newest(now_et)
    return expected is None or newest >= expected


def fetch_spy_15m(now_et: datetime, *, download=None) -> pd.DataFrame | None:
    """The live frame for the reader at ``now_et`` (naive NY), memoised by the
    newest closed bar actually returned. None when the fetch fails."""
    if now_et.tzinfo is not None:
        raise ValueError("now_et must be a naive America/New_York datetime")
    if _memo_fresh(now_et):
        return _memo["frame"]
    frame = download_spy_15m(LIVE_PERIOD_DAYS, download=download)
    if frame is None:
        return None
    _memo.update(frame=frame, newest=_newest_closed(frame, now_et))
    return frame
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_spy_intraday.py`
Expected: PASS.

- [ ] **Step 5: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/spy_intraday.py tests/marketdata/test_spy_intraday.py
git commit -m "feat(v259): live SPY 15-minute Yahoo adapter -- naive NY bars, closed-bar memo, never raises"
```

### Task V259-4: Vendor agreement script (Yahoo vs v162 store)

**Model:** sonnet — a report script over two finished APIs, with one comparability rule to get right

**Files:**
- Create: `scripts/reports/intraday_vendor_agreement.py`
- Create: `tests/regime/test_intraday_vendor_agreement.py` (suite `market-signals`, which owns `tests/regime/`; never `tests/scripts/`, whose suite is near `max_tests`)

**Interfaces:**
- Consumes: `intraday_trend.classify`, `session_hours`, `HISTORY_SESSIONS`, `INTERVAL`, `OHLCV`, `UNKNOWN` (V259-1, V259-2); `spy_intraday.download_spy_15m(period_days)` (V259-3); `history_store.store_root()` and `data_store.safe_symbol(ticker)` (existing, unchanged). Test builders `day_bars`, `flat_history`, `session_days`, `TODAY` from `tests.market.test_intraday_trend_bars`.
- Produces (index Contracts, final): `AGREEMENT_FLOOR = 0.95`; frozen `Agreement(sessions, bars, agreeing, share, by_session)`; `agreement(yahoo, store) -> Agreement`; `main(argv=None) -> int` with `--json PATH` (required) and `--store PATH` (default `history_store.store_root()`). The JSON file holds exactly `{"sessions", "bars", "agreeing", "share", "floor", "passes", "computed_at"}`; V259-18 reads it back. Also `YAHOO_PERIOD_DAYS = 60` and `WARMUP_SESSIONS = HISTORY_SESSIONS - 1`.

Spec § 1 Live input: shadow stamps count as monitoring evidence only once the live vendor (Yahoo) and the evidence vendor (Alpaca SIP in the v162 store) agree on the bar-level state at least 95% of the time. Below the floor, the gap is recorded and the shadow readback says so.

How the check compares the two vendors:

- **Sessions:** every NYSE session that both frames hold, except the first `WARMUP_SESSIONS` of that overlap. Yahoo's 15-minute history starts about 60 days back, so before its tenth session its 10-session EMA window differs from the store's by construction, not because the vendors disagree.
- **Bars:** within a compared session, every bar start present in **both** frames whose close is before the session close (the closing bar reads `OFF_HOURS`). A bar missing from one vendor is not compared, though its absence still feeds that vendor's later readings.
- **State:** `classify` on each vendor's frame up to that bar, with `now_et` = the bar's close. A bar where both read `UNKNOWN` is skipped; any other pair counts, and agrees when the states are equal.
- `share` = agreeing / bars, None when nothing was compared; `by_session` maps the ISO date to that session's share. `passes` = share is not None and share ≥ `AGREEMENT_FLOOR`.
- Exit 0 when both inputs loaded; exit 2 when Yahoo returned nothing or the store has no `15min/SPY.csv`. The JSON is written either way, with `share` null and `passes` false, so the readback can say "unmeasured".

Run on production after deploy (the store lives there): `docker compose exec -T bot python scripts/reports/intraday_vendor_agreement.py --json logs/v259-vendor-agreement.json`. This is a manual monitoring step, not a plan task.

- [ ] **Step 1: Write the failing test**

Create `tests/regime/test_intraday_vendor_agreement.py`:

```python
"""v259 V259-4: Yahoo vs v162-store intraday trend agreement (spec § 1 Live input)."""
from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd
import pytest

from scripts.reports import intraday_vendor_agreement as iva
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import TODAY, day_bars, flat_history, session_days

YESTERDAY = date(2026, 11, 24)
RISING = [100 + 0.25 * b for b in range(26)]
FALLING = [100 - 0.25 * b for b in range(26)]


def with_today(closes):
    return pd.concat([flat_history(10, YESTERDAY), day_bars(TODAY, closes)])   # 11 sessions


def test_constants():
    assert iva.AGREEMENT_FLOOR == 0.95
    assert iva.YAHOO_PERIOD_DAYS == 60
    assert iva.WARMUP_SESSIONS == it.HISTORY_SESSIONS - 1


def test_identical_vendors_agree_on_every_compared_bar():
    frame = with_today(RISING)
    result = iva.agreement(frame, frame.copy())
    compared = [d.isoformat() for d in session_days(2, TODAY)]          # sessions 10 and 11
    assert (result.sessions, result.bars, result.agreeing, result.share) == (2, 50, 50, 1.0)
    assert result.by_session == {day: 1.0 for day in compared}


def test_a_session_where_the_vendors_disagree_is_counted():
    result = iva.agreement(with_today(RISING), with_today(FALLING))
    assert result.by_session[YESTERDAY.isoformat()] == 1.0
    assert result.by_session[TODAY.isoformat()] == pytest.approx(3 / 25)   # only the opening reads agree
    assert result.share == pytest.approx((25 + 3) / 50)


def test_only_bars_both_vendors_hold_are_compared():
    yahoo = flat_history(11, TODAY)
    store = yahoo.drop(pd.Timestamp(datetime(2026, 11, 25, 12, 0)))
    result = iva.agreement(yahoo, store)
    assert (result.bars, result.share) == (49, 1.0)


def test_warmup_sessions_and_both_unknown_bars_are_not_compared():
    short = flat_history(3, TODAY)                 # inside the warm-up: nothing to compare
    assert iva.agreement(short, short.copy()) == iva.Agreement(0, 0, 0, None, {})


def test_no_overlap_or_empty_frames_compare_nothing():
    yahoo = flat_history(11, TODAY)
    store = flat_history(11, date(2026, 9, 30))
    assert iva.agreement(yahoo, store).share is None
    empty = yahoo.iloc[0:0]
    assert iva.agreement(empty, yahoo).bars == 0


def _write_store(root, frame):
    path = root / "15min" / "SPY.csv"
    path.parent.mkdir(parents=True)
    out = frame.copy()
    out.index.name = "Datetime"
    out.to_csv(path)


def _patch_yahoo(monkeypatch, frame):
    asked = []

    def fake(period_days, **kwargs):
        asked.append(period_days)
        return frame
    monkeypatch.setattr(iva.spy_intraday, "download_spy_15m", fake)
    return asked


def test_main_writes_the_json_and_passes(tmp_path, monkeypatch, capsys):
    frame = with_today(RISING)
    _write_store(tmp_path / "store", frame)
    asked = _patch_yahoo(monkeypatch, frame)
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert set(payload) == {"sessions", "bars", "agreeing", "share", "floor", "passes",
                            "computed_at"}
    assert (payload["sessions"], payload["bars"], payload["share"]) == (2, 50, 1.0)
    assert (payload["floor"], payload["passes"]) == (0.95, True)
    assert datetime.fromisoformat(payload["computed_at"]).tzinfo is not None
    assert asked == [60]
    assert "PASS" in capsys.readouterr().out


def test_main_below_the_floor_says_so(tmp_path, monkeypatch, capsys):
    _write_store(tmp_path / "store", with_today(FALLING))
    _patch_yahoo(monkeypatch, with_today(RISING))
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["passes"] is False
    assert "BELOW FLOOR" in capsys.readouterr().out


@pytest.mark.parametrize("yahoo_missing", [True, False])
def test_main_with_a_missing_input_writes_an_unmeasured_json(tmp_path, monkeypatch, yahoo_missing):
    frame = flat_history(11, TODAY)
    if not yahoo_missing:
        _patch_yahoo(monkeypatch, frame)               # store root left empty
    else:
        _write_store(tmp_path / "store", frame)
        _patch_yahoo(monkeypatch, None)
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 2
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert (payload["sessions"], payload["share"], payload["passes"]) == (0, None, False)


def test_json_path_is_required():
    with pytest.raises(SystemExit):
        iva.main([])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_vendor_agreement.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_vendor_agreement' from 'scripts.reports'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/reports/intraday_vendor_agreement.py`:

```python
"""v259: Yahoo vs v162-store agreement of the SPY intraday trend state
(spec § 1 Live input, vendor agreement check).

    python scripts/reports/intraday_vendor_agreement.py --json out.json [--store PATH]

Live 15-minute bars are Yahoo bars; the Plan B evidence replay reads Alpaca SIP
bars from the v162 history store. This classifies every bar both vendors hold
over the overlapping sessions (after a warm-up so both see a full 10-session
EMA window) and reports the share of bars whose confirmed state agrees.
Shadow stamps count as monitoring evidence only at share >= AGREEMENT_FLOOR.
Monitoring, not a screen: no figure here licenses a gate.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.market import intraday_trend as it  # noqa: E402
from swingbot.core.marketdata import history_store, spy_intraday  # noqa: E402
from swingbot.core.marketdata.data_store import safe_symbol  # noqa: E402

AGREEMENT_FLOOR = 0.95
YAHOO_PERIOD_DAYS = 60          # Yahoo's 15-minute depth limit
WARMUP_SESSIONS = it.HISTORY_SESSIONS - 1
SYMBOL = "SPY"


@dataclass(frozen=True)
class Agreement:
    sessions: int
    bars: int
    agreeing: int
    share: float | None
    by_session: dict[str, float] = field(default_factory=dict)


def _days(frame: pd.DataFrame) -> set:
    return set(pd.DatetimeIndex(frame.index).date)


def _compared_days(yahoo: pd.DataFrame, store: pd.DataFrame) -> list:
    overlap = sorted(d for d in _days(yahoo) & _days(store) if it.session_hours(d) is not None)
    return overlap[WARMUP_SESSIONS:]


def _starts(yahoo: pd.DataFrame, store: pd.DataFrame, hours: it.SessionHours) -> list:
    """Bar starts both vendors hold inside the session, closing before its close."""
    both = pd.DatetimeIndex(yahoo.index).intersection(pd.DatetimeIndex(store.index))
    return [t for t in both.sort_values()
            if hours.open <= t and t + it.INTERVAL < hours.close]


def _state(frame: pd.DataFrame, start, hours: it.SessionHours) -> str:
    now = (start + it.INTERVAL).to_pydatetime()
    return it.classify(frame.loc[:start], now_et=now, session=hours).state


def _session_counts(yahoo, store, hours) -> tuple[int, int]:
    bars = agreeing = 0
    for start in _starts(yahoo, store, hours):
        a, b = _state(yahoo, start, hours), _state(store, start, hours)
        if a == it.UNKNOWN and b == it.UNKNOWN:
            continue
        bars += 1
        agreeing += a == b
    return bars, agreeing


def agreement(yahoo: pd.DataFrame, store: pd.DataFrame) -> Agreement:
    """Bar-level confirmed-state agreement over the compared sessions."""
    yahoo, store = yahoo.sort_index(), store.sort_index()
    total = agree = 0
    by_session: dict[str, float] = {}
    for day in _compared_days(yahoo, store):
        bars, agreeing = _session_counts(yahoo, store, it.session_hours(day))
        if bars:
            by_session[day.isoformat()] = agreeing / bars
            total, agree = total + bars, agree + agreeing
    share = agree / total if total else None
    return Agreement(len(by_session), total, agree, share, by_session)


def _load_store(root: Path) -> pd.DataFrame | None:
    path = root / "15min" / f"{safe_symbol(SYMBOL)}.csv"
    if not path.is_file():
        return None
    raw = pd.read_csv(path, index_col=0)
    index = pd.DatetimeIndex(pd.to_datetime(raw.index))
    if index.tz is not None:
        raise ValueError(f"{path}: tz-aware index; the history store holds naive New York times")
    frame = raw[list(it.OHLCV)].astype("float64")
    frame.index = index
    return frame.sort_index()


def _passes(result: Agreement) -> bool:
    return result.share is not None and result.share >= AGREEMENT_FLOOR


def _payload(result: Agreement) -> dict:
    return {"sessions": result.sessions, "bars": result.bars, "agreeing": result.agreeing,
            "share": result.share, "floor": AGREEMENT_FLOOR, "passes": _passes(result),
            "computed_at": datetime.now(timezone.utc).isoformat()}


def render(result: Agreement, missing: list[str]) -> str:
    lines = ["v259 vendor agreement: Yahoo vs v162 store, SPY 15-minute trend state"]
    lines += [f"missing input: {name}" for name in missing]
    if result.share is None:
        lines.append("Nothing compared: agreement unmeasured; shadow stamps are not evidence yet.")
        return "\n".join(lines) + "\n"
    verdict = "PASS" if _passes(result) else "BELOW FLOOR"
    lines.append(f"{result.share:.1%} of {result.bars} bars agree over {result.sessions} "
                 f"sessions (floor {AGREEMENT_FLOOR:.0%}): {verdict}")
    worst = sorted(result.by_session.items(), key=lambda kv: kv[1])[:5]
    lines += [f"  {day}: {share:.1%}" for day, share in worst if share < AGREEMENT_FLOOR]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Yahoo vs v162-store intraday trend agreement.")
    parser.add_argument("--json", required=True, help="where to write the agreement JSON")
    parser.add_argument("--store", help="history store root (default: the watchlist store)")
    args = parser.parse_args(argv)
    yahoo = spy_intraday.download_spy_15m(YAHOO_PERIOD_DAYS)
    store = _load_store(Path(args.store) if args.store else history_store.store_root())
    missing = [name for name, frame in (("yahoo", yahoo), ("store 15min/SPY.csv", store))
               if frame is None]
    result = Agreement(0, 0, 0, None, {}) if missing else agreement(yahoo, store)
    Path(args.json).write_text(json.dumps(_payload(result), indent=2), encoding="utf-8")
    sys.stdout.write(render(result, missing))
    return 2 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_vendor_agreement.py`
Expected: PASS.

- [ ] **Step 5: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender.

- [ ] **Step 6: Commit**

```bash
git add scripts/reports/intraday_vendor_agreement.py tests/regime/test_intraday_vendor_agreement.py
git commit -m "feat(v259): Yahoo vs v162-store intraday trend agreement report"
```
