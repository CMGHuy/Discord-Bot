# v263 — Alert and exit latency, part 2: scan extraction

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A: post each alert as soon as it is built, § Panel review
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part prepares `_sync_run_scan` for the early-post consumer without
changing what a scan does. V263-5 lifts the merge loop's per-ticker body into
`_merge_ticker` (and stamps each result with the wall-clock time its frame
was analysed). V263-6 lifts the alert loop's per-item body into
`_build_alert`. Both are pure moves: every existing end-to-end scan test stays
green unchanged, and the source-text pins that named `_sync_run_scan` are
re-pointed at the function that now holds the pinned line. V263-7 then gives
`_build_alert` its early order, used only when an outbox sink is set.

**Partner decision (2026-12-03, index Handoff item 2): `off` stays
byte-identical.** With `ap.sink is None` `_build_alert` keeps today's order
exactly: persist, `log_trade`, chart, *then* the heat, cluster and kill
labels. The candidate's own risk is therefore still counted twice at the
cap's edge (once inside `open_trades`, once as `candidate_risk_pct`). Only
the early order (sink set) evaluates the labels before persist, counts the
candidate once, holds plans that would dip into the reserve, and suppresses
a sibling that conflicts with a plan posted earlier this scan. V263-7 pins
both orders and both cap-edge outcomes.

**Code shape.** These tasks are written against `scan_run.py` blob
`aaa91ec48ae9` (merge loop l.889-967, alert loop l.1046-1376). The index's
Cross-plan edges (V261-11, V262-10, V262-13, V262-22) edit `_sync_run_scan`
first. Their edits sit in the crawl, live-price, telemetry and
market-context sections, not in the two loops moved here; carry them over
untouched. If one of them did land inside a moved loop, move it with the
body and say so in the task's report.

**Source pins outside the ledger's file lists.** Moving the loops breaks
more `inspect.getsource(_sync_run_scan)` / AST pins than the brief listed.
Each task below re-points the ones its move breaks, in the same commit:
V263-5 edits `tests/scanning/test_shock_step_gate.py`,
`tests/scanning/test_shock_state_stamp.py` and
`tests/regime/test_regime_wiring.py`; V263-6 edits
`tests/edge/test_risk_of_loss.py` and
`tests/tracking/test_log_trade_confidence_points.py` (in addition to the
three pins the ledger names). Two other pins are kept green by keeping the
pinned text, on purpose: `tests/scanning/test_opex_gates.py` (the
`"opex_close_window": 0` literal moves into `_MergeTally` once, and a local
`failed_counts = tally.failed_counts` keeps the funnel line), and
`tests/scanning/test_gap_sizing_cap_invariants.py` (the one `heat_check` and
one `cluster_check` call site keep the argument text
`account_cfg.get('risk_pct', 1.0)` through a local `account_cfg =
ap.account_cfg`).

---

# Phase 2: Scan extraction

### Task V263-5: Extract `_merge_ticker` from the merge loop; stamp `analysed_at`

**Model:** opus — a behaviour-preserving split of a legacy complexity-94 function with source pins in four test files; a wrong move silently changes confirmation state.

**Needs (cross-plan, index § Parallelisation):** V261-11, V262-10, V262-13 and V262-22 merged first. Start from the `_sync_run_scan` they leave.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — `_scan_ticker` (l.391-399), the merge section of `_sync_run_scan` (counter init l.825-837, loop l.889-967, every later read of those counters); new `_MergeTally`, `_MergeCtx`, `_merge_ticker` and four private helpers placed right above `_sync_run_scan`
- Modify: `scripts/dev/complexity_baseline.json` (`--update` only)
- Modify: `tests/scanning/test_shock_step_gate.py:174-178`, `tests/scanning/test_shock_state_stamp.py:145-158`, `tests/regime/test_regime_wiring.py:76-86` (re-point; outside the ledger row, see the part header)
- Create: `tests/scanning/test_scan_merge.py` (`tests/scanning/` is already the `scanning` suite)

