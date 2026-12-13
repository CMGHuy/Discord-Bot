"""v267 § 3: the EXT_LOSS_STREAK brake -- bookkeeping on every close, a notice on every flip."""
from __future__ import annotations

import logging

import pytest

from swingbot import config
from swingbot.core.edge import ext_brake
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import EXT_ON_TEXT, PlanEvent, PlanManager
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active
from tests.planning.test_plan_manager_ext_entries import _env
from tests.planning.test_plan_manager_ext_feed import _et, _tr

T1, T2, REG = _et(7, 2, 13), _et(7, 2, 14), _et(7, 9, 31)
REASON = "4 consecutive outside-regular stop-outs"
TRIP = (f"Extended-hours entries OFF for new plans: {REASON} (last: AAPL plan `p1`). "
        "Plans already resting keep their order line; every stop still rests 23h. "
        "Clear the brake on the Risk page.")


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")


@pytest.fixture
def brake(monkeypatch):
    """record_exit and brake_state doubles: `calls` collects the flags, `state` is served."""
    calls, state = [], {"on": False, "reason": None, "at": None, "streak": 0, "tripped": False}

    def record_exit(*, outside_regular_stop):
        calls.append(outside_regular_stop)
        return dict(state)

    monkeypatch.setattr(ext_brake, "record_exit", record_exit)
    monkeypatch.setattr(ext_brake, "brake_state",
                        lambda: {k: state[k] for k in ("on", "reason", "at", "streak")})
    return calls, state


def _stop_out_overnight(mgr, tape):
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    return mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))


def test_an_overnight_stop_out_counts_toward_the_streak(brake):
    calls, _ = brake
    tape, store, mgr = _env(_active())
    assert _tr(_stop_out_overnight(mgr, tape)) == ["closed"]
    assert calls == [True]


def test_a_regular_stop_out_resets_the_streak(brake):
    calls, _ = brake
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(94.0, REG, 93.9, 94.1))
    assert calls == [False]


def test_rth_writes_no_brake(brake, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    calls, _ = brake
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(94.0, _et(7, 10, 0), 93.9, 94.1))
    assert calls == []
    assert mgr.take_ext_notices() == []


@pytest.mark.parametrize("reason, session, expected", [
    ("loss", "overnight", True), ("loss", "premarket", True), ("loss", "afterhours", True),
    ("loss", "regular", False), ("scratch", "overnight", False),
    ("tp1_runner_stop", "overnight", False), ("loss", None, False),
])
def test_only_a_protective_stop_outside_regular_counts(reason, session, expected):
    plan = _plan(exit_session=session)
    event = PlanEvent("p1", "closed", {"reason": reason})
    assert plan_manager._outside_regular_stop(plan, event) is expected


def test_the_trip_queues_one_notice_and_the_watcher_does_not_repeat_it(brake):
    _, state = brake
    state.update(on=True, reason=REASON, streak=4, tripped=True)
    tape, store, mgr = _env(_active())
    _stop_out_overnight(mgr, tape)
    assert mgr.take_ext_notices() == [TRIP]
    assert mgr.take_ext_notices() == []


def test_a_failed_brake_write_never_breaks_the_poll(brake, monkeypatch, caplog):
    def boom(*, outside_regular_stop):
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "record_exit", boom)
    tape, store, mgr = _env(_active())
    with caplog.at_level(logging.WARNING):
        assert _tr(_stop_out_overnight(mgr, tape)) == ["closed"]
    assert any("extended-hours brake not updated" in r.getMessage() for r in caplog.records)


def test_a_manual_flip_posts_one_notice_each_way(brake, monkeypatch):
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []                       # the first call records the state
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert mgr.take_ext_notices() == [
        "Extended-hours entries OFF for new plans (EXT_ENTRIES=off). "
        "Plans already resting keep their order line; every stop still rests 23h."]
    assert mgr.take_ext_notices() == []
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    assert mgr.take_ext_notices() == [EXT_ON_TEXT]


def test_the_admin_clear_posts_the_on_notice(brake):
    _, state = brake
    state.update(on=True, reason=REASON)
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []
    state.update(on=False, reason=None)
    assert mgr.take_ext_notices() == [EXT_ON_TEXT]


def test_a_brake_found_on_without_a_trip_posts_the_off_notice(brake):
    _, state = brake
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []
    state.update(on=True, reason=REASON)
    assert mgr.take_ext_notices() == [
        f"Extended-hours entries OFF for new plans (brake: {REASON}). "
        "Plans already resting keep their order line; every stop still rests 23h."]


def test_an_unreadable_brake_posts_nothing(brake, monkeypatch):
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []

    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "brake_state", boom)
    assert mgr.take_ext_notices() == []


def test_drain_before_the_first_tick_is_empty(monkeypatch):
    monkeypatch.setattr(plan_manager, "_MANAGER", None)
    assert plan_manager.drain_ext_notices() == []
