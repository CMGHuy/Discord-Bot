from swingbot.core.charts.trendline_fit import fit_trendline


def test_returns_none_when_nothing_is_drawable(oscillating_frame):
    tiny = oscillating_frame(5)
    assert fit_trendline(tiny, lookback=120, current_price=100.0, is_bull=True) is None


def test_fit_is_serialisable_and_json_safe(oscillating_frame):
    fit = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    assert fit is not None
    assert set(fit) >= {"slope", "intercept", "points", "side", "lookback", "fit_at"}
    for point in fit["points"]:
        assert isinstance(point["t"], int)
        assert isinstance(point["price"], float)


def test_the_same_frame_fits_the_same_line_twice(oscillating_frame):
    """The whole point of extracting this: one fit, one answer."""
    a = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    b = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    assert a["slope"] == b["slope"]
    assert a["points"] == b["points"]


def test_pivots_are_the_touches_and_not_the_line_ends(oscillating_frame):
    """The distinction the whole chart rests on.

    `points` are where the drawn segment starts and stops. `pivots` are the
    bars that actually touched the line and earned it its strength. Drawing
    the ends as diamonds puts two markers under a label claiming `strength`
    of them -- a bug trade_chart.py has already had once.
    """
    fit = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    assert len(fit["points"]) == 2
    assert fit["pivots"], "a line with strength must carry the touches that earned it"
    assert len(fit["pivots"]) >= 2
    for pivot in fit["pivots"]:
        assert isinstance(pivot["t"], int)
        assert isinstance(pivot["price"], float)
    # Every pivot sits inside the drawn segment's own time span.
    first, last = fit["points"][0]["t"], fit["points"][1]["t"]
    for pivot in fit["pivots"]:
        assert first <= pivot["t"] <= last


def test_the_pair_is_kept_verbatim_for_the_png(oscillating_frame):
    """trade_chart.py reads a support/resistance pair at seven sites. Storing
    it whole is what lets the PNG read the stored fit through the identical
    shape it computes today."""
    fit = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    pair = fit["pair"]
    assert "window_bars" in pair
    assert set(pair) >= {"support", "resistance", "window_bars"}
    side = pair[fit["side"]]
    assert side["slope"] == fit["slope"]
    assert side["intercept"] == fit["intercept"]
    assert "touches" in side, "the diamonds the PNG draws come from here"


def test_a_bull_trade_fits_support_and_a_bear_fits_resistance(oscillating_frame):
    bull = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    bear = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=False)
    assert bull["side"] == "support"
    assert bear["side"] == "resistance"
