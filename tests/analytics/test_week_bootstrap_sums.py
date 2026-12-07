"""v250 V250-4: week_cluster_bootstrap_sums draws week_cluster_bootstrap's pick matrix,
vectorised over per-week column sums (index Handoff 4)."""
import datetime as dt
from typing import NamedTuple

import numpy as np
import pytest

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


@pytest.mark.invariant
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


@pytest.mark.invariant
def test_same_seed_twice_is_identical_and_the_seed_matters():
    np.testing.assert_array_equal(_new(_items()), _new(_items()))
    assert not np.array_equal(_new(_items()), _new(_items(), seed=7))


@pytest.mark.invariant
def test_each_call_owns_its_generator():
    np.random.seed(0)
    expected = np.random.rand()
    np.random.seed(0)
    _new(_items())
    assert np.random.rand() == expected
