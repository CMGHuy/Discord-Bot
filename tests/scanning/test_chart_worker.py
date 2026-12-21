"""V273-9: the chart worker pool -- submit, timeout from start, kill, in-thread fallback."""
import queue
import threading
import time
from concurrent.futures import Future, InvalidStateError
from concurrent.futures.process import BrokenProcessPool

import pytest

import swingbot.config as config
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker
from swingbot.core.scanning.chart_worker import ChartJob

HANG = threading.Event()


def _draw(path):
    return path


def _sleep_draw(path, seconds):
    time.sleep(seconds)
    return path


def _in_worker():
    return threading.current_thread().name == "fake-worker"


def _hang_in_worker(path):
    if _in_worker():
        HANG.wait(5)
    return path


def _fail_in_worker(path):
    if _in_worker():
        raise ValueError("render failed in the worker")
    return path


def _job(fn=_draw, *args, ticker="AAPL"):
    return ChartJob(fn, args or (f"/c/{ticker}.png",), {}, ticker, f"{ticker}_t1.png")


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


class FakeProcess:
    def __init__(self, pool):
        self.pool, self.killed = pool, False

    def kill(self):
        self.killed = True
        self.pool.break_all()


class FakePool:
    """One-worker ProcessPoolExecutor stand-in: one thread, FIFO, futures a kill breaks."""
    instances: list = []
    mode = "run"

    def __init__(self):
        self.jobs, self.futures, self.shutdowns, self.dead = queue.Queue(), [], [], False
        self.gone = threading.Event()   # the worker exited or was killed
        self._processes = {4242: FakeProcess(self)}
        FakePool.instances.append(self)
        threading.Thread(target=self._run, name="fake-worker", daemon=True).start()

    def submit(self, fn, *args):
        if self.dead:
            raise BrokenProcessPool("pool is dead")
        fut = Future()
        self.futures.append(fut)
        self.jobs.put((fut, fn, args))
        return fut

    def _run(self):
        try:
            self._serve()
        finally:
            self.gone.set()

    def _serve(self):
        while True:
            fut, fn, args = self.jobs.get()
            if fut is None:
                return
            try:
                if not fut.set_running_or_notify_cancel():
                    continue
            except RuntimeError:
                continue   # broken by a kill while queued
            if FakePool.mode == "crash":
                self._settle(fut, exc=BrokenProcessPool("worker died"))
                continue
            try:
                self._settle(fut, value=fn(*args))
            except Exception as exc:  # noqa: BLE001 - reported like a pool does
                self._settle(fut, exc=exc)

    @staticmethod
    def _settle(fut, value=None, exc=None):
        try:
            fut.set_exception(exc) if exc else fut.set_result(value)
        except InvalidStateError:
            pass   # already broken by a kill

    def break_all(self):
        self.dead = True
        self.gone.set()
        for fut in self.futures:
            if not fut.done():
                self._settle(fut, exc=BrokenProcessPool("killed"))
        self.jobs.put((None, None, None))

    def shutdown(self, wait=True, cancel_futures=False):
        """Like the real pool, wait=True returns once the worker is gone: after
        its in-flight job, or at once when killed."""
        self.shutdowns.append((wait, cancel_futures))
        self.jobs.put((None, None, None))
        if wait:
            assert self.gone.wait(10), "fake pool shutdown hung"


@pytest.fixture(autouse=True)
def pools(monkeypatch):
    HANG.clear()
    FakePool.instances, FakePool.mode = [], "run"
    for name, value in {"_pool": None, "_generation": 0, "_tail": None, "_failures": 0,
                        "_retired": {}, "_atexit_registered": True, "_new_pool": FakePool}.items():
        monkeypatch.setattr(chart_worker, name, value)
    for name, value in {"CHART_RENDER_PROCESS": "on", "CHART_RENDER_TIMEOUT_S": 2,
                        "ALERT_FULL_HOLD_S": 10}.items():
        monkeypatch.setattr(config, name, value)
    yield FakePool.instances
    HANG.set()


