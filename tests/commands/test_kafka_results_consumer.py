"""v276: the delivery-results.v1 consumer -- step, commit after apply, seek back on
failure, lag and heartbeat (V276-18); the thread, the supervisor and the one
real-broker test (V276-18b); the tick's wiring (V276-18c)."""
import asyncio
import json
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from confluent_kafka import TopicPartition

from swingbot import config
from swingbot.commands.scanning import kafka_results as results
from swingbot.commands.scanning.kafka_envelope import TOPIC_RESULTS

RESULT = {"schema_version": 1, "event_id": "E1", "plan_id": "p-1", "lease_token": "tok",
          "phase": "single", "shadow": False, "kind": "delivered",
          "posts": [{"role": "single", "channel_id": "1", "message_id": "2",
                     "acked_at": "2026-12-16T10:00:01Z", "digest": "a" * 64}],
          "handed_off_at": "2026-12-16T10:00:00Z", "completed_at": "2026-12-16T10:00:01Z",
          "error": None, "retry_after_s": None, "reason": None}


class Msg:
    def __init__(self, value, offset=0, error=None):
        self._value, self._offset, self._error = value, offset, error

    def value(self):
        return self._value

    def error(self):
        return self._error

    def topic(self):
        return TOPIC_RESULTS

    def partition(self):
        return 0

    def offset(self):
        return self._offset


class FakeConsumer:
    def __init__(self, *messages, high=1, commit_error=None, poll_error=None):
        self.queue, self.high = list(messages), high
        self.commit_error, self.poll_error = commit_error, poll_error
        self.commits, self.seeks, self.position_of = [], [], -1001
        self.subscribed, self.closed, self.last = None, False, None

    def subscribe(self, topics):
        self.subscribed = topics

    def poll(self, timeout):
        if self.poll_error is not None:
            raise self.poll_error
        if not self.queue:
            time.sleep(min(timeout, 0.01))
            return None
        self.last = self.queue.pop(0)
        self.position_of = self.last.offset() + 1
        return self.last

    def commit(self, *, message, asynchronous):
        if self.commit_error is not None:
            raise self.commit_error
        self.commits.append(message.offset())

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))
        self.position_of = partition.offset
        self.queue.insert(0, self.last)

    def assignment(self):
        return [TopicPartition(TOPIC_RESULTS, 0)]

    def position(self, partitions):
        return [TopicPartition(p.topic, p.partition, self.position_of) for p in partitions]

    def get_watermark_offsets(self, partition, timeout=None, cached=False):
        return 0, self.high

    def close(self):
        self.closed = True


@pytest.fixture
def bot():
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield SimpleNamespace(loop=loop, loop_thread=thread.ident)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(results, "_CONSUMER", None)
    monkeypatch.setattr(results, "RETRY_S", 0.0)


def _fake_apply(monkeypatch, *outcomes):
    applied, queue = [], list(outcomes)

    async def apply_result(bot, repo, result, *, now):
        applied.append((result, threading.get_ident(), now.tzinfo is not None))
        outcome = queue.pop(0) if queue else "delivered"
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(results, "apply_result", apply_result)
    return applied


def _consumer(bot, fake=None):
    return results.ResultConsumer(bot, bootstrap="b:1", repo=object(),
                                  factory=lambda conf: fake)


def _record(offset=0):
    return Msg(json.dumps(RESULT).encode(), offset)


def test_the_consumer_config(bot):
    conf = _consumer(bot).config()
    assert conf["bootstrap.servers"] == "b:1" and conf["group.id"] == "swingbot-bot"
    assert conf["isolation.level"] == "read_committed" and conf["enable.auto.commit"] is False
    assert conf["auto.offset.reset"] == "earliest"
    assert (conf["fetch.max.bytes"], conf["max.partition.fetch.bytes"]) == (4194304, 2621440)


