"""v273: NotifyQueueRepository.fill_full_payload and rehold -- the three-phase
alert row (spec § Three-phase outbox) against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
LEASE_UNTIL = NOW + timedelta(seconds=60)
FULL = {"embed": {"title": "AAPL full"}, "chart_path": "/c/a.png",
        "stages": {"render_s": 4.2, "embed_s": 0.3}}


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _alert_row(db_conn, *, full_pending=True, leased=False, attempt_count=0, **event_over):
    """An alert row past fill_simple (full_pending True) or a plain v263 row
    (full_pending=None leaves the key out). leased=True gives it lease token "t1"."""
    repo, plan_id, stamp = NotifyQueueRepository(), f"v273-{uuid4()}", NOW.isoformat()
    payload = dict(plan_id=plan_id, ticker="AAPL", occurred_at=stamp, analysed_at=1000.5,
                   embed=None, simple_embed={"title": "AAPL simple"}, chart_path=None)
    if full_pending is not None:
        payload["full_pending"] = full_pending
    event = make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
                       occurred_at=stamp, payload=payload)
    event.update(next_attempt_at=NOW.isoformat(), attempt_count=attempt_count)
    if leased:
        event.update(lease_token="t1", lease_owner="w", lease_until=LEASE_UNTIL.isoformat())
    event.update(event_over)
    repo.enqueue(event, conn=db_conn)
    return repo, event["event_id"]


# --- fill_full_payload -----------------------------------------------------------

def test_the_full_part_lands_on_a_leased_row_and_leaves_its_lease_alone(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=2)
    at = NOW + timedelta(seconds=5)
    assert repo.fill_full_payload(event_id, FULL, now=at, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] == {"title": "AAPL full"}
    assert row["payload"]["chart_path"] == "/c/a.png"
    assert row["payload"]["stages"] == {"render_s": 4.2, "embed_s": 0.3}
    assert row["payload"]["full_pending"] is False
    assert row["payload"]["full_ready_at"] == at.isoformat()
    assert (row["lease_token"], row["lease_owner"]) == ("t1", "w")
    assert _at(row["lease_until"]) == LEASE_UNTIL
    assert row["attempt_count"] == 2


def test_the_full_part_keeps_the_simple_embed_and_the_analysed_stamp(db_conn):
    repo, event_id = _alert_row(db_conn)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["simple_embed"] == {"title": "AAPL simple"}
    assert payload["analysed_at"] == 1000.5 and payload["ticker"] == "AAPL"


def test_an_unleased_held_row_becomes_due_when_the_full_part_lands(db_conn):
    held = (NOW + timedelta(seconds=120)).isoformat()
    repo, event_id = _alert_row(db_conn, next_attempt_at=held)
    at = NOW + timedelta(seconds=8)
    assert repo.fill_full_payload(event_id, FULL, now=at, conn=db_conn) is True
    assert _at(_row(repo, db_conn, event_id)["next_attempt_at"]) == at


def test_a_delivered_row_refuses_the_full_part(db_conn):
    repo, event_id = _alert_row(db_conn, delivered_at=NOW.isoformat(), delivered_message_id="9")
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is False


def test_a_v263_row_without_full_pending_refuses_the_full_part(db_conn):
    repo, event_id = _alert_row(db_conn, full_pending=None)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is False
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["embed"] is None and "full_pending" not in payload


def test_a_second_full_fill_is_refused_and_the_first_stays(db_conn):
    repo, event_id = _alert_row(db_conn)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    later = NOW + timedelta(seconds=30)
    assert repo.fill_full_payload(event_id, {"embed": {"title": "other"}}, now=later,
                                  conn=db_conn) is False
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["embed"] == {"title": "AAPL full"} and payload["full_ready_at"] == NOW.isoformat()


def test_an_unknown_event_refuses_the_full_part(db_conn):
    assert NotifyQueueRepository().fill_full_payload("nope", FULL, now=NOW, conn=db_conn) is False


def test_a_full_part_that_breaks_the_payload_writes_nothing(db_conn):
    repo, event_id = _alert_row(db_conn)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.fill_full_payload(event_id, {"embed": "x"}, now=NOW, conn=db_conn)
    assert _row(repo, db_conn, event_id)["payload"]["full_pending"] is True


def test_a_naive_clock_is_refused_by_the_full_fill(db_conn):
    repo, event_id = _alert_row(db_conn)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.fill_full_payload(event_id, FULL, now=NOW.replace(tzinfo=None), conn=db_conn)


# --- rehold ------------------------------------------------------------------

MARKS = {"mirror_posted": True, "simple_done_at": 1004.5}


def test_rehold_holds_a_pending_row_and_gives_the_attempt_back(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, updates=MARKS, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert _at(row["next_attempt_at"]) == NOW + timedelta(seconds=120)
    assert row["attempt_count"] == 0
    assert (row["lease_token"], row["lease_owner"], row["lease_until"]) == (None, None, None)
    assert row["payload"]["mirror_posted"] is True and row["payload"]["simple_done_at"] == 1004.5
    assert row["delivered_at"] is None


def test_rehold_is_due_now_when_the_full_part_landed_during_the_post(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    at = NOW + timedelta(seconds=2)
    assert repo.rehold(event_id, "t1", now=at, hold_s=120, updates=MARKS, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert _at(row["next_attempt_at"]) == at
    assert row["payload"]["embed"] == {"title": "AAPL full"} and row["payload"]["mirror_posted"] is True


def test_rehold_never_takes_the_attempt_count_below_zero(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=0)
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, conn=db_conn) is True
    assert _row(repo, db_conn, event_id)["attempt_count"] == 0


def test_rehold_without_updates_leaves_the_payload(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=3)
    before = _row(repo, db_conn, event_id)["payload"]
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=90, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"] == before and row["attempt_count"] == 2


@pytest.mark.parametrize("token,at", [("other", NOW), ("t1", LEASE_UNTIL + timedelta(seconds=1))])
def test_rehold_of_a_row_it_does_not_own_changes_nothing(db_conn, token, at):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.rehold(event_id, token, now=at, hold_s=120, updates=MARKS, conn=db_conn) is False
    row = _row(repo, db_conn, event_id)
    assert row["lease_token"] == "t1" and row["attempt_count"] == 1
    assert "mirror_posted" not in row["payload"]


def test_rehold_of_a_delivered_row_is_refused(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, delivered_at=NOW.isoformat(),
                                delivered_message_id="9")
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, conn=db_conn) is False


@pytest.mark.parametrize("token,hold_s", [("", 120), ("t1", -1)])
def test_rehold_refuses_a_bad_retry_state(db_conn, token, hold_s):
    repo, event_id = _alert_row(db_conn, leased=True)
    with pytest.raises(ValueError, match="invalid_retry_state"):
        repo.rehold(event_id, token, now=NOW, hold_s=hold_s, conn=db_conn)


def test_rehold_refuses_a_naive_clock(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.rehold(event_id, "t1", now=NOW.replace(tzinfo=None), hold_s=120, conn=db_conn)


def test_rehold_with_a_bad_update_writes_nothing(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.rehold(event_id, "t1", now=NOW, hold_s=120, updates={"embed": 5}, conn=db_conn)
    row = _row(repo, db_conn, event_id)
    assert row["lease_token"] == "t1" and row["attempt_count"] == 1
