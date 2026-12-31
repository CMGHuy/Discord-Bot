"""v259 V259-14: the intraday gate in the strategy pass, before the plan is stored."""
import dataclasses
import logging
from datetime import timedelta

import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan
from swingbot.core.scanning import strategy_pass as sp
from tests.helpers import make_ohlcv
from tests.scanning.test_intraday_base_lane import NOW, _ictx
from tests.scanning.test_intraday_scan import FakeHolds
from tests.scanning.test_shock_plans_byte_identical import _canon, _long_plan
from tests.scanning.test_shock_state_stamp import _strategy, strategy_env  # noqa: F401  (fixture)

FRAME = make_ohlcv([100.0 + 0.1 * i for i in range(40)], start="2024-01-02")
BAR_DATE = FRAME.index[-1].date().isoformat()
SECTOR = {"AAPL": "Information Technology"}
CTX = _ictx(it.DOWN, "shadow")


class _Store:
    def __init__(self):
        self.plans = []

    def for_ticker(self, ticker):
        return [plan for plan in self.plans if plan.ticker == ticker]

    def add(self, plan):
        self.plans.append(plan)


class _Log:
    def __init__(self):
        self.opened = []

    def open_trade_for_ticker(self, ticker):
        return None

    def log_trade(self, **kwargs):
        self.opened.append(kwargs)


@pytest.fixture
def built(monkeypatch):
    """Every signal builds one fresh long plan, no other gate fires, no embed is rendered."""
    monkeypatch.setattr(sp, "_dryup_blocked", lambda *a, **k: False)
    monkeypatch.setattr(sp, "_compression_context", lambda *a: ({}, None))
    monkeypatch.setattr(sp, "build_strategy_plan_at",
                        lambda *a, **k: dataclasses.replace(_long_plan(), entry_context={"atr": 1.0}))
    monkeypatch.setattr(sp, "_headroom_blocked", lambda *a, **k: False)
    monkeypatch.setattr(sp, "risk_sizing_ok", lambda plan: True)
    monkeypatch.setattr(sp, "build_strategy_alert_embed", lambda plan: "embed")
    monkeypatch.setattr(sp, "build_strategy_simple_embed", lambda plan: "simple")


@pytest.fixture
def holds(monkeypatch):
    fake = FakeHolds()
    monkeypatch.setattr(intraday_scan, "intraday_holds_repo", lambda: fake)
    return fake


def _deps(intraday=None, store=None, log=None):
    return sp._PassDeps(plan_store=store or _Store(), trade_log=log or _Log(), mode="live",
                        live_allow=set(), rs_combined_of=lambda ticker: None, now=NOW,
                        intraday=intraday, sector_of=SECTOR)


def _emit(deps):
    result = sp.PassResult()
    sp._emit_signal(result, FRAME, ticker="AAPL", strategy="MACD", direction="bullish",
                    horizon="3m", bar_date=BAR_DATE, regime=None, deps=deps)
    return result


def test_the_new_fields_are_last_and_default_to_off():
    names = [f.name for f in dataclasses.fields(sp._PassDeps)]
    assert names[-4:] == ["intraday", "sector_of", "account_cfg", "frames"]  # appended, v267 last
    deps = sp._PassDeps(None, None, "shadow", set(), None)
    assert (deps.intraday, deps.sector_of, deps.account_cfg, deps.frames) == (None,) * 4
    assert sp.PassResult().intraday_held == 0


def test_off_stores_and_opens_exactly_as_before(built, holds, monkeypatch):
    monkeypatch.setattr(intraday_scan, "gate_plan", lambda *a, **k: pytest.fail("gated under off"))
    pre_store, off_store = _Store(), _Store()
    pre = _emit(sp._PassDeps(plan_store=pre_store, trade_log=_Log(), mode="live",
                             live_allow=set(), rs_combined_of=lambda ticker: None, now=NOW))
    off = _emit(_deps(None, store=off_store))
    assert (pre.opened, off.opened, off.intraday_held) == (1, 1, 0)
    assert [_canon(p) for p in off_store.plans] == [_canon(p) for p in pre_store.plans]
    assert ig.STAMP_KEY not in off_store.plans[0].entry_context and holds.rows == []


def test_shadow_stores_stamps_and_records_the_would_hold(built, holds):
    store = _Store()
    result = _emit(_deps(CTX, store=store))
    assert (result.opened, result.intraday_held) == (1, 0)
    assert store.plans[0].entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert [(r["reason"], r["mode"], r["sector"]) for r in holds.rows] == [
        ("intraday_trend_down", "shadow", "Information Technology")]


def test_on_holds_before_the_store_and_reemits_after_the_release(built, holds):
    store, log = _Store(), _Log()
    held = _emit(_deps(_ictx(it.DOWN, "on", long_on=True), store=store, log=log))
    assert (held.intraday_held, held.plans, held.alerts) == (1, [], [])
    assert store.plans == [] and log.opened == []
    prior = {(r["ticker"], r["direction"], r["strategy"]):
             ig.HoldRef(r["held_at"], r["entry"], r["stop"]) for r in holds.rows}
    later = dataclasses.replace(_ictx(it.NEUTRAL, "on", long_on=True),
                                now=NOW + timedelta(minutes=5), prior_holds=prior)
    issued = _emit(_deps(later, store=store, log=log))
    assert (issued.opened, issued.intraday_held, len(log.opened)) == (1, 0, 1)
    assert store.plans[0].entry_context[ig.STAMP_KEY]["released_at"] == later.now.isoformat()
    assert [r["reason"] for r in holds.rows] == ["intraday_trend_down", "released"]


def test_a_hold_logs_held_back(built, holds, caplog):
    with caplog.at_level(logging.INFO):
        _emit(_deps(_ictx(it.DOWN, "on", long_on=True)))
    assert "held back" in caplog.text


def test_run_strategy_pass_hands_the_snapshot_to_every_signal(monkeypatch):
    seen = []
    monkeypatch.setattr(sp, "_emit_signal", lambda result, frame, **k: seen.append(k["deps"]))
    monkeypatch.setattr(sp, "strategy_signals", lambda frame, horizon, *, spy_df: [("MACD", "bullish")])
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    common = dict(now=NOW, horizons=["3m"], spy_df=None, regimes=None,
                  rs_combined_of=lambda ticker: None, mode="shadow", live_allow=set(),
                  trade_log=_Log(), plan_store=_Store())
    sp.run_strategy_pass(["AAPL"], {"AAPL": FRAME}, intraday=CTX, sector_of=SECTOR, **common)
    sp.run_strategy_pass(["AAPL"], {"AAPL": FRAME}, **common)
    assert [(d.intraday, d.sector_of) for d in seen] == [(CTX, SECTOR), (None, None)]


def test_the_runner_forwards_the_snapshot_and_the_sector_map(strategy_env):
    _strategy()
    assert (strategy_env["intraday"], strategy_env["sector_of"]) == (None, {})
    _strategy(intraday=CTX)
    assert strategy_env["intraday"] is CTX
