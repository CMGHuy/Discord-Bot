# v259 Plan B — Part 2: the hourly replay cadence

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.1, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

This part teaches `swingbot/core/scanning/scan_replay.py` the `hourly`
cadence. V259B-5 adds the new fields (all `None` under `daily`), the
exit-timestamp open-ticker rule and a recorded pin that keeps the `daily`
cadence byte-identical. V259B-6 adds the driver: one scan per hourly close of
each session, with every input taken as of that minute through part 1's
`scan_replay_intraday.asof_at`. V259B-7 issues the hourly alerts through part
1's `intraday_walk.walk_intraday` and books `net_r`. The intraday gate
(`QualifyContext(intraday=)`) is **not** wired here; part 3 (V259B-8) does it,
so Plan A's pin `test_replay_and_outlook_contexts_carry_no_intraday` stays
green through this part.

**Order:** V259B-5 may start before part 1 lands (it touches only
`scan_replay.py`); V259B-6 needs V259B-1, and V259B-7 needs V259B-4. All three
edit `scan_replay.py`, so they run in sequence.

**Plan A first.** Implement only after Plan A is merged (part 1 imports
`intraday_trend.session_hours`).

---

### Task V259B-5: Replay fields, `CADENCES`, exit-timestamp open rule, daily byte-identity pin

**Model:** opus — every hourly row's identity (pairing key, open-ticker rule) is fixed here, and the `daily` cadence that today's SHORT-universe evidence stands on must stay byte-identical.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (imports, `ReplaySpec` :73-78, `ReplayAlert` :81-103, `ReplayExclusion` :106-113, `_Lane` :136-148, `_Day` :180-189, `_qualify_context` :205-213)
- Create: `tests/scanning/test_replay_hourly_fields.py`
- Create: `tests/fixtures/scanning/v259_daily_replay_golden.json` (recorded in Step 2 on the unchanged code; precedent `tests/fixtures/scanning/v245_scan_one_golden.json`)

**Interfaces:**
- Consumes: nothing from Plan B. `acceptance.ArmTrade` (`key = (ticker, strategy, horizon_key, entry_date, source, direction)`), `arms.pairing.index_by_key` / `DuplicateKeyError` (exist).
- Produces (index § Contracts, final): `CADENCES`; `ReplaySpec.cadence: str = "daily"`, `ReplaySpec.intraday_bars: Mapping[str, DataFrame] | None = None` (kept out of `==`, `hash` and `repr`); `ReplayAlert.issued_at / exit_at / r_net` (all `None` by default) and the `arm_trade()` rule (`entry_date = issued_at or decision_date`, `r_multiple = r_net if r_net is not None else r_multiple`); `ReplayExclusion.at`; `_Day.scan_at / intraday`; `_Lane.open_at(at)`; `_Lane.exclude(..., at=None)`.
- Produces (private, used by V259B-6/V259B-7/V259B-8): `_stamp_of(moment: datetime) -> str` (`"YYYY-MM-DDTHH:MM"`), `_scan_stamp(inputs: _Day) -> str | None` (None under `daily`), `_open_tickers(lane, inputs) -> frozenset` (`open_at(stamp)` under `hourly`, `open_on(day)` under `daily`). V259B-5b threads the scan stamp through every exclusion and moves `_post` onto `_open_tickers`.

