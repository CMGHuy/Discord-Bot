import pytest

import os

import swingbot.config as config
from swingbot.core.planning import plan_manager as pm

pytestmark = pytest.mark.usefixtures("rth_session")


def test_flag_off_is_a_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", False)
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    pm._MANAGER = None                       # reset the singleton
    assert pm.run_manager_tick() == []
    assert not os.path.exists(tmp_path / "plans.json")   # not even created


def test_flag_on_polls_open_plans(tmp_path, monkeypatch):
    """Flag on: the tick builds the manager and polls open plans.

    This is a WIRING test -- it asserts that `run_manager_tick()` reaches
    `PlanManager.poll()` at all. It is not a test of expiry, which
    `test_plan_manager_pending.py` owns.

    **Both external inputs are injected, and the bar count has to be.** It was
    quarantined `xfail` for months as "wall-clock dependent", which undersold
    it: the shared `_pending()` fixture is created at a fixed `2026-07-11`
    with `expiry_bars=5`, while `_bars_since` counts REAL trading days from a
    real `get_daily_data()` fetch. Once five trading days had passed the plan
    expired to `cancelled_expired` before it could fill, so the test did not
    fail intermittently -- it failed permanently, and drifted further from
    passing every day. `strict=False` then hid that behind an `xfail` that
    could never become an `xpass`.

    Injecting `_bars_since` fixes the cause rather than the symptom, and
    matches how `_price_fn` was already handled two lines below. It also drops
    a live data fetch from the test.
    """
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    pm._MANAGER = None
    from swingbot.core.planning.plan_store import PlanStore
    from tests.planning.test_plan_manager_pending import _pending
    PlanStore().add(_pending(stop_loss=104.0))
    monkeypatch.setattr(pm, "_price_fn", lambda t: 106.0)   # injectable feed
    monkeypatch.setattr(pm, "_price_batch_fn", lambda tickers: {t: 106.0 for t in tickers})
    # Fresh plan: no bars have elapsed, so expiry is not what is under test.
    monkeypatch.setattr(pm, "_bars_since", lambda ticker, created_at: 0)
    events = pm.run_manager_tick()
    assert [e.transition for e in events] == ["filled"]


def test_flag_on_still_expires_a_stale_pending_plan(tmp_path, monkeypatch):
    """The other half of the seam the test above injects.

    Pinning it here means the injected bar count cannot quietly become a way
    of never exercising expiry through `run_manager_tick()` at all.
    """
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    pm._MANAGER = None
    from swingbot.core.planning.plan_store import PlanStore
    from tests.planning.test_plan_manager_pending import _pending
    PlanStore().add(_pending())
    monkeypatch.setattr(pm, "_price_fn", lambda t: 106.0)
    monkeypatch.setattr(pm, "_price_batch_fn", lambda tickers: {t: 106.0 for t in tickers})
    # Past its 5-bar window: expiry wins even though price crossed the trigger.
    monkeypatch.setattr(pm, "_bars_since", lambda ticker, created_at: 6)
    events = pm.run_manager_tick()
    assert [e.transition for e in events] == ["cancelled_expired"]


def test_plan_manager_batches_distinct_open_plan_tickers(tmp_path, monkeypatch):
    """Production's manager must not re-fetch a quote for every plan."""
    from swingbot.core.planning.plan_store import PlanStore
    from tests.planning.test_plan_manager_pending import _pending

    store = PlanStore()
    first = _pending(plan_id="batch-a", ticker="AAPL", stop_loss=104.0)
    second = _pending(plan_id="batch-b", ticker="AAPL", stop_loss=104.0)
    store.add(first)
    store.add(second)
    calls = []

    manager = pm.PlanManager(
        store,
        lambda _ticker: (_ for _ in ()).throw(AssertionError("serial fetch")),
        bar_count_fn=lambda *_args: 0,
        price_batch_fn=lambda tickers: calls.append(tickers) or {"AAPL": 106.0},
    )
    events = manager.poll()

    assert calls == [["AAPL"]]
    assert [event.transition for event in events] == ["filled", "filled"]


def test_custom_single_price_feed_does_not_fall_through_to_live_batch(tmp_path, monkeypatch):
    """The injectable serial feed remains a complete test/embedded seam."""
    from swingbot.core.planning.plan_store import PlanStore
    from tests.planning.test_plan_manager_pending import _pending

    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(pm, "_MANAGER", None)
    PlanStore().add(_pending(stop_loss=104.0))
    monkeypatch.setattr(pm, "_price_fn", lambda _ticker: 106.0)
    monkeypatch.setattr(pm, "_price_batch_fn", lambda _tickers: pytest.fail("live batch seam"))
    monkeypatch.setattr(pm, "_bars_since", lambda *_args: 0)

    assert [event.transition for event in pm.run_manager_tick()] == ["filled"]

def test_run_manager_tick_is_a_no_op_during_quiet_hours(monkeypatch, tmp_path):
    """Widened 2026-09-14: poll()'s no-op window is quiet hours only now,
    not "outside true NYSE RTH" -- plan_manager no longer even imports
    is_regular_session (see plan_manager.py's poll() docstring and
    docs/claude/known-traps.md's "full state machine" section)."""
    from swingbot import config
    from swingbot.core.planning import plan_manager
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(plan_manager, "_MANAGER", None)
    monkeypatch.setattr(plan_manager, "is_quiet_hours", lambda now=None: True)
    assert plan_manager.run_manager_tick() == []


def test_run_manager_tick_is_a_no_op_outside_the_live_phases(monkeypatch, tmp_path):
    """v267: under 23x5 the one gate is v266's is_market_live (pause, closed)."""
    from swingbot import config
    from swingbot.core.planning import plan_manager
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(plan_manager, "_MANAGER", None)
    monkeypatch.setattr(plan_manager, "is_market_live", lambda now=None: False)
    assert plan_manager.run_manager_tick() == []

@pytest.fixture(autouse=True)
def _rth_gate_off(monkeypatch):
    from swingbot import config
    monkeypatch.setattr(config, 'INTRADAY_RTH_ONLY', False)
