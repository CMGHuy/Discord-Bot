"""v266: the additive 23/5 phase clock (spec § 1)."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.market.session import (
    BERLIN_TZ,
    LIVE_PHASES,
    MIDNIGHT,
    NYSE_HOLIDAYS,
    PHASES,
    SESSION_WINDOWS,
    TAPE_CLOSE,
    TAPE_OPEN,
    US_MARKET_TZ,
    is_market_live,
    is_tape_open,
    now_et,
    session_model,
    session_phase,
    session_state,
    trade_date,
)

UTC = dt.timezone.utc
D = dt.date


def _et(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=US_MARKET_TZ)


def _berlin(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=BERLIN_TZ)


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    # The local .env may set either value; every test states its model.
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5", raising=False)


#: (moment, phase, trade date) under SESSION_MODEL=23x5.
CASES = [
    # Launch week: opens Sunday 21:00, Monday's full day, closes Friday 20:00.
    (_et(2026, 12, 6, 0, 30), "closed", None),
    (_et(2026, 12, 6, 20, 59), "closed", None),
    (_et(2026, 12, 6, 21, 0), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 6, 23, 59), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 0, 0), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 3, 59), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 4, 0), "premarket", D(2026, 12, 7)),
    (_et(2026, 12, 7, 9, 29), "premarket", D(2026, 12, 7)),
    (_et(2026, 12, 7, 9, 30), "regular", D(2026, 12, 7)),
    (_et(2026, 12, 7, 15, 59), "regular", D(2026, 12, 7)),
    (_et(2026, 12, 7, 16, 0), "afterhours", D(2026, 12, 7)),
    (_et(2026, 12, 7, 19, 59), "afterhours", D(2026, 12, 7)),
    (_et(2026, 12, 7, 20, 0), "pause", None),
    (_et(2026, 12, 7, 20, 59), "pause", None),
    (_et(2026, 12, 7, 21, 0), "overnight", D(2026, 12, 8)),
    (_et(2026, 12, 11, 19, 59), "afterhours", D(2026, 12, 11)),
    (_et(2026, 12, 11, 20, 0), "closed", None),
    (_et(2026, 12, 11, 20, 59), "closed", None),
    (_et(2026, 12, 11, 21, 0), "closed", None),
    (_et(2026, 12, 12, 0, 30), "closed", None),
    (_et(2026, 12, 12, 12, 0), "closed", None),
    # Thanksgiving (Thu 2026-11-26 holiday, Fri 11-27 early close).
    (_et(2026, 11, 25, 19, 59), "afterhours", D(2026, 11, 25)),
    (_et(2026, 11, 25, 20, 0), "closed", None),
    (_et(2026, 11, 25, 21, 0), "closed", None),
    (_et(2026, 11, 26, 0, 30), "closed", None),
    (_et(2026, 11, 26, 12, 0), "closed", None),
    (_et(2026, 11, 26, 20, 30), "closed", None),
    (_et(2026, 11, 26, 21, 0), "overnight", D(2026, 11, 27)),
    (_et(2026, 11, 27, 3, 0), "overnight", D(2026, 11, 27)),
    (_et(2026, 11, 27, 12, 59), "regular", D(2026, 11, 27)),
    (_et(2026, 11, 27, 13, 0), "afterhours", D(2026, 11, 27)),
    (_et(2026, 11, 27, 19, 59), "afterhours", D(2026, 11, 27)),
    (_et(2026, 11, 27, 20, 0), "closed", None),
    # Early close Thu 2026-12-24, holiday Fri 12-25.
    (_et(2026, 12, 23, 21, 0), "overnight", D(2026, 12, 24)),
    (_et(2026, 12, 24, 0, 30), "overnight", D(2026, 12, 24)),
    (_et(2026, 12, 24, 12, 59), "regular", D(2026, 12, 24)),
    (_et(2026, 12, 24, 13, 0), "afterhours", D(2026, 12, 24)),
    (_et(2026, 12, 24, 19, 59), "afterhours", D(2026, 12, 24)),
    (_et(2026, 12, 24, 20, 0), "closed", None),
    (_et(2026, 12, 24, 21, 0), "closed", None),
    (_et(2026, 12, 25, 12, 0), "closed", None),
    (_et(2026, 12, 25, 21, 0), "closed", None),
    # US DST: spring forward Sun 2026-03-08, fall back Sun 2026-11-01.
    (_et(2026, 3, 8, 21, 0), "overnight", D(2026, 3, 9)),
    (_et(2026, 3, 9, 9, 30), "regular", D(2026, 3, 9)),
    (_et(2026, 11, 1, 21, 0), "overnight", D(2026, 11, 2)),
    (_et(2026, 11, 2, 4, 0), "premarket", D(2026, 11, 2)),
    # The pause is anchored to New York, not Berlin: EU-only DST weeks.
    (_berlin(2026, 3, 24, 1, 30), "pause", None),                  # 20:30 EDT Mon 03-23
    (_berlin(2026, 3, 24, 2, 0), "overnight", D(2026, 3, 24)),     # 21:00 EDT
    (_berlin(2026, 10, 27, 1, 30), "pause", None),                 # 20:30 EDT Mon 10-26
    (_berlin(2026, 12, 8, 2, 30), "pause", None),                  # 20:30 EST Mon 12-07
    # UTC and naive (= ET) inputs.
    (dt.datetime(2026, 12, 8, 2, 0, tzinfo=UTC), "overnight", D(2026, 12, 8)),
    (dt.datetime(2026, 12, 7, 20, 30), "pause", None),
]

_RTH_MAP = {"regular": "regular", "premarket": "extended",
            "afterhours": "extended", "closed": "closed"}


@pytest.mark.parametrize(("moment", "phase", "day"), CASES)
def test_phase_and_trade_date_at_every_boundary(moment, phase, day):
    assert session_phase(moment) == phase
    assert trade_date(moment) == day
    assert is_market_live(moment) is (phase in LIVE_PHASES)


@pytest.mark.parametrize(("moment", "_phase", "_day"), CASES)
def test_rth_model_maps_one_to_one_onto_session_state(monkeypatch, moment, _phase, _day):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    phase = session_phase(moment)
    assert phase not in ("overnight", "pause")
    assert _RTH_MAP[phase] == session_state(moment)
    assert is_market_live(moment) is is_tape_open(moment)
    expected = now_et(moment).date() if phase != "closed" else None
    assert trade_date(moment) == expected


def _sweep():
    """Every 15 minutes (UTC steps, so no ambiguous wall clock) over March
    2026 (US and EU spring DST) and 2026-10-20..2027-01-05 (fall DST, the
    EU-only week, Thanksgiving, both early closes, Christmas)."""
    for start, end in ((dt.datetime(2026, 3, 1, tzinfo=UTC), dt.datetime(2026, 4, 1, tzinfo=UTC)),
                       (dt.datetime(2026, 10, 20, tzinfo=UTC), dt.datetime(2027, 1, 5, tzinfo=UTC))):
        t = start
        while t < end:
            yield t
            t += dt.timedelta(minutes=15)


def test_sweep_rth_model_equals_session_state(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    for t in _sweep():
        assert _RTH_MAP[session_phase(t)] == session_state(t), t


def test_sweep_23x5_differs_from_session_state_only_in_the_closed_hours():
    for t in _sweep():
        phase, state = session_phase(t), session_state(t)
        if state == "closed":
            assert phase in ("overnight", "pause", "closed"), t
        else:
            assert _RTH_MAP[phase] == state, t


def _trading(d):
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def test_sweep_trade_dates_are_trading_days_and_never_go_backwards():
    last = None
    for t in _sweep():
        day = trade_date(t)
        if day is None:
            continue
        et = now_et(t)
        assert _trading(day), t
        assert (day - et.date()).days == (1 if et.time() >= dt.time(21, 0) else 0), t
        if last is not None:
            assert day >= last[1], t
        last = (t, day)


def test_model_is_read_per_call(monkeypatch):
    moment = _et(2026, 12, 7, 22, 0)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert session_model() == "rth"
    assert session_phase(moment) == "closed"
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    assert session_model() == "23x5"
    assert session_phase(moment) == "overnight"


@pytest.mark.parametrize("raw", ["bogus", "", "RTHX"])
def test_unknown_model_falls_back_to_23x5(monkeypatch, raw):
    monkeypatch.setattr(config, "SESSION_MODEL", raw)
    assert session_model() == "23x5"


def test_model_upper_case_is_accepted(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "RTH")
    assert session_model() == "rth"


def test_missing_config_attribute_falls_back_to_23x5(monkeypatch):
    monkeypatch.delattr(config, "SESSION_MODEL", raising=False)
    assert session_model() == "23x5"
    assert session_phase(_et(2026, 12, 7, 22, 0)) == "overnight"


def test_default_now_returns_a_known_phase():
    assert session_phase() in PHASES
    assert isinstance(is_market_live(), bool)
    assert trade_date() is None or isinstance(trade_date(), dt.date)


def test_phase_names_and_live_set():
    assert PHASES == ("overnight", "premarket", "regular", "afterhours", "pause", "closed")
    assert LIVE_PHASES == frozenset({"overnight", "premarket", "regular", "afterhours"})
    assert session.PHASE_REGULAR == session.SESSION_REGULAR == "regular"
    assert session.PHASE_CLOSED == session.SESSION_CLOSED == "closed"


def _contiguous(windows):
    return all(a.end == b.start for a, b in zip(windows, windows[1:]))


def test_23x5_table_covers_the_whole_day_without_gaps():
    windows = SESSION_WINDOWS["23x5"]
    assert windows[0].start == MIDNIGHT and windows[-1].end == MIDNIGHT
    assert _contiguous(windows)
    assert {w.phase for w in windows} == set(PHASES) - {"closed"}


def test_rth_table_is_the_live_tape_only():
    windows = SESSION_WINDOWS["rth"]
    assert [w.phase for w in windows] == ["premarket", "regular", "afterhours"]
    assert windows[0].start == TAPE_OPEN and windows[-1].end == TAPE_CLOSE
    assert _contiguous(windows)
    assert all(w.trade_offset == 0 for w in windows)