Rules this task fixes (Global Constraints "Pairing", "`daily` cadence is byte-identical"; § 4.5 corrections 4 and 11):
- Under `hourly`, `open_until[ticker]` holds the exit stamp `"YYYY-MM-DDTHH:MM"` (naive New York); a scan stamped `at` is blocked only while `at < exit stamp` (strict), so a ticker stopped out at 11:15 can qualify at the 11:30 scan. `daily` keeps the inclusive `day <= until` date rule unchanged; one lane never mixes the two.
- Every new field defaults to `None` / `"daily"`; no `daily` value changes. The recorded golden below compares the `daily` rows of the SHORT-universe fixture before and after, field by field (the new keys are dropped before the comparison and pinned `None` separately).
- `QualifyContext` gets no new keyword here (Plan A's `intraday` pin stays green until V259B-8).

- [ ] **Step 1: Write the tests**

Create `tests/scanning/test_replay_hourly_fields.py`:

```python
"""v259 Plan B (V259B-5): the hourly replay's row fields, the exit-timestamp
open-ticker rule, and the recorded pin that keeps the daily cadence byte-identical.

The golden is the daily SHORT-universe fixture's rows recorded on the code before
V259B-5 (V259_REGEN_DAILY_GOLDEN=1). A later plan that changes scoring on purpose
regenerates it on its parent commit and says so in its commit message."""
import dataclasses
import datetime as dt
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.backtesting.arms import pairing
from swingbot.core.scanning import fetch, scan_replay

from tests.backtesting.test_measure_short_universe import (  # noqa: F401  (fixtures)
    _legacy_source, _replay, gates, pit_universe, sealed)

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")

GOLDEN = (Path(__file__).resolve().parent.parent / "fixtures" / "scanning"
          / "v259_daily_replay_golden.json")
REGEN = "V259_REGEN_DAILY_GOLDEN"
ALERT_NEW = ("issued_at", "exit_at", "r_net")
EXCLUSION_NEW = ("at",)
D = "2024-12-02"                     # a Monday in EST: New York = UTC - 5


def _alert(**kw):
    base = dict(lane="base", ticker="AAA", direction="bullish", source="confluence", mode=None,
                decision_date=D, horizon_key="4w", strategy="S", entry=100.0, stop=95.0,
                target=110.0, planned_rr=2.0, outcome="win", r_multiple=1.4,
                exit_date="2024-12-05")
    base.update(kw)
    return scan_replay.ReplayAlert(**base)


def _day(scan_at=None):
    """A bare `_Day`: daily (22:00 UTC clock) or hourly at the naive NY `scan_at`."""
    if scan_at is None:
        return scan_replay._Day(D, scan_replay.decision_now(D), {}, None, None, None, None, None)
    now = scan_at.replace(tzinfo=dt.timezone.utc) + dt.timedelta(hours=5)
    return scan_replay._Day(D, now, {}, None, None, None, None, None, scan_at=scan_at)


def _ny(hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return dt.datetime(2024, 12, 2, hour, minute)


# --- fields and defaults -------------------------------------------------------------

def test_cadences_and_spec_defaults_keep_the_daily_replay():
    assert scan_replay.CADENCES == ("daily", "hourly")
    spec = scan_replay.ReplaySpec(base_tickers=("A",), horizons=("4w",))
    assert (spec.cadence, spec.intraday_bars) == ("daily", None)


def test_the_15_minute_source_is_kept_out_of_equality_hash_and_repr():
    plain = scan_replay.ReplaySpec(base_tickers=("A",), horizons=("4w",), cadence="hourly")
    with_bars = dataclasses.replace(plain, intraday_bars={"SPY": pd.DataFrame({"Close": [1.0]})})
    assert with_bars == plain
    assert hash(with_bars) == hash(plain)
    assert "intraday_bars" not in repr(with_bars)


def test_new_row_fields_default_to_none():
    alert = _alert()
    assert (alert.issued_at, alert.exit_at, alert.r_net) == (None, None, None)
    assert scan_replay.ReplayExclusion("base", D, "AAA", None, "base", "stale_or_unlisted").at is None
    assert (_day().scan_at, _day().intraday) == (None, None)


# --- the pairing key -----------------------------------------------------------------

def test_a_daily_arm_trade_is_unchanged():
    trade = _alert().arm_trade()
    assert (trade.entry_date, trade.r_multiple) == (D, 1.4)


def test_an_hourly_arm_trade_is_keyed_by_issue_time_and_books_net_r():
    trade = _alert(issued_at="2024-12-02T10:30", exit_at="2024-12-02T11:15", r_net=1.31).arm_trade()
    assert (trade.entry_date, trade.r_multiple) == ("2024-12-02T10:30", 1.31)


def test_an_hourly_row_without_net_r_keeps_its_gross_r():
    trade = _alert(issued_at="2024-12-02T10:30", outcome="not_triggered", r_multiple=None,
                   r_net=None).arm_trade()
    assert (trade.entry_date, trade.r_multiple) == ("2024-12-02T10:30", None)


def test_a_same_day_reissue_is_two_keys_not_a_duplicate():
    first = _alert(issued_at="2024-12-02T10:30", r_net=-1.05)
    again = _alert(issued_at="2024-12-02T13:30", r_net=0.4)
    assert len(pairing.index_by_key([first.arm_trade(), again.arm_trade()])) == 2
    with pytest.raises(pairing.DuplicateKeyError):          # the daily key would collide
        pairing.index_by_key([_alert().arm_trade(), _alert(r_multiple=0.2).arm_trade()])


# --- the open-ticker rule ------------------------------------------------------------

def test_open_at_blocks_only_scans_before_the_exit_time():
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:15",
                                                 "BBB": "2024-12-03T16:00"})
    assert lane.open_at("2024-12-02T10:30") == {"AAA", "BBB"}
    assert lane.open_at("2024-12-02T11:30") == {"BBB"}
    assert lane.open_at("2024-12-03T15:30") == {"BBB"}
    assert lane.open_at("2024-12-04T10:30") == frozenset()


def test_an_exit_on_the_scan_minute_does_not_block_that_scan():
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:30"})
    assert lane.open_at("2024-12-02T11:30") == frozenset()


def test_open_on_keeps_the_inclusive_daily_rule():
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02"})
    assert lane.open_on("2024-12-02") == {"AAA"}
    assert lane.open_on("2024-12-03") == frozenset()


def test_exclude_records_the_scan_time_when_given():
    lane = scan_replay._Lane("base")
    lane.exclude(D, "AAA", None, "base", "stale_or_unlisted")
    lane.exclude(D, "AAA", None, "base", "stale_or_unlisted", at="2024-12-02T10:30")
    assert [e.at for e in lane.excluded] == [None, "2024-12-02T10:30"]


def test_the_scan_stamp_is_naive_new_york_to_the_minute():
    assert scan_replay._scan_stamp(_day()) is None
    assert scan_replay._scan_stamp(_day(_ny("10:30"))) == "2024-12-02T10:30"
    assert scan_replay._stamp_of(dt.datetime(2024, 12, 3, 16, 0)) == "2024-12-03T16:00"


def test_open_tickers_follow_the_cadence():
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:15"})
    assert scan_replay._open_tickers(lane, _day(_ny("10:30"))) == {"AAA"}
    assert scan_replay._open_tickers(lane, _day(_ny("11:30"))) == frozenset()
    daily = scan_replay._Lane("base", open_until={"AAA": D})
    assert scan_replay._open_tickers(daily, _day()) == {"AAA"}


def test_the_qualify_context_reads_the_hourly_open_set_and_clock(monkeypatch):
    monkeypatch.setattr(fetch, "_etf_symbol_of_sector", lambda: {})
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:15"})
    context = scan_replay._qualify_context(_day(_ny("11:30")), lane, {}, {}, {})
    assert context.open_tickers == frozenset()
    assert context.now == dt.datetime(2024, 12, 2, 16, 30, tzinfo=dt.timezone.utc)
    assert context.issued_at == "2024-12-02T16:30:00+00:00"


# --- the daily cadence, byte-identical ----------------------------------------------

def _snapshot(replay) -> str:
    def row(obj, new):
        data = dataclasses.asdict(obj)
        for key in new:
            data.pop(key, None)           # absent before V259B-5, None after it
        return data
    blob = {"base_alerts": [row(a, ALERT_NEW) for a in replay.base_alerts],
            "added": [row(a, ALERT_NEW) for a in replay.added],
            "excluded": [row(e, EXCLUSION_NEW) for e in replay.excluded]}
    return json.dumps(blob, indent=1, sort_keys=True, default=repr) + "\n"


def test_daily_cadence_rows_match_the_recording(sealed):
    snapshot = _snapshot(_replay("isolated"))
    if os.environ.get(REGEN) == "1":
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(snapshot, encoding="utf-8")
        pytest.skip(f"wrote {GOLDEN.name}; rerun without {REGEN}")
    assert snapshot == GOLDEN.read_text(encoding="utf-8")


def test_daily_cadence_rows_carry_no_hourly_value(sealed):
    replay = _replay("isolated")
    assert replay.base_alerts and replay.added
    for alert in replay.base_alerts + replay.added:
        assert (alert.issued_at, alert.exit_at, alert.r_net) == (None, None, None)
    assert all(exclusion.at is None for exclusion in replay.excluded)
```

- [ ] **Step 2: Record the golden on the unchanged code**

Before touching `scan_replay.py` (`git diff --stat swingbot/core/scanning/scan_replay.py` prints nothing), run:

```bash
V259_REGEN_DAILY_GOLDEN=1 python -m pytest tests/scanning/test_replay_hourly_fields.py -k recording -p no:xdist -q
```

Expected: `1 skipped` ("wrote v259_daily_replay_golden.json"). Open the file: `base_alerts` and `added` each hold at least one row (BASE bullish, AAA bearish isolated) and none carries `issued_at`, `exit_at`, `r_net` or `at`. If either list is empty, stop: the fixture did not fire, and the pin would be vacuous.

- [ ] **Step 3: Run the tests to verify the new ones fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py`
Expected: `test_daily_cadence_rows_match_the_recording` passes (unchanged code). The rest fail: `AttributeError` (`CADENCES`, `issued_at`, `open_at`, `_scan_stamp`, `_open_tickers`, `_stamp_of`), `TypeError` (`exclude(..., at=)`, `_Day(..., scan_at=)`, `ReplaySpec(cadence=)`).

- [ ] **Step 4: Fields, the open rule and the stamp helpers**

In `swingbot/core/scanning/scan_replay.py`:

Add to the imports, after `from dataclasses import dataclass, field`:

```python
from collections.abc import Mapping
```

After `MODES = ("broad", "isolated")` add:

```python
CADENCES = ("daily", "hourly")
```

Replace `ReplaySpec` with:

```python
@dataclass(frozen=True)
class ReplaySpec:
    base_tickers: tuple
    horizons: tuple
    snapshot_fn: Callable = _historical_snapshot
    track_record: Callable = no_track_record
    cadence: str = "daily"          # CADENCES; "hourly" scans each session at its hourly closes (v259)
    # naive America/New_York, bar-start-labelled 15-minute frames by symbol; required when hourly.
    # Out of ==, hash and repr: frames are large and unhashable.
    intraday_bars: Mapping | None = field(default=None, compare=False, repr=False)
```

Replace the tail of `ReplayAlert` (from `exit_date` through `arm_trade`) with:

```python
    exit_date: str | None = None   # last bar of the position; the decision date when never filled
    issued_at: str | None = None   # hourly: the scan time "YYYY-MM-DDTHH:MM" (naive NY); daily None
    exit_at: str | None = None     # hourly: WalkOutcome.exit_at "YYYY-MM-DDTHH:MM"; daily None
    r_net: float | None = None     # hourly: intraday_walk.net_r, R net of frictions; daily None

    def arm_trade(self) -> ArmTrade:
        """Hourly rows are keyed by issue time (a ticker may re-issue the same day)
        and book R net of frictions; daily rows are unchanged."""
        return ArmTrade(ticker=self.ticker, strategy=self.strategy, horizon_key=self.horizon_key,
                        entry_date=self.issued_at or self.decision_date, outcome=self.outcome,
                        r_multiple=self.r_net if self.r_net is not None else self.r_multiple,
                        planned_rr=self.planned_rr, source=self.source, direction=self.direction)
```

Add the last field of `ReplayExclusion`, after `reason: str`:

```python
    at: str | None = None          # hourly: the scan time "YYYY-MM-DDTHH:MM"; daily None
```

Replace `_Lane` with:

```python
@dataclass
class _Lane:
    name: str
    confirmations: MemoryState = field(default_factory=MemoryState)
    # daily: ticker -> last ISO date still open; hourly: ticker -> exit stamp "YYYY-MM-DDTHH:MM"
    open_until: dict = field(default_factory=dict)
    alerts: list = field(default_factory=list)
    excluded: list = field(default_factory=list)

    def open_on(self, day: str) -> frozenset:
        return frozenset(t for t, until in self.open_until.items() if day <= until)

    def open_at(self, at: str) -> frozenset:
        """Hourly: tickers whose position or order is still live at the scan stamped `at`
        (blocked only while the scan falls before the exit time)."""
        return frozenset(t for t, until in self.open_until.items() if at < until)

    def exclude(self, day, ticker, mode, stage, reason, at: str | None = None) -> None:
        self.excluded.append(ReplayExclusion(self.name, day, ticker, mode, stage, reason, at))
```

Add the last two fields of `_Day`, after `tier: object`:

```python
    scan_at: dt.datetime | None = None   # hourly: the naive NY scan time; daily None
    intraday: object | None = None       # hourly: IntradayContext | None (V259B-8); daily None
```

Directly after `_Day` (before `_day_inputs`), add:

```python
def _stamp_of(moment: dt.datetime) -> str:
    """A naive New York time as the replay's minute stamp "YYYY-MM-DDTHH:MM"."""
    return moment.strftime("%Y-%m-%dT%H:%M")


def _scan_stamp(inputs: _Day) -> str | None:
    """The scan's stamp under the hourly cadence; None under daily."""
    return None if inputs.scan_at is None else _stamp_of(inputs.scan_at)


def _open_tickers(lane: _Lane, inputs: _Day) -> frozenset:
    """The prior-open set: exit timestamps under hourly, exit dates under daily."""
    stamp = _scan_stamp(inputs)
    return lane.open_on(inputs.day) if stamp is None else lane.open_at(stamp)
```

In `_qualify_context`, replace `open_tickers=lane.open_on(inputs.day)` with `open_tickers=_open_tickers(lane, inputs)` (no other keyword changes).

- [ ] **Step 5: Run the tests to verify they pass, with the daily neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py`
Expected: all pass, `0 failed` (the golden still matches: the `daily` rows did not move).

Then run each of: `python scripts/dev/testrun.py file tests/backtesting/test_measure_short_universe.py`, `python scripts/dev/testrun.py file tests/scanning/test_v192_live_replay_parity.py`, `python scripts/dev/testrun.py file tests/scout/test_reconcile_layer2.py`, `python scripts/dev/testrun.py file tests/scout/test_reconcile_layer2_run.py` (the last two build `ReplayAlert`s).
Expected: each `0 failed`, unchanged.

- [ ] **Step 6: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay.py`
Expected: the gate passes (every touched function stays A); no syntax error.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py tests/scanning/test_replay_hourly_fields.py tests/fixtures/scanning/v259_daily_replay_golden.json
git commit -m "feat(v259): replay cadence fields, exit-timestamp open rule, daily golden pin (V259B-5)"
```

### Task V259B-5b: The scan time on every exclusion; `_post` on the cadence's open set

**Model:** sonnet — a mechanical threading of V259B-5's stamp through seven call sites, with the tests and the daily golden given.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (`_qualified` :222-230, `_post` :251-261, `_decision_frames` :270-285, `_base_day` :290-306, `_extra_reference` :311-320, `_candidates` :323-334, `_extra_day` :337-357; line numbers before V259B-5)
- Modify: `tests/scanning/test_replay_hourly_fields.py` (append)
- Modify (created by Plan A V259-15): `tests/scanning/test_intraday_live_replay_parity.py` (`_replay` moves to the new `_qualified` signature, Step 3)

**Interfaces:**
- Consumes (V259B-5): `_Day.scan_at`, `_scan_stamp(inputs) -> str | None`, `_open_tickers(lane, inputs) -> frozenset`, `_Lane.exclude(..., at=None)`.
- Produces (private, used by V259B-6/V259B-7/V259B-8): `_qualified(items, context, lane, inputs: _Day) -> list` and `_post(lane, inputs: _Day, qualified, frames) -> None` take the `_Day` instead of the day string. Every exclusion the replay writes carries `at=_scan_stamp(inputs)` (None under `daily`). `_post` blocks on `_open_tickers(lane, inputs)`, so a hourly scan reads exit timestamps. `_alert` is unchanged here; V259B-7 adds the hourly alert beside it.

Under `daily` every changed call still writes `at=None` and blocks on `open_on(day)`, so the V259B-5 golden must match unchanged after this task.

- [ ] **Step 1: Append the tests**

Append to `tests/scanning/test_replay_hourly_fields.py`:

```python
# --- V259B-5b: the scan time on every exclusion --------------------------------------

from types import SimpleNamespace  # noqa: E402

from swingbot.core.scanning import qualify  # noqa: E402


def _item(ticker="AAA"):
    """A scan item with no plan: `_alert` excludes it as no_plan_v2 if it gets that far."""
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, trend="bullish"), plan=None,
                           plan_v2=None, all_requirements_met=True,
                           conf=SimpleNamespace(score=1.0), candidate_context=None)


def _frame(day):
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex([pd.Timestamp(day)]))


@pytest.fixture
def no_dedup(monkeypatch):
    monkeypatch.setattr(scan_replay.dedup, "dedup_scan_items", lambda items: list(items))


def test_an_hourly_stale_exclusion_carries_the_scan_time():
    inputs = dataclasses.replace(_day(_ny("10:30")), asof={"OLD": _frame("2024-11-29")})
    lane = scan_replay._Lane("base")
    assert scan_replay._decision_frames(lane, inputs, ("OLD",), "base") == {}
    assert [(e.ticker, e.reason, e.at) for e in lane.excluded] == [
        ("OLD", "stale_or_unlisted", "2024-12-02T10:30")]


def test_a_daily_stale_exclusion_has_no_scan_time():
    inputs = dataclasses.replace(_day(), asof={"OLD": _frame("2024-11-29")})
    lane = scan_replay._Lane("base")
    scan_replay._decision_frames(lane, inputs, ("OLD",), "base")
    assert [(e.reason, e.at) for e in lane.excluded] == [("stale_or_unlisted", None)]


def test_a_gate_rejection_carries_the_scan_time(monkeypatch):
    monkeypatch.setattr(scan_replay.qualify, "qualify_short_item",
                        lambda candidate, item, context: qualify.Rejected(item, "rs", "laggard"))
    lane = scan_replay._Lane("base")
    assert scan_replay._qualified([_item()], None, lane, _day(_ny("13:30"))) == []
    assert [(e.stage, e.reason, e.at) for e in lane.excluded] == [
        ("rs", "laggard", "2024-12-02T13:30")]


def test_an_hourly_scan_is_blocked_while_the_trade_is_open(no_dedup):
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:15"})
    scan_replay._post(lane, _day(_ny("10:30")), [_item()], {"AAA": _frame(D)})
    assert [(e.stage, e.reason, e.at) for e in lane.excluded] == [
        ("trade_decision", "existing_trade", "2024-12-02T10:30")]


def test_an_hourly_scan_after_the_exit_reaches_the_plan(no_dedup):
    lane = scan_replay._Lane("base", open_until={"AAA": "2024-12-02T11:15"})
    scan_replay._post(lane, _day(_ny("11:30")), [_item()], {"AAA": _frame(D)})
    assert [(e.stage, e.reason) for e in lane.excluded] == [("plan", "no_plan_v2")]


def test_the_daily_scan_keeps_blocking_through_the_exit_day(no_dedup):
    lane = scan_replay._Lane("base", open_until={"AAA": D})
    scan_replay._post(lane, _day(), [_item()], {"AAA": _frame(D)})
    assert [(e.reason, e.at) for e in lane.excluded] == [("existing_trade", None)]
```

- [ ] **Step 2: Run the tests to verify the new ones fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py`
Expected: the V259B-5 tests pass; the hourly ones above fail (`at` is `None`, `_post`/`_qualified` reject a `_Day` where they read a day string, the 10:30 scan is not blocked).

- [ ] **Step 3: Thread the scan time through every exclusion**

Replace `_qualified` and `_post` with (`_alert` itself is unchanged):

```python
def _qualified(items, context, lane: _Lane, inputs: _Day) -> list:
    kept = []
    for item in items:
        verdict = qualify.qualify_short_item(item.candidate_context, item, context)
        if isinstance(verdict, qualify.Accepted):
            kept.append(item)
        else:
            lane.exclude(inputs.day, item.result.ticker, _mode_of(item), verdict.stage,
                         verdict.reason, at=_scan_stamp(inputs))
    return kept


def _post(lane: _Lane, inputs: _Day, qualified: list, frames: dict) -> None:
    """Dedup, the live sort, then one open trade per ticker in posting order."""
    deduped = dedup.dedup_scan_items(qualified)
    deduped.sort(key=lambda item: (item.all_requirements_met, item.conf.score), reverse=True)
    for item in deduped:
        if item.result.ticker in _open_tickers(lane, inputs):
            lane.exclude(inputs.day, item.result.ticker, _mode_of(item), "trade_decision",
                         "existing_trade", at=_scan_stamp(inputs))
            continue
        alert = _alert(lane, inputs.day, item, frames[item.result.ticker])
        if alert is not None:
            lane.alerts.append(alert)
```

In `_decision_frames`, replace the exclusion line with:

```python
            lane.exclude(inputs.day, ticker, None, stage, "stale_or_unlisted", at=_scan_stamp(inputs))
```

In `_base_day`, replace its last line with:

```python
    _post(lane, inputs, _qualified(items, context, lane, inputs), frames)
```

In `_extra_reference`, replace `lane.exclude(inputs.day, symbol, None, "candidate", "missing_frame")` with:

```python
            lane.exclude(inputs.day, symbol, None, "candidate", "missing_frame", at=_scan_stamp(inputs))
```

In `_candidates`, replace the two exclusion lines with:

```python
        lane.exclude(inputs.day, symbol, None, "candidate", reason, at=_scan_stamp(inputs))
```

and

```python
            lane.exclude(inputs.day, candidate.ticker, candidate.mode, "candidate",
                         "mode_not_allowed", at=_scan_stamp(inputs))
```

In `_extra_day`, replace `lane.exclude(inputs.day, None, None, "candidate", "no_snapshot")` with `lane.exclude(inputs.day, None, None, "candidate", "no_snapshot", at=_scan_stamp(inputs))`, and its last line with:

```python
    _post(lane, inputs, _qualified(items, context, lane, inputs), frames)
```

Plan A's parity test calls `_qualified` with the day string. In `tests/scanning/test_intraday_live_replay_parity.py::_replay`, replace `_qualified(items, context, lane, DAY)` with:

```python
    inputs = scan_replay._Day(DAY, scan_replay.decision_now(DAY), {}, None, None, None, None, None)
    kept = scan_replay._qualified(items, context, lane, inputs)
```

(keep the left-hand name the test already uses for the result). A daily `_Day` (no `scan_at`) gives exclusions `at=None`, the same records the test checked before.

Check nothing else calls the old signatures: `git grep -n "_post(\|_qualified(" -- swingbot scripts tests` lists only `scan_replay.py`'s own definitions, the two call sites above and the parity test's migrated call.


- [ ] **Step 4: Run the tests to verify they pass, with the daily neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py`
Expected: all pass, `0 failed`; `test_daily_cadence_rows_match_the_recording` matches the V259B-5 golden unchanged (never regenerate it in this task).

Then run each of: `python scripts/dev/testrun.py file tests/backtesting/test_measure_short_universe.py`, `python scripts/dev/testrun.py file tests/scanning/test_v192_live_replay_parity.py` and `python scripts/dev/testrun.py file tests/scanning/test_intraday_live_replay_parity.py`.
Expected: each `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay.py`
Expected: the gate passes; no syntax error.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py tests/scanning/test_replay_hourly_fields.py tests/scanning/test_intraday_live_replay_parity.py
git commit -m "feat(v259): scan time on every replay exclusion, open set by cadence (V259B-5b)"
```

### Task V259B-6: Hourly driver and scan-time inputs

**Model:** opus — the replay's no-lookahead boundary at every scan (which frames, which clock, which bar live drops) is wired here.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (module docstring, imports, new `_HOURLY_FIRST_DAY`, new `_scan_inputs` / `_scan_now` / `_hourly_spec` / `_run_hourly`, `_base_day`'s `_scan_one` call, `_run_lane`, `replay_base_scan`, `replay_extra_short_scan`)
- Create: `tests/scanning/test_replay_hourly_driver.py`

**Interfaces:**
- Consumes (V259B-1): `scan_replay_intraday.scan_times(day, spy_15m) -> list[datetime]`, `asof_at(frames, bars_15m, day, scan_time) -> dict`, `scan_utc(scan_time) -> datetime`, `partial_bar`, `OHLCV` (tests). (V259B-5): `CADENCES`, `ReplaySpec.cadence / intraday_bars`, `_Day.scan_at`. Existing: `scan_run.get_regime`, `regime2.regime_series` (through `_regimes`), `opex.current_tier` (needs an aware `now`), `analyze._scan_one(..., now=None)`.
- Produces (index § Contracts, final): `_scan_inputs(frames, day: str, scan_time: datetime, spy_ticker: str, spec) -> _Day`; the hourly `_run_lane` (`ValueError` on a cadence outside `CADENCES`, on `hourly` without the SPY 15-minute frame in `spec.intraday_bars`, and on a window starting before 2018-06-01); `replay_base_scan(frames, window, params, *, spec, lane=None)` and `replay_extra_short_scan(frames, window, params, *, spec, allowed_modes, lane=None)` continue a given lane (V259B-12 restores one from a checkpoint). Private: `_scan_now(inputs)` (the scan clock under `hourly`, `None` under `daily`).

How a scan's inputs are built (Global Constraints "NO-LOOKAHEAD", "Per-lane fidelity"; § 4.5 corrections 10 and 13):
- Days come from the SPY daily index (`decision_dates`, unchanged); scans of a day come from `scan_times(D, spy_15m)`: 6 on a normal session, 3 on a half day, none on a holiday row.
- `asof` = `asof_at(frames, spec.intraday_bars, D, scan_time)`: every symbol's rows dated before D plus its partial bar. `spy` = `asof[SPY]`; regime, regime series and `opex.current_tier` read that frame and the clock `now = scan_utc(scan_time)`; `QualifyContext.issued_at`/`now` follow from `now` through the existing `_qualify_context`.
- Per lane, as live: the base lane hands `now` to `_scan_one` (live passes `now=ctx.scan_now`, `scan_run.py:395`), so `_apply_pullback_dryup` and `_band_live` drop the forming bar through `strategy_pass.completed_frame`, exactly as live does. The extra lane already passes `inputs.now` to `scan_run._short_reference` and `ExtraScanContext`, so the regime and the reference returns drop it where live does. Under `daily`, `_scan_one` still gets no `now` (the code path is unchanged). V259B-9 pins the per-input choice.
- `SIGNAL_CONFIRMATION_SCANS` therefore counts hourly scans (each scan runs the gate against the lane's one `MemoryState`); the pre-registration records it (V259B-19).
- The snapshot is read once per session (`functools.lru_cache(maxsize=1)` over `spec.snapshot_fn` inside the hourly driver): six identical point-in-time membership reads per day would cost time and change nothing.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_replay_hourly_driver.py`:

```python
"""v259 Plan B (V259B-6): the hourly replay driver and its scan-time inputs.

Daily frames are business-day frames (make_ohlcv: Thanksgiving 2024-11-28 is a
row, as in any bdate index, but not a session). 15-minute frames are
store-shaped: naive New York, labelled at bar start, 04:00-19:45, so pre-market,
after-hours and half-day post-close bars are all present."""
import dataclasses
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.scanning import analyze, fetch, scan_replay, scan_run
from swingbot.core.scanning import scan_replay_intraday as sri
from swingbot.scan_params import ScanParams
from tests.helpers import make_ohlcv

HALF = dt.date(2024, 11, 29)        # 13:00 close
NORMAL = dt.date(2024, 12, 2)       # EST: New York = UTC - 5
WINDOW = ("2024-11-28", "2024-12-02")
ONE_DAY = ("2024-12-02", "2024-12-02")
SYMBOLS = ("SPY", "AAA", "XLK")
NORMAL_SCANS = ("10:30", "11:30", "12:30", "13:30", "14:30", "15:30")


def _ny(day, hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(hour, minute))


def _daily(seed):
    frame = make_ohlcv([100.0 + seed + 0.1 * i for i in range(80)], start="2024-08-19")
    assert pd.Timestamp(NORMAL) in frame.index and pd.Timestamp(HALF) in frame.index
    return frame


def _tape(day, base):
    starts = pd.date_range(f"{day} 04:00", f"{day} 19:45", freq="15min")
    close = base + 0.01 * np.arange(len(starts))
    return pd.DataFrame({"Open": close - 0.005, "High": close + 0.05, "Low": close - 0.05,
                         "Close": close, "Volume": 1000.0}, index=starts)


@pytest.fixture
def market(monkeypatch):
    monkeypatch.setattr(config, "MARKET_REGIME_TICKER", "SPY")
    frames = {s: _daily(i) for i, s in enumerate(SYMBOLS)}
    bars = {s: pd.concat([_tape(HALF, 100.0 + 10 * i), _tape(NORMAL, 101.0 + 10 * i)])
            for i, s in enumerate(SYMBOLS)}
    return frames, bars


def _spec(bars, **kw):
    fields = dict(base_tickers=("AAA",), horizons=("4w",), snapshot_fn=lambda day: None,
                  cadence="hourly", intraday_bars=bars)
    fields.update(kw)
    return scan_replay.ReplaySpec(**fields)


def _visits(frames, spec, window=WINDOW):
    seen = []
    scan_replay._run_lane(scan_replay._Lane("base"), lambda lane, inputs: seen.append(inputs),
                          frames, window, spec)
    return seen


def test_hourly_visits_every_scan_time_of_every_session_in_order(market):
    frames, bars = market
    assert [(i.day, i.scan_at) for i in _visits(frames, _spec(bars))] == (
        [("2024-11-29", _ny(HALF, t)) for t in ("10:30", "11:30", "12:30")]
        + [("2024-12-02", _ny(NORMAL, t)) for t in NORMAL_SCANS])        # no scan on 11-28


def test_each_scan_sees_rows_before_d_plus_the_partial_bar(market):
    frames, bars = market
    for inputs in _visits(frames, _spec(bars)):
        day = pd.Timestamp(inputs.day)
        for symbol in SYMBOLS:
            frame = inputs.asof[symbol]
            assert frame.index[-1] == day
            assert len(frame) == int((frames[symbol].index < day).sum()) + 1   # nothing after D
            partial = sri.partial_bar(bars[symbol], day.date(), inputs.scan_at)
            assert frame.iloc[-1][list(sri.OHLCV)].tolist() == partial[list(sri.OHLCV)].tolist()
            assert frame.iloc[-1]["Close"] != frames[symbol].loc[day, "Close"]  # never D's own row
        assert inputs.spy is inputs.asof["SPY"]


def test_the_10_30_partial_spy_bar_by_hand(market):
    frames, bars = market
    row = _visits(frames, _spec(bars), window=ONE_DAY)[0].asof["SPY"].iloc[-1]
    # 09:30..10:15 are tape bars 22..25 at close 101 + 0.01 k: open first, high max, low min,
    # close last, volume summed; the 04:00-09:15 bars stay out.
    assert row[list(sri.OHLCV)].tolist() == pytest.approx([101.215, 101.30, 101.17, 101.25, 4000.0])


def test_the_clock_is_the_scan_time_in_utc(market):
    frames, bars = market
    first = _visits(frames, _spec(bars), window=ONE_DAY)[0]
    assert first.now == dt.datetime(2024, 12, 2, 15, 30, tzinfo=dt.timezone.utc)
    assert first.now == sri.scan_utc(first.scan_at)


def test_regime_regimes_and_opex_tier_read_the_scan_time_frames(market, monkeypatch):
    frames, bars = market
    series, tiers = [], []
    monkeypatch.setattr(scan_run, "get_regime",
                        lambda spy: ("regime", spy.index[-1], float(spy["Close"].iloc[-1])))
    monkeypatch.setattr(scan_replay.regime2, "regime_series",
                        lambda spy: series.append(float(spy["Close"].iloc[-1])) or "series")
    monkeypatch.setattr(scan_replay.opex, "current_tier", lambda now: tiers.append(now) or None)
    seen = _visits(frames, _spec(bars), window=ONE_DAY)
    closes = [float(i.spy["Close"].iloc[-1]) for i in seen]
    assert [i.regime for i in seen] == [("regime", pd.Timestamp(NORMAL), c) for c in closes]
    assert series == closes and len(set(closes)) == 6
    assert tiers == [i.now for i in seen]


def test_the_snapshot_is_read_once_per_session(market):
    frames, bars = market
    calls = []
    seen = _visits(frames, _spec(bars, snapshot_fn=lambda day: calls.append(day)))
    assert calls == ["2024-11-29", "2024-12-02"]
    assert len(seen) == 9


@pytest.mark.parametrize("cadence", ["weekly", "", "HOURLY"])
def test_an_unknown_cadence_is_refused(market, cadence):
    frames, bars = market
    with pytest.raises(ValueError, match="cadence"):
        _visits(frames, _spec(bars, cadence=cadence))


def test_hourly_needs_the_spy_15_minute_frame(market):
    frames, bars = market
    with pytest.raises(ValueError, match="intraday_bars"):
        _visits(frames, _spec(None))
    with pytest.raises(ValueError, match="intraday_bars"):
        _visits(frames, _spec({k: v for k, v in bars.items() if k != "SPY"}))


def test_hourly_scans_never_start_before_june_2018(market):
    frames, bars = market
    with pytest.raises(ValueError, match="2018-06-01"):
        _visits(frames, _spec(bars), window=("2018-05-31", "2018-06-30"))


def test_the_daily_cadence_still_scans_each_completed_bar(market):
    frames, bars = market
    seen = _visits(frames, _spec(bars, cadence="daily"), window=("2024-11-29", "2024-12-02"))
    assert [(i.day, i.scan_at) for i in seen] == [("2024-11-29", None), ("2024-12-02", None)]
    assert seen[-1].asof["AAA"].iloc[-1].equals(frames["AAA"].loc[pd.Timestamp(NORMAL)])
    assert seen[-1].now == scan_replay.decision_now("2024-12-02")


def test_the_entry_points_continue_a_given_lane(market, monkeypatch):
    frames, bars = market
    monkeypatch.setattr(scan_replay, "_base_day",
                        lambda lane, inputs, frames, params, spec: lane.alerts.append(inputs.scan_at))
    monkeypatch.setattr(scan_replay, "_extra_day",
                        lambda lane, inputs, frames, params, spec, allowed: lane.alerts.append(1))
    carried = scan_replay._Lane(scan_replay.LANE_BASE, open_until={"AAA": "2024-11-29T11:15"})
    out = scan_replay.replay_base_scan(frames, ONE_DAY, None, spec=_spec(bars), lane=carried)
    assert out is carried
    assert out.alerts == [_ny(NORMAL, t) for t in NORMAL_SCANS]
    assert out.open_until == {"AAA": "2024-11-29T11:15"}
    fresh = scan_replay.replay_base_scan(frames, ONE_DAY, None, spec=_spec(bars))
    assert fresh is not carried and fresh.name == scan_replay.LANE_BASE
    extra = scan_replay._Lane(scan_replay.LANE_EXTRA)
    assert scan_replay.replay_extra_short_scan(frames, ONE_DAY, None, spec=_spec(bars),
                                               allowed_modes={"broad"}, lane=extra) is extra
    assert len(extra.alerts) == 6


def test_the_base_lane_hands_the_scan_clock_to_the_analysis(market, monkeypatch):
    frames, bars = market
    monkeypatch.setattr(fetch, "_etf_symbol_of_sector", lambda: {})
    calls = []

    def fake_scan_one(ticker, df, *args, **kwargs):
        calls.append((ticker, df.index[-1], kwargs.get("now")))
        return {"items": []}

    monkeypatch.setattr(analyze, "_scan_one", fake_scan_one)
    params = ScanParams.from_config()
    scan_replay.replay_base_scan(frames, ONE_DAY, params, spec=_spec(bars))
    assert calls == [("AAA", pd.Timestamp(NORMAL), sri.scan_utc(_ny(NORMAL, t))) for t in NORMAL_SCANS]
    calls.clear()
    scan_replay.replay_base_scan(frames, ONE_DAY, params, spec=_spec(bars, cadence="daily"))
    assert calls == [("AAA", pd.Timestamp(NORMAL), None)]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_driver.py`
Expected: failures. The hourly tests see one daily scan per date (`scan_at` is `None`); the guard tests raise nothing; `lane=` is a `TypeError`.

- [ ] **Step 3: Imports, the guard constant and the scan-time inputs**

In `swingbot/core/scanning/scan_replay.py`:

Replace `import datetime as dt` with:

```python
import datetime as dt
import functools
```

Replace `from dataclasses import dataclass, field` with `from dataclasses import dataclass, field, replace`, and `from . import analyze, dedup, fetch, qualify, scan_run, short_run` with:

```python
from . import analyze, dedup, fetch, qualify, scan_replay_intraday, scan_run, short_run
```

After `CADENCES = ("daily", "hourly")` add:

```python
#: Hourly scans stay inside the session calendar (session.NYSE_FIRST_DATE is 2018-01-01).
_HOURLY_FIRST_DAY = "2018-06-01"
```

Directly after `_day_inputs`, add:

```python
def _scan_inputs(frames: dict, day: str, scan_time: dt.datetime, spy_ticker: str,
                 spec: ReplaySpec) -> _Day:
    """One hourly scan at the naive New York `scan_time` of session `day`: every frame as of
    that minute (rows dated before D plus the partial bar rebuilt from the 15-minute store;
    D's completed row is the future here), the scan clock in UTC, and the regime, regime
    series and opex tier computed from those frames and that clock (spec § 4.1)."""
    asof = scan_replay_intraday.asof_at(frames, spec.intraday_bars, dt.date.fromisoformat(day),
                                        scan_time)
    spy = asof[spy_ticker]
    now = scan_replay_intraday.scan_utc(scan_time)
    return _Day(day, now, asof, spy, scan_run.get_regime(spy), _regimes(spy),
                spec.snapshot_fn(day), opex.current_tier(now), scan_at=scan_time)


def _scan_now(inputs: _Day):
    """The clock the base lane hands `_scan_one`: the scan time under hourly (live passes its
    scan clock, so the forming bar is dropped where live drops it); None under daily."""
    return inputs.now if inputs.scan_at is not None else None
```

In `_base_day`, add `now=_scan_now(inputs)` as the last keyword of the `analyze._scan_one(...)` call:

```python
        items.extend(analyze._scan_one(
            ticker, frame, list(spec.horizons), None, inputs.regime, gates["min_confluence"],
            gates["min_confidence"], rs_cache=rs_cache, spy_df=inputs.spy, breadth=breadth,
            live_prices={}, hard_filters=gates["hard_filters"], opex_tier_today=inputs.tier,
            io=_offline_io(spec), now=_scan_now(inputs))["items"])
```

- [ ] **Step 4: The hourly driver and the lane-continuing entry points**

Replace `_run_lane`, `replay_base_scan` and `replay_extra_short_scan` with:

```python
def _hourly_spec(spec: ReplaySpec, spy_ticker: str, window: tuple[str, str]) -> ReplaySpec:
    """`spec` checked for an hourly run, its snapshot read once per session."""
    bars = spec.intraday_bars
    if bars is None or spy_ticker not in bars:
        raise ValueError(f"hourly cadence needs ReplaySpec.intraday_bars with the "
                         f"{spy_ticker} 15-minute frame")
    if window[0] < _HOURLY_FIRST_DAY:
        raise ValueError(f"hourly scans start on or after {_HOURLY_FIRST_DAY}; "
                         f"the window starts {window[0]}")
    return replace(spec, snapshot_fn=functools.lru_cache(maxsize=1)(spec.snapshot_fn))


def _run_hourly(lane: _Lane, step, frames, window, spec, spy_ticker: str) -> _Lane:
    """One scan per hourly close of each session, strictly before the close."""
    spec = _hourly_spec(spec, spy_ticker, window)
    spy_15m = spec.intraday_bars[spy_ticker]
    for day in decision_dates(frames[spy_ticker], window):
        for scan_time in scan_replay_intraday.scan_times(dt.date.fromisoformat(day), spy_15m):
            step(lane, _scan_inputs(frames, day, scan_time, spy_ticker, spec))
    return lane


def _run_lane(lane: _Lane, step, frames, window, spec) -> _Lane:
    if spec.cadence not in CADENCES:
        raise ValueError(f"unknown replay cadence {spec.cadence!r}; expected one of {CADENCES}")
    spy_ticker = config.MARKET_REGIME_TICKER
    if spec.cadence == "hourly":
        return _run_hourly(lane, step, frames, window, spec, spy_ticker)
    for day in decision_dates(frames[spy_ticker], window):
        step(lane, _day_inputs(frames, day, spy_ticker, spec))
    return lane


def replay_base_scan(frames: dict, window: tuple[str, str], params, *, spec: ReplaySpec,
                     lane: _Lane | None = None) -> _Lane:
    """The base lane only: its alerts never depend on the extra lane's flag. `lane`: a lane
    to continue (restored from a checkpoint); None starts a fresh one."""
    return _run_lane(lane if lane is not None else _Lane(LANE_BASE),
                     lambda lane, inputs: _base_day(lane, inputs, frames, params, spec),
                     frames, window, spec)


def replay_extra_short_scan(frames: dict, window: tuple[str, str], params, *, spec: ReplaySpec,
                            allowed_modes, lane: _Lane | None = None) -> _Lane:
    """The SHORT extra lane: bearish-only, PIT members outside the base lane. `lane`: a lane
    to continue (restored from a checkpoint); None starts a fresh one."""
    allowed = frozenset(allowed_modes)
    unknown = allowed - set(MODES)
    if unknown:
        raise ValueError(f"unknown SHORT mode(s) {sorted(unknown)}; expected {MODES}")
    return _run_lane(
        lane if lane is not None else _Lane(LANE_EXTRA),
        lambda lane, inputs: _extra_day(lane, inputs, frames, params, spec, allowed),
        frames, window, spec)
```

`replay_short_universe` is unchanged: its `spec` carries the cadence to both lanes.

Append to the module docstring, after the "Instrument conventions" bullets:

```text
The hourly cadence (v259, ``ReplaySpec(cadence="hourly", intraday_bars=...)``)
scans each session at the close of every hourly bar before the session close
(``scan_replay_intraday.scan_times``). Every as-of frame is the symbol's rows
dated before D plus the partial bar rebuilt from the 15-minute store up to the
scan time; D's completed row is never read before it exists. The clock is the
scan time in UTC, so the live functions that drop the forming bar
(``completed_frame``, ``align_completed``) drop it here too, and
SIGNAL_CONFIRMATION_SCANS counts hourly scans.
```

- [ ] **Step 5: Run the tests to verify they pass, with the neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_driver.py`
Expected: all pass, `0 failed`.

Then run each of: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py` (the daily golden still matches), `python scripts/dev/testrun.py file tests/backtesting/test_measure_short_universe.py`, `python scripts/dev/testrun.py file tests/scanning/test_gate_rejection_hooks.py` (it AST-walks `scan_replay`, which gained an import), `python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py`.
Expected: each `0 failed`, unchanged.

- [ ] **Step 6: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay.py`
Expected: the gate passes (`_run_lane` 3, `_hourly_spec` 4, `_run_hourly` 3); no syntax error.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py tests/scanning/test_replay_hourly_driver.py
git commit -m "feat(v259): hourly replay driver with scan-time as-of inputs (V259B-6)"
```

### Task V259B-7: Hourly alerts: intraday fill walk, exit time, net R, intraday open-ticker rule

**Model:** opus — every hourly evidence row is born here: which walk scores it, which R it books and how long it blocks its ticker.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (module docstring, imports, `_alert` split into `_alert_row` + `_alert`, new `_alert_hourly` / `_issue`, `_post`, the `_post` calls in `_base_day` and `_extra_day`)
- Create: `tests/scanning/test_replay_hourly_alerts.py`

**Interfaces:**
- Consumes (V259B-3/3b/4): `intraday_walk.walk_intraday(plan, bars_15m, daily, *, day, scan_time, scale_out=True) -> WalkOutcome` (`bars_15m` may be `None`: the walk then hands straight to the daily rows), `WalkOutcome.result / exit_at` (an unfilled order's `exit_at` is the close of the session it died), `intraday_walk.net_r(plan, outcome) -> float | None`. (V259B-5/5b): `ReplayAlert.issued_at / exit_at / r_net`, `_stamp_of`, `_scan_stamp`, `_open_tickers`, `_post(lane, inputs, qualified, frames)`. (V259B-6): the hourly driver, `_Day.scan_at`. Tests reuse part 1's `tests/planning/test_intraday_walk.py` helpers (`D`, `ROW`, `_at`, `_bars`, `_daily`, `_plan`) and V259B-6's `tests/scanning/test_replay_hourly_driver.py` fixture (`market`, `_spec`, `ONE_DAY`).
- Produces (index § Contracts): hourly `ReplayAlert` rows: `issued_at` = the scan stamp, `exit_at` = `_stamp_of(WalkOutcome.exit_at)`, `exit_date` = `exit_at[:10]`, `r_multiple` = the walk's gross `r_total`, `r_net` = `net_r(plan, outcome)` (`None` with no position); `open_until[ticker] = exit_at`. Private: `_post(lane, inputs, qualified, frames, intraday_bars=None)`, `_issue(lane, inputs, item, frames, intraday_bars)`, `_alert_hourly(lane, inputs, item, full, bars_15m)`, `_alert_row(lane, day, item, plan, result, exit_day, **hourly)`. V259B-13's `alert_row` reads these fields.

The rules (Global Constraints "Walk conventions", "Frictions"; § 4.5 corrections 2, 3, 11, 12):
- An hourly alert is scored by `walk_intraday` over the ticker's 15-minute frame and its full daily frame (the same `frames[ticker]` the daily `_alert` walks), `scale_out=True` as the daily replay. A ticker with no 15-minute frame gets `bars_15m=None`, so its walk hands over to the daily rows at once.
- Under `hourly` a ticker stays open until its walk's exit time: a position until the close of the bar or session that closed it, an order that never filled until the close of the session it died (part 1 V259B-3b). This differs on purpose from the `daily` rule, where an untriggered plan blocks nothing after its decision date: a live pending order is an open plan. A walk with no `exit_at` blocks nothing after its scan.
- `daily` rows take the unchanged path: `_issue` sends a scan with no `scan_at` to the existing `_alert` (`simulate_exit`), whose row construction moves into `_alert_row` with identical values. The V259B-5 golden must still match.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_replay_hourly_alerts.py`:

```python
"""v259 Plan B (V259B-7): hourly alerts -- the intraday fill walk, the exit time,
net R and the intraday open-ticker rule. Plans, daily frames and 15-minute bars
come from part 1's walk tests (D = 2024-12-02, a Monday, at daily row 20)."""
import ast
import inspect
from types import SimpleNamespace

import pytest

from swingbot.core.planning.exit_sim import simulate_exit
from swingbot.core.planning.intraday_walk import net_r, walk_intraday
from swingbot.core.scanning import scan_replay
from swingbot.core.scanning.scan_replay_intraday import scan_utc
from swingbot.scan_params import ScanParams
from tests.backtesting.test_pullback_dryup_witness import pin_code_defaults
from tests.planning.test_intraday_walk import D, ROW, _at, _bars, _daily, _plan
from tests.scanning.test_replay_hourly_driver import ONE_DAY, _spec, market  # noqa: F401

DAY = D.isoformat()
STOP_AT_11 = {"11:00": (100.0, 107.0, 94.0, 100.0)}     # stop first on one bar: loss, exit 11:15


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    pin_code_defaults(monkeypatch)


@pytest.fixture
def no_dedup(monkeypatch):
    monkeypatch.setattr(scan_replay.dedup, "dedup_scan_items", lambda items: list(items))


def _inputs(hhmm=None):
    """The `_Day` of D: daily (no scan time) or the hourly scan at `hhmm` New York."""
    if hhmm is None:
        return scan_replay._Day(DAY, scan_replay.decision_now(DAY), {}, None, None, None, None, None)
    scan_at = _at(D, hhmm)
    return scan_replay._Day(DAY, scan_utc(scan_at), {}, None, None, None, None, None,
                            scan_at=scan_at)


def _item(plan, ticker="T"):
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, trend="bullish"), plan=None,
                           plan_v2=plan, all_requirements_met=True,
                           conf=SimpleNamespace(score=1.0), candidate_context=None)


