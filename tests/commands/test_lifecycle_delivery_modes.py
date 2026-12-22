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


from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import lifecycle_delivery as delivery
from swingbot.commands.scanning.prepared_posts import nonce_for, send_post
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery

ZERO = dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0, handed_off=0,
            deferred=0)


class Repo:
    def __init__(self, *events):
        self.events, self.acks, self.retries = list(events), [], []
        self.reholds = []

    def prune_delivered(self, *, now, publish_since=None):
        return 0

    def claim_one(self, owner, *, now, results_healthy=True):
        return self.events.pop(0) if self.events else None

    def acknowledge(self, event_id, token, message_id, *, now):
        self.acks.append((event_id, message_id))
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked):
        self.retries.append((event_id, error_code, blocked))
        return True

    def rehold(self, event_id, token, *, now, hold_s, updates=None):
        self.reholds.append((event_id, updates))
        return True


class Chan:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(id=900 + len(self.sent))


@pytest.fixture
def tick(monkeypatch):
    """Sends every lifecycle row through the real send_post to one fake channel."""
    chan = Chan()

    async def send(bot, event):
        post = PreparedPost(role="single", channel=chan, channel_id=55,
                            kwargs={"embed": discord.Embed(title=event["event_id"])})
        return str((await send_post(post)).ref.message_id)

    monkeypatch.setattr(delivery, "send_lifecycle_notification", send)

    def run(mode, repo):
        monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
        return asyncio.run(delivery.deliver_lifecycle_tick(None, repo=repo, now=lambda: AT))

    run.chan = chan
    return run


def _relay_returns(monkeypatch, *outcomes):
    seen, queue = [], list(outcomes)

    async def relay_one(bot, repo, event, clock, *, publisher=None, breaker=None):
        seen.append((event["event_id"], clock()))
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(relay, "relay_one", relay_one)
    return seen


def _no_shadow(monkeypatch):
    calls = []

    async def publish_shadow(event, phase, sent, *, claimed_at, publisher=None):
        calls.append((event["event_id"], phase, [s.ref.message_id for s in sent], claimed_at))
        return True

    monkeypatch.setattr(relay, "publish_shadow", publish_shadow)
    return calls


@pytest.mark.parametrize("flag, mode", [("python", "python"), ("shadow", "shadow"),
                                        ("java", "java"), ("kafka", "python"), ("", "python")])
def test_the_mode_is_the_flag_or_python(monkeypatch, flag, mode):
    monkeypatch.setattr(config, "ALERT_DELIVERY", flag)
    assert delivery._mode() == mode


@pytest.mark.parametrize("payload, expected", [
    ({}, False), ({"handed_off_at": None}, False), ({"direct_once": False}, False),
    ({"handed_off_at": AT.isoformat()}, True), ({"direct_once": True}, True)])
def test_ever_handed_off(payload, expected):
    assert delivery._ever_handed_off(_event(**payload)) is expected


