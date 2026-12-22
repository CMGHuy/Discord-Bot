"""v276: the bot's one Kafka producer (spec § Python side): publishes on a worker thread, waits for the broker ack, and a breaker that sends rows direct for 60 s after a failure."""
import asyncio
import logging
import threading
import time

from swingbot import config

log = logging.getLogger(__name__)

# queue.buffering.max.kbytes is librdkafka's buffer.memory; message.max.bytes
# matches the topic's max.message.bytes (the librdkafka default is 1 000 000).
PRODUCER_CONFIG = {
    "enable.idempotence": True,
    "acks": "all",
    "message.timeout.ms": 5000,
    "socket.timeout.ms": 2000,
    "queue.buffering.max.kbytes": 4096,
    "message.max.bytes": 2097152,
    "client.id": "swingbot-bot",
}


class PublishError(Exception):
    """Every publish failure: produce refused, delivery error, a failed poll, or no ack in time."""


class Breaker:
    """Open for `open_s` seconds after a trip; a fresh breaker is closed."""

    def __init__(self, open_s: float = 60.0, clock=time.monotonic):
        self.open_s = open_s
        self.clock = clock
        self.opened_until = float("-inf")

    def is_open(self) -> bool:
        return self.clock() < self.opened_until

    def trip(self) -> None:
        self.opened_until = self.clock() + self.open_s
        log.warning("kafka breaker open for %.0f s", self.open_s)


def _default_factory(conf: dict):
    # Imported here so `python` dispatch mode never loads librdkafka.
    from confluent_kafka import Producer

    return Producer(conf)


class Publisher:
    """A lazily built, reused producer whose blocking calls run off the event loop."""

    def __init__(self, bootstrap: str, *, factory=None):
        self.bootstrap = bootstrap
        self._factory = factory or _default_factory
        self._producer = None
        self._build_lock = threading.Lock()

    def _producer_now(self):
        with self._build_lock:
            if self._producer is None:
                self._producer = self._factory(
                    {"bootstrap.servers": self.bootstrap, **PRODUCER_CONFIG})
            return self._producer

    def _produce_and_wait(self, topic, key, value, headers, timeout_s):
        outcome = {}
        done = threading.Event()

        def on_delivery(err, msg):
            outcome["err"] = err
            done.set()

        try:
            producer = self._producer_now()
            producer.produce(topic, key=key.encode("utf-8"), value=value,
                             headers=[(name, text.encode("utf-8")) for name, text in headers.items()],
                             on_delivery=on_delivery)
        except Exception as exc:                        # BufferError, KafkaException, ValueError
            raise PublishError(f"produce_failed:{type(exc).__name__}") from exc
        until = time.monotonic() + timeout_s
        while not done.is_set() and time.monotonic() < until:
            try:
                producer.poll(0.05)
            except Exception as exc:
                raise PublishError(f"poll_failed:{type(exc).__name__}") from exc
        if not done.is_set():
            raise PublishError("publish_timeout")
        if outcome["err"] is not None:
            raise PublishError(f"delivery_failed:{outcome['err']}")

    async def publish(self, topic: str, key: str, value: bytes, headers: dict[str, str],
                      *, timeout_s: float = 2.0) -> None:
        await asyncio.to_thread(self._produce_and_wait, topic, key, value, headers, timeout_s)

    def close(self) -> None:
        if self._producer is not None:
            self._producer.flush(1.0)
            self._producer = None


_PUBLISHER: "Publisher | None" = None
_LOCK = threading.Lock()


def publisher() -> Publisher:
    """The module singleton, rebuilt when KAFKA_BOOTSTRAP changes."""
    global _PUBLISHER
    with _LOCK:
        if _PUBLISHER is None or _PUBLISHER.bootstrap != config.KAFKA_BOOTSTRAP:
            if _PUBLISHER is not None:
                _PUBLISHER.close()
            _PUBLISHER = Publisher(config.KAFKA_BOOTSTRAP)
        return _PUBLISHER
