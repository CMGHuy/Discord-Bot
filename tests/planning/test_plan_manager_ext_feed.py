"""v267 § 2: the outside-regular feeder -- minute bars, print filter, confirmation."""
from __future__ import annotations

import datetime as dt
import logging
import types

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.market.strategy_types import TURTLE_SOUP
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import ext_feed, plan_manager
from swingbot.core.planning.ext_prints import MINUTE_SOURCE
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_manager import (PlanManager, QuotePrices,
                                                 overnight_feed_status)
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_compression_time_exit import _auction, _short
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active


def _et(day, hh, mm, ss=0):
    return dt.datetime(2026, 12, day, hh, mm, ss, tzinfo=US_MARKET_TZ)


T1, T2, T3 = _et(7, 2, 13), _et(7, 2, 14), _et(7, 2, 15)          # Monday overnight


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


class _Tape:
    """The poll's price and quote (set before each poll) and the minute bars served."""

    def __init__(self):
        self.price, self.quote, self.bars, self.calls = None, None, [], []

    def batch(self, tickers):
        return QuotePrices({"AAPL": self.price}, {"AAPL": self.quote})

    def minute_bars(self, ticker, since, now):
        self.calls.append((since, now))
        return self.bars.pop(0) if self.bars else None

    def at(self, price, now, bid=None, ask=None):
        stamp = now - dt.timedelta(seconds=5)
        self.price = price
        self.quote = QuoteDetail("AAPL", price, stamp, bid, ask,
                                 None if bid is None else stamp, "alpaca")
        return now


def _bars(*rows):
    """rows: (ET timestamp, open, high, low, close)."""
    index = pd.DatetimeIndex([r[0] for r in rows]).tz_convert("UTC")
    frame = pd.DataFrame([r[1:] for r in rows], index=index,
                         columns=["open", "high", "low", "close"])
    return frame.assign(volume=100.0)


def _env(plan=None):
    tape, store = _Tape(), PlanStore()
    store.add(plan or _active())
    return tape, store, PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                                    minute_bars_fn=tape.minute_bars)


def _tr(events):
    return [e.transition for e in events if e.transition not in ("near_stop", "stop_moved")]


def test_a_quoted_print_three_atr_through_the_stop_books_below_minus_one_r():
    tape, store, mgr = _env()
    assert _tr(mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))) == []
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 85.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-3.0)
    assert events[0].detail["print"]["source"] == "alpaca"
    assert events[0].detail["print"]["sampled"] is True


def test_a_bad_print_outside_the_widened_nbbo_is_ignored_and_logged(caplog):
    caplog.set_level(logging.INFO, logger="swingbot.core.planning.ext_feed")
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.at(85.0, T2)
    tape.quote = QuoteDetail("AAPL", 85.0, T2, 98.9, 99.1, T2, "alpaca")
    assert _tr(mgr.poll(now=T2)) == []
    assert store.get("p1").status == PlanStatus.ACTIVE
    assert "outside_nbbo" in caplog.text


def test_without_quotes_one_poll_beyond_the_stop_does_not_fill_two_do():
    tape, store, mgr = _env()
    assert _tr(mgr.poll(now=tape.at(94.0, T1))) == []
    events = mgr.poll(now=tape.at(93.5, T2))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 93.5            # the second confirming print


