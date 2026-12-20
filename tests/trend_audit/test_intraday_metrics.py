import json
from datetime import date, time

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_metrics as im
from swingbot.core.backtesting.trend_audit import states

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
A, B, C = date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)


def _idx(day):
    return pd.date_range(f"{day.isoformat()} 09:30", periods=12, freq="15min")


IDX = _idx(A).append(_idx(B))
TRUTH = pd.DataFrame({
    # Session A: UP leg (bars 0-3), DOWN turn at bar 4 (bars 4-8), UP turn at bar 9 (9-11).
    # Session B: one UP leg.
    "truth": [U] * 4 + [D] * 5 + [U] * 3 + [U] * 12,
    "leg_id": [0] * 4 + [1] * 5 + [2] * 3 + [3] * 12,
    "leg_len": [5] * 4 + [5] * 5 + [3] * 3 + [13] * 12,
    "turn": [False] * 4 + [True] + [False] * 4 + [True] + [False] * 14,
    "session": [A] * 12 + [B] * 12,
    "bar_no": list(range(12)) * 2,
}, index=IDX)
TABLE = pd.DataFrame({"range_pct": [0.01, 0.02], "vol_group": ["low", "high"],
                      "coarse": [U, U], "open_to_close": [D, U], "legs": [3, 1]},
                     index=pd.Index([A, B], dtype=object))


def st(*session_a, session_b=(U,) * 12):
    return pd.Series([*session_a, *session_b], index=IDX, dtype=object)


STATES = st(N, N, N, N, N, N, D, D, D, D, D, D)


def _b_with(pos, value):
    """Session B all UP except bar `pos` (0 = 09:30, 3 = 10:15, 10 = 12:00)."""
    bars = [U] * 12
    bars[pos] = value
    return tuple(bars)


def test_constants_are_the_spec():
    assert im.LAG_MARGIN_BARS == 1
    assert im.WHIPSAW_RATIO == 1.5
    assert im.FIRST_HOUR_STARTS == (time(9, 30), time(10, 15))
    assert im.NOON == time(12, 0)


def test_agreement_credits_neutral_half():
    assert im.agreement(STATES, TRUTH) == {"share": 0.75, "n": 24, "unknown": 0,
                                           "unknown_share": 0.0}


def test_agreement_excludes_unknown_and_reports_its_share():
    out = im.agreement(st(X, X, N, N, N, N, D, D, D, D, D, D), TRUTH)
    assert out == {"share": pytest.approx(17 / 22), "n": 22, "unknown": 2,
                   "unknown_share": pytest.approx(2 / 24)}


def test_agreement_under_a_mask_and_on_states_missing_bars():
    mask = pd.Series(TRUTH["session"] == B, index=IDX)
    assert im.agreement(STATES, TRUTH, mask=mask)["share"] == 1.0
    out = im.agreement(STATES.iloc[12:], TRUTH)
    assert (out["n"], out["unknown"]) == (12, 12)


def test_agreement_mask_missing_bars_count_as_false():
    mask = pd.Series(True, index=IDX[6:9])          # three DOWN bars of session A only
    assert im.agreement(STATES, TRUTH, mask=mask) == {"share": 1.0, "n": 3, "unknown": 0,
                                                      "unknown_share": 0.0}


def test_agreement_on_no_bars_is_none():
    assert im.agreement(STATES, TRUTH.iloc[:0]) == {"share": None, "n": 0, "unknown": 0,
                                                    "unknown_share": None}


def test_turn_lags_hit_and_a_miss_at_full_leg_length():
    assert im.turn_lags(STATES, TRUTH) == [im.TurnLag(IDX[4], D, 2, True),
                                           im.TurnLag(IDX[9], U, 3, False)]


def test_a_detector_already_reading_the_turn_direction_has_lag_zero():
    lags = im.turn_lags(st(N, N, N, N, D, D, D, D, D, U, U, U), TRUTH)
    assert [(t.lag, t.hit) for t in lags] == [(0, True), (0, True)]


