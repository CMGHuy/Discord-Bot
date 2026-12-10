"""v262: the trade/plan detail's quote carries the server-rendered freshness label."""
import pytest

from swingbot import config
from swingbot.admin.api_v1 import trades as trades_api

_ISSUED = "2026-10-15T15:42:00+00:00"          # Thursday 11:42 ET
_STALE_AT = "2026-10-15T15:35:00+00:00"        # 7 min before issue


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _plan(**fields):
    base = {"ticker": "AAPL", "issued_at": _ISSUED, "quote_at": _STALE_AT, "quote_kind": "scan",
            "quote_age_s": None, "quote_session": "regular", "price_confirmed": False}
    return {**base, **fields}


def test_a_still_stale_plan_carries_the_age_label():
    stamp = trades_api._quote_stamp(_plan(), None)
    assert stamp == {"at": _STALE_AT, "kind": "scan", "age_s": None, "session": "regular",
                     "confirmed": False, "label": "as of 11:35 ET (17:35 Berlin) · 7 min old"}


def test_a_confirmed_live_price_has_no_label():
    stamp = trades_api._quote_stamp(_plan(quote_kind="trade", price_confirmed=True,
                                          quote_at="2026-10-15T15:41:58+00:00"), None)
    assert stamp["label"] is None


def test_a_delayed_feed_is_labelled():
    stamp = trades_api._quote_stamp(_plan(quote_kind="yf-1m", price_confirmed=True,
                                          quote_at="2026-10-15T15:41:30+00:00"), None)
    assert stamp["label"] == "yfinance, delayed"


def test_closed_session_reads_last_close():
    plan = _plan(issued_at="2026-10-17T16:00:00+00:00", quote_at=None, quote_session="closed")
    assert trades_api._quote_stamp(plan, None)["label"] == "last close, Fri 16 Oct"


def test_the_trade_record_quote_feeds_the_label_with_the_plan_ticker_and_issue():
    trade = {"ticker": "AAPL", "quote": {"at": _STALE_AT, "kind": "scan", "age_s": 1.2,
                                         "session": "regular", "confirmed": False}}
    plan = _plan(quote_at=None, quote_kind="trade", price_confirmed=True)   # the trade's quote wins
    stamp = trades_api._quote_stamp(plan, trade)
    assert stamp["kind"] == "scan" and stamp["age_s"] == 1.2
    assert stamp["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"


def test_futures_use_their_own_clock():
    plan = _plan(ticker="GC=F", quote_at="2026-10-15T15:38:30+00:00")          # 3.5 min
    assert trades_api._quote_stamp(plan, None)["label"] is None
    plan = _plan(ticker="GC=F")                                                  # 7 min
    assert trades_api._quote_stamp(plan, None)["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"


def test_a_legacy_trade_without_an_issue_time_has_no_label():
    trade = {"ticker": "AAPL", "quote": {"at": _STALE_AT, "kind": "scan", "age_s": None,
                                         "session": "regular", "confirmed": False}}
    assert trades_api._quote_stamp(None, trade)["label"] is None


def test_a_trade_with_no_plan_uses_its_own_ticker_and_issue():
    quote = {"at": _STALE_AT, "kind": "scan", "age_s": None, "session": "regular", "confirmed": False}
    trade = {"ticker": "GC=F", "issued_at": _ISSUED, "quote": quote}             # 7 min
    assert trades_api._quote_stamp(None, trade)["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"
    trade = {**trade, "quote": {**quote, "at": "2026-10-15T15:38:30+00:00"}}     # 3.5 min: fresh for futures
    assert trades_api._quote_stamp(None, trade)["label"] is None


def test_pre_v171_rows_still_answer_none():
    assert trades_api._quote_stamp({"ticker": "AAPL"}, None) is None
    assert trades_api._quote_stamp(None, {"ticker": "AAPL"}) is None
    assert trades_api._quote_stamp(None, None) is None
