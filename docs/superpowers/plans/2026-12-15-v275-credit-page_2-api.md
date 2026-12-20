# v275 — Credit page, part 2: the credit API, CV headers and the `/credit` cold load

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B1 (server half), B5, B6, B7 and "Brief-time corrections" (which wins).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, the v272 contract, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V275-4..V275-8: the two public reads and the method-aware public set in
`access.py`, the CV path's frame/CSP/cache exception inside v272's header hook,
the admin `PUT` with table-driven field validation and audit, the admin CV
upload, and `/credit` served on a cold load.

**Shared facts for this part (read once).**

- `swingbot.admin.api_v1.*` is never reloaded by `tests/admin/conftest.py::admin_app`
  (see the comment there). A test that imports `swingbot.admin.api_v1.credit`
  takes `admin_app` first, so `app.py` has already registered the blueprint;
  importing the endpoint module cold can trip the `app.py` circular import.
- Flask runs blueprint `after_request` functions before app-level ones, so
  `api_v1._no_store` (`setdefault`) runs first and v272's app-level
  `security_headers.apply` runs last: the CV path's header exception lives
  inside `apply` (V275-5), never in the view.
- `resolve_principal()` is `None` for a Basic-auth admin (it reads the session
  only); after `@require_auth` passed, the audit principal falls back to
  `request.authorization.username`.
- `tests/admin/access_expectations.py` is edited by V275-4, -6, -7 and -8:
  never two of them at once. v272 and Plan A edited it before this plan; anchor
  every edit on the list name, not on a line number.
- Admin API tests use the in-memory `FakeCreditRepo` (V275-4) so no committed
  credit row leaks into `tests/db/`'s rolled-back reads; the repository itself
  is tested against Postgres in V275-3. The admin suite still needs the shared
  test database (`admin_app` seeds the account row): run `/replicate-prod-db`
  first if V275-2 did not already in this session, and confirm tests **ran**.

# Phase 2 — API and serving

### Task V275-4: Public reads: `GET /api/v1/credit`, `GET /api/v1/credit/cv`, `access.PUBLIC_READS`

**Model:** sonnet — a new endpoint module and a small pure access rule, both following existing v1 patterns; the only judgement is the method-aware carve-out the contract test must agree with.

**Files:**
- Create: `swingbot/admin/api_v1/credit.py`
- Modify: `swingbot/admin/api_v1/__init__.py` (`register()` import list)
- Modify: `swingbot/admin/access.py` (`PUBLIC_READS`, `is_public_read`, `check_access`)
- Modify: `tests/admin/test_access.py`
- Modify: `tests/admin/access_expectations.py` (`_PUBLIC`)
- Modify: `tests/admin/test_access_contract.py` (`test_check_access_agrees_with_the_table`)
- Create: `tests/admin/credit_fake.py`
- Create: `tests/admin/test_api_v1_credit.py`

**Interfaces:**
- Consumes: `swingbot.core.db.repositories.credit` (V275-3): `PROFILE_FIELDS`, `credit_repo()`, `CreditRepository.get_profile()`, `.get_cv_meta()` (`{"size_bytes", "sha256", "uploaded_at"}` or `None`), `.get_cv()` (`bytes | None`); `api_v1.error`, `api_v1.iso`; v272 `request_budget.BUDGET.take(key) -> int | None`.
- Produces:
  - `access.PUBLIC_READS: frozenset[str] = frozenset({"/api/v1/credit", "/api/v1/credit/cv"})`; `access.is_public_read(method: str, path: str) -> bool` (`GET`/`HEAD`, any case, exact path).
  - `swingbot/admin/api_v1/credit.py`: `CV_FILENAME = "CV.pdf"`, `cv_payload(meta: dict | None) -> dict`, `credit_payload(profile: dict, meta: dict | None) -> dict`, views `credit_read` (`GET /credit`) and `credit_cv` (`GET /credit/cv`), module-level name `credit_repo` (monkeypatch target `swingbot.admin.api_v1.credit.credit_repo`).
  - `tests/admin/credit_fake.py`: `FakeCreditRepo` (the five repository methods in memory; `.cv_reads` counts `get_cv` calls), `install_fake(monkeypatch) -> FakeCreditRepo`.
  - `access_expectations._PUBLIC` rows `(f"{V1}/credit", "GET")`, `(f"{V1}/credit/cv", "GET")`.

Why a separate set: `EXEMPT_PATHS` ignores the method, so a viewer's `PUT`
would pass the hook (brief T3). `PUBLIC_READS` is honoured for `GET`/`HEAD`
only. The views carry no `@require_auth`; a viewer's or a stranger's write to
these paths is refused by V275-6/-7. The view sets `Cache-Control: private,
no-cache` already, but this task's tests do not assert it: v272's `apply`
replaces it with `no-store` until V275-5 adds the exception.

- [ ] **Step 1: Write the failing access tests**

Append to `tests/admin/test_access.py`:

```python
# --- v275: the Credit page's two public reads (spec v274 B5) -------------------

@pytest.mark.parametrize("path", sorted(access.PUBLIC_READS))
@pytest.mark.parametrize("method,allowed", [
    ("GET", True), ("HEAD", True), ("get", True),
    ("PUT", False), ("POST", False), ("DELETE", False), ("OPTIONS", False),
])
def test_public_reads_are_method_aware(path, method, allowed):
    assert access.is_public_read(method, path) is allowed


def test_public_reads_are_exactly_the_two_credit_paths_and_never_exempt():
    assert access.PUBLIC_READS == frozenset({"/api/v1/credit", "/api/v1/credit/cv"})
    assert not access.PUBLIC_READS & access.EXEMPT_PATHS
    assert not access.is_public_read("GET", "/api/v1/credit/")
    assert not access.is_public_read("GET", "/api/v1/creditx")


@pytest.mark.parametrize("principal", [VIEWER, {"role": "operator"}, {}])
def test_any_principal_reads_the_credit_page_and_no_non_admin_writes_it(principal):
    assert access.check_access(principal, "GET", "/api/v1/credit") is True
    assert access.check_access(principal, "HEAD", "/api/v1/credit/cv") is True
    assert access.check_access(principal, "PUT", "/api/v1/credit") is False
    assert access.check_access(principal, "POST", "/api/v1/credit/cv") is False
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_access.py`
Expected: the new tests FAIL with `AttributeError: module 'swingbot.admin.access' has no attribute 'PUBLIC_READS'` (collection error for the parametrised one).

- [ ] **Step 3: Add the public-read set**

In `swingbot/admin/access.py`, after `READ_METHODS`:

```python
#: v275 (spec v274 B5): the Credit page is readable by anyone with the link.
#: GET/HEAD only, exact paths -- unlike EXEMPT_PATHS, which ignores the
#: method and would let a viewer PUT the profile.
PUBLIC_READS: frozenset[str] = frozenset({"/api/v1/credit", "/api/v1/credit/cv"})


def is_public_read(method: str, path: str) -> bool:
    return method.upper() in READ_METHODS and path in PUBLIC_READS
```

