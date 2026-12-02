# v259 Plan A, part 4: call sites

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

This part wires the decision into every remaining place the live scan builds a plan: the SHORT lane and its requote rebuild (V259-12), the base lane's merge loop and requote rebuild (V259-13), and the strategy pass (V259-14). V259-15 then pins live/replay parity and the short-toggle long regression. Every task pins `off` byte-identical with the pre-v259 call, and every hold gives its confirmation back through a hold-specific wrapper, never `_revoke` / `_skip_rejected_plan` (their "plan rejected" log would be wrong).

**Why the requote rebuilds are gated at all.** One `IntradayContext` serves a whole pass and `decide` reads only the plan's direction and the trend, so a plan that passed in the merge loop passes again at requote. The rebuild matters because it *replaces* `item.plan_v2` with a freshly built plan that carries no `intraday_trend` stamp: the requote gate re-stamps the plan that is actually posted. Its HOLD branch (revoke the item and its cluster siblings, drop the outcome) is the defensive half the spec names (§ 2). The second hold-row insert of the same pass loses on the table key (`held_at` = the pass time), so one pass writes one row per key.

# Phase 7: Call sites

### Task V259-12: Short lane and short requote wiring

**Model:** opus — the SHORT lane runs a second plan build (the requote) outside `qualify_short_item`; a missed re-stamp or a hold that keeps its confirmation is silent

**Files:**
- Modify: `swingbot/core/scanning/short_run.py` (`from . import (...)`, `_qualify_context`, `_qualified_items`, `_bare_context`, `_rebuild_fn`, new `_gate_requote`, `_lane_state`)
- Create: `tests/scanning/test_intraday_short_lane.py`

**Interfaces:**
- Consumes: V259-10 `intraday_scan.context_for_pass()` (None under off, no fetch); V259-10b `intraday_scan.gate_plan(plan, ctx, *, sector, repo=None) -> Decision` and `intraday_scan.record_verdict(verdict, ctx, *, sector_of) -> bool`; V259-11 `QualifyContext.intraday` (last field), `qualify._revoke_hold(item, context)` (reads `item.intraday_decision.reason`, so set it first), `qualify.revoke_cluster_siblings(item, context)` (existing, logs nothing); V259-6 `intraday_gate.HOLD`, `IntradayContext`, `HoldRef`, `REASON_UP`, `STAMP_KEY`; `rebuild.RebuildOutcome(kept, reason, price)` (existing, a plain dataclass). Tests: `FakeHolds` from `tests/scanning/test_intraday_scan.py` (V259-10); `PRICE`, `_attach_on_rebuild` from `tests/scanning/test_shock_plans_byte_identical.py`; `_calls`, `_functions`, `_lane_inputs` from `tests/scanning/test_shock_short_lane.py`; `NOW`, `MemoryState`, `_context`, `_items`, `_lane`, `_stock`, fixtures `offline`, `sealed`, `_no_notice_queue_write` from `tests/scanning/test_short_qualify.py`.
- Produces (index Contracts, final): `_lane_state(...)["intraday"]` (the run's `IntradayContext` or None, read once per SHORT run); `_bare_context(frames, shock_state=None, regime_day=None, intraday=None)`; `_qualify_context` passes `intraday=lane.get("intraday")`.

**Decisions the code encodes:**
- **One read per SHORT run**, in `_lane_state`, beside `regime_scan.regime_for_pass()`. `_qualify_context` is built twice per run (qualify and requote) from the same lane dict, so both see one snapshot.
- **The DB half sits beside the funnel half.** `_qualified_items` calls `intraday_scan.record_verdict(verdict, context.intraday, sector_of=lane["sector_of"])` right after `qualify.record_verdict`. Under off `context.intraday` is None and `record_verdict` returns False before any store is touched.
- **The requote gate runs only on a kept outcome with a plan and a snapshot.** A dropped rebuild already revoked through `_revoke` (a real plan rejection); under off nothing is called. On a HOLD the gate sets `item.intraday_decision`, calls `qualify._revoke_hold` and `qualify.revoke_cluster_siblings` (siblings exist only at requote time, brief § 0.10), and returns `RebuildOutcome(False, decision.reason, outcome.price)`, so `Requote.iter_fresh` logs "not posted -- intraday_trend_up" and never yields the item. `item.plan_v2_rejected` is left alone: a hold is not a plan rejection.
- The row's sector is `context.sector_of.get(ticker)` (the lane's snapshot sector map).

**Complexity:** the inner `run` of `_rebuild_fn` gains one early return (2); `_gate_requote` is about 6; the other edits add no branch.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_short_lane.py`:

```python
"""v259 V259-12: the intraday gate on the live SHORT lane and its requote rebuild."""
import dataclasses
import json
import logging
from datetime import date, datetime, timedelta

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.planning.rebuild import RebuildOutcome
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, short_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import PRICE, _attach_on_rebuild
from tests.scanning.test_shock_short_lane import _calls, _functions, _lane_inputs
from tests.scanning.test_short_qualify import (  # noqa: F401  (offline, sealed, autouse are fixtures)
    NOW, MemoryState, _context, _items, _lane, _no_notice_queue_write, _stock, offline, sealed)

LABEL = "bearish/short_universe/isolated"
LATER = NOW + timedelta(minutes=5)
VOLATILE = ("plan_id", "issued_at")
LANE = {"sector_of": {}, "etf_symbol_of": {}, "sector_frames": {}, "spy": None,
        "regime": None, "regimes": None}


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _ictx(state=it.UP, mode="shadow", short_on=False, prior=None, now=NOW):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=False, short_on=short_on,
                              now=now, session_date=date(2025, 1, 10), prior_holds=prior or {})


CTX = _ictx()


def _canon(plan):
    doc = {k: v for k, v in dataclasses.asdict(plan).items() if k not in VOLATILE}
    return json.dumps(doc, sort_keys=True, default=str)


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _run(extra, require_confirmation=False, funnel=None):
    lane = {**_lane(funnel), **extra}
    return short_run._qualified_items(_items(), require_confirmation, {"AAA": _stock()}, lane)


def test_the_lane_state_reads_the_snapshot_once(monkeypatch):
    runs = []
    monkeypatch.setattr(short_run.shock_scan, "current_label", lambda **k: None)
    monkeypatch.setattr(short_run.regime_scan, "regime_for_pass", lambda **k: None)
    monkeypatch.setattr(intraday_scan, "context_for_pass",
                        lambda *a, **k: runs.append((a, k)) or CTX)
    lane = short_run._lane_state(*_lane_inputs(monkeypatch), None)
    assert runs == [((), {})] and lane["intraday"] is CTX


def test_under_off_the_lane_state_fetches_nothing(monkeypatch):
    monkeypatch.setattr(short_run.shock_scan, "current_label", lambda **k: None)
    monkeypatch.setattr(short_run.regime_scan, "regime_for_pass", lambda **k: None)
    monkeypatch.setattr(intraday_scan.spy_intraday, "fetch_spy_15m",
                        lambda *a, **k: pytest.fail("fetched under off"))
    assert short_run._lane_state(*_lane_inputs(monkeypatch), None)["intraday"] is None


def test_the_short_run_reads_the_snapshot_only_at_its_lane_entry():
    fns = _functions(short_run)
    readers = [name for name, fn in fns.items() if _calls(fn, "context_for_pass")]
    assert readers == ["_lane_state"]
    assert len(_calls(fns["_lane_state"], "context_for_pass")) == 1


@pytest.mark.parametrize("lane, expected", [({**LANE, "intraday": CTX}, CTX),
                                            ({**LANE, "intraday": None}, None), (LANE, None)])
def test_the_qualify_context_takes_the_snapshot_from_the_lane(lane, expected):
    assert short_run._qualify_context(False, {}, lane).intraday is expected


def test_the_bare_context_carries_the_snapshot():
    assert short_run._bare_context({}).intraday is None
    assert short_run._bare_context({}, intraday=CTX).intraday is CTX


