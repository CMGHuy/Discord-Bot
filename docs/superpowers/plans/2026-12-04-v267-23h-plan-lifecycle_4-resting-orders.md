# v267 — 23h plan lifecycle, part 4: resting orders (V267-10..V267-13)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions (item 8 above all: outlook stop entries rest from issue, every
other stop entry and every v192 waiting-market plan stays RTH-only) are
fixed. This part wires the pure print model of part 2 into the
`PlanManager`: exits booked on an observation (V267-10), the
outside-regular feeder that produces those observations from 1-minute bars
and polls, filters them and counts confirmations (V267-11), the entry legs
and the bracket (V267-12), and Turtle Soup at the 09:30 auction (V267-13).

**How the pieces meet.** Outside `regular` (`ext_phase(now)`, V267-8) every
open plan the feeder handles is stepped once per accepted observation, with
the observation parked in `PlanManager._obs` for the length of that step.
The leg predicates and fill prices (`_stop_hit`, `_stop_fill`,
`_target_hit`, `_target_fill`, the entry helpers of V267-12) read `_obs`:
set means the outside-regular rule (half-tick tolerance, strict-through
limits, bar-open and print gap pricing), `None` means today's rule,
byte-for-byte. Inside `regular`, and always under `SESSION_MODEL=rth`,
`_obs` is never set, so nothing inside regular hours changes.

**Clock constants used by the tests.** Under `23x5` (v266): Sunday
2026-12-06 21:00 ET opens the week (overnight, trade date Monday
2026-12-07); Monday 02:13-02:15 ET is overnight; Monday 09:30-16:00 is
regular; Monday 19:59 is afterhours; Monday 20:30 is pause; Monday 21:01 is
overnight dated Tuesday. Every quote in a test carries a `trade_at` a few
seconds before the poll, so V267-9's `live_print` reads it as live.

# Phase 4 — Resting orders

### Task V267-10: Stop and target booking outside regular

**Model:** opus — rewrites how every outside-regular exit is priced inside `_step_active` (complexity 21) and `_step_partial`; a slip books money that never traded.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` (imports; `PlanManager.__init__` gains `self._obs`; new `_stop_hit`, `_stop_fill`, `_target_hit`, `_target_fill`, `_limit_continuous`, `_book_print`; `_step_active` :1435-1508, `_step_partial` :1575-1630, `_close_runner` :1712-1733 call them)
- Modify: `tests/planning/test_plan_manager_fills.py` (pin the inside-regular shortcut under both session models)
- Test: `tests/planning/test_plan_manager_ext_exits.py` (create; suite `planning-plans`)

**Interfaces:**
- Consumes:
  - V267-3: `TradePlanV2.exit_print: dict | None`, `TradePlanV2.ext_eligible: bool | None`.
  - V267-5: `fills.stop_reached(price, stop, direction)`, `fills.limit_through(price, level, side)` (`swingbot/core/backtesting/instrument/fills.py`).
  - V267-6/V267-7: `ext_prints.PrintObs` (`.to_doc()`, `.half_spread`), `ext_prints.stop_fill_price(obs, stop, direction)`, `ext_prints.limit_fill_price(obs, level, side, continuous)`, `MINUTE_SOURCE`, `POLL_SOURCE`.
  - V267-8: `plan_manager.ext_phase(now=None) -> bool`, `plan_manager.resting_model(plan) -> bool`.
  - V267-9: `plan_manager.bucket_day(now=None) -> str`; `PlanManager._last_seen: dict[str, tuple[str, float]]` keyed `(bucket_day, price)`; `PlanManager._continuous(plan, stop, now)` (still today's rule, on `bucket_day`).
- Produces (consumed by V267-11, V267-12, V267-15):
  - `PlanManager._obs: PrintObs | None` — `None` except while the feeder (V267-11) steps one observation.
  - `PlanManager._stop_hit(plan, price, stop, now=None) -> bool` — `_obs` None: today's touch (`price <= stop` bullish, `>=` bearish); set: `fills.stop_reached(price, stop, plan.direction)`. `now` is unused, kept so every leg predicate has one call shape.
  - `PlanManager._stop_fill(plan, price, stop, now=None) -> float` — `_obs` None: `poll_stop_fill(price, stop, self._continuous(plan, stop, now))` (today); set: `ext_prints.stop_fill_price(self._obs, stop, plan.direction)`. No at-stop shortcut outside regular.
  - `PlanManager._target_hit(plan, price, level, now=None) -> bool` — `ext_phase(now) and not resting_model(plan)` → `False` (targets rest 23h only for resting plans); `_obs` None: today's touch; set: `fills.limit_through(price, level, "sell" if bullish else "buy")`.
  - `PlanManager._target_fill(plan, price, level, now=None) -> float` — `_obs` None: `price` (today); set: `ext_prints.limit_fill_price(self._obs, level, side, self._limit_continuous(plan, level, side, now))`. (The ledger's three-argument form still works: `now` is an optional trailing argument.)
  - `PlanManager._limit_continuous(plan, level, side, now=None) -> bool` — the last watched print is in this `bucket_day(now)` and on the safe side of `level` (`side == "sell"`: below it; `"buy"`: above it). V267-12 reuses it for the entry limit.
  - `PlanManager._book_print(plan, leg, *, closing) -> dict` — with `_obs` set: puts `leg["half_spread"]` when the observation carries one, sets `plan.exit_print = obs.to_doc()` when `closing`, returns `{"print": obs.to_doc()}`; with `_obs` None returns `{}` and touches nothing. Called before the persist, so the leg and the plan reach the store stamped.
  - Exit events (`closed`, `tp1_partial`) carry `detail["print"]` when booked from an observation.

**Rules this task fixes (spec § 1, § 2; Global Constraints "Leg rules", "Fill prices").**
The stop of every ACTIVE/PARTIAL plan is evaluated outside regular; targets
only for a resting plan. A stop books the stop when the crossing bar opened
on the safe side, the bar's open when it opened beyond, the observed print
for a poll observation — never better than the stop, so a gap books below
−1R. A target is a sell (long) or buy (short) limit: it needs a print
strictly through it, and fills at the level, or at the better print when the
poll is the first of its trade date or follows a print already past the
level. Per-leg `r` keeps today's formula (`risk = abs(entry - stop_loss)`).
The runner stop inside regular keeps booking `price`, as today; only with an
observation does it use `_stop_fill`.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_plan_manager_ext_exits.py`

