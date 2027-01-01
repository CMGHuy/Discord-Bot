# v283 — Analytics consolidation — Part 3: move kept, Runner flow, Overview body, client models

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 2, § 5, § 6, § 7)
**Index:** [2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Shared contracts, Task ledger and Handoff live there and bind every task below.

Scope: the last two S6 blocks of Exits, the S7 blocks of Runner, the S8 Overview body on request, and the client
types for every new body.

Order: V283-10 after V283-9 (same `exit_views.py`); V283-11 after V283-2; V283-12 after V283-4, V283-6 and V283-8,
and after V283-5 and V283-8 in `api_v1/analytics.py`; V283-13 last. Lines and names are of `341a8b81d`: find the
place by its text when it has moved.

Tests build trades with V283-2's `trade(i, **over)` (`r=` sets the result, `stop_loss=100.0` gives a trade with no
computable R) and plans with `_trade` of `tests/analytics/test_partials.py` (entry 100, risk 5, first target at 2R).

# Phase 1 — Bodies, concluded

### Task V283-10: Move kept and losers ahead in exit-quality

**Model:** sonnet — two pure functions with exact edges, merged into an existing body without changing what it sends.

**Files:**
- Modify: `swingbot/core/analytics/exit_views.py` (created by V283-9)
- Modify: `swingbot/core/analytics/view_bodies.py` (`exit_quality_body`: two added keys)
- Create: `tests/analytics/test_exit_views_journal.py`
- Modify: `tests/admin_perf/golden/analytics_exit_quality.json` (re-recorded; keys added only)

**Interfaces:**
- Consumes: `exit_quality._wins(entries)`, `_values(entries, field)`, `_median(values)`, `is_trusted(entry)`; `exit_steps`, `hold_histogram` (V283-9); `trade`, `big_book`, `body_bytes` (V283-2).
- Produces, in `exit_views.py` (S6; V283-13 and V283-34 read the shape):

```python
LOSER_EDGES_R = (0, 0.25, 0.5, 0.75, 1, 1.5, 2)
def move_kept(trusted: list[dict]) -> dict       # {"bins", "n", "below", "above", "median"}
def losers_ahead(trusted: list[dict]) -> dict    # {"bins", "n", "reached_1r"}
```

Both take journal entries the caller has already filtered with `is_trusted`; neither filters again nor reads a store.

- [ ] **Step 1: Write the failing tests** in `tests/analytics/test_exit_views_journal.py`

```python
"""v283 V283-10: how much of the move winners kept, and how far losers were ahead first."""
import pytest

from swingbot.core.analytics import exit_quality as eq
from swingbot.core.analytics import exit_views, view_bodies
from tests.analytics.v283_book import big_book, body_bytes, trade


def _e(outcome="win", **over):
    """One journal entry measured on intraday bars, so the trust rule keeps it."""
    return {"trade_id": "t00000", "outcome": outcome, "mfe_r": 2.0, "mae_r": 0.4, "exit_efficiency": 0.5,
            "r_realized": 1.0, "excursion_source": "5min", "holding_days": 0.2, **over}


def _kept(*values):
    return exit_views.move_kept([_e(exit_efficiency=v) for v in values])


def _ahead(*values):
    return exit_views.losers_ahead([_e("loss", mfe_r=v) for v in values])


# --- how much of the move winners kept -------------------------------------------

def test_ten_fixed_bins_a_lower_edge_belongs_to_its_bin_and_one_hundred_to_the_last():
    out = _kept(0.0, 0.0999, 0.1, 0.29, 0.3, 0.7, 1.0)
    assert [(b["lo_pct"], b["hi_pct"]) for b in out["bins"]] == [(i * 10, i * 10 + 10) for i in range(10)]
    assert [b["n"] for b in out["bins"]] == [2, 1, 1, 1, 0, 0, 0, 1, 0, 1]
    assert (out["n"], out["below"], out["above"]) == (7, 0, 0)          # exactly 100% is not above


def test_values_outside_are_in_the_end_bins_and_counted():
    out = _kept(-5.0, -0.01, 0.5, 1.2)
    assert [b["n"] for b in out["bins"]] == [2, 0, 0, 0, 0, 1, 0, 0, 0, 1]
    assert (out["n"], out["below"], out["above"]) == (4, 2, 1)
    assert sum(b["n"] for b in out["bins"]) == out["n"]


def test_one_outlier_does_not_move_the_bins_or_the_median():
    assert _kept(0.6, 0.7, 0.8, -5.0)["median"] == 0.65
    assert _kept(0.6, 0.7, 0.8)["median"] == 0.7


def test_only_winners_with_a_recorded_value_count():
    entries = [_e(), _e("loss"), _e("scratch"), _e(exit_efficiency=None), _e(exit_efficiency="n/a"), _e("WIN")]
    out = exit_views.move_kept(entries)
    assert out["n"] == 2 and out["bins"][5]["n"] == 2
    assert out["median"] == eq.efficiency_histogram(entries)["median"]  # today's figure, unchanged


# --- how far losers were ahead first -----------------------------------------------

def test_loser_bins_their_edges_and_the_open_last_one():
    out = _ahead(0.0, 0.24, 0.25, 0.5, 0.75, 1.0, 1.49, 1.5, 2.0, 9.0)
    assert [(b["from_r"], b["to_r"], b["n"]) for b in out["bins"]] == [
        (0, 0.25, 2), (0.25, 0.5, 1), (0.5, 0.75, 1), (0.75, 1, 1), (1, 1.5, 2), (1.5, 2, 1), (2, None, 2)]
    assert out["n"] == 10


def test_a_loser_that_was_never_ahead_stands_in_the_first_bin():
    assert _ahead(-0.3)["bins"][0]["n"] == 1


def test_both_sides_of_the_trades_that_reached_one_r():
    """Losers alone would suggest an earlier exit without showing the winners it would cut."""
    entries = [_e(mfe_r=1.0), _e(mfe_r=3.0), _e(mfe_r=0.99), _e("loss", mfe_r=1.2), _e("loss", mfe_r=0.5),
               _e("scratch", mfe_r=1.1), _e("timeout", mfe_r=2.0), _e(mfe_r=None)]
    out = exit_views.losers_ahead(entries)
    assert out["reached_1r"] == {"n": 5, "won": 2, "lost": 1, "other": 2}
    assert out["n"] == 2                                                # the bins hold losers only


@pytest.mark.parametrize("entries", [[], [_e("scratch", mfe_r=None, exit_efficiency=None)]])
def test_nothing_to_count_keeps_the_bins_at_zero_and_has_no_median(entries):
    kept, ahead = exit_views.move_kept(entries), exit_views.losers_ahead(entries)
    assert len(kept["bins"]) == 10 and len(ahead["bins"]) == 7
    assert not any(b["n"] for b in kept["bins"] + ahead["bins"])
    assert (kept["n"], kept["below"], kept["above"], kept["median"]) == (0, 0, 0, None)
    assert ahead["n"] == 0 and ahead["reached_1r"] == {"n": 0, "won": 0, "lost": 0, "other": 0}


# --- the body ------------------------------------------------------------------------

@pytest.fixture
def journal(monkeypatch):
    from swingbot.core.analytics.journal import JournalStore

    def use(entries):
        monkeypatch.setattr(JournalStore, "entries", lambda self, cohort=None: entries)
    return use


def test_exit_quality_feeds_both_blocks_trusted_entries_of_the_scope_only(journal):
    book = [trade(0), trade(1), trade(2, r=-1.0), trade(3, ledger="weak")]
    good = [_e(trade_id="t00000", exit_efficiency=0.9), _e("loss", trade_id="t00002", mfe_r=1.5)]
    journal(good + [_e(trade_id="t00001", excursion_source="daily", exit_efficiency=-4.0),  # short hold, daily bars
                    _e(trade_id="t00003")])                                                 # the weak ledger
    body = view_bodies.exit_quality_body(all_raw=book)
    assert body["move_kept"] == exit_views.move_kept(good) and body["move_kept"]["n"] == 1
    assert body["losers_ahead"] == exit_views.losers_ahead(good)
    assert body["excursion"]["excluded"] == 1                           # the caption's count, as today
    assert body["efficiency"]["n"] == 1 and body["hold_points"]         # what today's page reads stays


def test_the_four_new_blocks_stay_inside_their_budget(journal):
    book = big_book()
    journal([_e("win" if t["status"] == "win" else "loss", trade_id=t["id"], mfe_r=(i % 30) / 10,
                exit_efficiency=(i % 14) / 10 - 0.2) for i, t in enumerate(book)])
    body = view_bodies.exit_quality_body(all_raw=book)
    assert body["losers_ahead"]["n"] + body["move_kept"]["n"] == 2000
    blocks = ("exit_steps", "hold_histogram", "move_kept", "losers_ahead")
    assert body_bytes({key: body[key] for key in blocks}) <= 10_000
```

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_exit_views_journal.py`
Expected: FAIL, `module ... has no attribute 'move_kept'`.

- [ ] **Step 3: Implement the two functions in `exit_views.py`**

Move kept:

- Population: `_values(_wins(trusted), "exit_efficiency")`, the one of today's efficiency histogram. A stored efficiency is a fraction, clipped to -5..1 when it was written, so `above` is normally 0 and only old entries fill it.
- Bin the percent `round(value * 100, 4)` by the lower edges 0, 10 … 90: the detour through floats must not push an exact edge down a bin. Under 0 goes to the first bin, 100 and over to the last.
- `below` counts under 0, `above` strictly over 100; both are already inside the end bins. `median` is over the unclipped values, a fraction with 4 decimals.
- All ten bins are always sent, also with `n` 0.

Losers ahead:

- Bins: `mfe_r` of trusted entries whose lowercased `outcome` is `loss`. Each edge belongs to the bin it opens; the last `to_r` is null; a value under 0 goes to the first bin. All seven bins are always sent.
- `reached_1r` covers **every** trusted entry with `mfe_r >= 1`, whatever its outcome: `won` is outcome `win`, `lost` is `loss`, `other` is the rest, so the three sum to `n`.

One small helper can bin both (`bisect.bisect_right` over the lower edges).

- [ ] **Step 4: Add the two keys to `exit_quality_body`**

After V283-9's two keys: `"move_kept": exit_views.move_kept(trusted), "losers_ahead": exit_views.losers_ahead(trusted),`.
They read the function's existing `trusted` list, not `entries`. `efficiency`, `mae`, `scatter` and `hold_points` stay:
today's page reads them until V283-37.

Run `python scripts/dev/testrun.py file <path>` for `tests/analytics/test_exit_views_journal.py`,
`tests/analytics/test_exit_views.py`, `tests/analytics/test_view_bodies_misc.py` and `tests/analytics/test_exit_quality.py`
Expected: `0 failed` in all four.

- [ ] **Step 5: Re-record the one golden that gains keys**

Needs the local database: run `/replicate-prod-db` first if this session has not. `write_golden` never overwrites, so
delete the file first:

```bash
rm tests/admin_perf/golden/analytics_exit_quality.json
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_exit_quality]" -q
git diff --numstat -- tests/admin_perf/golden
```

Expected: 1 passed; `--numstat` names only `analytics_exit_quality.json` with **0** deleted lines. A deleted line means
an existing value moved: fix the code, do not keep the recording.

Run `python scripts/dev/testrun.py file <path>` for `tests/admin_perf/test_analytics_goldens.py`,
`tests/admin_perf/test_prebuilt_read.py` and `tests/admin/test_api_v1_analytics.py`
Expected: `0 failed` in all three.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/exit_views.py swingbot/core/analytics/view_bodies.py tests/analytics/test_exit_views_journal.py tests/admin_perf/golden/analytics_exit_quality.json
git commit -m "feat(v283): move kept and losers-ahead bins in exit-quality"
```

