"""v276: the alert dispatcher's ops-watch rules, java mode only (spec § Error
handling summary). A sibling of ops_watch.py (index Handoff decision 6): it
reuses ops_watch._post, and like ops_watch it never imports loops at module
level. Each rule key warns at most once per WARN_EVERY; nothing here ever raises
out of the loop.

V276-23: the dispatcher's GET /stats/delivery?minutes=5 -- a hop p95 over 5 s, any
rejected envelope, or no answer warns; a 503 under 120 s after the dispatcher's
start is ignored."""
import asyncio
import datetime as dt
import http.client
import json
import logging
import urllib.error
import urllib.request
from typing import Callable, NamedTuple

from discord.ext import tasks

from swingbot import config
from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.presentation.kinds import Kind

from . import kafka_results, loop_guard, notices, ops_watch

log = logging.getLogger(__name__)

WARN_EVERY = dt.timedelta(minutes=15)
OVERDUE_S = 180
STATS_URL = "http://alert-dispatcher:8080/stats/delivery?minutes=5"
SLOW_HOP_MS = 5000
START_GRACE_S = 120
_WARNED: dict[str, dt.datetime] = {}   # key -> last successful post


class StatsReading(NamedTuple):
    """One read of the stats endpoint; status None means no HTTP answer at all."""
    status: int | None
    body: dict | None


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


def _json(raw: bytes) -> dict | None:
    try:
        decoded = json.loads(raw)
    except ValueError:
        return None
    return decoded if isinstance(decoded, dict) else None


def _error_reading(exc: urllib.error.HTTPError) -> StatsReading:
    """A non-2xx answer: the status stands even when its body cannot be read."""
    try:
        raw = exc.read()
    except (OSError, ValueError, http.client.HTTPException):
        return StatsReading(exc.code, None)
    return StatsReading(exc.code, _json(raw))


def fetch_stats(url: str = STATS_URL, timeout_s: float = 3.0) -> StatsReading:
    """Blocking read of the dispatcher's delivery stats; never raises."""
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            return StatsReading(resp.status, _json(resp.read()))
    except urllib.error.HTTPError as exc:
        return _error_reading(exc)
    except (OSError, ValueError, http.client.HTTPException) as exc:   # URLError is an OSError
        log.info("dispatcher stats unreachable: %s", exc)
        return StatsReading(None, None)


def _in_start_grace(now, body: dict | None) -> bool:
    started = ops_watch.parse_moment((body or {}).get("started_at"))
    return started is not None and (now - started).total_seconds() < START_GRACE_S


def stats_verdict(now, reading: StatsReading) -> str | None:
    """The one stats rule that holds: "unreachable", "rejected", "slow_hop" or None."""
    status, body = reading
    if status == 503 and _in_start_grace(now, body):
        return None   # a restarted dispatcher restoring its stores is not an incident
    if status != 200 or not body:
        return "unreachable"
    if (body.get("counts") or {}).get("rejected", 0) > 0:
        return "rejected"   # a dead-lettered envelope outranks latency
    p95 = body.get("p95_ms")
    if p95 is not None and p95 > SLOW_HOP_MS:
        return "slow_hop"
    return None


def _slow_embed(reading: StatsReading):
    body = reading.body
    return notices.system_embed(
        Kind.HEALTH_ALERT, "alert dispatcher slow",
        f"Hand-off to Discord ack p95 {body['p95_ms']} ms over the last "
        f"{body.get('window_minutes')} min (limit {SLOW_HOP_MS} ms); p99 {body.get('p99_ms')} ms.")


def _rejected_embed(reading: StatsReading):
    body = reading.body
    return notices.system_embed(
        Kind.HEALTH_ALERT, "alert dispatcher rejected alerts",
        f"{body['counts']['rejected']} envelope(s) rejected and dead-lettered in the last "
        f"{body.get('window_minutes')} min; the bot posted each directly. "
        f"Inspect alerts.v1.dlq with ReplayDlq.")


def _unreachable_embed(reading: StatsReading):
    return notices.system_embed(
        Kind.HEALTH_ALERT, "alert dispatcher unreachable",
        f"GET {STATS_URL} answered {reading.status or 'nothing'}. Delivery goes on: "
        f"a hand-off with no result is posted directly after its lease.")


_STATS_EMBEDS: dict[str, Callable] = {
    "slow_hop": _slow_embed, "rejected": _rejected_embed, "unreachable": _unreachable_embed}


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
    reading = await asyncio.to_thread(fetch_stats)
    key = stats_verdict(now, reading)
    if key is not None and await _warn(key, _STATS_EMBEDS[key](reading), now):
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
