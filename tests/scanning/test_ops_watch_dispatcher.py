"""v276: the dispatcher's ops-watch rules in java mode (spec § Error handling
summary): held rows ping at once, overdue rows warn, each key at most once per
15 minutes; never a crash."""
import asyncio
import datetime as dt
import http.client
import http.server
import io
import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_results, loops, ops_watch
from swingbot.commands.scanning import ops_watch_dispatcher as owd
from swingbot.commands.scanning import plan_event_publisher

NOW = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)
HEALTHY = kafka_results.ConsumerHealth(healthy=True, heartbeat_age_s=2.0, lag=0)
STALLED = kafka_results.ConsumerHealth(healthy=False, heartbeat_age_s=95.0, lag=7)
QUIET = dict(handed_off=0, in_flight=0, held=0, oldest_due_s=None)
OK_BODY = {"window_minutes": 5, "from": "2026-12-16T14:55:00Z", "to": "2026-12-16T15:00:00Z",
           "started_at": "2026-12-16T09:00:00Z", "counts": {"delivered": 40},
           "p95_ms": 900, "p99_ms": 2100, "by_role": {}}


def _status(**over):
    return QUIET | over


@pytest.fixture
def watch(monkeypatch):
    state = {"status": _status(), "health": HEALTHY, "posted": [], "channel": True,
             "reads": [], "fail": False, "stats": None, "stats_threads": []}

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

    def fetch(*args, **kwargs):
        state["stats_threads"].append(threading.current_thread() is threading.main_thread())
        return state["stats"] or owd.StatsReading(200, dict(OK_BODY))

    monkeypatch.setattr(owd, "fetch_stats", fetch)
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


def _reading(status=200, **over):
    return owd.StatsReading(status, OK_BODY | over)


def test_stats_constants():
    assert owd.STATS_URL == "http://alert-dispatcher:8080/stats/delivery?minutes=5"
    assert (owd.SLOW_HOP_MS, owd.START_GRACE_S) == (5000, 120)


@pytest.mark.parametrize("reading, expected", [
    (owd.StatsReading(None, None), "unreachable"),
    (_reading(), None),
    (_reading(counts={"delivered": 3, "rejected": 1}), "rejected"),
    (_reading(p95_ms=5000), None),                                   # more than, not at
    (_reading(p95_ms=5001), "slow_hop"),
    (_reading(p95_ms=9000, counts={"rejected": 2}), "rejected"),     # rejected outranks latency
    (_reading(p95_ms=None, p99_ms=None, counts={}), None),           # an empty window is quiet
    (owd.StatsReading(200, None), "unreachable"),
    (owd.StatsReading(503, {"status": "unavailable",
                            "started_at": "2026-12-16T14:58:01+00:00"}), None),   # 119 s
    (owd.StatsReading(503, {"status": "unavailable",
                            "started_at": "2026-12-16T14:58:00+00:00"}), "unreachable"),
    (owd.StatsReading(503, None), "unreachable"),
    (owd.StatsReading(500, {}), "unreachable"),
    (owd.StatsReading(404, None), "unreachable"),
])
def test_stats_verdict(reading, expected):
    assert owd.stats_verdict(NOW, reading) == expected


def test_an_unreachable_endpoint_warns_once_per_15_minutes(watch):
    watch["stats"] = owd.StatsReading(None, None)
    assert _tick() == ["unreachable"]
    assert _tick(NOW + dt.timedelta(minutes=5)) == []
    assert _tick(NOW + dt.timedelta(minutes=15)) == ["unreachable"]
    assert watch["posted"][0].description.startswith(f"GET {owd.STATS_URL} answered nothing.")


def test_a_503_inside_the_start_grace_is_ignored(watch):
    watch["stats"] = owd.StatsReading(503, {"status": "unavailable",
                                            "started_at": "2026-12-16T14:59:00+00:00"})
    assert _tick() == []
    assert _tick(NOW + dt.timedelta(minutes=2)) == ["unreachable"]
    assert "answered 503." in watch["posted"][0].description


def test_rejected_and_slow_hop_warnings_carry_their_numbers(watch):
    watch["stats"] = _reading(counts={"rejected": 2})
    assert _tick() == ["rejected"]
    assert watch["posted"][-1].description.startswith(
        "2 envelope(s) rejected and dead-lettered in the last 5 min;")
    watch["stats"] = _reading(p95_ms=6400, p99_ms=9100)
    assert _tick(NOW + dt.timedelta(minutes=1)) == ["slow_hop"]
    assert watch["posted"][-1].description == (
        "Hand-off to Discord ack p95 6400 ms over the last 5 min (limit 5000 ms); p99 9100 ms.")


def test_queue_and_stats_keys_post_in_one_tick(watch):
    watch["status"], watch["health"] = _status(held=1), STALLED
    watch["stats"] = owd.StatsReading(None, None)
    assert _tick() == ["held", "unreachable"]


def test_stats_are_fetched_off_the_event_loop_and_only_in_java_mode(watch, monkeypatch):
    _tick()
    assert watch["stats_threads"] == [False]
    monkeypatch.setattr(config, "ALERT_DELIVERY", "shadow", raising=False)
    _tick(NOW + dt.timedelta(minutes=1))
    assert watch["stats_threads"] == [False]


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):
        status, body, delay = self.routes[self.path]
        time.sleep(delay)
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_fetch_stats_reads_200_503_and_a_non_json_body(server):
    _Handler.routes = {"/ok": (200, json.dumps(OK_BODY).encode(), 0),
                       "/busy": (503, b'{"status": "unavailable", "started_at": "x"}', 0),
                       "/html": (500, b"<html>oops</html>", 0)}
    assert owd.fetch_stats(f"{server}/ok") == owd.StatsReading(200, OK_BODY)
    assert owd.fetch_stats(f"{server}/busy") == owd.StatsReading(
        503, {"status": "unavailable", "started_at": "x"})
    assert owd.fetch_stats(f"{server}/html") == owd.StatsReading(500, None)


def test_fetch_stats_times_out_to_no_answer(server):
    _Handler.routes = {"/slow": (200, b"{}", 1.0)}
    assert owd.fetch_stats(f"{server}/slow", timeout_s=0.2) == owd.StatsReading(None, None)


def test_fetch_stats_on_a_closed_port_is_no_answer():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert owd.fetch_stats(f"http://127.0.0.1:{port}/stats", timeout_s=1.0) == owd.StatsReading(
        None, None)


def test_fetch_stats_on_a_garbled_http_answer_is_no_answer(monkeypatch):
    def garbled(url, timeout):
        raise http.client.BadStatusLine("junk")

    monkeypatch.setattr(urllib.request, "urlopen", garbled)
    assert owd.fetch_stats("http://x/stats") == owd.StatsReading(None, None)


@pytest.mark.parametrize("error", [OSError("reset"), http.client.IncompleteRead(b"{")])
def test_fetch_stats_keeps_the_status_when_the_error_body_cannot_be_read(monkeypatch, error):
    class Broken(io.BytesIO):
        def read(self, *args):
            raise error

    def refused(url, timeout):
        raise urllib.error.HTTPError(url, 503, "busy", {}, Broken())

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    assert owd.fetch_stats("http://x/stats") == owd.StatsReading(503, None)
