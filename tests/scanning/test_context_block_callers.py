"""v262 V262-22: the three market_context.attach callers pass the block
computed once per scan; output identical to the per-frame attach."""
from __future__ import annotations

import inspect
import logging

import pandas as pd
import pytest

from swingbot.core.market import market_context as mc
from swingbot.core.scanning import scan_run, short_run, strategy_pass
from tests.conftest import make_trend_df


def _spy():
    return make_trend_df(400, 0.15)


@pytest.fixture
def counted(monkeypatch):
    """Lengths of the SPY frames context_block was computed for."""
    calls = []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda spy: calls.append(len(spy)) or real(spy))
    return calls


def test_scan_helper_computes_the_block_once_and_matches_per_frame(counted):
    spy = _spy()
    frames = {"SPY": spy, "A": make_trend_df(300, 0.10), "B": make_trend_df(350, -0.05),
              "EMPTY": pd.DataFrame(), "NONE": None}
    expected = {t: mc.attach(df, spy_df=spy) for t, df in frames.items()
                if df is not None and not df.empty}
    counted.clear()
    assert scan_run._attach_market_context(frames, spy) == 3
    assert counted == [400]
    for ticker, df in expected.items():
        pd.testing.assert_frame_equal(frames[ticker], df, check_exact=True)
    assert frames["EMPTY"].empty and frames["NONE"] is None


def test_scan_helper_keeps_the_raw_frame_when_attach_fails(monkeypatch, caplog):
    raw = make_trend_df(300, 0.10)
    frames = {"A": raw}

    def boom(df, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(mc, "attach", boom)
    with caplog.at_level(logging.ERROR):
        assert scan_run._attach_market_context(frames, _spy()) == 0
    assert frames["A"] is raw
    assert "market_context.attach failed for A" in caplog.text


def test_the_scan_calls_the_helper_and_attaches_nowhere_else():
    src = inspect.getsource(scan_run._sync_run_scan)
    assert "_attach_market_context(fresh_data, spy_df)" in src
    assert "market_context.attach(" not in src


def test_short_lane_stamp_passes_the_block(counted):
    spy = _spy()
    frames = {"A": make_trend_df(300, 0.10), "B": make_trend_df(300, 0.20)}
    expected = {t: mc.attach(df, spy_df=spy) for t, df in frames.items()}
    counted.clear()
    out = short_run._stamp_context(frames, spy)
    assert counted == [400]
    for ticker, df in expected.items():
        pd.testing.assert_frame_equal(out[ticker], df, check_exact=True)


def test_short_lane_stamp_keeps_the_raw_frame_on_failure():
    spy = _spy().drop(columns=["Close"])
    raw = make_trend_df(300, 0.10)
    assert short_run._stamp_context({"A": raw}, spy)["A"] is raw


def test_strategy_signals_attach_with_the_block(monkeypatch):
    spy, df, seen = _spy(), make_trend_df(300, 0.10), []
    real = mc.attach
    monkeypatch.setattr(mc, "attach", lambda d, **kw: seen.append(kw.get("ctx")) or real(d, **kw))
    monkeypatch.setattr(strategy_pass, "ENTRY_FUNCS", {})
    assert strategy_pass.strategy_signals(df, "2w", spy_df=spy) == []
    assert len(seen) == 1 and seen[0] is mc.block_for(spy)


def test_strategy_signals_leave_a_stamped_frame_alone(monkeypatch):
    spy = _spy()
    stamped = mc.attach(make_trend_df(300, 0.10), spy_df=spy)
    monkeypatch.setattr(mc, "attach", lambda *a, **kw: pytest.fail("re-attached a stamped frame"))
    monkeypatch.setattr(strategy_pass, "ENTRY_FUNCS", {})
    assert strategy_pass.strategy_signals(stamped, "2w", spy_df=spy) == []
