"""Durable manual lifecycle events with fenced, expiring delivery claims."""
from __future__ import annotations
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import logging
import re
from uuid import uuid4
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from swingbot.core.db.codec import normalise
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import validate_event, validate_payload

log = logging.getLogger(__name__)

DESTINATION_ERRORS = frozenset(("destination_unresolved", "channel_unavailable", "permission_denied"))

#: v276 hand-off to the Java dispatcher (payload keys unless noted).
HANDOFF_GRACE_S = 15                       # Java's 10 s Discord read timeout, plus margin
HANDED_OFF_AT = "handed_off_at"            # last hand-off; kept: "this row was ever handed off"
HANDOFF_DEADLINE = "handoff_deadline"      # Java starts no post after this
HELD_UNTIL = "held_until"                  # claim waits for the result consumer until then
DIRECT_ONCE = "direct_once"                # the next claim posts directly in Python
MIRROR_MESSAGE_ID = "mirror_message_id"    # the simple-channel mirror's Discord id
MIRROR_POSTED_KEY = "mirror_posted"        # = alert_delivery.MIRROR_POSTED
SIMPLE_DONE_AT_KEY = "simple_done_at"      # = alert_delivery.SIMPLE_DONE_AT (v273)
DELIVERED_MESSAGE_IDS = "delivered_message_ids"   # doc key: every landed post, in order
EVENT_PUBLISHED_AT = "event_published_at"          # doc key (v276 plan-events publisher)


