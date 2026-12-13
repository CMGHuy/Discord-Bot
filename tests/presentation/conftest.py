"""Shared fixtures for the presentation tests."""
import datetime as dt

import pytest

from swingbot.core.market.events import EarningsSnapshot


@pytest.fixture(autouse=True)
def _no_live_ticket_earnings(monkeypatch):
    """v267: a logged ticket reads earnings_snapshot (Yahoo) for its order line.
    No presentation test may reach the network, so each one sees a confirmed,
    empty calendar unless it patches the read itself."""
    from swingbot.core.scanning import execution_embeds
    monkeypatch.setattr(
        execution_embeds, "earnings_snapshot",
        lambda ticker, **kw: EarningsSnapshot(dt.datetime.now(dt.timezone.utc), (), True,
                                              "test-stub"))
