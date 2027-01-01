"""v273: the per-stage timing line of an early alert."""
import logging
import re
from types import SimpleNamespace

from swingbot.core.scanning import alert_timing, requote
from swingbot.core.tracking import performance


def _item(analysed_at=100.0, **timing):
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAPL"), analysed_at=analysed_at)
    if timing:
        item.timing = timing
    return item


def test_each_stage_is_the_time_since_the_one_before():
    item = _item(picked=101.0, requoted=103.5, gated=104.0, planned=110.0, logged=112.0)
    assert alert_timing.summary(item, 127.0) == (
        "picked=1.0s requoted=2.5s gated=0.5s planned=6.0s logged=2.0s queued=15.0s total=27.0s")


def test_a_missing_stage_folds_into_the_next_one():
    item = _item(picked=101.0, logged=112.0)
    assert alert_timing.summary(item, 113.0) == "picked=1.0s logged=11.0s queued=1.0s total=13.0s"


def test_without_an_analysis_stamp_the_first_stage_starts_the_clock():
    item = _item(analysed_at=None, picked=101.0, logged=104.0)
    assert alert_timing.summary(item, 105.0) == "logged=3.0s queued=1.0s total=4.0s"


def test_an_item_with_no_stamps_at_all_has_no_summary():
    assert alert_timing.summary(_item(analysed_at=None), 5.0) is None


def test_stamp_records_the_wall_clock(monkeypatch):
    monkeypatch.setattr(alert_timing.time, "time", lambda: 42.0)
    item = _item()
    alert_timing.stamp(item, "picked")
    alert_timing.stamp(item, "logged")
    assert item.timing == {"picked": 42.0, "logged": 42.0}


def test_log_queued_writes_one_line(caplog, monkeypatch):
    monkeypatch.setattr(alert_timing.time, "time", lambda: 102.0)
    with caplog.at_level(logging.INFO, logger=alert_timing.log.name):
        alert_timing.log_queued(_item(picked=101.0))
    assert [r.getMessage() for r in caplog.records] == [
        "early timing AAPL: picked=1.0s queued=1.0s total=2.0s"]


def test_log_queued_is_silent_without_stamps(caplog):
    with caplog.at_level(logging.INFO, logger=alert_timing.log.name):
        alert_timing.log_queued(_item(analysed_at=None))
    assert caplog.records == []


def test_the_quote_fetch_and_the_trendline_fit_are_their_own_stages():
    item = _item(picked=101.0, quoted=104.0, requoted=104.5, gated=105.0, fitted=107.0,
                 planned=107.5, logged=112.0)
    assert alert_timing.summary(item, 113.0) == (
        "picked=1.0s quoted=3.0s requoted=0.5s gated=0.5s fitted=2.0s planned=0.5s "
        "logged=4.5s queued=1.0s total=13.0s")


def test_the_requote_stamps_quoted_between_the_fetch_and_the_rebuild():
    rq = requote.Requote([], quote_fn=lambda tickers: {}, now_fn=lambda: None)
    item = _item()
    item.plan = SimpleNamespace(entry=1.0)
    seen = []

    def rebuild(it, price):
        seen.append("quoted" in getattr(it, "timing", {}))
        return SimpleNamespace(kept=False, price=price)

    rq._refetch_if_stale = lambda ticker: None
    rq._price = lambda it, ticker, now: None
    rq._rebuild(item, rebuild)
    assert seen == [True]


def test_log_trade_logs_where_its_own_time_went(caplog, monkeypatch):
    log_ = performance.TradeLog.__new__(performance.TradeLog)
    monkeypatch.setattr(performance, "_paper_sizing", lambda *a: None)
    monkeypatch.setattr(log_, "_shadow_sizing", lambda strategy: None, raising=False)
    monkeypatch.setattr(log_, "_db_upsert", lambda record: None, raising=False)
    with caplog.at_level(logging.INFO, logger=performance.log.name):
        log_.log_trade("AAPL", "RSI", "4w", "bullish", 3, "High", 10.0, 9.0, 12.0)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("log_trade timing")]
    assert len(lines) == 1
    assert re.fullmatch(r"log_trade timing AAPL: sizing=\d+\.\ds shadow=\d+\.\ds write=\d+\.\ds", lines[0])
