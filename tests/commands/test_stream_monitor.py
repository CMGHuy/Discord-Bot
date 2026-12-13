"""v263 Part B: the stream-woken monitor pass (V263-19) and its loop (V263-19b).

No pytest-asyncio in this repo: coroutines are driven with asyncio.run().
No test opens a socket: the watcher is always a fake."""
import asyncio
import logging
import math
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.commands.scanning import loops, stream_monitor
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.marketdata.stream_watch import Touch, TouchQueue, WatchLevel
from swingbot.core.planning import plan_manager, stream_levels
from swingbot.core.planning.plan_manager import PlanManager

AT = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    # asyncio.Lock binds to the first loop that contends it; each asyncio.run is a new loop.
    monkeypatch.setattr(loops, "_MONITOR_LOCK", asyncio.Lock())
    monkeypatch.setattr(stream_monitor, "_wall", lambda: 1002.0)


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _quote(symbol, price):
    return QuoteDetail(symbol=symbol, price=price, trade_at=AT, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


OPEN = [{"ticker": "AAPL", "id": "t1", "status": "open", "plan_id": None},
        {"ticker": "MSFT", "id": "t2", "status": "open", "plan_id": "p2"},
        {"ticker": "NVDA", "id": "t3", "status": "open", "plan_id": None}]


@pytest.fixture
def wired(monkeypatch):
    """Every callee of woken_pass recorded; nothing closes unless a test says so."""
    seen = {"quotes": [], "checks": [], "ticks": 0, "published": []}

    def quotes(tickers):
        seen["quotes"].append(list(tickers))
        return {"AAPL": _quote("AAPL", 96.5)}

    async def check(ticker, live, **kw):
        seen["checks"].append((ticker, live, kw))
        return [], False

    async def manager_tick(woken=False):
        seen["ticks"] += 1
        return [], False

    async def publish(closed, plan_events, **kw):
        seen["published"].append((closed, plan_events, kw))

    monkeypatch.setattr(loops.trade_log, "get_trades", lambda status=None, limit=None: OPEN)
    monkeypatch.setattr(plan_manager, "monitor_quotes", quotes)
    monkeypatch.setattr(loops, "_check_open_ticker", check)
    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)
    monkeypatch.setattr(loops, "_publish_monitor_results", publish)
    return seen


# --- debounce ----------------------------------------------------------------------

def test_debounce_keeps_one_pass_per_symbol_per_two_seconds():
    last = {}
    aapl, msft = Touch("AAPL", 94.0, 1000.0), Touch("MSFT", 50.0, 1000.5)
    assert stream_monitor.debounce([aapl, Touch("AAPL", 93.9, 1000.2), msft], last, 100.0) == [aapl, msft]
    assert stream_monitor.debounce([aapl], last, 101.9) == []
    assert stream_monitor.debounce([aapl], last, 102.0) == [aapl]
    assert last == {"AAPL": 102.0, "MSFT": 100.0}


def test_debounce_of_nothing_is_nothing():
    assert stream_monitor.debounce([], {}, 5.0) == []


# --- the woken pass ---------------------------------------------------------------------

def test_a_non_plan_trade_is_checked_on_the_fresh_quote_never_the_print(wired):
    asyncio.run(stream_monitor.woken_pass([Touch("AAPL", 94.0, 1000.0), Touch("AAPL", 93.0, 1000.4),
                                           Touch("MSFT", 50.0, 1001.0)]))
    assert wired["quotes"] == [["AAPL"]]                 # MSFT is plan-linked, NVDA untouched
    assert wired["checks"] == [("AAPL", 96.5, {"source": "stream", "touch_to_detect_s": 2.0})]
    assert wired["ticks"] == 1
    (closed, plan_events, kw), = wired["published"]
    assert closed == [] and plan_events == []
    assert kw == {"source": "stream", "touches": {"AAPL": 1000.0, "MSFT": 1001.0}, "decided_at": 1002.0}


def test_plan_trades_go_only_through_the_manager_tick(wired):
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 50.0, 1000.0)]))
    assert wired["quotes"] == [] and wired["checks"] == []
    assert wired["ticks"] == 1


