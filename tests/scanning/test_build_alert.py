"""V263-6: the alert loop's per-item body, lifted out of `_sync_run_scan`
unchanged. `trace` records today's side-effect order; V263-7 reuses this env."""
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.scanning import fetch, scan_run

ACCOUNT = {"balance": 10_000.0, "risk_pct": 1.0, "max_open_positions": 5}
TODAY = ["persist", "log_trade", "chart", "heat", "cluster", "kill", "embed", "secondary"]


class TradeLogFake:
    def __init__(self, trace, open_trades=(), existing=None):
        self.trace, self.existing, self.logged = trace, existing, []
        self.open = [dict(t) for t in open_trades]

    def open_trade_for_ticker(self, ticker):
        return self.existing

    def get_trades(self, status=None, limit=None):
        return list(self.open)

    def ticker_trades(self, ticker):
        return [t for t in self.open if t["ticker"] == ticker]

    def log_trade(self, **kw):
        self.trace.append("log_trade")
        self.logged.append(kw)
        self.open.append({"ticker": kw["ticker"], "risk_pct": ACCOUNT["risk_pct"],
                          "plan_id": kw.get("plan_id")})
        return f"t{len(self.logged)}"

    def get_stats(self, level=None):
        return {"open": len(self.open)}

    def open_count(self):
        return len(self.open)


class Funnel:
    def __init__(self):
        self.records = []

    def record_item(self, item, stage, reason=None):
        self.records.append((stage, reason))

    def record_decision(self, item):
        self.records.append(("decision", item.paper_logged))


def make_item(ticker="AAPL", *, score=72, ok=True, trend="bullish", analysed_at=None):
    plan = SimpleNamespace(entry=100.0, stop_loss=95.0, take_profit=110.0, target_distance_pct=10.0,
                           target2_price=None, target2_distance_pct=None, stop_sources=["swing"],
                           target_sources=["r1"], target2_sources=[], market_price=100.0,
                           stop_distance_pct=5.0)
    plan_v2 = SimpleNamespace(plan_id=f"p-{ticker}", ticker=ticker, badge=None, quality_score=None,
                              source="confluence", cohort_label=None, cohort_stats=None,
                              risk_features=None, entry_context=None)
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, strategy="RSI", horizon_key="4w",
                               horizon_label="4 weeks", trend=trend,
                               state_key=f"{ticker}:4w", state_value=trend),
        plan=plan, conf=SimpleNamespace(level=3, score=score, label="Lv3", breakdown={}),
        requirements=[], all_requirements_met=ok, plan_v2=plan_v2, level_map=None,
        target_confluence=None, stop_confluence=None, combined_from=[], htf_info=None,
        previous_confirmed=None, plan_v2_rejected=None, analysed_at=analysed_at)


def make_pass(tlog, **over):
    kw = dict(trade_log=tlog, fresh_data={"AAPL": "DF", "MSFT": "DF"}, spy_df=None,
              regimes=None, regime=None, require_confirmation=True, shock_state=None,
              regime_day=None, account_cfg=dict(ACCOUNT), progress=None, funnel=Funnel(),
              alerts=[])
    kw.update(over)
    return scan_run._AlertPass(**kw)


@pytest.fixture
def alert_env(monkeypatch):
    trace = []
    env = SimpleNamespace(trace=trace, stored=[], kill={"on": False},
                          cluster={"cluster": [], "correlated_heat": 0.0, "max_corr": 0.0})
    env.tlog = lambda open_trades=(), existing=None: TradeLogFake(trace, open_trades, existing)
    for name, value in {"PLAN_ENGINE_V2": "on", "DECISION_CHART_ENABLED": False,
                        "PORTFOLIO_HEAT_CAP_PCT": 6.0, "CORRELATED_HEAT_CAP_PCT": 3.0}.items():
        monkeypatch.setattr(config, name, value)

    class Store:
        def add(self, plan):
            trace.append("persist")
            env.stored.append(plan.plan_id)

        def open_plans(self):
            return []

    real_heat, real_cluster = scan_run.heat_mod.heat_check, scan_run.corr_mod.cluster_check

    def heat(open_trades, balance, candidate_risk_pct, cap_pct=None):
        trace.append("heat")
        return real_heat(open_trades, balance, candidate_risk_pct=candidate_risk_pct, cap_pct=cap_pct)

    def cluster(exposure, risk, cap_pct=None):
        trace.append("cluster")
        return real_cluster(exposure, risk, cap_pct)

    patches = {
        (scan_run, "PlanStore"): Store,
        (scan_run, "log_plan_armed"): lambda plan: None,
        (scan_run, "_earnings_in_window"): lambda ticker, days: None,
        (scan_run, "get_market_events"): lambda days: [],
        (scan_run, "build_explanation"): lambda *a, **k: "why",
        (scan_run, "plan_numbers_for_display"): lambda plan, legacy: dict(legacy),
        (scan_run, "_logged_plan_fields"): lambda *a: (["r1"], 2.0),
        (scan_run, "fit_trendline"): lambda *a, **k: {"slope": 0.1},
        (scan_run, "generate_trade_chart"): lambda *a, **k: trace.append("chart") or "chart.png",
        (scan_run, "get_currency_symbol"): lambda ticker, default=None: "$",
        (scan_run.heat_mod, "heat_check"): heat,
        (scan_run.corr_mod, "cluster_exposure"): lambda *a, **k: dict(env.cluster),
        (scan_run.corr_mod, "cluster_check"): cluster,
        (scan_run.throttle, "kill_state"): lambda: trace.append("kill") or dict(env.kill),
        (scan_run.rs_factors, "intraday_confirms"): lambda ticker, trend: None,
        (scan_run, "build_embed"): lambda item, *a, **k: trace.append("embed") or "embed",
        (scan_run.lane_overlap, "append_overlap_field"): lambda embed, ticker: None,
        (scan_run, "build_simple_alert"): lambda item: "simple",
        (scan_run, "notify_secondary"): lambda *a: trace.append("secondary"),
        # v267: the issue gate shares the heat/cluster modules patched above;
        # stubbed so these stay label and order tests (the rejection itself:
        # tests/scanning/test_v267_issue_rejection.py).
        (scan_run.issue_gate, "issue_rejection"): lambda *a, **k: None,
    }
    for (target, name), value in patches.items():
        monkeypatch.setattr(target, name, value)
    return env