def _stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M")


def test_an_hourly_alert_is_the_intraday_walk_of_its_plan():
    plan, bars, daily = _plan(), _bars(), _daily()
    lane = scan_replay._Lane("base")
    alert = scan_replay._alert_hourly(lane, _inputs("10:30"), _item(plan), daily, bars)
    walk = walk_intraday(plan, bars, daily, day=D, scan_time=_at(D, "10:30"), scale_out=True)
    exit_at = _stamp(walk.exit_at)
    assert (alert.outcome, alert.r_multiple) == (walk.result.outcome, walk.result.r_total)
    assert alert.r_net == pytest.approx(net_r(plan, walk))
    assert (alert.decision_date, alert.issued_at) == (DAY, "2024-12-02T10:30")
    assert (alert.exit_at, alert.exit_date) == (exit_at, exit_at[:10])
    assert (alert.entry, alert.stop, alert.target) == (100.0, 95.0, 106.0)
    assert lane.open_until == {"T": exit_at}


def test_a_stop_out_frees_the_ticker_for_a_later_scan_the_same_day(no_dedup):
    plan, daily, bars = _plan(), _daily(), _bars(overrides=STOP_AT_11)
    lane = scan_replay._Lane("base")
    for hhmm in ("10:30", "11:30"):
        scan_replay._post(lane, _inputs(hhmm), [_item(plan)], {"T": daily}, {"T": bars})
    first, again = lane.alerts
    assert (first.outcome, first.r_multiple, first.exit_at) == ("loss", -1.0, "2024-12-02T11:15")
    assert first.r_net < -1.0                                  # frictions cost the loser more
    assert again.issued_at == "2024-12-02T11:30"
    assert first.arm_trade().key != again.arm_trade().key
    assert lane.excluded == []


