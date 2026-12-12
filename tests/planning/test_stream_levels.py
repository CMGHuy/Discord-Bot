"""v263 Part B: watcher levels from open trades and open plans (V263-17)."""
import math
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db import write_failure
from swingbot.core.marketdata.stream_watch import WatchLevel
from swingbot.core.planning import stream_levels as sl
from swingbot.core.scanning import scan_run


@pytest.fixture(autouse=True)
def clean_flag(monkeypatch):
    monkeypatch.setattr(sl, "_dirty", False)


def _plan(plan_id="P1", ticker="AAPL", status="ACTIVE", direction="bullish", entry_type="stop_entry",
          trigger=100.0, stop=95.0, working_stop=None, tp1=110.0, tp2=120.0):
    return SimpleNamespace(plan_id=plan_id, ticker=ticker, status=status, direction=direction,
                           entry_type=entry_type, trigger_price=trigger, stop_loss=stop,
                           working_stop=working_stop, tp1=tp1, tp2=tp2)


def _trade(ticker="MSFT", direction="bullish", stop=290.0, tp=320.0, plan_id=None):
    return {"ticker": ticker, "direction": direction, "stop_loss": stop, "take_profit": tp,
            "plan_id": plan_id, "status": "open"}


def _by(levels):
    return sorted((l.symbol, l.price, l.side, l.priority) for l in levels)


@pytest.mark.parametrize("ticker, ok", [
    ("AAPL", True), ("SPY", True), ("GC=F", False), ("SI=F", False),
    ("XAUUSD", False), ("XAGUSD", False), ("^GSPC", False), ("", False),
])
def test_streamable_is_us_stocks_and_etfs_only(ticker, ok):
    assert sl.streamable(ticker) is ok


def test_an_active_plan_watches_its_working_stop_and_tp1():
    plan = _plan(status="ACTIVE", stop=95.0, working_stop=101.0)
    assert _by(sl.build_levels([], [plan])) == [("AAPL", 101.0, "at_or_below", 0),
                                                ("AAPL", 110.0, "at_or_above", 0)]


def test_a_partial_plan_watches_its_stop_and_tp2_and_a_bearish_one_flips_sides():
    partial = _plan(status="PARTIAL", working_stop=100.0, tp2=120.0)
    runner = _plan(plan_id="P2", ticker="NVDA", status="PARTIAL", tp2=None, stop=50.0)
    short = _plan(plan_id="P3", ticker="TSLA", status="ACTIVE", direction="bearish", stop=210.0, tp1=180.0)
    assert _by(sl.build_levels([], [partial, runner, short])) == [
        ("AAPL", 100.0, "at_or_below", 0), ("AAPL", 120.0, "at_or_above", 0),
        ("NVDA", 50.0, "at_or_below", 0),
        ("TSLA", 180.0, "at_or_below", 0), ("TSLA", 210.0, "at_or_above", 0)]


@pytest.mark.parametrize("direction, entry_type, side", [
    ("bullish", "stop_entry", "at_or_above"), ("bearish", "stop_entry", "at_or_below"),
    ("bullish", "limit", "at_or_below"), ("bearish", "limit", "at_or_above"),
])
def test_a_pending_entry_watches_its_trigger(direction, entry_type, side):
    plan = _plan(status="PENDING", direction=direction, entry_type=entry_type, trigger=100.0)
    assert _by(sl.build_levels([], [plan])) == [("AAPL", 100.0, side, 1)]


def test_a_market_entry_has_no_level():
    plan = _plan(status="PENDING", entry_type="market", trigger=100.0)
    assert sl.build_levels([], [plan]) == []


def test_a_non_plan_trade_watches_its_stop_and_take_profit():
    long_, short = _trade(), _trade(ticker="QQQ", direction="bearish", stop=510.0, tp=480.0)
    assert _by(sl.build_levels([long_, short], [])) == [
        ("MSFT", 290.0, "at_or_below", 0), ("MSFT", 320.0, "at_or_above", 0),
        ("QQQ", 480.0, "at_or_below", 0), ("QQQ", 510.0, "at_or_above", 0)]


