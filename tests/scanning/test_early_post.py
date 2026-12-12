"""v263 V263-10: the early-post consumer thread and its outbox sink. No DB:
the outbox calls are monkeypatched; only threads are real."""
import contextvars
import logging
import threading
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.scanning import alert_outbox, early_post
from swingbot.core.scanning.early_post import EarlyPoster, EarlySink

SCAN_ID = contextvars.ContextVar("test_scan_id", default="-")


def _db_error():
    return sa_exc.OperationalError("INSERT", {}, Exception("db down"))


def test_items_are_processed_in_order_on_one_named_thread():
    seen = []
    poster = EarlyPoster(lambda pt, at: seen.append((pt["ticker"], at, threading.current_thread().name)))
    poster.start()
    for i, t in enumerate(["AAPL", "MSFT", "NVDA"]):
        poster.submit({"ticker": t}, 1000.0 + i)
    poster.finish()
    assert seen == [("AAPL", 1000.0, "early-post"), ("MSFT", 1001.0, "early-post"),
                    ("NVDA", 1002.0, "early-post")]
    assert poster.processed == 3 and poster.fallback == [] and poster.halted is None


def test_the_consumer_carries_the_scan_context():
    token = SCAN_ID.set("scan-42")
    try:
        got = []
        poster = EarlyPoster(lambda pt, at: got.append(SCAN_ID.get()))
        poster.start()
        poster.submit({"ticker": "AAPL"}, 1.0)
        poster.finish()
    finally:
        SCAN_ID.reset(token)
    assert got == ["scan-42"]


def test_concurrent_producers_never_run_process_in_parallel():
    active, peak, lock = [0], [0], threading.Lock()

    def process(pt, at):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        threading.Event().wait(0.001)
        with lock:
            active[0] -= 1

    poster = EarlyPoster(process, maxsize=4)
    poster.start()
    producers = [threading.Thread(target=lambda n=n: [poster.submit({"ticker": f"T{n}{i}"}, 0.0)
                                                      for i in range(25)]) for n in range(4)]
    for p in producers:
        p.start()
    for p in producers:
        p.join()
    poster.finish()
    assert poster.processed == 100 and peak[0] == 1


def test_a_failing_ticker_falls_back_and_the_rest_continue(caplog):
    def process(pt, at):
        if pt["ticker"] == "BAD":
            raise KeyError("boom")

    poster = EarlyPoster(process)
    poster.start()
    for t in ["AAPL", "BAD", "MSFT"]:
        poster.submit({"ticker": t}, 0.0)
    with caplog.at_level(logging.ERROR, logger=early_post.log.name):
        poster.finish()
    assert poster.fallback == [{"ticker": "BAD"}] and poster.processed == 2
    assert "Early post failed for BAD" in caplog.text


@pytest.mark.parametrize("make", [lambda: StoreWriteHalt("plan p-1 could not be stored"), _db_error])
def test_a_halt_stops_processing_and_is_raised_by_finish(make):
    seen = []

    def process(pt, at):
        if pt["ticker"] == "HALT":
            raise make()
        seen.append(pt["ticker"])

    poster = EarlyPoster(process, maxsize=1)
    poster.start()
    for t in ["AAPL", "HALT", "MSFT", "NVDA", "AMD"]:          # maxsize 1: puts after the halt never block
        poster.submit({"ticker": t}, 0.0)
    with pytest.raises(StoreWriteHalt):
        poster.finish()
    assert seen == ["AAPL"] and poster.fallback == []
    assert isinstance(poster.halted, StoreWriteHalt)


def test_submit_after_a_halt_drops_without_blocking():
    poster = EarlyPoster(lambda pt, at: None, maxsize=1)
    poster.halted = StoreWriteHalt("x")
    for _ in range(5):                                         # never started: a put would block
        poster.submit({"ticker": "AAPL"}, 0.0)
    with pytest.raises(StoreWriteHalt):
        poster.finish()


def test_finish_is_idempotent():
    poster = EarlyPoster(lambda pt, at: None)
    poster.start()
    poster.finish()
    poster.finish()
    assert poster.processed == 0


PLAN = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL")
ALERT = ("embed", "chart.png", PLAN, "simple")


@pytest.fixture
def outbox(monkeypatch):
    calls = {"stub": [], "fill": [], "fill_result": True, "stub_exc": None, "fill_exc": None}

    def stub(plan, *, analysed_at, channel_id, repo=None, now=None):
        if calls["stub_exc"]:
            raise calls["stub_exc"]
        calls["stub"].append((plan.plan_id, analysed_at, channel_id))
        return "ev-" + plan.plan_id

    def fill(event_id, alert, *, repo=None, now=None):
        if calls["fill_exc"]:
            raise calls["fill_exc"]
        calls["fill"].append((event_id, alert))
        return calls["fill_result"]

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    monkeypatch.setattr(alert_outbox, "fill_alert", fill)
    return calls


