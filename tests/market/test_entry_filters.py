"""Tests for strategy_types constants and entry_filters."""
import pytest


def test_breakeven_trigger_fraction_is_a_valid_fraction():
    from swingbot.core.market.strategy_types import BREAKEVEN_TRIGGER_FRACTION
    assert 0.0 < BREAKEVEN_TRIGGER_FRACTION < 1.0


def test_strategy_gates_shape():
    from swingbot.core.market.strategy_types import STRATEGY_GATES
    for strat, gates in STRATEGY_GATES.items():
        assert set(gates) <= {"directions", "horizons"}


import numpy as np
import pandas as pd

from tests.conftest import make_trend_df, make_ohlcv, assert_entry_invariants
from swingbot.core.market import entry_filters as ef
from swingbot.core.market.strategy_types import STRATEGY_GATES
from tests.helpers import make_ohlcv as helpers_ohlcv


def test_shared_gates_uptrend(uptrend_df):
    from swingbot.core.market.entry_filters import compute_shared_gates
    g = compute_shared_gates(uptrend_df)
    for key in ("bull_regime", "bear_regime", "trend50_bull", "trend50_bear",
                "atr_floor", "atr_calm", "vol_ok"):
        assert g[key].dtype == bool
        assert not g[key].isna().any()
    # 200-SMA + 20-bar slope shift need 220 bars: nothing NaN-passes early
    assert not g["bull_regime"].iloc[:219].any()
    # a steady uptrend is a bull regime at the end, never a bear regime
    assert g["bull_regime"].iloc[-1]
    assert not g["bear_regime"].any()


def test_shared_gates_downtrend(downtrend_df):
    from swingbot.core.market.entry_filters import compute_shared_gates
    g = compute_shared_gates(downtrend_df)
    assert not g["bull_regime"].iloc[-1]
    # bear regime needs 200-SMA falling for 120 bars -> needs 320 bars, so
    # it can be True only late in the series
    assert g["bear_regime"].iloc[-1]
    assert not g["bear_regime"].iloc[:319].any()


def test_rolling_extreme_position_helpers():
    from swingbot.core.market.entry_filters import _rolling_argmax_pos, _rolling_argmin_pos
    s = pd.Series([1.0, 5.0, 2.0, 3.0, 4.0])
    amax = _rolling_argmax_pos(s, 3)
    amin = _rolling_argmin_pos(s, 3)
    assert np.isnan(amax.iloc[0]) and np.isnan(amax.iloc[1])
    assert amax.iloc[2] == 1        # window [1,5,2] -> max at position 1
    assert amin.iloc[2] == 0        # min at position 0
    assert amax.iloc[4] == 2        # window [2,3,4] -> max at last position


def test_entries_for_applies_direction_and_horizon_gates(monkeypatch, uptrend_df):
    import swingbot.core.market.entry_filters as ef

    fired = pd.Series(True, index=uptrend_df.index)
    monkeypatch.setitem(ef.ENTRY_FUNCS, "Stub", lambda df, hk, params=None: (fired.copy(), fired.copy()))

    monkeypatch.setitem(ef.STRATEGY_GATES, "Stub", {"directions": ("bullish",)})
    bull, bear = ef.entries_for("Stub", uptrend_df, "4w")
    assert bull.all() and not bear.any()

    monkeypatch.setitem(ef.STRATEGY_GATES, "Stub", {"horizons": ("2m",)})
    bull, bear = ef.entries_for("Stub", uptrend_df, "4w")
    assert not bull.any() and not bear.any()


def test_break_retest_gated_to_short_horizons(monkeypatch, uptrend_df):
    """v84 R7: Break & Retest fires only at 2m/3m/4m. The 6m cell was the
    only negative-expectancy horizon on TRAIN (27.8% WR, -0.157R)."""
    import swingbot.core.market.entry_filters as ef
    from swingbot.core.market.strategy_types import STRATEGY_GATES

    assert STRATEGY_GATES["Break & Retest"]["horizons"] == ("2m", "3m", "4m")

    fired = pd.Series(True, index=uptrend_df.index)
    monkeypatch.setitem(ef.ENTRY_FUNCS, "Break & Retest",
                        lambda df, hk, params=None: (fired.copy(), fired.copy()))

    bull_3m, bear_3m = ef.entries_for("Break & Retest", uptrend_df, "3m")
    assert bull_3m.all() and bear_3m.all()      # inside the gate, both directions

    bull_6m, bear_6m = ef.entries_for("Break & Retest", uptrend_df, "6m")
    assert not bull_6m.any() and not bear_6m.any()   # outside -> fully masked


