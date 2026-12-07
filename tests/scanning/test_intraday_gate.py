"""v259: intraday_gate -- the pure decision, the pass context and the entry-context stamp."""
import dataclasses
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig

NOW = datetime(2026, 11, 27, 19, 35, tzinfo=timezone.utc)     # 14:35 ET
DAY = date(2026, 11, 27)
STATES = (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS, None)


def _trend(state, *, since=datetime(2026, 11, 27, 10, 45), vwap=650.25, fast=651.5,
           slow=650.75):
    return it.IntradayTrend(state=state, since=since, last_bar_close=datetime(2026, 11, 27, 11, 15),
                            vwap=vwap, ema_fast=fast, ema_slow=slow, raw_state=state, reason=None)


def _plan(direction="bullish", strategy="Confluence", ticker="AAPL", ctx=None):
    return SimpleNamespace(ticker=ticker, direction=direction, strategy=strategy,
                           entry_context={"bear_regime": "NORMAL"} if ctx is None else ctx)


def _ctx(state=it.DOWN, mode="shadow", long_on=False, short_on=False, prior=None, trend="build"):
    trend = _trend(state) if trend == "build" else trend
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=NOW, session_date=DAY, prior_holds=prior or {})


def test_constants_are_the_contract():
    assert (ig.HOLD, ig.PASS) == ("HOLD", "PASS")
    assert (ig.REASON_DOWN, ig.REASON_UP, ig.REASON_RELEASED) == (
        "intraday_trend_down", "intraday_trend_up", "released")
    assert (ig.WOULD_DOWN, ig.WOULD_UP) == ("would_hold_down", "would_hold_up")
    assert ig.STAMP_KEY == "intraday_trend"
    assert ig.MODES == ("shadow", "on")


@pytest.mark.parametrize("direction, state, mode, long_on, short_on, expected", [
    ("bullish", it.DOWN, "on", True, False, ("HOLD", True, "intraday_trend_down")),
    ("bullish", it.DOWN, "on", False, True, ("PASS", True, "intraday_trend_down")),
    ("bullish", it.DOWN, "shadow", True, True, ("PASS", True, "intraday_trend_down")),
    ("bearish", it.UP, "on", False, True, ("HOLD", True, "intraday_trend_up")),
    ("bearish", it.UP, "on", True, False, ("PASS", True, "intraday_trend_up")),
    ("bearish", it.UP, "shadow", True, True, ("PASS", True, "intraday_trend_up")),
    ("bullish", it.UP, "on", True, True, ("PASS", False, None)),
    ("bearish", it.DOWN, "on", True, True, ("PASS", False, None)),
    ("bullish", it.DOWN, "off", True, True, ("PASS", False, None)),
    ("sideways", it.DOWN, "on", True, True, ("PASS", False, None)),
])
def test_the_spec_table(direction, state, mode, long_on, short_on, expected):
    got = ig.decide(direction, _trend(state), mode, long_on, short_on)
    assert (got.action, got.would_hold, got.reason) == expected


@pytest.mark.parametrize("state", [it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS])
@pytest.mark.parametrize("direction", ["bullish", "bearish"])
@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_neutral_unknown_and_off_hours_always_pass(state, direction, mode):
    assert ig.decide(direction, _trend(state), mode, True, True) == ig.Decision("PASS", False, None)


@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_no_trend_passes(direction):
    assert ig.decide(direction, None, "on", True, True) == ig.Decision("PASS", False, None)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("mode", ["shadow", "on"])
@pytest.mark.parametrize("own", [True, False])
def test_longs_and_shorts_are_independent(state, mode, own):
    trend = None if state is None else _trend(state)
    assert ig.decide("bullish", trend, mode, own, True) == ig.decide("bullish", trend, mode, own, False)
    assert ig.decide("bearish", trend, mode, True, own) == ig.decide("bearish", trend, mode, False, own)


def test_decision_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ig.decide("bullish", _trend(it.DOWN), "on", True, False).action = "PASS"


@pytest.mark.parametrize("decision, reason", [
    (ig.Decision("HOLD", True, "intraday_trend_down"), "intraday_trend_down"),
    (ig.Decision("HOLD", True, "intraday_trend_up"), "intraday_trend_up"),
    (ig.Decision("PASS", True, "intraday_trend_down"), "would_hold_down"),
    (ig.Decision("PASS", True, "intraday_trend_up"), "would_hold_up"),
    (ig.Decision("PASS", False, None), None),
])
def test_funnel_reason_only_on_a_hold_or_a_would_hold(decision, reason):
    assert ig.funnel_reason(decision) == reason


