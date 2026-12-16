"""v275: an in-memory CreditRepository for the admin API tests.

Same five methods and shapes as swingbot.core.db.repositories.credit (V275-3),
no database rows, so no committed credit row leaks into tests/db/'s reads.
`cv_reads` counts get_cv() calls: a 304 must be answered without one."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from swingbot.core.db.repositories.credit import PROFILE_FIELDS


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FakeCreditRepo:
    def __init__(self) -> None:
        self.profile: dict | None = None
        self.profile_at: datetime | None = None
        self.cv: bytes | None = None
        self.cv_at: datetime | None = None
        self.cv_reads = 0

    def get_profile(self, *, conn=None) -> dict:
        doc = self.profile or {}
        out = {field: doc.get(field) for field in PROFILE_FIELDS}
        out["links"] = [dict(link) for link in doc.get("links") or []]
        out["updated_at"] = self.profile_at
        return out

    def save_profile(self, profile, *, conn=None) -> dict:
        unknown = sorted(set(profile) - set(PROFILE_FIELDS))
        if unknown:
            raise ValueError(f"not a profile field: {unknown}")
        self.profile = dict(profile)
        self.profile_at = _now()
        return self.get_profile()

    def get_cv_meta(self, *, conn=None) -> dict | None:
        if self.cv is None:
            return None
        return {"size_bytes": len(self.cv), "sha256": hashlib.sha256(self.cv).hexdigest(),
                "uploaded_at": self.cv_at}

    def get_cv(self, *, conn=None) -> bytes | None:
        self.cv_reads += 1
        return self.cv

    def put_cv(self, content: bytes, *, conn=None) -> dict:
        if not content:
            raise ValueError("empty CV")
        self.cv, self.cv_at = bytes(content), _now()
        return self.get_cv_meta()


def install_fake(monkeypatch) -> FakeCreditRepo:
    """Point the credit endpoints at a fresh fake. Call after `admin_app`."""
    from swingbot.admin.api_v1 import credit as credit_api

    fake = FakeCreditRepo()
    monkeypatch.setattr(credit_api, "credit_repo", lambda: fake)
    return fake
