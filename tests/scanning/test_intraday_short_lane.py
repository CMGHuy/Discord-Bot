"""v259 V259-12: the intraday gate on the live SHORT lane and its requote rebuild."""
import dataclasses
import json
import logging
from datetime import date, datetime, timedelta

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.planning.rebuild import RebuildOutcome
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, short_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import PRICE, _attach_on_rebuild
from tests.scanning.test_shock_short_lane import _calls, _functions, _lane_inputs
from tests.scanning.test_short_qualify import (  # noqa: F401  (offline, sealed, autouse are fixtures)
    NOW, MemoryState, _context, _items, _lane, _no_notice_queue_write, _stock, offline, sealed)

LABEL = "bearish/short_universe/isolated"
LATER = NOW + timedelta(minutes=5)
VOLATILE = ("plan_id", "issued_at")
LANE = {"sector_of": {}, "etf_symbol_of": {}, "sector_frames": {}, "spy": None,
        "regime": None, "regimes": None}


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _ictx(state=it.UP, mode="shadow", short_on=False, prior=None, now=NOW):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=False, short_on=short_on,
                              now=now, session_date=date(2025, 1, 10), prior_holds=prior or {})


CTX = _ictx()


def _canon(plan):
    doc = {k: v for k, v in dataclasses.asdict(plan).items() if k not in VOLATILE}
    return json.dumps(doc, sort_keys=True, default=str)


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _run(extra, require_confirmation=False, funnel=None):
    lane = {**_lane(funnel), **extra}
    return short_run._qualified_items(_items(), require_confirmation, {"AAA": _stock()}, lane)


def test_the_lane_state_reads_the_snapshot_once(monkeypatch):
    runs = []
    monkeypatch.setattr(short_run.shock_scan, "current_label", lambda **k: None)
    monkeypatch.setattr(short_run.regime_scan, "regime_for_pass", lambda **k: None)
    monkeypatch.setattr(intraday_scan, "context_for_pass",
                        lambda *a, **k: runs.append((a, k)) or CTX)
    lane = short_run._lane_state(*_lane_inputs(monkeypatch), None)
    assert runs == [((), {})] and lane["intraday"] is CTX


def test_under_off_the_lane_state_fetches_nothing(monkeypatch):
    monkeypatch.setattr(short_run.shock_scan, "current_label", lambda **k: None)
    monkeypatch.setattr(short_run.regime_scan, "regime_for_pass", lambda **k: None)
    monkeypatch.setattr(intraday_scan.spy_intraday, "fetch_spy_15m",
                        lambda *a, **k: pytest.fail("fetched under off"))
    assert short_run._lane_state(*_lane_inputs(monkeypatch), None)["intraday"] is None


def test_the_short_run_reads_the_snapshot_only_at_its_lane_entry():
    fns = _functions(short_run)
    readers = [name for name, fn in fns.items() if _calls(fn, "context_for_pass")]
    assert readers == ["_lane_state"]
    assert len(_calls(fns["_lane_state"], "context_for_pass")) == 1


@pytest.mark.parametrize("lane, expected", [({**LANE, "intraday": CTX}, CTX),
                                            ({**LANE, "intraday": None}, None), (LANE, None)])
def test_the_qualify_context_takes_the_snapshot_from_the_lane(lane, expected):
    assert short_run._qualify_context(False, {}, lane).intraday is expected


def test_the_bare_context_carries_the_snapshot():
    assert short_run._bare_context({}).intraday is None
    assert short_run._bare_context({}, intraday=CTX).intraday is CTX


@pytest.mark.invariant
def test_off_is_byte_identical_and_writes_nothing(offline, holds):
    funnels = (ShortFunnel(), ShortFunnel())
    pre, off = _run({}, funnel=funnels[0]), _run({"intraday": None}, funnel=funnels[1])
    assert [_canon(i.plan_v2) for i in off] == [_canon(i.plan_v2) for i in pre]
    assert len(off) == 2 and all(ig.STAMP_KEY not in i.plan_v2.entry_context for i in off)
    assert not any(hasattr(i, "intraday_decision") for i in off)
    assert funnels[1].snapshot() == funnels[0].snapshot() and holds.rows == []


