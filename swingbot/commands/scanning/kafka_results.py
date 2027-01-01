"""v276: the bot's side of delivery-results.v1 -- apply_result applies one record
(spec § Python side, result table; § Fencing rule 4). ResultConsumer takes one
record at a time, commits it after the database write and reports its health.

A row's posts are rebuilt before the write (which may change its phase) and their
after-post hooks run only when the write took effect, so a replayed record runs
none twice. The cooldown's 'posted' row is no hook: it is written before the
delivery, once per plan, so a restart in between cannot lose it.
"""
import asyncio
import atexit
import concurrent.futures
import functools
import json
import logging
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import NamedTuple

import discord
import jsonschema

from swingbot import config
from swingbot.core.db.repositories.notify_queue import MIRROR_POSTED_KEY, notify_queue_repo
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.scanning.alert_outbox import FULL_PENDING

from . import alert_delivery, cooldown
from .alert_delivery import FULL_MESSAGE_ID, TWO_PHASE_AT
from .kafka_envelope import TOPIC_RESULTS, append_shadow_log
from .prepared_posts import MessageRef, Prepared

log = logging.getLogger(__name__)

RESULT_KINDS = ("delivered", "partial", "retryable", "expired", "rejected")
OUTCOMES = ("delivered", "phase_delivered", "duplicate", "rescheduled", "direct_once",
            "stale_token", "shadow_logged", "invalid")
_DIRECT_NOW = ("expired", "rejected")   # no retry in Java can help: the bot posts it now

_COOLDOWN_ROLES = {"simple": "mirror", "single": "full"}   # phase -> the post that starts it

CONSUMER_GROUP = "swingbot-bot"
HEARTBEAT_MAX_S = 30.0
POLL_S = 1.0
LAG_EVERY_S = 5.0
APPLY_TIMEOUT_S = 60.0
PREPARE_TIMEOUT_S = 20   # below APPLY_TIMEOUT_S, so a hung rebuild still leaves time to write
RETRY_S = 1.0
RESTART_BACKOFF_S = 30.0
CONSUMER_CONFIG = {
    "group.id": CONSUMER_GROUP,
    "isolation.level": "read_committed",
    "enable.auto.commit": False,
    # The group starts with the first shadow/java tick, before any result exists.
    "auto.offset.reset": "earliest",
    "fetch.max.bytes": 4194304,
    "max.partition.fetch.bytes": 2621440,
}


class ConsumerHealth(NamedTuple):
    healthy: bool
    heartbeat_age_s: float | None
    lag: int | None


_CONSUMER = None   # the supervised ResultConsumer
_LAST_START = None   # _monotonic() of the supervisor's last start
_monotonic = time.monotonic


def _valid(result) -> bool:
    """False (logged) for a record no retry can make applicable."""
    event_id = result.get("event_id") if isinstance(result, dict) else None
    try:
        alert_contracts.validate("delivery-result.v1", result)
    except jsonschema.ValidationError as exc:
        log.warning("kafka_results invalid result event=%s cause=%s", event_id, exc.message)
        return False
    if result["kind"] == "delivered" and not result["posts"]:
        log.warning("kafka_results invalid result event=%s cause=%s", event_id,
                    "delivered_without_posts")
        return False
    return True


async def _prepare(bot, event, phase):
    from .lifecycle_delivery import prepare_event   # it imports this module (V276-18)

    return await prepare_event(bot, event, gates=False, phase=phase)


async def _rebuild(bot, row, phase) -> Prepared | None:
    """The posts of the phase Java delivered, with their hooks, or None: a delivery
    is recorded even when its posts can no longer be rebuilt. The row may read as a
    later phase by now (its full part was filled while the simple post was in flight)."""
    try:
        prepared = await asyncio.wait_for(_prepare(bot, row, phase), PREPARE_TIMEOUT_S)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        swallowed(log, "ops.kafka_result_rebuild", exc,
                  "kafka_results event=%s posts not rebuilt: after-post hooks skipped",
                  row["event_id"])
        return None
    if not isinstance(prepared, Prepared):
        log.warning("kafka_results event=%s posts not rebuilt: after-post hooks skipped",
                    row["event_id"])
        return None
    return prepared


def _acked(post) -> datetime:
    return datetime.fromisoformat(post["acked_at"])


async def _run_hook(post, landed, event_id) -> None:
    try:
        ref = MessageRef(int(landed["channel_id"]), int(landed["message_id"]))
        await post.after(ref, _acked(landed).timestamp())
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        swallowed(log, "ops.kafka_result_hook", exc,
                  "kafka_results event=%s %s after-post hook failed", event_id, post.role)


