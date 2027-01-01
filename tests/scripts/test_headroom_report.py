"""v281 V281-9: the read-only production headroom report."""
import json
from datetime import timedelta

import pytest

from scripts.perf import headroom_report as hr

SINCE, UNTIL = hr.when("2026-01-05T14:30Z"), hr.when("2026-01-05T21:00Z")


def _at(clock):
    return hr.when(f"2026-01-05T{clock}+00:00")


def _scan(clock, duration, crawl=20.0, analysis=50.0):
    return {"at": _at(clock).isoformat(), "duration_s": duration,
            "phases_s": {"crawl": crawl, "analysis": analysis}}


def _line(clock, message, scan_id="-", level="INFO"):
    return f"2026-01-05 {clock},250 [{level}] [{scan_id}] swingbot.some.module: {message}\n"


def _window(clock, cores=0.04):
    return {"start": _at(clock).isoformat(), "wall_s": 55.0, "usage_us": int(cores * 55e6)}


def _prebuilt(ms, fingerprint, outcome="landed", view="analytics.cancel_precision"):
    return f"prebuilt view={view} ms={ms} fingerprint={fingerprint} outcome={outcome}"


def test_scan_summary_is_half_open_and_skips_deploy_markers():
    rows = [{"type": "deploy", "at": _at("15:00:00").isoformat()}, _scan("14:29:59", 999.0),
            _scan("14:30:00", 60.0, crawl=10.0), _scan("15:00:00", 80.0, crawl=14.0), _scan("21:00:00", 999.0)]
    assert hr.scan_summary(rows, SINCE, UNTIL) == {
        "n": 2, "crawl_p50_s": 12.0, "analysis_p50_s": 50.0, "scan_p50_s": 70.0, "scan_p95_s": 80.0}


def test_scan_p95_is_the_nearest_rank():
    rows = [_scan(f"15:{minute:02d}:00", float(minute)) for minute in range(1, 41)]
    assert hr.scan_summary(rows, SINCE, UNTIL)["scan_p95_s"] == 38.0


def test_scan_summary_without_scans_or_phases():
    assert hr.scan_summary([], SINCE, UNTIL) == {
        "n": 0, "crawl_p50_s": None, "analysis_p50_s": None, "scan_p50_s": None, "scan_p95_s": None}
    bare = {"at": _at("15:00:00").isoformat(), "duration_s": 5.0}
    assert hr.scan_summary([bare], SINCE, UNTIL)["crawl_p50_s"] is None


def test_a_deploy_inside_the_range_is_named():
    def marker(clock):
        return {"type": "deploy", "component": "bot", "sha": "abc", "bot": "9.9.9", "at": _at(clock).isoformat()}
    rows = [marker("14:00:00"), marker("18:00:00"), _scan("18:05:00", 60.0)]
    assert hr.deploys_in(rows, SINCE, UNTIL) == [
        {"at": "2026-01-05T18:00:00+00:00", "component": "bot", "sha": "abc"}]


def test_log_lines_read_the_rotations_in_time_order_and_skip_tracebacks(tmp_path):
    (tmp_path / "bot.log").write_text(
        _line("16:00:00", "new", "s-1600ab") + "Traceback (most recent call last):\n", encoding="utf-8")
    (tmp_path / "bot.log.1").write_text(_line("15:00:00", "old", level="ERROR"), encoding="utf-8")
    (tmp_path / "admin.log").write_text(_line("15:30:00", "other process"), encoding="utf-8")
    lines = hr.log_lines(str(tmp_path), "bot")
    assert [line[1:] for line in lines] == [("-", "old"), ("s-1600ab", "new")]
    assert lines[1][0] == _at("16:00:00.250")


def test_cancel_precision_counts_every_outcome_of_that_view_only():
    lines = [(_at("15:00:00"), "-", _prebuilt(14537, "aa")),
             (_at("15:05:00"), "-", _prebuilt(13000, "aa", "kept")),
             (_at("15:10:00"), "-", _prebuilt(12000, "-", "stale")),
             (_at("15:15:00"), "-", _prebuilt(4931, "bb", view="analytics.exit_quality")),
             (_at("22:00:00"), "-", _prebuilt(9000, "cc"))]
    assert hr.cancel_precision_summary(lines, SINCE, UNTIL) == {"builds": 3, "fingerprints": 1, "ms": 39537}


def test_trim_summary_reads_the_v281_14_log_line_per_process():
    def trim(process, returned, ms):
        return f"heap trim process={process} before_mb=600.0 after_mb=500.0 returned_mb={returned} ms={ms}"
    lines = [(_at("15:00:00"), "s-1500ab", trim("bot", "100.0", 40)), (_at("15:05:00"), "-", trim("bot", "60.5", 90)),
             (_at("15:06:00"), "-", trim("admin", "-1.5", 12)), (_at("22:00:00"), "-", trim("refresher", "9.0", 9))]
    assert hr.trim_summary(lines, SINCE, UNTIL) == {
        "admin": {"n": 1, "returned_mb_median": -1.5, "ms_p95": 12},
        "bot": {"n": 2, "returned_mb_median": 80.25, "ms_p95": 90}}


