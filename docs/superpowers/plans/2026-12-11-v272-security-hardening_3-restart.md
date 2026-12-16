# v272 — Security hardening, part 3: bot restart without the Docker socket

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec A1, the server half. Today the admin container mounts the host's Docker
socket so the Settings page can SIGHUP or restart the bot container; whoever
owns the admin process owns the host. After this part the admin can only
*ask*: `POST /api/v1/system/bot/restart` writes a `bot_restart_requests` row,
a host watcher (part 3b, V272-11) performs the restart, and the bot itself
records the outcome when it boots. V272-8 adds the two tables and their
repository; V272-9 rewrites the route, drops the socket, the SIGHUP and the
`docker` pin; V272-10 resolves rows at boot. All work happens in the plan
worktree `.claude/worktrees/v272-security-hardening`; run `/replicate-prod-db`
before the first DB test run of each task.

# Phase A1 — Restart requests

### Task V272-8: Restart tables, revision and grant rows

**Model:** opus — a new revision with role-guarded grants, a partial unique index that must match the declared schema exactly, and the grant matrix other parts prove against.

(Split at write time for the 20 KB task cap: the repository is V272-8b, directly below.)

**Files:**
- Modify: `swingbot/core/db/schema.py` (two tables after `plan_rth_cf` ~:564-575; two `PROMOTION_REASONS` entries after `"intraday_trend_holds"`, the last entry)
- Create: `swingbot/core/db/migrations/versions/v272_001_restart_requests.py`
- Modify: `swingbot/core/db/grants.py` (created by V272-3: two `WRITERS` rows, two `WATCHER_GRANTS` rows)
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED` ~:115: every `METADATA` table needs a `CASES` row or a reason)
- Create: `tests/db/test_v272_restart_schema.py`

**Interfaces:**
- Consumes: `grants.grant_if_role(role, table, privileges) -> str`, `grants.table_grants(table) -> list[tuple[str, str]]`, `grants.WRITERS`, `grants.WATCHER_GRANTS`, `grants.APP_ROLES`, `grants.WATCHER_ROLE` (V272-3); `schema.register`, `schema.standard_columns`; `Repository` (`repositories/base.py`).
- Produces: tables `bot_restart_requests` (`id` bigserial, `requested_at` NOT NULL default `now()`, `requested_by` NOT NULL, `ip` NOT NULL, `status` NOT NULL default `'requested'` CHECK in the four statuses, `resolved_at` NULL, `doc`, `updated_at`; partial unique index `bot_restart_requests_one_requested_uq` on `status` WHERE `status = 'requested'`) and `restart_watcher_state` (`id` smallint PK CHECK `id = 1`, `seen_at` NOT NULL, `last_handled_id` bigint NULL, `handled_at` NULL, `doc`, `updated_at`); revision `v272_001` with `GRANTS: tuple[tuple[str, str, str], ...]`; `grants.WRITERS` rows `bot_restart_requests` (both app roles) and `restart_watcher_state` (`frozenset()`, read-only); `grants.WATCHER_GRANTS = {"bot_restart_requests": "SELECT", "restart_watcher_state": "SELECT, INSERT, UPDATE"}`. The repository is V272-8b.

Why these shapes (spec A1, Decision 2): at most one `requested` row is a database fact, not a read-then-insert race, so two simultaneous clicks cannot queue two restarts. The watcher writes only `restart_watcher_state`; the request's status is written by the admin (expiring a stale row, V272-9) and the bot (at boot, V272-10). Neither table is in `core/db/events.TABLE_CHANNELS`: the watcher's 15 s stamp must raise no SSE event. Roles: the app roles get `SELECT` on new tables from `ALTER DEFAULT PRIVILEGES` (V272-3), so the revision grants the writes; `restart_watcher` has no default privilege at all, so the revision grants it everything it has.

- [ ] **Step 1: Write the failing schema test**

Run `python -m alembic heads` first. If it does not print `v267_001 (head)`, use the printed head for `PREVIOUS` here and for `down_revision` in Step 3.

Create `tests/db/test_v272_restart_schema.py`:

```python
"""V272-8: bot_restart_requests and restart_watcher_state, revision v272_001,
and their rows in the grant matrix."""
import importlib
import pathlib

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError

from swingbot.core.db import events, grants, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
PREVIOUS = "v267_001"   # = python -m alembic heads before this revision
TABLES = {
    "bot_restart_requests": ("requested_at", "requested_by", "ip", "status", "resolved_at"),
    "restart_watcher_state": ("seen_at", "last_handled_id", "handled_at"),
}


def _revision_module():
    return importlib.import_module(
        "swingbot.core.db.migrations.versions.v272_001_restart_requests")


@pytest.mark.parametrize("name,promoted", sorted(TABLES.items()))
def test_registered_with_reasons_contract_and_no_sse(name, promoted):
    table = schema.METADATA.tables[name]
    assert schema.promoted_for(name) == promoted
    assert set(schema.PROMOTION_REASONS[name]) == set(promoted)
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[name].values())
    assert schema.contract_violations(table) == []
    assert name not in events.TABLE_CHANNELS


def test_request_columns_check_and_one_requested_index():
    t = schema.bot_restart_requests
    assert [c.name for c in t.primary_key.columns] == ["id"]
    assert isinstance(t.c.id.type, sa.BigInteger)
    for name in ("requested_at", "requested_by", "ip", "status"):
        assert t.c[name].nullable is False, name
    assert t.c.resolved_at.nullable is True and t.c.requested_at.type.timezone is True
    checks = {c.name: str(c.sqltext) for c in t.constraints if isinstance(c, sa.CheckConstraint)}
    for status in ("requested", "completed", "superseded_by_restart", "expired"):
        assert f"'{status}'" in checks["bot_restart_requests_status_ck"]
    (index,) = [i for i in t.indexes if i.name == "bot_restart_requests_one_requested_uq"]
    assert index.unique and [c.name for c in index.columns] == ["status"]
    assert "status = 'requested'" in str(index.dialect_options["postgresql"]["where"])


def test_watcher_state_is_a_single_row_table():
    t = schema.restart_watcher_state
    assert isinstance(t.c.id.type, sa.SmallInteger) and t.c.id.autoincrement is False
    assert t.c.seen_at.nullable is False and t.c.last_handled_id.nullable is True
    assert isinstance(t.c.last_handled_id.type, sa.BigInteger)
    checks = {c.name: str(c.sqltext) for c in t.constraints if isinstance(c, sa.CheckConstraint)}
    assert checks["restart_watcher_state_single_row"] == "id = 1"


def test_matrix_rows_for_both_tables():
    bot, admin = grants.APP_ROLES
    assert grants.WRITERS["bot_restart_requests"] == frozenset({bot, admin})
    assert grants.WRITERS["restart_watcher_state"] == frozenset()
    assert grants.WATCHER_GRANTS == {"bot_restart_requests": "SELECT",
                                     "restart_watcher_state": "SELECT, INSERT, UPDATE"}


def test_the_revision_grants_exactly_what_the_matrix_says_today():
    """The revision carries literals (a later matrix edit must never change an
    old revision); this pins them equal to the matrix at the time of writing."""
    expected = {(role, table, privileges) for table in TABLES
                for role, privileges in grants.table_grants(table)}
    assert set(_revision_module().GRANTS) == expected


def test_v272_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v272_001")
    assert revision.down_revision == PREVIOUS
    for name in TABLES:
        assert name in revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v272_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_downgrade_drops_both_tables_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert not set(TABLES) & remaining and "plan_rth_cf" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert set(TABLES) <= set(sa.inspect(connection).get_table_names())