def test_a_poll_back_on_the_safe_side_resets_the_count():
    tape, store, mgr = _env()
    for price, now in ((94.0, T1), (96.0, T2), (94.0, T3)):
        assert _tr(mgr.poll(now=tape.at(price, now))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_restart_resets_confirmation():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(94.0, T1))
    fresh = PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                        minute_bars_fn=tape.minute_bars)
    assert _tr(fresh.poll(now=tape.at(94.0, T2))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_a_minute_bar_dipping_through_the_stop_between_polls_closes_at_the_stop():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [_bars((_et(7, 2, 13, 30), 95.6, 95.8, 94.9, 95.5))]
    events = mgr.poll(now=tape.at(95.3, T2, 95.2, 95.4))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 95.0            # bar opened on the safe side
    assert events[0].detail["print"]["source"] == MINUTE_SOURCE
    assert events[0].detail["print"]["sampled"] is False
    assert tape.calls == [(T1 - dt.timedelta(minutes=1), T2)]


def test_one_bar_touching_stop_and_target_books_the_stop():
    plan = _plan(entry_type="market", trigger_price=100.0, entry_price=100.0,
                 stop_loss=99.0, tp1=101.0, ext_eligible=True)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    tape, store, mgr = _env(plan)
    mgr.poll(now=tape.at(100.0, T1, 99.0, 101.0))
    tape.bars = [_bars((_et(7, 2, 13, 30), 100.0, 101.05, 98.95, 100.0))]
    events = mgr.poll(now=tape.at(100.0, T2, 99.0, 101.0))
    assert _tr(events) == ["closed"]
    assert events[0].detail["reason"] == "loss"
    assert store.get("p1").legs_realized == []                 # no TP1 leg booked


def test_uncovered_bars_fall_back_to_sampled():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))        # minute_bars -> None
    assert events[0].detail["print"]["sampled"] is True


def test_the_first_poll_after_a_restart_reads_no_bars():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    assert tape.calls == []