def test_vwap_gated_to_4w_only(monkeypatch, uptrend_df):
    """v84 R11: VWAP narrowed to 4w. 6m/7m/8m/9m were all sub-floor under
    current arithmetic (35.7/40.0/38.5/11.1), 9m at -0.519R."""
    import swingbot.core.market.entry_filters as ef
    from swingbot.core.market.strategy_types import STRATEGY_GATES

    assert STRATEGY_GATES["VWAP"]["horizons"] == ("4w",)
    assert STRATEGY_GATES["VWAP"]["directions"] == ("bullish",)

    fired = pd.Series(True, index=uptrend_df.index)
    monkeypatch.setitem(ef.ENTRY_FUNCS, "VWAP",
                        lambda df, hk, params=None: (fired.copy(), fired.copy()))

    bull_4w, bear_4w = ef.entries_for("VWAP", uptrend_df, "4w")
    assert bull_4w.all()                 # inside the gate
    assert not bear_4w.any()             # bearish still masked by directions

    bull_9m, bear_9m = ef.entries_for("VWAP", uptrend_df, "9m")
    assert not bull_9m.any() and not bear_9m.any()


def _v_shape_down_then_flat():
    # Peak early (bar 350), decline to bar 470, small bounce at the end.
    # The swing HIGH precedes the swing LOW inside any recent window ->
    # down-impulse -> the old code would call a bounce here "bullish
    # retracement"; the fixed code must not.
    closes = np.concatenate([
        100 * 1.002 ** np.arange(350),                       # up to ~201
        100 * 1.002 ** 349 * 0.995 ** np.arange(1, 121),     # down ~45%
        np.full(29, 100 * 1.002 ** 349 * 0.995 ** 120 * 1.002),
    ])
    return make_ohlcv(closes, spread_pct=2.0)


def test_fibonacci_no_bullish_entries_on_down_impulse():
    from swingbot.core.market.entry_filters import fibonacci_entries
    df = _v_shape_down_then_flat()
    bull, bear = fibonacci_entries(df, "4w")
    assert_entry_invariants(bull, bear, df)
    # last 40 bars: price is bouncing off a decline -- swing direction is
    # DOWN, so no bullish fib-retracement entries are allowed there
    assert not bull.iloc[-40:].any()


def test_fibonacci_bullish_requires_bull_regime(downtrend_df):
    from swingbot.core.market.entry_filters import fibonacci_entries
    bull, bear = fibonacci_entries(downtrend_df, "4w")
    assert_entry_invariants(bull, bear, downtrend_df)
    assert not bull.any()


GATED_BY_MA50 = ["EMA Crossover", "VWAP", "Fibonacci"]  # extended by later tasks


def test_bullish_entries_respect_trend_gates(market_df):
    """Wiring invariant: every bullish entry bar must satisfy the shared
    trend gates the strategy declares (close above the 50- and 200-SMA)."""
    from swingbot.core.market.entry_filters import ENTRY_FUNCS, compute_shared_gates
    g = compute_shared_gates(market_df)
    for strat in GATED_BY_MA50:
        if strat not in ENTRY_FUNCS:
            continue
        bull, bear = ENTRY_FUNCS[strat](market_df, "4w")
        assert_entry_invariants(bull, bear, market_df)
        fired = bull[bull].index
        assert g["trend50_bull"].loc[fired].all(), f"{strat}: bull entry below 50-SMA"
        assert g["bull_regime"].loc[fired].all(), f"{strat}: bull entry outside bull regime"


def test_ema_cross_not_extended(market_df):
    """No bullish EMA entry may be more than ext_atr ATRs above the fast EMA."""
    from swingbot.core.market.entry_filters import ema_cross_entries, compute_shared_gates, DEFAULT_PARAMS
    from swingbot.core.market.indicators import ema
    from swingbot.core.market.strategy_types import HORIZONS
    g = compute_shared_gates(market_df)
    bull, _ = ema_cross_entries(market_df, "4w")
    fast = ema(market_df["Close"], HORIZONS["4w"]["ema_fast"])
    cap = DEFAULT_PARAMS["EMA Crossover"]["ext_atr"]
    ext = (market_df["Close"] - fast).abs() / g["atr14"]
    assert (ext[bull] <= cap + 1e-9).all()


def test_vwap_entries_flat_market_produces_nothing(flat_df):
    from swingbot.core.market.entry_filters import vwap_entries
    bull, bear = vwap_entries(flat_df, "4w")
    assert not bull.any() and not bear.any()   # atr_floor gate blocks dead tape


