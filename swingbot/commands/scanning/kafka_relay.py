"""v276: the relay (spec § Python side): in java mode a claimed row is gated,
signed and published on alerts.v1 instead of posted, then handed off; anything
that stops the publish sends the row direct."""
import logging
from datetime import datetime, timedelta

from swingbot import config
from swingbot.core.db.repositories.notify_queue import DIRECT_ONCE
from swingbot.core.infra.envelope_signing import SIG_HEADER, sign
from swingbot.core.infra.swallowed import swallowed

from . import kafka_client
from . import kafka_envelope as envelope

log = logging.getLogger(__name__)

HANDED_OFF = "handed_off"   # published and acked by the broker: Java owns the post
DEFERRED = "deferred"       # nothing sent; the row is claimed again
DIRECT = "direct"           # the caller posts the row now, with the envelope's nonces
ORDER_DEFER_S = 1.0
PUBLISH_TIMEOUT_S = 2.0
BREAKER = kafka_client.Breaker(open_s=60.0)   # the process's one breaker


async def _prepare(bot, event):
    from .lifecycle_delivery import prepare_event   # call-time: lifecycle_delivery imports us
    return await prepare_event(bot, event)


def _defer(repo, event: dict, clock) -> None:
    if not repo.defer(event["event_id"], event["lease_token"], now=clock(),
                      delay_s=ORDER_DEFER_S):
        log.warning("kafka_relay event=%s cause=stale_defer", event["event_id"])


def _waited_out(event: dict, now) -> bool:
    """The row has been due so long that order no longer outranks posting it."""
    waited = now - datetime.fromisoformat(event["queued_at"])
    return waited >= timedelta(seconds=config.ALERT_HELD_MAX_S)


def _order_gate(repo, event: dict, clock, start) -> str | None:
    """DEFERRED while an earlier row of the plan is undelivered, but never without
    bound: DIRECT once the row waited ALERT_HELD_MAX_S. None = nothing ahead."""
    if not repo.earlier_undelivered(event):
        return None
    if _waited_out(event, start):
        log.warning("kafka_relay event=%s cause=order_wait_expired: posting direct",
                    event["event_id"])
        return DIRECT
    _defer(repo, event, clock)
    return DEFERRED


def _store_recovered_marks(repo, event: dict, prepared, now) -> bool:
    """A recovered row's marks (`alert_delivery._prepare_recovered`) exist only in
    `prepared.event`. Store them before the publish, so the result consumer, which
    rebuilds the posts from the stored row, sees the phase that was published.
    False when the lease is lost: another claim owns the row, publish nothing."""
    stored = event.get("payload") or {}
    marks = {key: value for key, value in (prepared.event.get("payload") or {}).items()
             if key not in stored or stored[key] != value}
    if not marks:
        return True
    if not repo.mark_owned(event["event_id"], event["lease_token"], marks, now=now):
        log.warning("kafka_relay event=%s cause=stale_marks", event["event_id"])
        return False
    event["payload"] = {**stored, **marks}
    return True


def _mark_direct_once(repo, event: dict) -> None:
    event["payload"] = {**(event.get("payload") or {}), DIRECT_ONCE: True}
    try:
        repo.mark_payload(event["event_id"], {DIRECT_ONCE: True})
    except Exception as exc:
        swallowed(log, "ops.kafka_relay_direct_mark", exc,
                  "kafka_relay event=%s cause=direct_mark_failed", event["event_id"])


def _record_hand_off(repo, event: dict, handed_off_at, deadline) -> None:
    """The envelope is on the topic, so a lost write is logged, never raised: the
    row is claimed again after its lease and re-posted with the same nonces. A
    raising write marks the row `direct_once` (the mark leaves the lease alone),
    so that claim posts it directly instead of publishing it twice."""
    try:
        committed = repo.hand_off(event["event_id"], event["lease_token"], now=handed_off_at,
                                  deadline=deadline, held_max_s=config.ALERT_HELD_MAX_S)
    except Exception as exc:
        swallowed(log, "ops.kafka_relay_hand_off", exc,
                  "kafka_relay event=%s cause=hand_off_storage_failed: %s",
                  event["event_id"], exc, level=logging.ERROR)
        _mark_direct_once(repo, event)
        return
    if not committed:
        log.error("kafka_relay event=%s cause=stale_handoff: published, the row may be "
                  "re-posted with the same nonces", event["event_id"])


def _signed_envelope(repo, event: dict, prepared, handed_off_at, deadline):
    """(key, wire bytes, headers), or None for a row that cannot be put on the wire.
    Retrying the build would fail the same way, so the row is marked for a direct
    post; the breaker stays closed (the broker is not at fault)."""
    try:
        doc = envelope.build_envelope(event, prepared.phase, prepared.posts,
                                      lease_token=event["lease_token"], deadline=deadline,
                                      handed_off_at=handed_off_at)
        value = envelope.encode(doc)
        headers = {SIG_HEADER: sign(value, config.ALERT_SIGNING_SECRET)}
        return envelope.record_key(doc), value, headers
    except Exception as exc:
        swallowed(log, "ops.kafka_relay_envelope", exc,
                  "kafka_relay event=%s cause=envelope_failed: %s", event["event_id"], exc,
                  level=logging.ERROR)
        _mark_direct_once(repo, event)
        return None


async def _publish(repo, event: dict, prepared, clock, start, publisher, breaker) -> str:
    event_id = event["event_id"]
    handed_off_at = clock()   # after the prepare: a slow chart load costs Java no time
    deadline = handed_off_at + timedelta(seconds=config.ALERT_HANDOFF_DEADLINE_S)
    built = _signed_envelope(repo, event, prepared, handed_off_at, deadline)
    if built is None:
        return DIRECT
    key, value, headers = built
    if envelope.is_oversize(value):
        log.warning("kafka_relay oversize event=%s bytes=%d", event_id, len(value))
        return DIRECT
    if not _store_recovered_marks(repo, event, prepared, handed_off_at):
        return DEFERRED
    try:
        await publisher.publish(envelope.TOPIC_ALERTS, key, value, headers,
                                timeout_s=PUBLISH_TIMEOUT_S)
    except kafka_client.PublishError as exc:
        breaker.trip()
        log.warning("kafka_relay publish_failed event=%s cause=%s", event_id, exc)
        _mark_direct_once(repo, event)
        return DIRECT
    _record_hand_off(repo, event, handed_off_at, deadline)
    log.info("kafka_relay handed_off event=%s relay_ms=%d", event_id,
             int((handed_off_at - start).total_seconds() * 1000))
    return HANDED_OFF


async def relay_one(bot, repo, event: dict, clock, *, publisher=None, breaker=None) -> str:
    """One claimed row: HANDED_OFF, DEFERRED, DIRECT, or what `prepare_event`
    returned instead of posts. The ordering gate comes first even for a row that
    will go direct, so a cancel never overtakes its plan's alert in Java's hands.
    Raises what the gates and the pre-publish storage raise."""
    breaker = BREAKER if breaker is None else breaker
    start = clock()
    ordered = _order_gate(repo, event, clock, start)
    if ordered is not None:
        return ordered
    if breaker.is_open() or (event.get("payload") or {}).get(DIRECT_ONCE) is True:
        return DIRECT
    prepared = await _prepare(bot, event)
    if isinstance(prepared, str):
        return prepared
    return await _publish(repo, event, prepared, clock, start,
                          publisher or kafka_client.publisher(), breaker)
