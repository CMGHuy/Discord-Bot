"""v276: hand-off fencing, delivered results that beat an expired lease, and the
v273 simple phase applied from a Java result -- against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.commands.scanning import alert_delivery
from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(seconds=20)


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp=NOW):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id="P1", trade_id=None,
                     prior_status="PENDING", new_status="CANCELLED", reason="manual",
                     occurred_at=at))


def _alert(full_pending=True, stamp=NOW):
    plan_id, at = f"v276-{uuid4()}", stamp.isoformat()
    return make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
        occurred_at=at,
        payload=dict(plan_id=plan_id, ticker="AAPL", occurred_at=at, analysed_at=1000.5,
                     embed=None, simple_embed=None, chart_path=None,
                     full_pending=full_pending))


def _handed_off(repo, conn, event):
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("relay", now=NOW, conn=conn)
    assert repo.hand_off(event["event_id"], claim["lease_token"], now=NOW,
                         deadline=DEADLINE, held_max_s=300, conn=conn)
    return claim


def test_keys_match_the_delivery_module():
    assert nq.MIRROR_POSTED_KEY == alert_delivery.MIRROR_POSTED
    assert nq.SIMPLE_DONE_AT_KEY == alert_delivery.SIMPLE_DONE_AT
    assert nq.HANDOFF_GRACE_S == 15


def test_hand_off_replaces_the_claim_lease_and_gives_the_attempt_back(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    claim = _handed_off(repo, db_conn, event)
    row = _row(repo, db_conn, event["event_id"])
    assert _at(row["lease_until"]) == DEADLINE + timedelta(seconds=15)   # not NOW + 120
    assert row["lease_token"] == claim["lease_token"]
    assert row["attempt_count"] == 0
    assert row["payload"][nq.HANDED_OFF_AT] == NOW.isoformat()
    assert row["payload"][nq.HANDOFF_DEADLINE] == DEADLINE.isoformat()
    assert row["payload"][nq.HELD_UNTIL] == (NOW + timedelta(seconds=300)).isoformat()
    assert row["payload"]["reason"] == "manual"                  # merged, not replaced
    assert repo.claim_one("other", now=NOW + timedelta(seconds=34), conn=db_conn) is None


def test_hand_off_is_fenced_on_token_lease_and_delivery(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert not repo.hand_off(event["event_id"], "not-the-token", now=NOW,
                             deadline=DEADLINE, held_max_s=300, conn=db_conn)
    late = NOW + timedelta(seconds=121)
    assert not repo.hand_off(event["event_id"], claim["lease_token"], now=late,
                             deadline=late + timedelta(seconds=20), held_max_s=300, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["attempt_count"] == 1   # untouched


@pytest.mark.parametrize("now, deadline, held", [
    (NOW.replace(tzinfo=None), DEADLINE, 300), (NOW, NOW, 300), (NOW, DEADLINE, -1)])
def test_hand_off_rejects_bad_arguments(db_conn, now, deadline, held):
    with pytest.raises(ValueError):
        NotifyQueueRepository().hand_off("E", "tok", now=now, deadline=deadline,
                                         held_max_s=held, conn=db_conn)


def test_mark_owned_merges_the_marks_and_keeps_the_claim(db_conn):
    repo, event = NotifyQueueRepository(), _alert(full_pending=False)
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    marks = {alert_delivery.SIMPLE_DONE_AT: 5000.0, alert_delivery.MIRROR_POSTED: True}
    assert repo.mark_owned(event["event_id"], claim["lease_token"], marks, now=NOW, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["payload"] == {**claim["payload"], **marks}
    assert alert_delivery.envelope_phase(row["payload"]) == "full"
    for key in ("lease_token", "lease_until", "attempt_count", "next_attempt_at"):
        assert row[key] == claim[key]


@pytest.mark.parametrize("token, at", [("not-the-token", NOW), (None, NOW + timedelta(seconds=121))])
def test_mark_owned_is_fenced_on_token_and_lease(db_conn, token, at):
    repo, event = NotifyQueueRepository(), _alert(full_pending=False)
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert not repo.mark_owned(event["event_id"], token or claim["lease_token"],
                               {alert_delivery.SIMPLE_DONE_AT: 5000.0}, now=at, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["payload"] == claim["payload"]


def test_record_delivered_wins_over_an_expired_lease(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    later = NOW + timedelta(seconds=60)                          # lease ended at +35 s
    assert repo.record_delivered(event["event_id"], ["m1", 222], now=later, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert _at(row["delivered_at"]) == later
    assert row["delivered_message_id"] == "222"
    assert row[nq.DELIVERED_MESSAGE_IDS] == ["m1", "222"]
    assert row["lease_token"] is None and row["lease_until"] is None
    assert row["blocked"] is False and row["last_error"] is None
    assert repo.pending(conn=db_conn) == 0


def test_record_delivered_beats_a_reclaim_by_another_worker(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    later = NOW + timedelta(seconds=40)
    second = repo.claim_one("python", now=later, conn=db_conn)
    assert repo.record_delivered(event["event_id"], ["m1"], now=later, conn=db_conn)
    assert not repo.acknowledge(event["event_id"], second["lease_token"], "dup",
                                now=later, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["delivered_message_id"] == "m1"


def test_record_delivered_is_idempotent_and_needs_ids(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert repo.record_delivered(event["event_id"], ["m1"], now=NOW, conn=db_conn)
    before = _row(repo, db_conn, event["event_id"])
    assert not repo.record_delivered(event["event_id"], ["m9"], now=NOW, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"]) == before
    assert not repo.record_delivered("no-such-event", ["m1"], now=NOW, conn=db_conn)
    for bad in ([], [""], ["m1", " "]):
        with pytest.raises(ValueError, match="ack_identity_required"):
            repo.record_delivered(event["event_id"], bad, now=NOW, conn=db_conn)


def test_record_phase_delivered_holds_the_row_for_its_full_part(db_conn):
    repo, event = NotifyQueueRepository(), _alert(full_pending=True)
    _handed_off(repo, db_conn, event)
    acked = NOW + timedelta(seconds=50)                          # past the lease: still applied
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=acked,
                                       hold_s=45, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["payload"][nq.MIRROR_POSTED_KEY] is True
    assert row["payload"][nq.MIRROR_MESSAGE_ID] == "mirror-1"
    assert row["payload"][nq.SIMPLE_DONE_AT_KEY] == acked.timestamp()   # v273 stores a float
    assert nq.HELD_UNTIL not in row["payload"]
    assert row["payload"][nq.HANDED_OFF_AT] == NOW.isoformat()   # "ever handed off" stays
    assert _at(row["next_attempt_at"]) == acked + timedelta(seconds=45)
    assert row["lease_token"] is None and row["delivered_at"] is None
    assert row["attempt_count"] == 0


def test_record_phase_delivered_is_due_at_once_when_the_full_part_is_ready(db_conn):
    repo, event = NotifyQueueRepository(), _alert(full_pending=False)
    _handed_off(repo, db_conn, event)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    assert _at(_row(repo, db_conn, event["event_id"])["next_attempt_at"]) == NOW


def test_record_phase_delivered_keeps_earlier_failures_counted(db_conn):
    repo, event = NotifyQueueRepository(), _alert()
    repo.enqueue(event, conn=db_conn)
    first = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert repo.reschedule(event["event_id"], first["lease_token"], now=NOW, delay_s=0,
                           error_code="timeout", blocked=False, conn=db_conn)
    second = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert second["attempt_count"] == 2
    assert repo.hand_off(event["event_id"], second["lease_token"], now=NOW,
                         deadline=DEADLINE, held_max_s=300, conn=db_conn)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["attempt_count"] == 1   # the one failure


def test_record_phase_delivered_replay_and_delivered_rows_change_nothing(db_conn):
    repo, event = NotifyQueueRepository(), _alert()
    _handed_off(repo, db_conn, event)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    before = _row(repo, db_conn, event["event_id"])
    later = NOW + timedelta(seconds=5)
    assert not repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=later,
                                           hold_s=45, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"]) == before
    assert repo.record_delivered(event["event_id"], ["full-1"], now=later, conn=db_conn)
    assert not repo.record_phase_delivered(event["event_id"], ["mirror-2"], now=later,
                                           hold_s=45, conn=db_conn)


def test_record_phase_delivered_rejects_a_negative_hold(db_conn):
    with pytest.raises(ValueError, match="invalid_retry_state"):
        NotifyQueueRepository().record_phase_delivered("E", ["mirror-1"], now=NOW,
                                                       hold_s=-1, conn=db_conn)