def test_shadow_keeps_every_item_stamps_it_and_records_the_would_hold(offline, holds):
    funnel = ShortFunnel()
    kept = _run({"intraday": _ictx(it.UP, "shadow")}, funnel=funnel)
    assert len(kept) == 2
    assert all(i.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True for i in kept)
    assert funnel.snapshot()[f"{LABEL}/intraday_trend/would_hold_up"] == 2
    assert sorted((r["horizon"], r["reason"], r["mode"], r["sector"]) for r in holds.rows) == [
        ("3m", "intraday_trend_up", "shadow", None), ("4w", "intraday_trend_up", "shadow", None)]


def test_on_holds_revokes_then_releases_on_the_next_confirming_scan(offline, holds):
    funnel = ShortFunnel()
    assert _run({"intraday": _ictx(it.UP, "on", short_on=True)}, True, funnel) == []
    assert funnel.snapshot()[f"{LABEL}/intraday_trend/intraday_trend_up"] == 2
    assert all(entry.get("trend") is None for entry in offline.entries.values())
    prior = {(r["ticker"], r["direction"], r["strategy"]):
             ig.HoldRef(r["held_at"], r["entry"], r["stop"]) for r in holds.rows}
    kept = _run({"intraday": _ictx(it.NEUTRAL, "on", short_on=True, prior=prior, now=LATER)},
                True)
    assert len(kept) == 2                                  # re-confirmed, issued
    stamps = [i.plan_v2.entry_context[ig.STAMP_KEY] for i in kept]
    assert all(s["released_at"] == LATER.isoformat() for s in stamps)
    assert sorted(r["reason"] for r in holds.rows) == [
        "intraday_trend_up", "intraday_trend_up", "released", "released"]


def _rebuilt(monkeypatch, context, item=None):
    _attach_on_rebuild(monkeypatch, short_run, lambda each: each.plan)
    item = item or _items()[0]
    return item, short_run._rebuild_fn({"AAA": _stock()}, context)(item, PRICE)


def test_the_requote_restamps_the_rebuilt_plan(sealed, holds, monkeypatch):
    item, out = _rebuilt(monkeypatch, _context(intraday=_ictx(it.UP, "shadow")))
    assert out.kept and item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert [(r["reason"], r["mode"]) for r in holds.rows] == [("intraday_trend_up", "shadow")]


@pytest.mark.invariant
def test_the_requote_under_off_is_byte_identical(sealed, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan",
                        lambda *a, **k: pytest.fail("gated under off"))
    pre_item, pre = _rebuilt(monkeypatch, _context())
    off_item, off = _rebuilt(monkeypatch, _context(intraday=None))
    assert pre.kept and off.kept and _canon(off_item.plan_v2) == _canon(pre_item.plan_v2)
    assert ig.STAMP_KEY not in off_item.plan_v2.entry_context and holds.rows == []


def test_a_requote_hold_revokes_the_item_and_its_siblings(sealed, holds, monkeypatch, caplog):
    store = MemoryState()
    item, sib = _items()
    for each in (item, sib):
        each.previous_confirmed = None
        assert store.confirm_or_update(each.result.state_key, each.result.state_value,
                                       required_confirmations=1)
    item.cluster_siblings = [sib]
    context = _context(confirmations=store, intraday=_ictx(it.UP, "on", short_on=True))
    with caplog.at_level(logging.INFO):
        _, out = _rebuilt(monkeypatch, context, item)
    assert (out.kept, out.reason, out.price) == (False, ig.REASON_UP, PRICE)
    assert item.intraday_decision.action == ig.HOLD and item.plan_v2_rejected is None
    assert all(entry.get("trend") is None for entry in store.entries.values())
    assert "held back" in caplog.text and "plan rejected" not in caplog.text


def test_a_dropped_rebuild_is_never_gated(sealed, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated a drop"))
    monkeypatch.setattr(short_run.rebuild, "rebuild_before_post",
                        lambda item, price, **k: RebuildOutcome(False, "rebuild:no_scenario", price))
    out = short_run._rebuild_fn({"AAA": _stock()}, _context(intraday=CTX))(_items()[0], PRICE)
    assert (out.kept, out.reason) == (False, "rebuild:no_scenario")