### Task V283-11: Runner flow and hold-on comparison in partials

**Model:** sonnet — a partition of the filled plans whose branches must reconcile, beside figures already on the page.

**Files:**
- Create: `swingbot/core/analytics/runner_flow.py`
- Modify: `swingbot/core/analytics/partials.py` (`PartialTrade.fill_date`, `partial_trade`, `build_report`)
- Create: `tests/analytics/test_runner_flow.py`
- Modify: `tests/admin/test_api_v1_analytics_partials.py` (`test_shape_and_echo` pins the key set)
- Modify: `tests/admin_perf/golden/analytics_partials.json` (re-recorded; keys added only)

**Interfaces:**
- Consumes: `ranges.mean_range(pairs) -> dict` (V283-2); `calibration.berlin_entry_date(trade)` (reads `opened_at`); `runner_path.close_reason(plan)`, `tp1_leg(plan)`; `PartialTrade.bucket`, `.measured`, `.delta_r`, `.blended_r`, `.r_tp1`; `PlanStatus`.
- Produces (S7; V283-13 and V283-35 read the shape):

```python
ENDINGS = ("tp2", "trail", "floor", "time", "manual", "no_tp2", "tp1_full", "open")
def flow(plans: list, partials: list, trades: list[PartialTrade]) -> dict      # partials = the plans with a PARTIAL entry
def hold_on(trades: list[PartialTrade]) -> dict | None                          # None with no measured runner that kept a part
def full_at_first_target(plan, is_partial: bool) -> bool
```

  and `PartialTrade.fill_date: str | None = None`, the last field, the Berlin date of the fill.

`partials.py` imports `runner_flow`, never the reverse: `runner_flow.py` takes `PartialTrade` under `TYPE_CHECKING` only.

- [ ] **Step 1: Write the failing tests** in `tests/analytics/test_runner_flow.py`

