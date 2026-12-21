"""V273-10: the chart worker's lifecycle -- render switch, warm-up site, SIGHUP/SIGTERM, RSS."""
import signal
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot import bot_core
from swingbot.core.infra import event_catalogue
from swingbot.core.scanning import chart_worker, scan_events, scan_run
from tests.scanning.test_chart_job import H, NUMS, _ap, legacy  # noqa: F401 - fixture
from tests.scanning.test_build_alert import make_item

STATS = {"duration_s": 1.0, "tickers": 3, "phases_s": {"fetch": 0.5}, "alerts": 1, "errors": 0}


@pytest.fixture
def emitted(monkeypatch):
    seen = []
    monkeypatch.setattr(scan_events.events, "emit", lambda name, **fields: seen.append((name, fields)))
    return seen


# --- chart_worker ----------------------------------------------------------------

def test_switching_the_render_process_off_stops_the_worker_off_the_loop(monkeypatch):
    stopped, threads = threading.Event(), []
    monkeypatch.setattr(chart_worker, "shutdown",
                        lambda **kw: threads.append(threading.current_thread().name) or stopped.set())
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", "off")
    chart_worker.on_reload({"CHART_RENDER_PROCESS": ("on", "off")})
    assert stopped.wait(2) and threads == ["chart-worker-stop"]


@pytest.mark.parametrize("changed, now", [({"LOG_LEVEL": ("INFO", "DEBUG")}, "off"),
                                          ({"CHART_RENDER_PROCESS": ("off", "on")}, "on")])
def test_other_reloads_leave_the_worker_alone(monkeypatch, changed, now):
    calls = []
    monkeypatch.setattr(chart_worker, "shutdown", lambda **kw: calls.append(kw))
    monkeypatch.setattr(config, "CHART_RENDER_PROCESS", now)
    chart_worker.on_reload(changed)
    assert calls == []


def test_worker_rss_reads_vmrss_from_proc(monkeypatch, tmp_path):
    (tmp_path / "4242").mkdir()
    (tmp_path / "4242" / "status").write_text("Name:\tpython\nVmRSS:\t  204800 kB\n", encoding="ascii")
    monkeypatch.setattr(chart_worker, "_PROC", str(tmp_path))
    monkeypatch.setattr(chart_worker, "_pool", SimpleNamespace(_processes={4242: object()}))
    assert chart_worker.worker_rss_mb() == 200.0


def test_worker_rss_is_none_without_a_worker_or_a_proc_file(monkeypatch, tmp_path):
    monkeypatch.setattr(chart_worker, "_pool", None)
    assert chart_worker.worker_rss_mb() is None
    monkeypatch.setattr(chart_worker, "_PROC", str(tmp_path))
    monkeypatch.setattr(chart_worker, "_pool", SimpleNamespace(_processes={4242: object()}))
    assert chart_worker.worker_rss_mb() is None


# --- scan_events / scan_run --------------------------------------------------------

def test_scan_finished_carries_the_extras_without_overriding_the_row(emitted):
    scan_events.emit_scan_finished(STATS, extra={"scan_workers": 4, "render_worker_rss_mb": 210.5,
                                                 "alerts": 99})
    (name, fields), = emitted
    assert fields["scan_workers"] == 4 and fields["render_worker_rss_mb"] == 210.5
    assert fields["alerts"] == 1
    assert event_catalogue.problem(name, fields) is None


def test_scan_finished_without_extras_is_unchanged(emitted):
    scan_events.emit_scan_finished(STATS)
    assert set(emitted[0][1]) == set(STATS)


def test_render_extras_name_the_pool_size_and_the_worker_rss(monkeypatch):
    monkeypatch.setattr(config, "SCAN_WORKERS", 8)
    monkeypatch.setattr(chart_worker, "worker_rss_mb", lambda: 123.4)
    assert scan_run._render_extras() == {"scan_workers": 8, "render_worker_rss_mb": 123.4}