def test_a_bar_straddling_the_previous_poll_is_read_once():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [_bars((_et(7, 2, 12), 99.0, 99.2, 98.8, 99.0),
                       (_et(7, 2, 13), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))
    mgr.poll(now=tape.at(99.0, T3, 98.9, 99.1))
    assert tape.calls == [(T1 - dt.timedelta(minutes=1), T2), (_et(7, 2, 13), T3)]


def test_a_regular_poll_drops_the_premarket_bar_cursor():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 8, 0), 98.9, 99.1))
    tape.bars = [_bars((_et(7, 8, 0), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, _et(7, 8, 1), 98.9, 99.1))
    mgr.poll(now=tape.at(99.0, _et(7, 10, 0), 98.9, 99.1))         # regular
    mgr.poll(now=tape.at(99.0, _et(7, 16, 30), 98.9, 99.1))        # afterhours
    assert tape.calls[-1] == (_et(7, 9, 59), _et(7, 16, 30))


def test_a_production_poll_without_now_feeds_on_the_clock(monkeypatch):
    clock = {"now": T1}

    class _Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"].astimezone(tz) if tz else clock["now"].replace(tzinfo=None)

    monkeypatch.setattr(session, "dt", types.SimpleNamespace(**{**vars(dt), "datetime": _Frozen}))
    monkeypatch.setattr(plan_manager, "_poll_clock", lambda now: now or clock["now"])
    tape, store, mgr = _env()
    tape.at(99.0, T1, 98.9, 99.1)
    assert _tr(mgr.poll()) == []
    clock["now"] = T2
    tape.at(85.0, T2, 84.9, 85.1)
    events = mgr.poll()
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 85.0
    assert events[0].detail["print"]["sampled"] is True
    assert tape.calls == [(T1 - dt.timedelta(minutes=1), T2)]


def _partial(working_stop):
    """A runner after TP1 (entry 100, TP1 110, TP2 120), resting outside regular."""
    plan = _active(tp2=120.0, ext_eligible=True)
    plan.legs_realized.append({"fraction": 0.5, "exit_price": 110.0, "r": 2.0,
                               "reason": "tp1", "closed_at": "t1"})
    plan.working_stop = working_stop
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1_partial", at="t1")
    return plan


@pytest.mark.parametrize("working_stop, stop, reason", [
    (103.0, 103.0, "tp1_runner_trail"),
    (None, 100.0 + (110.0 - 100.0) * 2.0 / 3.0, "tp1_runner_be"),   # runner_floor
])
def test_a_minute_bar_through_the_runner_stop_closes_at_that_stop(working_stop, stop, reason):
    tape, store, mgr = _env(_partial(working_stop))
    mgr.poll(now=tape.at(stop + 1.0, T1, stop + 0.9, stop + 1.1))
    # The bar opens on the safe side and dips within the poll quote's 0.1 R band.
    tape.bars = [_bars((_et(7, 2, 13), stop + 1.0, stop + 1.1, stop - 0.1, stop + 0.3))]
    events = mgr.poll(now=tape.at(stop + 0.3, T2, stop + 0.2, stop + 0.4))
    assert _tr(events) == ["closed"]
    assert events[0].detail["reason"] == reason
    assert events[0].detail["exit_price"] == pytest.approx(stop)
    assert events[0].detail["print"]["source"] == MINUTE_SOURCE


def test_a_minute_bar_through_tp2_closes_the_runner_at_tp2():
    tape, store, mgr = _env(_partial(103.0))
    mgr.poll(now=tape.at(119.0, T1, 118.9, 119.1))
    tape.bars = [_bars((_et(7, 2, 13), 119.0, 120.3, 118.8, 119.9))]
    events = mgr.poll(now=tape.at(119.9, T2, 119.85, 119.95))
    assert _tr(events) == ["closed"]
    assert events[0].detail["reason"] == "tp1_runner_tp2"
    assert events[0].detail["exit_price"] == 120.0


def test_a_raising_minute_bars_read_falls_back_to_the_poll_print(monkeypatch):
    monkeypatch.setattr(ext_feed, "_FEED_STATUS",
                        {"quotes": None, "minute_bars": None, "at": None})
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [_bars((_et(7, 2, 13), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))
    cursor = dict(mgr._last_bar)

    def _raise(ticker, since, now):
        raise RuntimeError("alpaca down")

    mgr.minute_bars_fn = _raise
    events = mgr.poll(now=tape.at(85.0, T3, 84.9, 85.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 85.0
    assert events[0].detail["print"]["sampled"] is True
    assert overnight_feed_status()["minute_bars"] is False
    assert mgr._last_bar == cursor == {"p1": _et(7, 2, 13)}


@pytest.mark.parametrize("bid, ask", [(None, None), (99.0, 99.2)])   # held: unquoted, off-NBBO
def test_a_held_stop_print_still_runs_the_time_exit_after_the_official_close(bid, ask):
    tape, store = _Tape(), PlanStore()
    store.add(_short())
    mgr = PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                      minute_bars_fn=tape.minute_bars, auction_close_fn=_auction(98.0))
    now = _et(1, 16, 0, 10)                                    # tenth session, afterhours
    events = mgr.poll(now=tape.at(101.5, now, bid, ask))
    closed = [e for e in events if e.transition == "closed"]
    assert [e.detail["reason"] for e in closed] == ["time_exit"]
    assert closed[0].detail["exit_price"] == 98.0
    assert "print" not in closed[0].detail


def test_a_held_stop_print_before_the_due_session_books_nothing():
    tape, store = _Tape(), PlanStore()
    store.add(_short())
    mgr = PlanManager(store, lambda t: 0.0, price_batch_fn=tape.batch,
                      minute_bars_fn=tape.minute_bars, auction_close_fn=_auction(98.0))
    monday = dt.datetime(2026, 11, 30, 2, 0, tzinfo=US_MARKET_TZ)  # overnight, unquoted
    assert _tr(mgr.poll(now=tape.at(101.5, monday))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_pause_has_no_fills_and_the_reopen_print_is_a_gap():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 19, 59), 98.9, 99.1))
    assert _tr(mgr.poll(now=tape.at(90.0, _et(7, 20, 30), 89.9, 90.1))) == []
    assert store.get("p1").status == PlanStatus.ACTIVE
    events = mgr.poll(now=tape.at(90.0, _et(7, 21, 1), 89.9, 90.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 90.0


def test_the_stop_of_a_turtle_soup_plan_rests_overnight():
    tape, store, mgr = _env(_active(strategy=TURTLE_SOUP))
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(90.0, T2, 89.9, 90.1))
    assert events[0].detail["exit_price"] == 90.0


def test_inside_regular_the_feeder_stays_out():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 9, 35), 98.9, 99.1))
    events = mgr.poll(now=tape.at(94.2, _et(7, 12, 0), 94.1, 94.3))
    assert events[0].detail["exit_price"] == 95.0           # today's at-stop shortcut
    assert "print" not in events[0].detail
    assert tape.calls == []


