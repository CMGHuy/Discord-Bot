"""v281: PlanStore fetches only the rows a question needs, and answers as before.

Each `_old_*` helper is the read it replaced: the whole table, filtered in Python.
Every replaced read also has its own assertion that the table is not loaded whole."""
import pytest

from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.infra import read_memo
from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan as _valid_plan

OPEN = (PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL)
CLOSE_NOTICE = {"transition": "closed", "at": "2026-07-12T15:00:00+00:00", "detail": {"reason": "loss"}}
TIME_NOTICE = {"id": "n1", "transition": "time_exit_due", "detail": {}}
ABSENT = object()
EMPTY_FORMS = [ABSENT, None, {}, [], ""]

READS = {
    "get_record": lambda store: store.get_record("ACTIVE"),
    "get": lambda store: store.get("ACTIVE"),
    "open_plans": lambda store: store.open_plans(),
    "owed_notices": lambda store: store.owed_notices(),
    "for_ticker": lambda store: store.for_ticker("AAPL"),
}


def _seed(plan_id, *, created_at="2026-07-11", **fields):
    """One plans row; a field given as ABSENT is left out of the document."""
    record = plan_to_dict(_valid_plan(plan_id=plan_id, created_at=created_at))
    record.update(fields)
    PlanRepository().upsert({k: v for k, v in record.items() if v is not ABSENT})


def _book():
    """Every status, two tickers, and notices owed on open and on terminal plans."""
    for status in (*OPEN, PlanStatus.CLOSED, PlanStatus.CANCELLED):
        _seed(status, status=status)
    _seed("MSFT-1", ticker="MSFT", status=PlanStatus.ACTIVE)
    _seed("OWED-OPEN", status=PlanStatus.ACTIVE, pending_time_notices=[TIME_NOTICE])
    _seed("OWED-CLOSED", status=PlanStatus.CLOSED, pending_notice=CLOSE_NOTICE)
    _seed("OWED-CANCELLED", status=PlanStatus.CANCELLED, pending_notice=CLOSE_NOTICE,
          pending_time_notices=[TIME_NOTICE])


def _by_id(plans):
    return {plan.plan_id: plan_to_dict(plan) for plan in plans}


def _old_open():
    return [plan for plan in PlanStore().all() if plan.status in OPEN]


def _old_owed():
    return [plan for plan in PlanStore().all() if plan.pending_notice or plan.pending_time_notices]


@pytest.fixture
def full_reads(monkeypatch):
    """The kwargs of every plans `list_all` that carries no filter."""
    seen, real = [], PlanRepository.list_all

    def spy(self, **kwargs):
        if kwargs.get("where") is None:
            seen.append(kwargs)
        return real(self, **kwargs)
    monkeypatch.setattr(PlanRepository, "list_all", spy)
    return seen


def test_every_narrow_read_equals_the_old_full_read():
    _book()
    store = PlanStore()
    whole = {record["plan_id"]: record for record in store.records()}
    assert {plan_id: store.get_record(plan_id) for plan_id in whole} == whole
    assert _by_id(store.open_plans()) == _by_id(_old_open())
    assert set(_by_id(store.open_plans())) == {*OPEN, "MSFT-1", "OWED-OPEN"}
    assert _by_id(store.owed_notices()) == _by_id(_old_owed())
    assert set(_by_id(store.owed_notices())) == {"OWED-OPEN", "OWED-CLOSED", "OWED-CANCELLED"}
    assert set(_by_id(store.for_ticker("MSFT"))) == {"MSFT-1"}
    assert set(_by_id(store.for_ticker("AAPL"))) == set(whole) - {"MSFT-1"}


def test_an_empty_table_and_an_unknown_id_are_empty_answers():
    store = PlanStore()
    assert (store.open_plans(), store.owed_notices(), store.for_ticker("AAPL")) == ([], [], [])
    assert store.get("ghost") is None and store.get_record("ghost") is None


def test_for_ticker_matches_exactly():
    _seed("P1", ticker="AAPL")
    assert PlanStore().for_ticker("aapl") == []


@pytest.mark.parametrize("empty", EMPTY_FORMS, ids=["absent", "null", "object", "list", "string"])
@pytest.mark.parametrize("field", ["pending_notice", "pending_time_notices"])
def test_no_empty_form_of_a_notice_field_owes_anything(field, empty):
    _seed("P1", status=PlanStatus.ACTIVE, **{field: empty})
    assert PlanStore().owed_notices() == [] == _old_owed()


def test_a_falsy_value_sql_does_not_exclude_is_read_and_then_dropped():
    _seed("ODD", status=PlanStatus.ACTIVE, pending_notice=False)
    assert [row["plan_id"] for row in PlanRepository().owing_notices()] == ["ODD"]
    assert PlanStore().owed_notices() == [] == _old_owed()


def test_open_and_owed_plans_come_oldest_first_then_by_id():
    owed = {"status": PlanStatus.ACTIVE, "pending_notice": CLOSE_NOTICE}
    _seed("B", created_at="2026-07-11", **owed)
    _seed("C", created_at="2026-07-10", **owed)
    _seed("A", created_at="2026-07-11", **owed)
    store = PlanStore()
    assert [plan.plan_id for plan in store.open_plans()] == ["C", "A", "B"]
    assert [plan.plan_id for plan in store.owed_notices()] == ["C", "A", "B"]
    assert [plan.plan_id for plan in store.for_ticker("AAPL")] == ["C", "A", "B"]


@pytest.mark.parametrize("name", sorted(READS))
def test_no_read_loads_the_whole_table(name, full_reads):
    _book()
    assert READS[name](PlanStore())
    assert full_reads == []


def test_inside_a_read_scope_all_reads_share_one_load_and_one_picture(full_reads):
    _book()
    outside = {name: read(PlanStore()) for name, read in READS.items()}
    with read_memo.scope():
        assert PlanStore().get("ACTIVE").plan_id == "ACTIVE"
        _seed("LATER", status=PlanStatus.ACTIVE, pending_notice=CLOSE_NOTICE)
        assert PlanStore().get_record("LATER") is None        # the request's picture is fixed
        for name in ("open_plans", "owed_notices", "for_ticker"):
            assert _by_id(READS[name](PlanStore())) == _by_id(outside[name])
        assert len(full_reads) == 1
        assert "LATER" not in read_memo.peek(read_memo.PLANS)
        assert len(read_memo.peek(read_memo.PLANS)) == 9      # never a partial set


def test_a_connection_read_ignores_the_memo():
    from swingbot.core.db.engine import transaction
    _seed("P1", status=PlanStatus.ACTIVE)
    with read_memo.scope():
        PlanStore().records()
        _seed("P2", status=PlanStatus.ACTIVE)
        with transaction() as conn:
            assert PlanStore().get("P2", conn=conn).plan_id == "P2"
        assert PlanStore().get("P2") is None


def test_a_locking_read_without_a_connection_is_still_refused():
    with pytest.raises(ValueError, match="locking_read_requires_connection"):
        PlanStore().get_record("P1", for_update=True)


@pytest.mark.parametrize("name", sorted(READS))
def test_a_failed_read_raises(name, monkeypatch):
    def boom():
        raise OSError("no database")
    monkeypatch.setattr("swingbot.core.db.repositories.plans.plans_repo", boom)
    with pytest.raises(OSError):
        READS[name](PlanStore())
