"""v259: the intraday gate inside qualify_short_item -- hold, would-hold, release, funnel."""
import ast
import dataclasses
import inspect
import json
import logging
from datetime import date, datetime

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import analyze, outlook_run, qualify, scan_replay
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_short_qualify import (  # noqa: F401
    CANDIDATE, NOW, MemoryState, _context, _items, _no_notice_queue_write, offline, sealed)

LABEL = "bearish/short_universe/isolated"
VOLATILE = ("plan_id", "issued_at")


def _trend(state):
    return it.IntradayTrend(state=state, since=datetime(2025, 1, 10, 11, 15),
                            last_bar_close=datetime(2025, 1, 10, 11, 15), vwap=590.0,
                            ema_fast=589.5, ema_slow=590.5, raw_state=state, reason=None)


def _ictx(state=it.UP, mode="shadow", long_on=False, short_on=False, prior=None):
    return ig.IntradayContext(trend=_trend(state), mode=mode, long_on=long_on,
                              short_on=short_on, now=NOW, session_date=date(2025, 1, 10),
                              prior_holds=prior or {})


def _canon(plan, drop=()):
    data = {k: v for k, v in dataclasses.asdict(plan).items() if k not in VOLATILE}
    data["entry_context"] = {k: v for k, v in (data["entry_context"] or {}).items()
                             if k not in drop}
    return json.dumps(data, sort_keys=True, default=str)


def _run(**over):
    """One fresh item through the gate; no `intraday` keyword = the pre-v259 call."""
    item = _items()[0]
    return item, qualify.qualify_short_item(CANDIDATE, item, _context(**over))


def test_the_context_field_is_last_and_defaults_to_none():
    fields = [f.name for f in dataclasses.fields(qualify.QualifyContext)]
    assert fields[-1] == "intraday"
    assert qualify.QualifyContext.__dataclass_fields__["intraday"].default is None


@pytest.mark.invariant
def test_off_is_byte_identical_and_touches_no_item(sealed):
    base_item, base = _run()
    off_item, off = _run(intraday=None)
    assert isinstance(base, qualify.Accepted) and isinstance(off, qualify.Accepted)
    assert _canon(off.item.plan_v2) == _canon(base.item.plan_v2)
    assert ig.STAMP_KEY not in off.item.plan_v2.entry_context
    assert not hasattr(off_item, "intraday_decision")


def test_shadow_accepts_a_would_hold_and_only_adds_the_stamp(sealed):
    _, base = _run()
    item, verdict = _run(intraday=_ictx(it.UP, "shadow"))
    assert isinstance(verdict, qualify.Accepted)
    assert item.intraday_decision == ig.Decision(ig.PASS, True, ig.REASON_UP)
    stamp = item.plan_v2.entry_context[ig.STAMP_KEY]
    assert (stamp["state"], stamp["would_hold"]) == (it.UP, True)
    assert _canon(item.plan_v2, drop=(ig.STAMP_KEY,)) == _canon(base.item.plan_v2)


def test_on_with_shorts_enabled_holds_and_gives_the_confirmation_back(sealed):
    store = MemoryState()
    item, verdict = _run(intraday=_ictx(it.UP, "on", short_on=True), confirmations=store)
    assert verdict == qualify.Rejected(item, "intraday_trend", ig.REASON_UP)
    assert item.plan_v2.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert all(entry.get("trend") is None for entry in store.entries.values())


@pytest.mark.parametrize("ictx", [
    _ictx(it.UP, "on", long_on=True, short_on=False),      # shorts not enabled: shadow
    _ictx(it.DOWN, "on", long_on=True, short_on=True),     # DOWN never holds a short
    _ictx(it.NEUTRAL, "on", long_on=True, short_on=True),
    _ictx(it.UNKNOWN, "on", long_on=True, short_on=True),
    _ictx(it.OFF_HOURS, "on", long_on=True, short_on=True),
])
def test_only_up_with_shorts_enabled_holds_a_short(sealed, ictx):
    _, verdict = _run(intraday=ictx)
    assert isinstance(verdict, qualify.Accepted)