def test_a_hit_on_the_last_bar_of_a_leg_ending_the_frame():
    lags = im.turn_lags(st(N, N, N, N, N, N, D, D, D, D, D, U), TRUTH.iloc[:12])
    assert lags[-1] == im.TurnLag(IDX[9], U, 2, True)


def test_a_missing_bar_inside_a_leg_shortens_it_and_shifts_nothing():
    keep = [i for i in range(24) if i != 5]
    lags = im.turn_lags(STATES.iloc[keep], TRUTH.iloc[keep])
    assert [(t.lag, t.hit) for t in lags] == [(1, True), (3, False)]


def test_flips_stay_inside_a_session_and_skip_unknown():
    assert im.flips(STATES, TRUTH) == 1                        # N -> D in A; A->B is no flip
    assert im.flips(st(X, N, N, N, N, N, D, D, D, D, D, D), TRUTH) == 1
    assert im.whipsaw(STATES, TRUTH) == pytest.approx(1 / 4)    # four legs


def test_a_change_across_an_unknown_bar_is_no_flip():
    assert im.flips(st(N, N, N, N, N, X, D, D, D, D, D, D), TRUTH) == 0


def test_whipsaw_without_legs_is_none():
    assert im.whipsaw(STATES.iloc[:0], TRUTH.iloc[:0]) is None


def test_first_hour_scores_bars_closing_0945_to_1030_and_reports_unknown():
    assert im.first_hour(STATES, TRUTH)["share"] == 0.75                 # (4 x 0.5 + 4) / 8
    out = im.first_hour(st(X, X, N, N, N, N, D, D, D, D, D, D, session_b=(X, X) + (U,) * 10), TRUTH)
    assert (out["n"], out["unknown"], out["unknown_share"]) == (4, 4, 0.5)


@pytest.mark.parametrize("pos, unknown", [(0, 1), (3, 1), (4, 0)])
def test_first_hour_window_edges(pos, unknown):
    # 09:30 and 10:15 starts are inside, the 10:30 start is outside.
    out = im.first_hour(st(*(U,) * 12, session_b=_b_with(pos, X)), TRUTH)
    assert (out["n"] + out["unknown"], out["unknown"]) == (8, unknown)


def test_session_direction_reads_the_noon_bar():
    assert im.session_direction(STATES, TABLE) == {"share": 1.0, "n": 2, "unknown": 0, "missing": 0}
    assert im.session_direction(STATES, TABLE, column="coarse")["share"] == 0.5


@pytest.mark.parametrize("pos, share", [(9, 1.0), (11, 1.0), (10, 0.5)])
def test_session_direction_reads_only_the_noon_bar(pos, share):
    # Session B's open_to_close is UP; a DOWN at 11:45 (9) or 12:15 (11) is not read.
    out = im.session_direction(st(*(D,) * 12, session_b=_b_with(pos, D)), TABLE)
    assert out["share"] == share


def test_session_direction_counts_an_unknown_noon_state_apart():
    out = im.session_direction(st(*(D,) * 12, session_b=_b_with(10, X)), TABLE)
    assert out == {"share": 1.0, "n": 1, "unknown": 1, "missing": 0}


def test_a_session_without_a_noon_bar_is_missing():
    table = pd.concat([TABLE, pd.DataFrame({"range_pct": [0.03], "vol_group": ["mid"],
                                            "coarse": [D], "open_to_close": [D], "legs": [2]},
                                           index=pd.Index([C], dtype=object))])
    out = im.session_direction(STATES.drop(IDX[22]), table)
    assert out == {"share": 1.0, "n": 1, "unknown": 0, "missing": 2}


