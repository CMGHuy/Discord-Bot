"""v262: quote staleness rules and the label text (pure)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import freshness
from swingbot.core.planning.freshness import (FUTURES_STALE_S, age_text, futures_market_open,
                                              is_spot_or_future, is_stale, label_line,
                                              quote_age_s, quote_time, stale_limit_s)

ET = ZoneInfo("America/New_York")


def _et(y, mo, d, h, mi=0, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=ET).astimezone(timezone.utc)


REG = _et(2026, 10, 15, 11, 0)      # Thursday, regular session
PRE = _et(2026, 10, 15, 8, 0)       # pre-market
AH = _et(2026, 10, 15, 17, 0)       # after-hours
SAT = _et(2026, 10, 17, 12, 0)      # Saturday: equities and futures closed
SUN_EVE = _et(2026, 10, 18, 19, 0)  # Sunday 19:00 ET: equities closed, Globex open


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _q(now, trade_age=None, quote_age=None, symbol="AAPL", source="alpaca-iex"):
    return QuoteDetail(symbol=symbol, price=101.0,
                       trade_at=None if trade_age is None else now - timedelta(seconds=trade_age),
                       bid=100.9, ask=101.1,
                       quote_at=None if quote_age is None else now - timedelta(seconds=quote_age),
                       source=source)


def test_age_is_the_freshest_timestamp_and_never_negative():
    assert quote_age_s(_q(REG, trade_age=90, quote_age=5), REG) == 5.0
    assert quote_age_s(_q(REG, trade_age=7), REG) == 7.0
    assert quote_age_s(_q(REG, quote_age=-3), REG) == 0.0
    assert quote_time(_q(REG, trade_age=90, quote_age=5)) == REG - timedelta(seconds=5)


def test_unknown_age_is_none():
    assert quote_age_s(None, REG) is None
    assert quote_age_s(_q(REG), REG) is None
    assert quote_time(None) is None


@pytest.mark.parametrize("session, limit", [
    ("regular", 60.0), ("pre-market", 300.0), ("after-hours", 300.0), ("closed", None), ("", None),
    ("premarket", 300.0), ("afterhours", 300.0), ("overnight", 300.0), ("pause", None),
])
def test_stale_limit_per_session(session, limit):
    assert stale_limit_s(session) == limit


def test_stale_limit_reads_config_live(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 30.0)
    assert stale_limit_s("regular") == 30.0


@pytest.mark.parametrize("now, age, stale", [
    (REG, 59, False), (REG, 61, True), (REG, 60, False),
    (PRE, 240, False), (PRE, 360, True),
    (AH, 240, False), (AH, 360, True),
    (SAT, 100_000, False),
])
def test_equity_staleness_per_session(now, age, stale):
    assert is_stale("AAPL", _q(now, trade_age=age), now) is stale


@pytest.mark.parametrize("now, stale", [(REG, True), (PRE, True), (SAT, False)])
def test_unknown_age_is_stale_only_in_a_session(now, stale):
    assert is_stale("AAPL", None, now) is stale
    assert is_stale("AAPL", _q(now), now) is stale


@pytest.mark.parametrize("ticker", ["GC=F", "SI=F", "XAUUSD", "XAGUSD", "xauusd"])
def test_futures_and_spot_metals_are_recognised(ticker):
    assert is_spot_or_future(ticker)


@pytest.mark.parametrize("ticker", ["AAPL", "SPY", "", None])
def test_equities_are_not_futures(ticker):
    assert not is_spot_or_future(ticker)


@pytest.mark.parametrize("now, is_open", [
    (_et(2026, 10, 17, 12, 0), False),   # Saturday
    (_et(2026, 10, 18, 17, 59), False),  # Sunday before the open
    (_et(2026, 10, 18, 18, 0), True),    # Sunday open
    (_et(2026, 10, 19, 16, 59), True),   # Monday
    (_et(2026, 10, 19, 17, 30), False),  # daily break
    (_et(2026, 10, 19, 18, 0), True),    # after the break
    (_et(2026, 10, 23, 16, 59), True),   # Friday before the close
    (_et(2026, 10, 23, 17, 0), False),   # Friday close
])
def test_globex_clock(now, is_open):
    assert futures_market_open(now) is is_open


def test_futures_use_their_own_clock_and_five_minutes():
    assert FUTURES_STALE_S == 300.0
    assert is_stale("GC=F", _q(REG, trade_age=360, symbol="GC=F"), REG)
    assert not is_stale("GC=F", _q(REG, trade_age=240, symbol="GC=F"), REG)
    assert not is_stale("XAUUSD", _q(SAT, trade_age=10_000, symbol="XAUUSD"), SAT)
    assert is_stale("XAGUSD", _q(SUN_EVE, trade_age=600, symbol="XAGUSD"), SUN_EVE)
    assert not is_stale("AAPL", _q(SUN_EVE, trade_age=600), SUN_EVE)   # equities closed


@pytest.mark.parametrize("seconds, text", [
    (0, "0 s"), (59.9, "59 s"), (119, "119 s"), (120, "2 min"), (420, "7 min"),
    (7199, "119 min"), (7200, "2 h"), (11_000, "3 h"), (-5, "0 s"),
])
def test_age_units(seconds, text):
    assert age_text(seconds) == text


def _label(ticker="AAPL", kind="scan", confirmed=False, session="regular",
           quote_at="2026-10-15T15:35:00+00:00", issued_at="2026-10-15T15:42:00+00:00"):
    return label_line(ticker=ticker, kind=kind, confirmed=confirmed, session=session,
                      quote_at=quote_at, issued_at=issued_at)


def test_still_stale_label_names_et_berlin_and_age():
    assert _label() == "as of 11:35 ET (17:35 Berlin) · 7 min old"


@pytest.mark.parametrize(("quote_at", "issued_at", "label"), [
    # 5 Nov 2026: New York is back on EST (UTC-5), Berlin on CET (UTC+1).
    pytest.param("2026-11-05T15:00:00+00:00", "2026-11-05T15:03:30+00:00",
                 "as of 10:00 ET (16:00 Berlin) · 3 min old", id="follows_each_zone_across_the_dst_gap"),
    # 28 Oct 2026: Berlin is already on CET (UTC+1), New York still on EDT (UTC-4): 5 h apart.
    pytest.param("2026-10-28T15:00:00+00:00", "2026-10-28T15:07:00+00:00",
                 "as of 11:00 ET (16:00 Berlin) · 7 min old", id="inside_the_us_eu_dst_offset_gap"),
])
def test_label_in_the_dst_weeks(quote_at, issued_at, label):
    """Merged (v268) from test_label_follows_each_zone_across_the_dst_gap and
    test_label_inside_the_us_eu_dst_offset_gap."""
    assert _label(quote_at=quote_at, issued_at=issued_at) == label


@pytest.mark.parametrize("kwargs", [
    {"kind": None},
    {"issued_at": None},
    {"issued_at": "not a time"},
    {"quote_at": None},                                     # unknown time: today's line stands
    {"quote_at": "2026-10-15T15:41:10+00:00"},              # 50 s: within the limit
    {"confirmed": True, "kind": "trade"},
    {"confirmed": True, "kind": "mid"},
])
def test_no_label(kwargs):
    assert _label(**kwargs) is None


def test_extended_session_uses_five_minutes():
    assert _label(session="pre-market", quote_at="2026-10-15T15:38:00+00:00") is None
    assert _label(session="pre-market", quote_at="2026-10-15T15:36:00+00:00") \
        == "as of 11:36 ET (17:36 Berlin) · 6 min old"


def test_hours_old():
    assert _label(session="after-hours", quote_at="2026-10-15T21:00:00+00:00",
                  issued_at="2026-10-16T00:05:00+00:00") == "as of 17:00 ET (23:00 Berlin) · 3 h old"


def test_delayed_feed_is_never_shown_as_live():
    assert _label(kind="yf-1m", confirmed=True) == "yfinance, delayed"
    assert freshness.DELAYED_LABEL == "yfinance, delayed"


@pytest.mark.parametrize("issued_at, text", [
    ("2026-10-17T16:00:00+00:00", "last close, Fri 16 Oct"),    # Saturday
    ("2026-10-16T01:30:00+00:00", "last close, Thu 15 Oct"),    # Thursday 21:30 ET
    ("2026-11-28T15:00:00+00:00", "last close, Fri 27 Nov"),    # after the early-close day
])
def test_closed_session_reads_last_close(issued_at, text):
    assert _label(session="closed", issued_at=issued_at) == text
    assert _label(session="closed", issued_at=issued_at, confirmed=True, kind="trade") == text


def test_the_23x5_pause_reads_last_close_too():
    """v267: 20:00-21:00 ET is `pause` under 23x5; it keeps the line `closed` gave it."""
    issued = "2026-10-16T00:30:00+00:00"   # Thursday 20:30 ET
    assert _label(session="pause", issued_at=issued) == _label(session="closed", issued_at=issued)
    assert _label(session="pause", issued_at=issued).startswith("last close")


def test_futures_label_on_their_own_clock():
    assert _label(ticker="GC=F", quote_at="2026-10-15T15:35:00+00:00") \
        == "as of 11:35 ET (17:35 Berlin) · 7 min old"
    assert _label(ticker="GC=F", quote_at="2026-10-15T15:38:30+00:00") is None    # 3.5 min
    assert _label(ticker="GC=F", session="closed", quote_at="2026-10-17T15:00:00+00:00",
                  issued_at="2026-10-17T16:00:00+00:00") is None                  # Saturday
    # Sunday evening: equities closed, Globex open -- never "last close".
    assert _label(ticker="XAUUSD", session="closed", quote_at="2026-10-18T22:50:00+00:00",
                  issued_at="2026-10-18T23:00:00+00:00") == "as of 18:50 ET (00:50 Berlin) · 10 min old"
    assert _label(ticker="GC=F", kind="yf-1m", confirmed=True,
                  quote_at="2026-10-15T15:41:30+00:00") == "yfinance, delayed"
