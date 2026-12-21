"""V273-12: the alert-finisher thread and its halt hand-off to the early-post
consumer. No DB, no chart: handles and the sink are fakes; only threads are real."""
import contextvars
import threading
import time
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker, early_post
from swingbot.core.scanning.chart_worker import RenderOutcome
from swingbot.core.scanning.early_post import AlertFinisher, FullJob

PLAN = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL")
STAGES = {"render_queue_s": 0.0, "render_s": 1.5, "render_pickle_s": 0.01}
SCAN_ID = contextvars.ContextVar("finisher_scan_id", default="-")


def _db_error():
    return sa_exc.OperationalError("UPDATE", {}, Exception("db down"))


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


def _until(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


def _within(seconds, fn):
    """Run fn on a helper thread; fail instead of hanging the suite."""
    box = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as exc:                           # noqa: BLE001 -- surfaced below
            box["exc"] = exc
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    assert not t.is_alive(), f"did not return within {seconds}s"
    if "exc" in box:
        raise box["exc"]
    return box.get("value")


class Sink:
    def __init__(self, exc=None):
        self.exc, self.tried, self.full = exc, [], []

    def fill_full(self, event_id, alert, stages=None):
        self.tried.append(event_id)
        if self.exc is not None:
            raise self.exc
        self.full.append((event_id, alert, stages, threading.current_thread().name))


class Done:
    def __init__(self, ticker="AAPL"):
        self.outcome = RenderOutcome(f"/c/{ticker}.png", f"{ticker}_t1.png", dict(STAGES))

    def result(self):
        return self.outcome


class Gate(Done):
    """A render that finishes only once `open` is set."""
    def __init__(self, ticker="AAPL"):
        super().__init__(ticker)
        self.open = threading.Event()

    def result(self):
        assert self.open.wait(10)
        return self.outcome


class Boom:
    def result(self):
        raise RuntimeError("worker and in-thread render both failed")


def _build(path, name):
    return (f"embed:{name}", path, PLAN, "simple")


def _job(event_id="ev-1", render=None, build=_build, ticker="AAPL"):
    return FullJob(event_id, ticker, render or Done(ticker), build)


# --- AlertFinisher ----------------------------------------------------------------

def test_the_finisher_fills_the_full_part_on_its_own_named_thread():
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job())
    assert finisher.stop(5) is True
    ((event_id, alert, stages, thread),) = sink.full
    assert (event_id, alert, thread) == ("ev-1", ("embed:AAPL_t1.png", "/c/AAPL.png", PLAN, "simple"),
                                         "alert-finisher")
    assert {k: stages[k] for k in STAGES} == STAGES and stages["embed_s"] >= 0.0
    assert finisher.filled == 1 and finisher.halted is None


def test_jobs_fill_in_submit_order():
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    for n, ticker in enumerate(["AAPL", "MSFT", "NVDA"]):
        finisher.submit(_job(f"ev-{n}", ticker=ticker))
    assert finisher.stop(5)
    assert [row[0] for row in sink.full] == ["ev-0", "ev-1", "ev-2"] and finisher.filled == 3


def test_the_default_queue_holds_64_jobs():
    assert AlertFinisher(Sink())._queue.maxsize == 64


def test_a_failed_render_fills_the_alert_without_a_chart():
    before = _count("scan.early_post.finisher_render")
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job(render=Boom()))
    assert finisher.stop(5)
    ((_, alert, stages, _),) = sink.full
    assert alert == ("embed:None", None, PLAN, "simple")
    assert all(stages[k] is None for k in chart_worker.STAGE_KEYS)
    assert _count("scan.early_post.finisher_render") == before + 1


def test_the_failed_render_stage_keys_are_the_chart_workers():
    assert early_post._NO_RENDER_STAGES == chart_worker.STAGE_KEYS


def test_a_failing_build_leaves_its_row_pending_and_the_next_job_fills():
    def build(path, name):
        if name == "AAPL_t1.png":
            raise ValueError("embed field too long")
        return _build(path, name)
    before = _count("scan.early_post.finisher")
    sink = Sink()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job("ev-1", build=build))
    finisher.submit(_job("ev-2", build=build, ticker="MSFT"))
    assert finisher.stop(5)
    assert [row[0] for row in sink.full] == ["ev-2"] and finisher.halted is None
    assert finisher.filled == 1 and _count("scan.early_post.finisher") == before + 1


@pytest.mark.parametrize("make_exc", [_db_error, lambda: StoreWriteHalt("outbox down")])
def test_a_storage_error_halts_the_finisher_and_skips_later_jobs(make_exc):
    exc = make_exc()
    sink = Sink(exc=exc)
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job("ev-1"))
    finisher.submit(_job("ev-2", ticker="MSFT"))
    assert finisher.stop(5)
    assert isinstance(finisher.halted, StoreWriteHalt) and sink.tried == ["ev-1"]
    assert finisher.halted is exc or finisher.halted.__cause__ is exc
    assert finisher.filled == 0


def test_submit_after_a_halt_drops_without_blocking():
    finisher = AlertFinisher(Sink(), maxsize=1)
    finisher.halted = StoreWriteHalt("outbox down")
    _within(2, lambda: [finisher.submit(_job(f"ev-{n}")) for n in range(3)])
    assert finisher._queue.qsize() == 0


def test_stop_without_start_is_true():
    assert AlertFinisher(Sink()).stop(0.1) is True


def test_a_stop_past_its_timeout_returns_false_and_counts_once():
    before = _count("scan.early_post.finisher_join")
    sink, gate = Sink(), Gate()
    finisher = AlertFinisher(sink)
    finisher.start()
    finisher.submit(_job(render=gate))
    assert _within(3, lambda: finisher.stop(0.2)) is False
    assert _count("scan.early_post.finisher_join") == before + 1 and sink.full == []
    gate.open.set()
    _until(lambda: not finisher._thread.is_alive())
    assert [row[0] for row in sink.full] == ["ev-1"]          # it still fills, late


def test_the_finisher_carries_the_scan_context():
    token = SCAN_ID.set("scan-42")
    try:
        got = []
        finisher = AlertFinisher(Sink())
        finisher.start()
    finally:
        SCAN_ID.reset(token)
    finisher.submit(_job(build=lambda path, name: got.append(SCAN_ID.get()) or _build(path, name)))
    assert finisher.stop(5) and got == ["scan-42"]

