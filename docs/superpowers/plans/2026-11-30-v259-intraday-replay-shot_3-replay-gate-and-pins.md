# v259 Plan B — Part 3: the gate in the replay, the truncation pins, the partial-bar reconciliation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.1, Section 2, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

Part 2 built the hourly cadence with the intraday gate left out. This part
finishes the replay and pins it:

- **V259B-8** builds one `IntradayContext` per hourly scan from SPY's
  15-minute bars as of that minute. **V259B-8b** hands it to the replay's one
  `QualifyContext` call, so Plan A's gate in `qualify_short_item` holds,
  stamps and gives confirmations back in the replay exactly as it does live.
  It flips Plan A's "the replay never passes `intraday=`" pin (§ 4.5 item 9)
  and adds the positive one.
- **V259B-9** proves the finished hourly replay has no lookahead. Deleting
  every 15-minute bar after a scan leaves that scan unchanged. Poisoning D's
  daily row and every later row changes no decision. The gate-off replay is
  identical twice. A table of tests pins, input by input, where the replay
  keeps the partial bar and where it drops the forming bar, the same way live
  does (§ 4.5 item 10).
- **V259B-10** (the comparison and the recorder) and **V259B-10b** (the CLI and
  the recorded day) compare the rebuilt partial bar with the live provider's
  partial daily row on a recorded day and reports the gap (§ 4.1 volume
  convention). It never gates.

**Order:** V259B-8 needs only V259B-1 (it touches `scan_replay_intraday.py`).
V259B-8b runs after V259B-7 and V259B-8 (same file `scan_replay.py`), and
V259B-9 after V259B-8b. V259B-10 needs only V259B-1, then V259B-10b (same
files). Both may run beside V259B-5..V259B-9. V259B-10b's recording step needs
a US regular session, because the provider's partial row exists only then.

**Plan A first.** Implement only after Plan A is merged. V259B-8 imports
`intraday_trend.classify` and `intraday_gate.IntradayContext`; V259B-8b edits
Plan A's `tests/scanning/test_intraday_qualify.py`.

---

### Task V259B-8: The per-scan intraday context: `intraday_context_at`

**Model:** opus — the replay's gate must read what live's gate reads: SPY's trend from the bars closed by the scan minute, the configured mode, and no hold lineage the replay cannot have.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay_intraday.py` (imports, new `_GATED_MODES`, `_gate_mode`, `_trend_lookback`, `_trend_bars`, `intraday_context_at`, module docstring)
- Create: `tests/scanning/test_replay_hourly_gate.py`

**Interfaces:**
- Consumes (Plan A): `intraday_trend.classify(bars_15m, *, now_et, session) -> IntradayTrend`, `intraday_trend.session_hours`, `intraday_trend.HISTORY_SESSIONS`, `IntradayTrend(state, since, last_bar_close, vwap, ema_fast, ema_slow, raw_state, reason)` and the state constants; `intraday_gate.IntradayContext(trend, mode, long_on, short_on, now, session_date, prior_holds={})`; `config.INTRADAY_TREND_MODE / _LONG / _SHORT` (`tests/conftest.py` pins `off`, `False`, `False`). (V259B-1): `scan_utc`, `BAR`, `_starts`, `_empty`.
- Produces (index § Contracts, final): `scan_replay_intraday.intraday_context_at(spy_15m, day, scan_time) -> IntradayContext | None`. Private: `_trend_bars(spy_15m, day, scan_time) -> DataFrame`, `_trend_lookback() -> timedelta`. Test helpers V259B-8b reuses from `tests/scanning/test_replay_hourly_gate.py`: `_trend(state)`, `_gate(monkeypatch, mode, long_on=False, short_on=False)`, `_reads(monkeypatch, state)`, `_spy_tape(days, start)`.

The rules (Global Constraints "Replay stamps carry no `first_held_at`", "Arms are separate runs"; § 4.5 item 9):
- **Mode** is read each time a scan is built. `off` and any unknown value build no context and never call the reader, as `intraday_scan.intraday_mode()` normalises live. The producer (V259B-11 `arm_config`) sets the arm through config. The module mirrors that normalisation in place of importing `intraday_scan`, which writes to the database.
- **The trend** is `classify` over SPY's 15-minute bars starting in `[D - 3 × HISTORY_SESSIONS days, scan_time)`, with `now_et = scan_time` and `session = session_hours(D)`. Those are the bars closed by the scan time (bar-start labels on the 15-minute grid). The slice only saves time: `classify` keeps its own last-ten-sessions window, and a test proves the slice reads the same trend as the whole tape.
- **No hold lineage:** `prior_holds` stays empty, so a plan released in the replay carries no `first_held_at` / `first_entry` / `released_at`.
- This task touches no replay code: V259B-8b threads the context into `_scan_inputs` and the replay's `QualifyContext`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_replay_hourly_gate.py`:

```python
"""v259 Plan B (V259B-8): the intraday gate's per-scan snapshot for the hourly replay.

One IntradayContext per hourly scan, from SPY's 15-minute bars closed by the scan
minute and the configured mode; no hold lineage. V259B-8b wires it into the replay
(tests/scanning/test_replay_hourly_gate_wiring.py)."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import scan_replay_intraday as sri

NORMAL = dt.date(2024, 12, 2)       # Monday, 16:00 close


def _ny(day, hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(hour, minute))


def _trend(state):
    return it.IntradayTrend(state=state, since=dt.datetime(2025, 1, 10, 11, 0),
                            last_bar_close=dt.datetime(2025, 1, 10, 11, 0), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _gate(monkeypatch, mode, long_on=False, short_on=False):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", long_on)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", short_on)


def _reads(monkeypatch, state):
    """classify returns `state`; every call's (bars, now_et, session) is kept."""
    calls = []

    def fake(bars, *, now_et, session):
        calls.append((bars, now_et, session))
        return _trend(state)

    monkeypatch.setattr(it, "classify", fake)
    return calls


def _spy_tape(days, start):
    """SPY 15-minute bars, store-shaped (04:00-19:45, bar-start labels), `days` business days."""
    frames = []
    for i, day in enumerate(pd.bdate_range(start, periods=days)):
        starts = pd.date_range(f"{day.date()} 04:00", f"{day.date()} 19:45", freq="15min")
        k = np.arange(len(starts))
        close = 580.0 + i + 0.5 * np.sin(k / 5.0)
        frames.append(pd.DataFrame({"Open": close - 0.1, "High": close + 0.3, "Low": close - 0.3,
                                    "Close": close, "Volume": 1e5 + 10.0 * k}, index=starts))
    return pd.concat(frames)


def _same(a, b):
    return a == b or (a is not None and b is not None and abs(a - b) < 1e-9)


def test_off_and_unknown_modes_build_no_context_and_never_read_the_trend(monkeypatch):
    calls = _reads(monkeypatch, it.UP)
    tape = _spy_tape(25, "2024-11-01")
    assert config.INTRADAY_TREND_MODE == "off"              # tests/conftest.py pin
    assert sri.intraday_context_at(tape, NORMAL, _ny(NORMAL, "10:30")) is None
    for mode in ("sideways", "", None):
        _gate(monkeypatch, mode)
        assert sri.intraday_context_at(tape, NORMAL, _ny(NORMAL, "10:30")) is None
    assert calls == []


@pytest.mark.parametrize("mode, long_on, short_on", [
    ("shadow", False, False), ("on", True, False), ("on", False, True), (" ON ", True, True)])
def test_shadow_and_on_build_the_scan_context(monkeypatch, mode, long_on, short_on):
    _gate(monkeypatch, mode, long_on, short_on)
    calls = _reads(monkeypatch, it.DOWN)
    scan = _ny(NORMAL, "11:30")
    ctx = sri.intraday_context_at(_spy_tape(25, "2024-11-01"), NORMAL, scan)
    assert ctx == ig.IntradayContext(trend=_trend(it.DOWN), mode=mode.strip().lower(),
                                     long_on=long_on, short_on=short_on,
                                     now=sri.scan_utc(scan), session_date=NORMAL)
    assert ctx.now.tzinfo is not None and ctx.prior_holds == {}   # no hold lineage in the replay
    ((_, now_et, session),) = calls
    assert now_et == scan and session == it.session_hours(NORMAL)


def test_the_reader_sees_only_bars_closed_by_the_scan_inside_the_lookback(monkeypatch):
    _gate(monkeypatch, "shadow")
    calls = _reads(monkeypatch, it.UP)
    tape, scan = _spy_tape(25, "2024-11-01"), _ny(NORMAL, "11:30")
    sri.intraday_context_at(tape, NORMAL, scan)
    bars = calls[0][0]
    low = pd.Timestamp(NORMAL) - sri._trend_lookback()
    assert bars.index.max() == pd.Timestamp(scan - sri.BAR)   # 11:15 closed at 11:30; nothing later
    assert bars.equals(tape[(tape.index >= low) & (tape.index < pd.Timestamp(scan))])
    assert sri._trend_lookback() == dt.timedelta(days=3 * it.HISTORY_SESSIONS)


def test_no_spy_bars_reach_the_reader_as_an_empty_frame(monkeypatch):
    _gate(monkeypatch, "shadow")
    calls = _reads(monkeypatch, it.UNKNOWN)
    assert sri.intraday_context_at(None, NORMAL, _ny(NORMAL, "10:30")).trend.state == it.UNKNOWN
    assert calls[0][0].empty and list(calls[0][0].columns) == list(sri.OHLCV)


def test_the_lookback_slice_reads_the_same_trend_as_the_whole_tape():
    """A cost cut only: the reader keeps its own last HISTORY_SESSIONS sessions."""
    tape, session = _spy_tape(40, "2024-10-21"), it.session_hours(NORMAL)
    for hhmm in ("10:30", "12:30", "15:30"):
        scan = _ny(NORMAL, hhmm)
        whole = it.classify(tape[tape.index < pd.Timestamp(scan)], now_et=scan, session=session)
        cut = it.classify(sri._trend_bars(tape, NORMAL, scan), now_et=scan, session=session)
        assert (cut.state, cut.since, cut.raw_state, cut.reason) == (
            whole.state, whole.since, whole.raw_state, whole.reason)
        assert all(_same(getattr(cut, f), getattr(whole, f)) for f in ("vwap", "ema_fast", "ema_slow"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_gate.py`