def test_an_alert_runs_todays_order(alert_env):
    tlog, item = alert_env.tlog(), make_item()
    ap = make_pass(tlog)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == TODAY
    assert ap.alerts == [("embed", "chart.png", item.plan_v2, "simple")]
    assert alert_env.stored == ["p-AAPL"]
    (kw,) = tlog.logged
    assert kw["plan_id"] == "p-AAPL" and kw["trendline_fit"] == {"slope": 0.1}
    assert kw["confidence_points"] is None and kw["quote"] is None
    assert ("send", None) in ap.funnel.records and item.paper_logged is True


def test_an_open_ticker_is_skipped_on_a_scheduled_scan(alert_env):
    tlog = alert_env.tlog(existing={"id": 1, "ticker": "AAPL", "direction": "bullish"})
    ap = make_pass(tlog)
    assert scan_run._build_alert(make_item(), ap, None) == "skipped"
    assert alert_env.trace == [] and ap.skipped_already_open == 1
    assert ap.funnel.records == [("trade_decision", "existing_trade")]


def test_a_raising_plan_field_read_persists_no_plan(alert_env, monkeypatch):
    """Today's loop reads the logged plan fields before the plan write, so a
    raise there leaves no plan behind (no plan without a trade and an alert)."""
    def boom(*a):
        raise TypeError("float() argument must be a real number, not 'NoneType'")
    monkeypatch.setattr(scan_run, "_logged_plan_fields", boom)
    tlog = alert_env.tlog()
    with pytest.raises(TypeError):
        scan_run._build_alert(make_item(), make_pass(tlog), None)
    assert alert_env.stored == [] and tlog.logged == []
    assert "persist" not in alert_env.trace


def test_the_cap_edge_counts_the_candidate_once(alert_env):
    """Five open 1% trades under a 6% cap: the label is read after log_trade,
    but v267 drops the candidate's own placeholder row, so it is counted once
    (as `candidate_risk_pct`) and a plan at the cap edge is not flagged."""
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=[{"ticker": f"X{i}", "risk_pct": 1.0} for i in range(5)]))
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert getattr(item, "heat_blocked", None) is None


def test_a_manual_check_shows_an_open_ticker_without_logging_it(alert_env):
    tlog = alert_env.tlog(existing={"id": 1, "ticker": "AAPL", "direction": "bullish"})
    ap = make_pass(tlog, require_confirmation=False)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert "persist" not in alert_env.trace and "log_trade" not in alert_env.trace
    assert len(ap.alerts) == 1 and ap.skipped_already_open == 0


def test_an_unmet_item_is_never_posted(alert_env):
    ap = make_pass(alert_env.tlog(), require_confirmation=False)
    assert scan_run._build_alert(make_item(ok=False), ap, None) == "skipped"
    assert alert_env.trace == [] and ap.alerts == []


def test_an_approved_reversal_settles_then_opens_the_new_side(alert_env, monkeypatch):
    existing = {"id": 7, "ticker": "AAPL", "direction": "bearish"}
    settled = []
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason="flip"))
    monkeypatch.setattr(scan_run, "reversals_for_ticker", lambda trades, ticker: [])
    monkeypatch.setattr(fetch, "get_current_price", lambda ticker, allow_stale: 101.0)
    monkeypatch.setattr(scan_run, "_settle_reversal",
                        lambda log, trade, price: settled.append((trade["id"], price)) or {"status": "closed"})
    ap = make_pass(alert_env.tlog(existing=existing))
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert settled == [(7, 101.0)] and ap.reversed_count == 1
    assert "log_trade" in alert_env.trace


def test_an_unsettled_reversal_skips_as_already_open(alert_env, monkeypatch):
    existing = {"id": 7, "ticker": "AAPL", "direction": "bearish"}
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason="flip"))
    monkeypatch.setattr(scan_run, "reversals_for_ticker", lambda trades, ticker: [])
    monkeypatch.setattr(fetch, "get_current_price", lambda ticker, allow_stale: None)
    monkeypatch.setattr(scan_run, "_settle_reversal", lambda log, trade, price: None)
    ap = make_pass(alert_env.tlog(existing=existing))
    assert scan_run._build_alert(make_item(), ap, None) == "skipped"
    assert ap.reversed_count == 0 and ap.skipped_already_open == 1


def test_each_built_alert_moves_the_progress(alert_env):
    progress = SimpleNamespace(alerts_done=0)
    scan_run._build_alert(make_item(), make_pass(alert_env.tlog(), progress=progress), None)
    assert progress.alerts_done == 1
