"""v201: the refresher contract module and the session-state clock."""
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata.shared import admin_refresh as ar

UTC = timezone.utc


@pytest.mark.parametrize("now,state", [
    (datetime(2026, 10, 28, 14, 0, tzinfo=UTC), "regular"),     # Wed 10:00 ET
    (datetime(2026, 10, 28, 12, 0, tzinfo=UTC), "extended"),    # Wed 08:00 ET
    (datetime(2026, 10, 28, 21, 30, tzinfo=UTC), "extended"),   # Wed 17:30 ET
    (datetime(2026, 10, 29, 1, 0, tzinfo=UTC), "closed"),       # Wed 21:00 ET
    (datetime(2026, 10, 31, 15, 0, tzinfo=UTC), "closed"),      # Saturday
    (datetime(2026, 11, 26, 16, 0, tzinfo=UTC), "closed"),      # Thanksgiving
])
def test_session_state(now, state):
    assert session.session_state(now) == state


@pytest.mark.parametrize("now,close", [
    (datetime(2026, 10, 31, 16, 0, tzinfo=UTC), datetime(2026, 10, 30, 20, 0, tzinfo=UTC)),
    (datetime(2026, 10, 28, 19, 0, tzinfo=UTC), datetime(2026, 10, 27, 20, 0, tzinfo=UTC)),
    (datetime(2026, 10, 28, 21, 0, tzinfo=UTC), datetime(2026, 10, 28, 20, 0, tzinfo=UTC)),
    (datetime(2026, 11, 28, 15, 0, tzinfo=UTC), datetime(2026, 11, 27, 18, 0, tzinfo=UTC)),  # half day
])
def test_last_regular_close_is_utc_and_holiday_aware(now, close):
    got = session.last_regular_close(now)
    assert got == close and got.tzinfo is not None


@pytest.mark.parametrize("admin,layer,on", [
    ("on", "on", True), ("off", "on", False), ("on", "count", False), ("on", "off", False)])
def test_refresher_on_needs_both_flags(monkeypatch, admin, layer, on):
    monkeypatch.setattr(config, "ADMIN_REFRESHER", admin)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    assert ar.refresher_on() is on


def test_cadence_and_staleness_read_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REFRESH_REGULAR_S", 11)
    assert ar.cadence_s("regular") == 11.0
    assert ar.cadence_s("extended") == 300.0 and ar.cadence_s("closed") == 1800.0
    assert ar.stale_after_s("price", "regular") == 120.0
    assert ar.stale_after_s("price", "extended") == 900.0
    assert ar.stale_after_s("price", "closed") is None
    # v266 § 2: an unknown phase reads the closed values instead of raising.
    assert ar.cadence_s("lunch") == 1800.0
    assert ar.stale_after_s("price", "lunch") is None
    with pytest.raises(ValueError):
        ar.stale_after_s("bogus", "regular")


#: phase -> (cadence, stale price, stale snapshot, snapshot cadence) at the defaults.
PHASE_DEFAULTS = {
    "overnight": (300.0, 900.0, 1800.0, 900.0),
    "premarket": (300.0, 900.0, 1800.0, 900.0),
    "regular": (30.0, 120.0, 600.0, 300.0),
    "afterhours": (300.0, 900.0, 1800.0, 900.0),
    "pause": (1800.0, None, None, 3600.0),
    "closed": (1800.0, None, None, 3600.0),
}


def _values(phase):
    return (ar.cadence_s(phase), ar.stale_after_s("price", phase),
            ar.stale_after_s("snapshot", phase), ar.snapshot_cadence_s(phase))


def test_the_default_table_covers_exactly_the_session_phases():
    assert tuple(PHASE_DEFAULTS) == session.PHASES


@pytest.mark.parametrize("phase", session.PHASES)
def test_every_phase_has_a_cadence_staleness_and_snapshot_cadence(phase):
    assert _values(phase) == PHASE_DEFAULTS[phase]


@pytest.mark.parametrize("phase,suffix", [("overnight", "OVERNIGHT"),
                                          ("premarket", "PREMARKET"),
                                          ("afterhours", "AFTERHOURS")])
def test_each_live_phase_reads_its_own_keys(monkeypatch, phase, suffix):
    monkeypatch.setattr(config, f"ADMIN_REFRESH_{suffix}_S", 61)
    monkeypatch.setattr(config, f"ADMIN_STALE_PRICE_{suffix}_S", 62)
    monkeypatch.setattr(config, f"ADMIN_STALE_SNAPSHOT_{suffix}_S", 301)
    monkeypatch.setattr(config, f"ADMIN_SNAPSHOT_{suffix}_S", 63)
    assert _values(phase) == (61.0, 62.0, 301.0, 63.0)
    # The legacy three-state key keeps its own value.
    assert ar.cadence_s("extended") == 300.0 and ar.stale_after_s("price", "extended") == 900.0


def test_pause_reads_its_own_cadence_keys_and_is_never_stale(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REFRESH_PAUSE_S", 600)
    monkeypatch.setattr(config, "ADMIN_SNAPSHOT_PAUSE_S", 700)
    assert _values("pause") == (600.0, None, None, 700.0)
    assert _values("closed") == (1800.0, None, None, 3600.0)


@pytest.mark.parametrize("phase", ["lunch", "", None, "EXTENDED", "Regular"])
def test_an_unknown_phase_returns_the_closed_values(phase):
    assert _values(phase) == _values("closed")


@pytest.mark.parametrize("phase", list(session.PHASES) + ["extended", "lunch"])
def test_an_unknown_staleness_kind_raises_in_every_phase(phase):
    with pytest.raises(ValueError):
        ar.stale_after_s("bogus", phase)


def test_heartbeat_stalled_after_three_cadences():
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    assert ar.heartbeat_stalled(None, 30.0, now) is True
    assert ar.heartbeat_stalled(now - timedelta(seconds=90), 30.0, now) is False
    assert ar.heartbeat_stalled(now - timedelta(seconds=91), 30.0, now) is True


def test_keys_and_priorities():
    assert ar.quote_mark_key(" aapl ") == "quote:AAPL"
    assert (ar.PRIORITY_USER, ar.PRIORITY_FRESH_HINT, ar.PRIORITY_MISSING) == (0, 1, 2)
    assert (ar.QUEUE_KIND_QUOTE, ar.QUEUE_KIND_SNAPSHOT) == ("quote", "snapshot")
    assert (ar.HEARTBEAT_KEY, ar.QUEUE_RETENTION_S) == ("refresher", 3600)
