"""v267: the extended-hours brake -- a DB flag beside the kill switch, never a .env write."""
import pytest

from scripts.db import export_json
from swingbot import config
from swingbot.core.edge import ext_brake, throttle


@pytest.fixture
def db_ready(monkeypatch, db_committed, db_engine):
    monkeypatch.setattr(config, "DATABASE_URL", db_engine.url.render_as_string(hide_password=False))
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 4)
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    from swingbot.core.db.engine import reset_engine
    reset_engine()


def _stops(n):
    return [ext_brake.record_exit(outside_regular_stop=True) for _ in range(n)]


def test_default_state_is_off_with_no_streak(db_ready):
    assert ext_brake.brake_state() == {"on": False, "reason": None, "at": None, "streak": 0}
    assert ext_brake.BRAKE_KEY == "ext_brake"


def test_the_fourth_consecutive_outside_regular_stop_trips_once(db_ready):
    states = _stops(4)
    assert [s["streak"] for s in states] == [1, 2, 3, 4]
    assert [s["tripped"] for s in states] == [False, False, False, True]
    assert states[-1]["on"] is True
    assert states[-1]["reason"] == "4 consecutive outside-regular stop-outs"
    assert states[-1]["at"] is not None
    fifth = ext_brake.record_exit(outside_regular_stop=True)
    assert fifth["on"] is True and fifth["tripped"] is False and fifth["streak"] == 5
    assert fifth["reason"] == states[-1]["reason"]


def test_any_other_exit_resets_the_streak(db_ready):
    _stops(3)
    after = ext_brake.record_exit(outside_regular_stop=False)
    assert after["streak"] == 0 and after["on"] is False and after["tripped"] is False
    assert [s["tripped"] for s in _stops(3)] == [False, False, False]


def test_a_threshold_of_one_trips_on_the_first_stop(db_ready, monkeypatch):
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 1)
    assert ext_brake.record_exit(outside_regular_stop=True)["tripped"] is True


def test_an_exit_that_changes_nothing_writes_nothing(db_ready, monkeypatch):
    writes = []
    repo = ext_brake.killswitch_repo()
    monkeypatch.setattr(repo, "upsert", lambda *a, **k: writes.append(a))
    state = ext_brake.record_exit(outside_regular_stop=False)
    assert writes == [] and state == {"on": False, "reason": None, "at": None, "streak": 0,
                                      "tripped": False}


def test_clear_turns_it_off_and_resets_the_streak(db_ready):
    _stops(4)
    cleared = ext_brake.clear_brake()
    assert cleared["on"] is False and cleared["streak"] == 0 and cleared["reason"] is None
    assert cleared["at"] is not None
    assert ext_brake.ext_entries_effective() is True


def test_the_brake_and_the_kill_switch_are_separate_rows(db_ready):
    _stops(4)
    assert throttle.kill_state()["on"] is False
    throttle.set_kill(True, reason="drawdown")
    throttle.set_kill(False, reason="manual")
    assert ext_brake.brake_state()["on"] is True


def test_effective_entries_need_the_switch_on_and_the_brake_off(db_ready, monkeypatch):
    assert ext_brake.ext_entries_effective() is True
    _stops(4)
    assert ext_brake.ext_entries_effective() is False
    ext_brake.clear_brake()
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert ext_brake.ext_entries_effective() is False


def test_off_mode_reads_no_brake(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    monkeypatch.setattr(ext_brake, "brake_state", lambda: pytest.fail("read the brake"))
    assert ext_brake.ext_entries_effective() is False


def test_an_unreadable_brake_fails_closed(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(ext_brake, "brake_state", boom)
    assert ext_brake.ext_entries_effective() is False


def test_the_json_export_keeps_the_global_row_whatever_the_order():
    rows = [{"key": "ext_brake", "on": True, "reason": "4 consecutive outside-regular stop-outs"},
            {"key": "global", "on": False, "reason": None}]
    for ordered in (rows, rows[::-1]):
        assert export_json._shape_killswitch(ordered) == {"on": False, "reason": None}
    assert export_json._shape_killswitch([rows[0]]) == {}
