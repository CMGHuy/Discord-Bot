"""The Discord side of the durable alert outbox (v263).

The scan's consumer thread writes the rows (spec, "Durable alert outbox"):
a stub first, then the rendered embeds. This module sends them, through the
lifecycle drain (`lifecycle_delivery`, which picks the sender by row kind).

- A row still unfilled once its 120 s hold is over (a crash between the two
  phases) is posted from the stored plan alone.
- A symbol cooldown hold is acknowledged with the message id `HELD` and
  nothing is posted.
- A plan already CANCELLED or CLOSED, or an outlook plan past its one
  session, is acknowledged as `STALE` (logged) and nothing is posted.
- A plan that already has a 'posted' alert_posts row is acknowledged as `HELD`
  too, whatever the cooldown window, so a re-claim after a lost
  acknowledgement does not post twice.
- The send is shielded from the drain's 30 s timeout: a post Discord already
  accepted runs on and records 'posted', and the row's retry backs off while
  it is in flight. Delivery stays at-least-once only across a restart between
  Discord accepting the post and that row being written.
- The simple-channel mirror is posted once per row: once it lands the row is
  marked (`MIRROR_POSTED`) and a retry posts only the full alert, silent.
- A Discord 4xx other than 429 blocks the row (no retry can fix it);
  `lifecycle_delivery` gives an `alert` row up after ALERT_MAX_ATTEMPTS.
- `waker` lets a scan thread ask the event loop to drain now: at most one
  drain runs and at most one more is queued. The 30 s tick stays the retry
  path.
- v273, simple-first rows (`full_pending` in the payload, ALERT_SIMPLE_FIRST):
  the first claim runs the gates above, posts only the simple mirror, records
  cooldown 'posted' and returns `REHOLD`; `lifecycle_delivery` re-holds the
  row with the marks the sender left under `REHOLD_UPDATES`. A row without
  `full_pending` is posted exactly as above. The next claim (simple_done_at set)
  skips the cooldown gates and posts the full alert silent with no second
  mirror; still pending after the hold, the plan's fallback embed.
  A simple-first row whose plan is already posted lost its marks: it is
  recovered (re-held, or its landed full part posted), never HELD.
- A simple-first row's full post writes no cooldown row, so the shielded send
  marks the row itself once Discord accepted it (`FULL_MESSAGE_ID`); a later
  claim of that row acknowledges the stored id and posts nothing. A
  simple-first row taking the two-phase path is marked before its send
  (`TWO_PHASE_AT`): its 'posted' row then means the full alert landed, never
  a lost simple mark. A late alert beats a doubled one.
- v276: the result consumer (`kafka_results`) writes `FULL_MESSAGE_ID` on any
  alert row, then the cooldown's 'posted' row, then records the delivery: a
  restart between any two of them loses neither. A claim that finds the id
  acknowledges it, posted row or not;
  `TWO_PHASE_AT` alone still needs the 'posted' row.
- v276: `prepare_alert_event` runs the same gates and builds the phase's posts
  without sending them (the Kafka relay publishes them; the result consumer
  rebuilds them with gates=False, in the phase its result names, to run their
  after-post hooks; those leave the cooldown to the consumer).
"""
import asyncio
import dataclasses
import functools
import logging
import math
import os
import threading
import time

import discord

from swingbot import config
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra.silent_channel import silence
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.session import market_today
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import PlanStatus
from swingbot.core.scanning.alert_embeds import build_strategy_alert_embed
from swingbot.core.scanning.alert_outbox import FULL_PENDING, STAGES, embed_from_doc
from swingbot.core.scanning.lifecycle_notifications import (
    BlockedDelivery, _blocked_from_discord, _channel_id,
)

from . import alerts, cooldown
from .prepared_posts import Prepared

