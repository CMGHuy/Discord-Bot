"""v263: NotifyQueueRepository.fill_payload and the `alert` kind against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
HOLD = timedelta(seconds=120)


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _stub(db_conn, **event_over):
    """A held alert stub (V263-3b's stub_alert builds the same row)."""
    repo, plan_id, stamp = NotifyQueueRepository(), f"v263-{uuid4()}", NOW.isoformat()
    event = make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
                       occurred_at=stamp,
                       payload=dict(plan_id=plan_id, ticker="AAPL", occurred_at=stamp,
                                    analysed_at=1000.5, embed=None, simple_embed=None,
                                    chart_path=None))
    event["next_attempt_at"] = (NOW + HOLD).isoformat()
    event.update(event_over)
    repo.enqueue(event, conn=db_conn)
    return repo, event["event_id"]


def test_a_stub_is_stored_pending_and_held(db_conn):
    repo, event_id = _stub(db_conn)
    row = _row(repo, db_conn, event_id)
    assert row["kind"] == "alert" and row["payload"]["embed"] is None
    assert _at(row["next_attempt_at"]) == NOW + HOLD
    assert row["delivered_at"] is None


def test_fill_merges_the_render_fields_and_makes_the_row_due(db_conn):
    repo, event_id = _stub(db_conn)
    filled_at = NOW + timedelta(seconds=4)
    updates = {"embed": {"title": "AAPL"}, "simple_embed": None, "chart_path": "/c/a.png"}
    assert repo.fill_payload(event_id, updates, now=filled_at, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] == {"title": "AAPL"}
    assert row["payload"]["chart_path"] == "/c/a.png"
    assert row["payload"]["analysed_at"] == 1000.5 and row["payload"]["ticker"] == "AAPL"
    assert _at(row["next_attempt_at"]) == filled_at


def test_a_delivered_row_is_not_filled(db_conn):
    repo, event_id = _stub(db_conn, delivered_at=NOW.isoformat(), delivered_message_id="9")
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=NOW, conn=db_conn) is False


def test_a_leased_row_is_not_filled_until_its_lease_expires(db_conn):
    lease_until = NOW + timedelta(seconds=60)
    repo, event_id = _stub(db_conn, lease_token="t1", lease_owner="w",
                           lease_until=lease_until.isoformat())
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=NOW, conn=db_conn) is False
    later = lease_until + timedelta(seconds=1)
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=later, conn=db_conn) is True


def test_an_unknown_event_is_not_filled(db_conn):
    repo = NotifyQueueRepository()
    assert repo.fill_payload(str(uuid4()), {"chart_path": None}, now=NOW, conn=db_conn) is False


def test_a_bad_update_writes_nothing(db_conn):
    repo, event_id = _stub(db_conn)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.fill_payload(event_id, {"embed": "not a dict"}, now=NOW, conn=db_conn)
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] is None
    assert _at(row["next_attempt_at"]) == NOW + HOLD


def test_a_naive_clock_is_refused(db_conn):
    repo, event_id = _stub(db_conn)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.fill_payload(event_id, {}, now=NOW.replace(tzinfo=None), conn=db_conn)


def test_an_alert_row_counts_as_pending(db_conn):
    repo = NotifyQueueRepository()
    before = repo.pending(conn=db_conn)
    _stub(db_conn)
    assert repo.pending(conn=db_conn) == before + 1


class Bound:
    """The repository bound to the test's transaction, in the shape alert_outbox calls."""
    def __init__(self, repo, conn):
        self.repo, self.conn = repo, conn

    def enqueue(self, event):
        self.repo.enqueue(event, conn=self.conn)

    def fill_payload(self, event_id, updates, *, now):
        return self.repo.fill_payload(event_id, updates, now=now, conn=self.conn)


def test_stub_then_fill_through_the_outbox_module(db_conn):
    from types import SimpleNamespace
    from swingbot.core import presentation as ui
    from swingbot.core.presentation.kinds import Kind
    from swingbot.core.scanning import alert_outbox as ob
    repo = NotifyQueueRepository()
    plan = SimpleNamespace(plan_id=f"v263-{uuid4()}", ticker="AAPL")
    bound = Bound(repo, db_conn)
    event_id = ob.stub_alert(plan, analysed_at=1000.5, channel_id="42", repo=bound, now=NOW)
    assert _at(_row(repo, db_conn, event_id)["next_attempt_at"]) == NOW + HOLD
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    filled_at = NOW + timedelta(seconds=3)
    assert ob.fill_alert(event_id, (full, None, plan, None), repo=bound, now=filled_at) is True
    row = _row(repo, db_conn, event_id)
    assert ob.embed_from_doc(row["payload"]["embed"]).to_dict() == full.to_dict()
    assert row["payload"]["simple_embed"] is None
    assert _at(row["next_attempt_at"]) == filled_at


# --- mark_payload: a note on the row that changes neither its schedule nor its lease ---

def test_a_mark_merges_into_a_leased_row_and_keeps_its_lease_and_schedule(db_conn):
    lease_until = NOW + timedelta(seconds=60)
    repo, event_id = _stub(db_conn, lease_token="t1", lease_owner="w",
                           lease_until=lease_until.isoformat())
    assert repo.mark_payload(event_id, {"mirror_posted": True}, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["mirror_posted"] is True and row["payload"]["ticker"] == "AAPL"
    assert row["lease_token"] == "t1" and _at(row["lease_until"]) == lease_until
    assert _at(row["next_attempt_at"]) == NOW + HOLD


def test_a_delivered_or_unknown_row_is_not_marked(db_conn):
    repo, event_id = _stub(db_conn, delivered_at=NOW.isoformat(), delivered_message_id="9")
    assert repo.mark_payload(event_id, {"mirror_posted": True}, conn=db_conn) is False
    assert "mirror_posted" not in _row(repo, db_conn, event_id)["payload"]
    assert repo.mark_payload(str(uuid4()), {"mirror_posted": True}, conn=db_conn) is False


def test_a_mark_that_breaks_the_payload_writes_nothing(db_conn):
    repo, event_id = _stub(db_conn)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.mark_payload(event_id, {"embed": "not a dict"}, conn=db_conn)
    assert _row(repo, db_conn, event_id)["payload"]["embed"] is None
