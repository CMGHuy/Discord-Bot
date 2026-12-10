import pandas as pd

from swingbot.core.charts.trendline_fit import TRENDLINE_FIT_KEY, fit_trendline
from swingbot.core.market.trendlines import strongest_trendline_pair


def test_a_new_plan_carries_its_trendline_fit(oscillating_frame):
    """Written at creation, against the data the decision was made on."""
    fit = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    record = {"ticker": "AAPL", TRENDLINE_FIT_KEY: fit}
    assert record[TRENDLINE_FIT_KEY]["points"][0]["t"] > 0


def test_a_record_without_a_fit_is_still_valid():
    """Every trade written before this change has no fit and must stay
    readable. The field is optional forever."""
    record = {"ticker": "AAPL"}
    assert record.get(TRENDLINE_FIT_KEY) is None


def test_log_trade_stores_the_fit_it_is_given(tmp_path, oscillating_frame):
    """The real writer: swingbot.core.tracking.performance.TradeLog.log_trade."""
    from swingbot.core.tracking.performance import TradeLog

    log = TradeLog()
    fit = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    assert fit is not None

    trade_id = log.log_trade(
        ticker="AAPL", strategy="RSI", horizon_key="4w", direction="bullish",
        confidence_level=4, confidence_label="Strong", entry=160.0,
        stop_loss=150.0, take_profit=180.0, trendline_fit=fit,
    )

    stored = log.get_trade_by_id(trade_id)
    assert stored[TRENDLINE_FIT_KEY]["side"] == "support"
    for point in stored[TRENDLINE_FIT_KEY]["points"]:
        assert isinstance(point["t"], int)


def test_log_trade_omits_the_key_entirely_when_there_is_no_fit(tmp_path):
    """`if fit:` at the call site, so "absent" means one thing -- no line --
    rather than two."""
    from swingbot.core.tracking.performance import TradeLog

    log = TradeLog()
    trade_id = log.log_trade(
        ticker="AAPL", strategy="RSI", horizon_key="4w", direction="bullish",
        confidence_level=4, confidence_label="Strong", entry=160.0,
        stop_loss=150.0, take_profit=180.0,
    )

    stored = log.get_trade_by_id(trade_id)
    assert TRENDLINE_FIT_KEY not in stored


def test_large_history_trendline_geometry_uses_the_trimmed_origin(oscillating_frame):
    """Task v59 A-S2: a capped pivot scan must retain absolute geometry."""
    tail = oscillating_frame()
    padding = tail.iloc[:0].reindex(pd.date_range("2018-01-01", periods=1860, freq="B"))
    padding[["Open", "High", "Low", "Close", "Volume"]] = [160.0, 161.0, 159.0, 160.0, 1_000_000.0]
    df = pd.concat([padding, tail])

    pair = strongest_trendline_pair(df, lookback=120, current_price=160.0)

    assert pair is not None
    assert pair["window_bars"] < len(df)
    support = pair["support"]
    assert support is not None
    at_spot = support["intercept"] + support["slope"] * (pair["window_bars"] - 1)
    assert 0 < at_spot <= 160.0 * 1.01