async def _run_hooks(prepared, result) -> None:
    """Each rebuilt post's `after` with the landed post of its role. An echoed
    post is skipped: its hook ran when it landed."""
    if prepared is None:
        return
    landed = {post["role"]: post for post in result["posts"]}
    for post in prepared.posts:
        match = landed.get(post.role)
        if post.after is None or post.already_posted_message_id or match is None:
            continue
        await _run_hook(post, match, result["event_id"])


def _full_marks(row, result, now) -> dict:
    """The payload marks of a landed full alert, on any `alert` row. A re-claim
    that finds FULL_MESSAGE_ID acknowledges the post, never repeats it.
    TWO_PHASE_AT, as on the direct path, belongs to simple-first rows only."""
    full = next((post for post in result["posts"] if post["role"] == "full"), None)
    if full is None:
        return {}
    marks = {FULL_MESSAGE_ID: full["message_id"]}
    if result["phase"] == "single" and FULL_PENDING in row["payload"]:
        marks[TWO_PHASE_AT] = now.timestamp()
    return marks


def _record_cooldown(row, result) -> None:
    """The cooldown's 'posted' row, where the python path writes it: an alert's
    simple post, or the full post of a single phase. Written before the delivery
    and again (a no-op once it exists) for a replay that finds the row delivered,
    so a restart never lets the next scan alert the same symbol twice."""
    role = _COOLDOWN_ROLES.get(result["phase"])
    landed = next((post for post in result["posts"] if post["role"] == role), None)
    if row.get("kind") != "alert" or landed is None:
        return
    try:
        plan = alert_delivery._load_plan(row["payload"]["plan_id"])
        if plan is None:
            raise LookupError("plan_missing")
        cooldown.record_posted_once(plan, _acked(landed))
    except Exception as exc:
        swallowed(log, "ops.kafka_result_cooldown", exc,
                  "kafka_results event=%s cooldown not recorded", row["event_id"])


def _write_delivered(repo, row, result, now) -> bool:
    """The marks first: if a later write is lost, they still stop a re-post."""
    marks = _full_marks(row, result, now)
    marked = not marks or repo.mark_payload(row["event_id"], marks)
    _record_cooldown(row, result)
    if not marked:
        return False
    ids = [post["message_id"] for post in result["posts"]]
    return repo.record_delivered(row["event_id"], ids, now=now)


def _write_phase_delivered(repo, row, result, now) -> bool:
    _record_cooldown(row, result)
    ids = [post["message_id"] for post in result["posts"]]
    return repo.record_phase_delivered(row["event_id"], ids, now=now,
                                       hold_s=config.ALERT_FULL_HOLD_S)


async def _apply_delivered(bot, repo, row, result, now) -> str:
    prepared = await _rebuild(bot, row, result["phase"])
    write, outcome = _write_delivered, "delivered"
    if result["phase"] == "simple":
        write, outcome = _write_phase_delivered, "phase_delivered"
    if not await asyncio.to_thread(write, repo, row, result, now):
        return "duplicate"
    await _run_hooks(prepared, result)
    return outcome


def _next_attempt(row) -> dict:
    """The row as `reschedule_handoff` counts it (`hand_off` gave the claim's
    attempt back)."""
    return {**row, "attempt_count": int(row.get("attempt_count", 0)) + 1}


def _retry_plan(row, result) -> tuple[float, bool]:
    """(delay_s, direct_once) for a result that did not deliver (spec result table)."""
    if result["kind"] in _DIRECT_NOW:
        return 0.0, True
    from .lifecycle_delivery import _delay, _out_of_attempts   # it imports this module (V276-18)

    counted = _next_attempt(row)
    hint = SimpleNamespace(retry_after=result["retry_after_s"])
    return float(_delay(counted, hint, False)), _out_of_attempts(counted)


def _landed_updates(result) -> dict:
    """A landed mirror's id, which the next envelope echoes to Java."""
    if result["phase"] != "single":
        return {}
    mirror = next((post for post in result["posts"] if post["role"] == "mirror"), None)
    return {} if mirror is None else {MIRROR_POSTED_KEY: mirror["message_id"]}


async def _note_rejected(row, result) -> None:
    """One ops-channel note; a failed one never changes the outcome."""
    from . import ops_watch

    reason = result["reason"] or result["error"] or "no reason given"
    embed = discord.Embed(
        title="Alert dispatcher rejected an envelope",
        description=f"Row {row['event_id']} ({row.get('kind')}) went to alerts.v1.dlq: {reason}. "
                    "The bot posts it directly on its next claim.")
    try:
        posted = await ops_watch._post(embed)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        swallowed(log, "ops.kafka_result_rejected_note", exc,
                  "kafka_results event=%s rejected note not posted", row["event_id"])
        return
    if not posted:
        log.warning("kafka_results event=%s rejected: no ops channel configured",
                    row["event_id"])


