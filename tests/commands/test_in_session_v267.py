"""v267 § 5: in_session's weekend guard on the v266 phase; rth unchanged."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.bot_core import SESSION_TZ, in_session


def _berlin(m, d, hh, mm=0):
    return dt.datetime(2026, m, d, hh, mm, tzinfo=SESSION_TZ)


@pytest.fixture
def always_on(monkeypatch):
    monkeypatch.setattr(config, "SESSION_START_HOUR", 8)
    monkeypatch.setattr(config, "SESSION_END_HOUR", 8)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    return monkeypatch


@pytest.mark.parametrize("now, active", [
    (_berlin(12, 7, 3, 30), True),     # Sunday 21:30 New York: the week's first overnight
    (_berlin(12, 7, 2, 30), False),    # Sunday 20:30 New York: not open yet
    (_berlin(12, 5, 1, 30), True),     # Saturday in Berlin, Friday 19:30 after-hours in New York
    (_berlin(12, 5, 3, 0), False),     # Friday 21:00 New York: the week is closed
    (_berlin(12, 8, 2, 30), True),     # Monday 20:30 New York: the pause stays in session
    (_berlin(12, 6, 12, 0), False),    # Sunday noon
    (_berlin(11, 26, 12, 0), False),   # Thanksgiving
])
def test_23x5_guard_is_the_phase(always_on, now, active):
    assert in_session(now) is active


@pytest.mark.parametrize("now, active", [
    (_berlin(12, 5, 1, 30), False),    # Saturday in Berlin: the old weekday rule
    (_berlin(12, 7, 2, 30), True),     # Monday in Berlin
    (_berlin(11, 26, 12, 0), True),    # the old rule knows no holidays
])
def test_rth_keeps_the_berlin_weekday_rule(always_on, now, active):
    always_on.setattr(config, "SESSION_MODEL", "rth")
    assert in_session(now) is active


def test_the_hour_window_still_applies_overnight(always_on):
    always_on.setattr(config, "SESSION_START_HOUR", 8)
    always_on.setattr(config, "SESSION_END_HOUR", 23)
    assert in_session(_berlin(12, 7, 3, 30)) is False      # overnight, but outside 08-23 Berlin
    assert in_session(_berlin(12, 7, 12, 0)) is True
