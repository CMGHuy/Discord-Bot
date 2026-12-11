"""v263 Part B: StreamWatcher connection behaviour with a fake websocket (V263-16).

The `emitted` fixture lives in tests/marketdata/conftest.py.
"""
import ast
import asyncio
import inspect
import json
import threading
import time

import pytest

from swingbot import config
from swingbot.core.marketdata import stream_watch as sw
from swingbot.core.marketdata.stream_watch import StreamWatcher, Touch, WatchLevel


def frame(*msgs):
    return json.dumps(list(msgs))


CONNECTED = frame({"T": "success", "msg": "connected"})
AUTHED = frame({"T": "success", "msg": "authenticated"})
NANO_TS = "2026-12-03T14:30:00.123456789Z"


class Closed(Exception):
    pass


class FakeConn:
    """Scripted frames: a str is returned, an Exception raised, a callable called then returned."""

    def __init__(self, *frames):
        self.frames, self.sent, self.closed = list(frames), [], False

    async def send(self, text):
        self.sent.append(json.loads(text))

    async def recv(self):
        if not self.frames:
            raise Closed("end of script")
        item = self.frames.pop(0)
        if isinstance(item, Exception):
            raise item
        return item() if callable(item) else item

    async def close(self):
        self.closed = True


class Connector:
    def __init__(self, *conns):
        self.conns, self.urls = list(conns), []

    async def __call__(self, url):
        self.urls.append(url)
        item = self.conns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Sleeps:
    def __init__(self):
        self.calls = []

    async def __call__(self, seconds):
        self.calls.append(seconds)


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


MSFT_STOP = WatchLevel("MSFT", 300.0, "at_or_below", 0, 1.0)
AAPL_ENTRY = WatchLevel("AAPL", 200.0, "at_or_above", 1, 0.5)
NVDA_ENTRY = WatchLevel("NVDA", 150.0, "at_or_above", 1, 3.0)


def _watcher(connect, *, enabled=lambda: True, in_window=lambda: True, clock=None,
             now=None, levels=(MSFT_STOP,), credentials=lambda: ("KEY", "SECRET")):
    w = StreamWatcher(connect=connect, sleep=Sleeps(), clock=clock or Clock(),
                      now_fn=now or Clock(1000.0), enabled=enabled, in_window=in_window,
                      credentials=credentials)
    w.set_levels(list(levels))
    return w


def _run(w, cycles):
    asyncio.run(w.serve(max_cycles=cycles))


def _trade(sym, price, size=100, conds=("@",), ts=NANO_TS):
    return {"T": "t", "S": sym, "p": price, "s": size, "c": list(conds), "t": ts}


def test_auth_then_subscribe_in_priority_order(emitted):
    conn = FakeConn(CONNECTED, AUTHED)
    connect = Connector(conn)
    w = _watcher(connect, levels=[NVDA_ENTRY, AAPL_ENTRY, MSFT_STOP])
    _run(w, 1)
    assert connect.urls == [sw.STREAM_URL]
    assert conn.sent == [{"action": "auth", "key": "KEY", "secret": "SECRET"},
                         {"action": "subscribe", "trades": ["MSFT", "AAPL", "NVDA"]}]
    assert conn.closed
    assert ("stream.up", {"down_s": None, "symbols": 3}) in emitted


def test_one_qualifying_print_at_a_level_is_one_touch(emitted):
    conn = FakeConn(CONNECTED, AUTHED,
                    frame(_trade("MSFT", 299.0, size=50),          # odd lot
                          _trade("MSFT", 298.0, conds=("@", "I")),  # ineligible condition
                          _trade("MSFT", 301.0),                    # above the stop: no touch
                          _trade("MSFT", 299.5, size=200)),         # the touch
                    "not json at all",                              # skipped, stream continues
                    frame(_trade("ZZZZ", 1.0)),                     # no level for this symbol
                    frame({"T": "subscription", "trades": ["MSFT"]}))
    w = _watcher(Connector(conn))
    _run(w, 1)
    assert w.touches.drain() == [Touch("MSFT", 299.5, sw.parse_print_ts(NANO_TS))]


