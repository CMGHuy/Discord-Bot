"""v260 B3: the presence refresh, the session-transition check and the scan
tick read the trade log, the pause flag and the heartbeat file off the event
loop (asyncio.run drives the loop on the main thread; to_thread work runs on
an executor thread)."""
import asyncio
import threading
import types

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import loops as loops_mod
from swingbot.commands.scanning import presence, runstate
from swingbot.core.scanning import engine as scan_engine


def _on_loop() -> bool:
    return threading.current_thread() is threading.main_thread()


class _TradeLog:
    def __init__(self):
        self.on_loop = []

    def get_stats(self):
        self.on_loop.append(_on_loop())
        return {"open": 2}


@pytest.fixture
def stats(monkeypatch):
    rec = _TradeLog()
    monkeypatch.setattr(presence, "trade_log", rec)
    monkeypatch.setattr(loops_mod, "trade_log", rec)
    return rec


@pytest.fixture
def paused_reads(monkeypatch):
    seen = []

    def is_scan_paused():
        seen.append(_on_loop())
        return False
    monkeypatch.setattr(runstate, "is_scan_paused", is_scan_paused)
    return seen


def test_refresh_presence_reads_stats_and_pause_flag_off_the_loop(monkeypatch, stats, paused_reads):
    seen = {}

    async def change_presence(**kwargs):
        seen.update(kwargs)
    monkeypatch.setattr(presence, "bot", types.SimpleNamespace(change_presence=change_presence))
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._refresh_presence())
    assert stats.on_loop == [False]
    assert paused_reads and not any(paused_reads)
    assert seen["status"] == discord.Status.online
    assert "2 open trades" in seen["activity"].name


@pytest.mark.parametrize("paused,active,status", [
    (True, True, discord.Status.dnd),
    (False, False, discord.Status.idle),
    (False, True, discord.Status.online),
])
def test_presence_status_keeps_its_three_states(monkeypatch, paused, active, status):
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: paused)
    monkeypatch.setattr(presence, "in_session", lambda: active)
    assert presence._presence_status() == status


def test_session_transition_reads_stats_off_the_loop(monkeypatch, stats):
    sent = []

    class _Ch:
        async def send(self, message, **kwargs):
            sent.append(message)
    monkeypatch.setattr(presence, "_session_was_active", False)
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._check_session_transition(_Ch()))
    assert stats.on_loop == [False] and len(sent) == 1


def _quiet_tick_env(monkeypatch):
    """The scan tick with a scan that finds nothing, so the healthcheck branch runs."""
    hb, posted = [], []

    async def _noop(*args, **kwargs):
        return []

    raw = types.SimpleNamespace(send=_noop)

    async def fake_run_scan(**kwargs):
        return []

    async def capture_healthcheck(channel, text):
        posted.append(text)

    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "123", raising=False)
    monkeypatch.setattr(loops_mod, "bot", types.SimpleNamespace(get_channel=lambda _id: raw),
                        raising=False)
    monkeypatch.setattr(loops_mod, "in_session", lambda: True, raising=False)
    monkeypatch.setattr(runstate, "_write_heartbeat", lambda: hb.append(_on_loop()))
    monkeypatch.setattr(presence, "_check_session_transition", _noop, raising=False)
    monkeypatch.setattr(presence, "_refresh_presence", _noop, raising=False)
    monkeypatch.setattr(presence, "_post_healthcheck", capture_healthcheck, raising=False)
    monkeypatch.setattr(loops_mod, "_refresh_snapshot_safely", lambda: None, raising=False)
    monkeypatch.setattr(loops_mod, "send_then_short", _noop)
    monkeypatch.setattr(loops_mod, "_post_cooldown_note", _noop)
    monkeypatch.setattr(loops_mod.ops_watch, "check_provider_health", _noop)
    monkeypatch.setattr(loops_mod.ops_watch, "check_stale_frames", _noop)
    monkeypatch.setattr(loops_mod.ops_watch, "check_missing_days", _noop)
    monkeypatch.setattr(loops_mod.book_status, "post_book_status", _noop)
    monkeypatch.setattr(scan_engine, "run_scan", fake_run_scan, raising=False)
    return hb, posted


def test_the_quiet_scan_tick_reads_everything_off_the_loop(monkeypatch, stats, paused_reads):
    hb, posted = _quiet_tick_env(monkeypatch)
    asyncio.run(loops_mod._session_scan_tick())
    assert hb == [False]
    assert paused_reads == [False]
    assert stats.on_loop == [False]
    [text] = posted
    assert "2 open trade(s)" in text


def test_log_not_ready_names_each_shortfall(caplog):
    funnel = {"tickers": 4, "scenarios_found": 3, "fully_qualifying": 1,
              "failed_min_confluence": 1, "failed_min_confidence": 2, "awaiting_confirmation": 1}
    with caplog.at_level("INFO", logger=loops_mod.log.name):
        loops_mod._log_not_ready("10:05", funnel)
    [line] = [r.getMessage() for r in caplog.records if r.name == loops_mod.log.name]
    assert ("1 below min strategies, 2 below min confidence, 1 awaiting confirmation — "
            "nothing new to post") in line


def test_log_not_ready_is_silent_without_a_funnel(caplog):
    with caplog.at_level("INFO", logger=loops_mod.log.name):
        loops_mod._log_not_ready("10:05", None)
    assert [r for r in caplog.records if r.name == loops_mod.log.name] == []
