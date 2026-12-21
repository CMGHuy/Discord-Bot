# v267 — 23h plan lifecycle, part 6: issue gate and risk view (V267-17..V267-19)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed: heat is a real rejection on every issue path (item 4),
a PENDING plan with a placeholder trade row counts once (item 3), the loss
brake is the kill-switch row `ext_brake` and the existing throttle in every
phase (items 1 and 2), and outlook stop entries rest from issue (item 8).

This part makes the issuer enforce what spec § 3 asks: at issue, heat counts
every open trade (as `heat.open_heat` counts it today) plus every PENDING plan
that has no open trade row, at the account's `risk_pct`. A plan that would
breach `PORTFOLIO_HEAT_CAP_PCT` or `CORRELATED_HEAT_CAP_PCT` is not stored, not
posted, and logs `plan rejected (portfolio heat)` or
`plan rejected (correlated heat)`. Every plan that passes is stamped
`ext_eligible` from `ext_brake.ext_entries_effective()` at the moment it is
stored, and never rewritten (Handoff 2). V267-17 builds the pure gate and
wires the confluence, short and outlook paths; V267-18 wires the strategy
pass, which had no heat check at all; V267-19 shows the same numbers on the
admin risk view and lets the admin clear the brake.

**What the code looks like today (read before starting).**
- `scan_run._sync_run_scan` (complexity 94 in `scripts/dev/complexity_baseline.json`)
  persists the plan (`_persist_plan_v2`, ~:1288) and logs the placeholder trade
  *before* it computes the flag-only `heat_blocked`/`cluster_blocked`/
  `kill_switch_blocked` stamps (~:1366-1397). The gate therefore sits before
  the persist, and the flag block moves into a helper so the loop's
  complexity goes down, not up.
- `short_run._alert_for` and `outlook_run._issue` both persist through
  `short_run._log_trade` -> `scan_run._persist_plan_v2`, then stamp the flags.
- Today a confluence, short or outlook PENDING plan already owns a placeholder
  open trade row, so `open_heat` already counts it; the plans without a row are
  the strategy pass's (stored before `_goes_live` decides whether to log a
  trade) and any plan whose `log_trade` failed. Production on 2026-12-06 had
  none of them (read-only check), and open heat was 0.02 %.
- The flag-only stamps stay (Handoff 4), but they re-read open trades *after*
  the candidate's own placeholder was logged, so today they count the
  candidate twice and could post a gate-passed plan at size 0. Controller
  decision 2026-12-06: the stamps skip the plan's own placeholder row, matched
  by `plan_id` (`scan_run._without_own_row`), so a plan the gate passed is
  never labelled `heat_blocked`/`cluster_blocked`. V267-17 changes the
  confluence stamp, V267-17b the short/outlook stamp; a legacy item with no v2
  plan still counts every row.

# Phase 6 — Issue gate and risk view

### Task V267-17: Issue gate: heat with resting plans, rejection, `ext_eligible` stamp

**Model:** opus — turns a flag-only risk label into a rejection inside a complexity-94 loop that must not get worse; a wrong count either floods heat or lets a breach through.

Split for size: this task builds the gate and wires the confluence path
(`scan_run`) and the persist stamp; V267-17b wires the short lane and the
outlook through the helper built here.

**Files:**
- Create: `swingbot/core/edge/issue_gate.py`
- Modify: `swingbot/core/scanning/scan_run.py` (imports; `_persist_plan_v2` ~:480 stamps; new `_issue_blocked` and `_stamp_base_risk_flags` next to `_log_heat_block` ~:611; `_sync_run_scan` alert loop: gate after `funnel.record_decision(item)` ~:1244, flag block ~:1366-1397 becomes one call)
- Test: `tests/edge/test_issue_gate.py` (create; suite `edge`)
- Test: `tests/scanning/test_v267_issue_rejection.py` (create; suite `scanning`)

