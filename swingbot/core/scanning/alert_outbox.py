"""The two-phase alert outbox (v263, spec "Durable alert outbox"; index Handoff 9).

A scan alert is made durable in `notify_queue` in two writes: `stub_alert`
before the trade is logged, so a crash after the log still leaves a row, and
`fill_alert` once the embed exists, which also makes the row due at once.
The stub is held for `ALERT_STUB_HOLD_S`; one never filled is claimed when the
hold expires and the delivery side posts the plan's fallback embed.

v273 simple-first (ALERT_SIMPLE_FIRST=on) splits the fill: `fill_simple`
stores the simple embed with `full_pending` and makes the row due, the bot posts
the simple mirror and re-holds the row, and `fill_full` adds the full embed,
chart and stage timings later, whatever the row's lease. `fill_alert` stays for
the switch-off path. A row without `full_pending` is a v263 row.

`Embed.to_dict()` drops PushEmbed's own slots, and the sent message needs
`push_text` and `kind`, so they ride beside the embed dict under
`swingbot_push`.

An older image does not know the `alert` kind and blocks those rows, so a
rollback goes to the release that introduced it or newer.

Storage errors propagate to the caller.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from swingbot.core.db.repositories.notify_queue import notify_queue_repo
from swingbot.core.infra.lifecycle_events import make_event
from swingbot.core.presentation import PushEmbed
from swingbot.core.presentation.kinds import Kind

ALERT_KIND = "alert"
ALERT_STUB_HOLD_S = 120
_EXTRAS_KEY = "swingbot_push"
FULL_PENDING = "full_pending"   # v273 payload key: simple part stored, full part still to come
STAGES = "stages"               # v273 payload key: the finisher's stage timings for alert.posted


def stub_alert(plan, *, analysed_at: float | None, channel_id, repo=None,
               now: datetime | None = None) -> str:
    """Queue the held, not yet rendered alert for ``plan``; returns its event id."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat()
    payload = dict(plan_id=plan.plan_id, ticker=plan.ticker, occurred_at=stamp,
                   analysed_at=None if analysed_at is None else float(analysed_at),
                   embed=None, simple_embed=None, chart_path=None)
    event = make_event(transition_id=plan.plan_id, kind=ALERT_KIND, target_channel_id=channel_id,
                       occurred_at=stamp, payload=payload)
    event["next_attempt_at"] = (now + timedelta(seconds=ALERT_STUB_HOLD_S)).isoformat()
    repo.enqueue(event)
    return event["event_id"]


def fill_alert(event_id: str, alert: tuple, *, repo=None, now: datetime | None = None) -> bool:
    """Store the rendered ``(embed, chart_path, plan[, simple_embed])`` on the stub.

    False means the stub was already claimed (its hold expired) or delivered."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    updates = {"embed": embed_to_doc(alert[0]),
               "simple_embed": embed_to_doc(alert[3]) if len(alert) > 3 else None,
               "chart_path": alert[1] or None}
    return repo.fill_payload(event_id, updates, now=now)


def fill_simple(event_id: str, simple_embed, *, repo=None, now: datetime | None = None) -> bool:
    """v273 simple-first: store the simple embed on the stub, mark the full part
    pending and make the row due now. The stub is unleased until its hold expires,
    so this goes through ``fill_payload``. False = already claimed or delivered."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    updates = {"simple_embed": embed_to_doc(simple_embed), FULL_PENDING: True}
    return repo.fill_payload(event_id, updates, now=now)


def fill_full(event_id: str, alert: tuple, *, stages: dict | None = None, repo=None,
              now: datetime | None = None) -> bool:
    """v273 simple-first: store the full embed, chart and stage timings on a row
    whose full part is pending, whatever its lease (``fill_full_payload``). The
    stored simple embed and ``analysed_at`` are never rewritten. False = the row
    was delivered or no longer waits for its full part."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    updates = {"embed": embed_to_doc(alert[0]), "chart_path": alert[1] or None}
    if stages:
        updates[STAGES] = dict(stages)
    return repo.fill_full_payload(event_id, updates, now=now)


def embed_to_doc(embed) -> dict | None:
    """``embed`` as a JSON-safe dict, PushEmbed extras included."""
    if embed is None:
        return None
    entry_price = getattr(embed, "entry_price", None)
    extras = {"push_text": getattr(embed, "push_text", None),
              "kind": getattr(getattr(embed, "kind", None), "name", None),
              "direction": getattr(embed, "direction", None),
              "entry_price": None if entry_price is None else float(entry_price)}
    return {**embed.to_dict(), _EXTRAS_KEY: extras}


def embed_from_doc(doc: dict | None) -> PushEmbed | None:
    """The PushEmbed ``embed_to_doc`` stored; a retired kind name reads as None."""
    if doc is None:
        return None
    rest = dict(doc)
    extras = rest.pop(_EXTRAS_KEY, {})
    embed = PushEmbed.from_dict(rest)
    # from_dict bypasses __init__, so every slot has to be assigned here.
    embed.push_text = extras.get("push_text")
    embed.kind = Kind.__members__.get(extras.get("kind"))
    embed.direction = extras.get("direction")
    embed.entry_price = extras.get("entry_price")
    return embed