Expected: failures, `AttributeError: module 'swingbot.core.scanning.scan_replay_intraday' has no attribute 'intraday_context_at'` (and `_trend_bars`, `_trend_lookback`).

- [ ] **Step 3: The per-scan context builder**

In `swingbot/core/scanning/scan_replay_intraday.py`, replace the imports after `import pandas as pd` with:

```python
from swingbot import config
from swingbot.core.market import intraday_trend
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.scanning.intraday_gate import IntradayContext
```

After `OHLCV = ...` add:

```python
_GATED_MODES = ("shadow", "on")    # INTRADAY_TREND_MODE values that build a context
```

Append at the end of the module:

```python
def _gate_mode() -> str | None:
    """The configured gate mode when it builds a context; None for off or an unknown value
    (normalised as intraday_scan.intraday_mode() does live)."""
    mode = str(getattr(config, "INTRADAY_TREND_MODE", "off") or "off").strip().lower()
    return mode if mode in _GATED_MODES else None


def _trend_lookback() -> dt.timedelta:
    """A calendar span that surely holds the reader's last HISTORY_SESSIONS sessions."""
    return dt.timedelta(days=3 * intraday_trend.HISTORY_SESSIONS)


def _trend_bars(spy_15m: pd.DataFrame | None, day: dt.date,
                scan_time: dt.datetime) -> pd.DataFrame:
    """SPY bars starting in [day - lookback, scan_time): the bars closed by the scan time
    (bar-start labels on the 15-minute grid). Later bars are the future. The lookback only
    saves time; classify keeps its own session window."""
    starts = _starts(spy_15m)
    if len(starts) == 0:
        return _empty()
    low = pd.Timestamp(day) - _trend_lookback()
    return spy_15m.loc[(starts >= low) & (starts < pd.Timestamp(scan_time))]


def intraday_context_at(spy_15m: pd.DataFrame | None, day: dt.date,
                        scan_time: dt.datetime) -> IntradayContext | None:
    """The gate's snapshot for the hourly scan at the naive New York ``scan_time`` of session
    ``day``: SPY's confirmed 15-minute trend as of that minute and the configured mode.
    None under ``off`` (the reader is never called). ``prior_holds`` stays empty: replay
    stamps carry no hold lineage (spec § 4.5 item 9)."""
    mode = _gate_mode()
    if mode is None:
        return None
    trend = intraday_trend.classify(_trend_bars(spy_15m, day, scan_time), now_et=scan_time,
                                    session=intraday_trend.session_hours(day))
    return IntradayContext(trend=trend, mode=mode, long_on=bool(config.INTRADAY_TREND_LONG),
                           short_on=bool(config.INTRADAY_TREND_SHORT),
                           now=scan_utc(scan_time), session_date=day)
```

In the module docstring, replace `scan_replay imports this module; it imports nothing from scan_replay.` with:

```text
``intraday_context_at`` builds the intraday gate's snapshot for one scan: SPY's
trend from the bars closed by the scan time, the configured mode, no hold
lineage. scan_replay imports this module; it imports nothing from scan_replay.
```

- [ ] **Step 4: Run the tests to verify they pass, with the neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_gate.py`
Expected: all pass, `0 failed`.

Then run `python scripts/dev/testrun.py file tests/scanning/test_replay_intraday_bars.py` and `python scripts/dev/testrun.py file tests/scanning/test_intraday_gate.py` (Plan A's module, imported here for the first time from scanning code).
Expected: each `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay_intraday.py`
Expected: the gate passes (`_gate_mode` 2, `_trend_bars` 2, `intraday_context_at` 2). No syntax error. The module imports `intraday_gate` (pure, Plan A) and still nothing from `scan_replay`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_replay_intraday.py tests/scanning/test_replay_hourly_gate.py
git commit -m "feat(v259): per-scan intraday gate context for the hourly replay (V259B-8)"
```

### Task V259B-8b: The gate in the replay: thread the context, flip Plan A's pin, add the positive pin

**Model:** opus — the replay's gate must be live's gate: the scan's context reaches `qualify_short_item` through the replay's one `QualifyContext` call, a hold gives its confirmation back, and Plan A's AST pin turns over in the same commit.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (`_scan_inputs` fills `_Day.intraday`; `_qualify_context` passes `intraday=`; module docstring)
- Modify (created by Plan A V259-11): `tests/scanning/test_intraday_qualify.py` (the replay leaves the "no `intraday=`" pin; the outlook stays in it)
- Modify (created by Plan A V259-15): `tests/scanning/test_intraday_live_replay_parity.py` (Step 5; only when V259B-5b left its `_qualified(..., DAY)` call unmigrated)
- Create: `tests/scanning/test_replay_hourly_gate_wiring.py`

**Interfaces:**
- Consumes (V259B-8): `scan_replay_intraday.intraday_context_at(spy_15m, day, scan_time)` and the test helpers `_trend`, `_gate`, `_reads`, `_spy_tape` (`tests/scanning/test_replay_hourly_gate.py`). (Plan A): `QualifyContext.intraday` (the last field); the gate inside `qualify_short_item` (`Rejected(item, "intraday_trend", reason)`, the `entry_context[STAMP_KEY]` stamp, `_revoke_hold` on `context.confirmations`); `intraday_gate.STAMP_KEY`, `REASON_UP`; the state constants. (V259B-5/5b/6): `_Day.scan_at / intraday`, `_qualified(items, context, lane, inputs)`, `_scan_inputs`, `_open_tickers`, `decision_now`. Tests reuse V259B-6's `tests/scanning/test_replay_hourly_driver.py` (`market`, `_spec`, `NORMAL`, `ONE_DAY`) and `tests/scanning/test_short_qualify.py` (`_context`, `_items`, fixtures `offline`, `sealed`, `_no_notice_queue_write`).
- Produces (index § Contracts, final): every hourly `_Day` carries `intraday` (None under `off`); `daily` `_Day`s carry None in every mode; the replay's `qualify.QualifyContext(..., intraday=inputs.intraday)` with `intraday` the last keyword.

The rules (§ 4.5 item 9; spec Section 2; Global Constraints "Replay stamps carry no `first_held_at`", "`daily` cadence is byte-identical"):
- The gate itself is Plan A's, inside `qualify_short_item`, and serves both replay lanes (`_base_day` and `_extra_day` reach it through `_qualified`). The replay only hands it the scan's context. A hold arrives as `Rejected(stage="intraday_trend")` and `_qualified` records it with the scan stamp (V259B-5b).
- A held setup issues later only by re-confirming through the `MemoryState` confirmation the hold gave back. Its stamp carries no `first_held_at`, because the replay's `prior_holds` is empty.
- `_day_inputs` is not touched, so `daily` `_Day`s keep `intraday=None` and the V259B-5 daily golden stays byte-identical.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_replay_hourly_gate_wiring.py`:

```python
"""v259 Plan B (V259B-8b): the intraday gate inside the hourly replay.

Each hourly scan's IntradayContext reaches Plan A's gate through the replay's
one QualifyContext call; the daily cadence never gets one. A hold is recorded at
the scan time and gives its confirmation back; the replay has no hold lineage."""
import ast
import dataclasses
import datetime as dt
import inspect

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import scan_replay
from swingbot.core.scanning import scan_replay_intraday as sri
from tests.scanning.test_replay_hourly_driver import NORMAL, ONE_DAY, _spec, market  # noqa: F401
from tests.scanning.test_replay_hourly_gate import _gate, _reads, _spy_tape
from tests.scanning.test_short_qualify import (  # noqa: F401
    _context, _items, _no_notice_queue_write, offline, sealed)

SCAN = dt.datetime(2025, 1, 10, 14, 30)        # the v74 fixture's day (Friday), mid-session
NEXT = dt.datetime(2025, 1, 10, 15, 30)