def test_the_rth_model_never_feeds(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, _et(7, 16, 30)))
    events = mgr.poll(now=tape.at(94.2, _et(7, 16, 45)))
    assert events[0].detail["exit_price"] == 95.0
    assert tape.calls == []


def test_overnight_feed_status_reports_the_last_read(monkeypatch):
    monkeypatch.setattr(ext_feed, "_FEED_STATUS",
                        {"quotes": None, "minute_bars": None, "at": None})
    assert overnight_feed_status() == {"quotes": None, "minute_bars": None, "at": None}
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    assert overnight_feed_status() == {"quotes": True, "minute_bars": None,
                                       "at": T1.isoformat()}
    tape.bars = [_bars((_et(7, 2, 13, 30), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))
    assert overnight_feed_status()["minute_bars"] is True
    mgr.poll(now=tape.at(99.0, T3))
    assert overnight_feed_status() == {"quotes": False, "minute_bars": False,
                                       "at": T3.isoformat()}


def _long_to_tp1():
    plan = _plan(entry_type="market", trigger_price=100.0, entry_price=100.0,
                 stop_loss=95.0, tp1=110.0, ext_eligible=True)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    return plan


def test_a_target_touched_then_traded_through_fills_at_the_target():
    tape, store, mgr = _env(_long_to_tp1())
    mgr.poll(now=tape.at(109.0, T1, 108.9, 109.1))
    assert _tr(mgr.poll(now=tape.at(110.0, T2, 109.9, 110.1))) == []     # a touch
    events = mgr.poll(now=tape.at(110.5, T3, 110.4, 110.6))
    assert _tr(events) != []
    assert events[0].detail["exit_price"] == 110.0           # watched up to it: no gap


def test_a_target_gapped_through_fills_at_the_better_print():
    tape, store, mgr = _env(_long_to_tp1())
    mgr.poll(now=tape.at(109.0, T1, 108.9, 109.1))
    events = mgr.poll(now=tape.at(112.0, _et(7, 21, 1), 111.9, 112.1))   # next trade date
    assert _tr(events) != []
    assert events[0].detail["exit_price"] == 112.0


def test_an_aborted_step_leaves_the_bar_cursor_so_the_next_poll_rereads_the_bars(monkeypatch):
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [_bars((_et(7, 2, 13, 30), 99.0, 99.2, 98.8, 99.0))]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))
    cursor = dict(mgr._last_bar)
    dip = _bars((_et(7, 2, 14, 30), 95.6, 95.8, 94.9, 95.5))
    tape.bars = [dip, dip]
    real = mgr._step_obs

    def _abort(*args, **kwargs):
        monkeypatch.setattr(mgr, "_step_obs", real)
        raise plan_manager.PlanWriteAborted("p1")

    monkeypatch.setattr(mgr, "_step_obs", _abort)
    assert mgr.poll(now=tape.at(95.3, T3, 95.2, 95.4)) == []
    assert mgr._last_bar == cursor                       # unmoved by the aborted step
    events = mgr.poll(now=tape.at(95.3, _et(7, 2, 16), 95.2, 95.4))
    assert tape.calls[-1][0] == cursor["p1"]             # the same bars are read again
    assert _tr(events) == ["closed"]
    assert events[0].detail["exit_price"] == 95.0