def test_the_revision_grants_the_watcher_its_two_tables_only(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        has_role = connection.execute(sa.text(
            "SELECT 1 FROM pg_roles WHERE rolname = 'restart_watcher'")).scalar()
        if not has_role:
            pytest.skip("restart_watcher role missing: V272-3c's test-DB setup has not run")
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")

        def may(role, table, privilege):
            return connection.execute(sa.text("SELECT has_table_privilege(:r, :t, :p)"),
                                      {"r": role, "t": f"public.{table}", "p": privilege}).scalar()

        assert may("restart_watcher", "bot_restart_requests", "SELECT")
        assert not may("restart_watcher", "bot_restart_requests", "UPDATE")
        assert may("restart_watcher", "restart_watcher_state", "INSERT")
        assert may("restart_watcher", "restart_watcher_state", "UPDATE")
        assert not may("restart_watcher", "restart_watcher_state", "DELETE")
        assert not may("restart_watcher", "plan_rth_cf", "SELECT")
        assert may("swingbot_admin", "bot_restart_requests", "INSERT")
        assert not may("swingbot_bot", "restart_watcher_state", "UPDATE")


def test_the_database_allows_one_requested_row_and_one_state_row(db_conn):
    insert = sa.text("INSERT INTO bot_restart_requests (requested_by, ip) VALUES ('admin', 'x')")
    db_conn.execute(insert)
    with pytest.raises(IntegrityError), db_conn.begin_nested():
        db_conn.execute(insert)
    db_conn.execute(sa.text("UPDATE bot_restart_requests SET status = 'completed'"))
    db_conn.execute(insert)    # a resolved row frees the slot
    with pytest.raises(IntegrityError), db_conn.begin_nested():
        db_conn.execute(sa.text("UPDATE bot_restart_requests SET status = 'done'"))
    with pytest.raises(IntegrityError), db_conn.begin_nested():
        db_conn.execute(sa.text(
            "INSERT INTO restart_watcher_state (id, seen_at) VALUES (2, now())"))
```

- [ ] **Step 2: Run it to verify it fails**

Run `/replicate-prod-db` first (Global Constraints: DB tests are skipped in CI).
Run: `python scripts/dev/testrun.py file tests/db/test_v272_restart_schema.py`
Expected: FAIL — `KeyError: 'bot_restart_requests'` from `METADATA.tables`.

- [ ] **Step 3: Declare the tables, write the revision, extend the matrix**

In `swingbot/core/db/schema.py`, directly after the `plan_rth_cf = register(...)` block:

```python
# v272: bot restart requests (spec A1). The admin inserts a `requested` row
# (POST /api/v1/system/bot/restart); the host watcher (scripts/ops/
# restart_watcher.py, psql as restart_watcher) restarts the bot and stamps only
# its singleton restart_watcher_state row; the bot resolves `requested` rows at
# boot (core/infra/restart_requests). The partial unique index keeps at most one
# `requested` row. Neither table is in core/db/events.TABLE_CHANNELS: the
# watcher's 15 s stamp must raise no SSE event.
bot_restart_requests = register(sa.Table("bot_restart_requests", METADATA,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("requested_at", sa.TIMESTAMP(timezone=True), nullable=False,
              server_default=sa.func.now()),
    sa.Column("requested_by", sa.Text, nullable=False),
    sa.Column("ip", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'requested'")),
    sa.Column("resolved_at", sa.TIMESTAMP(timezone=True)),
    *standard_columns(),
    sa.CheckConstraint(
        "status IN ('requested', 'completed', 'superseded_by_restart', 'expired')",
        name="bot_restart_requests_status_ck"),
    sa.Index("bot_restart_requests_one_requested_uq", "status", unique=True,
             postgresql_where=sa.text("status = 'requested'"))),
    ("requested_at", "requested_by", "ip", "status", "resolved_at"))

restart_watcher_state = register(sa.Table("restart_watcher_state", METADATA,
    sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
    sa.Column("seen_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("last_handled_id", sa.BigInteger),
    sa.Column("handled_at", sa.TIMESTAMP(timezone=True)),
    *standard_columns(),
    sa.CheckConstraint("id = 1", name="restart_watcher_state_single_row")),
    ("seen_at", "last_handled_id", "handled_at"))
```

In `PROMOTION_REASONS`, after the `"intraday_trend_holds"` entry:

```python
    "bot_restart_requests": {
        "requested_at": "NOT NULL; the 2-minute cooldown, 10-minute expiry and boot-time supersede test",
        "requested_by": "NOT NULL principal that asked; shown beside the outcome",
        "ip": "NOT NULL client address of the request; audit beside requested_by",
        "status": "status_ck + one_requested_uq: at most one pending request; the watcher's filter",
        "resolved_at": "when the admin or the bot resolved the row; NULL while requested",
    },
    "restart_watcher_state": {
        "seen_at": "NOT NULL watcher liveness; restart_available = seen within 2 minutes",
        "last_handled_id": "highest request id the watcher restarted for; the bot's completed test",
        "handled_at": "when the watcher last ran a restart; NULL until its first",
    },
```

Create `swingbot/core/db/migrations/versions/v272_001_restart_requests.py`:

```python
"""v272: bot_restart_requests and restart_watcher_state -- the admin asks for a
bot restart with a row, the host watcher restarts the bot and stamps its own
singleton row, the bot resolves the request at boot (spec A1).

Additive: rollback is this revision's downgrade (drop both tables); leaving them
after a code rollback is also safe (older code never reads them). An image-only
rollback to an older image must run `alembic downgrade v267_001` from this image
first. Grants are DO blocks guarded by role existence (grants.grant_if_role), so
a database that never ran deploy/db/roles.sql migrates unchanged.

Revision ID: v272_001
Revises: v267_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from swingbot.core.db import grants

revision = "v272_001"
down_revision = "v267_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
ROLLBACK_SAFE = ("Older code does not read or write bot_restart_requests or "
                 "restart_watcher_state.")
depends_on = None

_TS = sa.TIMESTAMP(timezone=True)

#: Literals, not grants.WRITERS read at upgrade time: a later matrix edit must
#: never change what this revision did. test_v272_restart_schema pins them.
GRANTS = (
    ("swingbot_bot", "bot_restart_requests", "SELECT, INSERT, UPDATE, DELETE"),
    ("swingbot_admin", "bot_restart_requests", "SELECT, INSERT, UPDATE, DELETE"),
    ("restart_watcher", "bot_restart_requests", "SELECT"),
    ("swingbot_bot", "restart_watcher_state", "SELECT"),
    ("swingbot_admin", "restart_watcher_state", "SELECT"),
    ("restart_watcher", "restart_watcher_state", "SELECT, INSERT, UPDATE"),
)


def _standard():
    return [sa.Column("doc", postgresql.JSONB(), nullable=False,
                      server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.create_table("bot_restart_requests",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("requested_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("requested_by", sa.Text, nullable=False),
        sa.Column("ip", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'requested'")),
        sa.Column("resolved_at", _TS),
        *_standard(),
        sa.CheckConstraint(
            "status IN ('requested', 'completed', 'superseded_by_restart', 'expired')",
            name="bot_restart_requests_status_ck"))
    op.create_index("bot_restart_requests_one_requested_uq", "bot_restart_requests",
                    ["status"], unique=True,
                    postgresql_where=sa.text("status = 'requested'"))
    op.create_table("restart_watcher_state",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        sa.Column("seen_at", _TS, nullable=False),
        sa.Column("last_handled_id", sa.BigInteger),
        sa.Column("handled_at", _TS),
        *_standard(),
        sa.CheckConstraint("id = 1", name="restart_watcher_state_single_row"))
    for role, table, privileges in GRANTS:
        op.execute(grants.grant_if_role(role, table, privileges))


def downgrade() -> None:
    op.drop_table("restart_watcher_state")
    op.drop_table("bot_restart_requests")
```

(`scripts/ops/rollback_migrations.py` classifies the grant loop as unsafe and accepts it through `ROLLBACK_SAFE`, its documented override; no change there.)

In `swingbot/core/db/grants.py`, add to `WRITERS` (keep the dict alphabetical):

```python
    "bot_restart_requests": _BOTH, "restart_watcher_state": frozenset(),
```

and replace the empty `WATCHER_GRANTS`:

```python
# Table -> restart_watcher's privileges (spec A1): it reads requests and writes
# only its own singleton row. Nothing else, ever.
WATCHER_GRANTS: dict[str, str] = {
    "bot_restart_requests": "SELECT",
    "restart_watcher_state": "SELECT, INSERT, UPDATE",
}
```

In `tests/db/test_unknown_field_round_trip.py`, add to `NOT_REPOSITORY_BACKED`:

```python
    "bot_restart_requests": "written only by RestartRequestsRepository.create/set_status (no upsert), "
                            "doc {}; its round trip is tests/db/test_restart_requests_repository.py",
    "restart_watcher_state": "single row (id = 1) written only by the host watcher through psql; "
                             "read by RestartRequestsRepository.watcher_state",
```

- [ ] **Step 4: Run the schema tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_v272_restart_schema.py`
Run: `python scripts/dev/testrun.py file tests/db/test_migrations.py` (declared schema == migrated schema, one head)
Run: `python scripts/dev/testrun.py file tests/db/test_grant_matrix.py`
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_migrations.py`
Expected: PASS, `0 skipped` in the first file once the replica is up (a skip of the watcher-grant test means V272-3c's role setup did not run: fix that, do not accept the skip).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/schema.py swingbot/core/db/migrations/versions/v272_001_restart_requests.py swingbot/core/db/grants.py tests/db/test_unknown_field_round_trip.py tests/db/test_v272_restart_schema.py
git commit -m "feat(v272): bot restart request tables, revision and grants (V272-8)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-8b: Restart request repository

**Model:** sonnet — a repository on the `admin_users` pattern over the tables V272-8 created; the one subtle part (a unique clash inside the caller's transaction) has a precedent to copy.

(Split from V272-8 at write time for the 20 KB task cap.)

**Files:**
- Create: `swingbot/core/db/repositories/restart_requests.py`
- Create: `tests/db/test_restart_requests_repository.py`

**Interfaces:**
- Consumes: `schema.bot_restart_requests`, `schema.restart_watcher_state` and the partial unique index `bot_restart_requests_one_requested_uq` (V272-8); `Repository` (`swingbot/core/db/repositories/base.py`: `insert`, `list_all(conn=, where=, order_by=, limit=)`, `_tx`); the precedent `AdminUsersRepository.create_user` (`begin_nested` around the insert, `psycopg.errors.UniqueViolation`).
- Produces: `repositories/restart_requests.py`: `RESTART_STATUSES = ("requested", "completed", "superseded_by_restart", "expired")`, `REQUESTED = "requested"`, `RestartAlreadyRequested(Exception)`, `RestartRequestsRepository.create(requested_by: str, ip: str, *, conn=None) -> dict` (raises `RestartAlreadyRequested`), `.latest(*, conn=None) -> dict | None`, `.requested(*, conn=None) -> list[dict]` (id order), `.set_status(row_id: int, status: str, resolved_at: datetime, *, conn=None) -> None` (only a `requested` row changes; `ValueError` for `requested` or an unknown status), `.watcher_state(*, conn=None) -> dict | None` (`seen_at`, `last_handled_id`, `handled_at`); `restart_requests_repo()`. Row dicts carry `id`, `requested_at`, `requested_by`, `ip`, `status`, `resolved_at`. V272-9 and V272-10 consume all of it.

- [ ] **Step 1: Write the failing repository test**

Create `tests/db/test_restart_requests_repository.py`:

```python
"""V272-8: RestartRequestsRepository -- one pending request, guarded status
changes, the watcher's state row read-only from here."""
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.db.repositories import restart_requests as rr

ROW_KEYS = {"id", "requested_at", "requested_by", "ip", "status", "resolved_at"}
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def repo():
    return rr.RestartRequestsRepository()


def test_statuses_are_the_four_the_check_allows():
    assert rr.RESTART_STATUSES == ("requested", "completed", "superseded_by_restart", "expired")


def test_create_returns_the_full_requested_row(repo, db_conn):
    row = repo.create("admin", "203.0.113.7", conn=db_conn)
    assert set(row) >= ROW_KEYS
    assert isinstance(row["id"], int) and row["status"] == "requested"
    assert (row["requested_by"], row["ip"]) == ("admin", "203.0.113.7")
    assert row["requested_at"].tzinfo is not None and row["resolved_at"] is None


def test_a_second_pending_request_is_refused_and_the_transaction_survives(repo, db_conn):
    first = repo.create("admin", "a", conn=db_conn)
    with pytest.raises(rr.RestartAlreadyRequested):
        repo.create("admin", "b", conn=db_conn)
    assert [r["id"] for r in repo.requested(conn=db_conn)] == [first["id"]]


def test_a_resolved_request_frees_the_slot(repo, db_conn):
    first = repo.create("admin", "a", conn=db_conn)
    repo.set_status(first["id"], "completed", NOW, conn=db_conn)
    second = repo.create("admin", "b", conn=db_conn)
    assert second["id"] > first["id"]


def test_empty_table_reads(repo, db_conn):
    assert repo.latest(conn=db_conn) is None
    assert repo.requested(conn=db_conn) == []
    assert repo.watcher_state(conn=db_conn) is None


def test_latest_is_the_newest_row_whatever_its_status(repo, db_conn):
    first = repo.create("admin", "a", conn=db_conn)
    repo.set_status(first["id"], "expired", NOW, conn=db_conn)
    second = repo.create("admin", "b", conn=db_conn)
    assert repo.latest(conn=db_conn)["id"] == second["id"]


def test_set_status_writes_status_and_resolved_at(repo, db_conn):
    row = repo.create("admin", "a", conn=db_conn)
    repo.set_status(row["id"], "superseded_by_restart", NOW, conn=db_conn)
    stored = repo.latest(conn=db_conn)
    assert stored["status"] == "superseded_by_restart" and stored["resolved_at"] == NOW
    assert repo.requested(conn=db_conn) == []


def test_set_status_never_rewrites_a_resolved_row(repo, db_conn):
    row = repo.create("admin", "a", conn=db_conn)
    repo.set_status(row["id"], "completed", NOW, conn=db_conn)
    repo.set_status(row["id"], "expired", NOW, conn=db_conn)
    assert repo.latest(conn=db_conn)["status"] == "completed"


@pytest.mark.parametrize("status", ["requested", "done", ""])
def test_set_status_refuses_requested_and_unknown_statuses(repo, db_conn, status):
    with pytest.raises(ValueError):
        repo.set_status(1, status, NOW, conn=db_conn)


def test_watcher_state_reads_the_singleton(repo, db_conn):
    db_conn.execute(sa.text(
        "INSERT INTO restart_watcher_state (id, seen_at, last_handled_id, handled_at) "
        "VALUES (1, :t, 7, :t)"), {"t": NOW})
    assert repo.watcher_state(conn=db_conn) == {
        "seen_at": NOW, "last_handled_id": 7, "handled_at": NOW}


def test_watcher_state_before_the_first_restart(repo, db_conn):
    db_conn.execute(sa.text("INSERT INTO restart_watcher_state (id, seen_at) VALUES (1, :t)"),
                    {"t": NOW})
    assert repo.watcher_state(conn=db_conn) == {
        "seen_at": NOW, "last_handled_id": None, "handled_at": None}


def test_the_module_repository_is_one_instance():
    assert rr.restart_requests_repo() is rr.restart_requests_repo()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/db/test_restart_requests_repository.py`
Expected: FAIL — `ImportError: cannot import name 'restart_requests'`.

- [ ] **Step 3: Write the repository**

Create `swingbot/core/db/repositories/restart_requests.py`:

```python
"""v272: bot restart requests (`bot_restart_requests`) and the host watcher's
singleton row (`restart_watcher_state`), spec A1.

The admin creates rows and expires a stale one; the bot resolves `requested`
rows at boot (swingbot/core/infra/restart_requests.py). The watcher reads
requests and writes its own row through psql as `restart_watcher`, never
through this module, so the state row is read-only here.
"""
from __future__ import annotations

from datetime import datetime

import psycopg
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.schema import bot_restart_requests, restart_watcher_state

RESTART_STATUSES = ("requested", "completed", "superseded_by_restart", "expired")
REQUESTED = "requested"
ROW_FIELDS = ("id", "requested_at", "requested_by", "ip", "status", "resolved_at")
STATE_FIELDS = ("seen_at", "last_handled_id", "handled_at")


class RestartAlreadyRequested(Exception):
    """A `requested` row exists already (bot_restart_requests_one_requested_uq)."""


class RestartRequestsRepository(Repository):
    def __init__(self):
        super().__init__(bot_restart_requests, key="id")

    def _record(self, row) -> dict:
        # `id` is reserved (merge_doc drops it) and a NULL resolved_at would be
        # omitted; the API and the boot resolution need both.
        mapping = row._mapping
        return {**super()._record(row), **{name: mapping[name] for name in ROW_FIELDS}}

    def create(self, requested_by: str, ip: str, *,
               conn: sa.Connection | None = None) -> dict:
        record = {"requested_by": requested_by, "ip": ip, "status": REQUESTED}
        try:
            if conn is None:
                return self.insert(record)
            with conn.begin_nested():   # keep the caller's transaction usable on a clash
                return self.insert(record, conn=conn)
        except IntegrityError as exc:
            if isinstance(exc.orig, psycopg.errors.UniqueViolation):
                raise RestartAlreadyRequested() from exc
            raise

    def latest(self, *, conn: sa.Connection | None = None) -> dict | None:
        rows = self.list_all(conn=conn, order_by=self.table.c.id.desc(), limit=1)
        return rows[0] if rows else None

    def requested(self, *, conn: sa.Connection | None = None) -> list[dict]:
        return self.list_all(conn=conn, where=self.table.c.status == REQUESTED,
                             order_by=self.table.c.id)

    def set_status(self, row_id: int, status: str, resolved_at: datetime, *,
                   conn: sa.Connection | None = None) -> None:
        """Resolve one `requested` row. A row already resolved stays as it is:
        the first resolution is the true one."""
        if status not in RESTART_STATUSES or status == REQUESTED:
            raise ValueError(f"not a resolved status: {status!r}")
        statement = (sa.update(self.table)
                     .where(self.table.c.id == row_id, self.table.c.status == REQUESTED)
                     .values(status=status, resolved_at=resolved_at,
                             updated_at=sa.func.clock_timestamp()))
        with self._tx(conn) as connection:
            connection.execute(statement)

    def watcher_state(self, *, conn: sa.Connection | None = None) -> dict | None:
        statement = sa.select(restart_watcher_state).where(restart_watcher_state.c.id == 1)
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
        return None if row is None else {name: row._mapping[name] for name in STATE_FIELDS}


_repo: RestartRequestsRepository | None = None


def restart_requests_repo() -> RestartRequestsRepository:
    global _repo
    if _repo is None:
        _repo = RestartRequestsRepository()
    return _repo
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_restart_requests_repository.py`
Run: `SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py file tests/db/test_restart_requests_repository.py` (the admin role creates and expires rows)
Run: `SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py file tests/db/test_restart_requests_repository.py` (the bot role resolves them)
Run: `python scripts/dev/complexity_gate.py`
Expected: PASS everywhere; no new function at complexity 15 or more.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/restart_requests.py tests/db/test_restart_requests_repository.py
git commit -m "feat(v272): restart request repository (V272-8b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-9: Restart request API and Settings save without SIGHUP

**Model:** sonnet — route and module work on a fixed contract; the stale-row expiry and the cooldown are spelled out below.

(Split at write time for the 20 KB task cap: removing the socket, the SDK and the pin, with the compose guard, is V272-9b, directly below.)

**Files:**
- Create: `swingbot/core/infra/restart_requests.py`
- Modify: `swingbot/admin/api_v1/system.py` (`_settings_document` ~:93-115, `save_settings` ~:249-279, `restart_bot` ~:490-513)
- Modify: `tests/admin/access_expectations.py` (`_ADMIN_GET` gains `/system/bot/restart`)
- Modify: `tests/admin/test_api_v1_system_scan.py` (delete the three socket tests ~:182-207)
- Modify: `tests/admin/test_api_v1_system_settings.py` (delete `no_docker` ~:48-53; rewrite `test_a_failed_hot_reload_is_reported_not_raised` ~:338-348)
- Create: `tests/admin_security/test_bot_restart_requests.py`

**Interfaces:**
- Consumes: `restart_requests_repo()`, `REQUESTED`, `RestartAlreadyRequested`, `.create`, `.latest`, `.requested`, `.set_status`, `.watcher_state` (V272-8b); `login_limiter.client_key() -> str`; `app.resolve_principal() -> dict | None` (reached as `_app.resolve_principal`, the reload-safe idiom); `api_v1.error(code, message, status)`; fixtures `client`, `logged_in`, `viewer_client` re-exported by `tests/admin_security/conftest.py` (V272-1).
- Produces: `swingbot/core/infra/restart_requests.py`: `COOLDOWN_S = 120`, `EXPIRE_S = 600`, `WATCHER_FRESH_S = 120`, `EXPIRED = "expired"`; `RestartRefused(Exception)` with `.code` (`"conflict"` | `"rate_limited"`), `.message`, `.retry_after: int | None`; `effective_status(row: Mapping, now: datetime) -> str`; `watcher_alive(state: Mapping | None, now: datetime) -> bool`; `public_row(row: Mapping, now: datetime) -> dict` (`id`, `status`, `requested_at`, `resolved_at`, `requested_by`; ISO-8601 UTC strings); `submit(requested_by: str, ip: str, now: datetime) -> dict` (expires stale rows, then 409/429 checks, then inserts; raises `RestartRefused`); `status_document(now: datetime) -> dict`. Routes: `POST /api/v1/system/bot/restart` → 202 `{"request": public_row}`, 409 `conflict`, 429 `rate_limited` + `Retry-After`; `GET /api/v1/system/bot/restart` → `{"request": public_row | null, "restart_available": bool, "watcher_seen_at": iso | null}` (admin-only through the `/api/v1/system` prefix). Settings document `restart_available` = `watcher_alive(...)`; settings save `hot_reload` = `{"ok": true, "message": "Saved -- applied within 30 seconds."}`. After this task nothing calls the three `helpers` container functions; V272-9b deletes them. V272-10 adds the boot resolution to the same module; V272-12 moves the SPA onto both routes.

Rules (spec A1, Error handling): a `requested` row older than `EXPIRE_S` reads `expired`, and `submit` persists that before it checks anything, so a watcher that never came back cannot block the button forever (the partial unique index would otherwise refuse the next insert). A pending row answers 409 before the cooldown answers 429: "one is already waiting" is the more useful message. The cooldown runs from the newest row of any status. Bot and refresher still re-read `.env` on their 30 s poll (`config.auto_reload_if_changed`), so dropping the SIGHUP loses nothing but a second channel to secure (Decision 3); the bot's own SIGHUP handler stays for an operator's manual `kill -HUP`.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_bot_restart_requests.py`:

```python
"""V272-9 (spec A1): the admin may only ask for a bot restart -- a row the host
watcher acts on. 202 / 409 / 429, the 10-minute expiry, the watcher's liveness,
and who may ask. Empty tables are the normal first state."""
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.infra import restart_requests as rr
from tests.admin.api_v1_contract import assert_error

URL = "/api/v1/system/bot/restart"
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def _sql(statement, **params):
    from swingbot.core.db import engine as engine_module
    with engine_module.get_engine().begin() as conn:
        conn.execute(sa.text(statement), params)


def _age_requests(seconds):
    _sql("UPDATE bot_restart_requests SET requested_at = now() - make_interval(secs => :s)",
         s=seconds)


def _stamp_watcher(age_s=0):
    _sql("INSERT INTO restart_watcher_state (id, seen_at) "
         "VALUES (1, now() - make_interval(secs => :s))", s=age_s)


# --- pure rules -------------------------------------------------------------

def _row(status="requested", age_s=0, **extra):
    return {"id": 3, "status": status, "requested_at": NOW - timedelta(seconds=age_s),
            "resolved_at": None, "requested_by": "admin", "ip": "203.0.113.7", **extra}


@pytest.mark.parametrize("status,age_s,expected", [
    ("requested", 599, "requested"), ("requested", 600, "expired"),
    ("completed", 9999, "completed"), ("superseded_by_restart", 0, "superseded_by_restart"),
])
def test_effective_status(status, age_s, expected):
    assert rr.effective_status(_row(status, age_s), NOW) == expected


@pytest.mark.parametrize("state,alive", [
    (None, False), ({"seen_at": None}, False),
    ({"seen_at": NOW - timedelta(seconds=120)}, True),
    ({"seen_at": NOW - timedelta(seconds=121)}, False),
])
def test_watcher_alive(state, alive):
    assert rr.watcher_alive(state, NOW) is alive


def test_public_row_carries_no_ip_and_iso_times():
    assert rr.public_row(_row(age_s=700), NOW) == {
        "id": 3, "status": "expired", "requested_at": "2026-12-16T11:48:20+00:00",
        "resolved_at": None, "requested_by": "admin"}


# --- routes -----------------------------------------------------------------

def test_an_empty_table_reads_no_request_and_no_watcher(logged_in):
    r = logged_in.get(URL)
    assert r.status_code == 200
    assert r.get_json() == {"request": None, "restart_available": False,
                            "watcher_seen_at": None}


def test_post_records_one_requested_row(logged_in):
    r = logged_in.post(URL)
    assert r.status_code == 202
    request = r.get_json()["request"]
    assert request["status"] == "requested" and request["requested_by"] == "admin"
    assert isinstance(request["id"], int) and request["resolved_at"] is None
    assert logged_in.get(URL).get_json()["request"]["id"] == request["id"]


def test_a_second_request_while_one_waits_is_409(logged_in):
    assert logged_in.post(URL).status_code == 202
    assert_error(logged_in.post(URL), "conflict", 409)


def test_a_request_inside_the_cooldown_is_429_with_retry_after(logged_in):
    from swingbot.core.db.repositories.restart_requests import restart_requests_repo
    first = logged_in.post(URL).get_json()["request"]
    restart_requests_repo().set_status(first["id"], "completed", datetime.now(timezone.utc))
    r = logged_in.post(URL)
    assert_error(r, "rate_limited", 429)
    assert 1 <= int(r.headers["Retry-After"]) <= rr.COOLDOWN_S


def test_a_stale_request_reads_expired_and_frees_the_slot(logged_in):
    first = logged_in.post(URL).get_json()["request"]
    _age_requests(rr.EXPIRE_S + 60)
    assert logged_in.get(URL).get_json()["request"]["status"] == "expired"
    r = logged_in.post(URL)
    assert r.status_code == 202 and r.get_json()["request"]["id"] > first["id"]


def test_restart_available_follows_the_watcher_stamp(logged_in):
    _stamp_watcher(age_s=5)
    body = logged_in.get(URL).get_json()
    assert body["restart_available"] is True and body["watcher_seen_at"]
    assert logged_in.get("/api/v1/system/settings").get_json()["restart_available"] is True
    _sql("UPDATE restart_watcher_state SET seen_at = now() - interval '3 minutes'")
    assert logged_in.get(URL).get_json()["restart_available"] is False


def test_a_viewer_may_neither_ask_nor_read(viewer_client):
    client, _row_ = viewer_client
    assert_error(client.post(URL), "forbidden", 403)
    assert_error(client.get(URL), "forbidden", 403)


def test_anonymous_is_401(client):
    assert client.post(URL).status_code == 401
```

In `tests/admin/test_api_v1_system_settings.py`, delete the `no_docker` fixture and replace `test_a_failed_hot_reload_is_reported_not_raised` with:

```python
def test_a_save_sends_no_signal_and_names_the_poll_window(logged_in, env_file):
    """v272 A1: no Docker socket, no SIGHUP. The bot's 30 s .env poll applies a
    save; the reply says so instead of reporting a signal outcome."""
    env_file({"LOG_LEVEL": "INFO"})
    r = logged_in.put("/api/v1/system/settings", json={"settings": {"LOG_LEVEL": "DEBUG"}})
    assert r.status_code == 200
    assert r.get_json()["hot_reload"] == {"ok": True,
                                          "message": "Saved -- applied within 30 seconds."}
    assert env_file.read()["LOG_LEVEL"] == "DEBUG"
```

In `tests/admin/test_api_v1_system_scan.py`, delete the `# --- bot restart ---` section (`test_restart_is_503_without_the_docker_socket`, `test_restart_succeeds_when_the_container_restarts`, `test_a_failed_restart_is_503_with_the_reason`); the route's tests now live in `tests/admin_security/test_bot_restart_requests.py`.

In `tests/admin/access_expectations.py`, add `"/system/bot/restart"` to `_ADMIN_GET` (the POST row is already in `_ADMIN_WRITES`).

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first.
Run: `python scripts/dev/testrun.py file tests/admin_security/test_bot_restart_requests.py`
Expected: FAIL — `ImportError: cannot import name 'restart_requests' from 'swingbot.core.infra'`.

- [ ] **Step 3: Write `swingbot/core/infra/restart_requests.py`**

```python
"""v272: the bot restart request, as the admin and the bot see it (spec A1).

The admin may only *ask*: one row in bot_restart_requests. A host watcher
(scripts/ops/restart_watcher.py, a systemd unit, not in any container)
restarts the bot and stamps restart_watcher_state; the bot resolves the row
when it boots (V272-10). No container mounts the Docker socket.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Mapping

from swingbot.core.db.repositories.restart_requests import (
    REQUESTED, RestartAlreadyRequested, restart_requests_repo)

COOLDOWN_S = 120          # between two requests of any outcome
EXPIRE_S = 600            # a request still `requested` after this reads `expired`
WATCHER_FRESH_S = 120     # restart_available = watcher stamped within this
EXPIRED = "expired"

_PENDING = "A restart is already requested and waiting for the host watcher."


class RestartRefused(Exception):
    """Why a request was not recorded: `conflict` (409) or `rate_limited` (429)."""

    def __init__(self, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message, self.retry_after = code, message, retry_after


def _age_s(ts: datetime, now: datetime) -> float:
    return (now - ts).total_seconds()


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).isoformat()


def effective_status(row: Mapping, now: datetime) -> str:
    """The stored status, except a `requested` row past EXPIRE_S reads `expired`."""
    if row["status"] == REQUESTED and _age_s(row["requested_at"], now) >= EXPIRE_S:
        return EXPIRED
    return row["status"]


def watcher_alive(state: Mapping | None, now: datetime) -> bool:
    seen = (state or {}).get("seen_at")
    return seen is not None and _age_s(seen, now) <= WATCHER_FRESH_S


def public_row(row: Mapping, now: datetime) -> dict:
    """What the SPA sees. The client IP stays in the table (audit only)."""
    return {"id": row["id"], "status": effective_status(row, now),
            "requested_at": _iso(row["requested_at"]), "resolved_at": _iso(row["resolved_at"]),
            "requested_by": row["requested_by"]}


def _expire_stale(repo, now: datetime) -> None:
    for row in repo.requested():
        if effective_status(row, now) == EXPIRED:
            repo.set_status(row["id"], EXPIRED, now)


def _cooldown_left(latest: Mapping | None, now: datetime) -> int:
    if latest is None:
        return 0
    left = math.ceil(COOLDOWN_S - _age_s(latest["requested_at"], now))
    return min(COOLDOWN_S, max(0, left))


def submit(requested_by: str, ip: str, now: datetime) -> dict:
    """Record one `requested` row, or raise RestartRefused."""
    repo = restart_requests_repo()
    _expire_stale(repo, now)
    if repo.requested():
        raise RestartRefused("conflict", _PENDING)
    left = _cooldown_left(repo.latest(), now)
    if left:
        raise RestartRefused(
            "rate_limited",
            f"A restart was requested less than 2 minutes ago. Try again in {left} seconds.",
            left)
    try:
        return repo.create(requested_by, ip)
    except RestartAlreadyRequested:
        raise RestartRefused("conflict", _PENDING) from None


def status_document(now: datetime) -> dict:
    repo = restart_requests_repo()
    latest, state = repo.latest(), repo.watcher_state()
    return {"request": None if latest is None else public_row(latest, now),
            "restart_available": watcher_alive(state, now),
            "watcher_seen_at": _iso((state or {}).get("seen_at"))}
```

- [ ] **Step 4: Rewrite the routes**

In `swingbot/admin/api_v1/system.py`:

1. `_settings_document`: change its first import to `from swingbot.admin.app import _SECTION_META` (leave the helpers import as V272-1b left it) and its last entry to `"restart_available": _restart_available(),`. Add above it:

```python
def _restart_available() -> bool:
    """The host watcher stamped its row within 2 minutes (spec A1)."""
    from swingbot.core.db.repositories.restart_requests import restart_requests_repo
    from swingbot.core.infra.restart_requests import watcher_alive
    return watcher_alive(restart_requests_repo().watcher_state(), datetime.now(timezone.utc))
```

2. `save_settings`: drop `_hot_reload_bot_container` from its helpers import, delete `ok, message = _hot_reload_bot_container()` and the four-line comment, and return `"hot_reload": dict(SAVED_REPLY)`. Add at module level, under `_TRUTHY`:

```python
#: v272 A1: no SIGHUP (Decision 3). Bot and refresher re-read .env on their
#: 30 s poll; restart-only fields still offer the restart request.
SAVED_REPLY = {"ok": True, "message": "Saved -- applied within 30 seconds."}
```

3. Replace the whole `# --- bot restart (NG16)` section (`restart_bot`) with:

```python
# --- bot restart (v272 A1) -------------------------------------------------

def _refused(refused):
    status = 429 if refused.code == "rate_limited" else 409
    body, status = error(refused.code, refused.message, status)
    if refused.retry_after:
        body.headers["Retry-After"] = str(refused.retry_after)
    return body, status


@api_v1.route("/system/bot/restart", methods=["POST"])
@require_auth
def restart_bot():
    """202: the request is a row. The host watcher restarts the bot within
    about 15 s and the bot resolves the row when it boots; the admin never
    touches the bot container (no Docker socket). Admin-only by prefix."""
    from swingbot.admin import app as _app
    from swingbot.admin import login_limiter
    from swingbot.core.infra import restart_requests as rr

    now = datetime.now(timezone.utc)
    requested_by = (_app.resolve_principal() or {}).get("username") or "admin"
    try:
        row = rr.submit(requested_by, login_limiter.client_key(), now)
    except rr.RestartRefused as refused:
        return _refused(refused)
    return jsonify({"request": rr.public_row(row, now)}), 202


@api_v1.route("/system/bot/restart", methods=["GET"])
@require_auth
def restart_status():
    from swingbot.core.infra import restart_requests as rr
    return jsonify(rr.status_document(datetime.now(timezone.utc)))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_bot_restart_requests.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_scan.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: PASS; no function at complexity 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/restart_requests.py swingbot/admin/api_v1/system.py tests/admin/access_expectations.py tests/admin/test_api_v1_system_scan.py tests/admin/test_api_v1_system_settings.py tests/admin_security/test_bot_restart_requests.py
git commit -m "feat(v272): bot restart is a request row; Settings save sends no SIGHUP (V272-9)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-9b: Docker socket, SDK and pin removed; compose guard

**Model:** haiku — mechanical deletions of code nothing calls any more, plus a file-reading guard test given in full.

(Split from V272-9 at write time for the 20 KB task cap.)

**Files:**
- Modify: `swingbot/admin/helpers.py` (delete the `docker` import ~:27-32 and the "Bot container control" block ~:301-326)
- Modify: `swingbot/admin/app.py` (:49-51, the `docker_sdk` re-export)
- Modify: `requirements.txt` (delete the `docker==7.1.0` pin and its comment ~:87-91)
- Modify: `docker-compose.yml` (admin: `BOT_CONTAINER_NAME` ~:217, the socket mount and its comment ~:231-238)
- Create: `tests/infra/test_compose_security.py`

**Interfaces:**
- Consumes: V272-9 (`system.py` no longer imports `docker_sdk` or any container helper).
- Produces: deleted `helpers.docker_sdk`, `helpers.BOT_CONTAINER_NAME`, `_get_bot_container`, `_restart_bot_container`, `_hot_reload_bot_container`; no `docker` pin; no socket mount; `tests/infra/test_compose_security.py` with `ROOT`, `COMPOSE`, `_services() -> dict` (V272-13 adds spec A2's guards to this file).

Spec A1: "Delete the socket mount, both helpers and the `docker` pin once nothing imports it", and a guard test that "fails if `docker.sock` appears in compose or `swingbot/` imports `docker`". Rollback of this step is the spec's row: `scripts/ops/rollback_to.sh <previous tag>` plus the compose socket line by hand.

- [ ] **Step 1: Write the failing guard test**

Create `tests/infra/test_compose_security.py`:

```python
"""V272-9 (spec A1): no container reaches the host's Docker socket and nothing
under swingbot/ imports the Docker SDK. V272-13 adds spec A2's guards here."""
import pathlib
import re

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
_DOCKER_IMPORT = re.compile(r"^\s*(import docker\b|from docker\b)", re.M)


def _services():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_the_compose_file_never_names_the_socket():
    assert "docker.sock" not in COMPOSE.read_text(encoding="utf-8")


def test_no_service_mounts_the_socket():
    for name, service in _services().items():
        for volume in service.get("volumes") or []:
            source = volume if isinstance(volume, str) else str(volume.get("source", ""))
            assert "docker.sock" not in source, name


def test_nothing_under_swingbot_imports_the_docker_sdk():
    offenders = [str(path.relative_to(ROOT)) for path in (ROOT / "swingbot").rglob("*.py")
                 if _DOCKER_IMPORT.search(path.read_text(encoding="utf-8"))]
    assert offenders == []


def test_the_docker_sdk_is_not_pinned():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if re.match(r"^\s*docker\s*[=<>~!]", line)] == []


def test_the_admin_names_no_bot_container():
    assert "BOT_CONTAINER_NAME" not in (_services()["admin"].get("environment") or {})
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/infra/test_compose_security.py`
Expected: FAIL — `docker.sock` in the compose file, `swingbot/admin/helpers.py` imports `docker`, the `docker==7.1.0` pin, `BOT_CONTAINER_NAME` in the admin environment.

- [ ] **Step 3: Remove the socket, the SDK and the pin**

- `swingbot/admin/helpers.py`: delete `try: import docker as docker_sdk / except ImportError: docker_sdk = None`, `BOT_CONTAINER_NAME = ...`, and the whole "Bot container control (Docker socket, optional)" block (`_get_bot_container`, `_restart_bot_container`, `_hot_reload_bot_container`). Keep `import os` if anything else still uses it (`git grep -n "os\." swingbot/admin/helpers.py`).
- `swingbot/admin/app.py`: replace the two comment lines and `from .helpers import docker_sdk, _load_or_create_secret_key  # noqa: F401` with `from .helpers import _load_or_create_secret_key`.
- `requirements.txt`: delete the four `# Optional: enables the "Restart bot container" button ...` comment lines and `docker==7.1.0`.
- `docker-compose.yml`, admin service: delete `BOT_CONTAINER_NAME: swing-bot`, the seven `# Optional: lets the admin UI's "Restart bot container" button ...` comment lines and `- /var/run/docker.sock:/var/run/docker.sock:ro`. (`deploy/drill/rollback-drill.override.yml` keeps its `BOT_CONTAINER_NAME`: an older image in a drill still reads it.)

Then confirm nothing still names the deleted symbols:

```bash
git grep -n "docker_sdk\|_hot_reload_bot_container\|_restart_bot_container\|_get_bot_container\|docker.sock" -- swingbot tests docker-compose.yml requirements.txt
```

Expected: no output.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_compose_security.py`
Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_drill_override.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_bot_restart_requests.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/helpers.py swingbot/admin/app.py requirements.txt docker-compose.yml tests/infra/test_compose_security.py
git commit -m "feat(v272): no Docker socket, SDK or pin; compose guard (V272-9b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-10: Bot resolves restart rows at boot

**Model:** opus — the outcome a partner reads after a restart depends on an ordering race between the host watcher's stamp and this process's start; the rules and the grace window must be exactly right.

**Files:**
- Modify: `swingbot/core/infra/restart_requests.py` (created by V272-9: boot resolution appended)
- Modify: `bot.py` (the `if __name__ == "__main__":` block ~:63-73)
- Create: `tests/infra/test_restart_resolution.py`

**Interfaces:**
- Consumes: `restart_requests_repo()`, `REQUESTED`, `.requested()`, `.watcher_state()`, `.set_status(row_id, status, resolved_at)` (V272-8b); `EXPIRE_S`, `EXPIRED`, `_age_s` (V272-9, same module); `deploy_marker.record_boot("bot")`.
- Produces: `restart_requests.COMPLETED = "completed"`, `SUPERSEDED = "superseded_by_restart"`, `RESOLVE_GRACE_S = 30.0`; `resolve_restart_rows(rows: Sequence[Mapping], boot_at: datetime, last_handled_id: int | None) -> list[tuple[int, str]]` (pure); `resolve_at_boot(boot_at: datetime, *, grace_s: float = 0.0, sleep: Callable[[float], None] = time.sleep) -> list[tuple[int, str]]` (never raises; logs each outcome); `start_boot_resolution(boot_at: datetime, *, grace_s: float = RESOLVE_GRACE_S) -> threading.Thread` (daemon). V272-11's watcher must stamp `last_handled_id` as soon as `docker compose restart bot` returns; V272-38 records each outcome as a security event from `resolve_at_boot`.

The rules (spec A1 "The bot resolves rows at boot", Decision 2), applied to each `requested` row in id order:

| Row | Outcome |
|---|---|
| `id <= last_handled_id` | `completed`: the watcher ran the restart this boot came from |
| unhandled, `requested_at` at least `EXPIRE_S` before the boot | `expired`: it already read `expired`; the record never contradicts what the UI showed |
| unhandled, requested before the boot | `superseded_by_restart`: a crash or a deploy restarted the bot first |
| requested after the boot | left `requested`: the watcher may still act on it |

**The race.** The watcher learns that the restart succeeded only when `docker compose restart bot` returns, which is after this process started. Resolving at once would read the old `last_handled_id` and record the watcher's own restart as `superseded_by_restart`, the "guessed" outcome the spec forbids. So the bot resolves in a daemon thread after `RESOLVE_GRACE_S` (30 s): the watcher writes its stamp within a second of compose returning. The thread never blocks startup, and a failure only logs: the rows stay `requested`, read `expired` after 10 minutes, and the next boot resolves them.

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_restart_resolution.py`:

```python
"""V272-10 (spec A1): the bot resolves restart requests when it boots --
completed, superseded_by_restart or expired, never a guessed "completed"."""
import ast
import logging
import pathlib
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.infra import restart_requests as rr

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOOT = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def _row(row_id, before_boot_s, status="requested"):
    return {"id": row_id, "status": status, "requested_by": "admin", "ip": "x",
            "requested_at": BOOT - timedelta(seconds=before_boot_s), "resolved_at": None}


# --- the pure rule ------------------------------------------------------------

def test_a_handled_row_is_completed():
    assert rr.resolve_restart_rows([_row(4, 20)], BOOT, 4) == [(4, "completed")]


def test_an_unhandled_row_from_before_the_boot_is_superseded():
    assert rr.resolve_restart_rows([_row(5, 20)], BOOT, 4) == [(5, "superseded_by_restart")]


def test_no_watcher_stamp_means_nothing_is_completed():
    assert rr.resolve_restart_rows([_row(1, 20)], BOOT, None) == [(1, "superseded_by_restart")]


@pytest.mark.parametrize("before_boot_s,expected", [
    (rr.EXPIRE_S - 1, "superseded_by_restart"), (rr.EXPIRE_S, "expired")])
def test_an_unhandled_row_past_the_expiry_stays_expired(before_boot_s, expected):
    assert rr.resolve_restart_rows([_row(9, before_boot_s)], BOOT, 4) == [(9, expected)]


def test_an_old_row_the_watcher_handled_is_still_completed():
    assert rr.resolve_restart_rows([_row(3, rr.EXPIRE_S * 3)], BOOT, 3) == [(3, "completed")]


def test_a_request_made_after_the_boot_is_left_for_the_watcher():
    assert rr.resolve_restart_rows([_row(6, -5)], BOOT, 4) == []


def test_resolved_rows_and_an_empty_list_give_nothing():
    assert rr.resolve_restart_rows([_row(2, 20, status="completed")], BOOT, None) == []
    assert rr.resolve_restart_rows([], BOOT, 7) == []


def test_mixed_rows_resolve_in_id_order():
    rows = [_row(3, 900), _row(4, 30), _row(5, 10), _row(6, -1)]
    assert rr.resolve_restart_rows(rows, BOOT, 4) == [
        (3, "completed"), (4, "completed"), (5, "superseded_by_restart")]


# --- resolve_at_boot ------------------------------------------------------------

class _Repo:
    def __init__(self, rows, state, fail=False):
        self.rows, self.state, self.fail, self.calls = rows, state, fail, []

    def requested(self):
        if self.fail:
            raise RuntimeError("db down")
        return self.rows

    def watcher_state(self):
        return self.state

    def set_status(self, row_id, status, resolved_at):
        self.calls.append((row_id, status, resolved_at))


def test_resolve_at_boot_writes_each_outcome_at_the_boot_time(monkeypatch, caplog):
    repo = _Repo([_row(4, 20), _row(5, 20)], {"seen_at": BOOT, "last_handled_id": 4,
                                              "handled_at": BOOT})
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: repo)
    with caplog.at_level(logging.INFO, logger=rr.__name__):
        assert rr.resolve_at_boot(BOOT) == [(4, "completed"), (5, "superseded_by_restart")]
    assert repo.calls == [(4, "completed", BOOT), (5, "superseded_by_restart", BOOT)]
    assert "restart request 5 resolved at boot: superseded_by_restart" in caplog.text


def test_resolve_at_boot_without_a_watcher_row(monkeypatch):
    repo = _Repo([_row(1, 20)], None)
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: repo)
    assert rr.resolve_at_boot(BOOT) == [(1, "superseded_by_restart")]


def test_resolve_at_boot_waits_the_grace_before_reading(monkeypatch):
    order = []
    repo = _Repo([], None)
    repo.requested = lambda: order.append("read") or []
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: repo)
    rr.resolve_at_boot(BOOT, grace_s=30.0, sleep=lambda s: order.append(("sleep", s)))
    assert order == [("sleep", 30.0), "read"]


def test_resolve_at_boot_never_raises(monkeypatch, caplog):
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: _Repo([], None, fail=True))
    with caplog.at_level(logging.WARNING, logger=rr.__name__):
        assert rr.resolve_at_boot(BOOT) == []
    assert "not resolved at boot" in caplog.text


def test_start_boot_resolution_runs_in_a_daemon_thread(monkeypatch):
    repo = _Repo([_row(7, 20)], {"seen_at": BOOT, "last_handled_id": 7, "handled_at": BOOT})
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: repo)
    thread = rr.start_boot_resolution(BOOT, grace_s=0.0)
    thread.join(timeout=5)
    assert thread.daemon and not thread.is_alive()
    assert repo.calls == [(7, "completed", BOOT)]


def test_the_default_grace_covers_the_watcher_stamp():
    assert rr.RESOLVE_GRACE_S == 30.0


# --- against the database ----------------------------------------------------

def test_end_to_end_on_the_tables():
    from swingbot.core.db import engine as engine_module
    from swingbot.core.db.repositories.restart_requests import restart_requests_repo
    repo = restart_requests_repo()
    handled = repo.create("admin", "a")
    repo.set_status(handled["id"], "completed", BOOT)
    pending = repo.create("admin", "b")
    with engine_module.get_engine().begin() as conn:
        conn.execute(sa.text("INSERT INTO restart_watcher_state (id, seen_at, last_handled_id) "
                             "VALUES (1, now(), :h)"), {"h": handled["id"]})
    boot = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert rr.resolve_at_boot(boot) == [(pending["id"], "superseded_by_restart")]
    assert repo.requested() == [] and repo.latest()["resolved_at"] == boot


# --- bot.py wiring --------------------------------------------------------------

def _main_block_calls():
    tree = ast.parse((ROOT / "bot.py").read_text(encoding="utf-8"))
    (block,) = [node for node in tree.body if isinstance(node, ast.If)
                and "__main__" in ast.unparse(node.test) and "==" in ast.unparse(node.test)]
    return [ast.unparse(node.func) for node in ast.walk(block) if isinstance(node, ast.Call)]


def test_bot_main_starts_the_resolution_after_the_boot_marker_and_before_run():
    calls = _main_block_calls()
    assert "start_boot_resolution" in calls
    assert calls.index("record_boot") < calls.index("start_boot_resolution") < calls.index("bot.run")
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (one test uses the tables).
Run: `python scripts/dev/testrun.py file tests/infra/test_restart_resolution.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.infra.restart_requests' has no attribute 'resolve_restart_rows'`.

- [ ] **Step 3: Append the boot resolution**

In `swingbot/core/infra/restart_requests.py`, extend the imports:

```python
import logging
import math
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Mapping, Sequence
```

add `log = logging.getLogger(__name__)` under the imports, and append:

```python
# --- the bot's side (V272-10) -------------------------------------------------

COMPLETED = "completed"
SUPERSEDED = "superseded_by_restart"
#: The watcher stamps last_handled_id only once `docker compose restart bot`
#: returns, after this process started. Resolving later lets that stamp land.
RESOLVE_GRACE_S = 30.0


def _boot_outcome(row: Mapping, boot_at: datetime, last_handled_id: int | None) -> str | None:
    if last_handled_id is not None and row["id"] <= last_handled_id:
        return COMPLETED
    if _age_s(row["requested_at"], boot_at) >= EXPIRE_S:
        return EXPIRED    # it already read expired; the record must not contradict that
    if row["requested_at"] < boot_at:
        return SUPERSEDED
    return None           # asked after this boot: the watcher may still act on it


def resolve_restart_rows(rows: Sequence[Mapping], boot_at: datetime,
                         last_handled_id: int | None) -> list[tuple[int, str]]:
    """(id, outcome) for each `requested` row this boot settles, in row order."""
    decided = []
    for row in rows:
        if row.get("status") != REQUESTED:
            continue
        outcome = _boot_outcome(row, boot_at, last_handled_id)
        if outcome is not None:
            decided.append((row["id"], outcome))
    return decided


def resolve_at_boot(boot_at: datetime, *, grace_s: float = 0.0,
                    sleep: Callable[[float], None] = time.sleep) -> list[tuple[int, str]]:
    """Settle the `requested` rows this boot answers. Never raises: a failure
    leaves them `requested` (they read `expired` after EXPIRE_S) and logs."""
    try:
        if grace_s > 0:
            sleep(grace_s)
        repo = restart_requests_repo()
        state = repo.watcher_state() or {}
        decided = resolve_restart_rows(repo.requested(), boot_at, state.get("last_handled_id"))
        for row_id, status in decided:
            repo.set_status(row_id, status, boot_at)
            log.info("restart request %d resolved at boot: %s", row_id, status)
        return decided
    except Exception:
        log.warning("restart requests not resolved at boot", exc_info=True)
        return []


def start_boot_resolution(boot_at: datetime, *,
                          grace_s: float = RESOLVE_GRACE_S) -> threading.Thread:
    """Resolve in the background so the grace never delays the bot's start."""
    thread = threading.Thread(target=resolve_at_boot, args=(boot_at,),
                              kwargs={"grace_s": grace_s},
                              name="restart-resolution", daemon=True)
    thread.start()
    return thread
```

- [ ] **Step 4: Wire it into `bot.py`**

Replace the first two lines of the `if __name__ == "__main__":` block with:

```python
if __name__ == "__main__":
    from datetime import datetime, timezone

    from swingbot.core.infra.deploy_marker import record_boot
    from swingbot.core.infra.restart_requests import start_boot_resolution
    record_boot("bot")
    # v272 A1: settle bot_restart_requests rows this boot answers (completed /
    # superseded_by_restart / expired), in a daemon thread after a 30 s grace.
    start_boot_resolution(datetime.now(timezone.utc))
```

The rest of the block (`config.log_startup_config()` … `bot.run(...)`) stays as it is.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_restart_resolution.py`
Run: `SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py file tests/infra/test_restart_resolution.py` (the bot role may resolve rows)
Run: `python scripts/dev/testrun.py file tests/admin_security/test_bot_restart_requests.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_deploy_marker.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: PASS, `0 skipped` once the replica is up; no function at complexity 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/restart_requests.py bot.py tests/infra/test_restart_resolution.py
git commit -m "feat(v272): the bot resolves restart requests at boot (V272-10)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