**Interfaces:**
- Consumes:
  - V267-3: `TradePlanV2.ext_eligible: bool | None` (default None, in `_OMIT_WHEN_NONE`).
  - V267-4: `ext_brake.ext_entries_effective() -> bool` (`swingbot/core/edge/ext_brake.py`; False on a read failure).
  - Existing: `heat.heat_check(open_trades, balance, candidate_risk_pct, cap_pct=None) -> dict` (`allowed`), `heat.trade_risk_pct` (reads a row's `risk_pct` when present), `correlation.cluster_exposure(open_trades, candidate_ticker, dfs, balance, ...)`, `correlation.cluster_check(exposure, candidate_risk_pct, cap_pct=None)`, `PlanStore().open_plans() -> list[TradePlanV2]` (PENDING/ACTIVE/PARTIAL), `PlanStatus.PENDING == "PENDING"`.
- Produces (consumed by V267-17b, V267-18, V267-19, V267-22):
  - `issue_gate.PORTFOLIO_HEAT = "portfolio heat"`, `issue_gate.CORRELATED_HEAT = "correlated heat"`.
  - `issue_gate.resting_rows(open_trades: list[dict], plans: list, risk_pct: float) -> list[dict]` — one row `{"ticker", "plan_id", "risk_pct": float(risk_pct), "resting": True}` per plan whose `status == "PENDING"` and whose `plan_id` is not the `plan_id` of any open trade row (Handoff 3: a placeholder row counts once, through the row).
  - `issue_gate.issue_rejection(ticker: str, frames: dict, account_cfg: dict, *, open_trades: list[dict], plans: list) -> str | None` — rows = open trades + `resting_rows(...)` at `account_cfg.get("risk_pct", 1.0)`; `heat_check(rows, balance, candidate_risk_pct=risk)` not allowed → `PORTFOLIO_HEAT`; else `cluster_check(cluster_exposure(rows, ticker, frames, balance), risk)` not allowed → `CORRELATED_HEAT`; else `None`. Balance `account_cfg.get("balance", 0.0)`; caps from config as today.
  - `issue_gate.stamp_issue(plan) -> None` — sets `plan.ext_eligible = ext_brake.ext_entries_effective()` only when `getattr(plan, "ext_eligible", None) is None`; never rewrites a stamped plan.
  - `issue_gate.log_rejection(ticker: str, reason: str) -> None` — INFO `"%s: plan rejected (%s) -- not stored, not posted"`.
  - `scan_run._issue_blocked(item, frames: dict, account_cfg: dict, *, trade_log, confirmations=None) -> bool` — the one wiring the confluence, short and outlook paths call (V267-18 calls `issue_gate` directly).
  - `scan_run._without_own_row(open_trades: list[dict], item) -> list[dict]` — the rows minus any whose `plan_id` equals `item.plan_v2.plan_id`; the list unchanged (a copy) when the item has no v2 plan or its `plan_id` is None (consumed by V267-17b).
  - `scan_run._stamp_base_risk_flags(item, open_trades: list, frames: dict, account_cfg: dict) -> None` — today's E7/E8/E47 flag block, moved, counting `_without_own_row(open_trades, item)` (controller decision: a gate-passed plan is never flagged by its own placeholder).
  - Every plan stored through `scan_run._persist_plan_v2` carries `ext_eligible` True/False (short lane and outlook included: both persist through it).

- [ ] **Step 1: Write the gate's failing tests** in `tests/edge/test_issue_gate.py`:

```python
"""v267 spec § 3 / Handoff 3-4: heat at issue counts resting plans; a breach is a rejection."""
import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.edge import ext_brake, issue_gate

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


@pytest.fixture(autouse=True)
def caps(monkeypatch):
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)


def _trade(ticker, risk_pct, plan_id=None):
    return {"ticker": ticker, "risk_pct": risk_pct, "plan_id": plan_id, "status": "open"}


def _plan(plan_id, ticker="AAA", status="PENDING", **kw):
    return SimpleNamespace(plan_id=plan_id, ticker=ticker, status=status, **kw)


def _twin_frames(*tickers):
    close = 100.0 + np.cumsum(np.sin(np.arange(120)))     # identical series: corr 1.0
    frame = pd.DataFrame({"Close": close}, index=pd.bdate_range("2026-06-01", periods=120))
    return {t: frame.copy() for t in tickers}


def test_resting_rows_are_pending_plans_without_a_trade_row():
    rows = issue_gate.resting_rows([_trade("BBB", 1.0, plan_id="p2")],
                                   [_plan("p1"), _plan("p2", "BBB"), _plan("p3", status="ACTIVE")], 1.0)
    assert rows == [{"ticker": "AAA", "plan_id": "p1", "risk_pct": 1.0, "resting": True}]


def test_pending_plan_with_placeholder_counts_once():
    book = [_trade("AAA", 5.0, plan_id="p1")]          # the placeholder row of PENDING p1
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=[_plan("p1")]) is None


def test_resting_plans_breach_portfolio_heat():
    book = [_trade("AAA", 1.5), _trade("BBB", 1.5)]
    two = [_plan("r1", "CCC"), _plan("r2", "DDD")]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=two) is None   # 3+2+1 = 6
    three = [*two, _plan("r3", "EEE")]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book,
                                      plans=three) == issue_gate.PORTFOLIO_HEAT == "portfolio heat"


def test_resting_plans_count_in_correlated_heat():
    frames = _twin_frames("AAA", "BBB")
    two = [_plan("r1", "AAA"), _plan("r2", "AAA")]
    assert issue_gate.issue_rejection("BBB", frames, CFG, open_trades=[], plans=two) is None   # 2+1 = 3
    three = [*two, _plan("r3", "AAA")]
    assert issue_gate.issue_rejection("BBB", frames, CFG, open_trades=[],
                                      plans=three) == issue_gate.CORRELATED_HEAT == "correlated heat"


def test_the_candidate_is_counted_at_the_account_risk_pct():
    book = [_trade("AAA", 4.5)]
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=book, plans=[]) is None
    assert issue_gate.issue_rejection("ZZZ", {}, {**CFG, "risk_pct": 2.0}, open_trades=book,
                                      plans=[]) == "portfolio heat"


def test_an_empty_book_issues():
    assert issue_gate.issue_rejection("ZZZ", {}, CFG, open_trades=[], plans=[]) is None


@pytest.mark.parametrize("effective", [True, False])
def test_stamp_issue_records_the_effective_switch(monkeypatch, effective):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: effective)
    plan = _plan("p1", ext_eligible=None)
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is effective


def test_stamp_issue_never_rewrites_a_stamped_plan(monkeypatch):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: pytest.fail("re-read the switch"))
    plan = _plan("p1", ext_eligible=False)
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is False


def test_stamp_issue_sets_the_field_on_a_plan_without_it(monkeypatch):
    monkeypatch.setattr(ext_brake, "ext_entries_effective", lambda: True)
    plan = SimpleNamespace(plan_id="p1")
    issue_gate.stamp_issue(plan)
    assert plan.ext_eligible is True


def test_log_rejection_wording(caplog):
    with caplog.at_level(logging.INFO, logger="swingbot.core.edge.issue_gate"):
        issue_gate.log_rejection("AAA", "portfolio heat")
    assert "AAA: plan rejected (portfolio heat) -- not stored, not posted" in caplog.text
```

- [ ] **Step 2: Write the confluence wiring's failing tests** in `tests/scanning/test_v267_issue_rejection.py` (V267-17b appends the short and outlook tests to this file):

```python
"""v267: every confluence/short/outlook issue path rejects on heat before it stores."""
import inspect
import logging
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.edge import issue_gate
from swingbot.core.market import session
from swingbot.core.scanning import scan_run

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


class _Log:
    def __init__(self, rows):
        self.rows = rows

    def get_trades(self, **kw):
        return list(self.rows)


class _Store:
    plans: list = []

    def open_plans(self):
        return list(type(self).plans)


class _Confirmations:
    def __init__(self):
        self.revoked = []

    def revoke_confirmation(self, key, value, previous):
        self.revoked.append((key, value, previous))


def _item(paper_logged=True, plan=True):
    return SimpleNamespace(
        paper_logged=paper_logged, previous_confirmed=None,
        plan_v2=SimpleNamespace(plan_id="new", ticker="ZZZ") if plan else None,
        result=SimpleNamespace(ticker="ZZZ", state_key="k", state_value="v"))


@pytest.fixture
def gate_env(monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)
    _Store.plans = [SimpleNamespace(plan_id=f"r{i}", ticker=f"R{i}", status="PENDING") for i in range(3)]
    monkeypatch.setattr(scan_run, "PlanStore", _Store)


def test_a_breach_is_rejected_logged_and_its_confirmation_revoked(gate_env, caplog):
    confirmations = _Confirmations()
    with caplog.at_level(logging.INFO):
        blocked = scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"ticker": "A", "risk_pct": 3.0}]),
                                          confirmations=confirmations)
    assert blocked is True                                  # 3 open + 3 resting + 1 > 6
    assert "ZZZ: plan rejected (portfolio heat)" in caplog.text
    assert confirmations.revoked == [("k", "v", None)]


def test_room_under_the_cap_issues(gate_env, caplog):
    confirmations = _Confirmations()
    _Store.plans = _Store.plans[:2]
    with caplog.at_level(logging.INFO):
        assert scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"ticker": "A", "risk_pct": 3.0}]),
                                       confirmations=confirmations) is False
    assert "plan rejected" not in caplog.text and confirmations.revoked == []


@pytest.mark.parametrize("item", [_item(paper_logged=False), _item(plan=False)])
def test_a_snapshot_or_planless_item_is_never_gated(gate_env, monkeypatch, item):
    monkeypatch.setattr(scan_run, "PlanStore", lambda: pytest.fail("read the plans"))
    assert scan_run._issue_blocked(item, {}, CFG, trade_log=_Log([])) is False


def test_the_gate_is_off_unless_the_v2_engine_is_on(gate_env, monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    assert scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"risk_pct": 9.0}])) is False


def test_persist_stamps_ext_eligible_before_the_write(monkeypatch):
    seen = []

    class Store:
        def add(self, plan):
            seen.append(plan.ext_eligible)
    monkeypatch.setattr(scan_run, "PlanStore", Store)
    monkeypatch.setattr(scan_run, "log_plan_armed", lambda plan: None)
    monkeypatch.setattr(issue_gate.ext_brake, "ext_entries_effective", lambda: False)
    plan = SimpleNamespace(plan_id="p1", ticker="AAA", ext_eligible=None)
    scan_run._persist_plan_v2(plan)
    assert seen == [False]


def test_the_confluence_loop_gates_before_it_stores():
    src = inspect.getsource(scan_run._sync_run_scan)
    assert src.index("_issue_blocked(") < src.index("_persist_plan_v2(")
    assert "_stamp_base_risk_flags(" in src and "heat_mod.heat_check(" not in src


def test_a_gate_passed_plan_is_not_heat_flagged_by_its_own_placeholder(gate_env, monkeypatch):
    """Controller 2026-12-06: gate passes -> no heat/cluster flag, size unchanged."""
    _Store.plans = []
    monkeypatch.setattr(scan_run.throttle, "kill_state", lambda: {"on": False})
    book = [{"ticker": "A", "risk_pct": 4.5}]
    item = _item()
    assert scan_run._issue_blocked(item, {}, CFG, trade_log=_Log(book)) is False      # 4.5 + 1 <= 6
    after_log = [*book, {"ticker": "ZZZ", "risk_pct": 1.0, "plan_id": "new"}]       # its own placeholder
    scan_run._stamp_base_risk_flags(item, after_log, {}, CFG)
    assert getattr(item, "heat_blocked", None) is None
    assert getattr(item, "cluster_blocked", None) is None


def test_without_own_row_keeps_every_row_for_a_legacy_item():
    rows = [{"ticker": "A", "plan_id": None}, {"ticker": "B", "plan_id": "new"}]
    assert scan_run._without_own_row(rows, _item(plan=False)) == rows
    assert scan_run._without_own_row(rows, _item()) == [rows[0]]


def test_the_kill_switch_still_labels_a_plan_issued_overnight(monkeypatch):
    """Handoff 1: the throttle never reads the session, so it gates every phase."""
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(session, "session_phase", lambda now=None: session.PHASE_OVERNIGHT)
    monkeypatch.setattr(scan_run.throttle, "kill_state", lambda: {"on": True, "reason": "dd"})
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAA"))
    scan_run._stamp_base_risk_flags(item, [], {}, CFG)
    assert item.kill_switch_blocked == {"on": True, "reason": "dd"}
```

- [ ] **Step 3: Run both files to verify they fail**

Run: `python scripts/dev/testrun.py file tests/edge/test_issue_gate.py` — collection error `ImportError: cannot import name 'issue_gate'`.
Run: `python scripts/dev/testrun.py file tests/scanning/test_v267_issue_rejection.py` — same collection error.

- [ ] **Step 4: Implement `swingbot/core/edge/issue_gate.py`** with the five names and two constants of the Interfaces block. Module docstring: v267 spec § 3 and Handoff 3/4 — under resting orders every issued plan can fill without the bot acting, so heat at issue counts every open trade (as `open_heat` counts it, original risk) plus every PENDING plan with no open trade row at the account `risk_pct`; a breach is a rejection, never a label; no re-check at fill (the order is already at the broker); `ext_eligible` is stamped once at issue and a later `EXT_ENTRIES` flip or brake trip never rewrites it. Imports: `logging`, `swingbot.core.edge.correlation`, `swingbot.core.edge.ext_brake`, `swingbot.core.edge.heat`, `PlanStatus` from `swingbot.core.planning.plan_types`; `log = logging.getLogger(__name__)`. `stamp_issue` calls `ext_brake.ext_entries_effective()` through the module attribute (the tests patch it there). Each function stays under complexity 5.

- [ ] **Step 5: Wire `scan_run.py`.**
  1. Import `from swingbot.core.edge import issue_gate` beside the other `swingbot.core.edge` imports.
  2. `_persist_plan_v2`: call `issue_gate.stamp_issue(plan_v2)` right after `_stamp_persist_age(plan_v2, requote)`, before `PlanStore().add(plan_v2)`. Add one docstring line: "v267: stamps `ext_eligible` at issue (issue_gate.stamp_issue)".
  3. Add after `_log_heat_block`:

```python
def _issue_blocked(item, frames: dict, account_cfg: dict, *, trade_log, confirmations=None) -> bool:
    """v267 spec § 3: True when issuing this item's plan would breach portfolio
    or correlated heat with resting plans counted (issue_gate). Then nothing is
    stored or posted, the rejection is logged, and a confirmed setup is revoked
    so it can alert once heat frees (same rule as _skip_rejected_plan). Only an
    item that would store a live v2 plan is gated: a !check snapshot and a
    legacy-engine item keep today's flag-only labels."""
    plan_v2 = getattr(item, "plan_v2", None)
    if not getattr(item, "paper_logged", False) or plan_v2 is None or config.PLAN_ENGINE_V2 != "on":
        return False
    ticker = item.result.ticker
    reason = issue_gate.issue_rejection(
        ticker, frames, account_cfg,
        open_trades=trade_log.get_trades(status="open", limit=None),
        plans=PlanStore().open_plans())
    if reason is None:
        return False
    issue_gate.log_rejection(ticker, reason)
    if confirmations is not None:
        confirmations.revoke_confirmation(item.result.state_key, item.result.state_value,
                                          getattr(item, "previous_confirmed", None))
    return True
```

  4. Add `_without_own_row(open_trades, item) -> list[dict]`: `own = getattr(getattr(item, "plan_v2", None), "plan_id", None)`; `return list(open_trades) if own is None else [t for t in open_trades if t.get("plan_id") != own]`. Docstring: the candidate's own placeholder trade (logged just before the flags) is the candidate itself, already counted as `candidate_risk_pct`; counting it again flagged gate-passed plans at size 0 (controller decision 2026-12-06).
     Add `_stamp_base_risk_flags(item, open_trades, frames, account_cfg) -> None` holding the alert loop's three flag blocks (`# Portfolio heat cap (Edge plan E7)` through `item.kill_switch_blocked = kill_st`) **verbatim, comments included**, with `result.ticker` read as `item.result.ticker`, `fresh_data` as `frames`, and a first line `open_trades = _without_own_row(open_trades, item)`. Docstring: "E7/E8/E47 labels, flagged never hidden; moved out of the alert loop by v267 so the loop's complexity drops; v267 also stops counting the candidate's own placeholder row, so a plan the issue gate passed is never flagged."
  5. In `_sync_run_scan`'s alert loop, right after `funnel.record_decision(item)`:

```python
        # v267 spec § 3: heat counts resting plans at issue and a breach is a
        # rejection -- nothing stored, nothing posted (issue_gate).
        if _issue_blocked(item, fresh_data, account_cfg, trade_log=trade_log,
                          confirmations=state if require_confirmation else None):
            continue
```

  and replace the moved flag block with `_stamp_base_risk_flags(item, trade_log.get_trades(status="open", limit=None), fresh_data, account_cfg)`, keeping the comment line "open_trades re-read per item (not once per scan) so heat from trades logged earlier in THIS same scan pass is accounted for." above the call.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `/replicate-prod-db` first (the scanning neighbours reach the plan store), then
`python scripts/dev/testrun.py file tests/edge/test_issue_gate.py` — all pass.
`python scripts/dev/testrun.py file tests/scanning/test_v267_issue_rejection.py` — all pass.
Neighbours that call `_persist_plan_v2` or the flag block: `python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py`, `... file tests/scanning/test_outlook_run.py` — green.
Run: `python scripts/dev/complexity_gate.py` — exit 0; `_sync_run_scan` is at most 93 (three flag branches out, one gate branch and one conditional expression in), every new function < 15.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/edge/issue_gate.py swingbot/core/scanning/scan_run.py tests/edge/test_issue_gate.py tests/scanning/test_v267_issue_rejection.py
git commit -m "feat(v267): heat at issue counts resting plans and rejects; ext_eligible stamped (V267-17)"
```

### Task V267-17b: Issue gate on the short lane and the outlook

**Model:** sonnet — two call sites of a helper V267-17 already built and tested, plus one test patch; the logic is fixed upstream.

Second half of the V267-17 split: the short lane (`short_run._alert_for`) and
the outlook (`outlook_run._issue`) call `scan_run._issue_blocked` before they
persist anything. Both already get the `ext_eligible` stamp, since they
persist through `short_run._log_trade` -> `scan_run._persist_plan_v2`.

**Files:**
- Modify: `swingbot/core/scanning/short_run.py` (`_alert_for` ~:286 gains `confirmations=None` and the gate; `_build_alerts` ~:352 passes the lane's confirmations; `_stamp_risk_flags` ~:238 skips the plan's own placeholder row)
- Modify: `swingbot/core/scanning/outlook_run.py` (`_issue` ~:231 gate; its card's flags go through `short_run._stamp_risk_flags`, so they inherit the fix)
- Modify: `tests/scanning/test_outlook_run.py` (`test_issue_stamps_the_plan_and_logs_an_outlook_trade` pins the gate open)
- Test: `tests/scanning/test_v267_issue_rejection.py` (append; created by V267-17)

**Interfaces:**
- Consumes (V267-17): `scan_run._issue_blocked(item, frames: dict, account_cfg: dict, *, trade_log, confirmations=None) -> bool`; `scan_run._without_own_row(open_trades, item) -> list[dict]`; `issue_gate.stamp_issue` already runs inside `scan_run._persist_plan_v2`.
- Produces: `short_run._alert_for(item, frames, spy_df, account_cfg, alerts, funnel=None, requote=None, confirmations=None)`; a heat-rejected short or outlook item stores no plan, logs no trade, builds no card.

- [ ] **Step 1: Append the failing tests** to `tests/scanning/test_v267_issue_rejection.py` (imports go to the top of the file, beside V267-17's):

```python
from swingbot.core.scanning import outlook_run as orun
from swingbot.core.scanning import short_run
from swingbot.core.scanning.outlook_types import OutlookResult
from tests.scanning.test_outlook_run import MONDAY, SUNDAY
from tests.scanning.test_outlook_run import _item as _outlook_item
from tests.scanning.test_short_lane_scan import (  # noqa: F401
    _FakeLog, _ready_item, alert_env, both_directions, frame, merge_env)


def test_the_short_lane_posts_and_logs_nothing_on_a_rejection(alert_env, monkeypatch):
    fake, seen = _FakeLog(), []
    monkeypatch.setattr(short_run, "trade_log", fake)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append((item.result.ticker, trade_log, confirmations)) or True)
    assert short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame()) == []
    assert fake.logged == [] and seen == [("AAA", fake, None)]