def test_a_print_without_a_usable_timestamp_uses_the_wall_clock(emitted):
    conn = FakeConn(CONNECTED, AUTHED, frame(_trade("MSFT", 299.0, ts="garbage")))
    w = _watcher(Connector(conn), now=Clock(1234.5))
    _run(w, 1)
    assert w.touches.drain() == [Touch("MSFT", 299.0, 1234.5)]


def test_a_stream_error_frame_is_a_failure_and_backs_off(emitted):
    limit = frame({"T": "error", "code": 406, "msg": "connection limit exceeded"})
    conns = [FakeConn(CONNECTED, limit) for _ in range(7)]
    w = _watcher(Connector(*conns))
    _run(w, 7)
    assert w._sleep.calls == [1, 2, 4, 8, 16, 30, 30]
    assert all(c.closed and c.sent == [{"action": "auth", "key": "KEY", "secret": "SECRET"}] for c in conns)
    downs = [f for n, f in emitted if n == "stream.down"]
    assert len(downs) == 1 and "406" in downs[0]["reason"]                 # one event per outage
    assert w.status() == {"connected": False, "down_since": 1000.0, "symbols": [],
                          "dropped": 0, "reconnects": 7}


def test_backoff_resets_after_a_good_session_and_up_reports_the_outage(emitted):
    now = Clock(1000.0)
    good = FakeConn(CONNECTED, AUTHED, Closed("server went away"))

    async def connect(url, _seq=[OSError("refused"), good]):
        item = _seq.pop(0)
        if isinstance(item, Exception):
            raise item
        now.t = 1012.25
        return item

    w = _watcher(connect, now=now)
    _run(w, 2)
    assert w._sleep.calls == [1, 1]
    names = [(n, f) for n, f in emitted]
    assert names[0] == ("stream.down", {"reason": "OSError: refused", "symbols": 0})
    assert names[1] == ("stream.up", {"down_s": 12.25, "symbols": 1})
    assert names[2][0] == "stream.down" and "server went away" in names[2][1]["reason"]
    assert names[2][1]["symbols"] == 1


def test_set_levels_resubscribes_and_unsubscribes(emitted):
    holder = {}

    def swap_levels():
        holder["w"].set_levels([MSFT_STOP, NVDA_ENTRY])
        return frame({"T": "subscription", "trades": ["MSFT", "AAPL"]})

    conn = FakeConn(CONNECTED, AUTHED, swap_levels)
    w = holder["w"] = _watcher(Connector(conn), levels=[MSFT_STOP, AAPL_ENTRY])
    _run(w, 1)
    assert conn.sent[1:] == [{"action": "subscribe", "trades": ["MSFT", "AAPL"]},
                             {"action": "unsubscribe", "trades": ["AAPL"]},
                             {"action": "subscribe", "trades": ["NVDA"]}]


@pytest.mark.parametrize("gate, reason", [("enabled", "disabled"), ("in_window", "session_closed")])
def test_a_closed_gate_disconnects_at_the_next_resync(emitted, gate, reason):
    flag, clock = {"open": True}, Clock(0.0)

    def tick():
        flag["open"], clock.t = False, sw.RESYNC_S + 1      # SIGHUP to off, or 20:00 ET
        return frame({"T": "subscription", "trades": ["MSFT"]})

    conn = FakeConn(CONNECTED, AUTHED, tick, frame(_trade("MSFT", 1.0)))
    connect = Connector(conn)
    w = _watcher(connect, clock=clock, **{gate: lambda: flag["open"]})
    _run(w, 2)
    assert conn.closed and conn.frames, "closed at the resync, before reading on"
    assert emitted[-1] == ("stream.down", {"reason": reason, "symbols": 1})
    assert w._sleep.calls == [sw.RESYNC_S]                  # idle wait, no backoff
    assert len(connect.urls) == 1
    assert w.status()["connected"] is False and w.status()["down_since"] is None


