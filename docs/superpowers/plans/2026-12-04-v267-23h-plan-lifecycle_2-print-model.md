# v267 — 23h plan lifecycle, part 2: print model (V267-5..V267-7)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them. This part builds the pure print
model the PlanManager tasks (part 4) consume: the half-tick tolerance shared
by live and replay, the print filter with its confirmation count, and the
observations and fill prices outside `regular`. None of it touches
`plan_manager.py`; nothing here changes behaviour inside regular hours for
on-grid prices.

# Phase 2 — Print model

### Task V267-5: Half-tick tolerance shared by live and replay

**Model:** opus — changes a comparison the replay and every strict-limit backtest share; a wrong tolerance direction silently shifts fills.

**Files:**
- Modify: `swingbot/core/backtesting/instrument/fills.py` (add `tick_size`, `half_tick`, `limit_through`, `stop_reached`; `entry_touched` strict branch at :69-70 delegates)
- Modify: `swingbot/core/planning/lifecycle.py:155-172` (`limit_hit` strict branch delegates)
- Modify: `swingbot/core/planning/gap_reclaim.py:40-42` (`tick_for` delegates)
- Test: `tests/planning/test_ext_tolerance.py` (create; suite `planning`)

**Interfaces:**
- Consumes: nothing from earlier tasks (independent of V267-1..V267-4).
- Produces (consumed by V267-6, V267-7, V267-10, V267-12):
  - `fills.tick_size(price: float) -> float` — `0.01` when `price >= 1`, else `0.0001` (Reg NMS grid).
  - `fills.half_tick(price: float) -> float` — `tick_size(price) / 2`.
  - `fills.limit_through(price: float, level: float, side: str) -> bool` — a resting limit traded strictly through `level`: `side == "buy"`: `price < level - half_tick(level)`; `side == "sell"`: `price > level + half_tick(level)`; any other `side` raises `ValueError`.
  - `fills.stop_reached(price: float, stop: float, direction: str) -> bool` — the stop was reached, touch counts, float noise inside half a tick counts as the touch: bullish `price <= stop + half_tick(stop)`, else `price >= stop - half_tick(stop)`.
  - `gap_reclaim.tick_for(price)` returns `fills.tick_size(price)` (one grid definition).

**Why the replay changes too.** The spec pins the live "through" rule to the
replay's `limit_strict_fill` so a live and a counterfactual fill at the same
level cannot disagree through float comparison (spec § 2, test "Tolerance").
So the one strict rule is `limit_through`, and both `fills.entry_touched(...,
strict=True)` (the v2 replay, `exit_sim_v2._limit_entry_v2`) and
`lifecycle.limit_hit` for a `limit_strict_fill` plan (the v1 replay and the
live `_step_limit`) call it. On the cent grid the result is unchanged (a price
strictly below a cent level is at least a cent below it); only sub-half-tick
noise (`99.9999999` against `100.0`) stops counting as "through". The touch
(non-strict) rules, `stop_touched`, `at_or_beyond_stop` and `trigger_hit`
are **not** changed: they keep today's replay and RTH results byte-identical.
`stop_reached` is new and only part 4's outside-regular booking calls it.
Only `builders.py:731` sets `limit_strict_fill = True` today.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_ext_tolerance.py`

```python
"""v267 § 2: half-tick tolerance, one strict-through rule for live and replay."""
from __future__ import annotations

import itertools

import pytest

from swingbot.core.backtesting.instrument import fills
from swingbot.core.planning import gap_reclaim, lifecycle
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2

DIRECTIONS = ("bullish", "bearish")
ON_GRID = (98.99, 99.0, 99.99, 100.0, 100.01, 101.0)


def _plan(direction, *, trigger=100.0, strict=True):
    stop = 95.0 if direction == "bullish" else 105.0
    return TradePlanV2(
        plan_id="p1", ticker="T", created_at="2026-12-01", source="strategy",
        strategy="Probe", horizon_key="2w", direction=direction,
        entry_type="limit", trigger_price=trigger, entry_price=None, expiry_bars=3,
        stop_loss=stop, tp1=110.0 if direction == "bullish" else 90.0, tp1_fraction=0.5,
        tp2=None, breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
        quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
        status=PlanStatus.PENDING, status_history=[], limit_strict_fill=strict)


@pytest.mark.parametrize("price, tick", [
    (1.0, 0.01), (250.0, 0.01), (0.9999, 0.0001), (0.5, 0.0001)])