def test_a_trade_still_open_blocks_the_next_scan_with_its_time(no_dedup):
    plan, daily, bars = _plan(), _daily(), _bars()
    lane = scan_replay._Lane("base")
    for hhmm in ("10:30", "11:30"):
        scan_replay._post(lane, _inputs(hhmm), [_item(plan)], {"T": daily}, {"T": bars})
    (alert,) = lane.alerts
    assert alert.exit_at > "2024-12-02T11:30"
    assert [(e.reason, e.at) for e in lane.excluded] == [("existing_trade", "2024-12-02T11:30")]


def test_an_order_that_never_fills_holds_the_ticker_until_it_dies(no_dedup):
    plan = _plan(entry_type="stop_entry", trigger_price=103.0)     # quiet bars, flat days: never hit
    daily, bars = _daily(), _bars()
    lane = scan_replay._Lane("base")
    scan_replay._post(lane, _inputs("10:30"), [_item(plan)], {"T": daily}, {"T": bars})
    (alert,) = lane.alerts
    walk = walk_intraday(plan, bars, daily, day=D, scan_time=_at(D, "10:30"))
    assert (alert.outcome, alert.r_net) == ("not_triggered", None)
    assert alert.exit_at == _stamp(walk.exit_at)
    assert alert.exit_at > "2024-12-02T15:30"                    # still live at every later scan of D
    assert scan_replay._open_tickers(lane, _inputs("15:30")) == {"T"}
    assert alert.arm_trade().r_multiple == alert.r_multiple


