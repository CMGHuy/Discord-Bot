"""v267 V267-25: the refresher replays pending RTH counterfactuals once per completed session."""
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.infra import swallowed as sw
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.base import SIP_DELAY
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.refresher import loop, rth_cf, snapshot_job
from swingbot.refresher.symbols import SymbolSet

UTC = timezone.utc
AFTER_CLOSE = datetime(2026, 11, 4, 22, 0, tzinfo=UTC)          # Wed 17:00 ET
LATER_SAME_EVENING = AFTER_CLOSE + timedelta(hours=2)
NEXT_MORNING = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)         # Thu 10:00 ET, last close Wed
NEXT_CLOSE = datetime(2026, 11, 5, 21, 25, tzinfo=UTC)          # Thu 16:25 ET, bar settled
THU_CLOSE = datetime(2026, 11, 5, 21, 0, tzinfo=UTC)            # Thu 16:00 ET


@pytest.fixture
def runs(monkeypatch):
    rth_cf.reset_state()
    seen = []

    def run_pending(now, **kw):
        seen.append((now, router.current_asker()))
        return 2

    monkeypatch.setattr(rth_cf.rth_counterfactual, "run_pending", run_pending)
    yield seen
    rth_cf.reset_state()


def _ctx(now, scan_running=False):
    return loop.CycleContext(now, "closed", SymbolSet((), ()), [], [], scan_running,
                             loop.CycleReport("closed", 30.0))


def test_the_step_runs_last_after_snapshots():
    assert loop.STEPS[-1] is rth_cf.rth_cf_step
    assert loop.STEPS.index(snapshot_job.snapshot_step) < loop.STEPS.index(rth_cf.rth_cf_step)


def test_the_first_cycle_after_the_close_replays_once_as_the_admin_refresher(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING))
    assert runs == [(AFTER_CLOSE, Asker.ADMIN_REFRESH)]


def test_the_next_close_replays_again(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    rth_cf.rth_cf_step(_ctx(NEXT_CLOSE))
    assert [now for now, _ in runs] == [AFTER_CLOSE, NEXT_CLOSE]


def test_a_process_started_mid_session_catches_up_on_the_previous_session(runs):
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING))
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING + timedelta(minutes=5)))
    assert [now for now, _ in runs] == [NEXT_MORNING]


@pytest.mark.parametrize("since_close", [timedelta(0), SIP_DELAY,
                                         rth_cf.SETTLE - timedelta(seconds=1)])
def test_the_step_waits_until_the_closing_bar_has_settled(runs, since_close):
    rth_cf.rth_cf_step(_ctx(THU_CLOSE + since_close))
    assert runs == []


def test_the_step_runs_at_the_settle_boundary_after_an_earlier_skip(runs):
    assert rth_cf.SETTLE > SIP_DELAY
    rth_cf.rth_cf_step(_ctx(THU_CLOSE + timedelta(minutes=5)))
    rth_cf.rth_cf_step(_ctx(THU_CLOSE + rth_cf.SETTLE))
    assert [now for now, _ in runs] == [THU_CLOSE + rth_cf.SETTLE]


def test_a_running_scan_skips_the_step(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE, scan_running=True))
    assert runs == []
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    assert [now for now, _ in runs] == [LATER_SAME_EVENING]


def test_a_failure_is_swallowed_and_retried_only_after_the_retry_window(monkeypatch):
    rth_cf.reset_state()
    calls = []

    def boom(now, **kw):
        calls.append(now)
        if len(calls) == 1:
            raise RuntimeError("db down")
        return 0

    monkeypatch.setattr(rth_cf.rth_counterfactual, "run_pending", boom)
    before = sw.snapshot().get("ops.refresher.rth_cf", {}).get("count", 0)
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    assert sw.snapshot()["ops.refresher.rth_cf"]["count"] == before + 1
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S - 1)))
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S)))
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    assert calls == [AFTER_CLOSE, AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S)]
    rth_cf.reset_state()
