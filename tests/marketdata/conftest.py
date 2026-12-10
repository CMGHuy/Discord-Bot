"""Shared fixtures for tests/marketdata/ (v268: moved from test files)."""
import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata.providers import router


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test.

    (v268: moved from 3 test files.)
    """
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _use(monkeypatch, prov):
    monkeypatch.setattr(router, "_provider_factory", lambda *a: prov)


@pytest.fixture
def use():
    """Factory (v268: moved from test_data_alpaca_routing, test_router_call_events,
    test_router_shared_budget): `use(monkeypatch, provider)` makes the router build `provider`."""
    return _use
