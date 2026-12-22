"""v276: publishes one plan-event.v1 fact per notify_queue row queued at or after
PLAN_EVENTS_SINCE (spec § Domain events). Its own loop, never a step of the
delivery tick; any failure backs it off BACKOFF_S. At least once: publish, then
mark; consumers dedupe on the event_id header."""
import asyncio
import logging
import time
from datetime import datetime, timezone

import jsonschema
from discord.ext import tasks

from swingbot import config
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra import plan_events
from swingbot.core.infra.swallowed import swallowed

from . import kafka_client, kafka_envelope, loop_guard

log = logging.getLogger(__name__)

BACKOFF_S = 60
BATCH = 50
PUBLISH_TIMEOUT_S = 2.0

_RESUME_AT = 0.0   # time.monotonic() instant before which a tick does nothing


def _load_plan(plan_id: str):
    from . import alert_delivery
    return alert_delivery._load_plan(plan_id)


def _cutoff() -> datetime | None:
    """PLAN_EVENTS_SINCE when publishing is on, else None."""
    if config.PLAN_EVENTS_PUBLISH != "on":
        return None
    return config.plan_events_since()


def _backing_off() -> bool:
    return time.monotonic() < _RESUME_AT


def _back_off() -> None:
    global _RESUME_AT
    _RESUME_AT = time.monotonic() + BACKOFF_S


def _row_key(row: dict) -> str:
    return str((row.get("payload") or {}).get("plan_id") or row["kind"])


def _record_key(doc: dict) -> str:
    return doc["plan_id"] or doc["data"]["status_kind"]


async def _event_for(row: dict) -> dict | None:
    plan = None
    if row["kind"] == "alert":
        plan = await asyncio.to_thread(_load_plan, row["payload"]["plan_id"])
    return plan_events.to_plan_event(row, plan)


async def _publish_row(row: dict, repo, publisher, now: datetime) -> bool:
    """Publish then mark. A row that can never become a fact is marked, not published."""
    event_id = row["event_id"]
    try:
        doc = await _event_for(row)
    except (ValueError, jsonschema.ValidationError) as exc:
        log.warning("plan_event skipped event=%s reason=%s", event_id, exc)
        await asyncio.to_thread(repo.mark_event_published, event_id, now=now)
        return False
    await publisher.publish(kafka_envelope.TOPIC_PLAN_EVENTS, _record_key(doc),
                            kafka_envelope.encode(doc), {"event_id": event_id},
                            timeout_s=PUBLISH_TIMEOUT_S)
    await asyncio.to_thread(repo.mark_event_published, event_id, now=now)
    return True


async def publish_tick(*, repo=None, publisher=None, now=None) -> int:
    """One pass over the unpublished rows; the number published."""
    since = _cutoff()
    if since is None or _backing_off():
        return 0
    repo = repo or notify_queue_repo()
    publisher = publisher or kafka_client.publisher()
    now = now or datetime.now(timezone.utc)
    rows = await asyncio.to_thread(repo.unpublished, since=since, limit=BATCH)
    published, waiting = 0, set()
    for row in rows:
        key = _row_key(row)
        if key in waiting or not plan_events.is_complete(row):
            waiting.add(key)
            continue
        published += await _publish_row(row, repo, publisher, now)
    return published


@tasks.loop(seconds=5)
async def publish_loop():
    """Never raises: a failure backs the publisher off BACKOFF_S."""
    try:
        await publish_tick()
    except Exception as exc:
        swallowed(log, "ops.plan_event_publish", exc,
                  "plan-event publisher failed; backing off %d s", BACKOFF_S)
        _back_off()


loop_guard.restart_on_error(publish_loop, "plan_event_publish")
