"""v267 § 1/§ 2: stops and targets booked on an observation outside regular."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import time_exit as te
from swingbot.core.planning.ext_prints import MINUTE_SOURCE, POLL_SOURCE, PrintObs
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_manager import PlanManager, bucket_day
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active

OVERNIGHT = dt.datetime(2026, 12, 7, 2, 14, tzinfo=US_MARKET_TZ)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)


def _obs(price, *, bar_open=None, half_spread=None):
    return PrintObs(price=price, at=OVERNIGHT.isoformat(),
                    source=MINUTE_SOURCE if bar_open is not None else POLL_SOURCE,
                    sampled=bar_open is None, bar_open=bar_open,
                    quote_age_s=None, half_spread=half_spread)


def _mgr(plan):
    store = PlanStore()
    store.add(plan)
    return store, PlanManager(store, lambda ticker: 0.0)


def _feed(store, mgr, obs, now=OVERNIGHT):
    plan = store.get("p1")
    mgr._obs = obs
    try:
        return mgr._step(plan, obs.price, now)
    finally:
        mgr._obs = None


def _partial(**kw):
    plan = _active(tp2=120.0, **kw)
    plan.legs_realized.append({"fraction": 0.5, "exit_price": 110.0, "r": 2.0,
                               "reason": "tp1", "closed_at": "t1"})
    plan.working_stop = 103.0
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1_partial", at="t1")
    return plan


def test_the_feeder_slot_starts_empty():
    assert _mgr(_active())[1]._obs is None


def test_a_bar_that_opened_beyond_the_stop_books_its_open():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(85.0, bar_open=86.0))
    assert [e.transition for e in events] == ["closed"]
    assert events[0].detail["exit_price"] == 86.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-2.8)     # below -1R


def test_a_bar_crossing_from_the_safe_side_books_the_stop():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(94.0, bar_open=96.0))
    assert events[0].detail["exit_price"] == 95.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.0)


def test_polls_above_then_a_print_three_atr_below_book_the_print():
    """poll_stop_fill regression: a safe-side poll does not make the next one continuous."""
    store, mgr = _mgr(_active())
    mgr._last_seen["p1"] = (bucket_day(OVERNIGHT), 99.0)
    events = _feed(store, mgr, _obs(85.0))
    assert events[0].detail["exit_price"] == 85.0
    assert store.get("p1").status == PlanStatus.CLOSED


@pytest.mark.parametrize("price, closes", [(95.004, True), (95.006, False)])
def test_float_noise_within_half_a_tick_counts_as_the_stop(price, closes):
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(price))
    assert ([e.transition for e in events] == ["closed"]) is closes
    if closes:
        assert events[0].detail["exit_price"] == 95.0


def test_a_short_stop_gap_books_the_bar_open():
    plan = _plan(entry_type="market", direction="bearish", trigger_price=100.0,
                 entry_price=100.0, stop_loss=105.0, tp1=90.0)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    store, mgr = _mgr(plan)
    events = _feed(store, mgr, _obs(112.0, bar_open=111.0))
    assert events[0].detail["exit_price"] == 111.0


@pytest.mark.parametrize("price", [110.0, 110.004])
def test_a_resting_target_touch_is_not_a_fill(price):
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _feed(store, mgr, _obs(price))
    assert "tp1_partial" not in [e.transition for e in events]
    assert store.get("p1").legs_realized == []


def test_a_target_print_after_a_safe_side_print_fills_at_the_level():
    store, mgr = _mgr(_active(ext_eligible=True))
    mgr._last_seen["p1"] = (bucket_day(OVERNIGHT), 109.0)
    events = _feed(store, mgr, _obs(110.4))
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 110.0


def test_the_first_target_print_of_the_trade_date_fills_at_the_better_print():
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _feed(store, mgr, _obs(110.4))
    assert events[0].detail["exit_price"] == 110.4


def test_a_non_resting_plan_target_does_not_fill_outside_regular():
    store, mgr = _mgr(_active())                  # ext_eligible None: EXT_ENTRIES=off rules
    events = _feed(store, mgr, _obs(112.0))
    assert "tp1_partial" not in [e.transition for e in events]
    assert store.get("p1").legs_realized == []


def test_the_exit_event_leg_and_plan_carry_the_print():
    store, mgr = _mgr(_active())
    obs = _obs(85.0, half_spread=0.02)
    events = _feed(store, mgr, obs)
    assert events[0].detail["print"] == obs.to_doc()
    assert events[0].detail["leg"]["half_spread"] == 0.02
    assert store.get("p1").exit_print == obs.to_doc()


def test_a_tp1_partial_carries_the_print_but_writes_no_exit_print():
    store, mgr = _mgr(_active(ext_eligible=True))
    obs = _obs(110.4, half_spread=0.03)
    events = _feed(store, mgr, obs)
    assert events[0].detail["print"] == obs.to_doc()
    assert store.get("p1").legs_realized[0]["half_spread"] == 0.03
    assert store.get("p1").exit_print is None


def test_a_tp1_partial_on_a_sampled_print_flags_the_persisted_leg():
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _feed(store, mgr, _obs(110.4))                     # a poll print: sampled
    assert events[0].transition == "tp1_partial"
    assert store.get("p1").legs_realized[0]["sampled"] is True


def test_a_tp1_partial_on_an_observed_bar_leaves_the_leg_unflagged():
    store, mgr = _mgr(_active(ext_eligible=True))
    _feed(store, mgr, _obs(110.4, bar_open=110.2))
    assert "sampled" not in store.get("p1").legs_realized[0]


def test_a_stop_on_a_sampled_print_flags_the_closing_leg():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(85.0))
    assert events[0].detail["leg"]["sampled"] is True


def test_an_unquoted_observation_adds_no_half_spread():
    store, mgr = _mgr(_active())
    events = _feed(store, mgr, _obs(85.0, bar_open=86.0))
    assert "half_spread" not in events[0].detail["leg"]


def test_a_runner_stop_gap_books_the_bar_open():
    store, mgr = _mgr(_partial())
    events = _feed(store, mgr, _obs(100.0, bar_open=101.0))
    assert events[-1].transition == "closed"
    assert events[-1].detail["exit_price"] == 101.0
    assert store.get("p1").exit_print == _obs(100.0, bar_open=101.0).to_doc()


def test_a_runner_tp2_needs_a_print_through_and_fills_at_the_first_print():
    store, mgr = _mgr(_partial(ext_eligible=True))
    assert _feed(store, mgr, _obs(120.0)) == []
    events = _feed(store, mgr, _obs(120.5))
    assert events[-1].detail["reason"] == "tp1_runner_tp2"
    assert events[-1].detail["exit_price"] == 120.5


def test_without_an_observation_the_regular_rules_are_unchanged():
    store, mgr = _mgr(_active(ext_eligible=True))
    noon = dt.datetime(2026, 12, 7, 12, 0, tzinfo=US_MARKET_TZ)
    events = mgr._step(store.get("p1"), 110.0, noon)          # a touch fills TP1 in regular
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 110.0
    assert "print" not in events[0].detail


def test_a_time_exit_of_a_partial_never_books_the_observation():
    """The auction price is the fill: an observation stepped alongside is not its print."""
    store, mgr = _mgr(_partial())
    plan = store.get("p1")
    mgr._obs = _obs(104.0, half_spread=0.02)
    try:
        events = mgr._close_time_exit(plan, te.AuctionClose(106.0, "test", "2026-12-07"))
    finally:
        mgr._obs = None
    assert events[-1].detail["exit_price"] == 106.0
    assert "print" not in events[-1].detail
    assert "half_spread" not in events[-1].detail["leg"]
    assert store.get("p1").exit_print is None


def test_a_regular_runner_stop_after_a_safe_side_print_books_the_print(monkeypatch):
    """rth, no observation: the runner stop keeps booking the polled price."""
    from tests.fake_feed import FakePriceFeed
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    feed = FakePriceFeed()
    feed.set_series("AAPL", [105.0, 102.0])
    store = PlanStore()
    store.add(_partial())
    mgr = PlanManager(store, feed.get_price)
    assert not [e for e in mgr.poll(now=dt.datetime(2026, 12, 7, 9, 35, tzinfo=US_MARKET_TZ))
                if e.transition == "closed"]
    events = mgr.poll(now=dt.datetime(2026, 12, 7, 12, 0, tzinfo=US_MARKET_TZ))
    closed = [e for e in events if e.transition == "closed"]
    assert closed[0].detail["exit_price"] == 102.0
    assert "print" not in closed[0].detail


def _short_resting():
    plan = _plan(entry_type="market", direction="bearish", trigger_price=100.0,
                 entry_price=100.0, stop_loss=105.0, tp1=90.0, ext_eligible=True)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    return plan


def test_a_short_resting_target_touch_is_not_a_fill():
    store, mgr = _mgr(_short_resting())
    events = _feed(store, mgr, _obs(90.0))
    assert "tp1_partial" not in [e.transition for e in events]


def test_a_short_target_print_after_a_safe_side_print_fills_at_the_level():
    store, mgr = _mgr(_short_resting())
    mgr._last_seen["p1"] = (bucket_day(OVERNIGHT), 91.0)
    events = _feed(store, mgr, _obs(89.6))
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 90.0


def test_a_short_first_target_print_of_the_trade_date_fills_at_the_better_print():
    store, mgr = _mgr(_short_resting())
    events = _feed(store, mgr, _obs(89.6))
    assert events[0].detail["exit_price"] == 89.6


@pytest.mark.parametrize("ext_eligible, fills", [(None, False), (True, True)])
def test_overnight_without_an_observation_only_a_resting_target_fills(ext_eligible, fills):
    store, mgr = _mgr(_active(ext_eligible=ext_eligible))
    events = mgr._step(store.get("p1"), 112.0, OVERNIGHT)
    assert ("tp1_partial" in [e.transition for e in events]) is fills


def test_a_safe_side_print_from_the_previous_trade_date_is_not_continuous():
    store, mgr = _mgr(_active(ext_eligible=True))
    mgr._last_seen["p1"] = ("2026-12-04", 109.0)
    events = _feed(store, mgr, _obs(110.4))
    assert events[0].detail["exit_price"] == 110.4


def _held_feed(store, mgr, obs):
    """One observation stepped as the confirming print of a held crossing."""
    mgr._after_hold = True
    try:
        return _feed(store, mgr, obs)
    finally:
        mgr._after_hold = False


def test_a_target_confirmed_after_a_held_print_books_at_the_target_not_the_better_print():
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _held_feed(store, mgr, _obs(110.4))
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 110.0


def test_a_short_target_confirmed_after_a_held_print_books_at_the_target_not_the_better_print():
    store, mgr = _mgr(_short_resting())
    events = _held_feed(store, mgr, _obs(89.6))
    assert [e.transition for e in events] == ["tp1_partial"]
    assert events[0].detail["exit_price"] == 90.0


def test_a_held_target_confirmation_on_a_gapped_minute_open_still_books_the_open():
    store, mgr = _mgr(_active(ext_eligible=True))
    events = _held_feed(store, mgr, _obs(112.0, bar_open=111.0))
    assert events[0].detail["exit_price"] == 111.0


def test_a_short_held_target_confirmation_on_a_gapped_minute_open_books_the_open():
    store, mgr = _mgr(_short_resting())
    events = _held_feed(store, mgr, _obs(88.0, bar_open=89.0))
    assert events[0].detail["exit_price"] == 89.0


def _tightened(**kw):
    plan = _partial(**kw)
    plan.working_stop = 108.0        # was told 103.0: 1.4R past the notify floor
    return plan


def test_a_runner_stop_tightened_overnight_is_told(monkeypatch):
    """The stop rests 23h, so a tightened stop is sent when it moves, not at the open."""
    monkeypatch.setattr(config, "TRAIL_NOTIFY_MIN_R", 0.25, raising=False)
    plan = _tightened(ext_eligible=True)
    store, mgr = _mgr(plan)
    events = mgr._feed_bookkeeping(store.get("p1"), [], False, OVERNIGHT)
    assert [e.transition for e in events] == ["stop_moved"]
    assert events[0].detail["new"] == 108.0


def test_a_plan_that_does_not_rest_is_not_told_overnight(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    plan = _tightened()
    store, mgr = _mgr(plan)
    assert mgr._feed_bookkeeping(store.get("p1"), [], False, OVERNIGHT) == []
