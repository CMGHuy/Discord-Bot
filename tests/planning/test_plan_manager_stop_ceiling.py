"""v104 §2.3: pending fills are checked against the plan's own stop ceiling."""
import pytest

from swingbot import config
from swingbot.core.planning.plan_engine import PlanStatus
from tests.fake_feed import FakePriceFeed
from tests.planning.test_plan_manager_pending import _mgr, _pending


def _poll(tmp_path, monkeypatch, scope, **plan_kw):
    monkeypatch.setattr(config, "STRUCTURAL_STOP_SCOPE", scope, raising=False)
    # poll() reads the wall clock; without this the Berlin quiet window
    # (23:00-08:00) makes it return [] and these tests fail overnight.
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    store, mgr = _mgr(tmp_path, FakePriceFeed([("AAPL", 106.0)]))
    store.add(_pending(**plan_kw))
    return store, mgr.poll()


def test_in_scope_fill_within_max_risk_pct_fills(tmp_path, monkeypatch):
    store, events = _poll(tmp_path, monkeypatch, "Fibonacci:bullish", stop_loss=99.0)
    assert [event.transition for event in events] == ["filled"]
    assert store.get("p1").status == PlanStatus.ACTIVE


@pytest.mark.parametrize(("scope", "stop_loss", "ceiling_pct"), [
    pytest.param("Fibonacci:bullish", 95.0, 7.0, id="in_scope_fill_beyond_max_risk_pct_cancels_at_that_ceiling"),
    pytest.param("", 99.0, 2.0, id="out_of_scope_keeps_the_two_percent_cap"),
])
def test_fill_beyond_the_risk_cap_cancels_at_the_ceiling(tmp_path, monkeypatch, scope, stop_loss, ceiling_pct):
    """Merged (v268) from test_in_scope_fill_beyond_max_risk_pct_cancels_at_that_ceiling
    and test_out_of_scope_keeps_the_two_percent_cap."""
    _, events = _poll(tmp_path, monkeypatch, scope, stop_loss=stop_loss)
    assert [event.transition for event in events] == ["cancelled_risk_cap"]
    assert events[0].detail["max_planned_loss_pct"] == pytest.approx(ceiling_pct)


def test_confluence_plans_are_never_in_scope(tmp_path, monkeypatch):
    _, events = _poll(
        tmp_path, monkeypatch, "Fibonacci:bullish", stop_loss=99.0, source="confluence")
    assert [event.transition for event in events] == ["cancelled_risk_cap"]
