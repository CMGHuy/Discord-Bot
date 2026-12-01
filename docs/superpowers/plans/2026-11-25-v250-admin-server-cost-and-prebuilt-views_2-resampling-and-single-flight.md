# v250 — Part 2: vectorised resampling, single-flight and the Phase A after-profile

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md)
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md): Goal, Global Constraints, Parallelisation, the task ledger and the Handoff decisions live there and bind every task below.

Tasks: V250-4 (a vectorised week-cluster bootstrap beside the old one; cancel-precision switches to it), V250-5 (variance-band's outer resamples and ExpR interval, with deterministic tests; its distribution checks, spec gate and draw ladder are V250-5b in Part 2b), V250-6 (single-flight around every analytics body build; its review amendment's fix is V250-6b in Part 2c), V250-7 (the Phase A after-profile on production).

V250-4..V250-6 run in the plan's worktree (`.claude/worktrees/<plan worktree>`), never the main tree; every command is run from that worktree's root. V250-7 runs after the controller has merged V250-1..V250-6b to `main`, pushed, watched CI to green and deployed Phase A (index Handoff 3, partner confirmed 2026-11-26): it only measures production and edits the spec.

Numbers quoted under **Why** come from a prototype run on 2026-11-26 against `main` (`48ca87c6`), in a scratch directory; they tell the implementer what the tests should see, not what to assert beyond the code below.

# Phase A — resampling and single-flight

### Task V250-4: Vectorised week-cluster bootstrap beside the old one; cancel-precision switches

**Model:** opus — numerical rewrite whose draws must match a pre-registration-grade function pick for pick, judged by tolerance against the old loop.

**Files:**
- Modify: `swingbot/core/backtesting/instrument/stats.py` (two functions added; `week_cluster_bootstrap` untouched)
- Modify: `swingbot/core/analytics/cancel_precision.py` (import, docstring, `_week_columns`, `_precision_stat`, `_net_stat`, `_interval`)
- Create: `tests/backtesting/test_week_bootstrap_pin.py`
- Create: `tests/analytics/frozen_book_v250.py`
- Create: `tests/analytics/test_week_bootstrap_sums.py`
- Create: `tests/analytics/test_cancel_precision_resampling.py`

**Interfaces:**
- Consumes (all exist on `main`): `stats.week_cluster_bootstrap`, `group_by_week`, `WEEK_BOOTSTRAP_*`; `cancel_precision._weeks`, `_scored`, `_cards`, `_splits`, `figure`, `CI_PCT`, `REASONS`; `cancel_rows.CancelRow`, `OTHER`; `cancel_replay.Replay`; `LEGACY_HORIZONS`.
- Produces (names final):
  - `stats.week_cluster_bootstrap_sums(week_sums: np.ndarray, statistic: Callable[[np.ndarray], np.ndarray], *, n_resamples: int = WEEK_BOOTSTRAP_RESAMPLES, seed: int = WEEK_BOOTSTRAP_SEED) -> np.ndarray` — rows are sorted ISO weeks, columns per-week sums; `statistic` maps `(n_resamples, k)` totals to `(n_resamples,)`; NaN marks a dropped draw.
  - `stats.week_sums(items, columns: Callable[[Any], tuple[float, ...]]) -> np.ndarray` — `(0, 0)` for no items.
  - `tests/analytics/frozen_book_v250.py`: `frozen_cancel_rows() -> list[CancelRow]` (V250-5 appends `frozen_closed_book() -> list[dict]`, its only consumer), `old_loop_spread(fn: Callable[[int], Sequence[float]], seeds=(1, 2, 3, 4, 5)) -> list[float]` (per-edge max minus min), `allowed_shift(spread: float, width: float) -> float`, `edge_misses(new, ref, spreads, widths) -> list[int]`, `OLD_LOOP_SEEDS`.

Why: spec § A3, § B7.3. `figure()` runs two 10,000-draw Python-loop bootstraps, about 20 calls per payload. The old function serves closed pre-registrations, so it is pinned; the new one draws its pick matrix and sums week columns in one matrix product (Handoff 4). Prototype (2026-11-26, `main` 48ca87c6): new intervals **equal** to the old on the frozen rows, `figure()` 0.29 s to 0.016 s. Each call owns its `Generator` (spec § B6).

- [ ] **Step 1: Sync the local replica**

