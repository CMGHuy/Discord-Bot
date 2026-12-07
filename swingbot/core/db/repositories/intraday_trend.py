"""v259: the intraday trend gate's stores (intraday_trend_flips, intraday_trend_holds).

Writer: core/scanning/intraday_scan, once per scan pass under mode shadow/on
(mode off writes neither). Both tables are write-once: INSERT ... ON CONFLICT
DO NOTHING RETURNING, never updated, never backfilled.

A won flip insert counts the session's flips, this one included, and hands
the count to `notice_for`; the event it returns is enqueued in the same
transaction, so a notice never outlives a rolled-back row and a lost insert (a
restart, a second process) never reposts. Two concurrent writers of
*different* flips in one session may both see the same count (READ
COMMITTED); the cap may then post one extra line -- accepted, one bot process
runs a pass at a time. The same-flip race is exact: one row, one notice.

The base Repository is keyed on session_date only, so its generic get/upsert/
patch/delete do not fit these composite keys and are never used here.
"""
from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from swingbot.core.db.codec import sanitise_non_finite
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import intraday_trend_flips as flips

#: Restated from core/market/intraday_trend and core/scanning/intraday_gate so the
#: db layer imports nothing from core/market or core/scanning.
STATES = ("UP", "DOWN", "NEUTRAL")
REASONS = ("intraday_trend_down", "intraday_trend_up", "released")
MODES = ("shadow", "on")
DIRECTIONS = ("bullish", "bearish")
FLIP_COLUMNS = ("session_date", "flipped_at", "from_state", "to_state", "spy_close", "vwap",
                "ema_fast", "ema_slow", "computed_at")
HOLD_COLUMNS = ("session_date", "held_at", "ticker", "direction", "strategy", "horizon", "reason",
                "mode", "sector", "entry", "stop", "computed_at")


def _day(value) -> dt.date:
    if value is None:
        raise ValueError("session_date_required")
    if isinstance(value, dt.datetime):
        return value.date()
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(value)


def _instant(value, name: str) -> dt.datetime:
    if value is None:
        raise ValueError(f"{name}_required")
    stamp = value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("timezone_required")
    return stamp


def _number(value, name: str, *, required: bool) -> float | None:
    number = None if value is None else float(value)
    if number is not None and math.isfinite(number):
        return number
    if required:
        raise ValueError(f"{name}_required")
    return None


def _one_of(value, allowed: tuple, name: str) -> str:
    if value not in allowed:
        raise ValueError(f"unknown {name} {value!r}")
    return value


def _common(row: dict, values: dict, instants: tuple) -> dict:
    """The date, the aware instants, doc and updated_at -- shared by both tables."""
    values["session_date"] = _day(row.get("session_date"))
    for name in instants:
        values[name] = _instant(row.get(name), name)
    values.update(doc=sanitise_non_finite(dict(row.get("doc") or {})),
                  updated_at=sa.func.clock_timestamp())
    return values


def _flip_values(row: dict) -> dict:
    values = {"from_state": _one_of(row.get("from_state"), STATES, "state"),
              "to_state": _one_of(row.get("to_state"), STATES, "state"),
              "vwap": _number(row.get("vwap"), "vwap", required=False)}
    for name in ("spy_close", "ema_fast", "ema_slow"):
        values[name] = _number(row.get(name), name, required=True)
    return _common(row, values, ("flipped_at", "computed_at"))


def _read(row, columns: tuple) -> dict:
    mapping = row._mapping
    return {**{name: mapping[name] for name in columns}, "doc": dict(mapping["doc"] or {})}


class IntradayFlipsRepository(Repository):
    def __init__(self):
        super().__init__(flips, key="session_date")
        self._queue = NotifyQueueRepository()

    def insert_flip(self, row: dict, *, notice_for: Callable[[int], dict | None] | None = None,
                    conn=None) -> bool:
        """Insert the flip unless its key exists; on a win, enqueue notice_for(n) if not None."""
        values = _flip_values(row)
        statement = (pg_insert(flips).values(**values)
                     .on_conflict_do_nothing(index_elements=[flips.c.session_date, flips.c.flipped_at])
                     .returning(flips.c.session_date))
        # Preserve row/notice atomicity if a caller catches an enqueue error.
        with self._tx(conn) as connection, connection.begin_nested():
            won = connection.execute(statement).scalar_one_or_none() is not None
            if won and notice_for is not None:
                event = notice_for(self._count_on(values["session_date"], connection))
                if event is not None:
                    self._queue.enqueue(event, conn=connection)
        return won

    @staticmethod
    def _count_on(day: dt.date, connection) -> int:
        statement = (sa.select(sa.func.count()).select_from(flips)
                     .where(flips.c.session_date == day))
        return int(connection.execute(statement).scalar_one())

    def flips_on(self, day: dt.date, *, conn=None) -> list[dict]:
        statement = (sa.select(flips).where(flips.c.session_date == _day(day))
                     .order_by(flips.c.flipped_at))
        with self._tx(conn) as connection:
            rows = connection.execute(statement).all()
        return [_read(row, FLIP_COLUMNS) for row in rows]


_flips_repo: IntradayFlipsRepository | None = None


def intraday_flips_repo() -> IntradayFlipsRepository:
    global _flips_repo
    if _flips_repo is None:
        _flips_repo = IntradayFlipsRepository()
    return _flips_repo