```python
"""v267 § 1/§ 2: stops and targets booked on an observation outside regular."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning.ext_prints import MINUTE_SOURCE, POLL_SOURCE, PrintObs
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_manager import PlanManager, bucket_day
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active

OVERNIGHT = dt.datetime(2026, 12, 7, 2, 14, tzinfo=US_MARKET_TZ)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)


def _obs(price, *, bar_open=None, half_spread=None):
    return PrintObs(price=price, at=OVERNIGHT.isoformat(),
                    source=MINUTE_SOURCE if bar_open is not None else POLL_SOURCE,
                    sampled=bar_open is None, bar_open=bar_open,
                    quote_age_s=None, half_spread=half_spread)


def _mgr(plan):
    store = PlanStore()
    store.add(plan)
    return store, PlanManager(store, lambda ticker: 0.0)


def _feed(store, mgr, obs, now=OVERNIGHT):
    plan = store.get("p1")
    mgr._obs = obs
    try:
        return mgr._step(plan, obs.price, now)
    finally:
        mgr._obs = None


def _partial(**kw):
    plan = _active(tp2=120.0, **kw)
    plan.legs_realized.append({"fraction": 0.5, "exit_price": 110.0, "r": 2.0,
                               "reason": "tp1", "closed_at": "t1"})
    plan.working_stop = 103.0
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1_partial", at="t1")
    return plan


def test_the_feeder_slot_starts_empty():
    assert _mgr(_active())[1]._obs is None


def test_a_bar_that_opened_beyond_the_stop_books_its_open():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(85.0, bar_open=86.0))
    assert [e.transition for e in events] == ["closed"]
    assert events[0].detail["exit_price"] == 86.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-2.8)     # below -1R


def test_a_bar_crossing_from_the_safe_side_books_the_stop():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(94.0, bar_open=96.0))
    assert events[0].detail["exit_price"] == 95.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.0)


def test_polls_above_then_a_print_three_atr_below_book_the_print():
    """poll_stop_fill regression: a safe-side poll does not make the next one continuous."""
    store, mgr = _mgr(_active())
    mgr._last_seen["p1"] = (bucket_day(OVERNIGHT), 99.0)
    events = _feed(store, mgr, _obs(85.0))
    assert events[0].detail["exit_price"] == 85.0
    assert store.get("p1").status == PlanStatus.CLOSED


@pytest.mark.parametrize("price, closes", [(95.004, True), (95.006, False)])
def test_float_noise_within_half_a_tick_counts_as_the_stop(price, closes):
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(price))
    assert ([e.transition for e in events] == ["closed"]) is closes
    if closes:
        assert events[0].detail["exit_price"] == 95.0


def test_a_short_stop_gap_books_the_bar_open():
    plan = _plan(entry_type="market", direction="bearish", trigger_price=100.0,
                 entry_price=100.0, stop_loss=105.0, tp1=90.0)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    store, mgr = _mgr(plan)
    events = _feed(store, mgr, _obs(112.0, bar_open=111.0))
    assert events[0].detail["exit_price"] == 111.0


@pytest.mark.parametrize("price", [110.0, 110.004])
def test_a_resting_target_touch_is_not_a_fill(price):
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _feed(store, mgr, _obs(price))
    assert "tp1_partial" not in [e.transition for e in events]
    assert store.get("p1").legs_realized == []


def test_a_target_print_after_a_safe_side_print_fills_at_the_level():
    store, mgr = _mgr(_active(ext_eligible=True))
    mgr._last_seen["p1"] = (bucket_day(OVERNIGHT), 109.0)
    events = _feed(store, mgr, _obs(110.4))
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 110.0


def test_the_first_target_print_of_the_trade_date_fills_at_the_better_print():
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _feed(store, mgr, _obs(110.4))
    assert events[0].detail["exit_price"] == 110.4


def test_a_non_resting_plan_target_does_not_fill_outside_regular():
    store, mgr = _mgr(_active())                  # ext_eligible None: EXT_ENTRIES=off rules
    events = _feed(store, mgr, _obs(112.0))
    assert "tp1_partial" not in [e.transition for e in events]
    assert store.get("p1").legs_realized == []


def test_the_exit_event_leg_and_plan_carry_the_print():
    store, mgr = _mgr(_active())
    obs = _obs(85.0, half_spread=0.02)
    events = _feed(store, mgr, obs)
    assert events[0].detail["print"] == obs.to_doc()
    assert events[0].detail["leg"]["half_spread"] == 0.02
    assert store.get("p1").exit_print == obs.to_doc()


def test_a_tp1_partial_carries_the_print_but_writes_no_exit_print():
    store, mgr = _mgr(_active(ext_eligible=True))
    obs = _obs(110.4, half_spread=0.03)
    events = _feed(store, mgr, obs)
    assert events[0].detail["print"] == obs.to_doc()
    assert store.get("p1").legs_realized[0]["half_spread"] == 0.03
    assert store.get("p1").exit_print is None


def test_an_unquoted_observation_adds_no_half_spread():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(85.0, bar_open=86.0))
    assert "half_spread" not in events[0].detail["leg"]


def test_a_runner_stop_gap_books_the_bar_open():
    store, mgr = _mgr(_partial())
    events = _feed(store, mgr, _obs(100.0, bar_open=101.0))
    assert events[-1].transition == "closed"
    assert events[-1].detail["exit_price"] == 101.0
    assert store.get("p1").exit_print == _obs(100.0, bar_open=101.0).to_doc()


def test_a_runner_tp2_needs_a_print_through_and_fills_at_the_first_print():
    store, mgr = _mgr(_partial(ext_eligible=True))
    assert _feed(store, mgr, _obs(120.0)) == []
    events = _feed(store, mgr, _obs(120.5))
    assert events[-1].detail["reason"] == "tp1_runner_tp2"
    assert events[-1].detail["exit_price"] == 120.5


def test_without_an_observation_the_regular_rules_are_unchanged():
    store, mgr = _mgr(_active(ext_eligible=True))
    noon = dt.datetime(2026, 12, 7, 12, 0, tzinfo=US_MARKET_TZ)
    events = mgr._step(store.get("p1"), 110.0, noon)          # a touch fills TP1 in regular
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 110.0
    assert "print" not in events[0].detail
```

- [ ] **Step 2: Add the inside-regular pin** to `tests/planning/test_plan_manager_fills.py`