```python
"""v283 V283-11: where filled plans ended up, and holding on against closing everything."""
import dataclasses
import datetime as dt

import pytest

from swingbot.core.analytics import partials as pa
from swingbot.core.analytics import ranges
from swingbot.core.planning.plan_engine import PlanStatus
from tests.analytics.test_partials import MANUAL, _book
from tests.analytics.test_partials import _trade as plan
from tests.analytics.v283_book import body_bytes

REASONS = ("tp1_runner_tp2", "tp1_runner_trail", "tp1_runner_be", "tp1_runner_progress_stall",
           "time_exit", "manual", "acceptance")


def _flow(*plans, manual=None):
    return pa.build_report(list(plans), manual_exits=manual)["flow"]


def _full(plan_id, **over):
    """A plan whose whole position closes at the first target (tp1_fraction 1.0)."""
    return dataclasses.replace(plan(plan_id, **over), tp1_fraction=1.0)


def _ending(flow, name):
    return next(row for row in flow["endings"] if row["id"] == name)


def _fills(n, **over):
    """``n`` closed runners, one a week from 2026-01-05, 23:30 UTC: the next day in Berlin."""
    first = dt.datetime(2026, 1, 5, 23, 30, tzinfo=dt.timezone.utc)
    return [plan(f"W{i}", reason="tp1_runner_trail", runner_r=(3.0, 1.5, 2.5)[i % 3],
                 fill=(first + dt.timedelta(weeks=i)).isoformat(), **over) for i in range(n)]


# --- the flow --------------------------------------------------------------------------

def test_the_book_flows_from_filled_to_its_endings():
    assert _flow(*_book(), manual=MANUAL) == {
        "filled": 8, "open_before": 1, "not_reached": 1, "reached": 6, "unmapped": 0, "unreadable": 0,
        "endings": [{"id": "tp2", "n": 1, "r_n": 1, "vs_all_out": 1.0},
                    {"id": "trail", "n": 1, "r_n": 1, "vs_all_out": 0.5},
                    {"id": "floor", "n": 1, "r_n": 1, "vs_all_out": -0.33},
                    {"id": "manual", "n": 1, "r_n": 1, "vs_all_out": 0.25},
                    {"id": "no_tp2", "n": 1, "r_n": 1, "vs_all_out": 0.2},
                    {"id": "open", "n": 1, "r_n": 0, "vs_all_out": None}]}


def test_nothing_is_dropped_an_unknown_reason_and_an_unreadable_plan_are_counted():
    plans = [plan(f"R{i}", reason=REASONS[i % 7], runner_r=2.5) for i in range(70)]
    plans += [dataclasses.replace(plan("U1", reason="manual", runner_r=1.0), entry_price=None),
              plan("O1", status=PlanStatus.ACTIVE, tp1_hit=False), plan("L1", reason="loss", tp1_hit=False)]
    flow = _flow(*plans)
    assert (flow["unmapped"], flow["unreadable"]) == (10, 1)            # "acceptance" has no mapped ending
    assert flow["filled"] == 73 == flow["open_before"] + flow["not_reached"] + flow["reached"]
    assert flow["reached"] == sum(row["n"] for row in flow["endings"]) + 11
    assert _ending(flow, "time")["n"] == 20                             # stalled and timed out together


def test_a_plan_open_before_the_first_target_is_never_called_not_reached():
    flow = _flow(plan("O1", status=PlanStatus.ACTIVE, tp1_hit=False))
    assert (flow["open_before"], flow["not_reached"], flow["reached"]) == (1, 0, 0) and flow["endings"] == []


@pytest.mark.parametrize("closed_in_full", [
    dataclasses.replace(_full("F", reason="tp1", tp1_hit=False),        # the whole position in one leg
                        legs_realized=[{"fraction": 1.0, "exit_price": 110.0, "r": 2.0, "reason": "tp1"}]),
    _full("F", reason="gap_target", tp1_hit=False),                     # opened at or beyond the target
    _full("F", reason="manual"),                                        # PARTIAL saved, nothing left to run
    _full("F", status=PlanStatus.PARTIAL)])
def test_closed_in_full_at_the_first_target_has_reached_it(closed_in_full):
    flow = _flow(closed_in_full)
    assert (flow["not_reached"], flow["reached"]) == (0, 1)
    assert flow["endings"] == [{"id": "tp1_full", "n": 1, "r_n": 1, "vs_all_out": 0.0}]


def test_a_whole_position_plan_that_was_stopped_did_not_reach_it():
    flow = _flow(_full("S", reason="loss", tp1_hit=False))
    assert (flow["not_reached"], flow["reached"]) == (1, 0)


def test_an_ending_without_a_known_price_keeps_its_count():
    flow = _flow(plan("D", reason="manual"))                            # no runner leg, no linked trade
    assert flow["endings"] == [{"id": "manual", "n": 1, "r_n": 0, "vs_all_out": None}]


def test_no_plans_give_an_empty_flow():
    report = pa.build_report([])
    assert report["flow"] == {"filled": 0, "open_before": 0, "not_reached": 0, "reached": 0,
                              "endings": [], "unmapped": 0, "unreadable": 0}
    assert report["hold_on"] is None


# --- holding on against closing everything ------------------------------------------------

def test_hold_on_leaves_out_trades_with_nothing_left_to_hold():
    """Closed in full at the first target: no remainder, so no comparison (spec § 5, Runner)."""
    kept = _fills(3)
    full = [_full(f"F{i}", reason="tp1_runner_trail", runner_r=3.0) for i in range(2)]
    assert pa.build_report(kept + full)["hold_on"] == pa.build_report(kept)["hold_on"]
    assert pa.build_report(full)["hold_on"] is None


def test_hold_on_agrees_with_the_figures_already_on_the_page():
    report = pa.build_report(_book(), manual_exits=MANUAL)
    hold, cf, kpis = report["hold_on"], report["counterfactuals"], report["kpis"]
    assert hold == {"n": 5, "actual_r": 2.324, "all_out_r": 2.0, "avg_diff": 0.324,
                    "range": {"lo": None, "hi": None, "n": 5, "excluded": 0, "weeks": 1, "quality": "none"}}
    assert (hold["actual_r"], hold["all_out_r"]) == (cf["actual_exp_r"], cf["all_out_exp_r"])
    assert (hold["avg_diff"], hold["n"]) == (kpis["mean_runner_delta_r"], kpis["beat_all_out_n"])


def test_only_open_runners_give_no_comparison():
    assert pa.build_report([plan("E", status=PlanStatus.PARTIAL)])["hold_on"] is None


def test_the_range_clusters_by_the_berlin_week_of_the_fill():
    plans = _fills(24)
    trades = [pa.partial_trade(p) for p in plans]
    assert [t.fill_date for t in trades[:2]] == ["2026-01-06", "2026-01-13"]
    got = pa.build_report(plans)["hold_on"]["range"]
    assert got == ranges.mean_range([(t.fill_date, t.delta_r) for t in trades])
    assert (got["n"], got["weeks"], got["quality"]) == (24, 24, "ok") and got["lo"] < got["hi"]


def test_a_fill_without_a_time_is_left_out_of_the_range_and_counted():
    got = pa.build_report([*_fills(20), plan("N", reason="tp1_runner_trail", runner_r=3.0, fill=None)])
    assert got["hold_on"]["n"] == 21
    assert (got["hold_on"]["range"]["n"], got["hold_on"]["range"]["excluded"]) == (20, 1)


def test_a_partial_trade_can_still_be_built_without_a_fill_date():
    field = next(f for f in dataclasses.fields(pa.PartialTrade) if f.name == "fill_date")
    assert field.default is None and dataclasses.fields(pa.PartialTrade)[-1].name == "fill_date"


def test_both_blocks_are_small_for_a_large_book():
    plans = [plan(f"R{i}", reason=REASONS[i % 7], runner_r=2.5) for i in range(1400)]
    report = pa.build_report(plans)
    assert body_bytes({key: report[key] for key in ("flow", "hold_on")}) <= 3_000
```

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_runner_flow.py`
Expected: FAIL, `KeyError: 'flow'` and `KeyError: 'hold_on'`.

- [ ] **Step 3: Implement `runner_flow.py`**

The module docstring says that the flow describes what happened, that an ending is known only afterwards, and that
nothing here is a gate or a rule.

Every filled plan goes to exactly one place, decided in this order:

1. It **reached** the first target when it is in `partials` or `full_at_first_target` is true. Otherwise `open_before` when its status is `ACTIVE`, else `not_reached`.
2. Among the reached: `tp1_full` when `full_at_first_target`, whatever its status; else `unreadable` when no `PartialTrade` has its `plan_id`; else by `bucket`: `stall` joins `time`, `other` is `unmapped`, the rest keep their name (`open` included).

- `full_at_first_target(plan, is_partial)`: true when the close reason is `gap_target` (the open was already at or beyond the first target and the whole position closed there; `plan_manager.GAP_TARGET_REASON`), or when `tp1_fraction` is 1.0 within 1e-6 and the plan is partial or has a `tp1` leg. A plan like that with no PARTIAL entry is why `tp1_rate` and the flow can differ by a few trades; `kpis` and `funnel` do not change.
- An ending row: `n` plans, `r_n` of them measured, `vs_all_out` the mean `delta_r` of the measured ones, 4 decimals, null with none. `tp1_full` is closing everything, so its `r_n` is `n` and its `vs_all_out` is 0.0. Rows follow `ENDINGS`; `n` 0 is left out.
- `hold_on` covers the measured trades that kept something after the first target (`trade.measured and 1.0 - trade.fraction > 1e-6`; a full close there is no choice between holding and closing, and its 0 would pull the average towards no difference). It gives: the means of `blended_r`, `r_tp1` and `delta_r`, 4 decimals, and `mean_range` of `(fill_date, delta_r)`. `avg_diff` is the mean of `delta_r`, never `actual_r - all_out_r`, so that on a book without full closes it equals `kpis.mean_runner_delta_r`.

- [ ] **Step 4: Extend `partials.py`**

- `PartialTrade.fill_date: str | None = None` after `tp2_r`.
- `partial_trade` fills it with `berlin_entry_date({"opened_at": at})`, `at` being the `at` of the first `ACTIVE` entry of `status_history`. Not `transition_day`: that is the New York date.
- `build_report` adds `"flow": runner_flow.flow(plans, partials, trades)` and `"hold_on": runner_flow.hold_on(trades)`. No other key changes; the page reads `funnel` until V283-35.

In `tests/admin/test_api_v1_analytics_partials.py::test_shape_and_echo`, add `"flow"` and `"hold_on"` to the key set.

Run `python scripts/dev/testrun.py file <path>` for `tests/analytics/test_runner_flow.py` and
`tests/analytics/test_partials.py`
Expected: `0 failed` in both.

- [ ] **Step 5: Re-record the one golden that gains keys**

Needs the local database: run `/replicate-prod-db` first if this session has not.

```bash
rm tests/admin_perf/golden/analytics_partials.json
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_partials]" -q
git diff --numstat -- tests/admin_perf/golden
```

Expected: 1 passed; `--numstat` names only `analytics_partials.json` with **0** deleted lines. Its four filled plans
closed without reaching a target, so `flow` reads `filled` 4, `not_reached` 4, no endings, and `hold_on` is null.

Run `python scripts/dev/testrun.py file <path>` for `tests/admin/test_api_v1_analytics_partials.py` and
`tests/admin_perf/test_analytics_goldens.py`
Expected: `0 failed` in both.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/runner_flow.py swingbot/core/analytics/partials.py tests/analytics/test_runner_flow.py tests/admin/test_api_v1_analytics_partials.py tests/admin_perf/golden/analytics_partials.json
git commit -m "feat(v283): runner flow and hold-on comparison in partials"
```