def _write_failed(repo, row, result, now, *, delay_s, direct) -> bool:
    """Landed posts are marked first and without the lease: when this token is
    stale the reschedule writes nothing, and a later claim must still not post
    them a second time."""
    marks = {**_landed_updates(result), **_full_marks(row, result, now)}
    if marks:
        repo.mark_payload(row["event_id"], marks)
    _record_cooldown(row, result)
    return repo.reschedule_handoff(
        row["event_id"], result["lease_token"], now=now, delay_s=delay_s,
        error_code=f"dispatcher_{result['kind']}", direct_once=direct)


async def _apply_failed(bot, repo, row, result, now) -> str:
    delay_s, direct = _retry_plan(row, result)
    prepared = await _rebuild(bot, row, result["phase"]) if result["posts"] else None
    write = functools.partial(_write_failed, repo, row, result, now,
                              delay_s=delay_s, direct=direct)
    if not await asyncio.to_thread(write):
        log.warning("kafka_results event=%s cause=stale_result kind=%s", row["event_id"],
                    result["kind"])
        return "stale_token"
    log.info("kafka_results event=%s kind=%s error=%s reason=%s", row["event_id"],
             result["kind"], result["error"], result["reason"])
    await _run_hooks(prepared, result)
    if result["kind"] == "rejected":
        await _note_rejected(row, result)
    return "direct_once" if direct else "rescheduled"


async def _apply_live(bot, repo, result, now) -> str:
    row = await asyncio.to_thread(repo.get, result["event_id"])
    if row is None:
        return "duplicate"
    if row.get("delivered_at"):
        await asyncio.to_thread(_record_cooldown, row, result)
        return "duplicate"
    if result["kind"] == "delivered":
        return await _apply_delivered(bot, repo, row, result, now)
    return await _apply_failed(bot, repo, row, result, now)


async def apply_result(bot, repo, result: dict, *, now: datetime) -> str:
    """v276: apply one delivery-result.v1 record. Raises only a storage error, so
    the consumer leaves the offset uncommitted and retries the record."""
    if not _valid(result):
        return "invalid"
    if result["shadow"]:
        await asyncio.to_thread(append_shadow_log, {"type": "shadow_result", **result})
        outcome = "shadow_logged"
    else:
        outcome = await _apply_live(bot, repo, result, now)
    log.info("kafka_results event=%s kind=%s phase=%s outcome=%s", result["event_id"],
             result["kind"], result["phase"], outcome)
    return outcome


def _partition(message):
    from confluent_kafka import TopicPartition   # python mode never loads librdkafka

    return TopicPartition(message.topic(), message.partition(), message.offset())


def _decode(message) -> dict | None:
    """The record's JSON, or None (logged). JSON that is not an object goes on to
    apply_result, which calls it invalid."""
    try:
        return json.loads(message.value())
    except (TypeError, ValueError):
        log.warning("kafka_results undecodable record offset=%s/%s",
                    message.partition(), message.offset())
        return None


def _unread(consumer, partition, position) -> int:
    """Records behind the high watermark. A position is unknown until a record is
    read (after a restart), so the committed offset stands in for it, and the low
    watermark only when the group has committed nothing."""
    offset = position.offset
    if offset < 0:
        [committed] = consumer.committed([partition], timeout=1.0)
        offset = committed.offset
    low, high = consumer.get_watermark_offsets(partition, timeout=1.0, cached=False)
    return max(0, high - (offset if offset >= 0 else low))


def _lag(consumer) -> int | None:
    """Unread records on the assigned partitions, or None when that is unknown."""
    try:
        parts = consumer.assignment()
        if not parts:
            return None
        return sum(_unread(consumer, part, position)
                   for part, position in zip(parts, consumer.position(parts)))
    except Exception as exc:
        # DEBUG: in a broker outage the health signal and the ops watch report it.
        swallowed(log, "ops.kafka_results_lag", exc, "kafka_results lag not measured",
                  level=logging.DEBUG)
        return None


def _commit(consumer, message) -> None:
    try:
        consumer.commit(message=message, asynchronous=False)
    except Exception as exc:
        swallowed(log, "ops.kafka_results_commit", exc,
                  "kafka_results offset=%s/%s commit failed: replayed on restart (harmless)",
                  message.partition(), message.offset())


def _default_factory(conf: dict):
    from confluent_kafka import Consumer   # python mode never loads librdkafka
    return Consumer(conf)


