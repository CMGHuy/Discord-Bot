"""v263 V263-8: the kill switch split into pre-analysis inputs and a running watch."""
import logging
from datetime import date

import pandas as pd
import pytest

from swingbot.core.edge import throttle
from swingbot.core.scanning import engine, scan_run
from swingbot.core.scanning.scan_run import _KillWatch, _kill_inputs
from tests.scanning.test_scan_rebuild_wiring import _scan_env


def _spy(prev, last):
    return pd.DataFrame({"Close": [prev, last]})


@pytest.fixture
def kills(monkeypatch):
    calls = []
    monkeypatch.setattr(throttle, "set_kill",
                        lambda on, reason="manual": calls.append((on, reason)) or {})
    return calls


@pytest.fixture
def balance(monkeypatch):
    def set_points(*values):
        monkeypatch.setattr(scan_run.account_module, "get_balance_history_points",
                            lambda: [(date(2026, 12, 1), v) for v in values])
    set_points()
    return set_points


def test_inputs_read_drawdown_and_the_spy_move(balance):
    balance(100.0, 120.0, 90.0)
    dd, move = _kill_inputs(_spy(500.0, 470.0))
    assert dd == pytest.approx(25.0)                  # (120 - 90) / 120
    assert move == pytest.approx(-6.0)


@pytest.mark.parametrize("spy_df", [None, pd.DataFrame({"Close": [500.0]})])
def test_inputs_without_two_spy_closes_or_history_are_zero(balance, spy_df):
    assert _kill_inputs(spy_df) == (0.0, 0.0)


def test_a_drawdown_trigger_engages_before_any_ticker(kills, caplog):
    watch = _KillWatch(25.0, 0.0, total_tickers=100)
    with caplog.at_level(logging.WARNING, logger=scan_run.log.name):
        assert watch.check(0) == "drawdown >20%"
    assert kills == [(True, "drawdown >20%")] and watch.engaged
    assert "Kill switch engaged: drawdown >20% (dd=25.0% spy_move=0.0% data_fail=0%)" in caplog.text


def test_the_running_fraction_uses_the_full_denominator(kills):
    watch = _KillWatch(0.0, 0.0, total_tickers=100)
    assert watch.check(1) is None                      # 1 of 2 seen would read 50 %
    assert watch.check(20) is None                     # 20 % is not above 20 %
    assert kills == [] and not watch.engaged
    assert watch.check(21) == "21% of universe failed data quality"
    assert kills == [(True, "21% of universe failed data quality")]


def test_it_engages_once_per_scan(kills):
    watch = _KillWatch(0.0, 6.0, total_tickers=10)
    assert watch.check(0) == watch.check(5) == "SPY moved 6.0% in a day"
    assert kills == [(True, "SPY moved 6.0% in a day")]


def test_no_tickers_never_divides(kills):
    assert _KillWatch(0.0, 0.0, total_tickers=0).check(3) is None
    assert kills == []


@pytest.mark.usefixtures("no_short_interest_queue")
def test_the_scan_engages_from_the_split_inputs(monkeypatch, stub_batch_fetch, kills):
    """Wiring pin: `_sync_run_scan` reads `_kill_inputs` and engages once.
    DB-backed (a real TradeLog): run /replicate-prod-db first."""
    _scan_env(monkeypatch, rebuild_on=False)
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: (25.0, 0.0))
    engine._sync_run_scan("4w", require_confirmation=False, progress=None, min_confluence=0)
    assert kills == [(True, "drawdown >20%")]