log = logging.getLogger(__name__)
HELD = "held"
STALE = "stale"   # acknowledged unposted: the plan ended or expired before the send
_ENDED = frozenset((PlanStatus.CANCELLED, PlanStatus.CLOSED))
MIRROR_POSTED = "mirror_posted"   # payload key: this row's simple-channel mirror landed
# v273, simple-first rows (ALERT_SIMPLE_FIRST): the simple phase posted and the row
# waits for its full part. `lifecycle_delivery` maps REHOLD to `repo.rehold`, which
# writes the payload marks the sender left in the event dict under REHOLD_UPDATES.
REHOLD = "rehold"
REHOLD_UPDATES = "rehold_updates"   # event-dict key, not a payload key
SIMPLE_DONE_AT = "simple_done_at"   # payload key: time.time() of the simple phase's ack
# v273: payload keys of a simple-first row's full post (written by `_mark_row`).
FULL_MESSAGE_ID = "full_message_id"   # the landed full alert's Discord message id
TWO_PHASE_AT = "two_phase_at"         # time.time() before a two-phase send of a simple-first row
_IN_FLIGHT: set[str] = set()      # plan ids whose shielded send is still running


def _load_plan(plan_id: str):
    return PlanStore().get(plan_id)


async def _resolve_channel(bot, event: dict):
    channel_id = _channel_id(event)
    try:
        channel = bot.get_channel(channel_id)
        if channel is None:
            channel = await bot.fetch_channel(channel_id)
    except discord.Forbidden as error:
        raise _blocked_from_discord(error, "permission_denied") from None
    except discord.NotFound as error:
        raise _blocked_from_discord(error, "channel_unavailable") from None
    if not callable(getattr(channel, "send", None)):
        raise BlockedDelivery("channel_unavailable")
    # The alerts channel never notifies, whether or not the mirror landed.
    if str(channel_id) == str(config.DISCORD_CHANNEL_TRADES_ID or ""):
        return silence(channel)
    return channel


def _alert_tuple(payload: dict, plan) -> tuple:
    """(embed, chart path, plan, simple embed), as `_deliver_alert` takes it."""
    embed = embed_from_doc(payload.get("embed"))
    if embed is None:
        return build_strategy_alert_embed(plan), None, plan, None
    chart = payload.get("chart_path")
    if chart and not os.path.exists(chart):
        chart = None  # a purged chart posts without its image
    return embed, chart, plan, embed_from_doc(payload.get("simple_embed"))


def _stale_reason(plan) -> str | None:
    """Why a row must not post: its plan ended ("cancelled", "closed") or an
    outlook plan's one session is past ("expired"); None while it is live.
    A row delayed by an outage or backoff never posts a fresh trade alert
    for a plan the partner can no longer act on."""
    status = getattr(plan, "status", None)
    if status in _ENDED:
        return status.lower()
    session = getattr(plan, "valid_session", None)
    if session and session < market_today().isoformat():
        return "expired"
    return None


def _phase(payload: dict) -> str:
    """Which post a row owes (v273). `simple_done_at` marks a row past its
    simple post; `full_pending` without it is a simple-first row still owing
    its simple post; neither key is a v263 row, posted as it always was.
    MIRROR_POSTED alone marks nothing: a v263 retry sets it too."""
    if payload.get(SIMPLE_DONE_AT) is not None:
        return "full_after_simple"
    if payload.get(FULL_PENDING) is True:
        return "simple"
    return "two_phase"


# v276: the envelope phase each v273 phase publishes as.
ENVELOPE_PHASE = {"two_phase": "single", "simple": "simple", "full_after_simple": "full"}


def envelope_phase(payload: dict) -> str:
    return ENVELOPE_PHASE[_phase(payload)]


def _stale_outcome(plan) -> str | None:
    """STALE (logged) for a plan that ended or expired, else None."""
    stale = _stale_reason(plan)
    if stale is None:
        return None
    log.info("alert for %s plan %s not posted: the plan is %s", plan.ticker, plan.plan_id, stale)
    return STALE


def _level_mismatch(payload: dict) -> bool:
    """v273: the full embed's entry differs from the simple embed's. Both come
    from the one stored plan, so any difference is a defect (pass rule 3).
    False when either embed carries no entry."""
    full = getattr(embed_from_doc(payload.get("embed")), "entry_price", None)
    simple = getattr(embed_from_doc(payload.get("simple_embed")), "entry_price", None)
    if full is None or simple is None:
        return False
    return not math.isclose(float(full), float(simple), rel_tol=0.0, abs_tol=1e-9)