def test_the_short_lane_still_posts_when_the_gate_passes(alert_env, monkeypatch):
    fake = _FakeLog()
    monkeypatch.setattr(short_run, "trade_log", fake)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked", lambda *a, **k: False)
    alerts = short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame())
    assert len(alerts) == 1 and [t["ticker"] for t in fake.logged] == ["AAA"]


def test_the_short_lane_hands_its_confirmation_store_to_the_gate(alert_env, monkeypatch):
    marker, seen = object(), []
    monkeypatch.setattr(short_run, "trade_log", _FakeLog())
    monkeypatch.setattr(short_run, "_rebuild_fn", lambda frames, context: None)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append(confirmations) or True)

    class Requote:
        def __init__(self, items):
            self.items = items

        def iter_fresh(self, items, rebuild=None):
            return iter(items)
    monkeypatch.setattr(short_run, "Requote", Requote)
    short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame(),
                            qualify_context=SimpleNamespace(confirmations=marker))
    assert seen == [marker]


def test_an_outlook_rejection_issues_no_plan_and_no_card(monkeypatch):
    monkeypatch.setattr(orun, "build_explanation", lambda *a, **k: "why")
    monkeypatch.setattr(orun.scan_run, "_earnings_in_window", lambda *a: None)
    monkeypatch.setattr(orun, "plan_numbers_for_display", lambda plan, legacy: dict(legacy))
    monkeypatch.setattr(orun.account_module, "load_account_config", lambda: CFG)
    seen = []
    monkeypatch.setattr(orun.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append((cfg, trade_log, confirmations)) or True)
    monkeypatch.setattr(orun.short_run, "_log_trade", lambda *a, **k: pytest.fail("stored"))
    monkeypatch.setattr(orun, "_card", lambda *a: pytest.fail("card built"))
    result = OutlookResult(run_date=SUNDAY, target=MONDAY)
    item = _outlook_item("AAPL")
    orun._issue(item, item.plan_v2, result, frames={}, spy=None)
    assert result.plans == [] and result.alerts == []
    assert seen == [(CFG, orun.scan_run.trade_log, None)]


