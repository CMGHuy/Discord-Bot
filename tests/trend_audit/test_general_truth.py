from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_truth as gt
from swingbot.core.backtesting.trend_audit import peaks

PATH = [100, 110, 120, 107, 95, 105, 115, 110, 103, 118, 130]


def _closes(values, start="2000-01-03") -> pd.Series:
    idx = pd.bdate_range(start, periods=len(values), name="Date")
    return pd.Series([float(v) for v in values], index=idx, name="Close")


def test_constants():
    assert (peaks.TRIGGER, peaks.REARM, peaks.EPS) == (0.10, 0.20, 1e-12)
    assert (gt.BEAR_DEPTH, gt.CORRECTION_DEPTH) == (0.20, 0.10)
    assert gt.ANCHORS == ("rearm", "ath")


def test_running_peak_rearms_after_a_20pct_rally_from_the_trough():
    got = peaks.running_peak(_closes(PATH))
    assert list(got) == [100, 110, 120, 120, 120, 120, 115, 115, 115, 118, 130]


def test_running_peak_ath_never_rearms():
    got = peaks.running_peak(_closes(PATH), rearm=None)
    assert list(got) == [100, 110, 120, 120, 120, 120, 120, 120, 120, 120, 130]


def test_a_19pct_rally_does_not_rearm_and_20pct_does():
    got = peaks.running_peak(_closes([100, 70, 83, 84.1, 80]))
    assert list(got) == [100, 100, 100, 84.1, 84.1]


def test_an_exact_20pct_rally_rearms_despite_float_error():
    assert 84 / 70 - 1.0 < peaks.REARM
    got = peaks.running_peak(_closes([100, 70, 84]))
    assert list(got) == [100, 100, 84]


def test_a_new_high_resets_the_trough():
    got = peaks.running_peak(_closes([100, 70, 101, 90, 95]))
    assert list(got) == [100, 100, 101, 101, 101]


@pytest.mark.parametrize("trough,rally,peak_after", [(81, 98.01, 98.01), (81.5, 99, 100)])
def test_rearm_needs_the_trigger_drop_and_it_is_inclusive(trough, rally, peak_after):
    # 1 - 81/100 == 0.18999999999999995: only the EPS slack opens the episode.
    got = peaks.running_peak(_closes([100, trough, rally]), trigger=0.19)
    assert list(got) == [100, 100, peak_after]


def test_running_peak_output_is_float64_on_the_same_index():
    closes = _closes([1, 2, 3])
    for rearm in (peaks.REARM, None):
        got = peaks.running_peak(closes, rearm=rearm)
        assert got.dtype == "float64"
        assert got.index.equals(closes.index)


@pytest.mark.parametrize("rearm", [peaks.REARM, None])
def test_running_peak_of_an_empty_series_is_empty(rearm):
    got = peaks.running_peak(_closes([]), rearm=rearm)
    assert got.empty and got.dtype == "float64"


def test_running_peak_is_causal():
    closes = _closes(PATH)
    full = peaks.running_peak(closes)
    for cut in range(1, len(PATH)):
        part = peaks.running_peak(closes.iloc[:cut])
        assert list(part) == list(full.iloc[:cut])


def test_running_peak_rejects_nan():
    with pytest.raises(ValueError):
        peaks.running_peak(_closes([100, float("nan"), 90]))


def test_rearm_episodes_split_a_bear_and_a_later_correction():
    bear, corr = gt.drawdown_episodes(_closes(PATH))
    assert (bear.kind, bear.peak, bear.trough, bear.end) == (
        "bear", date(2000, 1, 5), date(2000, 1, 7), date(2000, 1, 11))
    assert (bear.peak_close, bear.trough_close, bear.sessions) == (120.0, 95.0, 2)
    assert bear.depth == pytest.approx(1 - 95 / 120)
    assert (corr.kind, corr.peak, corr.trough, corr.end) == (
        "correction", date(2000, 1, 11), date(2000, 1, 13), date(2000, 1, 14))
    assert (corr.peak_close, corr.trough_close, corr.sessions) == (115.0, 103.0, 2)


def test_ath_episodes_merge_into_one_bear():
    (only,) = gt.drawdown_episodes(_closes(PATH), anchor="ath")
    assert (only.kind, only.peak, only.trough, only.end) == (
        "bear", date(2000, 1, 5), date(2000, 1, 7), date(2000, 1, 17))


def test_unknown_anchor_is_rejected():
    with pytest.raises(ValueError):
        gt.drawdown_episodes(_closes(PATH), anchor="max")


@pytest.mark.parametrize("anchor", gt.ANCHORS)
def test_empty_closes_have_no_episodes(anchor):
    assert gt.drawdown_episodes(_closes([]), anchor=anchor) == []


@pytest.mark.parametrize("trough,kind", [(80, "bear"), (90, "correction"), (91, None)])
def test_depth_thresholds_are_inclusive(trough, kind):
    got = gt.drawdown_episodes(_closes([100, trough, 101]))
    assert [e.kind for e in got] == ([kind] if kind else [])


def test_the_trough_is_the_first_lowest_close():
    (ep,) = gt.drawdown_episodes(_closes([100, 85, 90, 85, 101]))
    assert (ep.trough, ep.sessions) == (date(2000, 1, 4), 1)


def test_an_equal_high_ends_the_episode():
    (ep,) = gt.drawdown_episodes(_closes([100, 85, 100, 95]))
    assert (ep.kind, ep.end) == ("correction", date(2000, 1, 5))


def test_open_episode_has_no_end_and_is_not_scored():
    eps = gt.drawdown_episodes(_closes([100, 120, 90, 95]))
    assert [(e.kind, e.end) for e in eps] == [("bear", None)]
    assert gt.scored_episodes(eps, date(1990, 1, 1), date(2030, 1, 1)) == []
    assert eps[0].to_dict() == {
        "kind": "bear", "peak": "2000-01-04", "trough": "2000-01-05", "end": None,
        "peak_close": 120.0, "trough_close": 90.0, "depth": pytest.approx(0.25),
        "sessions": 1}


def test_closed_episode_to_dict_has_an_iso_end():
    bear, _ = gt.drawdown_episodes(_closes(PATH))
    assert bear.to_dict()["end"] == "2000-01-11"


def test_scored_episodes_drop_peaks_before_start_and_troughs_after_end():
    bear, corr = gt.drawdown_episodes(_closes(PATH))
    assert gt.scored_episodes([bear, corr], date(2000, 1, 1), date(2000, 12, 31)) == [bear, corr]
    assert gt.scored_episodes([bear, corr], date(2000, 1, 6), date(2000, 12, 31)) == [corr]
    assert gt.scored_episodes([bear, corr], date(2000, 1, 1), date(2000, 1, 12)) == [bear]


def test_scored_episode_window_bounds_are_inclusive():
    bear, corr = gt.drawdown_episodes(_closes(PATH))
    assert gt.scored_episodes([bear, corr], date(2000, 1, 5), date(2000, 1, 13)) == [bear, corr]
