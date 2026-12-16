# v272 — Security hardening, part 7b: the auth tables and the security-event store

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — the tables of C2/C3/C5, C4; Testing)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks: V272-26 (the four C tables and revision `v272_002`), V272-26b (their columns, grants and constraints proven on a live database), V272-27 (security-event store and recorder), V272-27b (owner-run retention prune and its `deploy.sh` call). Split from part 7 at write time for the 1500-line cap.

Order: V272-26 → 26b → 27 → 27b, sequential. Any of them may pair with a part 7 task (V272-24..25b, disjoint files). Every task here reaches the database: run `/replicate-prod-db` first in the session.

# Phase 7b — The auth tables and the security-event store

### Task V272-26: C tables: TOTP, tokens, security events, session epoch

**Model:** opus — four tables in one revision with role-guarded grants, an append-only table whose guarantee lives only in the grants, and indexes that must match the declared schema exactly.

(Split at write time for the 20 KB task cap: this task declares the tables, writes the revision and the matrix rows and pins their registration and grants; V272-26b, directly below, pins each table's columns and proves the grants, constraints and downgrade on a live database.)

**Files:**
- Modify: `swingbot/core/db/schema.py` (four tables directly after V272-8's `restart_watcher_state = register(...)`; four `PROMOTION_REASONS` entries after V272-8's `"restart_watcher_state"` entry)
- Create: `swingbot/core/db/migrations/versions/v272_002_auth_layer.py`
- Modify: `swingbot/core/db/grants.py` (created by V272-3: four `WRITERS` rows, one `APPEND_ONLY` row)
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED` ~:115: every `METADATA` table needs a `CASES` row or a reason — V272-8's precedent)
- Create: `tests/db/test_v272_auth_schema.py`

**Interfaces:**
- Consumes: `grants.grant_if_role(role, table, privileges) -> str`, `grants.table_grants(table) -> list[tuple[str, str]]`, `grants.WRITERS`, `grants.APPEND_ONLY`, `grants.APP_ROLES`, `grants._ADMIN`, `grants._BOTH` (V272-3); `schema.register`, `schema.standard_columns`; revision `v272_001` (V272-8) as `down_revision`.
- Produces (every table also carries `doc` JSONB + `updated_at`):
  - `admin_totp`: `account` text PK; `secret_enc` text NOT NULL; `enrolled_at` timestamptz NULL (NULL = enrolment awaits its first code); `last_used_step` bigint NULL; `recovery_hashes` JSONB NOT NULL default `'[]'`. Promoted `("account", "secret_enc", "enrolled_at", "last_used_step", "recovery_hashes")`.
  - `api_tokens`: `id` bigserial PK; `name`, `prefix`, `secret_hash`, `scope`, `created_by` text NOT NULL; `created_at` timestamptz NOT NULL default `now()`; `expires_at` timestamptz NOT NULL; `last_used_at`, `revoked_at` timestamptz NULL; CHECK `api_tokens_scope_ck` (`scope IN ('read', 'admin')`); unique index `api_tokens_prefix_uq` on `prefix`. Promoted: the nine non-`id` columns.
  - `security_events`: `id` bigserial PK; `ts` timestamptz NOT NULL default `now()`; `kind` text NOT NULL; `principal` text NULL; `ip` text NULL; `outcome` text NOT NULL; the event's `detail` is the `doc` column; index `security_events_ts_idx` on `ts`. Promoted `("ts", "kind", "principal", "ip", "outcome")`.
  - `admin_session_epoch`: `account` text PK; `epoch` bigint NOT NULL default `0`. Promoted `("account", "epoch")`.
  - revision `v272_002` (`down_revision = "v272_001"`) with literal `GRANTS`; `grants.WRITERS` rows `admin_totp`, `api_tokens`, `admin_session_epoch` = `_ADMIN`, `security_events` = `frozenset()`; `grants.APPEND_ONLY["security_events"] = _BOTH` (the bot writes the restart outcome at boot — index Handoff 2026-12-11).

Repositories come later: V272-27 (`security_events`), V272-30 (`admin_totp`), V272-33 (`admin_session_epoch`), V272-34 (`api_tokens`); each moves its table's `NOT_REPOSITORY_BACKED` reason to a `CASES` row if its repository round-trips `doc`. None of the four joins `core/db/events.TABLE_CHANNELS`. All four start empty, a normal state (no 2FA, no tokens, no events). `security_events` is append-only by grants alone: the app roles get `SELECT, INSERT`, never `UPDATE`/`DELETE`/`TRUNCATE`; the owner prunes it (V272-27). Both app roles still `SELECT` every table (the matrix's floor), the bot included; `secret_enc` is a Fernet token and `secret_hash`/`recovery_hashes` are hashes, so a read is not a credential.

- [ ] **Step 1: Write the failing schema test**

Run `python -m alembic heads` first. If it does not print `v272_001 (head)`, use the printed head for `PREVIOUS` here and for `down_revision` in Step 3.

Create `tests/db/test_v272_auth_schema.py`:

```python
"""V272-26: admin_totp, api_tokens, security_events, admin_session_epoch,
revision v272_002, and their rows in the grant matrix (spec C2-C5).
V272-26b appends the live-database proofs."""
import importlib
import pathlib

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DBAPIError, IntegrityError

from swingbot.core.db import events, grants, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
PREVIOUS = "v272_001"   # = python -m alembic heads before this revision
TABLES = {
    "admin_totp": ("account", "secret_enc", "enrolled_at", "last_used_step", "recovery_hashes"),
    "api_tokens": ("name", "prefix", "secret_hash", "scope", "created_by", "created_at",
                   "expires_at", "last_used_at", "revoked_at"),
    "security_events": ("ts", "kind", "principal", "ip", "outcome"),
    "admin_session_epoch": ("account", "epoch"),
}
BOT, ADMIN = grants.APP_ROLES


def _revision_module():
    return importlib.import_module("swingbot.core.db.migrations.versions.v272_002_auth_layer")


def _checks(table):
    return {c.name: str(c.sqltext) for c in table.constraints if isinstance(c, sa.CheckConstraint)}


@pytest.mark.parametrize("name,promoted", sorted(TABLES.items()))
def test_registered_with_reasons_contract_and_no_sse(name, promoted):
    table = schema.METADATA.tables[name]
    assert schema.promoted_for(name) == promoted
    assert set(schema.PROMOTION_REASONS[name]) == set(promoted)
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[name].values())
    assert schema.contract_violations(table) == []
    assert name not in events.TABLE_CHANNELS