def test_tick_size_is_the_reg_nms_grid(price, tick):
    assert fills.tick_size(price) == tick
    assert fills.half_tick(price) == tick / 2


def test_gap_reclaim_tick_for_is_the_same_grid():
    for price in (0.42, 0.9999, 1.0, 37.5, 512.0):
        assert gap_reclaim.tick_for(price) == fills.tick_size(price)


def test_a_touch_at_the_limit_is_not_through():
    assert not fills.limit_through(100.0, 100.0, "buy")
    assert not fills.limit_through(100.0, 100.0, "sell")


def test_one_tick_beyond_is_through():
    assert fills.limit_through(99.99, 100.0, "buy")
    assert fills.limit_through(100.01, 100.0, "sell")
    assert not fills.limit_through(100.01, 100.0, "buy")
    assert not fills.limit_through(99.99, 100.0, "sell")


def test_float_noise_at_the_level_is_not_through():
    noisy_below = 100.0 - 1e-9
    noisy_above = 100.0 + 1e-9
    assert not fills.limit_through(noisy_below, 100.0, "buy")
    assert not fills.limit_through(noisy_above, 100.0, "sell")
    # 0.1 + 0.2 style noise on a sub-dollar grid
    assert not fills.limit_through(0.30000000000000004 - 1e-12, 0.3, "buy")
    assert fills.limit_through(0.2999, 0.3, "buy")


def test_unknown_side_raises():
    with pytest.raises(ValueError):
        fills.limit_through(99.0, 100.0, "bullish")


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_stop_reached_counts_the_touch_and_noise(direction):
    stop = 95.0
    beyond = 94.0 if direction == "bullish" else 96.0
    safe = 95.01 if direction == "bullish" else 94.99
    noisy = stop + 1e-9 if direction == "bullish" else stop - 1e-9
    assert fills.stop_reached(stop, stop, direction)
    assert fills.stop_reached(beyond, stop, direction)
    assert fills.stop_reached(noisy, stop, direction)
    assert not fills.stop_reached(safe, stop, direction)


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_strict_replay_and_live_rules_agree_under_float_noise(direction):
    """The live/counterfactual parity the spec's Tolerance test asks for."""
    plan = _plan(direction)
    noise = (-1e-9, 0.0, 1e-9)
    for base, eps in itertools.product(ON_GRID, noise):
        price = base + eps
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        side = "buy" if direction == "bullish" else "sell"
        replay = fills.entry_touched("limit", direction, high, low, 100.0, strict=True)
        live_v1 = lifecycle.limit_hit(plan, high, low)
        live_print = fills.limit_through(price, 100.0, side)
        assert replay == live_v1 == live_print


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_on_grid_strict_results_are_unchanged(direction):
    """Byte-identical on the cent grid: the old strict rule `low < level`."""
    for price in ON_GRID:
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        old = low < 100.0 if direction == "bullish" else high > 100.0
        assert fills.entry_touched("limit", direction, high, low, 100.0, strict=True) == old
        assert lifecycle.limit_hit(_plan(direction), high, low) == old


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_non_strict_touch_keeps_todays_rule(direction):
    plan = _plan(direction, strict=False)
    for price in ON_GRID + (100.0 - 1e-9, 100.0 + 1e-9):
        high, low = (101.5, price) if direction == "bullish" else (price, 98.5)
        old = low <= 100.0 if direction == "bullish" else high >= 100.0
        assert lifecycle.limit_hit(plan, high, low) == old
        assert fills.entry_touched("limit", direction, high, low, 100.0) == old
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_ext_tolerance.py`
Expected: FAIL — `AttributeError: module ... fills has no attribute 'tick_size'` (and `limit_through`, `stop_reached`).

- [ ] **Step 3: Implement the four functions in `swingbot/core/backtesting/instrument/fills.py`**

Add after `at_or_beyond_stop` (keep the module free of swingbot imports
beyond `.contract`):

```python
_SIDES = ("buy", "sell")


def tick_size(price: float) -> float:
    """The Reg NMS price grid: a cent from $1 up, a hundredth of a cent below."""
    return 0.01 if price >= 1 else 0.0001


def half_tick(price: float) -> float:
    """Half a tick at `price`: the tolerance of every price-vs-level comparison (v267)."""
    return tick_size(price) / 2


