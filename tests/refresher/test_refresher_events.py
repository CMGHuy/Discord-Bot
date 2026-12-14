"""v261: the refresher writes logs/refresher.log (plus the console docker logs reads),
installs the event handlers, and emits one `refresher.job` per step per cycle."""
import itertools
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from types import SimpleNamespace

import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.refresher import __main__ as entry
from swingbot.refresher import benchmarks, loop, quotes, rth_cf, snapshot_job
from swingbot.refresher.symbols import SymbolSet

REGULAR = datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


# --- logging ------------------------------------------------------------------

@pytest.fixture
def ran_main(monkeypatch, tmp_path, restore_root_logging):
    log_file = tmp_path / "refresher.log"
    monkeypatch.setattr(entry.config, "REFRESHER_LOG_FILE", str(log_file))
    monkeypatch.setattr(entry.config, "LOG_LEVEL", "INFO")
    monkeypatch.setattr(entry.prebuilt_views, "share_trades_across_builds", lambda on=True: None)
    got = []
    monkeypatch.setattr(entry.loop, "run_forever", got.append)
    assert entry.main() == 0
    return SimpleNamespace(root=restore_root_logging, log_file=log_file, got=got)


def _file_handlers(root, path):
    return [h for h in root.handlers
            if isinstance(h, RotatingFileHandler) and h.baseFilename == str(path)]


def test_main_writes_refresher_log_with_5mb_by_3_rotation(ran_main):
    [handler] = _file_handlers(ran_main.root, ran_main.log_file)
    assert (handler.maxBytes, handler.backupCount) == (5_000_000, 3)


def test_main_keeps_a_console_handler_for_docker_logs(ran_main):
    consoles = [h for h in ran_main.root.handlers
                if type(h) is logging.StreamHandler]
    assert len(consoles) == 1


def test_a_refresher_line_reaches_the_file(ran_main):
    logging.getLogger("swingbot.refresher.loop").info("refresher marker v261")
    for handler in ran_main.root.handlers:
        handler.flush()
    assert "refresher marker v261" in ran_main.log_file.read_text(encoding="utf-8")


def test_main_installs_the_event_handlers(ran_main):
    assert any(getattr(h, "_swingbot_events", False) for h in ran_main.root.handlers)


def test_running_main_twice_leaves_one_file_handler(ran_main):
    entry.main()
    assert len(_file_handlers(ran_main.root, ran_main.log_file)) == 1
    assert sum(getattr(h, "_swingbot_events", False) for h in ran_main.root.handlers) == 1


def test_main_still_hands_the_loop_a_stop_event(ran_main):
    import threading
    assert isinstance(ran_main.got[0], threading.Event)


# --- refresher.job ------------------------------------------------------------

def _ctx(report=None):
    return loop.CycleContext(now=REGULAR, session="regular", symbols=SymbolSet((), ()),
                             queued_quotes=[], queued_snapshots=[], scan_running=False,
                             report=report or loop.CycleReport("regular", 30.0))


@pytest.fixture
def ticking(monkeypatch):
    """time.monotonic as seen by loop.py: 10.0, 12.5, 20.0, 21.0, ..."""
    ticks = itertools.chain([10.0, 12.5, 20.0, 21.0, 30.0, 30.25], itertools.count(100.0))
    monkeypatch.setattr(loop.time, "monotonic", lambda: next(ticks))


def _job(job, duration_s, outcome, items):
    return ("refresher.job", {"job": job, "duration_s": duration_s,
                              "outcome": outcome, "items": items})


def test_a_quote_step_is_one_ok_event_with_its_items(emitted, ticking, monkeypatch):
    def quote_step(ctx):
        ctx.report.quotes_ok, ctx.report.quotes_missed = ("A", "B"), ("C",)
    monkeypatch.setattr(loop, "STEPS", [quote_step])
    loop._run_steps(_ctx())
    assert emitted == [_job("quote", 2.5, "ok", 3)]


def test_a_failing_step_is_an_error_event_and_the_next_step_still_reports(emitted, ticking,
                                                                          monkeypatch):
    def fx_step(ctx):
        raise RuntimeError("provider down")

    def snapshot_step(ctx):
        ctx.report.snapshots_written = ("risk",)
    monkeypatch.setattr(loop, "STEPS", [fx_step, snapshot_step])
    ctx = _ctx()
    loop._run_steps(ctx)
    assert emitted == [_job("fx", 2.5, "error", 0), _job("snapshot", 1.0, "ok", 1)]
    assert ctx.report.error == "RuntimeError: provider down"


def test_items_count_only_the_growth_across_the_step(emitted, ticking, monkeypatch):
    report = loop.CycleReport("regular", 30.0, quotes_ok=("X", "Y"))

    def snapshot_step(ctx):
        ctx.report.snapshots_written = ("risk", "equity")
    monkeypatch.setattr(loop, "STEPS", [snapshot_step])
    loop._run_steps(_ctx(report))
    assert emitted[0][1]["items"] == 2


def test_a_step_that_shrinks_the_report_counts_zero_items(emitted, ticking, monkeypatch):
    report = loop.CycleReport("regular", 30.0, quotes_ok=("X", "Y", "Z"))

    def quote_step(ctx):
        ctx.report.quotes_ok = ("X",)
    monkeypatch.setattr(loop, "STEPS", [quote_step])
    loop._run_steps(_ctx(report))
    assert emitted[0][1]["items"] == 0


def test_one_event_per_step_in_step_order(emitted, monkeypatch):
    steps = [lambda ctx: None, lambda ctx: None, lambda ctx: None]
    monkeypatch.setattr(loop, "STEPS", steps)
    loop._run_steps(_ctx())
    assert len(emitted) == 3 and all(name == "refresher.job" for name, _ in emitted)
    assert all(fields["duration_s"] >= 0 for _, fields in emitted)


@pytest.mark.parametrize("step, name", [
    (quotes.quote_step, "quote"),
    (quotes.fx_step, "fx"),
    (quotes.fx_snap_step, "fx_snap"),
    (benchmarks.benchmarks_step, "benchmarks"),
    (snapshot_job.snapshot_step, "snapshot"),
    (rth_cf.rth_cf_step, "rth_cf"),
    ([].append, "append"),
])
def test_job_names_drop_the_step_suffix(step, name):
    assert loop._job_name(step) == name


def test_a_callable_without_a_name_uses_its_type_name():
    class Step:
        def __call__(self, ctx):
            return None
    assert loop._job_name(Step()) == "Step"


def test_every_production_step_has_a_job_name():
    assert [loop._job_name(s) for s in loop.STEPS] == [
        "quote", "fx", "fx_snap", "benchmarks", "snapshot", "rth_cf"]
