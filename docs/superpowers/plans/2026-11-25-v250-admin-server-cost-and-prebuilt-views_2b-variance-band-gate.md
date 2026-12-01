# v250 — Part 2b: variance-band distribution evidence, spec gate and draw ladder

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md)
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md): Goal, Global Constraints, Parallelisation, the task ledger and the Handoff decisions live there and bind the task below.

Task: V250-5b, split out of Part 2's V250-5 by the quant-engineer review amendment (2026-11-30; read that amendment first, it is the reason for this task). It runs in the plan's worktree after V250-5 and before V250-7, which reads its commit message.

Numbers quoted under **Why** come from a scratch run on 2026-11-30 of V250-5's Step 4 code verbatim on top of `da960643`; they tell the implementer what to expect, not what to assert beyond the code below.

# Phase A — resampling and single-flight

### Task V250-5b: Variance-band distribution and mutation checks, the spec gate on the pinned book, its pass rate and the draw ladder

**Model:** opus — statistical evidence on noisy p95-of-p95 edges, and spec § A3's ladder, where the reference must stay pinned while the new side is raised.

**Files:**
- Modify: `swingbot/core/analytics/variance_band.py` (`OUTER_FACTOR`; the `outer` default of `horizon_band` and of `variance_band`; on the fallback only, the old `_outer_p95s` loop body)
- Modify: `tests/analytics/test_variance_band_resampling.py` (created by V250-5: import block, appended checks, gate and `pass_rate`)

**Interfaces:**
- Consumes: V250-5's `OUTER_CHUNK`, `_outer_p95s(..., chunk=)`, `_nested_picks`, `frozen_closed_book()`, and its test module's `_FAST`, `_old_outer_p95s`, `_blocks()`; `tests/analytics/frozen_book_v250.{old_loop_spread, edge_misses}`; `variance_band.{horizon_band, variance_band, OUTER_RESAMPLES, SEED, CI_PCT, BAND_HORIZONS}`.
- Produces: `OUTER_FACTOR: int` (1, 2 or 4; the `outer` default of `horizon_band` and `variance_band` is `OUTER_RESAMPLES * OUTER_FACTOR`); test-module `pass_rate(trials: int = 30, out: str | None = None) -> dict` (keys `h20`, `h50`, `both`, `h<h>_<run_lo|run_hi|dd_lo|dd_hi>_miss`) and `_tolerance_misses(h, seed, spread=None) -> tuple[list[int], list[float], list[float]]`. V250-7 copies the kept rung and the pass rate from this task's commit message.

Why: spec § A3, § B6 Resampling; V250-5's review amendment, items 1-4. The spec gate (every edge within the old loop's five-seed spread or `max(0.01 R, 2 % of width)`) is one pinned book at one call-site seed, on p95-of-p95 edges: it is the spec's gate, not correctness evidence. The panel measured it with 30 seeds a side: a correct chunked resampler passes h=20 69 %, h=50 78 %, both 54 %; per-edge miss 8.5-13 % on the noisy edges. The scratch `pass_rate(30)` (rung x1, about 4 min) gave h=20 80 %, h=50 73 %, both 60 %; per-edge miss h=20 run_hi 13 %, dd_lo 3 %, dd_hi 7 %; h=50 dd_lo 27 %, dd_hi 7 %; run_lo 0 % at both. The gate passed at the call-site seed (42) for both horizons. So a miss is plausible even for correct code, which is why the distribution and mutation checks run first and are the evidence. Scratch numbers for them: correct code max z 3.37 (h=20) and 2.36 (h=50), drawdown-edge sd ratios 0.65-1.88; the shared-set mutant fails on `dd_sd` (z 18.4 and 21.6), no outer resampling on every family (z >= 21). The panel saw the shared-set mutant keep mean z <= 1.00 at production sizes with drawdown-edge sd 0.50/0.33 (h=20) and 0.65/0.67 (h=50) against the old 0.115/0.066 and 0.137/0.164; drawing one chunk per seed (`outer=OUTER_CHUNK`) is what lets `dd_sd` see it.

- [ ] **Step 1: Write the failing tests**

In `tests/analytics/test_variance_band_resampling.py` replace the import block

```python
import copy

import numpy as np
import pytest

from swingbot.core.analytics import variance_band as vb
from swingbot.core.backtesting.instrument import stats
from tests.analytics.frozen_book_v250 import frozen_closed_book
```

with

```python
import copy
import functools
import inspect
import json
import pathlib
import sys

import numpy as np
import pytest

from swingbot.core.analytics import variance_band as vb
from swingbot.core.backtesting.instrument import stats
from tests.analytics.frozen_book_v250 import edge_misses, frozen_closed_book, old_loop_spread
```