def limit_through(price: float, level: float, side: str) -> bool:
    """A resting limit traded strictly through `level` (v131 limit_strict_fill,
    v267 § 2): a buy when `price` is more than half a tick below it, a sell when
    more than half a tick above. One rule for the replay and the live poll."""
    if side not in _SIDES:
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    tolerance = half_tick(level)
    return price < level - tolerance if side == "buy" else price > level + tolerance


def stop_reached(price: float, stop: float, direction: str) -> bool:
    """`price` sits at or through the stop, float noise within half a tick of
    it counting as the touch (v267 outside-regular booking)."""
    tolerance = half_tick(stop)
    return price <= stop + tolerance if direction == "bullish" else price >= stop - tolerance
```

Then in `entry_touched` replace the strict branch body with
`return limit_through(bar_low if bull else bar_high, level, "buy" if bull else "sell")`,
and add one sentence to the module docstring: "``limit_through`` and
``stop_reached`` compare with a half-tick tolerance (v267); the touch rules do
not."

- [ ] **Step 4: Delegate in `lifecycle.limit_hit` and `gap_reclaim.tick_for`**

`swingbot/core/planning/lifecycle.py`: import
`from swingbot.core.backtesting.instrument import fills` (no cycle: `fills`
imports only `.contract`, the package `__init__` imports nothing). In
`limit_hit`, the `plan.limit_strict_fill` branch becomes:

```python
    if plan.limit_strict_fill:
        if plan.direction == "bullish":
            return fills.limit_through(bar_low, plan.trigger_price, "buy")
        return fills.limit_through(bar_high, plan.trigger_price, "sell")
```

The non-strict lines stay as they are. Extend the docstring: "the strict
rule is `fills.limit_through`, half-tick tolerant and shared with the v2
replay (v267)."

`swingbot/core/planning/gap_reclaim.py`: import
`from swingbot.core.backtesting.instrument import fills`; `tick_for` keeps
its name, signature and docstring and returns `fills.tick_size(price)`.

- [ ] **Step 5: Run the new tests and the files that pin the old rules**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_ext_tolerance.py
python scripts/dev/testrun.py file tests/backtesting/instrument/test_fills.py
python scripts/dev/testrun.py file tests/planning/test_limit_cancel.py
python scripts/dev/testrun.py file tests/planning/test_limit_entry.py
python scripts/dev/testrun.py file tests/planning/test_gap_reclaim.py
python scripts/dev/testrun.py file tests/planning/test_exit_sim_v2_entry.py
```
Expected: every run `0 failed`, `0 xfailed`. `test_fills.py::test_strict_limit_touch_matches_lifecycle`
and `test_limit_cancel.py:121-128` keep passing unchanged (on-grid inputs).
If any existing test fails, the tolerance direction is wrong — fix the code,
never the old test.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/backtesting/instrument/fills.py swingbot/core/planning/lifecycle.py swingbot/core/planning/gap_reclaim.py tests/planning/test_ext_tolerance.py
git commit -m "feat(v267): half-tick tolerance and one strict-through rule for live and replay (V267-5)"
```

### Task V267-6: Print filter, `PrintObs`, confirmation step

**Model:** opus — the filter decides which prints may book money outside regular; a lax rule fills on bad ticks, a strict one misses real gaps.

**Files:**
- Create: `swingbot/core/planning/ext_prints.py`
- Test: `tests/planning/test_ext_prints.py` (create; suite `planning`)

**Interfaces:**
- Consumes:
  - V267-2: `config.EXT_PRINT_BAND_R` (float, default 0.10), `config.EXT_QUOTE_MAX_AGE_S` (int, default 60), both hot-reloadable — read at call time, never cached at import.
  - V267-5: `fills.tick_size(price)`.
  - Existing: `kinds.QuoteDetail` (`swingbot/core/marketdata/shared/kinds.py:109`: `bid`, `ask`, `quote_at`, `source`), `market_open.PREMARKET_STOP_CONFIRM_POLLS` (`= 2`, `swingbot/core/planning/market_open.py:26`).
- Produces (consumed by V267-7, V267-10, V267-11, V267-12):
  - `@dataclass(frozen=True) class PrintObs`: `price: float`, `at: str` (ISO timestamp), `source: str`, `sampled: bool`, `bar_open: float | None = None`, `quote_age_s: float | None = None`, `half_spread: float | None = None`; `.to_doc() -> dict` with exactly the keys `price, at, source, sampled, quote_age_s, half_spread` (no `bar_open`; it is the persisted fill/exit print, spec § 2).
  - Constants `ACCEPT = "accept"`, `CONFIRM = "confirm"`, `REJECT_NBBO = "outside_nbbo"` (the reject reason the feeder logs).
  - `band(price: float, r_dollars: float) -> float` = `max(fills.tick_size(price), config.EXT_PRINT_BAND_R * r_dollars)`; a `None` or non-positive `r_dollars` gives one tick.
  - `quote_verdict(price: float, quote, now: datetime, r_dollars: float) -> str`: `CONFIRM` when there is no usable quote (None; `bid`/`ask` None; `bid <= 0`; `ask <= bid`, i.e. crossed or zero-width; `quote_at` None; age `> EXT_QUOTE_MAX_AGE_S`); otherwise `ACCEPT` when `bid - band <= price <= ask + band`, else `REJECT_NBBO`.
  - `confirm_step(count: int, beyond: bool) -> tuple[int, bool]`: `beyond=False` → `(0, False)`; `beyond=True` → `(count + 1, count + 1 >= market_open.PREMARKET_STOP_CONFIRM_POLLS)`, the constant read through the module at call time.
  - Module-private helpers V267-7 reuses: `_usable_quote(quote, now) -> bool`, `_quote_age_s(quote, now) -> float | None` (`(now - quote.quote_at).total_seconds()`, None without `quote_at`).

**Rules this task fixes (spec § 2, index Review Focus 3).** `r_dollars` is the
plan's planned risk per share (`abs(trigger_price - stop_loss)`), so the band
is `EXT_PRINT_BAND_R` × R in price. A quote whose `quote_at` lies slightly in
the future (clock skew, negative age) counts as fresh. `quote.mid()` accepts
`ask == bid`; this filter does not — a zero-width quote is treated as no
quote. The module is pure: no I/O, no logging, no `plan_manager` import (the
feeder in V267-11 logs rejections with the returned reason).

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_ext_prints.py`

