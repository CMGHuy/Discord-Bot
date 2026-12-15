"""Shared fixtures for tests/planning/ (v268: moved from 4 test files)."""
import pytest


def _make_session_env(tmp_path, prices):
    from swingbot.core.planning.plan_manager import PlanManager
    from swingbot.core.planning.plan_store import PlanStore
    from tests.fake_feed import FakePriceFeed
    from tests.planning.test_plan_manager_active import _active

    feed = FakePriceFeed()
    feed.set_series("AAPL", prices)
    store = PlanStore()
    store.add(_active())
    return store, PlanManager(store, feed.get_price)


@pytest.fixture
def make_session_env():
    """Factory (v268: moved from test_plan_manager_be_session.py, test_plan_manager_fills.py,
    test_plan_manager_runner_session.py, test_plan_manager_session.py)."""
    return _make_session_env


_RTH_PIN = pytest.MonkeyPatch()


def pin_rth_session():
    """Pin SESSION_MODEL=rth (v267). Under the default 23x5 a manager polled
    without an explicit ``now`` reads the wall clock for its session phase, so a
    test would run the extended-hours path outside regular hours."""
    from swingbot import config
    _RTH_PIN.setattr(config, "SESSION_MODEL", "rth")


@pytest.fixture(autouse=True)
def _unpin_rth_session():
    yield
    _RTH_PIN.undo()


@pytest.fixture
def rth_session():
    pin_rth_session()
