"""v261: one provider.call per Alpaca network call, from the router's
worker-side _timed_call (index Handoff)."""
import time

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.infra import event_catalogue, events
from swingbot.core.infra.logsetup import scan_context, scan_id_var
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.alpaca_provider import AlpacaAuthError, AlpacaMiss


def _df():
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-02"]))


class _HTTPError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = type("R", (), {"headers": headers or {}})()


def _wrapped(outer, cause):
    exc = outer(str(cause))
    exc.__cause__ = cause
    return exc


class FakeProvider:
    def __init__(self, prices=None, exc=None, sleep=0.0, fail_first=0):
        self.prices, self.exc, self.sleep, self.fail_first = prices or {}, exc, sleep, fail_first
        self.calls = 0

    def _maybe_fail(self):
        self.calls += 1
        time.sleep(self.sleep)
        if self.exc is not None and self.calls <= (self.fail_first or self.calls):
            raise self.exc

    def latest_prices(self, tickers, max_age):
        self._maybe_fail()
        return {t: p for t, p in self.prices.items() if t in tickers}

    def daily_bars(self, tickers, period):
        self._maybe_fail()
        return {t: _df() for t in tickers}

    def intraday_bars(self, ticker, interval):
        self._maybe_fail()
        return _df()


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", True)
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "k")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "s")
    monkeypatch.setattr(config, "ALPACA_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(config, "ALPACA_BARS_TIMEOUT_SECONDS", 2.0)
    monkeypatch.setattr(config, "ALPACA_BREAKER_FAILURES", 5)
    monkeypatch.setattr(config, "ALPACA_BREAKER_COOLDOWN_SECONDS", 60)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    router.reset()
    yield
    router.reset()


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields, scan_id at emit time) per emit; catalogue-checked."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields, scan_id_var.get()))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _use(monkeypatch, prov):
    monkeypatch.setattr(router, "_provider_factory", lambda *a: prov)


def _calls(seen):
    return [f for name, f, _ in seen if name == "provider.call"]


def _wait_for(seen, n, limit_s=3.0):
    stop = time.monotonic() + limit_s
    while len(seen) < n and time.monotonic() < stop:
        time.sleep(0.02)


def test_a_quote_call_emits_one_ok_event(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0, "MSFT": 410.0}))

    router.latest_prices(["AAPL", "MSFT"], lambda ts: {})

    [call] = _calls(emitted)
    assert {k: call[k] for k in ("provider", "kind", "symbols", "outcome", "http_status")} == {
        "provider": "alpaca", "kind": "quotes", "symbols": 2, "outcome": "ok", "http_status": None}
    assert call["latency_ms"] >= 0


def test_an_empty_answer_is_outcome_empty(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={}))

    router.latest_prices(["AAPL"], lambda ts: {})

    assert [c["outcome"] for c in _calls(emitted)] == ["empty"]


def test_a_429_emits_ratelimited_and_one_ratelimit_hit(enabled, emitted, monkeypatch):
    exc = _wrapped(AlpacaMiss, _HTTPError(429, {"Retry-After": "2"}))
    _use(monkeypatch, FakeProvider(exc=exc))

    assert router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0}) == {"AAPL": 1.0}

    [(first, call, _), (second, hit, _)] = emitted
    assert first == "provider.call"
    assert (call["outcome"], call["http_status"]) == ("ratelimited", 429)
    assert (second, hit) == ("ratelimit.hit", {
        "service": "alpaca", "endpoint": "latest_prices", "retry_after_s": 2.0})


def test_an_auth_error_is_outcome_error_with_its_status(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=_wrapped(AlpacaAuthError, _HTTPError(401))))

    router.latest_prices(["AAPL"], lambda ts: {})

    assert [(c["outcome"], c["http_status"]) for c in _calls(emitted)] == [("error", 401)]


def test_a_call_past_its_deadline_is_recorded_late_as_timeout(enabled, emitted, monkeypatch):
    monkeypatch.setattr(config, "ALPACA_TIMEOUT_SECONDS", 0.1)
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}, sleep=0.4))

    router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0})
    _wait_for(emitted, 1)

    [call] = _calls(emitted)
    assert call["outcome"] == "timeout"
    assert call["latency_ms"] >= 300  # slept 0.4 s; Windows timer slack


def test_each_bars_batch_is_one_event(enabled, emitted, monkeypatch):
    monkeypatch.setattr(router, "symbols_per_request", lambda period: 2)
    _use(monkeypatch, FakeProvider())

    router.daily_bars(["AAPL", "MSFT", "NVDA"], "1y", lambda ts, period: {})

    calls = _calls(emitted)
    assert sorted(c["symbols"] for c in calls) == [1, 2]
    assert {(c["kind"], c["outcome"]) for c in calls} == {("bars", "ok")}


def test_a_retried_batch_emits_once_per_attempt(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=AlpacaMiss("flaky"), fail_first=1))

    router.daily_bars(["AAPL"], "1y", lambda ts, period: {})

    assert sorted(c["outcome"] for c in _calls(emitted)) == ["error", "ok"]


def test_intraday_is_its_own_kind(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider())

    router.intraday_bars("AAPL", "1h", lambda t, iv: None)

    assert [(c["kind"], c["symbols"], c["outcome"]) for c in _calls(emitted)] == [
        ("intraday", 1, "ok")]


def test_a_batch_without_a_token_emits_nothing(enabled, emitted, monkeypatch):
    monkeypatch.setattr(router, "_take_token", lambda: False)
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}))

    router.latest_prices(["AAPL"], lambda ts: {"AAPL": 1.0})

    assert emitted == []


def test_the_worker_event_carries_the_callers_scan_id(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(prices={"AAPL": 190.0}))

    with scan_context("scan-router"):
        router.latest_prices(["AAPL"], lambda ts: {})

    assert [sid for name, _, sid in emitted if name == "provider.call"] == ["scan-router"]


def test_results_and_fallback_are_unchanged(enabled, emitted, monkeypatch):
    _use(monkeypatch, FakeProvider(exc=AlpacaMiss("boom")))

    out = router.latest_prices(["AAPL"], lambda ts: {"AAPL": 5.0})

    assert out == {"AAPL": 5.0}
    assert router.stats()["failures"] == 1