def _visit(frames, spec):
    seen = []
    scan_replay._run_lane(scan_replay._Lane("base"), lambda lane, inputs: seen.append(inputs),
                          frames, ONE_DAY, spec)
    return seen


# --- the scan's inputs and the replay's one QualifyContext ------------------------------

def test_each_hourly_scan_carries_its_own_context(market, monkeypatch):
    frames, bars = market
    _gate(monkeypatch, "shadow")
    calls = _reads(monkeypatch, it.UP)
    seen = _visit(frames, _spec(bars))
    assert len(seen) == 6
    assert [i.intraday.now for i in seen] == [i.now for i in seen]
    assert [now_et for _, now_et, _ in calls] == [i.scan_at for i in seen]
    assert {(i.intraday.mode, i.intraday.session_date) for i in seen} == {("shadow", NORMAL)}


def test_off_hourly_scans_carry_no_context(market):
    frames, bars = market
    assert [i.intraday for i in _visit(frames, _spec(bars))] == [None] * 6


def test_the_daily_cadence_never_carries_a_context(market, monkeypatch):
    frames, bars = market
    _gate(monkeypatch, "on", True, True)
    calls = _reads(monkeypatch, it.DOWN)
    assert [i.intraday for i in _visit(frames, _spec(bars, cadence="daily"))] == [None]
    assert calls == []


def test_the_qualify_context_hands_over_the_scan_context(monkeypatch):
    monkeypatch.setattr(scan_replay.fetch, "_etf_symbol_of_sector", lambda: {})
    snapshot = object()                                     # handed over untouched
    hourly = scan_replay._Day("2025-01-10", sri.scan_utc(SCAN), {}, None, None, None, None, None,
                              scan_at=SCAN, intraday=snapshot)
    lane = scan_replay._Lane("base")
    assert scan_replay._qualify_context(hourly, lane, {}, {}, {}).intraday is snapshot
    daily = dataclasses.replace(hourly, scan_at=None, intraday=None)
    assert scan_replay._qualify_context(daily, lane, {}, {}, {}).intraday is None


def test_the_replay_passes_intraday_explicitly_as_the_last_keyword():
    calls = [node for node in ast.walk(ast.parse(inspect.getsource(scan_replay)))
             if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "QualifyContext"]
    assert len(calls) == 1                                  # _qualify_context serves both lanes
    last = calls[0].keywords[-1]
    assert (last.arg, ast.unparse(last.value)) == ("intraday", "inputs.intraday")


# --- Plan A's gate, reached through the replay's own _qualified --------------------------

def _ctx_at(monkeypatch, state, at=SCAN):
    _reads(monkeypatch, state)
    return sri.intraday_context_at(_spy_tape(5, "2025-01-06"), at.date(), at)


def _scan(lane, ictx, at=SCAN):
    inputs = scan_replay._Day("2025-01-10", sri.scan_utc(at), {}, None, None, None, None, None,
                              scan_at=at, intraday=ictx)
    context = dataclasses.replace(_context(confirmations=lane.confirmations),
                                  intraday=inputs.intraday)
    items = _items()[:1]
    return items, scan_replay._qualified(items, context, lane, inputs)


def test_on_with_shorts_enabled_holds_at_the_scan_time_and_gives_the_confirmation_back(
        sealed, monkeypatch):
    _gate(monkeypatch, "on", short_on=True)
    lane = scan_replay._Lane("base")
    _, kept = _scan(lane, _ctx_at(monkeypatch, it.UP))
    assert kept == []
    assert [(e.stage, e.reason, e.at) for e in lane.excluded] == [
        ("intraday_trend", ig.REASON_UP, "2025-01-10T14:30")]
    assert all(entry.get("trend") is None for entry in lane.confirmations.entries.values())


def test_shadow_keeps_the_plan_and_only_stamps_it(sealed, monkeypatch):
    _gate(monkeypatch, "shadow")
    lane = scan_replay._Lane("base")
    items, kept = _scan(lane, _ctx_at(monkeypatch, it.UP))
    assert kept == items and lane.excluded == []
    stamp = kept[0].plan_v2.entry_context[ig.STAMP_KEY]
    assert (stamp["state"], stamp["would_hold"]) == (it.UP, True)


def test_off_keeps_the_plan_unstamped(sealed):
    lane = scan_replay._Lane("base")
    items, kept = _scan(lane, sri.intraday_context_at(_spy_tape(5, "2025-01-06"), SCAN.date(), SCAN))
    assert kept == items
    assert ig.STAMP_KEY not in (kept[0].plan_v2.entry_context or {})


def test_on_with_only_longs_enabled_acts_as_shadow_for_a_short(sealed, monkeypatch):
    _gate(monkeypatch, "on", long_on=True)
    lane = scan_replay._Lane("base")
    items, kept = _scan(lane, _ctx_at(monkeypatch, it.UP))
    assert kept == items
    assert kept[0].plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True


