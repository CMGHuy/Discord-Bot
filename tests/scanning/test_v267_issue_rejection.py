"""v267: every confluence/short/outlook issue path rejects on heat before it stores."""
import inspect
import logging
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.edge import issue_gate
from swingbot.core.market import session
from swingbot.core.scanning import outlook_run as orun
from swingbot.core.scanning import scan_run, short_run
from swingbot.core.scanning.outlook_types import OutlookResult
from swingbot.core.scanning.short_funnel import ShortFunnel
from tests.scanning.test_build_alert import alert_env, make_item, make_pass  # noqa: F401 (fixture)
from tests.scanning.test_build_alert_checks import SinkFake
from tests.scanning.test_outlook_run import MONDAY, SUNDAY
from tests.scanning.test_outlook_run import _item as _outlook_item
from tests.scanning.test_short_lane_scan import (  # noqa: F401
    _FakeLog, _ready_item, alert_env as short_alert_env, both_directions, frame, merge_env)

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


class _Log:
    def __init__(self, rows):
        self.rows = rows

    def get_trades(self, **kw):
        return list(self.rows)


class _Store:
    plans: list = []

    def open_plans(self):
        return list(type(self).plans)


class _Confirmations:
    def __init__(self):
        self.revoked = []

    def revoke_confirmation(self, key, value, previous):
        self.revoked.append((key, value, previous))


def _item(paper_logged=True, plan=True):
    return SimpleNamespace(
        paper_logged=paper_logged, previous_confirmed=None,
        plan_v2=SimpleNamespace(plan_id="new", ticker="ZZZ") if plan else None,
        result=SimpleNamespace(ticker="ZZZ", state_key="k", state_value="v"))


def _labels_pass(rows):
    return SimpleNamespace(trade_log=_Log(rows), account_cfg=CFG, fresh_data={},
                           reserve_cap_pct=None, posted={}, require_confirmation=True)


@pytest.fixture
def gate_env(monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)
    _Store.plans = [SimpleNamespace(plan_id=f"r{i}", ticker=f"R{i}", status="PENDING") for i in range(3)]
    monkeypatch.setattr(scan_run, "PlanStore", _Store)


def test_a_breach_is_rejected_logged_and_its_confirmation_revoked(gate_env, caplog):
    confirmations = _Confirmations()
    with caplog.at_level(logging.INFO):
        blocked = scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"ticker": "A", "risk_pct": 3.0}]),
                                          confirmations=confirmations)
    assert blocked is True                                  # 3 open + 3 resting + 1 > 6
    assert "ZZZ: plan rejected (portfolio heat)" in caplog.text
    assert confirmations.revoked == [("k", "v", None)]


def test_room_under_the_cap_issues(gate_env, caplog):
    confirmations = _Confirmations()
    _Store.plans = _Store.plans[:2]
    with caplog.at_level(logging.INFO):
        assert scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"ticker": "A", "risk_pct": 3.0}]),
                                       confirmations=confirmations) is False
    assert "plan rejected" not in caplog.text and confirmations.revoked == []


@pytest.mark.parametrize("item", [_item(paper_logged=False), _item(plan=False)])
def test_a_snapshot_or_planless_item_is_never_gated(gate_env, monkeypatch, item):
    monkeypatch.setattr(scan_run, "PlanStore", lambda: pytest.fail("read the plans"))
    assert scan_run._issue_blocked(item, {}, CFG, trade_log=_Log([])) is False


