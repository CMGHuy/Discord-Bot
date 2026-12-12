"""v259 V259-13/13b: the intraday gate on the live base lane (merge loop and requote)."""
import ast
import dataclasses
import logging
from datetime import date, datetime, timezone

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, scan_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import (  # noqa: F401  (long_env is a fixture)
    FRAME, _canon, _long_item, long_env)
from tests.scanning.test_shock_short_lane import _calls, _functions
from tests.scanning.test_short_qualify import MemoryState

NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)          # Tuesday 11:20 ET
SECTOR = {"AAPL": "Information Technology"}
LABEL = "bullish/base/base"


def _ictx(state=it.DOWN, mode="shadow", long_on=False, short_on=False):
    trend = it.IntradayTrend(state=state, since=datetime(2026, 12, 1, 11, 15),
                             last_bar_close=datetime(2026, 12, 1, 11, 15), vwap=651.25,
                             ema_fast=650.5, ema_slow=651.0, raw_state=state, reason=None)
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=NOW, session_date=date(2026, 12, 1))


def _item(key="k"):
    item = _long_item()
    item.result.state_key = key
    item.all_requirements_met, item.candidate_context, item.previous_confirmed = True, None, None
    return item


def _attached(direction="bullish"):
    item = _item()
    scan_run._attach_item_plan(item, "scenario", FRAME, None, None)
    item.plan_v2 = dataclasses.replace(item.plan_v2, direction=direction)
    return item


@pytest.fixture
def store(monkeypatch):
    memory = MemoryState()
    monkeypatch.setattr(scan_run, "state", memory)
    return memory


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _confirm(store, *items):
    for item in items:
        assert store.confirm_or_update(item.result.state_key, item.result.state_value,
                                       required_confirmations=1)


def _keep(item, intraday, funnel, require_confirmation=True):
    kept = []
    scan_run._keep_unless_held(kept, item, intraday, funnel=funnel,
                               require_confirmation=require_confirmation, sector_of=SECTOR)
    return kept