**Interfaces:**
- Consumes: nothing from earlier v263 tasks. Today's `_attach_item_plan` (l.523), `_skip_rejected_plan` (l.96), `analyze._apply_sector_rs`, `rs_verdict`, `rejection_recorder.record_item_block`, and the module globals `state` and `config`.
- Produces (index Contracts, V263-5):
  - `@dataclass class _MergeTally` with fields `checked: int = 0`, `no_entry_point: int = 0`, `scenarios_found: int = 0`, `fully_qualifying: int = 0`, `mtf_misaligned: int = 0`, `data_quality_failed: int = 0`, `failed_counts: dict` (default factory: today's nine-key literal, all 0), `conf_level_counts: dict` (default `{}`), `filtered_by_confirmation: int = 0`, `filtered_by_rr: int = 0`, `rs_blocked: int = 0`, `newly_closed: list` (default `[]`), `near_close_warnings: list` (default `[]`); method `add_ticker(self, per_ticker: dict) -> None` (the counter fold).
  - `@dataclass(frozen=True) class _MergeCtx` with fields `require_confirmation: bool`, `fresh_data: dict`, `spy_df`, `breadth: float | None`, `regimes`, `regime`, `shock_state: str | None`, `regime_day`, `sector_of_ticker: dict`, `etf_symbol_of_sector: dict`, `sector_etf_frames: dict`, `funnel` (all required, in that order).
  - `_merge_ticker(per_ticker: dict | None, ctx: _MergeCtx, tally: _MergeTally) -> list` returns the ticker's kept `ScanItem`s, each stamped `item.analysed_at = per_ticker.get("analysed_at")`.
  - `_scan_ticker` returns its stats with an added key `"analysed_at": time.time()`, as a new dict (the dict `_scan_one` returned is not mutated).
  - Inside `_sync_run_scan`: locals `tally` and `mctx`; `tally.data_quality_failed` replaces `data_quality_failed_count` (V263-8 reads it).

- [ ] **Step 1: Write the failing tests** — create `tests/scanning/test_scan_merge.py`:

```python
"""V263-5: the merge loop's per-ticker body, lifted out of `_sync_run_scan`
unchanged, plus the wall-clock stamp each analysed ticker now carries."""
import time
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze, scan_run

FAILED_KEYS = ("min_reward", "min_stop_distance", "max_stop_distance", "min_risk_reward",
               "min_confluence", "min_confidence", "opex_close_window", "pullback_volume",
               "headroom")


class _Funnel:
    def __init__(self):
        self.merged, self.records = [], []

    def merge(self, events):
        self.merged.extend(events)

    def record_item(self, item, stage, reason=None):
        self.records.append((item.result.ticker, stage, reason))


class _State:
    def __init__(self, confirm):
        self.confirm, self.confirmed = confirm, []

    def confirmed_value(self, key):
        return "prev-" + key

    def confirm_or_update(self, key, value, required_confirmations):
        self.confirmed.append(key)
        return self.confirm


def _item(ticker="AAPL", *, ok=True):
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, horizon_key="4w", trend="bullish",
                               state_key=f"{ticker}:4w", state_value="bullish"),
        plan=SimpleNamespace(stop_distance_pct=3.0), all_requirements_met=ok,
        rs_combined=60.0, htf_info=None, plan_v2=None, plan_v2_rejected=None)


def _stats(*items, **over):
    base = {"items": list(items), "newly_closed": [], "near_close_warnings": [],
            "checked": 1, "no_entry_point": 0, "scenarios_found": len(items),
            "fully_qualifying": len(items), "mtf_misaligned": 0, "failed_counts": {},
            "conf_level_counts": {}, "funnel_events": (), "analysed_at": 1000.0}
    return {**base, **over}


def _ctx(funnel, *, confirm=False):
    return scan_run._MergeCtx(
        require_confirmation=confirm, fresh_data={"AAPL": "df"}, spy_df=None, breadth=55.0,
        regimes="regimes", regime="regime", shock_state="SHOCK", regime_day="DAY",
        sector_of_ticker={}, etf_symbol_of_sector={}, sector_etf_frames={}, funnel=funnel)


@pytest.fixture
def merge_env(monkeypatch):
    seen = {"attach": [], "blocks": [], "skipped": [], "reject": None}
    monkeypatch.setattr(config, "RS_GATE", False)
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(analyze, "_apply_sector_rs", lambda item, *a: None)

    def attach(item, scenario, df, regimes, regime, shock_state=None, regime_day=None):
        seen["attach"].append((item.result.ticker, df, regimes, regime, shock_state, regime_day))
        item.plan_v2_rejected = seen["reject"]

    monkeypatch.setattr(scan_run, "_attach_item_plan", attach)
    monkeypatch.setattr(scan_run.rejection_recorder, "record_item_block",
                        lambda item, fd, stage, reason, source: seen["blocks"].append((stage, reason)))
    monkeypatch.setattr(scan_run, "_skip_rejected_plan",
                        lambda item, rc: seen["skipped"].append((item.result.ticker, rc)))
    return seen


def test_a_none_slot_contributes_nothing(merge_env):
    tally = scan_run._MergeTally()
    assert scan_run._merge_ticker(None, _ctx(_Funnel()), tally) == []
    assert tally == scan_run._MergeTally()


def test_a_fresh_tally_has_every_funnel_key_at_zero():
    assert scan_run._MergeTally().failed_counts == dict.fromkeys(FAILED_KEYS, 0)
    assert scan_run._MergeTally().failed_counts is not scan_run._MergeTally().failed_counts


def test_the_counters_fold_like_the_old_loop(merge_env):
    tally, funnel = scan_run._MergeTally(), _Funnel()
    ctx = _ctx(funnel)
    scan_run._merge_ticker(_stats(failed_counts={"min_reward": 2, "headroom": 1},
                                  conf_level_counts={3: 2}, newly_closed=["c1"],
                                  funnel_events=("e1",), data_quality_failed=True), ctx, tally)
    scan_run._merge_ticker(_stats(checked=3, mtf_misaligned=2, no_entry_point=1,
                                  failed_counts={"min_reward": 1}, conf_level_counts={3: 1, 4: 1},
                                  near_close_warnings=["w1"]), ctx, tally)
    assert (tally.checked, tally.no_entry_point, tally.mtf_misaligned) == (4, 1, 2)
    assert tally.data_quality_failed == 1
    assert tally.failed_counts["min_reward"] == 3 and tally.failed_counts["headroom"] == 1
    assert tally.conf_level_counts == {3: 3, 4: 1}
    assert (tally.newly_closed, tally.near_close_warnings) == (["c1"], ["w1"])
    assert funnel.merged == ["e1"]


def test_the_confirmation_gate_drops_unmet_and_debouncing_items(merge_env, monkeypatch):
    waiting = _State(confirm=False)
    monkeypatch.setattr(scan_run, "state", waiting)
    tally = scan_run._MergeTally()
    unmet, met = _item("AAPL", ok=False), _item("MSFT")
    assert scan_run._merge_ticker(_stats(unmet, met), _ctx(_Funnel(), confirm=True), tally) == []
    assert waiting.confirmed == ["MSFT:4w"]            # an unmet item never reaches the debounce
    assert tally.filtered_by_confirmation == 1

    monkeypatch.setattr(scan_run, "state", _State(confirm=True))
    kept = scan_run._merge_ticker(_stats(met), _ctx(_Funnel(), confirm=True), tally)
    assert kept == [met] and met.previous_confirmed == "prev-MSFT:4w"


def test_the_rs_gate_drops_a_blocked_item(merge_env, monkeypatch):
    monkeypatch.setattr(config, "RS_GATE", True)
    monkeypatch.setattr(scan_run, "rs_verdict",
                        lambda t, trend, rs, rs_available: {"status": "block", "reason": "laggard"})
    tally, funnel = scan_run._MergeTally(), _Funnel()
    assert scan_run._merge_ticker(_stats(_item()), _ctx(funnel), tally) == []
    assert tally.rs_blocked == 1
    assert funnel.records == [("AAPL", "rs", "rs_blocked")]
    assert merge_env["blocks"] == [("rs", "rs_blocked")] and merge_env["attach"] == []


def test_a_rejected_plan_is_counted_revoked_and_dropped(merge_env):
    merge_env["reject"] = "risk_cap"
    tally, funnel = scan_run._MergeTally(), _Funnel()
    assert scan_run._merge_ticker(_stats(_item()), _ctx(funnel), tally) == []
    assert tally.filtered_by_rr == 1
    assert merge_env["skipped"] == [("AAPL", False)]
    assert merge_env["blocks"] == [("plan_rejected", "risk_cap")]
    assert funnel.records == [("AAPL", "rs", None), ("AAPL", "plan", "risk_cap")]


def test_a_kept_item_carries_the_pass_labels_and_its_analysed_at(merge_env):
    item, funnel = _item(), _Funnel()
    kept = scan_run._merge_ticker(_stats(item), _ctx(funnel), scan_run._MergeTally())
    assert kept == [item]
    assert merge_env["attach"] == [("AAPL", "df", "regimes", "regime", "SHOCK", "DAY")]
    assert item.breadth == 55.0 and item.analysed_at == 1000.0
    assert funnel.records == [("AAPL", "rs", None), ("AAPL", "plan", None)]


def test_an_unmet_item_on_a_manual_check_is_kept_without_a_plan(merge_env):
    item = _item(ok=False)
    assert scan_run._merge_ticker(_stats(item), _ctx(_Funnel()), scan_run._MergeTally()) == [item]
    assert merge_env["attach"] == []


def test_a_result_without_a_stamp_leaves_analysed_at_none(merge_env):
    item = _item()
    stats = _stats(item)
    del stats["analysed_at"]
    scan_run._merge_ticker(stats, _ctx(_Funnel()), scan_run._MergeTally())
    assert item.analysed_at is None


def test_scan_ticker_stamps_the_wall_clock_on_a_new_dict(monkeypatch):
    raw = {"items": []}
    monkeypatch.setattr(scan_run, "_shadow_sampled", lambda *a: False)
    monkeypatch.setattr(analyze, "_scan_one", lambda ticker, df, **kw: raw)
    before = time.time()
    out = scan_run._scan_ticker("AAPL", None, {}, SimpleNamespace(cache=None, scan_now=None))
    assert before <= out["analysed_at"] <= time.time()
    assert "analysed_at" not in raw and out["items"] is raw["items"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_merge.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.scan_run' has no attribute '_MergeTally'` (and `KeyError: 'analysed_at'` in the last test).

- [ ] **Step 3: Implement the extraction in `swingbot/core/scanning/scan_run.py`**

1. Import: `from dataclasses import dataclass, field`.
2. `_scan_ticker`: bind either branch's result to `stats` and end with `return dict(stats, analysed_at=time.time())`. Add one docstring sentence: the result carries the wall-clock time its frame was analysed (v263: where `signal_to_post_s` starts).
3. Right above `_sync_run_scan`, add the two dataclasses with the exact fields from Interfaces. `_MergeTally.failed_counts` is `field(default_factory=lambda: {...})` holding today's literal from l.832-835, moved **verbatim**. It must keep the substring `"opex_close_window": 0` exactly once, because `tests/scanning/test_opex_gates.py:105` counts two across `analyze.py` and `scan_run.py`. `add_ticker(per_ticker)` holds today's l.898-909: the two list extends, the five int sums, `data_quality_failed += 1` when `per_ticker.get("data_quality_failed")`, and the two dict folds.
4. Add the functions below. Their bodies are today's code, moved verbatim with their comments; each bare local becomes `ctx.<name>` or `tally.<name>`.

```python
def _merge_ticker(per_ticker: dict | None, ctx: _MergeCtx, tally: _MergeTally) -> list:
    """One ticker's slot of the merge loop (v263: shared by the end-of-scan
    loop and the early-post consumer). Folds its counters into `tally` and
    returns the items that reach scan_items, each stamped with the result's
    `analysed_at`. A None slot (map_tickers already logged the exception)
    contributes nothing."""
    if per_ticker is None:
        return []
    ctx.funnel.merge(per_ticker.get("funnel_events", ()))
    tally.add_ticker(per_ticker)
    kept = [item for item in per_ticker["items"] if _merge_item(item, ctx, tally)]
    for item in kept:
        item.analysed_at = per_ticker.get("analysed_at")
    return kept
```

   - `_merge_item(item, ctx, tally) -> bool` is today's l.911-966 for one item. It returns False where the loop said `continue` and True where it reached `scan_items.append(item)`. Shape: `if ctx.require_confirmation and not _confirmed(item, tally): return False`; then `analyze._apply_sector_rs(...)` with the `ctx.` frames and `item.breadth = ctx.breadth`; `if _rs_blocked(item, ctx, tally): return False`; `ctx.funnel.record_item(item, "rs")`; `if item.all_requirements_met: return _attach_merged_plan(item, ctx, tally)`; `return True`.
   - `_confirmed(item, tally) -> bool` is l.912-933: the unmet check, `previous_confirmed`, `state.confirm_or_update`, the debug line and `tally.filtered_by_confirmation += 1`. It reads the module global `state` at call time, because tests monkeypatch `scan_run.state`.
   - `_rs_blocked(item, ctx, tally) -> bool` holds the long RS comment and the `if config.RS_GATE:` block. It returns True after recording a block.
   - `_attach_merged_plan(item, ctx, tally) -> bool` holds the deferred-attach comment and `_attach_item_plan(item, item.plan, ctx.fresh_data.get(item.result.ticker), ctx.regimes, ctx.regime, shock_state=ctx.shock_state, regime_day=ctx.regime_day)`, with the keyword names unchanged. The rejection branch returns False. Otherwise it calls `ctx.funnel.record_item(item, "plan")` and returns True.
5. In `_sync_run_scan`, delete the counter initialisation: all of l.825-837 except `scan_items = []` and `funnel = ...`, including `all_newly_closed` and `all_near_close_warnings`. Replace the loop (l.889-967) with:

```python
    tally = _MergeTally()
    mctx = _MergeCtx(require_confirmation=require_confirmation, fresh_data=fresh_data,
                     spy_df=spy_df, breadth=breadth, regimes=regimes, regime=regime,
                     shock_state=shock_state, regime_day=regime_day,
                     sector_of_ticker=sector_of_ticker, etf_symbol_of_sector=etf_symbol_of_sector,
                     sector_etf_frames=sector_etf_frames, funnel=funnel)
    for per_ticker in per_ticker_results:
        scan_items.extend(_merge_ticker(per_ticker, mctx, tally))
    failed_counts = tally.failed_counts   # the funnel dict below reads it by this name
```

   Then rename every later read. `checked_count` → `tally.checked`, `scenarios_found_count` → `tally.scenarios_found`, `fully_qualifying_count` → `tally.fully_qualifying`, and `data_quality_failed_count` → `tally.data_quality_failed` (kill block and telemetry `data_skips`). `no_entry_point`, `mtf_misaligned`, `rs_blocked`, `filtered_by_confirmation`, `filtered_by_rr` and `conf_level_counts` become `tally.<same>`. The return is `alerts, tally.newly_closed, tally.near_close_warnings`. Keep the long ANALYZE-phase comment above `map_tickers`, changing its point 2 to say that the counters are summed into `_MergeTally` after the join.

- [ ] **Step 4: Re-point the three source pins the move breaks**

In `tests/scanning/test_shock_step_gate.py::test_the_label_is_bound_once_before_any_plan_is_built`, the third assertion becomes `assert src.index("shock_state = _shock_state_for_pass(") < src.index("mctx = _MergeCtx(")`. Also add `assert "shock_state=ctx.shock_state" in inspect.getsource(scan_run._attach_merged_plan)`.

`tests/scanning/test_shock_state_stamp.py::test_the_scan_threads_its_label_into_every_builder` and `tests/regime/test_regime_wiring.py::test_the_scan_runs_the_pass_once_and_threads_its_day_into_every_builder` both need two changes. In `wanted`, replace `"_attach_item_plan"` with `"_MergeCtx"`, whose `shock_state=shock_state` / `regime_day=regime_day` keyword they then check. Then add the second hop:

```python
    hop = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
               and n.name == "_attach_merged_plan")
    (call,) = [c for c in ast.walk(hop) if isinstance(c, ast.Call)
               and getattr(c.func, "id", None) == "_attach_item_plan"]
    assert {k.arg: ast.unparse(k.value) for k in call.keywords}["shock_state"] == "ctx.shock_state"
```

In `test_regime_wiring.py`, take the function from its own helper, `fns["_attach_merged_plan"]` (from `_functions(scan_run)`), and check the key `"regime_day"` against `"ctx.regime_day"`.

- [ ] **Step 5: Run the new tests and every test that drives or pins the merge loop**

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_merge.py tests/scanning/test_shock_step_gate.py tests/scanning/test_shock_state_stamp.py tests/regime/test_regime_wiring.py tests/scanning/test_opex_gates.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_mtf_gate.py tests/scanning/test_engine_quality_inputs.py tests/scanning/test_provider_health.py`
Expected: PASS, 0 failed, 0 xfailed. `test_engine_v2_plans.py` and `test_scan_rebuild_wiring.py` drive `_sync_run_scan` end to end with a real `TradeLog`, so run `/replicate-prod-db` first if this session has not.

- [ ] **Step 6: Complexity**

Run: `python -m radon cc -s -n C swingbot/core/scanning/scan_run.py`
Expected: none of `_merge_ticker`, `_merge_item`, `_confirmed`, `_rs_blocked`, `_attach_merged_plan`, `_MergeTally.add_ticker` or `_scan_ticker` at 15 or more. `_sync_run_scan` is below 94.
Run: `python scripts/dev/complexity_gate.py --update` then `python scripts/dev/complexity_gate.py`
Expected: the update lowers only `swingbot.core.scanning.scan_run:_sync_run_scan`, and the gate then passes. `git diff scripts/dev/complexity_baseline.json` shows that one number going down and nothing else.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py scripts/dev/complexity_baseline.json tests/scanning/test_scan_merge.py tests/scanning/test_shock_step_gate.py tests/scanning/test_shock_state_stamp.py tests/regime/test_regime_wiring.py
git commit -m "refactor(v263): extract _merge_ticker from the scan merge loop; stamp analysed_at"
```

### Task V263-6: Extract `_build_alert` from the alert loop; re-point the source pins

**Model:** opus — a behaviour-preserving split of the ~330-line alert body (v116 persist order, reversal settlement, flag-not-hide labels) across helpers, with five source pins to move; a slip changes what posts.

**Needs:** V263-5 (same file, same function). Cross-plan as V263-5.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — the alert loop of `_sync_run_scan` (l.1040-1376 today, and the `skipped_already_open` / `reversed_count` reads after it); new `ALERT_OUTCOMES`, `_AlertPass`, `_build_alert` and the helpers below, placed right above `_sync_run_scan`
- Modify: `tests/scanning/test_reversal_placeholder.py:126-129`, `tests/scanning/test_lane_overlap.py:57-60`, `tests/charts/test_trade_chart_stored_fit.py:108-122`
- Modify: `tests/edge/test_risk_of_loss.py:89-99` and `tests/tracking/test_log_trade_confidence_points.py:121-125` (re-point; outside the ledger row, see the part header)
- Modify: `scripts/dev/complexity_baseline.json` (`--update` only)
- Create: `tests/scanning/test_build_alert.py`

**Interfaces:**
- Consumes: V263-5's shape of `_sync_run_scan` (`tally`, `mctx`). Today's `_settle_reversal`, `_persist_plan_v2`, `_trade_quote`, `_logged_plan_fields`, `_confidence_point_kwargs`, `_log_heat_block`, `_earnings_in_window`.
- Produces (index Contracts, V263-6):
  - `ALERT_OUTCOMES = ("alerted", "skipped", "held", "suppressed")`.
  - `@dataclass class _AlertPass` with fields `trade_log`, `fresh_data: dict`, `spy_df`, `regimes`, `regime`, `require_confirmation: bool`, `shock_state`, `regime_day`, `account_cfg: dict`, `progress`, `funnel`, `alerts: list`, `skipped_already_open: int = 0`, `reversed_count: int = 0`.
  - `_build_alert(item, ap: _AlertPass, requote) -> str`, returning `"alerted"` or `"skipped"` in this task.
  - These helpers are internal to this part, and V263-7 changes two of them: `_already_open(item, ap) -> bool`, `_try_reversal(item, ap, existing_trade: dict) -> bool`, `_alert_frame(ticker: str, fresh_data: dict)`, `_alert_explanation(item) -> tuple[dict, str]` (returns `(h, explanation)`), `_live_plan(item)`, `_record_paper_trade(item, ap, requote, df, h, explanation, nums, already_open) -> tuple[str | None, dict | None]` (returns `(trade_id, trendline_fit)`), `_fit_stored_trendline(item, df, h) -> dict | None`, `_log_paper_trade(item, ap, requote, plan_v2, explanation, nums, trendline_fit) -> str`, `_open_count_warning(ap) -> str | None`, `_render_alert_chart(item, ap, df, h, nums, trade_id, trendline_fit) -> tuple[str | None, str | None]`, `_apply_alert_labels(item, ap) -> None` and `_intraday_annotation(item) -> None`.
  - `tests/scanning/test_build_alert.py` exports `alert_env` (fixture), `make_item`, `make_pass`, `TradeLogFake` and `ACCOUNT`. V263-6b appends to this file; V263-7 imports them.

- [ ] **Step 1: Write the characterisation tests** — create `tests/scanning/test_build_alert.py`. They pin today's per-item behaviour, so they are written to pass against the loop **and** against `_build_alert`. In Step 2 they fail only on the missing name.

```python
"""V263-6: the alert loop's per-item body, lifted out of `_sync_run_scan`
unchanged. `trace` records today's side-effect order; V263-7 reuses this env."""
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.scanning import scan_run

ACCOUNT = {"balance": 10_000.0, "risk_pct": 1.0, "max_open_positions": 5}
TODAY = ["persist", "log_trade", "chart", "heat", "cluster", "kill", "embed", "secondary"]


class TradeLogFake:
    def __init__(self, trace, open_trades=(), existing=None):
        self.trace, self.existing, self.logged = trace, existing, []
        self.open = [dict(t) for t in open_trades]

    def open_trade_for_ticker(self, ticker):
        return self.existing

    def get_trades(self, status=None, limit=None):
        return list(self.open)

    def log_trade(self, **kw):
        self.trace.append("log_trade")
        self.logged.append(kw)
        self.open.append({"ticker": kw["ticker"], "risk_pct": ACCOUNT["risk_pct"]})
        return f"t{len(self.logged)}"

    def get_stats(self, level=None):
        return {"open": len(self.open)}


class Funnel:
    def __init__(self):
        self.records = []

    def record_item(self, item, stage, reason=None):
        self.records.append((stage, reason))

    def record_decision(self, item):
        self.records.append(("decision", item.paper_logged))


def make_item(ticker="AAPL", *, score=72, ok=True, trend="bullish", analysed_at=None):
    plan = SimpleNamespace(entry=100.0, stop_loss=95.0, take_profit=110.0, target_distance_pct=10.0,
                           target2_price=None, target2_distance_pct=None, stop_sources=["swing"],
                           target_sources=["r1"], target2_sources=[], market_price=100.0,
                           stop_distance_pct=5.0)
    plan_v2 = SimpleNamespace(plan_id=f"p-{ticker}", ticker=ticker, badge=None, quality_score=None,
                              source="confluence", cohort_label=None, cohort_stats=None,
                              risk_features=None, entry_context=None)
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, strategy="RSI", horizon_key="4w",
                               horizon_label="4 weeks", trend=trend,
                               state_key=f"{ticker}:4w", state_value=trend),
        plan=plan, conf=SimpleNamespace(level=3, score=score, label="Lv3", breakdown={}),
        requirements=[], all_requirements_met=ok, plan_v2=plan_v2, level_map=None,
        target_confluence=None, stop_confluence=None, combined_from=[], htf_info=None,
        previous_confirmed=None, plan_v2_rejected=None, analysed_at=analysed_at)


def make_pass(tlog, **over):
    kw = dict(trade_log=tlog, fresh_data={"AAPL": "DF", "MSFT": "DF"}, spy_df=None,
              regimes=None, regime=None, require_confirmation=True, shock_state=None,
              regime_day=None, account_cfg=dict(ACCOUNT), progress=None, funnel=Funnel(),
              alerts=[])
    kw.update(over)
    return scan_run._AlertPass(**kw)


@pytest.fixture
def alert_env(monkeypatch):
    trace = []
    env = SimpleNamespace(trace=trace, stored=[], kill={"on": False},
                          cluster={"cluster": [], "correlated_heat": 0.0, "max_corr": 0.0})
    env.tlog = lambda open_trades=(), existing=None: TradeLogFake(trace, open_trades, existing)
    for name, value in {"PLAN_ENGINE_V2": "on", "DECISION_CHART_ENABLED": False,
                        "PORTFOLIO_HEAT_CAP_PCT": 6.0, "CORRELATED_HEAT_CAP_PCT": 3.0}.items():
        monkeypatch.setattr(config, name, value)

    class Store:
        def add(self, plan):
            trace.append("persist")
            env.stored.append(plan.plan_id)

    real_heat, real_cluster = scan_run.heat_mod.heat_check, scan_run.corr_mod.cluster_check

    def heat(open_trades, balance, candidate_risk_pct, cap_pct=None):
        trace.append("heat")
        return real_heat(open_trades, balance, candidate_risk_pct=candidate_risk_pct, cap_pct=cap_pct)

    def cluster(exposure, risk, cap_pct=None):
        trace.append("cluster")
        return real_cluster(exposure, risk, cap_pct)

    patches = {
        (scan_run, "PlanStore"): Store,
        (scan_run, "log_plan_armed"): lambda plan: None,
        (scan_run, "_earnings_in_window"): lambda ticker, days: None,
        (scan_run, "get_market_events"): lambda days: [],
        (scan_run, "build_explanation"): lambda *a, **k: "why",
        (scan_run, "plan_numbers_for_display"): lambda plan, legacy: dict(legacy),
        (scan_run, "_logged_plan_fields"): lambda *a: (["r1"], 2.0),
        (scan_run, "fit_trendline"): lambda *a, **k: {"slope": 0.1},
        (scan_run, "generate_trade_chart"): lambda *a, **k: trace.append("chart") or "chart.png",
        (scan_run.heat_mod, "heat_check"): heat,
        (scan_run.corr_mod, "cluster_exposure"): lambda *a, **k: dict(env.cluster),
        (scan_run.corr_mod, "cluster_check"): cluster,
        (scan_run.throttle, "kill_state"): lambda: trace.append("kill") or dict(env.kill),
        (scan_run.rs_factors, "intraday_confirms"): lambda ticker, trend: None,
        (scan_run, "build_embed"): lambda item, *a, **k: trace.append("embed") or "embed",
        (scan_run.lane_overlap, "append_overlap_field"): lambda embed, ticker: None,
        (scan_run, "build_simple_alert"): lambda item: "simple",
        (scan_run, "notify_secondary"): lambda *a: trace.append("secondary"),
    }
    for (target, name), value in patches.items():
        monkeypatch.setattr(target, name, value)
    return env


def test_an_alert_runs_todays_order(alert_env):
    tlog, item = alert_env.tlog(), make_item()
    ap = make_pass(tlog)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == TODAY
    assert ap.alerts == [("embed", "chart.png", item.plan_v2, "simple")]
    assert alert_env.stored == ["p-AAPL"]
    (kw,) = tlog.logged
    assert kw["plan_id"] == "p-AAPL" and kw["trendline_fit"] == {"slope": 0.1}
    assert kw["confidence_points"] is None and kw["quote"] is None
    assert ("send", None) in ap.funnel.records and item.paper_logged is True


def test_an_open_ticker_is_skipped_on_a_scheduled_scan(alert_env):
    tlog = alert_env.tlog(existing={"id": 1, "ticker": "AAPL", "direction": "bullish"})
    ap = make_pass(tlog)
    assert scan_run._build_alert(make_item(), ap, None) == "skipped"
    assert alert_env.trace == [] and ap.skipped_already_open == 1
    assert ap.funnel.records == [("trade_decision", "existing_trade")]


def test_the_cap_edge_counts_the_candidate_twice_today(alert_env):
    """Five open 1% trades under a 6% cap: the label is read after log_trade,
    so the candidate is in `open_trades` and in `candidate_risk_pct`."""
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(5)]))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.heat_blocked["open_heat"] == 6.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.scan_run' has no attribute '_AlertPass'`.

- [ ] **Step 3: Implement the extraction in `swingbot/core/scanning/scan_run.py`**

Move today's alert-loop body **verbatim, comments included**. Bare `trade_log`, `fresh_data`, `spy_df`, `account_cfg`, `funnel`, `progress`, `alerts` and `require_confirmation` become `ap.<name>`, and `result, plan, conf = item.result, item.plan, item.conf` opens each helper that reads them. There is one exception, kept on purpose: `_apply_alert_labels` opens with `account_cfg = ap.account_cfg` and keeps its two calls textually identical. `tests/scanning/test_gap_sizing_cap_invariants.py:140` requires every `heat_check` and `cluster_check` in `scan_run.py` to pass `account_cfg.get('risk_pct', 1.0)`, with exactly two call sites.

| Helper | Today's lines | Notes |
|---|---|---|
| `_already_open` | 1057-1059 | `existing_trade = ap.trade_log.open_trade_for_ticker(...)`; then `if already_open and ap.require_confirmation and result.trend != existing_trade["direction"]: already_open = not _try_reversal(item, ap, existing_trade)` |
| `_try_reversal` | 1067-1095 | `evaluate_reversal(...)` with its kwargs unchanged, `_settle_reversal(ap.trade_log, existing_trade, live_price)`, `ap.reversed_count += 1`; True only when `closed is not None` |
| `_alert_frame` | 1131-1140 | returns `df` |
| `_alert_explanation` | 1142-1183 | the entry `log.info`, `h = HORIZONS[...]`, earnings, macro log, `build_explanation(...)` |
| `_live_plan` | 1203-1205 | `item.plan_v2 if config.PLAN_ENGINE_V2 == "on" and item.plan_v2 is not None else None` |
| `_fit_stored_trendline` | 1209-1232 | the comment and the `try: fit_trendline(...)` |
| `_record_paper_trade` | 1185-1196, 1197-1246, 1271-1274 | `paper_trade_decision`, `ap.funnel.record_decision`; when not logged, log the "not logging a duplicate" line and return `(None, None)`; else `_live_plan`, fit, `_persist_plan_v2(plan_v2, ap.alerts, requote)` with the v116 comment, `_log_paper_trade`, the "Logged new paper trade" line |
| `_log_paper_trade` | 1206-1207, 1248-1270 | `_logged_plan_fields(...)` then the `ap.trade_log.log_trade(...)` call, kwargs unchanged, including `**_confidence_point_kwargs(conf)` and `quote=_trade_quote(requote, result.ticker)` |
| `_open_count_warning` | 1278-1282 | `get_stats()["open"]` and the warning text |
| `_render_alert_chart` | 1284-1328 | from `chart_filename = ...` to the `except`; `analyze.build_decision_context(item, ap.fresh_data, ap.spy_df)` |
| `_apply_alert_labels` | 1330-1362 | `open_trades` re-read inside, then heat, cluster and kill |
| `_intraday_annotation` | 1364-1376 | |

`_build_alert` itself is the spine, in today's order:

```python
def _build_alert(item, ap: _AlertPass, requote) -> str:
    """One alert-loop item (v263: shared by the end-of-scan pass and the
    early-post consumer). Returns an ALERT_OUTCOMES value."""
    result, plan, conf = item.result, item.plan, item.conf
    already_open = _already_open(item, ap)
    if already_open and ap.require_confirmation:
        ...  # today's l.1096-1109 comment, ap.skipped_already_open += 1, the funnel record, the debug line
        return "skipped"
    if not item.all_requirements_met:
        ...  # today's l.1111-1129 comment and debug line
        return "skipped"
    df = _alert_frame(result.ticker, ap.fresh_data)
    h, explanation = _alert_explanation(item)
    nums = plan_numbers_for_display(...)                 # today's l.1185-1195 call and its comment
    trade_id, trendline_fit = _record_paper_trade(item, ap, requote, df, h, explanation, nums,
                                                  already_open)
    perf_stats = ap.trade_log.get_stats(conf.level)
    warning = _open_count_warning(ap)
    chart_path, chart_filename = _render_alert_chart(item, ap, df, h, nums, trade_id, trendline_fit)
    _apply_alert_labels(item, ap)
    _intraday_annotation(item)
    embed = build_embed(item, explanation, perf_stats, warning, chart_filename,
                        htf_info=item.htf_info, layout=config.ALERT_EMBED_LAYOUT)
    lane_overlap.append_overlap_field(embed, result.ticker)   # v144: display only
    ap.alerts.append((embed, chart_path, item.plan_v2, build_simple_alert(item)))
    ap.funnel.record_item(item, "send")
    notify_secondary(item, plan, conf)
    if ap.progress is not None:
        ap.progress.alerts_done += 1
    return "alerted"
```

In `_sync_run_scan`, delete `alerts = []`, `skipped_already_open = 0` and `reversed_count = 0`. Build `ap = _AlertPass(trade_log=trade_log, fresh_data=fresh_data, spy_df=spy_df, regimes=regimes, regime=regime, require_confirmation=require_confirmation, shock_state=shock_state, regime_day=regime_day, account_cfg=account_cfg, progress=progress, funnel=funnel, alerts=[])` right before the "Scan pass:" log line. `trade_log=trade_log` reads the module global at call time, which tests monkeypatch. The loop keeps its stop-request branch, using `len(ap.alerts)`, and its body becomes `_build_alert(item, ap, requote)`. After the loop, `alerts = ap.alerts`, and the "Scan pass complete" line and the `progress.funnel` updates read `ap.skipped_already_open` and `ap.reversed_count`. Everything from `_maybe_run_strategy_pass(... alerts=alerts ...)` on is unchanged.

- [ ] **Step 4: Re-point the five source pins**

- `tests/scanning/test_reversal_placeholder.py::test_the_scan_loop_settles_reversals_through_the_helper`: assert `"_settle_reversal(ap.trade_log, existing_trade, live_price)" in inspect.getsource(scan_run._try_reversal)`, and that `"close_trade_reversed("` appears in neither `_try_reversal` nor `_build_alert`.
- `tests/scanning/test_lane_overlap.py::test_both_regular_alert_builders_call_it`: `inspect.getsource(scan_run._build_alert)` replaces `_sync_run_scan`.
- `tests/charts/test_trade_chart_stored_fit.py::test_the_scan_hands_its_stored_fit_to_the_png`: `source = inspect.getsource(scan_run._render_alert_chart)`, and the closing-paren split becomes `after.split("\n            )", 1)[0]` (12 spaces, the call's new indentation). Update the docstring's "same function" wording to "the alert body".
- `tests/edge/test_risk_of_loss.py::test_the_scan_heat_gate_logs_every_block`: `n.name == "_apply_alert_labels"`. The docstring now says the gate lives in `_apply_alert_labels`.
- `tests/tracking/test_log_trade_confidence_points.py::test_the_scan_loop_passes_the_points_to_log_trade`: `inspect.getsource(scan_run._log_paper_trade)`.

- [ ] **Step 5: Run the new tests, the re-pointed pins and the end-to-end scan drivers**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py tests/scanning/test_reversal_placeholder.py tests/scanning/test_lane_overlap.py tests/charts/test_trade_chart_stored_fit.py tests/edge/test_risk_of_loss.py tests/tracking/test_log_trade_confidence_points.py tests/scanning/test_gap_sizing_cap_invariants.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_headroom_live.py tests/scanning/test_embeds_v3.py tests/scanning/test_quote_trade.py tests/scanning/test_scan_merge.py`
Expected: PASS, 0 failed, 0 xfailed. Run `/replicate-prod-db` first if this session has not: the drivers log through a real `TradeLog`.

- [ ] **Step 6: Complexity**

Run: `python -m radon cc -s -n C swingbot/core/scanning/scan_run.py`
Expected: `_build_alert` and every helper in the table are below 15. `_log_paper_trade` carries the ten `... if plan_v2 is not None else None` ternaries, so it may score about 11, which is fine. `_sync_run_scan` is lower than after V263-5.
Run: `python scripts/dev/complexity_gate.py --update` then `python scripts/dev/complexity_gate.py`
Expected: only the `_sync_run_scan` number goes down, and the gate passes.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py scripts/dev/complexity_baseline.json tests/scanning/test_build_alert.py tests/scanning/test_reversal_placeholder.py tests/scanning/test_lane_overlap.py tests/charts/test_trade_chart_stored_fit.py tests/edge/test_risk_of_loss.py tests/tracking/test_log_trade_confidence_points.py
git commit -m "refactor(v263): extract _build_alert from the scan alert loop; re-point source pins"
```

### Task V263-6b: Pin `_build_alert`'s manual-check, unmet, reversal and progress branches

**Model:** sonnet — tests only, against a fixture that already exists; no production code changes.

**Needs:** V263-6.

**Files:**
- Modify: `tests/scanning/test_build_alert.py` (append; add `fetch` to its `from swingbot.core.scanning import ...` line)

**Interfaces:**
- Consumes: V263-6's `alert_env`, `make_item`, `make_pass`, `_build_alert`, `_AlertPass.reversed_count`; today's `scan_run.evaluate_reversal`, `scan_run.reversals_for_ticker`, `scan_run._settle_reversal`, `fetch.get_current_price`.
- Produces: nothing new. These four tests cover the branches that V263-6's three tests leave to the end-to-end scan drivers, so V263-7's reorder cannot silently change them.

- [ ] **Step 1: Append the tests to `tests/scanning/test_build_alert.py`**

```python
def test_a_manual_check_shows_an_open_ticker_without_logging_it(alert_env):
    tlog = alert_env.tlog(existing={"id": 1, "ticker": "AAPL", "direction": "bullish"})
    ap = make_pass(tlog, require_confirmation=False)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert "persist" not in alert_env.trace and "log_trade" not in alert_env.trace
    assert len(ap.alerts) == 1 and ap.skipped_already_open == 0


def test_an_unmet_item_is_never_posted(alert_env):
    ap = make_pass(alert_env.tlog(), require_confirmation=False)
    assert scan_run._build_alert(make_item(ok=False), ap, None) == "skipped"
    assert alert_env.trace == [] and ap.alerts == []


def test_an_approved_reversal_settles_then_opens_the_new_side(alert_env, monkeypatch):
    existing = {"id": 7, "ticker": "AAPL", "direction": "bearish"}
    settled = []
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason="flip"))
    monkeypatch.setattr(scan_run, "reversals_for_ticker", lambda trades, ticker: [])
    monkeypatch.setattr(fetch, "get_current_price", lambda ticker, allow_stale: 101.0)
    monkeypatch.setattr(scan_run, "_settle_reversal",
                        lambda log, trade, price: settled.append((trade["id"], price)) or {"status": "closed"})
    ap = make_pass(alert_env.tlog(existing=existing))
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert settled == [(7, 101.0)] and ap.reversed_count == 1
    assert "log_trade" in alert_env.trace


def test_an_unsettled_reversal_skips_as_already_open(alert_env, monkeypatch):
    existing = {"id": 7, "ticker": "AAPL", "direction": "bearish"}
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason="flip"))
    monkeypatch.setattr(scan_run, "reversals_for_ticker", lambda trades, ticker: [])
    monkeypatch.setattr(fetch, "get_current_price", lambda ticker, allow_stale: None)
    monkeypatch.setattr(scan_run, "_settle_reversal", lambda log, trade, price: None)
    ap = make_pass(alert_env.tlog(existing=existing))
    assert scan_run._build_alert(make_item(), ap, None) == "skipped"
    assert ap.reversed_count == 0 and ap.skipped_already_open == 1


def test_each_built_alert_moves_the_progress(alert_env):
    progress = SimpleNamespace(alerts_done=0)
    scan_run._build_alert(make_item(), make_pass(alert_env.tlog(), progress=progress), None)
    assert progress.alerts_done == 1
```

- [ ] **Step 2: Run them**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert.py`
Expected: PASS, 0 failed, 0 xfailed. The tests pin behaviour V263-6 already moved, so they pass at once. A failure means the move changed a branch: fix `_build_alert`, never the test.

- [ ] **Step 3: Commit**

```bash
git add tests/scanning/test_build_alert.py
git commit -m "test(v263): pin _build_alert's manual-check, unmet, reversal and progress branches"
```

### Task V263-7: Labels before persist on the early order; reserve hold; suppression; outbox sink hook

**Model:** opus — risk-gate ordering on the issuance path (heat cap, reserve, cluster suppression, outbox before `log_trade`), with a partner-pinned byte-identical `off` path.

**Needs:** V263-6, V263-6b, V263-2 (`alert.suppressed` in the catalogue; `scan_events.note_analysed`). Cross-plan: V261-2 (`swingbot/core/infra/events.py::emit`) and V261-11 (`swingbot/core/scanning/scan_events.py`).

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — `_AlertPass`, `_build_alert`, `_record_paper_trade`, `_apply_alert_labels`; new `_early_order`, `_note_analysed`, `_log_reserve_hold`, `_posted_conflict`, `_suppress`, `_hand_over`
- Modify: `tests/edge/test_risk_of_loss.py` (two tests appended)
- Create: `tests/scanning/test_build_alert_checks.py`

**Interfaces:**
- Consumes: V263-6's `_AlertPass`, `_build_alert`, `_apply_alert_labels`, `_record_paper_trade`, `_live_plan`, and its test exports `alert_env`, `make_item`, `make_pass`. From V263-2: `scan_events.note_analysed(plan_id: str, at: float) -> None` and the catalogue row `alert.suppressed` → `{ticker, by_ticker, score, by_score}`. From V261-2: `events.emit(name: str, **fields) -> None`. From V263-10 (a later task, duck-typed here, so this task does not import it): a sink with `stub(plan, analysed_at: float | None) -> str` and `fill(event_id: str, alert: tuple) -> None`.
- Produces (index Contracts, V263-6 / V263-7):
  - `_AlertPass` gains `reserve_cap_pct: float | None = None`, `posted: dict = field(default_factory=dict)` (ticker → `conf.score` of plans posted early this scan), `suppressed: list = field(default_factory=list)` (one `{ticker, by_ticker, score, by_score}` dict per suppression), and `sink: "early_post.EarlySink | None" = None` (a string annotation; no import).
  - **`reserve_cap_pct` is the reduced cap itself**, in % of balance: V263-11 sets it to `PORTFOLIO_HEAT_CAP_PCT × (1 − HEAT_EARLY_RESERVE_PCT / 100)`. `None` means the full cap and no hold.
  - `_build_alert` returns all four `ALERT_OUTCOMES`. **The early order runs iff `ap.sink is not None` and the item has a live v2 plan** (`_early_order(item, ap) -> bool`). Otherwise today's order runs unchanged, including the reserve, which is then ignored.
  - Early order: `_apply_alert_labels(item, ap, early=True)` (heat against `ap.reserve_cap_pct` → `"held"`; cluster → `"suppressed"` or a flag; kill label), then persist, `ap.sink.stub(plan_v2, item.analysed_at)`, `log_trade`, chart, embed, `ap.sink.fill(event_id, alert)` and `ap.posted[ticker] = conf.score`. The alert tuple never joins `ap.alerts`.
  - Both orders call `scan_events.note_analysed(plan_v2.plan_id, item.analysed_at)` right after a successful persist when both are set.
  - `_log_reserve_hold(ticker: str, enforced_pct: float, add_pct: float, reserve_cap_pct: float, score) -> None` logs `heat reserve hold (enforced 4.00% + 1.00% > reserve cap 4.50%) AAPL score=72`. Each early post logs `early post: AAPL (4w, bullish) score=72`.

**Rules** (index Handoff items 2 and 14; Global Constraints):
- **`off` is byte-identical.** With `ap.sink is None` the order, the `heat_check` inputs and the double count at the cap's edge are exactly V263-6's. `ap.posted` stays empty, so nothing is suppressed. The V263-6 test `test_the_cap_edge_counts_the_candidate_twice_today` must still pass unchanged.
- **Held** means: not persisted, not logged, not posted, not revoked (the item stays confirmed for the end pass), no funnel record, and no `heat_blocked` flag.
- **Suppressed** means `cluster_check` fails **and** `cluster_chk["cluster"]` holds a ticker in `ap.posted`. `by_ticker` is the posted member with the highest score, and `by_score` is its score. The item gets `item.plan_v2_rejected = "cluster_suppressed"`, `_skip_rejected_plan(item, ap.require_confirmation)` and `_revoke_cluster_siblings(item, ap.require_confirmation)` (as a rebuild drop does in `_rebuild_item`). It is appended to `ap.suppressed` and emits `events.emit("alert.suppressed", ticker=..., by_ticker=..., score=..., by_score=...)`. A cluster failure with no posted member is flagged `cluster_blocked` as today.
- On the early order with `reserve_cap_pct is None`, a heat failure is flagged `heat_blocked` (size 0) as today, counted once.
- A `StoreWriteHalt` from `sink.stub` propagates: no `log_trade` follows.
- The single `heat_check` call site gains only `cap_pct=ap.reserve_cap_pct if early else None`. Its `candidate_risk_pct=account_cfg.get("risk_pct", 1.0)` text is unchanged (`test_gap_sizing_cap_invariants.py` pin).

- [ ] **Step 1: Write the failing tests** — create `tests/scanning/test_build_alert_checks.py`:

```python
"""V263-7: the early order (labels before persist, reserve hold, suppression,
outbox sink). The `off` order is V263-6's and must not move."""
import logging

import pytest

import swingbot.config as config
from swingbot.core.db import write_failure
from swingbot.core.scanning import scan_run
from tests.scanning.test_build_alert import alert_env, make_item, make_pass  # noqa: F401 (fixture)

EARLY = ["heat", "cluster", "kill", "persist", "stub", "log_trade", "chart", "embed", "fill",
         "secondary"]


class SinkFake:
    def __init__(self, trace, fail=False):
        self.trace, self.fail, self.stubs, self.filled = trace, fail, [], []

    def stub(self, plan, analysed_at):
        self.trace.append("stub")
        if self.fail:
            raise write_failure.StoreWriteHalt("outbox down")
        self.stubs.append((plan.plan_id, analysed_at))
        return f"ev-{plan.plan_id}"

    def fill(self, event_id, alert):
        self.trace.append("fill")
        self.filled.append((event_id, alert))


def _open(n):
    return [{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(n)]


@pytest.fixture
def seen(alert_env, monkeypatch):
    out = {"emitted": [], "noted": [], "revoked": []}
    monkeypatch.setattr(scan_run.events, "emit",
                        lambda name, **f: out["emitted"].append((name, f)))
    monkeypatch.setattr(scan_run.scan_events, "note_analysed",
                        lambda plan_id, at: out["noted"].append((plan_id, at)))
    monkeypatch.setattr(scan_run.state, "revoke_confirmation",
                        lambda key, value, prev: out["revoked"].append(key))
    return out


def test_the_early_order_labels_before_persist_and_counts_the_candidate_once(alert_env, seen):
    item = make_item(analysed_at=1000.0)
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), sink=sink)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == EARLY
    assert getattr(item, "heat_blocked", None) is None          # 5 % open + 1 % candidate = cap
    assert sink.stubs == [("p-AAPL", 1000.0)]
    assert sink.filled == [("ev-p-AAPL", ("embed", "chart.png", item.plan_v2, "simple"))]
    assert ap.alerts == [] and ap.posted == {"AAPL": 72}
    assert seen["noted"] == [("p-AAPL", 1000.0)]


def test_the_off_order_ignores_reserve_and_posted(alert_env, seen):
    alert_env.cluster.update(cluster=["MSFT"], correlated_heat=3.0)
    item = make_item(analysed_at=1000.0)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), reserve_cap_pct=1.0,
                   posted={"MSFT": 80.0})
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == ["persist", "log_trade", "chart", "heat", "cluster", "kill",
                               "embed", "secondary"]
    assert item.heat_blocked["open_heat"] == 6.0                # today's double count
    assert item.cluster_blocked["cluster"] == ["MSFT"]
    assert ap.suppressed == [] and seen["emitted"] == [] and len(ap.alerts) == 1
    assert seen["noted"] == [("p-AAPL", 1000.0)]


