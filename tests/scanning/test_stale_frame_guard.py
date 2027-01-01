"""v271 § 1: the stale daily frame guard runs on the live lane only, skips new signals,
keeps monitoring, never feeds the E47 data-quality kill switch."""
import datetime as dt
import logging

import numpy as np
import pandas as pd
import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze, dedup, engine, fetch, runstate, scan_run
from swingbot.core.scanning.engine import ScanProgress
from swingbot.core.tracking.performance import TradeLog
from tests.helpers import make_ohlcv
from tests.store_seed import seed_store

NOW = dt.datetime(2026, 1, 20, 15, 0, tzinfo=dt.timezone.utc)   # Tue after MLK; expected = Fri 16th
SAT = dt.datetime(2026, 1, 24, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    seed_store("account", {"balance": 10000.0, "risk_pct": 1.0, "max_position_pct": 20.0,
                           "sizing_mode": "risk_pct",
                           "balance_history": [{"ts": "2026-08-01T00:00:00+00:00", "balance": 10000.0}]})


def _ending(day: str, n: int = 60) -> pd.DataFrame:
    df = make_ohlcv([100.0] * n)
    df.index = pd.bdate_range(end=day, periods=n)
    return df


@pytest.mark.parametrize("mode", ["on", "log"])
def test_no_now_never_skips_replay_and_outlook_lanes(monkeypatch, mode):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", mode)
    assert analyze._stale_frame("AAPL", _ending("2025-06-02"), None) is None


def test_off_mode_never_checks(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "off")
    assert analyze._stale_frame("AAPL", _ending("2025-06-02"), NOW) is None


def test_on_mode_returns_last_and_expected(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    assert analyze._stale_frame("AAPL", _ending("2026-01-15"), NOW) == (dt.date(2026, 1, 15), dt.date(2026, 1, 16))
    assert analyze._stale_frame("AAPL", _ending("2026-01-16"), NOW) is None
    assert analyze._stale_frame("AAPL", _ending("2026-01-23"), SAT) is None      # weekend scan


def test_log_mode_logs_and_does_not_skip(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "log")
    with caplog.at_level(logging.WARNING, logger=analyze.log.name):
        assert analyze._stale_frame("AAPL", _ending("2026-01-15"), NOW) is None
    assert any("AAPL" in r.getMessage() and "STALE_FRAME_GUARD=log" in r.getMessage() for r in caplog.records)


def test_skip_sets_stale_frame_advances_progress_and_not_data_quality(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: [])
    stats, progress = {"data_quality_failed": False}, ScanProgress()
    with caplog.at_level(logging.INFO, logger=analyze.log.name):
        assert analyze._skip_new_signals("AAPL", _ending("2026-01-15"), ["2w", "4w"], progress, stats, NOW)
    assert stats == {"data_quality_failed": False, "stale_frame": True}
    assert progress.done == 2
    assert ("AAPL: skipping new-signal scan -- stale daily frame (last bar 2026-01-15, expected 2026-01-16)"
            in [r.getMessage() for r in caplog.records])


def _holed() -> pd.DataFrame:
    """Bars to Wed the 14th, then only today's forming bar: the 15th and 16th are missing."""
    return pd.concat([_ending("2026-01-14"), _ending("2026-01-20", n=1)])


def test_a_history_with_missing_days_is_skipped_although_its_last_bar_is_today(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: [])
    stats = {"data_quality_failed": False}
    with caplog.at_level(logging.INFO, logger=analyze.log.name):
        assert analyze._skip_new_signals("AAPL", _holed(), ["2w"], None, stats, NOW)
    assert stats == {"data_quality_failed": False, "stale_frame": True}
    assert ("AAPL: skipping new-signal scan -- daily history misses 2 session(s), first 2026-01-15"
            in [r.getMessage() for r in caplog.records])


def test_missing_days_follow_the_guard_switch_and_the_live_lane(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "off")
    assert analyze._missing_days("AAPL", _holed(), NOW) == []
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    assert analyze._missing_days("AAPL", _holed(), None) == []
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "log")
    with caplog.at_level(logging.WARNING, logger=analyze.log.name):
        assert analyze._missing_days("AAPL", _holed(), NOW) == []
    assert "STALE_FRAME_GUARD=log" in caplog.text


def test_a_fresh_frame_is_not_skipped_and_stats_stay_untouched(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: [])
    stats = {"data_quality_failed": False}
    assert not analyze._skip_new_signals("AAPL", _ending("2026-01-16"), ["4w"], None, stats, NOW)
    assert stats == {"data_quality_failed": False}


def test_data_quality_still_wins_over_the_stale_check(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: ["frozen feed"])
    stats = {"data_quality_failed": False}
    assert analyze._skip_new_signals("AAPL", _ending("2026-01-15"), ["4w"], None, stats, NOW)
    assert stats == {"data_quality_failed": True}


def test_stale_skipped_lists_the_flagged_tickers_sorted():
    results = [{"stale_frame": True}, None, {"data_quality_failed": True}, {"stale_frame": True}]
    assert scan_run._stale_skipped(["MSFT", "X", "Y", "AAPL"], results) == ["AAPL", "MSFT"]


def _structured_df():
    rng = np.random.RandomState(7)
    trend = list(100 * np.cumprod(1 + rng.normal(0.002, 0.01, 120)))
    box = [trend[-1] * (1 + 0.05 * np.sin(i / 4)) for i in range(60)]
    return make_ohlcv(trend + box)        # dated from 2024-01-02: stale against the live clock


def _run_live_scan(monkeypatch, mode):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", mode)
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    # Scenario-construction loosening, as test_engine_v2_plans' gate test: without it
    # the fixture builds no scenario, and log/off modes could not show signals survive.
    monkeypatch.setattr(config, "MIN_REWARD_PCT", 0.5)
    monkeypatch.setattr(config, "MIN_STOP_DISTANCE_PCT", 0.0)
    monkeypatch.setattr(config, "MAX_STOP_LOSS_PCT", 50.0)
    monkeypatch.setattr(config, "MIN_RISK_REWARD_RATIO", 0.01)
    monkeypatch.setitem(scan_run.HORIZONS["4w"], "sr_target_min_pct", 1.0)
    df = _structured_df()
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: ["TEST"])
    monkeypatch.setattr(fetch, "get_daily_data", lambda t, period=None: df.copy() if t == "TEST" else None)
    monkeypatch.setattr(runstate, "is_stop_requested", lambda: False)
    log_ = TradeLog()
    for mod in (engine, scan_run, analyze):
        monkeypatch.setattr(mod, "trade_log", log_)
    monitored, rows, captured = [], [], {}
    real_update = log_.update_open_trades
    monkeypatch.setattr(log_, "update_open_trades",
                        lambda t, d, live_price=None: monitored.append(t) or real_update(t, d, live_price=live_price))
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", lambda stats, path=None: rows.append(stats))
    monkeypatch.setattr(dedup, "dedup_scan_items", lambda items: captured.setdefault("items", list(items)) and [])
    engine._sync_run_scan("4w", require_confirmation=False, progress=None, min_confluence=0)
    return monitored, rows[-1], captured.get("items", [])


def test_live_scan_skips_a_stale_ticker_but_still_monitors_it(monkeypatch, stub_batch_fetch):
    monitored, row, items = _run_live_scan(monkeypatch, "on")
    assert monitored == ["TEST"]
    assert items == []
    assert row["stale_skipped"] == ["TEST"]
    assert row["data_skips"] == 0                   # not fed to the E47 kill switch
    assert row["stale_symbols"] == 1                # the pre-v271 count field, same value


@pytest.mark.parametrize("mode", ["log", "off"])
def test_log_and_off_modes_still_build_signals(monkeypatch, stub_batch_fetch, mode):
    monitored, row, items = _run_live_scan(monkeypatch, mode)
    assert monitored == ["TEST"] and items, "the fixture builds real scenarios when not skipped"
    assert row["stale_skipped"] == []