def test_a_gate_passed_short_is_not_heat_flagged_by_its_own_placeholder(monkeypatch):
    """Controller 2026-12-06: gate passes -> no heat/cluster flag, size unchanged."""
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(short_run.throttle, "kill_state", lambda: {"on": False})
    book = [{"ticker": "A", "risk_pct": 4.5}, {"ticker": "ZZZ", "risk_pct": 1.0, "plan_id": "new"}]
    monkeypatch.setattr(short_run, "trade_log", _Log(book))
    item = _item()
    short_run._stamp_risk_flags(item, {}, CFG)
    assert getattr(item, "heat_blocked", None) is None
    assert getattr(item, "cluster_blocked", None) is None
    legacy = _item(plan=False)                     # no v2 plan: every row still counts, 5.5 + 1 > 6
    short_run._stamp_risk_flags(legacy, {}, CFG)
    assert legacy.heat_blocked["allowed"] is False
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_v267_issue_rejection.py`
Expected: the short-lane rejection test fails (`fake.logged` holds the AAA trade, `seen == []`), the own-placeholder test fails on `heat_blocked` being set, the confirmation test fails on `_build_alerts() got an unexpected ...` or `seen == []`, and the outlook test fails with `Failed: stored`. V267-17's tests still pass.

- [ ] **Step 3: Wire `short_run.py`.**
  - `_alert_for(item, frames, spy_df, account_cfg, alerts, funnel=None, requote=None, confirmations=None)`: right after the `if funnel is not None: funnel.record_decision(item)` lines add

```python
    # v267 spec § 3: heat at issue counts resting plans; a breach stores and posts nothing.
    if scan_run._issue_blocked(item, frames, account_cfg, trade_log=trade_log,
                               confirmations=confirmations):
        return
```

  - `_build_alerts`: pass `confirmations=getattr(qualify_context, "confirmations", None)` in its `_alert_for(...)` call. A `None` context (tests, `_bare_context`) reads as no store, so nothing is revoked.
  - `_stamp_risk_flags`: wrap the read as `open_trades = scan_run._without_own_row(trade_log.get_trades(status="open", limit=None), item)` and extend the docstring: "v267: the plan's own placeholder row is not counted again, so a plan the issue gate passed is never flagged (controller decision 2026-12-06)." The heat, cluster and kill-switch checks below stay as they are.

- [ ] **Step 4: Wire `outlook_run.py`.** In `_issue`, directly after `item.paper_logged, item.not_logged_reason = True, None`:

```python
    if scan_run._issue_blocked(item, frames, account_module.load_account_config(),
                               trade_log=scan_run.trade_log):
        return                           # v267: heat at issue; no plan, no trade, no card
