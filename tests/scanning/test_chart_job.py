"""V273-8: the alert chart render as data (`ChartJob`), run in-thread exactly as before."""
import dataclasses

import pytest

import swingbot.config as config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker, scan_run
from tests.scanning.test_build_alert import TradeLogFake, make_item, make_pass

NUMS = {"entry": 100.0, "stop_loss": 95.0, "take_profit": 110.0, "target2": 115.0}
H = {"fib_lookback": 60}


def _ap():
    return make_pass(TradeLogFake([]))


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


def _draw(path, *, suffix=""):
    return path + suffix


def _boom(*args, **kwargs):
    raise ValueError("render failed")


@pytest.fixture
def legacy(monkeypatch):
    calls = []

    def fake_chart(*args, **kwargs):
        calls.append((args, kwargs))
        return "/charts/AAPL_t1.png"

    monkeypatch.setattr(config, "DECISION_CHART_ENABLED", False)
    monkeypatch.setattr(config, "TRADE_CHART_DIR", "/charts")
    monkeypatch.setattr(scan_run, "generate_trade_chart", fake_chart)
    monkeypatch.setattr(scan_run, "get_currency_symbol", lambda ticker, default=None: "$")
    return calls


@pytest.fixture
def decision(monkeypatch, legacy):
    def fake_decision(*args):
        return "/charts/AAPL_decision.png"

    monkeypatch.setattr(config, "DECISION_CHART_ENABLED", True)
    monkeypatch.setattr(scan_run, "render_decision_chart", fake_decision)
    monkeypatch.setattr(scan_run.analyze, "build_decision_context",
                        lambda item, dfs, spy_df: {"built": True})
    return fake_decision


# --- _chart_job ----------------------------------------------------------------

def test_no_frame_gives_no_job(legacy):
    assert scan_run._chart_job(make_item(), _ap(), None, H, NUMS, "t1", None) is None


def test_the_legacy_job_carries_todays_call(legacy):
    fit = {"slope": 0.1}
    job = scan_run._chart_job(make_item(), _ap(), "DF", H, NUMS, "t1", fit)
    assert job.fn is scan_run.generate_trade_chart
    assert job.args == ("AAPL", "DF", 100.0, 95.0, 110.0, "bullish", "RSI", "4 weeks", "/charts")
    assert job.kwargs == {
        "filename": "AAPL_t1.png", "currency_symbol": "$", "target2": 115.0,
        "trendline_lookback": 60, "target_sources": ["r1"], "stop_sources": ["swing"],
        "horizon": H, "market_price": 100.0, "trendline_fit": fit,
    }
    assert (job.ticker, job.chart_filename) == ("AAPL", "AAPL_t1.png")


def test_a_snapshot_without_a_trade_id_keeps_its_name(legacy):
    job = scan_run._chart_job(make_item(), _ap(), "DF", {}, NUMS, None, None)
    assert job.chart_filename == "AAPL_snapshot.png"
    assert job.kwargs["filename"] == "AAPL_snapshot.png"
    assert job.kwargs["trendline_lookback"] == scan_run.DEFAULT_TRENDLINE_LOOKBACK_DAYS


def test_the_decision_job_carries_the_built_context_not_the_scan_state(decision):
    item, ap = make_item(), _ap()
    job = scan_run._chart_job(item, ap, "DF", H, NUMS, "t1", None)
    assert job.fn is decision
    assert job.args == ("AAPL", "DF", item.plan_v2, {"built": True}, "/charts")
    assert job.kwargs == {} and job.chart_filename == "AAPL_t1.png"
    assert all(arg is not ap.fresh_data and arg is not ap.spy_df for arg in job.args)


# --- run_inline ----------------------------------------------------------------

def test_run_inline_calls_the_job_and_times_it():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {"suffix": ".png"}, "AAPL", "AAPL_t1.png")
    out = chart_worker.run_inline(job)
    assert (out.chart_path, out.chart_filename) == ("/c/a.png", "AAPL_t1.png")
    assert set(out.stages) == {"render_queue_s", "render_s", "render_pickle_s"}
    assert out.stages["render_queue_s"] is None and out.stages["render_pickle_s"] is None
    assert out.stages["render_s"] >= 0.0


def test_run_inline_carries_queue_and_pickle_times_when_given():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {}, "AAPL", "AAPL_t1.png")
    out = chart_worker.run_inline(job, queue_s=0.12345, pickle_s=0.0201)
    assert out.stages["render_queue_s"] == 0.123 and out.stages["render_pickle_s"] == 0.02


def test_run_inline_raises_what_the_render_raises():
    with pytest.raises(ValueError):
        chart_worker.run_inline(chart_worker.ChartJob(_boom, (), {}, "AAPL", None))


def test_the_job_is_frozen():
    job = chart_worker.ChartJob(_draw, ("/c/a",), {}, "AAPL", None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        job.ticker = "MSFT"


# --- _render_alert_chart keeps its contract -------------------------------------

def test_render_alert_chart_returns_the_path_and_the_name(legacy):
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/charts/AAPL_t1.png", "AAPL_t1.png") and len(legacy) == 1


def test_render_alert_chart_without_a_frame_is_two_nones(legacy):
    assert scan_run._render_alert_chart(make_item(), _ap(), None, H, NUMS, "t1", None) == (None, None)
    assert legacy == []


def test_the_decision_chart_keeps_its_own_path_and_the_alert_name(decision):
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/charts/AAPL_decision.png", "AAPL_t1.png")


def test_a_failing_render_is_swallowed_under_todays_tag(legacy, monkeypatch):
    monkeypatch.setattr(scan_run, "generate_trade_chart", _boom)
    before = _count("scan.run_scan.trade_chart")
    assert scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None) == (None, None)
    assert _count("scan.run_scan.trade_chart") == before + 1


def test_a_failing_decision_context_is_swallowed_too(decision, monkeypatch):
    monkeypatch.setattr(scan_run.analyze, "build_decision_context", _boom)
    before = _count("scan.run_scan.trade_chart")
    assert scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None) == (None, None)
    assert _count("scan.run_scan.trade_chart") == before + 1
