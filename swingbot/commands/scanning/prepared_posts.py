"""v276 prepare/send split: the prepared-post values, the delivery context and
the one Discord send (spec § Python side, § Fencing rule 3).

The context is a `ContextVar` (index Handoff 8), so no gate signature changes:
`asyncio.wait_for` and `ensure_future` copy it into their task, and the `sent`
list is shared by reference.

Core imports this module lazily, so it stays a leaf: nothing from
`swingbot.commands` is imported here.
"""
import contextlib
import contextvars
import hashlib
import os
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, NamedTuple

import discord

from swingbot.core.infra.silent_channel import SilentChannel

ROLES = ("mirror", "full", "single")
PHASES = ("single", "simple", "full")          # envelope phases
SILENT_FLAG = 4096
DELAY_BANNER = "⚠ Delayed {minutes} min — re-check the entry before placing the order"


class MessageRef(NamedTuple):
    """Stands in for the `discord.Message` the senders used to return."""
    channel_id: int
    message_id: int

    @property
    def id(self) -> int:
        return self.message_id


@dataclass
class PreparedPost:
    """One message ready to send. `kwargs` never holds `file` or `nonce`: a
    `discord.File` is single-use, so it is built from `attachment_path` at send
    time."""
    role: str
    channel: Any
    channel_id: int
    kwargs: dict
    after: Callable[..., Awaitable[Any]] | None = None
    attachment_path: str | None = None
    already_posted_message_id: int | None = None


@dataclass
class Prepared:
    event: dict
    phase: str
    posts: list[PreparedPost]
    plan: Any = None


class Sent(NamedTuple):
    post: PreparedPost
    ref: MessageRef
    acked_at: float                             # epoch seconds


@dataclass
class DeliveryContext:
    event_id: str | None
    use_nonces: bool = False
    banner: str | None = None
    sent: list | None = None


_CURRENT: contextvars.ContextVar["DeliveryContext | None"] = contextvars.ContextVar(
    "v276_delivery_context", default=None)


@contextlib.contextmanager
def delivery_context(**fields):
    context = DeliveryContext(**fields)
    token = _CURRENT.set(context)
    try:
        yield context
    finally:
        _CURRENT.reset(token)


def current() -> DeliveryContext | None:
    return _CURRENT.get()


def nonce_for(event_id: str, role: str) -> str:
    return hashlib.sha1(f"{event_id}:{role}".encode("utf-8")).hexdigest()[:25]


def is_silent(post: PreparedPost) -> bool:
    """The flag Discord will see: the post's own `silent`, or a channel that
    forces it (the alerts channel is a SilentChannel)."""
    return post.kwargs.get("silent") is True or isinstance(post.channel, SilentChannel)


def delay_banner(minutes) -> str:
    return DELAY_BANNER.format(minutes=minutes)


def channel_id_of(channel) -> int:
    """The channel's int `id`, else 0 (test fakes have none)."""
    channel_id = getattr(channel, "id", None)
    if isinstance(channel_id, bool) or not isinstance(channel_id, int):
        return 0
    return channel_id


def _with_context(kwargs: dict, post: PreparedPost, context: DeliveryContext) -> dict:
    """`kwargs` plus what the delivery context adds: the banner and the nonce."""
    if context.banner:
        content = kwargs.get("content")
        kwargs["content"] = context.banner if not content else f"{context.banner}\n{content}"
    if context.use_nonces and context.event_id:
        kwargs["nonce"] = nonce_for(context.event_id, post.role)
    return kwargs


async def send_post(post: PreparedPost) -> Sent:
    """The one Discord send. Never runs `post.after`; the caller does."""
    kwargs = dict(post.kwargs)
    if post.attachment_path:
        kwargs["file"] = discord.File(post.attachment_path,
                                      filename=os.path.basename(post.attachment_path))
    context = current()
    if context is not None:
        kwargs = _with_context(kwargs, post, context)
    message = await post.channel.send(**kwargs)
    message_id = getattr(message, "id", None)
    if message_id is None or not str(message_id).strip():
        raise RuntimeError("missing_message_id")
    sent = Sent(post, MessageRef(post.channel_id, int(message_id)), time.time())
    if context is not None and context.sent is not None:
        context.sent.append(sent)
    return sent
