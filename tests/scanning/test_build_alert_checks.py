"""V263-7: the early order (labels before persist, reserve hold, suppression,
outbox sink). The `off` order is V263-6's and must not move."""
import logging

import pytest

import swingbot.config as config
from swingbot.core.db import write_failure
from swingbot.core.scanning import scan_run
from tests.scanning.test_build_alert import alert_env, make_item, make_pass  # noqa: F401 (fixture)

EARLY = ["heat", "cluster", "kill", "persist", "stub", "log_trade", "chart", "embed", "fill",
         "secondary"]


class SinkFake:
    def __init__(self, trace, fail=False):
        self.trace, self.fail, self.stubs, self.filled = trace, fail, [], []
        self.posted = []          # EarlySink.posted, read by _early_skip

    def stub(self, plan, analysed_at):
        self.trace.append("stub")
        if self.fail:
            raise write_failure.StoreWriteHalt("outbox down")
        self.stubs.append((plan.plan_id, analysed_at))
        return f"ev-{plan.plan_id}"

    def fill(self, event_id, alert):
        self.trace.append("fill")
        self.filled.append((event_id, alert))


def _open(n):
    return [{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(n)]


@pytest.fixture
def seen(alert_env, monkeypatch):
    out = {"emitted": [], "noted": [], "revoked": []}
    monkeypatch.setattr(scan_run.events, "emit",
                        lambda name, **f: out["emitted"].append((name, f)))
    monkeypatch.setattr(scan_run.scan_events, "note_analysed",
                        lambda plan_id, at: out["noted"].append((plan_id, at)))
    monkeypatch.setattr(scan_run.state, "revoke_confirmation",
                        lambda key, value, prev: out["revoked"].append(key))
    return out


def test_the_early_order_labels_before_persist_and_counts_the_candidate_once(alert_env, seen):
    item = make_item(analysed_at=1000.0)
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), sink=sink)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == EARLY
    assert getattr(item, "heat_blocked", None) is None          # 5 % open + 1 % candidate = cap
    assert sink.stubs == [("p-AAPL", 1000.0)]
    assert sink.filled == [("ev-p-AAPL", ("embed", "chart.png", item.plan_v2, "simple"))]
    assert ap.alerts == [] and ap.posted == {"AAPL": 72}
    assert seen["noted"] == [("p-AAPL", 1000.0)]


def test_the_off_order_ignores_reserve_and_posted(alert_env, seen):
    alert_env.cluster.update(cluster=["MSFT"], correlated_heat=3.0)
    item = make_item(analysed_at=1000.0)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), reserve_cap_pct=1.0,
                   posted={"MSFT": 80.0})
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == ["persist", "log_trade", "chart", "heat", "cluster", "kill",
                               "embed", "secondary"]
    assert getattr(item, "heat_blocked", None) is None          # v267: own row not counted
    assert item.cluster_blocked["cluster"] == ["MSFT"]
    assert ap.suppressed == [] and seen["emitted"] == [] and len(ap.alerts) == 1
    assert seen["noted"] == [("p-AAPL", 1000.0)]


def test_a_plan_that_dips_into_the_reserve_is_held(alert_env, seen, caplog):
    item = make_item()
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(4)), sink=sink, reserve_cap_pct=4.5)
    with caplog.at_level(logging.INFO, logger=scan_run.log.name):
        assert scan_run._build_alert(item, ap, None) == "held"
    assert alert_env.trace == ["heat"] and alert_env.stored == []
    assert sink.stubs == [] and ap.alerts == [] and ap.posted == {}
    assert seen["revoked"] == [] and getattr(item, "heat_blocked", None) is None
    assert ap.funnel.records == []
    assert "reserve cap 4.50%) AAPL score=72" in caplog.text


def test_a_plan_inside_the_reserve_posts_early(alert_env, seen):
    ap = make_pass(alert_env.tlog(open_trades=_open(3)), sink=SinkFake(alert_env.trace),
                   reserve_cap_pct=4.5)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert ap.posted == {"AAPL": 72}


def test_without_a_reserve_the_early_order_flags_over_the_cap(alert_env, seen):
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=_open(6)), sink=SinkFake(alert_env.trace))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.heat_blocked["open_heat"] == 6.0


def test_a_sibling_of_a_posted_plan_is_suppressed(alert_env, seen):
    alert_env.cluster.update(cluster=["MSFT", "NVDA", "XOM"], correlated_heat=3.0)
    item, sib = make_item(), make_item(score=60)
    sib.result.state_key = "AAPL:2w"
    item.cluster_siblings = [sib]
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink, posted={"MSFT": 80.0, "NVDA": 90.0})
    assert scan_run._build_alert(item, ap, None) == "suppressed"
    row = {"ticker": "AAPL", "by_ticker": "NVDA", "score": 72, "by_score": 90.0}
    assert ap.suppressed == [row]
    assert seen["emitted"] == [("alert.suppressed", row)]
    assert seen["revoked"] == ["AAPL:4w", "AAPL:2w"]
    assert item.plan_v2_rejected == "cluster_suppressed"
    assert alert_env.trace == ["heat", "cluster"] and alert_env.stored == []
    assert sink.stubs == [] and ap.posted == {"MSFT": 80.0, "NVDA": 90.0}


