"""v201: the refresher's stores -- quote currencies, queue, marks, heartbeat."""
import pathlib
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db.repositories import market_refresh as mr

UTC = timezone.utc
T0 = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
REPO = pathlib.Path(__file__).resolve().parents[2]


def test_quote_currency_due_honours_the_unknown_backoff(db_conn):
    repo = mr.QuoteCurrencyRepository()
    repo.put("aapl", "USD", "known", checked_at=T0, conn=db_conn)
    repo.put("ZZZ", None, "unknown", checked_at=T0, retry_after=T0 + timedelta(hours=6), conn=db_conn)
    assert repo.due(["AAPL", "ZZZ", "NEW"], T0 + timedelta(hours=1), conn=db_conn) == ["NEW"]
    assert repo.due(["AAPL", "zzz", "NEW"], T0 + timedelta(hours=6), conn=db_conn) == ["ZZZ", "NEW"]
    got = repo.get_many(["AAPL", "ZZZ", "NOPE"], conn=db_conn)
    assert got["AAPL"]["code"] == "USD" and got["AAPL"]["outcome"] == "known"
    assert got["ZZZ"]["code"] is None and got["ZZZ"]["retry_after"] == T0 + timedelta(hours=6)
    assert "NOPE" not in got


def test_enqueue_dedupes_pending_and_only_raises_urgency(db_conn):
    q = mr.RefreshQueueRepository()
    assert q.enqueue("quote", ["AAPL", "MSFT"], priority=2, conn=db_conn) == 2
    assert q.enqueue("quote", ["AAPL"], priority=2, conn=db_conn) == 0
    assert q.enqueue("quote", ["AAPL"], priority=0, conn=db_conn) == 0
    assert q.enqueue("quote", ["AAPL"], priority=1, conn=db_conn) == 0
    assert q.enqueue("snapshot", ["AAPL"], priority=2, conn=db_conn) == 1   # other kind
    taken = q.take(10, conn=db_conn)
    assert [(t["kind"], t["key"], t["priority"]) for t in taken] == [
        ("quote", "AAPL", 0), ("quote", "MSFT", 2), ("snapshot", "AAPL", 2)]
    assert q.take(10, conn=db_conn) == []
    assert q.enqueue("quote", ["AAPL"], priority=2, conn=db_conn) == 1      # taken row no longer blocks
    assert q.enqueue("quote", [], priority=2, conn=db_conn) == 0


def test_take_respects_the_limit_and_prune_drops_old_rows(db_conn):
    q = mr.RefreshQueueRepository()
    q.enqueue("quote", ["A", "B", "C"], priority=2, conn=db_conn)
    assert len(q.take(2, conn=db_conn)) == 2
    assert q.prune(EPOCH, conn=db_conn) == 0
    assert q.prune(datetime.now(UTC) + timedelta(seconds=5), conn=db_conn) == 3


def test_marks_expire_after_timeout(db_conn):
    m = mr.RefreshMarkRepository()
    m.mark(["quote:AAPL", "quote:MSFT"], timeout_s=120, now=T0, conn=db_conn)
    keys = ["quote:AAPL", "quote:MSFT", "quote:X"]
    assert m.active(keys, now=T0 + timedelta(seconds=119), conn=db_conn) == {"quote:AAPL", "quote:MSFT"}
    assert m.active(keys, now=T0 + timedelta(seconds=121), conn=db_conn) == set()


def test_clear_keeps_the_row_with_its_error_until_the_next_mark(db_conn):
    m = mr.RefreshMarkRepository()
    m.mark(["quote:AAPL"], timeout_s=120, now=T0, conn=db_conn)
    m.clear(["quote:AAPL"], error="no quote", now=T0 + timedelta(seconds=5), conn=db_conn)
    assert m.active(["quote:AAPL"], now=T0 + timedelta(seconds=6), conn=db_conn) == set()
    assert m.errors(["quote:AAPL", "quote:X"], conn=db_conn) == {"quote:AAPL": "no quote"}
    [row] = m.changed_since(EPOCH, now=T0 + timedelta(seconds=6), conn=db_conn)
    assert (row["key"], row["in_flight"], row["error"]) == ("quote:AAPL", False, "no quote")
    m.mark(["quote:AAPL"], timeout_s=120, now=T0 + timedelta(seconds=10), conn=db_conn)
    assert m.errors(["quote:AAPL"], conn=db_conn) == {}
    [row] = m.changed_since(EPOCH, now=T0 + timedelta(seconds=11), conn=db_conn)
    assert row["in_flight"] is True


