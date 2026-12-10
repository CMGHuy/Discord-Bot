"""P0 market context layer -- see
docs/superpowers/specs/implemented/2026-08-08-v17-market-context-and-level-lifecycle-design.md

The load-bearing tests here are the alignment ones. A market-context gate is
exactly the feature where an off-by-one silently leaks tomorrow's regime into
today's entry: the backtest looks excellent and live underperforms, with
nothing failing anywhere. `test_attach_is_truncation_invariant` and
`test_shifting_spy_changes_the_context` are what make that class of bug
detectable.
"""
import numpy as np
import pandas as pd
import pytest

from tests.conftest import make_ohlcv, make_trend_df
from swingbot.core.market import market_context as mc
from swingbot.core.edge.regime2 import REGIMES, regime_series


def _spy(n=400, daily_pct=0.15):
    return make_trend_df(n, daily_pct)


# --- attach -----------------------------------------------------------------

def test_attach_adds_every_declared_column_and_preserves_the_frame():
    spy = _spy()
    df = make_trend_df(300, 0.10)

    out = mc.attach(df, spy_df=spy)

    assert out.index.equals(df.index)
    for col in mc.CTX_COLUMNS:
        assert col in out.columns
    # original frame untouched -- attach returns a copy
    assert not any(c in df.columns for c in mc.CTX_COLUMNS)
    # OHLCV survives unchanged
    for col in ("Open", "High", "Low", "Close", "Volume"):
        assert out[col].equals(df[col])


def test_attach_labels_match_regime_series_on_shared_dates():
    spy = _spy()
    out = mc.attach(spy.copy(), spy_df=spy)

    expected = regime_series(spy)
    assert out["ctx_regime"].equals(expected)


def test_regime_labels_are_from_the_known_set():
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())
    assert set(out["ctx_regime"].dropna().unique()) <= set(REGIMES)


def test_rv_percentile_is_a_unit_interval():
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())
    rv = out["ctx_rv_pct"].dropna()

    assert len(rv) > 0
    assert rv.between(0.0, 1.0).all()


def test_reserved_cot_column_exists_but_is_empty():
    # P2b declares the column now so the block's shape never changes later.
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())
    assert "ctx_cot_z" in out.columns
    assert out["ctx_cot_z"].isna().all()


# --- alignment --------------------------------------------------------------

@pytest.mark.invariant
def test_ticker_bars_before_spy_history_are_nan_not_backfilled():
    spy = make_trend_df(200, 0.15)                      # starts 2019-01-01
    early = make_ohlcv(np.full(260, 50.0), start="2018-01-01")

    out = mc.attach(early, spy_df=spy)
    pre = out.loc[out.index < spy.index[0], "ctx_regime"]

    assert len(pre) > 0, "fixture must actually straddle SPY's first bar"
    assert pre.isna().all(), "bfill/interpolate would leak the future backwards"


@pytest.mark.invariant
def test_holes_in_the_ticker_index_forward_fill_from_the_last_spy_bar():
    spy = _spy(300)
    df = spy.iloc[::3].copy()          # ticker trades every 3rd day (halts)

    out = mc.attach(df, spy_df=spy)
    expected = regime_series(spy).reindex(df.index)

    assert out["ctx_regime"].equals(expected)


@pytest.mark.invariant
def test_attach_is_truncation_invariant():
    """Context at bar i must not change when the future is deleted.

    This is the structural NO-LOOKAHEAD proof: if any ctx_ column at bar i is
    computed from bars > i, truncating the frame changes the answer.
    """
    spy = _spy(400)
    df = make_trend_df(400, 0.10)
    i = 350

    full = mc.attach(df, spy_df=spy).iloc[i]
    truncated = mc.attach(df.iloc[:i + 1], spy_df=spy.iloc[:i + 1]).iloc[i]

    assert full["ctx_regime"] == truncated["ctx_regime"]
    assert full["ctx_rv_pct"] == pytest.approx(truncated["ctx_rv_pct"], nan_ok=True)


def test_shifting_spy_changes_the_context():
    """Proves attach reads the *aligned* SPY bar rather than a fixed one.

    Without this, a broken implementation that pinned every row to SPY's last
    regime would still pass every other alignment test here.
    """
    spy = _spy(400)
    spiky = make_trend_df(60, -1.2)
    spy.iloc[200:260] = spiky.values                  # a localised regime shift
    df = make_trend_df(400, 0.10)

    base = mc.attach(df, spy_df=spy)["ctx_regime"]
    shifted = mc.attach(df, spy_df=spy.shift(30).bfill())["ctx_regime"]

    assert not base.equals(shifted)


# --- accessor ---------------------------------------------------------------

