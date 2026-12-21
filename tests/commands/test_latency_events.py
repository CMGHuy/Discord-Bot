"""v261: `alert.posted` from the alert delivery path and `exit.detected` from the
position monitor. v263: signal_to_post_s is "frame analysed -> Discord ack"
(null with no stamp), scan_start_to_post_s the scan-start figure; poll exits
carry source "poll" and a null touch_to_detect_s.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts, loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


# --- alert.posted ------------------------------------------------------------

class _Channel:
    def __init__(self, fail: bool = False):
        self.fail, self.sent = fail, []

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)
        return SimpleNamespace(id=1)


class _View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


PLAN = SimpleNamespace(plan_id="p-1", ticker="AAPL", horizon_key="2w", direction="bullish")


@pytest.fixture
def quiet_post(monkeypatch):
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)


def _post(channel, plan):
    return asyncio.run(alerts._post_alert(channel, "EMBED", None, plan, False, _View))


def test_a_posted_plan_alert_is_one_event_with_the_scan_start_latency(emitted, quiet_post, monkeypatch):
    """v263: the scan-start figure moved to scan_start_to_post_s; with no analysed stamp
    signal_to_post_s is null, never the scan-start value."""
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 42.5)
    monkeypatch.setattr(scan_events, "analysed_at", lambda plan_id: None)
    _post(_Channel(), PLAN)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w",
                                         "direction": "bullish", "signal_to_post_s": None,
                                         "scan_start_to_post_s": 42.5, "clamped": False,
                                         "render_queue_s": None, "render_s": None,
                                         "render_pickle_s": None, "embed_s": None,
                                         "simple_to_full_s": None})]


def test_before_any_scan_the_latency_is_null_not_zero(emitted, quiet_post, monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", None)
    monkeypatch.setattr(scan_events, "analysed_at", lambda plan_id: None)
    _post(_Channel(), PLAN)
    [(_, fields)] = emitted
    assert fields["scan_start_to_post_s"] is None and fields["signal_to_post_s"] is None


def test_a_bearish_plan_keeps_its_direction(emitted, quiet_post):
    _post(_Channel(), SimpleNamespace(plan_id="p-2", ticker="TSLA", horizon_key="3m",
                                      direction="bearish"))
    assert emitted[0][1]["direction"] == "bearish" and emitted[0][1]["horizon"] == "3m"


def test_a_legacy_alert_without_a_plan_emits_nothing(emitted, quiet_post):
    _post(_Channel(), None)
    assert emitted == []


def test_a_failed_send_emits_nothing_and_still_raises(emitted, quiet_post):
    with pytest.raises(RuntimeError, match="discord down"):
        _post(_Channel(fail=True), PLAN)
    assert emitted == []


def test_a_partial_plan_fake_still_emits_a_complete_event(emitted, quiet_post):
    _post(_Channel(), SimpleNamespace(plan_id="p-3", ticker="MSFT"))
    [(_, fields)] = emitted
    assert (fields["ticker"], fields["horizon"], fields["direction"]) == ("MSFT", None, None)


# --- exit.detected -----------------------------------------------------------

@pytest.fixture
def closes(monkeypatch):
    results = {}

    def fake(name):
        def _call(ticker, live):
            out = results.get(name, [])
            if isinstance(out, Exception):
                raise out
            return out
        return _call

    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit", fake("close"))
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout", fake("near_tp"))
    return results


def _exit(ticker, kind):
    return ("exit.detected", {"ticker": ticker, "kind": kind, "touch_to_detect_s": None,
                              "source": "poll"})


def test_stop_and_target_hits_map_from_the_close_status(run_coro, emitted, closes):
    closes["close"] = [{"id": "t1", "status": "loss"}, {"id": "t2", "status": "win"}]
    run_coro(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == [_exit("AAPL", "stop"), _exit("AAPL", "target")]


def test_a_near_tp_timeout_close_is_a_time_exit(run_coro, emitted, closes):
    closes["near_tp"] = [{"id": "t3", "status": "win"}]
    run_coro(loops._check_open_ticker("NVDA", 50.0))
    assert emitted == [_exit("NVDA", "time")]


def test_both_paths_in_one_tick_emit_in_order(run_coro, emitted, closes):
    closes["close"] = [{"id": "t1", "status": "loss"}]
    closes["near_tp"] = [{"id": "t2", "status": "win"}]
    run_coro(loops._check_open_ticker("AAPL", 100.0))
    assert [f["kind"] for _, f in emitted] == ["stop", "time"]


def test_an_unclassifiable_close_status_is_skipped(run_coro, emitted, closes):
    closes["close"] = [{"id": "t1", "status": "cancelled"}, {"id": "t2"}]
    run_coro(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == []


def test_no_close_no_event(run_coro, emitted, closes):
    run_coro(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == []


def test_a_raising_close_emits_nothing(run_coro, emitted, closes):
    closes["close"] = RuntimeError("db gone")
    assert run_coro(loops._check_open_ticker("AAPL", 100.0)) == ([], True)
    assert emitted == []


def test_every_kind_used_is_in_the_catalogue_enum():
    assert set(loops._EXIT_KINDS.values()) | {"time"} <= set(event_catalogue.EXIT_KINDS)


# --- exit.detected from the v2 plan engine -----------------------------------

def _plan_event(plan_id, transition, reason=None):
    from swingbot.core.planning.plan_manager import PlanEvent
    return PlanEvent(plan_id, transition, {"reason": reason} if reason else {})


@pytest.fixture
def plans(monkeypatch):
    from swingbot.core.planning import plan_store
    table = {"p1": SimpleNamespace(ticker="AAPL"), "p2": SimpleNamespace(ticker="NVDA")}
    monkeypatch.setattr(plan_store.PlanStore, "get", lambda self, plan_id, **kw: table.get(plan_id))
    return table


def test_plan_closes_emit_stop_target_and_time(emitted, plans):
    loops._emit_plan_exits([
        _plan_event("p1", "closed", "loss"),
        _plan_event("p2", "closed", "tp1_runner_trail"),
        _plan_event("p2", "closed", "tp1_runner_tp2"),
        _plan_event("p1", "closed", "tp1_runner_progress_stall"),
    ], source="poll")
    assert [f["kind"] for _, f in emitted] == ["stop", "stop", "target", "time"]
    assert [f["ticker"] for _, f in emitted] == ["AAPL", "NVDA", "NVDA", "AAPL"]
    assert {(f["source"], f["touch_to_detect_s"]) for _, f in emitted} == {("poll", None)}


def test_plan_non_close_transitions_and_unknown_plans_emit_nothing(emitted, plans):
    loops._emit_plan_exits([_plan_event("p1", "filled"), _plan_event("p1", "tp1_partial"),
                            _plan_event("gone", "closed", "loss")], source="poll")
    assert emitted == []


def test_plan_exit_emission_never_raises(emitted, monkeypatch):
    from swingbot.core.planning import plan_store

    def boom(self, plan_id, **kw):
        raise RuntimeError("db gone")
    monkeypatch.setattr(plan_store.PlanStore, "get", boom)
    loops._emit_plan_exits([_plan_event("p1", "closed", "loss")], source="poll")
    assert emitted == []


def test_plan_exit_emission_tolerates_non_event_objects(emitted, plans):
    loops._emit_plan_exits(["opened", None, _plan_event("p1", "closed", "loss")], source="poll")
    assert [f["kind"] for _, f in emitted] == ["stop"]
