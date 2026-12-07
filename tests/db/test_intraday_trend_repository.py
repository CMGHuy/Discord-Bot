"""v259: intraday trend flips/holds repositories -- write-once; the flip notice only from the
winning insert, in its transaction, told how many flips the session has."""
import math
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.db import schema
from swingbot.core.db.repositories import intraday_trend as itr
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.infra.lifecycle_events import make_event

D0 = date(2026, 11, 27)
T0 = datetime(2026, 11, 27, 16, 15, tzinfo=timezone.utc)        # 11:15 ET
PROBE = {"nested": {"list": [1, {"deep": "x"}, None]}, "ratio": 0.125}


def _flip(at=T0, day=D0, from_state="NEUTRAL", to_state="DOWN", **over) -> dict:
    base = dict(session_date=day, flipped_at=at, from_state=from_state, to_state=to_state,
                spy_close=650.5, vwap=651.25, ema_fast=650.75, ema_slow=651.0,
                computed_at=T0 + timedelta(minutes=1))
    return {**base, **over}


def _notice(transition, at=T0):
    payload = {"ticker": "AAPL", "direction": "bullish", "prior_status": "PENDING",
               "new_status": "CANCELLED", "reason": "probe", "occurred_at": at.isoformat(),
               "plan_id": "P-1"}
    return make_event(transition_id=transition, kind="plan_transition",
                      target_channel_id="123", occurred_at=at.isoformat(), payload=payload)


class _NoticeFor:
    """Records each count it is called with; returns an event unless told not to."""

    def __init__(self, name, *, give=True):
        self.name, self.give, self.calls = name, give, []

    def __call__(self, count):
        self.calls.append(count)
        return _notice(f"{self.name}-{count}") if self.give else None


@pytest.fixture
def flips():
    return itr.IntradayFlipsRepository()


def test_the_flips_singleton_is_reused():
    assert itr.intraday_flips_repo() is itr.intraday_flips_repo()


def test_constants_match_the_schema_and_the_gate():
    assert itr.STATES == ("UP", "DOWN", "NEUTRAL")
    assert itr.REASONS == ("intraday_trend_down", "intraday_trend_up", "released")
    assert itr.MODES == ("shadow", "on")
    assert itr.DIRECTIONS == ("bullish", "bearish")
    assert itr.FLIP_COLUMNS == schema.promoted_for("intraday_trend_flips")
    assert itr.HOLD_COLUMNS == schema.promoted_for("intraday_trend_holds")


def test_an_empty_flips_table_reads_as_nothing(flips, db_conn):
    assert flips.flips_on(D0, conn=db_conn) == []


def test_a_flip_round_trips_with_its_doc(flips, db_conn):
    assert flips.insert_flip({**_flip(), "doc": {"_probe": PROBE}}, conn=db_conn) is True
    [got] = flips.flips_on(D0, conn=db_conn)
    assert {k: got[k] for k in itr.FLIP_COLUMNS} == _flip()
    assert got["doc"] == {"_probe": PROBE}


def test_iso_strings_and_a_null_vwap_are_accepted(flips, db_conn):
    flips.insert_flip(_flip(day="2026-11-27", at=T0.isoformat(), vwap=None,
                            computed_at=T0.isoformat()), conn=db_conn)
    [got] = flips.flips_on(D0, conn=db_conn)
    assert (got["session_date"], got["flipped_at"], got["vwap"]) == (D0, T0, None)


@pytest.mark.parametrize("over, error", [
    ({"flipped_at": None}, "flipped_at_required"),
    ({"flipped_at": datetime(2026, 11, 27, 11, 15)}, "timezone_required"),
    ({"computed_at": None}, "computed_at_required"),
    ({"to_state": "OFF_HOURS"}, "unknown state"),
    ({"from_state": "UNKNOWN"}, "unknown state"),
    ({"session_date": None}, "session_date_required"),
    ({"spy_close": None}, "spy_close_required"),
    ({"ema_slow": math.nan}, "ema_slow_required"),
])
def test_a_bad_flip_is_refused_before_the_database(flips, over, error):
    with pytest.raises(ValueError, match=error):
        flips.insert_flip(_flip(**over), conn=object())   # never reached: not a connection