and append:

```python
# --- V250-5b: distribution and mutation checks (correctness), then the spec § B6 gate ---

_DIST_SEEDS = range(20)
_STATS = ("run_mean", "run_sd", "run_p10", "run_p90", "dd_mean", "dd_sd", "dd_p10", "dd_p90")


def _outer_stats(fn, h: int) -> np.ndarray:
    """Per seed, one chunk of outer draws (outer=OUTER_CHUNK, outer_paths=300): mean, sd,
    p10, p90 of the outer p95 runs, then of the outer p95 drawdowns (p10/p90 are the
    reported p95_lo/p95_hi before rounding)."""
    blocks, rows = _blocks(), []
    for seed in _DIST_SEEDS:
        values = fn(blocks, h, vb.OUTER_CHUNK, 300, np.random.default_rng(seed))
        rows.append([q for v in values for q in (v.mean(), v.std(ddof=1), *np.percentile(v, vb.CI_PCT))])
    return np.array(rows)


@functools.lru_cache(maxsize=None)
def _old_stats(h: int) -> np.ndarray:
    return _outer_stats(_old_outer_p95s, h)


def _distribution_failures(fn, h: int) -> list[str]:
    """Every statistic's seed mean within 4 standard errors of the old loop's, and the
    drawdown edges' seed-to-seed sd within a factor 2.5 of the old loop's."""
    old, new, n = _old_stats(h), _outer_stats(fn, h), len(_DIST_SEEDS)
    se = np.sqrt(old.var(axis=0, ddof=1) / n + new.var(axis=0, ddof=1) / n)
    z = np.abs(old.mean(axis=0) - new.mean(axis=0)) / np.where(se > 0, se, np.inf)
    ratio = new[:, 6:].std(axis=0, ddof=1) / old[:, 6:].std(axis=0, ddof=1)
    return ([f"{name} z={v:.2f}" for name, v in zip(_STATS, z) if v >= 4]
            + [f"{name} sd x{r:.2f}" for name, r in zip(_STATS[6:], ratio) if not 0.4 < r < 2.5])


@pytest.mark.parametrize("h", vb.BAND_HORIZONS)
def test_outer_draws_match_the_old_distribution(h):
    assert _distribution_failures(vb._outer_p95s, h) == []


_MUTANTS = {  # the two required mutation checks (V250-5 review amendment, item 2)
    "shared_set": lambda lengths, sets: np.repeat(sets[:1], len(sets), axis=0),
    "no_outer_resampling": lambda lengths, sets: np.tile(np.arange(len(lengths)), (len(sets), 1)),
}


@pytest.mark.parametrize("h", vb.BAND_HORIZONS)
@pytest.mark.parametrize("mutant", sorted(_MUTANTS))
def test_the_distribution_check_rejects_known_mutants(mutant, h, monkeypatch):
    real = vb._nested_picks
    monkeypatch.setattr(vb, "_nested_picks", lambda lengths, hh, sets, n, rng:
                        real(lengths, hh, _MUTANTS[mutant](lengths, sets), n, rng))
    assert _distribution_failures(vb._outer_p95s, h) != []


def test_the_ladder_factor_reaches_both_defaults():
    assert vb.OUTER_RESAMPLES == 200 and vb.OUTER_FACTOR in (1, 2, 4)
    for fn in (vb.horizon_band, vb.variance_band):
        assert inspect.signature(fn).parameters["outer"].default == vb.OUTER_RESAMPLES * vb.OUTER_FACTOR


def _edges(band: dict) -> list[float]:
    return [band[k][q] for k in ("run", "drawdown") for q in ("p95_lo", "p95_hi")]


def _old_band_edges(blocks, h: int, seed: int) -> list[float]:
    """The old loop's edges, always at outer=OUTER_RESAMPLES (200), whatever the rung."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(vb, "_outer_p95s", _old_outer_p95s)
        return _edges(vb.horizon_band(blocks, h, outer=vb.OUTER_RESAMPLES, seed=seed))


def _tolerance_misses(h: int, seed: int, spread=None):
    """Spec § B6 at production sizes: the new band at ``seed`` with the rung's raised outer
    against the old loop at ``seed``; the five-seed spread unless ``spread`` is given."""
    blocks = _blocks()
    new = _edges(vb.horizon_band(blocks, h, outer=vb.OUTER_RESAMPLES * vb.OUTER_FACTOR, seed=seed))
    ref = _old_band_edges(blocks, h, seed)
    spread = spread or old_loop_spread(lambda s: _old_band_edges(blocks, h, s))
    widths = [ref[1] - ref[0]] * 2 + [ref[3] - ref[2]] * 2
    return edge_misses(new, ref, spread, widths), new, ref


@pytest.mark.slow
@pytest.mark.parametrize("h", vb.BAND_HORIZONS)
def test_band_edges_within_the_spec_tolerance(h):
    """The spec gate on ONE pinned book at the call site's seed, not correctness evidence:
    pass_rate() measures how often a correct resampler passes it."""
    misses, new, ref = _tolerance_misses(h, vb.SEED)
    assert misses == [], (new, ref)


_EDGE_NAMES = ("run_lo", "run_hi", "dd_lo", "dd_hi")


def _pass_rows(trials: int, path: pathlib.Path) -> list[dict]:
    """One gate row per (h, call-site seed 1000 + k), appended to ``path`` as it finishes;
    rows already in ``path`` are reused, so a killed run resumes."""
    lines = path.read_text().splitlines() if path.exists() else []
    done = {(row["h"], row["seed"]): row for row in map(json.loads, lines)}
    path.parent.mkdir(parents=True, exist_ok=True)
    for h in vb.BAND_HORIZONS:
        spread = None
        for seed in range(1000, 1000 + trials):
            if (h, seed) in done:
                continue
            spread = spread or old_loop_spread(lambda s: _old_band_edges(_blocks(), h, s))
            misses, new, ref = _tolerance_misses(h, seed, spread)
            done[(h, seed)] = {"h": h, "seed": seed, "misses": misses, "new": new, "ref": ref}
            with path.open("a") as out:
                out.write(json.dumps(done[(h, seed)]) + "\n")
    return [done[(h, s)] for h in vb.BAND_HORIZONS for s in range(1000, 1000 + trials)]


def pass_rate(trials: int = 30, out: str | None = None) -> dict:
    """How often the spec gate passes on the pinned book over ``trials`` call-site seeds
    (both sides at the same seed, the five-seed spread fixed): per horizon, both, and per
    edge miss. Checkpoints to logs/v250-pass-rate-x<OUTER_FACTOR>.jsonl by default."""
    rows = _pass_rows(trials, pathlib.Path(out or f"logs/v250-pass-rate-x{vb.OUTER_FACTOR}.jsonl"))
    passed = {h: [not row["misses"] for row in rows if row["h"] == h] for h in vb.BAND_HORIZONS}
    summary = {f"h{h}": sum(flags) / trials for h, flags in passed.items()}
    summary["both"] = sum(all(pair) for pair in zip(*passed.values())) / trials
    for h in vb.BAND_HORIZONS:
        for i, name in enumerate(_EDGE_NAMES):
            summary[f"h{h}_{name}_miss"] = sum(i in row["misses"] for row in rows if row["h"] == h) / trials
    print(json.dumps(summary, indent=1))
    return summary


def test_pass_rate_counts_misses_and_resumes_from_its_file(tmp_path, monkeypatch):
    calls, here = [], sys.modules[__name__]
    monkeypatch.setattr(here, "_tolerance_misses", lambda h, seed, spread=None:
                        calls.append((h, seed)) or (([2] if seed % 2 else []), [0.0] * 4, [0.0] * 4))
    monkeypatch.setattr(here, "old_loop_spread", lambda fn: [0.0] * 4)
    out = tmp_path / "rate.jsonl"
    first = pass_rate(4, str(out))
    assert (first["h20"], first["h50"], first["both"], first["h20_dd_lo_miss"]) == (0.5, 0.5, 0.5, 0.5)
    assert pass_rate(4, str(out)) == first and len(calls) == 8
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q -m "slow or not slow"`
Expected: FAIL — `test_the_ladder_factor_reaches_both_defaults` and both `test_band_edges_within_the_spec_tolerance` cases (`AttributeError: ... 'OUTER_FACTOR'`). The distribution test, the four mutant cases and the pass-rate test already pass on V250-5's code.