def test_a_ticker_without_15_minute_bars_walks_the_daily_rows():
    plan, daily = _plan(), _daily()
    alert = scan_replay._alert_hourly(scan_replay._Lane("base"), _inputs("10:30"), _item(plan),
                                      daily, None)
    expected = simulate_exit(daily, ROW, plan, scale_out=True)
    assert (alert.outcome, alert.r_multiple) == (expected.outcome, expected.r_total)
    assert alert.issued_at == "2024-12-02T10:30"


def test_an_hourly_item_without_a_plan_is_excluded_with_the_scan_time(no_dedup):
    lane = scan_replay._Lane("base")
    scan_replay._post(lane, _inputs("13:30"), [_item(None)], {"T": _daily()}, {"T": _bars()})
    assert [(e.stage, e.reason, e.at) for e in lane.excluded] == [
        ("plan", "no_plan_v2", "2024-12-02T13:30")]
    assert lane.alerts == []


def test_the_daily_scan_still_walks_the_daily_rows_only(no_dedup):
    plan, daily = _plan(), _daily()
    lane = scan_replay._Lane("base")
    scan_replay._post(lane, _inputs(), [_item(plan)], {"T": daily},
                      {"T": _bars(overrides=STOP_AT_11)})         # ignored under daily
    (alert,) = lane.alerts
    expected = simulate_exit(daily, ROW, plan, scale_out=True)
    assert (alert.outcome, alert.r_multiple) == (expected.outcome, expected.r_total)
    assert (alert.issued_at, alert.exit_at, alert.r_net) == (None, None, None)
    assert lane.open_until["T"] == alert.exit_date