class ResultConsumer:
    """delivery-results.v1, one record at a time: the offset is committed only after
    the record was applied, and a failed one is read again."""

    def __init__(self, bot, *, bootstrap: str, group: str = CONSUMER_GROUP, factory=None,
                 topic: str = TOPIC_RESULTS, repo=None):
        self.bootstrap = bootstrap
        self.heartbeat: float | None = None
        self.lag: int | None = None
        self._bot, self._group, self._topic, self._repo = bot, group, topic, repo
        self._factory = factory or _default_factory
        self._thread = None
        self._stop = threading.Event()
        self._lag_due = 0.0

    def start(self) -> None:
        if self.alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="kafka-results", daemon=True)
        self._thread.start()

    def signal_stop(self) -> None:
        """Ask the thread to end without waiting for it."""
        self._stop.set()

    def stop(self, timeout_s: float = 5.0) -> None:
        self.signal_stop()
        if self._thread is not None:
            self._thread.join(timeout_s)

    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        try:
            consumer = self._factory(self.config())
        except Exception as exc:
            swallowed(log, "ops.kafka_results_start", exc,
                      "kafka_results consumer not started bootstrap=%s", self.bootstrap,
                      level=logging.ERROR)
            return
        try:
            consumer.subscribe([self._topic])
            while not self._stop.is_set():
                self.step(consumer)
        except Exception as exc:
            swallowed(log, "ops.kafka_results_thread", exc, "kafka_results consumer thread died",
                      level=logging.ERROR)
        finally:
            self._close(consumer)

    def _close(self, consumer) -> None:
        try:
            consumer.close()
        except Exception as exc:
            swallowed(log, "ops.kafka_results_close", exc, "kafka_results consumer close failed")

    def config(self) -> dict:
        return {**CONSUMER_CONFIG, "bootstrap.servers": self.bootstrap, "group.id": self._group}

    def step(self, consumer) -> str | None:
        """One poll: apply and commit at most one record, refresh the heartbeat and,
        at most every LAG_EVERY_S, the lag."""
        message = consumer.poll(POLL_S)
        self.heartbeat = time.time()
        outcome = None
        if message is not None and message.error() is not None:
            log.warning("kafka_results consumer error=%s", message.error())
        elif message is not None:
            outcome = self._handle(consumer, message)
        if _monotonic() >= self._lag_due:
            self._lag_due = _monotonic() + LAG_EVERY_S
            self.lag = _lag(consumer)
        return outcome

    def _handle(self, consumer, message) -> str | None:
        result = _decode(message)
        try:
            outcome = "invalid" if result is None else self._apply(result)
        except Exception as exc:
            swallowed(log, "ops.kafka_results_apply", exc,
                      "kafka_results offset=%s/%s not applied: retried", message.partition(),
                      message.offset(), level=logging.ERROR)
            consumer.seek(_partition(message))
            self._stop.wait(RETRY_S)
            self._lag_due = 0.0   # measure now: the lag makes the consumer unhealthy
            return None
        _commit(consumer, message)
        return outcome

    def _apply(self, result) -> str:
        """apply_result on the bot loop, so the after-post hooks run there and are
        done before the commit."""
        repo = self._repo if self._repo is not None else notify_queue_repo()
        future = asyncio.run_coroutine_threadsafe(
            apply_result(self._bot, repo, result, now=datetime.now(timezone.utc)), self._bot.loop)
        try:
            return future.result(timeout=APPLY_TIMEOUT_S)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise


def consumer_health(now: float | None = None) -> ConsumerHealth:
    """Healthy only with a consumer whose heartbeat is fresh and whose lag is 0."""
    consumer = _CONSUMER
    if consumer is None:
        return ConsumerHealth(False, None, None)
    beat, lag = consumer.heartbeat, consumer.lag
    age = None if beat is None else max(0.0, (time.time() if now is None else now) - beat)
    return ConsumerHealth(age is not None and age < HEARTBEAT_MAX_S and lag == 0, age, lag)


def consumer_running() -> bool:
    return _CONSUMER is not None and _CONSUMER.alive()


def ensure_running(bot) -> None:
    """v276 supervisor, called by the delivery tick outside python mode: start the
    consumer, or restart a dead one at most once per RESTART_BACKOFF_S."""
    global _CONSUMER, _LAST_START
    if getattr(bot, "loop", None) is None:
        return
    bootstrap = config.KAFKA_BOOTSTRAP
    if consumer_running() and _CONSUMER.bootstrap == bootstrap:
        return
    now = _monotonic()
    if _LAST_START is not None and now - _LAST_START < RESTART_BACKOFF_S:
        return
    replaced = _CONSUMER is not None
    if replaced:
        _CONSUMER.signal_stop()   # no join here: this runs on the bot loop
    _CONSUMER, _LAST_START = ResultConsumer(bot, bootstrap=bootstrap), now
    _CONSUMER.start()
    if replaced:
        log.warning("kafka_results consumer restarted bootstrap=%s", bootstrap)
    else:
        log.info("kafka_results consumer started bootstrap=%s", bootstrap)


def stop_consumer() -> None:
    global _CONSUMER
    consumer, _CONSUMER = _CONSUMER, None
    if consumer is not None:
        consumer.stop()


atexit.register(stop_consumer)
