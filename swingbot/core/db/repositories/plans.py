"""Live TradePlanV2 lifecycle queries."""
from __future__ import annotations

import sqlalchemy as sa

from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import plans

#: v281: the one fixed plan order. Same-day builder plans share a date-only
#: created_at, so the id decides between them.
_OLDEST_FIRST = (plans.c.created_at.asc(), plans.c.plan_id.asc())

#: The JSON spellings of "nothing owed". A missing key is SQL NULL, and
#: `NULL NOT IN (...)` is not true, so it drops out as well.
_EMPTY_JSON = tuple(sa.literal_column(f"'{text}'::jsonb")
                    for text in ("null", "{}", "[]", '""'))


def _not_empty(key: str) -> sa.ColumnElement[bool]:
    """SQL: the document's `key` is present and holds none of the empty forms."""
    return plans.c.doc[key].not_in(_EMPTY_JSON)


class PlanRepository(Repository):
    def __init__(self):
        super().__init__(plans, key="plan_id")

    @property
    def OPEN_STATUSES(self) -> tuple[str, ...]:
        """Use PlanStore's canonical open-status definition."""
        from swingbot.core.planning.plan_store import _OPEN_STATUSES
        return tuple(_OPEN_STATUSES)

    #: The statuses that end a plan; the v189 account reset deletes these.
    TERMINAL_STATUSES = ("CLOSED", "CANCELLED")

    def delete_terminal(self, *, conn) -> int:
        """Delete every CLOSED/CANCELLED plan (v189 A6) inside the caller's
        transaction. Its starred_plans, plan_followers and plan_notifications
        rows go with it (ON DELETE CASCADE); the caller archives them first."""
        statement = sa.delete(plans).where(plans.c.status.in_(self.TERMINAL_STATUSES))
        return conn.execute(statement).rowcount

    def open_plans(self, *, conn=None) -> list[dict]:
        return self.list_all(conn=conn, where=plans.c.status.in_(self.OPEN_STATUSES),
                             order_by=plans.c.created_at.desc())

    def by_ticker(self, ticker: str, *, conn=None) -> list[dict]:
        return self.list_all(conn=conn,
                             where=sa.func.upper(plans.c.ticker) == (ticker or "").upper(),
                             order_by=plans.c.created_at.desc())

    def open_ordered(self, *, conn=None) -> list[dict]:
        """v281: every open plan, oldest first; a tied created_at falls to plan_id."""
        return self.list_all(conn=conn, where=plans.c.status.in_(self.OPEN_STATUSES),
                             order_by=_OLDEST_FIRST)

    def owing_notices(self, *, conn=None) -> list[dict]:
        """v281: plans of any status whose notice fields are not in an empty form.
        A superset on purpose: PlanStore.owed_notices makes the decision. No index
        serves it, so Postgres still reads each doc."""
        return self.list_all(conn=conn, order_by=_OLDEST_FIRST,
                             where=sa.or_(_not_empty("pending_notice"),
                                          _not_empty("pending_time_notices")))

    def for_ticker(self, ticker: str, *, conn=None) -> list[dict]:
        """v281: one ticker's plans, any status, matched exactly (`by_ticker`
        folds case), oldest first."""
        return self.list_all(conn=conn, where=plans.c.ticker == ticker,
                             order_by=_OLDEST_FIRST)

    def for_session(self, valid_session: str, *, conn=None) -> list[dict]:
        """v144: every plan whose valid_session is this ISO date, oldest first."""
        return self.list_all(conn=conn, where=plans.c.valid_session == valid_session,
                             order_by=plans.c.created_at.asc())

    def version(self, *, conn=None) -> tuple[int, str | None]:
        """(row count, newest updated_at) -- moves on any insert, update or delete."""
        statement = sa.select(sa.func.count(), sa.func.max(plans.c.updated_at))
        with self._tx(conn) as connection:
            count, newest = connection.execute(statement).one()
        return int(count), None if newest is None else newest.isoformat()


_repo: PlanRepository | None = None


def plans_repo() -> PlanRepository:
    global _repo
    if _repo is None:
        _repo = PlanRepository()
    return _repo
