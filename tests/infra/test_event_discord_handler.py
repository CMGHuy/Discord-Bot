"""v261: discord.py's 429 warning becomes one `ratelimit.hit` event (service discord).

Pinned to discord.py 2.7.1. A discord.py upgrade must re-check the warning text
this parses (discord/http.py, `_log.warning(... 'responded with 429' ...)`):
test_the_parsed_text_is_still_in_discord_py fails first when it changes."""
import datetime as dt
import inspect
import json
import logging

import discord
import discord.http
import pytest

from swingbot import bot_core, config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.event_handlers import (DiscordRateLimitHandler, ErrorEventHandler,
                                                 install_event_handlers, uninstall_event_handlers)

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
RETRY = "We are being rate limited. %s %s responded with 429. Retrying in %.2f seconds."
TOO_LONG = ("We are being rate limited. %s %s responded with 429. "
            "Timeout of %.2f was too long, erroring instead.")
DISCORD_LOG = logging.getLogger("discord.http")
URL = "https://discord.com/api/v10/channels/1234567890123456789/messages"

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

@pytest.fixture
def handler(monkeypatch):
    h = DiscordRateLimitHandler()
    DISCORD_LOG.addHandler(h)
    monkeypatch.setattr(DISCORD_LOG, "propagate", False)
    yield h
    DISCORD_LOG.removeHandler(h)

@pytest.fixture
def clean_handlers(restore_root_logging):
    yield restore_root_logging
    uninstall_event_handlers()

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def _marked(logger, cls):
    return [h for h in logger.handlers if isinstance(h, cls) and getattr(h, "_swingbot_events", False)]

def test_discord_py_is_the_pinned_version():
    assert discord.__version__ == "2.7.1", "re-check the 429 warning text this handler parses"

def test_the_parsed_text_is_still_in_discord_py():
    source = inspect.getsource(discord.http)
    assert RETRY in source and "Timeout of %.2f was too long, erroring instead." in source
    assert discord.http._log.name == "discord.http"

def test_a_429_warning_becomes_one_ratelimit_event(edir, handler):
    DISCORD_LOG.warning(RETRY, "POST", URL, 1.25)
    [line] = _lines(edir)
    assert (line["event"], line["service"], line["endpoint"], line["retry_after_s"]) == (
        "ratelimit.hit", "discord", "POST /channels/{id}/messages", 1.25)

def test_the_erroring_variant_counts_too(edir, handler):
    DISCORD_LOG.warning(TOO_LONG, "PATCH", URL + "/1234567890123456780", 75.0)
    assert _lines(edir)[0]["endpoint"] == "PATCH /channels/{id}/messages/{id}"

def test_the_query_string_is_dropped_and_short_numbers_kept(edir, handler):
    DISCORD_LOG.warning(RETRY, "GET", "https://discord.com/api/v10/guilds/42/members?limit=50", 0.5)
    assert _lines(edir)[0]["endpoint"] == "GET /guilds/42/members"

def test_the_global_follow_up_and_other_warnings_are_not_counted(edir, handler):
    DISCORD_LOG.warning("Global rate limit has been hit. Retrying in %.2f seconds.", 3.0)
    DISCORD_LOG.warning("Shard ID %s has stopped responding to the gateway.", 0)
    assert _lines(edir) == []

def test_a_malformed_429_record_is_swallowed(edir, handler):
    # pytest adds its capture handlers to this logger at call time and they would
    # re-raise the unformattable record: isolate ours for the two calls.
    saved, DISCORD_LOG.handlers = DISCORD_LOG.handlers, [handler]
    try:
        DISCORD_LOG.warning(RETRY, "POST", URL, "soon")    # getMessage() raises inside the handler: swallowed
        DISCORD_LOG.warning("We are being rate limited. responded with 429.")   # no args: parser returns None
    finally:
        DISCORD_LOG.handlers = saved
    assert _lines(edir) == []

def test_a_failing_emit_never_reaches_discord_py(edir, handler, monkeypatch):
    def broken(name, **fields):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(events, "emit", broken)
    DISCORD_LOG.warning(RETRY, "POST", URL, 1.0)        # must not raise
    assert swallowed_mod.snapshot()["infra.event_handlers.discord"]["count"] == 1

def test_install_is_idempotent_and_uninstall_removes_only_ours(clean_handlers):
    other = logging.NullHandler()
    DISCORD_LOG.addHandler(other)
    try:
        install_event_handlers()
        install_event_handlers()
        assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
        assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1
        uninstall_event_handlers()
        assert _marked(logging.getLogger(), ErrorEventHandler) == []
        assert _marked(DISCORD_LOG, DiscordRateLimitHandler) == []
        assert other in DISCORD_LOG.handlers
    finally:
        DISCORD_LOG.removeHandler(other)

def test_bot_logging_installs_the_event_handlers(tmp_path, monkeypatch, clean_handlers):
    monkeypatch.setattr(config, "LOG_FILE", str(tmp_path / "bot.log"))
    bot_core.configure_bot_logging()
    bot_core.configure_bot_logging()
    assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
    assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1

def test_admin_logging_installs_the_event_handlers(tmp_path, monkeypatch, clean_handlers):
    import admin_ui
    monkeypatch.setattr(config, "ADMIN_LOG_FILE", str(tmp_path / "admin.log"))
    admin_ui.setup_logging()
    assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
    assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1
