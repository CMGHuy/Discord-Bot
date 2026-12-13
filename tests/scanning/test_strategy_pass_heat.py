"""v267 spec § 3: the strategy pass rejects on heat with resting plans counted, before it stores."""
import inspect
import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.scanning import scan_run
from swingbot.core.scanning import strategy_pass as sp
from tests.scanning.test_strategy_pass_emit import _Log, _Store, _plan

CFG = {"balance": 10_000.0, "risk_pct": 1.0}


class _BookLog(_Log):
    def __init__(self, rows=()):
        super().__init__()
        self.rows = list(rows)

    def get_trades(self, **kw):
        return list(self.rows)


class _BookStore(_Store):
    def open_plans(self):
        return [p for p in self.plans if p.status == "PENDING"]


def _resting(n, ticker="R"):
    return [SimpleNamespace(plan_id=f"r{i}", ticker=f"{ticker}{i}" if ticker == "R" else ticker,
                            status="PENDING") for i in range(n)]


def _candidate():
    plan = _plan()
    plan.status, plan.ext_eligible = "PENDING", None
    return plan


@pytest.fixture(autouse=True)
def caps(monkeypatch):
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 3.0)
    monkeypatch.setattr(sp.issue_gate.ext_brake, "ext_entries_effective", lambda: True)


def _deps(*, resting=0, open_risk=3.0, mode="live", account_cfg=CFG, frames=None):
    store = _BookStore()
    store.plans.extend(_resting(resting))
    return sp._PassDeps(plan_store=store, trade_log=_BookLog([{"ticker": "X", "risk_pct": open_risk}]),
                        mode=mode, live_allow=set(), rs_combined_of=lambda ticker: None,
                        account_cfg=account_cfg, frames=frames)


def _emit(deps, monkeypatch, plan=None):
    plan = plan or _candidate()
    monkeypatch.setattr(sp, "build_strategy_plan_at", lambda *a, **k: plan)
    monkeypatch.setattr(sp, "risk_sizing_ok", lambda plan: True)
    monkeypatch.setattr(sp, "build_strategy_alert_embed", lambda plan: "embed")
    result = sp.PassResult()
    sp._emit_signal(result, None, ticker="AAPL", strategy="Fibonacci", direction="bullish",
                    horizon="4w", bar_date="2026-09-25", regime=None, deps=deps)
    return result, plan


def test_a_breach_is_not_stored_not_opened_not_posted(monkeypatch, caplog):
    deps = _deps(resting=3)                                       # 3 open + 3 resting + 1 > 6
    with caplog.at_level(logging.INFO):
        result, plan = _emit(deps, monkeypatch)
    assert result.heat_rejected == 1 and result.opened == 0 and result.alerts == []
    assert plan not in deps.plan_store.plans and deps.trade_log.logged == []
    assert "AAPL: plan rejected (portfolio heat)" in caplog.text


def test_room_under_the_cap_stores_opens_and_stamps(monkeypatch):
    deps = _deps(resting=2)                                       # 3 + 2 + 1 = 6
    result, plan = _emit(deps, monkeypatch)
    assert (result.heat_rejected, result.opened, len(result.alerts)) == (0, 1, 1)
    assert plan in deps.plan_store.plans and plan.ext_eligible is True


def test_a_stored_only_plan_is_gated_too(monkeypatch):
    deps = _deps(resting=3, mode="shadow")
    result, plan = _emit(deps, monkeypatch)
    assert (result.heat_rejected, result.stored_only) == (1, 0)
    assert plan not in deps.plan_store.plans


def test_resting_plans_count_in_correlated_heat(monkeypatch):
    close = 100.0 + np.cumsum(np.sin(np.arange(120)))
    twin = pd.DataFrame({"Close": close}, index=pd.bdate_range("2026-06-01", periods=120))
    deps = _deps(open_risk=0.0, frames={"AAPL": twin, "MSFT": twin.copy()})
    deps.plan_store.plans.extend(_resting(3, ticker="MSFT"))      # 3 % correlated + 1 > 3
    result, _ = _emit(deps, monkeypatch)
    assert result.heat_rejected == 1


def test_no_account_means_no_gate_but_the_stamp_still_runs(monkeypatch):
    deps = sp._PassDeps(plan_store=_Store(), trade_log=_Log(), mode="live", live_allow=set(),
                        rs_combined_of=lambda ticker: None)       # fakes without get_trades/open_plans
    result, plan = _emit(deps, monkeypatch)
    assert result.opened == 1 and plan.ext_eligible is True


def test_run_strategy_pass_threads_the_account_and_the_frames(monkeypatch):
    frame = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.bdate_range("2026-09-24", periods=2))
    seen = []
    monkeypatch.setattr(sp, "completed_frame", lambda raw, now: raw)
    monkeypatch.setattr(sp, "strategy_signals", lambda frame, horizon, spy_df: [("Fibonacci", "bullish")])
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    monkeypatch.setattr(sp, "_emit_signal", lambda result, frame, *, deps, **kw: seen.append(deps))
    fresh = {"AAPL": frame}
    sp.run_strategy_pass(["AAPL"], fresh, now=None, horizons=["4w"], spy_df=None, regimes=None,
                         rs_combined_of=lambda t: None, mode="live", live_allow=set(),
                         trade_log=_Log(), plan_store=_Store(), account_cfg=CFG)
    assert seen[0].account_cfg is CFG and seen[0].frames is fresh


def test_the_scan_hands_the_account_to_the_pass():
    src = inspect.getsource(scan_run._maybe_run_strategy_pass)
    assert "account_cfg=load_account_config()" in src
