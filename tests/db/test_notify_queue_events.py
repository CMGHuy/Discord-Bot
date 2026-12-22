"""v276: the publish marks the plan-event publisher writes, the rows it reads,
and the prune cutoff that keeps an unpublished row until its event is out."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=1)
PRUNE_AT = LATER + timedelta(days=8)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id=f"P-{uuid4()}",
                     trade_id=None, prior_status="PENDING", new_status="CANCELLED",
                     reason="manual", occurred_at=at))


def _delivered(repo, conn, stamp):
    event = _transition(stamp)
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("python", now=LATER, conn=conn)
    assert claim["event_id"] == event["event_id"]
    assert repo.acknowledge(event["event_id"], claim["lease_token"], "m1", now=LATER, conn=conn)
    return event


def test_mark_event_published_marks_any_row_once(db_conn):
    repo = NotifyQueueRepository()
    done = _delivered(repo, db_conn, NOW - timedelta(seconds=1))  # first: the claim sees only it
    pending = _transition(NOW)
    repo.enqueue(pending, conn=db_conn)
    payload = _row(repo, db_conn, pending["event_id"])["payload"]
    assert repo.mark_event_published(pending["event_id"], now=NOW, conn=db_conn)
    row = _row(repo, db_conn, pending["event_id"])
    assert row[nq.EVENT_PUBLISHED_AT] == NOW.isoformat()
    assert row["payload"] == payload                             # outside payload
    assert not repo.mark_event_published(pending["event_id"], now=LATER, conn=db_conn)
    assert _row(repo, db_conn, pending["event_id"])[nq.EVENT_PUBLISHED_AT] == NOW.isoformat()
    assert repo.mark_event_published(done["event_id"], now=LATER, conn=db_conn)
    assert not repo.mark_event_published("no-such-event", now=NOW, conn=db_conn)


def test_unpublished_reads_from_the_cutoff_in_queue_order(db_conn):
    repo = NotifyQueueRepository()
    delivered = _delivered(repo, db_conn, NOW + timedelta(seconds=1))  # first: the claim sees only it
    before = _transition(NOW - timedelta(seconds=10))
    first, published = _transition(NOW), _transition(NOW + timedelta(seconds=2))
    for event in (before, first, published):
        repo.enqueue(event, conn=db_conn)
    assert repo.mark_event_published(published["event_id"], now=NOW, conn=db_conn)
    since = NOW - timedelta(seconds=5)
    rows = repo.unpublished(since=since, conn=db_conn)
    assert [row["event_id"] for row in rows] == [first["event_id"], delivered["event_id"]]
    assert [r["event_id"] for r in repo.unpublished(since=since, limit=1, conn=db_conn)] == [
        first["event_id"]]
    assert repo.unpublished(since=NOW + timedelta(days=1), conn=db_conn) == []


@pytest.mark.parametrize("since, limit", [(NOW.replace(tzinfo=None), 50), (NOW, 0)])
def test_unpublished_rejects_bad_arguments(db_conn, since, limit):
    with pytest.raises(ValueError):
        NotifyQueueRepository().unpublished(since=since, limit=limit, conn=db_conn)


def test_prune_keeps_unpublished_rows_at_or_after_the_cutoff(db_conn):
    repo = NotifyQueueRepository()
    old = _delivered(repo, db_conn, NOW - timedelta(hours=1))     # before the cutoff
    at_cutoff = _delivered(repo, db_conn, NOW)                    # unpublished: kept
    published = _delivered(repo, db_conn, NOW + timedelta(seconds=1))
    assert repo.mark_event_published(published["event_id"], now=LATER, conn=db_conn)
    assert repo.prune_delivered(now=PRUNE_AT, publish_since=NOW, conn=db_conn) == 2
    left = repo.list_all(conn=db_conn, where=queue.c.event_id.in_(
        [old["event_id"], at_cutoff["event_id"], published["event_id"]]))
    assert [row["event_id"] for row in left] == [at_cutoff["event_id"]]
    assert repo.prune_delivered(now=PRUNE_AT, conn=db_conn) == 1  # publishing off: today's rule
