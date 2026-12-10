"""v261 § Retention: the bot keeps the newest 10 weekday files by the date in
the name, at startup and whenever the New York date changes."""
import asyncio
import datetime as dt
import os

import pytest

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod

UTC = dt.timezone.utc

def _weekdays(start, n):
    day, out = start, []
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day += dt.timedelta(days=1)
    return out

def _touch(directory, days):
    for day in days:
        (directory / events.file_name(day)).write_text("{}\n", encoding="utf-8")

def _names(directory):
    return sorted(p.name for p in directory.iterdir())

@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(events, "_last_prune_day", None)
    swallowed_mod.reset()
    yield
    swallowed_mod.reset()

def test_twelve_weekday_files_keep_the_newest_ten(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 12)
    _touch(tmp_path, days)
    deleted = events.prune(str(tmp_path))
    assert sorted(os.path.basename(p) for p in deleted) == [events.file_name(d) for d in days[:2]]
    assert _names(tmp_path) == [events.file_name(d) for d in days[2:]]

def test_the_eleventh_file_removes_the_oldest(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 11)
    _touch(tmp_path, days)
    assert [os.path.basename(p) for p in events.prune(str(tmp_path))] == [events.file_name(days[0])]

def test_ten_or_fewer_files_delete_nothing(tmp_path):
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 10))
    assert events.prune(str(tmp_path)) == []
    assert len(_names(tmp_path)) == 10

def test_the_filename_date_decides_never_the_mtime(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 11)
    _touch(tmp_path, days)
    oldest = tmp_path / events.file_name(days[0])
    future = dt.datetime(2030, 1, 1).timestamp()
    os.utime(oldest, (future, future))                    # newest mtime, oldest name
    events.prune(str(tmp_path))
    assert not oldest.exists()

def test_files_off_the_exact_pattern_are_never_touched(tmp_path):
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 12))
    strays = ["events-2026-11-02.jsonl.bak", "notes.txt", "events-latest.jsonl",
              "events-2026-11-2.jsonl", "old-events-2026-11-03.jsonl"]
    for name in strays:
        (tmp_path / name).write_text("x", encoding="utf-8")
    events.prune(str(tmp_path))
    assert set(strays) <= set(_names(tmp_path))
    assert len([n for n in _names(tmp_path) if events.FILE_RE.match(n)]) == 10

def test_a_missing_directory_prunes_nothing(tmp_path):
    assert events.prune(str(tmp_path / "absent")) == []

def test_a_file_that_cannot_be_deleted_is_swallowed_and_the_rest_go(tmp_path, monkeypatch):
    days = _weekdays(dt.date(2026, 11, 16), 12)
    _touch(tmp_path, days)
    stuck = str(tmp_path / events.file_name(days[0]))
    real_remove = os.remove

    def remove(path):
        if path == stuck:
            raise PermissionError(13, "Permission denied")
        real_remove(path)

    monkeypatch.setattr(events.os, "remove", remove)
    deleted = events.prune(str(tmp_path))
    assert [os.path.basename(p) for p in deleted] == [events.file_name(days[1])]
    assert swallowed_mod.snapshot()["infra.events.prune"]["count"] == 1

def test_the_trigger_prunes_once_per_new_york_date(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path))
    seen = []
    monkeypatch.setattr(events, "prune", lambda d, keep_weekdays=10: seen.append(d) or [])
    calls = [dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC),    # Wed 10:00 NY -- first call prunes
             dt.datetime(2026, 12, 2, 20, 0, tzinfo=UTC),    # same NY day
             dt.datetime(2026, 12, 3, 3, 0, tzinfo=UTC),     # Wed 22:00 NY, Thu in UTC
             dt.datetime(2026, 12, 3, 15, 0, tzinfo=UTC)]    # Thu -- new NY day
    assert [events.prune_if_new_day(now=t) for t in calls] == [True, False, False, True]
    assert seen == [str(tmp_path), str(tmp_path)]

def test_the_trigger_reads_the_injected_clock(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path))
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC))
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 11))
    assert events.prune_if_new_day() is True
    assert len(_names(tmp_path)) == 10

def test_the_trigger_never_raises(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("listdir exploded")
    monkeypatch.setattr(events, "prune", broken)
    assert events.prune_if_new_day(now=dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC)) is False
    assert swallowed_mod.snapshot()["infra.events.prune_if_new_day"]["count"] == 1

def test_bot_startup_prunes(monkeypatch):
    from swingbot import bot_core
    from swingbot.commands import views
    calls = []
    monkeypatch.setattr(views, "register_persistent_views", lambda bot: None)
    monkeypatch.setattr(events, "prune_if_new_day", lambda now=None: calls.append(now) or True)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == [None]

def test_every_scan_tick_checks_the_date_even_when_paused(monkeypatch):
    from swingbot.commands.scanning import loops, presence, runstate
    calls = []

    async def _noop(*args, **kwargs):
        pass

    monkeypatch.setattr(presence, "_refresh_presence", _noop, raising=False)
    monkeypatch.setattr(runstate, "_write_heartbeat", lambda: None, raising=False)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "", raising=False)
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: True, raising=False)
    monkeypatch.setattr(events, "prune_if_new_day", lambda now=None: calls.append(now) or False)
    asyncio.run(loops._session_scan_tick())
    assert calls == [None]