def test_a_cluster_full_of_old_trades_is_flagged_not_suppressed(alert_env, seen):
    alert_env.cluster.update(cluster=["XOM"], correlated_heat=3.0)
    item = make_item()
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace), posted={"MSFT": 80.0})
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.cluster_blocked["cluster"] == ["XOM"] and ap.suppressed == []


def test_the_kill_label_is_set_before_persist(alert_env, seen):
    alert_env.kill.update(on=True, reason="dd")
    item = make_item()
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert item.kill_switch_blocked["on"] is True
    assert alert_env.trace.index("kill") < alert_env.trace.index("persist")


def test_without_a_live_plan_the_sink_is_not_used(alert_env, seen, monkeypatch):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "off")
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink)
    assert scan_run._build_alert(make_item(analysed_at=1000.0), ap, None) == "alerted"
    assert alert_env.trace == ["log_trade", "chart", "heat", "cluster", "kill", "embed",
                               "secondary"]
    assert sink.stubs == [] and len(ap.alerts) == 1 and ap.posted == {}
    assert seen["noted"] == []


def test_an_unstamped_item_registers_no_analysed_time(alert_env, seen):
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace))
    scan_run._build_alert(make_item(analysed_at=None), ap, None)
    assert seen["noted"] == []


def test_an_outbox_halt_stops_before_log_trade(alert_env, seen):
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace, fail=True))
    with pytest.raises(write_failure.StoreWriteHalt):
        scan_run._build_alert(make_item(), ap, None)
    assert alert_env.trace[-2:] == ["persist", "stub"] and "log_trade" not in alert_env.trace


def test_an_unlogged_early_item_writes_no_stub_and_queues_its_alert(alert_env, seen, monkeypatch):
    monkeypatch.setattr(scan_run, "paper_trade_decision", lambda item, open_: (False, "declined"))
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert sink.stubs == [] and sink.filled == []
    assert len(ap.alerts) == 1 and ap.posted == {}
    assert "persist" not in alert_env.trace and "log_trade" not in alert_env.trace


# --- branch review 3: an opposite open trade (a possible reversal) waits for the end pass ---

class _Requote:
    def __init__(self, items):
        self.items = items

    def iter_fresh(self, items, rebuild=None):
        yield from items


@pytest.fixture
def flips(alert_env, monkeypatch):
    """A reversal the guards approve; `settled` records every trade closed for it."""
    from types import SimpleNamespace
    from swingbot.core.scanning import fetch
    settled = []
    monkeypatch.setattr(scan_run, "Requote", _Requote)
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason="flip"))
    monkeypatch.setattr(scan_run, "reversals_for_ticker", lambda trades, ticker: [])
    monkeypatch.setattr(fetch, "get_current_price", lambda ticker, allow_stale: 101.0)
    monkeypatch.setattr(scan_run, "_settle_reversal",
                        lambda log, trade, price: settled.append(trade["id"]) or {"status": "closed"})
    return settled


def _ectx(ap):
    from types import SimpleNamespace
    return SimpleNamespace(ap=ap, requotes=[], rebuild=None, end_items=[], held=[])


BEARISH_OPEN = {"id": 7, "ticker": "AAPL", "direction": "bearish", "risk_pct": 1.0}


def test_an_early_flip_a_cluster_conflict_would_suppress_closes_nothing(alert_env, seen, flips):
    alert_env.cluster.update(cluster=["MSFT"], correlated_heat=3.0)
    item = make_item()
    ap = make_pass(alert_env.tlog(existing=BEARISH_OPEN), sink=SinkFake(alert_env.trace),
                   posted={"MSFT": 80.0})
    ectx = _ectx(ap)
    scan_run._early_item(item, ectx)
    assert flips == [] and ap.reversed_count == 0          # the old trade is still open
    assert ectx.end_items == [item] and ap.suppressed == [] and alert_env.trace == []


def test_an_early_flip_the_reserve_would_hold_closes_nothing(alert_env, seen, flips):
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=_open(4), existing=BEARISH_OPEN),
                   sink=SinkFake(alert_env.trace), reserve_cap_pct=4.5)
    ectx = _ectx(ap)
    scan_run._early_item(item, ectx)
    assert flips == [] and ectx.end_items == [item] and ectx.held == []


def test_the_end_pass_then_settles_the_flip_and_opens_it(alert_env, seen, flips):
    alert_env.cluster.update(cluster=["MSFT"], correlated_heat=3.0)
    item = make_item()
    ap = make_pass(alert_env.tlog(existing=BEARISH_OPEN), posted={"MSFT": 80.0})   # sink cleared
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert flips == [7] and item.cluster_blocked["cluster"] == ["MSFT"]