```python
"""v267 § 2: the print filter and the confirmation count outside regular."""
from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import ext_prints, market_open
from swingbot.core.planning.ext_prints import (ACCEPT, CONFIRM, REJECT_NBBO, PrintObs,
                                               band, confirm_step, quote_verdict)

NOW = dt.datetime(2026, 12, 7, 7, 14, tzinfo=dt.timezone.utc)  # Monday 02:14 ET, overnight
R = 5.0  # planned risk per share: band = 0.10 * 5 = 0.50


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _quote(bid=99.9, ask=100.1, age_s=5.0, source="alpaca"):
    at = NOW - dt.timedelta(seconds=age_s) if age_s is not None else None
    return QuoteDetail(symbol="AAPL", price=100.0, trade_at=at, bid=bid, ask=ask,
                       quote_at=at, source=source)


def test_print_obs_to_doc_carries_the_audit_keys_only():
    obs = PrintObs(price=94.2, at="2026-12-07T07:14:00+00:00", source="alpaca-1m",
                   sampled=False, bar_open=94.5, quote_age_s=3.0, half_spread=0.02)
    assert obs.to_doc() == {"price": 94.2, "at": "2026-12-07T07:14:00+00:00",
                            "source": "alpaca-1m", "sampled": False,
                            "quote_age_s": 3.0, "half_spread": 0.02}


def test_print_obs_defaults_and_is_frozen():
    obs = PrintObs(price=1.0, at="t", source="poll", sampled=True)
    assert (obs.bar_open, obs.quote_age_s, obs.half_spread) == (None, None, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        obs.price = 2.0


def test_band_is_the_r_fraction_or_one_tick():
    assert band(100.0, R) == pytest.approx(0.50)
    assert band(100.0, 0.05) == 0.01          # 0.005 < one cent
    assert band(0.50, 0.0001) == 0.0001       # sub-dollar grid
    assert band(100.0, 0.0) == 0.01
    assert band(100.0, None) == 0.01


def test_band_follows_the_hot_reloaded_setting(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.2)
    assert band(100.0, R) == pytest.approx(1.0)


@pytest.mark.parametrize("price", [99.9, 100.0, 100.1, 99.41, 100.59])
def test_a_print_inside_the_widened_nbbo_is_accepted(price):
    assert quote_verdict(price, _quote(), NOW, R) == ACCEPT


@pytest.mark.parametrize("price", [99.39, 100.61, 88.0])
def test_a_bad_print_outside_the_widened_nbbo_is_rejected(price):
    assert quote_verdict(price, _quote(), NOW, R) == REJECT_NBBO


def test_a_real_gap_three_atr_through_the_stop_is_accepted():
    """The quote moved with the print: a valid gap, not a bad tick."""
    assert quote_verdict(85.0, _quote(bid=84.9, ask=85.1), NOW, R) == ACCEPT


def test_quote_age_at_the_limit_is_fresh_one_second_over_is_not():
    assert quote_verdict(100.0, _quote(age_s=60.0), NOW, R) == ACCEPT
    assert quote_verdict(100.0, _quote(age_s=61.0), NOW, R) == CONFIRM


def test_quote_age_limit_follows_the_hot_reloaded_setting(monkeypatch):
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 120)
    assert quote_verdict(100.0, _quote(age_s=90.0), NOW, R) == ACCEPT


def test_a_slightly_future_quote_counts_as_fresh():
    assert quote_verdict(100.0, _quote(age_s=-2.0), NOW, R) == ACCEPT


@pytest.mark.parametrize("quote", [
    None,
    "no_bid", "no_ask", "no_stamp",
])
def test_no_usable_quote_needs_confirmation(quote):
    built = {None: None,
             "no_bid": _quote(bid=None), "no_ask": _quote(ask=None),
             "no_stamp": _quote(age_s=None)}[quote]
    assert quote_verdict(88.0, built, NOW, R) == CONFIRM


@pytest.mark.parametrize("bid, ask", [(100.1, 99.9), (100.0, 100.0), (0.0, 100.1)])
def test_crossed_or_empty_quote_needs_confirmation(bid, ask):
    """Index Review Focus 3: crossed, zero-width or zero-bid reads as no quote."""
    assert quote_verdict(100.0, _quote(bid=bid, ask=ask), NOW, R) == CONFIRM


def test_confirm_step_needs_two_consecutive_polls():
    count, confirmed = confirm_step(0, True)
    assert (count, confirmed) == (1, False)       # one poll beyond: no fill
    assert confirm_step(count, True) == (2, True)  # two: confirmed
    assert confirm_step(2, True) == (3, True)      # stays confirmed


def test_confirm_step_resets_when_back_on_the_safe_side():
    assert confirm_step(1, False) == (0, False)
    assert confirm_step(5, False) == (0, False)


def test_confirm_step_reads_the_shared_constant(monkeypatch):
    monkeypatch.setattr(market_open, "PREMARKET_STOP_CONFIRM_POLLS", 3)
    assert confirm_step(1, True) == (2, False)
    assert confirm_step(2, True) == (3, True)


def test_module_is_pure():
    import inspect
    source = inspect.getsource(ext_prints)
    assert "plan_manager" not in source and "import logging" not in source
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_ext_prints.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.planning.ext_prints'`.