def test_a_plan_that_dips_into_the_reserve_is_held(alert_env, seen, caplog):
    item = make_item()
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(4)), sink=sink, reserve_cap_pct=4.5)
    with caplog.at_level(logging.INFO, logger=scan_run.log.name):
        assert scan_run._build_alert(item, ap, None) == "held"
    assert alert_env.trace == ["heat"] and alert_env.stored == []
    assert sink.stubs == [] and ap.alerts == [] and ap.posted == {}
    assert seen["revoked"] == [] and getattr(item, "heat_blocked", None) is None
    assert ap.funnel.records == []
    assert "reserve cap 4.50%) AAPL score=72" in caplog.text


def test_a_plan_inside_the_reserve_posts_early(alert_env, seen):
    ap = make_pass(alert_env.tlog(open_trades=_open(3)), sink=SinkFake(alert_env.trace),
                   reserve_cap_pct=4.5)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert ap.posted == {"AAPL": 72}


def test_without_a_reserve_the_early_order_flags_over_the_cap(alert_env, seen):
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=_open(6)), sink=SinkFake(alert_env.trace))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.heat_blocked["open_heat"] == 6.0


def test_a_sibling_of_a_posted_plan_is_suppressed(alert_env, seen):
    alert_env.cluster.update(cluster=["MSFT", "NVDA", "XOM"], correlated_heat=3.0)
    item, sib = make_item(), make_item(score=60)
    sib.result.state_key = "AAPL:2w"
    item.cluster_siblings = [sib]
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink, posted={"MSFT": 80.0, "NVDA": 90.0})
    assert scan_run._build_alert(item, ap, None) == "suppressed"
    row = {"ticker": "AAPL", "by_ticker": "NVDA", "score": 72, "by_score": 90.0}
    assert ap.suppressed == [row]
    assert seen["emitted"] == [("alert.suppressed", row)]
    assert seen["revoked"] == ["AAPL:4w", "AAPL:2w"]
    assert item.plan_v2_rejected == "cluster_suppressed"
    assert alert_env.trace == ["heat", "cluster"] and alert_env.stored == []
    assert sink.stubs == [] and ap.posted == {"MSFT": 80.0, "NVDA": 90.0}


