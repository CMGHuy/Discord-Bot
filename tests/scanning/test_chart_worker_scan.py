"""V273-9b: the chart worker's set-up and scan lifecycle -- initializer, warm-up, cut-over, shutdown."""
import matplotlib

import swingbot.config as config
from swingbot.core.scanning import chart_worker
from tests.scanning.test_chart_worker import FakePool, _count, _job, pools  # noqa: F401 - autouse fixture


def test_an_unpicklable_job_renders_in_thread_without_a_pool(pools):
    before = _count("scan.chart_worker.pickle")
    handle = chart_worker.submit(_job(lambda path: path))
    assert isinstance(handle, chart_worker.InlineHandle) and pools == []
    assert handle.result().chart_path == "/c/AAPL.png"
    assert _count("scan.chart_worker.pickle") == before + 1 and chart_worker._failures == 1


def test_a_refused_submit_renders_in_thread(pools):
    chart_worker.submit(_job()).result()
    pools[0].dead = True
    before = _count("scan.chart_worker.submit")
    handle = chart_worker.submit(_job(ticker="MSFT"))
    assert isinstance(handle, chart_worker.InlineHandle)
    assert handle.result().chart_path == "/c/MSFT.png"
    assert _count("scan.chart_worker.submit") == before + 1 and chart_worker._failures == 1


def test_three_failures_cut_the_scan_over_and_begin_scan_resets(pools):
    for _ in range(chart_worker.MAX_FAILURES_PER_SCAN):
        chart_worker.submit(_job(lambda path: path))
    assert not chart_worker.enabled()
    assert isinstance(chart_worker.submit(_job()), chart_worker.InlineHandle)
    chart_worker.begin_scan()
    assert chart_worker.enabled()
    assert isinstance(chart_worker.submit(_job()), chart_worker.RenderHandle)


def test_warm_up_submits_a_no_op_only_when_on(pools, monkeypatch):
    chart_worker.begin_scan(warm=True)
    assert len(pools) == 1 and len(pools[0].futures) == 1
    assert pools[0].futures[0].result(timeout=2)[0] is None
    monkeypatch.setattr(chart_worker, "_pool", None)
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    chart_worker.begin_scan(warm=True)
    assert len(pools) == 1


def test_a_job_after_warm_up_counts_its_queue_from_the_no_op(pools):
    chart_worker.warm_up()
    out = chart_worker.submit(_job()).result()
    assert out.chart_path == "/c/AAPL.png" and out.stages["render_queue_s"] >= 0.0


def test_shutdown_lets_the_job_finish_and_kill_kills(pools):
    chart_worker.submit(_job()).result()
    chart_worker.shutdown()
    assert pools[0].shutdowns == [(True, False)] and not pools[0]._processes[4242].killed
    assert chart_worker._pool is None
    chart_worker.submit(_job()).result()
    chart_worker.shutdown(kill=True)
    assert pools[1].shutdowns == [(True, True)] and pools[1]._processes[4242].killed
    chart_worker.shutdown()   # nothing left: a no-op


def test_the_first_pool_registers_one_atexit_kill(pools, monkeypatch):
    registered = []
    monkeypatch.setattr(chart_worker, "_atexit_registered", False)
    monkeypatch.setattr(chart_worker.atexit, "register",
                        lambda fn, **kw: registered.append((fn, kw)))
    chart_worker.submit(_job()).result()
    chart_worker.shutdown()
    chart_worker.submit(_job()).result()
    assert registered == [(chart_worker.shutdown, {"kill": True})]


def test_the_pool_is_spawned_with_the_initializer(monkeypatch):
    seen = {}
    monkeypatch.setattr(chart_worker, "ProcessPoolExecutor", lambda **kw: seen.update(kw) or "pool")
    monkeypatch.setattr(chart_worker, "_font_state", lambda: (None, ["DejaVu Sans"]))
    assert chart_worker._spawn_pool() == "pool"   # _new_pool() delegates here; the fixture fakes _new_pool
    assert seen["max_workers"] == 1 and seen["mp_context"].get_start_method() == "spawn"
    assert seen["initializer"] is chart_worker._init_worker
    assert seen["initargs"] == (None, ["DejaVu Sans"])


def test_the_initializer_replays_the_bots_font_setup(monkeypatch):
    monkeypatch.setitem(matplotlib.rcParams, "font.family", ["sans-serif"])
    chart_worker._init_worker(None, ["DejaVu Serif"])
    assert matplotlib.rcParams["font.family"] == ["DejaVu Serif"]
    ttf, family = chart_worker._font_state()
    assert family == ["DejaVu Serif"]
    assert ttf is None or ttf.endswith("Inter-Medium.ttf")
