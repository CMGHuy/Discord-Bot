import json

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_metrics as gm
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.general_truth import TruthEpisode

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
CLOSES = [90, 92, 94, 96, 98, 100, 97, 94, 91, 88, 85, 82, 79, 76, 73, 70,
          74, 78, 82, 86, 90, 94, 98, 99, 100, 101, 101, 101, 101, 101]
IDX = pd.bdate_range("2020-01-01", periods=len(CLOSES))
CLOSE = pd.Series(CLOSES, index=IDX, dtype="float64")
DAY = list(IDX.date)
BEAR = TruthEpisode("bear", DAY[5], DAY[15], DAY[25], 100.0, 70.0, 0.30, 10)
COR = TruthEpisode("correction", DAY[24], DAY[28], DAY[29], 100.0, 89.0, 0.11, 4)


def series(default=N, *spans):
    values = [default] * len(IDX)
    for lo, hi, label in spans:
        values[lo:hi + 1] = [label] * (hi + 1 - lo)
    return pd.Series(values, index=IDX, dtype=object)


def one(states_, *, has_up=False, episode=BEAR):
    [hit] = gm.score_episodes(states_, [episode], CLOSE, has_up=has_up)
    return hit


def test_constants_are_the_spec():
    assert gm.LAG_MARGIN == 5
    assert gm.FA_RATIO == 1.5
    assert gm.KINDS == ("bear", "correction")


def test_a_hit_measures_entry_lag_bottom_risk_at_close_s_and_exit_lag():
    hit = one(series(N, (9, 18, D)))
    assert (hit.hit, hit.entry_lag, hit.exit_lag) == (True, 4, 4)
    assert hit.bottom_risk == pytest.approx((100 - 91) / 30)   # close s = position 8


def test_a_three_state_detector_exits_on_its_first_up():
    s = series(N, (9, 18, D), (22, 29, U))
    assert one(s, has_up=True).exit_lag == 7
    assert one(s, has_up=False).exit_lag == 4


def test_no_exit_reads_none():
    assert one(series(N, (9, 29, D))).exit_lag is None


def test_a_down_label_standing_at_the_peak_is_lag_zero_and_not_a_false_alarm():
    s = series(N, (3, 12, D))
    hit = one(s)
    assert (hit.hit, hit.entry_lag, hit.bottom_risk) == (True, 0, 0.0)
    assert gm.false_alarms(s, [BEAR]) == []


def test_a_miss_counts_the_full_peak_to_trough_length():
    hit = one(series(N, (16, 18, D)))
    assert (hit.hit, hit.entry_lag, hit.bottom_risk, hit.exit_lag) == (False, 10, None, None)


def test_unknown_is_never_a_down_call():
    assert one(series(X)).hit is False


def test_states_on_a_shorter_index_read_unknown_outside_it():
    s = series(N, (9, 18, D))
    assert one(s.iloc[8:]).entry_lag == 4
    assert one(s.iloc[10:]).entry_lag == 5


def test_false_alarms_are_down_runs_that_touch_no_drawdown():
    s = series(N, (1, 2, D), (7, 8, D), (16, 18, D), (26, 28, D), (29, 29, X))
    assert gm.false_alarms(s, [BEAR]) == [(DAY[1], DAY[2]), (DAY[16], DAY[18]), (DAY[26], DAY[28])]


def test_a_run_inside_a_still_open_episode_is_not_a_false_alarm():
    open_ = TruthEpisode("correction", DAY[25], DAY[28], None, 101.0, 90.0, 0.11, 3)
    s = series(N, (1, 2, D), (26, 28, D))
    assert gm.false_alarms(s, [BEAR, open_]) == [(DAY[1], DAY[2])]


def test_a_run_reaching_the_last_session_is_closed_there():
    assert gm.false_alarms(series(N, (27, 29, D)), []) == [(DAY[27], DAY[29])]


def test_swing_agreement_credits_neutral_half_and_excludes_unknown():
    idx = IDX[:4]
    swings = pd.DataFrame({"truth": [U, U, D, D], "swing_len": [3, 3, 70, 70],
                           "length_group": ["<20", "<20", ">60", ">60"]}, index=idx)
    labels = pd.Series([U, N, D, X], index=idx, dtype=object)
    out = gm.swing_agreement(labels, swings)
    assert set(out) == {"all", "<20", "20-60", ">60"}
    assert out["all"] == {"share": pytest.approx(2.5 / 3), "n": 3, "unknown": 1}
    assert out["<20"] == {"share": 0.75, "n": 2, "unknown": 0}
    assert out["20-60"] == {"share": None, "n": 0, "unknown": 0}
    assert out[">60"] == {"share": 1.0, "n": 1, "unknown": 1}