Keep every existing test (`test_poll_stop_fill_clamps_when_continuous`
stays: the shortcut is still today's rule inside regular). Append:

```python
@pytest.mark.parametrize("model", ["23x5", "rth"])
def test_the_regular_session_shortcut_is_unchanged_under_both_models(tmp_path, monkeypatch, model):
    """v267: the at-stop shortcut is replaced outside regular only."""
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    store, mgr = _env(tmp_path, [99.0, 94.2])
    assert mgr.poll(now=DAY1_OPEN) == []
    events = mgr.poll(now=DAY1_NOON)
    assert events[0].detail["exit_price"] == 95.0
    assert "print" not in events[0].detail
    assert store.get("p1").exit_print is None
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_exits.py`
Expected: FAIL — `AttributeError: 'PlanManager' object has no attribute '_obs'`.

- [ ] **Step 4: Implement in `swingbot/core/planning/plan_manager.py`**

Imports: `from swingbot.core.backtesting.instrument import fills` and
`from swingbot.core.planning import ext_prints` (neither imports
`plan_manager`). In `__init__`, after `self._last_seen`:

```python
        # v267 V267-10: the observation the feeder (V267-11) is stepping, or None.
        # None = today's rules byte-for-byte; set = the outside-regular rules.
        self._obs: ext_prints.PrintObs | None = None
```

The six methods, next to `_continuous` (signatures and rules from the
Interfaces block; bodies are one branch each):

```python
    def _stop_hit(self, plan, price: float, stop: float, now=None) -> bool:
        if self._obs is None:
            return price <= stop if plan.direction == "bullish" else price >= stop
        return fills.stop_reached(price, stop, plan.direction)

    def _stop_fill(self, plan, price: float, stop: float, now=None) -> float:
        if self._obs is None:
            return poll_stop_fill(price, stop, self._continuous(plan, stop, now))
        return ext_prints.stop_fill_price(self._obs, stop, plan.direction)

    def _target_hit(self, plan, price: float, level: float, now=None) -> bool:
        if ext_phase(now) and not resting_model(plan):
            return False
        if self._obs is None:
            return price >= level if plan.direction == "bullish" else price <= level
        return fills.limit_through(price, level, _exit_side(plan))

    def _target_fill(self, plan, price: float, level: float, now=None) -> float:
        if self._obs is None:
            return price
        side = _exit_side(plan)
        return ext_prints.limit_fill_price(self._obs, level, side,
                                           self._limit_continuous(plan, level, side, now))

    def _limit_continuous(self, plan, level: float, side: str, now=None) -> bool:
        seen = self._last_seen.get(plan.plan_id)
        if seen is None or seen[0] != bucket_day(now):
            return False
        return seen[1] < level if side == "sell" else seen[1] > level
```

Module-level helper beside `_opens_beyond_tp1`:
`def _exit_side(plan) -> str: return "sell" if plan.direction == "bullish" else "buy"`
(a long exits by selling). `_book_print` follows the Interfaces block.

Rewire the three exit sites (no other line of the methods changes):

- `_step_active`: `hit_stop = self._stop_hit(plan, price, stop, now)`;
  `fill = self._stop_fill(plan, price, stop, now)`; after the `leg` dict,
  `stamp = self._book_print(plan, leg, closing=True)` before
  `_persist_terminal`, and `**stamp` in the `closed` event detail. TP1:
  `hit_tp1 = self._target_hit(plan, price, plan.tp1, now)`;
  `fill = self._target_fill(plan, price, plan.tp1, now)` (the old comment
  about the observed price stays true inside regular; add "outside regular
  the limit-or-better rule, V267-10"); `stamp = self._book_print(plan, leg,
  closing=False)` before `plan.legs_realized.append(leg)`; the event detail
  becomes `{**leg, **stamp}`. The stall-exit and break-even blocks are
  untouched. Complexity drops from 21 (two ternaries leave).
- `_step_partial`: `hit_stop = self._stop_hit(plan, price, stop, now)`, the
  runner close passes
  `price if self._obs is None else self._stop_fill(plan, price, stop, now)`;
  `hit_tp2 = self._target_hit(plan, price, plan.tp2, now)` and the TP2 close
  passes `self._target_fill(plan, price, plan.tp2, now)`.
- `_close_runner`: `stamp = self._book_print(plan, leg, closing=True)` right
  after the `leg` dict (before `legs_realized.append`), `**stamp` in the
  event detail.

- [ ] **Step 5: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_exits.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_fills.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_active.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each file; the gate reports no
regression (`_step_active` below 21, `_step_partial` ≤ 11).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/plan_manager.py tests/planning/test_plan_manager_ext_exits.py tests/planning/test_plan_manager_fills.py
git commit -m "feat(v267): book stops and targets on an observation outside regular (V267-10)"
```

### Task V267-11: Outside-regular feeder: minute bars, filter, confirmation

**Model:** opus — new control flow between the poll and the state machine: ordering, the filter and the confirmation count decide whether real money is booked overnight.

**Files:**
- Create: `swingbot/core/planning/ext_feed.py`
- Modify: `swingbot/core/planning/plan_manager.py` (`class PlanManager(ExtFeedMixin)`; `__init__` gains `minute_bars_fn=None` and three dicts; `poll` keeps the quote map; `_step_safely` tries the feeder first and advances the poll cursor; `_manager()` wires the Alpaca reader; new `_minute_bars_since`, `_poll_clock`, `overnight_feed_status`)
- Test: `tests/planning/test_plan_manager_ext_feed.py` (create; suite `planning-plans`)

**Interfaces:**
- Consumes:
  - V267-1: `router.minute_bars_since(ticker: str, since: datetime, now: datetime) -> pd.DataFrame | None` (lowercase `open..volume`, tz-aware UTC index; None when uncovered or lagging past 120 s).
  - V267-6/V267-7: `ext_prints.quote_verdict(price, quote, now, r_dollars) -> str`, `ACCEPT`, `CONFIRM`, `REJECT_NBBO`, `confirm_step(count, beyond) -> tuple[int, bool]`, `bar_observations(bars, direction)`, `poll_observation(price, at, quote, now)`, `MINUTE_SOURCE`.
  - V267-8: `plan_manager.ext_phase(now=None)`; the poll gate on `is_market_live` (nothing polls in `pause`/`closed`).
  - V267-10: `PlanManager._obs`, `_stop_hit`, `_target_hit`, `_active_stop` (existing), `_step` (existing).
- Produces (consumed by V267-12, V267-20):
  - `ext_feed.STOP = "stop"`, `TARGET = "target"`, `ENTRY = "entry"` (leg keys).
  - `class ExtFeedMixin` with `_feed_ext(self, plan, price, now) -> list[PlanEvent] | None` (None = the feeder does not take this plan, step it as today), `_ext_observations(self, plan, price, now) -> list[PrintObs]`, `_crossed_legs(self, plan, price, now) -> set[str]`, plus the private `_fed`, `_minute_bars`, `_leg_levels`, `_feed_one`, `_admitted`, `_confirmed`, `_reset_legs`, `_step_obs`. V267-12 extends `_fed`, `_leg_levels`/`_crossed_legs` and `_step_obs` in this file.
  - `PlanManager.__init__(..., minute_bars_fn=None)` — `(ticker, since, now) -> DataFrame | None`; `_manager()` passes `_minute_bars_since`.
  - `PlanManager._ext_hits: dict[tuple[str, str], int]` (`(plan_id, leg)` → consecutive observations beyond), `PlanManager._last_poll_at: dict[str, datetime]` (the bars cursor, every poll), `PlanManager._quotes: dict[str, QuoteDetail]` (this poll's quote map).
  - `plan_manager.overnight_feed_status() -> dict` — `{"quotes": bool | None, "minute_bars": bool | None, "at": str | None}`, this process's last outside-regular read; None before the first one. Backed by `ext_feed.feed_status()`.

**Rules this task fixes (spec § 2, § 7; index Handoff interpretations).**
Outside `regular`, a fed plan (ACTIVE or PARTIAL, not v192-waiting) is
evaluated against the bars since its previous poll, then the poll print, in
time order; each bar gives its adverse extreme before its favourable one,
so a bar touching both legs books the stop. An observation that crosses a
leg counts when the quote verdict is `ACCEPT`; `REJECT_NBBO` is logged and
skipped; without a usable quote (`CONFIRM`) it counts on the second
consecutive observation beyond that leg (`confirm_step`), and that second
observation is the one booked. An observation crossing nothing resets the
counts and is stepped only when it is the poll print (`sampled`), so
break-even, the chandelier, windows and invalidation still run once per
poll. Bars are checked against the poll's quote (Handoff interpretation).
The first poll after a restart reads no bars and has no counts (Review
Focus 4). With no bars the poll print alone is used and every booking it
makes is `sampled` (Review Focus 2).

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_plan_manager_ext_feed.py`

```python
"""v267 § 2: the outside-regular feeder -- minute bars, print filter, confirmation."""
from __future__ import annotations

import datetime as dt
import logging

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.market.strategy_types import TURTLE_SOUP
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import ext_feed
from swingbot.core.planning.ext_prints import MINUTE_SOURCE
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_manager import (PlanManager, QuotePrices,
                                                 overnight_feed_status)
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active


def _et(day, hh, mm, ss=0):
    return dt.datetime(2026, 12, day, hh, mm, ss, tzinfo=US_MARKET_TZ)


T1, T2, T3 = _et(7, 2, 13), _et(7, 2, 14), _et(7, 2, 15)          # Monday overnight


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


class _Tape:
    """The poll's price and quote (set before each poll) and the minute bars served."""

    def __init__(self):
        self.price, self.quote, self.bars, self.calls = None, None, [], []

    def batch(self, tickers):
        return QuotePrices({"AAPL": self.price}, {"AAPL": self.quote})

    def minute_bars(self, ticker, since, now):
        self.calls.append((since, now))
        return self.bars.pop(0) if self.bars else None

    def at(self, price, now, bid=None, ask=None):
        stamp = now - dt.timedelta(seconds=5)
        self.price = price
        self.quote = QuoteDetail("AAPL", price, stamp, bid, ask,
                                 None if bid is None else stamp, "alpaca")
        return now


def _bars(*rows):
    """rows: (ET timestamp, open, high, low, close)."""
    index = pd.DatetimeIndex([r[0] for r in rows]).tz_convert("UTC")
    frame = pd.DataFrame([r[1:] for r in rows], index=index,
                         columns=["open", "high", "low", "close"])
    return frame.assign(volume=100.0)


def _env(plan=None):
    tape, store = _Tape(), PlanStore()
    store.add(plan or _active())
    return tape, store, PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                                    minute_bars_fn=tape.minute_bars)


def _tr(events):
    return [e.transition for e in events if e.transition != "near_stop"]


def test_a_quoted_print_three_atr_through_the_stop_books_below_minus_one_r():
    tape, store, mgr = _env()
    assert _tr(mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))) == []
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 85.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-3.0)
    assert events[0].detail["print"]["source"] == "alpaca"
    assert events[0].detail["print"]["sampled"] is True