def test_the_gate_is_off_unless_the_v2_engine_is_on(gate_env, monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    assert scan_run._issue_blocked(_item(), {}, CFG, trade_log=_Log([{"risk_pct": 9.0}])) is False


def test_persist_stamps_ext_eligible_before_the_write(monkeypatch):
    seen = []

    class Store:
        def add(self, plan):
            seen.append(plan.ext_eligible)
    monkeypatch.setattr(scan_run, "PlanStore", Store)
    monkeypatch.setattr(scan_run, "log_plan_armed", lambda plan: None)
    monkeypatch.setattr(issue_gate.ext_brake, "ext_entries_effective", lambda: False)
    plan = SimpleNamespace(plan_id="p1", ticker="AAA", ext_eligible=None)
    scan_run._persist_plan_v2(plan)
    assert seen == [False]


def test_the_confluence_loop_gates_before_it_stores():
    """Preflight 3b: v263 moved the loop body into _build_alert; the gate sits
    after the early labels (hold/suppress still return first) and before the
    plan is stored, stubbed or logged -- on both orders."""
    src = inspect.getsource(scan_run._build_alert)
    gate = src.index("_rejected_at_issue(")
    assert src.index("_apply_alert_labels(item, ap, early=True)") < gate < src.index("_record_paper_trade(")
    assert "_issue_blocked(" in inspect.getsource(scan_run._rejected_at_issue)


def test_a_gate_passed_plan_is_not_heat_flagged_by_its_own_placeholder(gate_env, monkeypatch):
    """Controller 2026-12-06: gate passes -> no heat/cluster flag, size unchanged."""
    _Store.plans = []
    monkeypatch.setattr(scan_run.throttle, "kill_state", lambda: {"on": False})
    book = [{"ticker": "A", "risk_pct": 4.5}]
    item = _item()
    assert scan_run._issue_blocked(item, {}, CFG, trade_log=_Log(book)) is False      # 4.5 + 1 <= 6
    after_log = [*book, {"ticker": "ZZZ", "risk_pct": 1.0, "plan_id": "new"}]       # its own placeholder
    assert scan_run._apply_alert_labels(item, _labels_pass(after_log)) is None
    assert getattr(item, "heat_blocked", None) is None
    assert getattr(item, "cluster_blocked", None) is None


def test_without_own_row_keeps_every_row_for_a_legacy_item():
    rows = [{"ticker": "A", "plan_id": None}, {"ticker": "B", "plan_id": "new"}]
    assert scan_run._without_own_row(rows, _item(plan=False)) == rows
    assert scan_run._without_own_row(rows, _item(plan=False)) is not rows
    assert scan_run._without_own_row(rows, _item()) == [rows[0]]


def test_the_kill_switch_still_labels_a_plan_issued_overnight(monkeypatch):
    """Handoff 1: the throttle never reads the session, so it gates every phase."""
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(session, "session_phase", lambda now=None: session.PHASE_OVERNIGHT)
    monkeypatch.setattr(scan_run.throttle, "kill_state", lambda: {"on": True, "reason": "dd"})
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAA"))
    scan_run._apply_alert_labels(item, _labels_pass([]))
    assert item.kill_switch_blocked == {"on": True, "reason": "dd"}


# --- _build_alert with the real gate (the alert_env fixture stubs it out) ----

@pytest.fixture
def real_gate(alert_env, monkeypatch):
    monkeypatch.setattr(scan_run.issue_gate, "issue_rejection", REAL_ISSUE_REJECTION)
    revoked = []
    monkeypatch.setattr(scan_run.state, "revoke_confirmation",
                        lambda key, value, prev: revoked.append(key))
    resting = [SimpleNamespace(plan_id=f"r{i}", ticker=f"R{i}", status="PENDING") for i in range(3)]
    monkeypatch.setattr(scan_run.PlanStore, "open_plans", lambda self: list(resting), raising=False)
    alert_env.revoked = revoked
    return alert_env


REAL_ISSUE_REJECTION = issue_gate.issue_rejection


@pytest.mark.parametrize("early", [False, True], ids=["off-order", "early-order"])
def test_a_breach_in_build_alert_is_skipped_unstored_and_unposted(real_gate, caplog, early):
    """3 open + 3 resting + 1 > 6: nothing stored, stubbed, logged or posted,
    on the end-of-scan order and on the v263 early-post order alike."""
    sink = SinkFake(real_gate.trace) if early else None
    tlog = real_gate.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(3)])
    ap = make_pass(tlog, sink=sink)
    item = make_item()
    with caplog.at_level(logging.INFO):
        assert scan_run._build_alert(item, ap, None) == "skipped"
    assert real_gate.stored == [] and tlog.logged == [] and ap.alerts == []
    assert "persist" not in real_gate.trace and "embed" not in real_gate.trace
    if early:
        assert sink.stubs == [] and sink.filled == [] and ap.posted == {}
    assert "AAPL: plan rejected (portfolio heat) -- not stored, not posted" in caplog.text
    assert real_gate.revoked == ["AAPL:4w"]
    assert ("trade_decision", "issue_heat") in ap.funnel.records


@pytest.mark.parametrize("early", [False, True], ids=["off-order", "early-order"])
def test_room_under_the_cap_in_build_alert_posts(real_gate, early):
    sink = SinkFake(real_gate.trace) if early else None
    tlog = real_gate.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(2)])
    ap = make_pass(tlog, sink=sink)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"   # 2 + 3 + 1 = 6
    assert real_gate.stored == ["p-AAPL"] and real_gate.revoked == []


