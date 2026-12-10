import dataclasses

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.backtesting import armed_replay as ar
from swingbot.core.backtesting import backtest_scenarios as bs
from swingbot.core.market import levels, reaction as rx
from swingbot.scan_params import ScanParams
from tests.helpers import make_ohlcv

L, T1 = 98.5, 106.0
CELL = ar.Cell(5, 0.25, 0.10)


def _params(**kw):
    base = dict(min_reward_pct=3.0, min_stop_distance_pct=2.0, max_stop_loss_pct=7.0,
                min_target_confluence_count=2, min_risk_reward_ratio=1.5,
                max_risk_reward_ratio=2.5)
    base.update(kw)
    return dataclasses.replace(ScanParams.from_config(), **base)


def _scenario(direction="bullish", entry=100.0, stop=L, target=T1):
    return levels.Scenario(
        direction=direction, entry=entry, market_price=entry, stop_loss=stop,
        stop_sources=["Rolling S/R"], stop_distance_pct=abs(entry - stop) / entry * 100,
        tight_stop=False, atr_floor_pct=0.0, take_profit=target,
        target_distance_pct=abs(target - entry) / entry * 100,
        target_sources=["Fibonacci"], target2_price=None, target2_distance_pct=None,
        target2_sources=None)


def _cand(index=25, direction="bullish", level=L, target=T1):
    return ar.ArmCandidate(index, direction, level, target,
                           _scenario(direction, stop=level, target=target))


def _frame(overrides, n=30):
    """Flat 100 closes (high 101 / low 99, well clear of L=98.5 at k=0.25),
    with (open, high, low, close) overrides by bar index."""
    rows = [(100.0, 101.0, 99.0, 100.0)] * n
    for idx, row in overrides.items():
        rows[idx] = row
    return make_ohlcv(rows)


def _walk(df, cand=None, cell=CELL):
    return ar.walk_arm(rx.Bars.from_frame(df), np.full(len(df), 1.0), cand or _cand(), cell)


def test_cell_id_format():
    assert ar.Cell(10, 0.5, 0.25).cell_id == "N10-k0.50-b0.25"
    assert ar.Cell(3, 0.25, 0.0).cell_id == "N3-k0.25-b0.00"


def test_walk_confirms_a_rejection_and_records_the_first_test():
    out = _walk(_frame({27: (99.0, 99.6, 97.6, 99.4)}))
    assert out == ar.ArmOutcome("confirmed", 27, rx.R1, 27)


@pytest.mark.parametrize(("n_bars", "kind", "bar"), [
    # arm at 25 with N=5 expires at bar 30, which must exist: 31 bars
    pytest.param(31, "expired", 30, id="expires_when_nothing_tests_the_level"),
    pytest.param(28, "unresolved", None, id="unresolved_when_the_window_runs_off_the_frame"),
])
def test_walk_without_a_level_test_ends(n_bars, kind, bar):
    """Merged (v268) from test_walk_expires_when_nothing_tests_the_level and
    test_walk_is_unresolved_when_the_window_runs_off_the_frame (no docstrings)."""
    assert _walk(_frame({}, n=n_bars)) == ar.ArmOutcome(kind, bar)


def test_target_reached_on_the_arm_bar_itself_is_ignored():
    out = _walk(_frame({25: (100.0, 106.5, 99.5, 100.0), 27: (99.0, 99.6, 97.6, 99.4)}))
    assert out.status == "confirmed" and out.resolved_index == 27


def test_walk_cancels_a_close_through_that_is_not_reclaimed():
    out = _walk(_frame({26: (98.6, 98.7, 97.9, 98.0),
                        27: (98.0, 98.1, 97.4, 97.5),
                        28: (97.5, 97.6, 96.9, 97.0)}))
    assert out == ar.ArmOutcome("cancelled_closed_through", 28)


def test_walk_bearish_mirror_confirms():
    cand = _cand(direction="bearish", level=101.5, target=94.0)
    out = _walk(_frame({27: (101.0, 102.4, 100.4, 100.6)}), cand=cand)
    assert out == ar.ArmOutcome("confirmed", 27, rx.R1, 27)


