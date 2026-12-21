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
"""
import asyncio
import functools
import logging
import os
import threading

import discord

from swingbot import config
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra.silent_channel import silence
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.session import market_today
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import PlanStatus
from swingbot.core.scanning.alert_embeds import build_strategy_alert_embed
from swingbot.core.scanning.alert_outbox import embed_from_doc
from swingbot.core.scanning.lifecycle_notifications import (
    BlockedDelivery, _blocked_from_discord, _channel_id,
)

from . import alerts, cooldown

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


async def _deliver(bot, destination, event: dict, plan):
    payload = event["payload"]
    firehose_id = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    try:
        return await alerts._deliver_alert(
            destination, _alert_tuple(payload, plan),
            simple_channel=alerts._simple_alert_channel(),
            firehose_channel=bot.get_channel(int(firehose_id)) if firehose_id else None,
            firehose_id=firehose_id, route_by_confidence=True, apply_cooldown=True,
            analysed_at=payload.get("analysed_at"),
            mirror_landed=bool(payload.get(MIRROR_POSTED)),
            on_mirrored=functools.partial(_note_mirror, event["event_id"]), reraise=True)
    except discord.HTTPException as error:
        rejected = _rejected(error)
        if rejected is error:
            raise
        raise rejected from error


def _forget(plan_id: str, task: asyncio.Task) -> None:
    _IN_FLIGHT.discard(plan_id)
    if not task.cancelled():
        task.exception()   # retrieved: a send that failed after its caller timed out is not re-logged


async def _send_once(bot, destination, event: dict, plan):
    """The send, shielded from the drain's timeout: a send Discord already
    accepted runs on to record 'posted', and until it ends the row's retry
    backs off (`alert_in_flight`) rather than posting it a second time."""
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")
    _IN_FLIGHT.add(plan.plan_id)
    task = asyncio.ensure_future(_deliver(bot, destination, event, plan))
    task.add_done_callback(functools.partial(_forget, plan.plan_id))
    return await asyncio.shield(task)


async def send_alert_event(bot, event: dict) -> str:
    """Post one `alert` row; the Discord message id, or `HELD`."""
    payload = event["payload"]
    plan = await asyncio.to_thread(_load_plan, payload["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")   # the drain backs off and retries
    if await asyncio.to_thread(cooldown.already_posted, plan):
        return HELD
    stale = _stale_reason(plan)
    if stale is not None:
        log.info("alert for %s plan %s not posted: the plan is %s", plan.ticker, plan.plan_id, stale)
        return STALE
    if await asyncio.to_thread(cooldown.suppressed, plan):
        await asyncio.to_thread(cooldown.record, plan, "suppressed")
        return HELD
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
