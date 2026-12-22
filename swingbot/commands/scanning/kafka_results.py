"""v276: the bot's side of delivery-results.v1 -- apply_result applies one record
(spec § Python side, result table; § Fencing rule 4); V276-18 adds the consumer
thread and its health.

A row's posts are rebuilt before the write (which may change its phase) and their
after-post hooks run only when the write took effect, so a replayed record runs
none twice.
"""
import asyncio
import functools
import logging
from datetime import datetime
from types import SimpleNamespace

import discord
import jsonschema

from swingbot import config
from swingbot.core.db.repositories.notify_queue import MIRROR_POSTED_KEY
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.scanning.alert_outbox import FULL_PENDING

from .alert_delivery import FULL_MESSAGE_ID, TWO_PHASE_AT
from .kafka_envelope import append_shadow_log
from .prepared_posts import MessageRef, Prepared

log = logging.getLogger(__name__)

RESULT_KINDS = ("delivered", "partial", "retryable", "expired", "rejected")
OUTCOMES = ("delivered", "phase_delivered", "duplicate", "rescheduled", "direct_once",
            "stale_token", "shadow_logged", "invalid")
_DIRECT_NOW = ("expired", "rejected")   # no retry in Java can help: the bot posts it now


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


async def _prepare(bot, event):
    from .lifecycle_delivery import prepare_event   # it imports this module (V276-18)

    return await prepare_event(bot, event, gates=False)


async def _rebuild(bot, row) -> Prepared | None:
    """The row's posts with their hooks, or None: a delivery is recorded even
    when its posts can no longer be rebuilt."""
    try:
        prepared = await _prepare(bot, row)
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


def _acked(post) -> float:
    return datetime.fromisoformat(post["acked_at"]).timestamp()


async def _run_hook(post, landed, event_id) -> None:
    try:
        ref = MessageRef(int(landed["channel_id"]), int(landed["message_id"]))
        await post.after(ref, _acked(landed))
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
    if prepared.phase != result["phase"]:
        log.warning("kafka_results event=%s cause=phase_mismatch rebuilt=%s result=%s",
                    result["event_id"], prepared.phase, result["phase"])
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


def _write_delivered(repo, row, result, now) -> bool:
    """The marks first: if the second write is lost, they still stop a re-post."""
    marks = _full_marks(row, result, now)
    if marks and not repo.mark_payload(row["event_id"], marks):
        return False
    ids = [post["message_id"] for post in result["posts"]]
    return repo.record_delivered(row["event_id"], ids, now=now)


async def _apply_delivered(bot, repo, row, result, now) -> str:
    prepared = await _rebuild(bot, row)
    if result["phase"] == "simple":
        ids = [post["message_id"] for post in result["posts"]]
        write = functools.partial(repo.record_phase_delivered, row["event_id"], ids, now=now,
                                  hold_s=config.ALERT_FULL_HOLD_S)
        outcome = "phase_delivered"
    else:
        write = functools.partial(_write_delivered, repo, row, result, now)
        outcome = "delivered"
    if not await asyncio.to_thread(write):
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
    return repo.reschedule_handoff(
        row["event_id"], result["lease_token"], now=now, delay_s=delay_s,
        error_code=f"dispatcher_{result['kind']}", direct_once=direct)


async def _apply_failed(bot, repo, row, result, now) -> str:
    delay_s, direct = _retry_plan(row, result)
    prepared = await _rebuild(bot, row) if result["posts"] else None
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
    if row is None or row.get("delivered_at"):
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
