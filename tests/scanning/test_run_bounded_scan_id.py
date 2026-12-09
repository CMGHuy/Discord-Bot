"""v261: the scan id crosses _run_bounded's spawn boundary (spec, scan_id
across processes)."""
import contextvars
import json

import pytest

from swingbot.core.infra.logsetup import NO_SCAN, scan_context, scan_id_var
from swingbot.core.scanning import fetch
from tests.scanning import scan_id_probe as probe
from tests.scanning.conftest import _InlineProcessPool


def _fresh(fn, *args):
    """Run fn in a copy of the current context so no test leaks a scan id."""
    return contextvars.copy_context().run(fn, *args)


def test_counted_call_in_a_child_runs_fn_under_the_given_scan_id(monkeypatch):
    monkeypatch.setattr(fetch.multiprocessing, "parent_process", lambda: object())

    result, counts = _fresh(fetch._counted_call, "scan-child", probe.current_scan_id)

    assert result == "scan-child"
    assert isinstance(counts, dict)


def test_counted_call_in_a_child_resets_the_var_afterwards(monkeypatch):
    monkeypatch.setattr(fetch.multiprocessing, "parent_process", lambda: object())

    def run():
        fetch._counted_call("scan-child", probe.current_scan_id)
        return scan_id_var.get()

    assert _fresh(run) == NO_SCAN


def test_counted_call_in_the_parent_leaves_the_var_alone():
    def run():
        with scan_context("scan-outer"):
            return fetch._counted_call("scan-other", probe.current_scan_id)

    assert _fresh(run) == ("scan-outer", {})


def test_run_bounded_passes_the_parents_scan_id(monkeypatch):
    seen = []

    class _Recording(_InlineProcessPool):
        def submit(self, fn, *args):
            seen.append(args[0])
            return super().submit(fn, *args)

    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _Recording)

    def run():
        with scan_context("scan-parent"):
            return fetch._run_bounded(probe.current_scan_id, (), 5, "probe-scan-id")

    assert _fresh(run) == "scan-parent"
    assert seen == ["scan-parent"]


def test_run_bounded_outside_a_scan_carries_no_scan(monkeypatch):
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlineProcessPool)

    assert _fresh(fetch._run_bounded, probe.current_scan_id, (), 5, "probe-no-scan") == NO_SCAN


@pytest.mark.slow
def test_a_spawned_worker_logs_and_emits_under_the_parents_scan_id(tmp_path):
    def run():
        with scan_context("scan-spawn"):
            return fetch._run_bounded(probe.scan_id_record_and_event, (str(tmp_path),),
                                      120, "probe-scan-id-spawn")

    out = _fresh(run)

    assert out == {"record_scan_id": "scan-spawn", "written": True}
    [path] = list(tmp_path.glob("events-*.jsonl"))
    [line] = path.read_text(encoding="utf-8").splitlines()
    event = json.loads(line)
    assert event["scan_id"] == "scan-spawn"
    assert event["event"] == "error" and event["container"] == "test"