- [ ] **Step 3: Correctness first — distribution and both mutation checks**

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q -k "distribution or mutants"`
Expected: PASS, 6. This gates every later step and every rung. A failing distribution case is a bug in V250-5's code; a passing mutant case means the check is broken. Either way stop and return `BLOCKED:` with `_distribution_failures` printed for the case. Never loosen a bound (4 standard errors, sd factor 0.4-2.5, 20 seeds), drop a mutant or change a book.

- [ ] **Step 4: Add the ladder factor**

In `swingbot/core/analytics/variance_band.py` add below `OUTER_CHUNK = 25 ...`:

```python
OUTER_FACTOR = 1                  # v250 spec § A3 ladder: 1, 2 or 4 x OUTER_RESAMPLES outer draws (V250-5b)
```

and in the signatures of `horizon_band` and `variance_band` change `outer: int = OUTER_RESAMPLES` to `outer: int = OUTER_RESAMPLES * OUTER_FACTOR` (nothing else; at 1 every band is unchanged).

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q`
Expected: PASS, 17.

- [ ] **Step 5: Spec gate, its edges and its pass rate at rung x1**

Run: `python -m pytest tests/analytics/test_variance_band_resampling.py -n 0 -q -m slow`
Run: `python -c "from swingbot.core.analytics import variance_band as vb; from tests.analytics.test_variance_band_resampling import _tolerance_misses as m; [print(h, *m(h, vb.SEED)) for h in vb.BAND_HORIZONS]"`
Run: `python -c "from tests.analytics.test_variance_band_resampling import pass_rate; pass_rate(30)"`
Expected: the gate's two cases (about 10 s), one line per horizon (`misses new ref`), and the pass-rate JSON (about 4 min; a killed run resumes from `logs/v250-pass-rate-x1.jsonl`). Keep all three outputs for the commit message, whether the gate passed or not.