`READ_METHODS` is defined above `_under`; put the block right after it so the
name resolves. Change `check_access`'s first test to:

```python
    if principal is None or path in EXEMPT_PATHS or is_public_read(method, path):
        return True
```

and add one sentence to its docstring: "A public read (`PUBLIC_READS`, GET/HEAD)
is let through for any principal, a role this table does not know included."

- [ ] **Step 4: Run the access tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_access.py`
Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 5: Write the in-memory repository**

Create `tests/admin/credit_fake.py`:

```python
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
```

- [ ] **Step 6: Write the failing API tests**

Create `tests/admin/test_api_v1_credit.py`:

```python
"""v275 (spec v274 B5, B7): /api/v1/credit -- the Credit page's API."""
import hashlib
from datetime import datetime

import pytest
from tests.admin.api_v1_contract import NULLABLE_STR, assert_error, assert_shape
from tests.admin.credit_fake import install_fake

from swingbot.admin import api_v1 as v1  # noqa: F401  (reload-safe import idiom)

PDF = b"%PDF-1.4\n% v275 api test\n%%EOF\n"
SHA = hashlib.sha256(PDF).hexdigest()
LINKS = [{"label": "GitHub", "url": "https://github.com/example"}]
CV_SHAPE = {"has_cv": bool, "uploaded_at": NULLABLE_STR, "size_bytes": (int, type(None))}
CREDIT_SHAPE = {"name": NULLABLE_STR, "headline": NULLABLE_STR, "location": NULLABLE_STR,
                "bio": NULLABLE_STR, "email": NULLABLE_STR, "phone": NULLABLE_STR,
                "links": list, "updated_at": NULLABLE_STR, "cv": dict}
EMPTY = {"name": None, "headline": None, "location": None, "bio": None, "email": None,
         "phone": None, "links": [], "updated_at": None,
         "cv": {"has_cv": False, "uploaded_at": None, "size_bytes": None}}


@pytest.fixture
def fake(admin_app, monkeypatch):
    return install_fake(monkeypatch)


def test_the_views_read_through_the_real_repository_by_default(admin_app):
    from swingbot.admin.api_v1 import credit as credit_api
    from swingbot.core.db.repositories import credit as repo_module

    assert credit_api.credit_repo is repo_module.credit_repo
    assert credit_api.CV_FILENAME == "CV.pdf"


def test_empty_tables_read_as_not_filled_in(client, fake):
    """known-traps: an empty table is a measured answer, never an error."""
    r = client.get("/api/v1/credit")
    assert r.status_code == 200
    body = r.get_json()
    assert_shape(body, CREDIT_SHAPE)
    assert_shape(body["cv"], CV_SHAPE)
    assert body == EMPTY


def test_an_anonymous_read_returns_profile_and_cv_meta_never_the_bytes(client, fake):
    fake.save_profile({"name": "Ada Example", "email": "ada@example.com", "links": LINKS})
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit")
    assert r.status_code == 200
    body = r.get_json()
    assert body["name"] == "Ada Example" and body["email"] == "ada@example.com"
    assert body["headline"] is None and body["links"] == LINKS
    assert datetime.fromisoformat(body["updated_at"]).tzinfo is not None
    assert body["cv"]["has_cv"] is True and body["cv"]["size_bytes"] == len(PDF)
    assert datetime.fromisoformat(body["cv"]["uploaded_at"]).tzinfo is not None
    assert fake.cv_reads == 0 and SHA not in r.get_data(as_text=True)


def test_head_reaches_both_public_reads(client, fake):
    fake.put_cv(PDF)
    assert client.head("/api/v1/credit").status_code == 200
    assert client.head("/api/v1/credit/cv").status_code == 200


def test_a_missing_cv_is_a_json_404(client, fake):
    assert_error(client.get("/api/v1/credit/cv"), "not_found", 404)