def test_a_bad_print_outside_the_widened_nbbo_is_ignored_and_logged(caplog):
    caplog.set_level(logging.INFO, logger="swingbot.core.planning.ext_feed")
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.at(85.0, T2)
    tape.quote = QuoteDetail("AAPL", 85.0, T2, 98.9, 99.1, T2, "alpaca")
    assert _tr(mgr.poll(now=T2)) == []
    assert store.get("p1").status == PlanStatus.ACTIVE
    assert "outside_nbbo" in caplog.text


def test_without_quotes_one_poll_beyond_the_stop_does_not_fill_two_do():
    tape, store, mgr = _env()
    assert _tr(mgr.poll(now=tape.at(94.0, T1))) == []
    events = mgr.poll(now=tape.at(93.5, T2))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 93.5            # the second confirming print


def test_a_poll_back_on_the_safe_side_resets_the_count():
    tape, store, mgr = _env()
    for price, now in ((94.0, T1), (96.0, T2), (94.0, T3)):
        assert _tr(mgr.poll(now=tape.at(price, now))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_restart_resets_confirmation():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(94.0, T1))
    fresh = PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                        minute_bars_fn=tape.minute_bars)
    assert _tr(fresh.poll(now=tape.at(94.0, T2))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_a_minute_bar_dipping_through_the_stop_between_polls_closes_at_the_stop():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [_bars((_et(7, 2, 13, 30), 95.6, 95.8, 94.9, 95.5))]
    events = mgr.poll(now=tape.at(95.3, T2, 95.2, 95.4))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 95.0            # bar opened on the safe side
    assert events[0].detail["print"]["source"] == MINUTE_SOURCE
    assert events[0].detail["print"]["sampled"] is False
    assert tape.calls == [(T1, T2)]


def test_one_bar_touching_stop_and_target_books_the_stop():
    plan = _plan(entry_type="market", trigger_price=100.0, entry_price=100.0,
                 stop_loss=99.0, tp1=101.0, ext_eligible=True)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    tape, store, mgr = _env(plan)
    mgr.poll(now=tape.at(100.0, T1, 99.0, 101.0))
    tape.bars = [_bars((_et(7, 2, 13, 30), 100.0, 101.05, 98.95, 100.0))]
    events = mgr.poll(now=tape.at(100.0, T2, 99.0, 101.0))
    assert _tr(events) == ["closed"]
    assert events[0].detail["reason"] == "loss"
    assert store.get("p1").legs_realized == []                 # no TP1 leg booked


def test_uncovered_bars_fall_back_to_sampled():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))        # minute_bars -> None
    assert events[0].detail["print"]["sampled"] is True


def test_the_first_poll_after_a_restart_reads_no_bars():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    assert tape.calls == []


def test_pause_has_no_fills_and_the_reopen_print_is_a_gap():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 19, 59), 98.9, 99.1))
    assert _tr(mgr.poll(now=tape.at(90.0, _et(7, 20, 30), 89.9, 90.1))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE
    events = mgr.poll(now=tape.at(90.0, _et(7, 21, 1), 89.9, 90.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 90.0


def test_the_stop_of_a_turtle_soup_plan_rests_overnight():
    tape, store, mgr = _env(_active(strategy=TURTLE_SOUP))
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(90.0, T2, 89.9, 90.1))
    assert events[0].detail["exit_price"] == 90.0


def test_inside_regular_the_feeder_stays_out():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 9, 35), 98.9, 99.1))
    events = mgr.poll(now=tape.at(94.2, _et(7, 12, 0), 94.1, 94.3))
    assert events[0].detail["exit_price"] == 95.0           # today's at-stop shortcut
    assert "print" not in events[0].detail
    assert tape.calls == []


def test_the_rth_model_never_feeds(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 16, 30)))
    events = mgr.poll(now=tape.at(94.2, _et(7, 16, 45)))
    assert events[0].detail["exit_price"] == 95.0
    assert tape.calls == []


