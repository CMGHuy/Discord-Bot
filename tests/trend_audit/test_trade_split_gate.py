import dataclasses

import numpy as np
import pytest

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit import trade_split as ts

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
LONG, SHORT = ts.LONG, ts.SHORT


def T(day, r, label, direction=LONG):
    return ts.TaggedTrade(day, day, direction, r, label)


LONGS = [T("2021-01-04", -1.0, D), T("2021-01-11", -1.0, D), T("2021-01-18", 1.0, D),
         T("2021-01-25", -1.0, D), T("2021-01-05", 1.0, N), T("2021-01-12", 2.0, U),
         T("2021-01-19", -1.0, N), T("2021-01-26", 1.0, N), T("2021-02-01", 0.5, N),
         T("2021-02-08", 1.0, X)]
SHORTS = [T("2021-01-04", 1.0, U, SHORT), T("2021-01-11", -1.0, N, SHORT)]


def test_split_buckets_longs_and_counts_unknown_as_not_against():
    r = ts.split("G1", LONGS + SHORTS, LONG)
    assert r.against == {"n": 4, "wins": 1, "win_rate": 0.25, "exp_r": -0.5, "total_r": -2.0}
    assert r.not_against == {"n": 6, "wins": 5, "win_rate": pytest.approx(5 / 6),
                             "exp_r": 0.75, "total_r": 4.5}
    assert (r.n_total, r.n_unknown, r.removed_share) == (10, 1, 0.4)
    assert r.diff == pytest.approx(-1.25)
    assert 9_900 < r.draws <= 10_000 and r.ci_low <= r.ci_high and 0 < r.p <= 1
    assert set(r.to_dict()) >= {"against", "not_against", "diff", "ci_high", "p"}


def test_split_interval_and_p_come_from_the_default_week_draws():
    hit = [t for t in LONGS if ts.against(t)]
    rest = [t for t in LONGS if not ts.against(t)]
    draws = ts.week_draws(rest, hit)
    r = ts.split("G1", LONGS, LONG)
    assert r.draws == len(draws)
    assert (r.ci_low, r.ci_high) == tuple(float(v) for v in np.percentile(draws, ts.CI))
    assert r.p == (1 + int(np.sum(draws >= 0))) / (len(draws) + 1)
    assert r.detector == "G1" and r.direction == LONG


def test_a_zero_r_trade_is_not_a_win():
    r = ts.split("G1", [T("2021-01-04", 0.0, D), T("2021-01-05", 0.0, N)], LONG)
    assert (r.against["wins"], r.against["win_rate"], r.not_against["wins"]) == (0, 0.0, 0)


def test_shorts_are_split_but_not_bootstrapped():
    r = ts.split("G1", LONGS + SHORTS, SHORT)
    assert (r.against["n"], r.not_against["n"], r.diff) == (1, 1, 2.0)
    assert (r.draws, r.ci_low, r.ci_high, r.p) == (0, None, None, None)


def test_an_empty_direction_reads_none():
    r = ts.split("G1", SHORTS, LONG)
    assert (r.n_total, r.removed_share, r.diff, r.draws, r.p) == (0, None, None, 0, None)
    assert r.against == {"n": 0, "wins": 0, "win_rate": None, "exp_r": None, "total_r": 0.0}


def test_one_empty_arm_reads_no_diff_and_no_draws():
    r = ts.split("G1", [T("2021-01-05", 1.0, N), T("2021-01-12", -1.0, U)], LONG)
    assert (r.against["n"], r.not_against["n"], r.removed_share) == (0, 2, 0.0)
    assert (r.diff, r.draws, r.ci_low, r.ci_high, r.p) == (None, 0, None, None, None)


def test_split_refuses_an_unknown_direction():
    with pytest.raises(ValueError):
        ts.split("G1", LONGS, "long")


def _mean_diff(base, comp):
    if not base or not comp:
        return None
    return np.mean([t.r_multiple for t in comp]) - np.mean([t.r_multiple for t in base])


