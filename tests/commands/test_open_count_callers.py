"""v281: every place that only shows "N open trades" asks for the count alone.

`_CountOnlyLog` fails the test when a caller goes back to `get_stats()`, which reads
the whole trades table. That the two async sites stay off the event loop is pinned
in tests/commands/test_presence_off_loop.py."""
import asyncio
import types

import pytest

from swingbot import config
from swingbot.commands import trades as trades_mod
from swingbot.commands.scanning import loops, presence, runstate
from swingbot.core.scanning import scan_run, short_run


class _CountOnlyLog:
    def __init__(self, count=2):
        self.count, self.calls = count, 0

    def open_count(self):
        self.calls += 1
        return self.count

    def get_stats(self, *args, **kwargs):
        pytest.fail("get_stats() reads the whole trades table for one number")

    def get_trades(self, **kwargs):
        return []                              # /summary lists today's trades itself


class _Reply:
    def __init__(self):
        self.embed = None

    async def defer(self):
        return None

    async def send(self, *args, embed=None, **kwargs):
        self.embed = embed


@pytest.fixture
def channel():
    sent = []

    async def send(message=None, **kwargs):
        sent.append(kwargs["embed"].description if "embed" in kwargs else message)
    return types.SimpleNamespace(send=send, sent=sent)


@pytest.fixture
def count_log(monkeypatch):
    log = _CountOnlyLog()
    for module in (loops, presence, trades_mod, short_run):
        monkeypatch.setattr(module, "trade_log", log)
    return log


@pytest.mark.parametrize("count, warned", [(2, True), (1, False)])
def test_the_base_lane_warning(count, warned):
    log = _CountOnlyLog(count)
    ap = types.SimpleNamespace(trade_log=log, account_cfg={"max_open_positions": 2})
    text = scan_run._open_count_warning(ap)
    assert (text is not None and text.startswith("2 paper trades already open (limit 2)")) is warned
    assert warned or text is None
    assert log.calls == 1


def test_the_short_lane_warning(count_log):
    text = short_run._open_positions_warning({"max_open_positions": 2})
    assert text.startswith("2 paper trades already open (limit 2)")
    assert short_run._open_positions_warning({"max_open_positions": 3}) is None
    assert count_log.calls == 2


def test_the_quiet_tick_healthcheck(monkeypatch, count_log):
    posted = []

    async def capture(channel, text):
        posted.append(text)
    monkeypatch.setattr(presence, "_post_healthcheck", capture)
    asyncio.run(loops._post_quiet_tick(None, "10:05", None))
    assert "2 open trade(s)" in posted[0]
    assert count_log.calls == 1


def test_the_heartbeat_line(monkeypatch, count_log, caplog):
    monkeypatch.setattr(loops, "load_watchlist", lambda: ["AAPL"])
    monkeypatch.setattr(loops, "bot", types.SimpleNamespace(latency=None))
    monkeypatch.setattr(loops, "in_session", lambda: True)
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: False)
    with caplog.at_level("INFO", logger=loops.log.name):
        asyncio.run(loops.heartbeat.coro())
    assert "open_trades=2" in caplog.text
    assert count_log.calls == 1


def test_the_bot_online_post(monkeypatch, count_log, channel):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "123")
    monkeypatch.setattr(loops, "bot", types.SimpleNamespace(get_channel=lambda _id: channel))
    asyncio.run(loops._post_bot_online(77))
    assert "open trades: 2" in channel.sent[0]
    assert count_log.calls == 1


def test_the_presence_text(monkeypatch, count_log):
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: True)
    assert presence._presence_text() == "⏸ Paused · 2 open trades"
    count_log.count = 1
    assert presence._presence_text() == "⏸ Paused · 1 open trade"
    assert count_log.calls == 2


def test_the_session_open_message(monkeypatch, count_log, channel):
    monkeypatch.setattr(presence, "_session_was_active", False)
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._check_session_transition(channel))
    assert len(channel.sent) == 1
    assert count_log.calls == 1


def test_the_summary_command(monkeypatch, count_log):
    seen = []
    monkeypatch.setattr(trades_mod.account_module, "get_daily_summary", lambda: {})
    monkeypatch.setattr(trades_mod, "_summary_embed",
                        lambda today, trades, open_count, acct: seen.append(open_count) or "embed")
    reply = _Reply()
    asyncio.run(trades_mod.handle_summary(reply))
    assert seen == [2] and reply.embed == "embed"
    assert count_log.calls == 1
