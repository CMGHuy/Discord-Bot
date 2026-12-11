"""v263 Part B: the stream-woken monitor pass (V263-19) and its loop (V263-19b).

No pytest-asyncio in this repo: coroutines are driven with asyncio.run().
No test opens a socket: the watcher is always a fake."""
import asyncio
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.commands.scanning import loops, stream_monitor
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.marketdata.stream_watch import Touch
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

    async def manager_tick():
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

    async def manager_tick():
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
    monkeypatch.setattr(plan_manager, "run_manager_tick", lambda: [])
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 49.0, 1000.0)]))
    assert emitted == []
    assert real_publish == [("failures", [])]                 # nothing changed: levels stay clean


def test_quiet_hours_woken_pass_closes_nothing(real_publish, emitted, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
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