def test_the_alert_chart_renders_through_the_switch(legacy, monkeypatch):
    jobs = []
    monkeypatch.setattr(chart_worker, "render", lambda job: jobs.append(job) or
                        chart_worker.RenderOutcome("/w/AAPL_t1.png", job.chart_filename, {}))
    got = scan_run._render_alert_chart(make_item(), _ap(), "DF", H, NUMS, "t1", None)
    assert got == ("/w/AAPL_t1.png", "AAPL_t1.png")
    assert len(jobs) == 1 and isinstance(jobs[0], chart_worker.ChartJob) and legacy == []


class _Stop(Exception):
    pass


@pytest.mark.parametrize("step_shock", [True, False])
def test_every_scan_resets_the_worker_and_the_session_scan_warms_it(monkeypatch, step_shock):
    calls = []

    def stop():
        calls.append("reload_config")
        raise _Stop
    monkeypatch.setattr(scan_run.fetch, "reset_fetch_stats", lambda: calls.append("reset_fetch_stats"))
    monkeypatch.setattr(scan_run.md_loop, "begin_scan", lambda: calls.append("md_loop.begin_scan"))
    monkeypatch.setattr(scan_run.chart_worker, "begin_scan",
                        lambda **kw: calls.append(("chart_worker.begin_scan", kw)))
    monkeypatch.setattr(scan_run.scan_events, "mark_scan_started",
                        lambda: calls.append("mark_scan_started"))
    monkeypatch.setattr(scan_run, "_reload_config_before_scan", stop)
    with pytest.raises(_Stop):
        scan_run._sync_run_scan("all", False, step_shock=step_shock)
    assert calls == ["reset_fetch_stats", "md_loop.begin_scan",
                     ("chart_worker.begin_scan", {"warm": step_shock}), "mark_scan_started",
                     "reload_config"]


# --- bot_core / bot.py ------------------------------------------------------------

def test_sigterm_kills_the_worker_then_stops_as_before(monkeypatch):
    calls = []
    monkeypatch.setattr(chart_worker, "shutdown", lambda **kw: calls.append(("shutdown", kw)))
    monkeypatch.setattr(bot_core.signal, "signal", lambda sig, handler: calls.append(("signal", sig, handler)))
    monkeypatch.setattr(bot_core.os, "kill", lambda pid, sig: calls.append(("kill", pid, sig)))
    bot_core._handle_term_signal()
    assert calls == [("shutdown", {"kill": True}), ("signal", signal.SIGTERM, signal.SIG_DFL),
                     ("kill", bot_core.os.getpid(), signal.SIGTERM)]


def test_sigterm_still_stops_the_bot_when_the_shutdown_raises(monkeypatch):
    sent = []

    def broken(**kw):
        raise OSError("no such process")

    monkeypatch.setattr(chart_worker, "shutdown", broken)
    monkeypatch.setattr(bot_core.signal, "signal", lambda sig, handler: None)
    monkeypatch.setattr(bot_core.os, "kill", lambda pid, sig: sent.append(sig))
    with pytest.raises(OSError):
        bot_core._handle_term_signal()
    assert sent == [signal.SIGTERM]


def test_the_hooks_register_the_reload_callback_and_the_sigterm_handler(monkeypatch):
    added = []
    monkeypatch.setattr(bot_core, "_reload_callbacks", [])
    loop = SimpleNamespace(add_signal_handler=lambda sig, fn: added.append((sig, fn)))
    bot_core._install_chart_worker_hooks(loop)
    assert bot_core._reload_callbacks == [chart_worker.on_reload]
    assert added == [(signal.SIGTERM, bot_core._handle_term_signal)]


def test_bot_py_stops_the_worker_after_bot_run():
    text = (Path(__file__).resolve().parents[2] / "bot.py").read_text(encoding="utf-8")
    assert text.index("bot.run(config.TOKEN") < text.index("finally:") \
        < text.index("chart_worker.shutdown(kill=True)")
