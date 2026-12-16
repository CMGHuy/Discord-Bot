"""v267 § 1/§ 3: entry legs outside regular -- resting limit, outlook stop entry, bracket."""
from __future__ import annotations

import pytest

from swingbot import config
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_manager import PlanManager
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.tracking.origin import NEXT_SESSION
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_ext_feed import _Tape, _bars, _et, _tr

SUN = _et(6, 21, 1)                          # the week opens: overnight, trade date Monday
T1, T2 = _et(7, 2, 13), _et(7, 2, 14)
REG = _et(7, 9, 31)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _limit(**kw):
    base = dict(entry_type="limit", trigger_price=100.0, stop_loss=95.0, tp1=110.0,
                created_at="2026-12-04", ext_eligible=True,
                stop_ceiling_pct=10.0)        # the cap never interferes unless a test asks
    base.update(kw)
    return _plan(**base)


def _outlook(**kw):
    base = dict(entry_type="stop_entry", origin=NEXT_SESSION, valid_session="2026-12-07")
    base.update(kw)
    return _limit(**base)


def _env(plan):
    tape, store = _Tape(), PlanStore()
    store.add(plan)
    return tape, store, PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                                    minute_bars_fn=tape.minute_bars)


@pytest.mark.parametrize("price", [100.0, 99.996])
def test_an_entry_limit_touch_is_not_a_fill(price):
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    assert _tr(mgr.poll(now=tape.at(price, T2, price - 0.1, price + 0.1))) == []
    assert store.get("p1").status == PlanStatus.PENDING


def test_a_print_through_the_limit_after_a_safe_side_print_fills_at_the_limit():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    events = mgr.poll(now=tape.at(99.8, T2, 99.7, 99.9))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0
    assert store.get("p1").fill_print == events[0].detail["print"]
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_the_first_print_after_the_weekend_gap_fills_at_the_better_print():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(98.0, SUN, 97.9, 98.1))
    assert events[0].detail["entry_price"] == 98.0


def test_a_minute_bar_dipping_through_the_entry_and_recovering_fills_it():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.3, T1, 100.2, 100.4))
    tape.bars = [_bars((_et(7, 2, 13, 30), 100.2, 100.4, 99.95, 100.3))]
    events = mgr.poll(now=tape.at(100.3, T2, 100.2, 100.4))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0
    assert events[0].detail["print"]["sampled"] is False


def test_bracket_gap_through_entry_and_stop_fills_then_stops():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))
    assert _tr(events) == ["filled", "closed"]
    assert events[0].detail["entry_price"] == 90.0
    assert events[1].detail["exit_price"] == 90.0
    assert events[1].detail["leg"]["r"] == pytest.approx(0.0)
    assert store.get("p1").status == PlanStatus.CLOSED


def test_bracket_bar_opening_above_the_stop_books_the_stop():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.5, T1, 100.4, 100.6))
    tape.bars = [_bars((_et(7, 2, 13, 30), 98.0, 98.0, 94.6, 94.8))]
    events = mgr.poll(now=tape.at(94.8, T2, 94.7, 94.9))
    assert _tr(events) == ["filled", "closed"]
    assert events[0].detail["entry_price"] == 98.0           # the bar opened below the limit
    assert events[1].detail["exit_price"] == 95.0
    assert events[1].detail["leg"]["r"] == pytest.approx(-1.0)


def test_the_bracket_under_ext_entries_off_follows_todays_cancel():
    tape, store, mgr = _env(_limit(ext_eligible=False))
    assert _tr(mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))) == []
    assert _tr(mgr.poll(now=tape.at(90.0, REG, 89.9, 90.1))) == ["cancelled_gap_through_stop"]


def test_a_pre_v267_limit_plan_waits_for_regular_then_fills_at_the_limit():
    tape, store, mgr = _env(_limit(ext_eligible=None))
    assert _tr(mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(99.0, REG, 98.9, 99.1))
    assert events[0].detail["entry_price"] == 100.0
    assert "print" not in events[0].detail


def test_inside_regular_a_resting_limit_keeps_todays_fill_at_the_limit():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(98.0, REG, 97.9, 98.1))
    assert events[0].detail["entry_price"] == 100.0
    assert store.get("p1").fill_print is None


def test_an_outlook_stop_entry_rests_from_issue():
    tape, store, mgr = _env(_outlook())
    assert _tr(mgr.poll(now=tape.at(99.5, T1, 99.4, 99.6))) == []
    events = mgr.poll(now=tape.at(100.4, T2, 100.3, 100.5))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.4          # sampled print, never better


def test_an_outlook_stop_entry_without_quotes_fills_on_the_second_print():
    tape, store, mgr = _env(_outlook())
    assert _tr(mgr.poll(now=tape.at(100.3, T1))) == []
    events = mgr.poll(now=tape.at(100.5, T2))
    assert events[0].detail["entry_price"] == 100.5