def test_held_then_neutral_issues_on_the_next_scan_without_hold_lineage(sealed, monkeypatch):
    """§ 4.5 item 9: the replay's prior_holds is empty, so the released plan carries no
    first_held_at; it issues by re-confirming through the confirmation the hold gave back."""
    _gate(monkeypatch, "on", short_on=True)
    lane = scan_replay._Lane("base")
    assert _scan(lane, _ctx_at(monkeypatch, it.UP))[1] == []
    items, kept = _scan(lane, _ctx_at(monkeypatch, it.NEUTRAL, NEXT), at=NEXT)
    assert kept == items
    stamp = kept[0].plan_v2.entry_context[ig.STAMP_KEY]
    assert stamp["would_hold"] is False
    assert not {"first_held_at", "first_entry", "first_stop", "released_at"} & set(stamp)
    assert [e.at for e in lane.excluded] == ["2025-01-10T14:30"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_gate_wiring.py`
Expected: the inputs tests fail. Hourly `_Day`s carry `intraday=None` under `shadow`, `_qualify_context(...).intraday` is None, and the AST test finds `now` as the last keyword. The `_qualified` tests already pass, because they hand Plan A's gate an explicit context. They stay as the replay-side pins of hold, shadow, off and release.

- [ ] **Step 3: Thread the context through the scan and the gate**

In `swingbot/core/scanning/scan_replay.py`, replace the `return _Day(...)` statement of `_scan_inputs` with:

```python
    return _Day(day, now, asof, spy, scan_run.get_regime(spy), _regimes(spy),
                spec.snapshot_fn(day), opex.current_tier(now), scan_at=scan_time,
                intraday=scan_replay_intraday.intraday_context_at(
                    spec.intraday_bars[spy_ticker], dt.date.fromisoformat(day), scan_time))
```

Replace `_qualify_context` with:

```python
def _qualify_context(inputs: _Day, lane: _Lane, frames, sector_of, sector_frames,
                     breadth=None) -> qualify.QualifyContext:
    return qualify.QualifyContext(
        frames=frames, spy=inputs.spy, sector_of=sector_of,
        etf_symbol_of=fetch._etf_symbol_of_sector(), sector_frames=sector_frames,
        regime=inputs.regime, regimes=inputs.regimes, breadth=breadth,
        confirmations=lane.confirmations,
        required_confirmations=config.SIGNAL_CONFIRMATION_SCANS,
        open_tickers=_open_tickers(lane, inputs), issued_at=inputs.now.isoformat(), now=inputs.now,
        intraday=inputs.intraday)
```

Extend the module docstring's hourly paragraph with:

```text
Each hourly scan carries the intraday gate's snapshot
(``scan_replay_intraday.intraday_context_at``), and the replay's one
QualifyContext passes it explicitly, so Plan A's gate in qualify_short_item
holds, stamps and gives confirmations back as it does live. It is None under
``off`` and under ``daily``. The replay has no hold lineage: a held setup issues
later only by re-confirming.
```

- [ ] **Step 4: Flip Plan A's pin**

In `tests/scanning/test_intraday_qualify.py`, replace the whole test that starts

```python
@pytest.mark.parametrize("module", [scan_replay, outlook_run])
def test_replay_and_outlook_contexts_carry_no_intraday(module):
```

(through its last `assert`) with:

```python
def test_outlook_contexts_carry_no_intraday():
    """Plan B (V259B-8b) threads intraday= into scan_replay (tests/scanning/
    test_replay_hourly_gate_wiring.py pins it); the outlook never gets it."""
    calls = [node for node in ast.walk(ast.parse(inspect.getsource(outlook_run)))
             if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "QualifyContext"]
    assert calls
    for call in calls:
        assert "intraday" not in {k.arg for k in call.keywords}
```

Then run `git grep -n "scan_replay" tests/scanning/test_intraday_qualify.py`. If the import line is the only hit, remove `scan_replay` from `from swingbot.core.scanning import analyze, outlook_run, qualify, scan_replay`.

- [ ] **Step 5: Keep Plan A's live/replay parity test on the new `_qualified` signature**

Run `git grep -n "_qualified(items, context, lane, DAY)" tests/scanning/test_intraday_live_replay_parity.py`. V259B-5b migrates this call itself, so normally nothing matches; this step is a guard. If it does match (5b's migration was lost), replace that line in `_replay` with:

```python
    inputs = scan_replay._Day(DAY, scan_replay.decision_now(DAY), {}, None, None, None, None, None)
    kept = scan_replay._qualified(items, context, lane, inputs)
```

A daily `_Day` (no `scan_at`) gives exclusions `at=None`, the same records the test checked before. If nothing matches, leave the file alone.

- [ ] **Step 6: Run the tests to verify they pass, with the neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_gate_wiring.py`
Expected: all pass, `0 failed`.

Then run each of these and expect `0 failed`:
- `python scripts/dev/testrun.py file tests/scanning/test_intraday_qualify.py`
- `python scripts/dev/testrun.py file tests/scanning/test_intraday_live_replay_parity.py`
- `python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py` (no `regime_day` in the replay context)
- `python scripts/dev/testrun.py file tests/scanning/test_shock_short_lane.py` (no `shock_state`; `intraday` is still the last field)
- `python scripts/dev/testrun.py file tests/scanning/test_gate_rejection_hooks.py` (it AST-walks `scan_replay`)
- `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py` (the daily golden is unchanged)
- `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_driver.py`
- `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_alerts.py`
- `python scripts/dev/testrun.py file tests/backtesting/test_measure_short_universe.py`

- [ ] **Step 7: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay.py`
Expected: the gate passes (`_scan_inputs` and `_qualify_context` stay 1); no syntax error.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py tests/scanning/test_replay_hourly_gate_wiring.py \
  tests/scanning/test_intraday_qualify.py
git add tests/scanning/test_intraday_live_replay_parity.py   # only when Step 5 changed it
git commit -m "feat(v259): intraday gate in the hourly replay; flip Plan A's replay pin (V259B-8b)"
```

### Task V259B-9: Truncation test, determinism, per-lane as-of pins

**Model:** opus — this is the proof the shot's replay has no lookahead; a truncation test that never exercises a real scan, or a per-input pin that checks the wrong frame, would pass while the evidence is contaminated.

**Files:**
- Create: `tests/scanning/test_replay_hourly_truncation.py`

**Interfaces:**
- Consumes (V259B-1): `scan_replay_intraday.partial_bar`, `scan_utc`, `OHLCV`. (V259B-5..V259B-8b): the finished hourly replay: `ReplaySpec(cadence="hourly", intraday_bars=)`, `replay_short_universe(frames, window, params, *, mode, spec)` (both lanes), `_scan_inputs(frames, day, scan_time, spy_ticker, spec)`, `_base_day`, `_extra_reference`, `_extra_day`, `_day_inputs`, `ReplayAlert.issued_at`, `ReplayExclusion.at`, `_Day.intraday`. Existing: `strategy_pass.completed_frame`, `short_reference.align_completed`, `short_candidates.build_reference_rels`, `scan_run.get_regime` / `_short_reference`, `analyze._scan_one` / `scan_extra_candidate` / `ExtraScanContext`, `edge.factors.relative_return` / `breadth_pct_above_50ema`. Test fixtures from `tests/backtesting/test_measure_short_universe.py` (`_frames`, `WINDOW`, `HORIZONS`, `BASE_TICKERS`, fixtures `sealed`, `gates`, `pit_universe`, autouse `_legacy_source`) and V259B-8's `_gate` (`tests/scanning/test_replay_hourly_gate.py`).
- Produces: none (test-only task; no production code changes). A failing assertion here is a lookahead bug in V259B-1..V259B-8b, fixed there, never by loosening this test.

What the test runs (spec § 4.1 "Truncation test", "Determinism"; § 4.5 items 10 and 13; Global Constraints "NO-LOOKAHEAD", "Per-lane fidelity"):
- **The real pipeline.** The v74 short-universe fixture runs through `replay_short_universe(..., mode="isolated")`. It is the same fixture as the daily truncation test `test_decisions_do_not_change_when_the_future_is_removed`: AAA is the isolated laggard, BASE is the base lane, and the decision day is 2019-01-11, a normal Friday session. The 15-minute tapes are rebuilt from its daily rows for the last 12 sessions. They are store-shaped (pre-market and after-hours bars present, bar-start labels), and each day's High and Low are touched mid-session. SPY runs a V on D (down 1% into 12:30, back above the open by the close), so the gate's reader sees real 15-minute structure, and 12 sessions cover its 10-session history. `analyze._scan_one` and `analyze.scan_extra_candidate` are wrapped, not replaced. Each analysed frame leaves a record: the scan clock, the ticker, the frame's length, its last bar, a digest of every close it holds, and the scenarios found. BASE is analysed at every one of the six scans, so the records are never empty.
- **Truncation**, gate `off` and `on` (both directions enabled), cut at 10:30, 12:30 and 15:30. Every symbol loses its 15-minute bars starting at or after the scan time. The records, issued decisions (`issued_at`, entry, stop, target) and exclusions (`at`) up to that scan must be identical. The cut run must hold no scan after it.
- **The completed row is the future.** Every symbol's daily rows dated D and later are poisoned (prices × 1.7, volume × 3). Records, decisions and exclusions over the whole day must not move. Only outcomes may.
- **Determinism:** the gate-off hourly replay run twice gives equal `ScanReplay`s and records.
- **The per-input table** (§ 4.5 item 10) pins, at the 11:30 scan, which inputs get the partial bar and which drop the forming bar, as live does. It is written out in the test module's docstring, and each row has its own test.

- [ ] **Step 1: Write the tests**

Create `tests/scanning/test_replay_hourly_truncation.py`:

```python
"""v259 Plan B (V259B-9): the finished hourly replay has no lookahead.

Real pipeline over the v74 short-universe fixture (2019-01-11; AAA the isolated
laggard, BASE the base lane) with store-shaped 15-minute tapes rebuilt from its
daily rows. Gate off and on: deleting every 15-minute bar after a scan leaves
that scan unchanged; poisoning D's completed row and later rows changes no
decision; the replay is identical twice. Then, per input, as live does it
(spec § 4.5 item 10):

| input                                         | live                                 | hourly replay              |
|-----------------------------------------------|--------------------------------------|----------------------------|
| _scan_one frame, spy_df, rs_cache, breadth    | provider frames, partial row kept    | as-of frame, partial bar   |
| _scan_one live stamps (dry-up, band, gap...)  | completed_frame(df, scan clock)      | now = scan clock: dropped  |
| base regime, regime series, opex tier         | get_regime(spy_df), partial kept     | partial SPY                |
| extra-lane reference regime                   | _completed(spy, now)                 | same call: completed       |
| extra-lane reference rels, alignment          | align_completed(..., now)            | same call: completed       |
| ShortReference.frames/.spy, ExtraScanContext  | partial kept, now = scan clock       | same                       |
"""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.edge import factors as rs_factors
from swingbot.core.scanning import analyze, scan_replay, scan_run
from swingbot.core.scanning import scan_replay_intraday as sri
from swingbot.core.scanning.short_candidates import build_reference_rels
from swingbot.core.scanning.short_reference import align_completed
from swingbot.core.scanning.strategy_pass import completed_frame
from swingbot.scan_params import ScanParams
from tests.backtesting.test_measure_short_universe import (  # noqa: F401
    BASE_TICKERS, HORIZONS, WINDOW, _frames, _legacy_source, gates, pit_universe, sealed)
from tests.scanning.test_replay_hourly_gate import _gate

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")

DAY = WINDOW[0]
D = pd.Timestamp(DAY)
OHLCV = list(sri.OHLCV)
SESSIONS = 12
SCAN = dt.datetime(2019, 1, 11, 11, 30)


def _ny(hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(D.date(), dt.time(hour, minute))


def _flat(index, price):
    return pd.DataFrame({"Open": price, "High": price, "Low": price, "Close": price,
                         "Volume": 1e3}, index=index)


def _session(day, row, closes):
    """26 session bars walking to `closes`; the day's High and Low are touched mid-session."""
    opens = np.concatenate([[row["Open"]], closes[:-1]])
    high = np.maximum(opens, closes) * 1.0005
    low = np.minimum(opens, closes) * 0.9995
    high[8], low[17] = max(high[8], row["High"]), min(low[17], row["Low"])
    return pd.DataFrame({"Open": opens, "High": high, "Low": low, "Close": closes,
                         "Volume": float(row["Volume"]) / 26},
                        index=pd.date_range(f"{day} 09:30", periods=26, freq="15min"))


def _spy_v(row):
    """SPY on D: down 1% into 12:30, then back above the open by the close."""
    low = row["Open"] * 0.99
    return np.concatenate([np.linspace(row["Open"], low, 13)[1:],
                           np.linspace(low, row["Open"] * 1.004, 15)[1:]])


def _day_tape(symbol, day, row, prev_close):
    closes = (_spy_v(row) if (symbol, day) == ("SPY", DAY)
              else row["Open"] + (row["Close"] - row["Open"]) * np.arange(1, 27) / 26)
    return pd.concat([_flat(pd.date_range(f"{day} 08:30", periods=4, freq="15min"), prev_close),
                      _session(day, row, closes),
                      _flat(pd.date_range(f"{day} 16:00", periods=4, freq="15min"), row["Close"])])


def _tapes(frames):
    tapes = {}
    for symbol, frame in frames.items():
        rows = frame.loc[:DAY].tail(SESSIONS + 1)
        tapes[symbol] = pd.concat([
            _day_tape(symbol, rows.index[i].date().isoformat(), rows.iloc[i], float(rows["Close"].iloc[i - 1]))
            for i in range(1, len(rows))])
    return tapes


def _before_d(frame):
    return frame.loc[frame.index < D]


def _poisoned(frame):
    out = frame.copy()
    out[OHLCV] = out[OHLCV].astype(float)
    later = out.index >= D
    out.loc[later, ["Open", "High", "Low", "Close"]] *= 1.7
    out.loc[later, "Volume"] *= 3.0
    return out


def _spec(bars):
    return scan_replay.ReplaySpec(base_tickers=BASE_TICKERS, horizons=HORIZONS,
                                  cadence="hourly", intraday_bars=bars)


def _record(now, ticker, df, items):
    """Clock, ticker, frame length, last bar, a digest of every close, scenarios found."""
    empty = df is None or df.empty
    last = () if empty else tuple(round(float(v), 9) for v in df.iloc[-1][OHLCV])
    closes = 0.0 if empty else round(float(np.nansum(df["Close"].astype(float))), 6)
    found = tuple(sorted((str(i.result.horizon_key), str(i.result.trend)) for i in items))
    return (now.isoformat(), ticker, 0 if df is None else len(df), last, closes, found)


@pytest.fixture
def hourly(sealed, monkeypatch):
    monkeypatch.setattr(config, "MARKET_REGIME_TICKER", "SPY")
    frames = _frames()
    return frames, _tapes(frames)


@pytest.fixture
def seen(monkeypatch):
    """The real analysis, wrapped: one record per analysed frame at its scan clock."""
    log = []
    real_one, real_extra = analyze._scan_one, analyze.scan_extra_candidate

    def scan_one(ticker, df, *args, **kwargs):
        out = real_one(ticker, df, *args, **kwargs)
        log.append(_record(kwargs.get("now"), ticker, df, out["items"]))
        return out

    def scan_extra(candidate, frame, context, horizons):
        items = real_extra(candidate, frame, context, horizons)
        log.append(_record(context.now, candidate.ticker, frame, items))
        return items

    monkeypatch.setattr(analyze, "_scan_one", scan_one)
    monkeypatch.setattr(analyze, "scan_extra_candidate", scan_extra)
    return log


def _run(frames, bars, seen):
    seen.clear()
    out = scan_replay.replay_short_universe(frames, WINDOW, ScanParams.from_config(),
                                            mode="isolated", spec=_spec(bars))
    return out, list(seen)


def _decided(out, until="9999"):
    return [(r.lane, r.ticker, r.horizon_key, r.issued_at, r.entry, r.stop, r.target)
            for r in out.base_alerts + out.added if r.issued_at <= until]


def _excluded(out, until="9999"):
    return [(e.lane, e.ticker, e.stage, e.reason, e.at) for e in out.excluded if e.at <= until]


# --- truncation, the completed row, determinism (real pipeline) ----------------------

@pytest.mark.slow
@pytest.mark.parametrize("mode", ["off", "on"])
@pytest.mark.parametrize("hhmm", ["10:30", "12:30", "15:30"])
def test_deleting_every_bar_after_a_scan_changes_nothing_up_to_it(hourly, seen, monkeypatch,
                                                                  mode, hhmm):
    _gate(monkeypatch, mode, True, True)
    frames, bars = hourly
    full, full_seen = _run(frames, bars, seen)
    assert len({record[0] for record in full_seen}) == 6        # BASE analysed at every scan
    scan = _ny(hhmm)
    clock, stamp = sri.scan_utc(scan).isoformat(), scan.strftime("%Y-%m-%dT%H:%M")
    cut_bars = {symbol: tape.loc[tape.index < pd.Timestamp(scan)] for symbol, tape in bars.items()}
    cut, cut_seen = _run(frames, cut_bars, seen)
    assert cut_seen == [record for record in full_seen if record[0] <= clock]   # nothing later
    assert _decided(cut, stamp) == _decided(full, stamp)
    assert _excluded(cut, stamp) == _excluded(full, stamp)


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["off", "on"])
def test_d_completed_row_and_later_rows_are_never_read_before_they_exist(hourly, seen,
                                                                         monkeypatch, mode):
    _gate(monkeypatch, mode, True, True)
    frames, bars = hourly
    full, full_seen = _run(frames, bars, seen)
    bad, bad_seen = _run({symbol: _poisoned(frame) for symbol, frame in frames.items()}, bars, seen)
    assert bad_seen == full_seen
    assert _decided(bad) == _decided(full)
    assert _excluded(bad) == _excluded(full)


@pytest.mark.slow
def test_the_gate_off_hourly_replay_is_identical_twice(hourly, seen):
    frames, bars = hourly
    first, first_seen = _run(frames, bars, seen)
    again, again_seen = _run(frames, bars, seen)
    assert again == first and again_seen == first_seen and first_seen


# --- per input, as live does it (§ 4.5 item 10) ----------------------------------------

@pytest.fixture
def scan(hourly):
    frames, bars = hourly
    spec = _spec(bars)
    return frames, bars, spec, scan_replay._scan_inputs(frames, DAY, SCAN, "SPY", spec)


def test_every_hourly_asof_frame_is_rows_before_d_plus_the_partial_bar(scan):
    frames, bars, _, inputs = scan
    assert inputs.now == sri.scan_utc(SCAN) and inputs.spy is inputs.asof["SPY"]
    for symbol, frame in frames.items():
        asof = inputs.asof[symbol]
        partial = sri.partial_bar(bars[symbol], D.date(), SCAN)
        assert asof.index[-1] == D and len(asof) == len(_before_d(frame)) + 1
        assert asof.iloc[-1][OHLCV].tolist() == pytest.approx(partial[OHLCV].tolist())
        pd.testing.assert_frame_equal(asof.iloc[:-1], _before_d(frame), check_dtype=False)


def test_the_base_lane_analyses_partial_frames_on_the_scan_clock(scan, monkeypatch):
    frames, _, spec, inputs = scan
    calls = []
    monkeypatch.setattr(analyze, "_scan_one",
                        lambda ticker, df, *a, **k: calls.append((ticker, df, k)) or {"items": []})
    scan_replay._base_day(scan_replay._Lane("base"), inputs, frames, ScanParams.from_config(), spec)
    ((ticker, df, kwargs),) = calls
    base = inputs.asof["BASE"]
    assert ticker == "BASE" and df.index[-1] == D
    assert df.iloc[-1][OHLCV].tolist() == pytest.approx(base.iloc[-1][OHLCV].tolist())
    assert kwargs["now"] == inputs.now                          # live passes now=ctx.scan_now
    assert kwargs["spy_df"] is inputs.spy
    assert kwargs["rs_cache"]["rels"]["BASE"] == rs_factors.relative_return(base, inputs.spy)
    assert kwargs["breadth"] == rs_factors.breadth_pct_above_50ema({"BASE": base})
    # _apply_pullback_dryup, _band_live and the _stamp_*_live helpers read this, as live does:
    assert completed_frame(df, kwargs["now"]).index[-1] < D


def test_the_base_regime_reads_the_partial_bar_and_the_reference_regime_the_completed_one(
        scan, monkeypatch):
    frames, _, spec, inputs = scan
    reads = []
    monkeypatch.setattr(scan_run, "get_regime",
                        lambda spy=None: reads.append(spy.index[-1]) or "regime")
    scan_replay._scan_inputs(frames, DAY, SCAN, "SPY", spec)
    scan_replay._extra_reference(inputs, spec, scan_replay._Lane(scan_replay.LANE_EXTRA))
    assert reads == [D, _before_d(frames["SPY"]).index[-1]]


def test_the_extra_lane_reference_drops_the_forming_bar_where_live_does(scan):
    _, _, spec, inputs = scan
    reference = scan_replay._extra_reference(inputs, spec, scan_replay._Lane(scan_replay.LANE_EXTRA))
    assert reference.now == inputs.now and reference.spy is inputs.spy     # partial kept, as live
    assert reference.frames and all(f.index[-1] == D for f in reference.frames.values())
    panel = {"BASE": inputs.asof["BASE"], **reference.frames}
    completed = {symbol: _before_d(frame) for symbol, frame in panel.items()}
    assert reference.reference_rels == tuple(
        build_reference_rels(completed, _before_d(inputs.spy), inputs.now))
    stock, spy, _ = align_completed(inputs.asof["AAA"], inputs.spy, None, inputs.now)
    assert stock.index[-1] < D and spy.index[-1] < D


def test_the_extra_lane_analysis_runs_on_the_scan_clock(scan, monkeypatch):
    frames, _, spec, inputs = scan
    built, real = [], analyze.ExtraScanContext
    monkeypatch.setattr(analyze, "ExtraScanContext", lambda **kw: built.append(kw) or real(**kw))
    scan_replay._extra_day(scan_replay._Lane(scan_replay.LANE_EXTRA), inputs, frames,
                           ScanParams.from_config(), spec, frozenset({"isolated"}))
    (kw,) = built
    assert kw["now"] == inputs.now and kw["regime"] is inputs.regime
    assert kw["spy_df"].index[-1] == D


def test_the_daily_cadence_keeps_d_completed_row(hourly):
    frames, _ = hourly
    daily = scan_replay._day_inputs(frames, DAY, "SPY", scan_replay.ReplaySpec(
        base_tickers=BASE_TICKERS, horizons=HORIZONS))
    assert daily.scan_at is None and daily.intraday is None
    assert daily.asof["AAA"].iloc[-1].equals(frames["AAA"].loc[D])
    assert completed_frame(daily.asof["AAA"], daily.now).index[-1] == D   # 22:00 UTC: none forming
```

- [ ] **Step 2: Run the tests**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_truncation.py`
Expected: all pass, `0 failed` (the slow tests are included in a `file` run). This task writes no production code, so the tests pass on V259B-8b's tree. A failure is a lookahead or a per-lane mismatch. Find the input that moved (the first differing record names the scan clock and the ticker) and fix it in the task that built that input, V259B-1..V259B-8b. Never relax the assertion. Report such a fix as its own commit in this task's commit range.

- [ ] **Step 3: Check the test is not vacuous**

Temporarily break the boundary in `swingbot/core/scanning/scan_replay_intraday.py::_with_partial`, replacing `before = frame.loc[frame.index < pd.Timestamp(day)]` with `before = frame.loc[frame.index <= pd.Timestamp(day)]` (D's completed row now leaks in). Run `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_truncation.py`.
Expected: failures in `test_d_completed_row_and_later_rows_are_never_read_before_they_exist` and `test_every_hourly_asof_frame_is_rows_before_d_plus_the_partial_bar`. Restore the line (`git diff swingbot/` shows nothing) and re-run the file: `0 failed`.

- [ ] **Step 4: Commit**

```bash
git add tests/scanning/test_replay_hourly_truncation.py
git commit -m "test(v259): hourly replay truncation, completed-row poison, determinism and per-lane pins (V259B-9)"
```

### Task V259B-10: Partial-bar reconciliation: the comparison and the recorder

**Model:** sonnet — a self-contained report module over V259B-1's `partial_bar`, with an injected download and hand-computed expectations.

**Files:**
- Create: `scripts/reports/partial_bar_reconcile.py` (V259B-10b adds the CLI)
- Create: `tests/scanning/test_partial_bar_reconcile.py`

**Interfaces:**
- Consumes (V259B-1): `scan_replay_intraday.partial_bar(bars_15m, day, scan_time)`, `session_bars`, `OHLCV`. (Plan A V259-1): `intraday_trend.session_hours(day) -> SessionHours | None` (naive New York `open` / `close`; 13:00 on a half day; None on holidays and weekends). Existing: `swingbot.core.marketdata.yf_safe.download(*args, **kwargs)` (the locked yfinance download), `swingbot.core.market.session.now_et(now) -> aware ET datetime`.
- Produces (V259B-10b consumes): `BARS_FILE = "bars_15m.csv"`, `ROW_FILE = "provider_partial_row.json"`, `SOURCE = "yfinance"`, `floor_to_bar(moment) -> datetime`, `reconcile(bars_15m, provider_row, day, recorded_at) -> dict`, `record(ticker, out_dir, *, now=None, download=None) -> Path`, `load_fixture(directory) -> (DataFrame, dict)`. `reconcile` returns `{"day", "recorded_at", "scan_time", "uncovered_minutes", "bars_used", "provider": {OHLCV}, "rebuilt": {OHLCV} | None, "gap": {field: {"abs", "pct"}} | None, "volume_ratio"}`, with `gap.abs = provider - rebuilt` and `pct` relative to the provider (None when the provider field is 0). The fixture JSON is `{"ticker", "day", "recorded_at" ("YYYY-MM-DDTHH:MM" New York), "source", "row": {OHLCV}}`. Test helpers V259B-10b reuses: `NORMAL`, `_bars`.

What it measures (spec § 4.1 volume convention; Global Constraints "NO-LOOKAHEAD"):
- Live, the scan reads the provider's partial daily row. The hourly replay instead rebuilds the bar from the session's 15-minute bars closed by the scan time, trimmed to `session_hours`, with session-only volume. `reconcile` rebuilds the bar at the recording minute floored to the 15-minute grid, so the provider row also covers up to 14 minutes the rebuilt bar cannot see (`uncovered_minutes`). It reports the gap per field and **never gates**.
- `record` refuses with `refused:market-closed` outside `[session open, session close)` of a real session (`session_hours`, so holidays, weekends and the afternoon of a half day are refused). It refuses with `refused:no-partial-row` when the provider has no daily row for today. It writes nothing on a refusal. The 15-minute download includes pre-market and after-hours bars (`prepost=True`), so a recorded fixture exercises the session trim.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_partial_bar_reconcile.py`:

```python
"""v259 Plan B (V259B-10): the rebuilt partial daily bar against the provider's partial row."""
import datetime as dt

import pandas as pd
import pytest

from scripts.reports import partial_bar_reconcile as pbr
from swingbot.core.scanning import scan_replay_intraday as sri

NORMAL = dt.date(2024, 12, 2)                      # Monday, EST (New York = UTC - 5)
IN_SESSION = dt.datetime(2024, 12, 2, 16, 20, tzinfo=dt.timezone.utc)      # 11:20 New York
HAND = [("09:00", 99.0, 999.0, 1.0, 99.5, 5e5),            # pre-market: never counted
        ("09:30", 100.0, 101.0, 99.5, 100.5, 1000.0),
        ("09:45", 100.5, 102.0, 100.0, 101.5, 2000.0),
        ("10:00", 101.5, 101.8, 99.0, 100.0, 3000.0),
        ("10:15", 100.0, 110.0, 90.0, 105.0, 9e9)]         # forming at 10:20: not closed by 10:15
PROVIDER = {"Open": 100.2, "High": 102.5, "Low": 98.8, "Close": 100.1, "Volume": 6600.0}


def _bars(rows):
    index = pd.DatetimeIndex([dt.datetime.combine(NORMAL, dt.time(*map(int, r[0].split(":"))))
                              for r in rows])
    return pd.DataFrame([r[1:] for r in rows], columns=list(sri.OHLCV), index=index)


def _yf_frames():
    starts = pd.date_range("2024-11-29 04:00", "2024-12-02 19:45", freq="15min", tz="America/New_York")
    bars = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5, "Volume": 10.0},
                        index=starts)
    days = pd.DatetimeIndex(["2024-11-29", "2024-12-02"], tz="America/New_York")
    daily = pd.DataFrame({"Open": [1.0, 3.0], "High": [2.0, 4.0], "Low": [0.5, 2.5],
                          "Close": [1.5, 3.5], "Volume": [7.0, 8.0]}, index=days)
    return bars, daily


def _fake_download(bars, daily):
    calls = []

    def download(ticker, **kwargs):
        calls.append((ticker, kwargs["interval"], kwargs.get("prepost", False)))
        return bars if kwargs["interval"] == "15m" else daily

    return download, calls


def test_the_gap_by_hand():
    out = pbr.reconcile(_bars(HAND), PROVIDER, NORMAL, dt.datetime(2024, 12, 2, 10, 20))
    assert (out["day"], out["recorded_at"], out["scan_time"]) == (
        "2024-12-02", "2024-12-02T10:20", "2024-12-02T10:15")
    assert (out["uncovered_minutes"], out["bars_used"]) == (5, 3)
    assert out["rebuilt"] == {"Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 100.0,
                              "Volume": 6000.0}
    assert out["provider"] == PROVIDER
    assert out["gap"]["High"] == {"abs": pytest.approx(0.5), "pct": pytest.approx(0.5 / 102.5 * 100)}
    assert out["gap"]["Low"]["abs"] == pytest.approx(-0.2)
    assert out["gap"]["Volume"]["abs"] == pytest.approx(600.0)
    assert out["volume_ratio"] == pytest.approx(6000.0 / 6600.0)


def test_a_recording_on_the_grid_leaves_nothing_uncovered():
    out = pbr.reconcile(_bars(HAND), PROVIDER, NORMAL, dt.datetime(2024, 12, 2, 10, 15))
    assert (out["scan_time"], out["uncovered_minutes"], out["bars_used"]) == ("2024-12-02T10:15", 0, 3)
    assert pbr.floor_to_bar(dt.datetime(2024, 12, 2, 10, 29)) == dt.datetime(2024, 12, 2, 10, 15)


def test_before_the_first_session_bar_closes_there_is_nothing_to_compare():
    out = pbr.reconcile(_bars(HAND), PROVIDER, NORMAL, dt.datetime(2024, 12, 2, 9, 40))
    assert (out["rebuilt"], out["gap"], out["volume_ratio"], out["bars_used"]) == (None, None, None, 0)
    assert out["provider"] == PROVIDER


def test_a_zero_provider_field_reports_no_percentage():
    out = pbr.reconcile(_bars(HAND), dict(PROVIDER, Volume=0.0), NORMAL,
                        dt.datetime(2024, 12, 2, 10, 20))
    assert out["gap"]["Volume"]["pct"] is None and out["volume_ratio"] is None


def test_a_yfinance_frame_is_flattened_to_naive_new_york():
    index = pd.DatetimeIndex(["2024-12-02 14:30", "2024-12-02 14:45"], tz="UTC")
    columns = pd.MultiIndex.from_product([list(sri.OHLCV), ["SPY"]])
    raw = pd.DataFrame([[1, 2, 0.5, 1.5, 10], [1.5, 2.5, 1, 2, 20]], index=index, columns=columns)
    flat = pbr._flat(raw)
    assert list(flat.columns) == list(sri.OHLCV) and flat.index.tz is None
    assert list(flat.index) == [pd.Timestamp("2024-12-02 09:30"), pd.Timestamp("2024-12-02 09:45")]
    assert pbr._flat(None).empty and list(pbr._flat(None).columns) == list(sri.OHLCV)


def test_record_writes_today_bars_and_the_partial_row(tmp_path):
    download, calls = _fake_download(*_yf_frames())
    assert pbr.record("SPY", tmp_path, now=IN_SESSION, download=download) == tmp_path
    bars, meta = pbr.load_fixture(tmp_path)
    assert {stamp.date() for stamp in bars.index} == {NORMAL}
    assert (bars.index.min(), bars.index.max()) == (pd.Timestamp("2024-12-02 04:00"),
                                                    pd.Timestamp("2024-12-02 19:45"))
    assert meta == {"ticker": "SPY", "day": "2024-12-02", "recorded_at": "2024-12-02T11:20",
                    "source": "yfinance",
                    "row": {"Open": 3.0, "High": 4.0, "Low": 2.5, "Close": 3.5, "Volume": 8.0}}
    assert sorted(calls) == [("SPY", "15m", True), ("SPY", "1d", False)]


@pytest.mark.parametrize("now", [
    dt.datetime(2024, 12, 2, 14, 0, tzinfo=dt.timezone.utc),     # 09:00 New York: pre-market
    dt.datetime(2024, 12, 2, 21, 5, tzinfo=dt.timezone.utc),     # 16:05: after the close
    dt.datetime(2024, 11, 29, 18, 30, tzinfo=dt.timezone.utc),   # 13:30 on a half day
    dt.datetime(2024, 11, 28, 16, 0, tzinfo=dt.timezone.utc),    # Thanksgiving
    dt.datetime(2024, 11, 30, 16, 0, tzinfo=dt.timezone.utc)])   # Saturday
def test_record_refuses_outside_the_regular_session(tmp_path, now):
    download, calls = _fake_download(*_yf_frames())
    with pytest.raises(SystemExit, match="refused:market-closed"):
        pbr.record("SPY", tmp_path, now=now, download=download)
    assert calls == [] and list(tmp_path.iterdir()) == []


def test_record_refuses_without_today_daily_row(tmp_path):
    bars, daily = _yf_frames()
    download, _ = _fake_download(bars, daily.iloc[:1])
    with pytest.raises(SystemExit, match="refused:no-partial-row"):
        pbr.record("SPY", tmp_path, now=IN_SESSION, download=download)
    assert list(tmp_path.iterdir()) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_partial_bar_reconcile.py`
Expected: collection error, `ModuleNotFoundError: No module named 'scripts.reports.partial_bar_reconcile'`.

- [ ] **Step 3: Write the module**

Create `scripts/reports/partial_bar_reconcile.py`:

```python
"""v259 Plan B (V259B-10): the rebuilt partial daily bar against the provider's partial row.

The hourly replay rebuilds today's daily bar from 15-minute bars
(scan_replay_intraday.partial_bar): session bars closed by the scan time, trimmed to
session_hours, session-only volume. Live, the scan reads the provider's partial
daily row instead. This report puts the two side by side on a recorded day and
prints the gap per field (provider minus rebuilt). It never gates; the
pre-registration records the gap (spec § 4.1, volume convention).

`record` runs only inside a regular session. The rebuilt bar uses the bars closed by
the recording minute floored to the 15-minute grid, so the provider row also covers
up to 14 minutes the rebuilt bar cannot see ("uncovered_minutes").
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections.abc import Mapping
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swingbot.core.market.intraday_trend import session_hours  # noqa: E402
from swingbot.core.market.session import now_et  # noqa: E402
from swingbot.core.marketdata import yf_safe  # noqa: E402
from swingbot.core.scanning.scan_replay_intraday import OHLCV, partial_bar, session_bars  # noqa: E402

BARS_FILE = "bars_15m.csv"
ROW_FILE = "provider_partial_row.json"
SOURCE = "yfinance"
_NY = "America/New_York"


def floor_to_bar(moment: dt.datetime) -> dt.datetime:
    """A naive New York minute floored to the 15-minute bar grid."""
    return pd.Timestamp(moment).floor("15min").to_pydatetime()


def _stamp(moment: dt.datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M")


def _gap(provider: float, rebuilt: float) -> dict:
    diff = provider - rebuilt
    return {"abs": diff, "pct": None if provider == 0 else diff / provider * 100.0}


def _compare(provider: dict, rebuilt: pd.Series | None) -> dict:
    if rebuilt is None:
        return {"rebuilt": None, "gap": None, "volume_ratio": None}
    values = {field: float(rebuilt[field]) for field in OHLCV}
    ratio = None if provider["Volume"] == 0 else values["Volume"] / provider["Volume"]
    return {"rebuilt": values, "gap": {f: _gap(provider[f], values[f]) for f in OHLCV},
            "volume_ratio": ratio}


def reconcile(bars_15m: pd.DataFrame, provider_row: Mapping[str, float], day: dt.date,
              recorded_at: dt.datetime) -> dict:
    """The provider's partial row at ``recorded_at`` (naive New York) against the bar
    rebuilt from the session's 15-minute bars closed by the floored minute."""
    scan_time = floor_to_bar(recorded_at)
    provider = {field: float(provider_row[field]) for field in OHLCV}
    return {"day": day.isoformat(), "recorded_at": _stamp(recorded_at), "scan_time": _stamp(scan_time),
            "uncovered_minutes": int((recorded_at - scan_time).total_seconds() // 60),
            "bars_used": len(session_bars(bars_15m, day, scan_time)), "provider": provider,
            **_compare(provider, partial_bar(bars_15m, day, scan_time))}


def _flat(frame: pd.DataFrame | None) -> pd.DataFrame:
    """A yfinance frame as naive New York, bar-start-labelled OHLCV floats."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=list(OHLCV), index=pd.DatetimeIndex([]), dtype=float)
    out = frame.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    index = pd.DatetimeIndex(out.index)
    out.index = index.tz_convert(_NY).tz_localize(None) if index.tz is not None else index
    return out[list(OHLCV)].astype(float).sort_index()


def _session_minute(now: dt.datetime | None) -> dt.datetime:
    """The naive New York minute of ``now``; SystemExit outside a regular session."""
    local = now_et(now).replace(tzinfo=None, second=0, microsecond=0)
    session = session_hours(local.date())
    if session is None or not session.open <= local < session.close:
        raise SystemExit(f"refused:market-closed ({_stamp(local)} New York is outside a regular "
                         f"session; record during US regular hours)")
    return local


def record(ticker: str, out_dir, *, now: dt.datetime | None = None, download=None) -> Path:
    """Download ``ticker``'s 15-minute bars (pre/post included) and daily rows now and
    write today's bars and today's partial daily row as the two fixture files."""
    local = _session_minute(now)
    fetch = download or yf_safe.download
    bars = _flat(fetch(ticker, period="5d", interval="15m", prepost=True, auto_adjust=False,
                       progress=False))
    daily = _flat(fetch(ticker, period="5d", interval="1d", auto_adjust=False, progress=False))
    today = pd.Timestamp(local.date())
    rows = daily[daily.index.normalize() == today]
    if rows.empty:
        raise SystemExit(f"refused:no-partial-row ({ticker} has no daily row for {today.date()})")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bars[bars.index.normalize() == today].to_csv(out / BARS_FILE, index_label="start")
    meta = {"ticker": ticker, "day": today.date().isoformat(), "recorded_at": _stamp(local),
            "source": SOURCE, "row": {field: float(rows.iloc[-1][field]) for field in OHLCV}}
    (out / ROW_FILE).write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


def load_fixture(directory) -> tuple[pd.DataFrame, dict]:
    directory = Path(directory)
    bars = pd.read_csv(directory / BARS_FILE, index_col="start", parse_dates=["start"])
    meta = json.loads((directory / ROW_FILE).read_text(encoding="utf-8"))
    return bars[list(OHLCV)].astype(float), meta
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_partial_bar_reconcile.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/reports/partial_bar_reconcile.py`
Expected: the gate passes (every function is at most 5); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/reports/partial_bar_reconcile.py tests/scanning/test_partial_bar_reconcile.py
git commit -m "feat(v259): partial-bar reconciliation and live recorder (V259B-10)"
```

### Task V259B-10b: Partial-bar reconciliation: the CLI and the recorded day

**Model:** sonnet — a thin CLI over V259B-10 plus one live recording; the only care is recording inside a regular session and reporting the gap without judging it.

**Files:**
- Modify: `scripts/reports/partial_bar_reconcile.py` (`import argparse`, new `report`, `_print`, `main`, the `__main__` guard, module docstring)
- Modify: `tests/scanning/test_partial_bar_reconcile.py` (imports, `FIXTURES`, the recorded-day and CLI tests)
- Create: `tests/fixtures/v259/bars_15m.csv` (recorded in Step 3 during a US regular session)
- Create: `tests/fixtures/v259/provider_partial_row.json` (same run)

**Interfaces:**
- Consumes (V259B-10): `BARS_FILE`, `ROW_FILE`, `SOURCE`, `floor_to_bar`, `reconcile`, `record`, `load_fixture`. (V259B-1): `scan_replay_intraday.session_bars`, `OHLCV`.
- Produces: `report(directory) -> dict` (`reconcile`'s dict plus `"ticker"` and `"source"`) and `main(argv=None) -> int` with `record --ticker SPY --out DIR` and `report --fixtures DIR [--json PATH]`. The committed fixture is one recorded SPY session. V259B-19 quotes the printed Volume and Close gaps in the pre-registration's volume convention.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_partial_bar_reconcile.py`, replace the imports block with:

```python
import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd
import pytest

from scripts.reports import partial_bar_reconcile as pbr
from swingbot.core.scanning import scan_replay_intraday as sri

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "v259"
```

Append to the same file:

```python
def test_the_recorded_day_reconciles():
    """The committed fixture: a live provider partial row recorded during a regular
    session (V259B-10b Step 3). The gap is reported, never asserted to be small."""
    bars, meta = pbr.load_fixture(FIXTURES)
    day, recorded = dt.date.fromisoformat(meta["day"]), dt.datetime.fromisoformat(meta["recorded_at"])
    assert {stamp.date() for stamp in bars.index} == {day} and meta["source"] == pbr.SOURCE
    assert bars.index.min() < pd.Timestamp(dt.datetime.combine(day, dt.time(9, 30)))  # pre-market kept
    result = pbr.report(FIXTURES)
    used = sri.session_bars(bars, day, pbr.floor_to_bar(recorded))
    assert result["bars_used"] == len(used) >= 2
    assert result["rebuilt"]["Open"] == pytest.approx(float(used["Open"].iloc[0]))
    assert result["rebuilt"]["Volume"] == pytest.approx(float(used["Volume"].sum()))
    assert all(math.isfinite(result["gap"][field]["abs"]) for field in sri.OHLCV)
    assert 0 <= result["uncovered_minutes"] < 15
    assert (result["ticker"], result["source"]) == (meta["ticker"], pbr.SOURCE)


def test_main_report_prints_and_writes_json(tmp_path, capsys):
    out = tmp_path / "gap.json"
    assert pbr.main(["report", "--fixtures", str(FIXTURES), "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(json.dumps(pbr.report(FIXTURES)))
    printed = capsys.readouterr().out
    assert "provider" in printed and "rebuilt" in printed and "gap" in printed


def test_main_report_with_nothing_to_compare_says_so(tmp_path, capsys):
    early = tmp_path / "early"
    early.mkdir()
    _bars(HAND).to_csv(early / pbr.BARS_FILE, index_label="start")
    (early / pbr.ROW_FILE).write_text(json.dumps({
        "ticker": "SPY", "day": NORMAL.isoformat(), "recorded_at": "2024-12-02T09:40",
        "source": pbr.SOURCE, "row": PROVIDER}), encoding="utf-8")
    assert pbr.main(["report", "--fixtures", str(early)]) == 0
    assert "nothing to compare" in capsys.readouterr().out


def test_main_record_hands_its_arguments_to_the_recorder(tmp_path, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(pbr, "record", lambda ticker, out: seen.append((ticker, out)) or Path(out))
    assert pbr.main(["record", "--ticker", "QQQ", "--out", str(tmp_path)]) == 0
    assert seen == [("QQQ", str(tmp_path))]
    assert f"recorded {tmp_path}" in capsys.readouterr().out
```

Run: `python scripts/dev/testrun.py file tests/scanning/test_partial_bar_reconcile.py`
Expected: the four new tests fail, `AttributeError: module 'scripts.reports.partial_bar_reconcile' has no attribute 'report'` (`main`) or `FileNotFoundError` for `tests/fixtures/v259/bars_15m.csv`. V259B-10's tests still pass.

- [ ] **Step 2: The CLI**

In `scripts/reports/partial_bar_reconcile.py`, replace `import datetime as dt` with:

```python
import argparse
import datetime as dt
```

In the module docstring, replace the paragraph starting `` `record` runs only inside a regular session. `` with:

```text
    python scripts/reports/partial_bar_reconcile.py record --ticker SPY --out tests/fixtures/v259
    python scripts/reports/partial_bar_reconcile.py report --fixtures tests/fixtures/v259 [--json PATH]

`record` runs only inside a regular session. The rebuilt bar uses the bars closed by
the recording minute floored to the 15-minute grid, so the provider row also covers
up to 14 minutes the rebuilt bar cannot see ("uncovered_minutes").
```

Append at the end of the module:

```python
def report(directory) -> dict:
    bars, meta = load_fixture(directory)
    result = reconcile(bars, meta["row"], dt.date.fromisoformat(meta["day"]),
                       dt.datetime.fromisoformat(meta["recorded_at"]))
    return {"ticker": meta["ticker"], "source": meta["source"], **result}


def _print(result: dict) -> None:
    print(f"{result['ticker']} {result['day']} recorded {result['recorded_at']} New York "
          f"(rebuilt to {result['scan_time']} from {result['bars_used']} bars, "
          f"{result['uncovered_minutes']} min uncovered)")
    if result["gap"] is None:
        print("  no closed session bar yet: nothing to compare")
        return
    for field in OHLCV:
        gap = result["gap"][field]
        pct = "n/a" if gap["pct"] is None else f"{gap['pct']:+.3f}%"
        print(f"  {field:<6} provider {result['provider'][field]:>16.4f}  "
              f"rebuilt {result['rebuilt'][field]:>16.4f}  gap {gap['abs']:+.4f} ({pct})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    rec = commands.add_parser("record", help="record a live partial row (regular session only)")
    rec.add_argument("--ticker", default="SPY")
    rec.add_argument("--out", required=True)
    rep = commands.add_parser("report", help="print the gap for recorded fixtures")
    rep.add_argument("--fixtures", required=True)
    rep.add_argument("--json")
    args = parser.parse_args(argv)
    if args.command == "record":
        print(f"recorded {record(args.ticker, args.out)}")
        return 0
    result = report(args.fixtures)
    _print(result)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 3: Record the fixture during a regular session**

Run this between 10:15 and 15:45 New York on a full session day, so at least three bars have closed and the session is still open. In winter (EST) that is 15:15 to 20:45 UTC; in summer (EDT), 14:15 to 19:45 UTC. Check the time first with `date -u`. Git Bash has no time-zone data, so work New York time out from UTC.

```bash
python scripts/reports/partial_bar_reconcile.py record --ticker SPY --out tests/fixtures/v259
```

Expected: `recorded tests/fixtures/v259`, plus two files: `bars_15m.csv` (today's bars from 04:00, one row per 15 minutes) and `provider_partial_row.json`. Outside the window the command prints `refused:market-closed ...` and writes nothing. In that case Steps 1–2 stay uncommitted in the worktree and this step runs at the next session. Of the later tasks, only V259B-19's prose depends on V259B-10b.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_partial_bar_reconcile.py`
Expected: all pass, `0 failed`.

Then print the gap once: `python scripts/reports/partial_bar_reconcile.py report --fixtures tests/fixtures/v259`. Expected: one header line and five field lines. Copy the Close and Volume lines into the commit message body (Step 6).

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/reports/partial_bar_reconcile.py`
Expected: the gate passes (`main` 3, `_print` 4); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/reports/partial_bar_reconcile.py tests/scanning/test_partial_bar_reconcile.py \
  tests/fixtures/v259/bars_15m.csv tests/fixtures/v259/provider_partial_row.json
git commit -F- <<'MSG'
feat(v259): partial-bar reconciliation CLI and a recorded provider partial row (V259B-10b)

(paste the header line and the Close and Volume lines Step 4 printed here)
MSG
```