def test_outside_the_session_no_socket_opens(emitted):
    connect = Connector()
    w = _watcher(connect, in_window=lambda: False)
    _run(w, 3)
    assert connect.urls == [] and w._sleep.calls == [sw.RESYNC_S] * 3 and emitted == []


@pytest.mark.parametrize("creds", [("", ""), ("KEY", ""), ("", "SECRET")])
def test_missing_credentials_close_the_gate(emitted, creds):
    connect = Connector()
    w = _watcher(connect, credentials=lambda: creds)
    _run(w, 2)
    assert connect.urls == [] and w._sleep.calls == [sw.RESYNC_S] * 2 and emitted == []


def test_an_error_frame_mid_session_is_a_failure_and_backs_off(emitted):
    conn = FakeConn(CONNECTED, AUTHED, frame({"T": "subscription", "trades": ["MSFT"]}),
                    frame({"T": "error", "code": 500, "msg": "internal error"}),
                    frame(_trade("MSFT", 299.0)))
    w = _watcher(Connector(conn))
    _run(w, 1)
    assert conn.closed and conn.frames, "stopped reading at the error frame"
    downs = [f for n, f in emitted if n == "stream.down"]
    assert downs == [{"reason": "StreamError: 500 internal error", "symbols": 1}]
    assert w._sleep.calls == [sw.BACKOFF_S[0]]
    assert w.touches.drain() == []


def test_a_closed_gate_after_a_failure_ends_the_outage(emitted):
    windows = [True, False, True]
    w = _watcher(Connector(OSError("refused"), OSError("refused again")),
                 in_window=lambda: windows.pop(0))
    _run(w, 2)
    assert w.status()["down_since"] is None             # idle by choice, not an outage
    _run(w, 1)
    downs = [f["reason"] for n, f in emitted if n == "stream.down"]
    assert downs == ["OSError: refused", "OSError: refused again"]   # a new outage, a new event
    assert w._sleep.calls == [sw.BACKOFF_S[0], sw.RESYNC_S, sw.BACKOFF_S[0]]  # backoff reset too
    assert w.status()["down_since"] == 1000.0


def test_no_connection_without_bot_role(monkeypatch, emitted):
    async def no_socket(url):
        raise AssertionError("a test must never open a socket")

    monkeypatch.setattr(sw, "_ws_connect", no_socket)
    monkeypatch.setattr(config, "STREAM_MONITOR", "on")
    monkeypatch.setattr(config, "PROCESS_ROLE", "local")      # dev box with production's .env
    w = StreamWatcher(sleep=Sleeps(), in_window=lambda: True, credentials=lambda: ("K", "S"))
    _run(w, 1)
    assert w._sleep.calls == [sw.RESYNC_S] and emitted == []
    assert sw._enabled_from_config() is False
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    assert sw._enabled_from_config() is True
    monkeypatch.setattr(config, "STREAM_MONITOR", "off")
    assert sw._enabled_from_config() is False


def test_missing_credentials_never_connect(monkeypatch, emitted):
    connect = Connector()
    w = StreamWatcher(connect=connect, sleep=Sleeps(), enabled=lambda: True,
                      in_window=lambda: True, credentials=lambda: ("KEY", ""))
    _run(w, 2)
    assert connect.urls == [] and w._sleep.calls == [sw.RESYNC_S] * 2
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "s")
    assert sw._config_credentials() == ("", "s")


def _wait_for_loop(w):
    deadline = time.monotonic() + 5
    while w._loop is None and time.monotonic() < deadline:
        time.sleep(0.01)
    return w._loop


def test_start_runs_on_its_own_daemon_thread_and_stop_joins():
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.start()
    thread = w._thread
    w.start()                                               # idempotent while alive
    assert w._thread is thread and thread.name == "stream-watch" and thread.daemon
    assert thread is not threading.current_thread()
    assert _wait_for_loop(w) is not None
    w.stop(timeout=5)                                       # cancels the 60 s idle sleep
    assert not thread.is_alive() and w._loop is None