def test_off_is_byte_identical_and_writes_nothing(offline, holds):
    funnels = (ShortFunnel(), ShortFunnel())
    pre, off = _run({}, funnel=funnels[0]), _run({"intraday": None}, funnel=funnels[1])
    assert [_canon(i.plan_v2) for i in off] == [_canon(i.plan_v2) for i in pre]
    assert len(off) == 2 and all(ig.STAMP_KEY not in i.plan_v2.entry_context for i in off)
    assert not any(hasattr(i, "intraday_decision") for i in off)
    assert funnels[1].snapshot() == funnels[0].snapshot() and holds.rows == []


def test_shadow_keeps_every_item_stamps_it_and_records_the_would_hold(offline, holds):
    funnel = ShortFunnel()
    kept = _run({"intraday": _ictx(it.UP, "shadow")}, funnel=funnel)
    assert len(kept) == 2
    assert all(i.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True for i in kept)
    assert funnel.snapshot()[f"{LABEL}/intraday_trend/would_hold_up"] == 2
    assert sorted((r["horizon"], r["reason"], r["mode"], r["sector"]) for r in holds.rows) == [
        ("3m", "intraday_trend_up", "shadow", None), ("4w", "intraday_trend_up", "shadow", None)]


def test_on_holds_revokes_then_releases_on_the_next_confirming_scan(offline, holds):
    funnel = ShortFunnel()
    assert _run({"intraday": _ictx(it.UP, "on", short_on=True)}, True, funnel) == []
    assert funnel.snapshot()[f"{LABEL}/intraday_trend/intraday_trend_up"] == 2
    assert all(entry.get("trend") is None for entry in offline.entries.values())
    prior = {(r["ticker"], r["direction"], r["strategy"]):
             ig.HoldRef(r["held_at"], r["entry"], r["stop"]) for r in holds.rows}
    kept = _run({"intraday": _ictx(it.NEUTRAL, "on", short_on=True, prior=prior, now=LATER)},
                True)
    assert len(kept) == 2                                  # re-confirmed, issued
    stamps = [i.plan_v2.entry_context[ig.STAMP_KEY] for i in kept]
    assert all(s["released_at"] == LATER.isoformat() for s in stamps)
    assert sorted(r["reason"] for r in holds.rows) == [
        "intraday_trend_up", "intraday_trend_up", "released", "released"]


def _rebuilt(monkeypatch, context, item=None):
    _attach_on_rebuild(monkeypatch, short_run, lambda each: each.plan)
    item = item or _items()[0]
    return item, short_run._rebuild_fn({"AAA": _stock()}, context)(item, PRICE)


def test_the_requote_restamps_the_rebuilt_plan(sealed, holds, monkeypatch):
    item, out = _rebuilt(monkeypatch, _context(intraday=_ictx(it.UP, "shadow")))
    assert out.kept and item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert [(r["reason"], r["mode"]) for r in holds.rows] == [("intraday_trend_up", "shadow")]


def test_the_requote_under_off_is_byte_identical(sealed, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan",
                        lambda *a, **k: pytest.fail("gated under off"))
    pre_item, pre = _rebuilt(monkeypatch, _context())
    off_item, off = _rebuilt(monkeypatch, _context(intraday=None))
    assert pre.kept and off.kept and _canon(off_item.plan_v2) == _canon(pre_item.plan_v2)
    assert ig.STAMP_KEY not in off_item.plan_v2.entry_context and holds.rows == []


def test_a_requote_hold_revokes_the_item_and_its_siblings(sealed, holds, monkeypatch, caplog):
    store = MemoryState()
    item, sib = _items()
    for each in (item, sib):
        each.previous_confirmed = None
        assert store.confirm_or_update(each.result.state_key, each.result.state_value,
                                       required_confirmations=1)
    item.cluster_siblings = [sib]
    context = _context(confirmations=store, intraday=_ictx(it.UP, "on", short_on=True))
    with caplog.at_level(logging.INFO):
        _, out = _rebuilt(monkeypatch, context, item)
    assert (out.kept, out.reason, out.price) == (False, ig.REASON_UP, PRICE)
    assert item.intraday_decision.action == ig.HOLD and item.plan_v2_rejected is None
    assert all(entry.get("trend") is None for entry in store.entries.values())
    assert "held back" in caplog.text and "plan rejected" not in caplog.text


