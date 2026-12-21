import inspect

from swingbot.core.charts import trade_chart
from swingbot.core.charts.trendline_fit import fit_trendline


def _render(frame, tmp_path, **kwargs):
    return trade_chart.generate_trade_chart(
        "AAPL", frame, entry=160.0, stop_loss=150.0, take_profit=180.0,
        direction="bullish", strategy="RSI", horizon_label="2w",
        out_dir=str(tmp_path), **kwargs,
    )


def test_a_stored_fit_is_not_refitted(tmp_path, monkeypatch, oscillating_frame):
    """The whole guarantee: given a fit, the PNG must not compute one."""
    stored = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    assert stored is not None, "fixture must produce a fit for this test to mean anything"

    calls = []
    monkeypatch.setattr(
        trade_chart, "strongest_trendline_pair",
        lambda *a, **k: calls.append(a) or None,
    )

    path = _render(oscillating_frame(), tmp_path, trendline_fit=stored)

    assert calls == []
    assert path


def test_without_a_stored_fit_it_still_fits_and_renders(tmp_path, monkeypatch, oscillating_frame):
    """Old trades and the diagnostic callers (!strategycharts) have no record
    to read from. The live fit stays reachable for them -- and this test fails
    loudly if the fallback is ever quietly removed, which would leave those
    callers with no trendline at all rather than a recomputed one.
    """
    calls = []
    real = trade_chart.strongest_trendline_pair
    monkeypatch.setattr(
        trade_chart, "strongest_trendline_pair",
        lambda *a, **k: calls.append(a) or real(*a, **k),
    )

    path = _render(oscillating_frame(), tmp_path, trendline_fit=None)

    assert calls, "with no stored fit the PNG must still fit its own line"
    assert path


def test_the_stored_pair_is_what_gets_drawn(tmp_path, monkeypatch, oscillating_frame):
    """Not merely "no refit" -- the stored numbers are the ones that reach the
    drawing code. A refit that happened to be skipped while the drawer read
    some other pair would pass the test above and still draw the wrong line.
    """
    stored = fit_trendline(oscillating_frame(), lookback=120, current_price=160.0, is_bull=True)
    monkeypatch.setattr(
        trade_chart, "strongest_trendline_pair",
        lambda *a, **k: {"support": {"slope": 99.0, "intercept": 0.0, "touches": [],
                                     "strength": 1},
                         "resistance": None, "window_bars": 120},
    )

    slopes = []
    real_draw = trade_chart._draw_trendline
    # _draw_trendline(ax, recent_len, window_bars, slope, intercept, ...)
    monkeypatch.setattr(
        trade_chart, "_draw_trendline",
        lambda *a, **k: slopes.append(a[3]) or real_draw(*a, **k),
    )

    _render(oscillating_frame(), tmp_path, trendline_fit=stored)

    assert slopes, "the trendline drawer must run for a stored fit"
    assert 99.0 not in slopes, "the sentinel refit leaked into the drawing"
    assert stored["slope"] in slopes


def test_the_scan_hands_its_stored_fit_to_the_png():
    """The fit is written at plan creation and the PNG is rendered a few lines
    later, in the alert body. Wiring the two is what makes the stored fit
    reach the live alert path at all -- unwired, every guarantee above is
    inert in production while every test still passes.
    """
    from types import SimpleNamespace

    from swingbot.core.scanning import scan_run

    # v273: the render call is data (`_chart_job` -> chart_worker.ChartJob),
    # rendered in-thread or in the spawned worker. The stored fit must ride in
    # the job's kwargs to the PNG renderer.
    stored = {"slope": 0.25, "intercept": 100.0}
    item = SimpleNamespace(
        result=SimpleNamespace(ticker="AAPL", trend="bullish", strategy="RSI", horizon_label="2w"),
        plan=SimpleNamespace(target_sources=["fib"], stop_sources=["swing"], market_price=160.0),
        plan_v2=None,
    )
    nums = {"entry": 160.0, "stop_loss": 150.0, "take_profit": 180.0, "target2": 190.0}
    job = scan_run._chart_job(item, SimpleNamespace(), object(), {}, nums, "t1", stored)
    assert job.fn is trade_chart.generate_trade_chart
    assert job.kwargs["trendline_fit"] is stored

    # Both alert orders build their job through `_chart_job` with the stored fit.
    render = inspect.getsource(scan_run._render_alert_chart)
    assert "job = _chart_job(item, ap, df, h, nums, trade_id, trendline_fit)" in render
    assert "chart_worker.render(job)" in render
    assert "_chart_job(item, ap, df, h, nums, trade_id, trendline_fit)" in \
        inspect.getsource(scan_run._safe_chart_job)
    assert "(df, h, nums, trade_id, trendline_fit)" in inspect.getsource(scan_run._build_alert)