def test_off_appends_exactly_as_before(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    item, funnel = _attached(), ShortFunnel()
    before = _canon(item.plan_v2)
    assert _keep(item, None, funnel) == [item]
    assert _canon(item.plan_v2) == before and ig.STAMP_KEY not in item.plan_v2.entry_context
    assert funnel.snapshot() == {} and holds.rows == [] and not hasattr(item, "intraday_decision")


def test_a_neutral_trend_stamps_and_counts_nothing(long_env, store, holds):
    item, funnel = _attached(), ShortFunnel()
    assert _keep(item, _ictx(it.NEUTRAL), funnel) == [item]
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["state"] == it.NEUTRAL
    assert funnel.snapshot() == {} and holds.rows == []


@pytest.mark.parametrize("mode, long_on, kept, reason, row_mode", [
    ("shadow", False, True, "would_hold_down", "shadow"),
    ("shadow", True, True, "would_hold_down", "shadow"),
    ("on", False, True, "would_hold_down", "shadow"),       # a disabled direction is shadow
    ("on", True, False, "intraday_trend_down", "on"),
])
def test_a_long_against_a_down_trend(long_env, store, holds, mode, long_on, kept, reason, row_mode):
    item, funnel = _attached(), ShortFunnel()
    _confirm(store, item)
    assert (_keep(item, _ictx(it.DOWN, mode, long_on), funnel) == [item]) is kept
    assert funnel.snapshot() == {f"{LABEL}/intraday_trend/{reason}": 1}
    assert [(r["reason"], r["mode"], r["sector"]) for r in holds.rows] == [
        ("intraday_trend_down", row_mode, "Information Technology")]
    assert (store.confirmed_value("k") is None) is (not kept)


def test_a_hold_logs_held_back_never_plan_rejected(long_env, store, holds, caplog):
    with caplog.at_level(logging.INFO):
        _keep(_attached(), _ictx(it.DOWN, "on", long_on=True), ShortFunnel())
    assert "held back" in caplog.text and "plan rejected" not in caplog.text


def test_under_check_a_hold_drops_but_revokes_nothing(long_env, store, holds):
    item = _attached()
    _confirm(store, item)
    assert _keep(item, _ictx(it.DOWN, "on", long_on=True), ShortFunnel(), False) == []
    assert store.confirmed_value("k") == item.result.state_value


def test_a_base_lane_short_is_held_only_by_an_up_trend(long_env, store, holds):
    on = dict(mode="on", long_on=True, short_on=True)
    assert _keep(_attached("bearish"), _ictx(it.DOWN, **on), ShortFunnel()) != []
    assert _keep(_attached("bearish"), _ictx(it.UP, **on), ShortFunnel()) == []


def test_an_item_without_a_plan_is_kept_untouched(long_env, store, holds):
    item = _item()
    assert _keep(item, _ictx(it.DOWN, "on", long_on=True), ShortFunnel()) == [item]
    assert item.intraday_decision is None and holds.rows == []


def test_the_scan_reads_the_snapshot_once_and_keeps_through_the_helper():
    fns = _functions(scan_run)
    assert [n for n, fn in fns.items() if _calls(fn, "context_for_pass")] == ["_sync_run_scan"]
    (read,) = _calls(fns["_sync_run_scan"], "context_for_pass")
    assert ast.unparse(read) == "intraday_scan.context_for_pass()"
    (keep,) = _calls(fns["_merge_ticker"], "_keep_unless_held")
    assert [ast.unparse(a) for a in keep.args] == ["kept", "item", "ctx.intraday"]
    assert {k.arg: ast.unparse(k.value) for k in keep.keywords} == {
        "funnel": "ctx.funnel", "require_confirmation": "ctx.require_confirmation",
        "sector_of": "ctx.sector_of_ticker"}
    (mctx,) = _calls(fns["_sync_run_scan"], "_MergeCtx")
    assert {k.arg: ast.unparse(k.value) for k in mctx.keywords}["intraday"] == "intraday"
    assert not _calls(fns["_sync_run_scan"], "gate_plan")


from swingbot.core.planning.rebuild import RebuildOutcome                         # noqa: E402
from tests.scanning.test_shock_plans_byte_identical import PRICE, _attach_on_rebuild  # noqa: E402
from tests.scanning.test_shock_state_stamp import _strategy, strategy_env  # noqa: E402,F401


def _rebuild(item, **kwargs):
    return scan_run._rebuild_item(item, PRICE, fresh_data={"AAPL": FRAME}, regimes=None,
                                  regime=None, require_confirmation=True, **kwargs)


@pytest.mark.invariant
def test_the_requote_under_off_is_byte_identical(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    pre, off = _item(), _item()
    assert _rebuild(pre).kept and _rebuild(off, intraday=None, sector_of=SECTOR).kept
    assert _canon(off.plan_v2) == _canon(pre.plan_v2) and holds.rows == []
    assert ig.STAMP_KEY not in off.plan_v2.entry_context


def test_the_requote_restamps_the_rebuilt_plan_and_writes_one_row_per_pass(
        long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item, ctx = _attached(), _ictx(it.DOWN, "shadow")
    _keep(item, ctx, ShortFunnel())
    merged_plan = item.plan_v2
    out = _rebuild(item, intraday=ctx, sector_of=SECTOR)
    assert out.kept and item.plan_v2 is not merged_plan
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert len(holds.rows) == 1                     # the requote's insert lost on held_at


def test_a_requote_hold_revokes_the_item_and_its_siblings(long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item, sib = _item(), _item("k2")
    _confirm(store, item, sib)
    item.cluster_siblings = [sib]
    out = _rebuild(item, intraday=_ictx(it.DOWN, "on", long_on=True), sector_of=SECTOR)
    assert (out.kept, out.reason, out.price) == (False, ig.REASON_DOWN, PRICE)
    assert item.plan_v2_rejected is None and item.intraday_decision.action == ig.HOLD
    assert store.confirmed_value("k") is None and store.confirmed_value("k2") is None


def test_a_requote_pass_keeps_the_outcome(long_env, store, holds, monkeypatch):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    item = _item()
    out = _rebuild(item, intraday=_ictx(it.NEUTRAL, "on", long_on=True), sector_of=SECTOR)
    assert out.kept and out.reason is None and item.intraday_decision.action == ig.PASS


def test_a_dropped_rebuild_is_never_gated(long_env, store, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated a drop"))
    monkeypatch.setattr(scan_run.rebuild, "rebuild_before_post",
                        lambda item, price, **k: RebuildOutcome(False, "rebuild:no_scenario", price))
    out = _rebuild(_item(), intraday=_ictx(it.DOWN, "on", long_on=True))
    assert (out.kept, out.reason) == (False, "rebuild:no_scenario")


def test_the_scan_threads_the_snapshot_into_the_requote_and_the_strategy_pass():
    fn = _functions(scan_run)["_sync_run_scan"]
    seen = {}
    for node in _calls(fn, "_AlertPass") + _calls(fn, "_maybe_run_strategy_pass"):
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        keywords = {k.arg: ast.unparse(k.value) for k in node.keywords}
        seen[name] = (keywords.get("intraday"), keywords.get("sector_of"))
    assert seen == {"_AlertPass": ("intraday", "sector_of_ticker"),
                    "_maybe_run_strategy_pass": ("intraday", None)}
    # v263: the rebuild partial moved to _rebuild_fn and reads both off the pass.
    (partial,) = _calls(_functions(scan_run)["_rebuild_fn"], "partial")
    keywords = {k.arg: ast.unparse(k.value) for k in partial.keywords}
    assert (keywords["intraday"], keywords["sector_of"]) == ("ap.intraday", "ap.sector_of")


def test_the_strategy_pass_runner_accepts_the_snapshot(strategy_env):
    _strategy(intraday=None)
    _strategy(intraday=_ictx())
