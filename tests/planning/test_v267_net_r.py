"""v267 § 6: the live arm's net R booked once, the fill and exit sessions stamped."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.planning import net_r, plan_manager
from swingbot.core.planning.plan_engine import PlanStatus
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active
from tests.planning.test_plan_manager_ext_entries import SUN, _env, _limit
from tests.planning.test_plan_manager_ext_feed import _bars, _et, _tr

T1, T2 = _et(7, 2, 13), _et(7, 2, 14)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_PER_TRADE", 1.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_RISK_BASIS", 100.0, raising=False)


def _leg(price, fraction=1.0, **kw):
    return {"fraction": fraction, "exit_price": price, "r": 0.0, "reason": "x", **kw}


# --- pure ---------------------------------------------------------------------

def test_planned_risk_is_trigger_to_initial_stop():
    assert net_r.planned_risk(_plan(trigger_price=100.0, stop_loss=95.0)) == 5.0


def test_net_r_uses_planned_risk_and_the_actual_fill():
    plan = _plan(entry_type="limit", entry_price=98.0)
    expected = (110.0 * 0.9995 - 98.0 * 1.0005) / 5.0 - 0.02
    assert net_r.net_r_total(plan, days=1.0, final_leg=_leg(110.0)) == pytest.approx(expected)


def test_tp1_and_runner_are_summed_and_the_final_leg_is_not_counted_twice():
    runner = _leg(104.0, 0.5)
    plan = _plan(entry_price=100.0, legs_realized=[_leg(110.0, 0.5), runner])
    expected = (0.5 * (110.0 * 0.9995 - 100.05) + 0.5 * (104.0 * 0.9995 - 100.05)) / 5.0 - 0.02
    assert net_r.net_r_total(plan, days=1.0, final_leg=runner) == pytest.approx(expected)


def test_quoted_prints_use_their_half_spread_not_the_model():
    plan = _plan(entry_price=100.0, fill_print={"half_spread": 0.02})
    expected = (109.95 - 100.02) / 5.0 - 0.02
    got = net_r.net_r_total(plan, days=1.0, final_leg=_leg(110.0, half_spread=0.05))
    assert got == pytest.approx(expected)


@pytest.mark.parametrize("kw", [dict(entry_price=None), dict(entry_price=100.0, stop_loss=100.0),
                                dict(entry_price=100.0, legs_realized=[_leg(110.0, 0.5)])])
def test_a_trade_that_cannot_be_priced_has_no_net_r(kw):
    assert net_r.net_r_total(_plan(**kw), days=1.0) is None


def test_exit_print_r_is_the_gross_r_of_the_print():
    assert net_r.exit_print_r(_plan(entry_price=100.0), 85.0) == pytest.approx(-3.0)
    short = _plan(direction="bearish", entry_price=100.0, stop_loss=105.0)
    assert net_r.exit_print_r(short, 110.0) == pytest.approx(-2.0)
    assert net_r.exit_print_r(_plan(entry_price=None), 85.0) is None


def test_days_held_run_from_activation():
    plan = _plan(activated_at="2026-12-07T07:14:00+00:00")
    assert plan_manager._held_days(plan, dt.datetime(2026, 12, 9, 7, 14, tzinfo=dt.timezone.utc)) == 2.0
    assert plan_manager._held_days(_plan(), T1) == 0.0


# --- booked by the manager ----------------------------------------------------

def test_an_overnight_gap_through_the_stop_books_its_true_net_r():
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["phase"] == "overnight"
    assert events[0].detail["leg"]["r"] == pytest.approx(-3.0)        # per-leg r as today
    plan = store.get("p1")
    assert plan.exit_session == "overnight"
    assert plan.exit_print_r == pytest.approx(-3.0)
    assert plan.net_r_total == pytest.approx((84.9 - 100.05) / 5.0 - 0.02)


def test_a_bracket_books_both_sessions_and_its_net():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))
    assert _tr(events) == ["filled", "closed"]
    assert [e.detail["phase"] for e in events if e.transition != "near_stop"] == ["overnight"] * 2
    plan = store.get("p1")
    assert (plan.fill_session, plan.exit_session) == ("overnight", "overnight")
    assert plan.exit_print_r == pytest.approx(0.0)
    assert plan.net_r_total == pytest.approx((89.9 - 90.1) / 5.0 - 0.02)


def test_the_phase_is_the_prints_not_the_polls():
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(99.0, _et(7, 19, 58), 98.9, 99.1))
    tape.bars = [_bars((_et(7, 19, 59), 99.0, 99.0, 94.0, 94.5))]
    events = mgr.poll(now=tape.at(94.5, _et(7, 21, 1), 94.4, 94.6))
    assert _tr(events) == ["closed"]
    assert events[0].detail["phase"] == "afterhours"
    assert store.get("p1").exit_session == "afterhours"


def test_a_regular_stop_keeps_todays_leg_and_adds_the_net():
    tape, store, mgr = _env(_active())
    events = mgr.poll(now=tape.at(94.0, _et(7, 9, 31), 93.9, 94.1))
    assert events[0].detail["exit_price"] == 94.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.2)
    plan = store.get("p1")
    assert plan.exit_session == "regular" and plan.status == PlanStatus.CLOSED
    assert plan.net_r_total == pytest.approx((94.0 * 0.9995 - 100.05) / 5.0 - 0.02)


def test_rth_books_today_and_only_adds_the_stamps(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env(_active())
    events = mgr.poll(now=tape.at(94.0, _et(7, 10, 0), 93.9, 94.1))
    assert events[0].detail["exit_price"] == 94.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.2)
    assert store.get("p1").exit_session == "regular"


def test_exit_print_r_is_none_for_an_unknown_direction():
    assert net_r.exit_print_r(_plan(direction="sideways", entry_price=100.0), 85.0) is None


def test_an_unparseable_print_stamp_falls_back_to_the_poll_phase():
    event = plan_manager.PlanEvent("p1", "closed", {"print": {"at": "garbage"}})
    assert plan_manager._event_phase(event, T2) == plan_manager.session_phase(T2)
    assert plan_manager._event_phase(event, T2) == "overnight"


def test_a_naive_activation_reads_as_utc_and_a_future_one_holds_zero_days():
    now = dt.datetime(2026, 12, 9, 7, 14, tzinfo=dt.timezone.utc)
    assert plan_manager._held_days(_plan(activated_at="2026-12-08T07:14:00"), now) == 1.0
    assert plan_manager._held_days(_plan(activated_at="2026-12-10T07:14:00+00:00"), now) == 0.0


@pytest.mark.parametrize("activated, end, days", [
    ("2026-12-07T14:30:00+00:00", "2026-12-09T14:30:00+00:00", 2.0),
    ("2026-12-07T14:30:00", "2026-12-08T02:30:00+00:00", 0.5),      # naive reads as UTC
    ("2026-12-09T14:30:00+00:00", "2026-12-07T14:30:00+00:00", 0.0),  # never negative
    (None, "2026-12-09T14:30:00+00:00", 0.0),
    ("garbage", "2026-12-09T14:30:00+00:00", 0.0),
    ("2026-12-07T14:30:00+00:00", "garbage", 0.0),
])
def test_held_days_run_from_activation_to_a_stamped_end(activated, end, days):
    plan = _active()
    plan.activated_at = activated
    assert net_r.held_days(plan, end) == pytest.approx(days)
