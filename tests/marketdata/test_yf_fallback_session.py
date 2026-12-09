"""v260 B5: the 1m yfinance fallback is not asked outside the US extended
session; each miss is one INFO line of ours."""
import datetime as dt
import logging

import pandas as pd
import pytest

from swingbot.core.market import session
from swingbot.core.marketdata import data, yf_backoff, yf_safe


@pytest.fixture
def downloads(monkeypatch):
    calls = {"tickers": [], "frame": pd.DataFrame()}

    def fake(tickers, **kwargs):
        calls["tickers"].append(tickers)
        return calls["frame"]
    monkeypatch.setattr(yf_safe, "download", fake)
    return calls


def _gate(monkeypatch, is_open: bool):
    monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: is_open)


def _frame(prices: dict) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-03 15:30", tz="UTC")])
    cols = pd.MultiIndex.from_tuples([(t, "Close") for t in prices])
    return pd.DataFrame([list(prices.values())], index=idx, columns=cols)


def _ours(caplog):
    return [r for r in caplog.records if r.name == data.log.name]


def test_off_session_the_quote_download_is_not_called(monkeypatch, downloads):
    _gate(monkeypatch, False)
    assert data._yf_download_quotes(["AAPL", "MSFT"]) == {}
    assert downloads["tickers"] == []


def test_off_session_the_price_download_is_not_called(monkeypatch, downloads):
    _gate(monkeypatch, False)
    assert data._yf_batch_prices(["AAPL"]) == {}
    assert downloads["tickers"] == []


def test_off_session_quote_details_never_touch_the_backoff(monkeypatch, downloads):
    _gate(monkeypatch, False)
    monkeypatch.setattr(yf_backoff, "partition", lambda t: pytest.fail("backoff read off-session"))
    monkeypatch.setattr(yf_backoff, "record", lambda *a, **k: pytest.fail("backoff write off-session"))
    assert data._yf_quote_details(["AAPL"]) == {}


def test_in_session_the_download_runs(monkeypatch, downloads):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0, "MSFT": 410.0})
    assert data._yf_batch_prices(["AAPL", "MSFT"]) == {"AAPL": 190.0, "MSFT": 410.0}
    assert downloads["tickers"] == ["AAPL MSFT"]


def test_an_off_session_skip_logs_one_info_line(monkeypatch, downloads, caplog):
    _gate(monkeypatch, False)
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._yf_download_quotes(["AAPL", "MSFT"])
    [record] = _ours(caplog)
    assert record.levelno == logging.INFO
    assert record.getMessage() == "yfinance fallback: no 1m data for AAPL, MSFT (1d, session=closed)"


def test_an_in_session_miss_names_only_the_unanswered_tickers(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0})
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        got = data._yf_download_quotes(["AAPL", "MSFT"])
    assert set(got) == {"AAPL"}
    [record] = _ours(caplog)
    assert record.levelno == logging.INFO
    assert record.getMessage() == "yfinance fallback: no 1m data for MSFT (1d, session=open)"


def test_an_empty_in_session_frame_is_one_line_for_every_ticker(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        assert data._yf_batch_prices(["AAPL", "MSFT"]) == {}
    [record] = _ours(caplog)
    assert record.getMessage() == "yfinance fallback: no 1m data for AAPL, MSFT (1d, session=open)"


def test_a_full_answer_logs_nothing(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0})
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._yf_batch_prices(["AAPL"])
    assert _ours(caplog) == []


def test_an_early_close_afternoon_after_17_is_closed_end_to_end(monkeypatch, downloads):
    monkeypatch.setattr(data, "is_extended_session_open", session.is_extended_session_open)
    monkeypatch.setattr(session, "now_et",
                        lambda now=None: dt.datetime(2026, 11, 27, 17, 30, tzinfo=session.US_MARKET_TZ))
    assert data._yf_batch_prices(["AAPL"]) == {}
    assert downloads["tickers"] == []


def test_log_yf_miss_with_no_tickers_is_silent(caplog):
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._log_yf_miss([], "1d", True)
    assert _ours(caplog) == []