- [ ] **Step 6: The ladder, only if the gate missed at x1**

Spec § A3 and nothing else. Set `OUTER_FACTOR = 2`, then `4`. At each rung run Step 3 and Step 5 again, then:

Run: `python -m pytest "tests/analytics/test_variance_band_assembly.py::test_one_full_size_band_on_300_close_days_is_fast" -n 0 -q -m slow`
Run (one timed whole band, new against the old loop, same machine):

```bash
python - <<'EOF'
import time
from swingbot.core.analytics import variance_band as vb
from tests.analytics.frozen_book_v250 import frozen_closed_book
from tests.analytics.test_variance_band_resampling import _old_outer_p95s
book = frozen_closed_book()
start = time.perf_counter(); vb.variance_band(book); new = time.perf_counter() - start
vb._outer_p95s = _old_outer_p95s
start = time.perf_counter(); vb.variance_band(book, outer=vb.OUTER_RESAMPLES); old = time.perf_counter() - start
print(f"x{vb.OUTER_FACTOR}: new {new:.2f} s, old loop {old:.2f} s")
EOF
```

Keep the first rung where the gate passes, the CPU test passes (< 5 s) and the new band is faster than the old loop. If no rung qualifies: set `OUTER_FACTOR = 1`, restore the old `_outer_p95s` loop body (verbatim `_old_outer_p95s`), delete `_nested_picks`, `_chunk_p95s` and `OUTER_CHUNK` (keep `_lay_out` and the `_expr_ci` switch), and delete the tests that reach them: `test_nested_picks_stay_in_their_own_set_and_cover_h`, `test_every_outer_draw_of_a_chunk_has_its_own_resampled_set`, `test_each_chunk_p95_is_computed_on_its_own_sets_rows`, `test_a_partial_last_chunk_and_a_repeat_seed`, and the block from `_DIST_SEEDS` to `test_the_distribution_check_rejects_known_mutants` (old against old proves nothing). Never widen the tolerance, change the frozen book, the seeds or the call-site seed.

- [ ] **Step 7: Prove nothing else moved (only when the kept rung is not x1)**

Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_assembly.py`
Run: `python scripts/dev/testrun.py file tests/analytics/test_variance_band_calibration.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics_variance_band.py`
Run: `python scripts/dev/testrun.py file tests/commands/test_book_status_latch.py`
Run: `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Expected: PASS, `0 failed`, `0 xfailed` (V250-5 Step 6's rules: only an exact `p95_lo`/`p95_hi` pin may be re-derived, and named in the commit).

- [ ] **Step 8: Complexity gate**

Run: `python scripts/dev/complexity_gate.py` — Expected: pass.

- [ ] **Step 9: Commit (scoped commits on the worktree branch; the controller reviews and merges)**

The second commit's body records every rung that ran, from Steps 5 and 6:

```bash
git add tests/analytics/test_variance_band_resampling.py
git commit -m "test(v250): variance-band distribution and mutation checks, spec gate and pass rate (V250-5b)"
git add swingbot/core/analytics/variance_band.py
git commit -m "perf(v250): variance-band draw-ladder factor; spec gate on the pinned book (V250-5b)" -m "rung x1: h20 misses <..> new <..> ref <..>; h50 misses <..> new <..> ref <..>
pass_rate(30) x1: h20 <..> h50 <..> both <..>; per-edge miss <..>
<one block per further rung run, plus CPU s and band new/old s>
kept: x<1|2|4> | old loop (<reason, timings>)
The tolerance test is the spec gate on one pinned book, not correctness evidence."
```
