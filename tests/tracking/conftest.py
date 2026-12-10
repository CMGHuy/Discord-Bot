"""Shared fixtures for tests/tracking/ (v268: moved from test files)."""
import pytest

from swingbot import config
from swingbot.core.tracking.performance import TradeLog
from tests.store_seed import seed_store


@pytest.fixture
def tlog(tmp_path, monkeypatch):
    """A TradeLog on a seeded 10k account (v268: moved from 5 test files)."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    seed_store("account", {
        "balance": 10000.0, "risk_pct": 1.0, "max_position_pct": 20.0,
        "sizing_mode": "risk_pct", "balance_history": [],
    })
    return TradeLog()