def test_a_second_insert_of_the_same_flip_is_refused_and_changes_nothing(flips, db_conn):
    assert flips.insert_flip(_flip(), conn=db_conn) is True
    assert flips.insert_flip(_flip(to_state="UP", spy_close=1.0), conn=db_conn) is False
    [got] = flips.flips_on(D0, conn=db_conn)
    assert (got["to_state"], got["spy_close"]) == ("DOWN", 650.5)


def test_flips_on_is_one_session_in_time_order(flips, db_conn):
    times = [T0 + timedelta(minutes=m) for m in (90, 0, 45)]
    for at in times:
        flips.insert_flip(_flip(at), conn=db_conn)
    flips.insert_flip(_flip(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    assert [r["flipped_at"] for r in flips.flips_on(D0, conn=db_conn)] == sorted(times)


def test_notice_for_is_told_the_session_count_and_its_event_is_enqueued(flips, db_conn):
    queue = NotifyQueueRepository()
    before = queue.count(conn=db_conn)
    flips.insert_flip(_flip(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    seen = []
    for minutes in (0, 45, 90):
        notice = _NoticeFor(f"n{minutes}")
        assert flips.insert_flip(_flip(T0 + timedelta(minutes=minutes)), notice_for=notice,
                                 conn=db_conn) is True
        seen += notice.calls
    assert seen == [1, 2, 3]                       # yesterday's flip is not counted
    assert queue.count(conn=db_conn) == before + 3


def test_a_lost_insert_never_asks_for_a_notice(flips, db_conn):
    flips.insert_flip(_flip(), conn=db_conn)
    notice = _NoticeFor("again")
    assert flips.insert_flip(_flip(), notice_for=notice, conn=db_conn) is False
    assert notice.calls == []


def test_a_none_notice_enqueues_nothing_but_keeps_the_row(flips, db_conn):
    queue = NotifyQueueRepository()
    before = queue.count(conn=db_conn)
    notice = _NoticeFor("capped", give=False)
    assert flips.insert_flip(_flip(), notice_for=notice, conn=db_conn) is True
    assert notice.calls == [1] and queue.count(conn=db_conn) == before
    assert len(flips.flips_on(D0, conn=db_conn)) == 1


def test_a_notice_that_fails_rolls_the_flip_back_with_it(flips, db_conn):
    def bad(_count):
        return {**_notice("bad"), "event_id": "not-the-identity"}
    with pytest.raises(ValueError):
        flips.insert_flip(_flip(), notice_for=bad, conn=db_conn)
    assert flips.flips_on(D0, conn=db_conn) == []


def test_two_concurrent_writers_insert_one_flip_and_enqueue_one_notice(db_engine, db_committed):
    repo, barrier, results = itr.IntradayFlipsRepository(), threading.Barrier(2), {}

    def writer(name, spy_close):
        with db_engine.connect() as connection:
            barrier.wait(timeout=10)
            with connection.begin():
                results[name] = repo.insert_flip(_flip(spy_close=spy_close),
                                                 notice_for=_NoticeFor(name), conn=connection)

    threads = [threading.Thread(target=writer, args=args) for args in (("a", 650.0), ("b", 651.0))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results.values()) == [False, True]
    winner = "a" if results["a"] else "b"
    assert repo.flips_on(D0, conn=db_committed)[0]["spy_close"] == {"a": 650.0, "b": 651.0}[winner]
    assert NotifyQueueRepository().count(conn=db_committed) == 1
    assert db_committed.execute(sa.text("SELECT count(*) FROM intraday_trend_flips")).scalar() == 1


def _hold(at=T0, day=D0, ticker="AAPL", reason="intraday_trend_down", **over) -> dict:
    base = dict(session_date=day, held_at=at, ticker=ticker, direction="bullish",
                strategy="Confluence", horizon="4w", reason=reason, mode="shadow",
                sector="Technology", entry=142.10, stop=139.5, computed_at=at)
    return {**base, **over}


@pytest.fixture
def holds():
    return itr.IntradayHoldsRepository()


def test_the_holds_singleton_is_reused():
    assert itr.intraday_holds_repo() is itr.intraday_holds_repo()


def test_an_empty_holds_table_reads_as_nothing(holds, db_conn):
    assert holds.holds_on(D0, conn=db_conn) == []


def test_a_hold_round_trips_with_its_doc(holds, db_conn):
    assert holds.insert({**_hold(), "doc": {"_probe": PROBE}}, conn=db_conn) is True
    [got] = holds.holds_on(D0, conn=db_conn)
    assert {k: got[k] for k in itr.HOLD_COLUMNS} == _hold()
    assert got["doc"] == {"_probe": PROBE}


def test_iso_strings_are_accepted_for_a_hold(holds, db_conn):
    holds.insert(_hold(day="2026-11-27", at=T0.isoformat(), computed_at=T0.isoformat()),
                 conn=db_conn)
    [got] = holds.holds_on(D0, conn=db_conn)
    assert (got["session_date"], got["held_at"]) == (D0, T0)


def test_a_hold_without_a_sector_and_a_release_row(holds, db_conn):
    holds.insert(_hold(sector=None, mode="on"), conn=db_conn)
    holds.insert(_hold(T0 + timedelta(hours=3), mode="on", reason="released", entry=143.05,
                       stop=140.2), conn=db_conn)
    rows = holds.holds_on(D0, conn=db_conn)
    assert [(r["reason"], r["mode"], r["sector"], r["entry"]) for r in rows] == [
        ("intraday_trend_down", "on", None, 142.10), ("released", "on", "Technology", 143.05)]


@pytest.mark.parametrize("over, error", [
    ({"reason": "would_hold_down"}, "unknown reason"),
    ({"mode": "off"}, "unknown mode"),
    ({"direction": "long"}, "unknown direction"),
    ({"held_at": datetime(2026, 11, 27, 11, 15)}, "timezone_required"),
    ({"held_at": None}, "held_at_required"),
    ({"computed_at": None}, "computed_at_required"),
    ({"session_date": None}, "session_date_required"),
    ({"entry": None}, "entry_required"),
    ({"stop": math.inf}, "stop_required"),
    ({"ticker": ""}, "ticker_required"),
    ({"strategy": None}, "strategy_required"),
    ({"horizon": ""}, "horizon_required"),
])
def test_a_bad_hold_is_refused_before_the_database(holds, over, error):
    with pytest.raises(ValueError, match=error):
        holds.insert(_hold(**over), conn=object())   # never reached: not a connection


def test_holds_are_write_once_per_setup_and_instant(holds, db_conn):
    assert holds.insert(_hold(), conn=db_conn) is True
    assert holds.insert(_hold(entry=1.0), conn=db_conn) is False          # same key: refused
    assert holds.insert(_hold(horizon="8w"), conn=db_conn) is True        # another horizon
    assert holds.insert(_hold(direction="bearish", reason="intraday_trend_up"),
                        conn=db_conn) is True                             # another direction
    assert holds.insert(_hold(T0 + timedelta(minutes=5)), conn=db_conn) is True   # next pass
    rows = holds.holds_on(D0, conn=db_conn)
    assert len(rows) == 4 and {r["entry"] for r in rows} == {142.10}


def test_holds_on_is_one_session_in_time_order(holds, db_conn):
    holds.insert(_hold(T0 + timedelta(minutes=30), ticker="MSFT"), conn=db_conn)
    holds.insert(_hold(T0, ticker="NVDA"), conn=db_conn)
    holds.insert(_hold(T0, ticker="AMD"), conn=db_conn)
    holds.insert(_hold(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    assert [r["ticker"] for r in holds.holds_on(D0, conn=db_conn)] == ["AMD", "NVDA", "MSFT"]


def test_numpy_style_numbers_are_stored_as_floats(holds, db_conn):
    import numpy as np
    holds.insert(_hold(entry=np.float32(142.5), stop=np.float64(139.25)), conn=db_conn)
    [got] = holds.holds_on(D0, conn=db_conn)
    assert (got["entry"], got["stop"]) == (142.5, 139.25)