def _lagged_backlog(newer_low, held_low=None):
    """Bars lag one poll (None), then a backlog since the old cursor arrives."""
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    tape.bars = [None]
    mgr.poll(now=tape.at(99.0, T2, 98.9, 99.1))          # print stepped at 02:13:55
    tape.bars = [_bars((_et(7, 2, 12), 95.6, 95.8, 94.9, 95.5),         # ended before that print
                       (_et(7, 2, 13), 99.0, 99.2, held_low or 98.9, 99.0),   # holds that print
                       (_et(7, 2, 14), 99.0, 99.2, newer_low, 99.0))]
    return mgr.poll(now=tape.at(95.3, T3, 95.2, 95.4)), store


def test_a_backlog_bar_older_than_the_last_stepped_print_is_not_replayed():
    events, store = _lagged_backlog(98.8)
    assert _tr(events) == []
    assert store.get("p1").status == PlanStatus.ACTIVE


def test_a_backlog_bar_newer_than_the_last_stepped_print_is_still_read():
    events, store = _lagged_backlog(94.9)
    assert _tr(events) == ["closed"]


def test_the_bar_holding_the_last_stepped_print_is_read_when_it_completes():
    """02:13:00-02:14:00 held the 02:13:55 print: its low after that print is unread."""
    events, store = _lagged_backlog(98.8, held_low=94.9)
    assert _tr(events) == ["closed"]


# v263: a stream-woken pass runs seconds after a tick, so it never confirms.

def test_a_woken_poll_never_counts_toward_confirmation():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(94.0, T1))
    for seconds in (2, 4):
        woken = tape.at(94.0, T1 + dt.timedelta(seconds=seconds))
        assert _tr(mgr.poll(now=woken, woken=True)) == []
    assert store.get("p1").status == PlanStatus.ACTIVE
    assert _tr(mgr.poll(now=tape.at(93.5, T2))) == ["closed"]


def test_a_woken_poll_does_not_reset_the_count():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(94.0, T1))
    mgr.poll(now=tape.at(96.0, T1 + dt.timedelta(seconds=2)), woken=True)
    assert _tr(mgr.poll(now=tape.at(93.5, T2))) == ["closed"]


def test_a_woken_poll_reads_no_bars_and_books_a_quoted_print_at_once():
    tape, store, mgr = _env()
    mgr.poll(now=tape.at(96.0, T1))
    reads = len(tape.calls)
    woken = tape.at(94.0, T1 + dt.timedelta(seconds=2), bid=93.99, ask=94.01)
    assert _tr(mgr.poll(now=woken, woken=True)) == ["closed"]
    assert len(tape.calls) == reads


def test_a_bad_print_crossing_no_leg_never_moves_the_runner_extreme(caplog):
    """The extreme and the give-back are one-way ratchets: a print outside the
    widened NBBO that crosses nothing is held, not stepped."""
    caplog.set_level(logging.INFO, logger="swingbot.core.planning.ext_feed")
    tape, store, mgr = _env(_partial(103.0))
    mgr.poll(now=tape.at(108.0, T1, 107.9, 108.1))
    before = store.get("p1").runner_high_close
    tape.at(118.0, T2)
    tape.quote = QuoteDetail("AAPL", 118.0, T2, 107.9, 108.1, T2, "alpaca")
    assert _tr(mgr.poll(now=T2)) == []
    plan = store.get("p1")
    assert (plan.runner_high_close, plan.working_stop) == (before, 103.0)
    assert "outside_nbbo" in caplog.text


def test_a_good_print_crossing_no_leg_still_moves_the_runner_extreme():
    tape, store, mgr = _env(_partial(103.0))
    mgr.poll(now=tape.at(108.0, T1, 107.9, 108.1))
    mgr.poll(now=tape.at(109.0, T2, 108.9, 109.1))
    assert store.get("p1").runner_high_close == 109.0