def _make_vwap_reclaim_df(n, daily_drift_pct, amp_pct=3.0, period=20,
                          spread_pct=2.0, start_price=100.0):
    """v84 R14: `make_trend_df`'s smooth monotonic close never produces a
    VWAP reclaim -- once the rolling-VWAP window fills, close - vwap is
    positive for the rest of the series (it never dips back to/below vwap),
    so `held_bull` in `vwap_entries` is always all-False regardless of drift
    (verified: both 0.005%/day and 0.30%/day drift via plain `make_trend_df`
    yield zero bullish entries with the gate on OR off -- not a useful test).
    A small oscillation riding the trend restores genuine dip-then-reclaim
    events so the slope gate has something real to bite on."""
    t = np.arange(n)
    trend = start_price * (1 + daily_drift_pct / 100) ** t
    osc = 1 + (amp_pct / 100) * np.sin(2 * np.pi * t / period)
    return make_ohlcv(trend * osc, spread_pct=spread_pct)


def test_vwap_slope_persistence_gate_suppresses_flat_vwap():
    """v84 R14 fallback: a reclaim while VWAP itself is flat is filtered.
    Current vwap_up is a magnitude-free 3-bar direction check, so a
    barely-rising VWAP passes it."""
    from swingbot.core.market.entry_filters import vwap_entries

    flat = _make_vwap_reclaim_df(400, +0.005)   # near-flat drift: VWAP slope ~ 0
    on, _ = vwap_entries(flat, "4w", params={"min_vwap_slope_atr": 0.25})
    off, _ = vwap_entries(flat, "4w", params={"min_vwap_slope_atr": None})
    assert off.sum() >= on.sum()
    assert on.sum() < off.sum()           # the gate must actually bite here

    strong = _make_vwap_reclaim_df(400, +0.10)  # steep trend: VWAP clearly rising
    s_on, _ = vwap_entries(strong, "4w", params={"min_vwap_slope_atr": 0.25})
    s_off, _ = vwap_entries(strong, "4w", params={"min_vwap_slope_atr": None})
    assert s_off.sum() > 0                # sanity: the strong case fires at all
    assert s_on.sum() == s_off.sum()      # unaffected where VWAP genuinely trends


@pytest.mark.invariant
def test_vwap_slope_gate_off_is_byte_identical():
    from swingbot.core.market.entry_filters import vwap_entries
    from tests.conftest import make_trend_df

    df = make_trend_df(300, +0.2)
    a, b = vwap_entries(df, "4w")
    c, d = vwap_entries(df, "4w", params={"min_vwap_slope_atr": None})
    assert (a == c).all() and (b == d).all()


GATED_BY_MA50.extend(["MACD", "MA Ribbon"])


def test_macd_bullish_entries_have_rising_histogram(market_df):
    from swingbot.core.market.entry_filters import macd_entries
    from swingbot.core.market.indicators import macd as macd_fn
    from swingbot.core.market.strategy_types import MACD_PERIODS_BY_HORIZON
    bull, bear = macd_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    f, s, sig = MACD_PERIODS_BY_HORIZON["4w"]
    hist = macd_fn(market_df["Close"], fast=f, slow=s, signal=sig)["histogram"]
    fired = bull[bull].index
    assert (hist.loc[fired] > hist.shift(1).loc[fired]).all()
    assert (hist.shift(1).loc[fired] > hist.shift(2).loc[fired]).all()


def test_ma_ribbon_slope_agreement(market_df):
    from swingbot.core.market.entry_filters import ma_ribbon_entries, RIBBON_PERIODS_BY_HORIZON
    bull, bear = ma_ribbon_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    _, _, slow_p = RIBBON_PERIODS_BY_HORIZON["4w"]
    slow_sma = market_df["Close"].rolling(slow_p).mean()
    fired = bull[bull].index
    assert (slow_sma.loc[fired] > slow_sma.shift(10).loc[fired]).all()


GATED_BY_MA50.extend(["Support/Resistance", "Break & Retest"])


def test_sr_bullish_breakout_bar_quality(market_df):
    """Every S/R bullish entry must close in the top 40% of its bar and not
    gap more than 3% above the broken level."""
    from swingbot.core.market.entry_filters import support_resistance_entries, DEFAULT_PARAMS
    from swingbot.core.market.strategy_types import HORIZONS
    bull, bear = support_resistance_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    lb = HORIZONS["4w"]["sr_lookback"]
    resistance = market_df["High"].rolling(lb).max().shift(1)
    frac = DEFAULT_PARAMS["Support/Resistance"]["close_frac"]
    for ts in bull[bull].index:
        row = market_df.loc[ts]
        rng = row["High"] - row["Low"]
        assert row["Close"] >= row["High"] - frac * rng
        assert row["Open"] <= resistance.loc[ts] * 1.03