def _instant(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _check_now(now):
    if now.tzinfo is None:
        raise ValueError("timezone_required")


def _age(event, now):
    return max(0.0, (now - _instant(event["queued_at"])).total_seconds())


def _clear_lease(event):
    event.update(lease_token=None, lease_owner=None, lease_until=None)


_TS = sa.TIMESTAMP(timezone=True)


def _payload_text(key):
    return queue.c.doc[("payload", key)].astext


def _payload_time(key):
    return sa.cast(_payload_text(key), _TS)


def _not_held(now):
    """v276 fencing rule 4/5: a handed-off row waits for the result consumer
    until its `held_until`; a row without the key (JSON null) is not held."""
    held = _payload_time(HELD_UNTIL)
    return sa.or_(held.is_(None), held <= now)


def _without(payload: dict, *keys) -> dict:
    return {key: value for key, value in payload.items() if key not in keys}


def _message_ids(message_ids) -> list[str]:
    ids = [str(value).strip() for value in (message_ids or ())]
    if not ids or not all(ids):
        raise ValueError("ack_identity_required")
    return ids


class NotifyQueueRepository(Repository):
    def __init__(self):
        super().__init__(queue, key="id")

    def _record(self, row):
        return normalise(super()._record(row))

    def _values(self, record):
        values = super()._values(record)
        values["doc"].update({key: normalise(record[key]) for key in self.promoted if key in record})
        for key in ("queued_at", "next_attempt_at", "lease_until", "delivered_at"):
            if values.get(key) is not None:
                values[key] = _instant(values[key])
        return values

    def _write(self, connection, record):
        values = self._values(record)
        values["updated_at"] = sa.func.clock_timestamp()
        connection.execute(queue.update().where(queue.c.event_id == record["event_id"]).values(**values))

    def enqueue(self, event: dict, *, conn=None) -> None:
        validate_event(event)
        values = self._values(event)
        statement = pg_insert(queue).values(**values).on_conflict_do_nothing(
            index_elements=[queue.c.event_id])
        with self._tx(conn) as connection:
            inserted = connection.execute(statement.returning(queue.c.event_id)).scalar_one_or_none()
            row = connection.execute(sa.select(queue).where(
                queue.c.event_id == event["event_id"])).one()
            saved = self._record(row)
            keys = ("transition_id", "kind", "target_channel_id", "payload")
            if any(saved.get(key) != event.get(key) for key in keys):
                raise ValueError("conflicting_event")
        if inserted is not None and event.get("blocked"):
            log.error("lifecycle blocked event=%s kind=%s age_s=%.0f cause=%s",
                      event["event_id"], event["kind"], _age(event, datetime.now(timezone.utc)),
                      event.get("last_error") or "destination_unresolved")

    def pending(self, *, conn=None) -> int:
        return self.count(conn=conn, where=queue.c.delivered_at.is_(None))

    def claim_one(self, owner: str, *, now, results_healthy: bool = True,
                  conn=None) -> dict | None:
        """Lease the next due row. While the result consumer is unhealthy (v276),
        a handed-off row is skipped until its `held_until`."""
        _check_now(now)
        if not owner:
            raise ValueError("owner_required")
        available = sa.and_(queue.c.delivered_at.is_(None), queue.c.next_attempt_at <= now,
            sa.or_(queue.c.lease_until.is_(None), queue.c.lease_until <= now))
        if not results_healthy:
            available = sa.and_(available, _not_held(now))
        statement = sa.select(queue).where(available).order_by(
            queue.c.next_attempt_at, queue.c.queued_at, queue.c.event_id
        ).limit(1).with_for_update(skip_locked=True)
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
            if row is None:
                return None
            event = self._record(row)
            event.update(lease_token=str(uuid4()), lease_owner=owner,
                         lease_until=(now + timedelta(seconds=120)).isoformat(),
                         attempt_count=int(event.get("attempt_count", 0)) + 1)
            self._write(connection, event)
        return event

    def _owned(self, connection, event_id, token, now):
        statement = sa.select(queue).where(
            queue.c.event_id == event_id, queue.c.lease_token == token,
            queue.c.lease_until > now, queue.c.delivered_at.is_(None)
        ).with_for_update()
        row = connection.execute(statement).one_or_none()
        return None if row is None else self._record(row)

    def acknowledge(self, event_id, token, message_id, *, now, conn=None) -> bool:
        _check_now(now)
        if not token or not message_id:
            raise ValueError("ack_identity_required")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            event.update(delivered_message_id=str(message_id), delivered_at=now.isoformat(),
                         blocked=False, last_error=None)
            event["payload"] = _without(event["payload"], DIRECT_ONCE)
            _clear_lease(event)
            self._write(connection, event)
        return True

    def _undelivered(self, connection, event_id):
        statement = sa.select(queue).where(queue.c.event_id == event_id,
                                           queue.c.delivered_at.is_(None)).with_for_update()
        row = connection.execute(statement).one_or_none()
        return None if row is None else self._record(row)

    def hand_off(self, event_id: str, token: str, *, now: datetime, deadline: datetime,
                 held_max_s: float, conn=None) -> bool:
        """v276: the relay published the row and the broker acked it. The claim's
        120 s lease is replaced by `deadline + HANDOFF_GRACE_S` (fencing rule 2);
        the claim's attempt is given back (a hand-off is not a failed attempt).
        False when the row is not owned (stale token, lease lost, delivered)."""
        _check_now(now)
        _check_now(deadline)
        if not token or deadline <= now or held_max_s < 0:
            raise ValueError("invalid_handoff")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            payload = {**event["payload"], HANDED_OFF_AT: now.isoformat(),
                       HANDOFF_DEADLINE: deadline.isoformat(),
                       HELD_UNTIL: (now + timedelta(seconds=held_max_s)).isoformat()}
            validate_payload(event["kind"], payload)
            event.update(payload=payload,
                         lease_until=(deadline + timedelta(seconds=HANDOFF_GRACE_S)).isoformat(),
                         attempt_count=max(0, int(event.get("attempt_count", 0)) - 1))
            self._write(connection, event)
        return True

    def record_delivered(self, event_id: str, message_ids: Sequence[str], *, now: datetime,
                         conn=None) -> bool:
        """v276: a delivered result beats an expired or re-claimed lease (fencing
        rule 4). False when the row is unknown or already delivered."""
        _check_now(now)
        ids = _message_ids(message_ids)
        with self._tx(conn) as connection:
            event = self._undelivered(connection, event_id)
            if event is None:
                return False
            event.update(delivered_message_id=ids[-1], delivered_at=now.isoformat(),
                         blocked=False, last_error=None)
            event[DELIVERED_MESSAGE_IDS] = ids
            _clear_lease(event)
            self._write(connection, event)
        return True

    def record_phase_delivered(self, event_id: str, message_ids: Sequence[str], *,
                               now: datetime, hold_s: float, conn=None) -> bool:
        """v276: apply v273's simple phase from a Java result, leased or not.

        Like `rehold`, but `hand_off` already gave the attempt back, so
        `attempt_count` stays. False when the row is unknown, delivered or the
        simple phase is already recorded (a replayed result)."""
        _check_now(now)
        ids = _message_ids(message_ids)
        if hold_s < 0:
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._undelivered(connection, event_id)
            if event is None or SIMPLE_DONE_AT_KEY in event["payload"]:
                return False
            payload = {key: value for key, value in event["payload"].items() if key != HELD_UNTIL}
            payload.update({MIRROR_POSTED_KEY: True, MIRROR_MESSAGE_ID: ids[0],
                            SIMPLE_DONE_AT_KEY: now.timestamp()})
            validate_payload(event["kind"], payload)
            pending = payload.get("full_pending") is True
            due = now + timedelta(seconds=hold_s) if pending else now
            event.update(payload=payload, next_attempt_at=due.isoformat())
            _clear_lease(event)
            self._write(connection, event)
        return True

    def get(self, event_id: str, *, conn=None) -> dict | None:
        """Any row, delivered or not; no lock."""
        rows = self.list_all(conn=conn, where=queue.c.event_id == event_id)
        return rows[0] if rows else None

    def defer(self, event_id: str, token: str, *, now: datetime, delay_s: float,
              conn=None) -> bool:
        """v276: put an owned row back without spending the claim's attempt
        (floor 0). `last_error`, `blocked` and the payload stay."""
        _check_now(now)
        if not token or delay_s < 0:
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            event.update(next_attempt_at=(now + timedelta(seconds=delay_s)).isoformat(),
                         attempt_count=max(0, int(event.get("attempt_count", 0)) - 1))
            _clear_lease(event)
            self._write(connection, event)
        return True

    def reschedule_handoff(self, event_id: str, token: str, *, now: datetime, delay_s: float,
                           error_code: str, direct_once: bool = False,
                           updates: dict | None = None, conn=None) -> bool:
        """v276: apply a failed hand-off result. Counts the attempt, drops
        `held_until` (an applied result is never held) and never blocks."""
        _check_now(now)
        if not token or delay_s < 0 or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", error_code):
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            payload = _without({**event["payload"], **(updates or {})}, HELD_UNTIL)
            if direct_once:
                payload[DIRECT_ONCE] = True
            validate_payload(event["kind"], payload)
            event.update(payload=payload,
                         next_attempt_at=(now + timedelta(seconds=delay_s)).isoformat(),
                         last_error=error_code, blocked=False,
                         attempt_count=int(event.get("attempt_count", 0)) + 1)
            _clear_lease(event)
            self._write(connection, event)
        return True

    def handoff_status(self, *, now: datetime, conn=None) -> dict:
        """v276, undelivered rows only: ever handed off, still owned by Java,
        held for the result consumer, and the oldest due row's wait."""
        _check_now(now)
        handed = _payload_text(HANDED_OFF_AT).is_not(None)
        held_until = _payload_time(HELD_UNTIL)
        grace = _payload_time(HANDOFF_DEADLINE) + timedelta(seconds=HANDOFF_GRACE_S)
        live = queue.c.lease_until > now
        statement = sa.select(
            sa.func.count().filter(handed),
            sa.func.count().filter(sa.and_(held_until.is_not(None), live,
                                           queue.c.lease_until <= grace)),
            sa.func.count().filter(sa.and_(held_until > now,
                                           sa.not_(live) | queue.c.lease_until.is_(None))),
            sa.func.min(queue.c.next_attempt_at).filter(queue.c.next_attempt_at <= now),
        ).select_from(queue).where(queue.c.delivered_at.is_(None))
        with self._tx(conn) as connection:
            handed_off, in_flight, held, oldest = connection.execute(statement).one()
        due = None if oldest is None else max(0.0, (now - oldest).total_seconds())
        return dict(handed_off=int(handed_off), in_flight=int(in_flight), held=int(held),
                    oldest_due_s=due)

    def mark_event_published(self, event_id: str, *, now, conn=None) -> bool:
        """v276: mark any row, delivered or not; the first mark stands."""
        _check_now(now)
        statement = sa.select(queue).where(queue.c.event_id == event_id).with_for_update()
        with self._tx(conn) as connection:
            row = connection.execute(statement).first()
            if row is None:
                return False
            event = self._record(row)
            if event.get(EVENT_PUBLISHED_AT):
                return False
            event[EVENT_PUBLISHED_AT] = now.isoformat()
            self._write(connection, event)
            return True

    def unpublished(self, *, since: datetime, limit: int = 50, conn=None) -> list[dict]:
        """v276: rows the plan-event publisher has not marked, oldest first, from
        `PLAN_EVENTS_SINCE` on -- delivered or not (older rows are never published)."""
        _check_now(since)
        if limit <= 0:
            raise ValueError("invalid_limit")
        statement = sa.select(queue).where(
            queue.c.queued_at >= since, queue.c.doc[EVENT_PUBLISHED_AT].astext.is_(None)
        ).order_by(queue.c.queued_at, queue.c.event_id).limit(limit)
        with self._tx(conn) as connection:
            return [self._record(row) for row in connection.execute(statement)]

    def earlier_undelivered(self, event: dict, *, conn=None) -> bool:
        """v276 ordering gate: is an earlier row of the same plan still undelivered?"""
        plan_id = (event.get("payload") or {}).get("plan_id")
        if not plan_id:
            return False
        queued = _instant(event["queued_at"])
        earlier = sa.or_(queue.c.queued_at < queued,
                         sa.and_(queue.c.queued_at == queued,
                                 queue.c.event_id < event["event_id"]))
        statement = sa.select(sa.literal(True)).select_from(queue).where(
            queue.c.delivered_at.is_(None), _payload_text("plan_id") == str(plan_id),
            queue.c.event_id != event["event_id"], earlier).limit(1)
        with self._tx(conn) as connection:
            return connection.execute(statement).scalar_one_or_none() is not None

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked, conn=None) -> bool:
        _check_now(now)
        if not token or delay_s < 0 or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", error_code):
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            changed = blocked and (not event.get("blocked") or event.get("last_error") != error_code)
            event.update(next_attempt_at=(now + timedelta(seconds=delay_s)).isoformat(),
                         last_error=error_code, blocked=bool(blocked))
            event["payload"] = _without(event["payload"], DIRECT_ONCE)
            _clear_lease(event)
            self._write(connection, event)
        if changed:
            log.error("lifecycle blocked event=%s kind=%s age_s=%.0f cause=%s",
                      event_id, event["kind"], _age(event, now), error_code)
        return True

    def fill_payload(self, event_id: str, updates: dict, *, now: datetime, conn=None) -> bool:
        """Merge ``updates`` into an undelivered, unleased row's payload and make it due."""
        _check_now(now)
        statement = sa.select(queue).where(queue.c.event_id == event_id,
            queue.c.delivered_at.is_(None),
            sa.or_(queue.c.lease_until.is_(None), queue.c.lease_until <= now)
        ).with_for_update()
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
            if row is None:
                return False
            event = self._record(row)
            merged = {**event["payload"], **updates}
            validate_payload(event["kind"], merged)
            event.update(payload=merged, next_attempt_at=now.isoformat())
            self._write(connection, event)
        return True

    def mark_payload(self, event_id: str, updates: dict, *, conn=None) -> bool:
        """Merge ``updates`` into an undelivered row's payload, leased or not,
        leaving its schedule and lease alone (v263: the alert's mirror landed).
        A later reschedule or acknowledge re-reads the row, so the mark stays."""
        with self._tx(conn) as connection:
            event = self._undelivered(connection, event_id)
            if event is None:
                return False
            merged = {**event["payload"], **updates}
            validate_payload(event["kind"], merged)
            event["payload"] = merged
            self._write(connection, event)
        return True

    def mark_owned(self, event_id: str, token: str, updates: dict, *, now: datetime,
                   conn=None) -> bool:
        """v276: `mark_payload` fenced by the claim's lease. False when the row
        is not owned (stale token, lease lost, delivered): nothing is written."""
        _check_now(now)
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            merged = {**event["payload"], **updates}
            validate_payload(event["kind"], merged)
            event["payload"] = merged
            self._write(connection, event)
        return True

    def fill_full_payload(self, event_id: str, updates: dict, *, now: datetime, conn=None) -> bool:
        """v273: merge the full part into a row still waiting for it (payload
        ``full_pending`` True), whatever its lease, and make the row due.

        Clears ``full_pending``, stamps ``full_ready_at``; never touches the lease
        or ``attempt_count``, so a render that finishes while the simple post holds
        the lease still lands (the holder's ``rehold`` then makes the row due).
        False for a delivered or unknown row, or one not waiting for a full part."""
        _check_now(now)
        statement = sa.select(queue).where(queue.c.event_id == event_id,
                                           queue.c.delivered_at.is_(None)).with_for_update()
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
            if row is None:
                return False
            event = self._record(row)
            if event["payload"].get("full_pending") is not True:
                return False
            merged = {**event["payload"], **updates, "full_pending": False,
                      "full_ready_at": now.isoformat()}
            validate_payload(event["kind"], merged)
            event.update(payload=merged, next_attempt_at=now.isoformat())
            self._write(connection, event)
        return True

    def rehold(self, event_id: str, token: str, *, now: datetime, hold_s: float,
               updates: dict | None = None, conn=None) -> bool:
        """v273: release an owned row after its simple post without spending an attempt.

        Merges ``updates`` (the simple phase's marks), clears the lease, gives the
        claim's attempt back (floor 0: ALERT_MAX_ATTEMPTS keeps counting failures
        only) and holds the row ``hold_s`` while its full part is pending, else
        makes it due now. False when the row is not owned (lease lost or delivered)."""
        _check_now(now)
        if not token or hold_s < 0:
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            payload = {**event["payload"], **(updates or {})}
            validate_payload(event["kind"], payload)
            pending = payload.get("full_pending") is True
            due = now + timedelta(seconds=hold_s) if pending else now
            event.update(payload=payload, next_attempt_at=due.isoformat(),
                         attempt_count=max(0, int(event.get("attempt_count", 0)) - 1))
            _clear_lease(event)
            self._write(connection, event)
        return True

    def health(self, *, now, conn=None) -> dict:
        _check_now(now)
        statement = sa.select(sa.func.count(), sa.func.min(queue.c.queued_at),
            sa.func.count().filter(queue.c.doc["blocked"].as_boolean().is_(True))
        ).select_from(queue).where(queue.c.delivered_at.is_(None))
        with self._tx(conn) as connection:
            pending, oldest, blocked = connection.execute(statement).one()
        age = None if oldest is None else max(0.0, (now - oldest).total_seconds())
        return dict(pending_count=int(pending), oldest_pending_age_seconds=age, blocked_count=int(blocked))

    def prune_delivered(self, *, now, publish_since: datetime | None = None, conn=None) -> int:
        """Drop week-old delivered rows; with `publish_since`, a row at or after it
        stays until its plan event is published (v276)."""
        _check_now(now)
        statement = queue.delete().where(
            queue.c.delivered_at < now - timedelta(days=7),
            queue.c.doc["delivered_message_id"].astext.is_not(None),
            queue.c.doc["delivered_message_id"].astext != "")
        if publish_since is not None:
            _check_now(publish_since)
            statement = statement.where(sa.or_(
                queue.c.queued_at < publish_since,
                queue.c.doc[EVENT_PUBLISHED_AT].astext.is_not(None)))
        with self._tx(conn) as connection:
            return connection.execute(statement).rowcount

    def retarget(self, event_id, channel_id, *, actor, reason, now, conn=None) -> bool:
        _check_now(now)
        channel = str(channel_id)
        if not actor or not reason or not channel.isdecimal() or int(channel) <= 0:
            raise ValueError("invalid_retarget")
        statement = sa.select(queue).where(queue.c.event_id == event_id,
            queue.c.delivered_at.is_(None),
            sa.or_(queue.c.lease_until.is_(None), queue.c.lease_until <= now)
        ).with_for_update()
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
            if row is None:
                return False
            event = self._record(row)
            event.setdefault("retarget_history", []).append(dict(at=now.isoformat(), actor=actor,
                reason=reason, from_channel_id=event.get("target_channel_id"), to_channel_id=channel))
            event.update(target_channel_id=channel, next_attempt_at=now.isoformat())
            _clear_lease(event)
            if event.get("last_error") in DESTINATION_ERRORS:
                event.update(blocked=False, last_error=None)
            self._write(connection, event)
        log.info("lifecycle retarget event=%s channel=%s audit=retarget_history", event_id, channel)
        return True


_repo: NotifyQueueRepository | None = None


def notify_queue_repo() -> NotifyQueueRepository:
    global _repo
    if _repo is None:
        _repo = NotifyQueueRepository()
    return _repo
