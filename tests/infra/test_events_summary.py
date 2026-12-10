"""V261-15: the events summariser core -- file choice, parsing, memo, and the
providers / rate-limit / budget sections. Files are written by hand, never by
the writer, so these tests pin the reader against the line contract alone."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra.events_summary import ALLOWED_DAYS, TOP_ERRORS, summarize

TS = "2026-12-03T14:30:00.000+00:00"


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def line(event, ts=TS, **fields):
    return json.dumps({"ts": ts, "event": event, "container": "bot", "pid": 7,
                       "scan_id": None, **fields})


def call(provider="alpaca", kind="bars", latency_ms=100.0, outcome="ok"):
    return line("provider.call", provider=provider, kind=kind, symbols=1,
                latency_ms=latency_ms, outcome=outcome, http_status=None)


def write(folder, day, *lines, tail=b""):
    path = folder / f"events-{day}.jsonl"
    path.write_bytes("".join(f"{l}\n" for l in lines).encode() + tail)
    return path


def test_the_constants_are_the_contract():
    assert ALLOWED_DAYS == (1, 5, 10)
    assert TOP_ERRORS == 10


@pytest.mark.parametrize("make_dir", [False, True])
def test_no_files_is_an_empty_summary_not_an_error(tmp_path, make_dir):
    folder = tmp_path / "events"
    if make_dir:
        folder.mkdir()
    out = summarize(str(folder))
    assert out["files"] == [] and out["files_failed"] == [] and out["lines_skipped"] == 0
    assert out["providers"] == [] and out["ratelimits"] == [] and out["budget_failed_open"] == []


def test_days_reads_the_newest_files_newest_first(tmp_path):
    for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"):
        write(tmp_path, day, call())
    out = summarize(str(tmp_path), days=2)
    assert out["files"] == ["2026-12-03", "2026-12-02"]
    assert out["providers"][0]["calls"] == 2


def test_a_weekend_gap_is_stepped_over(tmp_path):
    write(tmp_path, "2026-11-27", call())          # Friday
    write(tmp_path, "2026-11-30", call())          # Monday; no Sat/Sun files exist
    assert summarize(str(tmp_path), days=2)["files"] == ["2026-11-30", "2026-11-27"]


def test_date_reads_only_that_file_and_ignores_days(tmp_path):
    write(tmp_path, "2026-11-27", call())
    write(tmp_path, "2026-11-30", call(), call())
    out = summarize(str(tmp_path), days=10, date="2026-11-27")
    assert out["files"] == ["2026-11-27"]
    assert out["providers"][0]["calls"] == 1


def test_a_date_without_a_file_is_empty_not_failed(tmp_path):
    out = summarize(str(tmp_path), date="2026-11-26")
    assert out["files"] == [] and out["files_failed"] == []


@pytest.mark.parametrize("kwargs", [{"days": 0}, {"days": -1}, {"days": True},
                                    {"date": "27-11-2026"}, {"date": "2026-13-01"}])
def test_bad_arguments_raise_value_error(tmp_path, kwargs):
    with pytest.raises(ValueError):
        summarize(str(tmp_path), **kwargs)


def test_names_off_the_exact_pattern_are_never_read(tmp_path):
    for name in ("events-2026-12-03.jsonl.bak", "events-2026-12-3.jsonl", "notes.txt"):
        (tmp_path / name).write_text(call() + "\n", encoding="utf-8")
    assert summarize(str(tmp_path), days=10)["files"] == []


def test_corrupt_and_torn_lines_are_skipped_and_counted(tmp_path):
    write(tmp_path, "2026-12-03", call(), "{not json", "[1, 2]", '{"no_event": 1}',
          '{"event": 5}', "", "   ", tail=b'{"ts": "2026-12-')
    out = summarize(str(tmp_path))
    assert out["lines_skipped"] == 5          # blank lines are not counted
    assert out["providers"][0]["calls"] == 1


def test_a_line_the_writer_truncated_is_still_used(tmp_path):
    cut = json.loads(call())
    cut["truncated"] = True
    write(tmp_path, "2026-12-03", json.dumps(cut))
    out = summarize(str(tmp_path))
    assert out["lines_skipped"] == 0 and out["providers"][0]["calls"] == 1


def test_an_unreadable_file_is_listed_and_the_rest_still_summarised(tmp_path, monkeypatch):
    write(tmp_path, "2026-12-02", call())
    bad = write(tmp_path, "2026-12-03", call())
    real = events_summary._read_bytes

    def flaky(path):
        if path == str(bad):
            raise PermissionError("denied")
        return real(path)

    monkeypatch.setattr(events_summary, "_read_bytes", flaky)
    out = summarize(str(tmp_path), days=5)
    assert out["files"] == ["2026-12-02"]
    assert out["files_failed"] == ["2026-12-03"]
    assert out["providers"][0]["calls"] == 1


def test_providers_rows_carry_calls_latency_and_outcomes(tmp_path):
    lines = [call(latency_ms=ms) for ms in (100, 200, 300, 400)]
    lines += [call(latency_ms=500, outcome="error"),
              call("yfinance", "quotes", latency_ms=50, outcome="timeout")]
    write(tmp_path, "2026-12-03", *lines)
    assert summarize(str(tmp_path))["providers"] == [
        {"provider": "alpaca", "kind": "bars", "calls": 5, "latency_ms_p50": 300.0,
         "latency_ms_p95": 480.0, "outcomes": {"error": 1, "ok": 4}},
        {"provider": "yfinance", "kind": "quotes", "calls": 1, "latency_ms_p50": 50.0,
         "latency_ms_p95": 50.0, "outcomes": {"timeout": 1}},
    ]


@pytest.mark.parametrize("bad", [None, "fast", True, float("nan")])
def test_an_unusable_latency_counts_the_call_but_not_the_percentile(tmp_path, bad):
    write(tmp_path, "2026-12-03", call(latency_ms=bad))
    row = summarize(str(tmp_path))["providers"][0]
    assert row["calls"] == 1
    assert row["latency_ms_p50"] is None and row["latency_ms_p95"] is None


def test_ratelimit_rows_count_hits_per_service_and_endpoint(tmp_path):
    def hit(service, endpoint):
        return line("ratelimit.hit", service=service, endpoint=endpoint, retry_after_s=1.5)

    write(tmp_path, "2026-12-03", hit("discord", "POST /channels/1/messages"),
          hit("alpaca", "bars"), hit("discord", "POST /channels/1/messages"))
    assert summarize(str(tmp_path))["ratelimits"] == [
        {"service": "discord", "endpoint": "POST /channels/1/messages", "hits": 2},
        {"service": "alpaca", "endpoint": "bars", "hits": 1},
    ]


def test_budget_rows_count_every_fail_open(tmp_path):
    def fail_open(op):
        return line("budget.failed_open", operation=op, reason="OperationalError")

    write(tmp_path, "2026-12-03", fail_open("quotes.take"), fail_open("bars.take"),
          fail_open("quotes.take"), fail_open("quotes.take"))
    assert summarize(str(tmp_path))["budget_failed_open"] == [
        {"operation": "quotes.take", "count": 3}, {"operation": "bars.take", "count": 1}]


def test_sections_merge_across_files_and_ignore_other_events(tmp_path):
    write(tmp_path, "2026-12-02", call(latency_ms=100),
          line("scan.finished", duration_s=1.0, tickers=3, phases_s={}, alerts=0, errors=0))
    write(tmp_path, "2026-12-03", call(latency_ms=300))
    rows = summarize(str(tmp_path), days=5)["providers"]
    assert len(rows) == 1 and rows[0]["calls"] == 2 and rows[0]["latency_ms_p50"] == 200.0


def test_unchanged_files_are_parsed_once(tmp_path, monkeypatch):
    write(tmp_path, "2026-12-02", call())
    today = write(tmp_path, "2026-12-03", call())
    parsed = []
    real = events_summary._parse_lines
    monkeypatch.setattr(events_summary, "_parse_lines",
                        lambda raw: parsed.append(len(raw)) or real(raw))

    summarize(str(tmp_path), days=5)
    summarize(str(tmp_path), days=5)
    assert len(parsed) == 2, "the second summary must come from the memo"

    with today.open("a", encoding="utf-8") as fh:
        fh.write(call() + "\n")
    out = summarize(str(tmp_path), days=5)
    assert len(parsed) == 3, "only today's grown file is re-read"
    assert out["providers"][0]["calls"] == 3


@pytest.mark.parametrize("days", [
    pytest.param(5, id="wide_view"),
    pytest.param(1, id="narrow_view"),
])
def test_a_deleted_file_leaves_the_memo(tmp_path, days):
    """Merged (v268) from test_a_deleted_file_leaves_the_memo and
    test_a_deleted_file_leaves_the_memo_on_a_narrow_view (the re-summary after the delete
    reads a 5-day or a 1-day view)."""
    old = write(tmp_path, "2026-12-02", call())
    write(tmp_path, "2026-12-03", call())
    summarize(str(tmp_path), days=5)
    old.unlink()
    summarize(str(tmp_path), days=days)
    assert str(old) not in events_summary._memo


@pytest.mark.parametrize("kwargs", [{}, {"date": "2026-12-03"}])
def test_a_non_directory_events_dir_is_an_empty_summary(tmp_path, kwargs):
    not_a_dir = tmp_path / "events"
    not_a_dir.write_text("x", encoding="utf-8")
    out = summarize(str(not_a_dir), **kwargs)
    assert out["files"] == [] and out["files_failed"] == []


def test_the_summary_is_plain_json(tmp_path):
    write(tmp_path, "2026-12-03", call(),
          line("ratelimit.hit", service="alpaca", endpoint="bars", retry_after_s=None))
    out = summarize(str(tmp_path))
    assert json.loads(json.dumps(out)) == out


def test_a_narrow_view_does_not_evict_the_other_days(tmp_path, monkeypatch):
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        write(tmp_path, day, call())
    parsed = []
    real = events_summary._parse_lines
    monkeypatch.setattr(events_summary, "_parse_lines",
                        lambda raw: parsed.append(1) or real(raw))
    summarize(str(tmp_path), days=5)
    assert len(parsed) == 3
    summarize(str(tmp_path), days=1)
    summarize(str(tmp_path), date="2026-12-01")
    summarize(str(tmp_path), days=5)
    assert len(parsed) == 3, "narrow views must not drop memoised days"


def test_eviction_matches_the_directory_despite_a_trailing_separator(tmp_path):
    old = write(tmp_path, "2026-12-02", call())
    write(tmp_path, "2026-12-03", call())
    summarize(str(tmp_path), days=5)
    old.unlink()
    summarize(str(tmp_path) + "/", days=5)
    assert str(old) not in events_summary._memo