def _full_stages(payload: dict, *, now: float) -> dict:
    """The full post's `alert.posted` stages: the finisher's timings, then
    simple_to_full_s (dispatch minus the simple ack, clamped at 0), fallback
    (the full part never landed within the hold) and level_mismatch."""
    stages = dict(payload.get(STAGES) or {})
    done = payload.get(SIMPLE_DONE_AT)
    stages["simple_to_full_s"] = None if done is None else round(max(0.0, now - float(done)), 3)
    fallback = payload.get(FULL_PENDING) is True
    stages["fallback"] = fallback
    stages["level_mismatch"] = not fallback and _level_mismatch(payload)
    return stages


def _note_full(plan, stages: dict) -> None:
    if stages["fallback"]:
        log.warning("alert for %s plan %s: full part not filled within the hold; "
                    "posting the fallback embed", plan.ticker, plan.plan_id)
    if stages["level_mismatch"]:
        log.error("alert for %s plan %s: level_mismatch -- the full embed's entry differs "
                  "from the simple embed's", plan.ticker, plan.plan_id)


def _mark_mirror(event_id: str) -> None:
    notify_queue_repo().mark_payload(event_id, {MIRROR_POSTED: True})


async def _note_mirror(event_id: str) -> None:
    """Record on the row that its mirror landed, so a retry posts none. A lost
    mark never costs the alert: the retry may then post the mirror again."""
    try:
        await asyncio.to_thread(_mark_mirror, event_id)
    except Exception as exc:
        swallowed(log, "ops.alert_mirror_mark", exc,
                  "alert %s: mirror landed but was not recorded; a retry may post it again",
                  event_id, level=logging.WARNING)


def _mark_row(event_id: str, updates: dict) -> None:
    notify_queue_repo().mark_payload(event_id, updates)


async def _note_full_landed(event: dict, message) -> None:
    """Record on a simple-first row that its full alert landed, so a re-claim
    (a lost ack, a send that outlived the drain's timeout) posts nothing. A
    lost mark is logged: only then may a retry post the full alert again."""
    if message is None:
        return
    try:
        await asyncio.to_thread(_mark_row, event["event_id"], {FULL_MESSAGE_ID: str(message.id)})
    except Exception as exc:
        swallowed(log, "ops.alert_full_mark", exc,
                  "alert %s: full alert landed but was not recorded; a retry may post it again",
                  event["event_id"], level=logging.WARNING)


async def _marked(deliver, event: dict):
    """`deliver()`, then the landed mark, in one task: the shield keeps both."""
    message = await deliver()
    await _note_full_landed(event, message)
    return message


def _rejected(error: discord.HTTPException) -> Exception:
    """A Discord refusal no retry can fix (a 4xx other than 429) as a
    BlockedDelivery; any other HTTP error is returned unchanged (retried)."""
    if isinstance(error, discord.Forbidden):
        return _blocked_from_discord(error, "permission_denied")
    if isinstance(error, discord.NotFound):
        return _blocked_from_discord(error, "channel_unavailable")
    status = getattr(error, "status", None)
    if isinstance(status, int) and 400 <= status < 500 and status != 429:
        return _blocked_from_discord(error, "malformed_payload")   # oversized embed, "" field
    return error


def _routing(bot, simple_channel) -> dict:
    """The channel keywords every outbox post hands `_deliver_alert`."""
    firehose_id = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    return dict(simple_channel=simple_channel,
                firehose_channel=bot.get_channel(int(firehose_id)) if firehose_id else None,
                firehose_id=firehose_id, route_by_confidence=True)


async def _mapped(send):
    """Await the post; a Discord refusal no retry can fix becomes BlockedDelivery."""
    try:
        return await send
    except discord.HTTPException as error:
        rejected = _rejected(error)
        if rejected is error:
            raise
        raise rejected from error


async def _deliver(bot, destination, event: dict, plan):
    payload = event["payload"]
    alert = _alert_tuple(payload, plan)
    return await _mapped(alerts._deliver_alert(
        destination, alert, **_routing(bot, alerts._simple_alert_channel()),
        apply_cooldown=True, analysed_at=payload.get("analysed_at"),
        mirror_landed=bool(payload.get(MIRROR_POSTED)),
        on_mirrored=functools.partial(_note_mirror, event["event_id"]), reraise=True))


