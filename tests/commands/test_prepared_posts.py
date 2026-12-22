"""v276: prepared posts, the delivery context and send_post (spec § Python side,
§ Fencing rule 3). No pytest-asyncio here -- coroutines run with asyncio.run()."""
import asyncio
import logging
import types

import pytest

from swingbot.commands.scanning import alerts, prepared_posts as pp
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


# --- the alerts.py halves (V276-9b) ----------------------------------------------

@pytest.fixture
def hooks(monkeypatch):
    calls = []
    monkeypatch.setattr(alerts, "log_posted", lambda embed, ticker, channel: calls.append(
        ("log_posted", embed, ticker)))
    monkeypatch.setattr(alerts, "record_feed_post", lambda embed, ticker: calls.append(
        ("feed", embed, ticker)))
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, **kw: calls.append(
        ("emit", kw)))
    monkeypatch.setattr(alerts.cooldown, "record", lambda plan, outcome: calls.append(
        ("cooldown", outcome)))
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed, **kw})
    monkeypatch.setattr(alerts, "bot", types.SimpleNamespace(
        add_view=lambda view, *, message_id=None: calls.append(("bind", message_id))),
        raising=False)
    return calls


class View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id = plan_id


PLAN = types.SimpleNamespace(plan_id="p-AAPL", ticker="AAPL", horizon_key="2w",
                             direction="bullish")


@pytest.mark.parametrize("channel, embed", [(None, "M"), (Chan(), None), (Chan(), "")])
def test_no_mirror_is_prepared_without_a_channel_or_an_embed(channel, embed):
    assert alerts.prepare_mirror(channel, embed, PLAN) is None


def test_preparing_sends_nothing_and_runs_no_hook(hooks):
    chan, simple = Chan(), Chan(channel_id=9)
    mirror = alerts.prepare_mirror(simple, "M", None)
    full = alerts.prepare_alert_post(chan, "F", "/charts/AAPL_2w.png", PLAN, True, View,
                                     record_post=True, analysed_at=1000.0)
    assert (mirror.role, mirror.channel_id, pp.is_silent(mirror)) == ("mirror", 9, False)
    assert (full.role, full.channel_id, pp.is_silent(full)) == ("full", 42, True)
    assert full.attachment_path == "/charts/AAPL_2w.png"
    assert isinstance(full.kwargs["view"], View) and "file" not in full.kwargs
    assert chan.sent == simple.sent == [] and hooks == []


def test_a_plan_less_alert_has_no_view_and_no_chart(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", "", None, False, View)
    assert "view" not in post.kwargs and post.attachment_path is None


def test_an_unmirrored_post_on_the_trades_channel_is_still_silent(hooks):
    post = alerts.prepare_alert_post(silence(Chan()), "F", None, PLAN, False, View)
    assert post.kwargs["silent"] is False and pp.is_silent(post) is True


def test_the_mirror_hooks_run_after_the_send(hooks):
    post = alerts.prepare_mirror(Chan(), "M", PLAN)
    asyncio.run(post.after(pp.MessageRef(9, 5), 1234.5))
    assert hooks == [("log_posted", "M", "AAPL"), ("feed", "M", "AAPL")]


def test_the_full_hooks_run_in_todays_order_with_the_ack_time(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View, record_post=True,
                                     analysed_at=1000.0)
    asyncio.run(post.after(pp.MessageRef(42, 777), 1234.5))
    assert hooks == [("log_posted", "F", "AAPL"),
                     ("emit", {"analysed_at": 1000.0, "acked_at": 1234.5}),
                     ("bind", 777), ("cooldown", "posted")]


def test_stages_reach_the_emitter_only_when_given(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View,
                                     stages={"fallback": False})
    asyncio.run(post.after(pp.MessageRef(42, 777), 1.0))
    assert ("emit", {"analysed_at": None, "acked_at": 1.0,
                     "stages": {"fallback": False}}) in hooks


def test_a_failed_bind_never_fails_the_landed_post(hooks, monkeypatch, caplog):
    def refuse(view, *, message_id=None):
        raise TypeError("not a View")

    monkeypatch.setattr(alerts.bot, "add_view", refuse)
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View, record_post=True)
    with caplog.at_level(logging.WARNING):
        asyncio.run(post.after(pp.MessageRef(42, 777), 1.0))
    assert hooks[-1] == ("cooldown", "posted")
    assert any("not bound" in record.getMessage() for record in caplog.records)


def test_post_alert_returns_the_ref_and_runs_the_hooks_once(hooks):
    chan = Chan()
    ref = asyncio.run(alerts._post_alert(chan, "F", None, PLAN, False, View))
    assert ref == pp.MessageRef(42, 777) and ref.id == 777
    assert [name for name, *_ in hooks] == ["log_posted", "emit", "bind"]
    assert chan.sent[0]["silent"] is False and "nonce" not in chan.sent[0]


def test_the_python_path_feeds_the_shadow_collector(hooks):
    simple, main, collected = Chan(channel_id=9, message_id=5), Chan(), []
    with pp.delivery_context(event_id="E1", sent=collected):
        asyncio.run(alerts._deliver_alert(
            main, ("F", None, PLAN, "M"), simple_channel=simple, firehose_channel=None,
            firehose_id="", route_by_confidence=False, apply_cooldown=False))
    assert [(s.post.role, s.ref) for s in collected] == [
        ("mirror", pp.MessageRef(9, 5)), ("full", pp.MessageRef(42, 777))]


def test_signal_to_post_runs_to_the_discord_ack(monkeypatch):
    emitted = []
    monkeypatch.setattr(alerts.events, "emit", lambda name, **fields: emitted.append(fields))
    monkeypatch.setattr(alerts.scan_events, "seconds_since_scan_start", lambda now=None: 1.0)
    monkeypatch.setattr(alerts.time, "time", lambda: 9999.0)
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0, acked_at=1004.5)
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert [fields["signal_to_post_s"] for fields in emitted] == [4.5, 8999.0]