def test_python_mode_posts_as_today_without_nonces(tick, monkeypatch):
    _relay_returns(monkeypatch)                 # any call would pop an empty queue
    repo = Repo(_event())
    assert tick("python", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    assert "nonce" not in tick.chan.sent[0]
    assert repo.acks == [("E0", "901")]


def test_a_row_handed_off_before_a_flip_to_python_posts_with_its_nonces(tick):
    tick("python", Repo(_event(handed_off_at=AT.isoformat())))
    assert tick.chan.sent[0]["nonce"] == nonce_for("E0", "single")


def test_java_mode_counts_hand_offs_and_deferrals(tick, monkeypatch):
    seen = _relay_returns(monkeypatch, relay.HANDED_OFF, relay.DEFERRED)
    repo = Repo(_event(0), _event(1))
    counts = tick("java", repo)
    assert counts == {**ZERO, "attempted": 2, "handed_off": 1, "deferred": 1}
    assert seen == [("E0", AT), ("E1", AT)]
    assert tick.chan.sent == [] and repo.acks == [] and repo.retries == []


def test_java_direct_posts_now_with_the_envelope_nonces(tick, monkeypatch):
    _relay_returns(monkeypatch, relay.DIRECT)
    repo = Repo(_event())
    assert tick("java", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    assert tick.chan.sent[0]["nonce"] == nonce_for("E0", "single")
    assert repo.acks == [("E0", "901")]


@pytest.mark.parametrize("sentinel", [alert_delivery.HELD, alert_delivery.STALE])
def test_java_withheld_row_is_acknowledged_as_today(tick, monkeypatch, sentinel):
    _relay_returns(monkeypatch, sentinel)
    repo = Repo(_event())
    assert tick("java", repo)["acknowledged"] == 1
    assert repo.acks == [("E0", sentinel)] and tick.chan.sent == []


def test_java_rehold_is_re_held_never_acknowledged(tick, monkeypatch):
    _relay_returns(monkeypatch, alert_delivery.REHOLD)
    event = {**_event(kind="alert"), alert_delivery.REHOLD_UPDATES: {"simple_done_at": 1.0}}
    repo = Repo(event)
    assert tick("java", repo) == {**ZERO, "attempted": 1, "reheld": 1}
    assert repo.reholds == [("E0", {"simple_done_at": 1.0})]
    assert repo.acks == [] and tick.chan.sent == []


def test_java_relay_failure_is_a_failed_send(tick, monkeypatch, caplog):
    _relay_returns(monkeypatch, BlockedDelivery("channel_unavailable"))
    repo = Repo(_event())
    assert tick("java", repo) == {**ZERO, "attempted": 1, "blocked": 1}
    assert repo.retries == [("E0", "channel_unavailable", True)]
    assert "relay failed" in caplog.text


def test_java_relay_failure_abandons_an_alert_out_of_attempts(tick, monkeypatch):
    _relay_returns(monkeypatch, RuntimeError("alert_in_flight"))
    event = {**_event(kind="alert"), "attempt_count": 6}
    repo = Repo(event)
    assert tick("java", repo)["acknowledged"] == 1
    assert repo.acks == [("E0", "abandoned")]


def test_shadow_posts_live_exactly_as_python_then_publishes_a_copy(tick, monkeypatch):
    calls = _no_shadow(monkeypatch)
    tick("python", Repo(_event()))
    live = tick.chan.sent.pop()
    repo = Repo(_event())
    assert tick("shadow", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    shadowed = tick.chan.sent.pop()
    assert sorted(shadowed) == sorted(live) and "nonce" not in shadowed
    assert shadowed["embed"].to_dict() == live["embed"].to_dict()
    assert calls == [("E0", "single", [901], AT)]
    assert repo.acks == [("E0", "901")]


def test_shadow_copies_a_reheld_rows_simple_post_with_the_phase_before_the_send(
        tick, monkeypatch):
    calls = _no_shadow(monkeypatch)
    event = _event(kind="alert")
    before = alert_delivery.envelope_phase(event["payload"])

    async def simple_phase(bot, row):
        post = PreparedPost(role="mirror", channel=tick.chan, channel_id=55,
                            kwargs={"content": "simple"})
        await send_post(post)
        row["payload"] = {**row["payload"], "simple_done_at": AT.timestamp()}
        return alert_delivery.REHOLD

    monkeypatch.setitem(delivery._SENDERS, "alert", simple_phase)
    assert tick("shadow", Repo(event)) == {**ZERO, "attempted": 1, "reheld": 1}
    assert calls == [("E0", before, [901], AT)]


def test_shadow_publishes_nothing_for_a_failed_or_withheld_send(tick, monkeypatch):
    calls = _no_shadow(monkeypatch)

    async def fails(bot, event):
        raise OSError("network down")

    monkeypatch.setattr(delivery, "send_lifecycle_notification", fails)
    assert tick("shadow", Repo(_event()))["retried"] == 1

    async def withheld(bot, event):
        return alert_delivery.HELD

    monkeypatch.setattr(delivery, "send_lifecycle_notification", withheld)
    assert tick("shadow", Repo(_event()))["acknowledged"] == 1
    assert calls == []


def test_a_failed_shadow_copy_never_changes_the_live_outcome(tick, monkeypatch):
    async def publish_shadow(event, phase, sent, *, claimed_at, publisher=None):
        return False

    monkeypatch.setattr(relay, "publish_shadow", publish_shadow)
    repo = Repo(_event())
    assert tick("shadow", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}


def test_the_flag_is_reread_every_tick(tick, monkeypatch):
    seen = _relay_returns(monkeypatch, relay.HANDED_OFF)
    assert tick("python", Repo(_event(0)))["acknowledged"] == 1
    assert tick("java", Repo(_event(1)))["handed_off"] == 1
    assert [event_id for event_id, _ in seen] == ["E1"]


def test_the_summary_line_carries_the_new_counts(tick, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _relay_returns(monkeypatch, relay.HANDED_OFF)
    tick("java", Repo(_event()))
    assert "reheld=0 handed_off=1 deferred=0 mode=java" in caplog.text


def test_shadow_posts_a_handed_off_row_with_its_nonces(tick, monkeypatch):
    _no_shadow(monkeypatch)
    tick("shadow", Repo(_event(handed_off_at=AT.isoformat())))
    assert tick.chan.sent[0]["nonce"] == nonce_for("E0", "single")


def test_shadow_publishes_nothing_when_the_ack_is_refused(tick, monkeypatch):
    calls = _no_shadow(monkeypatch)
    repo = Repo(_event())
    monkeypatch.setattr(repo, "acknowledge", lambda *args, **kwargs: False)
    assert tick("shadow", repo) == {**ZERO, "attempted": 1}
    assert len(tick.chan.sent) == 1 and calls == []
