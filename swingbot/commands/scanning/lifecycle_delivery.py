"""One-at-a-time delivery of durable lifecycle notifications.

The same queue also carries `alert` rows (the v263 alert outbox), sent by
`alert_delivery.send_alert_event`.

v276: prepare_event builds any claimed row's posts without sending them (the
Kafka relay publishes them; the result consumer rebuilds them with gates=False).
"""
import asyncio
import logging
import math
from datetime import datetime, timezone
from uuid import uuid4

import discord

from swingbot import config
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.scanning.lifecycle_notifications import (
    BlockedDelivery, prepare_lifecycle_notification, send_lifecycle_notification,
)

from .alert_delivery import REHOLD, REHOLD_UPDATES, prepare_alert_event, send_alert_event
from .prepared_posts import Prepared

log = logging.getLogger(__name__)
_DELAYS = (5, 15, 60, 300, 900)
# v263: the alert outbox; every other kind is a lifecycle notification.
_SENDERS = {"alert": send_alert_event}
#: An `alert` row's last attempt (5+15+60+300+900 s of backoff, about 21 min,
#: or six 900 s waits when blocked); it is then acknowledged as ABANDONED.
ALERT_MAX_ATTEMPTS = 6
ABANDONED = "abandoned"


async def prepare_event(bot, event: dict, *, gates: bool = True) -> "Prepared | str":
    """v276: a claimed row's posts, not sent. An `alert` row runs its gates (a
    str is the sentinel the python path would have returned); a lifecycle
    notice has none, so `gates` does not change it."""
    if event.get("kind") == "alert":
        return await prepare_alert_event(bot, event, gates=gates)
    post = await prepare_lifecycle_notification(bot, event)
    return Prepared(event=event, phase="single", posts=[post])


def _failure(error):
    if isinstance(error, BlockedDelivery):
        return error.code, True
    if isinstance(error, TimeoutError):
        return "send_timeout", False
    if isinstance(error, OSError):
        return "network_error", False
    if isinstance(error, discord.HTTPException):
        return "discord_http_error", False
    return "send_failed", False


def _delay(event, error, blocked):
    attempt = max(1, int(event.get("attempt_count", 1)))
    base = 900 if blocked else _DELAYS[min(attempt - 1, len(_DELAYS) - 1)]
    hint = getattr(error, "retry_after", None)
    if isinstance(hint, bool) or not isinstance(hint, (int, float)):
        return base
    return max(base, hint) if math.isfinite(hint) else base


def _publish_cutoff():
    """v276: while plan events publish, a delivered row at or after the cutoff is
    kept until its event is out; None prunes by today's rule."""
    if getattr(config, "PLAN_EVENTS_PUBLISH", "off") != "on":
        return None
    return config.plan_events_since()


def _prune(repo, clock):
    try:
        repo.prune_delivered(now=clock(), publish_since=_publish_cutoff())
    except Exception as exc:
        swallowed(log, "ops.lifecycle_prune", exc, "lifecycle delivery cause=prune_storage_failed",
                  level=logging.ERROR)


def _claim(repo, owner, clock):
    try:
        return repo.claim_one(owner, now=clock())
    except Exception as exc:
        swallowed(log, "ops.lifecycle_claim", exc, "lifecycle delivery cause=claim_storage_failed",
                  level=logging.ERROR)
        return None


def _acknowledge(repo, event, message_id, clock):
    try:
        committed = repo.acknowledge(event["event_id"], event["lease_token"],
                                     message_id, now=clock())
    except Exception as exc:
        swallowed(log, "ops.lifecycle_ack", exc,
                  "lifecycle delivery event=%s cause=ack_storage_failed", event["event_id"],
                  level=logging.ERROR)
        return None
    if not committed:
        log.warning("lifecycle delivery event=%s cause=stale_ack", event["event_id"])
        return None
    return "acknowledged"