def test_get_returns_none_when_the_gate_flag_is_off(monkeypatch):
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", False, raising=False)
    df = make_trend_df(300, 0.10)      # no context attached at all

    assert mc.get(df, "ctx_regime") is None


def test_get_raises_when_the_flag_is_on_and_context_is_missing(monkeypatch):
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    df = make_trend_df(300, 0.10)

    with pytest.raises(mc.MissingContextError):
        mc.get(df, "ctx_regime")


def test_get_returns_the_series_when_present(monkeypatch):
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())

    got = mc.get(out, "ctx_regime")
    assert got is not None
    assert got.index.equals(out.index)


def test_get_rejects_an_undeclared_column(monkeypatch):
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())

    with pytest.raises(ValueError):
        mc.get(out, "ctx_not_a_real_column")


def test_has_context_is_true_only_after_attach():
    df = make_trend_df(300, 0.10)
    assert not mc.has_context(df)
    assert mc.has_context(mc.attach(df, spy_df=_spy()))


def test_a_partial_context_block_does_not_count_as_context():
    # A frame rebuilt without going through attach can lose columns; that must
    # read as "no context", never as "context, some of it missing".
    out = mc.attach(make_trend_df(300, 0.10), spy_df=_spy())
    mangled = out.drop(columns=["ctx_rv_pct"])

    assert not mc.has_context(mangled)


def test_attach_rejects_a_spy_frame_without_close():
    with pytest.raises(ValueError):
        mc.attach(make_trend_df(300, 0.10), spy_df=pd.DataFrame({"Open": [1.0]}))


# --- end-to-end wiring ------------------------------------------------------
#
# The point of P0. Before this, apply_regime_gate was correct but starved:
# nothing in `run_backtest -> _vectorized_entries -> entries_for` or in live
# `evaluate_all` ever supplied a regimes series, so the gate masked nothing no
# matter how REGIME_ALLOW was configured (edge-engine-v4, task E24/E33).

def _entries(df, strategy="RSI Divergence"):
    # RSI Divergence at 4w is one of the few strategies that actually fires on
    # the shared market_df walk (bull=7, bear=4); plain "RSI" fires zero times,
    # which would make the masking assertions below pass vacuously.
    from swingbot.core.market.entry_filters import entries_for
    return entries_for(strategy, df, "4w")


def test_gate_masks_entries_when_context_comes_from_the_frame(monkeypatch, market_df):
    from swingbot.core.market import strategy_types

    # A smooth exponential trend never dips, so RSI dip-buying never fires and
    # the assertion below would pass vacuously -- market_df is a real walk.
    spy = _spy(len(market_df))
    df = mc.attach(market_df, spy_df=spy)

    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", False, raising=False)
    ungated_bull, ungated_bear = _entries(df)

    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    monkeypatch.setitem(strategy_types.REGIME_ALLOW, "RSI Divergence", ("bear_volatile",))
    gated_bull, gated_bear = _entries(df)

    # the SPY fixture is a steady quiet uptrend -> bull_quiet on every bar, so
    # allowing only bear_volatile must remove every entry
    assert (ungated_bull.sum() + ungated_bear.sum()) > 0, "fixture produced no entries to gate"
    assert gated_bull.sum() == 0
    assert gated_bear.sum() == 0


@pytest.mark.invariant
def test_gate_is_inert_without_a_regime_allow_entry(monkeypatch, market_df):
    spy = _spy(len(market_df))
    df = mc.attach(market_df, spy_df=spy)

    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", False, raising=False)
    base = _entries(df)
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    gated = _entries(df)          # no REGIME_ALLOW key for this strategy

    assert base[0].equals(gated[0])
    assert base[1].equals(gated[1])


def test_entries_fail_closed_on_a_frame_that_never_saw_attach(monkeypatch):
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", True, raising=False)
    bare = make_trend_df(500, 0.10)

    with pytest.raises(mc.MissingContextError):
        _entries(bare)


@pytest.mark.invariant
def test_entries_are_untouched_when_the_flag_is_off_and_context_is_absent(monkeypatch):
    # The default production state today: flag off, no context anywhere.
    monkeypatch.setattr("swingbot.config.REGIME_GATES_ENABLED", False, raising=False)
    bull, bear = _entries(make_trend_df(500, 0.10))

    assert bull.index.equals(bear.index)


# --- v104 B2 columns -----------------------------------------------------------

def test_spy_down_flags_a_falling_market_only():
    falling = mc.attach(make_trend_df(200, -0.3), spy_df=make_trend_df(200, -0.3))
    rising = mc.attach(make_trend_df(200, 0.3), spy_df=make_trend_df(200, 0.3))
    assert falling["ctx_spy_down"].iloc[-1] == 1.0
    assert rising["ctx_spy_down"].iloc[-1] == 0.0
    assert falling["ctx_spy_down"].iloc[:69].isna().all()      # MA50 needs 50 bars, its shift 20 more


