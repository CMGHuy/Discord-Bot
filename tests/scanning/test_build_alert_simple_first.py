"""V273-13: the simple-first order (ALERT_SIMPLE_FIRST=on) in `_build_alert`
and the finisher wiring in `_analyse`. The off orders (V263-6 TODAY, V263-7
EARLY) must not move."""
import logging
import threading
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import alert_timing, chart_worker, early_post, scan_run
from swingbot.core.scanning.chart_worker import RenderOutcome
from tests.scanning.test_build_alert import TODAY, alert_env, make_item, make_pass  # noqa: F401
from tests.scanning.test_build_alert_checks import EARLY, SinkFake, _open, seen  # noqa: F401

SIMPLE_FIRST = ["heat", "cluster", "kill", "persist", "stub", "log_trade", "fill_simple",
                "submit", "finisher", "secondary"]


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


class SimpleSink(SinkFake):
    def __init__(self, trace, simple_exc=None):
        super().__init__(trace)
        self.simple_exc, self.simples, self.full = simple_exc, [], []

    def fill_simple(self, event_id, simple_embed, plan):
        self.trace.append("fill_simple")
        if self.simple_exc is not None:
            raise self.simple_exc
        self.simples.append((event_id, simple_embed, plan))

    def fill_full(self, event_id, alert, stages=None):     # the finisher's thread: no trace
        self.full.append((event_id, alert))


class FinisherFake:
    def __init__(self, trace):
        self.trace, self.jobs = trace, []

    def submit(self, job):
        self.trace.append("finisher")
        self.jobs.append(job)


@pytest.fixture
def submits(alert_env, monkeypatch):
    """The real chart_worker.submit with the worker off, recorded in the trace."""
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    real, jobs = chart_worker.submit, []

    def submit(job):
        alert_env.trace.append("submit")
        jobs.append(job)
        return real(job)
    monkeypatch.setattr(chart_worker, "submit", submit)
    return jobs


def _simple_pass(alert_env, **over):
    sink = over.pop("sink", None) or SimpleSink(alert_env.trace)
    finisher = over.pop("finisher", None) or FinisherFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=over.pop("open_trades", _open(3))), sink=sink,
                   finisher=finisher, **over)
    return ap, sink, finisher


# --- _build_alert -----------------------------------------------------------------

def test_the_simple_alert_is_stored_after_the_trade_and_before_the_render(alert_env, seen, submits):
    item = make_item(analysed_at=1000.0)
    ap, sink, finisher = _simple_pass(alert_env)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert alert_env.trace == SIMPLE_FIRST                     # no chart, no embed on the consumer
    assert sink.simples == [("ev-p-AAPL", "simple", item.plan_v2)] and sink.filled == []
    assert ap.posted == {"AAPL": 72} and ap.alerts == []
    (job,) = finisher.jobs
    assert (job.event_id, job.ticker) == ("ev-p-AAPL", "AAPL")
    assert submits[0].ticker == "AAPL" and submits[0].chart_filename == "AAPL_t1.png"
    assert ("send", None) in ap.funnel.records


def test_the_full_part_renders_and_builds_only_when_the_finisher_runs_it(alert_env, seen, submits):
    item = make_item()
    ap, _sink, finisher = _simple_pass(alert_env)
    scan_run._build_alert(item, ap, None)
    (job,) = finisher.jobs
    outcome = job.render.result()                              # the in-thread render runs now
    assert alert_env.trace[-1] == "chart" and outcome.chart_path == "chart.png"
    assert job.build(outcome.chart_path, outcome.chart_filename) == (
        "embed", "chart.png", item.plan_v2, "simple")
    assert alert_env.trace[-1] == "embed"


def test_the_consumer_returns_before_a_blocking_render_completes(alert_env, seen, monkeypatch):
    gate = threading.Event()

    class Blocking:
        def result(self):
            assert gate.wait(10)
            return RenderOutcome("chart.png", "AAPL_t1.png", chart_worker.stages(render_s=1.0))
    monkeypatch.setattr(chart_worker, "submit", lambda job: Blocking())
    sink = SimpleSink(alert_env.trace)
    finisher = early_post.AlertFinisher(sink)
    finisher.start()
    item = make_item()
    ap, _, _ = _simple_pass(alert_env, sink=sink, finisher=finisher)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert sink.full == [] and "embed" not in alert_env.trace
    gate.set()
    assert finisher.stop(5) is True
    assert sink.full == [("ev-p-AAPL", ("embed", "chart.png", item.plan_v2, "simple"))]


def test_the_switch_off_keeps_the_v263_early_order(alert_env, seen):
    sink = SimpleSink(alert_env.trace)
    ap = make_pass(alert_env.tlog(open_trades=_open(5)), sink=sink)   # finisher None
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert alert_env.trace == EARLY and sink.simples == [] and len(sink.filled) == 1


def test_a_pass_without_an_outbox_row_never_takes_the_simple_path(alert_env):
    finisher = FinisherFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), finisher=finisher)                 # sink None: end pass, !check
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert alert_env.trace == TODAY and finisher.jobs == [] and len(ap.alerts) == 1


