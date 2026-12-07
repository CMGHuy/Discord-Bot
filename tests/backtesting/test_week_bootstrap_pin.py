"""v250 V250-4 (spec § B7.3): week_cluster_bootstrap's draws are pinned; about twenty
closed pre-registrations depend on them. v250 never edits it; this fails if anyone does."""
import datetime as dt
import hashlib
from typing import NamedTuple
import pytest

from swingbot.core.backtesting.instrument import stats

pytestmark = pytest.mark.invariant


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