### Task V283-12: Overview body; `/analytics/overview` on request

**Model:** sonnet — joins existing figures under one scope; the sign, month and reconciliation rules are pinned by tests.

**Files:**
- Create: `swingbot/core/analytics/overview_body.py`
- Create: `tests/analytics/test_overview_body.py`
- Modify: `swingbot/admin/api_v1/analytics.py` (import line; new route after `analytics_equity_curve`)
- Modify: `tests/admin/test_api_v1_analytics.py`, `tests/admin/access_expectations.py`, `tests/admin_perf/test_read_scope_routes.py`, `tests/admin_perf/test_conditional_routes.py` (the pin lists of V283-7 and V283-8)

**Interfaces:**
- Consumes: `edge_body.ranked_strategies(scoped)`, `edge_body.total_r(trades) -> float | None` (V283-6); `trend_body.rolling_by_day(values, window=100)` (V283-8); `ranges.evidence_level(n)`, `ranges.strategy_tiers()` (V283-2); `page_bodies.to_account_currency(rows)`; `metrics.calendar_returns(closed, starting_balance)`, `metrics.balance_at(closed, before, base_balance)`, `metrics.r_multiple(trade)`; `account.load_account_config()`; `fx_convert.berlin_today()`; `view_bodies._book`; `scope.closed_only`, `select`, `echo`. In one test, `ticker_body.tickers_body` (V283-4).
- Produces (S8; V283-13, V283-39, V283-42 and V283-43 read it): `overview_body(scope: BookScope, *, all_raw: list[dict] | None = None, today: date | None = None) -> dict`; `GET /api/v1/analytics/overview`, endpoint `api_v1.analytics_overview`, route key `analytics.overview`.

- [ ] **Step 1: Write the failing body tests** in `tests/analytics/test_overview_body.py`

