"""v262: shadow fetches run at their own tier-5 asker, so a denied shadow
request never eats the reserve money-first callers need."""
import contextlib

import pytest

from swingbot import config
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker, DataKind, resolve_asker, fresh_request


class _Repo:
    def __init__(self):
        self.takes = []

    def take_token(self, provider, capacity, per_minute, reserve, *, conn):
        self.takes.append((provider, capacity, per_minute, reserve))
        return True


@pytest.fixture
def repo(monkeypatch):
    r = _Repo()
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "ALPACA_BUDGET_PER_MINUTE", 150)
    monkeypatch.setattr(budget, "market_shared_repo", lambda: r)
    monkeypatch.setattr(budget, "side_connection", lambda: contextlib.nullcontext(None))
    return r


def test_scan_shadow_value_and_tier():
    assert Asker.SCAN_SHADOW.value == "scan_shadow"
    assert Asker("scan_shadow") is Asker.SCAN_SHADOW
    assert Asker.SCAN_SHADOW.priority == 5
    assert Asker.SCAN.priority < Asker.SCAN_SHADOW.priority


def test_scan_shadow_is_the_last_member_so_existing_order_is_unchanged():
    assert list(Asker)[-1] is Asker.SCAN_SHADOW
    assert [a.value for a in Asker][:8] == [
        "stop_monitor", "requote", "scan", "background", "admin_dashboard",
        "admin_page", "admin_fresh", "admin_refresh"]


def test_scan_shadow_takes_with_the_half_capacity_reserve(repo):
    assert budget.take(PROVIDER_ALPACA, Asker.SCAN_SHADOW) is True
    assert repo.takes == [(PROVIDER_ALPACA, 150.0, 150.0, 75.0)]


def test_scan_shadow_quote_window_is_the_scan_window(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_SCAN_S", 9)
    assert Asker.SCAN_SHADOW.window_s(DataKind.QUOTE) == 9.0
    assert Asker.SCAN_SHADOW.window_s(DataKind.DAILY_BARS) == 0.0


def test_scan_shadow_is_not_rewritten_by_a_fresh_request():
    with fresh_request():
        assert resolve_asker(Asker.SCAN_SHADOW) is Asker.SCAN_SHADOW
