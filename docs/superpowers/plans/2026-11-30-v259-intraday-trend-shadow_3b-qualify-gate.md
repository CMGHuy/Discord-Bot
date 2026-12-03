# v259 Plan A, part 3b: qualify gate

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

Part 3 ([2026-11-30-v259-intraday-trend-shadow_3-notices-and-pass.md](2026-11-30-v259-intraday-trend-shadow_3-notices-and-pass.md)) grew past the 1500-line cap once V259-9 and V259-10 were split into V259-9/V259-9b and V259-10/V259-10b, so V259-11 lives here. It depends only on V259-6 (not on V259-9/V259-10), so it may run in parallel with them.

# Phase 6: The qualify gate

### Task V259-11: Qualify gate, hold revoke, funnel stage

**Model:** opus — `qualify_short_item` is the shared gate of the live short lane, the outlook and every replay lane; the hold must give the confirmation back or the setup can never issue

**Files:**
- Modify: `swingbot/core/scanning/qualify.py` (`QualifyContext`, `qualify_short_item`, new `_intraday_hold`, `_revoke_hold`, `_FUNNEL_STAGES`, `record_verdict`)
- Modify: `swingbot/core/scanning/short_funnel.py` (`STAGES`)
- Modify: `tests/scanning/test_short_funnel.py` (the `STAGES` pin)
- Modify: `tests/scanning/test_shock_short_lane.py` (field-position pin, :43)
- Modify: `tests/regime/test_regime_stamp.py` (field-order pin, :131)
- Create: `tests/scanning/test_intraday_qualify.py`

**Interfaces:**
- Consumes: V259-6 `intraday_gate` (`IntradayContext`, `decide_for`, `stamp_plan`, `funnel_reason`, `HoldRef`, `Decision`, `HOLD`, `PASS`, `STAMP_KEY`); V259-1 `IntradayTrend` and the state constants (tests only); existing `qualify.py` (`QualifyContext` :50, `_confirmed` :68, `_attach_plan` :92, `qualify_short_item` :127, `record_verdict` :154); test helpers from `tests/scanning/test_short_qualify.py` (`CANDIDATE`, `NOW`, `MemoryState`, `_context`, `_items`, fixtures `offline`, `sealed`, `_no_notice_queue_write`).
- Produces (index Contracts, final):
  - `QualifyContext.intraday: IntradayContext | None = None`, the last field. Only the live short lane passes it (V259-12). `outlook_run` and `scan_replay` never do in Plan A, and an AST test pins that (Plan B threads it into the replay explicitly).
  - `qualify_short_item` gate: after the plan is attached and accepted, before the one-open-trade rule. With `context.intraday` not None and an attached `plan_v2` it sets `item.intraday_decision` (a `Decision`), stamps the plan, and on a HOLD calls `_revoke_hold` and returns `Rejected(item, "intraday_trend", decision.reason)`. An item without a plan (unmet under `!check`) gets `item.intraday_decision = None`. With `context.intraday` None the item is not touched at all (no attribute is set).
  - `_revoke_hold(item, context: QualifyContext) -> None`: logs "held back" (never "plan rejected") and calls `context.confirmations.revoke_confirmation(state_key, state_value, previous_confirmed)` when there is a store.
  - `short_funnel.STAGES` and `qualify._FUNNEL_STAGES` gain `"intraday_trend"` between `"plan"` and `"trade_decision"`. `record_verdict` writes an `intraday_trend` row only for a hold (`Rejected` at that stage, reason `intraday_trend_down`/`_up`) or a would-hold (`intraday_gate.funnel_reason` gives `would_hold_down`/`_up`). An ordinary accepted item records exactly what it did before: `rs`, `plan`.

**Not here:** the DB row for a verdict is `intraday_scan.record_verdict` (V259-10b), called by `short_run` (V259-12). `qualify.py` stays pure: it decides, stamps and revokes on the supplied store, and opens no store of its own. Siblings are not revoked here: before dedup `item.cluster_siblings` is empty (brief § 0.10); the requote-time sibling revoke is V259-12's and V259-13's.

**Complexity:** `qualify_short_item` is B 10 today. The gate adds one `if` (11). `_intraday_hold` holds the rest of the logic.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_short_funnel.py`, replace the first assert of `test_stable_stage_names_and_serialisable_keys`:

```python
    assert STAGES == ("candidate", "aligned", "scenario", "geometry", "confidence",
                      "rs", "plan", "trade_decision", "dedup", "send")
```

with:

```python
    assert STAGES == ("candidate", "aligned", "scenario", "geometry", "confidence",
                      "rs", "plan", "intraday_trend", "trade_decision", "dedup", "send")