def test_a_held_plan_never_reaches_the_simple_fill(alert_env, seen, submits):
    ap, sink, finisher = _simple_pass(alert_env, open_trades=_open(4), reserve_cap_pct=4.5)
    assert scan_run._build_alert(make_item(), ap, None) == "held"
    assert alert_env.trace == ["heat"] and sink.simples == [] and finisher.jobs == []


def test_a_simple_fill_storage_halt_submits_no_render(alert_env, seen, submits):
    sink = SimpleSink(alert_env.trace, simple_exc=StoreWriteHalt("outbox down"))
    ap, _, finisher = _simple_pass(alert_env, sink=sink)
    with pytest.raises(StoreWriteHalt):
        scan_run._build_alert(make_item(), ap, None)
    assert alert_env.trace[-2:] == ["log_trade", "fill_simple"]
    assert submits == [] and finisher.jobs == [] and ap.posted == {}


def test_an_alert_without_a_frame_queues_a_chartless_full_part(alert_env, seen, submits, monkeypatch):
    monkeypatch.setattr(scan_run, "_chart_job", lambda *a: None)
    item = make_item()
    ap, _sink, finisher = _simple_pass(alert_env)
    scan_run._build_alert(item, ap, None)
    (job,) = finisher.jobs
    outcome = job.render.result()
    assert submits == [] and (outcome.chart_path, outcome.chart_filename) == (None, None)
    assert outcome.stages == chart_worker.stages()
    assert job.build(None, None) == ("embed", None, item.plan_v2, "simple")


def test_a_failing_chart_job_is_swallowed_and_the_full_part_still_queues(alert_env, seen, submits,
                                                                        monkeypatch):
    def boom(*a):
        raise ValueError("decision context failed")
    monkeypatch.setattr(scan_run, "_chart_job", boom)
    before = _count("scan.run_scan.chart_job")
    ap, sink, finisher = _simple_pass(alert_env)
    assert scan_run._build_alert(make_item(), ap, None) == "alerted"
    assert _count("scan.run_scan.chart_job") == before + 1
    assert len(sink.simples) == 1 and len(finisher.jobs) == 1
    assert finisher.jobs[0].render.result().chart_path is None


def test_the_builder_passes_todays_embed_arguments(alert_env, monkeypatch):
    got = []
    monkeypatch.setattr(scan_run, "build_embed", lambda item, *a, **k: got.append((a, k)) or "embed")
    item = make_item()
    build = scan_run._full_alert_builder(item, "why", {"open": 0}, None)
    assert build("/c/a.png", "AAPL_t1.png") == ("embed", "/c/a.png", item.plan_v2, "simple")
    assert got == [(("why", {"open": 0}, None, "AAPL_t1.png"),
                    {"htf_info": None, "layout": config.ALERT_EMBED_LAYOUT})]


