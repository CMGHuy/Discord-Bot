"""v276: the lifecycle sender split (prepare + send_post) and prepare_event, the
relay's and the result consumer's one entry point for any claimed row.
No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import lifecycle_delivery
from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.scanning import lifecycle_notifications as notices
from tests.commands import delivery_capture as cap
from tests.scanning.test_lifecycle_notifications import event

ROOT = Path(__file__).resolve().parents[2]


def _run(coro):
    return asyncio.run(coro)


def _setup(case, monkeypatch):
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    notice_channels = {cid: cap.CaptureChannel("lifecycle", cid, trace, ids)
                       for cid in (cap.NOTICE_ID, cap.STATUS_ID)}
    bot = cap.CaptureBot(notice_channels, trace)
    cap._patch(monkeypatch, case, trace, bot, None)
    return trace, bot


@pytest.fixture
def history(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_HISTORY_ID", "999")


@pytest.mark.parametrize("case", cap.LIFECYCLE_CASES)
def test_prepare_then_send_replays_the_golden(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    prepared = _run(lifecycle_delivery.prepare_event(bot, cap._row(case)))
    assert isinstance(prepared, pp.Prepared) and prepared.phase == "single"
    [post] = prepared.posts
    assert (post.role, post.after, post.attachment_path) == ("single", None, None)
    assert trace == []                                   # nothing sent yet
    _run(pp.send_post(post))
    assert trace == [entry for entry in cap.golden()[case] if not entry[1].startswith("repo.")]


@pytest.mark.parametrize("case", cap.LIFECYCLE_CASES)
def test_a_notice_prepares_the_same_with_or_without_gates(case, monkeypatch):
    _trace, bot = _setup(case, monkeypatch)
    gated = _run(lifecycle_delivery.prepare_event(bot, cap._row(case)))
    ungated = _run(lifecycle_delivery.prepare_event(bot, cap._row(case), gates=False))
    assert cap.normalise_send(gated.posts[0].kwargs) == cap.normalise_send(ungated.posts[0].kwargs)
    assert gated.posts[0].channel_id == ungated.posts[0].channel_id


@pytest.mark.parametrize("gates, phase", [(True, None), (False, "simple")])
def test_an_alert_row_goes_to_prepare_alert_event(gates, phase, monkeypatch):
    seen = []

    async def prepare(bot, row, *, gates=True, phase=None):
        seen.append((row["event_id"], gates, phase))
        return "held"

    monkeypatch.setattr(lifecycle_delivery, "prepare_alert_event", prepare)
    row = {"event_id": "E1", "kind": "alert", "payload": {}}
    assert _run(lifecycle_delivery.prepare_event(object(), row, gates=gates,
                                                phase=phase)) == "held"
    assert seen == [("E1", gates, phase)]


def test_the_notice_post_carries_its_frozen_channel(history):
    channel = SimpleNamespace(send=AsyncMock())
    bot = SimpleNamespace(get_channel=Mock(return_value=channel), fetch_channel=AsyncMock())
    post = _run(notices.prepare_lifecycle_notification(bot, event()))
    assert (post.role, post.channel, post.channel_id) == ("single", channel, 5)
    assert post.kwargs["content"] == post.kwargs["embed"].push_text
    assert "view" not in post.kwargs and "silent" not in post.kwargs
    channel.send.assert_not_awaited()


@pytest.mark.parametrize("channel_id", [None, "", "abc", "0"])
def test_an_unresolved_destination_is_blocked_before_any_lookup(channel_id):
    notice = event()
    notice["target_channel_id"] = channel_id
    bot = SimpleNamespace(get_channel=Mock())
    with pytest.raises(notices.BlockedDelivery, match="destination_unresolved"):
        _run(notices.prepare_lifecycle_notification(bot, notice))
    bot.get_channel.assert_not_called()


@pytest.mark.parametrize("error_type, code, status", [
    (discord.Forbidden, "permission_denied", 403), (discord.NotFound, "channel_unavailable", 404)])
def test_a_refused_channel_lookup_is_blocked_with_its_retry_hint(error_type, code, status):
    error = error_type(SimpleNamespace(status=status, reason="hidden"), "private detail")
    error.retry_after = 1200
    bot = SimpleNamespace(get_channel=lambda value: None, fetch_channel=AsyncMock(side_effect=error))
    with pytest.raises(notices.BlockedDelivery) as caught:
        _run(notices.prepare_lifecycle_notification(bot, event()))
    assert (caught.value.code, caught.value.retry_after) == (code, 1200)


@pytest.mark.parametrize("channel", [None, SimpleNamespace()])
def test_a_channel_that_cannot_send_is_blocked(channel):
    bot = SimpleNamespace(get_channel=lambda value: None, fetch_channel=AsyncMock(return_value=channel))
    with pytest.raises(notices.BlockedDelivery, match="channel_unavailable"):
        _run(notices.prepare_lifecycle_notification(bot, event()))


def test_a_malformed_notice_is_blocked_before_any_lookup():
    notice = event()
    notice["payload"]["new_status"] = None
    bot = SimpleNamespace(get_channel=Mock())
    with pytest.raises(notices.BlockedDelivery, match="malformed_payload"):
        _run(notices.prepare_lifecycle_notification(bot, notice))
    bot.get_channel.assert_not_called()


def test_a_handed_off_notice_is_sent_with_its_nonce_and_collected(history):
    channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=123)))
    bot = SimpleNamespace(get_channel=Mock(return_value=channel), fetch_channel=AsyncMock())
    collected = []
    with pp.delivery_context(event_id="E7", use_nonces=True, sent=collected):
        assert _run(notices.send_lifecycle_notification(bot, event())) == "123"
    assert channel.send.call_args.kwargs["nonce"] == pp.nonce_for("E7", "single")
    assert [(sent.post.role, sent.ref) for sent in collected] == [("single", pp.MessageRef(5, 123))]


def test_a_refused_send_is_still_mapped(history):
    error = discord.Forbidden(SimpleNamespace(status=403, reason="hidden"), "private detail")
    channel = SimpleNamespace(send=AsyncMock(side_effect=error))
    bot = SimpleNamespace(get_channel=lambda value: channel)
    with pytest.raises(notices.BlockedDelivery, match="permission_denied"):
        _run(notices.send_lifecycle_notification(bot, event()))


def test_core_does_not_import_the_command_layer():
    code = ("import sys, swingbot.core.scanning.lifecycle_notifications; "
            "print('swingbot.commands' in sys.modules)")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                            text=True, timeout=60, check=True)
    assert result.stdout.strip() == "False"