def test_a_ticker_without_a_usable_quote_is_left_to_the_poll(wired, monkeypatch):
    monkeypatch.setattr(plan_manager, "monitor_quotes",
                        lambda tickers: {"AAPL": _quote("AAPL", None)})
    asyncio.run(stream_monitor.woken_pass([Touch("AAPL", 94.0, 1000.0)]))
    assert wired["checks"] == [] and wired["ticks"] == 1


def test_an_empty_touch_list_does_nothing(wired):
    asyncio.run(stream_monitor.woken_pass([]))
    assert wired == {"quotes": [], "checks": [], "ticks": 0, "published": []}


def test_a_woken_pass_waits_for_a_running_tick(wired, monkeypatch):
    order = []

    async def manager_tick(woken=False):
        order.append("pass")
        return [], False

    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)

    async def scenario():
        await loops._MONITOR_LOCK.acquire()                  # a 60 s tick is running
        task = asyncio.create_task(stream_monitor.woken_pass([Touch("MSFT", 50.0, 1000.0)]))
        for _ in range(5):
            await asyncio.sleep(0)
        order.append("tick done")
        loops._MONITOR_LOCK.release()
        await task

    asyncio.run(scenario())
    assert order == ["tick done", "pass"]


@pytest.fixture
def real_publish(monkeypatch):
    """The real publisher, with Discord and the levels flag recorded."""
    calls = []

    async def failures(items):
        calls.append(("failures", items))

    monkeypatch.setattr(loops, "_post_exit_failures", failures)
    monkeypatch.setattr(plan_manager, "drain_exit_failures", lambda: [])
    monkeypatch.setattr(stream_levels, "mark_dirty", lambda: calls.append(("dirty",)))
    monkeypatch.setattr(loops.trade_log, "get_trades",
                        lambda status=None, limit=None: [OPEN[1]])          # MSFT, plan-linked
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda t, live: pytest.fail("a plan trade never reaches the non-plan close"))
    return calls


def test_a_stale_level_wakes_the_manager_and_closes_nothing(real_publish, emitted, monkeypatch):
    # The watcher still holds the old stop; the manager re-reads its plan and quote, finds no hit.
    monkeypatch.setattr(plan_manager, "run_manager_tick", lambda woken=False: [])
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 49.0, 1000.0)]))
    assert emitted == []
    assert real_publish == [("failures", [])]                 # nothing changed: levels stay clean


def test_quiet_hours_woken_pass_closes_nothing(real_publish, emitted, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    # v267: under 23x5 the overnight phase is live, so quiet hours is an rth rule;
    # rth keeps this test off the wall clock.
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    monkeypatch.setattr(plan_manager, "is_quiet_hours", lambda now=None: True)

    class Untouchable:
        lock_timeout_ms = None    # PlanManager.__init__ sets it (v189 D3.3); construction, not a read

        def __getattr__(self, name):
            pytest.fail(f"quiet hours read the plan store ({name})")

    manager = PlanManager(Untouchable(), lambda t: pytest.fail("quiet hours priced a plan"))
    monkeypatch.setattr(plan_manager, "_MANAGER", manager)
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 49.0, 1000.0)]))
    assert emitted == []
    assert real_publish == [("failures", [])]


# --- _check_open_ticker carries the stream source ---------------------------------------

def test_check_open_ticker_forwards_the_source_to_both_exit_events(emitted, monkeypatch):
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda t, live: [{"id": "t1", "status": "loss"}])
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout",
                        lambda t, live: [{"id": "t9", "status": "win"}])
    closed, errored = asyncio.run(loops._check_open_ticker("AAPL", 96.0, source="stream",
                                                           touch_to_detect_s=1.5))
    assert [t["id"] for t in closed] == ["t1", "t9"] and errored is False
    assert emitted == [
        ("exit.detected", {"ticker": "AAPL", "kind": "stop", "touch_to_detect_s": 1.5, "source": "stream"}),
        ("exit.detected", {"ticker": "AAPL", "kind": "time", "touch_to_detect_s": 1.5, "source": "stream"}),
    ]