def test_held_then_neutral_then_issues_on_the_next_confirming_scan(sealed):
    store = MemoryState()
    held_item, held = _run(intraday=_ictx(it.UP, "on", short_on=True), confirmations=store)
    assert held.stage == "intraday_trend"
    prior = {ig.hold_key(held_item.plan_v2): ig.HoldRef(NOW, 235.0, 236.5)}
    item, verdict = _run(intraday=_ictx(it.NEUTRAL, "on", short_on=True, prior=prior),
                         confirmations=store)
    assert isinstance(verdict, qualify.Accepted)               # re-confirmed and issued
    stamp = item.plan_v2.entry_context[ig.STAMP_KEY]
    assert (stamp["first_entry"], stamp["released_at"]) == (235.0, NOW.isoformat())
    _, again = _run(intraday=_ictx(it.NEUTRAL, "on", short_on=True), confirmations=store)
    assert (again.stage, again.reason) == ("confirmation", "awaiting_confirmation")


def test_the_hold_comes_after_the_plan_and_before_the_open_trade_rule(sealed, monkeypatch):
    on = _ictx(it.UP, "on", short_on=True)
    _, verdict = _run(intraday=on, open_tickers=frozenset({"AAA"}))
    assert verdict.stage == "intraday_trend"
    monkeypatch.setattr(analyze, "build_confluence_plan", lambda *a, **k: None)
    _, rejected = _run(intraday=on)
    assert (rejected.stage, rejected.reason) == ("plan", "no_qualifying_target")


def test_the_hold_logs_held_back_never_plan_rejected(sealed, caplog):
    with caplog.at_level(logging.INFO, logger=qualify.log.name):
        _run(intraday=_ictx(it.UP, "on", short_on=True))
    text = caplog.text
    assert "held back" in text and "plan rejected" not in text


def test_an_unmet_item_under_check_has_no_plan_and_is_not_gated(sealed):
    from types import SimpleNamespace
    item = _items()[0]
    item.requirements = [SimpleNamespace(passed=False, label="x", detail="y",
                                         key="min_confluence")]
    verdict = qualify.qualify_short_item(
        CANDIDATE, item, _context(confirmations=None, intraday=_ictx(it.UP, "on", short_on=True)))
    assert isinstance(verdict, qualify.Accepted) and item.intraday_decision is None


def _funnel(verdict):
    funnel = ShortFunnel()
    qualify.record_verdict(funnel, verdict)
    return funnel.snapshot()


def test_an_ordinary_accepted_item_records_no_intraday_row(sealed):
    assert _funnel(_run(intraday=_ictx(it.NEUTRAL))[1]) == {
        f"{LABEL}/plan/ok": 1, f"{LABEL}/rs/ok": 1}
    assert _funnel(_run()[1]) == {f"{LABEL}/plan/ok": 1, f"{LABEL}/rs/ok": 1}


def test_a_would_hold_and_a_hold_record_their_reasons(sealed):
    assert _funnel(_run(intraday=_ictx(it.UP, "shadow"))[1]) == {
        f"{LABEL}/intraday_trend/would_hold_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1}
    assert _funnel(_run(intraday=_ictx(it.UP, "on", short_on=True))[1]) == {
        f"{LABEL}/intraday_trend/intraday_trend_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1}


def test_a_would_hold_then_an_open_trade_records_both(sealed):
    _, verdict = _run(intraday=_ictx(it.UP, "shadow"), open_tickers=frozenset({"AAA"}))
    assert _funnel(verdict) == {
        f"{LABEL}/intraday_trend/would_hold_up": 1, f"{LABEL}/plan/ok": 1,
        f"{LABEL}/rs/ok": 1, f"{LABEL}/trade_decision/existing_trade": 1}


def test_the_stage_lists_agree():
    assert qualify._FUNNEL_STAGES == ("rs", "plan", "intraday_trend", "trade_decision")


@pytest.mark.parametrize("module", [scan_replay, outlook_run])
def test_replay_and_outlook_contexts_carry_no_intraday(module):
    calls = [node for node in ast.walk(ast.parse(inspect.getsource(module)))
             if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "QualifyContext"]
    assert calls, module.__name__
    for call in calls:
        assert "intraday" not in {k.arg for k in call.keywords}