```python
"""v283 V283-12: the lead, the months, the 100-trade average and the two rankings."""
import datetime as dt
import random

import pytest

from swingbot.core.analytics import metrics as m
from swingbot.core.analytics import overview_body as ob
from swingbot.core.analytics import page_bodies, trend_body
from swingbot.core.analytics.scope import BookScope
from swingbot.core.planning import account
from tests.analytics.v283_book import big_book, body_bytes, trade

TODAY = dt.date(2027, 1, 1)


@pytest.fixture(autouse=True)
def money(monkeypatch):
    """Halved amounts stand in for the FX conversion: they prove the copies are read."""
    def convert(rows):
        return [{**t, "realized_pnl_amount": None if t["realized_pnl_amount"] is None
                 else t["realized_pnl_amount"] / 2} for t in rows]
    monkeypatch.setattr(page_bodies, "to_account_currency", convert)
    monkeypatch.setattr(account, "load_account_config", lambda *a, **k: {"base_balance": 10_000.0})
    monkeypatch.setattr(ob, "strategy_tiers", lambda: {"RSI": "WEAK"})


def _t(i, day, r=1.0, **over):
    return trade(i, r=r, closed_at=f"{day}T15:00:00+00:00", **over)


def _body(book, scope=BookScope(), today=TODAY):
    return ob.overview_body(scope, all_raw=book, today=today)


def _groups(results, field="ticker"):
    """{"AAPL": [1.0, -1.0]} as one book."""
    pairs = [(key, r) for key, rs in results.items() for r in rs]
    return [_t(i, "2026-12-01", r, **{field: key}) for i, (key, r) in enumerate(pairs)]


def _keys(rows):
    return [row["key"] for row in rows]


# --- the lead ------------------------------------------------------------------------

def test_the_lead_states_the_total_and_the_distance_below_the_highest_point():
    book = [_t(1, "2026-12-01", 3.0), _t(2, "2026-12-02", -1.0), _t(3, "2026-12-03", -0.5), _t(4, "2026-12-04", 0.25)]
    lead = _body(book)["lead"]
    assert (lead["total_r"], lead["below_peak_r"]) == (1.75, 1.25)


def test_a_book_that_only_lost_is_below_zero_not_below_nothing():
    assert _body([_t(1, "2026-12-01", -1.0)])["lead"]["below_peak_r"] == 1.0


@pytest.mark.parametrize("scope", [BookScope(), BookScope(start="2026-06-01"), BookScope(direction="bearish")])
def test_total_and_distance_equal_the_last_point_of_the_equity_curve(scope):
    book = big_book(500)
    last = page_bodies.equity_curve_body(scope, all_raw=book)["points"][-1]
    lead = _body(book, scope)["lead"]
    assert (lead["total_r"], lead["below_peak_r"]) == (last["cum_r"], last["drawdown_r"])


def _spread():
    return [_t(1, "2026-09-30", 9.0), _t(2, "2026-10-01", -2.0), _t(3, "2026-11-15", 0.5),
            _t(4, "2026-12-31", 0.5), _t(5, "2027-01-01", 5.0)]


def test_last_months_are_the_three_full_ones_whatever_their_sign():
    assert _body(_spread())["lead"]["last_months"] == {"from": "2026-10", "to": "2026-12", "r": -1.0, "n": 3}
    march = _body(_spread(), today=dt.date(2027, 3, 31))["lead"]["last_months"]
    assert march == {"from": "2026-12", "to": "2027-02", "r": 5.5, "n": 2}


@pytest.mark.parametrize("scope, shown", [
    (BookScope(start="2026-10-01", end="2026-12-31"), True), (BookScope(start="2026-10-02"), False),
    (BookScope(end="2026-12-30"), False), (BookScope(end="2026-12-31"), True)])
def test_last_months_need_a_filter_that_covers_all_three(scope, shown):
    assert (_body(_spread(), scope)["lead"]["last_months"] is not None) is shown


def test_a_book_younger_than_three_months_has_none():
    assert _body([_t(1, "2026-11-02"), _t(2, "2026-12-02")])["lead"]["last_months"] is None


def test_three_quiet_months_have_no_result_and_say_zero_trades():
    lead = _body([_t(1, "2026-05-04")])["lead"]
    assert lead["last_months"] == {"from": "2026-10", "to": "2026-12", "r": None, "n": 0}


def test_today_is_the_berlin_day(monkeypatch):
    monkeypatch.setattr(ob.fx_convert, "berlin_today", lambda: dt.date(2026, 12, 31))
    assert ob.overview_body(BookScope(), all_raw=_spread())["lead"]["last_months"]["from"] == "2026-09"


# --- months and the 100-trade average ----------------------------------------------------

def test_a_month_carries_r_count_money_and_return():
    book = [_t(1, "2026-10-05", 2.0), _t(2, "2026-10-20", -1.0), _t(3, "2026-12-01", 1.0),
            _t(4, "2026-12-02", stop_loss=100.0, realized_pnl_amount=None)]      # no R and no money
    assert _body(book)["months"] == [
        {"month": "2026-10", "r": 1.0, "n": 2, "pnl": 25.0, "return_pct": 0.25},
        {"month": "2026-12", "r": 1.0, "n": 2, "pnl": 25.0, "return_pct": 0.2494}]


def test_months_keep_the_money_of_calendar_returns_and_reconcile_with_the_total():
    book, scope = big_book(600), BookScope(start="2026-03-01")
    body = _body(book, scope)
    copies = page_bodies.to_account_currency(book)
    want = m.calendar_returns(m.in_date_range(copies, start=scope.start), m.balance_at(copies, scope.start, 10_000.0))
    assert [(r["month"], r["pnl"], r["return_pct"]) for r in body["months"]] == [
        (r["month"], r["pnl"], r["return_pct"]) for r in want]
    assert sum(r["n"] for r in body["months"]) == body["n"]
    assert sum(r["r"] for r in body["months"]) == pytest.approx(body["lead"]["total_r"], abs=1e-3)


def test_a_month_with_nothing_measurable_has_nulls_not_zeros():
    row = _body([_t(1, "2026-10-05", stop_loss=100.0, realized_pnl_amount=None)])["months"][0]
    assert row == {"month": "2026-10", "r": None, "n": 1, "pnl": None, "return_pct": None}


def test_the_rolling_average_is_the_one_edge_shows():
    book = big_book(300)
    assert _body(book)["rolling"] == trend_body.trend_body(BookScope(), all_raw=book)["rolling_exp"]
    assert _body(book[:60])["rolling"] == {"window": 100, "needed": 40, "points": []}


# --- what cost and what earned -------------------------------------------------------------

def test_five_on_each_side_and_no_group_on_both():
    results = {f"T{v:+d}": [float(v)] for v in range(-7, 8)}                     # T+0 is on neither side
    sides = _body(_groups(results))["rankings"]["tickers"]
    assert sides["groups"] == 15
    assert _keys(sides["r"]["cost"]) == ["T-7", "T-6", "T-5", "T-4", "T-3"]
    assert _keys(sides["r"]["earned"]) == ["T+7", "T+6", "T+5", "T+4", "T+3"]


def test_a_ranking_row_and_ties_by_name():
    sides = _body(_groups({"B": [1.0] * 5, "A": [5.0]}))["rankings"]["tickers"]["r"]
    assert sides == {"cost": [], "earned": [
        {"key": "A", "tier": None, "n": 1, "total_r": 5.0, "total_pnl": 125.0, "evidence": "very_few"},
        {"key": "B", "tier": None, "n": 5, "total_r": 5.0, "total_pnl": 125.0, "evidence": "few"}]}


def test_money_ranks_by_money_so_a_bar_matches_its_sign():
    book = [_t(1, "2026-12-01", 3.0, ticker="SMALL", realized_pnl_amount=10.0),
            _t(2, "2026-12-01", 1.0, ticker="BIG", realized_pnl_amount=900.0),
            _t(3, "2026-12-01", 0.5, ticker="FEES", realized_pnl_amount=-40.0),
            _t(4, "2026-12-01", 2.0, ticker="NORATE", realized_pnl_amount=None)]
    sides = _body(book)["rankings"]["tickers"]
    assert _keys(sides["r"]["earned"]) == ["SMALL", "NORATE", "BIG", "FEES"] and sides["r"]["cost"] == []
    assert _keys(sides["money"]["earned"]) == ["BIG", "SMALL"] and _keys(sides["money"]["cost"]) == ["FEES"]


def test_strategies_carry_their_tier_or_none():
    rows = _body(_groups({"RSI": [1.0], "EMA35": [2.0]}, "strategy"))["rankings"]["strategies"]["r"]["earned"]
    assert [(row["key"], row["tier"]) for row in rows] == [("EMA35", None), ("RSI", "WEAK")]


def test_ticker_totals_agree_with_the_tickers_tab():
    from swingbot.core.analytics.ticker_body import tickers_body
    book = big_book()
    tab = {row["ticker"]: row for row in tickers_body(BookScope(), all_raw=book)["rows"]}
    ranking = _body(book)["rankings"]["tickers"]
    assert ranking["groups"] == len(tab) == 100
    for row in [row for sides in (ranking["r"], ranking["money"]) for side in sides.values() for row in side]:
        assert all(row[field] == tab[row["key"]][field] for field in ("n", "total_r", "total_pnl", "evidence"))


# --- the whole body ---------------------------------------------------------------------------

def test_an_empty_scope_has_no_zeros():
    body = _body([])
    none = {"groups": 0, "r": {"cost": [], "earned": []}, "money": {"cost": [], "earned": []}}
    assert body["lead"] == {"total_r": None, "below_peak_r": None, "last_months": None}
    assert body["months"] == [] and body["n"] == 0 and body["rolling"]["needed"] == 100
    assert body["rankings"] == {"tickers": none, "strategies": none}


def test_an_undated_close_counts_in_the_total_and_in_no_month():
    body = _body([_t(1, "2026-12-01", 1.0), trade(2, r=2.0, closed_at=None)])
    assert body["lead"]["total_r"] == 3.0 and body["n"] == 2
    assert [(row["month"], row["n"]) for row in body["months"]] == [("2026-12", 1)]


def test_the_scope_filters_every_block_and_the_book_is_read_once(monkeypatch):
    reads = []
    book = [_t(1, "2026-12-01"), _t(2, "2026-12-02", ledger="weak"), _t(3, "2026-12-03", direction="bearish"),
            trade(4, status="open", closed_at=None)]
    monkeypatch.setattr(ob, "_book", lambda raw: reads.append(raw) or book)
    body = ob.overview_body(BookScope(direction="bullish"), today=TODAY)
    assert reads == [None] and body["n"] == 1 and body["scope"]["direction"] == "bullish"
    assert body["lead"]["total_r"] == 1.0 and body["months"][0]["n"] == 1
    assert body["rankings"]["tickers"]["r"]["earned"][0]["n"] == 1


def test_any_order_gives_the_same_rankings_and_the_body_stays_small():
    book = big_book()
    body = _body(book)
    assert _body(random.Random(1).sample(book, len(book)))["rankings"] == body["rankings"]
    assert body["n"] == 2000 and body_bytes(body) <= 40_000
```

