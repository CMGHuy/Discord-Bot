# v259 Plan B — Part 4b: rows, the baseline-versus-gated join, Stage −1 counts and re-pricing

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.3, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

Part 4 would pass 1500 lines with its last task, so that task lives here.
**V259B-13** creates `scripts/backtest/intraday_trend_stats.py`. It turns
replay alerts into rows and joins baseline and gated runs on (ticker, strategy,
horizon, direction, D). It splits the result into removed, delayed, unchanged
and added, and gives the Stage −1 counts with the `refused:zero-diff` token,
the paired re-pricing of delayed trades, and the long and short arm
populations (§ 4.3, § 4.5 items 4 and 6). Part 5 builds the clauses and strata
on it.

### Task V259B-13: Rows, pairing join, removed/delayed, Stage −1 counts, re-pricing

**Model:** opus — the removed/delayed split decides which trades clause 6 reads and which are re-priced; a wrong join silently moves trades between the two and changes the verdict.

**Files:**
- Create: `scripts/backtest/intraday_trend_stats.py`
- Create: `tests/backtest_scripts/test_intraday_trend_pairs.py`

**Interfaces:**
- Consumes (V259B-5, V259B-7): `ReplayAlert` with `issued_at`, `exit_at`, `r_net`, and `arm_trade()` (hourly key = issue time, R = `r_net` when not None). Existing: `acceptance.ArmTrade`, `arms.confluence_engine.SKIPPED` (`("not_triggered", "no_trade")`), `scan_replay.LANE_BASE` (`"base"`) / `LANE_EXTRA` (`"short_universe"`), `arms.pairing.index_by_key`.
- Produces (index § Contracts, final): `alert_row(alert, *, run_tag) -> dict`, `join_key(row) -> tuple`, `classify_pairs(baseline_rows, gated_rows) -> {"removed", "delayed", "unchanged", "added"}`, `stage_minus1(baseline_rows, gated_rows) -> dict`, `repricing(delayed) -> {"n", "mean_delta_r", "deltas", "unpriced"}`, `to_trades(rows) -> list[ArmTrade]`, `arm_rows(rows, arm) -> list`. Constants part 5 uses: `ZERO_DIFF` (`"refused:zero-diff"`), `REACHABLE` (`"REACHABLE"`), `ARMS` (`("long", "short")`).

The rules (spec § 4.3 Stage −1, clause 6; § 4.5 items 4 and 6; Global Constraints "Pairing", "Arms are separate runs"):
- **A row** is `dataclasses.asdict(alert)` plus `"run"` and `"r_basis": "net"`, numpy scalars as plain numbers: the dict V259B-12b's `build` writes.
- **The join** is on `(ticker, strategy, horizon_key, direction, decision_date)`, never on the issue time, which the gate moves. Inside one key both runs are sorted by `issued_at` and paired in that order. A ticker can re-issue the same day after an exit, so one key can hold several rows per run.
- **Each pair is one of:**
  - **unchanged**: same `issued_at` and same entry (to 6 decimals);
  - **delayed**: gated `issued_at` later, at any entry (spec § 4.5 item 4 as clarified 2026-12-03: a limit at an S/R level is usually re-issued at the same price, and a held-then-issued trade is never "in the baseline only", so it must not reach clause 6 as removed);
  - any other pair (an earlier gated issue, or the same scan with another entry) comes from lane state, not the gate's hold. Its baseline row counts as **removed** and its gated row as **added**.

  Unpaired baseline rows are **removed**; unpaired gated rows are **added**.
- **Stage −1:** the four counts, and `status` `refused:zero-diff` when removed, delayed and added are all zero, else `REACHABLE`. It reads no outcome.
- **Re-pricing:** ΔR = gated `r_net` − baseline `r_net` per delayed pair. A pair where either side never filled (`r_net` None) is counted in `unpriced` and left out of the mean.
- **Trades:** `to_trades` drops `SKIPPED` outcomes and builds exactly what `ReplayAlert.arm_trade()` builds. Its key is the issue time, so `index_by_key` never sees a duplicate, and its R is `r_net` when present.
- **Arms:** `long` = base-lane bullish rows; `short` = base-lane bearish rows plus every `short_universe` row (partner, 2026-12-02).

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_intraday_trend_pairs.py`:

```python
"""V259B-13: rows, the baseline-versus-gated join, removed/delayed/unchanged/added,
the Stage -1 counts, paired re-pricing and the two arm populations."""
import json

