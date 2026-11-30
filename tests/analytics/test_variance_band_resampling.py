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