# --- V263-19b: the stream_wake loop -------------------------------------------------------

LEVEL = WatchLevel("AAPL", 95.0, "at_or_below", 0, 1.0)


class FakeWatcher:
    def __init__(self, status=None):
        self.started, self.levels, self.touches = 0, [], TouchQueue()
        self._status = status or {"connected": True, "down_since": None, "symbols": [],
                                  "dropped": 0, "reconnects": 0}

    def start(self):
        self.started += 1

    def set_levels(self, levels):
        self.levels.append(list(levels))

    def status(self):
        return dict(self._status)


@pytest.fixture
def loop_env(monkeypatch):
    env = SimpleNamespace(watcher=FakeWatcher(), now=100.0, passes=[], dirty=[True])

    async def woken(touches):
        env.passes.append(list(touches))

    monkeypatch.setattr(config, "STREAM_MONITOR", "on")
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    monkeypatch.setattr(stream_monitor.stream_watch, "get_watcher", lambda: env.watcher)
    monkeypatch.setattr(stream_monitor, "_clock", lambda: env.now)
    monkeypatch.setattr(stream_monitor, "_last_pass", {})
    monkeypatch.setattr(stream_monitor, "_levels_read_at", -math.inf)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    monkeypatch.setattr(stream_monitor, "_read_levels", lambda: [LEVEL])
    monkeypatch.setattr(stream_monitor, "woken_pass", woken)
    monkeypatch.setattr(stream_levels, "take_dirty", lambda: env.dirty.pop(0) if env.dirty else False)
    return env


def _tick():
    asyncio.run(stream_monitor.stream_wake.coro())


def test_one_wake_starts_the_watcher_loads_levels_and_runs_one_debounced_pass(loop_env):
    first = Touch("AAPL", 94.9, 1000.0)
    loop_env.watcher.touches.put(first)
    loop_env.watcher.touches.put(Touch("AAPL", 94.8, 1000.1))
    _tick()
    assert loop_env.watcher.started == 1
    assert loop_env.watcher.levels == [[LEVEL]]
    assert loop_env.passes == [[first]]


def test_levels_are_reread_when_dirty_or_every_60_s(loop_env):
    loop_env.dirty = [True, False, False, True]
    counts = []
    for now in (100.0, 130.0, 160.0, 161.0):
        loop_env.now = now
        _tick()
        counts.append(len(loop_env.watcher.levels))
    assert counts == [1, 1, 2, 3]


def test_a_levels_read_error_keeps_the_previous_set_and_still_runs_the_pass(loop_env, monkeypatch, caplog):
    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(stream_monitor, "_read_levels", boom)
    loop_env.watcher.touches.put(Touch("AAPL", 94.9, 1000.0))
    with caplog.at_level(logging.WARNING):
        _tick()
    assert loop_env.watcher.levels == []
    assert len(loop_env.passes) == 1
    assert any("could not read levels" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("switch, role", [("off", "bot"), ("on", "local"), ("on", "admin")])
def test_nothing_runs_unless_on_in_the_bot_container(loop_env, monkeypatch, switch, role):
    monkeypatch.setattr(config, "STREAM_MONITOR", switch)
    monkeypatch.setattr(config, "PROCESS_ROLE", role)
    monkeypatch.setattr(stream_monitor.stream_watch, "get_watcher",
                        lambda: pytest.fail("the watcher was touched while inactive"))
    _tick()
    assert loop_env.passes == []


def test_a_raising_pass_never_stops_the_loop(loop_env, monkeypatch, caplog):
    async def boom(touches):
        raise RuntimeError("store down")

    monkeypatch.setattr(stream_monitor, "woken_pass", boom)
    with caplog.at_level(logging.WARNING):
        _tick()                                             # returns: the loop survives
    assert any("woken pass failed" in r.getMessage() for r in caplog.records)


# --- the down notice -----------------------------------------------------------------------

class Chan:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


def test_the_down_notice_fires_once_per_outage_after_five_minutes(monkeypatch):
    chan = Chan()
    monkeypatch.setattr(loops, "_ops_channel", lambda: chan)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    down = {"connected": False, "down_since": 1000.0, "symbols": [], "dropped": 0, "reconnects": 4}
    asyncio.run(stream_monitor._notice_if_down(down, 1299.0))
    assert chan.sent == []
    asyncio.run(stream_monitor._notice_if_down(down, 1300.0))
    assert chan.sent == ["Stream monitor down for 5 min (4 failed connects); "
                         "the 60 s poll covers every symbol."]
    asyncio.run(stream_monitor._notice_if_down(down, 1900.0))
    assert len(chan.sent) == 1                               # same outage: no second notice
    asyncio.run(stream_monitor._notice_if_down({**down, "down_since": 2000.0}, 2301.0))
    assert len(chan.sent) == 2                               # a new outage notices again
    asyncio.run(stream_monitor._notice_if_down({**down, "down_since": None}, 9999.0))
    assert len(chan.sent) == 2                               # up, or closed by plan (20:00 ET, off)


def test_without_an_ops_channel_the_outage_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: None)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    with caplog.at_level(logging.ERROR):
        asyncio.run(stream_monitor._notice_if_down(
            {"connected": False, "down_since": 1000.0, "symbols": [], "dropped": 0, "reconnects": 1},
            1400.0))
    assert any("no ops channel" in r.getMessage() for r in caplog.records)


