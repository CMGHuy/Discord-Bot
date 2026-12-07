# v267 — 23h plan lifecycle, part 3: clock (V267-8, V267-9)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them. This part moves the PlanManager onto
v266's clock: the poll runs in every live phase, near-stop arms in every live
phase, one session label replaces two copies, and the watched-print rule,
continuity and every day bucket key off `trade_date`. It defines the two
predicates part 4 builds on (`ext_phase`, `resting_model`) but changes no leg
rule; which legs act outside `regular` is V267-10..V267-12's job.

Both tasks edit `swingbot/core/planning/plan_manager.py` and run in order
(V267-8, then V267-9). v266 must be merged first: before V267-8 starts,
`git grep -n "def session_phase" swingbot/core/market/session.py` must hit.
Under `SESSION_MODEL=rth` every change here is byte-identical to today; each
task pins that with tests that set `config.SESSION_MODEL = "rth"`.

# Phase 3 — Clock

### Task V267-8: PlanManager live gate, near-stop arms, one session label

**Model:** opus — widens the one gate that decides whether any live plan is stepped at all; a wrong phase test either stops monitoring open positions or steps them on a dead tape.

**Files:**
- Modify: `swingbot/core/market/session.py` (add `session_label` after v266's `session_phase`)
- Modify: `swingbot/core/planning/plan_manager.py:24-26` (imports), `:102-107` (`_session_label` deleted), `:130` (`quote_stamp`), `:288-291` (`_arms_near_stop`), `:727-760` (`poll` gate and its comment); add `_poll_window`, `ext_phase`, `resting_model` next to `_arms_near_stop`
- Modify: `swingbot/core/planning/rebuild.py:19,50-56` (the copy becomes a re-export)
- Create: `tests/planning/test_plan_manager_live_gate.py` (suite `planning-plans`)
- Modify (rth pins, old results kept): `tests/planning/test_plan_manager_poll_window.py`, `tests/planning/test_trade_monitor_wiring.py`, `tests/planning/test_near_stop_event.py`, `tests/planning/test_plan_manager_session.py`, `tests/planning/test_rebuild.py`, `tests/planning/test_plan_manager_shared_quote.py`

The last three test files are not in the ledger row: they assert today's labels
or today's dark 19:30 ET poll and fail once the default model is `23x5`. They
get the same rth pin and nothing else; no other part touches them.

**Interfaces:**
- Consumes (v266, `swingbot/core/market/session.py`): `session_model() -> str`, `session_phase(now=None) -> str`, `trade_date(now=None) -> dt.date | None`, `is_market_live(now=None) -> bool`, `PHASE_REGULAR`, `LIVE_PHASES: frozenset[str]`; `config.SESSION_MODEL` (`"23x5"` | `"rth"`).
- Produces:
  - `session.session_label(now: dt.datetime | None = None) -> str` — under `23x5` exactly `session_phase(now)`; under `rth` today's `"regular" | "pre-market" | "after-hours" | "closed"`. `rebuild.session_label` is the same object (re-export); `plan_manager._session_label` no longer exists. Consumed by V267-15 and V267-23 (stamped `session`, embed wording).
  - `plan_manager.ext_phase(now=None) -> bool` — `session_model() == "23x5" and session_phase(now) in LIVE_PHASES - {PHASE_REGULAR}`. Consumed by V267-10..V267-16.
  - `plan_manager.resting_model(plan) -> bool` — `session_model() == "23x5" and getattr(plan, "ext_eligible", None) is True` (`ext_eligible` is V267-3's field; `getattr` keeps this task independent of it). Consumed by V267-10..V267-14.
  - `plan_manager` imports `is_market_live`, `session_phase`, `trade_date`, `session_model`, `PHASE_REGULAR`, `LIVE_PHASES` by name, so later tasks and tests monkeypatch `plan_manager.<name>`. `trade_date` is first called in V267-9. `is_quiet_hours` and `is_regular_session` stay imported (the rth branch and existing monkeypatches use them).

**Rules this task fixes.**
- Poll gate (`INTRADAY_RTH_ONLY` true): `23x5` steps plans when `is_market_live(now)` (overnight, premarket, regular, afterhours), dark in `pause` and `closed`; `QUIET_HOURS_*_BERLIN` no longer matter there. `rth` keeps today's `not is_quiet_hours(now)` byte for byte. `INTRADAY_RTH_ONLY=false` stays round the clock in both.
- Near-stop: `23x5` arms in every live phase (`is_market_live`); `rth` keeps `is_regular_session`.
- The local `regular` in `poll` (`:760`) and the feed's `"regular" | "extended"` close label are unchanged.
- Between this task and V267-10..V267-12 the plans stepped outside `regular` use today's leg rules; nothing ships until the branch is complete.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_plan_manager_live_gate.py`

```python
"""v267 § 5: the PlanManager runs in every v266 live phase; near-stop arms in
every live phase; one session label. Injected clock, no network. 2026-08-27 is
a Thursday (EDT, Berlin = ET + 6 h); 08-28 Friday, 08-29/30 Saturday/Sunday."""
import datetime as dt
import types

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager, rebuild
from swingbot.core.planning.plan_manager import PlanManager, quote_stamp
from swingbot.core.planning.plan_store import PlanStore
from tests.fake_feed import FakePriceFeed
from tests.planning.test_plan_manager_active import _active


def _et(month, day, hh, mm=0):
    return dt.datetime(2026, month, day, hh, mm, tzinfo=US_MARKET_TZ)


OVERNIGHT = _et(8, 27, 2)        # 08:00 Berlin: polled today too
PRE = _et(8, 27, 8)
RTH = _et(8, 27, 12)
AFTER = _et(8, 27, 16, 30)       # 22:30 Berlin: polled today too
LATE_AFTER = _et(8, 27, 19, 30)  # 01:30 Berlin: quiet today
PAUSE = _et(8, 27, 20, 30)
LATE_NIGHT = _et(8, 27, 22)      # overnight dated Friday; 04:00 Berlin: quiet today
FRIDAY_LATE = _et(8, 28, 20, 30)  # the week closed at 20:00
SATURDAY = _et(8, 29, 12)
SUNDAY_EARLY = _et(8, 30, 20, 59)
SUNDAY_OPEN = _et(8, 30, 21)


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "QUIET_HOURS_START_BERLIN", 23)
    monkeypatch.setattr(config, "QUIET_HOURS_END_BERLIN", 8)
    monkeypatch.setattr(config, "PYRAMIDING_ENABLED", False)


def _stepped(monkeypatch, now, price=99.0) -> bool:
    """Whether poll(now) stepped the plan at all -- the gate alone, whatever
    the leg rules (part 4) then do with the price."""
    calls = []
    monkeypatch.setattr(PlanManager, "_step_safely",
                        lambda self, plan, p, when: calls.append(when) or [])
    feed = FakePriceFeed()
    feed.set_series("AAPL", [price])
    store = PlanStore()
    store.add(_active())
    PlanManager(store, feed.get_price).poll(now=now)
    return calls == [now]


# --- the poll gate ----------------------------------------------------------------

@pytest.mark.parametrize("now", [OVERNIGHT, PRE, RTH, AFTER, LATE_AFTER, LATE_NIGHT,
                                 SUNDAY_OPEN])
def test_every_live_phase_steps_the_plans(monkeypatch, now):
    assert _stepped(monkeypatch, now)


@pytest.mark.parametrize("now", [PAUSE, FRIDAY_LATE, SATURDAY, SUNDAY_EARLY])
def test_pause_and_closed_are_dark(monkeypatch, now):
    assert not _stepped(monkeypatch, now)


def test_the_berlin_quiet_window_no_longer_decides_under_23x5(monkeypatch):
    monkeypatch.setattr(config, "QUIET_HOURS_START_BERLIN", 8)   # inverted: quiet all day
    monkeypatch.setattr(config, "QUIET_HOURS_END_BERLIN", 23)
    assert _stepped(monkeypatch, RTH)


@pytest.mark.parametrize("now, stepped", [
    (OVERNIGHT, True), (PRE, True), (RTH, True), (AFTER, True),
    (LATE_AFTER, False), (PAUSE, False), (LATE_NIGHT, False), (SATURDAY, False),
])
def test_rth_model_keeps_the_berlin_quiet_window(monkeypatch, now, stepped):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert _stepped(monkeypatch, now) is stepped


@pytest.mark.parametrize("model", ["23x5", "rth"])
def test_rth_only_off_steps_through_the_pause(monkeypatch, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    assert _stepped(monkeypatch, PAUSE)


# --- near-stop ---------------------------------------------------------------------

def _near(now, price=96.0):
    return PlanManager(PlanStore(), lambda t: 0.0)._near_stop_event(_active(), price, now)


@pytest.mark.parametrize("now", [OVERNIGHT, PRE, AFTER, LATE_NIGHT])
def test_near_stop_arms_in_every_live_phase(now):
    assert [e.transition for e in _near(now)] == ["near_stop"]


@pytest.mark.parametrize("now", [PAUSE, SATURDAY])
def test_near_stop_stays_unarmed_in_pause_and_closed(now):
    assert _near(now) == []


@pytest.mark.parametrize("now", [PRE, AFTER, LATE_NIGHT])
def test_rth_model_keeps_near_stop_regular_only(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert _near(now) == []


def test_the_23x5_near_stop_gate_is_is_market_live(monkeypatch):
    seen = []
    monkeypatch.setattr(plan_manager, "is_market_live", lambda now=None: seen.append(now) or True)
    assert plan_manager._arms_near_stop(PAUSE) is True
    assert seen == [PAUSE]


def test_a_premarket_poll_emits_near_stop():
    feed = FakePriceFeed()
    feed.set_series("AAPL", [96.0])
    store = PlanStore()
    store.add(_active())
    events = PlanManager(store, feed.get_price).poll(now=PRE)
    assert [e.transition for e in events] == ["near_stop"]


# --- one session label ---------------------------------------------------------------

@pytest.mark.parametrize("now, label", [
    (OVERNIGHT, "overnight"), (PRE, "premarket"), (RTH, "regular"),
    (_et(8, 27, 17), "afterhours"), (PAUSE, "pause"), (SATURDAY, "closed"),
])
def test_session_label_is_the_phase_under_23x5(now, label):
    assert session.session_label(now) == label == session.session_phase(now)


@pytest.mark.parametrize("now, label", [
    (OVERNIGHT, "closed"), (PRE, "pre-market"), (RTH, "regular"),
    (_et(8, 27, 17), "after-hours"), (PAUSE, "closed"), (SATURDAY, "closed"),
])
def test_session_label_keeps_todays_words_under_rth(monkeypatch, now, label):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert session.session_label(now) == label


def test_there_is_one_session_label():
    assert rebuild.session_label is session.session_label
    assert not hasattr(plan_manager, "_session_label")


def test_quote_stamp_carries_the_phase():
    at = OVERNIGHT.astimezone(dt.timezone.utc) - dt.timedelta(seconds=3)
    q = QuoteDetail(symbol="AAPL", price=99.0, trade_at=at, bid=None, ask=None,
                    quote_at=None, source="alpaca-iex")
    assert quote_stamp(q, OVERNIGHT)["session"] == "overnight"


# --- the two predicates part 4 builds on ---------------------------------------------

@pytest.mark.parametrize("now, expected", [
    (OVERNIGHT, True), (PRE, True), (RTH, False), (AFTER, True),
    (LATE_NIGHT, True), (PAUSE, False), (SATURDAY, False),
])
def test_ext_phase_is_a_live_phase_other_than_regular(now, expected):
    assert plan_manager.ext_phase(now) is expected


@pytest.mark.parametrize("now", [OVERNIGHT, PRE, AFTER, LATE_NIGHT])
def test_ext_phase_is_never_true_under_rth(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert plan_manager.ext_phase(now) is False


@pytest.mark.parametrize("eligible, expected", [(True, True), (False, False), (None, False)])
def test_resting_model_needs_23x5_and_a_stamped_eligible_plan(eligible, expected):
    assert plan_manager.resting_model(types.SimpleNamespace(ext_eligible=eligible)) is expected


def test_resting_model_reads_a_pre_v267_plan_as_off():
    assert plan_manager.resting_model(types.SimpleNamespace()) is False


def test_resting_model_is_off_under_rth(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert plan_manager.resting_model(types.SimpleNamespace(ext_eligible=True)) is False
```

- [ ] **Step 2: Pin the existing files to `rth`** (old assertions unchanged)

- `tests/planning/test_plan_manager_poll_window.py`: in the autouse `_flag_defaults`, add `monkeypatch.setattr(config, "SESSION_MODEL", "rth")`. Add one paragraph to the module docstring: "Every test here runs under `SESSION_MODEL=rth`, the byte-identical pin of the pre-v267 rules (v267 Global Constraints). The `23x5` gate is in `test_plan_manager_live_gate.py`; the `23x5` watched-print rule in `test_plan_manager_continuity.py`."
- `tests/planning/test_near_stop_event.py`: in the autouse `_pinned_flags`, add `monkeypatch.setattr(config, "SESSION_MODEL", "rth")`; module docstring line 2 becomes "ACTIVE/PARTIAL only, regular session only under `SESSION_MODEL=rth` (this file's pin; the `23x5` rule, every live phase, is in `test_plan_manager_live_gate.py`), ...".
- `tests/planning/test_trade_monitor_wiring.py::test_run_manager_tick_is_a_no_op_during_quiet_hours`: add `monkeypatch.setattr(config, "SESSION_MODEL", "rth")` beside the other setattrs, and add below it:

```python
def test_run_manager_tick_is_a_no_op_outside_the_live_phases(monkeypatch, tmp_path):
    """v267: under 23x5 the one gate is v266's is_market_live (pause, closed)."""
    from swingbot import config
    from swingbot.core.planning import plan_manager
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(plan_manager, "_MANAGER", None)
    monkeypatch.setattr(plan_manager, "is_market_live", lambda now=None: False)
    assert plan_manager.run_manager_tick() == []
```

- `tests/planning/test_plan_manager_session.py::test_after_hours_poll_is_a_no_op`: add `monkeypatch.setattr(config, "SESSION_MODEL", "rth")` (19:30 ET is 01:30 Berlin, quiet under rth; under `23x5` it is `afterhours` and `test_every_live_phase_steps_the_plans` covers it).
- `tests/planning/test_rebuild.py` and `tests/planning/test_plan_manager_shared_quote.py`: add after the imports

```python
@pytest.fixture(autouse=True)
def _rth_labels(monkeypatch):
    """The pre-v267 session words; the 23x5 phase labels are pinned in
    test_plan_manager_live_gate.py."""
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
```

- [ ] **Step 3: Run the tests to verify they fail**

Run `/replicate-prod-db` first (PlanStore is DB-backed). Then:
`python scripts/dev/testrun.py file tests/planning/test_plan_manager_live_gate.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.market.session' has no attribute 'session_label'` (collection) or `plan_manager` has no `ext_phase`.

- [ ] **Step 4: Add `session_label` to `swingbot/core/market/session.py`**

Below v266's `session_phase`:

```python
def session_label(now: dt.datetime | None = None) -> str:
    """The one session word for quote stamps and labels (v267 § 5): the v266
    phase under 23x5; under rth today's "regular" / "pre-market" /
    "after-hours" / "closed", byte-identical to the two copies it replaced
    (plan_manager._session_label, rebuild.session_label)."""
    if session_model() == "23x5":
        return session_phase(now)
    if is_regular_session(now):
        return "regular"
    if not is_tape_open(now):
        return "closed"
    return "pre-market" if now_et(now).time() < RTH_OPEN else "after-hours"
```

- [ ] **Step 5: Re-export it from `swingbot/core/planning/rebuild.py`**

Replace line 19 with `from swingbot.core.market.session import session_label  # noqa: F401  (re-export, v267)` and delete the `session_label` def (:50-56). `RTH_OPEN`, `is_regular_session`, `is_tape_open`, `now_et` are used nowhere else in the file (`grep -n "RTH_OPEN\|is_regular_session\|is_tape_open\|now_et" swingbot/core/planning/rebuild.py` prints only the import before the edit); `choose_rebuild_price` (:85) keeps calling `session_label(now)`.

- [ ] **Step 6: Move `plan_manager.py` onto the clock**

1. Imports (`:24-26`):

```python
from swingbot.core.market.session import (LIVE_PHASES, PHASE_REGULAR, RTH_OPEN, US_MARKET_TZ,
                                          is_market_live, is_quiet_hours, is_regular_session,
                                          is_tape_open, now_et, nyse_calendar, session_close,
                                          session_date, session_label, session_model,
                                          session_phase, trade_date)
```

2. Delete `_session_label` (`:102-107`); in `quote_stamp` (`:130`) the key becomes `"session": session_label(now),`.

3. Replace `_arms_near_stop` (`:288-291`) and add the three helpers right after it:

```python
def _arms_near_stop(now) -> bool:
    """v152 D1 / v267 § 5: under 23x5 near_stop arms in every live phase;
    under rth in the regular NYSE session only, whatever INTRADAY_RTH_ONLY says."""
    if session_model() == "23x5":
        return is_market_live(now)
    return is_regular_session(now)


def _poll_window(now=None) -> bool:
    """Whether poll() steps plans at all (INTRADAY_RTH_ONLY on). 23x5: every v266
    live phase, dark in pause and closed. rth: the operator's Berlin window,
    not quiet hours -- the pre-v267 rule, unchanged."""
    if session_model() == "23x5":
        return is_market_live(now)
    return not is_quiet_hours(now)


def ext_phase(now=None) -> bool:
    """v267: a live phase other than regular under 23x5 -- the phases whose
    leg rules part 4 changes. Always False under rth."""
    return session_model() == "23x5" and session_phase(now) in LIVE_PHASES - {PHASE_REGULAR}


def resting_model(plan) -> bool:
    """v267: the plan rests its entry and target legs outside regular -- 23x5
    and ext_eligible stamped True at issue. A plan issued before v267
    (ext_eligible None or absent) behaves as EXT_ENTRIES=off."""
    return session_model() == "23x5" and getattr(plan, "ext_eligible", None) is True
```

4. In `poll`, the gate line `:752` becomes `if config.INTRADAY_RTH_ONLY and not _poll_window(now):` (same branch count: complexity stays 19). Replace the first comment paragraph of `poll` ("One gate, and only one (2026-09-14 ...)") with:

```python
        # One gate, and only one: _poll_window. Under SESSION_MODEL=23x5 (v267)
        # that is v266's live clock -- overnight, premarket, regular,
        # afterhours -- dark only in the 20:00-21:00 pause and while the week
        # is closed. Under rth it is still the operator's Berlin window (not
        # quiet hours, 2026-09-14). Inside it the FULL state machine runs;
        # which legs act outside regular is decided per leg (ext_phase,
        # resting_model), not here.
```

Keep the v70 history paragraph and the `INTRADAY_RTH_ONLY=false` note below it as they are.

- [ ] **Step 7: Run the new tests and every pinned file**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_live_gate.py tests/planning/test_plan_manager_poll_window.py tests/planning/test_trade_monitor_wiring.py tests/planning/test_near_stop_event.py tests/planning/test_plan_manager_session.py tests/planning/test_rebuild.py tests/planning/test_plan_manager_shared_quote.py tests/planning/test_plan_manager_market_open.py tests/market/test_session.py`
Expected: all pass, `0 failed`, `0 xfailed`.

Then `python scripts/dev/complexity_gate.py` — Expected: no new violation (`poll` stays at 19, every new function < 15).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/market/session.py swingbot/core/planning/plan_manager.py swingbot/core/planning/rebuild.py tests/planning/test_plan_manager_live_gate.py tests/planning/test_plan_manager_poll_window.py tests/planning/test_trade_monitor_wiring.py tests/planning/test_near_stop_event.py tests/planning/test_plan_manager_session.py tests/planning/test_rebuild.py tests/planning/test_plan_manager_shared_quote.py
git commit -m "feat(v267): plan manager runs in every live phase, one session label (V267-8)"
```

### Task V267-9: Watched print and continuity on `trade_date`

**Model:** opus — the watched-print rule decides whether a stop books at the level or at the gap, and was once wrong in a way that wrote a better-than-traded exit into realised P&L (2026-09-14).

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` — imports (add `market_today`); add `bucket_day`, `live_print`, `_print_moment`, `_print_at`, `PlanManager._watch`; `poll` `:799-819` (the watched block becomes one `_watch` call); `_continuous` `:1088`
- Create: `tests/planning/test_plan_manager_continuity.py` (suite `planning-plans`)
- Modify: `tests/planning/test_plan_manager_poll_window.py` (the 2026-09-14 regression re-anchored under `23x5`; the original test stays, under the file's rth pin from V267-8)

The remaining day stamps and `market_open.py` move in V267-9b (split for size).

**Interfaces:**
- Consumes: V267-8 — `plan_manager` imports `session_model`, `session_phase`, `trade_date`, `PHASE_REGULAR`, `LIVE_PHASES`; the poll-window file's rth pin.
- Produces:
  - `plan_manager.bucket_day(now=None) -> str` — `(trade_date(now) or market_today(now)).isoformat()`: one bucket per 23h trade date, the ET date in `pause`/`closed`; under `rth` equal to `session_date(now)`. Consumed by V267-9b and V267-10..V267-16 for every day stamp.
  - `plan_manager.live_print(now, trade_at: str | None) -> bool` — `trade_at` is the print's ISO stamp (naive reads as UTC, unparseable as untimed). `rth`: `is_tape_open(now)`, `trade_at` ignored (today's rule). `23x5`: `True` in `regular` (today's rule inside regular hours, timed or not); `False` outside the live phases; otherwise `True` only for a timed print, not after `now`, printed in the current phase instance (`session_phase(printed) == session_phase(now)` and `trade_date(printed) == trade_date(now)`). Consumed by V267-11 (which prints are observations).
  - `PlanManager._last_seen: dict[str, tuple[str, float]]` — `plan_id -> (bucket_day, price)`, memory only; `PlanManager._watch(plan, price, now, detail) -> None` records it.

**Rules this task fixes.**
- 2026-09-14 kept on the new clock: at 02:00 ET a print stamped in yesterday's after-hours, or untimed (yfinance `prepost=True`), is not live, not recorded, and makes nothing continuous.
- Continuity is per trade date: Friday's last-seen print never makes Sunday 21:00's first print continuous; the 20:00-21:00 pause starts a new bucket, so the 21:00 crossing is a gap. A restart empties `_last_seen`: the next crossing is a gap.
- Production prints carry `QuoteDetail.trade_at` through `QuotePrices.details`. With `MARKETDATA_LAYER=off` (`_price_batch_fn` returns a plain dict) every print is untimed, so outside `regular` under `23x5` nothing is watched and every crossing books as a gap: pessimistic, never flattering.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_plan_manager_continuity.py`

```python
"""v267 § 5: the watched print, continuity and day buckets on v266's trade_date.
Injected clock, no network. 2026-08-26 Wednesday .. 08-31 Monday (EDT)."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ, session_date
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import PlanManager, QuotePrices, bucket_day, live_print
from swingbot.core.planning.plan_store import PlanStore
from tests.fake_feed import FakePriceFeed
from tests.planning.test_plan_manager_active import _active


def _et(month, day, hh, mm=0):
    return dt.datetime(2026, month, day, hh, mm, tzinfo=US_MARKET_TZ)


RTH = _et(8, 27, 12)
SENTINEL = "2099-01-01"


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "PYRAMIDING_ENABLED", False)


@pytest.fixture
def sentinel(monkeypatch):
    monkeypatch.setattr(plan_manager, "bucket_day", lambda now=None: SENTINEL)


class _Tape:
    """price_batch_fn: one timed print per poll, the last one repeated."""

    def __init__(self, *prints):
        self.prints = list(prints)          # (price, trade_at datetime)

    def __call__(self, tickers):
        price, at = self.prints.pop(0) if len(self.prints) > 1 else self.prints[0]
        q = QuoteDetail(symbol="AAPL", price=price, trade_at=at, bid=price - 0.02,
                        ask=price + 0.02, quote_at=at, source="alpaca-iex")
        return QuotePrices({"AAPL": price}, {"AAPL": q})


def _env(tape):
    store = PlanStore()
    store.add(_active())
    return store, PlanManager(store, lambda t: pytest.fail("serial price seam"),
                              price_batch_fn=tape)


def _feed_env(prices):
    feed = FakePriceFeed()
    feed.set_series("AAPL", list(prices))
    store = PlanStore()
    store.add(_active())
    return store, feed


def _iso(at):
    return at.isoformat() if isinstance(at, dt.datetime) else at


# --- live_print --------------------------------------------------------------------

@pytest.mark.parametrize("now, trade_at, live", [
    (_et(8, 27, 2), _et(8, 26, 19, 55), False),       # yesterday's after-hours at 02:00
    (_et(8, 27, 2), _et(8, 26, 21, 30), True),        # the same overnight session
    (_et(8, 27, 8, 30), _et(8, 27, 8, 29), True),
    (_et(8, 27, 8, 30), _et(8, 27, 3, 59), False),    # overnight print, premarket poll
    (RTH, None, True),                                # regular keeps today's rule
    (RTH, _et(8, 26, 19), True),
    (_et(8, 27, 17), _et(8, 27, 17, 1), False),       # stamped after the poll
    (_et(8, 27, 20, 30), _et(8, 27, 20, 29), False),  # pause
    (_et(8, 29, 12), _et(8, 29, 11, 59), False),      # Saturday
    (_et(8, 27, 8, 30), "2026-08-27T12:29:00", True),  # naive = UTC = 08:29 ET
    (_et(8, 27, 8, 30), "not-a-time", False),
])
def test_live_print_is_a_print_from_the_current_phase(now, trade_at, live):
    assert live_print(now, _iso(trade_at)) is live


def test_untimed_print_in_overnight_is_not_live():
    assert live_print(_et(8, 27, 2), None) is False
    store, feed = _feed_env([99.0])
    mgr = PlanManager(store, feed.get_price)
    assert mgr.poll(now=_et(8, 27, 2)) == []
    assert "p1" not in mgr._last_seen and store.get("p1").first_seen_price is None


@pytest.mark.parametrize("now, trade_at, live", [
    (_et(8, 27, 2, 30), None, False), (_et(8, 27, 2, 30), _et(8, 27, 2, 29), False),
    (_et(8, 27, 8, 30), None, True), (RTH, None, True), (_et(8, 27, 21, 30), None, False),
])
def test_rth_model_keeps_the_tape_window(monkeypatch, now, trade_at, live):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert live_print(now, _iso(trade_at)) is live


# --- bucket_day ----------------------------------------------------------------------

@pytest.mark.parametrize("now, day", [
    (_et(8, 26, 21, 30), "2026-08-27"),   # overnight belongs to the next trade date
    (_et(8, 27, 2), "2026-08-27"),
    (_et(8, 27, 19, 59), "2026-08-27"),
    (_et(8, 27, 20, 30), "2026-08-27"),   # pause: no trade date, the ET date
    (_et(8, 28, 21), "2026-08-28"),       # Friday night, closed
    (_et(8, 30, 21, 30), "2026-08-31"),   # Sunday night opens Monday
])
def test_bucket_day_is_the_trade_date(now, day):
    assert bucket_day(now) == day


@pytest.mark.parametrize("now", [_et(8, 26, 21, 30), _et(8, 27, 2), RTH, _et(8, 27, 20, 30),
                                 _et(8, 29, 12), _et(8, 30, 21, 30)])
def test_bucket_day_is_session_date_under_rth(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert bucket_day(now) == session_date(now)


# --- continuity ----------------------------------------------------------------------

def test_a_watched_overnight_print_is_continuous_within_its_trade_date():
    store, mgr = _env(_Tape((99.0, _et(8, 27, 0, 59))))
    assert mgr.poll(now=_et(8, 27, 1)) == []
    assert mgr._last_seen["p1"] == ("2026-08-27", 99.0)
    assert store.get("p1").first_seen_price == 99.0
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 8, 30)) is True
    assert mgr._continuous(store.get("p1"), 95.0, now=RTH) is True


def test_a_friday_last_seen_does_not_make_sundays_first_print_continuous():
    store, mgr = _env(_Tape((99.0, _et(8, 28, 18, 59)), (98.0, _et(8, 30, 21, 4))))
    mgr.poll(now=_et(8, 28, 19))
    assert mgr._last_seen["p1"] == ("2026-08-28", 99.0)
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 30, 21, 5)) is False
    mgr.poll(now=_et(8, 30, 21, 5))
    assert mgr._last_seen["p1"] == ("2026-08-31", 98.0)


def test_the_pause_breaks_continuity():
    store, mgr = _env(_Tape((99.0, _et(8, 27, 19, 58))))
    mgr.poll(now=_et(8, 27, 19, 59))
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 19, 59)) is True
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 21)) is False


def test_restart_makes_the_next_crossing_a_gap(monkeypatch):
    tape = _Tape((99.0, _et(8, 27, 0, 59)))
    store, mgr = _env(tape)
    mgr.poll(now=_et(8, 27, 1))
    restarted = PlanManager(store, lambda t: pytest.fail("serial price seam"),
                            price_batch_fn=tape)
    assert restarted._last_seen == {}
    assert restarted._continuous(store.get("p1"), 95.0, now=_et(8, 27, 1, 5)) is False
    # end to end under rth, where the booking rules are today's
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    store, feed = _feed_env([99.0, 88.0])
    PlanManager(store, feed.get_price).poll(now=_et(8, 27, 10))
    events = PlanManager(store, feed.get_price).poll(now=RTH)
    assert [e.transition for e in events] == ["closed"]
    assert events[0].detail["exit_price"] == 88.0      # the print, not the stop


def test_the_watched_print_and_continuity_use_bucket_day(sentinel):
    store, feed = _feed_env([99.0])
    mgr = PlanManager(store, feed.get_price)
    mgr.poll(now=RTH)
    assert mgr._last_seen["p1"] == (SENTINEL, 99.0)
    assert mgr._continuous(store.get("p1"), 95.0, now=RTH) is True
```

And in `tests/planning/test_plan_manager_poll_window.py`, below `test_a_tick_before_the_tape_opens_does_not_make_the_rth_fill_continuous` (unchanged, under the file's rth pin), add the re-anchored copy and its imports (`from swingbot.core.marketdata.shared.kinds import QuoteDetail`; `QuotePrices` beside `PlanManager` from `plan_manager`):

```python
def test_yesterdays_after_hours_print_is_not_a_live_overnight_print(tmp_path, monkeypatch):
    """The 2026-09-14 regression on v266's clock (v267 § 5). Under 23x5, 02:00 ET
    is a live overnight phase, so the poll runs; the quote it gets is
    yesterday's 19:55 after-hours print. Printed in another phase, it is not a
    live print: not recorded, and the open's gap books at the gap."""
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    yesterday = dt.datetime(2026, 8, 26, 19, 55, tzinfo=US_MARKET_TZ)
    quote = QuoteDetail(symbol="AAPL", price=99.0, trade_at=yesterday, bid=98.98,
                        ask=99.02, quote_at=yesterday, source="alpaca-iex")
    store = PlanStore()
    store.add(_active())
    mgr = PlanManager(store, lambda t: pytest.fail("serial price seam"),
                      price_batch_fn=lambda tickers: QuotePrices({"AAPL": 99.0},
                                                                 {"AAPL": quote}))
    assert mgr.poll(now=dt.datetime(2026, 8, 27, 2, 0, tzinfo=US_MARKET_TZ)) == []
    assert "p1" not in mgr._last_seen and store.get("p1").first_seen_price is None
    assert mgr._continuous(store.get("p1"), 95.0, now=RTH) is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run `/replicate-prod-db` first (skip if V267-8 synced the replica this session). Then:
`python scripts/dev/testrun.py file tests/planning/test_plan_manager_continuity.py`
Expected: FAIL — `ImportError: cannot import name 'bucket_day' from 'swingbot.core.planning.plan_manager'`.

- [ ] **Step 3: Add the bucket and the live-print rule to `plan_manager.py`**

Add `market_today` to the `session` import block (`session_date` stays until V267-9b). Module level, next to V267-8's helpers:

```python
def bucket_day(now=None) -> str:
    """v267 § 5: the day key of _last_seen and of every session stamp -- the
    v266 trade date (one bucket per 23h trade date), the ET date in pause and
    closed. Under rth it equals session_date(now)."""
    return (trade_date(now) or market_today(now)).isoformat()


def _print_moment(trade_at: str | None) -> datetime | None:
    """The print's instant from its ISO stamp (naive = UTC), or None."""
    if not trade_at:
        return None
    try:
        moment = datetime.fromisoformat(str(trade_at))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _print_at(detail) -> str | None:
    """The ISO trade stamp of a poll's QuoteDetail; None when untimed or absent."""
    at = getattr(detail, "trade_at", None)
    return at.isoformat() if at is not None else None
```

`live_print(now, trade_at: str | None) -> bool` applies the Interfaces rule in this order: rth → `is_tape_open(now)`; `session_phase(now) == PHASE_REGULAR` → `True`; phase not in `LIVE_PHASES` or `_print_moment(trade_at)` is None → `False`; else moment `<=` the clock (`now`, or `datetime.now(timezone.utc)` when `now is None`) and same phase and same `trade_date`. Its docstring carries the 2026-09-14 story from the old `poll` comment in three lines (prepost=True returns yesterday's after-hours print at 02:00 ET; recording it filled a gapped stop AT the stop; a print is live only when printed in the current phase).

- [ ] **Step 4: Move the watched block into `PlanManager._watch`**

1. `poll` `:799-819`: the whole `if is_tape_open(now): ...` block, comment included, becomes `self._watch(plan, price, now, details.get(plan.ticker))` (complexity of `poll` drops by 2).
2. New method after `_continuous`:

```python
    def _watch(self, plan: TradePlanV2, price: float, now, detail) -> None:
        """Record a LIVE print (live_print) as watched: _continuous() lets a stop
        breach book AT the stop on the claim we watched the tape cross it, so
        only a print from the current phase may count. Memory only: after a
        restart the next crossing is a gap."""
        if not live_print(now, _print_at(detail)):
            return
        if plan.first_seen_price is None:
            plan.first_seen_price = float(price)
            self.store.update(plan)
        self._last_seen[plan.plan_id] = (bucket_day(now), price)
```

3. `_continuous` `:1088`: `if seen is None or seen[0] != bucket_day(now):`.

- [ ] **Step 5: Run this task's tests and the files pinning the old rules**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_continuity.py tests/planning/test_plan_manager_poll_window.py tests/planning/test_plan_manager_live_gate.py tests/planning/test_plan_manager_fills.py tests/planning/test_plan_manager_shared_quote.py tests/planning/test_near_stop_event.py`
Expected: all pass, `0 failed`, `0 xfailed`.

Then `python scripts/dev/complexity_gate.py` — Expected: no new violation (`poll` below 19 now; `live_print`, `_watch` < 15).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/plan_manager.py tests/planning/test_plan_manager_continuity.py tests/planning/test_plan_manager_poll_window.py
git commit -m "feat(v267): watched print and continuity on trade_date (V267-9)"
```

### Task V267-9b: Day stamps and v192 phases on `trade_date`

**Model:** sonnet — mechanical swap of six call sites onto a function V267-9 defined and tested, plus one clock-branch helper; the tests fix every value.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` — `entry_bar_position` `:480`; `_feed_bookkeeping` `:690`; `_rest_for_reclaim` `:1349`; `_step_active` `:1467`, `:1504`; `_structure_runner_step` `:1523`; drop `session_date` from the imports
- Modify: `swingbot/core/planning/market_open.py:20-21` (imports), `:104` (EXTENDED vs BEFORE), module docstring EXTENDED bullet
- Modify: `tests/planning/test_plan_manager_continuity.py` (append; created by V267-9)

**Interfaces:**
- Consumes: V267-9 — `plan_manager.bucket_day(now=None) -> str`, the test file's `_et`, `RTH`, `SENTINEL`, `sentinel` fixture and `_feed_env`. v266 — `session.PHASE_PREMARKET`, `session.PHASE_AFTERHOURS`, `session_model`, `session_phase`.
- Produces: no new public name. After this task `plan_manager` has no `session_date` attribute; every day stamp it writes (`be_armed_session`, `runner_floor_session`, `reclaim_session`, the stop-move notice's session, the structure exit's "after the completed bar" check, `entry_bar_position`'s fill day) is a `bucket_day`. Part 4 stamps with `bucket_day` too.

**Rules this task fixes.**
- Spec § 5 moves the day bucketing at `plan_manager.py:480,690,1349,1467,1504,1523` onto `trade_date`. Inside `regular` the value equals today's `session_date`, so RTH results are unchanged; outside `regular` an event at Wednesday 21:30 ET belongs to Thursday's trade date (the session whose daily bar it lands in).
- v192 waiting-market plans: under `23x5` EXTENDED means `premarket` or `afterhours`; `overnight`, `pause` and `closed` read as BEFORE (Handoff 8: v192 plans gain no overnight rule). `rth` keeps `is_tape_open`. Both clocks give the same phase on every tested moment; the change moves the module onto the one clock.

- [ ] **Step 1: Append the failing tests** to `tests/planning/test_plan_manager_continuity.py`

Add to the imports: `import pandas as pd`, `from swingbot.core.planning import market_open as mo`, `entry_bar_position` beside `bucket_day`, `from tests.planning.test_market_open import _waiting`, `from tests.planning.test_plan_manager_market_open import _bull`. Then append:

```python
# --- every day stamp goes through bucket_day (V267-9b) ----------------------------

@pytest.mark.parametrize("price, tp2, field", [
    (105.0, None, "be_armed_session"),
    (111.0, 120.0, "runner_floor_session"),
])
def test_session_stamps_use_bucket_day(sentinel, price, tp2, field):
    _, feed = _feed_env([price])          # the price only; the plan needs tp2
    store = PlanStore()
    store.add(_active(tp2=tp2) if tp2 else _active())
    PlanManager(store, feed.get_price).poll(now=RTH)
    assert getattr(store.get("p1"), field) == SENTINEL


def test_the_reclaim_session_uses_bucket_day(sentinel):
    plan = _bull()
    store = PlanStore()
    store.add(plan)
    PlanManager(store, lambda t: 0.0)._rest_for_reclaim(store.get(plan.plan_id), 101.0, RTH)
    assert store.get(plan.plan_id).reclaim_session == SENTINEL


def test_the_stop_move_notice_reads_bucket_day(sentinel, monkeypatch):
    seen = []
    monkeypatch.setattr(plan_manager, "stop_move_event",
                        lambda plan, day, min_r: seen.append(day) or None)
    store = PlanStore()
    store.add(_active())
    PlanManager(store, lambda t: 0.0)._feed_bookkeeping(store.get("p1"), [], True, RTH)
    assert seen == [SENTINEL]


@pytest.mark.parametrize("model, entered_at, position", [
    ("23x5", "2026-08-27T01:30:00+00:00", 1),   # Wed 21:30 ET: Thursday's trade date
    ("rth", "2026-08-27T01:30:00+00:00", 0),    # rth: Wednesday's ET date, as today
    ("23x5", "2026-08-27T14:00:00+00:00", 1),
    ("rth", "2026-08-27T14:00:00+00:00", 1),
])
def test_entry_bar_position_follows_the_trade_date(monkeypatch, model, entered_at, position):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    frame = pd.DataFrame({"close": [1.0, 2.0, 3.0]},
                         index=pd.to_datetime(["2026-08-26", "2026-08-27", "2026-08-28"]))
    assert entry_bar_position(frame, entered_at) == position


def test_no_session_date_is_left_in_plan_manager():
    assert not hasattr(plan_manager, "session_date")


# --- v192 waiting plans on the one clock ------------------------------------------

def _oct(day, hh, mm=0):
    return dt.datetime(2026, 10, day, hh, mm, tzinfo=US_MARKET_TZ)


@pytest.mark.parametrize("model", ["23x5", "rth"])
@pytest.mark.parametrize("now, phase", [
    (_oct(13, 16, 30), mo.EXTENDED),   # the alert day's afterhours
    (_oct(13, 20, 30), mo.BEFORE),     # pause
    (_oct(13, 21, 30), mo.BEFORE),     # overnight reads as BEFORE (Handoff 8)
    (_oct(14, 2, 30), mo.BEFORE),
    (_oct(14, 8, 0), mo.EXTENDED),
    (_oct(14, 9, 30), mo.OPEN),
])
def test_market_phase_is_the_same_on_both_clocks(monkeypatch, model, now, phase):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    assert mo.market_phase(_waiting(), now) == phase


def test_market_phase_reads_the_v266_phase_under_23x5(monkeypatch):
    monkeypatch.setattr(mo, "session_phase", lambda now=None: "premarket")
    assert mo.market_phase(_waiting(), _oct(13, 21, 30)) == mo.EXTENDED
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_continuity.py`
Expected: FAIL — `test_session_stamps_use_bucket_day` (stamp is `"2026-08-27"`, not the sentinel), `test_no_session_date_is_left_in_plan_manager`, `test_entry_bar_position_follows_the_trade_date[23x5-...01:30...]` (0, not 1), `test_market_phase_reads_the_v266_phase_under_23x5` (BEFORE).

- [ ] **Step 3: Swap every remaining day key in `plan_manager.py`**

`bucket_day` replaces `session_date` at `:480` (`fill_day = bucket_day(when)`), `:690` (`stop_move_event(plan, bucket_day(now), trail_notify_min_r())`), `:1349` (`plan.reclaim_session = bucket_day(now)`), `:1467` (`plan.runner_floor_session = bucket_day(now)`), `:1504` (`plan.be_armed_session = bucket_day(now)`), `:1523` (`if not is_regular_session(now) or bucket_day(now) <= verdict[0]:`). Line numbers are pre-V267-8; find them with `git grep -n "session_date(" swingbot/core/planning/plan_manager.py`, which must print nothing afterwards. Then remove `session_date` from the `session` import block.

Check no caller reaches it through this module: `git grep -n "plan_manager import.*session_date\|plan_manager\.session_date\|pm\.session_date" swingbot tests` must print nothing.

- [ ] **Step 4: `market_open.py` on the one clock**

Imports (`:20-21`): add `PHASE_AFTERHOURS`, `PHASE_PREMARKET`, `session_model`, `session_phase`; keep `is_tape_open`. Add above `market_phase`:

```python
def _extended(et: dt.datetime) -> bool:
    """A live extended-hours tape before the deciding open. 23x5 (v267): premarket
    or afterhours; overnight, pause and closed read as BEFORE (v267 Handoff 8:
    v192 plans gain no overnight rule). rth: the pre-v267 tape window."""
    if session_model() == "23x5":
        return session_phase(et) in (PHASE_PREMARKET, PHASE_AFTERHOURS)
    return is_tape_open(et)
```

`:104` becomes `return EXTENDED if _extended(et) else BEFORE`. In the module docstring, the EXTENDED bullet reads "EXTENDED (a live premarket or afterhours tape before the deciding open: the premarket stop-cross debounce runs)".

- [ ] **Step 5: Run this task's tests and the files pinning the stamps**

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_continuity.py tests/planning/test_plan_manager_be_session.py tests/planning/test_plan_manager_runner_session.py tests/planning/test_plan_manager_market_open.py tests/planning/test_market_open.py tests/planning/test_plan_manager_structure_exit.py tests/planning/test_gap_reclaim.py tests/planning/test_plan_manager_feed.py tests/planning/test_plan_manager_poll_window.py`
Expected: all pass, `0 failed`, `0 xfailed`.

Then `python scripts/dev/complexity_gate.py` — Expected: no new violation.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/plan_manager.py swingbot/core/planning/market_open.py tests/planning/test_plan_manager_continuity.py
git commit -m "feat(v267): day stamps and v192 phases on trade_date (V267-9b)"
```