```

  The outlook has no confirmation store. `_route` still marks the ticker issued for this run, so a second item on the same ticker is dropped silently, as today. Add one sentence to `_issue`'s docstring: "v267: a plan that would breach heat with resting plans counted is not issued (scan_run._issue_blocked)."

- [ ] **Step 5: Pin the gate open in the existing outlook test.** In `tests/scanning/test_outlook_run.py::test_issue_stamps_the_plan_and_logs_an_outlook_trade` add `monkeypatch.setattr(orun.scan_run, "_issue_blocked", lambda *a, **k: False)` beside its other patches (it builds a plan from a `SimpleNamespace` and must not read the book).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_v267_issue_rejection.py` — all pass.
Neighbours: `python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py`, `... file tests/scanning/test_outlook_run.py`, `... file tests/scanning/test_short_funnel.py`, `... file tests/scanning/test_short_lane_rebuild.py`, `... file tests/scanning/test_lane_overlap.py`, `... file tests/scanning/test_gap_sizing_cap_invariants.py` — green (the short-lane fixtures set `PLAN_ENGINE_V2="off"`, so the real gate returns False there).
Run: `python scripts/dev/complexity_gate.py` — exit 0 (`_alert_for` and `_issue` stay < 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/short_run.py swingbot/core/scanning/outlook_run.py tests/scanning/test_v267_issue_rejection.py tests/scanning/test_outlook_run.py
git commit -m "feat(v267): short lane and outlook reject on heat at issue (V267-17b)"
```

### Task V267-18: Strategy pass gains the issue gate

**Model:** sonnet — one new gate call in a well-tested emit function, with the rule and its tests fixed by V267-17; the only judgement call (offline callers stay ungated) is decided here.

The strategy pass had no heat check: `_emit_signal` stores every plan
(`deps.plan_store.add(plan)`) and opens a trade only when `_goes_live`. A
stored-only plan is still a resting order (PlanManager logs a trade for it on
fill), so the gate runs before the store for every emitted plan, live or
stored-only, and the plan that passes is stamped `ext_eligible`.

`run_strategy_pass` is called by twelve test files with fakes that have no
`get_trades`/`open_plans`. The gate therefore needs an account: it runs only
when `deps.account_cfg` is set. `run_strategy_pass` takes a new
`account_cfg=None` keyword, and the one live caller,
`scan_run._maybe_run_strategy_pass`, passes `load_account_config()`. That one
keyword is the only `scan_run.py` line this task touches (V267-17, which also
edits the file, is a prerequisite, so no merge clash).

**Files:**
- Modify: `swingbot/core/scanning/strategy_pass.py` (import `issue_gate`; `PassResult` ~:89 gains `heat_rejected`; `_PassDeps` ~:108 gains `account_cfg`, `frames`; new `_heat_rejected` next to `_stamp_issued_for_open` ~:154; `_emit_signal` ~:267 gates and stamps before the store; `run_strategy_pass` ~:335 gains `account_cfg=None`)
- Modify: `swingbot/core/scanning/scan_run.py` (`_maybe_run_strategy_pass` ~:150: `account_cfg=load_account_config()` in the `run_strategy_pass(...)` call)
- Test: `tests/scanning/test_strategy_pass_heat.py` (create; suite `scanning`)

**Interfaces:**
- Consumes (V267-17): `issue_gate.issue_rejection(ticker, frames, account_cfg, *, open_trades, plans) -> str | None`, `issue_gate.log_rejection(ticker, reason)`, `issue_gate.stamp_issue(plan)`.
- Produces:
  - `PassResult.heat_rejected: int = 0` — signals whose plan was not stored because of heat.
  - `_PassDeps.account_cfg: dict | None = None`, `_PassDeps.frames: dict | None = None` (trailing fields, defaults keep every positional construction valid).
  - `strategy_pass._heat_rejected(deps: _PassDeps, plan, *, ticker: str) -> bool`.
  - `run_strategy_pass(..., shadow_seen=None, account_cfg: dict | None = None) -> PassResult`; `account_cfg=None` means no gate (offline and test callers).

- [ ] **Step 1: Write the failing tests** in `tests/scanning/test_strategy_pass_heat.py`:

```python
"""v267 spec § 3: the strategy pass rejects on heat with resting plans counted, before it stores."""
import inspect
import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.scanning import scan_run
from swingbot.core.scanning import strategy_pass as sp
from tests.scanning.test_strategy_pass_emit import _Log, _Store, _plan

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


class _BookLog(_Log):
    def __init__(self, rows=()):
        super().__init__()
        self.rows = list(rows)

    def get_trades(self, **kw):
        return list(self.rows)


class _BookStore(_Store):
    def open_plans(self):
        return [p for p in self.plans if p.status == "PENDING"]


def _resting(n, ticker="R"):
    return [SimpleNamespace(plan_id=f"r{i}", ticker=f"{ticker}{i}" if ticker == "R" else ticker,
                            status="PENDING") for i in range(n)]


def _candidate():
    plan = _plan()
    plan.status, plan.ext_eligible = "PENDING", None
    return plan


@pytest.fixture(autouse=True)
def caps(monkeypatch):
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)
    monkeypatch.setattr(sp.issue_gate.ext_brake, "ext_entries_effective", lambda: True)


def _deps(*, resting=0, open_risk=3.0, mode="live", account_cfg=CFG, frames=None):
    store = _BookStore()
    store.plans.extend(_resting(resting))
    return sp._PassDeps(plan_store=store, trade_log=_BookLog([{"ticker": "X", "risk_pct": open_risk}]),
                        mode=mode, live_allow=set(), rs_combined_of=lambda ticker: None,
                        account_cfg=account_cfg, frames=frames)


def _emit(deps, monkeypatch, plan=None):
    plan = plan or _candidate()
    monkeypatch.setattr(sp, "build_strategy_plan_at", lambda *a, **k: plan)
    monkeypatch.setattr(sp, "risk_sizing_ok", lambda plan: True)
    monkeypatch.setattr(sp, "build_strategy_alert_embed", lambda plan: "embed")
    result = sp.PassResult()
    sp._emit_signal(result, None, ticker="AAPL", strategy="Fibonacci", direction="bullish",
                    horizon="4w", bar_date="2026-09-25", regime=None, deps=deps)
    return result, plan


def test_a_breach_is_not_stored_not_opened_not_posted(monkeypatch, caplog):
    deps = _deps(resting=3)                                       # 3 open + 3 resting + 1 > 6
    with caplog.at_level(logging.INFO):
        result, plan = _emit(deps, monkeypatch)
    assert result.heat_rejected == 1 and result.opened == 0 and result.alerts == []
    assert plan not in deps.plan_store.plans and deps.trade_log.logged == []
    assert "AAPL: plan rejected (portfolio heat)" in caplog.text


def test_room_under_the_cap_stores_opens_and_stamps(monkeypatch):
    deps = _deps(resting=2)                                       # 3 + 2 + 1 = 6
    result, plan = _emit(deps, monkeypatch)
    assert (result.heat_rejected, result.opened, len(result.alerts)) == (0, 1, 1)
    assert plan in deps.plan_store.plans and plan.ext_eligible is True


def test_a_stored_only_plan_is_gated_too(monkeypatch):
    deps = _deps(resting=3, mode="shadow")
    result, plan = _emit(deps, monkeypatch)
    assert (result.heat_rejected, result.stored_only) == (1, 0)
    assert plan not in deps.plan_store.plans


def test_resting_plans_count_in_correlated_heat(monkeypatch):
    close = 100.0 + np.cumsum(np.sin(np.arange(120)))
    twin = pd.DataFrame({"Close": close}, index=pd.bdate_range("2026-06-01", periods=120))
    deps = _deps(open_risk=0.0, frames={"AAPL": twin, "MSFT": twin.copy()})
    deps.plan_store.plans.extend(_resting(3, ticker="MSFT"))      # 3 % correlated + 1 > 3
    result, _ = _emit(deps, monkeypatch)
    assert result.heat_rejected == 1


