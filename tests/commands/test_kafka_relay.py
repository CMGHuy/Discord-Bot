"""v276: one claimed row through the relay (spec § Python side, § Fencing,
§ Error handling summary): ordering gate, gates, sign, publish, hand off, and
every fall-back to a direct post."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery, kafka_client
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_relay as relay
from swingbot.commands.scanning.prepared_posts import Prepared, PreparedPost
from swingbot.core.db.repositories.notify_queue import DIRECT_ONCE
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.envelope_signing import SIG_HEADER, verify
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery

T0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(milliseconds=750)


class Clock:
    """Returns the given times in order, then repeats the last."""

    def __init__(self, *times):
        self.times = list(times)

    def __call__(self):
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]


class Repo:
    def __init__(self, *, earlier=False, defer=True, hand_off=True, owned=True,
                 mark=None):
        self.earlier, self.defer_result, self.hand_off_result = earlier, defer, hand_off
        self.owned, self.mark_error = owned, mark
        self.trace = []

    def earlier_undelivered(self, event):
        self.trace.append(("earlier", event["event_id"]))
        return self.earlier

    def defer(self, event_id, token, *, now, delay_s):
        self.trace.append(("defer", event_id, token, now, delay_s))
        return self.defer_result

    def hand_off(self, event_id, token, *, now, deadline, held_max_s):
        self.trace.append(("hand_off", event_id, token, now, deadline, held_max_s))
        if isinstance(self.hand_off_result, Exception):
            raise self.hand_off_result
        return self.hand_off_result

    def mark_payload(self, event_id, updates):
        self.trace.append(("mark", event_id, updates))
        if self.mark_error is not None:
            raise self.mark_error
        return True

    def mark_owned(self, event_id, token, updates, *, now):
        self.trace.append(("mark_owned", event_id, token, updates, now))
        if isinstance(self.owned, Exception):
            raise self.owned
        return self.owned


class Pub:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    async def publish(self, topic, key, value, headers, *, timeout_s=2.0):
        self.sent.append((topic, key, value, headers, timeout_s))
        if self.error is not None:
            raise self.error


def _event(kind="alert", **payload):
    base = {"plan_id": "p-1", "analysed_at": T0.timestamp() - 30} if kind == "alert" else {}
    return {"event_id": "e-1", "kind": kind, "queued_at": (T0 - timedelta(seconds=2)).isoformat(),
            "payload": {**base, **payload}, "lease_token": "tok", "attempt_count": 1}


def _prepared(event, phase="single"):
    posts = [PreparedPost(role=role, channel=SimpleNamespace(), channel_id=123456789012345678,
                          kwargs={"embed": discord.Embed(title=role)})
             for role in (("mirror", "full") if event["kind"] == "alert" else ("single",))]
    return Prepared(event=event, phase=phase, posts=posts)


@pytest.fixture
def wired(monkeypatch):
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", "test-secret")
    monkeypatch.setattr(config, "ALERT_HANDOFF_DEADLINE_S", 20)
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 300)
    calls = []

    def use(result):
        async def prepare(bot, event):
            calls.append(event["event_id"])
            if isinstance(result, Exception):
                raise result
            return result(event) if callable(result) else result
        monkeypatch.setattr(relay, "_prepare", prepare)
        return calls

    return use


def _breaker(open_=False):
    now = [0.0]
    breaker = kafka_client.Breaker(clock=lambda: now[0])
    if open_:
        breaker.trip()
    return breaker


def _relay(repo, event, *, pub=None, breaker=None, clock=None):
    return asyncio.run(relay.relay_one(None, repo, event, clock or Clock(T0, T1),
                                       publisher=pub or Pub(), breaker=breaker or _breaker()))


def test_the_outcome_names_and_the_one_breaker():
    assert (relay.HANDED_OFF, relay.DEFERRED, relay.DIRECT) == ("handed_off", "deferred", "direct")
    assert (relay.ORDER_DEFER_S, relay.PUBLISH_TIMEOUT_S) == (1.0, 2.0)
    assert isinstance(relay.BREAKER, kafka_client.Breaker) and relay.BREAKER.open_s == 60.0


def test_a_row_is_signed_published_and_handed_off(wired, caplog):
    caplog.set_level(logging.INFO)
    calls = wired(_prepared)
    repo, pub, event = Repo(), Pub(), _event()
    assert _relay(repo, event, pub=pub) == relay.HANDED_OFF
    assert calls == ["e-1"]
    ((topic, key, value, headers, timeout_s),) = pub.sent
    assert (topic, key, timeout_s) == ("alerts.v1", "p-1", 2.0)
    doc = json.loads(value)
    alert_contracts.validate("alert-event.v1", doc)
    assert value == env.encode(doc)
    assert (doc["handed_off_at"], doc["deadline"]) == (
        T1.isoformat(), (T1 + timedelta(seconds=20)).isoformat())
    assert (doc["lease_token"], doc["phase"], doc["shadow"]) == ("tok", "single", False)
    assert [verify(value, headers[SIG_HEADER], [secret])
            for secret in ("test-secret", "another-secret")] == [True, False]
    assert repo.trace == [("earlier", "e-1"),
                          ("hand_off", "e-1", "tok", T1, T1 + timedelta(seconds=20), 300)]
    assert "kafka_relay handed_off event=e-1 relay_ms=750" in caplog.text


def test_a_status_notice_is_keyed_by_kind(wired):
    wired(_prepared)
    pub = Pub()
    assert _relay(Repo(), _event("market_shock"), pub=pub) == relay.HANDED_OFF
    assert pub.sent[0][1] == "market_shock"


def test_an_earlier_undelivered_row_defers_this_one_by_a_second(wired):
    calls = wired(_prepared)
    repo, pub = Repo(earlier=True), Pub()
    assert _relay(repo, _event(), pub=pub) == relay.DEFERRED
    assert repo.trace == [("earlier", "e-1"), ("defer", "e-1", "tok", T1, 1.0)]
    assert calls == [] and pub.sent == []


def test_a_stale_defer_is_logged_and_still_deferred(wired, caplog):
    wired(_prepared)
    assert _relay(Repo(earlier=True, defer=False), _event()) == relay.DEFERRED
    assert "cause=stale_defer" in caplog.text


@pytest.mark.parametrize("sentinel", [alert_delivery.HELD, alert_delivery.STALE])
def test_a_withheld_row_publishes_nothing(wired, sentinel):
    wired(sentinel)
    repo, pub = Repo(), Pub()
    assert _relay(repo, _event(), pub=pub) == sentinel
    assert pub.sent == [] and repo.trace == [("earlier", "e-1")]


def test_an_open_breaker_goes_direct_after_the_ordering_gate(wired):
    calls = wired(_prepared)
    repo, pub = Repo(), Pub()
    assert _relay(repo, _event(), pub=pub, breaker=_breaker(open_=True)) == relay.DIRECT
    assert repo.trace == [("earlier", "e-1")] and calls == [] and pub.sent == []


def test_an_open_breaker_still_defers_a_later_row(wired):
    wired(_prepared)
    assert _relay(Repo(earlier=True), _event(), breaker=_breaker(open_=True)) == relay.DEFERRED


def test_a_direct_once_row_goes_direct(wired):
    calls = wired(_prepared)
    pub = Pub()
    assert _relay(Repo(), _event(**{DIRECT_ONCE: True}), pub=pub) == relay.DIRECT
    assert calls == [] and pub.sent == []


def test_a_publish_failure_trips_the_breaker_and_marks_the_row(wired, caplog):
    wired(_prepared)
    repo, breaker, event = Repo(), _breaker(), _event()
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert _relay(repo, event, pub=pub, breaker=breaker) == relay.DIRECT
    assert breaker.is_open()
    assert repo.trace == [("earlier", "e-1"), ("mark", "e-1", {DIRECT_ONCE: True})]
    assert event["payload"][DIRECT_ONCE] is True
    assert "kafka_relay publish_failed event=e-1 cause=publish_timeout" in caplog.text


def test_an_oversize_envelope_goes_direct_without_tripping(wired, monkeypatch, caplog):
    wired(_prepared)
    monkeypatch.setattr(env, "OVERSIZE_BYTES", 10)
    repo, pub, breaker = Repo(), Pub(), _breaker()
    assert _relay(repo, _event(), pub=pub, breaker=breaker) == relay.DIRECT
    assert pub.sent == [] and not breaker.is_open()
    assert repo.trace == [("earlier", "e-1")]
    assert "kafka_relay oversize event=e-1" in caplog.text


@pytest.mark.parametrize("result, text", [
    (False, "cause=stale_handoff"),
    (RuntimeError("db down"), "db down"),
])
def test_a_lost_hand_off_write_still_counts_as_handed_off(wired, caplog, result, text):
    wired(_prepared)
    pub = Pub()
    assert _relay(Repo(hand_off=result), _event(), pub=pub) == relay.HANDED_OFF
    assert len(pub.sent) == 1
    assert text in caplog.text


def test_a_failing_gate_propagates_to_the_tick(wired):
    wired(BlockedDelivery("channel_unavailable"))
    with pytest.raises(BlockedDelivery):
        _relay(Repo(), _event())


def test_the_default_publisher_and_breaker(wired, monkeypatch):
    wired(_prepared)
    pub = Pub()
    monkeypatch.setattr(kafka_client, "publisher", lambda: pub)
    monkeypatch.setattr(relay, "BREAKER", _breaker())
    outcome = asyncio.run(relay.relay_one(None, Repo(), _event(), Clock(T0, T1)))
    assert outcome == relay.HANDED_OFF and len(pub.sent) == 1


def test_prepare_resolves_lifecycle_delivery_at_call_time(monkeypatch):
    from swingbot.commands.scanning import lifecycle_delivery

    async def fake(bot, event, *, gates=True):
        return "seen:" + event["event_id"]

    monkeypatch.setattr(lifecycle_delivery, "prepare_event", fake)
    assert asyncio.run(relay._prepare(None, _event())) == "seen:e-1"


RECOVERED = {alert_delivery.SIMPLE_DONE_AT: 5000.0, alert_delivery.MIRROR_POSTED: True}


def _recovered(event):
    """What `prepare_alert_event` returns for a recovered row: the marks exist
    only in `prepared.event`."""
    return _prepared({**event, "payload": {**event["payload"], **RECOVERED}}, phase="full")


def test_recovered_marks_are_stored_before_the_publish(wired):
    wired(_recovered)
    repo, event = Repo(), _event(full_pending=False)
    pub = Pub()
    pub.sent = repo.trace   # one trace: the order of the store writes and the publish
    assert _relay(repo, event, pub=pub) == relay.HANDED_OFF
    earlier, marked, published, handed = repo.trace
    assert marked == ("mark_owned", "e-1", "tok", RECOVERED, T1)
    assert published[0] == "alerts.v1" and handed[0] == "hand_off"
    assert alert_delivery.envelope_phase(event["payload"]) == json.loads(published[2])["phase"] == "full"


def test_a_lease_lost_before_the_marks_publishes_nothing(wired, caplog):
    wired(_recovered)
    repo, pub = Repo(owned=False), Pub()
    assert _relay(repo, _event(full_pending=False), pub=pub) == relay.DEFERRED
    assert pub.sent == [] and [entry[0] for entry in repo.trace] == ["earlier", "mark_owned"]
    assert "kafka_relay event=e-1 cause=stale_marks" in caplog.text


def test_a_failed_marks_write_propagates_unpublished(wired):
    wired(_recovered)
    pub = Pub()
    with pytest.raises(RuntimeError, match="db down"):
        _relay(Repo(owned=RuntimeError("db down")), _event(full_pending=False), pub=pub)
    assert pub.sent == []


def test_a_publish_failure_keeps_the_recovered_marks(wired):
    wired(_recovered)
    event = _event(full_pending=False)
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert _relay(Repo(), event, pub=pub) == relay.DIRECT
    assert {**RECOVERED, DIRECT_ONCE: True}.items() <= event["payload"].items()


@pytest.mark.parametrize("age_s, outcome", [
    (299, relay.DEFERRED), (300, relay.DIRECT), (4000, relay.DIRECT)])
def test_the_ordering_gate_stops_waiting_after_the_held_max(wired, age_s, outcome):
    calls = wired(_prepared)
    repo, pub = Repo(earlier=True), Pub()
    event = {**_event(), "queued_at": (T0 - timedelta(seconds=age_s)).isoformat()}
    assert _relay(repo, event, pub=pub) == outcome
    assert calls == [] and pub.sent == []
    assert [entry[0] for entry in repo.trace] == (
        ["earlier", "defer"] if outcome == relay.DEFERRED else ["earlier"])


def test_an_old_row_with_nothing_ahead_is_still_published(wired):
    wired(_prepared)
    event = {**_event(), "queued_at": (T0 - timedelta(hours=2)).isoformat()}
    assert _relay(Repo(), event) == relay.HANDED_OFF


@pytest.mark.parametrize("broken", ["build_envelope", "encode"])
def test_an_envelope_that_cannot_be_built_goes_direct(wired, monkeypatch, caplog, broken):
    def fail(*args, **kwargs):
        raise ValueError("unsupported_send_kwarg:tts")

    wired(_prepared)
    monkeypatch.setattr(env, broken, fail)
    repo, pub, breaker, event = Repo(), Pub(), _breaker(), _event()
    assert _relay(repo, event, pub=pub, breaker=breaker) == relay.DIRECT
    assert pub.sent == [] and not breaker.is_open()   # the broker is not at fault
    assert repo.trace == [("earlier", "e-1"), ("mark", "e-1", {DIRECT_ONCE: True})]
    assert event["payload"][DIRECT_ONCE] is True
    assert "cause=envelope_failed: unsupported_send_kwarg:tts" in caplog.text


def test_a_nan_in_an_embed_goes_direct(wired, caplog):
    embed = SimpleNamespace(to_dict=lambda: {"title": "AAPL", "price": float("nan")})

    def prepared(event):
        built = _prepared(event)
        built.posts[0].kwargs["embed"] = embed
        return built

    wired(prepared)
    repo, pub, breaker = Repo(), Pub(), _breaker()
    assert _relay(repo, _event(), pub=pub, breaker=breaker) == relay.DIRECT
    assert pub.sent == [] and not breaker.is_open()
    assert ("mark", "e-1", {DIRECT_ONCE: True}) in repo.trace
    assert "cause=envelope_failed: Out of range float" in caplog.text


def test_a_lost_direct_mark_still_goes_direct(wired, caplog):
    wired(_prepared)
    repo, breaker, event = Repo(mark=RuntimeError("db down")), _breaker(), _event()
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert _relay(repo, event, pub=pub, breaker=breaker) == relay.DIRECT
    assert breaker.is_open() and event["payload"][DIRECT_ONCE] is True
    assert "cause=direct_mark_failed" in caplog.text


@pytest.mark.parametrize("mark", [None, RuntimeError("db down")])
def test_a_raising_hand_off_marks_the_row_for_a_direct_reclaim(wired, mark):
    wired(_prepared)
    repo, pub = Repo(hand_off=RuntimeError("db down"), mark=mark), Pub()
    assert _relay(repo, _event(), pub=pub) == relay.HANDED_OFF
    assert len(pub.sent) == 1
    assert repo.trace[-1] == ("mark", "e-1", {DIRECT_ONCE: True})


def test_a_reclaim_after_a_raising_hand_off_is_not_republished(wired):
    wired(_prepared)
    event, pub = _event(), Pub()
    repo = Repo(hand_off=RuntimeError("db down"))
    _relay(repo, event, pub=pub)
    stored = {**_event()["payload"], **repo.trace[-1][2]}   # what the row holds, not our copy
    assert _relay(repo, {**event, "payload": stored}, pub=pub) == relay.DIRECT
    assert len(pub.sent) == 1