Run: `python scripts/dev/testrun.py file tests/analytics/test_overview_body.py`
Expected: FAIL, `cannot import name 'overview_body'`.

- [ ] **Step 2: Implement `overview_body.py`**

Read once: `closed = page_bodies.to_account_currency(closed_only(_book(all_raw)))`, then `scoped = select(closed, scope)`.
Not `scoped_closed`: the opening balance needs the unscoped closes too. Call `page_bodies.to_account_currency`,
`account.load_account_config` and `fx_convert.berlin_today` through their modules; import `_book` and `strategy_tiers`
by name. One helper per block.

- **Distance:** the walk of `equity_curve_body`: stable sort by `closed_at or ""`, peak starting at 0.0, a trade with no R moves nothing. `total_r` and `below_peak_r` are null when no trade has a computable R.
- **Months:** keyed by `closed_at[:7]`, oldest first, only months with a scoped close. `n` counts every close, `r` is `total_r`. `pnl` and `return_pct` come from `calendar_returns(scoped, balance_at(closed, scope.start, base_balance))`, null for a month it does not list.
- **Last months:** the three calendar months before the month of `today` (default `berlin_today()`). Null unless the scope's start is absent or on or before the first day of the first, its end absent or on or after the last day of the third, and the first month with a scoped close is that first month or earlier. `r` is null and `n` 0 when nothing closed in them.
- **Rolling:** `rolling_by_day` over `(closed_at, str(id), R)` of the dated trades with an R, the input `trend_body` uses for `rolling_exp`.
- **Rankings:** tickers are grouped by `str(ticker or "Unknown")`, tier null; strategies come from `ranked_strategies` with their `strategy_tiers()` entry or null. `total_pnl` is the sum of the known amounts, 2 decimals, null when none is known. `r` ranks by `total_r`, `money` by `total_pnl`: `cost` holds only values below zero, most negative first, `earned` only values above zero, largest first, at most five each, ties by key. A zero or unknown value is on neither side. `groups` counts all groups.

Run: `python scripts/dev/testrun.py file tests/analytics/test_overview_body.py`
Expected: `0 failed`. If the size test fails, stop and report it: the shape changes with the controller, never the cap.

- [ ] **Step 3: Write the failing route tests**

In `tests/admin/test_api_v1_analytics.py` add `"/api/v1/analytics/overview"` to `_PATHS`, `"overview"` to the name tuple
in `test_one_query_string_one_population`, and after the trend tests:

```python
def test_overview_serves_the_lead_the_months_and_the_rankings(seed_trades, logged_in):
    seed_trades(trades=[
        _closed("a" * 16),                                                   # entry 101, stop 95, exit 108
        _closed("b" * 16, ticker="MSFT", status="loss", exit_price=95.0, realized_pnl_amount=-60.0,
                closed_at="2026-08-05T15:00:00+00:00"),
        _closed("c" * 16, closed_at="2026-07-01T15:00:00+00:00"),
    ])
    body = logged_in.get("/api/v1/analytics/overview?from=2026-08-01&to=2026-08-31").get_json()
    assert body["n"] == 2 and body["scope"]["from"] == "2026-08-01"
    assert body["lead"] == {"total_r": 0.1667, "below_peak_r": 1.0, "last_months": None}
    assert [(row["month"], row["r"], row["n"]) for row in body["months"]] == [("2026-08", 0.1667, 2)]
    sides = body["rankings"]["tickers"]["r"]
    assert [row["key"] for row in sides["earned"]] == ["AAPL"] and [row["key"] for row in sides["cost"]] == ["MSFT"]
    assert body["rolling"] == {"window": 100, "needed": 98, "points": []}


def test_overview_rejects_non_scope_parameters(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/overview?today=2026-08-31"), "invalid", 400)
```

In the pin lists: `"/analytics/overview"` in `_VIEWER_GET` after `"/analytics/override-fidelity"`; `"analytics_overview"`
in `ANALYTICS_GETS`; `"api_v1.analytics_overview": "analytics.overview"` in `PREBUILT_ROUTE_KEYS`.

These tests use the local database: run `/replicate-prod-db` first if this session has not.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics.py`
Expected: FAIL, the new path answers 404.

- [ ] **Step 4: Add the route**

Add `overview_body` to the `swingbot.core.analytics` import and, after `analytics_equity_curve`:

```python
@api_v1.route("/analytics/overview", methods=["GET"])
@require_auth
@prebuilt_read.etagged("analytics.overview")
@single_flight.flight
@read_scope
def analytics_overview():
    """The lead, the months, the 100-trade average and the two rankings (v283 § 2)."""
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.overview",
                                       lambda: overview_body.overview_body(scope), scope=scope))
```

No view is registered for the key yet, so `serve` computes the body and no tag is sent. V283-39 registers it, and adds
the golden and the timing entry; do not touch `prebuilt_views.py` or `prebuilt_read.py` here.

- [ ] **Step 5: Run every file that pins routes**

Run `python scripts/dev/testrun.py file <path>` for each of `tests/admin/test_api_v1_analytics.py`,
`tests/admin/test_access_contract.py`, `tests/admin/test_viewer_route_matrix.py`,
`tests/admin_perf/test_read_scope_routes.py`, `tests/admin_perf/test_conditional_routes.py`,
`tests/admin_perf/test_single_flight.py`.
Expected: `0 failed` in all six.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more; `performance_body` still 17.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/overview_body.py swingbot/admin/api_v1/analytics.py tests/analytics/test_overview_body.py tests/admin/test_api_v1_analytics.py tests/admin/access_expectations.py tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_conditional_routes.py
git commit -m "feat(v283): overview route with lead, months and rankings"
```

# Phase 2 — Client models

### Task V283-13: TypeScript models and client methods

**Model:** haiku — types copied from this task and four one-line GET methods.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (new block before `AnalyticsHeatGrid`; two interfaces extended)
- Modify: `frontend/src/app/api/api-client.ts` (type imports; four methods after `analyticsExitQuality`)
- Modify: `frontend/src/app/api/api-client.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/partials.fixture.ts` (the typed fixture needs the two new keys to compile)

**Interfaces:**
- Consumes: the JSON of S1 and S3 to S8 as V283-4, 7, 8, 9, 10, 11 and 12 built it; `scopeParams(scope)` in `api-client.ts`; `Scoped`, `BookScope` in `models.ts`.
- Produces (S10; every later frontend task imports these): the types of step 3, and on `ApiClient`:

```ts
analyticsTickers(scope?: Partial<BookScope> | null): Observable<AnalyticsTickers>
analyticsEdge(scope?: Partial<BookScope> | null): Observable<AnalyticsEdge>
analyticsTrend(scope?: Partial<BookScope> | null): Observable<AnalyticsTrend>
analyticsOverview(scope?: Partial<BookScope> | null): Observable<AnalyticsOverview>
```

`stores/analytics.store.ts` exports another `GridRow` (the Tuning grid). A file that needs both imports this one as
`GridRow as ResultRow`; neither is renamed here.

- [ ] **Step 1: Write the failing tests**