def test_a_dropped_rebuild_is_never_gated(sealed, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated a drop"))
    monkeypatch.setattr(short_run.rebuild, "rebuild_before_post",
                        lambda item, price, **k: RebuildOutcome(False, "rebuild:no_scenario", price))
    out = short_run._rebuild_fn({"AAA": _stock()}, _context(intraday=CTX))(_items()[0], PRICE)
    assert (out.kept, out.reason) == (False, "rebuild:no_scenario")
```

`_items()` yields exactly two bearish scenarios (4w, 3m: `GOLDEN_KEPT`), so `item, sib = _items()` unpacks them.

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_short_lane.py`
Expected: FAIL — `KeyError: 'intraday'` from `_lane_state`, `TypeError: _bare_context() got an unexpected keyword argument 'intraday'`, and no stamp on the shadow items.

- [ ] **Step 3: Wire the lane**

In `swingbot/core/scanning/short_run.py`:

1. Add `intraday_gate, intraday_scan` to the `from . import (...)` tuple:

```python
from . import (analyze, dedup, fetch, intraday_gate, intraday_scan, lane_overlap, qualify,
               regime_scan, rejection_recorder, runstate, scan_run, shock_scan, short_funnel,
               telemetry)
```

2. In `_qualify_context`, replace the last argument line with:

```python
        shock_state=lane.get("shock_state"), regime_day=lane.get("regime_day"),
        intraday=lane.get("intraday"))
```

3. In `_qualified_items`, directly after `qualify.record_verdict(lane.get("funnel"), verdict)`, add:

```python
        intraday_scan.record_verdict(verdict, context.intraday, sector_of=lane["sector_of"])
```

4. Replace `_bare_context` with:

```python
def _bare_context(frames, shock_state=None, regime_day=None,
                  intraday=None) -> qualify.QualifyContext:
    """A context with no lane state, for callers that pass none (tests)."""
    return qualify.QualifyContext(frames=frames, spy=None, sector_of={}, etf_symbol_of={},
                                  sector_frames={}, regime=None, regimes=None,
                                  shock_state=shock_state, regime_day=regime_day,
                                  intraday=intraday)
```

5. Replace `_rebuild_fn` with these two functions:

```python
def _gate_requote(item, context, outcome):
    """v259: re-stamp the rebuilt plan (the rebuild replaced the stamped one) and, in
    mode on, hold it: the item and its cluster siblings give their confirmations back.
    Off (no snapshot), a dropped rebuild or a missing plan return the outcome untouched."""
    plan = getattr(item, "plan_v2", None)
    if not outcome.kept or plan is None or context.intraday is None:
        return outcome
    sector = (context.sector_of or {}).get(item.result.ticker)
    decision = intraday_scan.gate_plan(plan, context.intraday, sector=sector)
    if decision.action != intraday_gate.HOLD:
        return outcome
    item.intraday_decision = decision
    qualify._revoke_hold(item, context)
    qualify.revoke_cluster_siblings(item, context)
    return rebuild.RebuildOutcome(False, decision.reason, outcome.price)


def _rebuild_fn(frames, context):
    """`Requote.iter_fresh`'s rebuild callback; a drop revokes like a build-time rejection,
    a kept plan passes the v259 intraday gate again (`_gate_requote`)."""
    def run(item, price):
        outcome = rebuild.rebuild_before_post(
            item, price, rescenario=_rescenario_for(item, frames),
            attach=_attach_for(item, context))
        if not outcome.kept:
            item.plan_v2_rejected = outcome.reason
            qualify._revoke(item, context)
            qualify.revoke_cluster_siblings(item, context)
            return outcome
        return _gate_requote(item, context, outcome)
    return run
```

6. In `_lane_state`, append to the docstring `v259: the intraday trend snapshot is built here too, once per SHORT run; None under INTRADAY_TREND_MODE=off (no fetch) or on failure.` and end the returned dict with:

```python
            "regime": regime, "regimes": regimes, "shock_state": shock_scan.current_label(),
            "regime_day": regime_scan.regime_for_pass(),
            "intraday": intraday_scan.context_for_pass()}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/scanning/test_intraday_short_lane.py
python scripts/dev/testrun.py file tests/scanning/test_shock_plans_byte_identical.py
python scripts/dev/testrun.py file tests/scanning/test_short_qualify.py
python scripts/dev/testrun.py file tests/scanning/test_shock_short_lane.py
python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py
```

Expected: PASS each. The last four are the unchanged pre-v259 pins of the SHORT lane (byte-identical plans, golden kept items, one label read, one regime pass).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/short_run.py tests/scanning/test_intraday_short_lane.py
git commit -m "feat(v259): SHORT lane intraday gate -- lane snapshot, hold rows, requote re-stamp and hold"
```

### Task V259-13: Base lane merge loop: `_keep_unless_held` and the pass snapshot

**Model:** opus — `_sync_run_scan` is complexity F 94 and the live base lane is where every long alert is born; the gate there must be one branch-free call, and a hold that keeps its confirmation can never issue

V259-13 is split (the whole base lane passed 20 KB). This task is the merge loop: the pass snapshot and `_keep_unless_held`. **V259-13b** (next, same files) gates the requote rebuild and threads the snapshot into `_rebuild_item` and `_maybe_run_strategy_pass`.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (imports; new `_revoke_hold`, `_intraday_decision`, `_keep_unless_held`; two edits inside `_sync_run_scan`)
- Create: `tests/scanning/test_intraday_base_lane.py`

**Interfaces:**
- Consumes: V259-10 `intraday_scan.context_for_pass()`; V259-10b `intraday_scan.gate_plan(plan, ctx, *, sector, repo=None) -> Decision`, `intraday_scan.STAGE` (`"intraday_trend"`); V259-6 `intraday_gate.HOLD`, `funnel_reason(decision)`, `IntradayContext`, `STAMP_KEY`; V259-11 stage `"intraday_trend"` in `short_funnel.STAGES`; existing `scan_run._attach_item_plan` :523 and module `state`. Tests: `FRAME`, `_canon`, `_long_item`, fixture `long_env` from `tests/scanning/test_shock_plans_byte_identical.py`; `FakeHolds` from `tests/scanning/test_intraday_scan.py`; `MemoryState` from `tests/scanning/test_short_qualify.py`; `_calls`, `_functions` from `tests/scanning/test_shock_short_lane.py`.
- Produces (index Contracts, final):
  - `_revoke_hold(item, require_confirmation: bool) -> None`: logs "held back" (never "plan rejected"), then `state.revoke_confirmation(state_key, state_value, previous_confirmed)` when `require_confirmation`. V259-13b reuses it.
  - `_keep_unless_held(scan_items: list, item, intraday, *, funnel, require_confirmation: bool, sector_of: Mapping) -> None`: intraday None appends exactly as before. Otherwise an item with a plan is gated through `gate_plan` and gets `item.intraday_decision`; a hold or would-hold records the `intraday_trend` funnel row with `funnel_reason`; a HOLD revokes and is not appended. An item without a plan (unmet under `!check`) is appended with `item.intraday_decision = None`.
  - Inside `_sync_run_scan`: the local `intraday` (the pass's snapshot), which V259-13b threads on.
  - Test helpers V259-13b and V259-15 reuse: `NOW`, `SECTOR`, `_ictx(state, mode, long_on, short_on)`, `_item(key)`, `_attached(direction)`, `_confirm(store, *items)`, `_keep(item, intraday, funnel, require_confirmation)`, fixtures `store` and `holds`.

**Decisions the code encodes:**
- **`_sync_run_scan` gains no branch.** Two edits here: `intraday = intraday_scan.context_for_pass()` beside `regime_day`, and `scan_items.append(item)` becomes one `_keep_unless_held(...)` call. The `complexity_gate` keeps it at 94.
- **Order (spec § 2):** after `funnel.record_item(item, "plan")` (plan attached and accepted), before dedup and before the alert loop's one-open-trade rule.
- **`!check` is gated too**, as `qualify_short_item` is for the SHORT lane: nothing is revoked (`require_confirmation` False), but the plan is stamped and the hold/would-hold row is written.
- **No `gate_rejections` row** and no `_skip_rejected_plan`: a hold is not a plan rejection.

**Complexity:** `_keep_unless_held` about 4, `_intraday_decision` about 4, `_revoke_hold` 2; `_sync_run_scan` unchanged at 94.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_base_lane.py`:

```python
"""v259 V259-13/13b: the intraday gate on the live base lane (merge loop and requote)."""
import ast
import dataclasses
import logging
from datetime import date, datetime, timezone

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, scan_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import (  # noqa: F401  (long_env is a fixture)
    FRAME, _canon, _long_item, long_env)
from tests.scanning.test_shock_short_lane import _calls, _functions
from tests.scanning.test_short_qualify import MemoryState

NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)          # Tuesday 11:20 ET
SECTOR = {"AAPL": "Information Technology"}
LABEL = "bullish/base/base"


def _ictx(state=it.DOWN, mode="shadow", long_on=False, short_on=False):
    trend = it.IntradayTrend(state=state, since=datetime(2026, 12, 1, 11, 15),
                             last_bar_close=datetime(2026, 12, 1, 11, 15), vwap=651.25,
                             ema_fast=650.5, ema_slow=651.0, raw_state=state, reason=None)
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=NOW, session_date=date(2026, 12, 1))


def _item(key="k"):
    item = _long_item()
    item.result.state_key = key
    item.all_requirements_met, item.candidate_context, item.previous_confirmed = True, None, None
    return item


def _attached(direction="bullish"):
    item = _item()
    scan_run._attach_item_plan(item, "scenario", FRAME, None, None)
    item.plan_v2 = dataclasses.replace(item.plan_v2, direction=direction)
    return item


@pytest.fixture
def store(monkeypatch):
    memory = MemoryState()
    monkeypatch.setattr(scan_run, "state", memory)
    return memory


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _confirm(store, *items):
    for item in items:
        assert store.confirm_or_update(item.result.state_key, item.result.state_value,
                                       required_confirmations=1)


def _keep(item, intraday, funnel, require_confirmation=True):
    kept = []
    scan_run._keep_unless_held(kept, item, intraday, funnel=funnel,
                               require_confirmation=require_confirmation, sector_of=SECTOR)
    return kept


def test_off_appends_exactly_as_before(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    item, funnel = _attached(), ShortFunnel()
    before = _canon(item.plan_v2)
    assert _keep(item, None, funnel) == [item]
    assert _canon(item.plan_v2) == before and ig.STAMP_KEY not in item.plan_v2.entry_context
    assert funnel.snapshot() == {} and holds.rows == [] and not hasattr(item, "intraday_decision")


def test_a_neutral_trend_stamps_and_counts_nothing(long_env, store, holds):
    item, funnel = _attached(), ShortFunnel()
    assert _keep(item, _ictx(it.NEUTRAL), funnel) == [item]
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["state"] == it.NEUTRAL
    assert funnel.snapshot() == {} and holds.rows == []


@pytest.mark.parametrize("mode, long_on, kept, reason, row_mode", [
    ("shadow", False, True, "would_hold_down", "shadow"),
    ("shadow", True, True, "would_hold_down", "shadow"),
    ("on", False, True, "would_hold_down", "shadow"),       # a disabled direction is shadow
    ("on", True, False, "intraday_trend_down", "on"),
])
def test_a_long_against_a_down_trend(long_env, store, holds, mode, long_on, kept, reason, row_mode):
    item, funnel = _attached(), ShortFunnel()
    _confirm(store, item)
    assert (_keep(item, _ictx(it.DOWN, mode, long_on), funnel) == [item]) is kept
    assert funnel.snapshot() == {f"{LABEL}/intraday_trend/{reason}": 1}
    assert [(r["reason"], r["mode"], r["sector"]) for r in holds.rows] == [
        ("intraday_trend_down", row_mode, "Information Technology")]
    assert (store.confirmed_value("k") is None) is (not kept)


def test_a_hold_logs_held_back_never_plan_rejected(long_env, store, holds, caplog):
    with caplog.at_level(logging.INFO):
        _keep(_attached(), _ictx(it.DOWN, "on", long_on=True), ShortFunnel())
    assert "held back" in caplog.text and "plan rejected" not in caplog.text


def test_under_check_a_hold_drops_but_revokes_nothing(long_env, store, holds):
    item = _attached()
    _confirm(store, item)
    assert _keep(item, _ictx(it.DOWN, "on", long_on=True), ShortFunnel(), False) == []
    assert store.confirmed_value("k") == item.result.state_value


def test_a_base_lane_short_is_held_only_by_an_up_trend(long_env, store, holds):
    on = dict(mode="on", long_on=True, short_on=True)
    assert _keep(_attached("bearish"), _ictx(it.DOWN, **on), ShortFunnel()) != []
    assert _keep(_attached("bearish"), _ictx(it.UP, **on), ShortFunnel()) == []


def test_an_item_without_a_plan_is_kept_untouched(long_env, store, holds):
    item = _item()
    assert _keep(item, _ictx(it.DOWN, "on", long_on=True), ShortFunnel()) == [item]
    assert item.intraday_decision is None and holds.rows == []


def test_the_scan_reads_the_snapshot_once_and_keeps_through_the_helper():
    fns = _functions(scan_run)
    assert [n for n, fn in fns.items() if _calls(fn, "context_for_pass")] == ["_sync_run_scan"]
    (read,) = _calls(fns["_sync_run_scan"], "context_for_pass")
    assert ast.unparse(read) == "intraday_scan.context_for_pass()"
    (keep,) = _calls(fns["_sync_run_scan"], "_keep_unless_held")
    assert [ast.unparse(a) for a in keep.args] == ["scan_items", "item", "intraday"]
    assert {k.arg: ast.unparse(k.value) for k in keep.keywords} == {
        "funnel": "funnel", "require_confirmation": "require_confirmation",
        "sector_of": "sector_of_ticker"}
    assert not _calls(fns["_sync_run_scan"], "gate_plan")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_base_lane.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.scan_run' has no attribute '_keep_unless_held'`, and the AST test finds no `context_for_pass` call.

- [ ] **Step 3: Add the helpers**

In `swingbot/core/scanning/scan_run.py`:

1. Add `from collections.abc import Mapping` after `import time`, and add `intraday_gate, intraday_scan` to the `from . import (...)` tuple:

```python
from . import (analyze, dedup, fetch, intraday_gate, intraday_scan, lane_overlap, progress_store,
               regime_scan, rejection_recorder, runstate, shock_scan, short_funnel,
               strategy_pass, telemetry)
```

2. After `_skip_rejected_plan`, add:

```python
def _revoke_hold(item, require_confirmation: bool) -> None:
    """v259: a held setup gives its confirmation back, so it re-confirms -- and can issue
    on current prices -- once the intraday trend is no longer against it (spec § 2).
    Never `_skip_rejected_plan`: a hold is not a plan rejection."""
    log.info("%s (%s, %s): held back -- intraday market trend %s; re-confirms later",
             item.result.ticker, item.result.horizon_key, item.result.trend,
             item.intraday_decision.reason)
    if require_confirmation:
        state.revoke_confirmation(item.result.state_key, item.result.state_value,
                                  item.previous_confirmed)


def _intraday_decision(item, intraday, sector_of):
    """Gate the item's attached plan (decide, stamp, row); None when off or when the item
    has no plan (unmet under `!check`, never attached)."""
    if intraday is None:
        return None
    plan = getattr(item, "plan_v2", None)
    if plan is None:
        item.intraday_decision = None
        return None
    sector = (sector_of or {}).get(item.result.ticker)
    item.intraday_decision = intraday_scan.gate_plan(plan, intraday, sector=sector)
    return item.intraday_decision


def _keep_unless_held(scan_items: list, item, intraday, *, funnel, require_confirmation: bool,
                      sector_of: Mapping) -> None:
    """v259: the merge loop's last step -- keep the item unless the intraday gate holds it.

    One call in `_sync_run_scan` (complexity F 94: no branch may be added there). Off
    (`intraday` None) appends exactly as before: nothing decided, stamped, counted or
    stored. A hold or would-hold records its `intraday_trend` funnel row; a HOLD gives
    the confirmation back and never reaches dedup or the alert loop."""
    decision = _intraday_decision(item, intraday, sector_of)
    reason = None if decision is None else intraday_gate.funnel_reason(decision)
    if reason is not None:
        funnel.record_item(item, intraday_scan.STAGE, reason)
    if decision is not None and decision.action == intraday_gate.HOLD:
        _revoke_hold(item, require_confirmation)
        return
    scan_items.append(item)
```

- [ ] **Step 4: Wire `_sync_run_scan` (two edits, no branch)**

1. Directly after `regime_day = regime_scan.regime_for_pass()`, add:

```python
    # v259: the intraday trend snapshot for this pass (SPY 15-minute bars; flips written
    # once). Never raises; None under INTRADAY_TREND_MODE=off (no fetch) or on failure.
    intraday = intraday_scan.context_for_pass()
```

2. In the merge loop, replace the line `            scan_items.append(item)` (right after `funnel.record_item(item, "plan")`, at the loop body's indentation) with:

```python
            _keep_unless_held(scan_items, item, intraday, funnel=funnel,
                              require_confirmation=require_confirmation,
                              sector_of=sector_of_ticker)
```

- [ ] **Step 5: Run test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/scanning/test_intraday_base_lane.py
python scripts/dev/testrun.py file tests/scanning/test_shock_plans_byte_identical.py
python scripts/dev/testrun.py file tests/scanning/test_gate_rejection_hooks.py
python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py
```

Expected: PASS each. The last three are pre-v259 pins of the base lane: byte-identical plans, the end-to-end `_sync_run_scan` driver under the conftest `off` pin (every item still reaches `scan_items`), and the regime threading.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `_sync_run_scan` still 94.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_intraday_base_lane.py
git commit -m "feat(v259): base lane intraday gate -- pass snapshot and _keep_unless_held in the merge loop"
```

### Task V259-13b: Base lane requote: `_rebuild_item` gate and pass threading

**Model:** opus — the requote replaces the stamped plan with a fresh one; without the re-stamp the posted plan carries no intraday stamp, and a requote hold must revoke the dedup siblings too

Second half of the V259-13 split. Runs after V259-13 (same files).

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (new `_gate_rebuilt`; `_rebuild_item`; `_maybe_run_strategy_pass` signature; two call edits inside `_sync_run_scan`)
- Modify: `tests/scanning/test_intraday_base_lane.py` (created by V259-13; append)

**Interfaces:**
- Consumes: V259-13 `_revoke_hold(item, require_confirmation)`, the `_sync_run_scan` local `intraday`, and the test helpers `SECTOR`, `_ictx`, `_item`, `_attached`, `_confirm`, `_keep`, fixtures `store`, `holds`; V259-10b `intraday_scan.gate_plan`; V259-6 `intraday_gate.HOLD`, `REASON_DOWN`, `STAMP_KEY`; existing `_skip_rejected_plan` :96, `_revoke_cluster_siblings` :559, `rebuild.RebuildOutcome(kept, reason, price)`. Tests: `PRICE`, `_attach_on_rebuild` from `tests/scanning/test_shock_plans_byte_identical.py`; `strategy_env`, `_strategy` from `tests/scanning/test_shock_state_stamp.py`.
- Produces (index Contracts, final):
  - `_rebuild_item(..., intraday=None, sector_of=None)`: a kept rebuild with a plan is gated again (`_gate_rebuilt`); a HOLD revokes the item and its cluster siblings and returns `RebuildOutcome(False, decision.reason, price)`. `sector_of` is an extra keyword beside the contract's `intraday=` (the row's sector), default None; only `_sync_run_scan` passes it.
  - `_maybe_run_strategy_pass(..., intraday=None)`: accepted and passed from `_sync_run_scan`; V259-14 forwards it to `run_strategy_pass`.

**Decisions the code encodes:**
- **The requote gate runs only on a kept outcome with a plan and a snapshot.** A drop already went through `_skip_rejected_plan` (a real rejection); under off nothing is called. `item.plan_v2_rejected` is left alone on a hold.
- **One row per pass.** The merge loop and the requote gate the same plan with the same snapshot; the requote's insert loses on the `held_at` key, while its stamp lands on the rebuilt plan, which is the one posted.
- **`_sync_run_scan` gains no branch:** two keywords on the existing `functools.partial(_rebuild_item, ...)` and one on `_maybe_run_strategy_pass(...)`.

**Complexity:** `_gate_rebuilt` about 6, `_rebuild_item` 3, `_maybe_run_strategy_pass` unchanged at 6, `_sync_run_scan` unchanged at 94.

- [ ] **Step 1: Write the failing test**

Append to `tests/scanning/test_intraday_base_lane.py`:

```python

from swingbot.core.planning.rebuild import RebuildOutcome                         # noqa: E402
from tests.scanning.test_shock_plans_byte_identical import PRICE, _attach_on_rebuild  # noqa: E402
from tests.scanning.test_shock_state_stamp import _strategy, strategy_env  # noqa: E402,F401


def _rebuild(item, **kwargs):
    return scan_run._rebuild_item(item, PRICE, fresh_data={"AAPL": FRAME}, regimes=None,
                                  regime=None, require_confirmation=True, **kwargs)


def test_the_requote_under_off_is_byte_identical(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    pre, off = _item(), _item()
    assert _rebuild(pre).kept and _rebuild(off, intraday=None, sector_of=SECTOR).kept
    assert _canon(off.plan_v2) == _canon(pre.plan_v2) and holds.rows == []
    assert ig.STAMP_KEY not in off.plan_v2.entry_context


def test_the_requote_restamps_the_rebuilt_plan_and_writes_one_row_per_pass(
        long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item, ctx = _attached(), _ictx(it.DOWN, "shadow")
    _keep(item, ctx, ShortFunnel())
    merged_plan = item.plan_v2
    out = _rebuild(item, intraday=ctx, sector_of=SECTOR)
    assert out.kept and item.plan_v2 is not merged_plan
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert len(holds.rows) == 1                     # the requote's insert lost on held_at


def test_a_requote_hold_revokes_the_item_and_its_siblings(long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item, sib = _item(), _item("k2")
    _confirm(store, item, sib)
    item.cluster_siblings = [sib]
    out = _rebuild(item, intraday=_ictx(it.DOWN, "on", long_on=True), sector_of=SECTOR)
    assert (out.kept, out.reason, out.price) == (False, ig.REASON_DOWN, PRICE)
    assert item.plan_v2_rejected is None and item.intraday_decision.action == ig.HOLD
    assert store.confirmed_value("k") is None and store.confirmed_value("k2") is None


def test_a_requote_pass_keeps_the_outcome(long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item = _item()
    out = _rebuild(item, intraday=_ictx(it.NEUTRAL, "on", long_on=True), sector_of=SECTOR)
    assert out.kept and out.reason is None and item.intraday_decision.action == ig.PASS


def test_a_dropped_rebuild_is_never_gated(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated a drop"))
    monkeypatch.setattr(scan_run.rebuild, "rebuild_before_post",
                        lambda item, price, **k: RebuildOutcome(False, "rebuild:no_scenario", price))
    out = _rebuild(_item(), intraday=_ictx(it.DOWN, "on", long_on=True))
    assert (out.kept, out.reason) == (False, "rebuild:no_scenario")


def test_the_scan_threads_the_snapshot_into_the_requote_and_the_strategy_pass():
    fn = _functions(scan_run)["_sync_run_scan"]
    seen = {}
    for node in _calls(fn, "partial") + _calls(fn, "_maybe_run_strategy_pass"):
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        keywords = {k.arg: ast.unparse(k.value) for k in node.keywords}
        seen[name] = (keywords.get("intraday"), keywords.get("sector_of"))
    assert seen == {"partial": ("intraday", "sector_of_ticker"),
                    "_maybe_run_strategy_pass": ("intraday", None)}


def test_the_strategy_pass_runner_accepts_the_snapshot(strategy_env):
    _strategy(intraday=None)
    _strategy(intraday=_ictx())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_base_lane.py`
Expected: FAIL — `TypeError: _rebuild_item() got an unexpected keyword argument 'intraday'` and `_maybe_run_strategy_pass() got an unexpected keyword argument 'intraday'`; the V259-13 tests still pass.

- [ ] **Step 3: Gate the requote**

In `swingbot/core/scanning/scan_run.py`, replace `_rebuild_item` with the two functions below (the new keywords default to None, so every existing caller is unchanged):

```python
def _gate_rebuilt(item, outcome, intraday, *, require_confirmation: bool, sector_of):
    """v259: the rebuild replaced the stamped plan -- gate (and re-stamp) the rebuilt one.
    A HOLD revokes the item and its dedup siblings; off or a drop returns the outcome."""
    plan = getattr(item, "plan_v2", None)
    if not outcome.kept or plan is None or intraday is None:
        return outcome
    sector = (sector_of or {}).get(item.result.ticker)
    decision = intraday_scan.gate_plan(plan, intraday, sector=sector)
    item.intraday_decision = decision
    if decision.action != intraday_gate.HOLD:
        return outcome
    _revoke_hold(item, require_confirmation)
    _revoke_cluster_siblings(item, require_confirmation)
    return rebuild.RebuildOutcome(False, decision.reason, outcome.price)


def _rebuild_item(item, price, *, fresh_data, regimes, regime, require_confirmation,
                  shock_state=None, regime_day=None, intraday=None, sector_of=None):
    """v171 D5: rebuild `item` at `price` from the scan's own frame. A drop
    revokes the confirmation, so it consumes no cooldown and no dedup.
    v259: a kept rebuild passes the intraday gate again (`_gate_rebuilt`)."""
    df = fresh_data.get(item.result.ticker)
    outcome = rebuild.rebuild_before_post(
        item, price,
        rescenario=lambda p: analyze.rescenario(item, df, p),
        attach=lambda s: _attach_item_plan(item, s, df, regimes, regime, shock_state,
                                           regime_day))
    if not outcome.kept:
        item.plan_v2_rejected = outcome.reason
        _skip_rejected_plan(item, require_confirmation)
        _revoke_cluster_siblings(item, require_confirmation)
        return outcome
    return _gate_rebuilt(item, outcome, intraday, require_confirmation=require_confirmation,
                         sector_of=sector_of)
```

- [ ] **Step 4: Thread the snapshot**

1. In `_maybe_run_strategy_pass`, change the signature's last line to:

```python
                             require_confirmation, shock_state: str | None = None,
                             regime_day=None, intraday=None) -> dict:
```

and append to its docstring: `` `intraday` is the pass's v259 snapshot (None under off); the strategy pass gates with it (V259-14). ``

2. In `_sync_run_scan`, add the keywords to the two existing calls:

```python
    for item in requote.iter_fresh(deduped, rebuild=functools.partial(
            _rebuild_item, fresh_data=fresh_data, regimes=regimes, regime=regime,
            require_confirmation=require_confirmation, shock_state=shock_state,
            regime_day=regime_day, intraday=intraday, sector_of=sector_of_ticker)):
```

```python
        trade_log=trade_log, alerts=alerts, require_confirmation=require_confirmation,
        shock_state=shock_state, regime_day=regime_day, intraday=intraday)
```

- [ ] **Step 5: Run test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/scanning/test_intraday_base_lane.py
python scripts/dev/testrun.py file tests/scanning/test_shock_plans_byte_identical.py
python scripts/dev/testrun.py file tests/scanning/test_scan_rebuild_wiring.py
python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py
python scripts/dev/testrun.py file tests/regime/test_regime_off_byte_identical.py
```

Expected: PASS each. The last four pin the requote and strategy threading as it was (byte-identical rebuilt plans, the requote wiring, one regime day on every builder).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `_sync_run_scan` still 94.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_intraday_base_lane.py
git commit -m "feat(v259): base lane requote intraday gate -- re-stamp, sibling revoke, pass threading"
```

### Task V259-14: Strategy pass gate

**Model:** sonnet — one helper call before `plan_store.add` plus keyword threading, on patterns V259-13 already set

**Files:**
- Modify: `swingbot/core/scanning/strategy_pass.py` (imports, `PassResult`, `_PassDeps`, new `_intraday_held`, `_emit_signal`, `run_strategy_pass`)
- Modify: `swingbot/core/scanning/scan_run.py` (`_maybe_run_strategy_pass` forwards the snapshot)
- Create: `tests/scanning/test_intraday_strategy_pass.py`

**Interfaces:**
- Consumes: V259-13b `_maybe_run_strategy_pass(..., intraday=None)` (accepted, not yet forwarded); V259-10b `intraday_scan.gate_plan(plan, ctx, *, sector, repo=None) -> Decision`; V259-6 `intraday_gate.HOLD`, `STAMP_KEY`, `HoldRef`. Tests: `NOW`, `_ictx` from `tests/scanning/test_intraday_base_lane.py` (V259-13); `FakeHolds` from `tests/scanning/test_intraday_scan.py`; `_canon`, `_long_plan` from `tests/scanning/test_shock_plans_byte_identical.py`; `strategy_env`, `_strategy` from `tests/scanning/test_shock_state_stamp.py`; `make_ohlcv` from `tests/helpers.py`.
- Produces (index Contracts, final): `run_strategy_pass(..., intraday=None, sector_of=None)`; `_PassDeps.intraday` and `_PassDeps.sector_of` (the last two fields, default None, so every positional construction in the tests stays valid); `PassResult.intraday_held: int = 0`.

**Decisions the code encodes:**
- **Where:** after the plan is fully built and passed the sizing check, before `_stamp_issued_for_open` and `deps.plan_store.add(plan)`, so before the one-open-trade rule (`open_trade_for_ticker`) as on every other path (spec § 2).
- **A held plan is not stored.** The strategy pass has no confirmation store; its dedup is `already_emitted` over the plan store. Not storing is its revoke: the same completed-bar signal fires again on the next pass and issues once the trend is no longer against it. While held, each pass writes one hold row (its own `held_at`).
- **Off:** `deps.intraday` None never calls the gate: no stamp, no row, `intraday_held` stays 0. `_maybe_run_strategy_pass` returns the same summary dict as before (no new key), so scan telemetry is unchanged.
- The row's sector is `deps.sector_of.get(ticker)`; `_maybe_run_strategy_pass` passes the scan's `sector_of_ticker`.

**Complexity:** `_emit_signal` is C 12 today; one `if` makes it 13. `_intraday_held` is about 4. `run_strategy_pass` stays at 9.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_strategy_pass.py`:

```python
"""v259 V259-14: the intraday gate in the strategy pass, before the plan is stored."""
import dataclasses
import logging
from datetime import timedelta

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan
from swingbot.core.scanning import strategy_pass as sp
from tests.helpers import make_ohlcv
from tests.scanning.test_intraday_base_lane import NOW, _ictx
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import _canon, _long_plan
from tests.scanning.test_shock_state_stamp import _strategy, strategy_env  # noqa: F401  (fixture)

FRAME = make_ohlcv([100.0 + 0.1 * i for i in range(40)], start="2024-01-02")
BAR_DATE = FRAME.index[-1].date().isoformat()
SECTOR = {"AAPL": "Information Technology"}
CTX = _ictx(it.DOWN, "shadow")


class _Store:
    def __init__(self):
        self.plans = []

    def all(self):
        return list(self.plans)

    def add(self, plan):
        self.plans.append(plan)


class _Log:
    def __init__(self):
        self.opened = []

    def open_trade_for_ticker(self, ticker):
        return None

    def log_trade(self, **kwargs):
        self.opened.append(kwargs)


@pytest.fixture
def built(monkeypatch):
    """Every signal builds one fresh long plan, no other gate fires, no embed is rendered."""
    monkeypatch.setattr(sp, "_dryup_blocked", lambda *a, **k: False)
    monkeypatch.setattr(sp, "_compression_context", lambda *a: ({}, None))
    monkeypatch.setattr(sp, "build_strategy_plan_at",
                        lambda *a, **k: dataclasses.replace(_long_plan(), entry_context={"atr": 1.0}))
    monkeypatch.setattr(sp, "_headroom_blocked", lambda *a, **k: False)
    monkeypatch.setattr(sp, "risk_sizing_ok", lambda plan: True)
    monkeypatch.setattr(sp, "build_strategy_alert_embed", lambda plan: "embed")
    monkeypatch.setattr(sp, "build_strategy_simple_embed", lambda plan: "simple")


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _deps(intraday=None, store=None, log=None):
    return sp._PassDeps(plan_store=store or _Store(), trade_log=log or _Log(), mode="live",
                        live_allow=set(), rs_combined_of=lambda ticker: None, now=NOW,
                        intraday=intraday, sector_of=SECTOR)


def _emit(deps):
    result = sp.PassResult()
    sp._emit_signal(result, FRAME, ticker="AAPL", strategy="MACD", direction="bullish",
                    horizon="3m", bar_date=BAR_DATE, regime=None, deps=deps)
    return result


def test_the_new_fields_are_last_and_default_to_off():
    names = [f.name for f in dataclasses.fields(sp._PassDeps)]
    assert names[-2:] == ["intraday", "sector_of"]
    deps = sp._PassDeps(None, None, "shadow", set(), None)
    assert (deps.intraday, deps.sector_of) == (None, None)
    assert sp.PassResult().intraday_held == 0


def test_off_stores_and_opens_exactly_as_before(built, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    pre_store, off_store = _Store(), _Store()
    pre = _emit(sp._PassDeps(plan_store=pre_store, trade_log=_Log(), mode="live",
                             live_allow=set(), rs_combined_of=lambda ticker: None, now=NOW))
    off = _emit(_deps(None, store=off_store))
    assert (pre.opened, off.opened, off.intraday_held) == (1, 1, 0)
    assert [_canon(p) for p in off_store.plans] == [_canon(p) for p in pre_store.plans]
    assert ig.STAMP_KEY not in off_store.plans[0].entry_context and holds.rows == []


def test_shadow_stores_stamps_and_records_the_would_hold(built, holds):
    store = _Store()
    result = _emit(_deps(CTX, store=store))
    assert (result.opened, result.intraday_held) == (1, 0)
    assert store.plans[0].entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert [(r["reason"], r["mode"], r["sector"]) for r in holds.rows] == [
        ("intraday_trend_down", "shadow", "Information Technology")]


def test_on_holds_before_the_store_and_reemits_after_the_release(built, holds):
    store, log = _Store(), _Log()
    held = _emit(_deps(_ictx(it.DOWN, "on", long_on=True), store=store, log=log))
    assert (held.intraday_held, held.plans, held.alerts) == (1, [], [])
    assert store.plans == [] and log.opened == []
    prior = {(r["ticker"], r["direction"], r["strategy"]):
             ig.HoldRef(r["held_at"], r["entry"], r["stop"]) for r in holds.rows}
    later = dataclasses.replace(_ictx(it.NEUTRAL, "on", long_on=True),
                                now=NOW + timedelta(minutes=5), prior_holds=prior)
    issued = _emit(_deps(later, store=store, log=log))
    assert (issued.opened, issued.intraday_held, len(log.opened)) == (1, 0, 1)
    assert store.plans[0].entry_context[ig.STAMP_KEY]["released_at"] == later.now.isoformat()
    assert [r["reason"] for r in holds.rows] == ["intraday_trend_down", "released"]


def test_a_hold_logs_held_back(built, holds, caplog):
    with caplog.at_level(logging.INFO):
        _emit(_deps(_ictx(it.DOWN, "on", long_on=True)))
    assert "held back" in caplog.text


def test_run_strategy_pass_hands_the_snapshot_to_every_signal(monkeypatch):
    seen = []
    monkeypatch.setattr(sp, "_emit_signal", lambda result, frame, **k: seen.append(k["deps"]))
    monkeypatch.setattr(sp, "strategy_signals", lambda frame, horizon, *, spy_df: [("MACD", "bullish")])
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    common = dict(now=NOW, horizons=["3m"], spy_df=None, regimes=None,
                  rs_combined_of=lambda ticker: None, mode="shadow", live_allow=set(),
                  trade_log=_Log(), plan_store=_Store())
    sp.run_strategy_pass(["AAPL"], {"AAPL": FRAME}, intraday=CTX, sector_of=SECTOR, **common)
    sp.run_strategy_pass(["AAPL"], {"AAPL": FRAME}, **common)
    assert [(d.intraday, d.sector_of) for d in seen] == [(CTX, SECTOR), (None, None)]


def test_the_runner_forwards_the_snapshot_and_the_sector_map(strategy_env):
    _strategy()
    assert (strategy_env["intraday"], strategy_env["sector_of"]) == (None, {})
    _strategy(intraday=CTX)
    assert strategy_env["intraday"] is CTX
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_strategy_pass.py`
Expected: FAIL — `TypeError: _PassDeps.__init__() got an unexpected keyword argument 'intraday'` and `KeyError: 'intraday'` in the runner test.

- [ ] **Step 3: Add the gate to `strategy_pass.py`**

In `swingbot/core/scanning/strategy_pass.py`:

1. After `from swingbot.core.scanning import rejection_recorder`, add:

```python
from swingbot.core.scanning import intraday_gate, intraday_scan
```

2. Add the last field of `PassResult`, after `headroom: int = 0`:

```python
    intraday_held: int = 0   # v259: built plans held back by the intraday trend (mode on)
```

3. Add the last two fields of `_PassDeps`, after `now`:

```python
    intraday: object = None  # v259 IntradayContext; None = off, the gate is never called
    sector_of: object = None  # ticker -> sector, for the hold row
```

4. After `_headroom_blocked`, add:

```python
def _intraday_held(result: PassResult, plan, deps: _PassDeps) -> bool:
    """v259: decide, stamp and record the built plan; True when mode on holds it.

    A held plan is not stored: the strategy pass has no confirmation store, and its
    dedup (`already_emitted`) reads the plan store, so the signal fires again on a later
    pass and issues once the trend is no longer against it. Off never calls the gate."""
    if deps.intraday is None:
        return False
    sector = (deps.sector_of or {}).get(plan.ticker)
    decision = intraday_scan.gate_plan(plan, deps.intraday, sector=sector)
    if decision.action != intraday_gate.HOLD:
        return False
    result.intraday_held += 1
    log.info("%s (%s, %s, %s): held back -- intraday market trend %s; fires again later",
             plan.ticker, plan.horizon_key, plan.strategy, plan.direction, decision.reason)
    return True
```

5. In `_emit_signal`, between the `risk_sizing_ok` block's `return` and `_stamp_issued_for_open(plan, deps.now)`, insert:

```python
    if _intraday_held(result, plan, deps):
        return
```

6. Replace the signature and the `deps = ...` line of `run_strategy_pass` with:

```python
def run_strategy_pass(tickers, fresh_data, *, now, horizons, spy_df, regimes,
                      rs_combined_of, mode: str, live_allow: set, trade_log, plan_store,
                      asof_of=None, compression_of=None, earnings_of=None,
                      shadow_seen: set | None = None, intraday=None,
                      sector_of=None) -> PassResult:
```

```python
    deps = _PassDeps(plan_store, trade_log, mode, live_allow, rs_combined_of, asof_of, compression_of,
                     earnings_of, now, intraday=intraday, sector_of=sector_of)
```

and append to its docstring: `` `intraday` is the scan pass's v259 snapshot (None under off) and `sector_of` the ticker -> sector map for the hold rows. ``

- [ ] **Step 4: Forward from the scan**

In `swingbot/core/scanning/scan_run.py`, `_maybe_run_strategy_pass`, end the `strategy_pass.run_strategy_pass(...)` call with:

```python
        compression_of=compression_of, earnings_of=earnings_of,
        shadow_seen=_compression_seen(), intraday=intraday, sector_of=sector_of_ticker)
```

- [ ] **Step 5: Run test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/scanning/test_intraday_strategy_pass.py
python scripts/dev/testrun.py file tests/scanning/test_shock_state_stamp.py
python scripts/dev/testrun.py file tests/scanning/test_gate_rejection_hooks.py
python scripts/dev/testrun.py file tests/scanning/test_compression_earnings_gate.py
python scripts/dev/testrun.py file tests/scanning/test_headroom_live.py
python scripts/dev/testrun.py file tests/backtesting/test_headroom_parity.py
```

Expected: PASS each. The last five construct `_PassDeps`/`PassResult` positionally or drive `_maybe_run_strategy_pass` with stubs: unchanged results prove the new fields default to off.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `_emit_signal` at 13.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/strategy_pass.py swingbot/core/scanning/scan_run.py \
  tests/scanning/test_intraday_strategy_pass.py
git commit -m "feat(v259): strategy pass intraday gate -- held plans are not stored and fire again"
```

### Task V259-15: Live/replay base-lane parity and short-toggle long pin

**Model:** sonnet — test-only task over helpers V259-11..V259-13b already built; the care is in building the replay side explicitly without touching `scan_replay`

**Files:**
- Create: `tests/scanning/test_intraday_live_replay_parity.py`

**Interfaces:**
- Consumes: V259-11 `qualify.qualify_short_item` gate, `qualify._intraday_hold(item, context)`, `QualifyContext.intraday`; V259-13 `scan_run._keep_unless_held` and the test helpers `SECTOR`, `_item`, `_attached` (`tests/scanning/test_intraday_base_lane.py`); V259-13b `scan_run._rebuild_item(..., intraday=, sector_of=)`; V259-10 `intraday_scan.context_for_pass(now, *, fetch, flips_repo, holds_repo)`; V259-5 `config.INTRADAY_TREND_MODE` / `_LONG` / `_SHORT`; existing `scan_replay._Lane(name)` (its `confirmations` is a `scan_replay.MemoryState` with `.entries`), `scan_replay._qualified(items, context, lane, day)`, `ReplayExclusion.stage`. Tests: `FakeFlips`, `FakeHolds` from `tests/scanning/test_intraday_scan.py`; `FRAME`, `PRICE`, `_attach_on_rebuild`, `_canon`, fixture `long_env` from `tests/scanning/test_shock_plans_byte_identical.py`; `_context`, `_items`, fixtures `offline`, `_no_notice_queue_write` from `tests/scanning/test_short_qualify.py`.
- Produces: nothing for later tasks.

**What the parity test proves, and what it does not.** The replay receives no intraday input until Plan B (V259-11 pins with an AST test that `scan_replay` and `outlook_run` never pass `intraday=`), so the replay side is built explicitly: `scan_replay._qualified`, the replay's own base-lane loop (candidate None), over a `QualifyContext` the test hands the snapshot (known-traps § live/replay gate parity: construct both sides explicitly). The live side confirms, checks RS and builds the plan exactly as it did before v259 (the gate off), then runs the live tail, `_keep_unless_held`. Plan construction parity between the lanes is not this test's subject (the v74 parity tests own it). This test isolates the gate: the same held/passed set, the same stamps, and on a hold the same confirmation given back.

**The short-toggle pin** (spec § 2, Global Constraints "longs are never downgraded"): the snapshot comes from the real `context_for_pass` under `config.INTRADAY_TREND_SHORT` False and True, with the reader stubbed to a named state. Every long call site this part wires (merge loop and requote) must give the same keep/hold, the same canonical plan with its stamp, and the same hold rows either way.

- [ ] **Step 1: Write the test**

Create `tests/scanning/test_intraday_live_replay_parity.py`:

```python
"""v259 V259-15: the live and replay base lanes hold and pass the same set under one
snapshot, and long decisions are byte-identical whichever way INTRADAY_TREND_SHORT is set.

The replay side is built explicitly (Plan A threads no snapshot into scan_replay): the
replay's own base-lane loop over a QualifyContext the test hands the snapshot. Both
sides build the plan the way they did before v259, so the comparison isolates the gate."""
import dataclasses
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, qualify, scan_replay, scan_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_base_lane import SECTOR, _attached, _item
from tests.scanning.test_intraday_scan import FakeFlips, FakeHolds
from tests.scanning.test_shock_plans_byte_identical import (  # noqa: F401  (long_env is a fixture)
    FRAME, PRICE, _attach_on_rebuild, _canon, long_env)
from tests.scanning.test_short_qualify import (  # noqa: F401  (offline, autouse are fixtures)
    _context, _items, _no_notice_queue_write, offline)

DAY = "2025-01-10"
PASS_NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)     # Tuesday 11:20 ET
KEPT = {"4w": "kept", "3m": "kept"}
HELD = {"4w": "intraday_trend", "3m": "intraday_trend"}


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _snapshot(state, mode, long_on, short_on):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=long_on,
                              short_on=short_on, now=datetime(2025, 1, 10, 16, 20,
                                                              tzinfo=timezone.utc),
                              session_date=date(2025, 1, 10))


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _base_items():
    """The real-bars scenarios as base-lane items (a base item carries no candidate)."""
    items = _items()
    for item in items:
        item.candidate_context = None
    return items