def test_stop_before_start_and_twice_is_harmless():
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.stop(timeout=0.1)
    w.start()
    _wait_for_loop(w)
    w.stop(timeout=5)
    w.stop(timeout=5)
    assert not w._thread.is_alive()


def test_start_after_stop_runs_a_fresh_thread():
    ran = threading.Event()

    async def idle(seconds):
        ran.set()
        await asyncio.sleep(seconds)

    w = StreamWatcher(sleep=idle, enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.start()
    assert ran.wait(5)
    w.stop(timeout=5)
    first = w._thread
    ran.clear()
    w.start()
    assert w._thread is not first
    assert ran.wait(5), "the restarted watcher must run serve, not exit at once"
    w.stop(timeout=5)
    assert not w._thread.is_alive()


class SlowClose(FakeConn):
    """close() blocks, so a stop() lands while _session's finally awaits it."""

    def __init__(self, *frames):
        super().__init__(*frames)
        self.closing = threading.Event()

    async def close(self):
        self.closing.set()
        await asyncio.sleep(30)


class Held(FakeConn):
    """Hands out its frames, then waits on recv until cancelled; flags a subscribe."""

    def __init__(self, *frames):
        super().__init__(*frames)
        self.subscribed = threading.Event()

    async def send(self, text):
        await super().send(text)
        if self.sent[-1].get("action") == "subscribe":
            self.subscribed.set()

    async def recv(self):
        if self.frames:
            return await super().recv()
        await asyncio.sleep(30)


def test_a_stop_during_a_slow_close_resubscribes_on_restart(emitted):
    flag, clock = {"open": True}, Clock(0.0)

    def tick():
        flag["open"], clock.t = False, sw.RESYNC_S + 1      # the gate closes at the resync
        return frame({"T": "subscription", "trades": ["MSFT"]})

    first, second = SlowClose(CONNECTED, AUTHED, tick), Held(CONNECTED, AUTHED)
    w = _watcher(Connector(first, second), clock=clock, in_window=lambda: flag["open"])
    w._sleep = asyncio.sleep
    w.start()
    assert first.closing.wait(5)
    w.stop(timeout=5)                                       # cancel lands inside close()
    assert not w._thread.is_alive()
    assert w.status()["connected"] is False and w.status()["symbols"] == []
    assert ("stream.down", {"reason": "stopped", "symbols": 1}) in emitted
    flag["open"] = True
    w.start()
    try:
        assert second.subscribed.wait(5), "a restart must subscribe again"
    finally:
        w.stop(timeout=5)
    assert {"action": "subscribe", "trades": ["MSFT"]} in second.sent


def test_a_crashing_serve_ends_the_thread_without_raising(monkeypatch, caplog):
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))

    async def boom(**_):
        raise RuntimeError("bug in the watcher")

    monkeypatch.setattr(w, "serve", boom)
    w.start()
    w._thread.join(5)
    assert not w._thread.is_alive()
    assert "stream watcher stopped" in caplog.text


def test_the_watcher_loop_is_not_the_callers_loop():
    seen = {}

    async def caller():
        seen["caller"] = asyncio.get_running_loop()
        w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
        w.start()
        seen["watcher"] = await asyncio.to_thread(_wait_for_loop, w)
        w.stop(timeout=5)

    asyncio.run(caller())
    assert seen["watcher"] is not None and seen["watcher"] is not seen["caller"]


def test_get_watcher_is_one_unstarted_instance(monkeypatch):
    monkeypatch.setattr(sw, "_WATCHER", None)
    first = sw.get_watcher()
    assert sw.get_watcher() is first and first._thread is None


def test_the_watcher_never_imports_trade_state_or_md_loop():
    tree = ast.parse(inspect.getsource(sw))
    mods = [f"{n.module or ''}.{a.name}" for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom) for a in n.names]
    mods += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in mods if any(k in m for k in ("planning", "tracking", "md_loop"))]