def test_spy_ret63_is_the_63_bar_return():
    spy = _spy(200)
    out = mc.attach(spy.copy(), spy_df=spy)
    expected = spy["Close"].iloc[-1] / spy["Close"].iloc[-64] - 1.0
    assert out["ctx_spy_ret63"].iloc[-1] == pytest.approx(expected)


@pytest.mark.invariant
def test_new_spy_columns_are_truncation_invariant():
    spy = _spy(400)
    df = make_trend_df(400, 0.10)
    i = 350
    full = mc.attach(df, spy_df=spy).iloc[i]
    truncated = mc.attach(df.iloc[:i + 1], spy_df=spy.iloc[:i + 1]).iloc[i]
    for col in ("ctx_spy_down", "ctx_spy_ret63"):
        assert full[col] == pytest.approx(truncated[col], nan_ok=True)


# --- v262: context_block / attach(ctx=) / block_for --------------------------

def _pre_spy_frame():
    return make_ohlcv(np.full(260, 50.0), start="2018-01-01")


def _holes_frame():
    return _spy(300).iloc[::3].copy()


@pytest.mark.parametrize("make_df", [lambda: make_trend_df(300, 0.10), _holes_frame, _pre_spy_frame],
                         ids=["plain", "index-holes", "starts-before-spy"])
def test_attach_ctx_equals_per_frame(make_df):
    spy, df = _spy(300), make_df()
    per_frame = mc.attach(df, spy_df=spy)
    with_block = mc.attach(df, spy_df=spy, ctx=mc.context_block(spy))
    pd.testing.assert_frame_equal(with_block, per_frame, check_exact=True)
    assert list(with_block.dtypes) == list(per_frame.dtypes)
    assert with_block.isna().equals(per_frame.isna())


def test_the_block_carries_the_four_spy_series_in_attach_order():
    block = mc.context_block(_spy())
    assert [name for name, _ in block.series] == ["ctx_regime", "ctx_rv_pct", "ctx_spy_down", "ctx_spy_ret63"]
    assert block.series[0][1].equals(regime_series(_spy()))


def test_attach_with_a_block_computes_no_spy_series(monkeypatch):
    spy, df = _spy(), make_trend_df(300, 0.10)
    block = mc.context_block(spy)
    monkeypatch.setattr(mc, "regime_series", lambda s: pytest.fail("recomputed regime_series"))
    monkeypatch.setattr(mc, "_rv_percentile", lambda s: pytest.fail("recomputed rv percentile"))
    out = mc.attach(df, spy_df=spy, ctx=block)
    assert mc.has_context(out)


def test_block_for_memoises_the_same_frame_object(monkeypatch):
    spy, calls = _spy(), []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda s: calls.append(1) or real(s))
    first, second = mc.block_for(spy), mc.block_for(spy)
    assert first is second and len(calls) == 1


def test_block_for_recomputes_for_a_copy_or_a_grown_frame(monkeypatch):
    spy, calls = _spy(), []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda s: calls.append(len(s)) or real(s))
    mc.block_for(spy)
    mc.block_for(spy.copy())
    mc.block_for(spy.iloc[:-1])
    assert calls == [400, 400, 399]


def test_attach_ctx_is_truncation_invariant():
    spy, df, i = _spy(400), make_trend_df(400, 0.10), 350
    full = mc.attach(df, spy_df=spy, ctx=mc.block_for(spy)).iloc[i]
    cut_spy = spy.iloc[:i + 1]
    truncated = mc.attach(df.iloc[:i + 1], spy_df=cut_spy, ctx=mc.block_for(cut_spy)).iloc[i]
    for col in ("ctx_regime", "ctx_spy_down"):
        assert full[col] == truncated[col] or (full[col] != full[col] and truncated[col] != truncated[col])
    assert full["ctx_rv_pct"] == pytest.approx(truncated["ctx_rv_pct"], nan_ok=True)
    assert full["ctx_spy_ret63"] == pytest.approx(truncated["ctx_spy_ret63"], nan_ok=True)


def test_attach_with_a_block_still_rejects_a_spy_frame_without_close():
    spy = _spy()
    block = mc.context_block(spy)
    with pytest.raises(ValueError):
        mc.attach(make_trend_df(300, 0.10), spy_df=spy.drop(columns=["Close"]), ctx=block)


def test_context_block_rejects_a_spy_frame_without_close():
    with pytest.raises(ValueError):
        mc.context_block(_spy().drop(columns=["Close"]))
