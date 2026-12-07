"""v250 V250-4 (spec § A3, § B6): cancel-precision on the vectorised bootstrap. Sample
statistics exact on headline, cards and splits (baseline: the V250-1 golden); band edges
within the spec tolerance of the old loop."""
import numpy as np
import pytest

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


@pytest.mark.invariant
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


@pytest.mark.invariant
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
