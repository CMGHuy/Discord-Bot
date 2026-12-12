"""v271 § 3: the plan's quality score measures trigger distance at the price the plan is built on."""
import inspect
import math
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.planning import params as plan_params
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2, plan_from_dict, plan_to_dict
from swingbot.core.scanning import analyze, scan_run
from tests.helpers import make_ohlcv

CLOSE = 100.0


def _df():
    return make_ohlcv([CLOSE] * 60)


def _scenario(entry=102.0):
    return SimpleNamespace(direction="bullish", entry=entry, stop_loss=98.0, take_profit=110.0,
                           target_sources=["EMA21"], stop_sources=["Rolling support"])


def _item():
    return SimpleNamespace(target_confluence=(2, ["EMA21", "Fib"]))


def _inputs(price=None):
    return analyze._build_quality_inputs(_item(), _scenario(), _df(), "4w", price=price)


def test_no_price_is_todays_distance_and_the_bar_distance_equals_it():   # (a)
    out = _inputs()
    assert out["trigger_distance_pct"] == pytest.approx(2.0)
    assert out["trigger_distance_bar_pct"] == out["trigger_distance_pct"]


def test_a_price_equal_to_the_close_gives_equal_distances():   # (b)
    out = _inputs(CLOSE)
    assert out["trigger_distance_pct"] == out["trigger_distance_bar_pct"] == pytest.approx(2.0)


def test_a_live_price_scores_from_it_and_keeps_the_bar_distance():   # (c)
    out = _inputs(101.0)
    assert out["trigger_distance_pct"] == pytest.approx(abs(102.0 - 101.0) / 101.0 * 100)
    assert out["trigger_distance_bar_pct"] == pytest.approx(2.0)


@pytest.mark.parametrize("bad", [math.nan, math.inf, 0.0, -5.0])
def test_a_bad_price_falls_back_to_the_close(bad):   # (d)
    assert analyze._price_or_close(bad, _df()) == CLOSE
    assert _inputs(bad)["trigger_distance_pct"] == pytest.approx(2.0)


def test_apply_quality_stores_the_bar_distance_and_never_passes_it_to_score_plan():
    plan = SimpleNamespace(direction="bullish", badge="WEAK")
    plan_params._apply_quality(plan, _inputs(101.0))
    assert plan.trigger_distance_bar_pct == pytest.approx(2.0)
    assert isinstance(plan.quality_score, int)


def test_apply_quality_without_the_key_leaves_none():
    inputs = _inputs()
    inputs.pop("trigger_distance_bar_pct")             # e.g. fvg_diagnostic's own inputs
    plan = SimpleNamespace(direction="bullish", badge="WEAK")
    plan_params._apply_quality(plan, inputs)
    assert plan.trigger_distance_bar_pct is None


def _plan(**kw):
    base = dict(plan_id="p1", ticker="AAPL", created_at="2024-01-04", source="confluence",
                strategy="Fibonacci", horizon_key="2w", direction="bullish", entry_type="market",
                trigger_price=100.0, entry_price=100.0, expiry_bars=3, stop_loss=95.0, tp1=102.0,
                tp1_fraction=0.5, tp2=105.0, breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
                quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.CLOSED, status_history=[])
    base.update(kw)
    return TradePlanV2(**base)


def test_the_plan_document_carries_the_key_only_when_set():
    assert "trigger_distance_bar_pct" not in plan_to_dict(_plan())
    doc = plan_to_dict(_plan(trigger_distance_bar_pct=1.25))
    assert doc["trigger_distance_bar_pct"] == 1.25
    assert plan_from_dict(doc).trigger_distance_bar_pct == 1.25


def _spy_build(monkeypatch):
    seen = {}

    def fake_build(scenario, df, **kw):
        seen.update(kw["quality_inputs"])
        return None

    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    monkeypatch.setattr(analyze, "build_confluence_plan", fake_build)
    return seen


def test_attach_plan_v2_forwards_the_price(monkeypatch):
    seen = _spy_build(monkeypatch)
    analyze.attach_plan_v2(_item(), _scenario(), _df(), "AAPL", "4w", price=101.0)
    assert seen["trigger_distance_bar_pct"] == pytest.approx(2.0)
    assert seen["trigger_distance_pct"] == pytest.approx(1 / 101.0 * 100)


def test_replay_lane_without_a_price_is_unchanged(monkeypatch):   # (f)
    seen = _spy_build(monkeypatch)
    analyze.attach_plan_v2(_item(), _scenario(), _df(), "AAPL", "4w")
    assert seen["trigger_distance_pct"] == seen["trigger_distance_bar_pct"] == pytest.approx(2.0)


def test_live_merge_loop_scores_at_the_items_scan_price(monkeypatch):
    seen = {}
    monkeypatch.setattr(analyze, "attach_plan_v2", lambda *a, **k: seen.update(k))
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAPL", horizon_key="4w"), level_map=None,
                           rs_percentile=None, breadth=None, plan_v2=None, htf_info=None, scan_price=101.0)
    scan_run._attach_item_plan(item, _scenario(), _df(), {}, None, price=item.scan_price)
    assert seen["price"] == 101.0


def test_both_scan_run_call_sites_pass_a_price():
    # v263 moved the merge loop's plan attach out of _sync_run_scan into
    # _attach_merged_plan (shared by the end-of-scan loop and the early-post
    # consumer); a pin on _sync_run_scan would now fail for the wrong reason.
    merge = inspect.getsource(scan_run._attach_merged_plan)
    assert "price=item.scan_price" in merge
    assert "price=price.price" in inspect.getsource(scan_run._rebuild_item)