def test_break_retest_entry_bar_bounces(market_df):
    """B&R bullish entries must close above the prior bar's high (the retest
    has already turned, we are not catching the falling knife into the level)."""
    from swingbot.core.market.entry_filters import break_retest_entries
    bull, bear = break_retest_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    prev_high = market_df["High"].shift(1)
    fired = bull[bull].index
    assert (market_df["Close"].loc[fired] > prev_high.loc[fired]).all()


def test_rsi_bullish_requires_confirmation_bar(market_df):
    from swingbot.core.market.entry_filters import rsi_entries
    bull, bear = rsi_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    prev_high = market_df["High"].shift(1)
    fired = bull[bull].index
    assert (market_df["Close"].loc[fired] > prev_high.loc[fired]).all()


def test_rsi_bullish_requires_rising_200sma(market_df):
    from swingbot.core.market.entry_filters import rsi_entries, compute_shared_gates
    g = compute_shared_gates(market_df)
    bull, _ = rsi_entries(market_df, "4w")
    fired = bull[bull].index
    assert g["bull_regime_slope_only"].loc[fired].all()


def test_rsi_no_bullish_in_sustained_downtrend(downtrend_df):
    from swingbot.core.market.entry_filters import rsi_entries
    bull, _ = rsi_entries(downtrend_df, "4w")
    assert not bull.any()


GATED_BY_MA50.extend(["RSI Divergence", "Volume Profile"])


def test_hvn_share_sums_correctly():
    """On a series that trades one price 80% of the time, the HVN share must
    reflect that dominance."""
    from swingbot.core.market.entry_filters import _vectorized_hvn
    closes = np.where(np.arange(300) % 5 == 0, 110.0, 100.0)  # 20% at 110
    df = make_ohlcv(closes, spread_pct=0.5)
    hvn, share = _vectorized_hvn(df, lookback=60)
    assert hvn.iloc[-1] == pytest.approx(100.0, rel=0.05)
    assert share.iloc[-1] > 50.0


def test_volume_profile_entries_respect_node_share(market_df):
    from swingbot.core.market.entry_filters import volume_profile_entries, _vectorized_hvn, DEFAULT_PARAMS
    from swingbot.core.market.strategy_types import HORIZONS
    bull, bear = volume_profile_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    _, share = _vectorized_hvn(market_df, HORIZONS["4w"]["sr_lookback"])
    min_share = DEFAULT_PARAMS["Volume Profile"]["node_share"]
    fired = bull[bull].index
    assert (share.loc[fired] >= min_share).all()


def test_rsi_divergence_bull_entries_have_turning_rsi(market_df):
    from swingbot.core.market.entry_filters import rsi_divergence_entries, DEFAULT_PARAMS
    from swingbot.core.market.indicators import rsi as rsi_fn
    bull, bear = rsi_divergence_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)
    r = rsi_fn(market_df["Close"], 14)
    reclaim = DEFAULT_PARAMS["RSI Divergence"]["rsi_reclaim"]
    fired = bull[bull].index
    assert (r.loc[fired] > reclaim).all()
    assert (r.loc[fired] > r.shift(1).loc[fired]).all()


def test_elliott_entry_levels_include_wave0(market_df):
    from swingbot.core.market.indicators import elliott_wave3_entries
    _, _, levels = elliott_wave3_entries(market_df, 7.0)
    for lv in levels.values():
        # Task 104 (rescue): entry_levels also carries each wave point's bar
        # index so entry_filters.elliott_wave_entries can gate on wave-2
        # retrace depth/duration/overlap without recomputing pivots.
        assert set(lv) == {"wave0", "wave1", "wave2",
                            "wave0_idx", "wave1_idx", "wave2_idx"}


def test_elliott_only_fires_on_4w(market_df):
    from swingbot.core.market.entry_filters import elliott_wave_entries
    for hk in ("2w", "2m", "3m", "6m"):
        bull, bear = elliott_wave_entries(market_df, hk)
        assert not bull.any() and not bear.any()
    bull, bear = elliott_wave_entries(market_df, "4w")
    assert_entry_invariants(bull, bear, market_df)


