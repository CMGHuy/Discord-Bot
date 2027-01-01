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
        self.committed_at = -1001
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

    def committed(self, partitions, timeout=None):
        return [TopicPartition(p.topic, p.partition, self.committed_at) for p in partitions]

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
    fake = FakeConsumer(high=0)
    consumer = _consumer(bot, fake)
    consumer.step(fake)                       # idle: the next measurement is not due yet
    assert consumer.lag == 0
    fake.queue.append(_record())
    fake.high = 1
    assert consumer.step(fake) is None
    assert fake.seeks == [(TOPIC_RESULTS, 0, 0)] and fake.commits == [] and consumer.lag == 1
    assert "not applied: retried" in caplog.text
    assert consumer.step(fake) == "delivered"
    assert fake.commits == [0] and len(applied) == 2


def test_an_apply_timeout_cancels_it_and_seeks_back(bot, monkeypatch, caplog):
    cancelled = threading.Event()

    async def never_returns(bot, repo, result, *, now):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(results, "apply_result", never_returns)
    monkeypatch.setattr(results, "APPLY_TIMEOUT_S", 0.05)
    fake = FakeConsumer(_record())
    assert _consumer(bot, fake).step(fake) is None
    assert fake.seeks == [(TOPIC_RESULTS, 0, 0)] and fake.commits == []
    assert cancelled.wait(5) and "not applied: retried" in caplog.text


def test_a_failed_commit_is_swallowed_and_the_replay_is_harmless(bot, monkeypatch, caplog):
    seen = []

    class Repo:
        def get(self, event_id):
            return {"event_id": event_id, "kind": "plan_transition", "delivered_at": None,
                    "payload": {}}

        def record_delivered(self, event_id, ids, *, now):
            seen.append(ids)
            return len(seen) == 1             # the replay finds the row delivered

    async def prepare(bot, event, phase):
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


@pytest.mark.parametrize("committed, lag", [(5, 0), (3, 2)])
def test_after_a_restart_lag_counts_from_the_committed_offset(bot, committed, lag):
    fake = FakeConsumer(high=5)               # nothing polled yet: position is unknown
    fake.committed_at = committed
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


def test_the_thread_starts_subscribes_and_stops(bot):
    fake = FakeConsumer()
    consumer = _consumer(bot, fake)
    consumer.start()
    first = consumer._thread
    consumer.start()                          # already alive: no second thread
    assert consumer._thread is first
    time.sleep(0.1)
    assert consumer.alive() and fake.subscribed == [TOPIC_RESULTS]
    consumer.stop()
    assert not consumer.alive() and fake.closed


def _refuses(conf):
    raise RuntimeError("bad conf")


@pytest.mark.parametrize("factory, text", [
    (_refuses, "consumer not started"),
    (lambda conf: FakeConsumer(poll_error=RuntimeError("fatal")), "consumer thread died")])
def test_a_dying_thread_ends_and_says_why(bot, caplog, factory, text):
    consumer = results.ResultConsumer(bot, bootstrap="b:1", repo=object(), factory=factory)
    consumer.start()
    consumer._thread.join(5)
    assert not consumer.alive() and text in caplog.text


class _CloseFails(FakeConsumer):
    def close(self):
        raise RuntimeError("close boom")


def test_a_failing_close_still_ends_the_thread(bot, caplog):
    consumer = _consumer(bot, _CloseFails())
    consumer.start()
    consumer.stop()
    assert not consumer.alive() and "consumer close failed" in caplog.text


_RealConsumer = results.ResultConsumer


class _StuckConsumer(FakeConsumer):
    """poll() blocks until released, as a long apply would."""

    def __init__(self):
        super().__init__()
        self.polling, self.release = threading.Event(), threading.Event()

    def poll(self, timeout):
        self.polling.set()
        self.release.wait(10)


def test_replacing_a_consumer_signals_it_without_waiting(supervised, bot, monkeypatch):
    fake = _StuckConsumer()
    old = _RealConsumer(bot, bootstrap="kafka:9092", repo=object(), factory=lambda conf: fake)
    old.start()
    try:
        assert fake.polling.wait(5)
        monkeypatch.setattr(results, "_CONSUMER", old)
        monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka2:9092")
        began = time.monotonic()
        results.ensure_running(bot)           # runs on the bot loop: must not join
        assert time.monotonic() - began < 1.0
        assert old._stop.is_set() and old.alive()
        assert Recorder.started == ["kafka2:9092"]
    finally:
        fake.release.set()
        old.stop()
    assert not old.alive() and fake.closed


class Recorder:
    started = []

    def __init__(self, bot, *, bootstrap, **_):
        self.bootstrap, self.live, self.stopped = bootstrap, True, False
        self.heartbeat = self.lag = None

    def start(self):
        Recorder.started.append(self.bootstrap)

    def alive(self):
        return self.live

    def signal_stop(self):
        self.signalled = True

    def stop(self, timeout_s=5.0):
        self.stopped, self.live = True, False


@pytest.fixture
def supervised(monkeypatch):
    Recorder.started = []
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(results, "ResultConsumer", Recorder)
    monkeypatch.setattr(results, "_LAST_START", None)
    monkeypatch.setattr(results, "_monotonic", lambda: clock.now)
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka:9092")
    return clock


def test_the_supervisor_needs_a_bot_loop(supervised):
    results.ensure_running(SimpleNamespace())
    results.ensure_running(None)
    assert Recorder.started == [] and results.consumer_running() is False