def _reschedule(repo, event, error, clock):
    code, blocked = _failure(error)
    try:
        committed = repo.reschedule(event["event_id"], event["lease_token"], now=clock(),
                                    delay_s=_delay(event, error, blocked),
                                    error_code=code, blocked=blocked)
    except Exception as exc:
        swallowed(log, "ops.lifecycle_retry", exc,
                  "lifecycle delivery event=%s cause=retry_storage_failed", event["event_id"],
                  level=logging.ERROR)
        return None
    if not committed:
        log.warning("lifecycle delivery event=%s cause=stale_retry", event["event_id"])
        return None
    return "blocked" if blocked else "retried"


def _out_of_attempts(event) -> bool:
    """v263: an `alert` row is a trade alert, stale once it has failed this
    often; a lifecycle notice keeps retrying."""
    return (event.get("kind") == "alert"
            and int(event.get("attempt_count", 1)) >= ALERT_MAX_ATTEMPTS)


def _abandon(repo, event, error, clock):
    log.error("lifecycle delivery event=%s kind=alert abandoned after %d attempts cause=%s",
              event["event_id"], int(event.get("attempt_count", 1)), _failure(error)[0])
    return _acknowledge(repo, event, ABANDONED, clock)


def _rehold(repo, event, clock):
    """v273: the simple phase posted and the row waits for its full part
    (ALERT_FULL_HOLD_S). Not delivered, so not acknowledged; not a failed
    attempt, so `rehold` gives the claim's attempt back. The marks the sender
    left (`REHOLD_UPDATES`) are written under the same owned-row lock."""
    try:
        committed = repo.rehold(event["event_id"], event["lease_token"], now=clock(),
                                hold_s=config.ALERT_FULL_HOLD_S,
                                updates=event.get(REHOLD_UPDATES))
    except Exception as exc:
        swallowed(log, "ops.lifecycle_rehold", exc,
                  "lifecycle delivery event=%s cause=rehold_storage_failed", event["event_id"],
                  level=logging.ERROR)
        return None
    if not committed:
        # The lease ran out under the simple post: the next claim finds the
        # cooldown row the simple phase wrote without its marks, and
        # `_recover_simple` re-holds the row or posts its full alert.
        log.error("lifecycle delivery event=%s cause=stale_rehold: the simple alert posted "
                  "but the row was not re-held; the next claim recovers it", event["event_id"])
        return None
    return "reheld"


async def _deliver_one(bot, repo, event, clock):
    try:
        send = _SENDERS.get(event.get("kind"), send_lifecycle_notification)
        message_id = await asyncio.wait_for(send(bot, event), timeout=30)
    except asyncio.CancelledError:
        raise
    except Exception as error:
        swallowed(log, "ops.lifecycle_send", error, "lifecycle delivery event=%s send failed",
                  event["event_id"])
        if _out_of_attempts(event):
            return _abandon(repo, event, error, clock)
        return _reschedule(repo, event, error, clock)
    if message_id == REHOLD:
        return _rehold(repo, event, clock)
    return _acknowledge(repo, event, message_id, clock)


async def deliver_lifecycle_tick(bot, *, repo=None, now=None) -> dict[str, int]:
    queue = notify_queue_repo() if repo is None else repo
    clock = now if now is not None else lambda: datetime.now(timezone.utc)
    owner = str(uuid4())
    counts = dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0)
    _prune(queue, clock)
    try:
        for _ in range(20):
            event = _claim(queue, owner, clock)
            if event is None:
                break
            counts["attempted"] += 1
            outcome = await _deliver_one(bot, queue, event, clock)
            if outcome is not None:
                counts[outcome] += 1
    finally:
        log.info("lifecycle delivery attempted=%d acknowledged=%d retried=%d blocked=%d "
                 "reheld=%d", counts["attempted"], counts["acknowledged"], counts["retried"],
                 counts["blocked"], counts["reheld"])
    return counts