def test_no_account_means_no_gate_but_the_stamp_still_runs(monkeypatch):
    deps = sp._PassDeps(plan_store=_Store(), trade_log=_Log(), mode="live", live_allow=set(),
                        rs_combined_of=lambda ticker: None)       # fakes without get_trades/open_plans
    result, plan = _emit(deps, monkeypatch)
    assert result.opened == 1 and plan.ext_eligible is True


def test_run_strategy_pass_threads_the_account_and_the_frames(monkeypatch):
    frame = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.bdate_range("2026-09-24", periods=2))
    seen = []
    monkeypatch.setattr(sp, "completed_frame", lambda raw, now: raw)
    monkeypatch.setattr(sp, "strategy_signals", lambda frame, horizon, spy_df: [("Fibonacci", "bullish")])
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    monkeypatch.setattr(sp, "_emit_signal", lambda result, frame, *, deps, **kw: seen.append(deps))
    fresh = {"AAPL": frame}
    sp.run_strategy_pass(["AAPL"], fresh, now=None, horizons=["4w"], spy_df=None, regimes=None,
                         rs_combined_of=lambda t: None, mode="live", live_allow=set(),
                         trade_log=_Log(), plan_store=_Store(), account_cfg=CFG)
    assert seen[0].account_cfg is CFG and seen[0].frames is fresh


def test_the_scan_hands_the_account_to_the_pass():
    src = inspect.getsource(scan_run._maybe_run_strategy_pass)
    assert "account_cfg=load_account_config()" in src
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_heat.py`
Expected: FAIL — `TypeError: _PassDeps.__init__() got an unexpected keyword argument 'account_cfg'` (and `AttributeError: module ... has no attribute 'issue_gate'` from the autouse fixture).

- [ ] **Step 3: Implement in `strategy_pass.py`.**
  1. `from swingbot.core.edge import issue_gate` beside the other `swingbot.core.edge` imports.
  2. `PassResult`: add `heat_rejected: int = 0` after `headroom`, comment `# v267: not stored -- heat at issue with resting plans counted`.
  3. `_PassDeps`: append `account_cfg: dict | None = None  # v267: None = no heat gate (offline/test callers)` and `frames: dict | None = None  # v267: the scan's frames, for correlated heat`.
  4. Add after `_stamp_issued_for_open`:

```python
def _heat_rejected(deps: _PassDeps, plan, *, ticker: str) -> bool:
    """v267 spec § 3: True when storing this plan would breach portfolio or
    correlated heat with every resting plan counted (issue_gate). A stored-only
    plan is gated too: PlanManager logs a trade for it on fill, so it is a
    resting order like any other. No account (offline and test callers) means
    no gate; the live scan always passes one."""
    if deps.account_cfg is None:
        return False
    reason = issue_gate.issue_rejection(
        ticker, deps.frames or {}, deps.account_cfg,
        open_trades=deps.trade_log.get_trades(status="open", limit=None),
        plans=deps.plan_store.open_plans())
    if reason is None:
        return False
    issue_gate.log_rejection(ticker, reason)
    return True
```

  5. `_emit_signal`: between `_stamp_issued_for_open(plan, deps.now)` and `deps.plan_store.add(plan)`:

```python
    if _heat_rejected(deps, plan, ticker=ticker):
        result.heat_rejected += 1
        return
    issue_gate.stamp_issue(plan)
```

  Update its docstring: "Store and, when eligible, alert one fired strategy signal; v267: a plan that breaches heat at issue is neither stored nor posted."
  6. `run_strategy_pass`: add the keyword `account_cfg: dict | None = None` after `shadow_seen`, document it in the docstring (`account_cfg`: the account the heat gate counts against; None skips the gate), and build the deps with `..., earnings_of, now, account_cfg=account_cfg, frames=fresh_data)`.

- [ ] **Step 4: Pass the account from the scan.** In `scan_run._maybe_run_strategy_pass`, add `account_cfg=load_account_config(),` to the `strategy_pass.run_strategy_pass(...)` call (after `shadow_seen=_compression_seen()`). `load_account_config` is already imported in `scan_run.py`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_heat.py` — all pass.
Neighbours (they build `_PassDeps` or call `run_strategy_pass` without an account, so the gate stays off): `python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_emit.py`, `... file tests/scanning/test_strategy_pass_frame.py`, `... file tests/scanning/test_strategy_pass_signals.py`, `... file tests/scanning/test_headroom_live.py`, `... file tests/scanning/test_pullback_dryup_live.py`, `... file tests/scanning/test_gate_rejection_hooks.py`, `... file tests/scanning/test_compression_earnings_gate.py` — green. The stamp now runs for every stored plan; `ext_entries_effective` reads the test DB's kill-switch table (run `/replicate-prod-db` first if a neighbour reaches the DB).
Run: `python scripts/dev/complexity_gate.py` — exit 0 (`_emit_signal` stays < 15).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/strategy_pass.py swingbot/core/scanning/scan_run.py tests/scanning/test_strategy_pass_heat.py
git commit -m "feat(v267): strategy pass rejects on heat at issue and stamps ext_eligible (V267-18)"
```

### Task V267-19: Admin risk view: resting heat and the brake

**Model:** sonnet — additive payload keys and one small route pair on an established API with its contract tests; the numbers come from V267-17's function, so nothing is re-derived.

Spec § 3 says the admin risk view "shows the same heat the issuer enforces,
resting plans included", and Handoff 2 says the admin clears the brake. Three
**top-level** keys join the `GET /api/v1/risk` payload on both paths (the
refresher snapshot and the request-time fallback): `resting_heat` and
`issue_heat` (percent of balance, from `issue_gate.resting_rows`, the issuer's
own count) and `ext_brake` (read live, like the kill switch). Top-level on
purpose: `tests/admin_snapshots/golden_book.assert_matches_golden` compares only
the golden's top-level keys, so new top-level keys leave the golden alone,
while a new key inside `heat` would break its exact key comparison. A route
pair `GET`/`POST /api/v1/risk/ext-brake` reads and clears the brake. The
Angular side is V267-31.

**Files:**
- Modify: `swingbot/core/analytics/risk_payload.py` (import `issue_gate`; new `_resting_inputs`, `_issue_heat` before `market_body` ~:418; `market_body` and `empty_body` ~:447 gain the two heat keys)
- Modify: `swingbot/admin/api_v1/risk.py` (new `_brake_block` after `_fresh_kill` ~:140; `_risk_from_snapshot` ~:335 merges the doc over `empty_body()` and adds `ext_brake`; `_risk_on_request` ~:352 adds `ext_brake`; `get_risk` docstring lists the keys; new `get_ext_brake`, `clear_ext_brake` after `set_killswitch`)
- Modify: `tests/admin_snapshots/test_risk_payload.py` (`BODY_KEYS` gains the two heat keys; `seams` pins `_resting_inputs`)
- Modify: `tests/admin_snapshots/test_risk_route.py` (`test_risk_on_with_no_row_returns_empty_body_refreshing` expects `ext_brake`)
- Modify: `tests/admin/test_api_v1_risk.py` (`test_risk_shape` declares the three keys and the `ext_brake` shape)
- Modify: `tests/admin/access_expectations.py` (the two new rules)
- Test: `tests/admin_snapshots/test_risk_resting_heat.py` (create; suite `admin-snapshots`)
- Test: `tests/admin/test_api_ext_brake.py` (create; suite `admin`)

