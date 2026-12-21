"""v261: the fixed event catalogue (spec § Catalogue)."""
import pytest

from swingbot.core.infra import event_catalogue as cat

SPEC = {
    "scan.finished": {"duration_s", "tickers", "phases_s", "alerts", "errors"},
    "provider.call": {"provider", "kind", "symbols", "latency_ms", "outcome", "http_status"},
    "quotes.summary": {"by_source", "age_s_p50", "age_s_p95", "age_s_max", "missing"},
    "ratelimit.hit": {"service", "endpoint", "retry_after_s"},
    "budget.failed_open": {"operation", "reason"},
    "alert.posted": {"ticker", "horizon", "direction", "signal_to_post_s", "scan_start_to_post_s",
                     "render_queue_s", "render_s", "render_pickle_s", "embed_s",
                     "simple_to_full_s", "clamped"},                    # v273 stage fields
    "alert.simple_posted": {"ticker", "horizon", "direction", "simple_signal_to_post_s",
                            "clamped"},                                  # v273
    "exit.detected": {"ticker", "kind", "touch_to_detect_s", "source"},
    "alert.suppressed": {"ticker", "by_ticker", "score", "by_score"},     # v263
    "stream.down": {"reason", "symbols"},                                 # v263
    "stream.up": {"down_s", "symbols"},                                   # v263
    "refresher.job": {"job", "duration_s", "outcome", "items"},
    "backup.job": {"job", "duration_s", "outcome"},
    "error": {"logger", "exc_type", "message"},
}

def test_the_catalogue_is_exactly_the_spec_table():
    assert {name: set(req) for name, req in cat.CATALOGUE.items()} == SPEC
    assert all(isinstance(req, frozenset) for req in cat.CATALOGUE.values())

def test_the_catalogue_is_read_only():
    with pytest.raises(TypeError):
        cat.CATALOGUE["new.event"] = frozenset()

def test_enum_values_match_the_spec():
    assert cat.PROVIDER_KINDS == ("bars", "quotes", "intraday", "fundamentals")
    assert cat.CALL_OUTCOMES == ("ok", "empty", "error", "timeout", "ratelimited")
    assert cat.RATELIMIT_SERVICES == ("alpaca", "yfinance", "discord")
    assert cat.EXIT_KINDS == ("stop", "target", "time")
    assert cat.EXIT_SOURCES == ("poll", "stream")

def test_a_complete_event_has_no_problem_even_with_extras_and_nulls():
    fields = {"provider": "alpaca", "kind": "bars", "symbols": 3, "latency_ms": 12.5,
              "outcome": "ok", "http_status": None, "extra": 1}
    assert cat.problem("provider.call", fields) is None

def test_an_unknown_name_is_a_problem():
    assert cat.problem("scan.started", {}) == "unknown event 'scan.started'"

def test_missing_fields_are_listed_sorted():
    assert cat.problem("backup.job", {"job": "pitr"}) == "event 'backup.job' missing: duration_s, outcome"
