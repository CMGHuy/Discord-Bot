"""v281: one monitor tick reads the plans it needs, and decides what it decided before."""
import datetime as dt
from collections import Counter, defaultdict

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.db.engine import transaction
from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.db.schema import plans as plans_table
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning.plan_engine import PlanStatus, plan_from_dict, record_transition
from swingbot.core.planning.plan_manager import PlanManager
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan

NOON = dt.datetime(2026, 8, 27, 12, 0, tzinfo=US_MARKET_TZ)
LONG = dict(direction="bullish", stop_loss=95.0, tp1=110.0)
SHORT = dict(direction="bearish", stop_loss=105.0, tp1=90.0)
#: ticker -> (side, price on tick 1, price on tick 2). Nine open plans, one per ticker:
#: break-even then stop, target then hold, stop at once, nothing at all, waiting entry.
BOOK = {
    "LBE": (LONG, 105.0, 99.0), "LTP": (LONG, 110.5, 110.5), "LSL": (LONG, 94.5, 94.5),
    "LNO": (LONG, 101.0, 101.0),
    "SBE": (SHORT, 95.0, 101.0), "STP": (SHORT, 89.5, 89.5), "SSL": (SHORT, 105.5, 105.5),
    "SNO": (SHORT, 99.0, 99.0),
    "LWAIT": (LONG, 98.0, 98.0),
}
DETAIL_KEYS = ("reason", "exit_price", "r", "fraction", "stop", "new_stop")


@pytest.fixture(autouse=True)
def _every_hour_is_a_poll_hour(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")


class _FullReadStore(PlanStore):
    """PlanStore with its reads as they were before v281: the whole table each time."""

    def get_record(self, plan_id, *, conn=None, for_update=False):
        if conn is None and not for_update:
            return self._all().get(plan_id)
        return super().get_record(plan_id, conn=conn, for_update=for_update)

    def open_plans(self):
        return [plan_from_dict(record) for record in self._all().values()
                if record["status"] in (PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL)]

    def owed_notices(self):
        return self.all()


def _active(ticker, side, **fields):
    plan = _plan(plan_id=ticker, ticker=ticker, entry_type="market", trigger_price=100.0,
                 entry_price=100.0, **side, **fields)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    return plan


def _seed_book():
    """The nine open plans of BOOK plus three terminal ones, one of which owes its close."""
    store = PlanStore()
    for ticker, (side, *_prices) in BOOK.items():
        if ticker == "LWAIT":
            store.add(_plan(plan_id=ticker, ticker=ticker, entry_type="stop_entry", **side))
        else:
            store.add(_active(ticker, side))
    queued = dt.datetime.now(dt.timezone.utc).isoformat()
    store.add(_plan(plan_id="DONE", status=PlanStatus.CLOSED))
    store.add(_plan(plan_id="GONE", status=PlanStatus.CANCELLED))
    store.add(_plan(plan_id="OWES", status=PlanStatus.CLOSED, pending_notice={
        "transition": "closed", "at": queued, "detail": {"reason": "loss", "exit_price": 94.0}}))


def _no_serial(ticker):
    raise AssertionError("the serial price_fn must not run beside a batch fn")


def _manager(store, tick):
    return PlanManager(store, _no_serial, price_batch_fn=lambda tickers: {
        ticker: BOOK[ticker][1 + tick["n"]] for ticker in tickers})


def _events_per_plan(store):
    """plan_id -> its events, in order, over two ticks of BOOK."""
    with transaction() as conn:
        conn.execute(sa.delete(plans_table))
    _seed_book()
    tick = {"n": 0}
    manager, seen = _manager(store, tick), defaultdict(list)
    for tick["n"] in (0, 1):
        for event in manager.poll(now=NOON + dt.timedelta(minutes=tick["n"])):
            seen[event.plan_id].append(
                (event.transition, {key: event.detail.get(key) for key in DETAIL_KEYS}))
    assert manager.last_poll_check_errors == []
    return dict(seen), {plan.plan_id: (plan.status, plan.working_stop) for plan in PlanStore().all()}


def test_a_tick_with_nine_open_plans_never_loads_the_whole_table(monkeypatch):
    _seed_book()
    reads, real_list, real_get = Counter(), PlanRepository.list_all, PlanRepository.get

    def list_all(self, **kwargs):
        reads["full" if kwargs.get("where") is None else "narrow"] += 1
        return real_list(self, **kwargs)

    def get(self, key, **kwargs):
        reads["row"] += 1
        return real_get(self, key, **kwargs)
    monkeypatch.setattr(PlanRepository, "list_all", list_all)
    monkeypatch.setattr(PlanRepository, "get", get)
    _manager(PlanStore(), {"n": 0}).poll(now=NOON)
    assert reads["full"] == 0
    assert reads["narrow"] == 2          # owed notices, open plans
    assert reads["row"] >= 9             # each open plan is re-read just before its step


def test_resend_notices_alone_never_loads_the_whole_table(monkeypatch):
    _seed_book()
    monkeypatch.setattr(PlanStore, "_all", lambda self: pytest.fail("loaded every plan"))
    events = PlanManager(PlanStore(), _no_serial).resend_notices()
    assert [(event.plan_id, event.transition) for event in events] == [("OWES", "closed")]


def test_long_and_short_events_per_plan_equal_the_old_reads():
    old_events, old_book = _events_per_plan(_FullReadStore())
    new_events, new_book = _events_per_plan(PlanStore())
    assert new_events == old_events and new_book == old_book
    first = {plan_id: events[0][0] for plan_id, events in new_events.items()}
    assert first == {"LBE": "be_moved", "LTP": "tp1_partial", "LSL": "closed",
                     "SBE": "be_moved", "STP": "tp1_partial", "SSL": "closed", "OWES": "closed"}


def test_a_plan_closed_on_another_connection_is_neither_stepped_nor_resurrected(monkeypatch):
    store = PlanStore()
    store.add(_active("LBE", LONG))
    store.add(_active("SBE", SHORT))
    stepped, real_step = [], PlanManager._step

    def step(self, plan, *args, **kwargs):
        stepped.append(plan.plan_id)
        return real_step(self, plan, *args, **kwargs)
    monkeypatch.setattr(PlanManager, "_step", step)

    def prices(tickers):                 # runs after open_plans(), before the first step
        with transaction() as admin:     # the admin process: its own connection, committed
            admin_store = PlanStore()
            plan = admin_store.get("LBE", conn=admin, for_update=True)
            record_transition(plan, PlanStatus.CLOSED, reason="manual", at="t1")
            assert admin_store.update(plan, conn=admin)
        return {"LBE": 105.0, "SBE": 95.0}

    events = PlanManager(store, _no_serial, price_batch_fn=prices).poll(now=NOON)
    assert stepped == ["SBE"] and {event.plan_id for event in events} == {"SBE"}
    closed = PlanStore().get("LBE")
    assert closed.status == PlanStatus.CLOSED and closed.working_stop is None
    assert [entry["reason"] for entry in closed.status_history][-1] == "manual"


@pytest.mark.parametrize("query", ["owing_notices", "open_ordered", "get"])
def test_a_failed_plan_read_stops_the_tick_instead_of_reading_as_no_plans(query, monkeypatch):
    _seed_book()

    def boom(self, *args, **kwargs):
        raise OSError("no database")
    monkeypatch.setattr(PlanRepository, query, boom)
    with pytest.raises(OSError):
        _manager(PlanStore(), {"n": 0}).poll(now=NOON)