def test_both_lanes_hand_the_15_minute_source_to_posting():
    tree = ast.parse(inspect.getsource(scan_replay))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and getattr(node.func, "id", None) == "_post"]
    assert len(calls) == 2                                     # _base_day and _extra_day
    assert all(ast.unparse(call.args[4]) == "spec.intraday_bars" for call in calls)


def test_the_base_lane_posts_with_the_15_minute_source(market, monkeypatch):
    frames, bars = market
    seen = []
    monkeypatch.setattr(scan_replay.fetch, "_etf_symbol_of_sector", lambda: {})
    monkeypatch.setattr(scan_replay.analyze, "_scan_one", lambda *a, **k: {"items": []})
    monkeypatch.setattr(scan_replay, "_post",
                        lambda lane, inputs, qualified, frames_, intraday_bars=None:
                        seen.append(intraday_bars))
    scan_replay.replay_base_scan(frames, ONE_DAY, ScanParams.from_config(), spec=_spec(bars))
    assert len(seen) == 6 and all(source is bars for source in seen)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_alerts.py`
Expected: failures: `AttributeError: module 'swingbot.core.scanning.scan_replay' has no attribute '_alert_hourly'`; `_post()` takes 4 positional arguments but 5 were given; the AST test finds four-argument `_post` calls. `test_the_daily_scan_still_walks_the_daily_rows_only` fails only on the five-argument call.

- [ ] **Step 3: Split the row construction out of `_alert`**

In `swingbot/core/scanning/scan_replay.py`, add after `from swingbot.core.marketdata import universe`:

```python
from swingbot.core.planning import intraday_walk
```

Replace `_alert` with:

```python
def _alert_row(lane: _Lane, day: str, item, plan, result, exit_day: str, **hourly) -> ReplayAlert:
    """The replay row of one issued plan; `hourly` carries issued_at, exit_at and r_net."""
    entry = plan.entry_price if plan.entry_price is not None else plan.trigger_price
    return ReplayAlert(
        lane=lane.name, ticker=item.result.ticker, direction=plan.direction, source=plan.source,
        mode=_mode_of(item), decision_date=day, horizon_key=plan.horizon_key, strategy=plan.strategy,
        entry=float(entry), stop=float(plan.stop_loss), target=float(plan.tp1),
        planned_rr=planned_rr(entry, plan.stop_loss, plan.tp1), outcome=result.outcome,
        r_multiple=result.r_total, exit_date=exit_day, **hourly)


