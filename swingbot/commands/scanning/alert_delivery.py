"""The Discord side of the durable alert outbox (v263).

The scan's consumer thread writes the rows (spec, "Durable alert outbox"):
a stub first, then the rendered embeds. This module sends them, through the
lifecycle drain (`lifecycle_delivery`, which picks the sender by row kind).

- A row still unfilled once its 120 s hold is over (a crash between the two
  phases) is posted from the stored plan alone.
- A symbol cooldown hold is acknowledged with the message id `HELD` and
  nothing is posted.
- A plan that already has a 'posted' alert_posts row is acknowledged as `HELD`
  too, whatever the cooldown window, so a re-claim after a lost
  acknowledgement does not post twice. Delivery stays at-least-once between
  Discord accepting the post and that row being written.
- `waker` lets a scan thread ask the event loop to drain now: at most one
  drain runs and at most one more is queued. The 30 s tick stays the retry
  path.
"""
import asyncio
import logging
import os
import threading

import discord

from swingbot import config
from swingbot.core.infra.silent_channel import silence
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.scanning.alert_embeds import build_strategy_alert_embed
from swingbot.core.scanning.alert_outbox import embed_from_doc
from swingbot.core.scanning.lifecycle_notifications import (
    BlockedDelivery, _blocked_from_discord, _channel_id,
)

from . import alerts, cooldown

log = logging.getLogger(__name__)
HELD = "held"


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


async def send_alert_event(bot, event: dict) -> str:
    """Post one `alert` row; the Discord message id, or `HELD`."""
    payload = event["payload"]
    plan = await asyncio.to_thread(_load_plan, payload["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if await asyncio.to_thread(cooldown.already_posted, plan):
        return HELD
    if await asyncio.to_thread(cooldown.suppressed, plan):
        await asyncio.to_thread(cooldown.record, plan, "suppressed")
        return HELD
    destination = await _resolve_channel(bot, event)
    firehose_id = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    message = await alerts._deliver_alert(
        destination, _alert_tuple(payload, plan),
        simple_channel=alerts._simple_alert_channel(),
        firehose_channel=bot.get_channel(int(firehose_id)) if firehose_id else None,
        firehose_id=firehose_id, route_by_confidence=True, apply_cooldown=True,
        analysed_at=payload.get("analysed_at"))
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
