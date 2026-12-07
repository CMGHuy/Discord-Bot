"""v259: the flip notice -- payload, cap, simple-channel event, embed (spec § 3)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.presentation import intraday_text
from swingbot.core.scanning import intraday_notices as notices
from swingbot.core.scanning import lifecycle_notifications

DAY = date(2026, 12, 1)
AT_1115 = datetime(2026, 12, 1, 16, 15, tzinfo=timezone.utc)
AT_1430 = datetime(2026, 12, 1, 19, 30, tzinfo=timezone.utc)


def _row(to_state="DOWN", from_state="NEUTRAL", at=AT_1115):
    return {"session_date": DAY, "flipped_at": at, "from_state": from_state, "to_state": to_state,
            "spy_close": 650.5, "vwap": 651.25, "ema_fast": 650.75, "ema_slow": 651.0,
            "computed_at": at + timedelta(minutes=1)}


@pytest.fixture(autouse=True)
def _channels(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "555")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_OPS_ID", "111")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "222")


def test_payload_shape():
    assert notices.payload(_row(), mode="shadow", count=1) == {
        "occurred_at": "2026-12-01T16:16:00+00:00", "session_date": "2026-12-01",
        "flipped_at": "2026-12-01T16:15:00+00:00", "from_state": "NEUTRAL", "to_state": "DOWN",
        "mode": "shadow", "count": 1, "choppy": False, "spy_close": 650.5}
    assert notices.NOTICE_CAP == 3 and notices.KIND == "intraday_trend"


@pytest.mark.parametrize("count, choppy", [(1, False), (2, False), (3, False), (4, True)])
def test_three_flip_notices_then_one_choppy_line(count, choppy):
    assert notices.payload(_row(), mode="on", count=count)["choppy"] is choppy


@pytest.mark.parametrize("count", [5, 6, 12])
def test_nothing_after_the_choppy_line(count):
    assert notices.payload(_row(), mode="on", count=count) is None
    assert notices.notice_for(_row(), mode="on")(count) is None


def test_the_event_goes_to_the_simple_channel_keyed_by_the_flip():
    built = notices.notice_for(_row(), mode="on")(1)
    assert built["kind"] == "intraday_trend" and built["target_channel_id"] == "555"
    assert built["transition_id"] == "intraday_trend:2026-12-01:2026-12-01T16:15:00+00:00"
    assert built["blocked"] is False and built["payload"]["mode"] == "on"
    again = notices.notice_for(_row(), mode="on")(2)
    assert again["event_id"] == built["event_id"]           # one flip, one identity
    other = notices.notice_for(_row("UP", "DOWN", AT_1430), mode="on")(2)
    assert other["event_id"] != built["event_id"]


def test_a_blank_simple_channel_blocks_and_never_falls_back(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "")
    built = notices.notice_for(_row(), mode="on")(1)
    assert built["target_channel_id"] is None and built["blocked"] is True
    assert built["last_error"] == "destination_unresolved"


def test_iso_string_rows_build_the_same_event():
    row = {**_row(), "session_date": "2026-12-01", "flipped_at": AT_1115.isoformat(),
           "computed_at": (AT_1115 + timedelta(minutes=1)).isoformat()}
    assert notices.notice_for(row, mode="on")(1) == notices.notice_for(_row(), mode="on")(1)


def test_the_queue_renders_the_flip_embed():
    built = notices.notice_for(_row(), mode="on")(1)
    embed = lifecycle_notifications.build_lifecycle_notification(built)
    assert embed.title == "Intraday market: Down"
    assert embed.description == intraday_text.notice_line(built["payload"])
    assert embed.description.startswith("Market turned DOWN 11:15 ET — new long alerts on hold.")
    assert embed.footer.text == f"Event {built['event_id']}"
    assert embed.timestamp == datetime(2026, 12, 1, 16, 16, tzinfo=timezone.utc)


def test_the_choppy_embed():
    embed = notices.build_intraday_embed(notices.notice_for(_row(), mode="shadow")(4))
    assert embed.title == "Intraday market: choppy session"
    assert embed.description == "Choppy session: 4 flips so far — details on the site"