def _alert(lane: _Lane, day: str, item, full: pd.DataFrame) -> ReplayAlert | None:
    plan = item.plan_v2
    if plan is None:
        lane.exclude(day, item.result.ticker, _mode_of(item), "plan", "no_plan_v2")
        return None
    index = full.index.get_loc(pd.Timestamp(day))
    result = simulate_exit(full, index, plan, scale_out=True)
    exit_day = day if result.exit_index is None else full.index[result.exit_index].date().isoformat()
    lane.open_until[item.result.ticker] = exit_day
    return _alert_row(lane, day, item, plan, result, exit_day)
```

- [ ] **Step 4: The hourly alert and its dispatch**

Directly after `_alert`, add:

```python
def _alert_hourly(lane: _Lane, inputs: _Day, item, full: pd.DataFrame,
                  bars_15m: pd.DataFrame | None) -> ReplayAlert | None:
    """An hourly scan's alert: the plan fills on the 15-minute bars after the scan, walks the
    rest of D at 15-minute resolution and then the daily rows (intraday_walk); the row books
    R net of frictions, and the ticker stays open until the walk's exit time."""
    plan, stamp = item.plan_v2, _scan_stamp(inputs)
    if plan is None:
        lane.exclude(inputs.day, item.result.ticker, _mode_of(item), "plan", "no_plan_v2", at=stamp)
        return None
    outcome = intraday_walk.walk_intraday(plan, bars_15m, full, day=dt.date.fromisoformat(inputs.day),
                                          scan_time=inputs.scan_at, scale_out=True)
    exit_at = stamp if outcome.exit_at is None else _stamp_of(outcome.exit_at)
    lane.open_until[item.result.ticker] = exit_at
    return _alert_row(lane, inputs.day, item, plan, outcome.result, exit_at[:10],
                      issued_at=stamp, exit_at=exit_at, r_net=intraday_walk.net_r(plan, outcome))