- [ ] **Step 3: Create `swingbot/core/planning/ext_prints.py`**

Module docstring: "v267 § 2: what counts as a print outside `regular` — the
print filter (NBBO widened by max(1 tick, EXT_PRINT_BAND_R × R), quote no
older than EXT_QUOTE_MAX_AGE_S), the poll confirmation count, and the
observation record persisted on fill and exit events. Pure: no I/O, no
logging." Imports: `from __future__ import annotations`, `dataclasses`,
`datetime`, `from swingbot import config`,
`from swingbot.core.backtesting.instrument import fills`,
`from swingbot.core.planning import market_open`.

`PrintObs` is the frozen dataclass of the Interfaces block; `to_doc` returns
the six keys in that order. The three constants, then:

```python
def _quote_age_s(quote, now: datetime) -> float | None:
    if quote is None or quote.quote_at is None:
        return None
    return (now - quote.quote_at).total_seconds()


def _usable_quote(quote, now: datetime) -> bool:
    """A fresh, two-sided, uncrossed quote with a positive width."""
    if quote is None or quote.bid is None or quote.ask is None:
        return False
    if quote.bid <= 0 or quote.ask <= quote.bid:
        return False
    age = _quote_age_s(quote, now)
    return age is not None and age <= float(config.EXT_QUOTE_MAX_AGE_S)
```

`band`, `quote_verdict` and `confirm_step` follow the Interfaces block
exactly; `quote_verdict` is: not `_usable_quote` → `CONFIRM`; compute
`width = band(price, r_dollars)`; inside `[bid - width, ask + width]`
(inclusive) → `ACCEPT`, else `REJECT_NBBO`. `confirm_step` reads
`market_open.PREMARKET_STOP_CONFIRM_POLLS` through the module (the
monkeypatch test needs that). Every function stays well under complexity 15.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_ext_prints.py`
Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/planning/ext_prints.py tests/planning/test_ext_prints.py
git commit -m "feat(v267): print filter, PrintObs and the confirmation step (V267-6)"
```