def test_a_non_outlook_stop_entry_waits_for_regular():
    tape, store, mgr = _env(_limit(entry_type="stop_entry"))
    assert _tr(mgr.poll(now=tape.at(100.4, T2, 100.3, 100.5))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(100.4, REG, 100.3, 100.5))
    assert events[0].detail["entry_price"] == 100.4


def test_a_waiting_market_plan_keeps_its_v192_path():
    plan = _plan(entry_type="market", source="confluence", created_at="2026-12-04",
                 waits_next_open=True, ext_eligible=True)
    tape, store, mgr = _env(plan)
    for now in (T1, T2):
        assert _tr(mgr.poll(now=tape.at(101.0, now, 100.9, 101.1))) == []
    assert tape.calls == []
    assert store.get("p1").status == PlanStatus.PENDING


def test_the_rth_model_keeps_todays_entry_rules(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env(_limit())
    # 22:30 Berlin: still afterhours, outside the 23-8 quiet hours
    events = mgr.poll(now=tape.at(99.0, _et(7, 16, 30), 98.9, 99.1))
    assert events[0].detail["entry_price"] == 100.0
    assert "print" not in events[0].detail


def test_a_resting_fill_above_the_stop_still_takes_the_risk_cap():
    tape, store, mgr = _env(_limit(stop_ceiling_pct=3.0))   # 100 -> 95 plans a 5% loss
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    assert _tr(mgr.poll(now=tape.at(99.8, T2, 99.7, 99.9))) == ["cancelled_risk_cap"]
    assert store.get("p1").status == PlanStatus.CANCELLED


def _short(**kw):
    base = dict(direction="bearish", stop_loss=105.0, tp1=90.0)
    base.update(kw)
    return base


def test_a_bearish_print_through_the_sell_limit_fills_at_the_limit():
    tape, store, mgr = _env(_limit(**_short()))
    mgr.poll(now=tape.at(99.8, T1, 99.7, 99.9))
    events = mgr.poll(now=tape.at(100.2, T2, 100.1, 100.3))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0


def test_a_bearish_sell_limit_touch_is_not_a_fill():
    tape, store, mgr = _env(_limit(**_short()))
    mgr.poll(now=tape.at(99.8, T1, 99.7, 99.9))
    assert _tr(mgr.poll(now=tape.at(100.0, T2, 99.9, 100.1))) == []
    assert store.get("p1").status == PlanStatus.PENDING


def test_a_bearish_gap_above_the_sell_limit_fills_at_the_better_print():
    tape, store, mgr = _env(_limit(**_short()))
    events = mgr.poll(now=tape.at(102.0, SUN, 101.9, 102.1))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 102.0


def test_a_bearish_outlook_stop_entry_fills_no_better_than_its_trigger():
    tape, store, mgr = _env(_outlook(**_short()))
    assert _tr(mgr.poll(now=tape.at(100.5, T1, 100.4, 100.6))) == []
    events = mgr.poll(now=tape.at(99.6, T2, 99.5, 99.7))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 99.6


def test_a_bearish_sell_limit_touched_then_traded_through_fills_at_the_limit():
    tape, store, mgr = _env(_limit(**_short()))
    mgr.poll(now=tape.at(99.8, T1, 99.7, 99.9))
    assert _tr(mgr.poll(now=tape.at(100.0, T2, 99.9, 100.1))) == []     # a touch
    events = mgr.poll(now=tape.at(100.2, _et(7, 2, 15), 100.1, 100.3))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0          # watched up to it: no gap


T3 = _et(7, 2, 15)


def test_a_buy_limit_confirmed_after_a_held_print_books_at_the_limit_not_the_better_print():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1))                   # no quote: crossings need two prints
    assert _tr(mgr.poll(now=tape.at(99.5, T2))) == []  # first print through: held
    events = mgr.poll(now=tape.at(99.0, T3))           # confirming print
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0    # no improvement from the 99.0 print


def test_a_sell_limit_confirmed_after_a_held_print_books_at_the_limit_not_the_better_print():
    tape, store, mgr = _env(_limit(**_short()))
    mgr.poll(now=tape.at(99.8, T1))
    assert _tr(mgr.poll(now=tape.at(100.5, T2))) == []
    events = mgr.poll(now=tape.at(101.0, T3))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0


def test_a_quoted_print_through_the_limit_after_a_safe_side_print_is_unchanged():
    tape, store, mgr = _env(_limit())
    mgr.poll(now=tape.at(100.2, T1, 100.1, 100.3))
    events = mgr.poll(now=tape.at(99.5, T2, 99.4, 99.6))     # accepted at once: not held
    assert events[0].detail["entry_price"] == 100.0