@pytest.mark.parametrize(("bars", "kind", "bar"), [
    pytest.param({26: (99.5, 99.8, 98.6, 99.0), 27: (99.2, 100.5, 99.1, 100.4)},
                 "cancelled_follow_through", 27, id="on_a_follow_through_instead_of_confirming"),
    pytest.param({26: (99.0, 99.2, 98.0, 98.2), 27: (98.3, 99.4, 98.1, 99.0)},
                 "cancelled_reclaim", 27, id="on_a_reclaim_instead_of_confirming"),
    pytest.param({26: (100.0, 106.5, 99.5, 105.0), 27: (99.0, 99.6, 97.6, 99.4)},
                 "cancelled_target", 26, id="when_the_target_trades_first"),
])
def test_walk_cancels(bars, kind, bar):
    """Merged (v268) from test_walk_cancels_on_a_follow_through_instead_of_confirming
    (bar 26 tests the level; bar 27 closes above bar 26's high -> R2),
    test_walk_cancels_on_a_reclaim_instead_of_confirming (bar 26 closes below
    the level; bar 27 closes back above it -> R3) and
    test_walk_cancels_when_the_target_trades_first."""
    assert _walk(_frame(bars)) == ar.ArmOutcome(kind, bar)


def test_a_follow_through_ends_the_arm_before_a_later_rejection():
    """Spec §3.1: we do not wait past a follow-through. Bar 29 is a clean
    R1 the walk must never reach."""
    df = _frame({26: (99.5, 99.8, 98.6, 99.0),
                 27: (99.2, 100.5, 99.1, 100.4),
                 29: (99.0, 99.6, 97.6, 99.4)})
    assert _walk(df) == ar.ArmOutcome("cancelled_follow_through", 27)


def test_walk_bearish_mirror_cancels_on_a_follow_through():
    cand = _cand(direction="bearish", level=101.5, target=94.0)
    out = _walk(_frame({26: (100.5, 101.4, 100.2, 101.0),
                        27: (100.8, 100.9, 99.5, 99.6)}), cand=cand)
    assert out == ar.ArmOutcome("cancelled_follow_through", 27)


def test_a_cancelled_follow_through_releases_the_next_arm(monkeypatch):
    """Spec §3.3: in v88 the R2 at bar 27 ISSUED a plan, setting
    last_issued=27 and suppressing the arm at 29 for COOLDOWN_BARS. Here it
    cancels, issues nothing, and the arm at 29 goes on to confirm on R1."""
    monkeypatch.setattr(ar, "atr", lambda df, period=14: pd.Series(1.0, index=df.index))
    df = _frame({26: (99.5, 99.8, 98.6, 99.0),      # test
                 27: (99.2, 100.5, 99.1, 100.4),    # R2 -> cancel, no issuance
                 31: REJECTION}, n=40)              # R1 for the released arm
    result = _replay(df, {25: [_cand(index=25)], 29: [_cand(index=29)]})
    assert result.counts["armed"] == 2              # 29 - 27 = 2 < COOLDOWN_BARS
    assert result.counts["cancelled_follow_through"] == 1
    assert [j for j, _, _ in result.issued] == [31]


@pytest.mark.invariant
def test_the_new_cancels_resolve_identically_on_a_truncated_frame():
    """NO-LOOKAHEAD: a cancel at bar j is the same decision whether or not
    the frame continues past j."""
    df = _frame({26: (99.5, 99.8, 98.6, 99.0), 27: (99.2, 100.5, 99.1, 100.4)}, n=40)
    full = _walk(df)
    assert full == ar.ArmOutcome("cancelled_follow_through", 27)
    assert _walk(df.iloc[:full.resolved_index + 1]) == full

    df2 = _frame({26: (99.0, 99.2, 98.0, 98.2), 27: (98.3, 99.4, 98.1, 99.0)}, n=40)
    full2 = _walk(df2)
    assert full2 == ar.ArmOutcome("cancelled_reclaim", 27)
    assert _walk(df2.iloc[:full2.resolved_index + 1]) == full2


