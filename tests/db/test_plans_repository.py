"""PlanRepository keeps PlanStore's status semantics and full documents."""
import pytest

from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.planning.plan_engine import PlanStatus


@pytest.fixture
def repo():
    return PlanRepository()


def _plan(plan_id, status=PlanStatus.PENDING, **overrides):
    row = {"plan_id": plan_id, "ticker": "AAPL", "strategy": "RSI", "horizon_key": "2w",
           "status": status, "created_at": "2026-01-02T15:00:00+00:00",
           "entry": 100.0, "stop_loss": 95.0}
    row.update(overrides)
    return row


def test_open_plans_covers_pending_active_and_partial(repo, db_conn):
    for index, status in enumerate((PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL)):
        repo.insert(_plan(f"P{index}", status=status), conn=db_conn)
    repo.insert(_plan("CLOSED", status=PlanStatus.CLOSED), conn=db_conn)
    assert {row["plan_id"] for row in repo.open_plans(conn=db_conn)} == {"P0", "P1", "P2"}


def test_open_statuses_are_plan_store_statuses(repo):
    from swingbot.core.planning.plan_store import _OPEN_STATUSES
    assert set(repo.OPEN_STATUSES) == set(_OPEN_STATUSES)


def test_by_ticker_is_case_insensitive(repo, db_conn):
    repo.insert(_plan("P1", ticker="AAPL"), conn=db_conn)
    repo.insert(_plan("P2", ticker="MSFT"), conn=db_conn)
    assert [row["plan_id"] for row in repo.by_ticker("aapl", conn=db_conn)] == ["P1"]


def test_full_plan_document_round_trips(repo, db_conn):
    from tests.db_diff import diff_records
    record = _plan("P1", legs=[{"fraction": 0.5, "r": 1.0}], take_profit=110.0,
                   confidence={"level": 4, "score": 71}, notified_stop=101.5,
                   issued_at="2026-09-15T14:31:07+00:00",
                   pending_notice={"transition": "closed", "detail": {"reason": "loss"}})
    repo.insert(record, conn=db_conn)
    assert diff_records(record, repo.get("P1", conn=db_conn)) == []


def test_version_moves_on_insert_update_and_delete(repo, db_conn):
    empty = repo.version(conn=db_conn)
    assert empty == (0, None)
    repo.insert(_plan("P1"), conn=db_conn)
    inserted = repo.version(conn=db_conn)
    repo.upsert(_plan("P1", status=PlanStatus.ACTIVE), conn=db_conn)
    updated = repo.version(conn=db_conn)
    repo.delete("P1", conn=db_conn)
    assert len({empty, inserted, updated, repo.version(conn=db_conn)}) >= 3
    assert inserted != updated


def _ids(rows):
    return [row["plan_id"] for row in rows]


def test_list_all_orders_by_one_expression_or_by_several(repo, db_conn):
    from swingbot.core.db.schema import plans
    for plan_id, ticker in (("P1", "MSFT"), ("P2", "AAPL"), ("P3", "MSFT")):
        repo.insert(_plan(plan_id, ticker=ticker), conn=db_conn)
    assert _ids(repo.list_all(conn=db_conn, order_by=plans.c.plan_id.desc())) == ["P3", "P2", "P1"]
    assert _ids(repo.list_all(conn=db_conn, order_by=(plans.c.ticker.asc(), plans.c.plan_id.desc()))) == [
        "P2", "P3", "P1"]


def test_open_ordered_is_oldest_first_then_plan_id(repo, db_conn):
    """Same-day plans share a date-only created_at, so the id breaks the tie."""
    repo.insert(_plan("B", status=PlanStatus.PARTIAL, created_at="2026-01-02"), conn=db_conn)
    repo.insert(_plan("C", status=PlanStatus.PENDING, created_at="2026-01-01"), conn=db_conn)
    repo.insert(_plan("A", status=PlanStatus.ACTIVE, created_at="2026-01-02"), conn=db_conn)
    repo.insert(_plan("X", status=PlanStatus.CLOSED, created_at="2025-12-31"), conn=db_conn)
    repo.insert(_plan("Y", status=PlanStatus.CANCELLED, created_at="2025-12-31"), conn=db_conn)
    assert _ids(repo.open_ordered(conn=db_conn)) == ["C", "A", "B"]


def test_owing_notices_drops_only_the_empty_forms(repo, db_conn):
    fields = ("pending_notice", "pending_time_notices")
    repo.insert(_plan("ABSENT"), conn=db_conn)
    for field in fields:
        for index, empty in enumerate((None, {}, [], "")):
            repo.insert(_plan(f"EMPTY-{field}-{index}", **{field: empty}), conn=db_conn)
    repo.insert(_plan("BOTH-EMPTY", pending_notice=None, pending_time_notices=[]), conn=db_conn)
    notice = {"transition": "closed", "detail": {"reason": "loss"}}
    repo.insert(_plan("N1", status=PlanStatus.CLOSED, pending_notice=notice), conn=db_conn)
    repo.insert(_plan("N2", status=PlanStatus.CANCELLED, pending_notice=None,
                      pending_time_notices=[{"id": "n"}]), conn=db_conn)
    # Python calls these falsy, SQL does not judge them: a doubtful row is read.
    repo.insert(_plan("N3", pending_notice=False), conn=db_conn)
    repo.insert(_plan("N4", pending_time_notices=0), conn=db_conn)
    assert _ids(repo.owing_notices(conn=db_conn)) == ["N1", "N2", "N3", "N4"]


def test_for_ticker_is_exact_covers_every_status_and_is_oldest_first(repo, db_conn):
    repo.insert(_plan("P2", status=PlanStatus.CLOSED), conn=db_conn)
    repo.insert(_plan("P1", status=PlanStatus.ACTIVE), conn=db_conn)
    repo.insert(_plan("P0", created_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_plan("OTHER", ticker="MSFT"), conn=db_conn)
    assert _ids(repo.for_ticker("AAPL", conn=db_conn)) == ["P1", "P2", "P0"]
    assert repo.for_ticker("aapl", conn=db_conn) == []


def test_the_narrow_queries_answer_an_empty_table_with_an_empty_list(repo, db_conn):
    assert repo.open_ordered(conn=db_conn) == repo.owing_notices(conn=db_conn) == []
    assert repo.for_ticker("AAPL", conn=db_conn) == []