def _trends(store):
    return {key: entry.get("trend") for key, entry in store.entries.items()}


def _stamps(items):
    return [item.plan_v2.entry_context[ig.STAMP_KEY] for item in items]


def _outcome(items, kept, stages):
    out = {item.result.horizon_key: "kept" for item in kept}
    dropped = [item for item in items if all(item is not k for k in kept)]
    out.update({item.result.horizon_key: stage for item, stage in zip(dropped, stages)})
    return out


def _replay(ictx):
    lane = scan_replay._Lane("base")
    context = dataclasses.replace(_context(confirmations=lane.confirmations), intraday=ictx)
    items = _base_items()
    kept = scan_replay._qualified(items, context, lane, DAY)
    return _outcome(items, kept, [e.stage for e in lane.excluded]), kept, _trends(lane.confirmations)


def _live(ictx, store):
    """Confirm, RS and plan as before v259 (gate off), then the live merge loop's tail."""
    items, kept = _base_items(), []
    before = _context(confirmations=store)
    for item in items:
        assert isinstance(qualify.qualify_short_item(None, item, before), qualify.Accepted)
        scan_run._keep_unless_held(kept, item, ictx, funnel=ShortFunnel(),
                                   require_confirmation=True, sector_of={})
    stages = ["intraday_trend"] * (len(items) - len(kept))
    return _outcome(items, kept, stages), kept, _trends(store)


