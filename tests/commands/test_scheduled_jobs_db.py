"""Fire-once-a-day memory, across a restart and across both containers."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.commands.scanning import loops


@pytest.fixture
def any_stage(monkeypatch, db_committed):
    from swingbot.core.db.engine import reset_engine
    monkeypatch.setattr(
        config, "DATABASE_URL",
        db_committed.engine.url.render_as_string(hide_password=False))
    reset_engine()
    yield
    reset_engine()


TODAY = dt.date(2026, 1, 2)
TOMORROW = dt.date(2026, 1, 3)


def test_a_job_has_not_fired_initially(any_stage):
    assert loops._scheduled_job_already_fired("recap", TODAY) is False


@pytest.mark.parametrize(("checked_job", "expected"), [
    pytest.param("recap", True, id="marking_then_checking"),
    pytest.param("weekend_scan", False, id="jobs_are_independent"),
])
def test_marking_then_checking(any_stage, checked_job, expected):
    """Merged (v268) from test_marking_then_checking and test_jobs_are_independent."""
    loops._mark_scheduled_job_fired("recap", TODAY)
    assert loops._scheduled_job_already_fired(checked_job, TODAY) is expected


def test_a_new_day_resets_it(any_stage):
    loops._mark_scheduled_job_fired("recap", TODAY)
    assert loops._scheduled_job_already_fired("recap", TOMORROW) is False


def test_marking_twice_is_idempotent(any_stage):
    loops._mark_scheduled_job_fired("recap", TODAY)
    loops._mark_scheduled_job_fired("recap", TODAY)
    assert loops._scheduled_job_already_fired("recap", TODAY) is True
