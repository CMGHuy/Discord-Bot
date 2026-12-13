"""v267 § 5: the watched print, continuity and day buckets on v266's trade_date.
Injected clock, no network. 2026-08-26 Wednesday .. 08-31 Monday (EDT)."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ, session_date
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import PlanManager, QuotePrices, bucket_day, live_print
from swingbot.core.planning.plan_store import PlanStore
from tests.fake_feed import FakePriceFeed
from tests.planning.test_plan_manager_active import _active


def _et(month, day, hh, mm=0):
    return dt.datetime(2026, month, day, hh, mm, tzinfo=US_MARKET_TZ)


RTH = _et(8, 27, 12)
SENTINEL = "2099-01-01"


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "PYRAMIDING_ENABLED", False)


@pytest.fixture
def sentinel(monkeypatch):
    monkeypatch.setattr(plan_manager, "bucket_day", lambda now=None: SENTINEL)


class _Tape:
    """price_batch_fn: one timed print per poll, the last one repeated."""

    def __init__(self, *prints):
        self.prints = list(prints)          # (price, trade_at datetime)

    def __call__(self, tickers):
        price, at = self.prints.pop(0) if len(self.prints) > 1 else self.prints[0]
        q = QuoteDetail(symbol="AAPL", price=price, trade_at=at, bid=price - 0.02,
                        ask=price + 0.02, quote_at=at, source="alpaca-iex")
        return QuotePrices({"AAPL": price}, {"AAPL": q})


def _env(tape):
    store = PlanStore()
    store.add(_active())
    return store, PlanManager(store, lambda t: pytest.fail("serial price seam"),
                              price_batch_fn=tape)


def _feed_env(prices):
    feed = FakePriceFeed()
    feed.set_series("AAPL", list(prices))
    store = PlanStore()
    store.add(_active())
    return store, feed


def _iso(at):
    return at.isoformat() if isinstance(at, dt.datetime) else at


# --- live_print --------------------------------------------------------------------

@pytest.mark.parametrize("now, trade_at, live", [
    (_et(8, 27, 2), _et(8, 26, 19, 55), False),       # yesterday's after-hours at 02:00
    (_et(8, 27, 2), _et(8, 26, 21, 30), True),        # the same overnight session
    (_et(8, 27, 8, 30), _et(8, 27, 8, 29), True),
    (_et(8, 27, 8, 30), _et(8, 27, 3, 59), False),    # overnight print, premarket poll
    (_et(8, 27, 8, 30), _et(8, 26, 8, 29), False),    # same phase, yesterday's trade date
    (RTH, None, True),                                # regular keeps today's rule
    (RTH, _et(8, 26, 19), True),
    (_et(8, 27, 17), _et(8, 27, 17, 1), False),       # stamped after the poll
    (_et(8, 27, 20, 30), _et(8, 27, 20, 29), False),  # pause
    (_et(8, 29, 12), _et(8, 29, 11, 59), False),      # Saturday
    (_et(8, 27, 8, 30), "2026-08-27T12:29:00", True),  # naive = UTC = 08:29 ET
    (_et(8, 27, 8, 30), "not-a-time", False),
])
def test_live_print_is_a_print_from_the_current_phase(now, trade_at, live):
    assert live_print(now, _iso(trade_at)) is live


def test_untimed_print_in_overnight_is_not_live():
    assert live_print(_et(8, 27, 2), None) is False
    store, feed = _feed_env([99.0])
    mgr = PlanManager(store, feed.get_price)
    assert mgr.poll(now=_et(8, 27, 2)) == []
    assert "p1" not in mgr._last_seen and store.get("p1").first_seen_price is None


@pytest.mark.parametrize("now, trade_at, live", [
    (_et(8, 27, 2, 30), None, False), (_et(8, 27, 2, 30), _et(8, 27, 2, 29), False),
    (_et(8, 27, 8, 30), None, True), (RTH, None, True), (_et(8, 27, 21, 30), None, False),
])
def test_rth_model_keeps_the_tape_window(monkeypatch, now, trade_at, live):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert live_print(now, _iso(trade_at)) is live


# --- bucket_day ----------------------------------------------------------------------

@pytest.mark.parametrize("now, day", [
    (_et(8, 26, 21, 30), "2026-08-27"),   # overnight belongs to the next trade date
    (_et(8, 27, 2), "2026-08-27"),
    (_et(8, 27, 19, 59), "2026-08-27"),
    (_et(8, 27, 20, 30), "2026-08-27"),   # pause: no trade date, the ET date
    (_et(8, 28, 21), "2026-08-28"),       # Friday night, closed
    (_et(8, 30, 21, 30), "2026-08-31"),   # Sunday night opens Monday
])
def test_bucket_day_is_the_trade_date(now, day):
    assert bucket_day(now) == day


@pytest.mark.parametrize("now", [_et(8, 26, 21, 30), _et(8, 27, 2), RTH, _et(8, 27, 20, 30),
                                 _et(8, 29, 12), _et(8, 30, 21, 30)])
def test_bucket_day_is_session_date_under_rth(monkeypatch, now):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert bucket_day(now) == session_date(now)


# --- continuity ----------------------------------------------------------------------

def test_a_watched_overnight_print_is_continuous_within_its_trade_date():
    store, mgr = _env(_Tape((99.0, _et(8, 27, 0, 59))))
    assert mgr.poll(now=_et(8, 27, 1)) == []
    assert mgr._last_seen["p1"] == ("2026-08-27", 99.0)
    assert store.get("p1").first_seen_price == 99.0
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 8, 30)) is True
    assert mgr._continuous(store.get("p1"), 95.0, now=RTH) is True


def test_a_friday_last_seen_does_not_make_sundays_first_print_continuous():
    store, mgr = _env(_Tape((99.0, _et(8, 28, 18, 59)), (98.0, _et(8, 30, 21, 4))))
    mgr.poll(now=_et(8, 28, 19))
    assert mgr._last_seen["p1"] == ("2026-08-28", 99.0)
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 30, 21, 5)) is False
    mgr.poll(now=_et(8, 30, 21, 5))
    assert mgr._last_seen["p1"] == ("2026-08-31", 98.0)


def test_the_pause_breaks_continuity():
    store, mgr = _env(_Tape((99.0, _et(8, 27, 19, 58))))
    mgr.poll(now=_et(8, 27, 19, 59))
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 19, 59)) is True
    assert mgr._continuous(store.get("p1"), 95.0, now=_et(8, 27, 21)) is False


def test_restart_makes_the_next_crossing_a_gap(monkeypatch):
    tape = _Tape((99.0, _et(8, 27, 0, 59)))
    store, mgr = _env(tape)
    mgr.poll(now=_et(8, 27, 1))
    restarted = PlanManager(store, lambda t: pytest.fail("serial price seam"),
                            price_batch_fn=tape)
    assert restarted._last_seen == {}
    assert restarted._continuous(store.get("p1"), 95.0, now=_et(8, 27, 1, 5)) is False
    # end to end under rth, where the booking rules are today's
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    store, feed = _feed_env([99.0, 88.0])
    PlanManager(store, feed.get_price).poll(now=_et(8, 27, 10))
    events = PlanManager(store, feed.get_price).poll(now=RTH)
    assert [e.transition for e in events] == ["closed"]
    assert events[0].detail["exit_price"] == 88.0      # the print, not the stop


def test_the_watched_print_and_continuity_use_bucket_day(sentinel):
    store, feed = _feed_env([99.0])
    mgr = PlanManager(store, feed.get_price)
    mgr.poll(now=RTH)
    assert mgr._last_seen["p1"] == (SENTINEL, 99.0)
    assert mgr._continuous(store.get("p1"), 95.0, now=RTH) is True