@pytest.mark.parametrize("state, mode, long_on, short_on, expected", [
    pytest.param(it.UP, "on", False, True, HELD, id="on-up-holds-shorts"),
    pytest.param(it.UP, "shadow", True, True, KEPT, id="shadow-never-holds"),
    pytest.param(it.UP, "on", True, False, KEPT, id="shorts-disabled-act-as-shadow"),
    pytest.param(it.DOWN, "on", True, True, KEPT, id="down-never-holds-a-short"),
    pytest.param(it.NEUTRAL, "on", True, True, KEPT, id="neutral"),
    pytest.param(it.OFF_HOURS, "on", True, True, KEPT, id="off-hours"),
])
def test_live_and_replay_base_lanes_hold_and_pass_the_same_set(
        offline, holds, state, mode, long_on, short_on, expected):
    ictx = _snapshot(state, mode, long_on, short_on)
    live, live_kept, live_trends = _live(ictx, offline)
    replay, replay_kept, replay_trends = _replay(ictx)
    assert live == replay == expected
    assert live_trends == replay_trends          # a hold gave the confirmation back on both
    assert _stamps(live_kept) == _stamps(replay_kept)


@pytest.mark.parametrize("state", [it.UP, it.DOWN, it.NEUTRAL])
@pytest.mark.parametrize("mode, long_on", [("shadow", False), ("on", True), ("on", False)])
def test_a_long_gets_the_same_decision_and_stamp_on_both_lanes(
        long_env, offline, holds, state, mode, long_on):
    ictx = _snapshot(state, mode, long_on, True)
    live, replay, kept = _attached(), _attached(), []
    scan_run._keep_unless_held(kept, live, ictx, funnel=ShortFunnel(),
                               require_confirmation=False, sector_of={})
    context = qualify.QualifyContext(frames={}, spy=None, sector_of={}, etf_symbol_of={},
                                     sector_frames={}, regime=None, regimes=None, intraday=ictx)
    held = qualify._intraday_hold(replay, context)
    assert live.intraday_decision == replay.intraday_decision
    assert (kept == []) is (held is not None)
    assert _stamps([live]) == _stamps([replay])


