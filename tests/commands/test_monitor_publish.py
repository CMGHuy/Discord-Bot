"""v263 Part B: the monitor lock, the shared publisher and plan-exit events (V263-18).

No pytest-asyncio in this repo: coroutines are driven with asyncio.run()."""
import asyncio

import pytest

from swingbot.commands.scanning import loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.planning import plan_manager, stream_levels
from swingbot.core.planning.plan_manager import PlanEvent


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture
def tickers(monkeypatch):
    table = {"p1": "AAPL", "p2": "MSFT", "p3": "NVDA"}
    monkeypatch.setattr(loops, "_plan_ticker", table.get)
    return table


@pytest.fixture
def fresh_lock(monkeypatch):
    # asyncio.Lock binds to the first loop that contends it; each asyncio.run is a new loop.
    lock = asyncio.Lock()
    monkeypatch.setattr(loops, "_MONITOR_LOCK", lock)
    return lock


def _exit(kind, ticker, touch=None, source="poll"):
    return ("exit.detected", {"ticker": ticker, "kind": kind,
                              "touch_to_detect_s": touch, "source": source})


# --- reason -> kind -------------------------------------------------------------

@pytest.mark.parametrize("reason, kind", [
    ("loss", "stop"), ("scratch", "stop"), ("tp1_runner_be", "stop"), ("tp1_runner_trail", "stop"),
    ("tp1", "target"), ("tp1_runner_tp2", "target"), ("gap_target", "target"),
    ("time_exit", "time"), ("stall_exit", "time"), ("tp1_runner_progress_stall", "time"),
    (None, None), ("some_future_reason", None),
])
def test_plan_exit_kind_maps_the_close_reasons(reason, kind):
    assert loops.plan_exit_kind(reason) == kind


def test_the_stop_rows_are_the_managers_stopped_set_and_every_kind_is_catalogued():
    stops = {r for r, k in loops._PLAN_EXIT_KINDS.items() if k == "stop"}
    assert stops == set(plan_manager._STOPPED_REASONS)
    assert set(loops._PLAN_EXIT_KINDS.values()) <= set(event_catalogue.EXIT_KINDS)


# --- plan-exit events -------------------------------------------------------------

def test_poll_exits_report_poll_with_a_null_touch(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"}),
                            PlanEvent("p2", "filled", {"fill_price": 10.0}),
                            PlanEvent("p3", "tp1_partial", {"reason": "tp1", "fraction": 0.5})],
                           source="poll")
    assert emitted == [_exit("stop", "AAPL"), _exit("target", "NVDA")]


def test_a_stream_pass_credits_only_the_touched_symbols(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "tp1_runner_tp2"}),
                            PlanEvent("p2", "closed", {"reason": "loss"})],
                           source="stream", touches={"AAPL": 1000.0}, decided_at=1001.25)
    assert emitted == [_exit("target", "AAPL", 1.25, "stream"), _exit("stop", "MSFT")]


def test_a_stream_source_without_a_decision_time_reports_poll(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"})],
                           source="stream", touches={"AAPL": 1000.0})
    assert emitted == [_exit("stop", "AAPL")]


def test_an_unknown_plan_or_reason_emits_nothing(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("gone", "closed", {"reason": "loss"}),
                            PlanEvent("p1", "closed", {"reason": "some_future_reason"}),
                            PlanEvent("p2", "closed", {})], source="poll")
    assert emitted == []


def test_a_resent_close_notice_emits_nothing(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss", "_resend": True})],
                           source="stream", touches={"AAPL": 1000.0}, decided_at=1001.0)
    assert emitted == []


def test_a_failing_plan_lookup_never_breaks_the_monitor(emitted, monkeypatch):
    def boom(plan_id):
        raise RuntimeError("db down")

    monkeypatch.setattr(loops, "_plan_ticker", boom)
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"})], source="poll")
    assert emitted == []


# --- the publisher -------------------------------------------------------------------