def test_arm_candidates_widen_past_the_min_stop_gate(monkeypatch):
    """Spec §3.1's widening: a 1.5% stop is refused by today's replay and
    arms here."""
    supports, resistances = [levels.Level(L, ["Rolling S/R"])], [levels.Level(T1, ["Fibonacci"])]
    monkeypatch.setattr(ar, "levels_asof", lambda *a, **k: (supports, resistances))
    monkeypatch.setattr(bs, "levels_asof", lambda *a, **k: (supports, resistances))
    monkeypatch.setattr(levels, "count_confirming_strategies", lambda *a, **k: (3, ["x", "y", "z"]))
    df = make_ohlcv([100.0] * 60)
    params = _params()
    baseline = bs.replay_scenarios("AAPL", df, "4w", params=params)
    assert [p for _, p in baseline if p.direction == "bullish"] == []
    cands = ar.arm_candidates("AAPL", df, "4w", params=params)
    bullish = [c for bar in cands.values() for c in bar if c.direction == "bullish"]
    assert bullish and all(c.level == L and c.target == T1 for c in bullish)
    assert min(cands) == 45          # MIN_BARS["4w"]


from swingbot.core.planning.plan_engine import PlanStatus


def _build(df, outcome, cell=CELL, *, resistances=(T1,), confluence=3, params=None):
    res = [levels.Level(p, ["Fibonacci"]) for p in resistances]
    sup = [levels.Level(90.0, ["Rolling S/R"])]
    return ar.build_armed_plan(
        "AAPL", df, "4w", _cand(), outcome, cell,
        bars=rx.Bars.from_frame(df), atr_values=np.full(len(df), 1.0),
        params=params or _params(),
        level_map_at=lambda j: (sup, res),
        confluence_at=lambda j, entry, target: confluence)


REJECTION = (99.0, 99.6, 97.6, 99.4)


def test_m1_issues_a_stop_entry_above_the_reaction_high(monkeypatch):
    # Pins the arm geometry (stop 97.5 = 2.11% from the 99.6 trigger) that
    # v115's CLAMP_STOP_TO_HARD_CAP would move to 1.75%; the clamp has its own tests.
    monkeypatch.setattr(config, "CLAMP_STOP_TO_HARD_CAP", False)
    df = _frame({26: REJECTION})
    plan, reason = _build(df, ar.ArmOutcome("confirmed", 26, rx.R1, 26))
    assert reason == "issued"
    assert plan.entry_type == "stop_entry" and plan.entry_price is None
    assert plan.trigger_price == pytest.approx(99.6)
    assert plan.expiry_bars == ar.STOP_ENTRY_EXPIRY_BARS
    assert plan.stop_loss == pytest.approx(97.5)              # min(98.5, 97.6) - 0.10 * 1.0
    assert plan.tp1 == pytest.approx(99.6 + 2.1 * 2.5)        # 106 is past the 2.5R cap
    assert plan.status == PlanStatus.PENDING
    assert plan.created_at == df.index[26].date().isoformat()


def test_the_widened_scenario_issues_once_its_stop_is_re_anchored(monkeypatch):
    """Today's gates refuse this scenario (1.5% stop); the armed path
    issues it with a stop >= 2% from the entry."""
    # Pins the armed path's own >= 2% re-anchored stop; v115's CLAMP_STOP_TO_HARD_CAP
    # would move a stop beyond the cap to 1.75%. The clamp has its own tests.
    monkeypatch.setattr(config, "CLAMP_STOP_TO_HARD_CAP", False)
    assert [s for s in levels.build_scenarios(
        100.0, [levels.Level(L, ["Rolling S/R"])], [levels.Level(T1, ["Fibonacci"])], 3.0,
        min_stop_distance_pct=2.0, max_stop_distance_pct=7.0, min_risk_reward=1.5)
        if s.direction == "bullish"] == []
    plan, reason = _build(_frame({26: REJECTION}), ar.ArmOutcome("confirmed", 26, rx.R1, 26))
    assert reason == "issued"
    assert abs(plan.trigger_price - plan.stop_loss) / plan.trigger_price * 100 >= 2.0