def test_a_same_direction_open_trade_is_still_skipped_early(alert_env, seen, flips):
    item = make_item()
    ap = make_pass(alert_env.tlog(existing=dict(BEARISH_OPEN, direction="bullish")),
                   sink=SinkFake(alert_env.trace))
    ectx = _ectx(ap)
    scan_run._early_item(item, ectx)
    assert ectx.end_items == [] and ap.skipped_already_open == 1


def test_a_manual_scan_never_routes_a_flip(alert_env, seen, flips):
    ap = make_pass(alert_env.tlog(existing=BEARISH_OPEN), sink=SinkFake(alert_env.trace),
                   require_confirmation=False)
    assert scan_run._reversal_candidate(make_item(), ap) is False


# --- branch review 7: a plan write that failed without halting -----------------------

@pytest.fixture
def unstored(alert_env, monkeypatch):
    class Refusing:
        def add(self, plan):
            alert_env.trace.append("persist")
            raise ValueError("plan rejected by the store")

        def open_plans(self):          # v267 issue gate: no resting plans
            return []

    monkeypatch.setattr(scan_run, "PlanStore", Refusing)


def test_an_early_plan_that_was_not_stored_goes_to_the_end_pass(alert_env, seen, unstored):
    item = make_item()
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink)
    ectx = _ectx(ap)
    scan_run._early_item_safe(item, ectx)
    assert ectx.end_items == [item] and getattr(item, "stored_plan_id", None) is None
    assert sink.stubs == [] and "stub" not in alert_env.trace
    assert "log_trade" not in alert_env.trace and ap.posted == {}


def test_the_off_order_still_logs_and_posts_an_unstored_plan(alert_env, seen, unstored):
    ap = make_pass(alert_env.tlog())
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert "log_trade" in alert_env.trace and len(ap.alerts) == 1


def test_persist_reports_whether_the_plan_was_stored(alert_env, monkeypatch):
    from types import SimpleNamespace
    plan = SimpleNamespace(plan_id="p1", ticker="AAPL", quote_age_s=None)
    assert scan_run._persist_plan_v2(plan) is True

    class Refusing:
        def add(self, plan):
            raise ValueError("no")

    monkeypatch.setattr(scan_run, "PlanStore", Refusing)
    assert scan_run._persist_plan_v2(plan) is False


# --- branch review 10: a stored plan with no trade and no alert is cancelled ---------

class FailingSink(SinkFake):
    def stub(self, plan, analysed_at):
        self.trace.append("stub")
        raise ValueError("conflicting_event")      # not a halt


@pytest.fixture
def book(alert_env, monkeypatch):
    """A PlanStore whose stored plans can be read back and updated."""
    from types import SimpleNamespace
    plans = {}

    class Store:
        def add(self, plan):
            alert_env.trace.append("persist")
            plans[plan.plan_id] = SimpleNamespace(plan_id=plan.plan_id, status="PENDING",
                                                  status_history=[])

        def get(self, plan_id):
            return plans.get(plan_id)

        def update(self, plan):
            plans[plan.plan_id] = plan
            return True

        def open_plans(self):          # v267 issue gate: no resting plans
            return []

    monkeypatch.setattr(scan_run, "PlanStore", Store)
    monkeypatch.setattr(scan_run.stream_levels, "mark_dirty", lambda: None)
    return plans


def test_a_stub_failure_after_the_plan_write_cancels_the_plan(alert_env, seen, book, caplog):
    item = make_item()
    ap = make_pass(alert_env.tlog(), sink=FailingSink(alert_env.trace))
    ectx = _ectx(ap)
    with caplog.at_level(logging.ERROR, logger=scan_run.log.name):
        scan_run._early_item_safe(item, ectx)
    plan = book["p-AAPL"]
    assert plan.status == "CANCELLED" and plan.status_history[-1]["reason"] == "early_post_failed"
    assert ectx.end_items == [] and "log_trade" not in alert_env.trace
    assert any("p-AAPL" in r.getMessage() and "cancelled" in r.getMessage() for r in caplog.records)


def test_a_failure_after_the_trade_was_logged_keeps_the_plan(alert_env, seen, book, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("embed blew up")

    monkeypatch.setattr(scan_run, "build_embed", boom)
    ap = make_pass(alert_env.tlog(), sink=SinkFake(alert_env.trace))
    scan_run._early_item_safe(make_item(), _ectx(ap))
    assert "log_trade" in alert_env.trace and book["p-AAPL"].status == "PENDING"


def test_a_plan_no_longer_pending_is_left_alone(alert_env, seen, book, monkeypatch):
    real_stub = FailingSink.stub

    def stub(self, plan, analysed_at):
        book[plan.plan_id].status = "ACTIVE"         # the manager filled it meanwhile
        real_stub(self, plan, analysed_at)

    monkeypatch.setattr(FailingSink, "stub", stub)
    ap = make_pass(alert_env.tlog(), sink=FailingSink(alert_env.trace))
    scan_run._early_item_safe(make_item(), _ectx(ap))
    assert book["p-AAPL"].status == "ACTIVE" and book["p-AAPL"].status_history == []