def test_plan_linked_trades_take_levels_from_the_plan_only():
    plan = _plan(plan_id="P1", ticker="AAPL", status="PARTIAL", working_stop=104.0, tp2=125.0)
    linked = _trade(ticker="AAPL", stop=95.0, tp=110.0, plan_id="P1")     # frozen, stale after TP1
    orphan = _trade(ticker="AMD", stop=90.0, tp=130.0, plan_id="GONE")     # its plan is not open
    assert _by(sl.build_levels([linked, orphan], [plan])) == [
        ("AAPL", 104.0, "at_or_below", 0), ("AAPL", 125.0, "at_or_above", 0)]


def test_futures_metals_and_bad_prices_get_no_level():
    trades = [_trade(ticker="GC=F"), _trade(ticker="XAUUSD"),
              _trade(ticker="IBM", stop=None, tp=float("nan")), _trade(ticker="ORCL", stop=0.0, tp=-1.0)]
    plans = [_plan(ticker="SI=F"), _plan(plan_id="P9", ticker="XAGUSD", status="PENDING")]
    assert sl.build_levels(trades, plans) == []


def test_distance_is_percent_from_the_last_price_or_infinite():
    pending = _plan(status="PENDING", trigger=102.0)
    far = _plan(plan_id="P2", ticker="NVDA", status="PENDING", trigger=150.0)
    levels = {l.symbol: l for l in sl.build_levels([], [pending, far], {"AAPL": 100.0, "NVDA": 0.0})}
    assert levels["AAPL"].distance_pct == pytest.approx(2.0)
    assert math.isinf(levels["NVDA"].distance_pct)
    assert all(isinstance(l, WatchLevel) for l in levels.values())


def test_lower_case_tickers_are_upper_cased():
    assert {l.symbol for l in sl.build_levels([_trade(ticker="msft")], [])} == {"MSFT"}


def test_current_levels_reads_open_trades_and_open_plans(monkeypatch):
    import swingbot.core.planning.plan_store as plan_store_mod
    import swingbot.core.tracking.performance as perf_mod
    calls = {}

    class FakeLog:
        def get_trades(self, **kw):
            calls["trades"] = kw
            return [_trade()]

    class FakeStore:
        def open_plans(self):
            return [_plan(status="PENDING")]

    monkeypatch.setattr(perf_mod, "TradeLog", FakeLog)
    monkeypatch.setattr(plan_store_mod, "PlanStore", FakeStore)
    levels = sl.current_levels({"AAPL": 99.0})
    assert calls["trades"] == {"status": "open", "limit": None}
    assert {l.symbol for l in levels} == {"MSFT", "AAPL"}


def test_current_levels_lets_a_store_error_propagate(monkeypatch):
    import swingbot.core.tracking.performance as perf_mod

    class Broken:
        def get_trades(self, **kw):
            raise RuntimeError("db down")

    monkeypatch.setattr(perf_mod, "TradeLog", Broken)
    with pytest.raises(RuntimeError):
        sl.current_levels()


def test_take_dirty_returns_and_clears_the_flag():
    assert sl.take_dirty() is False
    sl.mark_dirty()
    sl.mark_dirty()
    assert sl.take_dirty() is True
    assert sl.take_dirty() is False


def test_the_flag_starts_dirty_on_import():
    import importlib
    fresh = importlib.reload(sl)
    assert fresh.take_dirty() is True


class _Plan:
    plan_id = "P1"


def test_a_stored_plan_marks_the_levels_dirty(monkeypatch):
    class Store:
        def add(self, plan):
            pass

    monkeypatch.setattr(scan_run, "PlanStore", Store)
    monkeypatch.setattr(scan_run, "log_plan_armed", lambda p: None)
    scan_run._persist_plan_v2(_Plan())
    assert sl.take_dirty() is True


def test_a_failed_store_never_marks_dirty(monkeypatch):
    class Soft:
        def add(self, plan):
            raise ValueError("bad plan")                       # logged, not halting

    class Hard:
        def add(self, plan):
            raise sa_exc.OperationalError("INSERT INTO plans", {}, Exception("server closed"))

    monkeypatch.setattr(scan_run, "log_plan_armed", lambda p: None)
    monkeypatch.setattr(scan_run, "PlanStore", Soft)
    scan_run._persist_plan_v2(_Plan())
    monkeypatch.setattr(scan_run, "PlanStore", Hard)
    with pytest.raises(write_failure.StoreWriteHalt):
        scan_run._persist_plan_v2(_Plan())
    assert sl.take_dirty() is False