def test_sink_stubs_fills_records_and_wakes(outbox):
    wakes = []
    sink = EarlySink("42", wake=lambda: wakes.append(1))
    event_id = sink.stub(PLAN, 1000.5)
    sink.fill(event_id, ALERT)
    assert outbox["stub"] == [("p-AAPL", 1000.5, "42")]
    assert outbox["fill"] == [("ev-p-AAPL", ALERT)]
    assert sink.posted == [ALERT] and wakes == [1]


def test_a_stub_storage_error_halts_before_the_trade(outbox):
    outbox["stub_exc"] = _db_error()
    with pytest.raises(StoreWriteHalt) as info:
        EarlySink("42", wake=None).stub(PLAN, None)
    assert info.value.alerts == [] and "p-AAPL" in str(info.value)


def test_a_conflicting_stub_is_a_bug_not_a_halt(outbox):
    outbox["stub_exc"] = ValueError("conflicting_event")
    with pytest.raises(ValueError, match="conflicting_event"):
        EarlySink("42", wake=None).stub(PLAN, None)


def test_a_fill_on_a_claimed_stub_warns_and_still_counts(outbox, caplog):
    outbox["fill_result"] = False
    sink = EarlySink("42", wake=None)
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill("ev-p-AAPL", ALERT)
    assert sink.posted == [ALERT] and "already claimed" in caplog.text


def test_a_fill_storage_error_halts_without_carrying_the_alert(outbox):
    outbox["fill_exc"] = _db_error()
    sink = EarlySink("42", wake=None)
    with pytest.raises(StoreWriteHalt) as info:
        sink.fill("ev-p-AAPL", ALERT)
    assert info.value.alerts == [] and sink.posted == [ALERT]


def test_a_failing_wake_is_swallowed(outbox):
    def wake():
        raise RuntimeError("loop closed")
    sink = EarlySink("42", wake=wake)
    sink.fill("ev-p-AAPL", ALERT)                              # no raise
    assert sink.posted == [ALERT]


@pytest.mark.parametrize("per_ticker,expected", [
    ({"ticker": "AAPL", "items": []}, "AAPL"),
    ({"items": [SimpleNamespace(result=SimpleNamespace(ticker="MSFT"))]}, "MSFT"),
    ({"items": []}, "?"),
    ({}, "?"),
    (None, "?"),
    ("not-a-dict", "?"),
])
def test_ticker_of_reads_the_items_when_the_dict_has_no_ticker(per_ticker, expected):
    assert early_post._ticker_of(per_ticker) == expected


def _within(seconds, fn):
    """Run fn on a helper thread; fail instead of hanging the suite."""
    box = {}

    def run():
        try:
            fn()
        except BaseException as exc:                           # noqa: BLE001 -- surfaced below
            box["exc"] = exc
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    assert not t.is_alive(), "blocked"
    return box.get("exc")


class _Fatal(BaseException):
    pass


def test_a_base_exception_halts_and_never_hangs_the_scan():
    def process(pt, at):
        raise _Fatal("consumer killed")

    poster = EarlyPoster(process, maxsize=1)
    poster.start()

    def scan():
        for i in range(10):                                    # far past maxsize 1
            poster.submit({"ticker": f"T{i}"}, 0.0)
        poster.finish()
    exc = _within(5, scan)
    assert isinstance(exc, StoreWriteHalt) and isinstance(exc.__cause__, _Fatal)
    assert poster.processed == 0 and poster.fallback == []


def test_a_raise_inside_the_error_handler_halts(monkeypatch):
    monkeypatch.setattr(early_post, "_ticker_of", lambda pt: 1 / 0)
    poster = EarlyPoster(lambda pt, at: (_ for _ in ()).throw(KeyError("x")), maxsize=1)
    poster.start()

    def scan():
        for i in range(5):
            poster.submit({"ticker": f"T{i}"}, 0.0)
        poster.finish()
    exc = _within(5, scan)
    assert isinstance(exc, StoreWriteHalt) and isinstance(exc.__cause__, ZeroDivisionError)


def test_submit_and_finish_do_not_block_on_a_dead_consumer(monkeypatch):
    poster = EarlyPoster(lambda pt, at: None, maxsize=1)
    monkeypatch.setattr(poster, "_drain", lambda: None)        # the thread exits at once
    poster.start()
    poster._thread.join()

    def scan():
        for i in range(5):
            poster.submit({"ticker": f"T{i}"}, 0.0)
        poster.finish()
    exc = _within(5, scan)
    assert isinstance(exc, StoreWriteHalt)


def test_a_second_start_is_a_no_op():
    poster = EarlyPoster(lambda pt, at: None)
    poster.start()
    first = poster._thread
    poster.start()
    assert poster._thread is first
    poster.submit({"ticker": "AAPL"}, 0.0)
    poster.finish()
    assert poster.processed == 1


def test_a_non_halting_fill_error_counts_and_propagates_unchanged(outbox):
    outbox["fill_exc"] = ValueError("bad embed")
    wakes = []
    sink = EarlySink("42", wake=lambda: wakes.append(1))
    with pytest.raises(ValueError, match="bad embed"):
        sink.fill("ev-p-AAPL", ALERT)
    assert sink.posted == [ALERT] and wakes == []
