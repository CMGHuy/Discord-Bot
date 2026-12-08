"""v113: the full backtest walks the live horizon vocabulary, never masked 1w."""
import pytest

from swingbot.core.market import strategy_types as st


@pytest.mark.invariant
def test_run_full_backtest_walks_the_live_vocabulary(monkeypatch):
    from swingbot.core.backtesting import backtest
    seen = []
    monkeypatch.setattr(backtest, "run_backtest",
                        lambda ticker, df, strategy, horizon, frictions=True: seen.append(horizon))
    backtest.run_full_backtest("X", None)
    assert sorted(set(seen)) == sorted(st.LEGACY_HORIZONS)
