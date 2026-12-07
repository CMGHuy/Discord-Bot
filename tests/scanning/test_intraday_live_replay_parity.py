"""v259 V259-15: the live and replay base lanes hold and pass the same set under one
snapshot, and long decisions are byte-identical whichever way INTRADAY_TREND_SHORT is set.

The replay side is built explicitly (Plan A threads no snapshot into scan_replay): the
replay's own base-lane loop over a QualifyContext the test hands the snapshot. Both
sides build the plan the way they did before v259, so the comparison isolates the gate."""
import dataclasses
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan, qualify, scan_replay, scan_run
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_intraday_base_lane import SECTOR, _attached, _item
from tests.scanning.test_intraday_scan import FakeFlips, FakeHolds
from tests.scanning.test_shock_plans_byte_identical import (  # noqa: F401  (long_env is a fixture)
    FRAME, PRICE, _attach_on_rebuild, _canon, long_env)
from tests.scanning.test_short_qualify import (  # noqa: F401  (offline, autouse are fixtures)
    _context, _items, _no_notice_queue_write, offline)

pytestmark = pytest.mark.invariant

DAY = "2025-01-10"
PASS_NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)     # Tuesday 11:20 ET
KEPT = {"4w": "kept", "3m": "kept"}
HELD = {"4w": "intraday_trend", "3m": "intraday_trend"}


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _snapshot(state, mode, long_on, short_on):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=long_on,
                              short_on=short_on, now=datetime(2025, 1, 10, 16, 20,
                                                              tzinfo=timezone.utc),
                              session_date=date(2025, 1, 10))


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _base_items():
    """The real-bars scenarios as base-lane items (a base item carries no candidate)."""
    items = _items()
    for item in items:
        item.candidate_context = None
    return items


def _trends(store):
    return {key: entry.get("trend") for key, entry in store.entries.items()}


def _stamps(items):
    return [item.plan_v2.entry_context[ig.STAMP_KEY] for item in items]


def _outcome(items, kept, stages):
    out = {item.result.horizon_key: "kept" for item in kept}
    dropped = [item for item in items if all(item is not k for k in kept)]
    out.update({item.result.horizon_key: stage for item, stage in zip(dropped, stages)})
    return out


def _replay(ictx):
    lane = scan_replay._Lane("base")
    context = dataclasses.replace(_context(confirmations=lane.confirmations), intraday=ictx)
    items = _base_items()
    kept = scan_replay._qualified(items, context, lane, DAY)
    return _outcome(items, kept, [e.stage for e in lane.excluded]), kept, _trends(lane.confirmations)


def _live(ictx, store):
    """Confirm, RS and plan as before v259 (gate off), then the live merge loop's tail."""
    items, kept = _base_items(), []
    before = _context(confirmations=store)
    for item in items:
        assert isinstance(qualify.qualify_short_item(None, item, before), qualify.Accepted)
        scan_run._keep_unless_held(kept, item, ictx, funnel=ShortFunnel(),
                                   require_confirmation=True, sector_of={})
    stages = ["intraday_trend"] * (len(items) - len(kept))
    return _outcome(items, kept, stages), kept, _trends(store)


@pytest.mark.parametrize("state, mode, long_on, short_on, expected", [
    pytest.param(it.UP, "on", False, True, HELD, id="on-up-holds-shorts"),
    pytest.param(it.UP, "shadow", True, True, KEPT, id="shadow-never-holds"),
    pytest.param(it.UP, "on", True, False, KEPT, id="shorts-disabled-act-as-shadow"),
    pytest.param(it.DOWN, "on", True, True, KEPT, id="down-never-holds-a-short"),
    pytest.param(it.NEUTRAL, "on", True, True, KEPT, id="neutral"),
    pytest.param(it.OFF_HOURS, "on", True, True, KEPT, id="off-hours"),
])
def test_live_and_replay_base_lanes_hold_and_pass_the_same_set(
        offline, holds, state, mode, long_on, short_on, expected):
    ictx = _snapshot(state, mode, long_on, short_on)
    live, live_kept, live_trends = _live(ictx, offline)
    replay, replay_kept, replay_trends = _replay(ictx)
    assert live == replay == expected
    assert live_trends == replay_trends          # a hold gave the confirmation back on both
    assert _stamps(live_kept) == _stamps(replay_kept)


@pytest.mark.parametrize("state", [it.UP, it.DOWN, it.NEUTRAL])
@pytest.mark.parametrize("mode, long_on", [("shadow", False), ("on", True), ("on", False)])
def test_a_long_gets_the_same_decision_and_stamp_on_both_lanes(
        long_env, offline, holds, state, mode, long_on):
    ictx = _snapshot(state, mode, long_on, True)
    live, replay, kept = _attached(), _attached(), []
    scan_run._keep_unless_held(kept, live, ictx, funnel=ShortFunnel(),
                               require_confirmation=False, sector_of={})
    context = qualify.QualifyContext(frames={}, spy=None, sector_of={}, etf_symbol_of={},
                                     sector_frames={}, regime=None, regimes=None, intraday=ictx)
    held = qualify._intraday_hold(replay, context)
    assert live.intraday_decision == replay.intraday_decision
    assert (kept == []) is (held is not None)
    assert _stamps([live]) == _stamps([replay])


def _pass_snapshot(monkeypatch, state, mode, long_on, short_on):
    """The real context_for_pass under the three switches, the reader stubbed to `state`."""
    monkeypatch.setattr(it, "classify", lambda bars, *, now_et, session: _trend(state))
    monkeypatch.setattr(it, "usable_bars", lambda bars, *, now_et: bars)
    monkeypatch.setattr(it, "flips", lambda bars, session: [])
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", long_on)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", short_on)
    ctx = intraday_scan.context_for_pass(PASS_NOW, fetch=lambda now_et: "BARS",
                                         flips_repo=FakeFlips(), holds_repo=FakeHolds())
    assert ctx is not None and (ctx.mode, ctx.short_on) == (mode, short_on)
    return ctx


def _long_lanes(ctx, rows):
    """(kept, canonical plan) at the merge loop and at the requote, plus the hold rows."""
    merged, kept = _attached(), []
    scan_run._keep_unless_held(kept, merged, ctx, funnel=ShortFunnel(),
                               require_confirmation=True, sector_of=SECTOR)
    requoted = _item()
    out = scan_run._rebuild_item(requoted, PRICE, fresh_data={"AAPL": FRAME}, regimes=None,
                                 regime=None, require_confirmation=True, intraday=ctx,
                                 sector_of=SECTOR)
    return [(bool(kept), _canon(merged.plan_v2)), (out.kept, _canon(requoted.plan_v2)),
            [dict(row) for row in rows]]


@pytest.mark.parametrize("state", [it.UP, it.DOWN, it.NEUTRAL])
@pytest.mark.parametrize("mode, long_on", [("shadow", False), ("on", True), ("on", False)])
def test_long_decisions_are_byte_identical_with_the_short_rule_toggled(
        long_env, offline, monkeypatch, state, mode, long_on):
    _attach_on_rebuild(monkeypatch, scan_run, lambda item: "rebuilt")
    runs = []
    for short_on in (False, True):
        rows = FakeHolds()
        monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda rows=rows: rows)
        runs.append(_long_lanes(_pass_snapshot(monkeypatch, state, mode, long_on, short_on),
                                rows.rows))
    assert runs[0] == runs[1]
    held = (state, mode, long_on) == (it.DOWN, "on", True)
    assert runs[0][0][0] is (not held) and runs[0][1][0] is (not held)