def _issue(lane: _Lane, inputs: _Day, item, frames: dict, intraday_bars) -> ReplayAlert | None:
    """The daily walk for a daily scan, the intraday walk for an hourly one."""
    full = frames[item.result.ticker]
    if inputs.scan_at is None:
        return _alert(lane, inputs.day, item, full)
    return _alert_hourly(lane, inputs, item, full, (intraday_bars or {}).get(item.result.ticker))
```

Replace `_post` with:

```python
def _post(lane: _Lane, inputs: _Day, qualified: list, frames: dict,
          intraday_bars: Mapping | None = None) -> None:
    """Dedup, the live sort, then one open trade per ticker in posting order."""
    deduped = dedup.dedup_scan_items(qualified)
    deduped.sort(key=lambda item: (item.all_requirements_met, item.conf.score), reverse=True)
    for item in deduped:
        if item.result.ticker in _open_tickers(lane, inputs):
            lane.exclude(inputs.day, item.result.ticker, _mode_of(item), "trade_decision",
                         "existing_trade", at=_scan_stamp(inputs))
            continue
        alert = _issue(lane, inputs, item, frames, intraday_bars)
        if alert is not None:
            lane.alerts.append(alert)
```

In `_base_day` and in `_extra_day`, replace the last line with:

```python
    _post(lane, inputs, _qualified(items, context, lane, inputs), frames, spec.intraday_bars)
```

Extend the module docstring's hourly paragraph (added by V259B-6) with:

```text
Under hourly an issued plan is scored by ``intraday_walk.walk_intraday`` (its
fill on the 15-minute bars after the scan, the rest of D at 15-minute
resolution, then the daily rows) and books ``r_net``, R net of frictions. Its
ticker stays open until the walk's exit time: a position until the bar or
session that closed it, an order that never filled until the close of the
session it died. A ticker stopped out at 11:00 may qualify again at 11:30.
```

- [ ] **Step 5: Run the tests to verify they pass, with the neighbours**

Run: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_alerts.py`
Expected: all pass, `0 failed`.

Then run each of: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py` (the daily golden still matches: `_alert_row` builds identical rows), `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_driver.py`, `python scripts/dev/testrun.py file tests/backtesting/test_measure_short_universe.py`, `python scripts/dev/testrun.py file tests/planning/test_intraday_walk.py`.
Expected: each `0 failed`.

- [ ] **Step 6: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile swingbot/core/scanning/scan_replay.py`
Expected: the gate passes (`_alert_hourly` 3, `_issue` 3, `_post` 4); no syntax error. `swingbot/core/scanning` importing `swingbot/core/planning` is the existing direction (`plan_engine` is already imported); planning never imports scanning.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py tests/scanning/test_replay_hourly_alerts.py
git commit -m "feat(v259): hourly replay alerts through the intraday walk, net R, exit-time open rule (V259B-7)"
```