In `api-client.spec.ts`, import `Observable` from `rxjs` and from `./models`: `AnalyticsEdge`, `AnalyticsExitQuality`,
`AnalyticsOverview`, `AnalyticsTickers`, `AnalyticsTrend`, `BookScope`, `GridRow`, `LikelyRange`, `RangeGroup`,
`Ranking`, `RankingSides`, `RollingSeries`. Add above the first `describe`:

```ts
/** v283 — one sample of each new body (index S3 to S8), typed, so a renamed field fails the build. */
const SCOPE = { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null } as const;
const RANGE: LikelyRange = { lo: 0.02, hi: 0.31, n: 300, excluded: 2, weeks: 21, quality: 'ok' };
const ROLLING: RollingSeries = { window: 100, needed: 0, points: [{ date: '2026-10-01', value: 0.12 }] };
const GROUP: RangeGroup = { rows: [{ key: '40-49', n: 302, avg_r: 0.258, range: RANGE }], missing: 17 };
const ALL: GridRow = { strategy: null, tier: null, n: 1894, total_r: 50, cells: [{ n: 40, avg_r: 0.1 }, { n: 3, avg_r: null }] };
const SIDES: RankingSides = {
  cost: [], earned: [{ key: 'AAPL', tier: null, n: 24, total_r: 9.1, total_pnl: 412.5, evidence: 'enough' }],
};
const RANKING: Ranking = { groups: 89, r: SIDES, money: SIDES };

const TICKERS: AnalyticsTickers = {
  rows: [{
    ticker: 'AAPL', n: 24, n_r: 23, wins: 12, losses: 10, total_r: 9.1, total_pnl: 412.5, avg_r: 0.3957,
    win_rate: 54.5, long_r: 8, short_r: 1.1, last_close: '2026-12-30', evidence: 'enough', outside: null,
    cum: [['2026-09-01', 1.25]],
  }],
  summary: { ahead: 41, tickers: 89, best5_r: 120, worst5_r: -60.5 },
  luck: { band: [{ n: 1, lo: -1, hi: 3.1 }], outside_n: 6, chance_n: 3.8 }, scope: SCOPE, n: 1894,
};
const EDGE: AnalyticsEdge = {
  grid: {
    bands: [{ id: 'w2_4', label: '2 to 4 weeks', short: '2–4w' }], rows: [{ ...ALL, strategy: 'RSI', tier: 'WEAK' }],
    others: null, all: ALL, others_strategies: 0, outside: { short: 3, none: 12 },
  },
  groups: { score: GROUP, confluence: GROUP, dow: GROUP, direction: GROUP },
  ranges_shown: 24, horizons: ['2w', '4w'], min_cell_n: 20, scope: SCOPE, n: 1894,
};
const TREND: AnalyticsTrend = {
  rolling_exp: ROLLING, rolling_wr: { window: 100, needed: 12, points: [] },
  strategies: [{ strategy: 'EMA35', tier: null, n: 210, total_r: 12.5, cum: [['2026-07-06', -0.8]] }],
  scope: SCOPE, n: 1894,
};
const OVERVIEW: AnalyticsOverview = {
  lead: { total_r: 50, below_peak_r: 12.5, last_months: { from: '2026-10', to: '2026-12', r: 8.1, n: 410 } },
  months: [{ month: '2026-12', r: 3.2, n: 140, pnl: 210.5, return_pct: 1.1 }],
  rolling: ROLLING, rankings: { tickers: RANKING, strategies: RANKING }, scope: SCOPE, n: 1894,
};
const EXIT_BLOCKS: Pick<AnalyticsExitQuality, 'exit_steps' | 'hold_histogram' | 'move_kept' | 'losers_ahead'> = {
  exit_steps: {
    steps: [{ id: 'other_gains', n: 2, total_r: 0.7, avg_r: 0.35, folded: [{ id: 'tp1', n: 1, total_r: 0.5 }] }],
    net_r: 0.7, unclear: { n: 610, no_reason: 271, unmapped: 339 },
  },
  hold_histogram: {
    bins: [{ from_min: 4, to_min: 8, wins: 30, losses: 20, win_share: 6.5, loss_share: 3.6 }],
    winners: { n: 800, median_min: 210 }, losers: { n: 0, median_min: null }, missing: 2,
  },
  move_kept: { bins: [{ lo_pct: 0, hi_pct: 10, n: 4 }], n: 632, below: 1, above: 3, median: 0.71 },
  losers_ahead: {
    bins: [{ from_r: 0, to_r: 0.25, n: 444 }, { from_r: 2, to_r: null, n: 9 }], n: 774,
    reached_1r: { n: 500, won: 430, lost: 55, other: 15 },
  },
};
```

and at the end of the describe `ApiClient — scope and analytics`:

```ts
  const SCOPED_READS: [string, (client: ApiClient, scope: Partial<BookScope>) => Observable<unknown>, object][] = [
    ['tickers', (client, scope) => client.analyticsTickers(scope), TICKERS],
    ['edge', (client, scope) => client.analyticsEdge(scope), EDGE],
    ['trend', (client, scope) => client.analyticsTrend(scope), TREND],
    ['overview', (client, scope) => client.analyticsOverview(scope), OVERVIEW],
  ];

  it.each(SCOPED_READS)('reads /analytics/%s with only the set scope fields (v283)', (path, read, sample) => {
    let body: unknown;
    read(api, { direction: 'bearish', to: null }).subscribe((value) => { body = value; });
    const req = http.expectOne((r) => r.url === `/api/v1/analytics/${path}`);
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual(['direction']);
    expect(req.request.params.get('direction')).toBe('bearish');
    req.flush(sample);
    expect(body).toEqual(sample);
  });

  it('asks for the default scope with no parameters (v283)', () => {
    api.analyticsTickers().subscribe();
    expect(http.expectOne((r) => r.url === '/api/v1/analytics/tickers').request.params.keys()).toEqual([]);
  });

  it('types the exit-quality blocks as the server sends them (v283)', () => {
    let body: AnalyticsExitQuality | undefined;
    api.analyticsExitQuality().subscribe((value) => { body = value; });
    http.expectOne((r) => r.url === '/api/v1/analytics/exit-quality').flush(EXIT_BLOCKS);
    expect(body?.losers_ahead.bins.at(-1)?.to_r).toBeNull();
    expect(body?.exit_steps.steps[0].folded[0].id).toBe('tp1');
  });
```

- [ ] **Step 2: Run the spec and see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/api/api-client.spec.ts`
Expected: a build error, `Module '"./models"' has no exported member 'AnalyticsEdge'`.

- [ ] **Step 3: Add the types to `models.ts`**

Directly before `export interface AnalyticsHeatGrid`:

```ts
/* -- v283: Analytics consolidation ------------------------------------- */
// Every R has 4 decimals, money 2, shares 1. null = not known or withheld, never zero.

/** The likely range of an average (`core/analytics/ranges.py::mean_range`): 95%, trades of one
 *  entry week moving together. `ok` from 20 weeks, `rough` from 8 to 19, `none` = not drawn
 *  (`lo` and `hi` null). `excluded` = no entry date or no computable R. */
export interface LikelyRange {
  lo: number | null; hi: number | null;
  n: number; excluded: number; weeks: number;
  quality: 'ok' | 'rough' | 'none';
}
/** How much stands behind a figure: under 5, 5 to 19, 20 or more trades. */
export type EvidenceLevel = 'very_few' | 'few' | 'enough';
/** A running total after one closing day's last close. */
export type DayTotal = [day: string, total: number];

