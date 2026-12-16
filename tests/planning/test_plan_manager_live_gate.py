"""v267 § 5: the PlanManager runs in every v266 live phase; near-stop arms in
every live phase; one session label. Injected clock, no network. 2026-08-27 is
a Thursday (EDT, Berlin = ET + 6 h); 08-28 Friday, 08-29/30 Saturday/Sunday."""
import datetime as dt
import types

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager, rebuild
from swingbot.core.planning.plan_manager import PlanManager, quote_stamp
from swingbot.core.planning.plan_store import PlanStore
from tests.fake_feed import FakePriceFeed
from tests.planning.test_plan_manager_active import _active


def _et(month, day, hh, mm=0):
    return dt.datetime(2026, month, day, hh, mm, tzinfo=US_MARKET_TZ)


OVERNIGHT = _et(8, 27, 2)        # 08:00 Berlin: polled today too
PRE = _et(8, 27, 8)
RTH = _et(8, 27, 12)
AFTER = _et(8, 27, 16, 30)       # 22:30 Berlin: polled today too
LATE_AFTER = _et(8, 27, 19, 30)  # 01:30 Berlin: quiet today
PAUSE = _et(8, 27, 20, 30)
LATE_NIGHT = _et(8, 27, 22)      # overnight dated Friday; 04:00 Berlin: quiet today
FRIDAY_LATE = _et(8, 28, 20, 30)  # the week closed at 20:00
SATURDAY = _et(8, 29, 12)
SUNDAY_EARLY = _et(8, 30, 20, 59)
SUNDAY_OPEN = _et(8, 30, 21)


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "QUIET_HOURS_START_BERLIN", 23)
    monkeypatch.setattr(config, "QUIET_HOURS_END_BERLIN", 8)
    monkeypatch.setattr(config, "PYRAMIDING_ENABLED", False)


def _stepped(monkeypatch, now, price=99.0) -> bool:
    """Whether poll(now) stepped the plan at all -- the gate alone, whatever
    the leg rules (part 4) then do with the price."""
    calls = []
    monkeypatch.setattr(PlanManager, "_step_safely",
                        lambda self, plan, p, when: calls.append(when) or [])
    feed = FakePriceFeed()
    feed.set_series("AAPL", [price])
    store = PlanStore()
    store.add(_active())
    PlanManager(store, feed.get_price).poll(now=now)
    return calls == [now]


# --- the poll gate ----------------------------------------------------------------

@pytest.mark.parametrize("now", [OVERNIGHT, PRE, RTH, AFTER, LATE_AFTER, LATE_NIGHT,
                                 SUNDAY_OPEN])
def test_every_live_phase_steps_the_plans(monkeypatch, now):
    assert _stepped(monkeypatch, now)


@pytest.mark.parametrize("now", [PAUSE, FRIDAY_LATE, SATURDAY, SUNDAY_EARLY])
def test_pause_and_closed_are_dark(monkeypatch, now):
    assert not _stepped(monkeypatch, now)


def test_the_berlin_quiet_window_no_longer_decides_under_23x5(monkeypatch):
    monkeypatch.setattr(config, "QUIET_HOURS_START_BERLIN", 8)   # inverted: quiet all day
    monkeypatch.setattr(config, "QUIET_HOURS_END_BERLIN", 23)
    assert _stepped(monkeypatch, RTH)


@pytest.mark.parametrize("now, stepped", [
    (OVERNIGHT, True), (PRE, True), (RTH, True), (AFTER, True),
    (LATE_AFTER, False), (PAUSE, False), (LATE_NIGHT, False), (SATURDAY, False),
])
def test_rth_model_keeps_the_berlin_quiet_window(monkeypatch, now, stepped):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert _stepped(monkeypatch, now) is stepped