def test_elliott_wave2_depth_gate(market_df):
    """Every fired entry must correspond to a wave-2 retracing 30-80% of wave 1."""
    from swingbot.core.market.entry_filters import elliott_wave_entries, DEFAULT_PARAMS
    from swingbot.core.market.indicators import elliott_wave3_entries
    from swingbot.core.market.strategy_types import HORIZONS
    bull, bear = elliott_wave_entries(market_df, "4w")
    _, _, levels = elliott_wave3_entries(market_df, HORIZONS["4w"]["max_risk_pct"])
    p = DEFAULT_PARAMS["Elliott Wave"]
    positions = {market_df.index.get_loc(ts) for ts in bull[bull].index.union(bear[bear].index)}
    for j in positions:
        lv = levels[j]
        depth = abs(lv["wave1"] - lv["wave2"]) / abs(lv["wave1"] - lv["wave0"])
        assert p["depth_min"] <= depth <= p["depth_max"]


def test_live_signals_agree_with_entry_filters(market_df):
    """For every strategy and a spread of horizons, the live signal's
    `triggered` flag must equal the last bar of the entry-filter series."""
    from swingbot.core.market.strategy import STRATEGY_FUNCS
    from swingbot.core.market.entry_filters import entries_for
    for strat, func in STRATEGY_FUNCS.items():
        for hk in ("2w", "4w", "2m"):
            res = func("TEST", market_df, hk)
            bull, bear = entries_for(strat, market_df, hk)
            expected = bool(bull.iloc[-1] or bear.iloc[-1])
            assert res.triggered == expected, f"{strat}/{hk}"
            if expected:
                assert res.trend == ("bullish" if bull.iloc[-1] else "bearish")


def test_entries_for_masks_1w_and_honours_a_cell(market_df):
    """From the v113 no-lift witness: entries_for masks 1w and honours a cell."""
    raw_bull, raw_bear = ef.ENTRY_FUNCS["RSI Divergence"](market_df, "1w", None)
    bull, bear = ef.entries_for("RSI Divergence", market_df, "1w")
    assert not bull.any() and not bear.any()
    with ef.gate_override("RSI Divergence", {"cells": {("bearish", "1w")}}):
        bull, bear = ef.entries_for("RSI Divergence", market_df, "1w")
    assert not bull.any()
    pd.testing.assert_series_equal(bear, raw_bear, check_names=False)
    assert raw_bull.any() or raw_bear.any(), "fixture must fire at least once on 1w"


@pytest.fixture
def frame(monkeypatch):
    df = helpers_ohlcv([100.0] * 300, start="2025-01-02")
    on = pd.Series(True, index=df.index)
    monkeypatch.setitem(ef.ENTRY_FUNCS, "Fake", lambda d, hk, params=None: (on.copy(), on.copy()))
    monkeypatch.setattr(ef, "apply_regime_gate", lambda bull, bear, strategy, regimes: (bull, bear))
    return df


def test_horizons_by_direction_overrides_only_that_direction(frame, monkeypatch):
    """From the v93 no-lift witness: horizons_by_direction overrides the horizon axis for that direction only."""
    monkeypatch.setitem(STRATEGY_GATES, "Fake", {"directions": ("bullish", "bearish"), "horizons": ("2m",),
                                                   "horizons_by_direction": {"bearish": ("4w", "2m")}})
    bull, bear = ef.entries_for("Fake", frame, "4w", regimes=pd.Series("x", index=frame.index))
    assert not bull.any() and bear.all()
    bull, bear = ef.entries_for("Fake", frame, "2m", regimes=pd.Series("x", index=frame.index))
    assert bull.all() and bear.all()
    bull, bear = ef.entries_for("Fake", frame, "9m", regimes=pd.Series("x", index=frame.index))
    assert not bull.any() and not bear.any()


def test_direction_mask_and_gate_override_restore(frame, monkeypatch):
    """From the v93 no-lift witness: the direction mask, and gate_override set/remove/restore."""
    monkeypatch.setitem(STRATEGY_GATES, "Fake", {"directions": ("bullish",)})
    bull, bear = ef.entries_for("Fake", frame, "4w", regimes=pd.Series("x", index=frame.index))
    assert bull.all() and not bear.any()
    with ef.gate_override("Fake", {"directions": ("bullish", "bearish")}):
        assert STRATEGY_GATES["Fake"] == {"directions": ("bullish", "bearish")}
    assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}
    with ef.gate_override("Fake", None):
        assert "Fake" not in STRATEGY_GATES
    assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}


def test_gate_override_restores_after_exception(monkeypatch):
    """From the v93 no-lift witness: gate_override restores the gates after an exception."""
    monkeypatch.setitem(STRATEGY_GATES, "Fake", {"directions": ("bullish",)})
    with pytest.raises(RuntimeError):
        with ef.gate_override("Fake", {}):
            raise RuntimeError("boom")
    assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}