/** One ticker. `avg_r` and `win_rate` are not blanked under 20 trades; `evidence` says so instead. */
export interface TickerRow {
  ticker: string; n: number; n_r: number; wins: number; losses: number;
  total_r: number | null; total_pnl: number | null; avg_r: number | null; win_rate: number | null;
  long_r: number | null; short_r: number | null; last_close: string | null;
  evidence: EvidenceLevel; outside: 'above' | 'below' | null; cum: DayTotal[];
}
/** `GET /analytics/tickers`: rows by total R, best first. `luck` is null under two tickers with an R. */
export interface AnalyticsTickers extends Scoped {
  rows: TickerRow[];
  summary: { ahead: number; tickers: number; best5_r: number | null; worst5_r: number | null };
  luck: { band: { n: number; lo: number; hi: number }[]; outside_n: number; chance_n: number } | null;
}

export interface GridCell { n: number; avg_r: number | null; }
/** One grid row; `strategy` is null on the "others" and "all" rows. */
export interface GridRow {
  strategy: string | null; tier: string | null; n: number; total_r: number | null; cells: GridCell[];
}
export interface RangeGroupRow { key: string; n: number; avg_r: number | null; range: LikelyRange; }
export interface RangeGroup { rows: RangeGroupRow[]; missing: number; }
/** `GET /analytics/edge`. `grid.outside` counts trades in no band, so the grid reconciles with `n`. */
export interface AnalyticsEdge extends Scoped {
  grid: {
    bands: { id: string; label: string; short: string }[];
    rows: GridRow[]; others: GridRow | null; all: GridRow;
    others_strategies: number; outside: { short: number; none: number };
  };
  groups: Record<'score' | 'confluence' | 'dow' | 'direction', RangeGroup>;
  ranges_shown: number; horizons: string[]; min_cell_n: number;
}

/** One point per closing day from the `window`-th trade on; `needed` = trades missing to the first. */
export interface RollingSeries { window: number; needed: number; points: { date: string; value: number }[]; }
export interface StrategyTrend {
  strategy: string; tier: string | null; n: number; total_r: number | null; cum: DayTotal[];
}
/** `GET /analytics/trend`. */
export interface AnalyticsTrend extends Scoped {
  rolling_exp: RollingSeries; rolling_wr: RollingSeries; strategies: StrategyTrend[];
}

/** One step of the exit waterfall: an exit reason, or `other_gains` / `other_losses` with what they hold. */
export interface ExitStep {
  id: string; n: number; total_r: number; avg_r: number | null;
  folded: { id: string; n: number; total_r: number }[];
}
export interface HoldHistogram {
  bins: { from_min: number; to_min: number; wins: number; losses: number; win_share: number; loss_share: number }[];
  winners: { n: number; median_min: number | null }; losers: { n: number; median_min: number | null };
  missing: number;
}
/** Ten bins of 10%; `below` and `above` are already in the end bins. `median` is a fraction. */
export interface MoveKept {
  bins: { lo_pct: number; hi_pct: number; n: number }[];
  n: number; below: number; above: number; median: number | null;
}
/** Losers by their best profit (`to_r` null = open end); `reached_1r` counts all trusted trades. */
export interface LosersAhead {
  bins: { from_r: number; to_r: number | null; n: number }[]; n: number;
  reached_1r: { n: number; won: number; lost: number; other: number };
}

/** Filled plans to their ending. filled = open_before + not_reached + reached;
 *  reached = the endings + unmapped + unreadable. */
export interface RunnerFlow {
  filled: number; open_before: number; not_reached: number; reached: number;
  endings: {
    id: 'tp2' | 'trail' | 'floor' | 'time' | 'manual' | 'no_tp2' | 'tp1_full' | 'open';
    n: number; r_n: number; vs_all_out: number | null;
  }[];
  unmapped: number; unreadable: number;
}
/** Holding the remainder against closing everything at the first target (simulated). */
export interface HoldOn { n: number; actual_r: number; all_out_r: number; avg_diff: number; range: LikelyRange; }

export interface RankingRow {
  key: string; tier: string | null; n: number;
  total_r: number | null; total_pnl: number | null; evidence: EvidenceLevel;
}
export interface RankingSides { cost: RankingRow[]; earned: RankingRow[]; }
export interface Ranking { groups: number; r: RankingSides; money: RankingSides; }
/** `GET /analytics/overview`. `last_months` is null when the filter or the book does not cover three months. */
export interface AnalyticsOverview extends Scoped {
  lead: {
    total_r: number | null; below_peak_r: number | null;
    last_months: { from: string; to: string; r: number | null; n: number } | null;
  };
  months: { month: string; r: number | null; n: number; pnl: number | null; return_pct: number | null }[];
  rolling: RollingSeries;
  rankings: { tickers: Ranking; strategies: Ranking };
}
```

In `AnalyticsExitQuality`, after `scatter`:

```ts
  exit_steps: { steps: ExitStep[]; net_r: number; unclear: { n: number; no_reason: number; unmapped: number } };
  hold_histogram: HoldHistogram;
  move_kept: MoveKept;
  losers_ahead: LosersAhead;
```

In `AnalyticsPartials`, after `runner_endings`:

```ts
  flow: RunnerFlow;
  /** Null while no runner has closed with a known price. */
  hold_on: HoldOn | null;
```

The keys are required, not optional: the API and the page ship in one image.

- [ ] **Step 4: Give the partials fixture its two keys**

In `partials.fixture.ts`, after `runner_endings: RUNNER_ENDINGS_FIXTURE,`. The values are those of the Python test book
the fixture mirrors, pinned in `tests/analytics/test_runner_flow.py`:

```ts
  flow: {
    filled: 8, open_before: 1, not_reached: 1, reached: 6, unmapped: 0, unreadable: 0,
    endings: [
      { id: 'tp2', n: 1, r_n: 1, vs_all_out: 1 }, { id: 'trail', n: 1, r_n: 1, vs_all_out: 0.5 },
      { id: 'floor', n: 1, r_n: 1, vs_all_out: -0.33 }, { id: 'manual', n: 1, r_n: 1, vs_all_out: 0.25 },
      { id: 'no_tp2', n: 1, r_n: 1, vs_all_out: 0.2 }, { id: 'open', n: 1, r_n: 0, vs_all_out: null },
    ],
  },
  hold_on: {
    n: 5, actual_r: 2.324, all_out_r: 2, avg_diff: 0.324,
    range: { lo: null, hi: null, n: 5, excluded: 0, weeks: 1, quality: 'none' },
  },
```

- [ ] **Step 5: Add the four client methods**

In `api-client.ts`, after `analyticsExitQuality`, in its exact form, each with a one-line comment naming its tab:

```ts
  /** v283 — the Tickers tab: every ticker ranked by total R, with the luck band. */
  analyticsTickers(scope?: Partial<BookScope> | null): Observable<AnalyticsTickers> {
    return this.http.get<AnalyticsTickers>(`${this.base}/analytics/tickers`, { params: scopeParams(scope) });
  }
```

`analyticsEdge` reads `/analytics/edge`, `analyticsTrend` `/analytics/trend`, `analyticsOverview` `/analytics/overview`.
Add the four types to the sorted import from `./models`.

- [ ] **Step 6: Run the specs that compile these types**

Run `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>` for
`api/api-client.spec.ts`, `stores/analytics.partials.spec.ts`, `stores/analytics.store.spec.ts`,
`workspaces/analytics/tabs/partials.spec.ts` and `workspaces/analytics/tabs/execution.spec.ts`
Expected: all pass. A type error names a field that differs from the contract: correct the type, never cast.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-client.spec.ts frontend/src/app/workspaces/analytics/tabs/partials.fixture.ts
git commit -m "feat(v283): client models for the new Analytics bodies"
```