def test_windows_that_touch_a_scan_are_dropped_and_equity_windows_kept_apart():
    scans = hr.scan_spans([_scan("15:02:00", 60.0)], [])                      # 15:01:00 .. 15:02:00
    equity = [(_at("15:05:20"), _at("15:05:30"))]
    windows = [_window("15:00:00", 0.02), _window("15:00:30", 0.9), _window("15:01:30", 0.9),
               _window("15:03:00", 0.06), _window("15:05:00", 0.5)]
    got = hr.cpu_summary(windows, scans, equity)
    assert (got["windows"], got["dropped_scan"]) == (5, 2)
    assert got["between_scans"] == {"n": 2, "cores_mean": 0.04, "cores_p50": 0.04, "cores_max": 0.06}
    assert got["with_equity_sample"] == {"n": 1, "cores_mean": 0.5, "cores_p50": 0.5, "cores_max": 0.5}


def test_the_short_lane_and_posting_count_as_scan_time():
    lines = [(_at("15:01:00"), "s-1501ab", "Scan starting: horizon_filter=all"),
             (_at("15:04:00"), "s-1501ab", "posted"), (_at("15:06:00"), "-", "trade_monitor: idle")]
    spans = hr.scan_spans([_scan("15:02:00", 60.0)], lines)
    assert hr.cpu_summary([_window("15:03:00"), _window("15:05:00")], spans, [])["dropped_scan"] == 1


def test_a_scan_still_running_at_the_end_has_no_telemetry_row_yet():
    lines = [(_at("15:05:00"), "s-1505ab", "Scan starting: horizon_filter=all")]
    spans = hr.scan_spans([_scan("15:02:00", 60.0)], lines)
    assert hr.cpu_summary([_window("15:03:00"), _window("15:07:00")], spans, [])["dropped_scan"] == 1


def test_no_windows_gives_nulls_not_a_crash():
    empty = {"n": 0, "cores_mean": None, "cores_p50": None, "cores_max": None}
    assert hr.cpu_summary([], [], []) == {"windows": 0, "dropped_scan": 0, "between_scans": empty,
                                          "with_equity_sample": empty}


class _Machine:
    """A clock that moves only when the sampler sleeps, at 0.25 of a core."""

    def __init__(self, die_after=None):
        self.now, self.sleeps, self.die_after = 0.0, 0, die_after

    def sleep(self, seconds):
        if self.sleeps == self.die_after:
            raise KeyboardInterrupt
        self.sleeps += 1
        self.now += seconds

    def sample(self, minutes, path):
        return hr.sample_cpu(minutes, str(path), read=lambda: int(self.now * 250_000),
                             sleep=self.sleep, clock=lambda: self.now)


def test_sampler_reports_progress_and_usage(tmp_path, capsys):
    windows = _Machine().sample(2, tmp_path / "cpu.jsonl")                    # 120 s: 3 windows of 55 s
    assert [(w["wall_s"], w["usage_us"]) for w in windows] == [(55.0, 13_750_000)] * 3
    captured = capsys.readouterr()
    assert "cpu: 3/3 windows (100%)" in captured.err and captured.out == ""


def test_a_killed_sampler_resumes_from_the_windows_on_file(tmp_path):
    path = tmp_path / "cpu.jsonl"
    with pytest.raises(KeyboardInterrupt):
        _Machine(die_after=2).sample(4, path)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write('\n{"start": "2026-')                                    # a torn write
    machine = _Machine()
    assert len(machine.sample(4, path)) == 5 and machine.sleeps == 3
    assert len(hr.read_windows(str(path))) == 5


def test_usage_us_reads_the_cgroup_file(tmp_path):
    stat = tmp_path / "cpu.stat"
    stat.write_text("usage_usec 236208025\nuser_usec 219336094\nnr_periods 3493\n", encoding="utf-8")
    assert hr.usage_us(str(stat)) == 236208025


def test_main_prints_one_json_object_for_a_range(tmp_path, capsys):
    (tmp_path / "scan_telemetry.jsonl").write_text(json.dumps(_scan("15:00:00", 80.0)) + "\n", encoding="utf-8")
    (tmp_path / "refresher.log").write_text(_line("15:00:00", _prebuilt(14537, "aa")), encoding="utf-8")
    assert hr.main(["--since", "2026-01-05T14:30Z", "--until", "2026-01-05T21:00Z",
                    "--data-dir", str(tmp_path), "--log-dir", str(tmp_path)]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["scans"]["n"] == 1 and got["cancel_precision"]["ms"] == 14537 and got["heap_trim"] == {}
    assert got["log_starts"] == {"bot": None, "refresher": "2026-01-05T15:00:00.250000+00:00", "admin": None}
    assert "cpu" not in got


def test_main_reports_the_windows_on_file_without_sampling(tmp_path, capsys, monkeypatch):
    path = tmp_path / "cpu.jsonl"
    path.write_text(json.dumps(_window("15:00:00")) + "\n", encoding="utf-8")
    monkeypatch.setattr(hr, "equity_spans", lambda since: [(since + timedelta(minutes=1), hr.FOREVER)])
    assert hr.main(["--cpu-minutes", "0", "--cpu-file", str(path),
                    "--data-dir", str(tmp_path), "--log-dir", str(tmp_path)]) == 0
    got = json.loads(capsys.readouterr().out)
    assert list(got) == ["cpu"] and got["cpu"]["with_equity_sample"]["n"] == 1


@pytest.mark.parametrize("argv", [[], ["--since", "2026-01-05T14:30Z"], ["--until", "2026-01-05T21:00Z"]])
def test_main_refuses_half_a_question(argv):
    with pytest.raises(SystemExit):
        hr.main(argv)
