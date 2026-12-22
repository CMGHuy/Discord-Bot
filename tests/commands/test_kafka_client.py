"""v276: the bot's Kafka producer (off the event loop, 2 s ack wait) and the 60 s
breaker (spec § Python side, § Error handling summary)."""
import asyncio
import threading

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_client as kc


class FakeProducer:
    """Records produce calls; delivers on poll() per `outcome`: None = ok,
    a string = a delivery error, "never" = no callback at all."""

    def __init__(self, conf, outcome=None, refuse=None):
        self.conf, self.outcome, self.refuse = conf, outcome, refuse
        self.produced, self.pending, self.flushed = [], [], []
        self.threads = []

    def produce(self, topic, *, key, value, headers, on_delivery):
        self.threads.append(threading.get_ident())
        if self.refuse is not None:
            raise self.refuse
        self.produced.append((topic, key, value, headers))
        self.pending.append(on_delivery)

    def poll(self, timeout):
        if self.outcome == "never":
            return 0
        while self.pending:
            self.pending.pop(0)(self.outcome, object())
        return 1

    def flush(self, timeout):
        self.flushed.append(timeout)
        return 0


def _publisher(**fake):
    built = []

    def factory(conf):
        built.append(FakeProducer(conf, **fake))
        return built[-1]

    return kc.Publisher("kafka:9092", factory=factory), built


def _publish(publisher, **kw):
    return asyncio.run(publisher.publish("alerts.v1", "p-1", b"{}", {"x-sig": "ab"}, **kw))


def test_the_producer_settings():
    assert kc.PRODUCER_CONFIG == {
        "enable.idempotence": True, "acks": "all", "message.timeout.ms": 5000,
        "socket.timeout.ms": 2000, "queue.buffering.max.kbytes": 4096,
        "message.max.bytes": 2097152, "client.id": "swingbot-bot"}


def test_a_publish_waits_for_the_ack_and_sends_bytes():
    publisher, built = _publisher()
    _publish(publisher)
    (producer,) = built
    assert producer.conf == {"bootstrap.servers": "kafka:9092", **kc.PRODUCER_CONFIG}
    assert producer.produced == [("alerts.v1", b"p-1", b"{}", [("x-sig", b"ab")])]


def test_the_producer_is_built_once_and_reused():
    publisher, built = _publisher()
    _publish(publisher)
    _publish(publisher)
    assert len(built) == 1 and len(built[0].produced) == 2


def test_the_publish_runs_off_the_event_loop_thread():
    publisher, built = _publisher()
    loop_thread = []

    async def run():
        loop_thread.append(threading.get_ident())
        await publisher.publish("alerts.v1", "p-1", b"{}", {})

    asyncio.run(run())
    assert built[0].threads and built[0].threads[0] != loop_thread[0]


def test_a_delivery_error_is_a_publish_error():
    publisher, _ = _publisher(outcome="Broker: Not enough in-sync replicas")
    with pytest.raises(kc.PublishError, match="delivery_failed"):
        _publish(publisher)


def test_no_ack_in_time_is_a_publish_error():
    publisher, _ = _publisher(outcome="never")
    with pytest.raises(kc.PublishError, match="publish_timeout"):
        _publish(publisher, timeout_s=0.1)


@pytest.mark.parametrize("refusal", [BufferError("queue full"), ValueError("bad header")])
def test_a_refused_produce_is_a_publish_error(refusal):
    publisher, _ = _publisher(refuse=refusal)
    with pytest.raises(kc.PublishError, match="produce_failed") as caught:
        _publish(publisher)
    assert caught.value.__cause__ is refusal


def test_a_failing_poll_is_a_publish_error(monkeypatch):
    failure = RuntimeError("librdkafka fatal")

    def poll(self, timeout):
        raise failure

    monkeypatch.setattr(FakeProducer, "poll", poll)
    publisher, _ = _publisher()
    with pytest.raises(kc.PublishError, match="poll_failed:RuntimeError") as caught:
        _publish(publisher)
    assert caught.value.__cause__ is failure


def test_a_producer_that_cannot_be_built_is_a_publish_error():
    failure = ImportError("no librdkafka")

    def factory(conf):
        raise failure

    with pytest.raises(kc.PublishError, match="produce_failed:ImportError") as caught:
        _publish(kc.Publisher("kafka:9092", factory=factory))
    assert caught.value.__cause__ is failure


def test_close_flushes_a_built_producer_only():
    publisher, built = _publisher()
    publisher.close()                    # nothing built yet: no error
    _publish(publisher)
    publisher.close()
    assert built[0].flushed == [1.0]


def test_the_breaker_opens_for_sixty_seconds(caplog):
    now = [100.0]
    breaker = kc.Breaker(clock=lambda: now[0])
    assert not breaker.is_open()
    breaker.trip()
    assert breaker.is_open()
    assert "kafka breaker open for 60 s" in caplog.text
    now[0] = 159.9
    assert breaker.is_open()
    now[0] = 160.0
    assert not breaker.is_open()


def test_the_singleton_follows_the_bootstrap(monkeypatch):
    built = []
    monkeypatch.setattr(kc, "_default_factory",
                        lambda conf: built.append(FakeProducer(conf)) or built[-1])
    monkeypatch.setattr(kc, "_PUBLISHER", None)
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka:9092")
    first = kc.publisher()
    assert kc.publisher() is first
    asyncio.run(first.publish("alerts.v1", "p-1", b"{}", {}))
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka-2:9092")
    second = kc.publisher()
    assert second is not first
    assert built[0].flushed == [1.0]      # the old producer was closed
    asyncio.run(second.publish("alerts.v1", "p-1", b"{}", {}))
    assert built[1].conf["bootstrap.servers"] == "kafka-2:9092"