def test_hold_key_is_ticker_direction_strategy():
    assert ig.hold_key(_plan("bearish", "RSI", "MSFT")) == ("MSFT", "bearish", "RSI")


def test_decide_for_without_a_context_passes():
    assert ig.decide_for(_plan(), None) == ig.Decision("PASS", False, None)


def test_decide_for_reads_the_plan_direction_and_the_context():
    ctx = _ctx(it.DOWN, mode="on", long_on=True)
    assert ig.decide_for(_plan("bullish"), ctx).action == "HOLD"
    assert ig.decide_for(_plan("bearish"), ctx) == ig.Decision("PASS", False, None)


def test_the_context_is_frozen_never_off_and_aware():
    ctx = _ctx()
    assert ctx.prior_holds == {}
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.mode = "on"
    with pytest.raises(ValueError, match="mode"):
        _ctx(mode="off")
    with pytest.raises(ValueError, match="aware"):
        ig.IntradayContext(trend=None, mode="shadow", long_on=False, short_on=False,
                           now=datetime(2026, 11, 27, 14, 35), session_date=DAY)


def test_no_context_leaves_the_plan_untouched():
    plan = _plan()
    before = plan.entry_context
    ig.stamp_plan(plan, None, ig.Decision("PASS", False, None))
    assert plan.entry_context is before and plan.entry_context == {"bear_regime": "NORMAL"}


def test_a_shadow_would_hold_stamp():
    plan, ctx = _plan(), _ctx(it.DOWN)
    original = plan.entry_context
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert plan.entry_context == {
        "bear_regime": "NORMAL",
        "intraday_trend": {"state": "DOWN", "since": "2026-11-27T10:45:00", "would_hold": True,
                           "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}}
    assert "intraday_trend" not in original          # a new dict, the old one is not mutated


def test_no_trend_stamps_unknown_with_nulls():
    plan, ctx = _plan(ctx={}), _ctx(trend=None)
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert plan.entry_context == {"intraday_trend": {
        "state": "UNKNOWN", "since": None, "would_hold": False, "vwap": None,
        "ema_fast": None, "ema_slow": None}}


def test_numpy_numbers_become_floats_and_nan_becomes_none():
    trend = _trend(it.UP, vwap=float("nan"), fast=np.float64(651.5), slow=np.float32(650.5))
    plan, ctx = _plan(), _ctx(trend=trend)
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    stamp = plan.entry_context["intraday_trend"]
    assert stamp["vwap"] is None
    assert type(stamp["ema_fast"]) is float and type(stamp["ema_slow"]) is float
    json.dumps(plan.entry_context, allow_nan=False)


def test_a_plan_without_an_entry_context_gets_one():
    plan, ctx = _plan(), _ctx(it.NEUTRAL)
    plan.entry_context = None
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert set(plan.entry_context) == {"intraday_trend"}


def test_a_pass_after_an_earlier_hold_stamps_the_release():
    held_at = NOW - timedelta(hours=3, minutes=15)                     # 11:20 ET
    prior = {("AAPL", "bullish", "Confluence"): ig.HoldRef(held_at=held_at, entry=142.10, stop=139.5)}
    plan, ctx = _plan(), _ctx(it.NEUTRAL, mode="on", long_on=True, prior=prior)
    decision = ig.decide_for(plan, ctx)
    ig.stamp_plan(plan, ctx, decision)
    stamp = plan.entry_context["intraday_trend"]
    assert decision.action == "PASS"
    assert (stamp["first_held_at"], stamp["first_entry"], stamp["first_stop"], stamp["released_at"]) == (
        "2026-11-27T16:20:00+00:00", 142.10, 139.5, "2026-11-27T19:35:00+00:00")


def test_a_hold_or_another_key_never_stamps_a_release():
    prior = {("AAPL", "bullish", "Confluence"): ig.HoldRef(held_at=NOW, entry=1.0, stop=0.5)}
    held = _plan()
    ctx = _ctx(it.DOWN, mode="on", long_on=True, prior=prior)
    ig.stamp_plan(held, ctx, ig.decide_for(held, ctx))
    other = _plan(strategy="RSI")
    ig.stamp_plan(other, _ctx(it.NEUTRAL, mode="on", prior=prior),
                  ig.Decision("PASS", False, None))
    for plan in (held, other):
        assert "first_held_at" not in plan.entry_context["intraday_trend"]
