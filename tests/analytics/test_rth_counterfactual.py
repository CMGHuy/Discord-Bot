
"""v267 V267-24: the RTH counterfactual arm -- replayed on completed daily bars
under today's model, net of frictions once, written only once its walk terminates."""
import dataclasses
from datetime import datetime, timezone

import pytest

from swingbot.core.analytics import rth_counterfactual as cf
from swingbot.core.backtesting.instrument import costs
from swingbot.core.backtesting.instrument.contract import ZERO_COSTS, resolve
from swingbot.core.infra import swallowed as sw
from swingbot.core.market.strategy_types import HORIZONS
from swingbot.core.planning import exit_sim_v2
from swingbot.core.planning.exit_sim import ExitResult, _hold_cap_bars
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2
from tests.backtesting.test_pullback_dryup_witness import pin_code_defaults
from tests.helpers import make_ohlcv

UTC = timezone.utc
V2 = resolve("v2")
FREE = dataclasses.replace(V2, cost_model=ZERO_COSTS)
SIGNAL = (100.0, 100.5, 99.5, 100.0)     # 2024-01-02, the signal bar
FILL = (100.5, 101.0, 100.0, 100.8)      # a market plan fills at this open
FLAT = (100.6, 101.0, 100.2, 100.6)      # touches neither stop, target nor breakeven
STOP = (99.0, 99.5, 94.0, 94.5)          # trades through the 95 stop
AFTER = datetime(2024, 1, 10, 22, 0, tzinfo=UTC)   # long after every frame here


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    pin_code_defaults(monkeypatch)


def _plan(**kw):
    base = dict(plan_id="p1", ticker="T", created_at="2024-01-02", source="strategy",
                strategy="Probe", horizon_key="4w", direction="bullish", entry_type="market",
                trigger_price=100.0, entry_price=None, expiry_bars=3, stop_loss=95.0,
                tp1=110.0, tp1_fraction=1.0, tp2=None, breakeven_trigger_fraction=0.5,
                trail_atr_mult=1.0, quality_score=0, quality_breakdown=[], badge="WEAK",
                badge_stats={}, status=PlanStatus.PENDING, status_history=[],
                ext_eligible=True)
    base.update(kw)
    return TradePlanV2(**base)


class FakeStore:
    def __init__(self, plans):
        self.plans = plans

    def all(self):
        return list(self.plans)


class FakeRepo:
    def __init__(self, done=()):
        self.rows = {plan_id: {"plan_id": plan_id} for plan_id in done}

    def plan_ids(self):
        return set(self.rows)

    def write_once(self, row):
        if row["plan_id"] in self.rows:
            return False
        self.rows[row["plan_id"]] = row
        return True


def test_signal_index_is_the_created_at_bar():
    df = make_ohlcv([SIGNAL, FILL, FLAT])
    assert cf.signal_index(df, _plan()) == 0
    assert cf.signal_index(df, _plan(created_at="2024-01-03")) == 1
    assert cf.signal_index(df, _plan(created_at="2023-12-29")) is None
    assert cf.signal_index(df.iloc[:0], _plan()) is None


def test_the_replay_is_exit_sim_v2_on_a_fresh_pending_copy():
    df = make_ohlcv([SIGNAL, FILL, STOP])
    live = _plan(status=PlanStatus.CLOSED, working_stop=97.0,
                 status_history=[{"status": "ACTIVE", "reason": "market_entry", "at": "t0"}],
                 legs_realized=[{"fraction": 1.0, "exit_price": 94.0}])
    expected = exit_sim_v2.simulate_exit_v2(df, 0, _plan(), V2)
    got = cf.replay(live, df)
    assert (got.outcome, got.entry_index, got.exit_index) == (expected.outcome, 1, 2)
    assert got.r_total == pytest.approx(expected.r_total)
    assert live.status == PlanStatus.CLOSED and live.working_stop == 97.0   # never mutated
    with pytest.raises(ValueError):
        cf.replay(_plan(created_at="2023-12-29"), df)


def test_rth_cf_net_r_equals_the_replay_and_books_frictions_once():
    df = make_ohlcv([SIGNAL, FILL, STOP])
    row = cf.cf_row(_plan(), df, AFTER)
    assert (row["plan_id"], row["rth_cf_filled"], row["rth_cf_outcome"]) == ("p1", True, "loss")
    assert row["rth_cf_net_r"] == pytest.approx(cf.replay(_plan(), df).r_total)
    gross = exit_sim_v2.simulate_exit_v2(df, 0, _plan(), FREE)
    once, _ = costs.book(V2.cost_model, direction="bullish", entry_price=gross.entry_price,
                         stop_loss=95.0, legs=[{"fraction": 1.0, "reason": "stop", "kind": "stop",
                                                "exit_price": gross.legs[0]["exit_price"]}])
    assert row["rth_cf_net_r"] == pytest.approx(once)
    assert once < gross.r_total                      # net, and netted exactly once