```

and append to the same file:

```python
def test_the_intraday_trend_stage_is_recorded_with_its_reason():
    funnel = ShortFunnel()
    funnel.record("bullish", "base", None, "intraday_trend", "would_hold_down")
    assert funnel.snapshot() == {"bullish/base/base/intraday_trend/would_hold_down": 1}
```

Create `tests/scanning/test_intraday_qualify.py`:

```python
"""v259: the intraday gate inside qualify_short_item -- hold, would-hold, release, funnel."""
import ast
import dataclasses
import inspect
import json
import logging
from datetime import date, datetime

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import analyze, outlook_run, qualify, scan_replay
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_short_qualify import (  # noqa: F401
    CANDIDATE, NOW, MemoryState, _context, _items, _no_notice_queue_write, offline, sealed)

LABEL = "bearish/short_universe/isolated"
VOLATILE = ("plan_id", "issued_at")


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _ictx(state=it.UP, mode="shadow", long_on=False, short_on=False, prior=None):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=long_on,
                              short_on=short_on, now=NOW, session_date=date(2025, 1, 10),
                              prior_holds=prior or {})


def _canon(plan, drop=()):
    data = {k: v for k, v in dataclasses.asdict(plan).items() if k not in VOLATILE}
    data["entry_context"] = {k: v for k, v in (data["entry_context"] or {}).items()
                             if k not in drop}
    return json.dumps(data, sort_keys=True, default=str)


def _run(**over):
    """One fresh item through the gate; no `intraday` keyword = the pre-v259 call."""
    item = _items()[0]
    return item, qualify.qualify_short_item(CANDIDATE, item, _context(**over))


def test_the_context_field_is_last_and_defaults_to_none():
    fields = [f.name for f in dataclasses.fields(qualify.QualifyContext)]
    assert fields[-1] == "intraday"
    assert qualify.QualifyContext.__dataclass_fields__["intraday"].default is None


def test_off_is_byte_identical_and_touches_no_item(sealed):
    base_item, base = _run()
    off_item, off = _run(intraday=None)
    assert isinstance(base, qualify.Accepted) and isinstance(off, qualify.Accepted)
    assert _canon(off.item.plan_v2) == _canon(base.item.plan_v2)
    assert ig.STAMP_KEY not in off.item.plan_v2.entry_context
    assert not hasattr(off_item, "intraday_decision")


def test_shadow_accepts_a_would_hold_and_only_adds_the_stamp(sealed):
    _, base = _run()
    item, verdict = _run(intraday=_ictx(it.UP, "shadow"))
    assert isinstance(verdict, qualify.Accepted)
    assert item.intraday_decision == ig.Decision(ig.PASS, True, ig.REASON_UP)
    stamp = item.plan_v2.entry_context[ig.STAMP_KEY]
    assert (stamp["state"], stamp["would_hold"]) == (it.UP, True)
    assert _canon(item.plan_v2, drop=(ig.STAMP_KEY,)) == _canon(base.item.plan_v2)


def test_on_with_shorts_enabled_holds_and_gives_the_confirmation_back(sealed):
    store = MemoryState()
    item, verdict = _run(intraday=_ictx(it.UP, "on", short_on=True), confirmations=store)
    assert verdict == qualify.Rejected(item, "intraday_trend", ig.REASON_UP)
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert all(entry.get("trend") is None for entry in store.entries.values())


@pytest.mark.parametrize("ictx", [
    _ictx(it.UP, "on", long_on=True, short_on=False),      # shorts not enabled: shadow
    _ictx(it.DOWN, "on", long_on=True, short_on=True),     # DOWN never holds a short
    _ictx(it.NEUTRAL, "on", long_on=True, short_on=True),
    _ictx(it.UNKNOWN, "on", long_on=True, short_on=True),
    _ictx(it.OFF_HOURS, "on", long_on=True, short_on=True),
])
def test_only_up_with_shorts_enabled_holds_a_short(sealed, ictx):
    _, verdict = _run(intraday=ictx)
    assert isinstance(verdict, qualify.Accepted)


def test_held_then_neutral_then_issues_on_the_next_confirming_scan(sealed):
    store = MemoryState()
    held_item, held = _run(intraday=_ictx(it.UP, "on", short_on=True), confirmations=store)
    assert held.stage == "intraday_trend"
    prior = {ig.hold_key(held_item.plan_v2): ig.HoldRef(NOW, 235.0, 236.5)}
    item, verdict = _run(intraday=_ictx(it.NEUTRAL, "on", short_on=True, prior=prior),
                         confirmations=store)
    assert isinstance(verdict, qualify.Accepted)               # re-confirmed and issued
    stamp = item.plan_v2.entry_context[ig.STAMP_KEY]
    assert (stamp["first_entry"], stamp["released_at"]) == (235.0, NOW.isoformat())
    _, again = _run(intraday=_ictx(it.NEUTRAL, "on", short_on=True), confirmations=store)
    assert (again.stage, again.reason) == ("confirmation", "awaiting_confirmation")


