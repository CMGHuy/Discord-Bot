"""v267 § 4: every extended-hours flip posts a Discord notice from the monitor loop."""
import asyncio
import inspect
import logging

from swingbot.commands.scanning import loops


class _Channel:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)


def test_each_notice_is_one_message_that_notifies(monkeypatch):
    chan = _Channel()
    monkeypatch.setattr(loops, "_ops_channel", lambda: chan)
    asyncio.run(loops._post_ext_notices(["first", "second"]))
    assert [m["content"] for m in chan.sent] == ["first", "second"]
    assert all(not m.get("silent") for m in chan.sent)


def test_no_notices_look_up_no_channel(monkeypatch):
    looked_up = []
    monkeypatch.setattr(loops, "_ops_channel", lambda: looked_up.append(1))
    asyncio.run(loops._post_ext_notices([]))
    assert looked_up == []


def test_without_a_channel_the_notice_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: None)
    with caplog.at_level(logging.ERROR):
        asyncio.run(loops._post_ext_notices(["first"]))
    assert any("no ops channel" in r.getMessage() for r in caplog.records)


def test_a_failing_send_warns_and_keeps_posting(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: _Channel(fail=True))
    with caplog.at_level(logging.WARNING):
        asyncio.run(loops._post_ext_notices(["first", "second"]))
    assert sum("extended-hours notice" in r.getMessage() for r in caplog.records) == 2


def test_the_monitor_posts_the_notices_after_the_exit_failures():
    source = inspect.getsource(loops._publish_monitor_results)
    failures = source.index("await _post_exit_failures(plan_manager.drain_exit_failures())")
    notices = source.index("await _post_ext_notices(await asyncio.to_thread(plan_manager.drain_ext_notices))")
    assert failures < notices
