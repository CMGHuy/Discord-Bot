"""v267 § 4: a bar-count plan ends at its last entry session's 20:00 ET, the time its
order line states, not once a later daily bar exists."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import session_expiry
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_manager import PlanManager
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan

NY = US_MARKET_TZ


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")


def _manager(bars):
    store = PlanStore()
    # Issued Friday 2026-12-04 evening (that trade date): three sessions -> Wed 12-09.
    store.add(_plan(entry_type="limit", created_at="2026-12-04T19:30:00-05:00",
                    expiry_bars=3, ext_eligible=True))
    return store, PlanManager(store, lambda t: 100.0, bar_count_fn=lambda t, c: bars)


def _poll(mgr, at):
    return [e.transition for e in mgr.poll(now=at)]


def test_the_last_entry_session_counts_the_holiday_calendar():
    plan = _plan(created_at="2026-11-25T10:00:00-05:00", expiry_bars=3)
    # Thanksgiving 11-26 is no session: Fri 27, Mon 30, Tue 12-01.
    assert session_expiry.last_entry_session(plan) == dt.date(2026, 12, 1)


def test_it_expires_at_the_first_poll_past_twenty_hundred_with_no_later_daily_bar():
    store, mgr = _manager(bars=3)                     # three bars, the 4th not yet printed
    assert "cancelled_expired" in _poll(mgr, dt.datetime(2026, 12, 10, 4, 0, tzinfo=NY))
    assert store.get("p1").status == PlanStatus.CANCELLED


def test_it_is_alive_before_twenty_hundred_on_its_last_session():
    store, mgr = _manager(bars=2)
    assert "cancelled_expired" not in _poll(mgr, dt.datetime(2026, 12, 9, 19, 30, tzinfo=NY))
    assert store.get("p1").status == PlanStatus.PENDING


def test_the_rth_model_keeps_the_bar_rule(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    store, mgr = _manager(bars=3)
    assert "cancelled_expired" not in _poll(mgr, dt.datetime(2026, 12, 10, 4, 0, tzinfo=NY))