@pytest.mark.parametrize("model", ["23x5", "rth"])
def test_rth_only_off_steps_through_the_pause(monkeypatch, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    assert _stepped(monkeypatch, PAUSE)


# --- near-stop ---------------------------------------------------------------------

def _near(now, price=96.0):
    return PlanManager(PlanStore(), lambda t: 0.0)._near_stop_event(_active(), price, now)


@pytest.mark.parametrize("now", [OVERNIGHT, PRE, AFTER, LATE_NIGHT])
def test_near_stop_arms_in_every_live_phase(now):
    assert [e.transition for e in _near(now)] == ["near_stop"]


@pytest.mark.parametrize("now", [PAUSE, SATURDAY])
def test_near_stop_stays_unarmed_in_pause_and_closed(now):
    assert _near(now) == []


@pytest.mark.parametrize("now", [PRE, AFTER, LATE_NIGHT])
def test_rth_model_keeps_near_stop_regular_only(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert _near(now) == []


def test_the_23x5_near_stop_gate_is_is_market_live(monkeypatch):
    seen = []
    monkeypatch.setattr(plan_manager, "is_market_live", lambda now=None: seen.append(now) or True)
    assert plan_manager._arms_near_stop(PAUSE) is True
    assert seen == [PAUSE]


def test_a_premarket_poll_emits_near_stop():
    feed = FakePriceFeed()
    feed.set_series("AAPL", [96.0])
    store = PlanStore()
    store.add(_active())
    events = PlanManager(store, feed.get_price).poll(now=PRE)
    assert [e.transition for e in events] == ["near_stop"]


# --- one session label ---------------------------------------------------------------

@pytest.mark.parametrize("now, label", [
    (OVERNIGHT, "overnight"), (PRE, "premarket"), (RTH, "regular"),
    (_et(8, 27, 17), "afterhours"), (PAUSE, "pause"), (SATURDAY, "closed"),
])
def test_session_label_is_the_phase_under_23x5(now, label):
    assert session.session_label(now) == label == session.session_phase(now)


@pytest.mark.parametrize("now, label", [
    (OVERNIGHT, "closed"), (PRE, "pre-market"), (RTH, "regular"),
    (_et(8, 27, 17), "after-hours"), (PAUSE, "closed"), (SATURDAY, "closed"),
])
def test_session_label_keeps_todays_words_under_rth(monkeypatch, now, label):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert session.session_label(now) == label


def test_there_is_one_session_label():
    assert rebuild.session_label is session.session_label
    assert not hasattr(plan_manager, "_session_label")


def test_quote_stamp_carries_the_phase():
    at = OVERNIGHT.astimezone(dt.timezone.utc) - dt.timedelta(seconds=3)
    q = QuoteDetail(symbol="AAPL", price=99.0, trade_at=at, bid=None, ask=None,
                    quote_at=None, source="alpaca-iex")
    assert quote_stamp(q, OVERNIGHT)["session"] == "overnight"


# --- the two predicates part 4 builds on ---------------------------------------------

@pytest.mark.parametrize("now, expected", [
    (OVERNIGHT, True), (PRE, True), (RTH, False), (AFTER, True),
    (LATE_NIGHT, True), (PAUSE, False), (SATURDAY, False),
])
def test_ext_phase_is_a_live_phase_other_than_regular(now, expected):
    assert plan_manager.ext_phase(now) is expected


@pytest.mark.parametrize("now", [OVERNIGHT, PRE, AFTER, LATE_NIGHT])
def test_ext_phase_is_never_true_under_rth(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert plan_manager.ext_phase(now) is False


@pytest.mark.parametrize("eligible, expected", [(True, True), (False, False), (None, False)])
def test_resting_model_needs_23x5_and_a_stamped_eligible_plan(eligible, expected):
    assert plan_manager.resting_model(types.SimpleNamespace(ext_eligible=eligible)) is expected


def test_resting_model_reads_a_pre_v267_plan_as_off():
    assert plan_manager.resting_model(types.SimpleNamespace()) is False


def test_resting_model_is_off_under_rth(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert plan_manager.resting_model(types.SimpleNamespace(ext_eligible=True)) is False