def _pass_snapshot(monkeypatch, state, mode, long_on, short_on):
    """The real context_for_pass under the three switches, the reader stubbed to `state`."""
    monkeypatch.setattr(it, "classify", lambda bars, *, now_et, session: _trend(state))
    monkeypatch.setattr(it, "usable_bars", lambda bars, *, now_et: bars)
    monkeypatch.setattr(it, "flips", lambda bars, session: [])
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", long_on)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", short_on)
    ctx = intraday_scan.context_for_pass(PASS_NOW, fetch=lambda now_et: "BARS",
                                         flips_repo=FakeFlips(), holds_repo=FakeHolds())
    assert ctx is not None and (ctx.mode, ctx.short_on) == (mode, short_on)
    return ctx


def _long_lanes(ctx, rows):
    """(kept, canonical plan) at the merge loop and at the requote, plus the hold rows."""
    merged, kept = _attached(), []
    scan_run._keep_unless_held(kept, merged, ctx, funnel=ShortFunnel(),
                               require_confirmation=True, sector_of=SECTOR)
    requoted = _item()
    out = scan_run._rebuild_item(requoted, PRICE, fresh_data={"AAPL": FRAME}, regimes=None,
                                 regime=None, require_confirmation=True, intraday=ctx,
                                 sector_of=SECTOR)
    return [(bool(kept), _canon(merged.plan_v2)), (out.kept, _canon(requoted.plan_v2)),
            [dict(row) for row in rows]]