def test_the_supervisor_starts_once_and_restarts_a_dead_consumer(supervised, bot, caplog):
    caplog.set_level("INFO")
    results.ensure_running(bot)
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092"] and results.consumer_running()
    assert "consumer started bootstrap=kafka:9092" in caplog.text
    results._CONSUMER.live = False
    supervised.now += 10                      # inside the backoff: no restart yet
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092"]
    supervised.now += 30
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092", "kafka:9092"]
    assert "consumer restarted bootstrap=kafka:9092" in caplog.text


def test_a_new_bootstrap_restarts_the_consumer(supervised, bot, monkeypatch):
    results.ensure_running(bot)
    old = results._CONSUMER
    supervised.now += 31
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka2:9092")
    results.ensure_running(bot)
    assert old.signalled and not old.stopped         # signalled, never joined
    assert Recorder.started == ["kafka:9092", "kafka2:9092"]


def test_stop_consumer_clears_it(supervised, bot):
    results.ensure_running(bot)
    old = results._CONSUMER
    results.stop_consumer()
    results.stop_consumer()                   # idempotent
    assert old.stopped and results._CONSUMER is None
    assert results.consumer_health() == results.ConsumerHealth(False, None, None)


def _transact(producer, topic, result, *, commit=True):
    producer.begin_transaction()
    producer.produce(topic, key=b"E1", value=json.dumps(result).encode())
    assert producer.flush(10) == 0
    producer.commit_transaction(10) if commit else producer.abort_transaction(10)


@pytest.mark.kafka
def test_a_result_round_trips_through_a_real_broker(kafka_bootstrap, bot, monkeypatch):
    from confluent_kafka import Consumer, Producer
    from confluent_kafka.admin import AdminClient, NewTopic

    topic, group = f"v276-results-{uuid4().hex[:8]}", f"v276-test-{uuid4().hex[:8]}"
    admin = AdminClient({"bootstrap.servers": kafka_bootstrap})
    admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])[topic].result(15)
    try:
        applied = _fake_apply(monkeypatch)
        producer = Producer({"bootstrap.servers": kafka_bootstrap,
                             "transactional.id": f"v276-test-{uuid4().hex[:8]}"})
        producer.init_transactions(30)        # as the dispatcher writes: one result, one commit
        _transact(producer, topic, {**RESULT, "event_id": "ABORTED"}, commit=False)
        _transact(producer, topic, RESULT)
        consumer = results.ResultConsumer(bot, bootstrap=kafka_bootstrap, group=group,
                                          topic=topic, repo=object())
        monkeypatch.setattr(results, "_CONSUMER", consumer)
        consumer.start()
        healthy, deadline = False, time.monotonic() + 30
        while time.monotonic() < deadline and not (applied and healthy):
            time.sleep(0.2)
            healthy = results.consumer_health().healthy
        consumer.stop()
        assert [result["event_id"] for result, _, _ in applied] == ["E1"] and healthy
        check = Consumer({"bootstrap.servers": kafka_bootstrap, "group.id": group})
        [committed] = check.committed([TopicPartition(topic, 0)], timeout=10)
        check.close()
        assert committed.offset == 3          # past the aborted record, its marker and E1
    finally:
        admin.delete_topics([topic])


# --- V276-18c: the delivery tick's wiring ------------------------------------

import logging
from datetime import datetime, timezone

from swingbot.commands.scanning import lifecycle_delivery as delivery


class ClaimRepo:
    def __init__(self):
        self.claims = []

    def prune_delivered(self, *, now, publish_since=None):
        return 0

    def claim_one(self, owner, *, now, results_healthy=True):
        self.claims.append(results_healthy)
        return None


@pytest.fixture
def wiring(monkeypatch):
    state = SimpleNamespace(ensured=[], running=False,
                            health=results.ConsumerHealth(True, 1.0, 0))
    monkeypatch.setattr(results, "ensure_running", lambda bot: state.ensured.append(bot))
    monkeypatch.setattr(results, "consumer_running", lambda: state.running)
    monkeypatch.setattr(results, "consumer_health", lambda now=None: state.health)
    return state


def _tick(monkeypatch, mode):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
    repo = ClaimRepo()
    asyncio.run(delivery.deliver_lifecycle_tick(
        "BOT", repo=repo, now=lambda: datetime(2026, 12, 16, 15, tzinfo=timezone.utc)))
    return repo.claims


@pytest.mark.parametrize("mode", ["java", "shadow"])
def test_outside_python_the_tick_supervises_and_claims_by_health(wiring, monkeypatch, caplog,
                                                                 mode):
    caplog.set_level(logging.INFO)
    wiring.health = results.ConsumerHealth(False, 40.0, 3)
    assert _tick(monkeypatch, mode) == [False]
    assert wiring.ensured == ["BOT"]
    assert f"mode={mode} results=unhealthy" in caplog.text


def test_a_healthy_consumer_lets_held_rows_wait_for_their_lease_only(wiring, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    assert _tick(monkeypatch, "java") == [True]
    assert "mode=java results=ok" in caplog.text


def test_python_mode_without_a_consumer_claims_as_today(wiring, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    wiring.health = results.ConsumerHealth(False, None, None)
    assert _tick(monkeypatch, "python") == [True]
    assert wiring.ensured == [] and "mode=python results=off" in caplog.text


def test_python_mode_after_a_flip_still_waits_for_a_lagging_consumer(wiring, monkeypatch):
    wiring.running, wiring.health = True, results.ConsumerHealth(False, 2.0, 1)
    assert _tick(monkeypatch, "python") == [False]
    assert wiring.ensured == []


def test_a_failing_supervisor_never_stops_the_tick(wiring, monkeypatch, caplog):
    def broken(bot):
        raise RuntimeError("no librdkafka")

    monkeypatch.setattr(results, "ensure_running", broken)
    assert _tick(monkeypatch, "java") == [True]
    assert "results_consumer_start_failed" in caplog.text
