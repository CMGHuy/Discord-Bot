"""Shared fixtures for tests/charts/ (v268: moved from test files)."""
import pandas as pd
import pytest

_PERIOD = 20
_AMPLITUDE = 8.0
_DRIFT = -0.3
_VOLUME_SPIKE = 2.5


def _oscillating_frame(n=140):
    """A descending series that oscillates on confirmed volume.

    A clean ramp has no pivots to fit, and flat volume drops the scanner to
    the touch-less trendln fallback, so the frame oscillates (swings clear the
    3% pivot threshold) and spikes volume at the turns.
    """
    idx = pd.date_range("2026-01-01", periods=n, freq="B")
    values, volumes = [], []
    for i in range(n):
        phase = (i % _PERIOD) / _PERIOD
        triangle = 1.0 - abs(2.0 * phase - 1.0) * 2.0  # in [-1, 1]
        values.append(200.0 + _DRIFT * i + _AMPLITUDE * triangle)
        at_turn = i % _PERIOD == 0 or i % _PERIOD == _PERIOD // 2
        volumes.append(1_000_000.0 * (_VOLUME_SPIKE if at_turn else 1.0))
    close = pd.Series(values, index=idx)
    return pd.DataFrame({
        "Open": close, "High": close + 1.0, "Low": close - 1.0,
        "Close": close, "Volume": pd.Series(volumes, index=idx),
    }, index=idx)


@pytest.fixture
def oscillating_frame():
    """Factory (v268: moved from test_trade_chart_stored_fit, test_trendline_fit,
    test_trendline_fit_persistence): `oscillating_frame(n=140)`."""
    return _oscillating_frame
