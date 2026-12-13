"""v267 § 4: validity on trade dates -- the 20:00 New York end, the window open at issue."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from swingbot import config
from swingbot.admin.api_v1 import live
from swingbot.commands import views
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import plan_manager, session_expiry
from swingbot.core.planning.plan_engine import PlanStatus
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_ext_entries import _env, _outlook
from tests.planning.test_plan_manager_ext_feed import _bars, _et, _tr

UTC = dt.timezone.utc
MON = dt.date(2026, 12, 7)
FRI_1930 = "2026-12-05T00:30:00+00:00"            # Friday 2026-12-04 19:30 ET
END = "2026-12-07T20:00:00-05:00"


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


@pytest.fixture
def rth(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")


# --- the end of a trade date ---------------------------------------------------

@pytest.mark.parametrize("day", [MON, dt.date(2026, 11, 27)])     # a full day and a half-day
def test_one_session_ends_at_2000_new_york(day):
    assert session_expiry.trade_date_end(day) == dt.datetime.combine(
        day, dt.time(20, 0), tzinfo=US_MARKET_TZ)


@pytest.mark.parametrize("day, close", [(MON, dt.time(16, 0)), (dt.date(2026, 11, 27), dt.time(13, 0))])
def test_under_rth_it_ends_at_the_official_close(rth, day, close):
    assert session_expiry.trade_date_end(day) == dt.datetime.combine(day, close, tzinfo=US_MARKET_TZ)


def test_the_admin_expiry_is_2000_new_york_in_utc():
    assert live._session_expiry("2026-12-07") == dt.datetime(2026, 12, 8, 1, 0, tzinfo=UTC)


def test_the_admin_expiry_under_rth_is_the_close(rth):
    assert live._session_expiry("2026-12-07") == dt.datetime(2026, 12, 7, 21, 0, tzinfo=UTC)


# --- session counts on trade dates ---------------------------------------------

@pytest.mark.parametrize("stamp, day", [
    ("2026-12-04", dt.date(2026, 12, 4)),                      # date-only
    ("2026-12-04T00:00:00+00:00", dt.date(2026, 12, 4)),       # a stored date-only stamp
    ("2026-12-03T15:00:00+00:00", dt.date(2026, 12, 3)),       # Thursday 10:00 ET, regular
    ("2026-12-03T23:30:00-05:00", dt.date(2026, 12, 4)),       # Thursday 21:30 ET, overnight
    ("2026-12-05T01:30:00+00:00", dt.date(2026, 12, 4)),       # Friday 20:30 ET, week closed
])
def test_a_stamp_belongs_to_its_trade_date(stamp, day):
    assert session_expiry.issue_trade_date(stamp) == day


def test_under_rth_the_stamp_keeps_its_date_prefix(rth):
    assert session_expiry.issue_trade_date("2026-12-03T23:30:00-05:00") == dt.date(2026, 12, 3)


def test_sunday_night_is_already_mondays_trade_date():
    assert session_expiry.today_trade_date(_et(6, 21, 30)) == MON


def test_sunday_night_under_rth_is_sunday(rth):
    assert session_expiry.today_trade_date(_et(6, 21, 30)) == dt.date(2026, 12, 6)


def test_sessions_left_counts_from_the_issue_trade_date():
    plan = _plan(created_at="2026-12-03T23:30:00-05:00", expiry_bars=5)
    assert views._sessions_left(plan, _et(4, 10, 0)) == 5        # issued in Friday's trade date


def test_sessions_left_under_rth_is_unchanged(rth):
    plan = _plan(created_at="2026-12-03T23:30:00-05:00", expiry_bars=5)
    assert views._sessions_left(plan, _et(4, 10, 0)) == 4        # Friday spent, as today


def _daily_dec(monkeypatch):
    index = pd.DatetimeIndex(["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"])
    frame = pd.DataFrame({"Close": [1.0] * 5}, index=index)
    monkeypatch.setattr(plan_manager, "_manager_daily", lambda ticker: frame)


def test_the_live_bar_count_counts_sessions_after_the_issue_trade_date(monkeypatch):
    _daily_dec(monkeypatch)
    assert plan_manager._bars_since("AAPL", "2026-12-03T23:30:00-05:00") == 2   # Mon, Tue


def test_the_live_bar_count_under_rth_is_unchanged(monkeypatch, rth):
    _daily_dec(monkeypatch)
    assert plan_manager._bars_since("AAPL", "2026-12-03T23:30:00-05:00") == 3   # Fri, Mon, Tue


# --- the window of a resting plan ----------------------------------------------

def test_a_friday_1930_plan_is_still_resting_at_sunday_2100():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(99.5, _et(6, 21, 1), 99.4, 99.6))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(100.4, _et(6, 21, 2), 100.3, 100.5))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.4


def test_the_window_ends_at_2000_new_york_on_d():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(99.5, _et(7, 19, 58), 99.4, 99.6))) == []
    events = mgr.poll(now=tape.at(99.5, _et(7, 21, 1), 99.4, 99.6))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == END
    plan = store.get("p1")
    assert plan.status == PlanStatus.CANCELLED
    assert plan.status_history[-1]["at"] == END
    assert plan.status_history[-1]["reason"] == "no_session_data"


def test_a_bar_before_2000_read_after_the_pause_still_fills():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    mgr.poll(now=tape.at(99.5, _et(7, 19, 58), 99.4, 99.6))
    tape.bars = [_bars((_et(7, 19, 59), 99.6, 100.2, 99.5, 99.7))]
    events = mgr.poll(now=tape.at(99.7, _et(7, 21, 1), 99.6, 99.8))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0          # the bar opened below the trigger


def test_a_non_resting_outlook_plan_waits_for_regular_and_keeps_the_2000_stamp():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930, ext_eligible=False))
    assert _tr(mgr.poll(now=tape.at(100.4, _et(6, 21, 2), 100.3, 100.5))) == []
    assert _tr(mgr.poll(now=tape.at(100.4, _et(7, 16, 30), 100.3, 100.5))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(99.0, _et(8, 9, 31), 98.9, 99.1))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == END


def test_rth_keeps_the_pre_open_block_and_the_close(rth):
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(100.4, _et(7, 9, 0), 100.3, 100.5))) == []
    events = mgr.poll(now=tape.at(99.0, _et(7, 16, 5), 98.9, 99.1))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == "2026-12-07T16:00:00-05:00"