import numpy as np
import pytest

import intraday_trend_stats as its        # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
from swingbot.core.backtesting.arms.pairing import index_by_key
from swingbot.core.scanning import scan_replay

D = "2021-03-04"


def _row(issued="10:30", entry=100.0, *, ticker="AAA", lane="base", direction="bullish",
         outcome="win", r=1.0, r_net=0.8):
    return {"lane": lane, "ticker": ticker, "direction": direction, "source": "confluence",
            "mode": None, "decision_date": D, "horizon_key": "4w", "strategy": "confluence",
            "entry": entry, "stop": entry - 1.0, "target": entry + 3.0, "planned_rr": 3.0,
            "outcome": outcome, "r_multiple": r, "exit_date": D, "issued_at": f"{D}T{issued}",
            "exit_at": f"{D}T15:00", "r_net": r_net, "run": "t", "r_basis": "net"}


def _alert(**kw):
    fields = dict(lane="base", ticker="AAA", direction="bearish", source="confluence", mode=None,
                  decision_date=D, horizon_key="3m", strategy="confluence", entry=np.float64(50.25),
                  stop=51.0, target=48.0, planned_rr=3.0, outcome="loss", r_multiple=-1.0,
                  exit_date=D, issued_at=f"{D}T11:30", exit_at=f"{D}T14:15", r_net=-1.07)
    fields.update(kw)
    return scan_replay.ReplayAlert(**fields)


def _pairs(base, gated):
    return its.classify_pairs(base, gated)


def test_an_alert_row_is_every_field_plus_the_run_and_the_net_basis():
    row = its.alert_row(_alert(), run_tag="short-base-x")
    assert set(row) == set(scan_replay.ReplayAlert.__dataclass_fields__) | {"run", "r_basis"}
    assert (row["run"], row["r_basis"]) == ("short-base-x", "net")
    assert (row["issued_at"], row["exit_at"], row["r_net"]) == (f"{D}T11:30", f"{D}T14:15", -1.07)
    assert type(row["entry"]) is float and json.loads(json.dumps(row)) == row


def test_the_join_key_ignores_the_issue_time():
    assert its.join_key(_row("10:30")) == its.join_key(_row("13:30")) == \
        ("AAA", "confluence", "4w", "bullish", D)


def test_the_same_issue_at_the_same_entry_is_unchanged():
    out = _pairs([_row()], [_row()])
    assert out == {"removed": [], "delayed": [], "unchanged": [_row()], "added": []}


def test_a_baseline_only_trade_is_removed_and_a_gated_only_trade_is_added():
    out = _pairs([_row(ticker="AAA")], [_row(ticker="BBB")])
    assert out["removed"] == [_row(ticker="AAA")] and out["added"] == [_row(ticker="BBB")]
    assert out["delayed"] == [] and out["unchanged"] == []


def test_a_later_issue_on_a_different_entry_is_delayed():
    base, gated = _row("10:30", 100.0), _row("13:30", 101.5)
    assert _pairs([base], [gated])["delayed"] == [(base, gated)]


def test_a_later_issue_at_the_same_entry_is_delayed_not_removed():
    base, gated = _row("10:30", 100.0), _row("13:30", 100.0)
    out = _pairs([base], [gated])
    assert out["delayed"] == [(base, gated)] and out["removed"] == [] and out["added"] == []


def test_the_same_scan_with_another_entry_is_removed_and_added():
    gated = _row("10:30", 101.5)
    out = _pairs([_row("10:30", 100.0)], [gated])
    assert out["removed"] == [_row("10:30", 100.0)] and out["added"] == [gated]
    assert out["delayed"] == [] and out["unchanged"] == []


def test_an_earlier_gated_issue_is_not_a_delay():
    out = _pairs([_row("13:30", 100.0)], [_row("10:30", 99.0)])
    assert out["removed"] == [_row("13:30", 100.0)] and out["added"] == [_row("10:30", 99.0)]


def test_reissues_pair_in_issue_order_whatever_the_input_order():
    first, again, held = _row("10:30", 100.0), _row("14:30", 104.0), _row("13:30", 102.0)
    out = _pairs([again, first], [held])
    assert out["delayed"] == [(first, held)] and out["removed"] == [again]