# --- levels for the watcher -----------------------------------------------------------------

def _levels(n_open, pending):
    return ([WatchLevel(f"O{i}", 10.0, "at_or_below", 0, math.inf) for i in range(n_open)]
            + [WatchLevel(s, 10.0, "at_or_above", 1, math.inf) for s in pending])


def test_read_levels_prices_pending_entries_only_over_the_cap(monkeypatch):
    calls, asked = [], []

    def current(prices=None):
        calls.append(prices)
        return _levels(29, ["P2", "P1"])

    def quotes(tickers):
        asked.append(list(tickers))
        return {"P1": _quote("P1", 9.0), "P2": _quote("P2", None)}

    monkeypatch.setattr(stream_levels, "current_levels", current)
    monkeypatch.setattr(plan_manager, "monitor_quotes", quotes)
    stream_monitor._read_levels()
    assert asked == [["P1", "P2"]]
    assert calls == [None, {"P1": 9.0}]


def test_read_levels_at_the_cap_fetches_no_quote(monkeypatch):
    calls = []

    def current(prices=None):
        calls.append(prices)
        return _levels(29, ["P1"])

    monkeypatch.setattr(stream_levels, "current_levels", current)
    monkeypatch.setattr(plan_manager, "monitor_quotes", lambda t: pytest.fail("priced under the cap"))
    assert stream_monitor._read_levels() == _levels(29, ["P1"])
    assert calls == [None]


def test_the_wake_loop_is_always_on_and_ticks_every_second():
    assert loops._always_on_loops()[-1] is stream_monitor.stream_wake
    assert stream_monitor.stream_wake.seconds == 1


# --- branch review 4: a woken pass tells the manager it was woken ------------------

def test_the_woken_pass_runs_the_manager_tick_as_woken(wired, monkeypatch):
    seen = []

    async def manager_tick(**kwargs):
        seen.append(kwargs)
        return [], False

    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 50.0, 1000.0)]))
    assert seen == [{"woken": True}]


def test_the_manager_tick_forwards_woken_and_the_poll_keeps_todays_call(monkeypatch):
    calls = []
    monkeypatch.setattr(plan_manager, "run_manager_tick", lambda **kw: calls.append(kw) or [])
    assert asyncio.run(loops._run_plan_manager_tick(woken=True)) == ([], False)
    assert asyncio.run(loops._run_plan_manager_tick()) == ([], False)
    assert calls == [{"woken": True}, {}]


def test_run_manager_tick_hands_woken_to_the_poll(monkeypatch):
    calls = []
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(plan_manager, "_manager",
                        lambda: SimpleNamespace(poll=lambda **kw: calls.append(kw) or []))
    plan_manager.run_manager_tick(woken=True)
    plan_manager.run_manager_tick()
    assert calls == [{"woken": True}, {}]                # the 60 s tick: today's call