def test_the_hold_comes_after_the_plan_and_before_the_open_trade_rule(sealed, monkeypatch):
    on = _ictx(it.UP, "on", short_on=True)
    _, verdict = _run(intraday=on, open_tickers=frozenset({"AAA"}))
    assert verdict.stage == "intraday_trend"
    monkeypatch.setattr(analyze, "build_confluence_plan", lambda *a, **k: None)
    _, rejected = _run(intraday=on)
    assert (rejected.stage, rejected.reason) == ("plan", "no_qualifying_target")


def test_the_hold_logs_held_back_never_plan_rejected(sealed, caplog):
    with caplog.at_level(logging.INFO, logger=qualify.log.name):
        _run(intraday=_ictx(it.UP, "on", short_on=True))
    text = caplog.text
    assert "held back" in text and "plan rejected" not in text


def test_an_unmet_item_under_check_has_no_plan_and_is_not_gated(sealed):
    from types import SimpleNamespace
    item = _items()[0]
    item.requirements = [SimpleNamespace(passed=False, label="x", detail="y",
                                         key="min_confluence")]
    verdict = qualify.qualify_short_item(
        CANDIDATE, item, _context(confirmations=None, intraday=_ictx(it.UP, "on", short_on=True)))
    assert isinstance(verdict, qualify.Accepted) and item.intraday_decision is None


def _funnel(verdict):
    funnel = ShortFunnel()
    qualify.record_verdict(funnel, verdict)
    return funnel.snapshot()


def test_an_ordinary_accepted_item_records_no_intraday_row(sealed):
    assert _funnel(_run(intraday=_ictx(it.NEUTRAL))[1]) == {
        f"{LABEL}/plan/ok": 1, f"{LABEL}/rs/ok": 1}
    assert _funnel(_run()[1]) == {f"{LABEL}/plan/ok": 1, f"{LABEL}/rs/ok": 1}


