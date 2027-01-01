"""v276: the alert-event.v1 envelope the relay hands to the Java dispatcher (spec § The envelope)."""
import base64
import copy
import hashlib
import json
import logging
import os
from collections.abc import Sequence
from datetime import datetime, timezone

from swingbot.core.infra.alert_contracts import validate
from swingbot.core.infra.swallowed import swallowed

from .prepared_posts import PreparedPost, is_silent, nonce_for

log = logging.getLogger(__name__)

TOPIC_ALERTS = "alerts.v1"
TOPIC_RESULTS = "delivery-results.v1"
TOPIC_PLAN_EVENTS = "plan-events.v1"
OVERSIZE_BYTES = 1_992_294
SHADOW_LOG = "logs/alert_dispatcher_shadow.jsonl"
ENVELOPE_PHASES = ("single", "simple", "full")
SEND_KWARGS = frozenset({"content", "embed", "embeds", "view", "file", "silent"})


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("invalid_timestamp")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    if when.tzinfo is None:
        raise ValueError("naive_timestamp")
    return when.astimezone(timezone.utc).isoformat()


def _attachment(post: PreparedPost) -> dict | None:
    """A prepared post carries its chart as `attachment_path` only; the name then
    matches the one `send_post` would give the file."""
    file = post.kwargs.get("file")
    if not post.attachment_path:
        if file is not None:
            raise ValueError("attachment_path_missing")
        return None
    filename = os.path.basename(post.attachment_path) if file is None else file.filename
    with open(post.attachment_path, "rb") as handle:
        data = handle.read()
    return {"filename": filename, "png_base64": base64.b64encode(data).decode("ascii")}


def _embeds(kwargs: dict) -> list[dict]:
    if kwargs.get("embeds"):
        return [embed.to_dict() for embed in kwargs["embeds"]]
    embed = kwargs.get("embed")
    return [] if embed is None else [embed.to_dict()]


def post_to_wire(post: PreparedPost, *, event_id: str) -> dict:
    """One schema `post` object. A send kwarg the wire cannot carry is an error."""
    for key in sorted(post.kwargs):
        if key not in SEND_KWARGS:
            raise ValueError(f"unsupported_send_kwarg:{key}")
    view = post.kwargs.get("view")
    posted = post.already_posted_message_id
    return {"role": post.role,
            "channel_id": str(int(post.channel_id)),
            "content": post.kwargs.get("content"),
            "embeds": _embeds(post.kwargs),
            "components": None if view is None else view.to_components(),
            "flags": 4096 if is_silent(post) else 0,
            "attachment": _attachment(post),
            "nonce": nonce_for(event_id, post.role),
            "already_posted_message_id": None if posted is None else str(posted)}


def build_envelope(event: dict, phase: str, posts: Sequence[PreparedPost], *, lease_token: str,
                   deadline: datetime, handed_off_at: datetime, shadow: bool = False) -> dict:
    if phase not in ENVELOPE_PHASES:
        raise ValueError("invalid_phase")
    if not 1 <= len(posts) <= 3:
        raise ValueError("invalid_post_count")
    payload = event.get("payload") or {}
    doc = {"schema_version": 1, "event_id": event["event_id"], "kind": event["kind"],
           "plan_id": payload.get("plan_id") or None, "lease_token": lease_token,
           "deadline": _utc_iso(deadline), "queued_at": _utc_iso(event["queued_at"]),
           "analysed_at": _utc_iso(payload.get("analysed_at")),
           "handed_off_at": _utc_iso(handed_off_at), "shadow": bool(shadow), "phase": phase,
           "posts": [post_to_wire(post, event_id=event["event_id"]) for post in posts]}
    validate("alert-event.v1", doc)
    return doc


def shadow_copy(envelope: dict, channel_id: str) -> dict:
    """A deep copy marked as shadow, with every post sent to `channel_id`."""
    channel = str(channel_id).strip()
    if not channel.isdecimal():
        raise ValueError("invalid_shadow_channel")
    doc = copy.deepcopy(envelope)
    doc["shadow"] = True
    for post in doc["posts"]:
        post["channel_id"] = channel
    return doc


def encode(doc: dict) -> bytes:
    """The wire bytes: canonical JSON, UTF-8. ValueError on NaN or an infinity,
    which JSON does not have and the reader would reject."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def is_oversize(value: bytes) -> bool:
    return len(value) >= OVERSIZE_BYTES


def record_key(envelope: dict) -> str:
    return envelope["plan_id"] or envelope["kind"]


def post_digest(post_wire: dict) -> str:
    """SHA-256 of what Discord receives, so a shadow post and its live twin match."""
    attachment = post_wire["attachment"]
    if attachment is not None:
        data = base64.b64decode(attachment["png_base64"])
        attachment = {"filename": attachment["filename"], "sha256": hashlib.sha256(data).hexdigest()}
    doc = {"attachment": attachment, "components": post_wire["components"],
           "content": post_wire["content"], "embeds": post_wire["embeds"], "flags": post_wire["flags"]}
    return hashlib.sha256(encode(doc)).hexdigest()


def append_shadow_log(line: dict, path: str | None = None) -> None:
    """One JSON line for the parity log. It never costs a delivery."""
    target = path or SHADOW_LOG
    try:
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
    except OSError as exc:
        swallowed(log, "ops.kafka_shadow_log", exc,
                  "kafka_envelope shadow log %s not written", target)