def test_stage_minus1_counts_and_refuses_zero_diff():
    rows = [_row(), _row(ticker="BBB")]
    assert its.stage_minus1(rows, [dict(r) for r in rows]) == {
        "removed": 0, "delayed": 0, "unchanged": 2, "added": 0, "status": "refused:zero-diff"}
    assert its.stage_minus1([], [])["status"] == its.ZERO_DIFF
    moved = its.stage_minus1(rows, [_row("13:30", 101.0)])
    assert moved == {"removed": 1, "delayed": 1, "unchanged": 0, "added": 0, "status": its.REACHABLE}


def test_repricing_is_gated_minus_baseline_net_r_per_pair():
    delayed = [(_row(r_net=0.8), _row("13:30", 101.0, r_net=0.3)),
               (_row(r_net=0.2), _row("14:30", 102.0, r_net=1.2)),
               (_row(r_net=0.5), _row("15:30", 103.0, outcome="not_triggered", r_net=None))]
    assert its.repricing(delayed) == {"n": 2, "mean_delta_r": 0.25, "deltas": [-0.5, 1.0], "unpriced": 1}
    assert its.repricing([]) == {"n": 0, "mean_delta_r": None, "deltas": [], "unpriced": 0}


def test_trades_are_keyed_by_issue_time_book_net_r_and_drop_unfilled():
    rows = [_row("10:30", r_net=0.8), _row("13:30", 101.0, r_net=-1.1),
            _row("14:30", 102.0, outcome="not_triggered", r=0.0, r_net=None),
            _row("15:30", 103.0, outcome="timeout", r=0.4, r_net=None)]
    trades = its.to_trades(rows)
    assert [t.entry_date for t in trades] == [f"{D}T10:30", f"{D}T13:30", f"{D}T15:30"]
    assert [t.r_multiple for t in trades] == [0.8, -1.1, 0.4]
    assert len(index_by_key(trades)) == 3                       # a same-day re-issue is no duplicate


def test_a_row_trades_exactly_as_its_replay_alert_does():
    alert = _alert()
    assert its.to_trades([its.alert_row(alert, run_tag="t")]) == [alert.arm_trade()]


def test_the_long_arm_is_base_bullish_and_the_short_arm_pools_both_lanes():
    up, down = _row(direction="bullish"), _row(direction="bearish")
    extra = _row(lane=scan_replay.LANE_EXTRA, direction="bearish", ticker="ZZZ")
    rows = [up, down, extra]
    assert its.arm_rows(rows, "long") == [up]
    assert its.arm_rows(rows, "short") == [down, extra]
    with pytest.raises(ValueError, match="arm"):
        its.arm_rows(rows, "both")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_pairs.py`
Expected: collection error, `ModuleNotFoundError: No module named 'intraday_trend_stats'`.

- [ ] **Step 3: Write the rows and pairing module**

Create `scripts/backtest/intraday_trend_stats.py`:

```python
"""v259 Plan B: the shot's statistics over hourly replay rows.

A row is one hourly ReplayAlert as a JSON dict (``alert_row``): every field, plus
the run tag and ``r_basis`` "net". Baseline and gated runs are joined on (ticker,
strategy, horizon_key, direction, decision_date), never on the issue time, which
the gate moves (spec § 4.5 item 4). Removed trades feed clause 6; delayed trades
are re-priced in pairs, never read as a subset (spec § 4.3).
"""
from __future__ import annotations

import dataclasses
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.backtesting.acceptance import ArmTrade  # noqa: E402
from swingbot.core.backtesting.arms.confluence_engine import SKIPPED  # noqa: E402
from swingbot.core.scanning.scan_replay import LANE_BASE, LANE_EXTRA  # noqa: E402

ZERO_DIFF = "refused:zero-diff"
REACHABLE = "REACHABLE"
ARMS = ("long", "short")
_KINDS = ("removed", "delayed", "unchanged", "added")
_ARM_FILTERS = {
    "long": lambda row: row["lane"] == LANE_BASE and row["direction"] == "bullish",
    "short": lambda row: row["lane"] == LANE_EXTRA or (row["lane"] == LANE_BASE
                                                      and row["direction"] == "bearish"),
}


