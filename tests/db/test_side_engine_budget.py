"""v260 B4: the bot checks, once at startup, that every role's side pool
plus the main engines fit in 80 % of Postgres max_connections."""
import asyncio
import logging
import threading

import pytest

from swingbot import config
from swingbot.core.db import engine as engine_mod
from swingbot.core.db import side_engine

SIZES = {"BOT": (2, 3), "ADMIN": (1, 3), "REFRESHER": (1, 1), "WORKER": (1, 1)}


@pytest.fixture
def pool_keys(monkeypatch):
    for key, (size, overflow) in SIZES.items():
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE", size)
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW", overflow)


def _records(caplog, level):
    return [r for r in caplog.records if r.name == side_engine.log.name and r.levelno == level]


def test_main_pool_per_process_is_the_main_engine_maximum():
    assert side_engine.MAIN_POOL_PER_PROCESS == engine_mod._POOL_SIZE + engine_mod._MAX_OVERFLOW == 10


def test_budget_sums_three_main_engines_three_roles_and_the_workers(pool_keys):
    assert side_engine.connection_budget(1) == 30 + (5 + 4 + 2) + 2 * 2   # 45
    assert side_engine.connection_budget(3) == 49


def test_budget_follows_the_role_keys(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_OVERFLOW", 5)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_WORKER_OVERFLOW", 0)
    assert side_engine.connection_budget(1) == 30 + (5 + 6 + 2) + 2 * 1   # 45


def test_over_eighty_percent_warns_once_and_names_the_shared_env(pool_keys, caplog):
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 50, scan_workers=1) is True
    [warning] = _records(caplog, logging.WARNING)
    text = warning.getMessage()
    assert "45" in text and "50" in text and "same .env" in text


def test_under_eighty_percent_stays_quiet(pool_keys, caplog):
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 100, scan_workers=1) is False
    assert _records(caplog, logging.WARNING) == []
    [info] = _records(caplog, logging.INFO)
    assert "45" in info.getMessage() and "same .env" in info.getMessage()


def test_exactly_eighty_percent_is_quiet(pool_keys, monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_REFRESHER_OVERFLOW", 2)
    assert side_engine.connection_budget(2) == 48
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 60, scan_workers=2) is False
    assert _records(caplog, logging.WARNING) == []


def test_a_failing_reader_is_swallowed(pool_keys, caplog):
    def boom():
        raise RuntimeError("database down")
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(boom, scan_workers=1) is False
    assert [r.swallowed_tag for r in caplog.records
            if getattr(r, "swallowed_tag", None)] == ["ops.side_engine_budget"]


@pytest.fixture
def hook(monkeypatch):
    from swingbot import bot_core
    from swingbot.commands import views
    monkeypatch.setattr(views, "register_persistent_views", lambda bot: None)
    calls = []

    def record(reader, *, scan_workers):
        calls.append((reader, scan_workers, threading.current_thread() is threading.main_thread()))
        return False
    monkeypatch.setattr(side_engine, "check_connection_budget", record)
    monkeypatch.setattr(config, "SCAN_WORKERS", 3)
    return bot_core, calls


def test_setup_hook_runs_the_check_off_the_loop_in_the_bot_role(hook, monkeypatch):
    bot_core, calls = hook
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == [(bot_core._show_max_connections, 3, False)]


@pytest.mark.parametrize("role", ["local", "admin", "refresher"])
def test_setup_hook_skips_the_check_outside_the_bot_role(hook, monkeypatch, role):
    bot_core, calls = hook
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == []


def test_setup_hook_skips_the_check_when_no_role_is_defined(hook, monkeypatch):
    bot_core, calls = hook
    monkeypatch.delattr(config, "PROCESS_ROLE", raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == []


def test_show_max_connections_reads_the_server_setting(db_engine, monkeypatch):
    from swingbot import bot_core
    monkeypatch.setattr(engine_mod, "get_engine", lambda: db_engine)
    assert bot_core._show_max_connections() >= 1
