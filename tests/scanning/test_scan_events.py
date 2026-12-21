"""v261: the scan's `quotes.summary` and `scan.finished` events, and the scan-start
clock behind alert.posted's interim signal_to_post_s."""
import inspect

import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import scan_events, scan_run


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture(autouse=True)
def _fresh_clock(monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", None)


def _swallowed(tag: str) -> int:
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


# --- quotes_summary ---------------------------------------------------------

TODAY_SOURCES = {"alpaca": 80, "yfinance": 5, "yfinance-fallback": 3,
                 "yfinance-old-print": 1, "none": 3}


def test_none_is_missing_and_every_other_key_is_a_source():
    out = scan_events.quotes_summary(TODAY_SOURCES)
    assert out == {"by_source": {"alpaca": 80, "yfinance": 5, "yfinance-fallback": 3,
                                 "yfinance-old-print": 1},
                   "age_s_p50": None, "age_s_p95": None, "age_s_max": None, "missing": 3}


def test_v260_cache_and_stale_count_as_priced_not_missing():
    """v260 B2 adds `cache` and `stale` to the price-source keys; they are priced
    quotes. Unknown keys are sources too, so this holds before and after v260."""
    out = scan_events.quotes_summary({"alpaca": 10, "cache": 70, "stale": 4, "none": 2})
    assert out["by_source"] == {"alpaca": 10, "cache": 70, "stale": 4}
    assert out["missing"] == 2


def test_an_unknown_source_key_is_kept_as_a_source():
    out = scan_events.quotes_summary({"some-new-feed": 6})
    assert out["by_source"] == {"some-new-feed": 6} and out["missing"] == 0


def test_empty_sources_mean_nothing_priced_and_nothing_missing():
    out = scan_events.quotes_summary({})
    assert out["by_source"] == {} and out["missing"] == 0


def test_counts_are_ints_and_a_non_numeric_count_is_skipped():
    out = scan_events.quotes_summary({"alpaca": 4.0, "yfinance": "n/a", "none": "2"})
    assert out["by_source"] == {"alpaca": 4} and out["missing"] == 2
    assert type(out["by_source"]["alpaca"]) is int


def test_ages_give_p50_p95_and_max():
    out = scan_events.quotes_summary({"alpaca": 4}, ages_s=[1.0, 2.0, 3.0, 4.0])
    assert (out["age_s_p50"], out["age_s_p95"], out["age_s_max"]) == (2.5, 3.85, 4.0)


def test_emit_quotes_summary_writes_one_complete_event(emitted):
    scan_events.emit_quotes_summary(TODAY_SOURCES)
    [(name, fields)] = emitted
    assert name == "quotes.summary"
    assert fields["missing"] == 3 and fields["age_s_max"] is None


def test_a_broken_sources_value_is_swallowed_not_raised(emitted):
    before = _swallowed("infra.scan_events.quotes_summary")
    scan_events.emit_quotes_summary(None)          # not a mapping
    assert emitted == []
    assert _swallowed("infra.scan_events.quotes_summary") == before + 1


def test_a_catalogue_violation_still_raises(monkeypatch):
    def strict_fail(name, **fields):
        raise events.EventCatalogueError("event 'quotes.summary' missing: missing")
    monkeypatch.setattr(events, "emit", strict_fail)
    with pytest.raises(events.EventCatalogueError):
        scan_events.emit_quotes_summary({"alpaca": 1})


# --- scan.finished ------------------------------------------------------------

SCAN_STATS = {"duration_s": 61.2, "tickers": 92, "errors": 1, "alerts": 3, "signals": 9,
              "phases_s": {"crawl": 20.1, "live_prices": 1.4, "analysis": 35.0, "finalize": 0.3},
              "price_sources": {"alpaca": 90}, "data_sources": {"alpaca": 91}}


def test_scan_finished_carries_the_five_catalogue_fields_only(emitted):
    scan_events.emit_scan_finished(SCAN_STATS)
    [(name, fields)] = emitted
    assert name == "scan.finished"
    assert fields == {"duration_s": 61.2, "tickers": 92, "errors": 1, "alerts": 3,
                      "phases_s": {"crawl": 20.1, "live_prices": 1.4, "analysis": 35.0,
                                   "finalize": 0.3}}


def test_scan_finished_copies_the_phase_dict(emitted):
    stats = {**SCAN_STATS, "phases_s": dict(SCAN_STATS["phases_s"])}
    scan_events.emit_scan_finished(stats)
    stats["phases_s"]["crawl"] = 999.0
    assert emitted[0][1]["phases_s"]["crawl"] == 20.1


def test_scan_stats_missing_a_key_are_swallowed(emitted):
    before = _swallowed("infra.scan_events.scan_finished")
    scan_events.emit_scan_finished({"duration_s": 1.0})
    assert emitted == []
    assert _swallowed("infra.scan_events.scan_finished") == before + 1


# --- scan-start clock ---------------------------------------------------------

def test_no_scan_yet_means_no_elapsed_time():
    assert scan_events.seconds_since_scan_start(now=1000.0) is None


def test_elapsed_time_since_the_last_mark():
    scan_events.mark_scan_started(now=1000.0)
    assert scan_events.seconds_since_scan_start(now=1061.25) == 61.25
    scan_events.mark_scan_started(now=2000.0)
    assert scan_events.seconds_since_scan_start(now=2000.5) == 0.5


def test_a_clock_step_backwards_reads_zero_not_negative():
    scan_events.mark_scan_started(now=1000.0)
    assert scan_events.seconds_since_scan_start(now=990.0) == 0.0


def test_the_default_clock_is_wall_time(monkeypatch):
    monkeypatch.setattr(scan_events.time, "time", lambda: 500.0)
    scan_events.mark_scan_started()
    monkeypatch.setattr(scan_events.time, "time", lambda: 503.0)
    assert scan_events.seconds_since_scan_start() == 3.0


# --- wiring (source check, the pattern of test_provider_health.py:160) --------

def test_the_scan_marks_its_start_emits_quotes_and_scan_finished():
    source = inspect.getsource(scan_run._sync_run_scan)
    reset = source.index("fetch.reset_fetch_stats()")
    mark = source.index("scan_events.mark_scan_started()")
    live = source.index('_finish_phase("live_prices")')
    quotes = source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
    row = source.index("telemetry.log_scan_telemetry(scan_stats)")
    finished = source.index("scan_events.emit_scan_finished(scan_stats, extra=_render_extras())")
    assert reset < mark < live < quotes < row < finished
