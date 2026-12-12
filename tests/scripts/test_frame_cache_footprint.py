"""v264 V264-17: bytes per cached frame and the largest multiplier that fits."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from scripts.perf import frame_cache_footprint as fcf  # noqa: E402


def test_three_fits_at_half_a_megabyte_per_frame():
    # 194 extra frames * 0.5 = 97 MB; (964 + 97) * 1.25 = 1326.25 <= 1400; 4 needs 172 MB.
    assert fcf.max_multiplier(0.5) == 3


def test_small_frames_allow_a_larger_multiplier():
    # m=12: (1800 - 256) * 0.1 = 154.4 -> 1398.0; m=13: 169.4 -> 1416.75
    assert fcf.max_multiplier(0.1) == 12


def test_the_boundary_itself_fits():
    # (960 + (4*104 - 256) * 0.25) * 1.25 == 1250.0 exactly
    assert fcf.fits(4, 0.25, n_tickers=104, peak_mb=960.0, ceiling_mb=1250.0, headroom=1.25, floor=256)
    assert fcf.max_multiplier(0.25, n_tickers=104, peak_mb=960.0, ceiling_mb=1250.0) == 4


@pytest.mark.parametrize("mb,expected", [(0.804, True), (0.81, False)])
def test_three_times_150_around_the_threshold(mb, expected):
    assert fcf.fits(3, mb, n_tickers=150, peak_mb=964.0, ceiling_mb=1400.0, headroom=1.25,
                    floor=256) is expected


def test_frames_under_the_floor_earn_no_memory_credit():
    # 150 - 256 < 0 clamps to 0, so a peak already over budget stays over it.
    assert not fcf.fits(1, 2.0, n_tickers=150, peak_mb=1200.0, ceiling_mb=1400.0, headroom=1.25,
                        floor=256)


def test_nothing_fits_falls_back_to_the_floor_equivalent():
    assert fcf.max_multiplier(0.5, peak_mb=1200.0) == 1            # 256 // 150
    assert fcf.max_multiplier(0.5, n_tickers=300, peak_mb=1200.0) == 0


def test_a_huge_frame_still_keeps_the_floor_equivalent():
    assert fcf.max_multiplier(50.0, n_tickers=100) == 2             # 256 // 100, 2*100 < 256


@pytest.mark.parametrize("kwargs", [{"mb_per_frame": 0.0}, {"mb_per_frame": -1.0},
                                    {"mb_per_frame": 0.5, "n_tickers": 0}])
def test_invalid_inputs_raise(kwargs):
    with pytest.raises(ValueError):
        fcf.max_multiplier(**kwargs)


def _frame():
    return pd.DataFrame({c: [1.0] * 1000 for c in ("Open", "High", "Low", "Close", "Volume")})


def _hooks(rss_values, held, frames):
    calls = {"clear": 0, "loaded": []}
    readings = iter(rss_values)

    def load(ticker, interval):
        calls["loaded"].append((ticker, interval))
        return frames.get(ticker)

    def clear():
        calls["clear"] += 1

    hooks = {"rss": lambda: next(readings), "load": load,
             "stats": lambda: {"entries": held}, "clear": clear}
    return hooks, calls


def test_measure_divides_rss_growth_by_frames_held():
    frames = {"AAA": _frame(), "BBB": _frame(), "CCC": _frame()}
    hooks, calls = _hooks([500.0, 530.0], 3, frames)

    result = fcf.measure(["AAA", "BBB", "CCC", "NONE"], **hooks)

    deep = _frame().memory_usage(deep=True).sum() / 2 ** 20
    assert calls["clear"] == 1
    assert [t for t, _ in calls["loaded"]] == ["AAA", "BBB", "CCC", "NONE"]
    assert {i for _, i in calls["loaded"]} == {"daily"}
    assert result["tickers"] == 4
    assert result["frames_loaded"] == 3
    assert result["frames_held"] == 3
    assert (result["rss_before_mb"], result["rss_after_mb"]) == (500.0, 530.0)
    assert result["mb_per_frame"] == 10.0
    assert result["deep_mb_per_frame"] == pytest.approx(deep, abs=1e-4)


def test_measure_without_rss_or_frames_reports_none():
    hooks, _ = _hooks([None, None], 0, {})
    result = fcf.measure(["AAA"], **hooks)
    assert result["mb_per_frame"] is None
    assert result["deep_mb_per_frame"] is None


def test_cli_prints_key_values_and_the_multiplier(monkeypatch, capsys):
    frames = {"AAA": _frame(), "BBB": _frame()}
    hooks, calls = _hooks([400.0, 401.0], 2, frames)
    monkeypatch.setattr(fcf, "_live_hooks", lambda: hooks)

    rc = fcf.main(["--tickers", "AAA,BBB,CCC", "--frames", "2"])

    lines = capsys.readouterr().out.splitlines()
    assert rc == 0
    assert [t for t, _ in calls["loaded"]] == ["AAA", "BBB"]
    assert "mb_per_frame=0.5" in lines
    assert lines[-1] == "max_multiplier=3"


def test_cli_exits_2_when_rss_is_unavailable(monkeypatch, capsys):
    hooks, _ = _hooks([None, None], 1, {"AAA": _frame()})
    monkeypatch.setattr(fcf, "_live_hooks", lambda: hooks)

    rc = fcf.main(["--tickers", "AAA"])

    out = capsys.readouterr().out
    assert rc == 2
    assert "max_multiplier=unknown" in out
