"""v276: the alert dispatcher's ops-watch rules, java mode only (spec § Error
handling summary). A sibling of ops_watch.py (index Handoff decision 6): it
reuses ops_watch._post, and like ops_watch it never imports loops at module
level. Each rule key warns at most once per WARN_EVERY; nothing here ever raises
out of the loop."""
import asyncio
import datetime as dt
import logging
from typing import Callable

from discord.ext import tasks

from swingbot import config
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.presentation.kinds import Kind

from . import kafka_results, loop_guard, notices, ops_watch

log = logging.getLogger(__name__)

WARN_EVERY = dt.timedelta(minutes=15)
OVERDUE_S = 180
_WARNED: dict[str, dt.datetime] = {}   # key -> last successful post


def queue_verdicts(now, status: dict, health: kafka_results.ConsumerHealth) -> list[str]:
    """The queue rules that hold: a sublist of ["held", "overdue"]."""
    verdicts = []
    if status["held"] > 0 and not health.healthy:
        verdicts.append("held")
    oldest = status["oldest_due_s"]
    if oldest is not None and oldest > OVERDUE_S:
        verdicts.append("overdue")
    return verdicts


def _age(health) -> str:
    return "n/a" if health.heartbeat_age_s is None else f"{health.heartbeat_age_s:.0f} s"


def _lag(health) -> str:
    return "n/a" if health.lag is None else str(int(health.lag))


def _held_embed(status, health):
    return notices.system_embed(
        Kind.HEALTH_ALERT, "alert dispatcher: results stalled",
        f"{status['held']} handed-off alert row(s) wait on the result consumer "
        f"(heartbeat {_age(health)}, lag {_lag(health)}). Each posts directly with the delay "
        f"banner once ALERT_HELD_MAX_S ({config.ALERT_HELD_MAX_S} s) has passed.")


def _overdue_embed(status, health):
    return notices.system_embed(
        Kind.HEALTH_ALERT, "alert delivery overdue",
        f"The oldest due notify_queue row has waited {int(status['oldest_due_s'])} s "
        f"(limit {OVERDUE_S} s). Handed off {status['handed_off']}, "
        f"in flight {status['in_flight']}, held {status['held']}.")


_EMBEDS: dict[str, Callable] = {"held": _held_embed, "overdue": _overdue_embed}


def _due(key: str, now) -> bool:
    return key not in _WARNED or now - _WARNED[key] >= WARN_EVERY


async def _warn(key: str, embed, now) -> bool:
    """Post unless throttled; only a landed post starts the key's quiet period."""
    if not _due(key, now):
        return False
    if not await ops_watch._post(embed):
        log.warning("dispatcher watch: %s verdict but no ops channel configured; not posted", key)
        return False
    _WARNED[key] = now
    log.warning("dispatcher watch: %s posted", key)
    return True


async def dispatcher_watch_tick(now=None) -> list[str]:
    """One pass of the java-mode rules; the keys it posted."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if config.ALERT_DELIVERY != "java":
        return []
    status = await asyncio.to_thread(lambda: notify_queue_repo().handoff_status(now=now))
    health = kafka_results.consumer_health()
    posted = []
    for key in queue_verdicts(now, status, health):
        if await _warn(key, _EMBEDS[key](status, health), now):
            posted.append(key)
    return posted


@tasks.loop(seconds=60)
async def dispatcher_watch():
    """v276: never raises; a failed post is retried next tick."""
    try:
        await dispatcher_watch_tick()
    except Exception as exc:
        swallowed(log, "ops.dispatcher_watch", exc, "dispatcher watch tick failed",
                  level=logging.ERROR, exc_info=True)


loop_guard.restart_on_error(dispatcher_watch, "dispatcher_watch")
