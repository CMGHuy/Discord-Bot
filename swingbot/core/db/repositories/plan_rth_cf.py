"""v267: the RTH counterfactual arm's store (plan_rth_cf).

Writer: the V267-25 refresher step, through `write_once` once a plan's replay
walk terminates: INSERT ... ON CONFLICT (plan_id) DO NOTHING RETURNING, so a
plan keeps exactly one row and a row is never rewritten (`upsert`/`insert`
are refused). Readers: the pairing report and Insights table (V267-26/V267-27)
via `rows`, `get` and `plan_ids`.
"""
from __future__ import annotations

import datetime as dt
import math

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from swingbot.core.db.codec import sanitise_non_finite
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import plan_rth_cf

COLUMNS = ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r", "terminated_at",
           "replay_version")
_TEXTS = ("plan_id", "rth_cf_outcome", "replay_version")


def _instant(value) -> dt.datetime:
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    if not isinstance(value, dt.datetime) or value.tzinfo is None:
        raise ValueError("terminated_at must be a timezone-aware instant")
    return value


def _net_r(value) -> float:
    if value is None or isinstance(value, bool):
        raise ValueError("rth_cf_net_r_required")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("rth_cf_net_r must be finite")
    return number


def _values(row: dict) -> dict:
    for name in _TEXTS:
        if not isinstance(row.get(name), str) or not row[name]:
            raise ValueError(f"{name}_required")
    if not isinstance(row.get("rth_cf_filled"), bool):
        raise ValueError("rth_cf_filled must be a bool")
    values = {name: row[name] for name in COLUMNS if name not in ("rth_cf_net_r", "terminated_at")}
    values.update(rth_cf_net_r=_net_r(row.get("rth_cf_net_r")),
                  terminated_at=_instant(row.get("terminated_at")),
                  doc=sanitise_non_finite(dict(row.get("doc") or {})),
                  updated_at=sa.func.clock_timestamp())
    return values


def _read(row) -> dict:
    mapping = row._mapping
    return {**{name: mapping[name] for name in COLUMNS}, "doc": dict(mapping["doc"] or {})}


class PlanRthCfRepository(Repository):
    def __init__(self):
        super().__init__(plan_rth_cf, key="plan_id")

    def write_once(self, row: dict, *, conn=None) -> bool:
        """Insert the plan's row unless it already has one; True when this call wrote it."""
        values = _values(row)   # validate before any connection is taken
        statement = (pg_insert(plan_rth_cf).values(**values)
                     .on_conflict_do_nothing(index_elements=[plan_rth_cf.c.plan_id])
                     .returning(plan_rth_cf.c.id))
        with self._tx(conn) as connection:
            return connection.execute(statement).scalar_one_or_none() is not None

    def get(self, plan_id: str, *, conn=None) -> dict | None:
        statement = sa.select(plan_rth_cf).where(plan_rth_cf.c.plan_id == plan_id)
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
        return None if row is None else _read(row)

    def rows(self, *, conn=None) -> list[dict]:
        """Every row, oldest terminated_at first."""
        statement = sa.select(plan_rth_cf).order_by(plan_rth_cf.c.terminated_at,
                                                    plan_rth_cf.c.plan_id)
        with self._tx(conn) as connection:
            return [_read(row) for row in connection.execute(statement).all()]

    def plan_ids(self, *, conn=None) -> set[str]:
        with self._tx(conn) as connection:
            return set(connection.execute(sa.select(plan_rth_cf.c.plan_id)).scalars())

    def upsert(self, *args, **kwargs):
        raise TypeError("plan_rth_cf is write-once: use write_once")

    def insert(self, *args, **kwargs):
        raise TypeError("plan_rth_cf is write-once: use write_once")


_repo: PlanRthCfRepository | None = None


def plan_rth_cf_repo() -> PlanRthCfRepository:
    global _repo
    if _repo is None:
        _repo = PlanRthCfRepository()
    return _repo
