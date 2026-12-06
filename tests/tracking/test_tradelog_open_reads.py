"""The open-trade paths read only open rows (v245 follow-up).

One full read of the trades table cost 0.96 s on production (1616 rows, 11
open), paid once per ticker in every scan and twice per open ticker in the
60 s monitor. Nothing in those paths looks at a closed trade.
"""
import pytest

from swingbot import config
from swingbot.core.infra import read_memo
from swingbot.core.tracking import performance
from swingbot.core.tracking.performance import TradeLog
from tests.conftest import make_ohlcv


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "NEAR_TP_TIMEOUT_ENABLED", True)
    return TradeLog()


def _trade(log, ticker="AAPL", **over):
    kwargs = dict(ticker=ticker, strategy="RSI", horizon_key="4w",
                  direction="bullish", confidence_level=4,
                  confidence_label="Strong", entry=100.0,
                  stop_loss=95.0, take_profit=110.0)
    kwargs.update(over)
    return log.log_trade(**kwargs)


def _book(log):
    """One closed AAPL trade, one open AAPL trade, one open MSFT trade."""
    closed = _trade(log, strategy="MACD")
    log.close_if_live_price_hit("AAPL", 112.0)
    aapl = _trade(log)
    msft = _trade(log, ticker="MSFT")
    return closed, aapl, msft


def _forbid_full_read(monkeypatch):
    def boom():
        raise AssertionError("read the whole trades table")

    monkeypatch.setattr(performance, "_load_trade_records", boom)


@pytest.mark.parametrize("call", [
    lambda log: log.close_if_live_price_hit("AAPL", 101.0),
    lambda log: log.check_near_tp_timeout("AAPL", 101.0),
    lambda log: log.update_open_trades("AAPL", make_ohlcv([100.0, 101.0]), live_price=101.0),
    lambda log: log.update_open_trades("TSLA", make_ohlcv([100.0, 101.0])),
], ids=["live_price_hit", "near_tp", "scan_update", "scan_update_no_open_trade"])
def test_a_check_that_closes_nothing_never_reads_closed_trades(log, monkeypatch, call):
    _book(log)
    _forbid_full_read(monkeypatch)

    assert call(log) == []


def test_open_listing_never_reads_closed_trades(log, monkeypatch):
    _, aapl, msft = _book(log)
    _forbid_full_read(monkeypatch)

    assert {t["id"] for t in log.get_trades(status="open", limit=200)} == {aapl, msft}


def test_open_trade_lookups_never_read_closed_trades(log, monkeypatch):
    _, aapl, _ = _book(log)
    planned = _trade(log, ticker="NVDA", plan_id="p-1")
    _forbid_full_read(monkeypatch)

    assert log._open_trade_by_id(aapl)["ticker"] == "AAPL"
    assert log._open_trade_for_plan("p-1")["id"] == planned
    assert log._open_trade_for_plan("p-none") is None


@pytest.mark.parametrize("kwargs", [
    {}, {"ticker": "aapl"}, {"ticker": "TSLA"}, {"ledger": "main"},
    {"ledger": "weak"}, {"sort_by": "confidence"}, {"limit": 1},
])
def test_open_listing_matches_filtering_the_whole_table(log, kwargs):
    _book(log)
    everything = log.get_trades(limit=None, **{k: v for k, v in kwargs.items() if k != "limit"})
    expected = [t for t in everything if t["status"] == "open"]

    got = log.get_trades(status="open", **{"limit": None, **kwargs})

    assert got == expected[:kwargs.get("limit")]


def test_one_tickers_close_leaves_other_open_and_closed_trades_alone(log):
    closed, aapl, msft = _book(log)

    out = log.close_if_live_price_hit("AAPL", 88.0)

    assert [t["id"] for t in out] == [aapl]
    assert log.get_trade_by_id(msft)["status"] == "open"
    assert log.get_trade_by_id(closed)["status"] == "win"


def test_an_admin_read_scope_filters_its_one_memoised_read(log, monkeypatch):
    _, aapl, msft = _book(log)
    with read_memo.scope():
        log.get_trades(limit=None)

        def boom(ticker=None):
            raise AssertionError("second query inside a read scope")

        monkeypatch.setattr(performance, "_load_open_trade_records", boom)
        got = {t["id"] for t in log.get_trades(status="open", limit=None)}

    assert got == {aapl, msft}
