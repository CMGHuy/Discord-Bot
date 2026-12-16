# v275 — Credit page, part 1: prerequisite gate, tables and repository

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B4, B6, B8 and "Brief-time corrections" (which wins).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, the v272 contract, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V275-1..V275-3: prove v272 and v274 Plan A are on `main`, add the two
credit security-event kinds, create `credit_profile` and `credit_cv` (one
revision, grants through v272's guarded helper) and the `CreditRepository`
every later backend task reads and writes through.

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

### Task V275-1: Prerequisite gate and the credit security-event kinds

**Model:** sonnet — a scripted existence check plus a two-item tuple edit with its test; judgement only in reading v272's recorder.

**Files:**
- Modify (v272): `swingbot/admin/security_log.py` (`EVENT_KINDS`)
- Modify (v272): `tests/admin_security/test_security_events.py` (two new tests)
- Modify: `docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md` (one `## Handoff` line, nothing else)

**Interfaces:**
- Consumes: v272's names in the index's § v272 contract; Plan A's `"guide"` workspace and `/guide` nav entry.
- Produces: `security_log.EVENT_KINDS` contains `"credit_profile_saved"` and `"credit_cv_uploaded"` (appended after v272's own kinds, order of the existing ones unchanged); a `## Handoff` line recording "v272 owns MAX_CONTENT_LENGTH".

This task is the plan's gate. If Step 1 prints anything but `GATE OK`, stop,
change nothing, and report `BLOCKED: <the printed problems>` — no later task
may start on a missing v272 or Plan A name.

- [ ] **Step 1: Verify both prerequisites (stop on any problem)**

Run from the worktree root:

```bash
python - <<'PY'
import importlib
import pathlib
import subprocess

problems: list[str] = []


def need(module: str, *names: str):
    try:
        mod = importlib.import_module(module)
    except Exception as exc:  # the gate reports, it never crashes
        problems.append(f"{module}: import failed ({exc.__class__.__name__}: {exc})")
        return None
    problems.extend(f"{module}.{name} missing" for name in names if not hasattr(mod, name))
    return mod


need("swingbot.admin.security_headers", "CSP", "STATIC_HEADERS", "apply", "register")
need("swingbot.admin.security_log", "EVENT_KINDS", "record")
need("swingbot.admin.request_budget", "enforce_budget", "reset_all")
need("swingbot.core.db.grants", "WRITERS", "grant_if_role")
need("swingbot.admin.app", "resolve_principal")

app_mod = need("swingbot.admin.app", "app")
if app_mod is not None and app_mod.app.config.get("MAX_CONTENT_LENGTH") != 2 * 1024 * 1024:
    problems.append("app.config['MAX_CONTENT_LENGTH'] is not 2 MiB (v272 V272-4)")

root = pathlib.Path(".")
v1_init = (root / "swingbot/admin/api_v1/__init__.py").read_text(encoding="utf-8")
if "enforce_budget" not in v1_init:
    problems.append("api_v1/__init__.py does not call enforce_budget (v272 V272-6)")
if "admin-security" not in (root / "tests/suites.toml").read_text(encoding="utf-8"):
    problems.append("suite admin-security missing from tests/suites.toml (v272 V272-1)")
if not (root / "tests/admin_security/test_security_events.py").exists():
    problems.append("tests/admin_security/test_security_events.py missing (v272 V272-27)")

spa = need("swingbot.admin.spa", "WORKSPACES")
if spa is not None and "guide" not in spa.WORKSPACES:
    problems.append("Plan A: 'guide' not in spa.WORKSPACES (V274-2)")
if "'/guide'" not in (root / "frontend/src/app/shell/nav.ts").read_text(encoding="utf-8"):
    problems.append("Plan A: no '/guide' entry in NAV_ENTRIES (V274-3)")

heads = subprocess.run(["python", "-m", "alembic", "heads"], capture_output=True, text=True)
head_lines = [line for line in heads.stdout.splitlines() if "(head)" in line]
if len(head_lines) != 1:
    problems.append(f"alembic heads is not a single head: {heads.stdout!r} {heads.stderr[-300:]!r}")

print("\n".join(problems) if problems else "GATE OK")
print("alembic head:", head_lines[0] if head_lines else "?")
PY
```

Expected: `GATE OK` and one `alembic head: v2NN_00N (head)` line. Write the
head id down: V275-2 uses it as `down_revision`.

- [ ] **Step 2: Read v272's recorder before writing the test**

```bash
grep -n "EVENT_KINDS\|def record\|security_events_repo\|import" swingbot/admin/security_log.py
grep -n "^def test_\|^import\|^from\|security_events_repo" tests/admin_security/test_security_events.py
```

Note the name under which `security_log.py` reaches the repository (the
ledger of v272 names it `security_events_repo()`; the test below patches
`security_log.security_events_repo`). If v272 imported it under another
module-level name, patch that name instead — `monkeypatch.setattr` raises on a
wrong name, so a mismatch cannot pass silently.

- [ ] **Step 3: Write the failing tests**

Append to `tests/admin_security/test_security_events.py` (keep its existing
imports; add `from swingbot.admin import security_log` if it is not there):

```python
CREDIT_KINDS = ("credit_profile_saved", "credit_cv_uploaded")


def test_credit_event_kinds_are_known_once_and_appended():
    """v275 (spec v274 B6): the Credit page's two admin writes are audited."""
    kinds = security_log.EVENT_KINDS
    assert kinds[-2:] == CREDIT_KINDS
    assert len(set(kinds)) == len(kinds)


class _FakeEvents:
    def __init__(self):
        self.appended: list[tuple] = []

    def append(self, kind, outcome, *, principal=None, ip=None, detail=None, conn=None):
        self.appended.append((kind, outcome, principal, dict(detail or {})))


@pytest.mark.parametrize("kind", CREDIT_KINDS)
def test_credit_events_record_the_size_never_the_content(kind, admin_app, monkeypatch):
    fake = _FakeEvents()
    monkeypatch.setattr(security_log, "security_events_repo", lambda: fake)
    with admin_app.test_request_context("/api/v1/credit", method="PUT"):
        security_log.record(kind, "ok", principal="admin", detail={"bytes": 1234})
    assert fake.appended == [(kind, "ok", "admin", {"bytes": 1234})]
```

(`pytest` and the `admin_app` fixture come from the file's existing imports and
the suite's `conftest.py`, which re-exports `tests/admin`'s fixtures.)

- [ ] **Step 4: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: `test_credit_event_kinds_are_known_once_and_appended` FAILS
(`kinds[-2:]` is v272's last two kinds); the parametrised test FAILS for both
kinds if v272's `record` drops unknown kinds, or passes if it records any kind
— either way the first test is the red one.

- [ ] **Step 5: Add the kinds**

In `swingbot/admin/security_log.py`, append the two names at the end of the
`EVENT_KINDS` tuple literal, after v272's last entry, with one comment line:

```python
    # v275 (spec v274 B6): the Credit page's admin writes; detail carries the size only.
    "credit_profile_saved",
    "credit_cv_uploaded",
)
```

Change nothing else in the module.

- [ ] **Step 6: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: `0 failed`, `0 xfailed`, the three new test ids PASS.

- [ ] **Step 7: Record the B6 owner decision in the index's Handoff**

Append one line at the end of `## Handoff` in
`docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md` (replace the
two `<…>` with the short SHAs `git log -1 --format=%h --grep "V272-4"` and
`git log -1 --format=%h --grep "V274-"` print, and the head id from Step 1):

```markdown
- V275-1 (gate passed): v272 is on `main` (V272-4 at `<sha>`) and owns `MAX_CONTENT_LENGTH` = 2 MiB and the global headers; spec B6's "if v272 is reordered" branch was not taken, Plan B carries no copy. Plan A is on `main` (`<sha>`). Alembic head at V275-1: `<head id>`.
```

- [ ] **Step 8: Commit**

```bash
git add swingbot/admin/security_log.py tests/admin_security/test_security_events.py
git commit -m "feat(v275): credit security-event kinds (V275-1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add docs/superpowers/plans/2026-12-15-v275-credit-page_0-index.md
git commit -m "docs(v275): V275-1 gate passed, v272 owns the body limit" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-2: Tables `credit_profile` and `credit_cv`, revision `v275_001`, grants

**Model:** opus — a schema change with an Alembic revision, cluster-global role grants and the rollback classifier (model-routing: schema migrations are opus).

**Files:**
- Modify: `swingbot/core/db/schema.py` (two tables after `admin_snapshots`; two `PROMOTION_REASONS` entries after `"admin_snapshots"`)
- Create: `swingbot/core/db/migrations/versions/v275_001_credit.py`
- Modify (v272): `swingbot/core/db/grants.py` (`WRITERS` rows)
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED` rows)
- Create: `tests/db/test_v275_credit_schema.py`

**Interfaces:**
- Consumes: `grants.grant_if_role(role: str, table: str, privileges: str) -> str` and `grants.WRITERS` (v272, proven by V275-1); the alembic head V275-1 printed.
- Produces: `schema.credit_profile` (`id SMALLINT PK autoincrement=False CHECK (id = 1)`, `doc`, `updated_at`; promotes nothing); `schema.credit_cv` (`id` as above, `content BYTEA NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `doc`, `updated_at`; promotes `content`, `size_bytes`, `sha256`); `PROMOTION_REASONS["credit_profile"] == {}`, `PROMOTION_REASONS["credit_cv"]` with three lines; `grants.WRITERS["credit_profile"] == grants.WRITERS["credit_cv"] == frozenset({"swingbot_admin"})`; revision `v275_001` with module-level `GRANT_ROLE = "swingbot_admin"`, `GRANT_PRIVILEGES`, `TABLES`, `grant_statements(role: str = GRANT_ROLE) -> list[str]`; no `ROLLBACK_SAFE`.

Traps: `id` is reserved (`codec.RESERVED_KEYS`) and is never promoted — see this
part's header. Do **not** add `ROLLBACK_SAFE` (the downgrade drops the CV; spec
"Brief-time corrections") and do **not** add an `INCOMPATIBLE_BOUNDARIES` row.
`credit_cv.updated_at` **is** the upload time; there is no `uploaded_at` column.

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

from swingbot.core.db import events, grants, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
REVISION = REPO / "swingbot" / "core" / "db" / "migrations" / "versions" / "v275_001_credit.py"
TABLES = ("credit_profile", "credit_cv")
CV_PROMOTED = ("content", "size_bytes", "sha256")
ADMIN_ROLE = "swingbot_admin"
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")
ABSENT_ROLE = "swingbot_v275_absent_probe"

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


def test_only_the_admin_role_writes_the_credit_tables():
    for name in TABLES:
        assert grants.WRITERS[name] == frozenset({ADMIN_ROLE})
    module = _revision().module
    assert module.GRANT_ROLE == ADMIN_ROLE and module.TABLES == TABLES
    assert module.GRANT_PRIVILEGES == ", ".join(PRIVILEGES)
    assert module.grant_statements() == [
        grants.grant_if_role(ADMIN_ROLE, name, module.GRANT_PRIVILEGES) for name in TABLES]


def test_v275_001_sits_on_the_single_prior_head():
    scripts = ScriptDirectory.from_config(_config())
    revision = scripts.get_revision("v275_001")
    assert scripts.get_revision(revision.down_revision) is not None
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v275_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_revision_is_unsafe_for_rollback_and_declares_no_override():
    """Downgrade drops the partner's CV: /rollback must refuse, the manual dump is the way."""
    verdict = rm.scan_upgrade(REVISION.read_text(encoding="utf-8"), revision="v275_001",
                              path=str(REVISION))
    assert verdict.safe is False and verdict.override is None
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


def _ensure_role(connection, role: str) -> None:
    """Roles are cluster-global in the shared swing-db: create if absent, never drop."""
    connection.exec_driver_sql(
        "DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
        f"CREATE ROLE {role} NOLOGIN; END IF; "
        "EXCEPTION WHEN duplicate_object THEN NULL; END $$")


def _role_exists(connection, role: str) -> bool:
    return connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"),
                              {"r": role}).scalar() is True


def test_upgrade_grants_the_admin_role_on_both_tables(db_engine_empty):
    with db_engine_empty.begin() as connection:
        _ensure_role(connection, ADMIN_ROLE)          # committed before the migration runs
    cfg = _config()
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, _revision().down_revision)
        upgrade(cfg, "head")                           # the grants run with the role present
        for table in TABLES:
            for privilege in PRIVILEGES:
                held = connection.execute(
                    sa.text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {"role": ADMIN_ROLE, "table": table, "privilege": privilege}).scalar()
                assert held is True, (table, privilege)


def test_the_grant_is_a_no_op_on_a_database_without_the_role(db_engine_empty):
    cfg = _config()
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        assert _role_exists(connection, ABSENT_ROLE) is False
        for statement in _revision().module.grant_statements(ABSENT_ROLE):
            connection.exec_driver_sql(statement)      # must not raise
        assert set(TABLES) <= set(sa.inspect(connection).get_table_names())
```

If v272's `tests/db/conftest.py` gives `db_engine_empty` a non-owner role
(`SWINGBOT_TEST_DB_ROLE`), `CREATE ROLE` in `_ensure_role` fails: in that case
read `tests/db/test_role_grants.py` and reuse the role set-up it uses (v272
creates `swingbot_admin` in the test cluster), replacing `_ensure_role` with it.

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

- [ ] **Step 5: Add the grant-matrix rows in `swingbot/core/db/grants.py`**

In the `WRITERS` mapping literal, beside the other admin-only tables
(`admin_users`), add:

```python
    # v275: the Credit page; written only by the admin's PUT/POST /api/v1/credit*.
    "credit_profile": frozenset({"swingbot_admin"}),
    "credit_cv": frozenset({"swingbot_admin"}),
```

(If v272 builds `WRITERS` from grouped sets rather than one literal, add both
names to the group that maps to `frozenset({"swingbot_admin"})`; the test pins
the resulting values, not the layout.)

- [ ] **Step 6: Write the revision**

Run `python -m alembic heads` and use the single head it prints as
`down_revision` (it was `v267_001` when this plan was written; v272 adds
revisions, so expect a `v272_*` id — the same id V275-1 recorded in the
index's Handoff). Create
`swingbot/core/db/migrations/versions/v275_001_credit.py`:

```python
"""v275: credit_profile and credit_cv -- the Credit page's profile and CV, one row each.

Additive tables, deliberately WITHOUT ROLLBACK_SAFE (spec v274 "Brief-time
corrections"): the downgrade drops the partner's profile and CV bytes, so
`/rollback` refuses to cross this revision. The procedure is DEPLOY_HETZNER.md
"Rolling back past v275": pg_dump both tables, `alembic downgrade <down_revision>`
from this image, then deploy the older image.

Grants (v272 A3): SELECT, INSERT, UPDATE, DELETE on both tables to swingbot_admin
through grants.grant_if_role, a no-op on a database without that role. The bot
and refresher roles get nothing.

Revision ID: v275_001
Revises: v267_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from swingbot.core.db import grants

revision = "v275_001"
down_revision = "v267_001"  # = python -m alembic heads on main when implemented: REPLACE with that id
branch_labels = None
depends_on = None

GRANT_ROLE = "swingbot_admin"
GRANT_PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"
TABLES = ("credit_profile", "credit_cv")
_TS = sa.TIMESTAMP(timezone=True)


def _standard() -> list[sa.Column]:
    return [
        sa.Column("doc", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    ]


def grant_statements(role: str = GRANT_ROLE) -> list[str]:
    """One guarded GRANT per table; each is a no-op when `role` does not exist."""
    return [grants.grant_if_role(role, table, GRANT_PRIVILEGES) for table in TABLES]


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
    for statement in grant_statements():
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("credit_cv")
    op.drop_table("credit_profile")
```

Set both the `Revises:` docstring line and `down_revision` to the printed head.

- [ ] **Step 7: Excuse both tables from the unknown-field round trip**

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

- [ ] **Step 8: Run the narrow tests**

```bash
python scripts/dev/testrun.py file tests/db/test_v275_credit_schema.py
python scripts/dev/testrun.py file tests/db/test_schema_contract.py
python scripts/dev/testrun.py file tests/db/test_migrations.py
python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py
python scripts/dev/testrun.py file tests/db/test_grant_matrix.py
python scripts/dev/testrun.py file tests/db/test_role_grants.py
python scripts/dev/complexity_gate.py
```

Expected: every file `0 failed`, `0 xfailed`, and the DB tests **passed**
(not skipped) — `test_migrations.py`'s "migrations produce exactly the
declared schema" proves the revision equals `schema.py`. The complexity gate
exits 0.

- [ ] **Step 9: Commit**

```bash
git add swingbot/core/db/schema.py swingbot/core/db/grants.py \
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

