import os

import pytest

from swingbot.core.charts.trade_chart import generate_trade_chart
from tests.helpers import make_ohlcv
from tests.planning.test_plan_engine_model import _plan
from tests.conftest import assert_rendered

# ~85% of suite runtime lives in nine files like this one; excluded from
# the fast tier (scripts/dev/testrun.py fast). See docs/claude/testing-cost.md.
pytestmark = pytest.mark.slow


@pytest.mark.parametrize("tp2", [104.0, None])
def test_chart_renders_with_plan_overlays(tmp_path, tp2):
    df = make_ohlcv([100 + i * 0.2 for i in range(120)])
    plan = _plan(entry_type="stop_entry", trigger_price=102.5,
                stop_loss=98.0, tp1=103.5, tp2=tp2)
    path = generate_trade_chart("AAPL", df, entry=102.5, stop_loss=98.0,
                                take_profit=103.5, direction="bullish",
                                strategy="Fibonacci", horizon_label="4-Week Swing",
                                out_dir=str(tmp_path), plan_v2=plan)
    assert path and os.path.exists(path)
    assert_rendered(path)


def test_chart_without_plan_unchanged(tmp_path):
    df = make_ohlcv([100 + i * 0.2 for i in range(120)])
    path = generate_trade_chart("AAPL", df, entry=102.5, stop_loss=98.0,
                                take_profit=103.5, direction="bullish",
                                strategy="Fibonacci", horizon_label="4-Week Swing",
                                out_dir=str(tmp_path))
    assert path and os.path.exists(path)      # legacy call keeps working


def _partial_plan_chart(tmp_path):
    from swingbot.core.planning.plan_engine import PlanStatus, record_transition
    df = make_ohlcv([100 + i * 0.3 for i in range(120)])
    plan = _plan(entry_price=100.0, stop_loss=95.0, tp1=110.0,
                working_stop=112.0, runner_high_close=float(df["Close"].max()))
    record_transition(plan, PlanStatus.ACTIVE, at="t")
    record_transition(plan, PlanStatus.PARTIAL, at="t")
    return generate_trade_chart("AAPL", df, entry=100.0, stop_loss=95.0,
                                take_profit=110.0, direction="bullish",
                                strategy="Fibonacci", horizon_label="4-Week Swing",
                                out_dir=str(tmp_path), plan_v2=plan)


def test_partial_plan_renders_trail_and_banked_annotation(tmp_path):
    path = _partial_plan_chart(tmp_path)
    assert path
    assert_rendered(path)


def test_trail_is_drawn_in_the_warning_colour(tmp_path, monkeypatch):
    """v277 §1.2: the trail is a stop, so it keeps orange; price does not."""
    import matplotlib.axes
    from swingbot.core.charts.chart_style import TRAIL_COLOR
    seen = []
    real = matplotlib.axes.Axes.text

    def spy(self, x, y, s, *args, **kwargs):
        seen.append((s, kwargs.get("color")))
        return real(self, x, y, s, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "text", spy)
    _partial_plan_chart(tmp_path)
    assert (" trail", TRAIL_COLOR) in seen


def test_the_trail_has_its_own_dash(tmp_path, monkeypatch):
    """v277: the trail must read apart from price (dotted) and every level."""
    import matplotlib.axes
    from swingbot.core.charts.chart_style import LEVEL_DASHES, TRAIL_COLOR, TRAIL_DASH
    seen = []
    real = matplotlib.axes.Axes.plot

    def spy(self, *args, **kwargs):
        if kwargs.get("color") == TRAIL_COLOR:
            seen.append(kwargs.get("linestyle"))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "plot", spy)
    _partial_plan_chart(tmp_path)
    assert seen == [TRAIL_DASH]
    # "-" is the TP1 line's default
    assert TRAIL_DASH not in set(LEVEL_DASHES.values()) | {"-"}


def test_level_lines_carry_their_role_dash(tmp_path, monkeypatch):
    from swingbot.core.charts import trade_chart as tc
    from swingbot.core.charts.chart_style import (
        CURRENT_PRICE_COLOR, ENTRY_COLOR, STOP_COLOR, level_linestyle)
    seen = {}
    real = tc.mpf.plot

    def spy(*args, **kwargs):
        seen.update(kwargs.get("hlines") or {})
        return real(*args, **kwargs)

    monkeypatch.setattr(tc.mpf, "plot", spy)
    df = make_ohlcv([100 + i * 0.2 for i in range(120)])
    generate_trade_chart("AAPL", df, entry=102.5, stop_loss=98.0, take_profit=103.5,
                         direction="bullish", strategy="Fibonacci",
                         horizon_label="4-Week Swing", out_dir=str(tmp_path),
                         market_price=float(df["Close"].iloc[-1]))
    styles = dict(zip(seen["colors"], seen["linestyle"]))
    assert styles[ENTRY_COLOR] == level_linestyle("entry")
    assert styles[STOP_COLOR] == level_linestyle("stop")
    assert styles[CURRENT_PRICE_COLOR] == level_linestyle("price")


@pytest.mark.parametrize("target2, at_market, roles", [
    (None, True, ["entry", "stop", "target"]),
    (104.0, False, ["entry", "stop", "target", "target", "price"]),
])
def test_level_hlines_lists_each_level_once_with_its_dash(target2, at_market, roles):
    from swingbot.core.charts.chart_style import level_linestyle
    from swingbot.core.charts.trade_chart import _level_hlines
    prices, cfg = _level_hlines(100.0, 95.0, 103.0, target2, 101.0, at_market)
    assert prices == cfg["hlines"] and len(prices) == len(roles)
    assert cfg["linestyle"] == [level_linestyle(role) for role in roles]
    assert (cfg["linewidths"], cfg["alpha"]) == (1.4, 0.9)


def test_v2_target_lines_and_last_price_pill_carry_their_role_dash(tmp_path, monkeypatch):
    """TP2 sits over the dashed target line, so it takes the target dash; the
    last-price ray takes the price dash."""
    import matplotlib.axes
    from swingbot.core.charts.chart_style import (
        CURRENT_PRICE_COLOR, TARGET_COLOR, level_linestyle)
    seen = []
    real = matplotlib.axes.Axes.axhline

    def spy(self, y=0, *args, **kwargs):
        seen.append((float(y), kwargs.get("color"), kwargs.get("linestyle")))
        return real(self, y, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "axhline", spy)
    df = make_ohlcv([100 + i * 0.2 for i in range(120)])
    plan = _plan(entry_type="stop_entry", trigger_price=102.5, stop_loss=98.0, tp1=103.5, tp2=106.0)
    generate_trade_chart("AAPL", df, entry=102.5, stop_loss=98.0, take_profit=103.5,
                         direction="bullish", strategy="Fibonacci",
                         horizon_label="4-Week Swing", out_dir=str(tmp_path), plan_v2=plan)
    assert [dash for y, color, dash in seen if (y, color) == (106.0, TARGET_COLOR)] == [level_linestyle("target")]
    last = float(df["Close"].iloc[-1])
    pill = [dash for y, color, dash in seen if (y, color) == (last, CURRENT_PRICE_COLOR)]
    assert level_linestyle("price") in pill