def test_an_unfilled_limit_scores_zero_once_its_window_has_passed():
    plan = _plan(entry_type="limit", trigger_price=98.0, expiry_bars=2, stop_loss=93.0)
    assert cf.cf_row(plan, make_ohlcv([SIGNAL, FLAT]), AFTER) is None        # window still open
    row = cf.cf_row(plan, make_ohlcv([SIGNAL, FLAT, FLAT]), AFTER)
    assert (row["rth_cf_filled"], row["rth_cf_net_r"]) == (False, 0.0)
    assert row["rth_cf_outcome"] == "not_triggered"


def test_a_market_plan_without_its_fill_bar_is_pending():
    assert cf.cf_row(_plan(), make_ohlcv([SIGNAL]), AFTER) is None


def test_a_walk_still_open_on_the_last_bar_is_pending():
    plan, df = _plan(), make_ohlcv([SIGNAL, FILL, FLAT, FLAT])
    result = cf.replay(plan, df)
    assert result.outcome == "timeout" and result.exit_index == len(df) - 1
    assert cf.cf_terminated(result, len(df), 0, plan) is False
    assert cf.cf_row(plan, df, AFTER) is None


def test_a_timeout_terminates_once_the_hold_cap_lies_inside_the_data():
    plan = _plan()
    cap = _hold_cap_bars(plan, HORIZONS[plan.horizon_key]["max_holding_days"])
    capped = ExitResult(outcome="timeout", runner_outcome=None, entry_index=1,
                        exit_index=1 + cap, entry_price=100.5, r_total=0.02, legs=[])
    assert cf.cf_terminated(capped, 2 + cap, 0, plan) is True
    truncated = dataclasses.replace(capped, exit_index=cap - 1)
    assert cf.cf_terminated(truncated, cap, 0, plan) is False
    runner = dataclasses.replace(truncated, outcome="win", runner_outcome="runner_timeout")
    assert cf.cf_terminated(runner, cap, 0, plan) is False
    stopped = dataclasses.replace(truncated, outcome="loss")
    assert cf.cf_terminated(stopped, cap, 0, plan) is True


def test_zero_risk_no_trade_is_terminated():
    no_trade = ExitResult(outcome="no_trade", runner_outcome=None, entry_index=1,
                          exit_index=1, entry_price=95.0, r_total=0.0, legs=[])
    assert cf.cf_terminated(no_trade, 2, 0, _plan()) is True


def test_a_stop_on_the_last_available_bar_terminates():
    assert cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), AFTER)["rth_cf_outcome"] == "loss"


def test_the_forming_bar_is_never_read():
    df = make_ohlcv([SIGNAL, FILL, STOP])                  # 01-02, 01-03, 01-04
    during = datetime(2024, 1, 4, 15, 0, tzinfo=UTC)       # Thu 10:00 ET: 01-04 still forming
    assert cf.cf_row(_plan(), df, during) is None          # walk open on 01-03 -> pending
    closed = datetime(2024, 1, 4, 22, 0, tzinfo=UTC)
    assert cf.cf_row(_plan(), df, closed)["rth_cf_outcome"] == "loss"


def test_the_row_carries_the_repository_columns_and_the_walk():
    row = cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), AFTER)
    assert set(row) == {"plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r",
                        "terminated_at", "replay_version", "doc"}
    assert row["terminated_at"] == AFTER and row["replay_version"] == cf.REPLAY_VERSION == "v267-1"
    assert (row["doc"]["signal_index"], row["doc"]["exit_index"]) == (0, 2)
    assert row["doc"]["last_bar"] == "2024-01-04"


def test_a_naive_clock_is_refused():
    with pytest.raises(ValueError):
        cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), datetime(2024, 1, 10, 22, 0))


def test_run_pending_writes_terminated_walks_once_and_skips_the_rest():
    frames = {"T": make_ohlcv([SIGNAL, FILL, STOP]), "U": make_ohlcv([SIGNAL])}
    asked = []

    def frame_fn(ticker):
        asked.append(ticker)
        return frames[ticker]

    plans = [_plan(), _plan(plan_id="old", ext_eligible=None), _plan(plan_id="done"),
             _plan(plan_id="open", ticker="U")]
    repo = FakeRepo(done=["done"])
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 1
    assert set(repo.rows) == {"p1", "done"} and sorted(asked) == ["T", "U"]
    assert repo.rows["p1"]["replay_version"] == "v267-1"
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 0


def test_a_failing_ticker_or_plan_never_stops_the_others(monkeypatch):
    real = cf.cf_row

    def cf_row(plan, df, now):
        if plan.plan_id == "b":
            raise ValueError("replay blew up")
        return real(plan, df, now)

    def frame_fn(ticker):
        if ticker == "BAD":
            raise RuntimeError("feed down")
        return make_ohlcv([SIGNAL, FILL, STOP])

    monkeypatch.setattr(cf, "cf_row", cf_row)
    before = {tag: sw.snapshot().get(tag, {}).get("count", 0)
              for tag in ("analytics.rth_cf.frame", "analytics.rth_cf.plan")}
    plans = [_plan(plan_id="a", ticker="BAD"), _plan(plan_id="b"), _plan(plan_id="c")]
    repo = FakeRepo()
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 1
    assert set(repo.rows) == {"c"}
    for tag, count in before.items():
        assert sw.snapshot()[tag]["count"] == count + 1