**Interfaces:**
- Consumes:
  - V267-4: `ext_brake.brake_state() -> dict` (`on, reason, at, streak`), `ext_brake.clear_brake() -> dict`, `ext_brake.record_exit(*, outside_regular_stop: bool) -> dict`, `ext_brake.ext_entries_effective() -> bool`.
  - V267-17: `issue_gate.resting_rows(open_trades: list[dict], plans: list, risk_pct: float) -> list[dict]`.
  - V267-2: `config.EXT_ENTRIES` (`"on"`/`"off"`), `config.EXT_LOSS_STREAK`.
- Produces (consumed by V267-31):
  - Risk payload top-level `resting_heat: float | None` — sum of `resting_rows(open_trades, open_plans, account risk_pct)` risk, 3 decimals; `None` when the open book, the plan store or the account is unreadable.
  - Risk payload top-level `issue_heat: float | None` — `heat.open_pct + resting_heat` (what the issuer counts before a candidate), 3 decimals; `None` when either part is `None`.
  - Risk payload top-level `ext_brake: {on: bool | None, reason: str | None, at: str | None, streak: int | None, entries: str}` — `brake_state()` plus `entries = config.EXT_ENTRIES`; on a read failure `on`/`reason`/`at`/`streak` are `None`.
  - `GET /api/v1/risk/ext-brake` → `200 {"ext_brake": {...}}` (viewer).
  - `POST /api/v1/risk/ext-brake` body exactly `{"on": false}` → `200 {"ext_brake": {...}}` after `clear_brake()`; any other body → `400 invalid`; write failure → `503 unavailable` (admin only).
  - `risk_payload._resting_inputs() -> tuple[list, float] | None`, `risk_payload._issue_heat(state: dict) -> dict`, `risk._brake_block() -> dict`.

- [ ] **Step 1: Write the payload's failing tests** in `tests/admin_snapshots/test_risk_resting_heat.py`:

```python
"""v267 spec § 3: the risk view shows the heat the issuer enforces, resting plans included."""
from types import SimpleNamespace

import pytest

import swingbot.admin.app  # noqa: F401  (app first: api_v1 modules import under it)
from swingbot.core.analytics import risk_payload
from swingbot.core.edge import ext_brake, issue_gate, throttle
from swingbot.core.planning import plan_store
from tests.admin_market.conftest import (  # noqa: F401
    _clear_login_limiter, admin_app, auth, client, market, on_client, session_is)
from tests.admin_snapshots.test_risk_route import doc, inputs
from tests.admin_snapshots.test_snapshot_door import snapshot_row, snapshot_store  # noqa: F401

PLANS = [SimpleNamespace(plan_id="r1", ticker="R1", status="PENDING"),
         SimpleNamespace(plan_id="p1", ticker="AAPL", status="PENDING"),
         SimpleNamespace(plan_id="a1", ticker="MSFT", status="ACTIVE")]
BOOK = [{"id": 1, "ticker": "AAPL", "plan_id": "p1", "risk_pct": 0.5, "status": "open"}]


def test_resting_and_issue_heat_are_the_issuers_count(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: (PLANS, 1.0))
    fields = risk_payload._issue_heat({"open_trades": BOOK, "open_heat": 0.5})
    expected = sum(r["risk_pct"] for r in issue_gate.resting_rows(BOOK, PLANS, 1.0))
    assert fields == {"resting_heat": 1.0, "issue_heat": 1.5} and fields["resting_heat"] == expected


def test_an_unreadable_book_or_store_reads_as_null(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: pytest.fail("read the plans"))
    assert risk_payload._issue_heat({"open_trades": None, "open_heat": None}) == {
        "resting_heat": None, "issue_heat": None}
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: None)
    assert risk_payload._issue_heat({"open_trades": BOOK, "open_heat": 0.5}) == {
        "resting_heat": None, "issue_heat": None}


def test_no_open_heat_keeps_resting_heat_and_nulls_issue_heat(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: (PLANS, 1.0))
    assert risk_payload._issue_heat({"open_trades": [], "open_heat": None}) == {
        "resting_heat": 2.0, "issue_heat": None}


def test_resting_inputs_swallow_a_store_failure(monkeypatch):
    def boom(self):
        raise RuntimeError("db down")
    monkeypatch.setattr(plan_store.PlanStore, "open_plans", boom)
    assert risk_payload._resting_inputs() is None


def test_empty_body_carries_the_heat_keys_as_null():
    body = risk_payload.empty_body()
    assert body["resting_heat"] is None and body["issue_heat"] is None


def test_an_old_snapshot_without_the_keys_serves_nulls_and_a_live_brake(on_client, market, snapshot_store,
                                                                        monkeypatch):
    old = {key: value for key, value in doc().items() if key not in ("resting_heat", "issue_heat")}
    snapshot_store.rows["risk"] = snapshot_row("risk", old, age_s=60, stale=False, inputs=inputs())
    monkeypatch.setattr(throttle, "kill_state", lambda: {"on": False, "reason": None, "at": None})
    monkeypatch.setattr(ext_brake, "brake_state",
                        lambda: {"on": True, "reason": "4 consecutive outside-regular stop-outs",
                                 "at": "2026-12-08T07:14:00+00:00", "streak": 4})
    body = on_client.get("/api/v1/risk").get_json()
    assert body["resting_heat"] is None and body["issue_heat"] is None
    assert body["ext_brake"]["on"] is True and body["ext_brake"]["streak"] == 4
```

- [ ] **Step 2: Write the route's failing tests** in `tests/admin/test_api_ext_brake.py`:

```python
"""v267 Handoff 2: the admin reads and clears the extended-hours brake (killswitch row ext_brake).

The killswitch table is truncated after every test, so nothing here touches the real bot."""
import pytest

from swingbot import config
from swingbot.core.edge import ext_brake
from tests.admin.api_v1_contract import assert_error

URL = "/api/v1/risk/ext-brake"


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 1)


def _trip():
    assert ext_brake.record_exit(outside_regular_stop=True)["tripped"] is True


def test_get_reports_a_clear_brake(client, auth):
    body = client.get(URL, headers=auth).get_json()
    assert body == {"ext_brake": {"on": False, "reason": None, "at": None, "streak": 0, "entries": "on"}}


def test_post_false_clears_a_tripped_brake(client, auth):
    _trip()
    assert ext_brake.ext_entries_effective() is False
    response = client.post(URL, json={"on": False}, headers=auth)
    assert response.status_code == 200
    block = response.get_json()["ext_brake"]
    assert (block["on"], block["streak"], block["reason"]) == (False, 0, None)
    assert ext_brake.ext_entries_effective() is True


@pytest.mark.parametrize("payload", [{"on": True}, {"on": "false"}, {"on": 0}, {}, ["on"]])
def test_anything_but_on_false_is_refused_and_changes_nothing(client, auth, payload):
    _trip()
    assert_error(client.post(URL, json=payload, headers=auth), "invalid", 400)
    assert ext_brake.brake_state()["on"] is True


def test_a_write_failure_is_503(client, auth, monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "clear_brake", boom)
    assert_error(client.post(URL, json={"on": False}, headers=auth), "unavailable", 503)


def test_a_read_failure_reads_as_unknown(client, auth, monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "brake_state", boom)
    block = client.get(URL, headers=auth).get_json()["ext_brake"]
    assert block == {"on": None, "reason": None, "at": None, "streak": None, "entries": "on"}


def test_the_entries_switch_rides_along(client, auth, monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert client.get(URL, headers=auth).get_json()["ext_brake"]["entries"] == "off"


def test_a_viewer_may_read_but_not_clear(viewer_client):
    client, _ = viewer_client
    assert client.get(URL).status_code == 200
    assert_error(client.post(URL, json={"on": False}), "forbidden", 403)


def test_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)
```

