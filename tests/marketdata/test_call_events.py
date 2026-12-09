"""v261: the provider.call / ratelimit.hit helpers (spec, Catalogue)."""
from types import SimpleNamespace

import pandas as pd
import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.providers.alpaca_provider import AlpacaMiss


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


class _HTTPError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = SimpleNamespace(headers=headers or {})


def _wrapped(cause, outer=AlpacaMiss):
    exc = outer(str(cause))
    exc.__cause__ = cause
    return exc


class _Status(Exception):
    status = 503


class _Boolish(Exception):
    status_code = True


class _YFRateLimitError(Exception):
    pass


class _ReadTimeout(Exception):
    pass


@pytest.mark.parametrize("exc, expected", [
    (None, None),
    (_HTTPError(429), 429),
    (_Status("down"), 503),
    (_wrapped(_HTTPError(500)), 500),
    (ValueError("plain"), None),
    (_Boolish("odd"), None),
])
def test_http_status(exc, expected):
    assert call_events.http_status(exc) == expected


@pytest.mark.parametrize("exc, expected", [
    (_wrapped(_HTTPError(429, {"Retry-After": "2"})), 2.0),
    (_HTTPError(429, {"Retry-After": "1.5"}), 1.5),
    (_HTTPError(429, {"Retry-After": "Wed, 02 Dec 2026 15:00:00 GMT"}), None),
    (_HTTPError(429), None),
    (ValueError("no response"), None),
    (None, None),
])
def test_retry_after(exc, expected):
    assert call_events.retry_after(exc) == expected


@pytest.mark.parametrize("exc, result, late, expected", [
    (None, {"AAPL": 1.0}, False, "ok"),
    (None, pd.DataFrame({"Close": [1.0]}), False, "ok"),
    (None, ({"AAPL": 1.0}, set()), False, "ok"),
    (None, None, False, "empty"),
    (None, {}, False, "empty"),
    (None, pd.DataFrame(), False, "empty"),
    (None, ({}, {"MSFT"}), False, "empty"),
    (None, {"AAPL": 1.0}, True, "timeout"),
    (TimeoutError("deadline"), None, False, "timeout"),
    (_wrapped(_ReadTimeout("read")), None, False, "timeout"),
    (AlpacaMiss("boom"), None, False, "error"),
    (AlpacaMiss("boom"), None, True, "timeout"),
    (_wrapped(_HTTPError(429)), None, False, "ratelimited"),
    (_wrapped(_HTTPError(429)), None, True, "ratelimited"),
    (_YFRateLimitError("Too Many Requests"), None, False, "ratelimited"),
    (_wrapped(_HTTPError(500)), None, False, "error"),
])
def test_outcome_of(exc, result, late, expected):
    assert call_events.outcome_of(exc, result, late=late) == expected
    assert expected in event_catalogue.CALL_OUTCOMES


def test_emit_call_measures_latency_from_started(emitted, monkeypatch):
    monkeypatch.setattr(call_events.time, "monotonic", lambda: 100.25)

    call_events.emit_call("alpaca", "quotes", 3, 100.0, "ok", None)

    assert emitted == [("provider.call", {
        "provider": "alpaca", "kind": "quotes", "symbols": 3,
        "latency_ms": 250.0, "outcome": "ok", "http_status": None})]


def test_emit_ratelimit_keeps_a_missing_retry_after_as_null(emitted):
    call_events.emit_ratelimit("yfinance", "download", None)

    assert emitted == [("ratelimit.hit", {
        "service": "yfinance", "endpoint": "download", "retry_after_s": None})]
