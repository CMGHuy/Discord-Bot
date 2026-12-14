import dataclasses
import inspect
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from scripts.research import regime_base_rates as rbr
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import forecast as fc
from swingbot.core.backtesting.trend_audit import states

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def test_constants_and_seeds_are_the_spec():
    assert (fc.GENERAL_HORIZON, fc.INTRADAY_HORIZON, fc.BLOCK_GENERAL) == (20, 4, 20)
    assert fc.MAX_ABSTAIN == 0.50 and fc.CI == (2.5, 97.5)
    params = inspect.signature(fc.block_bootstrap).parameters
    assert params["seed"].default == ta.SEED == 42
    assert params["n_resamples"].default == ta.RESAMPLES == 10_000


def test_general_forward_anchors_at_close_s_and_drops_windows_past_the_end():
    idx = pd.bdate_range("2023-11-01", periods=30)
    closes = pd.Series([100.0 + i for i in range(30)], index=idx)
    fwd = fc.general_forward(closes)
    assert np.isnan(fwd.iloc[0]) and fwd.iloc[1] == pytest.approx(20.0)   # 120 / 100
    assert fwd.notna().sum() == 10 and fwd.iloc[11:].isna().all()
    expected = rbr.forward_returns(pd.DataFrame({"Close": closes}), list(idx.date),
                                   horizons=(20,), lag=1)[20]
    assert list(fwd.dropna()) == pytest.approx(expected)


def _session(day: date, closes):
    idx = pd.date_range(f"{day.isoformat()} 09:30", periods=len(closes), freq="15min")
    return pd.DataFrame({"Close": [float(c) for c in closes],
                         "session": pd.Series([day] * len(closes), index=idx, dtype=object)},
                        index=idx)


BARS = pd.concat([_session(date(2020, 1, 2), range(100, 110)),
                  _session(date(2020, 1, 3), range(200, 210))])


def test_intraday_forward_stays_inside_the_session_and_drops_the_close():
    fwd = fc.intraday_forward(BARS)
    assert fwd.iloc[1] == pytest.approx(100 * (104 / 100 - 1))
    finite = fwd.notna().to_numpy()
    assert list(finite[:10]) == [False] + [True] * 6 + [False] * 3
    assert list(finite[10:]) == [False] + [True] * 6 + [False] * 3


def test_intraday_forward_skips_a_window_across_a_missing_bar():
    fwd = fc.intraday_forward(BARS.iloc[:10].drop(BARS.index[3]))
    assert list(fwd.dropna().index) == [BARS.index[5], BARS.index[6]]
    assert fwd[BARS.index[5]] == pytest.approx(100 * (108 / 104 - 1))


def test_blocks():
    idx = pd.bdate_range("2020-01-01", periods=45)
    assert list(fc.general_blocks(idx)) == [0] * 20 + [1] * 20 + [2] * 5
    assert list(fc.intraday_blocks(BARS)) == list(BARS["session"])


def test_spread_drops_other_states_and_non_finite_returns():
    idx = pd.bdate_range("2020-01-01", periods=7)
    labels = pd.Series([U, U, D, D, N, X, D], index=idx, dtype=object)
    fwd = pd.Series([2.0, 4.0, -1.0, 1.0, 100.0, 100.0, np.nan], index=idx)
    assert fc.spread(labels, fwd, up=U, down=D) == 3.0
    assert fc.spread(labels, fwd, up=N, down=D) == 100.0
    assert fc.spread(labels.replace(D, N), fwd, up=U, down=D) is None


def _blocked(n_blocks, rows):
    """rows: per block a list of (state, fwd)."""
    idx = pd.bdate_range("2020-01-01", periods=n_blocks * len(rows[0]))
    flat = [r for block in rows for r in block]
    labels = pd.Series([s for s, _ in flat], index=idx, dtype=object)
    fwd = pd.Series([f for _, f in flat], index=idx, dtype="float64")
    return labels, fwd, fc.general_blocks(idx, size=len(rows[0]))


def test_a_constant_spread_survives_every_draw():
    labels, fwd, blocks = _blocked(10, [[(U, 2.0), (D, 1.0)]] * 10)
    draws = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert len(draws) == 200 and np.all(draws == 1.0)


def test_draws_without_a_down_row_are_dropped_and_the_seed_reproduces():
    rows = [[(D, -1.0), (D, -2.0)]] + [[(U, float(k)), (U, k + 0.5)] for k in range(9)]
    labels, fwd, blocks = _blocked(10, rows)
    draws = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert 0 < len(draws) < 200
    again = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert np.array_equal(draws, again)
    other = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200, seed=7)
    assert not np.array_equal(draws, other)


def test_no_usable_rows_give_no_draws():
    labels, fwd, blocks = _blocked(2, [[(N, 1.0)]] * 2)
    assert len(fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=50)) == 0


def test_one_sided_p_counts_the_null_side_plus_one():
    draws = np.array([0.5, 1.0, -0.2, 0.0])
    assert fc.one_sided_p(draws, null_at_or_above=False) == pytest.approx(3 / 5)
    assert fc.one_sided_p(draws, null_at_or_above=True) == pytest.approx(4 / 5)
    assert fc.one_sided_p(np.array([]), null_at_or_above=False) is None


