import datetime as dt

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ

RTH = dt.datetime(2026, 8, 27, 12, 0, tzinfo=US_MARKET_TZ)
AFTER_HOURS = dt.datetime(2026, 8, 27, 19, 30, tzinfo=US_MARKET_TZ)


def test_after_hours_poll_is_a_no_op(tmp_path, monkeypatch, make_session_env):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    store, mgr = make_session_env(tmp_path, [94.0])
    assert mgr.poll(now=AFTER_HOURS) == []
    assert store.get("p1").status == "ACTIVE"


def test_regular_hours_poll_still_acts(tmp_path, monkeypatch, make_session_env):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    store, mgr = make_session_env(tmp_path, [94.0])
    events = mgr.poll(now=RTH)
    assert [event.transition for event in events] == ["closed"]


def test_flag_off_restores_round_the_clock_behaviour(tmp_path, monkeypatch, make_session_env):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    # The pre-v64 escape hatch under rth; 23x5 afterhours is the v267 feeder's.
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    store, mgr = make_session_env(tmp_path, [94.0])
    events = mgr.poll(now=AFTER_HOURS)
    assert [event.transition for event in events] == ["closed"]