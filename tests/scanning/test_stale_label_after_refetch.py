"""v262 final review fix: a quote refetched at post time can be newer than the
plan's analysis-time `issued_at`. An unconfirmed in-session plan takes the
post-time decision's clock as its `issued_at` (an existing stamped field), so
the label's age is measured at post and stays reproducible from the plan's
stamped fields.

Scenario: plan issued 15:30:00, posted 15:31:40, the refetched print is from
15:30:20 (80 s old at post, over the 60 s limit): stale, unconfirmed, and the
"as of ... · 80 s old" line must show."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.admin.api_v1 import trades as trades_api
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import rebuild
from swingbot.core.scanning.alert_embeds import quote_line
from swingbot.core.scanning.requote import Requote
from tests.scanning.test_embeds_v3 import make_plan_v2

ISSUED = datetime(2026, 10, 15, 15, 30, 0, tzinfo=timezone.utc)     # Thu 11:30 ET, regular
POSTED = ISSUED + timedelta(seconds=100)                            # 15:31:40
PRINT = ISSUED + timedelta(seconds=20)                              # 15:30:20, 80 s at post
LABEL = "as of 11:30 ET (17:30 Berlin) · 80 s old"


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", True)
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_REQUOTE_S", 5)
    monkeypatch.setattr(config, "REBUILD_PRICE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _quotes(tickers):
    return {t: QuoteDetail(symbol=t, price=101.0, trade_at=PRINT, bid=None, ask=None,
                           quote_at=None, source="alpaca-iex") for t in tickers}


def _posted_plan():
    plan = make_plan_v2()
    plan.ticker = "AAPL"
    plan.issued_at, plan.issued_at_source = ISSUED.isoformat(), "live"
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAPL", close=100.0, horizon_key="2w",
                                                  trend="bullish"),
                           all_requirements_met=True, scan_price=100.0, plan_v2=plan, plan=None)
    rq = Requote([item], quote_fn=_quotes, clock=lambda: 1000.0, now_fn=lambda: POSTED)

    def _rebuild(it, price):
        return rebuild.rebuild_before_post(it, price, rescenario=lambda p: None,
                                           attach=lambda s: None)
    assert list(rq.iter_fresh([item], rebuild=_rebuild)) == [item]
    assert plan.price_confirmed is False and plan.quote_at == PRINT.isoformat()
    return plan


def test_issued_before_the_refetched_print_still_shows_the_age_in_quote_line():
    plan = _posted_plan()
    assert quote_line(plan) == "Price not confirmed live (scan price)\n" + LABEL


def test_issued_before_the_refetched_print_still_shows_the_age_in_the_api_label():
    plan = _posted_plan()
    record = {"ticker": plan.ticker, "issued_at": plan.issued_at, "quote_at": plan.quote_at,
              "quote_kind": plan.quote_kind, "quote_age_s": plan.quote_age_s,
              "quote_session": plan.quote_session, "price_confirmed": plan.price_confirmed}
    assert trades_api._quote_stamp(record, None)["label"] == LABEL


def test_post_time_issue_stamp_is_the_stale_decision_clock():
    assert _posted_plan().issued_at == POSTED.isoformat()
