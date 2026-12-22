"""v276: the held-row claim filter (fencing rules 4-5), the hand-off status the
ops watch reads, the ordering-gate query and the one-cycle `direct_once`."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(seconds=20)          # lease_until = NOW + 35 s


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp=NOW, plan_id="P1"):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id=plan_id, trade_id=None,
                     prior_status="PENDING", new_status="CANCELLED", reason="manual",
                     occurred_at=at))


def _handed_off(repo, conn, event, *, at=NOW, deadline=DEADLINE):
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("relay", now=at, conn=conn)
    assert claim["event_id"] == event["event_id"]
    assert repo.hand_off(event["event_id"], claim["lease_token"], now=at,
                         deadline=deadline, held_max_s=300, conn=conn)
    return claim


def test_an_unhealthy_consumer_holds_a_handed_off_row_up_to_held_until(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    after_lease = NOW + timedelta(seconds=40)
    assert repo.claim_one("python", now=after_lease, results_healthy=False, conn=db_conn) is None
    bounded = NOW + timedelta(seconds=300)                       # rule 5: the wait is bounded
    claim = repo.claim_one("python", now=bounded, results_healthy=False, conn=db_conn)
    assert claim["event_id"] == event["event_id"]


def test_a_healthy_consumer_reclaims_after_the_lease(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert repo.claim_one("python", now=NOW + timedelta(seconds=34), conn=db_conn) is None
    claim = repo.claim_one("python", now=NOW + timedelta(seconds=35), conn=db_conn)
    assert claim["event_id"] == event["event_id"]


@pytest.mark.parametrize("held_value", ["absent", None])
def test_legacy_rows_stay_claimable_while_the_consumer_is_unhealthy(db_conn, held_value):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    if held_value is None:
        assert repo.mark_payload(event["event_id"], {nq.HELD_UNTIL: None}, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, results_healthy=False, conn=db_conn)
    assert claim is not None and claim["event_id"] == event["event_id"]


def test_a_held_row_never_blocks_the_rows_behind_it(db_conn):
    repo = NotifyQueueRepository()
    held = _transition(stamp=NOW - timedelta(seconds=10), plan_id="P-held")
    _handed_off(repo, db_conn, held, at=NOW - timedelta(seconds=10),
                deadline=NOW + timedelta(seconds=10))
    behind = _transition(plan_id="P-behind")
    repo.enqueue(behind, conn=db_conn)
    claim = repo.claim_one("python", now=NOW + timedelta(seconds=30),
                           results_healthy=False, conn=db_conn)
    assert claim["event_id"] == behind["event_id"]


def test_get_reads_any_row(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    assert repo.get(event["event_id"], conn=db_conn) is None
    repo.enqueue(event, conn=db_conn)
    assert repo.get(event["event_id"], conn=db_conn)["payload"]["plan_id"] == "P1"


def test_defer_spends_no_attempt_and_keeps_the_error(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert not repo.defer(event["event_id"], "stale", now=NOW, delay_s=1, conn=db_conn)
    assert repo.defer(event["event_id"], claim["lease_token"], now=NOW, delay_s=1, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["attempt_count"] == 0
    assert _at(row["next_attempt_at"]) == NOW + timedelta(seconds=1)
    assert row["lease_token"] is None and row["last_error"] is None
    with pytest.raises(ValueError):
        repo.defer(event["event_id"], "tok", now=NOW, delay_s=-1, conn=db_conn)


def _assert_result_payload(payload):
    assert payload[nq.DIRECT_ONCE] is True
    assert payload[nq.MIRROR_MESSAGE_ID] == "m1"
    assert nq.HELD_UNTIL not in payload
    assert payload[nq.HANDED_OFF_AT] == NOW.isoformat()


def test_reschedule_handoff_counts_the_attempt_and_releases_the_hold(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    claim = _handed_off(repo, db_conn, event)
    at = NOW + timedelta(seconds=10)
    assert repo.reschedule_handoff(event["event_id"], claim["lease_token"], now=at,
        delay_s=15, error_code="discord_5xx", direct_once=True,
        updates={nq.MIRROR_MESSAGE_ID: "m1"}, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["attempt_count"] == 1                 # claim +1, hand_off -1, failed result +1
    _assert_result_payload(row["payload"])
    assert row["last_error"] == "discord_5xx" and row["blocked"] is False
    assert _at(row["next_attempt_at"]) == at + timedelta(seconds=15)
    assert row["lease_token"] is None
    claim = repo.claim_one("python", now=at + timedelta(seconds=15),
                           results_healthy=False, conn=db_conn)
    assert claim["event_id"] == event["event_id"]   # the result was applied: not held


def test_reschedule_handoff_is_fenced_and_validated(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert not repo.reschedule_handoff(event["event_id"], "stale", now=NOW, delay_s=0,
                                       error_code="expired", conn=db_conn)
    with pytest.raises(ValueError, match="invalid_retry_state"):
        repo.reschedule_handoff(event["event_id"], "tok", now=NOW, delay_s=0,
                                error_code="Bad Code", conn=db_conn)


def test_direct_once_is_spent_by_acknowledge_and_reschedule_but_not_defer(db_conn):
    repo = NotifyQueueRepository()
    acked, retried = _transition(plan_id="P-a"), _transition(plan_id="P-r")
    for event in (acked, retried):
        repo.enqueue(event, conn=db_conn)
        assert repo.mark_payload(event["event_id"], {nq.DIRECT_ONCE: True}, conn=db_conn)
    first = repo.claim_one("python", now=NOW, conn=db_conn)
    assert repo.defer(first["event_id"], first["lease_token"], now=NOW, delay_s=0, conn=db_conn)
    assert _row(repo, db_conn, first["event_id"])["payload"][nq.DIRECT_ONCE] is True
    by_id = {}
    for _ in range(2):
        claim = repo.claim_one("python", now=NOW, conn=db_conn)
        by_id[claim["event_id"]] = claim["lease_token"]
    assert repo.acknowledge(acked["event_id"], by_id[acked["event_id"]], "m1",
                            now=NOW, conn=db_conn)
    assert repo.reschedule(retried["event_id"], by_id[retried["event_id"]], now=NOW,
                           delay_s=5, error_code="timeout", blocked=False, conn=db_conn)
    for event in (acked, retried):
        assert nq.DIRECT_ONCE not in _row(repo, db_conn, event["event_id"])["payload"]


def test_handoff_status_counts_in_flight_held_and_the_oldest_due(db_conn):
    repo = NotifyQueueRepository()
    assert repo.handoff_status(now=NOW, conn=db_conn) == dict(
        handed_off=0, in_flight=0, held=0, oldest_due_s=None)
    done = _transition(plan_id="P-done")
    _handed_off(repo, db_conn, done)
    assert repo.record_delivered(done["event_id"], ["m1"], now=NOW, conn=db_conn)
    reclaimed = _transition(plan_id="P-reclaimed")
    _handed_off(repo, db_conn, reclaimed)                        # lease ends NOW + 35 s
    one = NOW + timedelta(seconds=1)
    held = _transition(stamp=one, plan_id="P-held")
    _handed_off(repo, db_conn, held, at=one, deadline=one + timedelta(seconds=20))  # lease +36 s
    again = repo.claim_one("python", now=NOW + timedelta(seconds=35), conn=db_conn)
    assert again["event_id"] == reclaimed["event_id"]           # Python re-claims: 120 s lease
    at = NOW + timedelta(seconds=40)
    flying = _transition(stamp=at, plan_id="P-flying")
    repo.enqueue(flying, conn=db_conn)
    claim = repo.claim_one("relay", now=at, results_healthy=False, conn=db_conn)
    assert claim["event_id"] == flying["event_id"]              # `held` is held, so skipped
    assert repo.hand_off(flying["event_id"], claim["lease_token"], now=at,
                         deadline=at + timedelta(seconds=20), held_max_s=300, conn=db_conn)
    late = _transition(stamp=NOW - timedelta(seconds=200), plan_id="P-late")
    repo.enqueue(late, conn=db_conn)                             # due since NOW - 200 s
    assert repo.handoff_status(now=at, conn=db_conn) == dict(
        handed_off=3, in_flight=1, held=1, oldest_due_s=240.0)


def test_handoff_status_counts_a_held_row_whose_lease_was_cleared(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)                            # held until NOW + 300 s
    after_lease = NOW + timedelta(seconds=35)
    claim = repo.claim_one("python", now=after_lease, conn=db_conn)
    assert repo.defer(event["event_id"], claim["lease_token"], now=after_lease, delay_s=60,
                      conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["lease_until"] is None
    assert repo.handoff_status(now=after_lease, conn=db_conn) == dict(
        handed_off=1, in_flight=0, held=1, oldest_due_s=None)


def test_earlier_undelivered_orders_rows_of_one_plan(db_conn):
    repo, plan = NotifyQueueRepository(), f"P-{uuid4()}"
    first = _transition(stamp=NOW, plan_id=plan)
    second = _transition(stamp=NOW + timedelta(seconds=1), plan_id=plan)
    other = _transition(stamp=NOW - timedelta(seconds=5), plan_id=f"P-{uuid4()}")
    for event in (first, second, other):
        repo.enqueue(event, conn=db_conn)
    assert repo.earlier_undelivered(second, conn=db_conn)
    assert not repo.earlier_undelivered(first, conn=db_conn)
    assert not repo.earlier_undelivered(other, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, conn=db_conn)      # `other` is oldest
    assert repo.acknowledge(claim["event_id"], claim["lease_token"], "m0", now=NOW, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, conn=db_conn)
    assert claim["event_id"] == first["event_id"]
    assert repo.acknowledge(first["event_id"], claim["lease_token"], "m1", now=NOW, conn=db_conn)
    assert not repo.earlier_undelivered(second, conn=db_conn)


def test_earlier_undelivered_breaks_a_queued_at_tie_by_event_id(db_conn):
    repo, plan = NotifyQueueRepository(), f"P-{uuid4()}"
    pair = [_transition(stamp=NOW, plan_id=plan) for _ in range(2)]
    for event in pair:
        repo.enqueue(event, conn=db_conn)
    assert sorted(repo.earlier_undelivered(e, conn=db_conn) for e in pair) == [False, True]


def test_rows_without_a_plan_are_never_ordered(db_conn):
    status = dict(event_id="S1", kind="bear_regime", queued_at=NOW.isoformat(), payload={})
    assert NotifyQueueRepository().earlier_undelivered(status, conn=db_conn) is False
