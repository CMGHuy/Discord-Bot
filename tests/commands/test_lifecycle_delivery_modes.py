"""v276: delivery per ALERT_DELIVERY (spec § Delivery mode flag and config): the
shadow copy (V276-15) and the tick per mode (V276-15b)."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_client
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_relay as relay
from swingbot.commands.scanning.prepared_posts import MessageRef, PreparedPost, Sent
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.envelope_signing import SIG_HEADER, verify

AT = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
SHADOW_CHANNEL = "555000111222333444"


class Pub:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    async def publish(self, topic, key, value, headers, *, timeout_s=2.0):
        self.sent.append((topic, key, value, headers, timeout_s))
        if self.error is not None:
            raise self.error


def _event(n=0, kind="plan_transition", **payload):
    return {"event_id": f"E{n}", "kind": kind, "lease_token": f"tok{n}", "attempt_count": 1,
            "queued_at": (AT - timedelta(seconds=3)).isoformat(),
            "payload": {"plan_id": "p-1", **payload}}


def _sent(role="single", **kwargs):
    kwargs.setdefault("embed", discord.Embed(title="AAPL closed"))
    post = PreparedPost(role=role, channel=SimpleNamespace(), channel_id=123456789012345678,
                        kwargs=kwargs)
    return Sent(post=post, ref=MessageRef(123456789012345678, 901), acked_at=AT.timestamp())


@pytest.fixture
def shadow(monkeypatch, tmp_path):
    log_path = tmp_path / "shadow.jsonl"
    monkeypatch.setattr(config, "ALERT_SHADOW_CHANNEL_ID", SHADOW_CHANNEL)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", "test-secret")
    monkeypatch.setattr(config, "ALERT_HANDOFF_DEADLINE_S", 20)
    monkeypatch.setattr(env, "SHADOW_LOG", str(log_path))
    monkeypatch.setattr(relay, "BREAKER", kafka_client.Breaker(clock=lambda: 0.0))
    monkeypatch.setattr(relay, "_now", lambda: AT + timedelta(seconds=2))
    return log_path


def _publish(pub, sent=None, event=None, phase="single"):
    return asyncio.run(relay.publish_shadow(event or _event(), phase, sent or [_sent()],
                                            claimed_at=AT, publisher=pub))


def _lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_the_suite_pins_python_delivery_and_no_event_publishing():
    assert config.ALERT_DELIVERY == "python"
    assert config.PLAN_EVENTS_PUBLISH == "off"


def test_a_shadow_copy_goes_only_to_the_shadow_channel(shadow):
    pub = Pub()
    assert _publish(pub, sent=[_sent("mirror"), _sent("full", silent=True)],
                    event=_event(kind="alert", analysed_at=AT.timestamp()))
    ((topic, key, value, headers, timeout_s),) = pub.sent
    doc = json.loads(value)
    alert_contracts.validate("alert-event.v1", doc)
    assert (topic, key, timeout_s) == ("alerts.v1", "p-1", 2.0)
    assert doc["shadow"] is True
    assert {post["channel_id"] for post in doc["posts"]} == {SHADOW_CHANNEL}
    assert [post["role"] for post in doc["posts"]] == ["mirror", "full"]
    assert [post["flags"] for post in doc["posts"]] == [0, 4096]
    assert doc["handed_off_at"] == (AT + timedelta(seconds=2)).isoformat()
    assert doc["deadline"] == (AT + timedelta(seconds=22)).isoformat()
    assert verify(value, headers[SIG_HEADER], ["test-secret"])


def test_the_parity_line_follows_the_ack(shadow):
    pub = Pub()
    assert _publish(pub)
    doc = json.loads(pub.sent[0][2])
    [line] = _lines(shadow)
    started, acked = line.pop("relay_started_at"), line.pop("broker_acked_at")
    assert started <= doc["handed_off_at"] <= acked      # same-offset ISO strings sort by time
    assert line == {
        "type": "shadow_sent", "event_id": "E0", "kind": "plan_transition", "phase": "single",
        "claimed_at": AT.isoformat(), "published_at": doc["handed_off_at"],
        "posts": [{"role": "single", "digest": env.post_digest(doc["posts"][0])}]}


def test_an_empty_shadow_channel_publishes_nothing_and_warns_once_per_load(
        shadow, monkeypatch, caplog):
    monkeypatch.setattr(config, "ALERT_SHADOW_CHANNEL_ID", "")
    monkeypatch.setattr(config, "_ENV_MTIME", (1.0, 10), raising=False)
    monkeypatch.setattr(relay, "_shadow_warned_for", relay._UNSET)
    pub = Pub()
    assert not _publish(pub)
    assert not _publish(pub)
    monkeypatch.setattr(config, "_ENV_MTIME", (2.0, 10), raising=False)
    assert not _publish(pub)
    assert pub.sent == [] and _lines(shadow) == []
    assert caplog.text.count("ALERT_SHADOW_CHANNEL_ID empty") == 2


def test_an_open_breaker_skips_the_copy(shadow):
    relay.BREAKER.trip()
    pub = Pub()
    assert not _publish(pub)
    assert pub.sent == [] and _lines(shadow) == []


def test_a_failed_copy_trips_the_breaker_and_writes_no_line(shadow, caplog):
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert not _publish(pub)
    assert relay.BREAKER.is_open()
    assert _lines(shadow) == []
    assert "kafka_relay shadow publish_failed event=E0" in caplog.text


def test_an_oversize_copy_is_skipped(shadow, monkeypatch, caplog):
    monkeypatch.setattr(env, "OVERSIZE_BYTES", 10)
    pub = Pub()
    assert not _publish(pub)
    assert pub.sent == [] and not relay.BREAKER.is_open()
    assert "kafka_relay shadow oversize event=E0" in caplog.text


def test_an_unexpected_error_never_reaches_the_live_path(shadow, caplog):
    pub = Pub()
    assert not _publish(pub, sent=[_sent(allowed_mentions=object())])
    assert pub.sent == [] and _lines(shadow) == []
    assert "kafka_relay shadow event=E0 not published" in caplog.text