def test_error_marks_carry_the_error_time_and_errors_delegates(db_conn, monkeypatch):
    m = mr.RefreshMarkRepository()
    m.mark(["quote:AAPL", "quote:MSFT"], timeout_s=120, now=T0, conn=db_conn)
    m.clear(["quote:AAPL"], error="no quote", now=T0 + timedelta(seconds=5), conn=db_conn)
    m.clear(["quote:MSFT"], now=T0 + timedelta(seconds=5), conn=db_conn)
    marks = m.error_marks(["quote:AAPL", "quote:MSFT", "quote:X"], conn=db_conn)
    assert marks == {"quote:AAPL": ("no quote", T0 + timedelta(seconds=5))}
    calls = []
    real = m.error_marks
    monkeypatch.setattr(m, "error_marks",
                        lambda keys, *, conn=None: calls.append(list(keys)) or real(keys, conn=conn))
    assert m.errors(["quote:AAPL"], conn=db_conn) == {"quote:AAPL": "no quote"}
    assert calls == [["quote:AAPL"]]                        # one read, not a second query
    m.mark(["quote:AAPL"], timeout_s=120, now=T0 + timedelta(seconds=10), conn=db_conn)
    assert real(["quote:AAPL"], conn=db_conn) == {}


def test_heartbeat_is_one_upserted_row(db_conn):
    h = mr.RefresherHeartbeatRepository()
    assert h.read(conn=db_conn) is None
    h.beat(cadence_s=30, session="regular", cycle_ms=850, last_error=None, now=T0, conn=db_conn)
    h.beat(cadence_s=300, session="extended", cycle_ms=None, last_error="boom",
           now=T0 + timedelta(seconds=30), conn=db_conn)
    assert h.read(conn=db_conn) == {"beat_at": T0 + timedelta(seconds=30), "cadence_s": 300.0,
                                    "session": "extended", "cycle_ms": None, "last_error": "boom",
                                    "rth_guard_mismatches": 0, "rth_guard_unexplained": 0}
    assert db_conn.execute(sa.text("select count(*) from refresher_heartbeat")).scalar() == 1


def test_accessors_are_singletons():
    for accessor in (mr.quote_currency_repo, mr.refresh_queue_repo,
                     mr.refresh_mark_repo, mr.refresher_heartbeat_repo):
        assert accessor() is accessor()


#: --- v266 V266-11: the RTH guard's heartbeat counters ------------------------------------

def _counters(h, conn):
    row = h.read(conn=conn)
    return row["rth_guard_mismatches"], row["rth_guard_unexplained"]


def test_rth_guard_mismatches_accumulate_across_beats(db_conn):
    h = mr.RefresherHeartbeatRepository()
    h.add_rth_guard_mismatches(2, conn=db_conn)          # no row yet: dropped, never inserted
    h.add_rth_guard_unexplained(5, conn=db_conn)
    assert h.read(conn=db_conn) is None
    h.beat(cadence_s=30, session="regular", cycle_ms=1, last_error=None, now=T0, conn=db_conn)
    assert _counters(h, db_conn) == (0, 0)
    h.add_rth_guard_mismatches(2, conn=db_conn)
    h.add_rth_guard_unexplained(3, conn=db_conn)
    h.beat(cadence_s=60, session="afterhours", cycle_ms=2, last_error=None,
           now=T0 + timedelta(seconds=30), conn=db_conn)   # a beat never resets them
    h.add_rth_guard_mismatches(1, conn=db_conn)
    assert _counters(h, db_conn) == (3, 3)


def test_rth_guard_counters_ignore_zero_and_negative(db_conn):
    h = mr.RefresherHeartbeatRepository()
    h.beat(cadence_s=30, session="regular", cycle_ms=1, last_error=None, now=T0, conn=db_conn)
    h.add_rth_guard_mismatches(4, conn=db_conn)
    for n in (0, -3):
        h.add_rth_guard_mismatches(n, conn=db_conn)
        h.add_rth_guard_unexplained(n, conn=db_conn)
    assert _counters(h, db_conn) == (4, 0)


def test_rth_guard_counters_are_not_null_with_a_zero_default(db_conn):
    db_conn.execute(sa.text(
        "insert into refresher_heartbeat (key, beat_at, cadence_s, session) "
        "values ('other', now(), 30, 'regular')"))
    row = db_conn.execute(sa.text(
        "select rth_guard_mismatches, rth_guard_unexplained from refresher_heartbeat "
        "where key = 'other'")).one()
    assert tuple(row) == (0, 0)


def _heartbeat_columns(connection) -> set[str]:
    return {c["name"] for c in sa.inspect(connection).get_columns("refresher_heartbeat")}


def test_v266_001_downgrade_drops_both_counters_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    names = {"rth_guard_mismatches", "rth_guard_unexplained"}
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        assert names <= _heartbeat_columns(connection)
        downgrade(cfg, ScriptDirectory.from_config(cfg).get_revision("v266_001").down_revision)
        remaining = _heartbeat_columns(connection)
        assert not names & remaining and "cadence_s" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert names <= _heartbeat_columns(connection)