def test_a_manual_check_of_a_new_ticker_over_the_cap_is_rejected_without_revoking(real_gate, caplog):
    """!check (require_confirmation=False) of a ticker with no open trade would
    store a live plan, so the gate applies; nothing was confirmed, so nothing
    is revoked."""
    tlog = real_gate.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(3)])
    ap = make_pass(tlog, require_confirmation=False)
    with caplog.at_level(logging.INFO):
        assert scan_run._build_alert(make_item(), ap, None) == "skipped"   # 3 + 3 resting + 1 > 6
    assert real_gate.stored == [] and tlog.logged == [] and ap.alerts == []
    assert "persist" not in real_gate.trace and "embed" not in real_gate.trace
    assert "AAPL: plan rejected (portfolio heat) -- not stored, not posted" in caplog.text
    assert real_gate.revoked == []


def test_a_manual_check_of_an_open_ticker_is_never_gated(real_gate, monkeypatch):
    """!check (require_confirmation=False) of an open ticker logs nothing, so
    it is a snapshot and keeps today's labels."""
    monkeypatch.setattr(scan_run.PlanStore, "open_plans",
                        lambda self: pytest.fail("read the plans"), raising=False)
    tlog = real_gate.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(9)],
                          existing={"id": 1, "ticker": "AAPL", "direction": "bullish"})
    ap = make_pass(tlog, require_confirmation=False)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert real_gate.stored == []


# --- V267-17b: the short lane and the outlook ----------------------------------

def test_the_short_lane_posts_and_logs_nothing_on_a_rejection(short_alert_env, monkeypatch):
    fake, seen = _FakeLog(), []
    monkeypatch.setattr(short_run, "trade_log", fake)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append((item.result.ticker, trade_log, confirmations)) or True)
    assert short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame()) == []
    assert fake.logged == [] and seen == [("AAA", fake, None)]


def test_a_heat_rejected_short_is_funnelled_as_issue_heat(short_alert_env, monkeypatch):
    """Same reason as the long lane; never also counted as a passed decision."""
    monkeypatch.setattr(short_run, "trade_log", _FakeLog())
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked", lambda *a, **k: True)
    funnel = ShortFunnel()
    short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame(), funnel=funnel)
    snap = funnel.snapshot()
    assert snap["bearish/short_universe/broad/trade_decision/issue_heat"] == 1
    assert "bearish/short_universe/broad/trade_decision/ok" not in snap
    assert not any("/send/" in k for k in snap)


def test_the_short_lane_still_posts_when_the_gate_passes(short_alert_env, monkeypatch):
    fake = _FakeLog()
    monkeypatch.setattr(short_run, "trade_log", fake)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked", lambda *a, **k: False)
    alerts = short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame())
    assert len(alerts) == 1 and [t["ticker"] for t in fake.logged] == ["AAA"]


def test_the_short_lane_hands_its_confirmation_store_to_the_gate(short_alert_env, monkeypatch):
    marker, seen = object(), []
    monkeypatch.setattr(short_run, "trade_log", _FakeLog())
    monkeypatch.setattr(short_run, "_rebuild_fn", lambda frames, context: None)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append(confirmations) or True)

    class Requote:
        def __init__(self, items):
            self.items = items

        def iter_fresh(self, items, rebuild=None):
            return iter(items)
    monkeypatch.setattr(short_run, "Requote", Requote)
    short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame(),
                            qualify_context=SimpleNamespace(confirmations=marker))
    assert seen == [marker]


def test_a_heat_rejected_short_revokes_its_dedup_siblings(short_alert_env, monkeypatch):
    """A merged sibling was confirmed too and never posts, so it must re-confirm."""
    store = _Confirmations()
    monkeypatch.setattr(short_run, "trade_log", _FakeLog())
    monkeypatch.setattr(short_run, "_rebuild_fn", lambda frames, context: None)
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked", lambda *a, **k: True)

    class Requote:
        def __init__(self, items):
            self.items = items

        def iter_fresh(self, items, rebuild=None):
            return iter(items)
    monkeypatch.setattr(short_run, "Requote", Requote)
    item = _ready_item(monkeypatch)
    item.cluster_siblings = [SimpleNamespace(
        previous_confirmed=7, result=SimpleNamespace(state_key="sib", state_value="sv"))]
    short_run._build_alerts([item], True, {"AAA": frame()}, frame(),
                            qualify_context=SimpleNamespace(confirmations=store))
    assert store.revoked == [("sib", "sv", 7)]