IDX40 = pd.bdate_range("2020-01-01", periods=40)
CHALLENGER = pd.Series([U if i % 2 == 0 else D for i in range(40)], index=IDX40, dtype=object)
FWD40 = pd.Series([1.0 if i % 2 == 0 else -1.0 for i in range(40)], index=IDX40)
G0 = pd.Series([D if i in (1, 3) else X if i >= 38 else N for i in range(40)], index=IDX40,
               dtype=object)
BLOCKS40 = fc.general_blocks(IDX40, size=4)


def _result(labels=CHALLENGER, detector="G1"):
    return fc.forecast(detector, labels, G0, FWD40, BLOCKS40, has_up=True)


def test_forecast_compares_on_the_same_sessions_as_the_baseline():
    r = _result()
    assert (r.up, r.down, r.n, r.n_up, r.n_down) == (U, D, 40, 20, 20)
    assert r.abstain_share == 0.0 and r.spread == 2.0
    assert (r.ci_low, r.ci_high, r.draws) == (2.0, 2.0, 10_000)
    assert r.p == pytest.approx(1 / 10_001)
    assert r.n_same == 38 and r.spread_same == 2.0
    assert r.baseline_spread_same == pytest.approx(1 + 2 / 36)
    assert set(r.to_dict()) >= {"detector", "spread", "ci_low", "p", "abstain_share"}


def test_the_baseline_compares_not_down_with_down():
    r = fc.forecast("G0", G0, G0, FWD40, BLOCKS40, has_up=False)
    assert (r.up, r.down) == (N, D)
    assert r.abstain_share == pytest.approx(2 / 40)


def test_a_detector_that_abstains_often_reports_it():
    labels = CHALLENGER.copy()
    labels.iloc[:25] = N
    assert _result(labels).abstain_share == pytest.approx(25 / 40)


PASS = _result()


@pytest.mark.parametrize("change, failed", [
    ({}, []),
    ({"spread": 0.0}, ["spread"]),
    ({"ci_low": 0.0}, ["interval"]),
    ({"spread_same": 1.0}, ["baseline"]),
    ({"spread_same": 1 + 2 / 36}, []),
    ({"abstain_share": 0.50}, []),
    ({"abstain_share": 0.51}, ["abstain"]),
    ({"spread": None, "ci_low": None, "spread_same": None}, ["spread", "interval", "baseline"]),
])
def test_stage2_gate(change, failed):
    ok, reasons = fc.stage2_gate(dataclasses.replace(PASS, **change))
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


@pytest.mark.parametrize("det", ["G0", "G2", "D0"])
def test_baselines_and_the_reference_are_never_gated(det):
    ok, reasons = fc.stage2_gate(dataclasses.replace(PASS, detector=det))
    assert ok is False and reasons[0].startswith("not gated:")


def test_general_forward_honours_the_horizon_argument():
    idx = pd.bdate_range("2023-11-01", periods=6)
    closes = pd.Series([100.0, 110.0, 121.0, 133.1, 146.41, 161.051], index=idx)
    fwd = fc.general_forward(closes, horizon=2)
    assert list(fwd.index) == list(idx)
    assert list(fwd.notna()) == [False, True, True, True, True, False]
    assert fwd.iloc[1] == pytest.approx(21.0) and fwd.iloc[4] == pytest.approx(21.0)


def test_general_forward_of_a_series_too_short_is_all_nan():
    idx = pd.bdate_range("2023-11-01", periods=5)
    assert fc.general_forward(pd.Series([1.0] * 5, index=idx)).isna().all()


def test_intraday_forward_honours_the_horizon_argument():
    fwd = fc.intraday_forward(BARS.iloc[:10], horizon=2)
    assert list(fwd.notna()) == [False] + [True] * 8 + [False]
    assert fwd.iloc[8] == pytest.approx(100 * (109 / 107 - 1))


def test_intraday_forward_of_a_tiny_frame_is_all_nan():
    assert fc.intraday_forward(BARS.iloc[:3]).isna().all()


def test_draws_span_several_chunks_and_keep_the_requested_count():
    labels, fwd, blocks = _blocked(10, [[(U, 2.0), (D, 1.0)]] * 10)
    draws = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=2_500)
    assert len(draws) == 2_500


def test_a_baseline_with_an_up_state_uses_its_own_pair():
    r = fc.forecast("G1", CHALLENGER, CHALLENGER, FWD40, BLOCKS40, has_up=True,
                    baseline_has_up=True)
    assert r.n_same == 40 and r.baseline_spread_same == 2.0


def test_the_gate_treats_a_float_tie_as_inclusive():
    tie = dataclasses.replace(PASS, spread_same=PASS.baseline_spread_same * (1 - 1e-15),
                              abstain_share=math.nextafter(fc.MAX_ABSTAIN, 1.0))
    assert fc.stage2_gate(tie) == (True, [])