def test_week_draws_match_week_cluster_bootstrap():
    hit = [t for t in LONGS if ts.against(t)]
    rest = [t for t in LONGS if not ts.against(t)]
    ours = ts.week_draws(rest, hit, n_resamples=300)
    ref = stats.week_cluster_bootstrap(rest, hit, _mean_diff, n_resamples=300, seed=42)
    np.testing.assert_allclose(ours, ref)


def test_week_draws_pass_the_seed_through():
    hit = [t for t in LONGS if ts.against(t)]
    rest = [t for t in LONGS if not ts.against(t)]
    ours = ts.week_draws(rest, hit, n_resamples=300, seed=7)
    ref = stats.week_cluster_bootstrap(rest, hit, _mean_diff, n_resamples=300, seed=7)
    np.testing.assert_allclose(ours, ref)
    assert ts.SEED == 42 and ts.RESAMPLES == 10_000


def test_draws_missing_an_arm_are_dropped():
    hit = [T("2021-01-04", -1.0, D)]
    rest = [T(f"2021-{m:02d}-15", 1.0, N) for m in range(1, 10)]
    draws = ts.week_draws(rest, hit, n_resamples=200)
    assert 0 < len(draws) < 200
    assert not np.isnan(draws).any()
    assert len(ts.week_draws([], [], n_resamples=50)) == 0


def _res(det="G1", n_against=30, diff=-0.3, ci_high=-0.05, direction=LONG, n_total=100):
    bucket = {"n": n_against, "wins": 0, "win_rate": None, "exp_r": None, "total_r": 0.0}
    return ts.SplitResult(detector=det, direction=direction, n_total=n_total, n_unknown=0,
                          against=bucket, not_against=bucket, removed_share=0.3, diff=diff,
                          ci_low=None, ci_high=ci_high, draws=100, p=0.01)


BASE = _res("G0", 40, -0.2, -0.01)


@pytest.mark.parametrize("change, q, failed", [
    ({}, 0.10, []),
    ({"n_against": 29}, 0.10, ["n"]),
    ({"diff": 0.0}, 0.10, ["diff", "baseline"]),
    ({"ci_high": 0.0}, 0.10, ["interval"]),
    ({"diff": -0.1}, 0.10, ["baseline"]),
    ({"diff": -0.2}, 0.10, []),
    ({"diff": 0.1 + 0.2 - 0.5}, 0.10, []),          # -0.19999999999999996: float tie
    ({}, 0.1 * 3 - 0.2, []),                         # 0.10000000000000003: float tie
    ({}, 0.11, ["q"]),
    ({}, None, ["q"]),
    ({"diff": None, "ci_high": None}, 0.05, ["diff", "interval", "baseline"]),
])
def test_stage3_gate(change, q, failed):
    ok, reasons = ts.stage3_gate(_res(**change), BASE, q)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


def test_a_baseline_without_a_diff_fails_the_baseline_rule():
    ok, reasons = ts.stage3_gate(_res(), dataclasses.replace(BASE, diff=None), 0.05)
    assert (ok, [r.split(":")[0] for r in reasons]) == (False, ["baseline"])


@pytest.mark.parametrize("det", ["G1", "G3", "G4", "D1", "D2", "D3"])
def test_every_gated_detector_can_pass(det):
    assert ts.stage3_gate(_res(det), BASE, 0.05) == (True, [])


def test_shorts_and_baselines_are_never_gated_and_trade_sets_must_match():
    assert ts.stage3_gate(_res(direction=SHORT), dataclasses.replace(BASE, direction=SHORT),
                          0.01) == (False, ["shorts: reported, not gated"])
    for det in ("G0", "G2", "D0"):
        assert ts.stage3_gate(_res(det), BASE, 0.01)[1][0].startswith("not gated:")
    with pytest.raises(ValueError):
        ts.stage3_gate(_res(n_total=99), BASE, 0.01)


def test_a_baseline_of_another_direction_is_refused():
    with pytest.raises(ValueError):
        ts.stage3_gate(_res(), dataclasses.replace(BASE, direction=SHORT), 0.01)
