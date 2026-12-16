"""v275: the Credit page's profile and CV (`credit_profile`, `credit_cv`), one row each.

Writer: the admin's PUT /api/v1/credit and POST /api/v1/credit/cv, and only them
(the access hook refuses a viewer's write; `credit_rules` validates first).
Readers: the public GET /api/v1/credit and GET /api/v1/credit/cv.

Both rows live at `id = CREDIT_ROW_ID`. `id` is a reserved surrogate key
(`codec.RESERVED_KEYS`), so the base `upsert`/`insert` cannot write it: every
write here is an explicit INSERT ... ON CONFLICT (id) DO UPDATE, as
`market_shock.py` does for its single state row. `updated_at` is stamped with
`clock_timestamp()`, so two writes in one transaction still order; for
`credit_cv` it is the upload time (`uploaded_at` at the boundary).

An empty table is a measured answer: `get_profile` then returns every field
unset and `get_cv_meta`/`get_cv` return None. Values are not validated here.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import credit_cv, credit_profile

CREDIT_ROW_ID = 1
PROFILE_FIELDS = ("name", "headline", "location", "bio", "email", "phone", "links")
_STAMP = sa.func.clock_timestamp()
_CV_META = (credit_cv.c.size_bytes, credit_cv.c.sha256, credit_cv.c.updated_at)


def _profile_doc(profile: Mapping[str, Any]) -> dict:
    unknown = sorted(set(profile) - set(PROFILE_FIELDS))
    if unknown:
        raise ValueError(f"credit_profile: unknown field(s) {unknown}")
    doc = {name: profile.get(name) for name in PROFILE_FIELDS}
    doc["links"] = [dict(link) for link in (profile.get("links") or [])]
    return doc


def _profile_out(doc: Mapping[str, Any] | None, updated_at) -> dict:
    stored = dict(doc or {})
    out = {name: stored.get(name) for name in PROFILE_FIELDS}
    out["links"] = list(stored.get("links") or [])
    out["updated_at"] = updated_at
    return out


def _cv_meta(row) -> dict | None:
    if row is None:
        return None
    return {"size_bytes": int(row.size_bytes), "sha256": row.sha256, "uploaded_at": row.updated_at}


class CreditRepository(Repository):
    """The profile row is the base table; the CV row is `credit_cv`, same id."""

    def __init__(self) -> None:
        super().__init__(credit_profile, key="id")

    def get_profile(self, *, conn: sa.Connection | None = None) -> dict:
        t = self.table
        stmt = sa.select(t.c.doc, t.c.updated_at).where(t.c.id == CREDIT_ROW_ID)
        with self._tx(conn) as c:
            row = c.execute(stmt).one_or_none()
        return _profile_out(None, None) if row is None else _profile_out(row.doc, row.updated_at)

    def save_profile(self, profile: Mapping[str, Any], *,
                     conn: sa.Connection | None = None) -> dict:
        t = self.table
        doc = _profile_doc(profile)
        ins = pg_insert(t).values(id=CREDIT_ROW_ID, doc=doc, updated_at=_STAMP)
        stmt = ins.on_conflict_do_update(
            index_elements=[t.c.id], set_={"doc": ins.excluded.doc, "updated_at": _STAMP},
        ).returning(t.c.doc, t.c.updated_at)
        with self._tx(conn) as c:
            row = c.execute(stmt).one()
        return _profile_out(row.doc, row.updated_at)

    def get_cv_meta(self, *, conn: sa.Connection | None = None) -> dict | None:
        stmt = sa.select(*_CV_META).where(credit_cv.c.id == CREDIT_ROW_ID)
        with self._tx(conn) as c:
            return _cv_meta(c.execute(stmt).one_or_none())

    def get_cv(self, *, conn: sa.Connection | None = None) -> bytes | None:
        stmt = sa.select(credit_cv.c.content).where(credit_cv.c.id == CREDIT_ROW_ID)
        with self._tx(conn) as c:
            content = c.execute(stmt).scalar_one_or_none()
        return None if content is None else bytes(content)

    def put_cv(self, content: bytes, *, conn: sa.Connection | None = None) -> dict:
        data = bytes(content)
        if not data:
            raise ValueError("credit_cv: empty content")
        values = {"content": data, "size_bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(), "updated_at": _STAMP}
        ins = pg_insert(credit_cv).values(id=CREDIT_ROW_ID, **values)
        stmt = ins.on_conflict_do_update(
            index_elements=[credit_cv.c.id], set_=values).returning(*_CV_META)
        with self._tx(conn) as c:
            return _cv_meta(c.execute(stmt).one())


_repo: CreditRepository | None = None


def credit_repo() -> CreditRepository:
    global _repo
    if _repo is None:
        _repo = CreditRepository()
    return _repo