@pytest.mark.parametrize("state", [it.UP, it.DOWN, it.NEUTRAL])
@pytest.mark.parametrize("mode, long_on", [("shadow", False), ("on", True), ("on", False)])
def test_long_decisions_are_byte_identical_with_the_short_rule_toggled(
        long_env, offline, monkeypatch, state, mode, long_on):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    runs = []
    for short_on in (False, True):
        rows = FakeHolds()
        monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda rows=rows: rows)
        runs.append(_long_lanes(_pass_snapshot(monkeypatch, state, mode, long_on, short_on),
                                rows.rows))
    assert runs[0] == runs[1]
    held = (state, mode, long_on) == (it.DOWN, "on", True)
    assert runs[0][0][0] is (not held) and runs[0][1][0] is (not held)
```

- [ ] **Step 2: Run the test**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_live_replay_parity.py`
Expected: PASS (it pins behaviour V259-11..V259-13b built). If the parity arm fails, the two lanes disagree: fix the call site, never the expectation.

- [ ] **Step 3: Prove the parity test can fail**

Temporarily change `_keep_unless_held` in `swingbot/core/scanning/scan_run.py` to append before gating (move `scan_items.append(item)` to the top of the function), then run:

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_live_replay_parity.py`
Expected: FAIL — `on-up-holds-shorts` (live keeps both items, replay holds them). Revert the change (`git checkout swingbot/core/scanning/scan_run.py`) and run the file again: PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/scanning/test_intraday_live_replay_parity.py
git commit -m "test(v259): live/replay base-lane intraday parity and short-toggle long pin"
```