async def _deliver_full(bot, destination, event: dict, plan, stages: dict):
    """v273: the full alert after its simple post. No simple embed and no simple
    channel (never a second mirror), no cooldown record (the simple phase wrote
    it), silent once the mirror landed."""
    payload = event["payload"]
    embed, chart, _plan, _simple = _alert_tuple(payload, plan)
    return await _mapped(alerts._deliver_alert(
        destination, (embed, chart, plan, None), **_routing(bot, None),
        apply_cooldown=False, analysed_at=payload.get("analysed_at"),
        mirror_landed=bool(payload.get(MIRROR_POSTED)), stages=stages, reraise=True))


def _forget(plan_id: str, task: asyncio.Task) -> None:
    _IN_FLIGHT.discard(plan_id)
    if not task.cancelled():
        task.exception()   # retrieved: a send that failed after its caller timed out is not re-logged


async def _shielded(plan_id: str, start):
    """`start()` as one task per plan, shielded from the drain's timeout: a
    send Discord already accepted runs on to its bookkeeping, and until it
    ends the row's retry backs off (`alert_in_flight`) rather than posting
    it a second time."""
    if plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")
    _IN_FLIGHT.add(plan_id)
    task = asyncio.ensure_future(start())
    task.add_done_callback(functools.partial(_forget, plan_id))
    return await asyncio.shield(task)


async def _send_once(bot, destination, event: dict, plan):
    """The full send, shielded (`_shielded`); a send that already landed
    records 'posted' even when the drain timed out. A simple-first row (v273)
    is marked `TWO_PHASE_AT` first (a failed mark posts nothing) and
    `FULL_MESSAGE_ID` once the post landed; a v263 row writes no mark."""
    deliver = functools.partial(_deliver, bot, destination, event, plan)
    if FULL_PENDING not in event["payload"]:
        return await _shielded(plan.plan_id, deliver)
    await asyncio.to_thread(_mark_row, event["event_id"], {TWO_PHASE_AT: time.time()})
    return await _shielded(plan.plan_id, functools.partial(_marked, deliver, event))


async def _gates(plan, posted: bool) -> str | None:
    """A first post's gates, in this order: this plan already posted (HELD;
    `posted` is the caller's `already_posted` read), the plan ended (STALE),
    the symbol cooldown (HELD, 'suppressed' recorded). None = post."""
    if posted:
        return HELD
    stale = _stale_outcome(plan)
    if stale is not None:
        return stale
    if await asyncio.to_thread(cooldown.suppressed, plan):
        await asyncio.to_thread(cooldown.record, plan, "suppressed")
        return HELD
    return None


async def _send_simple(plan, simple_embed) -> bool:
    """v273: the simple mirror alone. True once it landed; False with no simple
    channel or no simple embed (the full alert then notifies). A configured
    channel that refused it raises, so the drain retries the row."""
    channel = alerts._simple_alert_channel()
    if channel is None or simple_embed is None:
        return False
    if not await alerts._mirror(channel, simple_embed, plan):
        raise RuntimeError("simple_send_failed")
    return True


async def _simple_post(plan, payload: dict) -> dict:
    """The simple post and what follows Discord's ack: cooldown 'posted' (the
    first post the partner sees records it) and `alert.simple_posted`.
    Returns the payload marks `rehold` writes."""
    mirrored = await _send_simple(plan, embed_from_doc(payload.get("simple_embed")))
    await asyncio.to_thread(cooldown.record, plan, "posted")
    marks = {SIMPLE_DONE_AT: time.time()}
    if mirrored:
        alerts._emit_simple_posted(plan, analysed_at=payload.get("analysed_at"))
        marks[MIRROR_POSTED] = True
    return marks


async def _simple_phase(bot, event: dict, plan) -> str:
    """v273: a simple-first row's first claim, past its gates. Posts the simple
    alert (shielded, one per plan) and returns REHOLD with the payload marks
    under `REHOLD_UPDATES`. `bot` is unused: the phases share one signature."""
    event[REHOLD_UPDATES] = await _shielded(
        plan.plan_id, functools.partial(_simple_post, plan, event["payload"]))
    return REHOLD