def _plain(value):
    """numpy scalars from the replay as plain JSON numbers."""
    item = getattr(value, "item", None)
    if item is None:
        raise TypeError(f"not JSON-able: {value!r}")
    return item()


def alert_row(alert, *, run_tag: str) -> dict:
    """One replay alert as the JSON row every stage reads (measure_intraday_trend writes it)."""
    return json.loads(json.dumps({**dataclasses.asdict(alert), "run": run_tag, "r_basis": "net"},
                                 default=_plain))


def join_key(row) -> tuple:
    return (row["ticker"], row["strategy"], row["horizon_key"], row["direction"], row["decision_date"])


def _issued(row) -> str:
    return row.get("issued_at") or row["decision_date"]


def _by_key(rows) -> dict:
    grouped = defaultdict(list)
    for row in rows:
        grouped[join_key(row)].append(row)
    return {key: sorted(group, key=_issued) for key, group in grouped.items()}


def _pair_kind(base, gated) -> str:
    same_entry = round(gated["entry"], 6) == round(base["entry"], 6)
    if _issued(gated) == _issued(base) and same_entry:
        return "unchanged"
    if _issued(gated) > _issued(base):
        return "delayed"
    return "other"


def _classify_key(base: list, gated: list, out: dict) -> None:
    for b, g in zip(base, gated):
        kind = _pair_kind(b, g)
        if kind == "unchanged":
            out["unchanged"].append(b)
        elif kind == "delayed":
            out["delayed"].append((b, g))
        else:
            out["removed"].append(b)
            out["added"].append(g)
    out["removed"].extend(base[len(gated):])
    out["added"].extend(gated[len(base):])


def classify_pairs(baseline_rows, gated_rows) -> dict:
    """Removed (baseline only), delayed (later issue, any entry), unchanged, added."""
    out = {kind: [] for kind in _KINDS}
    base, gated = _by_key(baseline_rows), _by_key(gated_rows)
    for key in sorted(base.keys() | gated.keys(), key=repr):
        _classify_key(base.get(key, []), gated.get(key, []), out)
    return out


def stage_minus1(baseline_rows, gated_rows) -> dict:
    """Stage -1 reachability: the four counts; refused when the gate moved nothing."""
    pairs = classify_pairs(baseline_rows, gated_rows)
    counts = {kind: len(pairs[kind]) for kind in _KINDS}
    moved = counts["removed"] + counts["delayed"] + counts["added"]
    return {**counts, "status": REACHABLE if moved else ZERO_DIFF}


def repricing(delayed) -> dict:
    """Paired ΔR (gated r_net - baseline r_net) per delayed trade; unfilled pairs are unpriced."""
    deltas = [round(g["r_net"] - b["r_net"], 6) for b, g in delayed
              if b.get("r_net") is not None and g.get("r_net") is not None]
    return {"n": len(deltas), "mean_delta_r": round(fmean(deltas), 6) if deltas else None,
            "deltas": deltas, "unpriced": len(delayed) - len(deltas)}


def to_trades(rows) -> list[ArmTrade]:
    """Filled rows as ArmTrade, exactly as ReplayAlert.arm_trade() builds them."""
    return [ArmTrade(ticker=r["ticker"], strategy=r["strategy"], horizon_key=r["horizon_key"],
                     entry_date=_issued(r), outcome=r["outcome"],
                     r_multiple=r["r_net"] if r.get("r_net") is not None else r["r_multiple"],
                     planned_rr=r["planned_rr"], source=r["source"], direction=r["direction"])
            for r in rows if r["outcome"] not in SKIPPED]


def arm_rows(rows, arm: str) -> list:
    """long: base-lane bullish rows; short: base-lane bearish rows plus the extra lane."""
    if arm not in _ARM_FILTERS:
        raise ValueError(f"unknown arm {arm!r}; expected one of {ARMS}")
    keep = _ARM_FILTERS[arm]
    return [row for row in rows if keep(row)]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_pairs.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/intraday_trend_stats.py`
Expected: the gate passes (`_classify_key` 4, `_pair_kind` 5); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/intraday_trend_stats.py tests/backtest_scripts/test_intraday_trend_pairs.py
git commit -m "feat(v259): intraday trend shot rows, baseline-vs-gated join, Stage -1 counts and re-pricing (V259B-13)"
```
