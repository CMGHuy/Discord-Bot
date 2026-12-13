"""v262: one stale-quote refetch per ticker in Requote; an unconfirmed
in-session plan stamps the stale quote's own time."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning.rebuild import RebuildOutcome
from swingbot.core.scanning.requote import Requote

ET = ZoneInfo("America/New_York")
REG = datetime(2026, 10, 15, 11, 0, tzinfo=ET).astimezone(timezone.utc)   # Thursday, regular
PRE = datetime(2026, 10, 15, 8, 0, tzinfo=ET).astimezone(timezone.utc)    # pre-market
SAT = datetime(2026, 10, 17, 12, 0, tzinfo=ET).astimezone(timezone.utc)   # closed


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def _item(ticker, scan_price=100.0, horizon="4w"):
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, close=scan_price,
                                                  horizon_key=horizon, trend="bullish"),
                           all_requirements_met=True, scan_price=scan_price)


def _quote(ticker, now, age):
    return QuoteDetail(symbol=ticker, price=101.0, trade_at=now - timedelta(seconds=age),
                       bid=None, ask=None, quote_at=None, source="alpaca-iex")


class Script:
    """Call n answers with ages[n] (the last entry repeats): a number is the
    print age in seconds, None returns no quote, "raise" fails the fetch (a
    budget denial or timeout)."""

    def __init__(self, now, *ages):
        self.now, self.ages, self.calls = now, list(ages), []

    def __call__(self, tickers):
        self.calls.append(list(tickers))
        age = self.ages[min(len(self.calls), len(self.ages)) - 1]
        if age == "raise":
            raise TimeoutError("budget denied")
        if age is None:
            return {}
        return {t: _quote(t, self.now, age) for t in tickers}


def _keep(seen, clock=None, step=0.0):
    def rebuild(item, price):
        seen.append((item.result.ticker, price))
        if clock is not None:
            clock.t += step
        return RebuildOutcome(True, None, price)
    return rebuild


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", True)
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_REQUOTE_S", 5)
    monkeypatch.setattr(config, "REBUILD_PRICE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _run(now, script, tickers=("AAPL",)):
    items = [_item(t) for t in tickers]
    seen = []
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: now)
    out = list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert out == items                       # never blocks the post
    return rq, seen


def test_a_quote_61s_old_in_session_is_refetched_once():
    script = Script(REG, 61, 1)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.price, price.confirmed) == ("trade", 101.0, True)
    assert rq.stats() == {"kept": 1, "dropped": 0, "misses": 0,
                          "stale_refetches": 1, "stale_after": 0}


def test_a_quote_59s_old_is_not_refetched():
    script = Script(REG, 59)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"]]
    assert seen[0][1].confirmed is True and rq.stats()["stale_refetches"] == 0


def test_extended_hours_wait_five_minutes():
    script = Script(PRE, 240)
    rq, seen = _run(PRE, script)
    assert script.calls == [["AAPL"]]
    price = seen[0][1]                        # D5: 240 s is past its 60 s limit
    assert (price.kind, price.confirmed) == ("scan", False)
    assert price.quote_at == (PRE - timedelta(seconds=240)).isoformat()
    script = Script(PRE, 360, 2)
    rq, seen = _run(PRE, script)
    assert script.calls == [["AAPL"], ["AAPL"]] and seen[0][1].confirmed is True


def test_closed_session_never_refetches_and_stamps_no_time():
    script = Script(SAT, 100_000)
    rq, seen = _run(SAT, script)
    assert script.calls == [["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.confirmed, price.quote_at) == ("scan", False, None)
    assert rq.stats()["stale_refetches"] == 0


def test_the_23x5_pause_is_out_of_session_like_closed(monkeypatch):
    """v267: 20:00-21:00 ET is `pause` under 23x5, not `closed`; it still
    refetches nothing and stamps no quote time (so issued_at never moves)."""
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    pause = datetime(2026, 10, 15, 20, 30, tzinfo=ET).astimezone(timezone.utc)
    script = Script(pause, 100_000)
    rq, seen = _run(pause, script)
    assert script.calls == [["AAPL"]]
    price = seen[0][1]
    assert price.session == "pause"
    assert (price.kind, price.confirmed, price.quote_at) == ("scan", False, None)
    assert rq.stats()["stale_refetches"] == 0


def test_still_stale_keeps_d5_outcome_and_the_stale_quote_time():
    script = Script(REG, 420, 420)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.price, price.confirmed, price.age_s) == ("scan", 100.0, False, None)
    assert price.quote_at == (REG - timedelta(seconds=420)).isoformat()
    assert rq.stats()["stale_refetches"] == 1 and rq.stats()["stale_after"] == 1


def test_a_denied_refetch_keeps_the_old_quote_and_posts():
    script = Script(REG, 420, "raise")
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert price.confirmed is False
    assert price.quote_at == (REG - timedelta(seconds=420)).isoformat()
    assert rq.stats()["stale_after"] == 1


def test_a_missing_quote_has_unknown_age_and_is_refetched():
    script = Script(REG, None, 2)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]] and seen[0][1].confirmed is True


def test_no_quote_at_all_stays_unconfirmed_without_a_time():
    script = Script(REG, None, None)
    rq, seen = _run(REG, script)
    price = seen[0][1]
    assert (price.kind, price.confirmed, price.quote_at) == ("scan", False, None)
    assert rq.stats()["stale_after"] == 1


def test_one_refetch_per_ticker_per_scan():
    items = [_item("AAPL"), _item("AAPL", horizon="2w")]
    script, seen = Script(REG, 420, 420), []
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: REG)
    list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert script.calls == [["AAPL"], ["AAPL"]]
    assert rq.stats()["stale_refetches"] == 1


def test_the_refetch_is_shared_with_the_5s_requote():
    items = [_item("AAPL"), _item("NVDA")]
    clock, script, seen = Clock(), Script(REG, 420, 420), []
    rq = Requote(items, quote_fn=script, clock=clock, now_fn=lambda: REG)
    list(rq.iter_fresh(items, rebuild=_keep(seen, clock, step=10.0)))
    # AAPL: stale refetch. NVDA: aged 10 s since the batch, so the 5 s re-quote
    # runs and the still-stale answer gets no second refetch.
    assert script.calls == [["AAPL", "NVDA"], ["AAPL"], ["NVDA"]]
    assert rq.stats()["stale_refetches"] == 1


@pytest.mark.parametrize("now, stamped", [(REG, True), (SAT, False)])
def test_futures_are_never_refetched_and_stamp_on_their_clock(now, stamped):
    script = Script(now, 420)
    rq, seen = _run(now, script, tickers=("GC=F",))
    assert script.calls == [["GC=F"]]
    price = seen[0][1]
    assert price.confirmed is False
    expected = (now - timedelta(seconds=420)).isoformat() if stamped else None
    assert price.quote_at == expected
    assert rq.stats()["stale_refetches"] == 0


def test_flag_off_still_fetches_nothing(monkeypatch):
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", False)
    items, script = [_item("AAPL")], Script(REG, 420)
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: REG)
    assert list(rq.iter_fresh(items, rebuild=_keep([]))) == items
    assert script.calls == []