def test_every_confirmed_plan_is_a_stop_entry():
    """No mode, no market fill: R1 is the only confirmation and it always
    triggers above the rejection bar's extreme."""
    plan, reason = _build(_frame({26: REJECTION}), ar.ArmOutcome("confirmed", 26, rx.R1, 26),
                          cell=ar.Cell(5, 0.25, 0.25))
    assert reason == "issued"
    assert plan.entry_type == "stop_entry" and plan.entry_price is None
    assert plan.trigger_price == pytest.approx(99.6)
    assert plan.expiry_bars == ar.STOP_ENTRY_EXPIRY_BARS
    assert plan.status == PlanStatus.PENDING
    assert plan.status_history == []


def test_regates_refuse_rather_than_bend():
    shallow = _frame({26: (99.0, 99.6, 98.4, 99.4)})
    assert _build(shallow, ar.ArmOutcome("confirmed", 26, rx.R1, 26)) == (None, "regate_stop_distance")
    df = _frame({26: REJECTION})
    ok = ar.ArmOutcome("confirmed", 26, rx.R1, 26)
    assert _build(df, ok, resistances=()) == (None, "regate_no_target")
    assert _build(df, ok, params=_params(min_reward_pct=6.0)) == (None, "regate_reward")
    assert _build(df, ok, confluence=1) == (None, "regate_confluence")


def test_nan_atr_refuses():
    df = _frame({26: REJECTION})
    plan, reason = ar.build_armed_plan(
        "AAPL", df, "4w", _cand(), ar.ArmOutcome("confirmed", 26, rx.R1, 26), CELL,
        bars=rx.Bars.from_frame(df), atr_values=np.full(len(df), np.nan), params=_params(),
        level_map_at=lambda j: ([], []), confluence_at=lambda *a: 3)
    assert (plan, reason) == (None, "regate_invalid_atr")


def _replay(df, candidates, cell=CELL):
    res = [levels.Level(T1, ["Fibonacci"])]
    sup = [levels.Level(90.0, ["Rolling S/R"])]
    out = ar.replay_armed("AAPL", df, "4w", [cell], params=_params(), candidates=candidates,
                          level_map_at=lambda j: (sup, res),
                          confluence_at=lambda j, entry, target: 3)
    return out[cell.cell_id]


def test_one_live_arm_per_direction_and_cooldown_after_issuance(monkeypatch):
    # real ATR on this flat frame is ~2, which would make every 99.0 low a
    # test at k=0.25; pin it at 1.0 so only the rejection bar tests the level
    monkeypatch.setattr(ar, "atr", lambda df, period=14: pd.Series(1.0, index=df.index))
    df = _frame({27: REJECTION}, n=45)
    cands = {i: [_cand(index=i)] for i in (25, 26, 27, 28, 31, 32, 33)}
    result = _replay(df, cands)
    # 25 arms and confirms at 27; 26 and 27 are skipped (busy through 27);
    # 28 and 31 fall inside the 5-bar cooldown from 27; 32 arms and expires at 37;
    # 33 is skipped (busy through 37).
    assert [j for j, _, _ in result.issued] == [27]
    assert result.counts["armed"] == 2
    assert result.counts["issued"] == 1
    assert result.counts["expired"] == 1
    assert len(result.confirmed) == 1


def test_confluence_at_is_memoised(monkeypatch):
    calls = []
    monkeypatch.setattr(levels, "count_confirming_strategies",
                        lambda *a, **k: (calls.append(a) or 2, []))
    f = ar.make_confluence_at(make_ohlcv([100.0] * 30), "4w")
    assert f(20, 100.0, 105.0) == 2 and f(20, 100.0, 105.0) == 2
    assert len(calls) == 1


