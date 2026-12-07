"""v250 V250-5 (spec § A3, § B6 Resampling): variance-band's outer resamples run in chunks
and its ExpR interval on week_cluster_bootstrap_sums. The main draw and every non-band
field stay byte-identical; each chunk resamples its own week sets (V250-5b adds the
distribution and mutation checks and the spec tolerance gate on the pinned book)."""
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


@pytest.mark.invariant
def test_sample_paths_is_unchanged_by_the_refactor():
    blocks = _blocks()
    for h in vb.BAND_HORIZONS:
        new = vb.sample_paths(blocks, h, 500, np.random.default_rng(7))
        np.testing.assert_array_equal(new, _old_sample_paths(blocks, h, 500, np.random.default_rng(7)))


@pytest.mark.invariant
def test_everything_but_the_band_edges_is_byte_identical(monkeypatch):
    book = frozen_closed_book()
    new = vb.variance_band(book, **_FAST)
    monkeypatch.setattr(vb, "_outer_p95s", _old_outer_p95s)
    monkeypatch.setattr(vb, "_expr_ci", _old_expr_ci)
    old = vb.variance_band(book, **_FAST)
    assert new["status"] == "ok" and new["pool"] == "v2"
    assert _strip_edges(new) == _strip_edges(old)
    assert new["expr"]["ci"] == old["expr"]["ci"], "same pick matrix: index Handoff 4"


@pytest.mark.invariant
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


def _mean_z(old: np.ndarray, new: np.ndarray, n: int) -> np.ndarray:
    """Per column, |mean difference| in standard errors; a column constant on both sides
    (se 0) is inf when its means differ by more than 1e-12, else 0."""
    se = np.sqrt(old.var(axis=0, ddof=1) / n + new.var(axis=0, ddof=1) / n)
    diff = np.abs(old.mean(axis=0) - new.mean(axis=0))
    flat = np.where(diff > 1e-12, np.inf, 0.0)
    return np.where(se > 0, diff / np.where(se > 0, se, 1.0), flat)


def _distribution_failures(fn, h: int) -> list[str]:
    """Every statistic's seed mean within 4 standard errors of the old loop's, and the
    drawdown edges' seed-to-seed sd within a factor 2.5 of the old loop's."""
    old, new, n = _old_stats(h), _outer_stats(fn, h), len(_DIST_SEEDS)
    z = _mean_z(old, new, n)
    ratio = new[:, 6:].std(axis=0, ddof=1) / old[:, 6:].std(axis=0, ddof=1)
    return ([f"{name} z={v:.2f}" for name, v in zip(_STATS, z) if v >= 4]
            + [f"{name} sd x{r:.2f}" for name, r in zip(_STATS[6:], ratio) if not 0.4 < r < 2.5])


def test_mean_z_fails_constant_columns_whose_means_differ():
    old = np.array([[4.0, 4.0, 1.0], [4.0, 4.0, 3.0]])
    new = np.array([[5.0, 4.0, 1.0], [5.0, 4.0, 3.0]])
    z = _mean_z(old, new, 2)
    assert np.isinf(z[0]) and z[1] == 0.0 and z[2] == 0.0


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


@pytest.mark.invariant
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
    summary.update(_edge_miss_rates(rows, trials))
    print(json.dumps(summary, indent=1))
    return summary


def _edge_miss_rates(rows: list[dict], trials: int) -> dict:
    """Per horizon and edge, the share of trials whose gate row missed that edge."""
    return {f"h{h}_{name}_miss": sum(i in row["misses"] for row in rows if row["h"] == h) / trials
            for h in vb.BAND_HORIZONS for i, name in enumerate(_EDGE_NAMES)}


def test_pass_rate_counts_misses_and_resumes_from_its_file(tmp_path, monkeypatch):
    calls, here = [], sys.modules[__name__]
    monkeypatch.setattr(here, "_tolerance_misses", lambda h, seed, spread=None:
                        calls.append((h, seed)) or (([2] if seed % 2 else []), [0.0] * 4, [0.0] * 4))
    monkeypatch.setattr(here, "old_loop_spread", lambda fn: [0.0] * 4)
    out = tmp_path / "rate.jsonl"
    first = pass_rate(4, str(out))
    assert (first["h20"], first["h50"], first["both"], first["h20_dd_lo_miss"]) == (0.5, 0.5, 0.5, 0.5)
    assert pass_rate(4, str(out)) == first and len(calls) == 8