- [ ] **Step 3: Run both files to verify they fail**

Run: `/replicate-prod-db` first (the route tests read and write the `killswitch` table), then
`python scripts/dev/testrun.py file tests/admin_snapshots/test_risk_resting_heat.py` — FAIL, `AttributeError: ... has no attribute '_resting_inputs'` / `_issue_heat`, `KeyError: 'resting_heat'`.
`python scripts/dev/testrun.py file tests/admin/test_api_ext_brake.py` — FAIL, 404 on `/api/v1/risk/ext-brake`.

- [ ] **Step 4: Implement the payload keys in `risk_payload.py`.**
  - `from swingbot.core.edge import issue_gate` at module level (core imports core; `test_core_risk_modules_never_import_admin` stays green).
  - `_resting_inputs() -> tuple[list, float] | None`: lazy-import `PlanStore` (`swingbot.core.planning.plan_store`) and `load_account_config` (`swingbot.core.planning.account`); return `(PlanStore().open_plans(), float(load_account_config().get("risk_pct", 1.0)))`; on any exception `swallowed(log, "ops.risk.resting_inputs", exc, level=logging.DEBUG)` and return `None`. Docstring: the plans and the account risk the issuer counts (issue_gate); `None` when either is unreadable, so the page shows no figure rather than a wrong one.
  - `_issue_heat(state: dict) -> dict`: with `open_trades = state.get("open_trades")` `None`, return both keys `None` without calling `_resting_inputs`; with `_resting_inputs()` `None`, both `None`; else `resting = round(sum(row["risk_pct"] for row in issue_gate.resting_rows(open_trades, plans, risk_pct)), 3)` and `issue_heat = round(float(state["open_heat"]) + resting, 3)` when `state.get("open_heat") is not None`, else `None`. Docstring cites spec § 3 and Handoff 3 (a placeholder row counts once).
  - `market_body`: add `**_issue_heat(state),` right after the `"heat": {...}` entry; docstring gains "v267: `resting_heat`/`issue_heat` -- the issuer's count, resting plans included".
  - `empty_body`: add `"resting_heat": None, "issue_heat": None,` after `"heat"`.

- [ ] **Step 5: Implement the brake on the route in `api_v1/risk.py`.**
  - After `_fresh_kill`:

```python
def _brake_block() -> dict:
    """v267 Handoff 2: the extended-hours brake (killswitch row ext_brake), read
    live like the kill switch, with the EXT_ENTRIES switch beside it. A read
    failure reads as unknown (None), never as clear."""
    from swingbot.core.edge import ext_brake

    try:
        state = ext_brake.brake_state()
    except Exception as exc:
        swallowed(log, "ops.risk.ext_brake_unavailable", exc, level=logging.WARNING)
        state = {"on": None, "reason": None, "at": None, "streak": None}
    return {**state, "entries": config.EXT_ENTRIES}
```

  - `_risk_from_snapshot`: `doc = {**risk_payload.empty_body(), **(snap["doc"] or {})}` (a snapshot written before v267 gets `resting_heat`/`issue_heat` as `None`; comment says so), and add `"ext_brake": _brake_block(),` after `"killswitch": kill,`.
  - `_risk_on_request`: add `"ext_brake": _brake_block(),` after `"killswitch": kill,`.
  - `get_risk` docstring: add `resting_heat`, `issue_heat` (v267, the issuer's heat with resting plans) and `ext_brake` (live) to the top-level key list.
  - After `set_killswitch`:

```python
@api_v1.route("/risk/ext-brake", methods=["GET"])
@require_auth
def get_ext_brake():
    """v267: the extended-hours brake alone, `{"ext_brake": {...}}`."""
    return jsonify({"ext_brake": _brake_block()})


@api_v1.route("/risk/ext-brake", methods=["POST"])
@require_auth
def clear_ext_brake():
    """`{"on": false}` -- exactly that -- clears the extended-hours brake.

    Only the bot sets the brake (EXT_LOSS_STREAK outside-regular stop-outs in
    a row, V267-16); to stop extended-hours entries by hand set
    EXT_ENTRIES=off in the settings. Anything else is refused, as with the
    killswitch: a guessed body must never flip a risk control. Clearing
    applies to plans issued afterwards; resting plans keep the ext_eligible
    stamp they were issued with. The Discord flip notice is the bot's
    (V267-16); this route writes the row, and the write logs.
    """
    from swingbot.core.edge import ext_brake

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload.get("on") is not False:
        return error("invalid", "Body must be {\"on\": false}: the brake can only be cleared here.", 400)
    try:
        ext_brake.clear_brake()
    except Exception as exc:
        swallowed(log, "ops.risk.ext_brake_write", exc, level=logging.WARNING)
        return error("unavailable", "Could not clear the extended-hours brake.", 503)
    with _cache_lock:
        _cache.clear()
    return jsonify({"ext_brake": _brake_block()})
```

- [ ] **Step 6: Update the existing contract tests.**
  - `tests/admin_snapshots/test_risk_payload.py`: `BODY_KEYS` gains `"resting_heat", "issue_heat"`; the `seams` fixture adds `monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: ([], 1.0))` (keeps the body tests off the plan store).
  - `tests/admin_snapshots/test_risk_route.py::test_risk_on_with_no_row_returns_empty_body_refreshing`: the expected set becomes `set(risk_payload.empty_body()) | NEW_KEYS | {"killswitch", "scan_health", "ext_brake"}`.
  - `tests/admin/test_api_v1_risk.py::test_risk_shape`: the top-level `assert_shape` declares `"resting_heat": NULLABLE_NUMBER, "issue_heat": NULLABLE_NUMBER, "ext_brake": dict`, and a new `assert_shape(body["ext_brake"], {"on": (bool, type(None)), "reason": NULLABLE_STR, "at": NULLABLE_STR, "streak": (int, type(None)), "entries": str}, where="ext_brake")`.
  - `tests/admin/access_expectations.py`: add `"/risk/ext-brake"` to `_VIEWER_GET` (after `"/risk/killswitch"`) and `("/risk/ext-brake", "POST")` to `_ADMIN_WRITES` (after the killswitch row). `swingbot/admin/access.py` needs no change if `test_access_contract.py` passes; if it fails, the rule is classified by prefix there — add it beside `/risk/killswitch`.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_risk_resting_heat.py` — all pass.
`python scripts/dev/testrun.py file tests/admin/test_api_ext_brake.py` — all pass.
Neighbours: `python scripts/dev/testrun.py file tests/admin_snapshots/test_risk_payload.py`, `... file tests/admin_snapshots/test_risk_route.py` (the golden stays byte-identical: new keys are top-level), `... file tests/admin/test_api_v1_risk.py`, `... file tests/admin/test_access_contract.py`, `... file tests/admin/test_access.py` — green.
Run: `python scripts/dev/complexity_gate.py` — exit 0.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/analytics/risk_payload.py swingbot/admin/api_v1/risk.py tests/admin_snapshots/test_risk_resting_heat.py tests/admin/test_api_ext_brake.py tests/admin_snapshots/test_risk_payload.py tests/admin_snapshots/test_risk_route.py tests/admin/test_api_v1_risk.py tests/admin/access_expectations.py
git commit -m "feat(v267): risk view shows resting and issue heat; admin clears the extended-hours brake (V267-19)"
```