def test_score_intraday_splits_by_volatility_and_round_trips_through_json():
    score = im.score_intraday("D1", STATES, TRUTH, TABLE)
    assert score.turn_lag == {"median": 2.5, "q1": 2.25, "q3": 2.75, "n": 2, "misses": 1}
    assert (score.flips, score.legs, score.whipsaw) == (1, 4, 0.25)
    assert score.coarse_direction["share"] == 0.5
    assert score.by_vol["low"]["lag"]["n"] == 2
    assert score.by_vol["high"]["whipsaw"] == 0.0
    assert score.by_vol["mid"]["agreement"]["n"] == 0
    assert score.by_vol["mid"]["whipsaw"] is None
    assert score.unknown_bars == 0
    assert im.IntradayScore.from_dict(json.loads(json.dumps(score.to_dict()))) == score


def test_score_intraday_reports_each_figure_for_its_detector():
    score = im.score_intraday("D3", st(X, N, N, N, N, N, D, D, D, D, D, D), TRUTH, TABLE)
    assert score.detector == "D3"
    assert score.unknown_bars == 1
    assert score.agreement["unknown"] == 1
    assert score.first_hour["unknown"] == 1
    assert score.session_direction == {"share": 1.0, "n": 2, "unknown": 0, "missing": 0}
    assert score.by_vol["low"]["whipsaw"] == pytest.approx(1 / 3)
    assert score.by_vol["mid"]["lag"] == {"median": None, "q1": None, "q3": None,
                                          "n": 0, "misses": 0}


def _score(det, lag, whip, n=40):
    return im.IntradayScore(detector=det, whipsaw=whip,
                            turn_lag={"median": lag, "q1": None, "q3": None, "n": n, "misses": 0})


D0 = _score("D0", 3.0, 0.5)


@pytest.mark.parametrize("lag, whip, failed", [
    (2.0, 0.75, []),                              # both bounds met exactly
    (2.5, 0.75, ["lag"]),
    (2.0, 0.76, ["whipsaw"]),
    (None, 0.75, ["lag"]),
    (2.0, None, ["whipsaw"]),
    (3.0, 1.0, ["lag", "whipsaw"]),
])
def test_stage1_intraday_gate(lag, whip, failed):
    ok, reasons = im.stage1_intraday_gate(_score("D2", lag, whip), D0)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


@pytest.mark.parametrize("detector", ["D1", "D2", "D3"])
def test_each_gated_detector_can_pass(detector):
    assert im.stage1_intraday_gate(_score(detector, 2.0, 0.75), D0) == (True, [])


@pytest.mark.parametrize("base_lag, base_whip, failed", [
    (None, 0.5, ["lag"]),
    (3.0, None, ["whipsaw"]),
])
def test_a_baseline_without_a_figure_fails_that_bound(base_lag, base_whip, failed):
    ok, reasons = im.stage1_intraday_gate(_score("D1", 1.0, 0.1), _score("D0", base_lag, base_whip))
    assert ok is False
    assert [r.split(":")[0] for r in reasons] == failed


def test_d0_is_never_gated_and_turn_counts_must_match():
    ok, reasons = im.stage1_intraday_gate(_score("D0", 1.0, 0.1), D0)
    assert ok is False and reasons[0].startswith("not gated:")
    with pytest.raises(ValueError):
        im.stage1_intraday_gate(_score("D3", 1.0, 0.1, n=39), D0)


def test_whipsaw_at_exactly_the_ratio_passes_despite_float_rounding():
    # 45 flips vs D0's 30 over 100 legs: 0.45 == 1.5 x 0.3, but 1.5 * 0.3 rounds to 0.44999999999999996.
    ok, reasons = im.stage1_intraday_gate(_score("D1", 1.0, 45 / 100), _score("D0", 3.0, 30 / 100))
    assert (ok, reasons) == (True, [])


def test_lag_at_exactly_the_margin_passes_despite_float_rounding():
    # 2.3 - 1 rounds to 1.2999999999999998, below the challenger's 1.3.
    assert im.stage1_intraday_gate(_score("D2", 1.3, 0.1), _score("D0", 2.3, 0.5)) == (True, [])