def _landed_full(plan, payload: dict) -> str | None:
    """The stored id (logged) of a full alert that already posted, else None."""
    landed = payload.get(FULL_MESSAGE_ID)
    if not landed:
        return None
    log.info("alert for %s plan %s: full alert already posted (%s); acknowledged",
             plan.ticker, plan.plan_id, landed)
    return str(landed)


async def _full_after_simple(bot, event: dict, plan) -> str:
    """v273: the full alert of a row whose simple post landed. No cooldown
    gates (the simple phase recorded 'posted'), but an ended plan is STALE:
    its own lifecycle message tells the partner. Still pending once the hold
    expired: the plan's fallback embed, no chart. A full post already stored
    (`FULL_MESSAGE_ID`) is acknowledged with its id first, never posted again."""
    landed = _landed_full(plan, event["payload"])
    if landed is not None:
        return landed
    stale = _stale_outcome(plan)
    if stale is not None:
        return stale
    stages = _full_stages(event["payload"], now=time.time())
    _note_full(plan, stages)
    destination = await _resolve_channel(bot, event)
    deliver = functools.partial(_deliver_full, bot, destination, event, plan, stages)
    message = await _shielded(plan.plan_id, functools.partial(_marked, deliver, event))
    if message is None:
        raise RuntimeError("alert_send_failed")  # the drain backs off and retries
    return str(message.id)


def _recovered_marks(payload: dict) -> dict:
    """The marks a landed simple post would have written: `_simple_post`
    records 'posted' after a mirror only when a channel and an embed exist."""
    marks = {SIMPLE_DONE_AT: time.time()}
    if alerts._simple_alert_channel() is not None and payload.get("simple_embed") is not None:
        marks[MIRROR_POSTED] = True
    return marks


def _landed_two_phase(plan, payload: dict) -> str | None:
    """The outcome of a 'posted' row whose full alert landed on the two-phase
    path: its stored id, or HELD when only `TWO_PHASE_AT` was recorded. None
    when only its simple post landed."""
    landed = _landed_full(plan, payload)
    if landed is not None:
        return landed
    if payload.get(TWO_PHASE_AT) is None:
        return None
    log.warning("alert for %s plan %s: two-phase post landed, its id was not recorded; held",
                plan.ticker, plan.plan_id)
    return HELD


def _log_recovered(plan) -> None:
    log.warning("alert for %s plan %s: simple post landed without its marks; recovered",
                plan.ticker, plan.plan_id)


async def _recover_simple(bot, event: dict, plan) -> str:
    """v273: a simple-first row whose plan already has a 'posted' row. Only
    this row posts this plan, so its simple post landed and its marks were
    lost (a send that outlived the drain's timeout): never HELD, never a
    second simple post. A pending full part re-holds with the marks; a
    landed one posts at once, as the full phase would. A row the two-phase
    path posted (`TWO_PHASE_AT`, or `FULL_MESSAGE_ID`) lost only its ack: it is
    acknowledged, never posted again."""
    landed = _landed_two_phase(plan, event["payload"])
    if landed is not None:
        return landed
    _log_recovered(plan)
    marks = _recovered_marks(event["payload"])
    if event["payload"].get(FULL_PENDING) is True:
        event[REHOLD_UPDATES] = marks
        return REHOLD
    recovered = {**event, "payload": {**event["payload"], **marks}}
    return await _full_after_simple(bot, recovered, plan)


def _echoed_mirror(payload: dict) -> str | None:
    """A mirror message id a `partial` result stored (V276-17); Python's own True is none."""
    value = payload.get(MIRROR_POSTED)
    return value if isinstance(value, str) and value.isdecimal() else None