def test_a_cluster_full_of_old_trades_is_flagged_not_suppressed(alert_env, seen):
    alert_env.cluster.update(cluster=["XOM"], correlated_heat=3.0)
    item = make_item()
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace), posted={"MSFT": 80.0})
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.cluster_blocked["cluster"] == ["XOM"] and ap.suppressed == []


def test_the_kill_label_is_set_before_persist(alert_env, seen):
    alert_env.kill.update(on=True, reason="dd")
    item = make_item()
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.kill_switch_blocked["on"] is True
    assert alert_env.trace.index("kill") < alert_env.trace.index("persist")


def test_without_a_live_plan_the_sink_is_not_used(alert_env, seen, monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "off")
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink)
    assert scan_run._build_alert(make_item(analysed_at=1000.0), ap, None) == "alerted"
    assert alert_env.trace == ["log_trade", "chart", "heat", "cluster", "kill", "embed",
                               "secondary"]
    assert sink.stubs == [] and len(ap.alerts) == 1 and ap.posted == {}
    assert seen["noted"] == []


def test_an_unstamped_item_registers_no_analysed_time(alert_env, seen):
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace))
    scan_run._build_alert(make_item(analysed_at=None), ap, None)
    assert seen["noted"] == []


def test_an_outbox_halt_stops_before_log_trade(alert_env, seen):
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace, fail=True))
    with pytest.raises(write_failure.StoreWriteHalt):
        scan_run._build_alert(make_item(), ap, None)
    assert alert_env.trace[-2:] == ["persist", "stub"] and "log_trade" not in alert_env.trace