def test_overnight_feed_status_reports_the_last_read(monkeypatch):
    monkeypatch.setattr(ext_feed, "_FEED_STATUS",
                        {"quotes": None, "minute_bars": None, "at": None})
    assert overnight_feed_status() == {"quotes": None, "minute_bars": None, "at": None}
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    assert overnight_feed_status() == {"quotes": True, "minute_bars": None,
                                       "at": T1.isoformat()}
    tape.bars = [_bars((_et(7, 2, 13, 30), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))
    assert overnight_feed_status()["minute_bars"] is True
    mgr.poll(now=tape.at(99.0, T3))
    assert overnight_feed_status() == {"quotes": False, "minute_bars": False,
                                       "at": T3.isoformat()}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_feed.py`
Expected: FAIL — `ImportError: cannot import name 'ext_feed'`.

- [ ] **Step 3: Create `swingbot/core/planning/ext_feed.py`**

Module docstring: the Rules paragraph above, in three sentences. Imports:
`logging`, `from swingbot.core.planning import ext_prints, gap_reclaim`,
`from swingbot.core.planning.plan_engine import runner_floor`,
`from swingbot.core.planning.plan_types import PlanStatus` (none imports
`plan_manager`; `ext_phase` is imported inside `_feed_ext`, because
`plan_manager` imports this module). The order and the gating are the
algorithm, so they are given:

```python
STOP, TARGET, ENTRY = "stop", "target", "entry"
_FED = frozenset({PlanStatus.ACTIVE, PlanStatus.PARTIAL})
_OPEN = frozenset({PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL})
_FEED_STATUS: dict = {"quotes": None, "minute_bars": None, "at": None}


def feed_status() -> dict:
    return dict(_FEED_STATUS)


def _planned_risk(plan) -> float:
    return abs(plan.trigger_price - plan.stop_loss)


class ExtFeedMixin:
    def _feed_ext(self, plan, price, now):
        from swingbot.core.planning.plan_manager import ext_phase
        if not ext_phase(now) or not self._fed(plan):
            return None
        quote, events = self._quotes.get(plan.ticker), []
        for obs in self._ext_observations(plan, price, now):
            if plan.status not in _OPEN:
                break
            events.extend(self._feed_one(plan, obs, quote, now))
        return events

    def _fed(self, plan) -> bool:
        return plan.status in _FED and not gap_reclaim.waits_for_open(plan)

    def _feed_one(self, plan, obs, quote, now):
        self._obs = obs
        try:
            crossed = self._crossed_legs(plan, obs.price, now)
            self._reset_legs(plan.plan_id, keep=crossed)
            if not crossed:
                return self._step_obs(plan, obs, now) if obs.sampled else []
            if not self._admitted(plan, obs, quote, crossed, now):
                return []
            self._reset_legs(plan.plan_id, keep=set())
            return self._step_obs(plan, obs, now)
        finally:
            self._obs = None

    def _step_obs(self, plan, obs, now):
        return self._step(plan, obs.price, now)
```

The rest, each a few lines:

- `_ext_observations(plan, price, now)`: `quote = self._quotes.get(plan.ticker)`;
  `bars = self._minute_bars(plan, now)`; record
  `_FEED_STATUS.update(quotes=ext_prints.quote_verdict(price, quote, now, 0.0) != ext_prints.CONFIRM, at=now.isoformat())`;
  `at = quote.trade_at.isoformat()` when the quote has a `trade_at`, else
  `now.isoformat()`; return
  `ext_prints.bar_observations(bars, plan.direction) + [ext_prints.poll_observation(price, at, quote, now)]`.
- **Bar cursor (index Handoff 14):** `router.minute_bars_since` returns
  completed bars only. Keep `self._last_bar: dict[str, datetime]` (start of the
  newest bar consumed per plan). `since` below is
  `self._last_bar.get(plan.plan_id)`, else the last poll time minus 1 minute;
  after a non-empty read set `_last_bar[plan.plan_id]` to the frame's last
  index. Test that a bar straddling the previous poll is evaluated once, on the
  next poll, and never twice.
- `_minute_bars(plan, now)`: `since` as above (no last poll time → `since` is None);
  None when `since` is None or `self.minute_bars_fn` is None (status left
  as is); otherwise call it, a raised exception → `log.debug(...)` and None;
  set `_FEED_STATUS["minute_bars"] = bars is not None and not bars.empty`.
- `_leg_levels(plan, now) -> dict`: ACTIVE →
  `{STOP: self._active_stop(plan, now)[0], TARGET: plan.tp1}`; PARTIAL →
  `{STOP: plan.working_stop if not None else runner_floor(plan.entry_price, plan.tp1), TARGET: plan.tp2}`;
  else `{}`.
- `_crossed_legs(plan, price, now)`: from `_leg_levels`, add `STOP` when the
  level is not None and `self._stop_hit(plan, price, level, now)`, `TARGET`
  when not None and `self._target_hit(plan, price, level, now)`.
- `_admitted(plan, obs, quote, crossed, now)`: verdict
  `ext_prints.quote_verdict(obs.price, quote, now, _planned_risk(plan))`;
  `ACCEPT` → True; `REJECT_NBBO` →
  `log.info("plan %s (%s): %s print %.4f at %s ignored (%s)", plan.plan_id, plan.ticker, obs.source, obs.price, obs.at, verdict)`
  and False; `CONFIRM` → `self._confirmed(plan.plan_id, crossed)`.
- `_confirmed(plan_id, crossed)`: for each leg,
  `count, done = ext_prints.confirm_step(self._ext_hits.get((plan_id, leg), 0), True)`,
  store the count; True when any leg is done.
- `_reset_legs(plan_id, *, keep)`: delete every `(plan_id, leg)` key whose
  leg is not in `keep`.

- [ ] **Step 4: Wire it into `swingbot/core/planning/plan_manager.py`**

- `from swingbot.core.planning import ext_feed` and
  `from swingbot.core.planning.ext_feed import ExtFeedMixin`;
  `class PlanManager(ExtFeedMixin):`.
- `__init__(..., hourly_frame_fn=None, minute_bars_fn=None)`: store
  `self.minute_bars_fn`; `self._ext_hits: dict[tuple[str, str], int] = {}`,
  `self._last_poll_at: dict[str, datetime] = {}`, `self._quotes: dict = {}`
  (comment: in memory on purpose, a restart means unknown continuity).
- `poll`: right after `details = getattr(prices, "details", {})` add
  `self._quotes = details`. No other line of `poll` changes (complexity 19
  stays).
- `_step_safely`: the `try` body becomes
  `events = self._feed_ext(plan, price, now)` then
  `return self._step(plan, price, now) if events is None else events`, and
  a `finally: self._last_poll_at[plan.plan_id] = _poll_clock(now)` closes
  the `try` (the cursor moves on every poll, inside regular too, so the
  first outside-regular read never replays regular-session bars).
- Module level: `def _poll_clock(now) -> datetime` (`now`, or
  `datetime.now(timezone.utc)` when None);
  `def _minute_bars_since(ticker, since, now)` importing
  `swingbot.core.marketdata.providers.router` inside and returning
  `router.minute_bars_since(ticker, since, now)`;
  `def overnight_feed_status() -> dict: return ext_feed.feed_status()`
  (docstring: the bot process's last outside-regular read). `_manager()`
  passes `minute_bars_fn=_minute_bars_since`.

- [ ] **Step 5: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_feed.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_exits.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_poll_window.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_shared_quote.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each; no complexity regression
(`poll` 19, `_step_safely` unchanged count).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/ext_feed.py swingbot/core/planning/plan_manager.py tests/planning/test_plan_manager_ext_feed.py
git commit -m "feat(v267): outside-regular feeder with minute bars and the print filter (V267-11)"
```

### Task V267-12: Entry legs outside regular: resting limit, gap fill, bracket

**Model:** opus — entry fills decide which trades exist at all; the bracket path deliberately bypasses the risk-cap cancel, and the outlook exemption must not leak to other stop entries.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` (`_step_pending` :1188-1224, `_step_limit` :1226-1258, `_fill_pending` :1260-1273; new `_stop_entry`, `_stop_entry_crossed`, `_stop_entry_fill`, `_entry_hit`, `_resting_limit`, `_limit_cancel`, module helpers `_entry_side`, `_mirror`)
- Modify: `swingbot/core/planning/ext_feed.py` (created by V267-11: `_fed`, `_feed_ext`, `_leg_levels`, `_crossed_legs`, `_step_obs`; new `_rests_entry`)
- Test: `tests/planning/test_plan_manager_ext_entries.py` (create; suite `planning-plans`)

**Interfaces:**
- Consumes:
  - V267-10: `PlanManager._obs`, `_limit_continuous(plan, level, side, now)`, `_stop_hit`, `_stop_fill`.
  - V267-11: `ExtFeedMixin` and its helpers, `ext_feed.ENTRY`, `PlanManager._quotes`, the `_Tape`, `_bars`, `_et`, `_tr` test helpers in `tests/planning/test_plan_manager_ext_feed.py`.
  - V267-8: `plan_manager.resting_model(plan)` (imported inside `ext_feed._rests_entry`: `plan_manager` imports `ext_feed`).
  - V267-3: `TradePlanV2.fill_print: dict | None`, `ext_eligible`.
  - Existing: `tracking.origin.NEXT_SESSION` (outlook origin, `plan.origin`), `lifecycle.at_or_beyond_stop`, `limit_cancelled`, `limit_hit`.
- Produces (consumed by V267-14, V267-15):
  - `PlanManager._fill_pending(plan, fill, price, reason, *, cap_check: bool = True) -> list[PlanEvent]` — `cap_check=False` skips the stop-ceiling cancel (the bracket only); with `_obs` set the `filled` event carries `detail["print"] = obs.to_doc()` and `plan.fill_print` is set to it before the persist.
  - `PlanManager._step_limit(plan, price, now=None)` — `_obs` None: today's body unchanged; set: `_resting_limit(plan, price, now)`.
  - `PlanManager._entry_hit(plan, price) -> bool` — the feeder's entry predicate: a limit plan `fills.limit_through(price, plan.trigger_price, _entry_side(plan))`, any other plan `_stop_entry_crossed(plan, price)`.
  - `ext_feed.ExtFeedMixin._rests_entry(plan) -> bool` — `resting_model(plan)` and (`entry_type == "limit"` or (`entry_type != "market"` and `plan.origin == NEXT_SESSION`)).
  - Feeder: a PENDING plan outside regular is fed when `_rests_entry`, else gets `[]` (its entry stage steps only in regular); a v192 waiting plan is never fed. After a PENDING→ACTIVE step the same observation is stepped again (bracket).

**Rules this task fixes (spec § 1, § 3; Handoff 5, 8).** Outside regular a
resting entry limit fills on a print strictly through it (half-tick rule
shared with the replay) at the limit, or at the better print or bar open
after a gap (`limit_fill_price`, continuity from `_limit_continuous`).
An outlook stop entry (Handoff 8) triggers on a print at or through its
trigger within half a tick and is priced like a protective stop of the
opposite direction: the trigger, or the gap open / sampled print, never
better than the trigger; under poll confirmation the second confirming
print. **Bracket:** when the entry fill is at or through the stop the cap
check is skipped (`planned_loss_pct` takes `abs()`), the plan fills, and
the re-step books the stop on the same observation — the realised R, not
today's `cancelled_gap_through_stop`. Every non-resting PENDING plan
(`ext_eligible` False/None, a non-outlook stop entry, `rth`) keeps today's
rules and, under `23x5`, steps its entry only in regular. Inside regular
`_step_limit` still fills AT the limit and cancels a gap through the stop.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_plan_manager_ext_entries.py`

```python
"""v267 § 1/§ 3: entry legs outside regular -- resting limit, outlook stop entry, bracket."""
from __future__ import annotations

import pytest

from swingbot import config
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_manager import PlanManager
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.tracking.origin import NEXT_SESSION
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_ext_feed import _Tape, _bars, _et, _tr

SUN = _et(6, 21, 1)                          # the week opens: overnight, trade date Monday
T1, T2 = _et(7, 2, 13), _et(7, 2, 14)
REG = _et(7, 9, 31)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _limit(**kw):
    base = dict(entry_type="limit", trigger_price=100.0, stop_loss=95.0, tp1=110.0,
                created_at="2026-12-04", ext_eligible=True,
                stop_ceiling_pct=10.0)        # the cap never interferes unless a test asks
    base.update(kw)
    return _plan(**base)


def _outlook(**kw):
    base = dict(entry_type="stop_entry", origin=NEXT_SESSION, valid_session="2026-12-07")
    base.update(kw)
    return _limit(**base)


@pytest.fixture
def window_open(monkeypatch):
    """The outlook window opens at issue only with V267-14; this task tests the entry stage."""
    monkeypatch.setattr(PlanManager, "_session_window", lambda self, plan, now: None)


def _env(plan):
    tape, store = _Tape(), PlanStore()
    store.add(plan)
    return tape, store, PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                                    minute_bars_fn=tape.minute_bars)


@pytest.mark.parametrize("price", [100.0, 99.996])
def test_an_entry_limit_touch_is_not_a_fill(price):
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    assert _tr(mgr.poll(now=tape.at(price, T2, price - 0.1, price + 0.1))) == []
    assert store.get("p1").status == PlanStatus.PENDING


def test_a_print_through_the_limit_after_a_safe_side_print_fills_at_the_limit():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    events = mgr.poll(now=tape.at(99.8, T2, 99.7, 99.9))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0
    assert store.get("p1").fill_print == events[0].detail["print"]
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_the_first_print_after_the_weekend_gap_fills_at_the_better_print():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(98.0, SUN, 97.9, 98.1))
    assert events[0].detail["entry_price"] == 98.0


def test_a_minute_bar_dipping_through_the_entry_and_recovering_fills_it():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.3, T1, 100.2, 100.4))
    tape.bars = [_bars((_et(7, 2, 13, 30), 100.2, 100.4, 99.95, 100.3))]
    events = mgr.poll(now=tape.at(100.3, T2, 100.2, 100.4))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0
    assert events[0].detail["print"]["sampled"] is False


def test_bracket_gap_through_entry_and_stop_fills_then_stops():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))
    assert _tr(events) == ["filled", "closed"]
    assert events[0].detail["entry_price"] == 90.0
    assert events[1].detail["exit_price"] == 90.0
    assert events[1].detail["leg"]["r"] == pytest.approx(0.0)
    assert store.get("p1").status == PlanStatus.CLOSED


def test_bracket_bar_opening_above_the_stop_books_the_stop():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.5, T1, 100.4, 100.6))
    tape.bars = [_bars((_et(7, 2, 13, 30), 98.0, 98.0, 94.6, 94.8))]
    events = mgr.poll(now=tape.at(94.8, T2, 94.7, 94.9))
    assert _tr(events) == ["filled", "closed"]
    assert events[0].detail["entry_price"] == 98.0           # the bar opened below the limit
    assert events[1].detail["exit_price"] == 95.0
    assert events[1].detail["leg"]["r"] == pytest.approx(-1.0)


def test_the_bracket_under_ext_entries_off_follows_todays_cancel():
    tape, store, mgr = _env(_limit(ext_eligible=False))
    assert _tr(mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))) == []
    assert _tr(mgr.poll(now=tape.at(90.0, REG, 89.9, 90.1))) == ["cancelled_gap_through_stop"]


def test_a_pre_v267_limit_plan_waits_for_regular_then_fills_at_the_limit():
    tape, store, mgr = _env(_limit(ext_eligible=None))
    assert _tr(mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(99.0, REG, 98.9, 99.1))
    assert events[0].detail["entry_price"] == 100.0
    assert "print" not in events[0].detail


def test_inside_regular_a_resting_limit_keeps_todays_fill_at_the_limit():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(98.0, REG, 97.9, 98.1))
    assert events[0].detail["entry_price"] == 100.0
    assert store.get("p1").fill_print is None


def test_an_outlook_stop_entry_rests_from_issue(window_open):
    tape, store, mgr = _env(_outlook())
    assert _tr(mgr.poll(now=tape.at(99.5, T1, 99.4, 99.6))) == []
    events = mgr.poll(now=tape.at(100.4, T2, 100.3, 100.5))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.4          # sampled print, never better


def test_an_outlook_stop_entry_without_quotes_fills_on_the_second_print(window_open):
    tape, store, mgr = _env(_outlook())
    assert _tr(mgr.poll(now=tape.at(100.3, T1))) == []
    events = mgr.poll(now=tape.at(100.5, T2))
    assert events[0].detail["entry_price"] == 100.5


def test_a_non_outlook_stop_entry_waits_for_regular(window_open):
    tape, store, mgr = _env(_limit(entry_type="stop_entry"))
    assert _tr(mgr.poll(now=tape.at(100.4, T2, 100.3, 100.5))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(100.4, REG, 100.3, 100.5))
    assert events[0].detail["entry_price"] == 100.4


def test_a_waiting_market_plan_keeps_its_v192_path():
    plan = _plan(entry_type="market", source="confluence", created_at="2026-12-04",
                 waits_next_open=True, ext_eligible=True)
    tape, store, mgr = _env(plan)
    for now in (T1, T2):
        assert _tr(mgr.poll(now=tape.at(101.0, now, 100.9, 101.1))) == []
    assert tape.calls == []
    assert store.get("p1").status == PlanStatus.PENDING


def test_the_rth_model_keeps_todays_entry_rules(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(99.0, _et(7, 17, 0), 98.9, 99.1))
    assert events[0].detail["entry_price"] == 100.0
    assert "print" not in events[0].detail
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_entries.py`
Expected: FAIL — overnight polls leave limit plans PENDING (the feeder does not take PENDING plans yet) and `fill_print` stays None.

- [ ] **Step 3: Entry helpers in `swingbot/core/planning/plan_manager.py`**

Module helpers beside `_exit_side`:
`def _entry_side(plan) -> str: return "buy" if plan.direction == "bullish" else "sell"` and
`def _mirror(plan) -> str: return "bearish" if plan.direction == "bullish" else "bullish"`
(a buy stop entry triggers and prices like a short's protective stop).

```python
    def _stop_entry_crossed(self, plan, price: float) -> bool:
        if self._obs is None:
            bull = plan.direction == "bullish"
            return price >= plan.trigger_price if bull else price <= plan.trigger_price
        return fills.stop_reached(price, plan.trigger_price, _mirror(plan))

    def _stop_entry_fill(self, plan, price: float) -> float:
        if self._obs is None:
            bull = plan.direction == "bullish"
            return max(price, plan.trigger_price) if bull else min(price, plan.trigger_price)
        return ext_prints.stop_fill_price(self._obs, plan.trigger_price, _mirror(plan))

    def _stop_entry(self, plan, price: float) -> list[PlanEvent] | None:
        if not self._stop_entry_crossed(plan, price):
            return None
        return self._fill_pending(plan, self._stop_entry_fill(plan, price), price,
                                  "stop_entry_fill")

    def _resting_limit(self, plan, price: float, now=None) -> list[PlanEvent] | None:
        if not self._entry_hit(plan, price):
            return self._limit_cancel(plan, price)
        side = _entry_side(plan)
        fill = ext_prints.limit_fill_price(
            self._obs, plan.trigger_price, side,
            self._limit_continuous(plan, plan.trigger_price, side, now))
        return self._fill_pending(plan, fill, price, "limit_fill",
                                  cap_check=not at_or_beyond_stop(plan, fill))
```

`_entry_hit` follows the Interfaces block. `_limit_cancel(plan, price)` is
today's `limit_cancelled` branch of `_step_limit` moved verbatim into its
own method (returns the `cancelled_limit` event list, or None); today's
`_step_limit` body calls it, so its behaviour is unchanged.

- [ ] **Step 4: Rewire `_step_pending`, `_step_limit`, `_fill_pending`**

- `_step_pending`: the limit branch calls `self._step_limit(plan, price, now)`;
  the stop-entry `else` branch becomes
  `stop_events = self._stop_entry(plan, price)` / `if stop_events is not None: return stop_events`
  (complexity falls: the inline ternaries leave).
- `_step_limit(self, plan, price, now=None)`: first line
  `if self._obs is not None: return self._resting_limit(plan, price, now)`;
  the rest is today's body with the cancel branch delegated to
  `_limit_cancel`. Extend the docstring: "Outside regular (V267-12) a
  resting limit fills strictly through, at the limit or the better gap
  price; a fill at or through the stop is the bracket."
- `_fill_pending(..., *, cap_check: bool = True)`: the cap test becomes
  `if cap_check and planned_loss_pct(fill, plan.stop_loss) > plan_stop_ceiling(plan):`;
  before `_persist_fill`, when `self._obs` is set,
  `plan.fill_print = self._obs.to_doc()` and `detail["print"]` = the same
  doc. Docstring: "cap_check=False only for the bracket: the fill is at or
  through the stop and the stop books at once."

- [ ] **Step 5: Feed PENDING plans in `swingbot/core/planning/ext_feed.py`**

```python
    def _fed(self, plan) -> bool:
        if gap_reclaim.waits_for_open(plan):
            return False                                  # v192 keeps market_phase
        return plan.status in _FED or plan.status == PlanStatus.PENDING

    def _rests_entry(self, plan) -> bool:
        from swingbot.core.planning.plan_manager import resting_model
        if not resting_model(plan):
            return False
        if plan.entry_type == "limit":
            return True
        return plan.entry_type != "market" and plan.origin == NEXT_SESSION

    def _step_obs(self, plan, obs, now):
        was_pending = plan.status == PlanStatus.PENDING
        events = self._step(plan, obs.price, now)
        if was_pending and plan.status == PlanStatus.ACTIVE:
            events = events + self._step(plan, obs.price, now)   # bracket: same print
        return events
```

`_feed_ext`: after the `_fed` check,
`if plan.status == PlanStatus.PENDING and not self._rests_entry(plan): return []`.
`_leg_levels`: PENDING → `{ENTRY: plan.trigger_price}`. `_crossed_legs`:
add `ENTRY` when the level is present and `self._entry_hit(plan, price)`.
Import `from swingbot.core.tracking.origin import NEXT_SESSION`. Extend
the module docstring: "PENDING plans are fed only when their entry rests
(V267-12, Handoff 8); after a fill the same observation is stepped again,
so a print through entry and stop books both (the bracket)."

- [ ] **Step 6: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_entries.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_feed.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_market_open.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_limit_entry.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_pending.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each (the last two pin today's
inside-regular limit and stop-entry rules, which must not move); no
complexity regression (`_step_pending` ≤ 11).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/planning/plan_manager.py swingbot/core/planning/ext_feed.py tests/planning/test_plan_manager_ext_entries.py
git commit -m "feat(v267): resting entry legs, gap fills and the bracket outside regular (V267-12)"
```

### Task V267-13: Turtle Soup fills at the 09:30 auction

**Model:** opus — moves a live strategy's entry from "filled at build" to the v192 open machinery; the replay must not move and the rth model must stay byte-identical.

**Files:**
- Modify: `swingbot/core/planning/gap_reclaim.py` (new `auction_entry_applies`, `stamp_auction_open`, `_auction_only`; `decide_at_open` :135-143 never rests an auction plan for a reclaim)
- Modify: `swingbot/core/planning/builders.py:415-426` (`_settle_market_entry`)
- Modify: `tests/planning/test_turtle_soup_plan.py:160-172` (the built plan's entry state now depends on the session model)
- Test: `tests/planning/test_turtle_soup_auction.py` (create; suite `planning`)

**Interfaces:**
- Consumes:
  - v266: `session.session_model() -> str` (`"23x5"` / `"rth"`).
  - V267-8: the poll gate on `is_market_live` (overnight polls run; a waiting plan reads BEFORE there, `market_open.market_phase`).
  - Existing: `next_open_entry.uses_next_open_fill(plan)` (Turtle Soup), `gap_reclaim.waits_for_open`, `PlanManager._step_market_open` / `_fill_at_open` / `_cancel_open_through_stop` / `_cancel_open_risk_cap` (unchanged), `exit_sim._market_exit` (checks `uses_next_open_fill` before `waits_for_open`, so the replay keeps `next_open_exit`).
- Produces:
  - `gap_reclaim.auction_entry_applies(plan) -> bool` — `entry_type == "market"`, `uses_next_open_fill(plan)` and `session_model() == "23x5"`.
  - `gap_reclaim.stamp_auction_open(plan) -> None` — `entry_price = None`, `waits_next_open = True`, `reclaim_atr = None`, `reclaim_level = None`.
  - Turtle Soup market plans built PENDING with `waits_next_open=True` under `23x5`, whatever `MARKET_ENTRY_NEXT_OPEN` says; `gap_reclaim.waits_for_open(plan)` is True for them; `decide_at_open` never returns `RECLAIM_WAIT` for them (open through the stop → cancel, stop beyond the ceiling → `RISK_CAP`, open beyond TP1 → fill plus the 0R gap-target close, else fill at the open).

**Rules this task fixes (spec § 1 "Market-on-open entries", § 3 "keep today's open-gap cap check").**
Live code today records Turtle Soup ACTIVE at build (`reason="market_entry"`)
and never waits for an open, while its replay fills at `Open[t+1]`. Under
`23x5` the plan now waits for the first regular-session poll of its deciding
session (`market_open.deciding_session`) and fills there through the
existing v192 path (`next_open_fill`), the orderable form of a
market-on-open order. The reclaim veto is not Turtle Soup's rule: no `a_t`
or `X` is stamped, and `decide_at_open` refuses `RECLAIM_WAIT` for it even
if a level were present. Once ACTIVE its stop rests 23h like every plan's
(V267-11 pins it). Under `rth` the build is unchanged (ACTIVE at build). The
v192 premarket debounce (`_market_extended`) applies to it as to every
waiting market plan; overnight reads as BEFORE (V267-9).

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_turtle_soup_auction.py`

```python
"""v267 § 1: Turtle Soup is a market-on-open order filled at the 09:30 auction."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.market.strategy_types import TURTLE_SOUP
from swingbot.core.planning import builders, exit_sim, gap_reclaim
from swingbot.core.planning.plan_engine import PlanStatus
from tests.helpers import make_ohlcv
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_market_open import _Log, _env, _tr

SUNDAY_NIGHT = dt.datetime(2026, 12, 6, 21, 30, tzinfo=US_MARKET_TZ)
MONDAY_OPEN = dt.datetime(2026, 12, 7, 9, 31, tzinfo=US_MARKET_TZ)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", True)
    monkeypatch.setattr(config, "GAP_RECLAIM_ATR", 0.5)


def _soup(**kw):
    base = dict(source="strategy", strategy=TURTLE_SOUP, entry_type="market",
                trigger_price=100.0, entry_price=100.0, stop_loss=98.25, tp1=103.0,
                tp1_fraction=1.0, tp2=None, created_at="2026-12-04",
                status=PlanStatus.PENDING, stop_ceiling_pct=10.0)
    base.update(kw)
    return _plan(**base)


def _settled(plan):
    builders._settle_market_entry(plan, None, 0, plan.created_at)   # df unused on these paths
    return plan


@pytest.mark.parametrize("knob", [True, False])
def test_turtle_soup_waits_for_the_auction_under_23x5(monkeypatch, knob):
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", knob)
    plan = _settled(_soup())
    assert (plan.status, plan.waits_next_open, plan.entry_price) == (PlanStatus.PENDING, True, None)
    assert (plan.reclaim_atr, plan.reclaim_level) == (None, None)
    assert gap_reclaim.waits_for_open(plan) is True
    assert gap_reclaim.auction_entry_applies(plan) is True
    assert gap_reclaim.next_open_applies(plan) is False


def test_the_rth_model_keeps_the_fill_at_build(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    plan = _settled(_soup())
    assert (plan.status, plan.entry_price, plan.waits_next_open) == (PlanStatus.ACTIVE, 100.0, None)
    assert plan.status_history[-1]["reason"] == "market_entry"
    assert gap_reclaim.auction_entry_applies(plan) is False


def test_other_market_plans_keep_todays_settlement(monkeypatch):
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", False)
    plan = _settled(_soup(strategy="Fibonacci"))
    assert plan.status == PlanStatus.ACTIVE
    assert gap_reclaim.auction_entry_applies(plan) is False


def test_limit_and_stop_entries_pass_through():
    plan = _settled(_soup(entry_type="limit", entry_price=None))
    assert (plan.status, plan.waits_next_open) == (PlanStatus.PENDING, None)


@pytest.mark.parametrize("open_price, decision", [
    (99.0, gap_reclaim.FILL_OPEN),                 # beyond a stamped X: still no reclaim wait
    (98.0, gap_reclaim.OPEN_THROUGH_STOP),
    (200.0, gap_reclaim.RISK_CAP),
])
def test_decide_at_open_never_rests_turtle_soup_for_a_reclaim(open_price, decision):
    plan = _settled(_soup())
    plan.reclaim_level = 99.5
    assert gap_reclaim.decide_at_open(plan, open_price) == decision


def test_a_confluence_plan_with_the_same_level_still_rests():
    plan = _soup(source="confluence", strategy="S/R Confluence", waits_next_open=True,
                 entry_price=None, reclaim_level=99.5)
    assert gap_reclaim.decide_at_open(plan, 99.0) == gap_reclaim.RECLAIM_WAIT


def test_the_live_plan_fills_at_the_first_regular_poll_of_the_deciding_session():
    log = _Log()
    store, mgr = _env(_settled(_soup()), [101.0, 101.0], trade_log=log)
    assert _tr(mgr.poll(now=SUNDAY_NIGHT)) == []
    events = mgr.poll(now=MONDAY_OPEN)
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 101.0
    assert store.get("p1").status_history[-1]["reason"] == "next_open_fill"
    assert ("fill", "p1", 101.0) in log.calls


def test_an_auction_open_through_the_stop_cancels():
    store, mgr = _env(_settled(_soup()), [98.0])
    assert _tr(mgr.poll(now=MONDAY_OPEN)) == ["cancelled_open_through_stop"]


def test_the_replay_is_unchanged_for_a_waiting_turtle_soup_plan(monkeypatch):
    df = make_ohlcv([100.0, (101.0, 104.0, 100.5, 103.5), 103.0, 103.0])
    waiting = _settled(_soup())
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    filled = _settled(_soup())
    assert exit_sim._market_exit(df, 0, waiting, False, 10) == \
        exit_sim._market_exit(df, 0, filled, False, 10)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_turtle_soup_auction.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.planning.gap_reclaim' has no attribute 'auction_entry_applies'` and the build still ACTIVE.

- [ ] **Step 3: Implement in `swingbot/core/planning/gap_reclaim.py`**

Import `from swingbot.core.market.session import session_model` (session
imports no planning module). Add after `next_open_applies`:

```python
def _auction_only(plan) -> bool:
    """A v180 market-on-open strategy plan (Turtle Soup): no reclaim veto."""
    from .next_open_entry import uses_next_open_fill   # next_open_entry imports exit_sim
    return uses_next_open_fill(plan)


def auction_entry_applies(plan) -> bool:
    """v267 § 1: under 23x5 a market-on-open strategy plan waits for the 09:30
    auction instead of filling at build; under rth it keeps the build fill."""
    return (getattr(plan, "entry_type", None) == "market" and _auction_only(plan)
            and session_model() == "23x5")


def stamp_auction_open(plan) -> None:
    """Make a freshly built market-on-open plan wait for its deciding open, with
    no a_t and no X: decide_at_open then fills, cancels through the stop, or
    cancels on the stop ceiling (the replay's next_open_exit rules)."""
    plan.entry_price = None
    plan.waits_next_open = True
    plan.reclaim_atr = None
    plan.reclaim_level = None
```

`decide_at_open`: the reclaim line becomes
`if _at_or_beyond_level(plan, open_price) and not _auction_only(plan):`.
Extend the module docstring by one line: "v267: Turtle Soup also waits
(``auction_entry_applies``) but never rests for a reclaim."

- [ ] **Step 4: Implement in `swingbot/core/planning/builders.py`**

In `_settle_market_entry`, between the `entry_type` guard and the
`next_open_applies` branch:

```python
    if gap_reclaim.auction_entry_applies(plan):
        gap_reclaim.stamp_auction_open(plan)        # v267: the 09:30 auction
        return
```

Docstring: replace "(Turtle Soup excepted -- gap_reclaim.next_open_applies)"
with "(Turtle Soup waits for its 09:30 auction under 23x5 without a reclaim
level, v267)".

- [ ] **Step 5: Update `tests/planning/test_turtle_soup_plan.py`**

In `test_build_strategy_plan_makes_a_single_leg_market_plan` add a
`monkeypatch` parameter, set `config.SESSION_MODEL = "23x5"` first, and
replace the line asserting `(plan.entry_type, plan.trigger_price,
plan.entry_price) == ("market", 100.0, 100.0)` with:

```python
    assert (plan.entry_type, plan.trigger_price) == ("market", 100.0)
    assert (plan.status, plan.entry_price, plan.waits_next_open) == ("PENDING", None, True)
```

and append:

```python
def test_build_strategy_plan_fills_at_build_under_the_rth_model(monkeypatch):
    """v267: byte-identical build under SESSION_MODEL=rth."""
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    df = _frame()
    plan = _built(df, _map(_real_stop_and_target(df)[1]))
    assert (plan.status, plan.entry_price, plan.waits_next_open) == ("ACTIVE", 100.0, None)
```

- [ ] **Step 6: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_turtle_soup_auction.py
python scripts/dev/testrun.py file tests/planning/test_turtle_soup_plan.py
python scripts/dev/testrun.py file tests/planning/test_gap_reclaim.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_market_open.py
python scripts/dev/testrun.py file tests/planning/test_next_open_entry.py
python scripts/dev/testrun.py file tests/backtesting/test_turtle_soup_engine.py
```
Expected: `0 failed`, `0 xfailed` on each (the last two prove the replay
and the Turtle Soup engine are untouched by the waiting marker).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/planning/gap_reclaim.py swingbot/core/planning/builders.py tests/planning/test_turtle_soup_auction.py tests/planning/test_turtle_soup_plan.py
git commit -m "feat(v267): Turtle Soup waits for the 09:30 auction under 23x5 (V267-13)"
```

