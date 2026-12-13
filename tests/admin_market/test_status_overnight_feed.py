"""v267 § 7: the bot stamps its overnight feed read; the admin status shows it."""
import datetime as dt
import inspect

import pytest

from swingbot import config
from swingbot.admin.api_v1 import market_updates
from swingbot.commands.scanning import loops, runstate
from swingbot.core.planning import plan_manager

NOW = dt.datetime(2026, 12, 7, 7, 15, tzinfo=dt.timezone.utc)      # 02:15 ET, overnight
READ = {"quotes": False, "minute_bars": True, "at": "2026-12-07T07:14:00+00:00"}


@pytest.fixture
def row(monkeypatch):
    doc = {}
    monkeypatch.setattr(runstate, "_read_heartbeat", lambda: dict(doc))
    monkeypatch.setattr(runstate, "_update_heartbeat", lambda fields: doc.update(fields) or True)
    monkeypatch.setattr(market_updates, "_heartbeat_row", lambda: {})
    monkeypatch.setattr(loops, "_overnight_feed_stamped", None)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    return doc


def test_no_read_yet_is_all_none(row):
    assert market_updates.status_block(NOW)["overnight_feed"] == {
        "quotes": None, "minute_bars": None, "at": None, "note": None}


def test_a_stamped_read_without_quotes_carries_the_note(row, monkeypatch):
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: dict(READ))
    loops._stamp_overnight_feed()
    assert market_updates.status_block(NOW)["overnight_feed"] == {
        **READ, "note": "overnight quotes unavailable"}


def test_a_read_with_quotes_has_no_note(row, monkeypatch):
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: {**READ, "quotes": True})
    loops._stamp_overnight_feed()
    assert market_updates.status_block(NOW)["overnight_feed"]["note"] is None


def test_an_unchanged_or_empty_status_is_not_rewritten(row, monkeypatch):
    writes = []
    monkeypatch.setattr(runstate, "_update_heartbeat", lambda fields: writes.append(fields) or True)
    monkeypatch.setattr(plan_manager, "overnight_feed_status",
                        lambda: {"quotes": None, "minute_bars": None, "at": None})
    loops._stamp_overnight_feed()
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: dict(READ))
    loops._stamp_overnight_feed()
    loops._stamp_overnight_feed()
    assert writes == [{"overnight_feed": READ}]


def test_a_garbled_row_reads_as_no_read(row):
    row["overnight_feed"] = "junk"
    assert market_updates.status_block(NOW)["overnight_feed"]["at"] is None


def test_the_monitor_tick_stamps_after_the_notices():
    source = inspect.getsource(loops._publish_monitor_results)
    notices = source.index("await _post_ext_notices(")
    assert source.index("await asyncio.to_thread(_stamp_overnight_feed)") > notices