@pytest.fixture
def spies(monkeypatch):
    calls = []

    async def post_events(evts):
        calls.append(("events", [e.plan_id for e in evts]))

    async def post_failures(failures):
        calls.append(("failures", failures))

    async def notify_closed(bot, closed):
        calls.append(("closed", [t["id"] for t in closed]))

    async def refresh():
        calls.append(("presence",))

    monkeypatch.setattr(loops, "_post_plan_events", post_events)
    monkeypatch.setattr(loops, "_post_exit_failures", post_failures)
    monkeypatch.setattr(plan_manager, "drain_exit_failures", lambda: ["f1"])
    monkeypatch.setattr("swingbot.core.scanning.embeds.notify_closed_trades", notify_closed)
    monkeypatch.setattr(loops.presence, "_refresh_presence", refresh)
    monkeypatch.setattr(loops, "_emit_plan_exits", lambda evts, **kw: calls.append(("emit", kw)))
    monkeypatch.setattr(stream_levels, "mark_dirty", lambda: calls.append(("dirty",)))
    return calls


def test_the_publisher_runs_every_step_in_order(spies):
    asyncio.run(loops._publish_monitor_results(
        [{"id": "t1"}], [PlanEvent("p1", "closed", {"reason": "loss"})],
        source="stream", touches={"AAPL": 1.0}, decided_at=2.0))
    assert spies == [("events", ["p1"]), ("failures", ["f1"]),
                     ("emit", {"source": "stream", "touches": {"AAPL": 1.0}, "decided_at": 2.0}),
                     ("closed", ["t1"]), ("presence",), ("dirty",)]


def test_a_quiet_publish_only_drains_the_failures(spies):
    asyncio.run(loops._publish_monitor_results([], [], source="poll"))
    assert spies == [("failures", ["f1"])]


def test_plan_events_with_nothing_closed_still_mark_the_levels_dirty(spies):
    asyncio.run(loops._publish_monitor_results([], [PlanEvent("p1", "be_moved", {})], source="poll"))
    assert spies == [("events", ["p1"]), ("failures", ["f1"]),
                     ("emit", {"source": "poll", "touches": None, "decided_at": None}),
                     ("dirty",)]


def test_a_failing_close_notice_still_marks_the_levels_dirty(spies, monkeypatch):
    async def boom(bot, closed):
        raise RuntimeError("discord down")

    monkeypatch.setattr("swingbot.core.scanning.embeds.notify_closed_trades", boom)
    asyncio.run(loops._publish_monitor_results([{"id": "t1"}], [], source="poll"))
    assert spies == [("failures", ["f1"]), ("presence",), ("dirty",)]


# --- the 60 s tick ----------------------------------------------------------------------

def test_the_tick_runs_under_the_monitor_lock_and_stamps_outside_it(monkeypatch, fresh_lock):
    seen = []

    async def tick(rec):
        seen.append(("tick", fresh_lock.locked()))

    async def stamp(rec):
        seen.append(("stamp", fresh_lock.locked(), rec.outcome))

    monkeypatch.setattr(loops, "_monitor_tick", tick)
    monkeypatch.setattr(loops.monitor_liveness, "stamp_tick", stamp)
    asyncio.run(loops.trade_monitor.coro())
    assert seen == [("tick", True), ("stamp", False, "ok")]


def test_the_manager_tick_leaves_exit_events_to_the_publisher(emitted, tickers, monkeypatch):
    events_out = [PlanEvent("p1", "closed", {"reason": "loss"})]
    monkeypatch.setattr(plan_manager, "run_manager_tick", lambda: events_out)
    assert asyncio.run(loops._run_plan_manager_tick()) == (events_out, False)
    assert emitted == []


def test_the_tick_publishes_with_source_poll(monkeypatch):
    got = {}

    async def publish(closed, plan_events, **kw):
        got.update(closed=closed, events=[e.plan_id for e in plan_events], **kw)

    async def manager_tick():
        return [PlanEvent("p1", "closed", {"reason": "loss"})], False

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(loops, "_publish_monitor_results", publish)
    monkeypatch.setattr(loops.trade_log, "get_trades", lambda status=None, limit=None: [])
    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)
    monkeypatch.setattr(loops, "_record_equity_sample", nothing)
    monkeypatch.setattr(loops, "_retry_notifications", nothing)
    asyncio.run(loops._monitor_tick(loops.monitor_liveness.TickRecord()))
    assert got == {"closed": [], "events": ["p1"], "source": "poll"}