def test_a_record_is_applied_on_the_bot_loop_then_committed(bot, monkeypatch):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(_record())
    consumer = _consumer(bot, fake)
    assert consumer.step(fake) == "delivered"
    assert applied == [(RESULT, bot.loop_thread, True)] and fake.commits == [0]
    assert abs(consumer.heartbeat - time.time()) < 5 and consumer.lag == 0


def test_a_failed_apply_seeks_back_and_commits_nothing(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch, RuntimeError("db down"), "delivered")
    fake = FakeConsumer(_record(), high=1)
    consumer = _consumer(bot, fake)
    assert consumer.step(fake) is None
    assert fake.seeks == [(TOPIC_RESULTS, 0, 0)] and fake.commits == [] and consumer.lag == 1
    assert "not applied: retried" in caplog.text
    assert consumer.step(fake) == "delivered"
    assert fake.commits == [0] and len(applied) == 2   # lag is re-measured within LAG_EVERY_S


def test_a_failed_commit_is_swallowed_and_the_replay_is_harmless(bot, monkeypatch, caplog):
    seen = []

    class Repo:
        def get(self, event_id):
            return {"event_id": event_id, "kind": "plan_transition", "delivered_at": None,
                    "payload": {}}

        def record_delivered(self, event_id, ids, *, now):
            seen.append(ids)
            return len(seen) == 1             # the replay finds the row delivered

    async def prepare(bot, event):
        return None

    monkeypatch.setattr(results, "_prepare", prepare)
    first = FakeConsumer(_record(), commit_error=RuntimeError("coordinator moved"))
    consumer = results.ResultConsumer(bot, bootstrap="b:1", repo=Repo(),
                                      factory=lambda conf: None)
    assert consumer.step(first) == "delivered" and "commit failed" in caplog.text
    replay = FakeConsumer(_record())          # after a restart, the same record again
    assert consumer.step(replay) == "duplicate" and replay.commits == [0]


def test_undecodable_bytes_are_committed_as_invalid(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(Msg(b"\xff not json"))
    assert _consumer(bot, fake).step(fake) == "invalid"
    assert applied == [] and fake.commits == [0] and "undecodable record" in caplog.text


def test_a_broker_error_record_is_neither_applied_nor_committed(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(Msg(None, error="_PARTITION_EOF"))
    assert _consumer(bot, fake).step(fake) is None
    assert applied == [] and fake.commits == [] and "consumer error" in caplog.text


@pytest.mark.parametrize("high, lag", [(0, 0), (4, 4)])   # empty topic; unknown position
def test_lag_counts_unread_records(bot, high, lag):
    fake = FakeConsumer(high=high)
    consumer = _consumer(bot, fake)
    consumer.step(fake)
    assert consumer.lag == lag


def test_lag_is_unknown_without_an_assignment_or_on_error(bot):
    fake = FakeConsumer()
    fake.assignment = lambda: []
    consumer = _consumer(bot, fake)
    consumer.step(fake)
    assert consumer.lag is None

    def down(*args, **kwargs):
        raise RuntimeError("broker down")

    broken = FakeConsumer()
    broken.get_watermark_offsets = down
    consumer = _consumer(bot, broken)
    consumer.step(broken)
    assert consumer.lag is None


@pytest.mark.parametrize("beat, lag, now, expected", [
    (100.0, 0, 110.0, (True, 10.0, 0)), (100.0, 0, 130.0, (False, 30.0, 0)),
    (100.0, 2, 101.0, (False, 1.0, 2)), (100.0, None, 101.0, (False, 1.0, None)),
    (None, 0, 101.0, (False, None, 0))])
def test_consumer_health(monkeypatch, beat, lag, now, expected):
    monkeypatch.setattr(results, "_CONSUMER", SimpleNamespace(heartbeat=beat, lag=lag))
    assert tuple(results.consumer_health(now)) == expected


def test_no_consumer_is_unhealthy():
    assert results.consumer_health() == results.ConsumerHealth(False, None, None)
