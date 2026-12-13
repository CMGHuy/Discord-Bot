"""v267: the stored plan fields of the 23h lifecycle and the activated_at writer."""
import pytest

from swingbot.core.planning import plan_types
from swingbot.core.planning.plan_types import (PlanStatus, TradePlanV2, plan_from_dict,
                                               plan_to_dict, record_transition)

NEW = ("activated_at", "ext_eligible", "fill_session", "exit_session", "net_r_total",
       "exit_print_r", "fill_print", "exit_print")


def _plan(**kw):
    base = dict(plan_id="p1", ticker="AAPL", created_at="2026-12-07T15:00:00+00:00",
                source="strategy", strategy="Fibonacci", horizon_key="4w", direction="bullish",
                entry_type="limit", trigger_price=100.0, entry_price=None, expiry_bars=5,
                stop_loss=95.0, tp1=110.0, tp1_fraction=0.5, tp2=115.0,
                breakeven_trigger_fraction=0.5, trail_atr_mult=2.5, quality_score=0,
                quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.PENDING, status_history=[])
    return TradePlanV2(**{**base, **kw})


def test_new_fields_default_to_none_and_are_omitted_while_none():
    plan = _plan()
    assert all(getattr(plan, name) is None for name in NEW)
    assert set(NEW) <= set(plan_types._OMIT_WHEN_NONE)
    assert not set(NEW) & set(plan_to_dict(plan))      # pre-v267 document shape unchanged


def test_set_fields_round_trip():
    values = dict(activated_at="2026-12-08T07:14:00+00:00", ext_eligible=True,
                  fill_session="overnight", exit_session="regular", net_r_total=1.234,
                  exit_print_r=-1.6, fill_print={"price": 99.98, "source": "bar", "sampled": False},
                  exit_print={"price": 94.1, "source": "poll", "quote_age_s": None, "sampled": True})
    doc = plan_to_dict(_plan(**values))
    assert {k: doc[k] for k in NEW} == values
    back = plan_from_dict(doc)
    assert {k: getattr(back, k) for k in NEW} == values


def test_a_pre_v267_document_loads_with_none():
    doc = plan_to_dict(_plan())
    assert all(getattr(plan_from_dict(doc), name) is None for name in NEW)


def test_first_active_stamps_activated_at_and_later_transitions_keep_it():
    plan = _plan()
    record_transition(plan, PlanStatus.ACTIVE, reason="limit_fill", at="2026-12-08T07:14:00+00:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1", at="2026-12-08T15:00:00+00:00")
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at="2026-12-09T15:00:00+00:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"


@pytest.mark.parametrize("status,at", [(PlanStatus.CANCELLED, "2026-12-08T07:14:00+00:00"),
                                       (PlanStatus.ACTIVE, None)])
def test_cancel_or_an_unstamped_fill_leaves_activated_at_none(status, at):
    plan = _plan()
    record_transition(plan, status, reason="x", at=at)
    assert plan.activated_at is None


def test_a_stored_activated_at_is_never_overwritten():
    plan = _plan(activated_at="2026-12-08T07:14:00+00:00")
    record_transition(plan, PlanStatus.ACTIVE, reason="limit_fill", at="2026-12-08T09:30:00-05:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"