def test_a_would_hold_and_a_hold_record_their_reasons(sealed):
    assert _funnel(_run(intraday=_ictx(it.UP, "shadow"))[1]) == {
        f"{LABEL}/intraday_trend/would_hold_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1}
    assert _funnel(_run(intraday=_ictx(it.UP, "on", short_on=True))[1]) == {
        f"{LABEL}/intraday_trend/intraday_trend_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1}


def test_a_would_hold_then_an_open_trade_records_both(sealed):
    _, verdict = _run(intraday=_ictx(it.UP, "shadow"), open_tickers=frozenset({"AAA"}))
    assert _funnel(verdict) == {
        f"{LABEL}/intraday_trend/would_hold_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1, f"{LABEL}/trade_decision/existing_trade": 1}


def test_the_stage_lists_agree():
    assert qualify._FUNNEL_STAGES == ("rs", "plan", "intraday_trend", "trade_decision")


@pytest.mark.parametrize("module", [scan_replay, outlook_run])
def test_replay_and_outlook_contexts_carry_no_intraday(module):
    calls = [node for node in ast.walk(ast.parse(inspect.getsource(module)))
             if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "QualifyContext"]
    assert calls, module.__name__
    for call in calls:
        assert "intraday" not in {k.arg for k in call.keywords}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_qualify.py`
Expected: FAIL — `TypeError: QualifyContext.__init__() got an unexpected keyword argument 'intraday'` (and the stage-list test).

Run: `python scripts/dev/testrun.py file tests/scanning/test_short_funnel.py`
Expected: FAIL — the `STAGES` pin, and `ValueError: intraday_trend` in the new test.

- [ ] **Step 3: Add the stage**

In `swingbot/core/scanning/short_funnel.py`, replace `STAGES` with:

```python
STAGES = ("candidate", "aligned", "scenario", "geometry", "confidence",
          "rs", "plan", "intraday_trend", "trade_decision", "dedup", "send")
```

- [ ] **Step 4: Add the gate to `qualify.py`**

In `swingbot/core/scanning/qualify.py`:

1. Change `from . import analyze` to `from . import analyze, intraday_gate`.
2. Append to the module docstring's last paragraph: `The v259 intraday trend snapshot arrives in the context as well (live short lane only); this module decides and stamps with it and revokes a held confirmation on the supplied store, but never writes the hold record (scanning/intraday_scan does).`
3. In `Rejected`, change the stage comment to `# direction | confirmation | rs | plan | intraday_trend | trade_decision`.
4. Add the last field of `QualifyContext`, after `regime_day`:

```python
    intraday: intraday_gate.IntradayContext | None = None   # v259: live short lane only
```

5. After `revoke_cluster_siblings`, add:

```python
def _intraday_hold(item, context: QualifyContext):
    """v259: decide and stamp the attached plan; the HOLD decision, else None.

    No context (mode off, outlook, replay) touches nothing, not even the item.
    """
    if context.intraday is None:
        return None
    plan = getattr(item, "plan_v2", None)
    if plan is None or not item.all_requirements_met:
        item.intraday_decision = None
        return None
    decision = intraday_gate.decide_for(plan, context.intraday)
    intraday_gate.stamp_plan(plan, context.intraday, decision)
    item.intraday_decision = decision
    return decision if decision.action == intraday_gate.HOLD else None


def _revoke_hold(item, context: QualifyContext) -> None:
    """A held setup gives its confirmation back so it re-confirms -- and can issue on
    current prices -- once the trend is no longer against it (spec § 2)."""
    log.info("%s (%s, %s): held back -- intraday market trend %s; re-confirms later",
             item.result.ticker, item.result.horizon_key, item.result.trend,
             item.intraday_decision.reason)
    if context.confirmations is not None:
        context.confirmations.revoke_confirmation(
            item.result.state_key, item.result.state_value, item.previous_confirmed)
```

6. In `qualify_short_item`, between the plan-rejection block and the `open_tickers` check, insert:

```python
    held = _intraday_hold(item, context)
    if held is not None:
        _revoke_hold(item, context)
        return Rejected(item, "intraday_trend", held.reason)
```

7. Replace `_FUNNEL_STAGES` and `record_verdict` with:

```python
_FUNNEL_STAGES = ("rs", "plan", "intraday_trend", "trade_decision")


def _record_reached(funnel, item, name: str) -> None:
    """A stage the item passed. intraday_trend records only a would-hold (spec § 2)."""
    if name != "intraday_trend":
        funnel.record_item(item, name)
        return
    decision = getattr(item, "intraday_decision", None)
    reason = None if decision is None else intraday_gate.funnel_reason(decision)
    if reason is not None:
        funnel.record_item(item, name, reason)


def record_verdict(funnel, verdict) -> None:
    """The live funnel rows for one verdict: each stage reached, once.

    A confirmation or direction rejection never reached RS, so it records
    nothing (exactly as the live merge did before this helper existed). An
    accepted item stops at `plan` (plus an `intraday_trend` row when it was a
    would-hold): its trade decision is recorded where the alert is built.
    """
    if funnel is None:
        return
    stage = getattr(verdict, "stage", None)
    if isinstance(verdict, Rejected) and stage not in _FUNNEL_STAGES:
        return
    for name in _FUNNEL_STAGES:
        if name == stage:
            funnel.record_item(verdict.item, name, verdict.reason)
            return
        if name == "trade_decision":
            return
        _record_reached(funnel, verdict.item, name)
```

- [ ] **Step 4b: Move the two field-position pins**

`intraday` becomes the last `QualifyContext` field, so two existing pins shift by one:

- `tests/scanning/test_shock_short_lane.py:43`: `assert fields[-2] is shock` -> `assert fields[-3] is shock` (comment: `# v239 regime_day, v259 intraday follow it`).
- `tests/regime/test_regime_stamp.py:131`: `assert names[-2:] == ["shock_state", "regime_day"]` -> `assert names[-3:-1] == ["shock_state", "regime_day"]`.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_intraday_qualify.py
python scripts/dev/testrun.py file tests/scanning/test_short_funnel.py
python scripts/dev/testrun.py file tests/scanning/test_short_qualify.py
python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py
python scripts/dev/testrun.py file tests/scanning/test_shock_short_lane.py
python scripts/dev/testrun.py file tests/regime/test_regime_stamp.py
```

Expected: PASS each. `test_short_qualify.py` is the unchanged characterisation: off leaves every kept item, plan and funnel row as it was.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `qualify_short_item` at 11, `record_verdict` and the new helpers well under 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/qualify.py swingbot/core/scanning/short_funnel.py \
  tests/scanning/test_short_funnel.py tests/scanning/test_intraday_qualify.py \n  tests/scanning/test_shock_short_lane.py tests/regime/test_regime_stamp.py
git commit -m "feat(v259): qualify intraday gate -- hold revokes the confirmation, funnel stage"
```

