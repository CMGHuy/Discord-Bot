"""The fixed v261 event catalogue: names and required fields.

The names and required fields are fixed by the v261 spec; a later spec fills
values, never renames. v273 added the alert.posted stage fields and
alert.simple_posted (the simple-first post). Stdlib only, no ``swingbot`` import.
"""
from types import MappingProxyType

CATALOGUE = MappingProxyType({
    "scan.finished": frozenset({"duration_s", "tickers", "phases_s", "alerts", "errors"}),
    "provider.call": frozenset({"provider", "kind", "symbols", "latency_ms", "outcome", "http_status"}),
    "quotes.summary": frozenset({"by_source", "age_s_p50", "age_s_p95", "age_s_max", "missing"}),
    "ratelimit.hit": frozenset({"service", "endpoint", "retry_after_s"}),
    "budget.failed_open": frozenset({"operation", "reason"}),
    "alert.posted": frozenset({"ticker", "horizon", "direction", "signal_to_post_s",
                               "scan_start_to_post_s",
                               # v273: per-stage timings (monotonic, one process) and the clamp flag
                               "render_queue_s", "render_s", "render_pickle_s", "embed_s",
                               "simple_to_full_s", "clamped"}),
    "alert.simple_posted": frozenset({"ticker", "horizon", "direction",
                                      "simple_signal_to_post_s", "clamped"}),   # v273
    "exit.detected": frozenset({"ticker", "kind", "touch_to_detect_s", "source"}),
    "alert.suppressed": frozenset({"ticker", "by_ticker", "score", "by_score"}),
    "stream.down": frozenset({"reason", "symbols"}),
    "stream.up": frozenset({"down_s", "symbols"}),
    "refresher.job": frozenset({"job", "duration_s", "outcome", "items"}),
    "backup.job": frozenset({"job", "duration_s", "outcome"}),
    "error": frozenset({"logger", "exc_type", "message"}),
})

# Exported for emit sites; ``problem`` does not check values.
PROVIDER_KINDS = ("bars", "quotes", "intraday", "fundamentals")
CALL_OUTCOMES = ("ok", "empty", "error", "timeout", "ratelimited")
RATELIMIT_SERVICES = ("alpaca", "yfinance", "discord")
EXIT_KINDS = ("stop", "target", "time")
EXIT_SOURCES = ("poll", "stream")


def problem(name: str, fields) -> str | None:
    """None when `name` is known and every required key is present (None values count)."""
    required = CATALOGUE.get(name)
    if required is None:
        return f"unknown event '{name}'"
    missing = sorted(required - set(fields))
    if missing:
        return f"event '{name}' missing: {', '.join(missing)}"
    return None
