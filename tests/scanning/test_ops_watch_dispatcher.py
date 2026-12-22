"""v276: the dispatcher's ops-watch rules in java mode (spec § Error handling
summary): held rows ping at once, overdue rows warn, each key at most once per
15 minutes; never a crash."""
import asyncio
import datetime as dt
import logging
import threading

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_results, loops, ops_watch
from swingbot.commands.scanning import ops_watch_dispatcher as owd
from swingbot.commands.scanning import plan_event_publisher

NOW = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)
HEALTHY = kafka_results.ConsumerHealth(healthy=True, heartbeat_age_s=2.0, lag=0)
STALLED = kafka_results.ConsumerHealth(healthy=False, heartbeat_age_s=95.0, lag=7)
QUIET = dict(handed_off=0, in_flight=0, held=0, oldest_due_s=None)


def _status(**over):
    return QUIET | over


@pytest.fixture
def watch(monkeypatch):
    state = {"status": _status(), "health": HEALTHY, "posted": [], "channel": True,
             "reads": [], "fail": False}

    class Repo:
        def handoff_status(self, *, now, conn=None):
            state["reads"].append((now, threading.current_thread() is threading.main_thread()))
            return dict(state["status"])

    async def post(embed):
        if state["fail"]:
            raise RuntimeError("discord down")
        if state["channel"]:
            state["posted"].append(embed)
        return state["channel"]

    monkeypatch.setattr(config, "ALERT_DELIVERY", "java", raising=False)
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 300, raising=False)
    monkeypatch.setattr(owd, "notify_queue_repo", lambda: Repo())
    monkeypatch.setattr(kafka_results, "consumer_health", lambda now=None: state["health"])
    monkeypatch.setattr(ops_watch, "_post", post)
    monkeypatch.setattr(owd, "_WARNED", {})
    return state


def _tick(at=NOW):
    return asyncio.run(owd.dispatcher_watch_tick(at))


def test_constants():
    assert owd.WARN_EVERY == dt.timedelta(minutes=15)
    assert owd.OVERDUE_S == 180
    assert owd.dispatcher_watch.seconds == 60


@pytest.mark.parametrize("status, health, expected", [
    (_status(), HEALTHY, []),
    (_status(held=2), STALLED, ["held"]),
    (_status(held=2), HEALTHY, []),                      # a healthy consumer resolves them
    (_status(held=0), STALLED, []),
    (_status(oldest_due_s=180.0), HEALTHY, []),          # more than 180 s, not at
    (_status(oldest_due_s=180.5), HEALTHY, ["overdue"]),
    (_status(held=1, oldest_due_s=400.0), STALLED, ["held", "overdue"]),
])
def test_queue_verdicts(status, health, expected):
    assert owd.queue_verdicts(NOW, status, health) == expected


@pytest.mark.parametrize("mode", ["python", "shadow"])
def test_outside_java_mode_nothing_is_read_or_posted(mode, watch, monkeypatch):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode, raising=False)
    watch["status"], watch["health"] = _status(held=3, oldest_due_s=900.0), STALLED
    assert _tick() == []
    assert (watch["reads"], watch["posted"]) == ([], [])


def test_a_held_row_pings_at_once_then_once_per_15_minutes(watch):
    watch["status"], watch["health"] = _status(handed_off=2, held=2), STALLED
    assert _tick() == ["held"]
    assert _tick(NOW + dt.timedelta(minutes=14, seconds=59)) == []
    assert _tick(NOW + dt.timedelta(minutes=15)) == ["held"]
    assert len(watch["posted"]) == 2
    text = watch["posted"][0].description
    assert text.startswith("2 handed-off alert row(s) wait on the result consumer "
                           "(heartbeat 95 s, lag 7).")
    assert "ALERT_HELD_MAX_S (300 s)" in text


def test_unknown_heartbeat_and_lag_read_n_a(watch):
    watch["status"] = _status(held=1)
    watch["health"] = kafka_results.ConsumerHealth(healthy=False, heartbeat_age_s=None, lag=None)
    assert _tick() == ["held"]
    assert "(heartbeat n/a, lag n/a)" in watch["posted"][0].description


def test_an_overdue_row_warns_with_its_age(watch):
    watch["status"] = _status(handed_off=3, in_flight=1, held=0, oldest_due_s=400.7)
    assert _tick() == ["overdue"]
    assert watch["posted"][0].description == (
        "The oldest due notify_queue row has waited 400 s (limit 180 s). "
        "Handed off 3, in flight 1, held 0.")


def test_each_key_has_its_own_throttle(watch):
    watch["status"], watch["health"] = _status(held=1), STALLED
    assert _tick() == ["held"]
    watch["status"] = _status(held=1, oldest_due_s=200.0)
    assert _tick(NOW + dt.timedelta(minutes=1)) == ["overdue"]


def test_no_ops_channel_records_nothing_so_the_next_tick_retries(watch, caplog):
    watch["status"], watch["health"], watch["channel"] = _status(held=1), STALLED, False
    with caplog.at_level(logging.WARNING, logger=owd.log.name):
        assert _tick() == []
    assert any(r.getMessage() == "dispatcher watch: held verdict but no ops channel "
               "configured; not posted" for r in caplog.records)
    watch["channel"] = True
    assert _tick(NOW + dt.timedelta(seconds=60)) == ["held"]


def test_the_loop_never_raises(watch, caplog):
    watch["status"], watch["health"], watch["fail"] = _status(held=1), STALLED, True
    with caplog.at_level(logging.ERROR, logger=owd.log.name):
        asyncio.run(owd.dispatcher_watch.coro())
    assert any(r.getMessage() == "dispatcher watch tick failed" for r in caplog.records)
    assert owd._WARNED == {}                              # the failed send is retried


def test_the_status_is_read_off_the_event_loop_at_the_tick_instant(watch):
    _tick()
    assert watch["reads"] == [(NOW, False)]


def test_the_watch_is_always_on_and_guarded():
    started = loops._always_on_loops()
    assert started.index(owd.dispatcher_watch) == started.index(
        plan_event_publisher.publish_loop) + 1
    assert started[-2] is loops.tape_feed
    assert getattr(owd.dispatcher_watch._error, "__loop_guard__", False) is True
