"""Shared fixtures for tests/backtesting/ (v268: moved from 3 test files)."""
import numpy as np
import pytest

from tests.helpers import make_ohlcv


def _structured_df():
    """Trend up, then a 60-bar box: the scenario replay tests' fixture frame."""
    rng = np.random.RandomState(7)
    trend = list(100 * np.cumprod(1 + rng.normal(0.002, 0.01, 120)))
    box = [trend[-1] * (1 + 0.05 * np.sin(i / 4)) for i in range(60)]
    return make_ohlcv(trend + box)


@pytest.fixture
def make_trend_box_df():
    """Factory (v268: moved from test_scenario_checkpoint_cli.py, test_scenario_gate_rows.py, test_scenario_trade_rows_cli.py)."""
    return _structured_df
