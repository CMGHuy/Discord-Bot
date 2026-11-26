"""The v249 measurement script: pure helpers, the off-hours guard and the
restart checkpoint. The browser loop itself is exercised by the real
re-baseline run (V249-1b), never here."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime, timezone

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import admin_data_layer_timing as t  # noqa: E402


def _row(step, width="phone", run=1, ttc=100.0, idle=200.0, requests=2, api_bytes=1000):
    return {"step": step, "width": width, "run": run, "ttc_ms": ttc, "idle_ms": idle,
            "requests": requests, "api_bytes": api_bytes}


def test_is_api_request_counts_api_v1_but_not_the_stream_or_assets():
    assert t.is_api_request("https://bomeo-capital.com/api/v1/dashboard?mode=all")
    assert t.is_api_request("http://localhost:5000/api/v1/analytics/by-dimension?dim=strategy")
    assert not t.is_api_request("https://bomeo-capital.com/api/v1/events")
    assert not t.is_api_request("https://bomeo-capital.com/app/main.js")
    assert not t.is_api_request("https://bomeo-capital.com/api/v2/dashboard")


def test_steps_walk_the_spec_sequence():
    assert t.STEPS[:5] == ("cold-dashboard", "trades", "back-to-dashboard", "risk", "analytics-overview")
    for label in ("attribution", "execution", "edge", "pipeline", "tuning", "partials", "cancels", "benchmark"):
        assert f"analytics-{label}" in t.STEPS
    assert t.STEPS[-2:] == ("analytics-return-overview", "dashboard-idle-60s")
    assert len(set(t.STEPS)) == len(t.STEPS)
    assert t.TAB_STEPS["analytics-return-overview"] == "Overview"
    assert t.TAB_STEPS["analytics-cancels"] == "Cancels"
    assert t.WIDTHS == {"phone": (390, 844), "desktop": (1440, 900)}


def test_select_steps_adds_the_prerequisites_and_keeps_step_order():
    assert t.select_steps("risk") == ("cold-dashboard", "risk")
    assert t.select_steps("analytics-cancels,trades") == (
        "cold-dashboard", "trades", "analytics-overview", "analytics-cancels")


def test_select_steps_visits_trades_before_going_back_to_the_dashboard():
    assert t.select_steps("back-to-dashboard") == ("cold-dashboard", "trades", "back-to-dashboard")


def test_select_steps_leaves_overview_before_returning_to_it():
    assert t.select_steps("analytics-return-overview") == (
        "cold-dashboard", "analytics-overview", "analytics-attribution", "analytics-return-overview")
    assert t.select_steps("analytics-return-overview,analytics-cancels") == (
        "cold-dashboard", "analytics-overview", "analytics-cancels", "analytics-return-overview")


def test_select_steps_rejects_an_unknown_name():
    with pytest.raises(argparse.ArgumentTypeError, match="unknown step"):
        t.select_steps("cold-dashboard,warp-drive")


def test_summarise_takes_the_median_per_step_and_width_in_step_order():
    rows = [
        _row("risk", "desktop", 1, ttc=300), _row("risk", "desktop", 2, ttc=100), _row("risk", "desktop", 3, ttc=200),
        _row("cold-dashboard", "phone", 1, ttc=None, idle=50), _row("cold-dashboard", "phone", 2, ttc=40, idle=70),
        _row("risk", "phone", 1, ttc=10),
    ]
    summary = t.summarise(rows)
    assert [(s["step"], s["width"]) for s in summary] == [
        ("cold-dashboard", "phone"), ("risk", "phone"), ("risk", "desktop")]
    assert summary[2]["ttc_ms"] == 200 and summary[2]["runs"] == 3
    assert summary[0]["ttc_ms"] == 40          # a None (never rendered) is left out of the median
    assert summary[0]["idle_ms"] == 60


def test_summarise_reports_none_when_no_run_rendered():
    assert t.summarise([_row("risk", ttc=None)])[0]["ttc_ms"] is None


def test_summarise_counts_only_the_last_row_of_a_re_measured_run():
    rows = [_row("risk", run=1, ttc=900), _row("risk", run=1, ttc=100), _row("risk", run=2, ttc=300)]
    summary = t.summarise(rows)
    assert summary[0]["ttc_ms"] == 200 and summary[0]["runs"] == 2


def test_render_markdown_puts_phone_then_desktop_in_each_cell():
    table = t.render_markdown(t.summarise([_row("risk", "desktop", ttc=20), _row("risk", "phone", ttc=10)]))
    assert "| risk | 10 / 20 | 200 / 200 | 2 / 2 | 1000 / 1000 |" in table
    phone_only = t.render_markdown(t.summarise([_row("risk", "phone", ttc=None)]))
    assert "| risk | — / — | 200 / — | 2 / — | 1000 / — |" in phone_only
    desktop_only = t.render_markdown(t.summarise([_row("risk", "desktop", ttc=20)]))
    assert "| risk | — / 20 | — / 200 | — / 2 | — / 1000 |" in desktop_only


def test_done_runs_needs_every_selected_step_and_pending_skips_them():
    steps = ("cold-dashboard", "risk")
    rows = [_row("cold-dashboard", "phone", 1), _row("risk", "phone", 1), _row("cold-dashboard", "desktop", 1)]
    done = t.done_runs(rows, steps)
    assert done == {("phone", 1)}
    assert t.pending_runs(done, ("phone", "desktop"), 2) == [("desktop", 1), ("phone", 2), ("desktop", 2)]


def test_append_then_load_round_trips_and_skips_a_line_cut_off_by_a_crash(tmp_path):
    path = tmp_path / "runs.jsonl"
    t.append_rows(path, [_row("risk")])
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"step": "tra')
    assert t.load_rows(path) == [_row("risk")]
    assert t.load_rows(tmp_path / "missing.jsonl") == []
    t.append_rows(path, [_row("trades"), _row("risk", run=2)])
    assert t.load_rows(path) == [_row("risk"), _row("trades"), _row("risk", run=2)]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 4   # the cut-off line, closed, and no blanks


def test_append_to_an_empty_file_writes_no_leading_newline(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.touch()
    t.append_rows(path, [_row("risk")])
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1
    assert t.load_rows(path) == [_row("risk")]


@pytest.mark.parametrize("when, ok", [
    ("2026-12-01T23:20:00", True),    # Tuesday, after the US close
    ("2026-12-01T22:40:00", False),   # the nightly jobs
    ("2026-12-01T23:14:00", False),   # one minute before the window opens
    ("2026-12-01T23:15:00", True),
    ("2026-12-02T06:59:00", True),
    ("2026-12-02T07:00:00", False),
    ("2026-12-05T01:00:00", False),   # Saturday
])
def test_off_hours_window(when, ok):
    assert t.off_hours(datetime.fromisoformat(when).replace(tzinfo=timezone.utc)) is ok


def test_is_production_reads_the_host_only():
    assert t.is_production("https://bomeo-capital.com")
    assert t.is_production("https://www.bomeo-capital.com/")
    assert not t.is_production("http://localhost:5000")


def test_progress_is_a_whole_percent():
    assert t.progress(1, 6) == "16%" and t.progress(6, 6) == "100%" and t.progress(0, 0) == "100%"


def test_widths_arg_keeps_the_given_order_and_rejects_an_unknown_or_empty_list():
    assert t.widths_arg("desktop, phone") == ("desktop", "phone")
    for bad in ("tablet", "phone,tablet", "", " , "):
        with pytest.raises(argparse.ArgumentTypeError, match="widths must be from"):
            t.widths_arg(bad)


ENV = "ADMIN_USERNAME=partner\nADMIN_PASSWORD=s3cret-value\n"


def test_calls_count_only_api_gets_and_sum_their_bytes():
    class Req:
        def __init__(self, url, method="GET", size=500):
            self.url, self.method, self._size = url, method, size

        def sizes(self):
            return {"responseBodySize": self._size}

    calls = t._Calls(clock=iter([0.0, 0.1]).__next__)
    api, post, stream = Req("https://h/api/v1/risk"), Req("https://h/api/v1/x", "POST"), Req("https://h/api/v1/events")
    for req in (api, post, stream):
        calls.on_request(req)
    assert calls.in_flight() == 1
    calls.on_finished(api)
    assert calls.in_flight() == 0
    assert calls.facts() == {"idle_ms": 100.0, "requests": 1, "api_bytes": 500}


def test_main_refuses_production_inside_trading_hours(tmp_path):
    env = tmp_path / ".env"
    env.write_text(ENV, encoding="utf-8")
    ran = []
    code = t.main(["--base-url", "https://bomeo-capital.com", "--out", str(tmp_path / "out")],
                  runner=lambda *a: ran.append(a), env_path=env,
                  now=datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
    assert code == 2 and ran == []


def test_main_runs_writes_the_summary_and_never_prints_credentials(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text(ENV, encoding="utf-8")
    seen = {}

    def runner(args, credentials, rows_path):
        seen["credentials"], seen["steps"] = credentials, args.steps
        t.append_rows(rows_path, [_row("cold-dashboard", "phone", 1), _row("risk", "phone", 1)])

    code = t.main(["--base-url", "http://localhost:5000", "--out", str(tmp_path / "out"), "--steps", "risk"],
                  runner=runner, env_path=env)
    assert code == 0
    assert seen == {"credentials": ("partner", "s3cret-value"), "steps": ("cold-dashboard", "risk")}
    assert "| risk |" in (tmp_path / "out" / "summary.md").read_text(encoding="utf-8")
    printed = capsys.readouterr()
    assert "s3cret-value" not in printed.out + printed.err


class _Page:
    """Records what a step does to the page, in order."""

    def __init__(self, url="http://h/dashboard"):
        self.url, self.log = url, []

    def goto(self, url, **kwargs):
        self.log.append(("goto", url))

    def evaluate(self, script, arg):
        self.log.append(("push" if "pushState" in script else "mark", arg))

    def get_by_role(self, role, name, exact):
        self.log.append(("tab", name))
        return self

    def click(self):
        self.log.append(("click",))

    def wait_for_function(self, script, arg, timeout):
        self.log.append(("url-wait", arg))

    def locator(self, selector):
        self.log.append(("content-wait", selector))
        return self

    @property
    def first(self):
        return self

    def wait_for(self, state, timeout):
        assert state == "visible"


def test_a_route_step_marks_the_old_content_before_it_navigates():
    page = _Page()
    assert t._act(page, "http://h", "trades") == "http://h/dashboard"
    assert page.log == [("mark", [t.CONTENT, t.SEEN]), ("push", "/trades")]


def test_a_tab_step_marks_the_old_content_before_it_clicks():
    page = _Page("http://h/insights/analytics")
    assert t._act(page, "http://h", "analytics-cancels") == "http://h/insights/analytics"
    assert page.log == [("mark", [t.CONTENT, t.SEEN]), ("tab", "Cancels"), ("click",)]


def test_a_step_already_on_its_route_neither_marks_nor_waits_for_a_new_url():
    page = _Page("http://h/dashboard?mode=all")
    assert t._act(page, "http://h", "dashboard-idle-60s") is None
    assert page.log == []


def test_the_cold_load_navigates_for_real_and_has_no_url_to_leave():
    page = _Page("about:blank")
    assert t._act(page, "http://h", "cold-dashboard") is None
    assert page.log == [("goto", "http://h/dashboard")]


def test_time_to_content_ignores_content_marked_as_the_old_page():
    page, calls = _Page(), t._Calls(clock=iter([0.0, 0.25]).__next__)
    assert t._time_to_content(page, calls, "http://h/trades") == 250.0
    assert page.log == [("url-wait", "http://h/trades"), ("content-wait", t.FRESH)]
    assert t.FRESH == f"{t.CONTENT}:not([{t.SEEN}])"


def test_time_to_content_that_never_renders_is_none():
    class Stuck(_Page):
        def wait_for(self, state, timeout):
            raise TimeoutError

    assert t._time_to_content(Stuck(), t._Calls(), None) is None


class _Loading(_Page):
    """A page whose content wait starts API calls, as a real step does."""

    def __init__(self, calls, url="http://h/insights/analytics", finish=True, renders=True):
        super().__init__(url)
        self.calls, self.finish, self.renders = calls, finish, renders

    def wait_for_timeout(self, ms):
        pass

    def wait_for(self, state, timeout):
        request = _Request("http://h/api/v1/risk")
        self.calls.on_request(request)
        if self.finish:
            self.calls.on_finished(request)
        if not self.renders:
            raise TimeoutError


class _Request:
    method = "GET"

    def __init__(self, url):
        self.url = url

    def sizes(self):
        return {"responseBodySize": 700}


@pytest.fixture
def quick_quiet(monkeypatch):
    monkeypatch.setattr(t, "QUIET_S", 0.0)
    monkeypatch.setattr(t, "QUIET_CAP_S", 0.05)


def test_every_analytics_step_but_cancels_waits_for_its_own_tabs_data():
    analytics = {"analytics-overview", *t.TAB_STEPS}
    assert set(t.READY) == analytics - {"analytics-cancels"}
    for step, selector in t.READY.items():
        tab = t.TAB_STEPS.get(step, "Overview").lower()
        assert selector.startswith(f"sb-{tab}-tab"), step
    assert t.READY["analytics-return-overview"] == t.READY["analytics-overview"]


def test_attribution_is_not_ready_on_the_waterfalls_ever_present_total_bar():
    assert "rect.bar:not([data-tone=total])" in t.READY["analytics-attribution"]


@pytest.mark.parametrize("step", ["trades", "risk", "analytics-cancels", "analytics-edge", "analytics-overview"])
def test_a_step_is_timed_on_its_ready_selector_or_the_fresh_content(step, quick_quiet):
    calls = t._Calls()
    page = _Loading(calls, url="http://h/dashboard")
    t._measure(page, calls, "http://h", step)
    assert ("content-wait", t.READY.get(step, t.FRESH)) in page.log


def test_a_rendered_step_records_its_calls(quick_quiet):
    calls = t._Calls()
    row = t._measure(_Loading(calls, url="http://h/dashboard"), calls, "http://h", "risk")
    assert row["ttc_ms"] is not None and row["idle_ms"] is not None
    assert (row["requests"], row["api_bytes"]) == (1, 700)


def test_a_step_that_never_renders_records_no_numbers_at_all(quick_quiet):
    calls = t._Calls()
    row = t._measure(_Loading(calls, url="http://h/dashboard", renders=False), calls, "http://h", "risk")
    assert row == {"ttc_ms": None, "idle_ms": None, "requests": None, "api_bytes": None}


def test_a_step_still_loading_at_the_quiet_cap_has_no_idle_time(quick_quiet):
    calls = t._Calls()
    row = t._measure(_Loading(calls, url="http://h/dashboard", finish=False), calls, "http://h", "risk")
    assert row["ttc_ms"] is not None and row["idle_ms"] is None
    assert (row["requests"], row["api_bytes"]) == (1, 0)


def test_the_idle_window_keeps_its_counts_although_nothing_new_renders(quick_quiet):
    class Refresh(_Loading):
        def wait_for(self, state, timeout):
            raise TimeoutError

        def wait_for_timeout(self, ms):
            if ms == t.IDLE_WINDOW_S * 1000:      # one refresh arrives inside the window
                request = _Request("http://h/api/v1/live")
                self.calls.on_request(request)
                self.calls.on_finished(request)

    calls = t._Calls()
    row = t._measure(Refresh(calls, url="http://h/dashboard"), calls, "http://h", "dashboard-idle-60s")
    assert row == {"ttc_ms": None, "idle_ms": t.IDLE_WINDOW_S * 1000, "requests": 1, "api_bytes": 700}


def test_wait_quiet_says_whether_the_page_settled(quick_quiet):
    calls = t._Calls()
    page = _Loading(calls)
    assert t._wait_quiet(page, calls) is True
    calls.on_request(_Request("http://h/api/v1/risk"))
    assert t._wait_quiet(page, calls) is False


def test_the_write_guard_lets_reads_through_and_aborts_and_counts_everything_else():
    class Route:
        def __init__(self, method):
            self.request, self.did = argparse.Namespace(method=method), []

        def continue_(self):
            self.did.append("continue")

        def abort(self):
            self.did.append("abort")

    class Context:
        def route(self, pattern, handler):
            self.pattern, self.handler = pattern, handler

    context, aborted = Context(), [0]
    t._guard_writes(context, aborted)
    assert context.pattern == "**/api/v1/**"
    routes = [Route(m) for m in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")]
    for route in routes:
        context.handler(route)
    assert [r.did for r in routes] == [["continue"]] * 2 + [["abort"]] * 4
    assert aborted == [4]


def test_an_unmeasured_number_is_left_out_of_the_median_and_shown_as_a_dash():
    none = {"ttc": None, "idle": None, "requests": None, "api_bytes": None}
    rows = [_row("risk", "phone", 1, **none), _row("risk", "phone", 2, ttc=300.0, idle=None),
            _row("risk", "desktop", 1, **none)]
    summary = t.summarise(rows)
    assert [(r["width"], r["ttc_ms"], r["idle_ms"], r["requests"]) for r in summary] == [
        ("phone", 300.0, None, 2), ("desktop", None, None, None)]
    assert "| risk | 300 / — | — / — | 2 / — | 1000 / — |" in t.render_markdown(summary)