def test_matrix_rows():
    for name in ("admin_totp", "api_tokens", "admin_session_epoch"):
        assert grants.WRITERS[name] == frozenset({ADMIN}), name
        assert name not in grants.APPEND_ONLY
    assert grants.WRITERS["security_events"] == frozenset()
    assert grants.APPEND_ONLY["security_events"] == frozenset({BOT, ADMIN})
    assert grants.table_grants("security_events") == [(BOT, "SELECT, INSERT"), (ADMIN, "SELECT, INSERT")]
    assert not set(TABLES) & set(grants.WATCHER_GRANTS)


def test_the_revision_grants_exactly_what_the_matrix_says_today():
    """Literals in the revision (a later matrix edit must never change an old
    revision), pinned equal to the matrix at the time of writing."""
    expected = {(role, table, privileges) for table in TABLES
                for role, privileges in grants.table_grants(table)}
    assert set(_revision_module().GRANTS) == expected


def test_v272_002_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v272_002")
    assert revision.down_revision == PREVIOUS
    for name in TABLES:
        assert name in revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v272_002" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}
```

(`JSONB`, `downgrade`, `upgrade`, `DBAPIError`, `IntegrityError` and `_checks` are there for V272-26b's tests, appended to this file.)

- [ ] **Step 2: Run it to verify it fails**

Run `/replicate-prod-db` first (Global Constraints: DB tests are skipped in CI).
Run: `python scripts/dev/testrun.py file tests/db/test_v272_auth_schema.py`
Expected: FAIL — `KeyError: 'admin_totp'` from `METADATA.tables`.

- [ ] **Step 3: Declare the tables, write the revision, extend the matrix**

In `swingbot/core/db/schema.py`, directly after the `restart_watcher_state = register(...)` block (V272-8):

```python
# v272 C2-C5: the auth layer's tables. None is in core/db/events.TABLE_CHANNELS.
# admin_totp: one row per account (today only "admin"); the TOTP secret as a
# Fernet token keyed by ADMIN_TOTP_KEY alone, recovery codes as hashes (a used
# code becomes null). api_tokens: Bearer tokens, sha256 of the secret part,
# looked up by prefix. security_events: append-only by grants (the app roles
# INSERT + SELECT only; the owner prunes at 365 days); `doc` is the event's
# detail. admin_session_epoch: the counter pinned into admin sessions.
admin_totp = register(sa.Table("admin_totp", METADATA,
    sa.Column("account", sa.Text, primary_key=True),
    sa.Column("secret_enc", sa.Text, nullable=False),
    sa.Column("enrolled_at", sa.TIMESTAMP(timezone=True)),
    sa.Column("last_used_step", sa.BigInteger),
    sa.Column("recovery_hashes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    *standard_columns()),
    ("account", "secret_enc", "enrolled_at", "last_used_step", "recovery_hashes"))

api_tokens = register(sa.Table("api_tokens", METADATA,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("prefix", sa.Text, nullable=False),
    sa.Column("secret_hash", sa.Text, nullable=False),
    sa.Column("scope", sa.Text, nullable=False),
    sa.Column("created_by", sa.Text, nullable=False),
    sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False,
              server_default=sa.func.now()),
    sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("last_used_at", sa.TIMESTAMP(timezone=True)),
    sa.Column("revoked_at", sa.TIMESTAMP(timezone=True)),
    *standard_columns(),
    sa.CheckConstraint("scope IN ('read', 'admin')", name="api_tokens_scope_ck"),
    sa.Index("api_tokens_prefix_uq", "prefix", unique=True)),
    ("name", "prefix", "secret_hash", "scope", "created_by", "created_at",
     "expires_at", "last_used_at", "revoked_at"))

security_events = register(sa.Table("security_events", METADATA,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("ts", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("principal", sa.Text),
    sa.Column("ip", sa.Text),
    sa.Column("outcome", sa.Text, nullable=False),
    *standard_columns(),
    sa.Index("security_events_ts_idx", "ts")),
    ("ts", "kind", "principal", "ip", "outcome"))

admin_session_epoch = register(sa.Table("admin_session_epoch", METADATA,
    sa.Column("account", sa.Text, primary_key=True),
    sa.Column("epoch", sa.BigInteger, nullable=False, server_default=sa.text("0")),
    *standard_columns()),
    ("account", "epoch"))
```

In `PROMOTION_REASONS`, after the `"restart_watcher_state"` entry:

```python
    "admin_totp": {
        "account": "primary key; one row per admin account (today only `admin`)",
        "secret_enc": "NOT NULL Fernet token of the TOTP secret, keyed by ADMIN_TOTP_KEY only; never shown again",
        "enrolled_at": "NULL while enrolment awaits its first code; set = 2FA is on for the admin",
        "last_used_step": "highest TOTP step accepted; claim_step's atomic `< step` update refuses replays",
        "recovery_hashes": "NOT NULL JSON list of recovery-code hashes; a used code becomes null (single use)",
    },
    "api_tokens": {
        "name": "NOT NULL label the admin gave the token; shown in Settings -> Security",
        "prefix": "NOT NULL unique `sb_` + 8 hex; the Bearer lookup key (by_prefix)",
        "secret_hash": "NOT NULL sha256 of the token's secret part; compared in constant time",
        "scope": "scope_ck: read or admin; decides the access rule a token principal gets",
        "created_by": "NOT NULL principal that minted the token; audit",
        "created_at": "NOT NULL mint time; the Settings list's order",
        "expires_at": "NOT NULL hard expiry (default 30 d, max 365); resolve_bearer's filter",
        "last_used_at": "last Bearer use, written at most once a minute; NULL until the first",
        "revoked_at": "set on revoke, after which the token never resolves; NULL while live",
    },
    "security_events": {
        "ts": "NOT NULL event time; newest-50 list and the 365-day owner prune (ts index)",
        "kind": "NOT NULL kind from security_log.EVENT_KINDS; the security log's first column",
        "principal": "who acted (username or token:<prefix>); NULL for an anonymous attempt",
        "ip": "client address (CF-Connecting-IP); NULL outside a request, e.g. the bot at boot",
        "outcome": "NOT NULL ok / fail / rate_limited / a restart status; the log's verdict",
    },
    "admin_session_epoch": {
        "account": "primary key; one counter per admin account (today only `admin`)",
        "epoch": "NOT NULL counter pinned into admin sessions; a bump ends every older session",
    },
```

`JSONB` is already imported at the top of `schema.py` (`from sqlalchemy.dialects.postgresql import DOUBLE_PRECISION, JSONB`).

Create `swingbot/core/db/migrations/versions/v272_002_auth_layer.py`:

```python
"""v272 C2-C5: admin_totp, api_tokens, security_events, admin_session_epoch.

Additive: rollback is this revision's downgrade (drop all four); leaving them
after a code rollback is also safe (older code never reads them). An
image-only rollback to an older image must run `alembic downgrade v272_001`
from this image first. Grants are DO blocks guarded by role existence
(grants.grant_if_role): security_events gets SELECT, INSERT only, which is
what makes it append-only for the app roles.

Revision ID: v272_002
Revises: v272_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from swingbot.core.db import grants

revision = "v272_002"
down_revision = "v272_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
ROLLBACK_SAFE = ("Older code does not read or write admin_totp, api_tokens, "
                 "security_events or admin_session_epoch.")
depends_on = None

_TS = sa.TIMESTAMP(timezone=True)
_DML = "SELECT, INSERT, UPDATE, DELETE"

#: Literals, not grants.WRITERS read at upgrade time: a later matrix edit must
#: never change what this revision did. test_v272_auth_schema pins them.
GRANTS = (
    ("swingbot_bot", "admin_totp", "SELECT"),
    ("swingbot_admin", "admin_totp", _DML),
    ("swingbot_bot", "api_tokens", "SELECT"),
    ("swingbot_admin", "api_tokens", _DML),
    ("swingbot_bot", "security_events", "SELECT, INSERT"),
    ("swingbot_admin", "security_events", "SELECT, INSERT"),
    ("swingbot_bot", "admin_session_epoch", "SELECT"),
    ("swingbot_admin", "admin_session_epoch", _DML),
)


def _standard():
    return [sa.Column("doc", postgresql.JSONB(), nullable=False,
                      server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.create_table("admin_totp",
        sa.Column("account", sa.Text, primary_key=True),
        sa.Column("secret_enc", sa.Text, nullable=False),
        sa.Column("enrolled_at", _TS),
        sa.Column("last_used_step", sa.BigInteger),
        sa.Column("recovery_hashes", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        *_standard())
    op.create_table("api_tokens",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("prefix", sa.Text, nullable=False),
        sa.Column("secret_hash", sa.Text, nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", _TS, nullable=False),
        sa.Column("last_used_at", _TS),
        sa.Column("revoked_at", _TS),
        *_standard(),
        sa.CheckConstraint("scope IN ('read', 'admin')", name="api_tokens_scope_ck"))
    op.create_index("api_tokens_prefix_uq", "api_tokens", ["prefix"], unique=True)
    op.create_table("security_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("ts", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("principal", sa.Text),
        sa.Column("ip", sa.Text),
        sa.Column("outcome", sa.Text, nullable=False),
        *_standard())
    op.create_index("security_events_ts_idx", "security_events", ["ts"])
    op.create_table("admin_session_epoch",
        sa.Column("account", sa.Text, primary_key=True),
        sa.Column("epoch", sa.BigInteger, nullable=False, server_default=sa.text("0")),
        *_standard())
    for role, table, privileges in GRANTS:
        op.execute(grants.grant_if_role(role, table, privileges))


def downgrade() -> None:
    for table in ("admin_session_epoch", "security_events", "api_tokens", "admin_totp"):
        op.drop_table(table)
```

(`scripts/ops/rollback_migrations.py` classifies the grant loop as unsafe and accepts it through `ROLLBACK_SAFE`, its documented override — finding from part 3; no change there.)

In `swingbot/core/db/grants.py`, add to `WRITERS` (alphabetical with the rest):

```python
    "admin_session_epoch": _ADMIN, "admin_totp": _ADMIN, "api_tokens": _ADMIN,
    "security_events": frozenset(),
```

and replace the empty `APPEND_ONLY`:

```python
# Table -> roles with SELECT + INSERT only (no UPDATE/DELETE). security_events
# (spec C4): the admin records sign-ins and changes, the bot a restart's outcome
# at boot; only the schema owner deletes (the 365-day prune, V272-27).
APPEND_ONLY: dict[str, frozenset[str]] = {
    "security_events": _BOTH,
}
```

In `tests/db/test_unknown_field_round_trip.py`, add to `NOT_REPOSITORY_BACKED`:

```python
    "admin_totp": "single row per account written field by field by AdminTotpRepository (V272-30); "
                  "doc {}; round trip in tests/db/test_admin_totp_repository.py",
    "api_tokens": "written by ApiTokensRepository.create/revoke/touch (V272-34), no upsert; doc {}; "
                  "round trip in tests/db/test_api_tokens_repository.py",
    "security_events": "append-only (INSERT + SELECT grants); doc is the event detail, written whole by "
                       "SecurityEventsRepository.append; tests/db/test_security_events_repository.py",
    "admin_session_epoch": "one counter per account, bumped by AdminSessionEpochRepository.bump "
                           "(V272-33); tests/db/test_admin_session_epoch_repository.py",
```

- [ ] **Step 4: Run the schema tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_v272_auth_schema.py`
Run: `python scripts/dev/testrun.py file tests/db/test_migrations.py` (declared schema == migrated schema, one head)
Run: `python scripts/dev/testrun.py file tests/db/test_grant_matrix.py`
Run: `python scripts/dev/testrun.py file tests/db/test_role_grants.py` (walks `grants.table_grants`, so the four rows are checked against the replica)
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_migrations.py`
Expected: PASS, `0 failed`, no skip in `test_role_grants.py` once the replica is up.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/schema.py swingbot/core/db/migrations/versions/v272_002_auth_layer.py swingbot/core/db/grants.py tests/db/test_unknown_field_round_trip.py tests/db/test_v272_auth_schema.py
git commit -m "feat(v272): auth tables admin_totp, api_tokens, security_events, admin_session_epoch (V272-26)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-26b: The auth tables' columns, grants and constraints on a live database

**Model:** sonnet — tests only, against the shared replica: column shapes, role privileges through `has_table_privilege` and `SET LOCAL ROLE`, constraint violations, downgrade and re-upgrade.

**Files:**
- Also modify: `tests/db/test_v272_auth_schema.py` (created by V272-26: tests appended)

**Interfaces:**
- Consumes: V272-26's four tables, revision `v272_002`, matrix rows; fixtures `db_engine_empty` and `db_conn` (`tests/db/conftest.py`); the test database's app roles, created by V272-3c's session setup.
- Produces: no new symbol. The proof that `security_events` is append-only for both app roles, that only `swingbot_admin` writes the other three tables, that `api_tokens` refuses a duplicate prefix and an unknown scope, and that the revision downgrades to `v272_001` cleanly.

These tests pin what V272-26 built, so they are expected to pass on the first run: a failure is a V272-26 defect, fixed there (in the schema, the revision or the matrix), never by loosening an assertion here. A skip of the two role tests means V272-3c's test-DB role setup did not run; fix that, do not accept the skip.

- [ ] **Step 1: Write the tests**

Append to `tests/db/test_v272_auth_schema.py`:

```python
# --- V272-26b: columns ------------------------------------------------------------

def test_admin_totp_columns():
    t = schema.admin_totp
    assert [c.name for c in t.primary_key.columns] == ["account"]
    assert t.c.secret_enc.nullable is False
    assert t.c.enrolled_at.nullable is True and t.c.enrolled_at.type.timezone is True
    assert isinstance(t.c.last_used_step.type, sa.BigInteger) and t.c.last_used_step.nullable
    assert isinstance(t.c.recovery_hashes.type, JSONB)
    assert t.c.recovery_hashes.nullable is False and t.c.recovery_hashes.server_default is not None


def test_api_tokens_columns_scope_check_and_unique_prefix():
    t = schema.api_tokens
    assert [c.name for c in t.primary_key.columns] == ["id"]
    for name in ("name", "prefix", "secret_hash", "scope", "created_by", "created_at", "expires_at"):
        assert t.c[name].nullable is False, name
    assert t.c.last_used_at.nullable and t.c.revoked_at.nullable
    scope_ck = _checks(t)["api_tokens_scope_ck"]
    assert "'read'" in scope_ck and "'admin'" in scope_ck
    (index,) = [i for i in t.indexes if i.name == "api_tokens_prefix_uq"]
    assert index.unique and [c.name for c in index.columns] == ["prefix"]


def test_security_events_columns_and_ts_index():
    t = schema.security_events
    assert isinstance(t.c.id.type, sa.BigInteger) and [c.name for c in t.primary_key.columns] == ["id"]
    assert t.c.ts.nullable is False and t.c.ts.type.timezone is True
    assert not t.c.kind.nullable and not t.c.outcome.nullable
    assert t.c.principal.nullable and t.c.ip.nullable
    (index,) = [i for i in t.indexes if i.name == "security_events_ts_idx"]
    assert not index.unique and [c.name for c in index.columns] == ["ts"]


def test_admin_session_epoch_columns():
    t = schema.admin_session_epoch
    assert [c.name for c in t.primary_key.columns] == ["account"]
    assert isinstance(t.c.epoch.type, sa.BigInteger) and t.c.epoch.nullable is False
    assert t.c.epoch.server_default is not None


# --- V272-26b: on a live database --------------------------------------------------

def test_downgrade_drops_the_four_tables_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert not set(TABLES) & remaining and "bot_restart_requests" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert set(TABLES) <= set(sa.inspect(connection).get_table_names())


def test_the_revision_grants_follow_the_matrix(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        roles = set(connection.execute(sa.text(
            "SELECT rolname FROM pg_roles WHERE rolname IN ('swingbot_bot', 'swingbot_admin')")).scalars())
        if roles != {BOT, ADMIN}:
            pytest.skip("app roles missing: V272-3c's test-DB setup has not run")
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")

        def may(role, table, privilege):
            return connection.execute(sa.text("SELECT has_table_privilege(:r, :t, :p)"),
                                      {"r": role, "t": f"public.{table}", "p": privilege}).scalar()

        for role in (BOT, ADMIN):
            assert may(role, "security_events", "INSERT") and may(role, "security_events", "SELECT")
            for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not may(role, "security_events", privilege), (role, privilege)
        for table in ("admin_totp", "api_tokens", "admin_session_epoch"):
            assert may(ADMIN, table, "UPDATE") and may(ADMIN, table, "DELETE"), table
            assert not may(BOT, table, "INSERT") and not may(BOT, table, "UPDATE"), table


def test_the_database_keeps_prefixes_unique_and_scopes_known(db_conn):
    insert = sa.text("INSERT INTO api_tokens (name, prefix, secret_hash, scope, created_by, expires_at) "
                     "VALUES ('n', :prefix, 'h', :scope, 'admin', now() + interval '30 days')")
    db_conn.execute(insert, {"prefix": "sb_0123abcd", "scope": "read"})
    with pytest.raises(IntegrityError), db_conn.begin_nested():
        db_conn.execute(insert, {"prefix": "sb_0123abcd", "scope": "admin"})
    with pytest.raises(IntegrityError), db_conn.begin_nested():
        db_conn.execute(insert, {"prefix": "sb_99999999", "scope": "write"})


def test_defaults_epoch_zero_and_no_recovery_codes(db_conn):
    db_conn.execute(sa.text("INSERT INTO admin_session_epoch (account) VALUES ('admin')"))
    assert db_conn.execute(sa.text("SELECT epoch FROM admin_session_epoch")).scalar() == 0
    db_conn.execute(sa.text("INSERT INTO admin_totp (account, secret_enc) VALUES ('admin', 'x')"))
    row = db_conn.execute(sa.text("SELECT recovery_hashes, enrolled_at FROM admin_totp")).one()
    assert row.recovery_hashes == [] and row.enrolled_at is None


def test_swingbot_admin_appends_but_never_rewrites_an_event(db_conn):
    if not db_conn.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'swingbot_admin'")).scalar():
        pytest.skip("swingbot_admin missing: V272-3c's test-DB setup has not run")
    db_conn.execute(sa.text("SET LOCAL ROLE swingbot_admin"))
    db_conn.execute(sa.text("INSERT INTO security_events (kind, outcome) VALUES ('login', 'ok')"))
    for statement in ("UPDATE security_events SET outcome = 'fail'", "DELETE FROM security_events"):
        with pytest.raises(DBAPIError), db_conn.begin_nested():
            db_conn.execute(sa.text(statement))
    assert db_conn.execute(sa.text("SELECT outcome FROM security_events")).scalars().all() == ["ok"]
```

`SET LOCAL` lasts until `db_conn`'s transaction ends, and `db_conn` rolls back after the test, so the role never leaks into another test. The insert as `swingbot_admin` also proves the role can use `security_events_id_seq` (sequence `USAGE` comes from `roles.sql`, which V272-3c applies to the test database after migrating it).

- [ ] **Step 2: Run them**

Run `/replicate-prod-db` first if this session has not.
Run: `python scripts/dev/testrun.py file tests/db/test_v272_auth_schema.py`
Expected: PASS, `0 failed`, `0 skipped`.

- [ ] **Step 3: Commit**

```bash
git add tests/db/test_v272_auth_schema.py
git commit -m "test(v272): auth tables' columns, grants and constraints on a live database (V272-26b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-27: Security-event store and recorder

**Model:** sonnet — an append-only repository and a small never-raising recorder with a secret filter; the filter's word list is the part to review closely.

(Split at write time for the 20 KB task cap: the owner-run retention prune and its `deploy.sh` call are V272-27b, directly below.)

**Files:**
- Create: `swingbot/core/db/repositories/security_events.py`
- Create: `swingbot/admin/security_log.py`
- Create: `tests/db/test_security_events_repository.py`
- Create: `tests/admin_security/test_security_events.py`

**Interfaces:**
- Consumes: table `security_events` and `grants.APPEND_ONLY["security_events"]` (V272-26); `Repository._tx` (`repositories/base.py`); `login_limiter.client_key() -> str` (`swingbot/admin/login_limiter.py:95`, needs a request context); `settings_audit.py` as the pattern for a log repository.
- Produces: `security_events.RETENTION_DAYS = 365`; `SecurityEventsRepository.append(kind: str, outcome: str, *, principal: str | None, ip: str | None, detail: Mapping | None = None, conn=None) -> None`; `.recent(n: int = 50, *, conn=None) -> list[dict]` (newest first, each `{"ts": iso str, "kind", "principal", "ip", "outcome", "detail": dict}` — V272-38's route shape); `.prune(before: datetime, *, conn=None) -> int` (rows deleted; owner connection only); `security_events_repo() -> SecurityEventsRepository`; `security_log.EVENT_KINDS: tuple[str, ...]` (the twelve below); `security_log.record(kind: str, outcome: str, *, principal: str | None = None, detail: Mapping | None = None) -> None` (never raises; IP from `login_limiter.client_key()` inside a request, else `None`; unknown kind logged, not written); `security_log.clean_detail(detail) -> dict`; `security_log.RETENTION_DAYS` (re-exported).

**Kinds and outcomes** (V272-38 wires the call sites; the outcome is free text cut at 40 characters, these are the intended values): `login` ok/fail/rate_limited · `totp` ok/fail/rate_limited/expired · `recovery_code` ok/fail · `totp_enrol` started/confirmed/fail · `totp_disable` ok/fail · `recovery_regenerate` ok/fail · `token_create` ok · `token_use` ok (first use per hour) · `token_revoke` ok · `settings_change` ok (detail `{"keys": [...]}`, names only) · `restart_request` requested/refused · `restart_outcome` completed/superseded_by_restart/expired.

**What `clean_detail` keeps:** string keys whose name does not match `pass|secret|(^|_)token$|code|hash|otp|cookie|authori[sz]ation|(^|_)key$` (case-insensitive: so `token_id`, `prefix`, `keys`, `username`, `scope` stay; `password`, `token`, `api_token`, `recovery_code`, `pw_hash`, `secret_b32`, `key` go); values that are `None`, bool, int, float, strings (cut at 200, dropped when they start like a full token `sb_<8 hex>_` or a werkzeug hash `scrypt:`/`pbkdf2:`), and lists/tuples of those (first 50, the same rules per item). Nested mappings and anything else are dropped. A non-mapping detail is `{}`.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_security_events_repository.py`:

```python
"""V272-26/27: SecurityEventsRepository on the test database. V272-27b
appends the owner-run prune script and its deploy.sh call."""
import contextlib
import datetime as dt
import importlib.util
import pathlib

import pytest
import sqlalchemy as sa

from swingbot.core.db.repositories import security_events as se

ROOT = pathlib.Path(__file__).resolve().parents[2]
NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.timezone.utc)


def _at(conn, days_ago, kind="login"):
    conn.execute(sa.text("INSERT INTO security_events (ts, kind, outcome) VALUES (:ts, :kind, 'ok')"),
                 {"ts": NOW - dt.timedelta(days=days_ago), "kind": kind})


def test_an_empty_log_reads_as_an_empty_list(db_conn):
    assert se.SecurityEventsRepository().recent(conn=db_conn) == []


def test_append_then_recent_newest_first_with_detail(db_conn):
    repo = se.SecurityEventsRepository()
    repo.append("login", "fail", principal="admin", ip="203.0.113.9",
                detail={"username": "admin"}, conn=db_conn)
    repo.append("login", "ok", principal="admin", ip=None, conn=db_conn)
    newest, older = repo.recent(conn=db_conn)
    assert (newest["outcome"], newest["detail"], newest["ip"]) == ("ok", {}, None)
    assert older == {"ts": older["ts"], "kind": "login", "principal": "admin",
                     "ip": "203.0.113.9", "outcome": "fail", "detail": {"username": "admin"}}
    assert dt.datetime.fromisoformat(newest["ts"]).tzinfo is not None


def test_recent_caps_at_n(db_conn):
    repo = se.SecurityEventsRepository()
    for i in range(5):
        repo.append("login", "ok", principal=None, ip=None, detail={"i": i}, conn=db_conn)
    assert [e["detail"]["i"] for e in repo.recent(2, conn=db_conn)] == [4, 3]
    assert repo.recent(0, conn=db_conn) == []


def test_prune_deletes_only_rows_older_than_the_cutoff(db_conn):
    for days in (400, 366, 364, 1):
        _at(db_conn, days)
    assert se.SecurityEventsRepository().prune(NOW - dt.timedelta(days=365), conn=db_conn) == 2
    assert db_conn.execute(sa.text("SELECT count(*) FROM security_events")).scalar() == 2


def test_prune_of_an_empty_log_is_zero(db_conn):
    assert se.SecurityEventsRepository().prune(NOW, conn=db_conn) == 0


def test_the_singleton_and_retention():
    assert se.security_events_repo() is se.security_events_repo()
    assert se.RETENTION_DAYS == 365
```

(`contextlib`, `importlib.util` and `pytest` are there for V272-27b's tests.)

Create `tests/admin_security/test_security_events.py`:

```python
"""V272-27 (spec C4): security_log.record and clean_detail. Rows land in the
test database through tests/conftest.py's lazy store engine (truncated after
each test): run /replicate-prod-db first. V272-38 appends the call-site tests."""
import json
import logging

import pytest

from swingbot.admin import security_log
from swingbot.core.db.repositories.security_events import security_events_repo

SECRETS = {
    "password": "hunter2-hunter2", "new_password": "x-secret-1",
    "token": "sb_0123abcd_AAAA", "api_token": "sb_0123abcd_BBBB",
    "code": "C0DE-778899", "recovery_code": "abcd-efgh-ijkl", "secret_b32": "JBSWY3DPEHPK3PXP",
    "pw_hash": "scrypt:1$a$b", "Authorization": "Bearer sb_0123abcd_CCCC",
    "totp": "TOTP-654321", "key": "key-material-9",
}


def test_clean_detail_drops_every_secret_name_and_keeps_the_rest():
    kept = {"username": "admin", "keys": ["ADMIN_TOTP_KEY", "LOG_LEVEL"], "token_id": 7,
            "prefix": "sb_0123abcd", "scope": "read"}
    assert security_log.clean_detail({**SECRETS, **kept}) == kept


def test_clean_detail_drops_secret_values_nested_maps_and_cuts_long_ones():
    detail = {"note": "sb_0123abcd_" + "x" * 43, "previous": "scrypt:32768:8:1$s$h",
              "nested": {"a": 1}, "long": "y" * 500, "many": [str(i) for i in range(80)],
              "mixed": ["ok", "pbkdf2:sha256:1$s$h", {"x": 1}], "n": None, "flag": True,
              "ratio": 0.5, 3: "a non-string key"}
    assert security_log.clean_detail(detail) == {
        "long": "y" * 200, "many": [str(i) for i in range(50)], "mixed": ["ok"],
        "n": None, "flag": True, "ratio": 0.5}


@pytest.mark.parametrize("value", [None, [], "text", 5])
def test_a_non_mapping_detail_is_empty(value):
    assert security_log.clean_detail(value) == {}


@pytest.mark.parametrize("kind", security_log.EVENT_KINDS)
def test_every_kind_can_be_recorded_and_read_back(kind):
    security_log.record(kind, "ok", principal="admin")
    (event,) = security_events_repo().recent()
    assert (event["kind"], event["outcome"], event["principal"], event["ip"]) == (kind, "ok", "admin", None)


def test_no_detail_holds_a_submitted_secret():
    security_log.record("login", "fail", principal="admin", detail={**SECRETS, "username": "admin"})
    (event,) = security_events_repo().recent()
    stored = json.dumps(event)
    for value in SECRETS.values():
        assert value not in stored, value
    assert event["detail"] == {"username": "admin"}


def test_an_unknown_kind_is_logged_and_not_recorded(caplog):
    with caplog.at_level(logging.WARNING, logger=security_log.__name__):
        security_log.record("logn", "ok")
    assert security_events_repo().recent() == []
    assert "logn" in caplog.text


def test_a_failed_write_never_raises_and_logs_no_detail(monkeypatch, caplog):
    class Broken:
        def append(self, *_a, **_k):
            raise RuntimeError("connection refused hunter2")
    monkeypatch.setattr(security_log, "security_events_repo", lambda: Broken())
    with caplog.at_level(logging.WARNING, logger=security_log.__name__):
        assert security_log.record("login", "fail", detail={"username": "u"}) is None
    assert "RuntimeError" in caplog.text and "hunter2" not in caplog.text


def test_the_ip_comes_from_cf_connecting_ip_inside_a_request(admin_app):
    with admin_app.test_request_context("/api/v1/session",
                                        headers={"CF-Connecting-IP": "203.0.113.9"}):
        security_log.record("login", "ok", principal="admin")
    assert security_events_repo().recent()[0]["ip"] == "203.0.113.9"


def test_an_overlong_outcome_and_principal_are_cut():
    security_log.record("login", "x" * 100, principal="p" * 500)
    (event,) = security_events_repo().recent()
    assert len(event["outcome"]) == security_log.OUTCOME_MAX == 40
    assert len(event["principal"]) == security_log.TEXT_MAX == 200


def test_retention_is_re_exported():
    assert security_log.RETENTION_DAYS == 365
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (both files reach the database).
Run: `python scripts/dev/testrun.py file tests/db/test_security_events_repository.py`
Expected: FAIL at import — no module `swingbot.core.db.repositories.security_events`.
Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: FAIL at import — no module `swingbot.admin.security_log`.

- [ ] **Step 3: Write the repository**

Create `swingbot/core/db/repositories/security_events.py`:

```python
"""v272 C4: the append-only security event log.

security_events is SELECT + INSERT for both app roles (grants.APPEND_ONLY):
nothing here updates a row. `prune` deletes, so it works only on the schema
owner's connection (scripts/ops/prune_security_events.py, run by deploy.sh).
An event's detail is the `doc` column, written whole; it never holds a secret
because swingbot/admin/security_log.py cleans it first. An empty log is a
normal state (no sign-in recorded yet), not a missing table."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

import sqlalchemy as sa

from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import security_events

RETENTION_DAYS = 365
_READ = (security_events.c.ts, security_events.c.kind, security_events.c.principal,
         security_events.c.ip, security_events.c.outcome, security_events.c.doc)


class SecurityEventsRepository(Repository):
    def __init__(self):
        # Keyed by the surrogate id: two identical events a second apart are
        # two rows, so there is no natural key.
        super().__init__(security_events, key="id")

    def append(self, kind: str, outcome: str, *, principal: str | None, ip: str | None,
               detail: Mapping | None = None, conn=None) -> None:
        """One row. Plain INSERT (no RETURNING, no upsert): all the grants allow."""
        values = {"kind": kind, "outcome": outcome, "principal": principal, "ip": ip,
                  "doc": dict(detail or {})}
        with self._tx(conn) as connection:
            connection.execute(sa.insert(self.table).values(**values))

    def recent(self, n: int = 50, *, conn=None) -> list[dict]:
        """The newest `n` events, newest first (by id: ts ties inside one transaction)."""
        statement = sa.select(*_READ).order_by(self.table.c.id.desc()).limit(max(0, int(n)))
        with self._tx(conn) as connection:
            rows = connection.execute(statement).all()
        return [_event(row) for row in rows]

    def prune(self, before: dt.datetime, *, conn=None) -> int:
        """Delete events older than `before` (timezone-aware); the count deleted."""
        statement = sa.delete(self.table).where(self.table.c.ts < before)
        with self._tx(conn) as connection:
            return int(connection.execute(statement).rowcount or 0)


def _event(row) -> dict:
    return {"ts": row.ts.isoformat(), "kind": row.kind, "principal": row.principal,
            "ip": row.ip, "outcome": row.outcome, "detail": dict(row.doc or {})}


_repo: SecurityEventsRepository | None = None


def security_events_repo() -> SecurityEventsRepository:
    global _repo
    if _repo is None:
        _repo = SecurityEventsRepository()
    return _repo
```

- [ ] **Step 4: Write the recorder**

Create `swingbot/admin/security_log.py`:

```python
"""v272 C4: record one security-relevant action without ever failing it.

record(kind, outcome, ...) writes one security_events row. It never raises:
a failed audit write is logged (kind, outcome and the exception type only)
and the sign-in, save or restart goes on. Inside a request the IP is
login_limiter.client_key() (CF-Connecting-IP, else the socket peer); outside
one (the bot at boot) it is None.

`detail` is cleaned first (clean_detail): keys naming a secret and values
shaped like one (a full API token, a werkzeug hash) are dropped, nested
mappings are dropped, strings are cut at TEXT_MAX and lists at LIST_MAX.
Setting changes record key names only ({"keys": [...]}).

Imports nothing from swingbot.admin but login_limiter, which imports nothing
from swingbot.admin either; no app import, so the reloading admin test suite
and the bot (restart outcomes, V272-38) can both call it."""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from flask import has_request_context

from swingbot.core.db.repositories.security_events import (  # noqa: F401  (RETENTION_DAYS re-exported)
    RETENTION_DAYS, security_events_repo)

from . import login_limiter

log = logging.getLogger(__name__)

EVENT_KINDS: tuple[str, ...] = (
    "login", "totp", "recovery_code", "totp_enrol", "totp_disable", "recovery_regenerate",
    "token_create", "token_use", "token_revoke", "settings_change",
    "restart_request", "restart_outcome",
)
OUTCOME_MAX = 40
TEXT_MAX = 200
LIST_MAX = 50
_SECRET_NAME = re.compile(
    r"pass|secret|(^|_)token$|code|hash|otp|cookie|authori[sz]ation|(^|_)key$", re.IGNORECASE)
_SECRET_VALUE = re.compile(r"^(sb_[0-9a-f]{8}_|scrypt:|pbkdf2:)")
_DROP = object()


def _scalar(value):
    if isinstance(value, str):
        return _DROP if _SECRET_VALUE.match(value) else value[:TEXT_MAX]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _DROP


def _value(value):
    if isinstance(value, (list, tuple)):
        return [kept for kept in map(_scalar, value[:LIST_MAX]) if kept is not _DROP]
    return _scalar(value)


def clean_detail(detail) -> dict:
    """`detail` without anything secret-like (see the module docstring)."""
    if not isinstance(detail, Mapping):
        return {}
    cleaned = {}
    for key, value in detail.items():
        if not isinstance(key, str) or _SECRET_NAME.search(key):
            continue
        kept = _value(value)
        if kept is not _DROP:
            cleaned[key] = kept
    return cleaned


def _client_ip() -> str | None:
    return login_limiter.client_key() if has_request_context() else None


def record(kind: str, outcome: str, *, principal: str | None = None,
           detail: Mapping | None = None) -> None:
    """Write one event; never raises. An unknown kind is a bug at the call
    site: logged, not written."""
    if kind not in EVENT_KINDS:
        log.warning("security event kind %r is unknown; not recorded", kind)
        return
    try:
        security_events_repo().append(
            kind, str(outcome)[:OUTCOME_MAX],
            principal=None if principal is None else str(principal)[:TEXT_MAX],
            ip=_client_ip(), detail=clean_detail(detail))
    except Exception as exc:  # an audit write never fails the action it records
        log.warning("security event %s/%s not recorded (%s)", kind,
                    str(outcome)[:OUTCOME_MAX], type(exc).__name__)
```

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_security_events_repository.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py` (the `security_events` reason row from V272-26 still names this repository's test)
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (`clean_detail` is the largest, under 6).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/repositories/security_events.py swingbot/admin/security_log.py tests/db/test_security_events_repository.py tests/admin_security/test_security_events.py
git commit -m "feat(v272): append-only security event store and never-raising recorder (V272-27)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-27b: Owner-run retention prune and its `deploy.sh` call

**Model:** sonnet — one small owner-URL script that prints a count, and one guarded line in `deploy.sh`.

**Files:**
- Create: `scripts/ops/prune_security_events.py`
- Modify: `deploy/deploy.sh` (directly after `docker compose exec -T bot alembic upgrade head`, the second migration site ~:251)
- Also modify: `tests/db/test_security_events_repository.py` (created by V272-27: prune-script and deploy-shape tests appended)

**Interfaces:**
- Consumes: `SecurityEventsRepository.prune(before, *, conn) -> int`, `security_events.RETENTION_DAYS` (V272-27); `config.migration_database_url() -> str` (V272-2: `MIGRATE_DATABASE_URL`, else the plain `DATABASE_URL` — the owner URL `alembic` and `apply_db_roles.py` use); V272-3b's `apply_db_roles docker compose exec -T bot` line just before the migration.
- Produces: `prune_security_events.main(argv=None, *, engine_factory=_owner_engine, now=None) -> int` (`--days N`, default `RETENTION_DAYS`, at least 1; prints `pruned <n>` and returns 0; on any failure prints `prune_security_events: FAILED (<ExceptionType>)` to stderr and returns 1, never the URL); `deploy.sh` runs it after the last migration, skipped on an image without the script, and a failure warns without failing the deploy.

Index Handoff 2026-12-11 (C4 retention without v264): v264's retention table is only a plan, so the 365-day rule ships here as this script; when v264 V264-3 lands, its table gains a rule that calls the same `SecurityEventsRepository.prune` (not wired in this plan). The app roles cannot `DELETE` from `security_events`, hence the owner URL.

- [ ] **Step 1: Write the failing tests**

Append to `tests/db/test_security_events_repository.py`:

```python
# --- V272-27b: the owner-run prune script and its deploy.sh call ------------------

_spec = importlib.util.spec_from_file_location(
    "prune_security_events", ROOT / "scripts" / "ops" / "prune_security_events.py")
prune = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prune)


class _Engine:
    """Hands the script the test's own connection (rolled back after the test)."""

    def __init__(self, conn):
        self.conn = conn

    @contextlib.contextmanager
    def begin(self):
        yield self.conn


def test_the_script_prunes_on_the_owner_url_and_prints_the_count(db_conn, capsys):
    from swingbot import config
    for days in (400, 10):
        _at(db_conn, days)
    urls = []

    def factory(url):
        urls.append(url)
        return _Engine(db_conn)

    assert prune.main([], engine_factory=factory, now=NOW) == 0
    assert capsys.readouterr().out == "pruned 1\n"
    assert urls == [config.migration_database_url()]
    assert db_conn.execute(sa.text("SELECT count(*) FROM security_events")).scalar() == 1


def test_days_moves_the_cutoff(db_conn, capsys):
    for days in (40, 10):
        _at(db_conn, days)
    assert prune.main(["--days", "30"], engine_factory=lambda _url: _Engine(db_conn), now=NOW) == 0
    assert capsys.readouterr().out == "pruned 1\n"


def test_a_failed_prune_is_one_line_and_never_the_url(capsys):
    def factory(_url):
        raise RuntimeError("postgresql+psycopg://owner:owner-secret@db:5432/swingbot")

    assert prune.main([], engine_factory=factory, now=NOW) == 1
    out = capsys.readouterr()
    assert out.err == "prune_security_events: FAILED (RuntimeError)\n"
    assert "owner-secret" not in out.out + out.err


@pytest.mark.parametrize("days", ["0", "-5"])
def test_fewer_than_one_day_is_refused(days):
    with pytest.raises(SystemExit):
        prune.main(["--days", days])


def test_deploy_prunes_after_the_last_migration_and_never_fails_on_it():
    lines = [line.strip() for line in
             (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8").splitlines()
             if not line.lstrip().startswith("#")]
    last_migration = max(i for i, c in enumerate(lines)
                         if c == "docker compose exec -T bot alembic upgrade head")
    guard = lines.index("if docker compose exec -T bot test -f scripts/ops/prune_security_events.py; then")
    call = lines[guard + 1]
    assert guard > last_migration
    assert call.startswith("docker compose exec -T bot python scripts/ops/prune_security_events.py")
    assert "|| echo" in call and lines[guard + 2] == "fi"
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first if this session has not.
Run: `python scripts/dev/testrun.py file tests/db/test_security_events_repository.py`
Expected: FAIL at collection — no `scripts/ops/prune_security_events.py` (the spec loader raises `FileNotFoundError`).

- [ ] **Step 3: Write `scripts/ops/prune_security_events.py`**

```python
"""Delete security_events rows older than RETENTION_DAYS (v272 C4), as the owner.

The app roles cannot DELETE from security_events (append-only grants), so the
prune runs on the schema owner's URL: config.migration_database_url(), the URL
alembic and apply_db_roles.py use. deploy/deploy.sh runs it after the
migration:

    docker compose exec -T bot python scripts/ops/prune_security_events.py [--days N]

Prints `pruned <n>`. On failure one stderr line naming the exception type
(never the URL, which carries the owner password) and exit 1. When v264's
retention table lands, its rule calls the same SecurityEventsRepository.prune.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from swingbot import config  # noqa: E402
from swingbot.core.db.repositories.security_events import (  # noqa: E402
    RETENTION_DAYS, security_events_repo)


def _owner_engine(url: str) -> sa.Engine:
    return sa.create_engine(url, poolclass=NullPool)


def _parse(argv):
    parser = argparse.ArgumentParser(description="Prune security_events older than N days.")
    parser.add_argument("--days", type=int, default=RETENTION_DAYS,
                        help=f"keep this many days (default {RETENTION_DAYS})")
    args = parser.parse_args(argv)
    if args.days < 1:
        parser.error("--days must be at least 1")
    return args


def main(argv=None, *, engine_factory=_owner_engine, now=None) -> int:
    args = _parse(argv)
    cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=args.days)
    try:
        engine = engine_factory(config.migration_database_url())
        with engine.begin() as conn:
            pruned = security_events_repo().prune(cutoff, conn=conn)
    except Exception as exc:  # one verdict line: the URL may carry the owner password
        print(f"prune_security_events: FAILED ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(f"pruned {pruned}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 4: Call it from `deploy.sh`**

In `deploy/deploy.sh`, directly after the line `docker compose exec -T bot alembic upgrade head` (the second migration site, after `docker compose up`):

```bash
# v272 C4: security_events keeps 365 days, pruned by the schema owner (the app
# roles cannot DELETE it). An image older than v272 has no script; a failed
# prune warns and never fails the deploy.
if docker compose exec -T bot test -f scripts/ops/prune_security_events.py; then
  docker compose exec -T bot python scripts/ops/prune_security_events.py || echo "WARNING: security_events prune failed; the deploy continues." >&2
fi
```

The bot container reads `MIGRATE_DATABASE_URL` from its read-only `.env` mount, exactly as V272-3b's `apply_db_roles docker compose exec -T bot` does two lines earlier. Under `set -e`, a failing `test -f` inside an `if` condition does not stop the script.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_security_events_repository.py`
Run: `python scripts/dev/testrun.py file tests/db/test_apply_db_roles.py` (its deploy.sh shape test counts exactly two `alembic upgrade head` commands; the new lines add none)
Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_records.py`
Expected: PASS, `0 failed`. Then `bash -n deploy/deploy.sh` and `python scripts/dev/complexity_gate.py`.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/prune_security_events.py deploy/deploy.sh tests/db/test_security_events_repository.py
git commit -m "feat(v272): owner-run 365-day security_events prune after each deploy migration (V272-27b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