```

Append to `tests/edge/test_risk_of_loss.py` (it already imports `ast`, `logging`, `Path` and `scan_run`):

```python
def test_a_reserve_hold_names_the_reserve_cap_and_score(caplog):
    with caplog.at_level(logging.INFO, logger=scan_run.log.name):
        scan_run._log_reserve_hold("AAPL", 4.0, 1.0, 4.5, 72)
    assert "heat reserve hold (enforced 4.00% + 1.00% > reserve cap 4.50%) AAPL score=72" in caplog.text


def test_the_heat_gate_logs_a_hold_or_a_block():
    """Both outcomes of the one heat gate leave a line naming the enforced heat."""
    tree = ast.parse(Path(scan_run.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == "_apply_alert_labels")
    gate = next(n for n in ast.walk(fn)
                if isinstance(n, ast.If) and "heat_chk" in ast.unparse(n.test))
    called = {ast.unparse(c.func) for c in ast.walk(gate) if isinstance(c, ast.Call)}
    assert {"_log_heat_block", "_log_reserve_hold"} <= called
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py tests/edge/test_risk_of_loss.py`
Expected: FAIL — `TypeError: _AlertPass.__init__() got an unexpected keyword argument 'sink'` (and `AttributeError` for `scan_run.events` / `_log_reserve_hold`).

- [ ] **Step 3: Implement in `swingbot/core/scanning/scan_run.py`**

1. Imports: `from swingbot.core.infra import events` (V261-2), and `scan_events` added to the `from . import (...)` list if V261-11 did not already add it. `scan_run` imports the function `earnings_within_window` from `market.events`, not the module name `events`, so the two do not clash.
2. `_AlertPass`: append the four fields from Interfaces, after `reversed_count`.
3. New helpers:

```python
def _early_order(item, ap: _AlertPass) -> bool:
    """v263: labels before persist, outbox before log_trade -- only with a sink
    (scheduled early-post scan) and a plan the outbox row can name."""
    return ap.sink is not None and _live_plan(item) is not None


def _posted_conflict(cluster_chk: dict, ap: _AlertPass) -> tuple[str, float] | None:
    """The highest-scored cluster member posted earlier this scan, if any."""
    posted = [t for t in cluster_chk.get("cluster", ()) if t in ap.posted]
    if not posted:
        return None
    by = max(posted, key=ap.posted.__getitem__)
    return by, ap.posted[by]
```

   - `_note_analysed(item, plan_v2) -> None` calls `scan_events.note_analysed(plan_v2.plan_id, at)` when `plan_v2 is not None` and `at = getattr(item, "analysed_at", None)` is not None.
   - `_log_reserve_hold(...)` follows `_log_heat_block`'s style: one `log.info` with the format `"heat reserve hold (enforced %.2f%% + %.2f%% > reserve cap %.2f%%) %s score=%s"`.
   - `_suppress(item, ap, by_ticker: str, by_score: float) -> str` logs one info line (`"%s (%s, %s): suppressed -- cluster conflict with %s posted this scan (score %s vs %s)"`), then applies the Rules in this order: `plan_v2_rejected`, `_skip_rejected_plan`, `_revoke_cluster_siblings`, the `ap.suppressed` row, `events.emit`. It returns `"suppressed"`.
   - `_hand_over(item, ap, alert: tuple, event_id: str | None) -> None`: with `event_id is None`, `ap.alerts.append(alert)` (V263-6's line, moved here). Otherwise it calls `ap.sink.fill(event_id, alert)`, sets `ap.posted[ticker] = item.conf.score`, and logs `"early post: %s (%s, %s) score=%s"`.
4. `_apply_alert_labels(item, ap, *, early: bool = False) -> str | None`. Keep V263-6's body and comments and add the early branches:
   - The `heat_check` call gains `cap_pct=ap.reserve_cap_pct if early else None`.
   - Inside `if not heat_chk["allowed"]:`, first `if early and ap.reserve_cap_pct is not None:`, which calls `_log_reserve_hold(ticker, heat_chk["open_heat"], account_cfg.get("risk_pct", 1.0), ap.reserve_cap_pct, item.conf.score)` and returns `"held"`. Below it, today's flag and `_log_heat_block` lines stay as they are.
   - Inside `if not cluster_chk["allowed"]:`, first `conflict = _posted_conflict(cluster_chk, ap) if early else None`, and when it is set, `return _suppress(item, ap, *conflict)`. Below it, today's flag.
   - The kill label is unchanged, and the function ends with `return None`. Add a docstring sentence: on the early order this runs before persist and the candidate's risk is counted once, while the `off` order calls it after `log_trade` (index Handoff item 2).
5. `_record_paper_trade(..., already_open, *, early: bool = False) -> tuple[str | None, dict | None, str | None]`. When not logged it returns `(None, None, None)`. After `_persist_plan_v2(...)` it calls `_note_analysed(item, plan_v2)`, then `event_id = ap.sink.stub(plan_v2, getattr(item, "analysed_at", None)) if early else None`, all before `_log_paper_trade`. It returns `(trade_id, trendline_fit, event_id)`.
6. `_build_alert`: right after the two `"skipped"` returns, add `early = _early_order(item, ap)` and `if early:`, which runs `verdict = _apply_alert_labels(item, ap, early=True)` and returns it when it is not None. Unpack the third value from `_record_paper_trade(..., already_open, early=early)`. Change the old label call to `if not early: _apply_alert_labels(item, ap)`, in its old place after the chart. Build `alert = (embed, chart_path, item.plan_v2, build_simple_alert(item))` and call `_hand_over(item, ap, alert, event_id)` where `ap.alerts.append(...)` was. `lane_overlap.append_overlap_field(embed, result.ticker)` stays in `_build_alert` (`test_lane_overlap.py` pin).

- [ ] **Step 4: Run the new tests, V263-6's tests and the pins**

Run: `python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py tests/scanning/test_build_alert.py tests/edge/test_risk_of_loss.py tests/scanning/test_gap_sizing_cap_invariants.py tests/scanning/test_lane_overlap.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_engine_v2_plans.py`
Expected: PASS, 0 failed, 0 xfailed. V263-6's `TODAY` order and its cap-edge test pass unchanged. Run `/replicate-prod-db` first if this session has not.

- [ ] **Step 5: Complexity**

Run: `python -m radon cc -s -n C swingbot/core/scanning/scan_run.py` then `python scripts/dev/complexity_gate.py`
Expected: `_build_alert`, `_apply_alert_labels`, `_record_paper_trade` and the new helpers are all below 15, and the gate passes with no baseline change. If `_apply_alert_labels` reaches 15, move the heat branch into `_heat_label(item, ap, open_trades, early) -> str | None`, keeping the `heat_check` call text.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_build_alert_checks.py tests/edge/test_risk_of_loss.py
git commit -m "feat(v263): early alert order -- labels before persist, reserve hold, sibling suppression, outbox sink"
```