def test_the_cv_is_served_inline_as_cv_pdf_with_its_hash_as_the_etag(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv")
    assert r.status_code == 200 and r.mimetype == "application/pdf"
    assert r.data == PDF
    assert r.headers["Content-Disposition"] == 'inline; filename="CV.pdf"'
    assert r.headers["ETag"] == f'"{SHA}"'


def test_download_1_serves_it_as_an_attachment(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv?download=1")
    assert r.status_code == 200 and r.data == PDF
    assert r.headers["Content-Disposition"] == 'attachment; filename="CV.pdf"'


def test_a_matching_etag_is_a_304_without_reading_the_bytes(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": f'"{SHA}"'})
    assert r.status_code == 304 and r.data == b""
    assert r.headers["ETag"] == f'"{SHA}"'
    assert fake.cv_reads == 0


def test_a_stale_etag_gets_the_current_file(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": '"0000"'})
    assert r.status_code == 200 and r.data == PDF and fake.cv_reads == 1


def test_a_viewer_reads_both(viewer_client, fake):
    client, _row = viewer_client
    fake.put_cv(PDF)
    assert client.get("/api/v1/credit").status_code == 200
    assert client.get("/api/v1/credit/cv").status_code == 200


def test_the_payload_builders_map_an_empty_and_a_full_row(admin_app):
    from swingbot.admin.api_v1 import credit as credit_api

    assert credit_api.cv_payload(None) == EMPTY["cv"]
    profile = {**{k: None for k in ("name", "headline", "location", "bio", "email", "phone")},
               "links": [], "updated_at": None}
    assert credit_api.credit_payload(profile, None) == EMPTY


def test_the_request_budget_covers_the_public_reads(client, fake, monkeypatch):
    """v272 A5: the anonymous per-IP budget answers 429 here too; no second limiter."""
    from swingbot.admin import request_budget

    monkeypatch.setattr(request_budget.BUDGET, "take", lambda key: 30)
    r = client.get("/api/v1/credit")
    assert r.status_code == 429
    assert r.headers["Retry-After"] == "30"
```

If v272's `enforce_budget` consults the budget through a name other than
`request_budget.BUDGET.take(key)` (read `swingbot/admin/request_budget.py`
first), patch that name instead; the assertion — an anonymous
`GET /api/v1/credit` answers 429 with `Retry-After` — is the contract and must
not change.

- [ ] **Step 7: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.admin.api_v1.credit'` (from `install_fake`).

- [ ] **Step 8: Write the endpoint module**

Create `swingbot/admin/api_v1/credit.py`:

```python
"""v275 (spec v274 B5): the Credit page's API.

GET  /api/v1/credit     public  profile + CV metadata, never the bytes
GET  /api/v1/credit/cv  public  the PDF; ETag = sha256, 304 answered from metadata

The public reads are their own view functions with no @require_auth;
swingbot.admin.access.PUBLIC_READS lets them through the access hook for
GET/HEAD only. The admin writes (PUT /credit, POST /credit/cv) are separate
views. Empty tables are a measured answer ("not filled in"), never an error.
"""
from __future__ import annotations

from flask import Response, jsonify, request

from swingbot.core.db.repositories.credit import PROFILE_FIELDS, credit_repo

from . import api_v1, error, iso

CV_FILENAME = "CV.pdf"


def cv_payload(meta: dict | None) -> dict:
    if meta is None:
        return {"has_cv": False, "uploaded_at": None, "size_bytes": None}
    return {"has_cv": True, "uploaded_at": iso(meta["uploaded_at"]),
            "size_bytes": meta["size_bytes"]}


def credit_payload(profile: dict, meta: dict | None) -> dict:
    body = {field: profile.get(field) for field in PROFILE_FIELDS}
    body["links"] = list(profile.get("links") or [])
    body["updated_at"] = iso(profile.get("updated_at"))
    body["cv"] = cv_payload(meta)
    return body


@api_v1.route("/credit", methods=["GET"])
def credit_read():
    repo = credit_repo()
    return jsonify(credit_payload(repo.get_profile(), repo.get_cv_meta()))


def _cv_headers(response: Response, etag: str) -> Response:
    response.set_etag(etag)
    response.headers["Cache-Control"] = "private, no-cache"
    disposition = "attachment" if request.args.get("download") == "1" else "inline"
    response.headers["Content-Disposition"] = f'{disposition}; filename="{CV_FILENAME}"'
    return response


@api_v1.route("/credit/cv", methods=["GET"])
def credit_cv():
    """304 on a matching If-None-Match from the metadata alone: the bytes
    (up to 1.9 MiB of bytea) are read only when the browser lacks them."""
    repo = credit_repo()
    meta = repo.get_cv_meta()
    if meta is None:
        return error("not_found", "No CV uploaded yet.", 404)
    if request.if_none_match.contains(meta["sha256"]):
        return _cv_headers(Response(status=304), meta["sha256"])
    content = repo.get_cv()
    if content is None:  # deleted between the two reads
        return error("not_found", "No CV uploaded yet.", 404)
    return _cv_headers(Response(content, mimetype="application/pdf"), meta["sha256"])
```

In `swingbot/admin/api_v1/__init__.py`, add `credit` to the `register()`
import list in alphabetical place (after `cancel_precision`, before
`dashboard`); re-wrap the lines, keep `access_hook` first and the trailing
comment.

- [ ] **Step 9: Classify the two reads in the access contract**

In `tests/admin/access_expectations.py`, add to `_PUBLIC`, after the three
`/session` rows:

```python
    (f"{V1}/credit", "GET"), (f"{V1}/credit/cv", "GET"),  # v275: PUBLIC_READS
```

and add one line to the module docstring's `"public"` bullet: "and (v275) the
two `access.PUBLIC_READS` credit reads, GET only."

In `tests/admin/test_access_contract.py::test_check_access_agrees_with_the_table`,
replace the `outside_role_check` line with:

```python
    outside_role_check = (path in access.EXEMPT_PATHS or access.is_public_read(method, path)
                          or not path.startswith("/api/v1/"))
```

- [ ] **Step 10: Run the three files to see them pass**

Run:
```bash
python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
python scripts/dev/testrun.py file tests/admin/test_access.py
```
Expected: each `0 failed`, `0 xfailed`; the credit tests **ran** (not skipped
for a missing database). Then
`python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 11: Commit**

```bash
git add swingbot/admin/access.py tests/admin/test_access.py
git commit -m "feat(v275): method-aware public reads in the access rule (V275-4)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add swingbot/admin/api_v1/credit.py swingbot/admin/api_v1/__init__.py tests/admin/credit_fake.py tests/admin/test_api_v1_credit.py tests/admin/access_expectations.py tests/admin/test_access_contract.py
git commit -m "feat(v275): public credit reads with an ETag'd CV (V275-4)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-5: CV path: frame, CSP and cache headers

**Model:** sonnet — one path-scoped override inside v272's header hook, with tests that pin it to that path alone in both CSP modes.

**Files:**
- Modify (v272): `swingbot/admin/security_headers.py` (`PDF_FRAME_PATHS`, `PDF_CSP`, `_allow_pdf_frame`, last step of `apply`)
- Create: `tests/admin_security/test_credit_cv_headers.py`

**Interfaces:**
- Consumes: v272 `security_headers.apply(response) -> Response` (app-level `after_request`, CSP header name chosen by `config.ADMIN_CSP_MODE`, `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` on `/api/`); V275-4's `credit_cv` view and `tests/admin/credit_fake.install_fake`.
- Produces: `security_headers.PDF_FRAME_PATHS: frozenset[str] = frozenset({"/api/v1/credit/cv"})`; `security_headers.PDF_CSP = "frame-ancestors 'self'"`; on those paths only: the CSP header (under whichever name the mode set) = `PDF_CSP`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: private, no-cache`; `X-Content-Type-Options: nosniff` kept.

Why: `X-Frame-Options: DENY` blocks even a same-origin frame and the global
CSP's `object-src 'none'` stops the browser's PDF viewer, so the CV preview
iframe (V275-11) would be blank; `no-store` would make every view re-download
up to 1.9 MiB through the admin's one worker. The exception replaces the whole
CSP on this one path (no `object-src` restriction), leaves every other path —
`/api/v1/credit` included — on v272's headers, and runs as the **last** step of
`apply`, because app-level `after_request` hooks run after the blueprint's
`_no_store` and after the view.

- [ ] **Step 1: Read v272's hook**

Run: `grep -n "def apply\|def register\|Content-Security-Policy\|X-Frame-Options\|Cache-Control\|ADMIN_CSP_MODE\|request\.path" swingbot/admin/security_headers.py`

Note where `apply` returns its response; the new call goes immediately before
that `return`. If `apply` has more than one `return`, route them through one
exit first (behaviour-preserving, its complexity must not rise).

- [ ] **Step 2: Write the failing tests**

Create `tests/admin_security/test_credit_cv_headers.py`:

```python
"""v275 (spec v274 B6): the CV path alone may be framed by the site and cached
privately with revalidation; every other path keeps v272's headers."""
import hashlib

import pytest
from tests.admin.credit_fake import install_fake

from swingbot import config
from swingbot.admin import security_headers

PDF = b"%PDF-1.4\n% v275 header test\n%%EOF\n"
SHA = hashlib.sha256(PDF).hexdigest()
CSP_NAMES = ("Content-Security-Policy", "Content-Security-Policy-Report-Only")
MODES = {"enforce": "Content-Security-Policy",
         "report-only": "Content-Security-Policy-Report-Only"}


@pytest.fixture
def fake(admin_app, monkeypatch):
    fake = install_fake(monkeypatch)
    fake.put_cv(PDF)
    return fake


def _csp(response) -> dict[str, str]:
    return {name: response.headers[name] for name in CSP_NAMES if name in response.headers}


def test_the_exception_names_exactly_the_cv_path():
    assert security_headers.PDF_FRAME_PATHS == frozenset({"/api/v1/credit/cv"})
    assert security_headers.PDF_CSP == "frame-ancestors 'self'"


@pytest.mark.parametrize("mode", sorted(MODES))
@pytest.mark.parametrize("headers", [{}, {"If-None-Match": f'"{SHA}"'}],
                         ids=["200", "304"])
def test_the_cv_may_be_framed_by_the_site_and_revalidated(client, fake, monkeypatch,
                                                          mode, headers):
    monkeypatch.setattr(config, "ADMIN_CSP_MODE", mode)
    r = client.get("/api/v1/credit/cv", headers=headers)
    assert r.status_code in (200, 304)
    assert _csp(r) == {MODES[mode]: security_headers.PDF_CSP}
    assert "object-src" not in security_headers.PDF_CSP
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["Cache-Control"] == "private, no-cache"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["ETag"] == f'"{SHA}"'


@pytest.mark.parametrize("path", ["/api/v1/credit", "/api/v1/session"])
def test_every_other_path_keeps_the_global_headers(client, fake, path):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"
    [policy] = _csp(r).values()
    assert "frame-ancestors 'none'" in policy
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_a_download_carries_the_same_exception(client, fake):
    r = client.get("/api/v1/credit/cv?download=1")
    assert r.headers["Content-Disposition"] == 'attachment; filename="CV.pdf"'
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["Cache-Control"] == "private, no-cache"
```

If v272 reads the CSP mode from a different attribute than
`config.ADMIN_CSP_MODE` (Step 1 shows it), patch that attribute; the two
expected header names are v272's contract.

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_credit_cv_headers.py`
Expected: FAIL — `AttributeError: module 'swingbot.admin.security_headers' has no attribute 'PDF_FRAME_PATHS'`.

- [ ] **Step 4: Add the path-scoped exception**

In `swingbot/admin/security_headers.py`, after v272's module constants:

```python
#: v275 (spec v274 B6): the one path the site frames -- the Credit page's CV
#: preview iframe. The browser's PDF viewer needs a same-origin frame (DENY
#: blocks it) and no object-src restriction, so the whole CSP is replaced here,
#: and the CV is cached privately with revalidation (ETag) instead of no-store.
PDF_FRAME_PATHS: frozenset[str] = frozenset({"/api/v1/credit/cv"})
PDF_CSP = "frame-ancestors 'self'"
_CSP_HEADER_NAMES = ("Content-Security-Policy", "Content-Security-Policy-Report-Only")


def _allow_pdf_frame(response) -> None:
    """Rewrite the headers apply() just set, on PDF_FRAME_PATHS only."""
    for name in _CSP_HEADER_NAMES:
        if name in response.headers:
            response.headers[name] = PDF_CSP
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Cache-Control"] = "private, no-cache"
```

At the end of `apply`, immediately before its `return response`:

```python
    if request.path in PDF_FRAME_PATHS:
        _allow_pdf_frame(response)
```

(`from flask import request` if the module does not import it yet.) Touch
nothing else in v272's module: `nosniff`, HSTS, referrer and permissions
headers stay as v272 set them.

- [ ] **Step 5: Run the new file and v272's own header tests**

Run:
```bash
python scripts/dev/testrun.py file tests/admin_security/test_credit_cv_headers.py
python scripts/dev/testrun.py file tests/admin_security/test_security_headers.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py
```
Expected: each `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/security_headers.py tests/admin_security/test_credit_cv_headers.py
git commit -m "feat(v275): CV path may be framed by the site and revalidated (V275-5)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-6: `PUT /api/v1/credit` with field validation and audit

**Model:** sonnet — a table-driven validator and one write view following the v1 patterns; the field names in errors are a client contract.

**Files:**
- Create: `swingbot/admin/credit_rules.py`
- Create: `tests/admin/test_credit_rules.py`
- Modify: `swingbot/admin/api_v1/credit.py` (`field_error`, `_actor`, view `credit_save`)
- Modify: `tests/admin/test_api_v1_credit.py`
- Modify: `tests/admin/access_expectations.py` (`_ADMIN_WRITES`)

**Interfaces:**
- Consumes: `PROFILE_FIELDS`, `CreditRepository.save_profile(profile) -> dict`, `.get_cv_meta()` (V275-3); `credit_payload`, `credit_repo`, `install_fake` (V275-4); `require_auth` (`swingbot/admin/api_v1/auth.py`); `swingbot.admin.app.resolve_principal()`; v272 `security_log.record(kind, outcome, *, principal=None, detail=None)` with kind `"credit_profile_saved"` (V275-1).
- Produces:
  - `credit_rules.MAX_LINKS = 8`; `credit_rules.TEXT_LIMITS: dict[str, int]` (`name` 80, `headline` 120, `location` 80, `bio` 2000, `email` 254, `phone` 32, in `PROFILE_FIELDS` order); `class FieldError(ValueError)` with `.field: str`, `.message: str`; `validate_profile(body: object) -> dict` (every `PROFILE_FIELDS` key; text stripped, empty → `None`; `links` a list of `{"label", "url"}`).
  - `credit.field_error(field: str, message: str, status: int = 400)` → `(Response, status)`, body `{"error": {"code": "invalid", "message": message, "field": field}}`.
  - view `credit_save` (`PUT /api/v1/credit`, `@require_auth`), returning the `GET` shape.
  - `access_expectations._ADMIN_WRITES` row `("/credit", "PUT")`.

Field keys in errors (Global Constraints): `name|headline|location|bio|email|phone|links|links.<i>.label|links.<i>.url`
or the unknown key itself. One addition this task makes and reports: a body
that is not a JSON object answers field `"body"` (the client never sends one;
there is no field to name). The viewer's 403 comes from the access hook, not
from the view (there is no admin decorator).

- [ ] **Step 1: Write the failing validator tests**

Create `tests/admin/test_credit_rules.py`:

```python
"""v275 (spec v274 B3, B5): the Credit profile's field rules."""
import pytest

from swingbot.admin import credit_rules as rules
from swingbot.core.db.repositories.credit import PROFILE_FIELDS

EMPTY = {"name": None, "headline": None, "location": None, "bio": None,
         "email": None, "phone": None, "links": []}


def _field(body) -> str:
    with pytest.raises(rules.FieldError) as caught:
        rules.validate_profile(body)
    assert caught.value.message
    return caught.value.field


def test_limits_cover_every_text_field_in_profile_order():
    assert tuple(rules.TEXT_LIMITS) + ("links",) == PROFILE_FIELDS
    assert rules.TEXT_LIMITS == {"name": 80, "headline": 120, "location": 80, "bio": 2000,
                                 "email": 254, "phone": 32}
    assert rules.MAX_LINKS == 8


def test_an_empty_body_is_a_full_replacement_with_nothing_set():
    assert rules.validate_profile({}) == EMPTY


def test_text_is_stripped_and_blank_is_unset():
    clean = rules.validate_profile({"name": "  Ada  ", "bio": "one\ntwo", "headline": "   ",
                                    "location": None})
    assert clean["name"] == "Ada" and clean["bio"] == "one\ntwo"
    assert clean["headline"] is None and clean["location"] is None
    assert list(clean) == list(PROFILE_FIELDS)


def test_a_full_profile_passes_unchanged():
    body = {"name": "Ada Example", "headline": "Engineer", "location": "Berlin",
            "bio": "x" * 2000, "email": "ada@example.com", "phone": "+49 (30) 123-45",
            "links": [{"label": "GitHub", "url": "https://github.com/example"}] * 8}
    assert rules.validate_profile(body) == body


@pytest.mark.parametrize("field,limit", sorted(rules.TEXT_LIMITS.items()))
def test_each_text_field_is_capped(field, limit):
    value = "1" * (limit + 1) if field == "phone" else "a" * (limit + 1)
    if field == "email":
        value = "a" * (limit - 11) + "@example.com"
    assert _field({field: value}) == field


@pytest.mark.parametrize("email", ["ada", "ada@", "@example.com", "ada@example",
                                   "a da@example.com", "ada@@example.com"])
def test_a_bad_email_names_the_field(email):
    assert _field({"email": email}) == "email"


@pytest.mark.parametrize("phone", ["+49 30 1234 x5", "call me", "12;34", "1" * 33])
def test_a_bad_phone_names_the_field(phone):
    assert _field({"phone": phone}) == "phone"


@pytest.mark.parametrize("field", ["name", "bio", "email"])
def test_a_non_text_value_names_the_field(field):
    assert _field({field: 42}) == field


def test_an_unknown_key_is_named():
    assert _field({"name": "Ada", "avatar": "x"}) == "avatar"
    assert _field({"updated_at": None}) == "updated_at"


def test_a_body_that_is_not_an_object_is_refused():
    assert _field(["name"]) == "body"
    assert _field(None) == "body"


def test_nine_links_are_refused():
    link = {"label": "Site", "url": "https://example.com"}
    assert _field({"links": [link] * 9}) == "links"


@pytest.mark.parametrize("links,field", [
    ("https://example.com", "links"),
    ([["Site", "https://example.com"]], "links"),
    ([{"label": "Site"}], "links"),
    ([{"label": "Site", "url": "https://example.com", "icon": "x"}], "links"),
    ([{"label": "", "url": "https://example.com"}], "links.0.label"),
    ([{"label": "x" * 41, "url": "https://example.com"}], "links.0.label"),
    ([{"label": "Ok", "url": "https://a.example"},
      {"label": "Site", "url": "http://example.com"}], "links.1.url"),
    ([{"label": "Site", "url": "javascript:alert(1)"}], "links.0.url"),
    ([{"label": "Site", "url": "https://exa mple.com"}], "links.0.url"),
    ([{"label": "Site", "url": "https://e.com/" + "a" * 290}], "links.0.url"),
    ([{"label": 7, "url": "https://example.com"}], "links.0.label"),
])
def test_a_bad_link_names_its_row_and_part(links, field):
    assert _field({"links": links}) == field


def test_a_link_is_stripped():
    clean = rules.validate_profile({"links": [{"label": " GitHub ", "url": " https://g.com/x "}]})
    assert clean["links"] == [{"label": "GitHub", "url": "https://g.com/x"}]
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_credit_rules.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.admin.credit_rules'`.

- [ ] **Step 3: Write the rules module**

Create `swingbot/admin/credit_rules.py`:

```python
"""v275 (spec v274 B3, B5): what the Credit page's admin writes accept.

Pure: no Flask, no database. The PUT view calls validate_profile() before the
repository (which stores what it is given); FieldError names the field the
client marks inline: a PROFILE_FIELDS key, "links.<i>.label|url", the unknown
key itself, or "body" for a body that is not a JSON object.
"""
from __future__ import annotations

import re
from typing import Any

from swingbot.core.db.repositories.credit import PROFILE_FIELDS

MAX_LINKS = 8
LINK_LABEL_MAX = 40
LINK_URL_MAX = 300

#: Characters per text field, in PROFILE_FIELDS order.
TEXT_LIMITS: dict[str, int] = {"name": 80, "headline": 120, "location": 80, "bio": 2000,
                               "email": 254, "phone": 32}

_LABELS = {"name": "Name", "headline": "Headline", "location": "Location", "bio": "Bio",
           "email": "Email", "phone": "Phone"}
_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "email": (re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"), "Enter an email like name@example.com."),
    "phone": (re.compile(r"^[0-9 +()\-]{1,32}$"), "Use digits, spaces and + ( ) - only."),
}
_URL = re.compile(r"^https://\S+$")


class FieldError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def _text(field: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise FieldError(field, f"{_LABELS[field]} must be text.")
    value = value.strip()
    if not value:
        return None
    if len(value) > TEXT_LIMITS[field]:
        raise FieldError(field, f"{_LABELS[field]} must be at most {TEXT_LIMITS[field]} characters.")
    pattern = _PATTERNS.get(field)
    if pattern is not None and not pattern[0].match(value):
        raise FieldError(field, pattern[1])
    return value


def _part(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _link(index: int, item: Any) -> dict[str, str]:
    if not isinstance(item, dict) or set(item) != {"label", "url"}:
        raise FieldError("links", f"Link {index + 1} needs exactly a label and a URL.")
    label, url = _part(item["label"]), _part(item["url"])
    if not 1 <= len(label) <= LINK_LABEL_MAX:
        raise FieldError(f"links.{index}.label", f"Give each link a label of 1-{LINK_LABEL_MAX} characters.")
    if len(url) > LINK_URL_MAX or not _URL.match(url):
        raise FieldError(f"links.{index}.url",
                         f"Link URLs must start with https:// and be at most {LINK_URL_MAX} characters.")
    return {"label": label, "url": url}


def _links(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise FieldError("links", "Links must be a list.")
    if len(value) > MAX_LINKS:
        raise FieldError("links", f"At most {MAX_LINKS} links.")
    return [_link(index, item) for index, item in enumerate(value)]


def validate_profile(body: object) -> dict:
    """The clean profile for CreditRepository.save_profile(); raises FieldError."""
    if not isinstance(body, dict):
        raise FieldError("body", "Send the profile as a JSON object.")
    for key in body:
        if key not in PROFILE_FIELDS:
            raise FieldError(str(key), f"Unknown field {key!r}.")
    clean: dict[str, Any] = {field: _text(field, body.get(field)) for field in TEXT_LIMITS}
    clean["links"] = _links(body.get("links"))
    return clean
```

- [ ] **Step 4: Run the validator tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_credit_rules.py`
Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 5: Write the failing PUT tests**

Append to `tests/admin/test_api_v1_credit.py` (add `from tests._contracts.v1_auth_door_contract import V1AuthDoorContract`
to the imports at the top):

```python
# --- PUT /api/v1/credit (admin) -----------------------------------------------

WRITES = [("PUT", "/api/v1/credit")]


class TestV1AuthDoorContract(V1AuthDoorContract):
    @pytest.fixture(params=WRITES, ids=[f"{m} {p}" for m, p in WRITES])
    def route(self, request):
        return request.param


@pytest.fixture
def audit(admin_app, monkeypatch):
    from swingbot.admin.api_v1 import credit as credit_api

    seen: list[tuple] = []
    monkeypatch.setattr(credit_api.security_log, "record",
                        lambda kind, outcome, *, principal=None, detail=None:
                        seen.append((kind, outcome, principal, dict(detail or {}))))
    return seen


def _put(client, auth, body):
    return client.put("/api/v1/credit", headers=auth, json=body)


def test_an_admin_save_replaces_the_profile_and_returns_the_read_shape(client, auth, fake, audit):
    fake.put_cv(PDF)
    r = _put(client, auth, {"name": " Ada ", "email": "ada@example.com", "links": LINKS})
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert_shape(body, CREDIT_SHAPE)
    assert body["name"] == "Ada" and body["links"] == LINKS and body["headline"] is None
    assert body["cv"]["has_cv"] is True and body["updated_at"] is not None
    assert fake.get_profile()["name"] == "Ada"
    assert client.get("/api/v1/credit").get_json()["name"] == "Ada"


def test_a_second_save_is_a_full_replacement(client, auth, fake, audit):
    _put(client, auth, {"name": "Ada", "headline": "Engineer"})
    body = _put(client, auth, {"name": "Ada"}).get_json()
    assert body["headline"] is None


def test_a_save_is_audited_with_its_size_never_its_content(client, auth, fake, audit):
    payload = '{"name": "Ada", "bio": "secret-ish text"}'
    r = client.put("/api/v1/credit", headers=auth, data=payload, content_type="application/json")
    assert r.status_code == 200
    [(kind, outcome, principal, detail)] = audit
    assert (kind, outcome, principal) == ("credit_profile_saved", "ok", "admin")
    assert detail == {"bytes": len(payload.encode("utf-8"))}
    assert "secret-ish" not in repr(audit)


@pytest.mark.parametrize("body,field", [
    ({"email": "not-an-email"}, "email"),
    ({"phone": "call me"}, "phone"),
    ({"links": [{"label": "Site", "url": "http://example.com"}]}, "links.0.url"),
    ({"links": [{"label": "Site", "url": "https://example.com"}] * 9}, "links"),
    ({"name": "Ada", "avatar": "x"}, "avatar"),
    ({"bio": "x" * 2001}, "bio"),
])
def test_a_bad_field_is_a_400_naming_it_and_nothing_is_written(client, auth, fake, audit,
                                                               body, field):
    r = _put(client, auth, body)
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["field"] == field
    assert fake.profile is None and audit == []


def test_a_non_object_body_is_a_400(client, auth, fake, audit):
    r = client.put("/api/v1/credit", headers=auth, data="[1]", content_type="application/json")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["field"] == "body"


def test_a_viewer_save_is_refused_before_the_view(viewer_client, fake, audit):
    client, _row = viewer_client
    r = client.put("/api/v1/credit", json={"name": "Mallory"})
    assert_error(r, "forbidden", 403)
    assert fake.profile is None and audit == []
```

- [ ] **Step 6: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py`
Expected: the new PUT tests FAIL with 405 (`expected HTTP 200, got 405`), the door contract's `test_requires_login[PUT /api/v1/credit]` FAILS with 405, and `test_access_contract.py` is not yet affected.

- [ ] **Step 7: Add the write view**

In `swingbot/admin/api_v1/credit.py`, extend the docstring's route table with
`PUT  /api/v1/credit     admin   full replacement, credit_rules.validate_profile`,
replace the module's import block with this one, and append the code after it
to the end of the module:

```python
from flask import Response, jsonify, request

from swingbot.admin import app as _app  # module, not names: tests reload app
from swingbot.admin import credit_rules, security_log
from swingbot.core.db.repositories.credit import PROFILE_FIELDS, credit_repo

from . import api_v1, error, iso
from .auth import require_auth
```

```python
def field_error(field: str, message: str, status: int = 400):
    """The v1 error body (api_v1.error's shape) plus the field the client marks inline."""
    return jsonify({"error": {"code": "invalid", "message": message, "field": field}}), status


def _actor() -> str | None:
    """Who wrote, for the audit: the session principal, else the Basic user
    require_auth already verified (resolve_principal reads the session only)."""
    principal = _app.resolve_principal()
    if principal is not None:
        return principal.get("username")
    auth = request.authorization
    return auth.username if auth else None


@api_v1.route("/credit", methods=["PUT"])
@require_auth
def credit_save():
    """Admin only: the access hook refuses a viewer's PUT before this runs."""
    try:
        clean = credit_rules.validate_profile(request.get_json(silent=True))
    except credit_rules.FieldError as exc:
        return field_error(exc.field, exc.message)
    repo = credit_repo()
    profile = repo.save_profile(clean)
    security_log.record("credit_profile_saved", "ok", principal=_actor(),
                        detail={"bytes": len(request.get_data())})
    return jsonify(credit_payload(profile, repo.get_cv_meta()))
```

`credit_rules` imports only the repository module and `re`, so the endpoint's
import order stays sound (`app.py` registers endpoint modules from its bottom).

- [ ] **Step 8: Classify the write**

In `tests/admin/access_expectations.py`, add to `_ADMIN_WRITES` in
alphabetical place (before `("/jobs/tune", "POST")`):

```python
    ("/credit", "PUT"),  # v275: the Credit page's profile (viewer 403 from the hook)
```

- [ ] **Step 9: Run the four files to see them pass**

Run:
```bash
python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py
python scripts/dev/testrun.py file tests/admin/test_credit_rules.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
python scripts/dev/testrun.py file tests/admin/test_access.py
```
Expected: each `0 failed`, `0 xfailed`; the viewer test **ran** (needs the
database). Then `python scripts/dev/complexity_gate.py` exits 0
(`validate_profile`, `_text` and `_link` each stay well under 15).

- [ ] **Step 10: Commit**

```bash
git add swingbot/admin/credit_rules.py tests/admin/test_credit_rules.py
git commit -m "feat(v275): credit profile field rules (V275-6)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add swingbot/admin/api_v1/credit.py tests/admin/test_api_v1_credit.py tests/admin/access_expectations.py
git commit -m "feat(v275): admin PUT /api/v1/credit with audit (V275-6)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-7: `POST /api/v1/credit/cv` upload with caps and audit

**Model:** sonnet — one multipart write view after the `.env` import precedent, a three-line byte check, and tests at both size limits.

**Files:**
- Modify: `swingbot/admin/credit_rules.py` (`CV_MAX_BYTES`, `PDF_MAGIC`, `CV_MESSAGE`, `check_cv`)
- Modify: `tests/admin/test_credit_rules.py`
- Modify: `swingbot/admin/api_v1/credit.py` (view `credit_cv_upload`)
- Modify: `tests/admin/test_api_v1_credit.py`
- Modify: `tests/admin/access_expectations.py` (`_ADMIN_WRITES`)

**Interfaces:**
- Consumes: `CreditRepository.put_cv(content: bytes) -> dict` (V275-3); `cv_payload`, `field_error`, `_actor`, `credit_repo`, `install_fake`, the `audit` fixture and `WRITES` list in `tests/admin/test_api_v1_credit.py` (V275-4, V275-6); v272 `app.config["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024` with 413 → `{"error": {"code": "too_large"}}`; `security_log.record` kind `"credit_cv_uploaded"` (V275-1).
- Produces: `credit_rules.CV_MAX_BYTES = 1992294`, `credit_rules.PDF_MAGIC = b"%PDF-"`, `credit_rules.CV_MESSAGE = "CV must be a PDF of at most 1.9 MB"`, `credit_rules.check_cv(data: bytes) -> str | None`; view `credit_cv_upload` (`POST /api/v1/credit/cv`, `@require_auth`) returning `cv_payload(meta)`; `access_expectations._ADMIN_WRITES` row `("/credit/cv", "POST")`.

Limits (spec B6): the file cap is 1.9 MiB, leaving about 100 KiB of v272's
2 MiB body cap for the multipart envelope, so a borderline file gets the
view's own message and only a body past 2 MiB gets v272's generic 413. The
declared content type and filename are ignored; the bytes decide. The view
reads at most `CV_MAX_BYTES + 1` bytes from the part. A refused upload writes
nothing and is not audited (the audit records completed writes, size only).

- [ ] **Step 1: Write the failing rule tests**

Append to `tests/admin/test_credit_rules.py`:

```python
# --- the CV file (spec v274 B5, B6) -------------------------------------------

def test_cv_limits():
    assert rules.CV_MAX_BYTES == 1992294 == int(1.9 * 1024 * 1024)
    assert rules.CV_MAX_BYTES < 2 * 1024 * 1024
    assert rules.PDF_MAGIC == b"%PDF-"
    assert rules.CV_MESSAGE == "CV must be a PDF of at most 1.9 MB"


@pytest.mark.parametrize("data", [
    b"%PDF-1.4\n%%EOF\n",
    b"%PDF-" + b"0" * (rules.CV_MAX_BYTES - 5),
])
def test_a_pdf_within_the_cap_passes(data):
    assert rules.check_cv(data) is None


@pytest.mark.parametrize("data", [
    b"",
    b"PK\x03\x04 not a pdf",
    b" %PDF-1.4 leading space",
    b"%PDF-" + b"0" * (rules.CV_MAX_BYTES - 4),
])
def test_empty_non_pdf_and_over_cap_files_are_refused(data):
    assert rules.check_cv(data) == rules.CV_MESSAGE
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_credit_rules.py`
Expected: the new tests FAIL with `AttributeError: module 'swingbot.admin.credit_rules' has no attribute 'CV_MAX_BYTES'`.

- [ ] **Step 3: Add the CV rule**

Append to `swingbot/admin/credit_rules.py` (and add "and check_cv() the CV
upload's bytes" to its docstring's first paragraph):

```python
#: 1.9 MiB: under v272's 2 MiB request-body cap (MAX_CONTENT_LENGTH), with
#: ~100 KiB left for the multipart envelope, so a borderline file gets this
#: message instead of the generic 413. The client checks the same number.
CV_MAX_BYTES = 1992294
PDF_MAGIC = b"%PDF-"
CV_MESSAGE = "CV must be a PDF of at most 1.9 MB"


def check_cv(data: bytes) -> str | None:
    """None when `data` is a non-empty PDF within the cap. The declared
    content type and filename are never trusted: the bytes decide."""
    if not data or len(data) > CV_MAX_BYTES or not data.startswith(PDF_MAGIC):
        return CV_MESSAGE
    return None
```

- [ ] **Step 4: Run the rule tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_credit_rules.py`
Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 5: Write the failing upload tests**

In `tests/admin/test_api_v1_credit.py`, add `import io` to the imports, extend
`WRITES` to `[("PUT", "/api/v1/credit"), ("POST", "/api/v1/credit/cv")]`
(the door contract then covers the upload's anonymous 401 too), and append:

```python
# --- POST /api/v1/credit/cv (admin) -------------------------------------------

def _upload(client, headers, data: bytes, filename="cv.pdf", content_type="application/pdf"):
    return client.post("/api/v1/credit/cv", headers=headers,
                       data={"file": (io.BytesIO(data), filename, content_type)},
                       content_type="multipart/form-data")


def test_an_admin_upload_stores_the_file_and_returns_its_metadata(client, auth, fake, audit):
    r = _upload(client, auth, PDF)
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert_shape(body, CV_SHAPE)
    assert body["has_cv"] is True and body["size_bytes"] == len(PDF)
    assert body["uploaded_at"] is not None
    assert fake.cv == PDF
    assert client.get("/api/v1/credit/cv").data == PDF


def test_a_new_upload_replaces_the_cv_and_its_etag(client, auth, fake, audit):
    _upload(client, auth, PDF)
    other = b"%PDF-1.7\n% replaced\n%%EOF\n"
    _upload(client, auth, other)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": f'"{SHA}"'})
    assert r.status_code == 200 and r.data == other
    assert r.headers["ETag"] == f'"{hashlib.sha256(other).hexdigest()}"'


def test_an_upload_is_audited_with_its_size_never_its_content(client, auth, fake, audit):
    _upload(client, auth, PDF)
    assert audit == [("credit_cv_uploaded", "ok", "admin", {"bytes": len(PDF)})]


def test_the_declared_type_and_name_are_not_trusted(client, auth, fake, audit):
    r = _upload(client, auth, PDF, filename="cv.exe", content_type="application/octet-stream")
    assert r.status_code == 200 and fake.cv == PDF
    r = _upload(client, auth, b"<html>not a pdf</html>", filename="cv.pdf")
    assert_error(r, "invalid", 400)


@pytest.mark.parametrize("data", [
    b"",
    b"PK\x03\x04 a zip renamed .pdf",
    b"%PDF-" + b"0" * 1992290,  # CV_MAX_BYTES + 1, still under the 2 MiB body cap
], ids=["empty", "not-a-pdf", "over-the-file-cap"])
def test_a_refused_file_is_a_400_naming_file_and_nothing_is_written(client, auth, fake,
                                                                    audit, data):
    r = _upload(client, auth, data)
    assert_error(r, "invalid", 400)
    error = r.get_json()["error"]
    assert error["field"] == "file"
    assert error["message"] == "CV must be a PDF of at most 1.9 MB"
    assert fake.cv is None and audit == []


def test_no_file_part_is_a_400(client, auth, fake, audit):
    r = client.post("/api/v1/credit/cv", headers=auth, data={"other": "x"},
                    content_type="multipart/form-data")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["field"] == "file"


def test_a_body_past_two_mib_is_v272s_413(client, auth, fake, audit):
    r = _upload(client, auth, b"%PDF-" + b"0" * (2 * 1024 * 1024))
    assert_error(r, "too_large", 413)
    assert fake.cv is None and audit == []


def test_a_viewer_upload_is_refused_before_the_view(viewer_client, fake, audit):
    client, _row = viewer_client
    r = _upload(client, {}, PDF)
    assert_error(r, "forbidden", 403)
    assert fake.cv is None and audit == []
```

- [ ] **Step 6: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py`
Expected: the upload tests FAIL with 405 (`expected HTTP 200, got 405`) and
`test_requires_login[POST /api/v1/credit/cv]` FAILS; the GET and PUT tests still pass.

- [ ] **Step 7: Add the upload view**

Append to `swingbot/admin/api_v1/credit.py` (and add
`POST /api/v1/credit/cv  admin   multipart "file", credit_rules.check_cv` to
its docstring's route table):

```python
@api_v1.route("/credit/cv", methods=["POST"])
@require_auth
def credit_cv_upload():
    """Admin only (the access hook refuses a viewer). Multipart, one part
    `file`; a body past v272's MAX_CONTENT_LENGTH is a 413 before this reads."""
    upload = request.files.get("file")
    data = upload.read(credit_rules.CV_MAX_BYTES + 1) if upload is not None else b""
    problem = credit_rules.check_cv(data)
    if problem is not None:
        return field_error("file", problem)
    meta = credit_repo().put_cv(data)
    security_log.record("credit_cv_uploaded", "ok", principal=_actor(),
                        detail={"bytes": len(data)})
    return jsonify(cv_payload(meta))
```

The route shares the path `/credit/cv` with `credit_cv` (GET) as a separate
view: never merge them into one `methods=["GET", "POST"]` view (spec B5).

- [ ] **Step 8: Classify the write**

In `tests/admin/access_expectations.py`, add to `_ADMIN_WRITES` directly
after the `("/credit", "PUT")` row:

```python
    ("/credit/cv", "POST"),  # v275: the CV upload (viewer 403 from the hook)
```

- [ ] **Step 9: Run the four files to see them pass**

Run:
```bash
python scripts/dev/testrun.py file tests/admin/test_api_v1_credit.py
python scripts/dev/testrun.py file tests/admin/test_credit_rules.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
python scripts/dev/testrun.py file tests/admin_security/test_credit_cv_headers.py
```
Expected: each `0 failed`, `0 xfailed`; the 413 test and the viewer test
**ran**. If the 413 test gets a non-JSON 413, v272's handler is not in place:
stop and report `BLOCKED: v272's 413 JSON handler missing` (V275-1 should have
caught it). Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 10: Commit**

```bash
git add swingbot/admin/credit_rules.py tests/admin/test_credit_rules.py
git commit -m "feat(v275): CV byte check under the body cap (V275-7)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add swingbot/admin/api_v1/credit.py tests/admin/test_api_v1_credit.py tests/admin/access_expectations.py
git commit -m "feat(v275): admin CV upload with audit (V275-7)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-8: Serve `/credit` cold loads

**Model:** haiku — one word added to three parallel lists plus a test that mirrors an existing one; no judgement.

**Files:**
- Modify: `swingbot/admin/spa.py` (`WORKSPACES`)
- Modify: `scripts/dev/smoke_spa.py` (`WORKSPACES`)
- Modify: `tests/admin/access_expectations.py` (`SPA_WORKSPACES`)
- Modify: `tests/admin/test_spa_serving.py` (local `SPA_WORKSPACES`, new test)

**Interfaces:**
- Consumes: Plan A's state of these four files (`"guide"` already present in each, its own line in `spa.WORKSPACES`' destinations row before the `# pre-v202 names` comment).
- Produces: `"credit"` in `spa.WORKSPACES` (destinations row, before `"analytics"`), in `smoke_spa.WORKSPACES`, and in `access_expectations.SPA_WORKSPACES` (alphabetical, between `"cockpit"` and `"dashboard"`); test `test_credit_is_a_served_destination_not_an_old_name`.

Why: a route in `app.routes.ts` that is missing from `spa.WORKSPACES` works
when reached by a click and 404s on a reload, a bookmark or a pasted link —
and `/credit` is above all a pasted link (the logged-out page). V275-13 adds the
Angular route; `test_every_angular_route_is_served_on_reload` would fail then
without this task. Adding the workspace serves two new non-v1 rules
(`/credit`, `/credit/<path:_rest>`), which the access contract classifies as
`public` through `SPA_WORKSPACES`. The removal note that
`test_calendar_is_a_served_destination_not_an_old_name` slices (from
`pre-v202 names --` in the doc comment to `WORKSPACES = (`) must not name
`credit`.

- [ ] **Step 1: Write the failing test**

In `tests/admin/test_spa_serving.py`, append `"credit"` to the module's local
`SPA_WORKSPACES` tuple (after Plan A's `"guide"`), then add after
`test_calendar_is_a_served_destination_not_an_old_name` (and Plan A's guide
test, if it sits there):

```python
def test_credit_is_a_served_destination_not_an_old_name(client, built):
    """v275 (spec v274 B1): /credit is the public Credit page, opened cold from
    a pasted link far more often than by a click. It sits in the destinations
    row, ahead of the old names Phase 4's close-out deletes, the removal note
    does not name it, and the deploy smoke test checks it."""
    import inspect

    from scripts.dev import smoke_spa

    destinations = spa.WORKSPACES[: spa.WORKSPACES.index("analytics")]
    assert "credit" in destinations
    assert spa.WORKSPACES.count("credit") == 1

    source = inspect.getsource(spa)
    removal_note = source[source.index("pre-v202 names --"): source.index("WORKSPACES = (")]
    assert "credit" not in removal_note

    assert "credit" in smoke_spa.WORKSPACES
    assert "credit" not in smoke_spa.LEGACY_WORKSPACES

    response = client.get("/credit")
    assert response.status_code == 200 and b"sb-root" in response.data
    assert client.get("/credit?from=login").status_code == 200
```

- [ ] **Step 2: Run it to see it fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_spa_serving.py`
Expected: `test_credit_is_a_served_destination_not_an_old_name` FAILS on
`assert "credit" in destinations`, and `test_each_workspace_serves_the_spa[credit]`
FAILS with 404.

- [ ] **Step 3: Serve the workspace**

In `swingbot/admin/spa.py`, inside `WORKSPACES`' destinations row, add a line
directly after Plan A's `"guide",` line (still before the
`# pre-v202 names, redirected client-side` comment):

```python
    "credit",  # v275 (spec v274 B1): the public Credit page, opened cold from a link
```

In `scripts/dev/smoke_spa.py`, add `"credit"` to `WORKSPACES` after Plan A's
`"guide", "guide/glossary"` entries (not to `LEGACY_WORKSPACES`).

In `tests/admin/access_expectations.py`, insert `"credit"` into
`SPA_WORKSPACES` between `"cockpit"` and `"dashboard"`; re-wrap the tuple's
lines under 100 characters, keeping alphabetical order.

- [ ] **Step 4: Run the serving, contract and smoke files to see them pass**

Run:
```bash
python scripts/dev/testrun.py file tests/admin/test_spa_serving.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
python scripts/dev/testrun.py file tests/admin/test_smoke_spa.py
```
Expected: each `0 failed`, `0 xfailed`. `test_access_contract.py` now carries
`GET /credit` and `GET /credit/<path:_rest>` as `public` rows (from
`SPA_WORKSPACES`) and its `test_every_served_rule_is_classified` passes.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/spa.py scripts/dev/smoke_spa.py tests/admin/access_expectations.py tests/admin/test_spa_serving.py
git commit -m "feat(v275): serve /credit on a cold load (V275-8)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

