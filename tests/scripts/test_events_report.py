"""V261-17: scripts/ops/events_report.py, the operator's plain-text view of the
events summary. Loaded from its path: scripts/ops is not a package."""
import importlib.util
import json
import pathlib

import pytest

from swingbot.core.infra import events_summary

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "events_report", REPO / "scripts" / "ops" / "events_report.py")
events_report = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(events_report)

SUMMARY = {
    "files": ["2026-12-03", "2026-12-02"], "files_failed": ["2026-12-01"], "lines_skipped": 2,
    "providers": [{"provider": "alpaca", "kind": "bars", "calls": 12, "latency_ms_p50": 210.0,
                   "latency_ms_p95": 480.0, "outcomes": {"error": 1, "ok": 11}}],
    "ratelimits": [{"service": "discord", "endpoint": "POST /channels/{id}/messages", "hits": 2}],
    "budget_failed_open": [],
    "freshness": {"scans": 4, "age_s_p50": None, "age_s_p95": None,
                  "by_source": {"alpaca": 300, "yfinance": 40}, "missing": 6},
    "scan": {"scans": 4, "duration_s_p50": 61.2, "duration_s_p90": 75.0,
             "phases": [{"phase": "crawl", "p50": 20.1, "p90": 25.0}]},
    "latency": {"signal_to_post_s": {"n": 3, "p50": 70.1, "p90": 88.0},
                "touch_to_detect_s": {"n": 0, "p50": None, "p90": None}},
    "errors": [{"exc_type": "KeyError", "logger": "swingbot.x", "message": "missing 'k'",
                "count": 5, "first_seen": "2026-12-03T14:30:00.000+00:00",
                "last_seen": "2026-12-03T15:02:11.000+00:00"}],
}


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def write_day(folder, day, *events):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"ts": f"{day}T14:30:00.000+00:00", "event": name, "container": "bot",
                         "pid": 1, "scan_id": None, **fields}) for name, fields in events]
    (folder / f"events-{day}.jsonl").write_text("".join(l + "\n" for l in lines), encoding="utf-8")


CALL = ("provider.call", {"provider": "alpaca", "kind": "bars", "symbols": 3,
                          "latency_ms": 210.0, "outcome": "ok", "http_status": None})


def test_render_shows_every_section_and_the_file_header():
    text = events_report.render(SUMMARY)
    for title in ("Providers", "Rate limits", "Budget fail-open", "Quote freshness",
                  "Scan", "Latency", "Top errors"):
        assert title in text
    assert "Event files: 2026-12-03, 2026-12-02" in text
    assert "Unreadable files: 2026-12-01" in text
    assert "Lines skipped: 2" in text
    assert "480.0" in text and "ok=11" in text and "POST /channels/{id}/messages" in text
    assert "alpaca=300 yfinance=40" in text and "crawl" in text and "KeyError" in text


def test_missing_numbers_print_na_never_zero():
    text = events_report.render(SUMMARY)
    touch = next(l for l in text.splitlines() if l.lstrip().startswith("touch_to_detect"))
    assert touch.split()[1:] == ["0", "n/a", "n/a"]
    fresh = next(l for l in text.splitlines() if "alpaca=300" in l)
    assert fresh.split()[:4] == ["4", "n/a", "n/a", "6"]


def test_an_empty_summary_reads_none(tmp_path, capsys):
    assert events_report.main(["--events-dir", str(tmp_path / "events")]) == 0
    out = capsys.readouterr().out
    assert "Event files: none" in out and "  none" in out
    assert "Unreadable files" not in out


def test_the_report_reads_real_files(tmp_path, capsys):
    folder = tmp_path / "events"
    write_day(folder, "2026-12-03", CALL, ("error", {"logger": "swingbot.y",
                                                     "exc_type": "ValueError", "message": "bad"}))
    assert events_report.main(["--events-dir", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "alpaca" in out and "ValueError" in out and "swingbot.y" in out


def test_json_prints_the_summary_itself(tmp_path, capsys):
    folder = tmp_path / "events"
    write_day(folder, "2026-12-03", CALL)
    assert events_report.main(["--events-dir", str(folder), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == events_summary.summarize(str(folder))


def test_days_takes_any_positive_integer(tmp_path, capsys):
    folder = tmp_path / "events"
    for day in ("2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02"):
        write_day(folder, day, CALL)
    events_report.main(["--events-dir", str(folder), "--days", "3", "--json"])
    assert json.loads(capsys.readouterr().out)["files"] == [
        "2026-12-02", "2026-12-01", "2026-11-30"]


def test_date_reads_one_file(tmp_path, capsys):
    folder = tmp_path / "events"
    for day in ("2026-12-01", "2026-12-02"):
        write_day(folder, day, CALL)
    events_report.main(["--events-dir", str(folder), "--date", "2026-12-01", "--json"])
    assert json.loads(capsys.readouterr().out)["files"] == ["2026-12-01"]


@pytest.mark.parametrize("argv", [["--days", "0"], ["--days", "-2"], ["--days", "ten"],
                                  ["--date", "2026-02-30"], ["--date", "yesterday"]])
def test_bad_arguments_exit_2(tmp_path, argv):
    with pytest.raises(SystemExit) as exc:
        events_report.main(["--events-dir", str(tmp_path), *argv])
    assert exc.value.code == 2


def test_help_says_days_accepts_any_positive_integer(capsys):
    with pytest.raises(SystemExit) as exc:
        events_report.main(["--help"])
    assert exc.value.code == 0
    assert "any positive integer" in " ".join(capsys.readouterr().out.split())
