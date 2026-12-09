"""V261-16: the freshness, scan, latency and top-errors sections of the events
summary, and the full key order the CLI and the admin route rely on."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra.events_summary import summarize


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def line(event, ts="2026-12-03T14:30:00.000+00:00", **fields):
    return json.dumps({"ts": ts, "event": event, "container": "bot", "pid": 7,
                       "scan_id": "s1", **fields})


def write(folder, day, *lines):
    (folder / f"events-{day}.jsonl").write_text("".join(f"{l}\n" for l in lines),
                                                encoding="utf-8")


def quotes(p50, p95, missing, **by_source):
    return line("quotes.summary", by_source=by_source, age_s_p50=p50, age_s_p95=p95,
                age_s_max=None, missing=missing)


def scan(duration, **phases):
    return line("scan.finished", duration_s=duration, tickers=40, phases_s=phases,
                alerts=1, errors=0)


def err(exc_type, logger, ts, message="boom"):
    return line("error", ts=ts, logger=logger, exc_type=exc_type, message=message)


def test_the_full_summary_has_the_contract_keys_in_order(tmp_path):
    assert list(summarize(str(tmp_path))) == [
        "files", "files_failed", "lines_skipped", "providers", "ratelimits",
        "budget_failed_open", "freshness", "scan", "latency", "errors"]


def test_empty_sections_read_none_never_zero(tmp_path):
    out = summarize(str(tmp_path))
    assert out["freshness"] == {"scans": 0, "age_s_p50": None, "age_s_p95": None,
                                "by_source": {}, "missing": 0}
    assert out["scan"] == {"scans": 0, "duration_s_p50": None, "duration_s_p90": None,
                           "phases": []}
    assert out["latency"] == {"signal_to_post_s": {"n": 0, "p50": None, "p90": None},
                              "touch_to_detect_s": {"n": 0, "p50": None, "p90": None}}
    assert out["errors"] == []


def test_freshness_sums_sources_and_takes_the_median_of_per_scan_ages(tmp_path):
    write(tmp_path, "2026-12-03", quotes(2, 5, 1, alpaca=100, yfinance=10),
          quotes(4, 6, 2, alpaca=120), quotes(9, 20, 0, cache=5))
    fresh = summarize(str(tmp_path))["freshness"]
    assert fresh == {"scans": 3, "age_s_p50": 4.0, "age_s_p95": 6.0,
                     "by_source": {"alpaca": 220, "yfinance": 10, "cache": 5}, "missing": 3}
    assert list(fresh["by_source"]) == ["alpaca", "yfinance", "cache"]


def test_null_ages_until_spec_3_count_the_scan_but_stay_none(tmp_path):
    write(tmp_path, "2026-12-03", quotes(None, None, 4, alpaca=50))
    fresh = summarize(str(tmp_path))["freshness"]
    assert fresh["scans"] == 1 and fresh["missing"] == 4
    assert fresh["age_s_p50"] is None and fresh["age_s_p95"] is None


def test_scan_durations_and_phases(tmp_path):
    write(tmp_path, "2026-12-03",
          *[scan(d, crawl=d / 10, live_prices=1.0) for d in (10, 20, 30, 40, 50)])
    out = summarize(str(tmp_path))["scan"]
    assert out["scans"] == 5
    assert out["duration_s_p50"] == 30.0 and out["duration_s_p90"] == 46.0
    assert out["phases"] == [{"phase": "crawl", "p50": 3.0, "p90": 4.6},
                             {"phase": "live_prices", "p50": 1.0, "p90": 1.0}]


def test_phases_keep_first_seen_order_oldest_file_first(tmp_path):
    write(tmp_path, "2026-12-02", scan(10, crawl=1, analysis=2))
    write(tmp_path, "2026-12-03", scan(10, live_prices=1, crawl=1))
    phases = summarize(str(tmp_path), days=5)["scan"]["phases"]
    assert [p["phase"] for p in phases] == ["crawl", "analysis", "live_prices"]


@pytest.mark.parametrize("bad", [None, "slow", float("nan")])
def test_a_scan_without_a_usable_duration_counts_but_has_no_percentile(tmp_path, bad):
    write(tmp_path, "2026-12-03", line("scan.finished", duration_s=bad, tickers=1,
                                       phases_s="not a dict", alerts=0, errors=0))
    out = summarize(str(tmp_path))["scan"]
    assert out == {"scans": 1, "duration_s_p50": None, "duration_s_p90": None, "phases": []}


def test_latency_reads_each_event_into_its_own_field(tmp_path):
    posted = [line("alert.posted", ticker="AAPL", horizon="swing", direction="bullish",
                   signal_to_post_s=s) for s in (10, 20, 30, 40, 50, None)]
    exits = [line("exit.detected", ticker="AAPL", kind="stop", touch_to_detect_s=None)] * 2
    write(tmp_path, "2026-12-03", *posted, *exits)
    assert summarize(str(tmp_path))["latency"] == {
        "signal_to_post_s": {"n": 5, "p50": 30.0, "p90": 46.0},
        "touch_to_detect_s": {"n": 0, "p50": None, "p90": None},
    }


def test_errors_group_by_type_and_logger_with_first_and_last_seen(tmp_path):
    write(tmp_path, "2026-12-03",
          err("KeyError", "swingbot.a", "2026-12-03T14:00:00.000+00:00", "first"),
          err("ValueError", "swingbot.b", "2026-12-03T14:30:00.000+00:00"),
          err("KeyError", "swingbot.a", "2026-12-03T15:00:00.000+00:00", "latest"),
          err("KeyError", "swingbot.a", "2026-12-03T14:10:00.000+00:00", "middle"))
    rows = summarize(str(tmp_path))["errors"]
    assert rows[0] == {"exc_type": "KeyError", "logger": "swingbot.a", "message": "latest",
                       "count": 3, "first_seen": "2026-12-03T14:00:00.000+00:00",
                       "last_seen": "2026-12-03T15:00:00.000+00:00"}
    assert rows[1]["exc_type"] == "ValueError" and rows[1]["count"] == 1


def test_errors_merge_across_files(tmp_path):
    write(tmp_path, "2026-12-02", err("KeyError", "swingbot.a", "2026-12-02T14:00:00.000+00:00"))
    write(tmp_path, "2026-12-03", err("KeyError", "swingbot.a", "2026-12-03T09:00:00.000+00:00"))
    row = summarize(str(tmp_path), days=5)["errors"][0]
    assert row["count"] == 2
    assert row["first_seen"].startswith("2026-12-02") and row["last_seen"].startswith("2026-12-03")


def test_equal_counts_put_the_most_recent_first(tmp_path):
    write(tmp_path, "2026-12-03",
          err("KeyError", "swingbot.old", "2026-12-03T14:00:00.000+00:00"),
          err("KeyError", "swingbot.new", "2026-12-03T16:00:00.000+00:00"))
    assert [r["logger"] for r in summarize(str(tmp_path))["errors"]] == [
        "swingbot.new", "swingbot.old"]


def test_top_errors_are_capped_at_ten(tmp_path):
    lines = [err("KeyError", f"swingbot.m{n:02d}", "2026-12-03T14:00:00.000+00:00")
             for n in range(1, 13) for _ in range(n)]
    write(tmp_path, "2026-12-03", *lines)
    rows = summarize(str(tmp_path))["errors"]
    assert len(rows) == events_summary.TOP_ERRORS
    assert [r["count"] for r in rows] == list(range(12, 2, -1))


def test_summarizing_twice_without_clearing_the_memo_gives_equal_results(tmp_path):
    write(tmp_path, "2026-12-02", scan(10, crawl=1, analysis=2),
          quotes(2, 5, 1, alpaca=100), err("KeyError", "swingbot.a", "2026-12-02T14:00:00.000+00:00"))
    write(tmp_path, "2026-12-03", scan(20, live_prices=1, crawl=3),
          quotes(4, 6, 2, alpaca=120, cache=5), err("KeyError", "swingbot.a", "2026-12-03T09:00:00.000+00:00", "later"))
    first = summarize(str(tmp_path), days=5)
    second = summarize(str(tmp_path), days=5)
    assert first == second
