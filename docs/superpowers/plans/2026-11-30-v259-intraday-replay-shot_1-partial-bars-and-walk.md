# v259 Plan B — Part 1: partial bars and the intraday walk

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.1, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

This part builds the pure pieces the hourly replay stands on: the scan-time
grid and the point-in-time partial daily bar (V259B-1), a branch-free seam
into the scale-out runner (V259B-2), the walk that fills a plan on 15-minute
bars and hands over to the daily walkers at D's daily row (V259B-3), and the
net-of-friction R of that walk (V259B-4). Nothing here touches `scan_replay.py`;
part 2 wires these in.

**Plan A first.** `swingbot/core/market/intraday_trend.py` (`SessionHours`,
`session_hours`) is created by Plan A V259-1. Implement this part only after
Plan A is merged.

---

# Phase 1 — Scan-time bars

### Task V259B-1: Scan times, session bars, partial bar, as-of frames

**Model:** opus — the no-lookahead boundary of the whole shot (half days, post-close bars, D's completed row) is decided here.

**Files:**
- Create: `swingbot/core/scanning/scan_replay_intraday.py`
- Create: `tests/scanning/test_replay_intraday_bars.py`

**Interfaces:**
- Consumes (Plan A V259-1): `swingbot.core.market.intraday_trend.session_hours(day) -> SessionHours | None` (`SessionHours(day, open, close)`, naive NY datetimes; early closes end 13:00; `None` on weekends and full holidays).
- Produces (index § Contracts, final): `BAR`, `SCAN_STEP`, `OHLCV`, `scan_times(day, spy_15m) -> list[datetime]`, `session_bars(bars_15m, day, scan_time) -> DataFrame`, `partial_bar(bars_15m, day, scan_time) -> Series | None`, `asof_at(frames, bars_15m, day, scan_time) -> dict[str, DataFrame]`, `scan_utc(scan_time) -> datetime`. V259B-8 later appends `intraday_context_at` to this module. Part 2 (`_scan_inputs`) and V259B-10 use these; `swingbot/core/planning/intraday_walk.py` (V259B-3) keeps its own `BAR` so the planning package never imports scanning.

Conventions this task fixes (Global Constraints "NO-LOOKAHEAD" and "Half days"):
- Store frames are naive America/New_York, labelled at bar **start**; a 15-minute bar closes at `start + BAR`.
- A scan at `scan_time` reads D's bars with `start >= session.open` and `start + BAR <= min(scan_time, session.close)`. Pre-market, after-hours and half-day post-close bars never enter (the store keeps all three; `history_store.load(session="rth")` does not know early closes).
- Scan times are `session.open + k * SCAN_STEP` (k >= 1), strictly before `session.close`, kept only when the hourly bar `[t - 1h, t)` holds at least one in-session SPY bar. Normal day: 10:30 .. 15:30 (6). Half day: 10:30, 11:30, 12:30 (3).
- An as-of frame is the symbol's rows dated `< D` plus the partial row named `Timestamp(D)`. D's completed daily row is never in it (correction 13). A symbol with no 15-minute bars at the scan gets no partial row, so part 2's `_decision_frames` excludes it as stale, as today.
- The partial bar's volume is session-only 15-minute volume (spec § 4.1 volume convention).

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_replay_intraday_bars.py`:

```python
"""v259 Plan B: the hourly replay's scan times and point-in-time partial bars.

Every frame here is store-shaped: naive America/New_York, labelled at bar
start, pre-market and after-hours bars included (the PIT store keeps 04:00-20:00
and, on half days, post-close bars on its hourly grid)."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from swingbot.core.scanning import scan_replay_intraday as sri
from swingbot.core.scanning.scan_replay_intraday import OHLCV

NORMAL = dt.date(2024, 12, 2)      # Monday, 16:00 close
HALF = dt.date(2024, 11, 29)       # Friday after Thanksgiving, 13:00 close
HOLIDAY = dt.date(2024, 11, 28)    # Thanksgiving
SATURDAY = dt.date(2024, 11, 30)


def _at(day, hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(hour, minute))


def _tape(day, *, first="04:00", last="19:45", price=100.0, step=0.01):
    """A full-tape 15-minute frame for one day, one bar every 15 minutes."""
    starts = pd.date_range(_at(day, first), _at(day, last), freq="15min")
    close = price + step * np.arange(len(starts))
    return pd.DataFrame({"Open": close - step / 2, "High": close + 0.05,
                         "Low": close - 0.05, "Close": close, "Volume": 1000.0},
                        index=starts)


def _hand(day, rows):
    """rows: (start "HH:MM", open, high, low, close, volume)."""
    index = pd.DatetimeIndex([pd.Timestamp(_at(day, r[0])) for r in rows])
    return pd.DataFrame([r[1:] for r in rows], columns=list(OHLCV), index=index)


# The bars outside 09:30..10:30 carry extreme values: if one leaked into the
# 10:30 partial bar its high, low or volume would change.
STOCK = [("09:15", 1.0, 999.0, 0.5, 1.0, 9e9),
         ("09:30", 50.0, 51.0, 49.5, 50.5, 100.0),
         ("09:45", 50.5, 52.0, 50.0, 51.5, 200.0),
         ("10:00", 51.5, 51.8, 48.0, 49.0, 300.0),
         ("10:15", 49.0, 50.2, 48.5, 50.0, 400.0),
         ("10:30", 50.0, 80.0, 10.0, 70.0, 9e9)]
SPY = [("08:00", 1.0, 9999.0, 0.1, 1.0, 1e12),
       ("09:30", 600.0, 601.0, 599.0, 600.5, 1e6),
       ("09:45", 600.5, 602.0, 600.0, 601.0, 2e6),
       ("10:00", 601.0, 601.5, 598.0, 599.0, 1.5e6),
       ("10:15", 599.0, 600.0, 598.5, 599.8, 0.5e6),
       ("10:30", 599.8, 700.0, 500.0, 650.0, 1e12)]
XLK = [("09:30", 220.0, 220.4, 219.8, 220.2, 1e4),
       ("09:45", 220.2, 220.9, 220.1, 220.8, 2e4),
       ("10:00", 220.8, 221.0, 220.5, 220.6, 3e4),
       ("10:15", 220.6, 220.7, 219.5, 219.9, 4e4),
       ("19:45", 1.0, 5000.0, 0.1, 1.0, 1e12)]
HAND_COMPUTED = {          # Open first, High max, Low min, Close last, Volume sum
    "AAPL": (STOCK, (50.0, 52.0, 48.0, 50.0, 1000.0)),
    "SPY": (SPY, (600.0, 602.0, 598.0, 599.8, 5e6)),
    "XLK": (XLK, (220.0, 221.0, 219.5, 219.9, 1e5)),
}


def test_a_normal_day_scans_six_times_and_never_at_the_close():
    times = sri.scan_times(NORMAL, _tape(NORMAL))
    assert times == [_at(NORMAL, t) for t in ("10:30", "11:30", "12:30", "13:30", "14:30", "15:30")]


def test_a_half_day_scans_three_times_despite_post_close_bars():
    tape = _tape(HALF)                       # bars run to 19:45, past the 13:00 close
    assert sri.scan_times(HALF, tape) == [_at(HALF, t) for t in ("10:30", "11:30", "12:30")]


@pytest.mark.parametrize("day", [HOLIDAY, SATURDAY])
def test_no_scans_on_a_day_without_a_session(day):
    assert sri.scan_times(day, _tape(day)) == []


@pytest.mark.parametrize("spy", [None, _tape(NORMAL).iloc[0:0]])
def test_no_scans_without_spy_bars(spy):
    assert sri.scan_times(NORMAL, spy) == []


def test_an_hour_without_spy_bars_is_skipped():
    tape = _tape(NORMAL)
    gap = (tape.index >= pd.Timestamp(_at(NORMAL, "11:30"))) & \
          (tape.index < pd.Timestamp(_at(NORMAL, "12:30")))
    times = sri.scan_times(NORMAL, tape.loc[~gap])
    assert _at(NORMAL, "12:30") not in times
    assert len(times) == 5


def test_only_pre_market_bars_give_no_scans():
    assert sri.scan_times(NORMAL, _tape(NORMAL, first="04:00", last="09:15")) == []


def test_session_bars_keep_closed_in_session_bars_only():
    bars = sri.session_bars(_tape(NORMAL), NORMAL, _at(NORMAL, "10:30"))
    assert list(bars.index) == [pd.Timestamp(_at(NORMAL, t))
                                for t in ("09:30", "09:45", "10:00", "10:15")]
    assert list(bars.columns) == list(OHLCV)


def test_session_bars_on_a_half_day_stop_at_the_early_close():
    late = sri.session_bars(_tape(HALF), HALF, _at(HALF, "16:00"))
    assert late.index[0] == pd.Timestamp(_at(HALF, "09:30"))
    assert late.index[-1] == pd.Timestamp(_at(HALF, "12:45"))     # closes 13:00
    assert len(late) == 14


@pytest.mark.parametrize("bars", [None, _tape(NORMAL).iloc[0:0]])
def test_session_bars_empty_input_gives_an_empty_frame(bars):
    out = sri.session_bars(bars, NORMAL, _at(NORMAL, "10:30"))
    assert out.empty and list(out.columns) == list(OHLCV)


def test_session_bars_refuse_an_aware_index():
    tape = _tape(NORMAL)
    tape.index = tape.index.tz_localize("America/New_York")
    with pytest.raises(ValueError, match="naive"):
        sri.session_bars(tape, NORMAL, _at(NORMAL, "10:30"))


@pytest.mark.parametrize("symbol", sorted(HAND_COMPUTED))
def test_partial_bar_matches_the_hand_computed_bar(symbol):
    rows, expected = HAND_COMPUTED[symbol]
    bar = sri.partial_bar(_hand(NORMAL, rows), NORMAL, _at(NORMAL, "10:30"))
    assert bar.name == pd.Timestamp(NORMAL)
    assert tuple(bar[list(OHLCV)]) == pytest.approx(expected)


def test_partial_bar_is_none_before_the_first_bar_closes():
    assert sri.partial_bar(_hand(NORMAL, STOCK), NORMAL, _at(NORMAL, "09:30")) is None
    assert sri.partial_bar(None, NORMAL, _at(NORMAL, "10:30")) is None


def test_deleting_bars_after_the_scan_changes_nothing():
    tape, scan = _tape(NORMAL), _at(NORMAL, "11:30")
    cut = tape.loc[tape.index + sri.BAR <= pd.Timestamp(scan)]
    pd.testing.assert_series_equal(sri.partial_bar(tape, NORMAL, scan),
                                   sri.partial_bar(cut, NORMAL, scan))


def _daily():
    days = pd.DatetimeIndex(["2024-11-26", "2024-11-27", "2024-11-29", "2024-12-02", "2024-12-03"],
                            name="Date")
    values = np.arange(len(days), dtype=float)[:, None] * np.ones((1, 5)) + 10.0
    return pd.DataFrame(values, columns=list(OHLCV), index=days)


def test_asof_frames_hold_prior_days_plus_the_partial_row_never_d_completed():
    frames = {"AAPL": _daily(), "MSFT": _daily()}
    bars = {"AAPL": _hand(NORMAL, STOCK)}            # MSFT has no 15-minute bars
    out = sri.asof_at(frames, bars, NORMAL, _at(NORMAL, "10:30"))
    aapl = out["AAPL"]
    assert [d.date().isoformat() for d in aapl.index] == [
        "2024-11-26", "2024-11-27", "2024-11-29", "2024-12-02"]
    assert tuple(aapl.iloc[-1][list(OHLCV)]) == pytest.approx(HAND_COMPUTED["AAPL"][1])
    assert aapl.index.name == "Date" and list(aapl.columns) == list(OHLCV)
    assert out["MSFT"].index[-1] == pd.Timestamp("2024-11-29")
    assert frames["AAPL"].index[-1] == pd.Timestamp("2024-12-03")     # caller's frame untouched


def test_asof_frames_with_no_prior_rows_are_the_partial_row_alone():
    frames = {"AAPL": _daily().loc["2024-12-02":]}
    out = sri.asof_at(frames, {"AAPL": _hand(NORMAL, STOCK)}, NORMAL, _at(NORMAL, "10:30"))
    assert list(out["AAPL"].index) == [pd.Timestamp(NORMAL)]


def test_scan_utc_converts_new_york_to_aware_utc():
    assert sri.scan_utc(_at(NORMAL, "10:30")) == dt.datetime(2024, 12, 2, 15, 30, tzinfo=dt.timezone.utc)
    summer = dt.datetime(2024, 7, 1, 10, 30)
    assert sri.scan_utc(summer) == dt.datetime(2024, 7, 1, 14, 30, tzinfo=dt.timezone.utc)


def test_scan_utc_refuses_an_aware_time():
    with pytest.raises(ValueError, match="naive"):
        sri.scan_utc(dt.datetime(2024, 12, 2, 15, 30, tzinfo=dt.timezone.utc))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_intraday_bars.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.scanning.scan_replay_intraday'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/scanning/scan_replay_intraday.py`:

```python
"""v259 Plan B: the hourly replay's scan-time grid and point-in-time partial bars.

Pure functions over naive America/New_York, bar-START-labelled 15-minute frames
(the v162 store's convention, so a bar closes at start + BAR). A scan at
``scan_time`` on session D sees D's bars that closed by then, trimmed to
``intraday_trend.session_hours(D)``: the store keeps pre-market, after-hours and,
on half days, post-close bars, and ``history_store.load(session="rth")`` does not
know early closes (spec § 4.5 item 1).

An hourly as-of frame is a symbol's rows dated before D plus the partial row
rebuilt here. D's completed daily row is never in it -- that row is the future
at every scan of D (spec § 4.5 item 13).

scan_replay imports this module; it imports nothing from scan_replay.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

import pandas as pd

from swingbot.core.market import intraday_trend
from swingbot.core.market.session import US_MARKET_TZ

BAR = dt.timedelta(minutes=15)
SCAN_STEP = dt.timedelta(hours=1)          # the store's hourly grid, anchored at the 09:30 open
OHLCV = ("Open", "High", "Low", "Close", "Volume")


def _starts(bars_15m: pd.DataFrame | None) -> pd.DatetimeIndex:
    """The bar starts of ``bars_15m``; empty for None or no rows. An aware index raises."""
    if bars_15m is None or len(bars_15m) == 0:
        return pd.DatetimeIndex([])
    if getattr(bars_15m.index, "tz", None) is not None:
        raise ValueError("15-minute bars must carry a naive America/New_York index")
    return pd.DatetimeIndex(bars_15m.index)


def _closed_in_session(starts: pd.DatetimeIndex, session, until: dt.datetime):
    """Mask: bars starting at or after the open whose close is at or before ``until``."""
    return (starts >= pd.Timestamp(session.open)) & (starts + BAR <= pd.Timestamp(until))


def scan_times(day: dt.date, spy_15m: pd.DataFrame | None) -> list[dt.datetime]:
    """The hourly scan times of session ``day``: closes ``open + k * SCAN_STEP`` (k >= 1)
    strictly before the session close, kept when SPY has an in-session bar inside
    that hour. [] on a non-session day or without SPY bars."""
    session = intraday_trend.session_hours(day)
    starts = _starts(spy_15m)
    if session is None or len(starts) == 0:
        return []
    held = starts[_closed_in_session(starts, session, session.close)]
    times = []
    close = session.open + SCAN_STEP
    while close < session.close:
        inside = (held >= pd.Timestamp(close - SCAN_STEP)) & (held < pd.Timestamp(close))
        if inside.any():
            times.append(close)
        close += SCAN_STEP
    return times


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(OHLCV), index=pd.DatetimeIndex([]), dtype=float)


def session_bars(bars_15m: pd.DataFrame | None, day: dt.date,
                 scan_time: dt.datetime) -> pd.DataFrame:
    """D's bars with start >= session open and start + BAR <= min(scan_time, close),
    OHLCV columns as floats, sorted; an empty frame when there are none."""
    session = intraday_trend.session_hours(day)
    starts = _starts(bars_15m)
    if session is None or len(starts) == 0:
        return _empty()
    mask = _closed_in_session(starts, session, min(scan_time, session.close))
    return bars_15m.loc[mask, list(OHLCV)].astype(float).sort_index()


def partial_bar(bars_15m: pd.DataFrame | None, day: dt.date,
                scan_time: dt.datetime) -> pd.Series | None:
    """Session D's daily bar as it stood at ``scan_time``: Open of the first closed
    session bar, max High, min Low, last Close, summed (session-only) Volume.
    Named ``Timestamp(day)``; None before the first session bar closes."""
    bars = session_bars(bars_15m, day, scan_time)
    if bars.empty:
        return None
    return pd.Series({"Open": float(bars["Open"].iloc[0]), "High": float(bars["High"].max()),
                      "Low": float(bars["Low"].min()), "Close": float(bars["Close"].iloc[-1]),
                      "Volume": float(bars["Volume"].sum())}, name=pd.Timestamp(day))


def _with_partial(frame: pd.DataFrame, partial: pd.Series | None, day: dt.date) -> pd.DataFrame:
    """``frame``'s rows dated before ``day``, plus the partial row when there is one."""
    before = frame.loc[frame.index < pd.Timestamp(day)]
    if partial is None:
        return before
    row = partial.to_frame().T.reindex(columns=frame.columns)
    row.index = pd.DatetimeIndex([partial.name], name=frame.index.name)
    if before.empty:
        return row
    return pd.concat([before, row])


def asof_at(frames: Mapping[str, pd.DataFrame], bars_15m: Mapping[str, pd.DataFrame],
            day: dt.date, scan_time: dt.datetime) -> dict[str, pd.DataFrame]:
    """Every symbol of ``frames`` as of ``scan_time`` on session ``day``: its daily rows
    dated before ``day`` plus ``partial_bar`` of its 15-minute bars (none when the
    symbol has no 15-minute frame or no closed session bar yet). Inputs untouched."""
    return {symbol: _with_partial(frame, partial_bar(bars_15m.get(symbol), day, scan_time), day)
            for symbol, frame in frames.items()}


def scan_utc(scan_time: dt.datetime) -> dt.datetime:
    """A naive America/New_York scan time as an aware UTC datetime (the ``now`` the
    live functions take). An aware input raises."""
    if scan_time.tzinfo is not None:
        raise ValueError("scan_time must be a naive America/New_York datetime")
    return scan_time.replace(tzinfo=US_MARKET_TZ).astimezone(dt.timezone.utc)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_intraday_bars.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay_intraday.py`
Expected: the gate passes (every new function is far below 15); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_replay_intraday.py tests/scanning/test_replay_intraday_bars.py
git commit -m "feat(v259): scan-time grid and point-in-time partial bars for the hourly replay (V259B-1)"
```

### Task V259B-2: Exit seam: `runner_from_tp1`

**Model:** opus — a seam into the exit engine every VALIDATED badge depends on; the refactor must stay byte-identical under the scale-out witness.

**Files:**
- Modify: `swingbot/core/planning/exit_sim.py` (new `_scale_out_ctx` helper used by `_scale_out_exit_walk`; new public `runner_from_tp1` after `simulate_exit_from_fill`)
- Create: `tests/planning/test_exit_sim_runner_from_tp1.py`

**Interfaces:**
- Consumes: `exit_sim._WalkCtx`, `_runner_phase(df, ctx, tp1_index, trace=None)`, `_runner_result(ctx, runner)`, `_hold_cap_bars(plan, max_holding_days)`, `HORIZONS[...]["max_holding_days"]` (all exist in `exit_sim.py`).
- Produces (index § Contracts, final): `runner_from_tp1(df, entry_index: int, entry_price: float, plan: TradePlanV2, tp1_index: int, *, max_holding_days: int | None = None) -> ExitResult`. V259B-3 calls it with `entry_index = tp1_index = D's daily row` when TP1 banks on D's 15-minute segment.

Why (§ 4.5 corrections 2 and 12): the intraday walk must hand a trade whose TP1 already banked on D's 15-minute bars to the daily runner, with the runner floor, the chandelier ATR(14) and the v123 structure frame computed over **daily rows only** and the hold cap counted in sessions from the fill session. `_scale_out_exit_walk` cannot be entered after TP1, and `simulate_exit` (C 13), `_single_leg_exit_walk` (C 14) and `_pre_tp1_phase` (C 12) must gain no branch. The seam is a branch-free composition of the existing runner phase: the runner floor stop, the acceptance check on `close[tp1_index]`, then the walk from `tp1_index + 1` to `entry_index + cap`.

The refactor: `_scale_out_exit_walk` builds its `_WalkCtx` through a new `_scale_out_ctx` helper (same arguments, same `end`); `runner_from_tp1` uses the same helper, so both share one definition of the walk window. Nothing else in `exit_sim.py` changes.

- [ ] **Step 1: Write the failing tests**

Create `tests/planning/test_exit_sim_runner_from_tp1.py`:

```python
"""v259 Plan B: exit_sim.runner_from_tp1 -- the scale-out runner entered after TP1.

Parity: where the scale-out walk itself banks TP1 on row t, runner_from_tp1(...,
tp1_index=t) returns exactly the walk's result. The hold cap resolves as
simulate_exit_from_fill resolves it, counted from entry_index."""
import pytest

from swingbot.core.market.strategy_types import COMPRESSION_SHORT
from swingbot.core.planning import exit_sim
from swingbot.core.planning.exit_sim import runner_from_tp1, simulate_exit_from_fill
from swingbot.core.planning.plan_engine import PlanStatus, TradePlanV2
from tests.backtesting.test_pullback_dryup_witness import pin_code_defaults
from tests.helpers import make_ohlcv


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    pin_code_defaults(monkeypatch)


def _plan(**kw):
    base = dict(plan_id="p1", ticker="T", created_at="2024-01-02", source="strategy",
                strategy="Fibonacci", horizon_key="2w", direction="bullish",
                entry_type="market", trigger_price=100.0, entry_price=None, expiry_bars=3,
                stop_loss=95.0, tp1=106.0, tp1_fraction=0.5, tp2=110.0,
                breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
                quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.PENDING, status_history=[])
    base.update(kw)
    return TradePlanV2(**base)


SIGNAL = (100.0, 100.5, 99.5, 100.0)
FLAT = (100.0, 100.5, 99.5, 100.0)
HELD = (106.5, 107.0, 105.0, 106.5)          # above the 104 runner floor, below TP2
PATHS = {   # TP1 (106) first touches on row 3 in both paths
    "tp2": [SIGNAL, (100.0, 101.0, 99.0, 100.5), (100.5, 103.0, 100.0, 102.5),
            (102.5, 107.0, 102.0, 106.5), (106.5, 109.0, 106.0, 108.5),
            (108.5, 111.0, 108.0, 110.5), (110.5, 111.0, 104.0, 104.5)] + [FLAT] * 8,
    "timeout": [SIGNAL, (100.0, 101.0, 99.0, 100.5), (100.5, 103.0, 100.0, 102.5),
                (102.5, 107.0, 102.0, 106.5)] + [HELD] * 12,
}
BEAR = dict(direction="bearish", stop_loss=105.0, tp1=94.0, tp2=90.0)


def _mirror(bars):
    return [(200.0 - o, 200.0 - l, 200.0 - h, 200.0 - c) for o, h, l, c in bars]


def _case(path, bearish):
    bars = _mirror(PATHS[path]) if bearish else PATHS[path]
    return make_ohlcv(bars), (BEAR if bearish else {})


@pytest.mark.parametrize("bearish", [False, True], ids=["long", "short"])
@pytest.mark.parametrize("path", sorted(PATHS))
@pytest.mark.parametrize("max_holding_days", [None, 6])
def test_parity_with_the_scale_out_walk_after_tp1(path, bearish, max_holding_days):
    df, kw = _case(path, bearish)
    plan = _plan(**kw)
    walked = simulate_exit_from_fill(df, 0, 100.0, plan, scale_out=True,
                                     max_holding_days=max_holding_days)
    assert walked.outcome == "win" and walked.legs[0]["reason"] == "tp1"
    seam = runner_from_tp1(df, 0, 100.0, _plan(**kw), 3, max_holding_days=max_holding_days)
    assert vars(seam) == vars(walked)


def test_the_cap_counts_from_entry_index():
    df, _ = _case("timeout", False)
    result = runner_from_tp1(df, 0, 100.0, _plan(tp2=None), 3, max_holding_days=6)
    assert result.runner_outcome == "runner_timeout"
    assert result.exit_index == 6


def test_the_plan_hold_cap_wins_and_counts_the_fill_session_where_the_engine_does():
    df, kw = _case("timeout", True)
    plain = runner_from_tp1(df, 0, 100.0, _plan(**kw, tp2=None, hold_cap_bars=5), 3)
    compression = runner_from_tp1(df, 0, 100.0,
                                  _plan(**kw, tp2=None, hold_cap_bars=5,
                                        strategy=COMPRESSION_SHORT, entry_type="stop_entry",
                                        stop_ceiling_pct=10.0), 3)
    assert plain.exit_index == 5            # entry_index + hold_cap_bars
    assert compression.exit_index == 4      # its fill session is session 1


def test_tp1_on_the_entry_row_walks_the_runner_from_the_next_row():
    df, _ = _case("timeout", False)
    result = runner_from_tp1(df, 3, 100.0, _plan(tp2=None), 3, max_holding_days=4)
    assert result.entry_index == 3 and result.exit_index == 7
    assert [leg["reason"] for leg in result.legs] == ["tp1", "runner_timeout"]


def test_acceptance_on_the_tp1_rows_close_exits_the_runner_there():
    df, _ = _case("timeout", False)                 # row 3 closes at 106.5
    result = runner_from_tp1(df, 0, 100.0, _plan(acceptance_close_below=107.0), 3)
    assert result.exit_index == 3
    assert result.legs[1]["reason"] == "acceptance_exit"


def test_rows_after_the_cap_change_nothing():
    df, _ = _case("timeout", False)
    full = runner_from_tp1(df, 0, 100.0, _plan(tp2=None), 3, max_holding_days=6)
    cut = runner_from_tp1(df.iloc[:7], 0, 100.0, _plan(tp2=None), 3, max_holding_days=6)
    assert vars(cut) == vars(full)


@pytest.mark.parametrize("kw, tp1_index, match", [
    (dict(tp1_fraction=1.0), 3, "runner leg"),
    (dict(stop_loss=100.0), 3, "stop distance"),
    ({}, -1, "tp1_index"),
    ({}, 9, "tp1_index"),
])
def test_refusals(kw, tp1_index, match):
    df, _ = _case("timeout", False)
    with pytest.raises(ValueError, match=match):
        runner_from_tp1(df, 0, 100.0, _plan(**kw), tp1_index, max_holding_days=6)


def test_the_scale_out_walk_builds_its_context_through_the_shared_helper(monkeypatch):
    seen = []
    real = exit_sim._scale_out_ctx
    monkeypatch.setattr(exit_sim, "_scale_out_ctx", lambda *a: seen.append(a) or real(*a))
    df, _ = _case("tp2", False)
    simulate_exit_from_fill(df, 0, 100.0, _plan(), scale_out=True)
    assert len(seen) == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_exit_sim_runner_from_tp1.py`
Expected: collection error, `ImportError: cannot import name 'runner_from_tp1'`.

- [ ] **Step 3: Extract the context helper**

In `swingbot/core/planning/exit_sim.py`, add this helper directly above `def _scale_out_exit_walk(`:

```python
def _scale_out_ctx(df, entry_index: int, entry_price: float, plan: TradePlanV2,
                   max_holding_days: int, risk: float) -> _WalkCtx:
    """The scale-out walk's context: rows entry_index+1 .. min(entry_index +
    max_holding_days, n-1) are walked. Shared by _scale_out_exit_walk and
    runner_from_tp1 so both read one definition of the walk window."""
    is_bull = plan.direction == "bullish"
    return _WalkCtx(df["High"].values, df["Low"].values, df["Close"].values, entry_index,
                    entry_price, plan, is_bull, 1 if is_bull else -1, risk,
                    min(entry_index + max_holding_days, len(df) - 1), df["Open"].values)
```

and replace the body of `_scale_out_exit_walk` below its docstring (from `risk = abs(...)` to the final `return`) with:

```python
    risk = abs(entry_price - plan.stop_loss)
    if risk <= 0:
        return _no_trade(entry_index, entry_price)
    ctx = _scale_out_ctx(df, entry_index, entry_price, plan, max_holding_days, risk)
    pre = _pre_tp1_phase(ctx)
    if isinstance(pre, ExitResult):
        return pre
    return _runner_result(ctx, _runner_phase(df, ctx, pre, trace))
```

- [ ] **Step 4: Add the seam**

Append to the end of `swingbot/core/planning/exit_sim.py` (after `simulate_exit_from_fill`):

```python
# --- v259 Plan B: the runner entered after TP1 ----------------------------------

def runner_from_tp1(df, entry_index: int, entry_price: float, plan: TradePlanV2,
                    tp1_index: int, *, max_holding_days: int | None = None) -> ExitResult:
    """The scale-out walk's runner phase and result, as if TP1 banked on row
    ``tp1_index`` of a trade filled on row ``entry_index`` at ``entry_price``.

    v259's intraday walk banks TP1 on D's 15-minute bars and hands the runner to
    the daily rows here, with ``entry_index = tp1_index = D's row``: the runner
    floor stop, the acceptance check on ``close[tp1_index]``, then the chandelier,
    give-back and structure rules over ``df``'s rows from ``tp1_index + 1``. ATR and
    pivots therefore come from daily rows only. The hold cap resolves exactly as
    simulate_exit_from_fill resolves it and ends at row ``entry_index + cap``.

    Branch-free with respect to the walkers: it composes _scale_out_ctx,
    _runner_phase and _runner_result, and changes none of them. ValueError when
    the plan has no runner leg (tp1_fraction >= 1.0), a zero stop distance, or a
    ``tp1_index`` outside entry_index .. the cap's last row."""
    if plan.tp1_fraction >= 1.0:
        raise ValueError("runner_from_tp1 needs a runner leg: tp1_fraction must be < 1.0")
    risk = abs(entry_price - plan.stop_loss)
    if risk <= 0:
        raise ValueError("runner_from_tp1 needs a non-zero stop distance")
    if max_holding_days is None:
        max_holding_days = HORIZONS[plan.horizon_key]["max_holding_days"]
    ctx = _scale_out_ctx(df, entry_index, entry_price, plan,
                         _hold_cap_bars(plan, max_holding_days), risk)
    if not entry_index <= tp1_index <= ctx.end:
        raise ValueError(f"tp1_index {tp1_index} outside {entry_index}..{ctx.end}")
    return _runner_result(ctx, _runner_phase(df, ctx, tp1_index))
```

- [ ] **Step 5: Run the new tests and the exit-engine pins**

Run: `python scripts/dev/testrun.py file tests/planning/test_exit_sim_runner_from_tp1.py`
Expected: all pass.

Run each of these (the refactor must leave them green unchanged):
`python scripts/dev/testrun.py file tests/planning/test_exit_sim_scaleout_witness.py`
`python scripts/dev/testrun.py file tests/planning/test_exit_sim_scaleout.py`
`python scripts/dev/testrun.py file tests/planning/test_exit_sim_from_fill.py`
`python scripts/dev/testrun.py file tests/planning/test_exit_sim_hold_cap.py`
Expected: `0 failed` in each.

- [ ] **Step 6: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: passes; `_scale_out_exit_walk` drops (it no longer computes `is_bull`), `runner_from_tp1` is 5, `simulate_exit`, `_single_leg_exit_walk` and `_pre_tp1_phase` are unchanged.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/planning/exit_sim.py tests/planning/test_exit_sim_runner_from_tp1.py
git commit -m "feat(v259): exit_sim.runner_from_tp1, the runner entered after TP1 (V259B-2)"
```

### Task V259B-3: One walk across two resolutions: `walk_intraday`

**Model:** opus — fixes the fill and exit semantics of every hourly replay row and the handover into three daily walkers.

**Files:**
- Create: `swingbot/core/planning/intraday_walk.py`
- Create: `tests/planning/test_intraday_walk.py`

**Interfaces:**
- Consumes: `exit_sim.runner_from_tp1` (V259B-2); `exit_sim.simulate_exit`, `simulate_exit_from_fill`, `ExitResult`, `_fill_bar_exit`, `_is_compression`, `_limit_unfilled`, `_no_trade`, `_not_triggered` (exist); `lifecycle.trigger_hit`, `fill_price`, `limit_hit`, `limit_fill_price`, `limit_cancelled`, `stop_touched`; Plan A V259-1 `intraday_trend.session_hours`.
- Produces (index § Contracts, final): `WalkOutcome(result, fill_at, exit_at, held_days)` (frozen dataclass) and `walk_intraday(plan, bars_15m, daily, *, day, scan_time, scale_out=True) -> WalkOutcome`. V259B-3b adds the orders that do not fill the normal way; V259B-4 adds `net_r`; V259B-7 calls `walk_intraday` from the hourly `_alert`.

The walk conventions (Global Constraints "Walk conventions"; § 4.5 corrections 2 and 12). Rows marked 3b land in V259B-3b:

| Situation after the scan at `scan_time` on D | What happens |
|---|---|
| no 15-minute bar of D after the scan; (3b) v180 next-open or v192 waiting market plan | `simulate_exit(daily, D row, plan)` unchanged (a market plan with no bar left fills at D's close, as the daily replay does; next-open plans keep their next-session-open rule) |
| market plan | fills at the Open of the first segment bar |
| stop-entry plan | `trigger_hit` / `fill_price` on segment bars; (3b) the compression short's risk-cap cancel applies to a segment fill |
| limit plan | `limit_hit` / `limit_fill_price`; a v131 `limit_cancelled` bar cancels on D |
| still pending at D's close | (3b) a stop entry is invalidated when D's last session 15-minute Close is through the stop; else `simulate_exit(daily, D row, plan)` — its loop starts at D+1, so expiry counts sessions after D |
| filled on D | `_fill_bar_exit` on the fill bar for market (filled at its open), limit and compression fills, not stop-entry (as daily); then later bars: stop and TP1 only, stop first |
| stop touched on D | `loss`, -1R, exits at that bar's close |
| TP1 touched on D, scale-out runner | `runner_from_tp1(daily, D row, fill, plan, D row)` — runner floor, ATR and structure over daily rows, cap from the fill session |
| TP1 touched on D, single leg | `win` at TP1, exits at that bar's close |
| nothing hit by D's close | `simulate_exit_from_fill(daily, D row, fill, plan, fill_bar_check=False)`: break-even, stall and acceptance start at D+1 |

Exits on D carry `entry_index == exit_index == D's row`. A daily fill's `fill_at` is that session's open (a market fill at D's close: D's close); a daily exit's `exit_at` is that session's close. An unfilled order gets D's close here; V259B-3b gives the session it died in.

- [ ] **Step 1: Write the failing tests**

Create `tests/planning/test_intraday_walk.py`:

```python
"""v259 Plan B: intraday_walk.walk_intraday -- D's 15-minute bars, then daily rows.

Daily frames put D at row 20 after 20 flat sessions. 15-minute frames are
store-shaped: naive New York, labelled at bar start."""
import datetime as dt

import pandas as pd
import pytest

from swingbot.core.planning.exit_sim import runner_from_tp1, simulate_exit, simulate_exit_from_fill
from swingbot.core.planning.intraday_walk import WalkOutcome, walk_intraday
from swingbot.core.planning.plan_engine import PlanStatus, TradePlanV2
from tests.backtesting.test_pullback_dryup_witness import pin_code_defaults
from tests.helpers import make_ohlcv

D = dt.date(2024, 12, 2)            # Monday
ROW = 20
FLAT = (100.0, 100.5, 99.5, 100.0)
QUIET = (100.0, 100.2, 99.8, 100.0)


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    pin_code_defaults(monkeypatch)


def _plan(**kw):
    base = dict(plan_id="p1", ticker="T", created_at="2024-12-02", source="strategy",
                strategy="Fibonacci", horizon_key="2w", direction="bullish",
                entry_type="market", trigger_price=100.0, entry_price=None, expiry_bars=3,
                stop_loss=95.0, tp1=106.0, tp1_fraction=0.5, tp2=110.0,
                breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
                quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.PENDING, status_history=[])
    base.update(kw)
    return TradePlanV2(**base)


def _daily(day=D, after=None, d_row=FLAT):
    after = [FLAT] * 15 if after is None else after
    start = (pd.Timestamp(day) - pd.offsets.BDay(ROW)).date().isoformat()
    frame = make_ohlcv([FLAT] * ROW + [d_row] + list(after), start=start)
    assert frame.index[ROW] == pd.Timestamp(day)
    return frame


def _bars(day=D, overrides=None, last="15:45"):
    starts = pd.date_range(f"{day} 09:30", f"{day} {last}", freq="15min")
    rows = [(overrides or {}).get(s.strftime("%H:%M"), QUIET) for s in starts]
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=starts).assign(Volume=1e3)


def _at(day, hhmm):
    return dt.datetime.combine(day, dt.time(*(int(x) for x in hhmm.split(":"))))


def _walk(plan, bars, daily, *, day=D, scan="10:30", scale_out=True):
    return walk_intraday(plan, bars, daily, day=day, scan_time=_at(day, scan), scale_out=scale_out)


def test_a_market_plan_fills_at_the_first_open_after_the_scan_and_hands_over():
    bars = _bars(overrides={"10:00": (100.0, 103.0, 97.0, 100.0),
                            "10:30": (100.4, 100.6, 100.2, 100.5)})
    daily = _daily()
    out = _walk(_plan(), bars, daily)
    expected = simulate_exit_from_fill(daily, ROW, 100.4, _plan(), scale_out=True, fill_bar_check=False)
    assert isinstance(out, WalkOutcome)
    assert vars(out.result) == vars(expected)
    assert out.fill_at == _at(D, "10:30")
    assert out.exit_at == _at(daily.index[expected.exit_index].date(), "16:00")
    assert out.held_days == (out.exit_at.date() - D).days


def test_bars_before_the_scan_never_trigger_a_stop_entry():
    bars = _bars(overrides={"10:00": (100.0, 102.0, 99.9, 100.0),
                            "11:00": (100.9, 101.5, 100.8, 101.2)})
    out = _walk(_plan(entry_type="stop_entry", trigger_price=101.0), bars, _daily())
    assert out.result.entry_price == 101.0
    assert out.fill_at == _at(D, "11:00")


def test_stop_first_when_one_15_minute_bar_touches_both():
    bars = _bars(overrides={"11:00": (100.0, 107.0, 94.0, 100.0)})
    out = _walk(_plan(), bars, _daily())
    assert (out.result.outcome, out.result.r_total) == ("loss", -1.0)
    assert out.result.entry_index == out.result.exit_index == ROW
    assert (out.exit_at, out.held_days) == (_at(D, "11:15"), 1)


TP1_ON_D = {"10:30": (100.0, 100.3, 99.9, 100.1), "11:00": (100.1, 106.5, 100.0, 106.2)}


def test_tp1_on_d_carries_the_runner_floor_across_the_switch():
    daily = _daily(d_row=(100.0, 106.5, 99.5, 106.2),
                   after=[(106.0, 107.0, 103.9, 105.0)] + [FLAT] * 14)
    out = _walk(_plan(), _bars(overrides=TP1_ON_D), daily)
    assert vars(out.result) == vars(runner_from_tp1(daily, ROW, 100.0, _plan(), ROW))
    assert [leg["reason"] for leg in out.result.legs] == ["tp1", "runner_be"]
    assert out.result.legs[1]["exit_price"] == pytest.approx(104.0)    # entry + 2/3 x (tp1 - entry)
    assert out.result.exit_index == ROW + 1
    assert out.exit_at == _at(dt.date(2024, 12, 3), "16:00")


def test_tp1_on_d_single_leg_exits_at_the_bar_close():
    out = _walk(_plan(), _bars(overrides=TP1_ON_D), _daily(), scale_out=False)
    assert (out.result.outcome, out.result.r_total) == ("win", 1.2)
    assert out.result.legs == [{"fraction": 1.0, "exit_price": 106.0, "r": 1.2, "reason": "tp1"}]
    assert out.exit_at == _at(D, "11:15")


def test_a_market_fill_gapping_through_the_stop_is_a_flat_scratch():
    out = _walk(_plan(), _bars(overrides={"10:30": (94.0, 94.5, 93.5, 94.2)}), _daily())
    assert (out.result.outcome, out.result.r_total) == ("scratch", 0.0)
    assert out.result.legs[0]["reason"] == "gap_through_stop"
    assert out.exit_at == _at(D, "10:45")


def test_a_stop_entry_still_pending_at_d_close_hands_over_from_d():
    plan = _plan(entry_type="stop_entry", trigger_price=103.0)
    daily = _daily(after=[FLAT, (102.0, 104.0, 101.5, 103.5)] + [FLAT] * 13)
    out = _walk(plan, _bars(), daily)
    assert vars(out.result) == vars(simulate_exit(daily, ROW, plan, scale_out=True))
    assert out.fill_at == _at(dt.date(2024, 12, 4), "09:30")


def test_no_bar_after_the_scan_falls_back_to_the_daily_walk():
    daily = _daily()
    out = _walk(_plan(), _bars(last="10:15"), daily)
    assert vars(out.result) == vars(simulate_exit(daily, ROW, _plan(), scale_out=True))
    assert out.fill_at == _at(D, "16:00")          # the daily replay's close fill
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.planning.intraday_walk'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/planning/intraday_walk.py`:

```python
"""v259 Plan B: one walk across two resolutions -- D's 15-minute bars, then daily rows.

Entry by the engine's own rule on D's 15-minute bars after the scan; the rest of
D at 15-minute resolution (stop and TP1 only, stop first); then a handover at
D's daily row to simulate_exit (still pending), simulate_exit_from_fill (filled,
nothing hit) or runner_from_tp1 (TP1 banked on D). ATR, pivots and structure come
from daily rows only; the hold cap counts sessions from the fill session (spec
§ 4.5 items 2 and 12). ``bars_15m``: naive New York, labelled at bar start.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass

import pandas as pd

from swingbot.core.market import intraday_trend
from swingbot.core.market.session import RTH_CLOSE, RTH_OPEN
from .exit_sim import (ExitResult, _fill_bar_exit, _is_compression, _limit_unfilled,
                       _no_trade, _not_triggered, runner_from_tp1, simulate_exit,
                       simulate_exit_from_fill)
from .lifecycle import (fill_price, limit_cancelled, limit_fill_price, limit_hit,
                        stop_touched, trigger_hit)
from .plan_types import TradePlanV2

#: The store's bar length; equal to scan_replay_intraday.BAR (planning never imports scanning).
BAR = dt.timedelta(minutes=15)


@dataclass(frozen=True)
class WalkOutcome:
    """One plan's walk from an hourly scan. Times are naive America/New_York."""
    result: ExitResult
    fill_at: dt.datetime | None    # the 15-min fill bar's start, or the fill session's open
    exit_at: dt.datetime | None    # the 15-min exit bar's close, or the exit session's close;
                                   # never filled: the close of the session the order died
    held_days: int                 # calendar days fill -> exit, at least 1; 0 when never filled


# --- times -----------------------------------------------------------------------

def _session_open(day: dt.date) -> dt.datetime:
    session = intraday_trend.session_hours(day)
    return session.open if session is not None else dt.datetime.combine(day, RTH_OPEN)


def _session_close(day: dt.date) -> dt.datetime:
    session = intraday_trend.session_hours(day)
    return session.close if session is not None else dt.datetime.combine(day, RTH_CLOSE)


def _row_day(daily: pd.DataFrame, row: int) -> dt.date:
    return daily.index[row].date()


def _bar_close(seg: pd.DataFrame, row: int) -> dt.datetime:
    return (seg.index[row] + BAR).to_pydatetime()


def _held_outcome(result: ExitResult, fill_at: dt.datetime, exit_at: dt.datetime) -> WalkOutcome:
    return WalkOutcome(result, fill_at, exit_at, max(1, (exit_at.date() - fill_at.date()).days))


def _dead_outcome(result: ExitResult, died_on: dt.date) -> WalkOutcome:
    return WalkOutcome(result, None, _session_close(died_on), 0)


# --- entry on D's segment --------------------------------------------------------

def _segment(bars_15m: pd.DataFrame | None, day: dt.date, scan_time: dt.datetime) -> pd.DataFrame:
    """D's session bars opening at or after ``scan_time`` and closing by D's close."""
    session = intraday_trend.session_hours(day)
    if session is None or bars_15m is None or len(bars_15m) == 0:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close"], index=pd.DatetimeIndex([]))
    starts = pd.DatetimeIndex(bars_15m.index)
    keep = ((starts >= pd.Timestamp(max(scan_time, session.open)))
            & (starts + BAR <= pd.Timestamp(session.close)))
    return bars_15m.loc[keep].sort_index()


def _rows(seg: pd.DataFrame):
    return zip(range(len(seg)), seg["Open"].values, seg["High"].values, seg["Low"].values)


def _limit_fill(plan, seg):
    for k, bar_open, high, low in _rows(seg):
        if limit_hit(plan, float(high), float(low)):
            return k, limit_fill_price(plan, float(bar_open))
        if limit_cancelled(plan, float(high), float(low)):
            return _limit_unfilled(plan, cancelled=True)
    return None


def _stop_fill(plan, seg):
    for k, bar_open, high, low in _rows(seg):
        if trigger_hit(plan, float(high), float(low)):
            return k, fill_price(plan, float(bar_open))
    return None


def _segment_fill(plan: TradePlanV2, seg: pd.DataFrame):
    """(segment row, fill price) of the first fill after the scan; an ExitResult when
    the order dies on the segment (a cancelled v131 limit); None while still pending."""
    if plan.entry_type == "market":
        return 0, float(seg["Open"].iloc[0])
    if plan.entry_type == "limit":
        return _limit_fill(plan, seg)
    return _stop_fill(plan, seg)


def _entry_refused(plan: TradePlanV2, price: float, d_index: int) -> ExitResult | None:
    """A fill with no stop distance books no trade (V259B-3b adds the risk-cap cancel)."""
    if abs(price - plan.stop_loss) <= 0:
        return _no_trade(d_index, price)
    return None


# --- the walk after a fill on D --------------------------------------------------

def _checks_fill_bar(plan: TradePlanV2) -> bool:
    """Market fills (at the bar's open: its whole range follows the fill), limit fills and
    the compression short check their fill bar; a stop-entry fill does not, as daily."""
    return plan.entry_type in ("market", "limit") or _is_compression(plan)


def _first_touch(plan: TradePlanV2, seg: pd.DataFrame, start: int):
    """(row, "stop" | "tp1") of the first touch on segment rows start.., stop first; None."""
    bull = plan.direction == "bullish"
    for j in range(start, len(seg)):
        high, low = float(seg["High"].iloc[j]), float(seg["Low"].iloc[j])
        if stop_touched(plan, high, low):
            return j, "stop"
        if (high >= plan.tp1) if bull else (low <= plan.tp1):
            return j, "tp1"
    return None


def _one_leg(d_index: int, price: float, outcome: str, exit_price: float, r: float,
             reason: str) -> ExitResult:
    return ExitResult(outcome=outcome, runner_outcome=None, entry_index=d_index,
                      exit_index=d_index, entry_price=price, r_total=r,
                      legs=[{"fraction": 1.0, "exit_price": exit_price, "r": r, "reason": reason}])


def _touch_outcome(plan, daily, d_index, price, touch, seg, scale_out, fill_at) -> WalkOutcome:
    row, kind = touch
    if kind == "stop":
        return _held_outcome(_one_leg(d_index, price, "loss", plan.stop_loss, -1.0, "stop"),
                             fill_at, _bar_close(seg, row))
    if scale_out and plan.tp1_fraction < 1.0:
        result = runner_from_tp1(daily, d_index, price, plan, d_index)
        return _held_outcome(result, fill_at, _session_close(_row_day(daily, result.exit_index)))
    rr = round(abs(plan.tp1 - price) / abs(price - plan.stop_loss), 3)
    return _held_outcome(_one_leg(d_index, price, "win", plan.tp1, rr, "tp1"),
                         fill_at, _bar_close(seg, row))


def _walk_filled(plan, seg, daily, d_index, fill, scale_out, day) -> WalkOutcome:
    row, price = fill
    refused = _entry_refused(plan, price, d_index)
    if refused is not None:
        return _dead_outcome(refused, day)
    fill_at = seg.index[row].to_pydatetime()
    early = _fill_bar_exit(seg, row, price, plan) if _checks_fill_bar(plan) else None
    if early is not None:
        return _held_outcome(dataclasses.replace(early, entry_index=d_index, exit_index=d_index),
                             fill_at, _bar_close(seg, row))
    touch = _first_touch(plan, seg, row + 1)
    if touch is not None:
        return _touch_outcome(plan, daily, d_index, price, touch, seg, scale_out, fill_at)
    result = simulate_exit_from_fill(daily, d_index, price, plan, scale_out=scale_out,
                                     fill_bar_check=False)
    return _held_outcome(result, fill_at, _session_close(_row_day(daily, result.exit_index)))


# --- the daily handover for an order not filled on D ------------------------------

def _daily_outcome(plan, daily, d_index, scale_out, day) -> WalkOutcome:
    """simulate_exit from D's row: its loop reads rows after D (a plain market plan with
    no 15-minute bar left fills at D's close, as the daily replay does)."""
    result = simulate_exit(daily, d_index, plan, scale_out=scale_out)
    if result.exit_index is None:                       # never filled, or no stop distance
        return _dead_outcome(result, day)
    entry = result.entry_index
    fill_at = _session_close(day) if entry == d_index else _session_open(_row_day(daily, entry))
    return _held_outcome(result, fill_at, _session_close(_row_day(daily, result.exit_index)))


def walk_intraday(plan: TradePlanV2, bars_15m: pd.DataFrame | None, daily: pd.DataFrame, *,
                  day: dt.date, scan_time: dt.datetime, scale_out: bool = True) -> WalkOutcome:
    """Fill ``plan`` on D's 15-minute bars from ``scan_time`` and walk it to its exit:
    the rest of D at 15-minute resolution, then ``daily``'s rows after D. Reads only
    D's session bars starting at or after ``scan_time``; ``daily``'s D row is the
    handover row and is never walked."""
    d_index = daily.index.get_loc(pd.Timestamp(day))
    seg = _segment(bars_15m, day, scan_time)
    if seg.empty:
        return _daily_outcome(plan, daily, d_index, scale_out, day)
    fill = _segment_fill(plan, seg)
    if isinstance(fill, ExitResult):
        return _dead_outcome(fill, day)
    if fill is not None:
        return _walk_filled(plan, seg, daily, d_index, fill, scale_out, day)
    return _daily_outcome(plan, daily, d_index, scale_out, day)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity, syntax and the exit-engine neighbours**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/planning/intraday_walk.py`
Expected: passes (every function far below 15); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/intraday_walk.py tests/planning/test_intraday_walk.py
git commit -m "feat(v259): intraday_walk -- fill on 15-minute bars, hand over to the daily walkers (V259B-3)"
```

### Task V259B-3b: Orders that do not fill the normal way, and the session an unfilled order died

**Model:** opus — next-open routing, invalidation at D's close and the compression risk cap decide which hourly plans ever become trades; `exit_at` of a dead order drives part 2's open-ticker rule.

**Files:**
- Modify: `swingbot/core/planning/intraday_walk.py` (created by V259B-3)
- Modify: `tests/planning/test_intraday_walk.py` (created by V259B-3)

**Interfaces:**
- Consumes: everything V259B-3 created in `intraday_walk.py`; `next_open_entry.uses_next_open_fill`, `gap_reclaim.waits_for_open`, `lifecycle.pending_invalidated`, `risk_limits.planned_loss_pct`, `stop_scope.plan_stop_ceiling` (exist).
- Produces: no new public name. `walk_intraday` and `WalkOutcome` keep the V259B-3 signatures (index § Contracts); after this task they implement every row of V259B-3's table, and `exit_at` of an order that never filled is the close of the session it died in (contract text in the index).

What this task adds to `walk_intraday` (the rows marked 3b in V259B-3's table):
1. **Next-session-open plans** (`uses_next_open_fill` — v180 Turtle Soup — or `waits_for_open` — v192) ignore D's 15-minute bars and go to `simulate_exit(daily, D row, plan)`; their fill is the next session's open (Global Constraints "Walk conventions").
2. **Invalidation at D's close:** a stop-entry order still pending after D's segment is dead when D's last session 15-minute Close is through the stop (`pending_invalidated`), exactly where the daily engine checks a pending bar's close. A limit is never invalidated, as in `_limit_entry_exit`. Cancel reason `"invalidated"` for the compression short, `None` otherwise (as `simulate_exit`).
3. **The compression short's risk cap** applies to a segment fill as `exit_sim._compression_fill` applies it to a daily fill: a fill whose planned loss exceeds `plan_stop_ceiling(plan)` is `not_triggered("risk_cap")`.
4. **The session an unfilled order died** (`_death_row`): for an order handed to the daily rows that never fills, `exit_at` is the close of its first trigger row (only the risk cap refuses a trigger), invalidating close or cancelling bar after D; else the last row of its expiry window (`D + expiry_bars`, the daily loops' last live row); a market plan (a refused next-open fill) dies on D+1. A `no_trade` result dies on its fill row.

- [ ] **Step 1: Add the failing tests**

In `tests/planning/test_intraday_walk.py`, add beside the existing imports and constants:

```python
from swingbot.core.market.strategy_types import COMPRESSION_SHORT
from swingbot.core.planning import intraday_walk

HALF = dt.date(2024, 11, 29)        # 13:00 close
```

and append these tests at the end of the file:

```python
def test_a_v131_limit_cancelled_on_d():
    plan = _plan(entry_type="limit", trigger_price=99.0, limit_cancel_level=101.0)
    out = _walk(plan, _bars(overrides={"11:00": (100.5, 101.5, 100.2, 101.2)}), _daily())
    assert (out.result.outcome, out.result.cancel_reason) == ("not_triggered", "cancelled")
    assert (out.exit_at, out.held_days) == (_at(D, "16:00"), 0)


def test_a_half_day_ignores_post_close_bars():
    bars = _bars(day=HALF, last="19:45", overrides={"13:15": (100.0, 100.0, 90.0, 95.0)})
    daily = _daily(day=HALF)
    out = _walk(_plan(), bars, daily, day=HALF, scan="12:30")
    expected = simulate_exit_from_fill(daily, ROW, 100.0, _plan(), scale_out=True, fill_bar_check=False)
    assert vars(out.result) == vars(expected)


def test_a_limit_fill_bar_that_reaches_the_stop_is_a_loss():
    plan = _plan(entry_type="limit", trigger_price=99.5, expiry_bars=1)
    out = _walk(plan, _bars(overrides={"10:45": (100.0, 100.1, 94.5, 95.5)}), _daily())
    assert (out.result.outcome, out.result.entry_price) == ("loss", 99.5)
    assert (out.fill_at, out.exit_at) == (_at(D, "10:45"), _at(D, "11:00"))


def test_a_pending_plan_invalidated_by_d_last_close_never_reaches_the_daily_rows():
    plan = _plan(entry_type="stop_entry", trigger_price=103.0)
    daily = _daily(after=[(103.0, 105.0, 102.0, 104.0)] + [FLAT] * 14)    # would trigger on D+1
    out = _walk(plan, _bars(overrides={"15:45": (96.0, 96.2, 94.4, 94.6)}), daily)
    assert (out.result.outcome, out.result.cancel_reason) == ("not_triggered", None)
    assert (out.fill_at, out.exit_at, out.held_days) == (None, _at(D, "16:00"), 0)


@pytest.mark.parametrize("helper", ["uses_next_open_fill", "waits_for_open"])
def test_next_session_open_plans_ignore_the_15_minute_bars(monkeypatch, helper):
    monkeypatch.setattr(intraday_walk, helper, lambda plan: True)
    daily = _daily()
    out = _walk(_plan(), _bars(overrides={"10:30": (100.0, 100.0, 90.0, 95.0)}), daily)
    assert vars(out.result) == vars(simulate_exit(daily, ROW, _plan(), scale_out=True))


def _compression(**kw):
    return _plan(strategy=COMPRESSION_SHORT, direction="bearish", entry_type="stop_entry",
                 stop_loss=105.0, tp1=94.0, tp2=90.0, **kw)


@pytest.mark.parametrize("ceiling, outcome", [(1.0, "not_triggered"), (10.0, "timeout")])
def test_the_compression_short_risk_cap_applies_to_a_segment_fill(ceiling, outcome):
    plan = _compression(trigger_price=99.6, stop_ceiling_pct=ceiling)
    out = _walk(plan, _bars(overrides={"11:00": (99.8, 99.9, 99.4, 99.5)}), _daily(), scale_out=False)
    assert out.result.outcome == outcome
    if outcome == "not_triggered":
        assert (out.result.cancel_reason, out.exit_at) == ("risk_cap", _at(D, "16:00"))
    else:
        assert out.result.entry_price == 99.6


def test_an_expired_stop_entry_dies_at_the_close_of_its_last_live_session():
    out = _walk(_plan(entry_type="stop_entry", trigger_price=103.0, expiry_bars=3), _bars(), _daily())
    assert out.result.outcome == "not_triggered"
    assert (out.exit_at, out.held_days) == (_at(dt.date(2024, 12, 5), "16:00"), 0)      # D+3


def test_a_stop_entry_invalidated_in_the_daily_tail_dies_that_session():
    daily = _daily(after=[FLAT, (96.0, 96.5, 93.5, 94.0)] + [FLAT] * 13)
    out = _walk(_plan(entry_type="stop_entry", trigger_price=103.0), _bars(), daily)
    assert out.exit_at == _at(dt.date(2024, 12, 4), "16:00")                            # D+2


def test_a_limit_cancelled_in_the_daily_tail_dies_that_session():
    plan = _plan(entry_type="limit", trigger_price=99.0, limit_cancel_level=101.0)
    daily = _daily(after=[(100.5, 101.5, 100.2, 101.2)] + [FLAT] * 14)
    out = _walk(plan, _bars(), daily)
    assert (out.result.cancel_reason, out.exit_at) == ("cancelled", _at(dt.date(2024, 12, 3), "16:00"))


def test_a_compression_trigger_refused_by_the_risk_cap_dies_on_its_trigger_session():
    daily = _daily(after=[FLAT, (99.4, 99.5, 98.8, 99.0)] + [FLAT] * 13)
    out = _walk(_compression(trigger_price=99.0, stop_ceiling_pct=1.0), _bars(), daily)
    assert (out.result.cancel_reason, out.exit_at) == ("risk_cap", _at(dt.date(2024, 12, 4), "16:00"))


def test_held_days_count_calendar_days_across_a_weekend():
    daily = _daily(after=[FLAT] * 4 + [(100.0, 100.5, 94.0, 95.0)] + [FLAT] * 10)
    out = _walk(_plan(), _bars(), daily)
    assert out.result.outcome == "loss"
    assert out.exit_at == _at(dt.date(2024, 12, 9), "16:00")      # Monday after
    assert out.held_days == 7
```

- [ ] **Step 2: Run the tests to verify the new ones fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: the V259B-3 tests pass; `test_a_pending_plan_invalidated...`, `test_next_session_open_plans...` (both cases), `test_the_compression_short_risk_cap...[1.0-not_triggered]`, `test_an_expired_stop_entry...`, `test_a_stop_entry_invalidated_in_the_daily_tail...`, `test_a_limit_cancelled_in_the_daily_tail...` and `test_a_compression_trigger_refused...` fail (wrong outcome or D's close as `exit_at`). The limit, half-day and weekend tests already pass: they pin V259B-3 behaviour.

- [ ] **Step 3: Extend the module**

In `swingbot/core/planning/intraday_walk.py`:

(a) Imports — add `from swingbot.core.risk_limits import planned_loss_pct` after the `session` import, `from .gap_reclaim import waits_for_open` after the `exit_sim` import, `pending_invalidated` to the `lifecycle` import, and after it:

```python
from .next_open_entry import uses_next_open_fill
```

and `from .stop_scope import plan_stop_ceiling` after the `plan_types` import.

(b) Add directly above `def _rows(`:

```python
def _waits_for_next_session(plan: TradePlanV2) -> bool:
    """v180 next-open and v192 waiting market plans keep their next-session-open fill."""
    return plan.entry_type == "market" and (uses_next_open_fill(plan) or waits_for_open(plan))
```

(c) Replace `_entry_refused` with:

```python
def _entry_refused(plan: TradePlanV2, price: float, d_index: int) -> ExitResult | None:
    """The compression short's risk-cap cancel (an entry decision, as exit_sim's
    _compression_fill), or a fill with no stop distance (no trade)."""
    if _is_compression(plan) and planned_loss_pct(price, plan.stop_loss) > plan_stop_ceiling(plan):
        return _not_triggered("risk_cap")
    if abs(price - plan.stop_loss) <= 0:
        return _no_trade(d_index, price)
    return None
```

(d) Replace `_daily_outcome` with these three functions:

```python
def _dies_on(plan: TradePlanV2, daily: pd.DataFrame, j: int) -> bool:
    high, low, close = (float(daily[col].iloc[j]) for col in ("High", "Low", "Close"))
    if plan.entry_type == "limit":
        return limit_cancelled(plan, high, low)
    return trigger_hit(plan, high, low) or pending_invalidated(plan, close)


def _death_row(plan: TradePlanV2, daily: pd.DataFrame, d_index: int) -> int:
    """The daily row on whose close an order that never filled died: a stop entry's first
    trigger row (only the risk cap refuses one) or invalidating close, a limit's cancelling
    bar, else the last row of its expiry window; D+1 for a market plan (a refused
    next-open fill)."""
    end = len(daily) - 1
    if plan.entry_type == "market":
        return min(d_index + 1, end)
    last = min(d_index + int(plan.expiry_bars), end)
    for j in range(d_index + 1, last + 1):
        if _dies_on(plan, daily, j):
            return j
    return last


def _daily_outcome(plan, daily, d_index, scale_out, day) -> WalkOutcome:
    """simulate_exit from D's row: its loop reads rows after D (a plain market plan with
    no 15-minute bar left fills at D's close, as the daily replay does)."""
    result = simulate_exit(daily, d_index, plan, scale_out=scale_out)
    if result.exit_index is None:                       # never filled, or no stop distance
        row = result.entry_index if result.entry_index is not None else _death_row(plan, daily, d_index)
        return _dead_outcome(result, _row_day(daily, row))
    entry = result.entry_index
    fill_at = _session_close(day) if entry == d_index else _session_open(_row_day(daily, entry))
    return _held_outcome(result, fill_at, _session_close(_row_day(daily, result.exit_index)))
```

(e) Replace the body of `walk_intraday` below its docstring with:

```python
    d_index = daily.index.get_loc(pd.Timestamp(day))
    seg = _segment(bars_15m, day, scan_time)
    if seg.empty or _waits_for_next_session(plan):
        return _daily_outcome(plan, daily, d_index, scale_out, day)
    fill = _segment_fill(plan, seg)
    if isinstance(fill, ExitResult):
        return _dead_outcome(fill, day)
    if fill is not None:
        return _walk_filled(plan, seg, daily, d_index, fill, scale_out, day)
    if plan.entry_type == "stop_entry" and pending_invalidated(plan, float(seg["Close"].iloc[-1])):
        return _dead_outcome(_not_triggered("invalidated" if _is_compression(plan) else None), day)
    return _daily_outcome(plan, daily, d_index, scale_out, day)
```

Update the `WalkOutcome.exit_at` comment if it still mentions D's close for every unfilled order (it should read "never filled: the close of the session the order died").

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: all pass, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/planning/test_exit_sim_from_fill.py`
Expected: `0 failed` (no import cycle: `intraday_walk` imports `exit_sim`, `next_open_entry` and `gap_reclaim`; none of them imports `intraday_walk`).

- [ ] **Step 5: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: passes; `walk_intraday` is about 7, `_death_row` 4, `_dies_on` 3.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/intraday_walk.py tests/planning/test_intraday_walk.py
git commit -m "feat(v259): intraday walk -- next-open routing, D-close invalidation, risk cap, death session (V259B-3b)"
```

### Task V259B-4: Net-of-friction R for a walk: `net_r`

**Model:** sonnet — a thin, fully specified wrapper over the existing `frictions.net_r_legs`, with hand-computed expectations given.

**Files:**
- Modify: `swingbot/core/planning/intraday_walk.py` (created by V259B-3)
- Modify: `tests/planning/test_intraday_walk.py` (created by V259B-3)

**Interfaces:**
- Consumes: `WalkOutcome` (V259B-3); `swingbot.core.edge.frictions.net_r_legs(entry, stop_loss, direction, legs, *, days) -> float` (exists, v238), which already slips the entry and every exit leg against the trade (`apply_frictions`, `config.SLIPPAGE_BPS`), takes one round-trip `commission_r()`, and charges `borrow_r(entry, risk, days)` on shorts only.
- Produces (index § Contracts, final): `net_r(plan, outcome: WalkOutcome) -> float | None`. V259B-7 stores it as `ReplayAlert.r_net`; V259B-13 and every shot statistic read rows as net R (`provenance["r_basis"] = "net"`).

Spec § 4.5 item 3: the shot books every row net of frictions. Risk is the planned stop distance from the **actual** fill (`result.entry_price`), the `net_r_legs` convention. The index contract's "minus `borrow_r(...)` for bearish plans" is the borrow `net_r_legs` already charges from `days=outcome.held_days`; `net_r` must not subtract it a second time. A walk with no position books `None`: `not_triggered` (no fill) and `no_trade` (no legs) are not trades.

- [ ] **Step 1: Write the failing tests**

In `tests/planning/test_intraday_walk.py`, add beside the existing imports:

```python
from swingbot import config
from swingbot.core.edge import frictions
from swingbot.core.planning.exit_sim import ExitResult
from swingbot.core.planning.intraday_walk import net_r
```

and append:

```python
@pytest.fixture
def _costs(monkeypatch):
    """The friction constants the hand-computed numbers below use."""
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_PER_TRADE", 1.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_RISK_BASIS", 100.0, raising=False)


def _outcome(entry, legs, held_days, outcome="win"):
    result = ExitResult(outcome=outcome, runner_outcome=None, entry_index=ROW, exit_index=ROW,
                        entry_price=entry, r_total=0.0, legs=legs)
    return WalkOutcome(result, _at(D, "10:30"), _at(D, "11:15"), held_days)


def _leg(price, fraction=1.0, reason="tp1"):
    return {"fraction": fraction, "exit_price": price, "r": 0.0, "reason": reason}


def test_a_long_stop_out_books_slippage_both_sides_and_one_commission(_costs):
    # fill 100 x 1.0005 = 100.05; exit 95 x 0.9995 = 94.9525; (94.9525 - 100.05) / 5 = -1.0195;
    # minus 2 x 1 / 100 = 0.02 commission
    got = net_r(_plan(), _outcome(100.0, [_leg(95.0, reason="stop")], 1, "loss"))
    assert got == pytest.approx(-1.0395)


def test_a_short_pays_borrow_over_its_calendar_days(_costs):
    plan = _plan(direction="bearish", stop_loss=105.0, tp1=94.0, tp2=90.0)
    # fill 100 x 0.9995 = 99.95; cover 94 x 1.0005 = 94.047; (99.95 - 94.047) / 5 = 1.1806;
    # minus 0.02 commission; minus borrow 100 x 0.005 / 365 x 7 / 5 = 0.00191781
    got = net_r(plan, _outcome(100.0, [_leg(94.0)], 7))
    assert got == pytest.approx(1.1806 - 0.02 - 0.0019178082, abs=1e-9)


def test_borrow_is_charged_once(_costs):
    plan = _plan(direction="bearish", stop_loss=105.0, tp1=94.0, tp2=90.0)
    outcome = _outcome(100.0, [_leg(94.0)], 7)
    direct = frictions.net_r_legs(100.0, 105.0, "bearish", outcome.result.legs, days=7)
    assert net_r(plan, outcome) == pytest.approx(direct)


def test_a_long_never_pays_borrow(_costs):
    legs = [_leg(106.0)]
    assert net_r(_plan(), _outcome(100.0, legs, 1)) == net_r(_plan(), _outcome(100.0, legs, 30))


def test_a_short_held_longer_nets_less(_costs):
    plan = _plan(direction="bearish", stop_loss=105.0, tp1=94.0, tp2=90.0)
    legs = [_leg(94.0)]
    assert net_r(plan, _outcome(100.0, legs, 30)) < net_r(plan, _outcome(100.0, legs, 1))


def test_a_scale_out_walk_nets_its_two_legs_below_the_gross_r(_costs):
    daily = _daily(d_row=(100.0, 106.5, 99.5, 106.2),
                   after=[(106.0, 107.0, 103.9, 105.0)] + [FLAT] * 14)
    out = _walk(_plan(), _bars(overrides=TP1_ON_D), daily)
    assert len(out.result.legs) == 2
    expected = frictions.net_r_legs(100.0, 95.0, "bullish", out.result.legs, days=out.held_days)
    assert net_r(_plan(), out) == pytest.approx(expected)
    assert net_r(_plan(), out) < out.result.r_total


def test_a_flat_gap_through_scratch_still_pays_its_costs(_costs):
    out = _walk(_plan(), _bars(overrides={"10:30": (94.0, 94.5, 93.5, 94.2)}), _daily())
    assert out.result.r_total == 0.0
    assert net_r(_plan(), out) < 0.0


def test_no_position_books_none():
    not_triggered = WalkOutcome(ExitResult(outcome="not_triggered", runner_outcome=None,
                                           entry_index=None, exit_index=None, entry_price=None,
                                           r_total=0.0, legs=[]), None, _at(D, "16:00"), 0)
    no_trade = WalkOutcome(ExitResult(outcome="no_trade", runner_outcome=None, entry_index=ROW,
                                      exit_index=None, entry_price=95.0, r_total=0.0, legs=[]),
                           None, _at(D, "16:00"), 0)
    assert net_r(_plan(), not_triggered) is None
    assert net_r(_plan(), no_trade) is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: collection error, `ImportError: cannot import name 'net_r'`.

- [ ] **Step 3: Implement `net_r`**

In `swingbot/core/planning/intraday_walk.py`, add `from swingbot.core.edge import frictions` to the imports (after the `intraday_trend` import), and append at the end of the module:

```python
# --- net R ----------------------------------------------------------------------

def net_r(plan: TradePlanV2, outcome: WalkOutcome) -> float | None:
    """R net of frictions for one walk (spec § 4.5 item 3), or None with no position.

    frictions.net_r_legs over the result's exit legs: the fill and every exit slipped
    against the trade, one round-trip commission and, for a bearish plan, the borrow fee
    over ``outcome.held_days`` calendar days (charged inside net_r_legs, once). Risk is
    the planned stop distance from the actual fill. ``not_triggered`` (no fill) and
    ``no_trade`` (no legs) are not trades and book None."""
    result = outcome.result
    if result.entry_price is None or not result.legs:
        return None
    return frictions.net_r_legs(result.entry_price, plan.stop_loss, plan.direction,
                                result.legs, days=outcome.held_days)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`
Expected: all pass, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/edge/test_edge_frictions.py`
Expected: `0 failed` (frictions is read, not changed).

- [ ] **Step 5: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: passes; `net_r` is 3.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/intraday_walk.py tests/planning/test_intraday_walk.py
git commit -m "feat(v259): intraday_walk.net_r -- walk R net of slippage, commission and borrow (V259B-4)"
```
