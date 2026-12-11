"""v271 § 3: the near-close warning measures at the price the scan used, not the frame close."""
import math

import pandas as pd
import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze
from tests.helpers import make_ohlcv

TRADE = {"id": "t1", "ticker": "AAPL", "stop_loss": 90.0, "take_profit": 120.0, "near_close_alerted": False}


class _Log:
    def __init__(self, trades):
        self.trades, self.marks, self.updates = trades, [], []

    def get_trades(self, status=None, limit=None):
        return [dict(t) for t in self.trades]

    def mark_near_close(self, trade_id, flag):
        self.marks.append((trade_id, flag))

    def update_open_trades(self, ticker, df, live_price=None):
        self.updates.append(live_price)
        return []


@pytest.fixture
def log_(monkeypatch):
    monkeypatch.setattr(config, "NEAR_CLOSE_ALERTS_ENABLED", True)
    monkeypatch.setattr(config, "NEAR_CLOSE_THRESHOLD_PCT", 2.0)
    fake = _Log([TRADE])
    monkeypatch.setattr(analyze, "trade_log", fake)
    return fake


def _df(close=100.0):
    return make_ohlcv([close] * 30)


def test_no_price_is_todays_frame_close(log_):   # (e) part 1
    assert analyze._check_near_close("AAPL", _df()) == []          # 10% from the stop
    assert log_.marks == []


def test_the_live_price_fires_the_warning(log_):   # (e) part 2
    out = analyze._check_near_close("AAPL", _df(), 91.0)          # 1.1% from the stop
    assert len(out) == 1
    assert out[0]["current_price"] == 91.0 and out[0]["near_which"] == "stop-loss"
    assert log_.marks == [("t1", True)]


@pytest.mark.parametrize("bad", [math.nan, 0.0, -1.0])
def test_a_bad_price_falls_back_to_the_close(log_, bad):
    assert analyze._check_near_close("AAPL", _df(), bad) == []


def test_live_monitor_scan_passes_the_scan_price(log_, monkeypatch):
    seen = []
    monkeypatch.setattr(analyze, "_check_near_close", lambda t, d, current_price=None: seen.append(current_price) or [])
    analyze._live_monitor_scan("AAPL", _df(), 91.0)
    assert seen == [91.0] and log_.updates == [91.0]


@pytest.mark.parametrize("live, expected", [(91.0, 91.0), (None, 100.0), (0.0, 100.0)])
def test_monitor_open_only_passes_its_price(log_, monkeypatch, live, expected):
    seen = []
    monkeypatch.setattr(analyze, "_check_near_close", lambda t, d, current_price=None: seen.append(current_price) or [])
    analyze.monitor_open_only("AAPL", _df(), live)
    assert seen == [expected]