def test_off_gives_an_inline_handle_and_no_pool(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    handle = chart_worker.submit(_job())
    assert isinstance(handle, chart_worker.InlineHandle) and pools == []
    out = handle.result()
    assert (out.chart_path, out.chart_filename) == ("/c/AAPL.png", "AAPL_t1.png")


def test_on_renders_in_the_worker_with_the_three_stages(pools):
    handle = chart_worker.submit(_job())
    assert isinstance(handle, chart_worker.RenderHandle)
    out = handle.result()
    assert (out.chart_path, out.chart_filename) == ("/c/AAPL.png", "AAPL_t1.png")
    assert min(out.stages.values()) >= 0.0
    assert len(pools) == 1 and len(pools[0].futures) == 1


def test_the_pool_is_created_once_and_reused(pools):
    first, second = chart_worker.submit(_job()), chart_worker.submit(_job(ticker="MSFT"))
    assert first.result().chart_path == "/c/AAPL.png"
    assert second.result().chart_path == "/c/MSFT.png"
    assert len(pools) == 1 and chart_worker.render(_job()).chart_path == "/c/AAPL.png"


def test_a_queued_job_does_not_time_out(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.6)
    before = _count("scan.chart_worker.timeout")
    first = chart_worker.submit(_job(_sleep_draw, "/c/A.png", 0.4))
    second = chart_worker.submit(_job(_sleep_draw, "/c/B.png", 0.4))
    assert first.result().chart_path == "/c/A.png"
    out = second.result()   # ~0.8 s after its submit, ~0.4 s after its start
    assert out.chart_path == "/c/B.png" and out.stages["render_queue_s"] >= 0.3
    assert _count("scan.chart_worker.timeout") == before and chart_worker._failures == 0


def test_a_hung_job_is_killed_the_pool_dropped_and_rendered_in_thread(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.3)
    before = _count("scan.chart_worker.timeout")
    assert chart_worker.submit(_job(_hang_in_worker)).result().chart_path == "/c/AAPL.png"
    assert pools[0]._processes[4242].killed and pools[0].shutdowns == [(True, True)]
    assert _count("scan.chart_worker.timeout") == before + 1 and chart_worker._failures == 1
    chart_worker.submit(_job()).result()
    assert len(pools) == 2   # recreated by the next submit


def test_a_job_broken_by_another_jobs_kill_is_not_counted(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.3)
    hung = chart_worker.submit(_job(_hang_in_worker))
    queued = chart_worker.submit(_job(ticker="MSFT"))
    hung.result()
    assert queued.result().chart_path == "/c/MSFT.png"
    assert chart_worker._failures == 1


def test_a_queue_wait_past_the_hold_is_a_timeout(pools, monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 0.3)
    chart_worker.submit(_job(_hang_in_worker))
    behind = chart_worker.submit(_job(ticker="MSFT"))
    before = _count("scan.chart_worker.timeout")
    assert behind.result().chart_path == "/c/MSFT.png"   # asked before the hung one
    assert _count("scan.chart_worker.timeout") == before + 1
    assert pools[0]._processes[4242].killed


def test_a_job_behind_a_hung_render_falls_back_while_the_hold_can_still_be_met(pools, monkeypatch):
    # cap = hold - 2 x timeout = 0.5 s: room for its own wait and one in-thread render
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 4.5)
    chart_worker.submit(_job(_hang_in_worker))
    behind = chart_worker.submit(_job(ticker="MSFT"))
    started = time.monotonic()
    assert behind.result().chart_path == "/c/MSFT.png"
    assert time.monotonic() - started < 1.5     # not the 4.5 s hold, not the 2 s timeout
    assert pools[0]._processes[4242].killed


def test_the_queue_cap_leaves_room_for_two_render_timeouts(monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 120)
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 20)
    assert chart_worker._queue_cap_s() == 80.0
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 30)
    assert chart_worker._queue_cap_s() == 0.0


def _until(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


def _stop_threads():
    return [t for t in threading.enumerate() if t.name == "chart-worker-stop"]


def test_a_reload_that_retires_a_hung_worker_kills_it(pools, monkeypatch):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 0.3)
    hung = chart_worker.submit(_job(_hang_in_worker))
    _until(hung.future.running)
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    chart_worker.on_reload({"CHART_RENDER_PROCESS": ("on", "off")})
    _until(lambda: chart_worker._generation == 1)       # retired; its shutdown waits
    assert hung.result().chart_path == "/c/AAPL.png"     # times out, renders in-thread
    assert pools[0]._processes[4242].killed
    _until(lambda: not _stop_threads(), timeout=2)       # the stop thread is released
    assert chart_worker._retired == {} and chart_worker._failures == 0


def test_a_stale_kill_after_the_retired_pool_stopped_is_a_no_op(pools):
    chart_worker.submit(_job()).result()
    chart_worker.shutdown()
    assert chart_worker._drop(0, kill=True) is False
    assert not pools[0]._processes[4242].killed and chart_worker._retired == {}


def test_a_crash_renders_in_thread_once_and_drops_the_pool(pools):
    FakePool.mode = "crash"
    before = _count("scan.chart_worker.result")
    assert chart_worker.submit(_job()).result().chart_path == "/c/AAPL.png"
    assert _count("scan.chart_worker.result") == before + 1 and chart_worker._failures == 1
    assert pools[0]._processes[4242].killed
    FakePool.mode = "run"
    chart_worker.submit(_job()).result()
    assert len(pools) == 2


def test_a_render_error_in_the_worker_keeps_the_pool_and_is_not_counted(pools):
    before = _count("scan.chart_worker.result")
    assert chart_worker.submit(_job(_fail_in_worker)).result().chart_path == "/c/AAPL.png"
    assert chart_worker._failures == 0 and not pools[0]._processes[4242].killed
    assert _count("scan.chart_worker.result") == before + 1
    chart_worker.submit(_job()).result()
    assert len(pools) == 1


def test_repeated_chart_errors_never_switch_the_scan_off_the_worker(pools):
    for _ in range(chart_worker.MAX_FAILURES_PER_SCAN + 1):
        assert chart_worker.submit(_job(_fail_in_worker)).result().chart_path == "/c/AAPL.png"
    assert chart_worker.enabled() and chart_worker._failures == 0
    assert isinstance(chart_worker.submit(_job()), chart_worker.RenderHandle)


def _always_fail(path):
    raise ValueError(f"chart bug for {path}")


def test_a_chart_error_that_raises_in_thread_too_reaches_the_caller_uncounted(pools):
    with pytest.raises(ValueError, match="chart bug"):
        chart_worker.submit(_job(_always_fail)).result()
    assert chart_worker._failures == 0 and not pools[0]._processes[4242].killed



def test_in_thread_renders_never_overlap(pools):
    """pyplot is not thread-safe: the finisher's fallback and the end pass's
    render, on two threads, take turns."""
    inside, overlaps = [], []

    def draw(path):
        inside.append(path)
        overlaps.append(len(inside))
        time.sleep(0.2)
        inside.remove(path)
        return path
    threads = [threading.Thread(target=chart_worker.run_inline, args=(_job(draw, f"/c/{n}.png"),))
               for n in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len(overlaps) == 3 and max(overlaps) == 1
