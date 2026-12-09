"""v261: one provider.call per yfinance download, ratelimit.hit when yfinance
recorded a rate limit (spec, Catalogue)."""
import pandas as pd
import pytest
import yfinance

from swingbot import config
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata import yf_safe

_LIMITED = "YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')"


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
def _plain(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(yfinance.shared, "_ERRORS", {})  # restored after the test
    yield
    yf_safe.set_default_lock_timeout(None)


def _frame():
    return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex(["2026-12-02"]))


def _fake(monkeypatch, result=None, exc=None, errors=None):
    def download(*args, **kwargs):
        if errors is not None:
            yfinance.shared._ERRORS = dict(errors)  # yfinance replaces the dict per call
        if exc is not None:
            raise exc
        return result
    monkeypatch.setattr("yfinance.download", download)


def test_a_bars_download_emits_one_ok_call(emitted, monkeypatch):
    _fake(monkeypatch, result=_frame(), errors={})

    yf_safe.download(tickers=["AAPL", "MSFT"], period="1y", interval="1d")

    [(name, call)] = emitted
    assert name == "provider.call"
    assert {k: call[k] for k in ("provider", "kind", "symbols", "outcome", "http_status")} == {
        "provider": "yfinance", "kind": "bars", "symbols": 2, "outcome": "ok", "http_status": None}
    assert call["latency_ms"] >= 0


@pytest.mark.parametrize("tickers, expected", [
    ("AAPL MSFT NVDA", 3), ("AAPL,MSFT", 2), ("AAPL", 1), (("AAPL",), 1)])
def test_a_positional_ticker_argument_is_counted(emitted, monkeypatch, tickers, expected):
    _fake(monkeypatch, result=_frame())

    yf_safe.download(tickers, period="5d")

    assert emitted[0][1]["symbols"] == expected


@pytest.mark.parametrize("interval, kind", [
    ("1h", "intraday"), ("15m", "intraday"), ("1d", "bars"), ("1wk", "bars"), ("1mo", "bars")])
def test_the_interval_decides_the_kind(emitted, monkeypatch, interval, kind):
    _fake(monkeypatch, result=_frame())

    yf_safe.download(tickers="AAPL", period="5d", interval=interval)

    assert emitted[0][1]["kind"] == kind


@pytest.mark.parametrize("result", [pd.DataFrame(), None])
def test_no_rows_is_outcome_empty(emitted, monkeypatch, result):
    _fake(monkeypatch, result=result, errors={})

    yf_safe.download(tickers="AAPL", period="5d")

    assert [f["outcome"] for _, f in emitted] == ["empty"]


def test_a_recorded_rate_limit_is_ratelimited_plus_one_hit(emitted, monkeypatch):
    _fake(monkeypatch, result=pd.DataFrame(), errors={"AAPL": _LIMITED})

    yf_safe.download(tickers=["AAPL", "MSFT"], period="5d")

    [(first, call), (second, hit)] = emitted
    assert (first, call["outcome"], call["symbols"]) == ("provider.call", "ratelimited", 2)
    assert (second, hit) == ("ratelimit.hit", {
        "service": "yfinance", "endpoint": "download", "retry_after_s": None})


def test_a_stale_rate_limit_from_an_earlier_call_is_ignored(emitted, monkeypatch):
    monkeypatch.setattr(yfinance.shared, "_ERRORS", {"AAPL": _LIMITED})
    _fake(monkeypatch, result=_frame())  # never replaces _ERRORS

    yf_safe.download(tickers="AAPL", period="5d")

    assert [(n, f["outcome"]) for n, f in emitted] == [("provider.call", "ok")]


def test_a_raising_download_emits_error_and_still_raises(emitted, monkeypatch):
    _fake(monkeypatch, exc=RuntimeError("socket closed"))

    with pytest.raises(RuntimeError, match="socket closed"):
        yf_safe.download(tickers="AAPL", period="5d")

    assert [f["outcome"] for _, f in emitted] == ["error"]
    assert yf_safe._DOWNLOAD_LOCK.acquire(blocking=False)
    yf_safe._DOWNLOAD_LOCK.release()


def test_a_busy_lock_sends_nothing_and_emits_nothing(emitted, monkeypatch):
    _fake(monkeypatch, result=_frame())
    yf_safe._DOWNLOAD_LOCK.acquire()
    try:
        with pytest.raises(yf_safe.DownloadBusy):
            yf_safe.download(tickers="AAPL", period="5d", lock_timeout=0.01)
    finally:
        yf_safe._DOWNLOAD_LOCK.release()

    assert emitted == []


def test_the_frame_is_returned_unchanged(emitted, monkeypatch):
    frame = _frame()
    _fake(monkeypatch, result=frame)

    assert yf_safe.download(tickers="AAPL", period="5d") is frame