def test_the_sink_counts_the_alert_from_the_simple_fill_and_keeps_the_full_one(alert_env, seen,
                                                                               monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    calls = []
    outbox = early_post.alert_outbox
    monkeypatch.setattr(outbox, "stub_alert",
                        lambda plan, analysed_at, channel_id: calls.append("stub") or f"ev-{plan.plan_id}")
    monkeypatch.setattr(outbox, "fill_simple", lambda event_id, simple: calls.append("simple") or True)
    monkeypatch.setattr(outbox, "fill_full",
                        lambda event_id, alert, stages=None: calls.append("full") or True)
    sink = early_post.EarlySink("42", wake=None)
    finisher = early_post.AlertFinisher(sink)
    finisher.start()
    item = make_item()
    ap = make_pass(alert_env.tlog(open_trades=_open(3)), sink=sink, finisher=finisher)
    assert scan_run._build_alert(item, ap, None) == "alerted"
    assert finisher.stop(5) is True and finisher.filled == 1
    assert calls == ["stub", "simple", "full"]
    assert sink.posted == [("embed", "chart.png", item.plan_v2, "simple")]


def test_nothing_only_the_full_alert_needs_runs_before_the_simple_fill(alert_env, seen, submits,
                                                                     monkeypatch):
    # 2026-12-22: two trade-table reads and the intraday fetch sat in
    # front of the simple alert, and only the full embed reads their results.
    ap, _sink, _finisher = _simple_pass(alert_env)
    real = ap.trade_log.get_stats
    monkeypatch.setattr(ap.trade_log, "get_stats",
                        lambda *a, **k: alert_env.trace.append("stats") or real(*a, **k))
    count = ap.trade_log.open_count
    monkeypatch.setattr(ap.trade_log, "open_count",
                        lambda: alert_env.trace.append("open_count") or count())
    monkeypatch.setattr(scan_run, "_intraday_annotation",
                        lambda item: alert_env.trace.append("intraday"))
    scan_run._build_alert(make_item(), ap, None)
    trace = alert_env.trace
    after = trace[trace.index("fill_simple") + 1:]
    assert not {"stats", "open_count"} & set(trace[:trace.index("fill_simple")])
    assert "intraday" not in trace[:trace.index("fill_simple")]
    assert after.count("stats") == 1 and after.count("open_count") == 1
    assert after.index("intraday") < after.index("finisher")


@pytest.mark.parametrize("finisher", ["simple-first", "switch-off"])
def test_an_early_alert_logs_its_stage_timing(alert_env, seen, submits, caplog, finisher):
    sink = SimpleSink(alert_env.trace)
    if finisher == "simple-first":
        ap, _, _ = _simple_pass(alert_env, sink=sink)
    else:
        ap = make_pass(alert_env.tlog(open_trades=_open(3)), sink=sink)
    with caplog.at_level(logging.INFO, logger=alert_timing.log.name):
        scan_run._build_alert(make_item(analysed_at=1000.0), ap, None)
    (line,) = [r.getMessage() for r in caplog.records if r.name == alert_timing.log.name]
    stages = [part.split("=")[0] for part in line.split(": ", 1)[1].split()]
    assert line.startswith("early timing AAPL: ")
    assert stages == ["requoted", "gated", "fitted", "planned", "logged", "queued", "total"]


# --- _analyse ---------------------------------------------------------------------

class PosterFake:
    def __init__(self):
        self.fallback = []

    def start(self):
        pass

    def submit(self, per_ticker, analysed_at):
        pass

    def finish(self):
        pass


@pytest.fixture
def analyse_env(monkeypatch):
    made = []
    monkeypatch.setattr(early_post, "EarlyPoster", lambda process, **kw: made.append(kw) or PosterFake())
    monkeypatch.setattr(scan_run.fetch, "map_tickers", lambda fn, tickers: [fn(t) for t in tickers])
    monkeypatch.setattr(scan_run, "_scan_ticker", lambda *a: None)
    return made


@pytest.mark.parametrize("switch", ["on", "off"])
def test_analyse_builds_a_finisher_only_with_the_switch_on(analyse_env, monkeypatch, switch):
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", switch)
    sink = early_post.EarlySink("42", wake=None)
    ap = make_pass(None, sink=sink)
    ectx = SimpleNamespace(ap=ap, sink=sink, stale=[], merged=[], held=[], end_items=[])
    assert scan_run._analyse(["AAPL"], {}, {}, None, ectx) == []
    (kw,) = analyse_env
    if switch == "on":
        assert isinstance(kw["finisher"], early_post.AlertFinisher) and ap.finisher is kw["finisher"]
        assert kw["finisher"]._sink is sink
    else:
        assert kw["finisher"] is None and ap.finisher is None


def test_the_end_of_scan_path_never_builds_a_finisher(analyse_env, monkeypatch):
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", "on")
    assert scan_run._analyse(["AAPL"], {}, {}, None, None) == [None]
    assert analyse_env == []


# --- _end_pass: a finisher halt that lands after EarlyPoster.finish --------------

@pytest.fixture
def end_pass_env(monkeypatch):
    built = []
    monkeypatch.setattr(scan_run, "_rebuild_fn", lambda ap, fresh_data: None)
    monkeypatch.setattr(scan_run, "Requote", lambda items: SimpleNamespace(items=items))
    monkeypatch.setattr(scan_run, "_fresh_in_order",
                        lambda items, batch, held, rebuild: ((item, None) for item in items))
    monkeypatch.setattr(scan_run, "_build_alert",
                        lambda item, ap, requote: built.append(item) or ap.alerts.append(f"alert:{item}"))
    return built


def _end_ap(finisher):
    return SimpleNamespace(alerts=["early-alert"], progress=None, finisher=finisher)


def test_a_late_finisher_halt_stops_the_end_pass_before_its_next_build(end_pass_env, monkeypatch):
    finisher = SimpleNamespace(halted=None)
    ap = _end_ap(finisher)
    items = ["AAPL", "MSFT"]

    def build_then_halt(item, ap_, requote):
        end_pass_env.append(item)
        ap_.alerts.append(f"alert:{item}")
        finisher.halted = StoreWriteHalt("outbox down", alerts=[])   # the finisher, late
    monkeypatch.setattr(scan_run, "_build_alert", build_then_halt)
    with pytest.raises(StoreWriteHalt) as info:
        scan_run._end_pass(items, ap, {}, ectx=None, requotes=[])
    assert end_pass_env == ["AAPL"]
    assert info.value.alerts == ["early-alert", "alert:AAPL"]
    assert info.value.__cause__ is finisher.halted


def test_a_halt_already_on_the_finisher_builds_nothing(end_pass_env):
    finisher = SimpleNamespace(halted=StoreWriteHalt("outbox down", alerts=[]))
    with pytest.raises(StoreWriteHalt) as info:
        scan_run._end_pass(["AAPL"], _end_ap(finisher), {}, ectx=None, requotes=[])
    assert end_pass_env == [] and info.value.alerts == ["early-alert"]


@pytest.mark.parametrize("finisher", [None, SimpleNamespace(halted=None)])
def test_without_a_finisher_halt_the_end_pass_builds_every_item(end_pass_env, finisher):
    scan_run._end_pass(["AAPL", "MSFT"], _end_ap(finisher), {}, ectx=None, requotes=[])
    assert end_pass_env == ["AAPL", "MSFT"]
