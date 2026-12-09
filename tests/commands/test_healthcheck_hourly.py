"""v260 B3: one healthcheck per clock hour, edited in place; at most one
delete per tick; a restart adopts this hour's message from channel history
and queues the rest for the one-per-tick delete."""
import asyncio
import datetime as dt
import itertools
from types import SimpleNamespace

import discord
import pytest

from swingbot.commands.scanning import notices, presence

BOT_ID = 7
UTC = dt.timezone.utc
_ids = itertools.count(100)


def _at(hour, minute=0):
    return dt.datetime(2026, 12, 3, hour, minute, tzinfo=presence.SESSION_TZ)


def _text(at):
    return f"{notices.HEALTHCHECK_BADGE} **Healthcheck** ({at:%H:%M}) — nothing new this tick"


def _http_error(cls, status):
    return cls(SimpleNamespace(status=status, reason="x"), "boom")


class _Msg:
    def __init__(self, channel, content, at, author_id=BOT_ID):
        self.id = next(_ids)
        self.channel, self.content = channel, content
        self.created_at = at.astimezone(UTC)
        self.author = SimpleNamespace(id=author_id)
        self.edits = []

    async def edit(self, *, content):
        if self.channel.edit_exc is not None:
            raise self.channel.edit_exc
        self.content = content
        self.edits.append(content)

    async def delete(self):
        self.channel.deleted.append(self.id)


class _Channel:
    def __init__(self, history_exc=None):
        self.sent, self.deleted, self.history_calls = [], [], []
        self.history_msgs, self.history_exc, self.edit_exc = [], history_exc, None
        self.now = None

    def old(self, at, content=None, author_id=BOT_ID):
        """A message already in the channel before this process started."""
        msg = _Msg(self, content if content is not None else _text(at), at, author_id)
        self.history_msgs.append(msg)
        return msg

    async def send(self, text, **kwargs):
        msg = _Msg(self, text, self.now)
        self.sent.append((msg, kwargs))
        return msg

    def history(self, *, limit):
        self.history_calls.append(limit)
        return self._iter()

    async def _iter(self):
        if self.history_exc is not None:
            raise self.history_exc
        for msg in sorted(self.history_msgs, key=lambda m: m.created_at, reverse=True):
            yield msg

    def live(self):
        """Own healthchecks still visible: history plus sent, minus deleted."""
        msgs = [m for m in self.history_msgs if m.author.id == BOT_ID
                and notices.is_healthcheck_text(m.content)] + [m for m, _ in self.sent]
        return [m for m in msgs if m.id not in self.deleted]


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(presence, "_healthcheck_current", None)
    monkeypatch.setattr(presence, "_healthcheck_hour_bucket", None)
    monkeypatch.setattr(presence, "_healthcheck_pending", [])
    monkeypatch.setattr(presence, "_healthcheck_adopted", False)
    monkeypatch.setattr(presence, "bot", SimpleNamespace(user=SimpleNamespace(id=BOT_ID)))


@pytest.fixture
def tick(monkeypatch):
    clock = {"now": None}
    monkeypatch.setattr(presence, "_healthcheck_now", lambda: clock["now"])

    def run(channel, at):
        clock["now"] = channel.now = at
        before = len(channel.deleted)
        asyncio.run(presence._post_healthcheck(channel, _text(at)))
        return len(channel.deleted) - before      # deletes made by this tick
    return run


def test_ticks_inside_one_hour_post_once_then_edit(tick):
    ch = _Channel()
    for minute in (0, 5, 10):
        assert tick(ch, _at(10, minute)) == 0
    [(msg, kwargs)] = ch.sent
    assert kwargs == {"silent": True}
    assert msg.edits == [_text(_at(10, 5)), _text(_at(10, 10))]
    assert ch.history_calls == [25]


def test_an_hour_change_posts_a_new_message_and_deletes_the_old_one(tick):
    ch = _Channel()
    tick(ch, _at(10, 0))
    tick(ch, _at(10, 55))
    assert tick(ch, _at(11, 0)) == 1
    first, second = (m for m, _ in ch.sent)
    assert ch.deleted == [first.id]
    assert ch.live() == [second]


def test_every_tick_across_a_day_deletes_at_most_one_and_leaves_one_live(tick):
    ch = _Channel()
    for hour in range(8, 22):
        for minute in (0, 20, 40):
            assert tick(ch, _at(hour, minute)) <= 1
            assert len(ch.live()) == 1


def test_a_restart_mid_hour_adopts_this_hours_message_and_edits_it(tick):
    ch = _Channel()
    current = ch.old(_at(10, 20))
    earlier = ch.old(_at(9, 50))
    foreign = ch.old(_at(10, 21), author_id=99)
    chatter = ch.old(_at(10, 22), content="🟢 something else entirely")
    assert tick(ch, _at(10, 25)) == 1
    assert ch.sent == []
    assert current.edits == [_text(_at(10, 25))]
    assert ch.deleted == [earlier.id]
    assert foreign.id not in ch.deleted and chatter.id not in ch.deleted
    assert presence._healthcheck_current is current


def test_a_previous_hour_message_in_history_is_queued_never_adopted(tick):
    ch = _Channel()
    last_hour = ch.old(_at(9, 59))
    assert tick(ch, _at(10, 1)) == 1
    [(fresh, _)] = ch.sent
    assert last_hour.edits == [] and ch.deleted == [last_hour.id]
    assert ch.live() == [fresh]


def test_leftovers_from_before_a_restart_go_one_per_tick(tick):
    ch = _Channel()
    olds = [ch.old(_at(9, m)) for m in (10, 30, 50)]
    deletes = [tick(ch, _at(10, m)) for m in (0, 5, 10, 15)]
    assert deletes == [1, 1, 1, 0]
    assert sorted(ch.deleted) == sorted(m.id for m in olds)
    assert len(ch.sent) == 1 and ch.history_calls == [25]


def test_a_failed_history_read_still_posts_and_is_not_retried(tick):
    ch = _Channel(history_exc=_http_error(discord.Forbidden, 403))
    tick(ch, _at(10, 0))
    tick(ch, _at(10, 5))
    assert len(ch.sent) == 1 and ch.history_calls == [25]


def test_an_edit_on_a_message_already_gone_posts_a_new_one(tick):
    ch = _Channel()
    tick(ch, _at(10, 0))
    ch.edit_exc = _http_error(discord.NotFound, 404)
    tick(ch, _at(10, 5))
    assert len(ch.sent) == 2 and ch.deleted == []


def test_without_a_logged_in_user_nothing_is_adopted(tick, monkeypatch):
    monkeypatch.setattr(presence, "bot", SimpleNamespace(user=None))
    ch = _Channel()
    ch.old(_at(10, 0))
    tick(ch, _at(10, 5))
    assert ch.history_calls == [] and len(ch.sent) == 1


@pytest.mark.parametrize("funnel", [None, {"tickers": 3, "scenarios_found": 1,
                                           "fully_qualifying": 0, "awaiting_confirmation": 0}])
def test_every_healthcheck_text_is_recognised(funnel):
    assert notices.is_healthcheck_text(notices.healthcheck_text("10:00", funnel, 2, 1))


@pytest.mark.parametrize("content", ["", "Healthcheck", "🟢 Active", None,
                                     f"x {notices.HEALTHCHECK_BADGE} **Healthcheck**"])
def test_other_messages_are_not_healthchecks(content):
    assert notices.is_healthcheck_text(content) is False