def _structured_df():
    """Trend up, then a 60-bar consolidation between ~95 and ~105 -- the
    fixture family tests/backtesting/test_backtest_scenarios.py uses, copied
    so the two files stay independent."""
    rng = np.random.RandomState(7)
    trend = list(100 * np.cumprod(1 + rng.normal(0.002, 0.01, 120)))
    box = [trend[-1] * (1 + 0.05 * np.sin(i / 4)) for i in range(60)]
    return make_ohlcv(trend + box)


@pytest.mark.invariant
@pytest.mark.slow
def test_replay_armed_never_reads_past_the_confirmation_bar():
    """NO-LOOKAHEAD: every plan issued at j <= t is identical on the full
    frame and on the frame truncated at t."""
    df = _structured_df()
    params = _params(min_target_confluence_count=1, min_stop_distance_pct=0.5,
                     max_stop_loss_pct=15.0, min_reward_pct=1.0)
    cells = [ar.Cell(10, 0.5, 0.10), ar.Cell(10, 0.5, 0.20)]
    t = len(df) - 15

    def signature(result):
        return sorted((j, kind, p.direction, p.entry_type, round(p.trigger_price, 6),
                       round(p.stop_loss, 6), round(p.tp1, 6))
                      for j, p, kind in result.issued if j <= t)

    full = ar.replay_armed("AAPL", df, "4w", cells, params=params)
    trunc = ar.replay_armed("AAPL", df.iloc[:t + 1], "4w", cells, params=params)
    assert any(r.counts["armed"] for r in full.values()), "fixture must arm at least once"
    for cell in cells:
        assert signature(full[cell.cell_id]) == signature(trunc[cell.cell_id])


def _perm_setup(monkeypatch):
    monkeypatch.setattr(ar, "atr", lambda df, period=14: pd.Series(1.0, index=df.index))
    df = _frame({27: REJECTION}, n=45)
    confirmed = [(_cand(index=25), ar.ArmOutcome("confirmed", 27, rx.R1, 27))]
    res = [levels.Level(T1, ["Fibonacci"])]
    sup = [levels.Level(90.0, ["Rolling S/R"])]
    kwargs = dict(level_cache={}, params=_params(),
                  level_map_at=lambda j: (sup, res), confluence_at=lambda *a: 3)
    return df, confirmed, kwargs


def test_permutations_are_seeded_and_stay_inside_each_arm_window(monkeypatch):
    df, confirmed, kwargs = _perm_setup(monkeypatch)
    first = ar.delay_permutations("AAPL", df, "4w", CELL, confirmed, n=50, seed=42, **kwargs)
    again = ar.delay_permutations("AAPL", df, "4w", CELL, confirmed, n=50, seed=42, **kwargs)
    assert first == again and len(first) == 50
    window_dates = {df.index[j].date().isoformat() for j in range(25, 31)}
    assert all(len(perm) <= 1 for perm in first)
    assert all(row[0] in window_dates for perm in first for row in perm)
    assert all(row[1].startswith("confluence:") and row[2] == "4w" for perm in first for row in perm)


def test_permutations_memoise_one_simulation_per_arm_bar(monkeypatch):
    df, confirmed, kwargs = _perm_setup(monkeypatch)
    calls = []
    real = ar.simulate_exit
    monkeypatch.setattr(ar, "simulate_exit", lambda *a, **k: calls.append(a[1]) or real(*a, **k))
    ar.delay_permutations("AAPL", df, "4w", CELL, confirmed, n=200, seed=42, **kwargs)
    assert len(calls) == len(set(calls)) <= CELL.n + 1


def test_a_random_bar_before_any_test_anchors_the_stop_at_the_arm_bar(monkeypatch):
    df, confirmed, kwargs = _perm_setup(monkeypatch)
    seen = {}
    real = ar.plan_at
    def spy(*a, **k):
        seen[k["j"]] = k["first_test_index"]
        return real(*a, **k)
    monkeypatch.setattr(ar, "plan_at", spy)
    ar.delay_permutations("AAPL", df, "4w", CELL, confirmed, n=200, seed=1, **kwargs)
    assert seen, "200 draws over 6 bars must visit some bar"
    for j, first_test in seen.items():
        assert first_test == (27 if j >= 27 else 25)