def _swings():
    truth = [U] * 5 + [D] * 10 + [U] * 15
    return pd.DataFrame({"truth": truth, "swing_len": [5] * 30, "length_group": ["<20"] * 30},
                        index=IDX)


def _general(states_=None, all_episodes=(BEAR, COR)):
    s = series(N, (9, 18, D)) if states_ is None else states_
    return gm.score_general("G1", s, [BEAR, COR], CLOSE, _swings(), has_up=True,
                            all_episodes=list(all_episodes))


def test_score_general_pools_misses_at_full_length_and_splits_by_kind():
    score = _general()
    assert score.n_episodes == 2 and score.misses == 1
    assert score.pooled_lag == {"median": 4.0, "q1": 4.0, "q3": 4.0, "n": 2}
    assert score.misses_by_kind == {"bear": 0, "correction": 1}
    assert score.lag_by_kind["correction"]["median"] == 4.0
    assert score.bottom_risk_by_kind["correction"] == {"median": None, "q1": None, "q3": None, "n": 0}
    assert score.exit_lag_by_kind["bear"]["never"] == 1      # has_up and no UP after the trough


def test_score_general_fills_the_remaining_fields_and_round_trips_through_json():
    score = _general()
    assert score.false_alarms == []
    assert score.swing["all"]["n"] == 30
    assert score.unknown_sessions == 0
    assert [e["hit"] for e in score.episodes] == [True, False]
    assert gm.GeneralScore.from_dict(json.loads(json.dumps(score.to_dict()))) == score


def test_score_general_reads_false_alarms_against_all_episodes_not_the_scored_ones():
    open_ = TruthEpisode("correction", DAY[1], DAY[2], None, 92.0, 90.0, 0.02, 1)
    score = _general(series(N, (1, 2, D), (9, 18, D)), all_episodes=(BEAR, COR, open_))
    assert score.false_alarms == []
    assert score.n_episodes == 2


def test_a_run_touching_the_window_only_at_its_edges_is_not_a_false_alarm():
    assert gm.false_alarms(series(N, (4, 5, D)), [BEAR]) == []     # ends on the peak
    assert gm.false_alarms(series(N, (15, 16, D)), [BEAR]) == []   # starts on the trough


def test_a_first_down_on_the_trough_itself_is_a_hit():
    hit = one(series(N, (15, 16, D)))
    assert (hit.hit, hit.entry_lag) == (True, 10)


def _score(det, lag, fa, misses, n=8):
    return gm.GeneralScore(detector=det, has_up=True, n_episodes=n,
                           pooled_lag={"median": lag, "q1": None, "q3": None, "n": n},
                           misses=misses, false_alarms=[["2020-01-01", "2020-01-02"]] * fa)


G0 = _score("G0", 40.0, 4, 2)


@pytest.mark.parametrize("lag, fa, misses, failed", [
    (35.0, 6, 2, []),                                  # every bound met exactly
    (35.5, 6, 2, ["lag"]),
    (35.0, 7, 2, ["false alarms"]),
    (35.0, 6, 3, ["misses"]),
    (None, 6, 2, ["lag"]),
    (36.0, 7, 3, ["lag", "false alarms", "misses"]),
])
def test_stage1_general_gate(lag, fa, misses, failed):
    ok, reasons = gm.stage1_general_gate(_score("G1", lag, fa, misses), G0)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


def test_a_baseline_without_false_alarms_allows_none():
    base = _score("G0", 40.0, 0, 2)
    assert gm.stage1_general_gate(_score("G3", 30.0, 0, 2), base) == (True, [])
    assert gm.stage1_general_gate(_score("G3", 30.0, 1, 2), base)[0] is False


@pytest.mark.parametrize("det", ["G0", "G2"])
def test_the_baseline_and_the_reference_are_never_gated(det):
    ok, reasons = gm.stage1_general_gate(_score(det, 1.0, 0, 0), G0)
    assert ok is False and reasons[0].startswith("not gated:")


def test_different_episode_sets_refuse():
    with pytest.raises(ValueError):
        gm.stage1_general_gate(_score("G4", 30.0, 0, 0, n=7), G0)


def test_general_lag_at_exactly_the_margin_passes_despite_float_rounding():
    # 10.7 - 5 rounds below 5.7, so an exact tie would read as a miss without a tolerance.
    assert gm.stage1_general_gate(_score("G1", 5.7, 6, 2), _score("G0", 10.7, 4, 2)) == (True, [])
