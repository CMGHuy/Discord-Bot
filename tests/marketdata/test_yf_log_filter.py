"""v260 B5: the yfinance logger drops exactly two noise shapes (a missing-price
'possibly delisted' line and the newline-led failed-downloads header); every
other yfinance record passes; a fallback miss is one INFO line of ours."""
import logging

import pandas as pd
import pytest

from swingbot.core.marketdata import data, yf_safe
from swingbot.core.marketdata.yf_log_filter import YfNoiseFilter, install_yf_noise_filter

YF = logging.getLogger("yfinance")


def _record(msg, *args, level=logging.ERROR):
    return logging.LogRecord("yfinance", level, __file__, 1, msg, args, None)


@pytest.mark.parametrize("msg,args", [
    ("$AAPL: possibly delisted; no price data found  (period=1d)", ()),
    ("['AAPL', 'MSFT']: possibly delisted; no price data found  (period=1d)", ()),
    ("\n%.f Failed download%s:", (1, "")),
    ("\n%.f Failed download%s:", (2, "s")),
])
def test_the_two_noise_shapes_are_dropped(msg, args):
    assert YfNoiseFilter().filter(_record(msg, *args)) is False


@pytest.mark.parametrize("msg", [
    "['AAPL']: YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')",
    "1 Failed download:",                       # no leading newline: not the summary shape
    "AAPL: No timezone found, symbol may be delisted",
    "",
])
def test_every_other_yfinance_record_passes(msg):
    assert YfNoiseFilter().filter(_record(msg)) is True


def test_a_record_whose_args_do_not_format_passes():
    assert YfNoiseFilter().filter(_record("%d tickers", "not-a-number")) is True


def test_install_is_idempotent_and_on_the_yfinance_logger():
    install_yf_noise_filter()
    install_yf_noise_filter()
    assert sum(isinstance(f, YfNoiseFilter) for f in YF.filters) == 1


def test_importing_yf_safe_installs_the_filter():
    assert yf_safe is not None
    assert any(isinstance(f, YfNoiseFilter) for f in YF.filters)


def test_a_filtered_line_never_reaches_a_handler(caplog):
    with caplog.at_level(logging.DEBUG):
        YF.error("$AAPL: possibly delisted; no price data found  (period=1d)")
        YF.error("['AAPL']: YFRateLimitError('Too Many Requests.')")
    assert [r.getMessage() for r in caplog.records if r.name == "yfinance"] == [
        "['AAPL']: YFRateLimitError('Too Many Requests.')"]


def test_a_fallback_miss_is_one_info_line_of_ours_and_nothing_at_error(monkeypatch, caplog):
    def noisy_download(tickers, **kwargs):
        YF.error("$AAPL: possibly delisted; no price data found  (period=1d)")
        YF.error("\n%.f Failed download%s:" % (1, ""))
        YF.error("['AAPL']: possibly delisted; no price data found  (period=1d)")
        return pd.DataFrame()
    monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: True)
    monkeypatch.setattr(yf_safe, "download", noisy_download)
    with caplog.at_level(logging.DEBUG):
        assert data._yf_download_quotes(["AAPL"]) == {}
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    ours = [r for r in caplog.records if r.name == data.log.name]
    assert [(r.levelno, r.getMessage()) for r in ours] == [
        (logging.INFO, "yfinance fallback: no 1m data for AAPL (1d, session=open)")]