Run `/replicate-prod-db` (Step 10's goldens seed the stores in the shared `swing-db` container; `.env` credentials never printed).

- [ ] **Step 2: Pin the old bootstrap's draws (passes on the unchanged tree)**

Create `tests/backtesting/test_week_bootstrap_pin.py`:

```python
"""v250 V250-4 (spec § B7.3): week_cluster_bootstrap's draws are pinned; about twenty
closed pre-registrations depend on them. v250 never edits it; this fails if anyone does."""
import datetime as dt
import hashlib
from typing import NamedTuple

from swingbot.core.backtesting.instrument import stats


class _Item(NamedTuple):
    entry_date: str
    r: float


def _arm(step: int, offset: int, n: int) -> list[_Item]:
    start = dt.date(2026, 1, 5)
    return [_Item((start + dt.timedelta(days=offset + step * i)).isoformat(),
                  round(((i * 7) % 11 - 4) / 2, 2)) for i in range(n)]


def _mean_diff(baseline, component):
    if not baseline or not component:
        return None
    return (sum(t.r for t in component) / len(component)
            - sum(t.r for t in baseline) / len(baseline))


def _draws(seed: int = 42):
    return stats.week_cluster_bootstrap(_arm(2, 0, 70), _arm(3, 1, 47), _mean_diff,
                                        n_resamples=500, seed=seed)


def test_the_paired_draws_are_pinned_bit_for_bit():
    draws = _draws()
    assert draws.size == 500
    assert [float(v) for v in draws[:3]] == [-0.104927536231884, 0.014583333333333393,
                                             -0.19492635024549917]
    assert hashlib.sha256(draws.tobytes()).hexdigest() == (
        "8baabd920897ab2a9df0f53f628ca5fee51cd6d3770316cb204be05cef85b557")


def test_the_seed_still_moves_the_draws():
    assert hashlib.sha256(_draws(43).tobytes()).hexdigest().startswith("b7fde0e8")
```

Run: `python scripts/dev/testrun.py file tests/backtesting/test_week_bootstrap_pin.py`
Expected: PASS (values computed from today's function). A failure before any edit is `BLOCKED:` with the actual values.

- [ ] **Step 3: Write the frozen books and the tolerance helpers**

Create `tests/analytics/frozen_book_v250.py`:

```python
"""v250 V250-4/V250-5: frozen books for the resampling rewrite and the spec § B6 tolerance
(a band edge may move from the old loop's same-seed value by the five-seed spread or
max(0.01 R, 2 % of width), whichever is wider). Deterministic."""
from __future__ import annotations

import datetime as dt
from typing import Callable, Sequence

from swingbot.core.analytics.cancel_replay import Replay
from swingbot.core.analytics.cancel_rows import OTHER, REASONS, CancelRow
from swingbot.core.market.strategy_types import LEGACY_HORIZONS

OLD_LOOP_SEEDS = (1, 2, 3, 4, 5)
_OUTCOMES = ("right", "wrong", "right", "unresolved", "right", "wrong",
             "untriggered_after_cancel")


def _replay(i: int, day: dt.date) -> Replay:
    outcome = _OUTCOMES[i % len(_OUTCOMES)]
    r = {"right": -1.0, "wrong": round(1.2 + (i % 5) * 0.35, 2),
         "unresolved": round((i % 7 - 3) * 0.2, 2)}.get(outcome)
    return Replay(outcome=outcome, r=r, tie=i % 11 == 0, touch_day=day,
                  exit_day=day + dt.timedelta(days=3), until=day + dt.timedelta(days=10),
                  elapsed=True)


def frozen_cancel_rows() -> list[CancelRow]:
    """150 cancel rows, ~45 ISO weeks, cycling every reason/origin/direction/horizon/model."""
    rows, start = [], dt.date(2026, 1, 5)
    for i in range(150):
        day = start + dt.timedelta(days=i * 2 + i % 3)
        rows.append(CancelRow(
            plan_id=f"p{i:03d}", ticker=("AAPL", "MSFT", "NVDA", "SPY")[i % 4],
            strategy=("Fibonacci", "RSI", "Support/Resistance")[i % 3],
            horizon_key=LEGACY_HORIZONS[i % len(LEGACY_HORIZONS)],
            direction="short" if i % 2 == 1 and i % 5 == 0 else "long",
            origin="next_session" if i % 4 == 3 else "regular",
            reason=(REASONS + (OTHER,))[i % 4], raw_reason="x", cancel_day=day,
            entry_model="cancel_fill" if i % 6 == 5 else "trigger", entry_source=None,
            entry=100.0, stop=95.0, tp1=110.0, badge=None, stop_ceiling_pct=None,
            cap_size_pct=None, replay=_replay(i, day),
            excluded="no_bars" if i % 13 == 12 else None))
    return rows


def old_loop_spread(fn: Callable[[int], Sequence[float]],
                    seeds: Sequence[int] = OLD_LOOP_SEEDS) -> list[float]:
    """Per edge, max minus min of ``fn(seed)`` over ``seeds`` (the old loop's noise)."""
    runs = [list(fn(seed)) for seed in seeds]
    return [max(values) - min(values) for values in zip(*runs)]


def allowed_shift(spread: float, width: float) -> float:
    """Spec § B6: the five-seed spread or max(0.01 R, 2 % of the band width), whichever is wider."""
    return max(spread, 0.01, 0.02 * abs(width))


def edge_misses(new: Sequence[float], ref: Sequence[float], spreads: Sequence[float],
                widths: Sequence[float]) -> list[int]:
    return [i for i, (n, r, s, w) in enumerate(zip(new, ref, spreads, widths))
            if abs(n - r) > allowed_shift(s, w) + 1e-9]
```

- [ ] **Step 4: Write the failing tests for the new function**

Create `tests/analytics/test_week_bootstrap_sums.py`:

```python
"""v250 V250-4: week_cluster_bootstrap_sums draws week_cluster_bootstrap's pick matrix,
vectorised over per-week column sums (index Handoff 4)."""
import datetime as dt
from typing import NamedTuple

import numpy as np

from swingbot.core.backtesting.instrument import stats


class _Item(NamedTuple):
    entry_date: str
    r: float
    w: int = 1


def _items(n: int = 47, step: int = 3, offset: int = 1) -> list[_Item]:
    start = dt.date(2026, 1, 5)
    return [_Item((start + dt.timedelta(days=offset + step * i)).isoformat(),
                  round(((i * 7) % 11 - 4) / 2, 2)) for i in range(n)]


def _old_mean(_baseline, draw):
    return sum(t.r for t in draw) / len(draw) if draw else None


def _mean_of(totals):
    return totals[:, 1] / totals[:, 0]


def _new(items, n=2000, seed=stats.WEEK_BOOTSTRAP_SEED):
    return stats.week_cluster_bootstrap_sums(stats.week_sums(items, lambda t: (1.0, t.r)),
                                             _mean_of, n_resamples=n, seed=seed)


def test_same_seed_draws_the_same_weeks_as_the_old_loop():
    old = stats.week_cluster_bootstrap([], _items(), _old_mean, n_resamples=2000)
    new = _new(_items())
    assert new.shape == old.shape == (2000,)
    np.testing.assert_allclose(new, old, rtol=0, atol=1e-12)


def test_undefined_draws_are_dropped_like_the_old_none():
    start = dt.date(2026, 1, 5)
    items = [_Item((start + dt.timedelta(days=7 * i)).isoformat(), 1.0 + i, w=int(i % 3 == 0))
             for i in range(6)]

    def old_stat(_baseline, draw):
        weight = sum(t.w for t in draw)
        return sum(t.w * t.r for t in draw) / weight if weight else None

    old = stats.week_cluster_bootstrap([], items, old_stat, n_resamples=3000)
    new = stats.week_cluster_bootstrap_sums(stats.week_sums(items, lambda t: (t.w, t.w * t.r)),
                                            _mean_of, n_resamples=3000)
    assert 0 < new.size < 3000 and not np.isnan(new).any()
    np.testing.assert_allclose(new, old, rtol=0, atol=1e-12)


def test_no_items_means_no_draws():
    assert stats.week_sums([], lambda t: (1.0, t.r)).shape == (0, 0)
    assert stats.week_cluster_bootstrap_sums(np.empty((0, 0)), _mean_of).size == 0


def test_week_sums_rows_are_sorted_weeks_and_columns_are_sums():
    items = [_Item("2026-01-14", 2.0), _Item("2026-01-05", 1.0), _Item("2026-01-07", -0.5)]
    np.testing.assert_array_equal(stats.week_sums(items, lambda t: (1.0, t.r)),
                                  [[2.0, 0.5], [1.0, 2.0]])


def test_same_seed_twice_is_identical_and_the_seed_matters():
    np.testing.assert_array_equal(_new(_items()), _new(_items()))
    assert not np.array_equal(_new(_items()), _new(_items(), seed=7))


def test_each_call_owns_its_generator():
    np.random.seed(0)
    expected = np.random.rand()
    np.random.seed(0)
    _new(_items())
    assert np.random.rand() == expected
```

- [ ] **Step 5: Write the failing cancel-precision tests**

Create `tests/analytics/test_cancel_precision_resampling.py`:

```python
"""v250 V250-4 (spec § A3, § B6): cancel-precision on the vectorised bootstrap. Sample
statistics exact on headline, cards and splits (baseline: the V250-1 golden); band edges
within the spec tolerance of the old loop."""
import numpy as np

from swingbot.core.analytics import cancel_precision as cp
from swingbot.core.backtesting.instrument import stats
from tests.analytics.frozen_book_v250 import edge_misses, frozen_cancel_rows, old_loop_spread

_CI = ("precision_ci", "net_r_ci")


def _old_precision(_baseline, draw):
    decided = sum(w.right + w.wrong for w in draw)
    return sum(w.right for w in draw) / decided if decided else None


def _old_net(_baseline, draw):
    return sum(w.net for w in draw)


def _old_interval(weeks, statistic, digits, *, seed=stats.WEEK_BOOTSTRAP_SEED):
    """The pre-v250 _interval: week_cluster_bootstrap's Python loop over _Week lists."""
    if not weeks:
        return None
    old_stat = _old_precision if statistic is cp._precision_stat else _old_net
    draws = stats.week_cluster_bootstrap([], weeks, old_stat, seed=seed)
    if draws.size == 0:
        return None
    lo, hi = np.percentile(draws, cp.CI_PCT)
    return [round(float(lo), digits), round(float(hi), digits)]


def _pooled(rows):
    return [r for r in rows if r.entry_model == "trigger" and r.reason in cp.REASONS]


def _figures(rows) -> dict:
    """Every figure() precision_payload computes from these rows, bar the baseline."""
    trigger = [r for r in rows if r.entry_model == "trigger"]
    pooled = _pooled(rows)
    out = {"all": cp.figure(pooled),
           "without_risk_cap": cp.figure([r for r in pooled if r.reason != "risk_cap"])}
    out.update({f"card:{k}": v for k, v in cp._cards(trigger, rows).items()})
    out.update({f"split:{s}:{k}": v for s, block in cp._splits(pooled).items()
                for k, v in block.items()})
    return out


def _without_ci(figure: dict) -> dict:
    return {k: v for k, v in figure.items() if k not in _CI}


def test_sample_statistics_exact_and_band_edges_within_tolerance(monkeypatch):
    """Spread 0 leaves max(0.01, 2 % of width): stricter than the spec, so passing it passes."""
    rows = frozen_cancel_rows()
    new = _figures(rows)
    monkeypatch.setattr(cp, "_interval", _old_interval)
    old = _figures(rows)
    assert new.keys() == old.keys() and len(new) >= 10
    for name in new:
        assert _without_ci(new[name]) == _without_ci(old[name]), name
        for key in _CI:
            ref = old[name][key]
            if ref is None:
                assert new[name][key] is None, (name, key)
                continue
            width = ref[1] - ref[0]
            assert edge_misses(new[name][key], ref, [0.0, 0.0], [width, width]) == [], (name, key)


def test_headline_edges_against_five_old_loop_seeds():
    weeks = cp._weeks(cp._scored(_pooled(frozen_cancel_rows())))
    assert len(weeks) >= 20
    for statistic, digits in ((cp._precision_stat, 4), (cp._net_stat, 2)):
        ref = _old_interval(weeks, statistic, digits)
        spread = old_loop_spread(lambda seed: _old_interval(weeks, statistic, digits, seed=seed))
        new = cp._interval(weeks, statistic, digits)
        assert new == ref, "same pick matrix: index Handoff 4"
        assert edge_misses(new, ref, spread, [ref[1] - ref[0]] * 2) == []


def test_a_draw_that_decided_nothing_is_dropped():
    values = cp._precision_stat(np.array([[0.0, 0.0, 0.0], [3.0, 1.0, 2.0]]))
    assert np.isnan(values[0]) and values[1] == 0.75
    assert cp._net_stat(np.array([[1.0, 2.0, -0.5]])).tolist() == [-0.5]
    assert cp._interval([], cp._net_stat, 2) is None
```

- [ ] **Step 6: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_week_bootstrap_sums.py tests/analytics/test_cancel_precision_resampling.py -n 0 -q`
Expected: FAIL — `AttributeError` (`week_sums`, `week_cluster_bootstrap_sums`); `TypeError` from the old two-argument `_precision_stat`.

- [ ] **Step 7: Implement the new function**

In `stats.py` add `from typing import Any, Callable` after `from pathlib import Path`; insert after `week_cluster_bootstrap` (it and `_draw` stay byte-identical):

```python
def week_sums(items, columns: Callable[[Any], tuple[float, ...]]) -> np.ndarray:
    """Per-ISO-week column sums of ``items`` (grouped as ``group_by_week`` does):
    one row per week in sorted week order, one column per value ``columns``
    returns for an item. ``(0, 0)`` when there are no items."""
    by_week = group_by_week(items)
    weeks = sorted(by_week)
    if not weeks:
        return np.empty((0, 0))
    rows = [[sum(values) for values in zip(*(columns(item) for item in by_week[week]))]
            for week in weeks]
    return np.asarray(rows, dtype=float)


def week_cluster_bootstrap_sums(week_sums: np.ndarray,
                                statistic: Callable[[np.ndarray], np.ndarray], *,
                                n_resamples: int = WEEK_BOOTSTRAP_RESAMPLES,
                                seed: int = WEEK_BOOTSTRAP_SEED) -> np.ndarray:
    """v250: ``week_cluster_bootstrap``'s pick matrix (same seed, same weeks), vectorised
    for statistics of per-week sums. ``statistic`` maps the ``(n_resamples, k)`` totals
    ``counts @ week_sums`` to ``(n_resamples,)``; a NaN draw is dropped, never zero-filled.
    The old function is never edited (tests/backtesting/test_week_bootstrap_pin.py)."""
    sums = np.asarray(week_sums, dtype=float)
    n_weeks = sums.shape[0] if sums.ndim == 2 else 0
    if n_weeks == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, n_weeks, size=(n_resamples, n_weeks))
    flat = (np.arange(n_resamples)[:, None] * n_weeks + picks).ravel()
    counts = np.bincount(flat, minlength=n_resamples * n_weeks).reshape(n_resamples, n_weeks)
    with np.errstate(divide="ignore", invalid="ignore"):
        values = np.asarray(statistic(counts @ sums), dtype=float)
    return values[~np.isnan(values)]
```

- [ ] **Step 8: Switch cancel-precision**

In `cancel_precision.py`, in the module docstring's last sentence write `week_cluster_bootstrap_sums` (v250, same pick matrix) for `week_cluster_bootstrap`. Change the stats import to:

```python
from swingbot.core.backtesting.instrument.stats import (iso_week_key, week_cluster_bootstrap_sums,
                                                        week_sums)
```

Replace `_precision_stat`, `_net_stat` and `_interval` with:

```python
def _week_columns(week: _Week) -> tuple[float, float, float]:
    return (week.right, week.wrong, week.net)


def _precision_stat(totals: np.ndarray) -> np.ndarray:
    """right / (right + wrong) per draw; NaN (dropped) where a draw decided nothing."""
    decided = totals[:, 0] + totals[:, 1]
    return np.where(decided > 0, totals[:, 0] / np.where(decided > 0, decided, 1.0), np.nan)


def _net_stat(totals: np.ndarray) -> np.ndarray:
    return totals[:, 2]


def _interval(weeks: list[_Week], statistic, digits: int) -> list[float] | None:
    if not weeks:
        return None
    draws = week_cluster_bootstrap_sums(week_sums(weeks, _week_columns), statistic)
    if draws.size == 0:
        return None
    lo, hi = np.percentile(draws, CI_PCT)
    return [round(float(lo), digits), round(float(hi), digits)]
```

`figure()` keeps passing `_precision_stat` / `_net_stat`; nothing else changes (`git grep`: no other user of the replaced names).

- [ ] **Step 9: Run the new tests**

Run: `python -m pytest tests/analytics/test_week_bootstrap_sums.py tests/analytics/test_cancel_precision_resampling.py tests/backtesting/test_week_bootstrap_pin.py -n 0 -q`
Expected: PASS. If only the `new == ref` line fails (a rounding flip) while `edge_misses` holds, delete that line and say so in the commit. An `edge_misses` failure is a Step 7 bug, never grounds to loosen the tolerance.

- [ ] **Step 10: Prove nothing else moved**

Run: `python scripts/dev/testrun.py file tests/analytics/test_cancel_precision.py`
Run: `python scripts/dev/testrun.py file tests/backtesting/test_instrument_stats_bootstrap.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_cancel_precision.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Expected: PASS, `0 failed`, `0 xfailed` (CI pointers are masked by `BAND_EDGE_POINTERS`; a failing golden means the code is fixed, never the golden).

- [ ] **Step 11: Complexity gate**

Run: `python scripts/dev/complexity_gate.py` — Expected: pass.

- [ ] **Step 12: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add tests/backtesting/test_week_bootstrap_pin.py
git commit -m "test(v250): pin week_cluster_bootstrap's draws before its vectorised twin lands (V250-4)"
git add swingbot/core/backtesting/instrument/stats.py tests/analytics/test_week_bootstrap_sums.py
git commit -m "feat(v250): week_cluster_bootstrap_sums, the same pick matrix vectorised (V250-4)"
git add swingbot/core/analytics/cancel_precision.py tests/analytics/frozen_book_v250.py tests/analytics/test_cancel_precision_resampling.py
git commit -m "perf(v250): cancel-precision intervals on the vectorised week bootstrap (V250-4)"
```

### Task V250-5: Variance-band: vectorised outer resamples and ExpR interval

**Model:** opus — rewrites a nested Monte Carlo loop whose main draw must stay bit-identical and whose outer draws must keep the old loop's distribution.

**Files:**
- Modify: `swingbot/core/analytics/variance_band.py` (`OUTER_CHUNK`; `_lay_out` extracted from `sample_paths`; `_nested_picks`, `_chunk_p95s` new; `_outer_p95s` vectorised; `_mean_of` replaces `_mean_r`; `_expr_ci` on the new bootstrap)
- Modify: `tests/analytics/frozen_book_v250.py` (append `frozen_closed_book`; V250-5 and V250-5b are its only consumers)
- Create: `tests/analytics/test_variance_band_resampling.py`

**Interfaces:**
- Consumes: V250-4's `stats.week_cluster_bootstrap_sums`, `stats.week_sums`; existing `variance_band.{sample_paths, _week_picks, path_longest_runs, path_max_drawdowns, horizon_band, variance_band, pool_trades, _usable, close_days, week_blocks, _r_items, BAND_HORIZONS, OUTSIDE_PCT, EXPR_RESAMPLES, EXPR_CI_PCT}`.
- Produces: `OUTER_CHUNK = 25`; `_outer_p95s(blocks, h, outer, outer_paths, rng, *, chunk: int = OUTER_CHUNK) -> tuple[np.ndarray, np.ndarray]`; `_lay_out(lengths, starts, flat, picks, h) -> np.ndarray`; `_nested_picks(lengths, h, sets, n_paths, rng) -> np.ndarray`; `_chunk_p95s(lengths, starts, flat, h, size, outer_paths, rng)`; `frozen_closed_book(book_r: tuple[float, ...] = _BOOK_R) -> list[dict]`; in the test module `_FAST`, `_old_outer_p95s`, `_blocks()` (V250-5b appends to that file). Nothing outside this module calls the private names (`git grep` on `main`).

Why: spec § A3, § B7.2. `variance_band` is already numpy apart from `_outer_p95s` (200 iterations per horizon, each a 1,000-path `sample_paths`) and `_expr_ci` (a 10,000-iteration Python loop). Chunks of `OUTER_CHUNK` resampled week sets are drawn at once: an inner path of one set picks week indices uniformly from that set's row, which is the old distribution exactly; only the random stream differs. `horizon_band` still draws the main paths first from its own `default_rng(seed)`, and `sample_paths` keeps its body through `_lay_out`, so `p80`/`p95` and every non-band field stay byte-identical; only `p95_lo`/`p95_hi` and `expr.ci` (`BAND_EDGE_POINTERS`) may move. Prototype (2026-11-26, the frozen book below): whole band 3.71 s to 2.74 s locally (production is measured in V250-7); `expr.ci` equal to the old one.

**Review amendment (quant-engineer panel, 2026-11-30).** No flaw in the code, weak evidence; the partner chose "strengthen the tests" and kept the speed-up, the tolerance numbers and the pinned book. The task was split (20 KB cap): V250-5 builds the code with deterministic tests, V250-5b (part `_2b`) proves the distribution, runs the spec gate and the ladder.

1. The claim that "4 of 6 natural book variants" missed the five-seed rule recorded no variants, parameters or command and is withdrawn. V250-5b's `pass_rate()` measures the pinned book over 30 call-site seeds; its result goes in V250-5b's commit message. The tolerance test is the spec gate on one pinned book, not correctness evidence (V250-5b, V250-7).
2. Deterministic tests (Step 2 here): each `_nested_picks` row draws only from `sets[row // n_paths]` and covers `h`; the sets within a chunk differ and none is the unresampled book; for fixed picks `_lay_out` equals the picked `blocks[i]` concatenated; each chunk p95 equals the per-set computation on that set's rows. V250-5b replaces the mean-only distribution test with mean, sd, p10 and p90 of the outer p95s plus the reported edges' seed-to-seed spread, and requires it to reject two mutants: one week set shared by a chunk's draws, and no outer resampling.
3. The 2x/4x ladder (V250-5b): the raised `outer` reaches the new call in the tolerance test explicitly; reference and five-seed spread stay at `outer=200`; a raise also meets the 5 s CPU bound of `tests/analytics/test_variance_band_assembly.py:258`.
4. Deterministic (here) and distribution (V250-5b Step 3) checks pass before any rung; every rung's edges and misses go in V250-5b's commit message.
5. `expr.ci` gets an exact old-vs-new case on a book whose interval straddles zero; `ci` drives `not_positive`, the Discord caveat (`swingbot/commands/scanning/book_status.py:62`, the band computed at `:108`).
6. The `OUTER_CHUNK` comment says it is part of the random stream, frozen with the seed.

Checked on a scratch copy of the Step 4 code (2026-11-30): every test below passes; the straddle book gives `ci` [-0.012, 0.062] old and new with ExpR 0.025.

- [ ] **Step 1: Add the frozen closed book**

Append to `tests/analytics/frozen_book_v250.py` (it already imports `datetime as dt`). The default `book_r` is the pinned book; never change it:

```python
_BOOK_R = (2.0, 1.5, 0.5, 0.0, -0.3, -1.0, -1.0, -1.0, 1.0, -0.5, 3.0, -1.0)


def _closed(index: int, day: dt.date, r: float) -> dict:
    return {"id": f"f{index}", "ticker": "AAPL", "direction": "bullish",
            "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
            "status": "win" if r > 0 else ("loss" if r < 0 else "closed"),
            "closed_at": f"{day.isoformat()}T15:00:00+00:00",
            "plan_id": f"p{index}", "shares": 10.0, "horizon_key": "4w", "ledger": "main"}


def frozen_closed_book(book_r: tuple[float, ...] = _BOOK_R) -> list[dict]:
    """300 closed trades on 225 weekdays from Mon 2025-06-02 (45 ISO weeks): one trade a
    weekday, two on every third, R cycling through ``book_r``. Every trade has a plan_id,
    so variance_band pools "v2"."""
    out, day, weekday = [], dt.date(2025, 6, 2), 0
    while len(out) < 300:
        if day.weekday() < 5:
            for k in range(1 + (weekday % 3 == 0)):
                out.append(_closed(len(out), day, book_r[(weekday * 7 + k * 7) % len(book_r)]))
            weekday += 1
        day += dt.timedelta(days=1)
    return out
```

- [ ] **Step 2: Write the failing tests**

Create `tests/analytics/test_variance_band_resampling.py`:

```python
"""v250 V250-5 (spec § A3, § B6 Resampling): variance-band's outer resamples run in chunks
and its ExpR interval on week_cluster_bootstrap_sums. The main draw and every non-band
field stay byte-identical; each chunk resamples its own week sets (V250-5b adds the
distribution and mutation checks and the spec tolerance gate on the pinned book)."""
import copy

import numpy as np
import pytest

from swingbot.core.analytics import variance_band as vb
from swingbot.core.backtesting.instrument import stats
from tests.analytics.frozen_book_v250 import frozen_closed_book

_FAST = {"paths": 2000, "outer": 40, "outer_paths": 300}


def _old_sample_paths(blocks, h, n_paths, rng):
    """sample_paths before v250, verbatim."""
    lengths = np.array([len(block) for block in blocks])
    starts = np.cumsum(lengths) - lengths
    flat = np.concatenate(blocks)
    picks = vb._week_picks(lengths, h, n_paths, rng)
    pick_lens = lengths[picks]
    seg_lens = pick_lens.ravel()
    seg_offsets = np.cumsum(seg_lens) - seg_lens
    day_index = (np.repeat(starts[picks].ravel() - seg_offsets, seg_lens)
                 + np.arange(int(seg_lens.sum())))
    row_lens = pick_lens.sum(axis=1)
    row_starts = np.cumsum(row_lens) - row_lens
    take = row_starts[:, None] + np.arange(h)[None, :]
    return flat[day_index[take]]


def _old_outer_p95s(blocks, h, outer, outer_paths, rng):
    """_outer_p95s before v250, verbatim."""
    runs, drawdowns = [], []
    for _ in range(outer):
        picks = rng.integers(0, len(blocks), size=len(blocks))
        inner = vb.sample_paths([blocks[i] for i in picks], h, outer_paths, rng)
        runs.append(np.percentile(vb.path_longest_runs(inner), vb.OUTSIDE_PCT, method="higher"))
        drawdowns.append(np.percentile(vb.path_max_drawdowns(inner), vb.OUTSIDE_PCT))
    return np.asarray(runs), np.asarray(drawdowns)


def _old_mean_r(draw, _component=()):
    return sum(item.r for item in draw) / len(draw) if draw else None


def _old_expr_ci(pool):
    """_expr_ci before v250: week_cluster_bootstrap's Python loop."""
    draws = stats.week_cluster_bootstrap(vb._r_items(pool), (), _old_mean_r,
                                         n_resamples=vb.EXPR_RESAMPLES,
                                         seed=stats.WEEK_BOOTSTRAP_SEED)
    lo, hi = np.percentile(draws, vb.EXPR_CI_PCT)
    return [round(float(lo), 3), round(float(hi), 3)]


def _blocks():
    pool, _name = vb.pool_trades(vb._usable(frozen_closed_book()))
    return vb.week_blocks(vb.close_days(pool))


def _layout(blocks):
    lengths = np.array([len(block) for block in blocks])
    return lengths, np.cumsum(lengths) - lengths, np.concatenate(blocks)


def _strip_edges(band: dict) -> dict:
    band = copy.deepcopy(band)
    for horizon in band["horizons"]:
        for k in ("run", "drawdown"):
            del horizon[k]["p95_lo"], horizon[k]["p95_hi"]
    del band["expr"]["ci"]
    return band


def test_sample_paths_is_unchanged_by_the_refactor():
    blocks = _blocks()
    for h in vb.BAND_HORIZONS:
        new = vb.sample_paths(blocks, h, 500, np.random.default_rng(7))
        np.testing.assert_array_equal(new, _old_sample_paths(blocks, h, 500, np.random.default_rng(7)))


def test_everything_but_the_band_edges_is_byte_identical(monkeypatch):
    book = frozen_closed_book()
    new = vb.variance_band(book, **_FAST)
    monkeypatch.setattr(vb, "_outer_p95s", _old_outer_p95s)
    monkeypatch.setattr(vb, "_expr_ci", _old_expr_ci)
    old = vb.variance_band(book, **_FAST)
    assert new["status"] == "ok" and new["pool"] == "v2"
    assert _strip_edges(new) == _strip_edges(old)
    assert new["expr"]["ci"] == old["expr"]["ci"], "same pick matrix: index Handoff 4"


def test_expr_ci_is_exactly_old_on_a_book_whose_interval_straddles_zero():
    """ci drives not_positive and the Discord caveat (commands/scanning/book_status.py)."""
    book = frozen_closed_book((1.05, -1.0))
    pool, _name = vb.pool_trades(vb._usable(book))
    ci = vb._expr_ci(pool)
    assert ci == _old_expr_ci(pool) and ci[0] <= 0 <= ci[1], ci
    expr = vb.variance_band(book, **_FAST)["expr"]
    assert expr["value"] > 0 and expr["not_positive"] is True, expr


def test_nested_picks_stay_in_their_own_set_and_cover_h():
    lengths, _starts, _flat = _layout(_blocks())
    sets = np.random.default_rng(5).integers(0, len(lengths), size=(3, len(lengths)))
    for h in vb.BAND_HORIZONS:
        picks = vb._nested_picks(lengths, h, sets, 50, np.random.default_rng(h))
        assert picks.shape[0] == 150 and (lengths[picks].sum(axis=1) >= h).all()
        for row, pick in enumerate(picks):
            assert set(pick.tolist()) <= set(sets[row // 50].tolist()), row


def test_every_outer_draw_of_a_chunk_has_its_own_resampled_set(monkeypatch):
    seen, real = [], vb._nested_picks
    monkeypatch.setattr(vb, "_nested_picks", lambda lengths, h, sets, n, rng:
                        seen.append(sets) or real(lengths, h, sets, n, rng))
    vb._outer_p95s(_blocks(), 20, 30, 50, np.random.default_rng(1), chunk=25)
    assert [len(sets) for sets in seen] == [25, 5]
    for sets in seen:
        assert len({row.tobytes() for row in sets}) == len(sets), "a set is shared"
        assert not (sets == np.arange(sets.shape[1])).all(axis=1).any(), "a set is not resampled"


def test_lay_out_concatenates_the_picked_weeks():
    blocks = _blocks()
    picks = np.random.default_rng(9).integers(0, len(blocks), size=(20, 12))
    out = vb._lay_out(*_layout(blocks), picks, 20)
    for row, pick in zip(out, picks):
        np.testing.assert_array_equal(row, np.concatenate([blocks[i] for i in pick])[:20])


def test_each_chunk_p95_is_computed_on_its_own_sets_rows(monkeypatch):
    laid, real = [], vb._lay_out
    monkeypatch.setattr(vb, "_lay_out", lambda *args: laid.append(real(*args)) or laid[-1])
    runs, dds = vb._chunk_p95s(*_layout(_blocks()), 20, 4, 60, np.random.default_rng(2))
    for k in range(4):
        rows = laid[0][k * 60:(k + 1) * 60]
        assert runs[k] == np.percentile(vb.path_longest_runs(rows), vb.OUTSIDE_PCT, method="higher")
        assert dds[k] == np.percentile(vb.path_max_drawdowns(rows), vb.OUTSIDE_PCT)


def test_a_partial_last_chunk_and_a_repeat_seed():
    blocks = _blocks()
    runs, dds = vb._outer_p95s(blocks, 20, 30, 100, np.random.default_rng(3), chunk=25)
    assert runs.shape == dds.shape == (30,)
    again = vb._outer_p95s(blocks, 20, 30, 100, np.random.default_rng(3), chunk=25)
    np.testing.assert_array_equal(runs, again[0])
    np.testing.assert_array_equal(dds, again[1])


def test_the_band_leaves_the_global_generator_alone():
    np.random.seed(0)
    expected = np.random.rand()
    np.random.seed(0)
    vb.variance_band(frozen_closed_book(), **_FAST)
    assert np.random.rand() == expected
```

- [ ] **Step 3: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q`
Expected: FAIL — the four deterministic tests (`AttributeError`: no `_nested_picks`, `_lay_out` or `_chunk_p95s` yet) and `test_a_partial_last_chunk_and_a_repeat_seed` (`TypeError: unexpected keyword argument 'chunk'`). The byte-identity and straddle tests pass on the old code (old against old); they are the guards for Step 4.

- [ ] **Step 4: Implement**

In `swingbot/core/analytics/variance_band.py` add below `OUTER_PATHS = 1_000 ...`:

```python
OUTER_CHUNK = 25                  # v250: outer sets per vectorised batch; part of the random stream, frozen with the seed
```

Replace the body of `sample_paths` (signature and docstring unchanged) and add `_lay_out` above it:

```python
def _lay_out(lengths: np.ndarray, starts: np.ndarray, flat: np.ndarray,
             picks: np.ndarray, h: int) -> np.ndarray:
    """The first ``h`` days of each row of ``picks`` (week indices into the blocks
    behind ``flat``), every picked week laid end to end."""
    pick_lens = lengths[picks]
    seg_lens = pick_lens.ravel()
    seg_offsets = np.cumsum(seg_lens) - seg_lens
    day_index = (np.repeat(starts[picks].ravel() - seg_offsets, seg_lens)
                 + np.arange(int(seg_lens.sum())))
    row_lens = pick_lens.sum(axis=1)
    row_starts = np.cumsum(row_lens) - row_lens
    take = row_starts[:, None] + np.arange(h)[None, :]
    return flat[day_index[take]]
```

```python
    lengths = np.array([len(block) for block in blocks])
    starts = np.cumsum(lengths) - lengths
    flat = np.concatenate(blocks)
    return _lay_out(lengths, starts, flat, _week_picks(lengths, h, n_paths, rng), h)
```

Replace `_outer_p95s` with:

```python
def _nested_picks(lengths: np.ndarray, h: int, sets: np.ndarray, n_paths: int,
                  rng: np.random.Generator) -> np.ndarray:
    """``n_paths`` rows of week indices per resampled week set (a row of ``sets``),
    each index drawn uniformly from its set, wide enough to cover ``h`` days."""
    width = int(np.ceil(1.5 * h / lengths.mean())) + 2
    rows = np.repeat(np.arange(len(sets)), n_paths)[:, None]
    picks = sets[rows, rng.integers(0, sets.shape[1], size=(len(rows), width))]
    while (lengths[picks].sum(axis=1) < h).any():
        more = sets[rows, rng.integers(0, sets.shape[1], size=(len(rows), width))]
        picks = np.hstack([picks, more])
    return picks


def _chunk_p95s(lengths: np.ndarray, starts: np.ndarray, flat: np.ndarray, h: int,
                size: int, outer_paths: int,
                rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """p95 run and p95 drawdown of ``size`` resampled week sets, in one batch."""
    sets = rng.integers(0, len(lengths), size=(size, len(lengths)))
    paths = _lay_out(lengths, starts, flat, _nested_picks(lengths, h, sets, outer_paths, rng), h)
    runs = path_longest_runs(paths).reshape(size, outer_paths)
    drawdowns = path_max_drawdowns(paths).reshape(size, outer_paths)
    return (np.percentile(runs, OUTSIDE_PCT, axis=1, method="higher"),
            np.percentile(drawdowns, OUTSIDE_PCT, axis=1))


def _outer_p95s(blocks: list[np.ndarray], h: int, outer: int, outer_paths: int,
                rng: np.random.Generator, *,
                chunk: int = OUTER_CHUNK) -> tuple[np.ndarray, np.ndarray]:
    """p95 run and p95 drawdown of ``outer`` resampled week sets, ``chunk`` sets per
    vectorised batch (v250; the old one-set loop had the same distribution)."""
    lengths = np.array([len(block) for block in blocks])
    starts = np.cumsum(lengths) - lengths
    flat = np.concatenate(blocks)
    parts = [_chunk_p95s(lengths, starts, flat, h, min(chunk, outer - first), outer_paths, rng)
             for first in range(0, outer, chunk)]
    return (np.concatenate([runs for runs, _ in parts]),
            np.concatenate([dds for _, dds in parts]))
```

Replace `_mean_r` and `_expr_ci` with (and in `_RItem`'s docstring write "the week bootstrap" for "``stats.week_cluster_bootstrap``"):

```python
def _mean_of(totals: np.ndarray) -> np.ndarray:
    """Mean R per draw from (trade count, R sum) totals."""
    return totals[:, 1] / totals[:, 0]


def _expr_ci(pool: list[dict]) -> list[float] | None:
    """EXPR_CI_PCT interval of mean R, resampling weeks of the close date (v250:
    week_cluster_bootstrap_sums, the old loop's pick matrix and seed)."""
    sums = stats.week_sums(_r_items(pool), lambda item: (1.0, item.r))
    draws = stats.week_cluster_bootstrap_sums(sums, _mean_of, n_resamples=EXPR_RESAMPLES,
                                              seed=stats.WEEK_BOOTSTRAP_SEED)
    if draws.size == 0:
        return None
    lo, hi = np.percentile(draws, EXPR_CI_PCT)
    return [round(float(lo), 3), round(float(hi), 3)]
```

- [ ] **Step 5: Run the deterministic tests**

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q`
Expected: PASS, all 9. They are correctness evidence and gate V250-5b's ladder: a failure is a Step 4 bug, never grounds to change a test or a book. The spec tolerance gate, the distribution and mutation checks and the draw ladder are V250-5b's; this task adds none of them.

- [ ] **Step 6: Prove nothing else moved**

Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_paths.py`
Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_assembly.py`
Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_calibration.py`
Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_days.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics_variance_band.py`
Run: `python scripts/dev/testrun.py file tests/commands/test_book_status_latch.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Expected: PASS, `0 failed`, `0 xfailed`. `/replicate-prod-db` first if this session has not synced the replica (the goldens seed the stores). A calibration test pinning an exact `p95_lo`/`p95_hi` value is the one legitimate update: re-derive it from a run, and name it in the commit message. Any other failure means the code is fixed; a failing golden is never re-recorded.

- [ ] **Step 7: Complexity gate**

Run: `python scripts/dev/complexity_gate.py` — Expected: pass; the four new helpers are A-grade.

- [ ] **Step 8: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add tests/analytics/frozen_book_v250.py tests/analytics/test_variance_band_resampling.py
git commit -m "test(v250): variance-band resampling: byte identity and deterministic checks (V250-5)"
git add swingbot/core/analytics/variance_band.py
git commit -m "perf(v250): variance-band outer resamples in chunks, ExpR interval vectorised (V250-5)"
```

### Task V250-6: Generic single-flight around every analytics body build

**Model:** sonnet — a small, well-specified concurrency primitive and a decorator placed on a pinned route set, with deterministic thread tests.

**Files:**
- Create: `swingbot/admin/api_v1/single_flight.py`
- Modify: `swingbot/admin/api_v1/__init__.py` (`ApiError(..., headers=None)`; the `ApiError` handler applies them)
- Modify: `swingbot/admin/api_v1/analytics.py` (import; `@single_flight.flight` on the 16 `/analytics/*` GETs)
- Modify: `swingbot/admin/api_v1/cancel_precision.py` (import; `@single_flight.flight` on `cancel_precision`; its `_MEMO` stays)
- Create: `tests/admin_perf/test_single_flight.py`

**Interfaces:**
- Consumes: `conditional.normalised_query(args) -> str` and `conditional._principal() -> tuple` (exist; reused so the key matches the ETag's notion of query and principal); V250-3's `@read_scope` on these routes and `tests/admin_perf/test_read_scope_routes.{ANALYTICS_GETS, _WRITES, _api_rules}`; conftest `logged_in`, `client`, `admin_app`.
- Produces (V250-15 and V250-17 rely on these; names final):
  - `run(key: str, compute: Callable[[], T]) -> T` — the leader gets its own value, waiters a `copy.deepcopy`.
  - `request_key() -> str` — `"<endpoint>?<normalised query>#<principal repr>"`.
  - `flight(view)` — decorator over `run(request_key(), ...)`; the build is the view's response frozen as `(bytes, status, headers)`, and every caller gets a fresh Flask response from it. Sets `SINGLE_FLIGHT_ATTR = "__single_flight__"`.
  - `MAX_COLD_BUILDS = 2`, `WAIT_S = 25.0`, `RETRY_AFTER_S = 5`; `class Busy(ApiError)` (503, code `busy`, header `Retry-After: 5`); `reset() -> None`.
  - Decorator order on every analytics route, final for later parts: `@api_v1.route` / `@require_auth` / (`@conditional`, V250-17) / `@single_flight.flight` / `@read_scope`. A stored-view hit (V250-15) therefore also passes through the flight, which only coalesces it.

Why: spec § A4, § B6 (Load and rollback), § B7.12. A page boot fires several identical cold builds and every one computes; cancel-precision's memo has the same race. `/risk`'s `_cached` retries after a leader's failure and has no bound, so the primitive is new: the leader holds one of two build slots, waiters block on an event, a failure is shared and never cached, and a finished flight is forgotten at once (coalescing, not a cache). Wrapping the whole view keeps every route body untouched (`analytics_by_dimension` stays 33 in the complexity baseline); waiters skip the view, so they open no read scope and load nothing.

**Review amendment (V250-6 task review, 2026-11-30).** The steps below are implemented and reviewed (`5aa098d7`). The review found two gaps the design above shares, and the partner chose "Fix both now", before the Phase A deploy. The fix passed this task's 20 KB cap and Part 2's 1500 lines, so it is a separate task, **V250-6b** (part `_2c`), dispatched next; this task is not re-run.

1. *Held requests are capped, not only builds.* A leader queued for a build slot and every waiter block a request thread for up to `WAIT_S`, so eight cold requests could hold all eight ordinary threads. V250-6b adds `MAX_HELD_REQUESTS = 7` (builders, slot-waiters and waiters together) and answers the next request 503 `busy`, `Retry-After: 5`, at once, with no held count leaked on any exit path. Seven is the most single-flight GETs one cold page load or tab switch fires (Analytics → Attribution) and leaves one of the eight request threads free.
2. *A forced-fresh request builds alone.* `request_key()` gains the `#fresh` suffix for `X-Swingbot-Fresh: 1`, moved forward from V250-15 (index Handoff 16, 21, 23).
3. *Two test strengthenings:* `MAX_COLD_BUILDS` failing builds then a successful run (slot release stays in `finally`), and two waiters whose results are distinct objects (the `deepcopy` in `_wait`).

The Produces list above stays true; V250-6b adds `MAX_HELD_REQUESTS = 7` and `held() -> int`.

- [ ] **Step 1: Sync the local replica**

Run `/replicate-prod-db` if this session has not (Step 6's goldens seed the stores in the shared `swing-db` container; `.env` credentials never printed).

- [ ] **Step 2: Write the failing tests**

Create `tests/admin_perf/test_single_flight.py`:

```python
"""v250 V250-6 (spec § A4, § B6): concurrent identical analytics requests share one build;
a failure reaches every waiter and is never cached; at most MAX_COLD_BUILDS builds run;
a request that cannot start or finish waiting within WAIT_S gets 503 busy + Retry-After."""
import threading
import time

import pytest

URL = "/api/v1/analytics/variance-band"


@pytest.fixture
def sf():
    from swingbot.admin.api_v1 import single_flight
    single_flight.reset()
    yield single_flight
    single_flight.reset()


def _until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition never held"
        time.sleep(0.01)


def _waiters(sf) -> int:
    return sum(flight.waiters for flight in list(sf._inflight.values()))


def _in_thread(fn, out, name):
    def target():
        try:
            out[name] = fn()
        except BaseException as exc:   # the test inspects it
            out[name] = exc
    thread = threading.Thread(target=target)
    thread.start()
    return thread


def _blocking(calls, entered, release, value=None, error=None):
    def compute():
        calls.append(1)
        entered.set()
        assert release.wait(5)
        if error is not None:
            raise error
        return value
    return compute


def test_concurrent_callers_share_one_build_and_get_copies(sf):
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    compute = _blocking(calls, entered, release, value={"rows": [1, 2]})
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    waiter = _in_thread(lambda: sf.run("k", compute), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    leader.join(5), waiter.join(5)
    assert calls == [1]
    assert out["a"] == out["b"] == {"rows": [1, 2]}
    assert out["a"] is not out["b"]
    assert sf._inflight == {}


def test_a_failure_reaches_every_waiter_and_is_never_cached(sf):
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    compute = _blocking(calls, entered, release, error=RuntimeError("boom"))
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    waiter = _in_thread(lambda: sf.run("k", compute), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    leader.join(5), waiter.join(5)
    assert isinstance(out["a"], RuntimeError) and isinstance(out["b"], RuntimeError)
    assert calls == [1]
    assert sf.run("k", lambda: 7) == 7


def test_different_keys_build_side_by_side(sf):
    entered = [threading.Event(), threading.Event()]
    release, out = threading.Event(), {}
    threads = [_in_thread(lambda i=i: sf.run(f"k{i}", _blocking([], entered[i], release, value=i)),
                          out, i) for i in range(2)]
    assert entered[0].wait(5) and entered[1].wait(5)
    release.set()
    for thread in threads:
        thread.join(5)
    assert out == {0: 0, 1: 1}


def test_a_third_cold_build_waits_for_a_slot_then_is_busy(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.2)
    entered = [threading.Event() for _ in range(sf.MAX_COLD_BUILDS)]
    release, out = threading.Event(), {}
    threads = [_in_thread(lambda i=i: sf.run(f"k{i}", _blocking([], entered[i], release, value=i)),
                          out, i) for i in range(sf.MAX_COLD_BUILDS)]
    assert all(event.wait(5) for event in entered)
    with pytest.raises(sf.Busy) as caught:
        sf.run("k-third", lambda: "never")
    release.set()
    for thread in threads:
        thread.join(5)
    assert caught.value.status == 503 and caught.value.code == "busy"
    assert caught.value.headers == {"Retry-After": "5"}
    assert sf.run("k-third", lambda: "now") == "now"


def test_a_waiter_gives_up_after_wait_s(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.1)
    entered, release, out = threading.Event(), threading.Event(), {}
    leader = _in_thread(lambda: sf.run("k", _blocking([], entered, release, value=1)), out, "a")
    assert entered.wait(5)
    with pytest.raises(sf.Busy):
        sf.run("k", lambda: 2)
    release.set()
    leader.join(5)
    assert out["a"] == 1


def test_request_key_is_endpoint_sorted_query_and_principal(admin_app, sf):
    def key(url):
        with admin_app.test_request_context(url):
            return sf.request_key()
    a = key("/api/v1/analytics/by-dimension?dim=strategy&from=2026-01-01")
    b = key("/api/v1/analytics/by-dimension?from=2026-01-01&dim=strategy")
    c = key("/api/v1/analytics/by-dimension?dim=horizon")
    assert a == b != c
    assert a.startswith("api_v1.analytics_by_dimension?") and "#" in a


def test_every_analytics_get_and_cancel_precision_is_single_flight(admin_app, sf):
    from tests.admin_perf.test_read_scope_routes import ANALYTICS_GETS, _WRITES, _api_rules
    marked = {rule.endpoint for rule, view in _api_rules()
              if getattr(view, sf.SINGLE_FLIGHT_ATTR, False)}
    assert marked == ANALYTICS_GETS | {"api_v1.cancel_precision"}
    for rule, _view in _api_rules():
        if rule.endpoint in marked:
            assert not (rule.methods & _WRITES), (rule.rule, rule.methods)


def _login(client):
    from swingbot.admin import app as admin_module
    response = client.post("/api/v1/session", json={"username": admin_module.ADMIN_USERNAME,
                                                   "password": admin_module.ADMIN_PASSWORD})
    assert response.status_code == 200
    return client


def test_two_concurrent_requests_build_once_and_answer_the_same_bytes(admin_app, logged_in,
                                                                      sf, monkeypatch):
    from swingbot.admin.api_v1 import analytics
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    monkeypatch.setattr(analytics, "_closed_book", _blocking(calls, entered, release, value=[]))
    other = _login(admin_app.test_client())
    first = _in_thread(lambda: logged_in.get(URL), out, "a")
    assert entered.wait(5)
    second = _in_thread(lambda: other.get(URL), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    first.join(5), second.join(5)
    assert calls == [1]
    assert out["a"].status_code == out["b"].status_code == 200
    assert out["a"].get_data() == out["b"].get_data()
    assert out["b"].get_json()["status"] == "insufficient"


def test_no_free_build_slot_answers_503_with_retry_after(logged_in, sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.05)
    slots = sf._slots
    for _ in range(sf.MAX_COLD_BUILDS):
        assert slots.acquire(timeout=1)
    try:
        response = logged_in.get(URL)
    finally:
        for _ in range(sf.MAX_COLD_BUILDS):
            slots.release()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert response.get_json()["error"]["code"] == "busy"
```

- [ ] **Step 3: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_single_flight.py -n 0 -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.admin.api_v1.single_flight'`.

- [ ] **Step 4: Let an ApiError carry headers**

In `swingbot/admin/api_v1/__init__.py`, give `ApiError.__init__` a headers parameter (body otherwise unchanged):

```python
    def __init__(self, code: str, message: str, status: int,
                 headers: Mapping[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.headers = dict(headers or {})
```

and replace the handler inside `register()` with:

```python
    @app.errorhandler(ApiError)
    def _handle_api_error(exc: ApiError):
        response, status = error(exc.code, exc.message, exc.status)
        response.headers.update(getattr(exc, "headers", None) or {})
        return response, status
```

(`Mapping` is already imported from `typing` there.)

- [ ] **Step 5: Write the module and decorate the routes**

Create `swingbot/admin/api_v1/single_flight.py`:

```python
"""v250 V250-6 (spec § A4, § B6): one build per identical analytics request.

Concurrent requests with one key (endpoint + normalised query + principal) wait for
the first request's build. A failed build releases the key and raises to every
waiter; failures are never cached and a finished flight is forgotten at once, so
this coalesces, it does not cache. At most MAX_COLD_BUILDS builds run at once, so
cold builds never hold all eight request threads (deploy/gunicorn.conf.py); a
request that cannot start its build, or whose wait does not end, within WAIT_S
gets 503 ``busy`` with ``Retry-After``. /risk's ``_cached`` was the starting shape.

Order: ``@api_v1.route`` / ``@require_auth`` / (``@conditional``) / ``@flight`` /
``@read_scope``; only the leader opens the read scope, and ``functools.wraps``
carries READ_SCOPE_ATTR and SINGLE_FLIGHT_ATTR out to the registered view."""
from __future__ import annotations

import copy
import functools
import threading
from typing import Callable, TypeVar

from flask import current_app, request

from . import ApiError
from .conditional import _principal, normalised_query

T = TypeVar("T")

MAX_COLD_BUILDS = 2
WAIT_S = 25.0
RETRY_AFTER_S = 5
SINGLE_FLIGHT_ATTR = "__single_flight__"


class Busy(ApiError):
    """503 ``busy``: no build slot freed, or the leader's build outlasted WAIT_S."""

    def __init__(self) -> None:
        super().__init__("busy", "this view is being built for other requests; retry shortly",
                         503, headers={"Retry-After": str(RETRY_AFTER_S)})


class _Flight:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.value = None
        self.error: BaseException | None = None
        self.waiters = 0


_lock = threading.Lock()
_inflight: dict[str, _Flight] = {}
_slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)


def reset() -> None:
    """Forget every flight and free every slot (tests)."""
    global _slots
    with _lock:
        _inflight.clear()
        _slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)


def _join(key: str) -> tuple[_Flight, bool]:
    """The key's flight and whether this caller leads it."""
    with _lock:
        flight = _inflight.get(key)
        if flight is not None:
            flight.waiters += 1
            return flight, False
        flight = _inflight[key] = _Flight()
        return flight, True


def _wait(flight: _Flight):
    if not flight.done.wait(WAIT_S):
        raise Busy()
    if flight.error is not None:
        raise flight.error
    return copy.deepcopy(flight.value)


def _lead(key: str, flight: _Flight, compute: Callable[[], T]) -> T:
    slots = _slots
    try:
        if not slots.acquire(timeout=WAIT_S):
            raise Busy()
        try:
            value = compute()
        finally:
            slots.release()
        flight.value = copy.deepcopy(value)
        return value
    except BaseException as exc:
        flight.error = exc
        raise
    finally:
        with _lock:
            _inflight.pop(key, None)
        flight.done.set()


def run(key: str, compute: Callable[[], T]) -> T:
    """``compute()`` once for every concurrent caller of ``key``."""
    flight, leader = _join(key)
    return _lead(key, flight, compute) if leader else _wait(flight)


def request_key() -> str:
    return f"{request.endpoint}?{normalised_query(request.args)}#{_principal()!r}"


def _frozen(view, args, kwargs) -> tuple[bytes, int, list[tuple[str, str]]]:
    response = current_app.make_response(view(*args, **kwargs))
    headers = [(k, v) for k, v in response.headers.items() if k.lower() != "content-length"]
    return response.get_data(), response.status_code, headers


def flight(view):
    """Run ``view`` through ``run(request_key(), ...)``; every caller gets a fresh response."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        data, status, headers = run(request_key(), lambda: _frozen(view, args, kwargs))
        return current_app.response_class(data, status=status, headers=headers)

    setattr(wrapper, SINGLE_FLIGHT_ATTR, True)
    return wrapper
```

In `swingbot/admin/api_v1/analytics.py` add `from . import single_flight` beside the other relative imports, and on each of the 16 routes V250-3 decorated add `@single_flight.flight` directly above `@read_scope`:

```python
@api_v1.route("/analytics/performance", methods=["GET"])
@require_auth
@single_flight.flight
@read_scope
def analytics_performance():
```

In `swingbot/admin/api_v1/cancel_precision.py` add `from . import single_flight` and the same line above `@read_scope` on `cancel_precision`. Update its module docstring's "The memo recomputes at most hourly or on any plan write." to end "...; concurrent misses share one build (v250 single-flight)."

- [ ] **Step 6: Run the tests and prove the bodies unchanged**

Run: `python -m pytest tests/admin_perf/test_single_flight.py -n 0 -q`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_read_scope_routes.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_loads.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_conditional_routes.py`
Run: `python -m pytest tests/admin/test_api_v1_analytics.py tests/admin/test_api_v1_cancel_precision.py tests/admin/test_api_v1_analytics_variance_band.py -q`
Expected: PASS everywhere, `0 failed`, `0 xfailed`. `test_read_scope_routes.py` passing proves `functools.wraps` still carries `READ_SCOPE_ATTR`. A route test that counts calls across two requests must still see two builds (flights are not cached); if one sees fewer, a flight leaked: fix `_lead`, never the test.

- [ ] **Step 7: Complexity gate**

Run: `python scripts/dev/complexity_gate.py` — Expected: pass; every function in `single_flight.py` is A-grade and no baseline entry grows.

- [ ] **Step 8: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

```bash
git add swingbot/admin/api_v1/__init__.py
git commit -m "feat(v250): ApiError may carry response headers (V250-6)"
git add swingbot/admin/api_v1/single_flight.py tests/admin_perf/test_single_flight.py
git commit -m "feat(v250): generic single-flight with two build slots and 503 busy (V250-6)"
git add swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py
git commit -m "perf(v250): every analytics body build and cancel-precision run single-flight (V250-6)"
```

### Task V250-7: Phase A after-profile and results

**Model:** sonnet — scripted read-only production measurement and a results write-up; no product code.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md` (under `## Results (Phase A)`: `### After`, `### Goal 2 verdicts`, `### Misses` when any)
- Local only, never committed (`logs/` is git-ignored): `logs/v250-profile/after.md`, `logs/v250-profile/compare.py`, `logs/v250-profile/profile_route.py`, `logs/v250-profile/profile-<name>.txt`

**Interfaces:**
- Consumes: V250-2's `scripts/ops/admin_endpoint_timing.py` (`--set all --runs 3`, summary header `| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |`) and the spec's `### Before` table; V250-4..V250-6 (with V250-5b) deployed.
- Produces: the spec line `phase A deployed: <sha>`; per-endpoint before/after medians and Goal 2 verdicts, which V250-19 and v249 re-baseline against.

Why: spec § A5 and Goal 2 (a target, not a gate: Phase B proceeds either way, and a miss is recorded with its profile). Partner decision 2026-11-26 (index Handoff 3): Phase A deploys on its own, so these numbers are production numbers of the deployed Phase A. This task starts only after the controller has merged V250-1..V250-6 to `main`, pushed, watched CI to green and deployed; it runs in the plan's worktree after that worktree is brought level with `main`. Production access is read-only, through `scripts/ops/ssh-hetzner.sh` only.

- [ ] **Step 1: Confirm Phase A is what production runs**

```bash
git fetch origin
git log origin/main --oneline -40 | grep -c "(V250-6)"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps --format '{{.Service}} {{.Image}}'"
```
Expected: a count of at least 1, and the `admin` image tagged `sha-<12 hex>`. Then check that tag contains Phase A:

```bash
git merge-base --is-ancestor "$(git log origin/main --format=%H --grep='(V250-6)' -1)" <the 12 hex from the admin tag> && echo "phase A deployed"
```
Expected: `phase A deployed`. Anything else: stop and return `BLOCKED: production admin image <tag> does not contain V250-6`; never deploy from this task.

- [ ] **Step 2: Take the after-profile, off-hours (read-only)**

Off-hours = US market closed (after 22:30 Berlin, or a weekend); compute Berlin time from `date -u` (Git Bash has no timezone data). Same command as V250-2's before-profile:

```bash
mkdir -p logs/v250-profile
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --set all --runs 3" \
  < scripts/ops/admin_endpoint_timing.py > logs/v250-profile/after.md
tail -n 30 logs/v250-profile/after.md
```
Run it with the Bash tool's `timeout: 600000`. Expected: exit 0, every status 200 (a 503 `busy` means a concurrent page load collided with a cold build: wait five minutes and re-run once; a second 503 is recorded as such), and a summary table of 23 rows.

- [ ] **Step 3: Compare before and after**

Create `logs/v250-profile/compare.py`:

```python
"""v250 V250-7: Phase A before/after medians and Goal 2 verdicts (local, read-only)."""
from pathlib import Path

SPEC = Path("docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md")
AFTER = Path("logs/v250-profile/after.md")
HEADER = "| Endpoint | Runs | median ms |"
TARGET_MS = {"dashboard": 2000, "analytics_performance": 2000}
TARGET_MS.update({name: 4000 for name in (
    "analytics_variance_band", "cancel_precision", "analytics_override_fidelity",
    "analytics_equity_curve", "analytics_by_dimension_strategy",
    "analytics_by_dimension_horizon", "analytics_by_dimension_direction",
    "analytics_by_dimension_dow", "equity_candles_mtm")})


def medians(text: str) -> dict[str, float | None]:
    out, inside = {}, False
    for line in text.splitlines():
        if line.startswith(HEADER):
            inside = True
        elif inside and line.startswith("| "):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            out[cells[0]] = None if cells[2] in ("", "-") else float(cells[2])
        elif inside and not line.startswith("|"):
            break
    return out


def verdict(name: str, after: float | None) -> str:
    target = TARGET_MS.get(name)
    if target is None or after is None:
        return "-"
    return "met" if after < target else "missed"


def main() -> None:
    spec = SPEC.read_text(encoding="utf-8")
    before = medians(spec.split("### Before", 1)[1].split("\n### ", 1)[0])
    after = medians(AFTER.read_text(encoding="utf-8"))
    print("| Endpoint | Before median ms | After median ms | Goal 2 target ms | Goal 2 |")
    print("|---|---|---|---|---|")
    for name in after:
        target = TARGET_MS.get(name)
        print(f"| {name} | {before.get(name, '-')} | {after[name]} | {target or '-'} "
              f"| {verdict(name, after[name])} |")


if __name__ == "__main__":
    main()
```

Run: `python logs/v250-profile/compare.py > logs/v250-profile/verdicts.md && cat logs/v250-profile/verdicts.md`
Expected: one row per endpoint; `met` or `missed` on the eleven § Why endpoints, `-` elsewhere.

- [ ] **Step 4: Profile every miss (read-only)**

Skip this step when no row says `missed`. Create `logs/v250-profile/profile_route.py` (it logs in with the container's `ADMIN_USERNAME`/`ADMIN_PASSWORD`, never printing them, and only issues GETs):

```python
"""v250 V250-7: cProfile one admin GET in-process, top 25 by cumulative time (read-only)."""
import base64
import cProfile
import io
import os
import pstats
import sys

from swingbot.admin.app import app   # under `python -` the app root is importable (V250-2)

path = sys.argv[1]
token = base64.b64encode(f"{os.environ['ADMIN_USERNAME']}:{os.environ['ADMIN_PASSWORD']}".encode()).decode()
client = app.test_client()
headers = {"Authorization": f"Basic {token}", "X-Swingbot-Fresh": "1"}
client.get(path, headers=headers)                  # warm imports; the profile is the second call
profile = cProfile.Profile()
response = profile.runcall(client.get, path, headers=headers)
out = io.StringIO()
pstats.Stats(profile, stream=out).sort_stats("cumulative").print_stats(25)
print(f"status {response.status_code} path {path}")
print(out.getvalue())
```

For each missed endpoint, take its URL from `analytics_endpoints()` in `scripts/ops/admin_endpoint_timing.py` (or `/api/v1/dashboard` for `dashboard`) and run:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - '<url>'" \
  < logs/v250-profile/profile_route.py > logs/v250-profile/profile-<name>.txt
head -n 45 logs/v250-profile/profile-<name>.txt
```
Expected: `status 200` and a pstats table.

- [ ] **Step 5: Record the results in the spec**

Append under `## Results (Phase A)` (after the churn verdicts V250-2b wrote):

```markdown
phase A deployed: <12-hex sha of the admin image>

### After (V250-7, <YYYY-MM-DD HH:MM> Berlin, production, off-hours, in-process server time, median of 3)

<paste the summary table from logs/v250-profile/after.md>

### Goal 2 verdicts

<paste logs/v250-profile/verdicts.md>

<one sentence: how many of the eleven § Why endpoints met their target>

### Misses

<per missed endpoint: name, after median, and the five functions with the largest cumulative time from profile-<name>.txt, one line each (function, cumulative s, calls); or "none">
```

Add one line under `### After`, from V250-5b's commit message: `variance-band tolerance test: the spec § B6 gate on one pinned book, not correctness evidence (correctness: V250-5's deterministic tests, V250-5b's distribution and mutation checks); pass rate over 30 call-site seeds h20 <..> h50 <..> both <..>; kept rung x<1|2|4> | old loop`.

If V250-5b kept the old `_outer_p95s` loop (its commit message says so), add one line under `### Misses`: `variance-band outer loop kept: <the reason and timings from the V250-5b commit message>`.

- [ ] **Step 6: Commit (on the plan's worktree branch; the controller reviews and merges)**

```bash
git add docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md
git commit -m "docs(v250): Phase A after-profile and Goal 2 verdicts on production (V250-7)"
```