def _two_phase_posts(bot, destination, event: dict, plan, *, record: bool) -> list:
    from swingbot.commands.views import PlanActionView

    payload = event["payload"]
    embed, chart, plan, simple_embed = _alert_tuple(payload, plan)
    routing = _routing(bot, alerts._simple_alert_channel())
    send_to = alerts._destination(destination, routing["firehose_channel"],
                                  routing["firehose_id"], plan, True)
    landed, echoed = bool(payload.get(MIRROR_POSTED)), _echoed_mirror(payload)
    mirror = None
    if echoed or not landed:
        mirror = alerts.prepare_mirror(routing["simple_channel"], simple_embed, plan)
    if mirror is not None and echoed:
        mirror = dataclasses.replace(mirror, already_posted_message_id=echoed)
    full = alerts.prepare_alert_post(send_to, embed, chart, plan, landed or mirror is not None,
                                     PlanActionView, record_post=record,
                                     analysed_at=payload.get("analysed_at"))
    return [post for post in (mirror, full) if post is not None]


async def _after_simple(plan, analysed_at, mirror_after, record, message_ref, acked_at) -> None:
    """The simple phase's bookkeeping after its ack, in `_simple_post`'s order."""
    await mirror_after(message_ref, acked_at)
    if record:
        await asyncio.to_thread(cooldown.record, plan, "posted")
    alerts._emit_simple_posted(plan, analysed_at=analysed_at, acked_at=acked_at)


def _simple_posts(event: dict, plan, *, record: bool) -> list:
    payload = event["payload"]
    mirror = alerts.prepare_mirror(alerts._simple_alert_channel(),
                                   embed_from_doc(payload.get("simple_embed")), plan)
    if mirror is None:
        return []
    return [dataclasses.replace(mirror, after=functools.partial(
        _after_simple, plan, payload.get("analysed_at"), mirror.after, record))]


def _full_posts(bot, destination, event: dict, plan, stages: dict) -> list:
    from swingbot.commands.views import PlanActionView

    payload = event["payload"]
    embed, chart, _plan, _simple = _alert_tuple(payload, plan)
    routing = _routing(bot, None)
    send_to = alerts._destination(destination, routing["firehose_channel"],
                                  routing["firehose_id"], plan, True)
    return [alerts.prepare_alert_post(send_to, embed, chart, plan,
                                      bool(payload.get(MIRROR_POSTED)), PlanActionView,
                                      analysed_at=payload.get("analysed_at"), stages=stages)]


async def _prepared(bot, event: dict, plan, *, gated: bool,
                    phase: str | None = None) -> Prepared:
    """The row's posts for `phase`, by default the envelope phase its payload reads
    as. The full phase computes its stages (and logs its note when gated) before the
    channel lookup, as the python path does. Ungated, the hooks record no cooldown:
    the result consumer wrote it already."""
    phase = phase or envelope_phase(event["payload"])
    if phase == "simple":
        return Prepared(event=event, phase=phase, plan=plan,
                        posts=_simple_posts(event, plan, record=gated))
    stages = None
    if phase == "full":
        stages = _full_stages(event["payload"], now=time.time())
        if gated:
            _note_full(plan, stages)
    destination = await _resolve_channel(bot, event)
    posts = (_full_posts(bot, destination, event, plan, stages) if phase == "full"
             else _two_phase_posts(bot, destination, event, plan, record=gated))
    return Prepared(event=event, phase=phase, posts=posts, plan=plan)


async def _nothing_to_post(event: dict, plan) -> str:
    """A simple phase with no simple channel or embed: the python path posts
    nothing, records 'posted' and re-holds with `simple_done_at` only."""
    await asyncio.to_thread(cooldown.record, plan, "posted")
    event[REHOLD_UPDATES] = {SIMPLE_DONE_AT: time.time()}
    return REHOLD


async def _prepare_recovered(bot, event: dict, plan):
    """`_recover_simple` without the send: acknowledge a two-phase post that
    landed, re-hold, or prepare the landed full part."""
    landed = _landed_two_phase(plan, event["payload"])
    if landed is not None:
        return landed
    _log_recovered(plan)
    marks = _recovered_marks(event["payload"])
    if event["payload"].get(FULL_PENDING) is True:
        event[REHOLD_UPDATES] = marks
        return REHOLD
    recovered = {**event, "payload": {**event["payload"], **marks}}
    return _stale_outcome(plan) or await _prepared(bot, recovered, plan, gated=True)


