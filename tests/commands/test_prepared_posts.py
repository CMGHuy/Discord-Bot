"""v276: prepared posts, the delivery context and send_post (spec § Python side,
§ Fencing rule 3). No pytest-asyncio here -- coroutines run with asyncio.run()."""
import asyncio
import types

import pytest

from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.infra.silent_channel import silence


class Chan:
    def __init__(self, channel_id=42, message_id=777):
        self.id, self.sent, self._message_id = channel_id, [], message_id

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=self._message_id)


def _post(chan=None, **over):
    fields = dict(role="full", channel=chan or Chan(), channel_id=42,
                  kwargs={"embed": "E", "content": "AAPL long"})
    fields.update(over)
    return pp.PreparedPost(**fields)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(pp.time, "time", lambda: 1234.5)


def test_the_constants():
    assert pp.ROLES == ("mirror", "full", "single")
    assert pp.PHASES == ("single", "simple", "full")
    assert pp.SILENT_FLAG == 4096
    assert pp.delay_banner(7) == "⚠ Delayed 7 min — re-check the entry before placing the order"


def test_the_nonce_is_sha1_of_event_and_role_cut_to_25():
    assert pp.nonce_for("E1", "mirror") == "aa0c34e760b68fe732d58ae59"
    assert pp.nonce_for("E1", "full") == "2c134aab40457a3e23e47459d"
    assert pp.nonce_for("E1", "single") == "5dbb54ac0704ae83056ab9fa2"


@pytest.mark.parametrize("kwargs, wrap, silent", [
    ({"silent": True}, False, True), ({"silent": False}, False, False),
    ({}, False, False), ({"silent": False}, True, True), ({}, True, True)])
def test_silence_is_the_flag_or_the_silenced_channel(kwargs, wrap, silent):
    chan = Chan()
    assert pp.is_silent(_post(silence(chan) if wrap else chan, kwargs=kwargs)) is silent


def test_channel_id_of_reads_an_int_id_only():
    assert pp.channel_id_of(Chan(channel_id=9)) == 9
    assert pp.channel_id_of(silence(Chan(channel_id=9))) == 9
    assert pp.channel_id_of(types.SimpleNamespace()) == 0
    assert pp.channel_id_of(types.SimpleNamespace(id="9")) == 0
    assert pp.channel_id_of(types.SimpleNamespace(id=True)) == 0


def test_outside_a_context_the_kwargs_go_out_as_built(clock):
    chan = Chan()
    sent = asyncio.run(pp.send_post(_post(chan)))
    assert chan.sent == [{"embed": "E", "content": "AAPL long"}]
    assert sent.ref == pp.MessageRef(42, 777) and sent.ref.id == 777
    assert sent.acked_at == 1234.5
    assert pp.current() is None


def test_the_file_is_built_at_send_time_and_never_stored(tmp_path):
    chart = tmp_path / "AAPL_2w.png"
    chart.write_bytes(b"png")
    chan = Chan()
    post = _post(chan, attachment_path=str(chart))
    asyncio.run(pp.send_post(post))
    asyncio.run(pp.send_post(post))                  # a retry gets a fresh File
    assert [sent["file"].filename for sent in chan.sent] == ["AAPL_2w.png"] * 2
    assert chan.sent[0]["file"] is not chan.sent[1]["file"]
    assert "file" not in post.kwargs


@pytest.mark.parametrize("use_nonces", [True, False])
def test_the_nonce_rides_only_when_asked(use_nonces):
    chan = Chan()
    with pp.delivery_context(event_id="E1", use_nonces=use_nonces):
        asyncio.run(pp.send_post(_post(chan)))
    assert chan.sent[0].get("nonce") == (pp.nonce_for("E1", "full") if use_nonces else None)


def test_no_event_id_means_no_nonce():
    chan = Chan()
    with pp.delivery_context(event_id=None, use_nonces=True):
        asyncio.run(pp.send_post(_post(chan)))
    assert "nonce" not in chan.sent[0]


@pytest.mark.parametrize("content, shown", [
    ("AAPL long", "BANNER\nAAPL long"), (None, "BANNER")])
def test_the_banner_is_the_first_content_line(content, shown):
    chan = Chan()
    kwargs = {"embed": "E"} if content is None else {"embed": "E", "content": content}
    post = _post(chan, kwargs=dict(kwargs))
    with pp.delivery_context(event_id="E1", banner="BANNER"):
        asyncio.run(pp.send_post(post))
    assert chan.sent[0]["content"] == shown
    assert "nonce" not in chan.sent[0]
    assert post.kwargs == kwargs                     # the prepared post is not mutated


def test_the_collector_gets_every_sent_in_order_and_the_context_resets(clock):
    collected = []
    with pp.delivery_context(event_id="E1", sent=collected) as ctx:
        assert pp.current() is ctx
        first = asyncio.run(pp.send_post(_post(role="mirror")))
        second = asyncio.run(pp.send_post(_post()))
    assert collected == [first, second]
    assert pp.current() is None


def test_the_context_reaches_a_task_started_inside_it():
    async def inner():
        return pp.current().event_id

    async def outer():
        return await asyncio.wait_for(inner(), timeout=1)

    with pp.delivery_context(event_id="E9"):
        assert asyncio.run(outer()) == "E9"


def test_send_post_never_runs_the_after_hook():
    ran = []

    async def after(ref, acked_at):
        ran.append(ref)

    asyncio.run(pp.send_post(_post(after=after)))
    assert ran == []


@pytest.mark.parametrize("message", [None, types.SimpleNamespace(),
                                     types.SimpleNamespace(id=None), types.SimpleNamespace(id="")])
def test_a_send_without_a_message_id_is_not_success(message):
    chan = Chan()

    async def send(**kwargs):
        return message

    chan.send = send
    collected = []
    with pp.delivery_context(event_id="E1", sent=collected):
        with pytest.raises(RuntimeError, match="missing_message_id"):
            asyncio.run(pp.send_post(_post(chan)))
    assert collected == []
