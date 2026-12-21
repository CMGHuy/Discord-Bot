"""V273-9b: the chart worker's set-up and scan lifecycle -- initializer, warm-up, cut-over, shutdown."""
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import matplotlib
import pytest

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


def test_the_first_pool_registers_one_exit_kill_ahead_of_the_pool_join(pools, monkeypatch):
    registered = []
    monkeypatch.setattr(chart_worker, "_atexit_registered", False)
    # threading's exit hooks run newest first, so this one runs before
    # concurrent.futures' _python_exit joins the pool's manager thread
    monkeypatch.setattr(threading, "_register_atexit",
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



_HUNG_EXIT = textwrap.dedent("""
    import time
    from swingbot import config
    from swingbot.core.scanning import chart_worker
    config.CHART_RENDER_PROCESS = "on"
    handle = chart_worker.submit(chart_worker.ChartJob(time.sleep, (600,), {}, "HANG", None))
    deadline = time.monotonic() + 60
    while not handle.future.running() and time.monotonic() < deadline:
        time.sleep(0.05)
    pid, = chart_worker._pool._processes
    print(pid, "running" if handle.future.running() else "queued", flush=True)
""")


@pytest.mark.slow
def test_a_hung_render_does_not_block_interpreter_exit(tmp_path):
    # stdout to a file, not a pipe: a surviving worker would hold a pipe open
    out = tmp_path / "out.txt"
    with open(out, "w", encoding="ascii") as fh:
        child = subprocess.Popen([sys.executable, "-c", _HUNG_EXIT], stdout=fh,
                                 stderr=subprocess.STDOUT, cwd=Path(__file__).resolve().parents[2])
        try:
            code = child.wait(timeout=90)
        except subprocess.TimeoutExpired:
            code = None
            child.kill()
    words = out.read_text(encoding="ascii", errors="replace").split()
    if code is None:
        _kill_worker(words)
        pytest.fail("the interpreter waited on the hung render at exit")
    assert code == 0 and words[-1:] == ["running"], words[-40:]
    deadline = time.monotonic() + 10
    while _alive(int(words[-2])):
        assert time.monotonic() < deadline, "the worker outlived the interpreter"
        time.sleep(0.2)


def _kill_worker(words):
    if len(words) >= 2 and words[-2].isdigit():
        subprocess.run(["taskkill", "/PID", words[-2], "/F"] if sys.platform == "win32"
                       else ["kill", "-9", words[-2]], capture_output=True)


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                capture_output=True, text=True).stdout
        return str(pid) in listed
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True
