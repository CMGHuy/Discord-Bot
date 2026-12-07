"""v259: intraday trend flip notices for the v197 notify queue (spec § 3).

Payload half: one payload per stored flip, told the session's flip count by
the flips repository (V259-8), so the cap lives here: counts 1..NOTICE_CAP
post the flip line, NOTICE_CAP + 1 posts the one choppy line, later counts
build nothing. Event half: the simple channel only
(DISCORD_CHANNEL_TRADES_SIMPLE_ID); blank leaves the event blocked, never
rerouted to the ops or trades channel the regime notices use. Renderer half:
one plain status embed. WHEN to notify is intraday_scan's call (V259-10).
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import discord

from swingbot import config
from swingbot.core import presentation as ui
from swingbot.core.infra.lifecycle_events import make_event
from swingbot.core.presentation import intraday_text, kinds

KIND = "intraday_trend"
NOTICE_CAP = 3
CHOPPY_TITLE = "Intraday market: choppy session"
COLOURS = {"DOWN": kinds.HEALTH_RED, "UP": kinds.HEALTH_GREEN, "NEUTRAL": kinds.RESULT_GREY}


def _iso(value) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def payload(flip_row: dict, *, mode: str, count: int) -> dict | None:
    """The notice payload for the session's `count`-th flip; None past the choppy line."""
    if count > NOTICE_CAP + 1:
        return None
    return {"occurred_at": _iso(flip_row["computed_at"]),
            "session_date": _iso(flip_row["session_date"]),
            "flipped_at": _iso(flip_row["flipped_at"]),
            "from_state": flip_row["from_state"], "to_state": flip_row["to_state"],
            "mode": mode, "count": count, "choppy": count == NOTICE_CAP + 1,
            "spy_close": float(flip_row["spy_close"])}


def notice_event(payload: dict, *, session_date: str) -> dict:
    """The queue event, keyed by the flip, so a restart never reposts it."""
    channel = config.DISCORD_CHANNEL_TRADES_SIMPLE_ID or None
    return make_event(transition_id=f"{KIND}:{session_date}:{payload['flipped_at']}", kind=KIND,
                      target_channel_id=channel, occurred_at=payload["occurred_at"],
                      payload=payload)


def notice_for(flip_row: dict, *, mode: str) -> Callable[[int], dict | None]:
    """The `notice_for` callback `IntradayFlipsRepository.insert_flip` calls on a won insert."""
    def build(count: int) -> dict | None:
        built = payload(flip_row, mode=mode, count=count)
        return None if built is None else notice_event(built, session_date=built["session_date"])
    return build


def _title(payload: dict) -> str:
    if payload["choppy"]:
        return CHOPPY_TITLE
    return f"Intraday market: {intraday_text.LABELS[payload['to_state']]}"


def build_intraday_embed(event: dict) -> discord.Embed:
    """The status embed for one validated intraday_trend event."""
    payload = event["payload"]
    colour = kinds.RESULT_GREY if payload["choppy"] else COLOURS[payload["to_state"]]
    embed = ui.status_embed(_title(payload), intraday_text.notice_line(payload), colour)
    embed.set_footer(text=f"Event {event['event_id']}")
    embed.timestamp = datetime.fromisoformat(payload["occurred_at"])
    return embed