async def _prepare_gated(bot, event: dict, plan):
    payload = event["payload"]
    if _phase(payload) == "full_after_simple":
        return (_landed_full(plan, payload) or _stale_outcome(plan)
                or await _prepared(bot, event, plan, gated=True))
    landed = _landed_full(plan, payload)
    if landed is not None:
        return landed
    posted = await asyncio.to_thread(cooldown.already_posted, plan)
    if posted and FULL_PENDING in payload:
        return await _prepare_recovered(bot, event, plan)
    gate = await _gates(plan, posted)
    if gate is not None:
        return gate
    prepared = await _prepared(bot, event, plan, gated=True)
    if prepared.phase == "simple" and not prepared.posts:
        return await _nothing_to_post(event, plan)
    return prepared


async def prepare_alert_event(bot, event: dict, *, gates: bool = True,
                              phase: str | None = None) -> "Prepared | str":
    """v276: `send_alert_event` up to, and not including, the send. A str is
    what the python path would have returned without posting: a sentinel (HELD,
    STALE, REHOLD with REHOLD_UPDATES set), or the stored message id of a full
    alert that already landed. gates=False (the result consumer) skips the
    in-flight check, the cooldown reads and every record, and names the `phase`
    that was published: a full part filled since then changes what the row reads as."""
    plan = await asyncio.to_thread(_load_plan, event["payload"]["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if not gates:
        return await _prepared(bot, event, plan, gated=False, phase=phase)
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")
    return await _prepare_gated(bot, event, plan)


async def send_alert_event(bot, event: dict) -> str:
    """Post one `alert` row; the Discord message id, `HELD`, `STALE`, or
    `REHOLD` after a simple-first row's simple post (v273)."""
    payload = event["payload"]
    plan = await asyncio.to_thread(_load_plan, payload["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")   # the drain backs off and retries
    if _phase(payload) == "full_after_simple":
        return await _full_after_simple(bot, event, plan)
    landed = _landed_full(plan, payload)
    if landed is not None:
        return landed
    posted = await asyncio.to_thread(cooldown.already_posted, plan)
    if posted and FULL_PENDING in payload:
        return await _recover_simple(bot, event, plan)
    gate = await _gates(plan, posted)
    if gate is not None:
        return gate
    if _phase(payload) == "simple":
        return await _simple_phase(bot, event, plan)
    destination = await _resolve_channel(bot, event)
    message = await _send_once(bot, destination, event, plan)
    if message is None:
        raise RuntimeError("alert_send_failed")  # the drain backs off and retries
    return str(message.id)


class _Waker:
    """Thread-safe, coalescing "drain now": one drain running, one queued."""

    def __init__(self, bot, loop: asyncio.AbstractEventLoop):
        self._bot, self._loop = bot, loop
        self._lock = threading.Lock()
        self._running = self._pending = False

    def __call__(self) -> None:
        with self._lock:
            if self._running:
                self._pending = True
                return
            self._running = True
        coro = self._drain()
        try:
            asyncio.run_coroutine_threadsafe(coro, self._loop)
        except RuntimeError as error:  # the loop is closed
            coro.close()
            self._reset()
            swallowed(log, "ops.alert_wake_schedule", error, "alert wake could not be scheduled")

    def _reset(self) -> None:
        with self._lock:
            self._running = self._pending = False

    def _go_again(self) -> bool:
        # `running` is cleared under the lock `__call__` checks it with, so no wake is lost.
        with self._lock:
            if self._pending:
                self._pending = False
                return True
            self._running = False
            return False

    async def _drain(self) -> None:
        from . import lifecycle_delivery  # it imports this module at the top

        try:
            while True:
                try:
                    await lifecycle_delivery.deliver_lifecycle_tick(self._bot)
                except Exception as error:
                    swallowed(log, "ops.alert_wake_drain", error, "alert wake drain failed")
                if not self._go_again():
                    return
        except BaseException:
            self._reset()
            raise


def waker(bot, loop: asyncio.AbstractEventLoop):
    """A callable any thread may call to drain the queue on `loop` now."""
    return _Waker(bot, loop)
