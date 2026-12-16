# v275 — Credit page, part 1: prerequisite check, body cap, tables and repository

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B4, B6, B8 and "Brief-time corrections" (which wins).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, "What v272 must take over", Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V275-1..V275-3: prove v274 Plan A is on `main` and v272 is not (v275
ships ahead of v272, spec B6's reorder branch), add the 2 MiB request-body cap
with its JSON 413, create `credit_profile` and `credit_cv` (one revision, no
role grants: v272 adds those) and the `CreditRepository` every later backend
task reads and writes through.

**Writer's correction, binding on this part (check in review).** The index's
Global Constraints say `credit_profile` "promotes only `id`". `id` is in
`swingbot/core/db/codec.py:RESERVED_KEYS`: `schema.register()` refuses to
promote it and `split_doc()` refuses any record that carries it. So
`credit_profile` promotes **nothing** (`register(..., ())`,
`PROMOTION_REASONS["credit_profile"] = {}`), `credit_cv` promotes `content`,
`size_bytes`, `sha256`, and `CreditRepository` writes row `id = 1` with its own
`pg_insert ... ON CONFLICT (id)` (the `market_shock_state` precedent in
`swingbot/core/db/repositories/market_shock.py`), never the base `upsert`.
No later task depends on promotion; the repository contract in the ledger is
unchanged.

# Phase 1 — Gate, schema and store

### Task V275-1: Prerequisite check and the 2 MiB request-body cap with a JSON 413

**Model:** sonnet — a scripted state check plus one config line and one app-level error handler with tests; judgement only in proving the `.env` import still works.

**Files:**
- Modify: `swingbot/admin/app.py` (`app.config["MAX_CONTENT_LENGTH"]`, beside `SESSION_COOKIE_SAMESITE`)
- Modify: `swingbot/admin/api_v1/__init__.py` (`register()`: an app-level `errorhandler(413)` beside the 404 handler)
- Create: `tests/admin/test_body_limit.py`
- Modify: `tests/admin/test_api_v1_system_settings.py` (two `.env` import tests under the cap)
- Modify: `docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md` (one `## Handoff` line, nothing else)

**Interfaces:**
- Consumes: Plan A's `"guide"` workspace and `/guide` nav entry; `api_v1.error(code, message, status)`; the `.env` import view `swingbot/admin/api_v1/system.py::import_settings` (multipart part `file` or `env_file`, or JSON `text`).
- Produces: `app.config["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024`; a body past it on any `/api/v1` path answers **413** with `{"error": {"code": "too_large", "message": "Request body is larger than 2 MB."}}` (paths outside `/api/v1` keep Werkzeug's own 413, as the 404 handler does); `api_v1.BODY_LIMIT_MESSAGE = "Request body is larger than 2 MB."`; a `## Handoff` line recording "v275 owns the body cap until v272 takes it over".

**Why this task exists (spec B6, last bullet — the reorder branch, partner decision 2026-12-16).**
v275 ships **before** v272 (security hardening), which is not implemented: none of
`swingbot/admin/security_headers.py`, `security_log.py`, `request_budget.py`,
`swingbot/core/db/grants.py` or `tests/admin_security/` exists. Spec B6 says that in this order
Plan B's first task adds the 2 MB body cap itself (the CV upload, V275-7, relies on it) and the CV
path's headers (V275-5). The cap is app-wide: today it also caps the only other upload, the `.env`
import, which is far smaller — this task proves that import still works. **Owner:** v272 takes the
cap over when it lands (its V272-4) and deletes this copy — the config line, the 413 handler and
`tests/admin/test_body_limit.py` — in that same task; the v272 index's `## Handoff` lists it.
Nothing in this task (or this plan) imports or names a v272 module as if it existed.

If Step 1 prints anything but `STATE OK`, stop, change nothing, and report
`BLOCKED: <the printed problems>`.

- [ ] **Step 1: Check the state this plan was written against (stop on any problem)**

Run from the worktree root:

```bash
python - <<'PY'
import importlib.util
import pathlib
import subprocess

problems: list[str] = []
root = pathlib.Path(".")

# v275 ships ahead of v272: if any v272 module is already on disk, the plan's
# reorder branch is wrong and the partner must decide again.
for module in ("swingbot.admin.security_headers", "swingbot.admin.security_log",
               "swingbot.admin.request_budget", "swingbot.core.db.grants"):
    if importlib.util.find_spec(module) is not None:
        problems.append(f"{module} exists: v272 landed first, this plan assumes it has not")
if (root / "tests/admin_security").exists():
    problems.append("tests/admin_security/ exists: v272 landed first")

app_py = (root / "swingbot/admin/app.py").read_text(encoding="utf-8")
if "MAX_CONTENT_LENGTH" in app_py:
    problems.append("app.py already sets MAX_CONTENT_LENGTH: read it before adding a second one")

spa = (root / "swingbot/admin/spa.py").read_text(encoding="utf-8")
if '"guide"' not in spa:
    problems.append("Plan A: 'guide' not in spa.py (V274-2)")
if "'/guide'" not in (root / "frontend/src/app/shell/nav.ts").read_text(encoding="utf-8"):
    problems.append("Plan A: no '/guide' entry in NAV_ENTRIES (V274-3)")

heads = subprocess.run(["python", "-m", "alembic", "heads"], capture_output=True, text=True)
head_lines = [line for line in heads.stdout.splitlines() if "(head)" in line]
if len(head_lines) != 1:
    problems.append(f"alembic heads is not a single head: {heads.stdout!r} {heads.stderr[-300:]!r}")

print("\n".join(problems) if problems else "STATE OK")
print("alembic head:", head_lines[0] if head_lines else "?")
PY
```

Expected: `STATE OK` and one `alembic head: v2NN_00N (head)` line (`v267_001` when this plan was
amended on 2026-12-16). Write the head id down: V275-2 uses it as `down_revision`.

- [ ] **Step 2: Read what the app does with bodies and errors today**

```bash
grep -n "app.config\|after_request\|errorhandler" swingbot/admin/app.py
grep -n "def register\|errorhandler\|def _handle\|def error" swingbot/admin/api_v1/__init__.py
grep -n "request.files\|get_json\|get_data" swingbot/admin/api_v1/system.py
```

Expected: `app.config` sets cookie flags only (no `MAX_CONTENT_LENGTH`); `register()` installs the
`ApiError` and 404 handlers; `import_settings` reads `request.files["file" | "env_file"]` or JSON
`text`. No other admin view reads a request body larger than a JSON form.

- [ ] **Step 3: Write the failing tests**

Create `tests/admin/test_body_limit.py`:

```python
"""v275 (spec v274 B6, the reorder branch): a 2 MiB request-body cap with a JSON 413.

v275 ships ahead of v272. v272's V272-4 takes this cap over and deletes this
file together with the config line in app.py and the 413 handler in
api_v1.register() -- see the v272 index's Handoff.
"""
import io

from tests.admin.api_v1_contract import assert_error

LIMIT = 2 * 1024 * 1024
IMPORT = "/api/v1/system/settings/import"


def test_the_admin_app_caps_request_bodies_at_two_mib(admin_app):
    assert admin_app.config["MAX_CONTENT_LENGTH"] == LIMIT


def test_a_multipart_body_past_the_cap_is_a_json_413(client, auth):
    big = io.BytesIO(b"LOG_LEVEL=DEBUG\n" + b"#" * LIMIT)
    r = client.post(IMPORT, headers=auth, data={"file": (big, "big.env")},
                    content_type="multipart/form-data")
    assert_error(r, "too_large", 413)
    assert r.get_json()["error"]["message"] == "Request body is larger than 2 MB."


def test_a_json_body_past_the_cap_is_a_json_413(client, auth):
    r = client.post(IMPORT, headers=auth, data=b'{"text": "' + b"#" * LIMIT + b'"}',
                    content_type="application/json")
    assert_error(r, "too_large", 413)


def test_the_message_constant_is_the_one_the_handler_sends(admin_app):
    from swingbot.admin import api_v1

    assert api_v1.BODY_LIMIT_MESSAGE == "Request body is larger than 2 MB."
```

Append to `tests/admin/test_api_v1_system_settings.py`, after
`test_an_empty_import_is_rejected` (add `import io` to its imports):

```python
# --- v275: the 2 MiB request-body cap must not break the .env import --------

def test_a_normal_env_file_upload_still_imports_under_the_body_cap(logged_in, env_file):
    upload = io.BytesIO(b"LOG_LEVEL=DEBUG\n" + b"# padding\n" * 5000)   # ~50 KB, far under 2 MiB
    r = logged_in.post("/api/v1/system/settings/import",
                       data={"file": (upload, "swingbot-settings.env")},
                       content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["applied"] == 1
    assert env_file.read()["LOG_LEVEL"] == "DEBUG"


def test_an_env_upload_past_the_body_cap_is_refused_and_writes_nothing(logged_in, env_file):
    env_file({"LOG_LEVEL": "INFO"})
    upload = io.BytesIO(b"LOG_LEVEL=DEBUG\n" + b"#" * (2 * 1024 * 1024))
    r = logged_in.post("/api/v1/system/settings/import",
                       data={"file": (upload, "big.env")},
                       content_type="multipart/form-data")
    assert_error(r, "too_large", 413)
    assert env_file.read()["LOG_LEVEL"] == "INFO"
```

- [ ] **Step 4: Run them to see them fail**

```bash
python scripts/dev/testrun.py file tests/admin/test_body_limit.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py
```

Expected: `test_the_admin_app_caps_request_bodies_at_two_mib` FAILS (`None != 2097152`), the two
413 tests FAIL (the oversized import is parsed and answers 200), the constant test FAILS
(`AttributeError`), the over-cap `.env` test FAILS, and the normal-upload test **passes** already
(it pins today's behaviour so the cap cannot break it).

- [ ] **Step 5: Set the cap**

In `swingbot/admin/app.py`, directly after `app.config["SESSION_COOKIE_SAMESITE"] = "Lax"`:

```python
# v275 (spec v274 B6, reorder branch): a 2 MiB cap on every request body
# (multipart envelope included). The CV upload's own file cap (1.9 MiB,
# credit_rules.CV_MAX_BYTES) sits under it so a borderline CV gets the view's
# message; the .env import, the only other upload, is far smaller. Werkzeug
# raises 413 when a view reads a larger body; api_v1.register() turns that into
# the v1 JSON error on /api/v1. v272 (V272-4) takes this line over and deletes
# this copy when it lands.
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
```

- [ ] **Step 6: Answer the 413 as the v1 JSON error**

In `swingbot/admin/api_v1/__init__.py`, add a module constant beside `DEFAULT_PER_PAGE`:

```python
#: v275: the body-cap refusal (app.config["MAX_CONTENT_LENGTH"]); v272 takes it over.
BODY_LIMIT_MESSAGE = "Request body is larger than 2 MB."
```

and in `register()`, directly after the `_handle_not_found` handler:

```python
    @app.errorhandler(413)
    def _handle_too_large(exc):
        # v275: MAX_CONTENT_LENGTH refusals become the one v1 error body on
        # /api/v1, scoped by path exactly like the 404 handler above.
        if request.path.startswith("/api/v1"):
            return error("too_large", BODY_LIMIT_MESSAGE, 413)
        return exc
```

Change nothing else in either module.

- [ ] **Step 7: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/admin/test_body_limit.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_skeleton.py
python scripts/dev/complexity_gate.py
```

Expected: each file `0 failed`, `0 xfailed`, the tests **ran** (the admin suite needs the shared test
database for `admin_app`; run `/replicate-prod-db` first if nothing has this session). The complexity
gate exits 0.

- [ ] **Step 8: Record the B6 owner decision in the index's Handoff**

Append one line at the end of `## Handoff` in
`docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md` (replace `<sha>` with the short SHA
of this task's code commit from Step 9, `<plan-a sha>` with `git log -1 --format=%h --grep "V274-"`,
and the head id from Step 1):

```markdown
- V275-1 (state checked): v272 is **not** on `main`; spec B6's "if v272 is reordered" branch is taken. v275 owns `MAX_CONTENT_LENGTH` = 2 MiB and its JSON 413 (`<sha>`) until v272's V272-4 takes both over and deletes v275's copy. Plan A is on `main` (`<plan-a sha>`). Alembic head at V275-1: `<head id>`.
```

- [ ] **Step 9: Commit**

```bash
git add swingbot/admin/app.py swingbot/admin/api_v1/__init__.py \
        tests/admin/test_body_limit.py tests/admin/test_api_v1_system_settings.py
git commit -m "feat(v275): 2 MiB request-body cap with a JSON 413 (V275-1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md
git commit -m "docs(v275): V275-1 state checked, v275 owns the body cap until v272" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-2: Tables `credit_profile` and `credit_cv`, revision `v275_001`

**Model:** opus — a schema change with an Alembic revision and the rollback classifier (model-routing: schema migrations are opus).

**Files:**
- Modify: `swingbot/core/db/schema.py` (two tables after `admin_snapshots`; two `PROMOTION_REASONS` entries after `"admin_snapshots"`)
- Create: `swingbot/core/db/migrations/versions/v275_001_credit.py`
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED` rows)
- Create: `tests/db/test_v275_credit_schema.py`

**Interfaces:**
- Consumes: the alembic head V275-1 printed (and recorded in the index's `## Handoff`).
- Produces: `schema.credit_profile` (`id SMALLINT PK autoincrement=False CHECK (id = 1)`, `doc`, `updated_at`; promotes nothing); `schema.credit_cv` (`id` as above, `content BYTEA NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `doc`, `updated_at`; promotes `content`, `size_bytes`, `sha256`); `PROMOTION_REASONS["credit_profile"] == {}`, `PROMOTION_REASONS["credit_cv"]` with three lines; revision `v275_001` with module-level `TABLES = ("credit_profile", "credit_cv")`; no `ROLLBACK_SAFE`; no `GRANT` statement.

Traps: `id` is reserved (`codec.RESERVED_KEYS`) and is never promoted — see this
part's header. Do **not** add `ROLLBACK_SAFE` (`create_table` already scans safe,
so the code-only `/rollback` crosses it with nothing to override; spec "Brief-time corrections") and do **not** add an `INCOMPATIBLE_BOUNDARIES` row.
`credit_cv.updated_at` **is** the upload time; there is no `uploaded_at` column.
**No role grants:** v275 ships ahead of v272 (spec B6 reorder branch), so there
is no `swingbot/core/db/grants.py`, no `swingbot_admin` role and no grant
matrix to join; the tables are owned and used by the one application role, like
every table today. v272 adds `credit_profile` and `credit_cv` to its `WRITERS`
matrix (admin only) when it lands — the index's "What v272 must take over".
Never import or create `grants`.

- [ ] **Step 1: Sync the local replica (shared `swing-db`, port 56789)**

Run the `/replicate-prod-db` skill. DB tests skip silently without a
reachable test database (CI skips them too), so every run below must show the
new tests **passed**, never skipped.

- [ ] **Step 2: Write the failing schema and revision tests**

Create `tests/db/test_v275_credit_schema.py`:

```python
"""v275: revision v275_001 -- credit_profile and credit_cv, one row each (spec v274 B4)."""
import pathlib
import sys

import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db import events, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
REVISION = REPO / "swingbot" / "core" / "db" / "migrations" / "versions" / "v275_001_credit.py"
TABLES = ("credit_profile", "credit_cv")
CV_PROMOTED = ("content", "size_bytes", "sha256")

sys.path.insert(0, str(REPO / "scripts" / "ops"))
import rollback_migrations as rm  # noqa: E402


def _config() -> Config:
    return Config(str(REPO / "alembic.ini"))


def _revision():
    return ScriptDirectory.from_config(_config()).get_revision("v275_001")


def _checks(table: sa.Table) -> dict[str, str]:
    return {c.name: str(c.sqltext) for c in table.constraints if isinstance(c, sa.CheckConstraint)}


def test_both_tables_registered_with_reasons_contract_and_no_sse():
    assert schema.promoted_for("credit_profile") == ()
    assert schema.PROMOTION_REASONS["credit_profile"] == {}
    assert schema.promoted_for("credit_cv") == CV_PROMOTED
    assert set(schema.PROMOTION_REASONS["credit_cv"]) == set(CV_PROMOTED)
    for name in TABLES:
        assert schema.contract_violations(schema.METADATA.tables[name]) == []
        assert name not in events.TABLE_CHANNELS


def test_each_table_is_one_row_with_id_1():
    for table in (schema.credit_profile, schema.credit_cv):
        assert [c.name for c in table.primary_key.columns] == ["id"]
        assert isinstance(table.c.id.type, sa.SmallInteger) and table.c.id.autoincrement is False
        assert _checks(table) == {f"{table.name}_single_row": "id = 1"}
        assert list(table.indexes) == []


def test_profile_fields_live_in_doc_and_cv_columns_are_not_null():
    assert set(schema.credit_profile.c.keys()) == {"id", "doc", "updated_at"}
    cv = schema.credit_cv
    assert set(cv.c.keys()) == {"id", "content", "size_bytes", "sha256", "doc", "updated_at"}
    assert isinstance(cv.c.content.type, sa.LargeBinary)
    assert isinstance(cv.c.size_bytes.type, sa.Integer)
    assert isinstance(cv.c.sha256.type, sa.Text)
    assert all(cv.c[name].nullable is False for name in CV_PROMOTED)
    assert cv.c.updated_at.type.timezone is True


def test_the_revision_names_both_tables_and_grants_nothing():
    """v275 ships ahead of v272: no role exists yet; v272 grants swingbot_admin on both."""
    module = _revision().module
    assert module.TABLES == TABLES
    assert not hasattr(module, "grant_statements")
    assert "op.execute" not in REVISION.read_text(encoding="utf-8")


def test_v275_001_sits_on_the_single_prior_head():
    scripts = ScriptDirectory.from_config(_config())
    revision = scripts.get_revision("v275_001")
    assert scripts.get_revision(revision.down_revision) is not None
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v275_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_revision_scans_safe_for_rollback_and_declares_no_override():
    """/rollback is code-only: older code ignores two new tables, so create_table scans safe.

    Only a manual `alembic downgrade` drops the partner's CV; that path needs a pg_dump first.
    """
    verdict = rm.scan_upgrade(REVISION.read_text(encoding="utf-8"), revision="v275_001",
                              path=str(REVISION))
    assert verdict.safe is True and verdict.override is None
    assert not hasattr(_revision().module, "ROLLBACK_SAFE")


def test_downgrade_drops_both_tables_and_upgrade_restores_them(db_engine_empty):
    cfg = _config()
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        assert set(TABLES) <= set(sa.inspect(connection).get_table_names())
        downgrade(cfg, _revision().down_revision)
        remaining = set(sa.inspect(connection).get_table_names())
        assert not set(TABLES) & remaining and "admin_snapshots" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert set(TABLES) <= set(sa.inspect(connection).get_table_names())

```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/db/test_v275_credit_schema.py`
Expected: FAIL at collection or on `schema.credit_profile` (`AttributeError`)
and `get_revision("v275_001")` (no such revision).

- [ ] **Step 4: Declare the tables in `swingbot/core/db/schema.py`**

Insert directly after the `admin_snapshots = register(...)` statement (before
the `# v171: the shared market-data layer` comment):

```python
# v275: the Credit page (spec v274 Part B4). One row each (id = 1, a surrogate key and
# reserved, so never promoted). Written only by the admin's PUT /api/v1/credit and
# POST /api/v1/credit/cv through CreditRepository; read by the public GETs. No SSE.
# credit_profile keeps every profile field in doc; credit_cv's updated_at is the upload time.
credit_profile = register(sa.Table("credit_profile", METADATA,
    sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
    *standard_columns(),
    sa.CheckConstraint("id = 1", name="credit_profile_single_row")),
    ())

credit_cv = register(sa.Table("credit_cv", METADATA,
    sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
    sa.Column("content", sa.LargeBinary, nullable=False),
    sa.Column("size_bytes", sa.Integer, nullable=False),
    sa.Column("sha256", sa.Text, nullable=False),
    *standard_columns(),
    sa.CheckConstraint("id = 1", name="credit_cv_single_row")),
    ("content", "size_bytes", "sha256"))
```

In `PROMOTION_REASONS`, directly after the `"admin_snapshots": {...},` entry:

```python
    # v275: every profile field lives in doc; id is the reserved surrogate key.
    "credit_profile": {},
    "credit_cv": {
        "content": "NOT NULL PDF bytes served by GET /api/v1/credit/cv without parsing doc",
        "size_bytes": "NOT NULL byte count; the public meta read and the audit, without the bytes",
        "sha256": "NOT NULL ETag of the CV; a 304 is answered from it without loading the bytes",
    },
```

- [ ] **Step 5: Write the revision**

Run `python -m alembic heads` and use the single head it prints as
`down_revision` (it was `v267_001` when this plan was written and amended;
use whatever single head is on `main` now — the same id V275-1 recorded in the
index's Handoff). Create
`swingbot/core/db/migrations/versions/v275_001_credit.py`:

```python
"""v275: credit_profile and credit_cv -- the Credit page's profile and CV, one row each.

Additive tables, deliberately WITHOUT ROLLBACK_SAFE (spec v274 "Brief-time
corrections"); there is nothing to override, since create_table scans safe and
the code-only `/rollback` leaves both tables in place for older code to ignore.
The downgrade itself drops the partner's profile and CV bytes, so pg_dump both
tables before any `alembic downgrade`. The procedure is DEPLOY_HETZNER.md
"Rolling back past v275": pg_dump both tables, `alembic downgrade <down_revision>`
from this image, then deploy the older image.

No grants: v275 ships ahead of v272 (spec v274 B6, reorder branch). v272
adds both tables to its grant matrix (swingbot_admin only) when it lands.

Revision ID: v275_001
Revises: v267_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v275_001"
down_revision = "v267_001"  # = python -m alembic heads on main when implemented: REPLACE with that id
branch_labels = None
depends_on = None

TABLES = ("credit_profile", "credit_cv")
_TS = sa.TIMESTAMP(timezone=True)


def _standard() -> list[sa.Column]:
    return [
        sa.Column("doc", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table("credit_profile",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        *_standard(),
        sa.CheckConstraint("id = 1", name="credit_profile_single_row"))
    op.create_table("credit_cv",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        *_standard(),
        sa.CheckConstraint("id = 1", name="credit_cv_single_row"))


def downgrade() -> None:
    op.drop_table("credit_cv")
    op.drop_table("credit_profile")
```

Set both the `Revises:` docstring line and `down_revision` to the printed head.

- [ ] **Step 6: Excuse both tables from the unknown-field round trip**

`tests/db/test_unknown_field_round_trip.py::test_every_table_is_covered_or_excused`
requires every `METADATA` table in `CASES` or `NOT_REPOSITORY_BACKED`. The
base `insert`/`upsert` cannot write the reserved `id`, so add to
`NOT_REPOSITORY_BACKED`:

```python
    "credit_profile": "single row (id = 1) written only by CreditRepository.save_profile; "
                      "its round trip is tests/db/test_v275_credit_repository.py",
    "credit_cv": "single row (id = 1) written only by CreditRepository.put_cv; "
                 "its round trip is tests/db/test_v275_credit_repository.py",
```

- [ ] **Step 7: Run the narrow tests**

```bash
python scripts/dev/testrun.py file tests/db/test_v275_credit_schema.py
python scripts/dev/testrun.py file tests/db/test_schema_contract.py
python scripts/dev/testrun.py file tests/db/test_migrations.py
python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py
python scripts/dev/complexity_gate.py
```

Expected: every file `0 failed`, `0 xfailed`, and the DB tests **passed**
(not skipped) — `test_migrations.py`'s "migrations produce exactly the
declared schema" proves the revision equals `schema.py`. The complexity gate
exits 0.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/db/schema.py \
        swingbot/core/db/migrations/versions/v275_001_credit.py \
        tests/db/test_v275_credit_schema.py tests/db/test_unknown_field_round_trip.py
git commit -m "feat(v275): credit_profile and credit_cv tables, revision v275_001 (V275-2)" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-3: `CreditRepository`

**Model:** sonnet — one repository over two single-row tables, following the `market_shock_state` and `admin_snapshots` precedents.

**Files:**
- Create: `swingbot/core/db/repositories/credit.py`
- Create: `tests/db/test_v275_credit_repository.py`

**Interfaces:**
- Consumes: `schema.credit_profile`, `schema.credit_cv` (V275-2); `Repository` (`swingbot/core/db/repositories/base.py`: `__init__(table, key)`, `_tx(conn)`).
- Produces (ledger contract, every later backend task uses exactly these):
  - `CREDIT_ROW_ID = 1`
  - `PROFILE_FIELDS = ("name", "headline", "location", "bio", "email", "phone", "links")`
  - `class CreditRepository(Repository)`:
    - `get_profile(*, conn=None) -> dict` — every `PROFILE_FIELDS` key (`None` when unset, `links` a list, `[]` when unset) plus `updated_at: datetime | None` (`None` with no row).
    - `save_profile(profile: Mapping[str, Any], *, conn=None) -> dict` — replaces the whole profile (a missing field is stored as unset); returns the `get_profile` shape. Raises `ValueError` on a key outside `PROFILE_FIELDS`. Does **not** validate values: `credit_rules.validate_profile` (V275-6) does that before calling.
    - `get_cv_meta(*, conn=None) -> dict | None` — `{"size_bytes": int, "sha256": str, "uploaded_at": datetime}`; never selects `content`.
    - `get_cv(*, conn=None) -> bytes | None` — always `bytes`, never `memoryview`.
    - `put_cv(content: bytes, *, conn=None) -> dict` — replaces the CV, computes `sha256` (hex) and `size_bytes`, returns the `get_cv_meta` shape. Raises `ValueError` on empty content. Does **not** check the PDF magic or the cap (`credit_rules.check_cv`, V275-7).
  - `credit_repo() -> CreditRepository` (module singleton).

Traps: the base `upsert`/`insert` cannot write the reserved `id`, so every write
is an explicit `pg_insert(...).values(id=CREDIT_ROW_ID, ...)` with
`ON CONFLICT (id) DO UPDATE`. Stamp `updated_at` with `clock_timestamp()` (not
`now()`), so two writes in one transaction still order. psycopg may return
`bytea` as `memoryview`: convert with `bytes(...)`. An empty table is a measured
answer ("not filled in"), never an error (`known-traps.md`).

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_v275_credit_repository.py`:

```python
"""v275: CreditRepository -- the Credit page's profile and CV rows (spec v274 B4, B7)."""
import hashlib
from datetime import datetime

import pytest
import sqlalchemy as sa

from swingbot.core.db import schema
from swingbot.core.db.repositories import credit
from swingbot.core.db.repositories.base import Repository

PDF = b"%PDF-1.4\n% v275 test CV\n%%EOF\n"
OTHER_PDF = b"%PDF-1.7\n% replaced\n%%EOF\n"
LINKS = [{"label": "GitHub", "url": "https://github.com/example"},
         {"label": "LinkedIn", "url": "https://www.linkedin.com/in/example"}]
FULL = {"name": "Ada Example", "headline": "Engineer", "location": "Berlin",
        "bio": "Line one\nLine two", "email": "ada@example.com", "phone": "+49 30 1234",
        "links": LINKS}


def _rows(conn, table: sa.Table) -> int:
    return conn.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()


def _statements(conn) -> list[str]:
    seen: list[str] = []
    sa.event.listen(conn, "before_cursor_execute", lambda *a: seen.append(a[2]))
    return seen


def test_contract_names():
    assert credit.CREDIT_ROW_ID == 1
    assert credit.PROFILE_FIELDS == ("name", "headline", "location", "bio", "email",
                                     "phone", "links")
    assert issubclass(credit.CreditRepository, Repository)
    assert credit.credit_repo() is credit.credit_repo()


def test_empty_tables_read_as_not_filled_in(db_conn):
    repo = credit.CreditRepository()
    profile = repo.get_profile(conn=db_conn)
    assert profile == {"name": None, "headline": None, "location": None, "bio": None,
                       "email": None, "phone": None, "links": [], "updated_at": None}
    assert repo.get_cv_meta(conn=db_conn) is None
    assert repo.get_cv(conn=db_conn) is None


def test_save_profile_round_trips_every_field_and_links(db_conn):
    repo = credit.CreditRepository()
    saved = repo.save_profile(FULL, conn=db_conn)
    assert {k: saved[k] for k in credit.PROFILE_FIELDS} == FULL
    assert isinstance(saved["updated_at"], datetime) and saved["updated_at"].tzinfo is not None
    assert repo.get_profile(conn=db_conn) == saved


def test_saving_twice_keeps_one_row_and_the_second_save_replaces_the_whole_profile(db_conn):
    repo = credit.CreditRepository()
    first = repo.save_profile(FULL, conn=db_conn)
    second = repo.save_profile({"name": "Ada", "links": []}, conn=db_conn)
    assert _rows(db_conn, schema.credit_profile) == 1
    assert second["name"] == "Ada" and second["links"] == []
    assert second["bio"] is None and second["email"] is None      # a missing field is unset
    assert second["updated_at"] > first["updated_at"]
    row = db_conn.execute(sa.select(schema.credit_profile.c.id)).scalar_one()
    assert row == credit.CREDIT_ROW_ID


def test_save_profile_refuses_an_unknown_key_and_writes_nothing(db_conn):
    repo = credit.CreditRepository()
    with pytest.raises(ValueError, match="avatar"):
        repo.save_profile({**FULL, "avatar": "x"}, conn=db_conn)
    assert _rows(db_conn, schema.credit_profile) == 0


def test_put_cv_stores_bytes_size_and_hash(db_conn):
    repo = credit.CreditRepository()
    meta = repo.put_cv(PDF, conn=db_conn)
    assert meta["size_bytes"] == len(PDF)
    assert meta["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert isinstance(meta["uploaded_at"], datetime) and meta["uploaded_at"].tzinfo is not None
    assert set(meta) == {"size_bytes", "sha256", "uploaded_at"}
    assert repo.get_cv_meta(conn=db_conn) == meta
    content = repo.get_cv(conn=db_conn)
    assert type(content) is bytes and content == PDF


def test_replacing_the_cv_keeps_one_row_and_updates_hash_and_time(db_conn):
    repo = credit.CreditRepository()
    first = repo.put_cv(PDF, conn=db_conn)
    second = repo.put_cv(OTHER_PDF, conn=db_conn)
    assert _rows(db_conn, schema.credit_cv) == 1
    assert second["sha256"] == hashlib.sha256(OTHER_PDF).hexdigest() != first["sha256"]
    assert second["uploaded_at"] > first["uploaded_at"]
    assert repo.get_cv(conn=db_conn) == OTHER_PDF


def test_put_cv_refuses_empty_content(db_conn):
    repo = credit.CreditRepository()
    with pytest.raises(ValueError):
        repo.put_cv(b"", conn=db_conn)
    assert repo.get_cv_meta(conn=db_conn) is None


def test_cv_meta_never_selects_the_bytes(db_conn):
    """A 304 is answered from the meta read: the PDF must not cross the wire for it."""
    repo = credit.CreditRepository()
    repo.put_cv(PDF, conn=db_conn)
    seen = _statements(db_conn)
    repo.get_cv_meta(conn=db_conn)
    assert len(seen) == 1 and "content" not in seen[0].split("FROM")[0]


def test_profile_and_cv_are_independent(db_conn):
    repo = credit.CreditRepository()
    repo.put_cv(PDF, conn=db_conn)
    assert repo.get_profile(conn=db_conn)["updated_at"] is None
    repo.save_profile(FULL, conn=db_conn)
    assert repo.get_cv(conn=db_conn) == PDF


def test_without_a_connection_each_call_commits_its_own_transaction(store_db):
    repo = credit.CreditRepository()
    repo.save_profile({"name": "Ada"})
    meta = repo.put_cv(PDF)
    assert repo.get_profile()["name"] == "Ada"
    assert repo.get_cv_meta() == meta and repo.get_cv() == PDF
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/db/test_v275_credit_repository.py`
Expected: FAIL at collection — `ImportError: cannot import name 'credit'`.

- [ ] **Step 3: Write the repository**

Create `swingbot/core/db/repositories/credit.py`:

```python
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
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/db/test_v275_credit_repository.py
python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, `0 xfailed`, all eleven repository tests **passed** (not
skipped — if they skip, the replica from V275-2 Step 1 is not reachable; fix
that, never accept the skip). The complexity gate exits 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/credit.py tests/db/test_v275_credit_repository.py
git commit -m "feat(v275): CreditRepository over the profile and CV rows (V275-3)" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

