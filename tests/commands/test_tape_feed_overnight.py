"""v267 § 5: the tape feed polls overnight only while a plan rests or is open."""
import asyncio
import datetime as dt

import pytest

from swingbot import config
from swingbot.commands.scanning import loops as loops_mod
from swingbot.core.market import session
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import PollDemand
from swingbot.core.marketdata.shared import tape

NY = session.US_MARKET_TZ
MON_0200 = dt.datetime(2026, 12, 7, 2, 0, tzinfo=NY)
MON_0500 = dt.datetime(2026, 12, 7, 5, 0, tzinfo=NY)


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setattr(config, "TAPE_SHARED_ENABLED", True)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(tape, "demanded_symbols", lambda now: ["^GSPC"])
    calls = []
    monkeypatch.setattr(tape, "refresh_tape",
                        lambda syms, *, asker, max_age_s=None: calls.append(syms) or {})
    return calls


def _demand(monkeypatch, demanded):
    value = None if demanded is None else PollDemand(tuple(demanded), frozenset(demanded))
    monkeypatch.setattr(plan_manager, "last_poll_demand", lambda: value)


@pytest.mark.parametrize("demanded, due", [(["AAPL"], True), ([], False), (None, False)])
def test_overnight_is_due_only_with_a_plan_resting_or_open(feed, monkeypatch, demanded, due):
    _demand(monkeypatch, demanded)
    assert loops_mod._tape_feed_due(MON_0200) is due


def test_premarket_feeds_without_any_plan(feed, monkeypatch):
    _demand(monkeypatch, None)
    assert loops_mod._tape_feed_due(MON_0500) is True


def test_the_pause_and_the_weekend_never_feed(feed, monkeypatch):
    _demand(monkeypatch, ["AAPL"])
    assert loops_mod._tape_feed_due(dt.datetime(2026, 12, 7, 20, 30, tzinfo=NY)) is False
    assert loops_mod._tape_feed_due(dt.datetime(2026, 12, 12, 12, 0, tzinfo=NY)) is False


def test_rth_keeps_the_old_hours(feed, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    _demand(monkeypatch, ["AAPL"])
    assert loops_mod._tape_feed_due(MON_0200) is False
    assert loops_mod._tape_feed_due(MON_0500) is True


def test_the_loop_asks_the_due_rule(feed, monkeypatch):
    monkeypatch.setattr(loops_mod, "_tape_feed_due", lambda now: True)
    asyncio.run(loops_mod.tape_feed.coro())
    monkeypatch.setattr(loops_mod, "_tape_feed_due", lambda now: False)
    asyncio.run(loops_mod.tape_feed.coro())
    assert feed == [["^GSPC"]]
