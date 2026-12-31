"""Trade-specific queries used by the future database-backed TradeLog."""
from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import trades

OPEN_STATUS = "open"
#: Every status a finished trade carries.
SETTLED_STATUSES = ("win", "loss", "closed")

#: v281: the two JSON forms of "no legs" a trade is stored with. Any other value is
#: flagged as legs and left to the caller, which then reads the full row.
_NO_LEGS = (sa.literal_column("'null'::jsonb"), sa.literal_column("'[]'::jsonb"))


class TradeRepository(Repository):
    """Queries over trades that retain the existing TradeLog semantics."""

    def __init__(self):
        super().__init__(trades, key="trade_id")

    def open_trades(self, *, conn=None) -> list[dict]:
        return self.list_all(conn=conn, where=trades.c.status == OPEN_STATUS,
                             order_by=trades.c.opened_at.desc())

    def closed_trades(self, *, conn=None, limit: int | None = None) -> list[dict]:
        return self.list_all(conn=conn, where=trades.c.status != OPEN_STATUS,
                             order_by=trades.c.closed_at.desc(), limit=limit)

    def open_rows(self, ticker: str | None = None, *, conn=None) -> list[dict]:
        """Open rows, optionally for one ticker (matched exactly, as TradeLog compares
        it), oldest first; a tied opened_at falls to trade_id."""
        where = trades.c.status == OPEN_STATUS
        if ticker is not None:
            where = sa.and_(where, trades.c.ticker == ticker)
        return self.list_all(conn=conn, where=where,
                             order_by=(trades.c.opened_at.asc(), trades.c.trade_id.asc()))

    def by_ticker(self, ticker: str, *, conn=None) -> list[dict]:
        return self.list_all(
            conn=conn,
            where=sa.func.upper(trades.c.ticker) == (ticker or "").upper(),
            order_by=trades.c.opened_at.desc(),
        )

    def rows_for_ticker(self, ticker: str, *, conn=None) -> list[dict]:
        """v281: one ticker's trades in any status, matched exactly (`by_ticker` folds
        case), newest first; a tied opened_at falls to trade_id."""
        return self.list_all(conn=conn, where=trades.c.ticker == ticker,
                             order_by=(trades.c.opened_at.desc(), trades.c.trade_id.asc()))

    def settled_rows(self, confidence_level: int, *, conn=None) -> list[dict]:
        """v281: finished trades of one confidence level. The level lives in the document,
        so it is compared as JSON: 3 matches 3 and 3.0, never "3" or a missing key."""
        return self.list_all(conn=conn, where=sa.and_(
            trades.c.status.in_(SETTLED_STATUSES),
            trades.c.doc["confidence_level"] == sa.literal(confidence_level, JSONB)))

    def realized_rows(self, *, conn=None) -> list[dict]:
        """v281: ``{trade_id, status, realized_pnl_amount, has_legs}`` of every trade, what
        the account's realised sum needs. No filter: an amount counts in any status."""
        c = trades.c
        statement = sa.select(
            c.trade_id, c.status,
            c.doc["realized_pnl_amount"].label("realized_pnl_amount"),
            sa.func.coalesce(c.doc["legs"].not_in(_NO_LEGS), sa.false()).label("has_legs"))
        with self._tx(conn) as connection:
            return [dict(row._mapping) for row in connection.execute(statement).all()]

    def open_for_ticker(self, ticker: str, *, conn=None) -> dict | None:
        rows = self.list_all(
            conn=conn,
            where=sa.and_(sa.func.upper(trades.c.ticker) == (ticker or "").upper(),
                          trades.c.status == OPEN_STATUS),
            order_by=trades.c.opened_at.desc(), limit=1,
        )
        return rows[0] if rows else None

    def has_open(self, ticker: str, strategy: str, horizon: str,
                 direction: str, *, conn=None) -> bool:
        return self.count(conn=conn, where=sa.and_(
            sa.func.upper(trades.c.ticker) == (ticker or "").upper(),
            trades.c.strategy == strategy,
            trades.c.horizon == horizon,
            trades.c.direction == direction,
            trades.c.status == OPEN_STATUS,
        )) > 0

    def by_plan_id(self, plan_id: str, *, conn=None) -> dict | None:
        rows = self.list_all(conn=conn,
                             where=trades.c.doc["plan_id"].astext == plan_id,
                             limit=1)
        return rows[0] if rows else None

    def chart_trades(self, since: datetime, *, conn=None) -> list[dict]:
        """``{ticker, trade_id}`` of every trade still open or closed at/after ``since``.

        v264 retention: a trade chart is named after its trade, so these pairs are
        the charts housekeeping must keep however old the file is."""
        c = trades.c
        statement = (sa.select(c.ticker, c.trade_id)
                     .where(sa.or_(c.status == OPEN_STATUS, c.closed_at >= since))
                     .order_by(c.trade_id))
        with self._tx(conn) as connection:
            return [dict(row._mapping) for row in connection.execute(statement).all()]

    def clear(self, *, status: str | None = None, conn=None) -> int:
        statement = sa.delete(trades)
        if status == "open":
            statement = statement.where(trades.c.status == OPEN_STATUS)
        elif status == "closed":
            statement = statement.where(trades.c.status != OPEN_STATUS)
        with self._tx(conn) as connection:
            return connection.execute(statement).rowcount

    def version(self, *, conn=None) -> tuple[int, str | None]:
        """(row count, newest updated_at) -- the twin of PlanRepository.version().

        Moves on any insert, update or delete, except that a write can commit
        under an older stamp than a concurrent one (V218-1): a cache keyed on
        it alone can miss that write, so v218 keys add the NOTIFY generation."""
        statement = sa.select(sa.func.count(), sa.func.max(trades.c.updated_at))
        with self._tx(conn) as connection:
            count, newest = connection.execute(statement).one()
        return int(count), None if newest is None else newest.isoformat()


_repo: TradeRepository | None = None


def trades_repo() -> TradeRepository:
    """Return the process-local repository singleton."""
    global _repo
    if _repo is None:
        _repo = TradeRepository()
    return _repo