def test_an_outlook_rejection_issues_no_plan_and_no_card(monkeypatch):
    monkeypatch.setattr(orun, "build_explanation", lambda *a, **k: "why")
    monkeypatch.setattr(orun.scan_run, "_earnings_in_window", lambda *a: None)
    monkeypatch.setattr(orun, "plan_numbers_for_display", lambda plan, legacy: dict(legacy))
    monkeypatch.setattr(orun.account_module, "load_account_config", lambda: CFG)
    seen = []
    monkeypatch.setattr(orun.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append((cfg, trade_log, confirmations)) or True)
    monkeypatch.setattr(orun.short_run, "_log_trade", lambda *a, **k: pytest.fail("stored"))
    monkeypatch.setattr(orun, "_card", lambda *a: pytest.fail("card built"))
    result = OutlookResult(run_date=SUNDAY, target=MONDAY)
    item = _outlook_item("AAPL")
    item.target_confluence = item.stop_confluence = None
    item.combined_from = []
    orun._issue(item, item.plan_v2, result, frames={}, spy=None)
    assert result.plans == [] and result.alerts == []
    assert seen == [(CFG, orun.scan_run.trade_log, None)]


def test_a_gate_passed_short_is_not_heat_flagged_by_its_own_placeholder(monkeypatch):
    """Controller 2026-12-06: gate passes -> no heat/cluster flag, size unchanged."""
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(short_run.throttle, "kill_state", lambda: {"on": False})
    book = [{"ticker": "A", "risk_pct": 4.5}, {"ticker": "ZZZ", "risk_pct": 1.0, "plan_id": "new"}]
    monkeypatch.setattr(short_run, "trade_log", _Log(book))
    item = _item()
    short_run._stamp_risk_flags(item, {}, CFG)
    assert getattr(item, "heat_blocked", None) is None
    assert getattr(item, "cluster_blocked", None) is None
    legacy = _item(plan=False)                     # no v2 plan: every row still counts, 5.5 + 1 > 6
    short_run._stamp_risk_flags(legacy, {}, CFG)
    assert legacy.heat_blocked["allowed"] is False


def test_book_frames_add_the_open_and_resting_tickers_the_short_universe_lacks(monkeypatch):
    """Without a frame a base-watchlist position counts 0 in correlated heat."""
    monkeypatch.setattr(short_run, "trade_log", _Log([{"ticker": "BASE"}, {"ticker": "SHORTU"}]))
    monkeypatch.setattr(short_run.scan_run, "PlanStore", _Store)
    _Store.plans = [SimpleNamespace(plan_id="r", ticker="REST", status="PENDING"),
                    SimpleNamespace(plan_id="a", ticker="ACTV", status="ACTIVE")]
    asked = []
    monkeypatch.setattr(short_run.fetch, "_crawl_latest_data",
                        lambda tickers, _: asked.append(tickers) or {t: "frame" for t in tickers})
    out = short_run._with_book_frames({"SHORTU": "mine"})
    assert asked == [["BASE", "REST"]]
    assert out == {"SHORTU": "mine", "BASE": "frame", "REST": "frame"}


def test_book_frames_cost_nothing_when_the_universe_covers_the_book(monkeypatch):
    monkeypatch.setattr(short_run, "trade_log", _Log([{"ticker": "SHORTU"}]))
    monkeypatch.setattr(short_run.scan_run, "PlanStore", _Store)
    _Store.plans = []
    monkeypatch.setattr(short_run.fetch, "_crawl_latest_data",
                        lambda *a: pytest.fail("fetched"))
    frames = {"SHORTU": "mine"}
    assert short_run._with_book_frames(frames) is frames


def test_book_frames_failure_keeps_the_frames(monkeypatch):
    monkeypatch.setattr(short_run, "trade_log", _Log([{"ticker": "BASE"}]))
    monkeypatch.setattr(short_run.scan_run, "PlanStore", _Store)
    _Store.plans = []

    def boom(*a):
        raise RuntimeError("cache down")
    monkeypatch.setattr(short_run.fetch, "_crawl_latest_data", boom)
    frames = {"SHORTU": "mine"}
    assert short_run._with_book_frames(frames) is frames


def test_the_gate_sees_the_book_frames(short_alert_env, monkeypatch):
    fake, seen = _FakeLog(), []
    monkeypatch.setattr(short_run, "trade_log", fake)
    monkeypatch.setattr(short_run, "_with_book_frames", lambda frames: {**frames, "BASE": "f"})
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked",
                        lambda item, frames, cfg, *, trade_log, confirmations=None:
                        seen.append(sorted(frames)) or True)
    short_run._build_alerts([_ready_item(monkeypatch)], True, {"AAA": frame()}, frame())
    assert seen == [["AAA", "BASE"]]