### Task V267-7: Minute-bar observations and resting fill prices

**Model:** opus — the fill prices decide booked R on every gap outside regular; the stop-first ordering and the gap rules must match the replay exactly.

**Files:**
- Modify: `swingbot/core/planning/ext_prints.py` (created by V267-6)
- Test: `tests/planning/test_ext_fills.py` (create; suite `planning`)

**Interfaces:**
- Consumes:
  - V267-6: `PrintObs`, `_usable_quote(quote, now)`, `_quote_age_s(quote, now)` (same module).
  - V267-5: `fills.half_tick(price)`, `fills.limit_through(price, level, side)`, `fills.stop_reached(price, stop, direction)` (tests only use the last two).
  - Existing: `fills.gap_stop_fill(bar_open, level, direction)` (`fills.py:33`, the replay's stop gap rule; `plan_manager.gap_stop_fill` mirrors it).
  - V267-1 (shape only, no import): `router.minute_bars_since(...)` returns a DataFrame with lowercase `open, high, low, close, volume` columns and a tz-aware UTC index, or None.
- Produces (consumed by V267-10, V267-11, V267-12):
  - `MINUTE_SOURCE = "alpaca-1m"` and `POLL_SOURCE = "poll"` constants.
  - `bar_observations(bars: pd.DataFrame, direction: str) -> list[PrintObs]` — None or empty → `[]`; otherwise rows in index order, two observations per bar: the adverse extreme first (bullish: `low`, else `high`), then the favourable one (bullish: `high`, else `low`); each `PrintObs(price=<extreme>, at=<index>.isoformat(), source=MINUTE_SOURCE, sampled=False, bar_open=<open>)`.
  - `poll_observation(price: float, at: str, quote, now: datetime) -> PrintObs` — `sampled=True`, `bar_open=None`, `source=quote.source` when a quote is given else `POLL_SOURCE`, `quote_age_s = round(_quote_age_s(quote, now), 1)` when computable else None, `half_spread = (ask - bid) / 2` only when `_usable_quote(quote, now)`, else None.
  - `stop_fill_price(obs: PrintObs, stop: float, direction: str) -> float` — reference = `obs.bar_open` for a bar observation, else `obs.price`; a reference within half a tick of the stop books the stop; otherwise `fills.gap_stop_fill(reference, stop, direction)` (the stop when the bar opened on the safe side, the open when it opened beyond; the observed print for a sampled or confirmed poll, never better than the stop).
  - `limit_fill_price(obs: PrintObs, level: float, side: str, continuous: bool) -> float` — limit-or-better for entry and target limits: reference = `obs.bar_open` for a bar observation; for a poll observation `None` when `continuous`, else `obs.price` (the first valid print after a gap); no reference, or one within half a tick of `level` → `level`; otherwise `side == "buy"` → `min(reference, level)`, `"sell"` → `max(reference, level)`; any other side raises `ValueError`.

**Rules this task fixes (spec § 1, § 2; index Handoff interpretations).**
Callers evaluate observations in list order, so a bar touching both stop and
target reaches the stop first (the replay's `stop_first`). `continuous` is
the caller's verdict (part 4: previous observation on the safe side in the
same trade date, not after a restart); for a bar observation the bar's own
open already tells whether it gapped, so `continuous` only matters for polls.
Under poll confirmation the caller passes the second confirming poll's
observation: a stop books that print, a limit keeps limit-or-better
(Handoff). These functions only price a fill: whether a leg was reached is
`fills.limit_through` / `fills.stop_reached`, called by part 4.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_ext_fills.py`

```python
"""v267 § 1/§ 2: minute-bar observations and fill prices outside regular."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.backtesting.instrument import fills
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning.ext_prints import (MINUTE_SOURCE, POLL_SOURCE, PrintObs,
                                               bar_observations, limit_fill_price,
                                               poll_observation, stop_fill_price)

NOW = dt.datetime(2026, 12, 7, 7, 14, tzinfo=dt.timezone.utc)
ENTRY, STOP, TARGET = 100.0, 95.0, 110.0
RISK = ENTRY - STOP


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _bars(rows):
    index = pd.DatetimeIndex([NOW - dt.timedelta(minutes=len(rows) - i)
                              for i in range(len(rows))])
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"],
                        index=index)


def _poll(price, quote=None):
    return poll_observation(price, NOW.isoformat(), quote, NOW)


def _bar_obs(price, bar_open):
    return PrintObs(price=price, at=NOW.isoformat(), source=MINUTE_SOURCE,
                    sampled=False, bar_open=bar_open)


# --- bar observations ---------------------------------------------------------

def test_no_bars_give_no_observations():
    assert bar_observations(None, "bullish") == []
    assert bar_observations(_bars([]), "bullish") == []


def test_each_bar_yields_the_adverse_extreme_first_for_a_long():
    obs = bar_observations(_bars([[100.5, 101.0, 99.0, 100.2, 10],
                                  [100.2, 100.8, 99.8, 100.4, 12]]), "bullish")
    assert [o.price for o in obs] == [99.0, 101.0, 99.8, 100.8]
    assert [o.bar_open for o in obs] == [100.5, 100.5, 100.2, 100.2]
    assert all(o.source == MINUTE_SOURCE and o.sampled is False for o in obs)
    assert obs[0].at < obs[2].at                      # time order kept


def test_each_bar_yields_the_high_first_for_a_short():
    obs = bar_observations(_bars([[100.5, 101.0, 99.0, 100.2, 10]]), "bearish")
    assert [o.price for o in obs] == [101.0, 99.0]


def test_rows_out_of_order_are_read_in_time_order():
    bars = _bars([[1.0, 1.0, 1.0, 1.0, 1], [2.0, 2.0, 2.0, 2.0, 1]]).iloc[::-1]
    assert [o.price for o in bar_observations(bars, "bullish")] == [1.0, 1.0, 2.0, 2.0]


def test_one_bar_touching_stop_and_target_reaches_the_stop_first():
    obs = bar_observations(_bars([[100.0, 111.0, 94.0, 105.0, 50]]), "bullish")
    first_hit = next(o for o in obs if fills.stop_reached(o.price, STOP, "bullish")
                     or o.price >= TARGET)
    assert first_hit.price == 94.0
    assert stop_fill_price(first_hit, STOP, "bullish") == STOP   # bar opened safe side


def test_a_bar_dipping_through_the_entry_and_recovering_fills_it():
    obs = bar_observations(_bars([[100.4, 100.6, 99.9, 100.5, 8]]), "bullish")
    hit = next(o for o in obs if fills.limit_through(o.price, ENTRY, "buy"))
    assert hit.price == 99.9
    assert limit_fill_price(hit, ENTRY, "buy", continuous=True) == ENTRY


# --- poll observations --------------------------------------------------------

def test_a_poll_observation_is_sampled_and_carries_the_quote():
    quote = QuoteDetail(symbol="AAPL", price=99.0, trade_at=NOW, bid=98.98, ask=99.02,
                        quote_at=NOW - dt.timedelta(seconds=4.04), source="alpaca")
    obs = _poll(99.0, quote)
    assert obs.sampled is True and obs.bar_open is None
    assert obs.source == "alpaca"
    assert obs.quote_age_s == 4.0
    assert obs.half_spread == pytest.approx(0.02)


def test_a_poll_without_a_quote_is_sourced_poll_and_has_no_spread():
    obs = _poll(99.0)
    assert (obs.source, obs.quote_age_s, obs.half_spread) == (POLL_SOURCE, None, None)


def test_a_stale_quote_keeps_its_age_but_gives_no_spread():
    quote = QuoteDetail(symbol="AAPL", price=99.0, trade_at=NOW, bid=98.98, ask=99.02,
                        quote_at=NOW - dt.timedelta(seconds=300), source="alpaca")
    obs = _poll(99.0, quote)
    assert obs.quote_age_s == 300.0 and obs.half_spread is None


# --- stop fill prices ---------------------------------------------------------

def test_a_bar_that_opened_beyond_the_stop_books_its_open():
    assert stop_fill_price(_bar_obs(84.0, bar_open=85.0), STOP, "bullish") == 85.0
    assert stop_fill_price(_bar_obs(106.0, bar_open=105.5), 105.0, "bearish") == 105.5


def test_a_sampled_print_three_atr_through_the_stop_books_the_print():
    """The poll_stop_fill regression: a poll above the stop at 02:13, then a print
    3 ATR below at 02:14, is a gap, not continuity -- R below -1."""
    price = stop_fill_price(_poll(85.0), STOP, "bullish")
    assert price == 85.0
    assert (price - ENTRY) / RISK < -1


def test_a_stop_never_books_better_than_the_stop():
    assert stop_fill_price(_poll(95.004), STOP, "bullish") == STOP
    assert stop_fill_price(_bar_obs(94.0, bar_open=96.0), STOP, "bullish") == STOP


def test_float_noise_at_the_stop_books_the_stop():
    assert stop_fill_price(_poll(STOP - 1e-9), STOP, "bullish") == STOP
    assert stop_fill_price(_bar_obs(94.0, bar_open=STOP - 1e-9), STOP, "bullish") == STOP


# --- limit fill prices (entry and target) -------------------------------------

def test_a_continuous_poll_through_the_limit_fills_at_the_limit():
    assert limit_fill_price(_poll(99.9), ENTRY, "buy", continuous=True) == ENTRY


def test_the_first_print_after_a_gap_below_a_buy_limit_fills_at_the_print():
    assert limit_fill_price(_poll(97.0), ENTRY, "buy", continuous=False) == 97.0


def test_a_gap_target_fills_at_the_better_print_for_a_sell():
    assert limit_fill_price(_poll(112.0), TARGET, "sell", continuous=False) == 112.0
    assert limit_fill_price(_poll(112.0), TARGET, "sell", continuous=True) == TARGET


def test_a_bar_that_opened_through_the_limit_fills_at_its_open():
    assert limit_fill_price(_bar_obs(96.5, bar_open=97.0), ENTRY, "buy", continuous=True) == 97.0
    assert limit_fill_price(_bar_obs(99.0, bar_open=100.5), ENTRY, "buy", continuous=False) == ENTRY


def test_a_limit_never_fills_worse_than_its_level():
    assert limit_fill_price(_poll(101.0), ENTRY, "buy", continuous=False) == ENTRY
    assert limit_fill_price(_poll(108.0), TARGET, "sell", continuous=False) == TARGET


def test_float_noise_at_the_limit_fills_at_the_limit():
    assert limit_fill_price(_poll(ENTRY - 1e-9), ENTRY, "buy", continuous=False) == ENTRY


def test_sub_dollar_limit_uses_the_fine_grid():
    assert limit_fill_price(_poll(0.4998), 0.5, "buy", continuous=False) == 0.4998


def test_unknown_side_raises():
    with pytest.raises(ValueError):
        limit_fill_price(_poll(99.0), ENTRY, "bullish", continuous=True)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_ext_fills.py`
Expected: FAIL — `ImportError: cannot import name 'MINUTE_SOURCE' from 'swingbot.core.planning.ext_prints'`.

- [ ] **Step 3: Implement in `swingbot/core/planning/ext_prints.py`**

Add `import pandas as pd` (type use only) and the two source constants; then
the four functions with the signatures and rules of the Interfaces block.
`bar_observations` sorts by index (`bars.sort_index()`) and, per row, builds
the adverse then the favourable `PrintObs` from `row["low"]`/`row["high"]`
(bearish swaps them), `bar_open=float(row["open"])`,
`at=timestamp.isoformat()`. Prices go through `float(...)` so numpy scalars
never reach a JSON doc.

The half-tick snap is one private helper both price functions use:

```python
def _snap(reference: float | None, level: float) -> float | None:
    """None when there is no reference or it sits within half a tick of `level`."""
    if reference is None or abs(reference - level) <= fills.half_tick(level):
        return None
    return float(reference)
```

`stop_fill_price`: `ref = _snap(obs.bar_open if obs.bar_open is not None else obs.price, stop)`;
`return float(stop) if ref is None else float(fills.gap_stop_fill(ref, stop, direction))`.
`limit_fill_price`: validate `side` first; poll reference is `None` when
`continuous`; then `_snap`; `min`/`max` by side. Extend the module docstring
with one paragraph: "Observations: two per minute bar, adverse extreme first
(stop-first), or one sampled per poll. Fill prices: a stop at the stop or the
gap open/print, never better; a limit at the level or the better gap price,
never worse."

- [ ] **Step 4: Run this task's tests and V267-6's**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_ext_fills.py
python scripts/dev/testrun.py file tests/planning/test_ext_prints.py
```
Expected: both `0 failed`, `0 xfailed` (`test_module_is_pure` still holds:
no logging, no `plan_manager`).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/planning/ext_prints.py tests/planning/test_ext_fills.py
git commit -m "feat(v267): minute-bar observations and resting fill prices (V267-7)"
```

