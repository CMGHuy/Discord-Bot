# v272 — Security hardening, part 1b: database roles and the grant matrix

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Tasks V272-3, V272-3b and V272-3c (split from the index's single V272-3 row for
the 20 KB task cap; moved out of part 1 for the 1500-line file cap): the
least-privilege Postgres roles and their grant matrix, the owner-run apply
script before both deploy migrations, and the test-database setup with the
role-run proof. They need V272-2 (`config.migration_database_url()`). All work
happens in the plan worktree `.claude/worktrees/v272-security-hardening`.

# Phase A — Database roles

### Task V272-3: Roles and the grant matrix

**Model:** opus — defines what each production process may do to the database; injection in generated SQL or a wrong default privilege is a production incident.

**Files:**
- Create: `deploy/db/roles.sql` (`deploy/` ships in the image: `.dockerignore` does not exclude it)
- Create: `swingbot/core/db/grants.py`
- Create: `tests/db/test_grant_matrix.py` (pure, no database fixture, so it runs in CI)

**Interfaces:**
- Consumes: `schema.METADATA` (48 tables on 2026-12-16).
- Produces: `grants.APP_ROLES = ("swingbot_bot", "swingbot_admin")`; `grants.WATCHER_ROLE = "restart_watcher"`; `grants.ROLES_SQL_PATH: Path`; `grants.DML = "SELECT, INSERT, UPDATE, DELETE"`; `grants.WRITERS: dict[str, frozenset[str]]` (every `METADATA` table → roles with DML; empty = read-only); `grants.APPEND_ONLY: dict[str, frozenset[str]]` (table → roles with SELECT+INSERT only; empty until V272-26 adds `security_events`); `grants.WATCHER_GRANTS: dict[str, str]` (table → privileges; empty until V272-8); `grants.table_grants(table: str) -> list[tuple[str, str]]`; `grants.grant_if_role(role: str, table: str, privileges: str) -> str` (a `DO $$ ... $$;` block, a no-op without the role or the table); `grants.revoke_if_role(role: str, table: str) -> str`; `grants.grants_sql(tables: Iterable[str]) -> str`; `grants.statements(sql: str) -> list[str]`. V272-3b's apply script and V272-3c's test-DB setup run `roles.sql` + `grants_sql`. V272-8 and V272-26 add matrix rows and call `grant_if_role` from their revisions.

**Design.**
- **Owner only.** `swingbot` (the compose `POSTGRES_USER`, a superuser) owns every table and runs migrations and `roles.sql`. App roles are `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`. `CREATE` on schema `public` is revoked from `PUBLIC` and granted to no one.
- **Reads.** Both app roles `SELECT` every table: existing ones through `grants_sql`, later ones through `ALTER DEFAULT PRIVILEGES` (`SELECT` on tables, `USAGE, SELECT` on sequences). This covers only objects the issuing role creates, which is why `roles.sql`, `grants_sql` and alembic all run as the same owner. `restart_watcher` gets no default privilege at all.
- **Writes.** They come only from the matrix. `grants_sql` revokes all from the three roles on each table, then grants what `table_grants` says, in one transaction. So narrowing a row later takes effect, and other sessions see the old ACL until commit. Each block is guarded by role and table existence. Before alembic has created a new table, its blocks are no-ops; its revision grants with `grant_if_role`.
- **The starting matrix** comes from the repository importers (2026-12-16). Admin only: `admin_users`, `settings_audit`, `ui_preferences`, `admin_jobs`. Bot (bot + refresher) only: `alert_posts`, `gate_rejections`, `signal_state`, `market_data_state`. Every other table is written by both. The admin reaches trades, plans, journal, account and the market tables through lifecycle commands and shared core modules, so a static per-process proof is not possible. V272-3c's role-run proof widens a row only on evidence.
- **`LISTEN`/`NOTIFY`** need no grant. The trigger functions are owner-created and run as the invoker; `pg_notify` has no privilege check.

- [ ] **Step 1: Write the failing tests**

`tests/db/test_grant_matrix.py`:

```python
"""V272-3: the least-privilege grant matrix and its SQL.

Pure: no database fixture, so this file runs in CI. tests/db/test_role_grants.py
(V272-3c) checks the same matrix against a live Postgres."""
import re

import pytest

from swingbot.core.db import grants
from swingbot.core.db.schema import METADATA

BOT, ADMIN = grants.APP_ROLES
WATCHER = grants.WATCHER_ROLE


def test_every_table_has_a_decided_row_and_nothing_else():
    assert set(grants.WRITERS) == set(METADATA.tables)


def test_rows_name_only_app_roles_and_append_only_never_overlaps_writers():
    for table, roles in grants.WRITERS.items():
        assert roles <= set(grants.APP_ROLES), table
    for table, roles in grants.APPEND_ONLY.items():
        assert table in grants.WRITERS and roles <= set(grants.APP_ROLES)
        assert not roles & grants.WRITERS[table], table
    for table, privileges in grants.WATCHER_GRANTS.items():
        assert table in grants.WRITERS
        assert {p.strip() for p in privileges.split(",")} <= {"SELECT", "INSERT", "UPDATE"}


@pytest.mark.parametrize("table,bot,admin", [
    ("alert_posts", grants.DML, "SELECT"),
    ("admin_users", "SELECT", grants.DML),
    ("trades", grants.DML, grants.DML),
])
def test_table_grants_follow_the_matrix(table, bot, admin):
    assert grants.table_grants(table) == [(BOT, bot), (ADMIN, admin)]


def test_an_undecided_table_is_a_key_error():
    with pytest.raises(KeyError):
        grants.table_grants("not_a_table")


def test_append_only_and_watcher_rows(monkeypatch):
    monkeypatch.setitem(grants.WRITERS, "events_x", frozenset())
    monkeypatch.setitem(grants.APPEND_ONLY, "events_x", frozenset({ADMIN}))
    monkeypatch.setitem(grants.WATCHER_GRANTS, "events_x", "SELECT")
    assert grants.table_grants("events_x") == [
        (BOT, "SELECT"), (ADMIN, "SELECT, INSERT"), (WATCHER, "SELECT")]


def test_grant_if_role_is_guarded_by_role_and_table():
    block = grants.grant_if_role(BOT, "trades", "select, insert")
    assert block.startswith("DO $$") and block.rstrip().endswith("$$;")
    assert "FROM pg_roles WHERE rolname = 'swingbot_bot'" in block
    assert "to_regclass('public.trades') IS NOT NULL" in block
    assert "GRANT SELECT, INSERT ON TABLE public.trades TO swingbot_bot;" in block


def test_revoke_if_role_revokes_everything_under_the_same_guard():
    block = grants.revoke_if_role(WATCHER, "trades")
    assert "rolname = 'restart_watcher'" in block
    assert "REVOKE ALL ON TABLE public.trades FROM restart_watcher;" in block


@pytest.mark.parametrize("role,table,privileges", [
    (BOT, "trades; DROP TABLE x", "SELECT"),
    ("Bad-Role", "trades", "SELECT"),
    (BOT, "trades", "ALL"),
    (BOT, "trades", "TRUNCATE"),
    (BOT, "trades", ""),
    (BOT, "trades", "SELECT,,INSERT"),
])
def test_grant_if_role_refuses_anything_but_plain_names_and_dml(role, table, privileges):
    with pytest.raises(ValueError):
        grants.grant_if_role(role, table, privileges)


def test_grants_sql_revokes_before_it_grants():
    parts = grants.statements(grants.grants_sql(["trades"]))
    kinds = [re.search(r"(REVOKE|GRANT) ", p).group(1) for p in parts]
    assert kinds == ["REVOKE"] * 3 + ["GRANT"] * 2
    assert grants.grants_sql([]) == ""


def test_grants_sql_covers_every_table_once():
    parts = grants.statements(grants.grants_sql(METADATA.tables))
    assert len(parts) == 5 * len(METADATA.tables)  # 3 revokes + 2 app grants, no watcher rows yet


def test_statements_keeps_dollar_bodies_whole_and_skips_comments():
    sql = "-- head\nSELECT 1;\n\nDO $$\nBEGIN\n  PERFORM 1;\nEND\n$$;\n-- tail\nSELECT 2;\n"
    assert grants.statements(sql) == [
        "SELECT 1;", "DO $$\nBEGIN\n  PERFORM 1;\nEND\n$$;", "SELECT 2;"]


def test_roles_sql_creates_powerless_roles_and_grants_no_writes_by_default():
    text = grants.ROLES_SQL_PATH.read_text(encoding="utf-8")
    for role in (*grants.APP_ROLES, WATCHER):
        assert f"'{role}'" in text
    assert "NOSUPERUSER NOCREATEDB NOCREATEROLE" in text
    assert "REVOKE CREATE ON SCHEMA public FROM PUBLIC;" in text
    defaults = [s for s in grants.statements(text) if "ALTER DEFAULT PRIVILEGES" in s]
    assert len(defaults) == 2
    assert not any(w in s for s in defaults for w in ("INSERT", "UPDATE", "DELETE", WATCHER))
    assert not re.search(r"GRANT\s+(ALL|CREATE)", text)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_grant_matrix.py`
Expected: FAIL at import: no module `swingbot.core.db.grants`.

- [ ] **Step 3: Write `deploy/db/roles.sql`**

```sql
-- v272 A3: least-privilege roles. Idempotent. Run as the schema owner (the
-- compose POSTGRES_USER, swingbot) before every `alembic upgrade head`, by
-- scripts/ops/apply_db_roles.py. Roles are cluster-wide; the exception arm
-- tolerates a concurrent creator (parallel test workers).
DO $$
DECLARE
  r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['swingbot_bot', 'swingbot_admin', 'restart_watcher'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      BEGIN
        EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT', r);
      EXCEPTION WHEN duplicate_object OR unique_violation THEN
        NULL;
      END;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r
               AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
      EXECUTE format('ALTER ROLE %I NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', r);
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), r);
  END LOOP;
END
$$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO swingbot_bot, swingbot_admin, restart_watcher;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO swingbot_bot, swingbot_admin;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO swingbot_bot, swingbot_admin;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO swingbot_bot, swingbot_admin;
```

The conditional `ALTER ROLE` fires only on a drifted role. A no-op run never updates the `pg_authid` row, so parallel test workers never hit "tuple concurrently updated".

- [ ] **Step 4: Write `swingbot/core/db/grants.py`**

```python
"""v272 A3: the least-privilege grant matrix and the SQL that applies it.

swingbot (owner, superuser) runs migrations and scripts/ops/apply_db_roles.py
only. swingbot_bot (bot and refresher) and swingbot_admin read every table;
they write only what WRITERS / APPEND_ONLY say. restart_watcher reads and
writes only WATCHER_GRANTS. A new table needs a WRITERS row
(tests/db/test_grant_matrix.py) and its revision grants with grant_if_role.

Starting matrix (2026-12-16, from the repository importers): the admin writes
the shared stores through lifecycle commands and core modules, so most tables
are written by both; single-writer tables are listed below. Widen a row only
on a role-run InsufficientPrivilege from production code (V272-3c)."""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

APP_ROLES = ("swingbot_bot", "swingbot_admin")
WATCHER_ROLE = "restart_watcher"
ROLES_SQL_PATH = Path(__file__).resolve().parents[3] / "deploy" / "db" / "roles.sql"
DML = "SELECT, INSERT, UPDATE, DELETE"

_BOT = frozenset({"swingbot_bot"})
_ADMIN = frozenset({"swingbot_admin"})
_BOTH = frozenset(APP_ROLES)

WRITERS: dict[str, frozenset[str]] = {
    "account": _BOTH, "account_balance_history": _BOTH, "admin_jobs": _ADMIN,
    "admin_snapshots": _BOTH, "admin_users": _ADMIN, "alert_posts": _BOT,
    "benchmark_bars": _BOTH, "benchmark_refresh": _BOTH, "bot_heartbeat": _BOTH,
    "dropped_doc_fields": _BOTH, "equity_samples": _BOTH, "feed_posts": _BOTH,
    "fx_daily_rates": _BOTH, "gate_rejections": _BOT, "intraday_trend_flips": _BOTH,
    "intraday_trend_holds": _BOTH, "journal_entries": _BOTH, "killswitch": _BOTH,
    "manual_close_notify": _BOTH, "market_cache": _BOTH, "market_data_state": _BOT,
    "market_fetch_counts": _BOTH, "market_refresh_marks": _BOTH,
    "market_refresh_queue": _BOTH, "market_regime_days": _BOTH,
    "market_shock_readings": _BOTH, "market_shock_state": _BOTH, "notify_prefs": _BOTH,
    "plan_followers": _BOTH, "plan_notifications": _BOTH, "plan_rth_cf": _BOTH,
    "plans": _BOTH, "preregistration_verdicts": _BOTH, "provider_budget": _BOTH,
    "quote_currencies": _BOTH, "refresher_heartbeat": _BOTH, "runtime_flags": _BOTH,
    "scan_progress": _BOTH, "scheduled_jobs": _BOTH, "settings_audit": _ADMIN,
    "signal_state": _BOT, "starred_plans": _BOTH, "ticker_directory": _BOTH,
    "trades": _BOTH, "tuning_proposals": _BOTH, "tuning_results": _BOTH,
    "ui_preferences": _ADMIN, "watchlist": _BOTH,
}
# Table -> roles with SELECT + INSERT only (no UPDATE/DELETE). V272-26: security_events.
APPEND_ONLY: dict[str, frozenset[str]] = {}
# Table -> restart_watcher's privileges. V272-8: the two restart tables.
WATCHER_GRANTS: dict[str, str] = {}

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
_PRIVILEGES = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"})


def _ident(name: str) -> str:
    if not _IDENT.match(name or ""):
        raise ValueError(f"not a plain identifier: {name!r}")
    return name


def _privileges(privileges: str) -> str:
    parts = [p.strip().upper() for p in (privileges or "").split(",")]
    if "" in parts or not set(parts) <= _PRIVILEGES:
        raise ValueError(f"privileges must be among {sorted(_PRIVILEGES)}: {privileges!r}")
    return ", ".join(parts)


def _guarded(role: str, table: str, statement: str) -> str:
    return ("DO $$\nBEGIN\n"
            f"  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}')\n"
            f"     AND to_regclass('public.{table}') IS NOT NULL THEN\n"
            f"    {statement};\n"
            "  END IF;\nEND\n$$;")


def grant_if_role(role: str, table: str, privileges: str) -> str:
    """GRANT as a DO block that is a no-op without the role or the table, so a
    revision runs on a test database that never ran roles.sql."""
    role, table = _ident(role), _ident(table)
    return _guarded(role, table, f"GRANT {_privileges(privileges)} ON TABLE public.{table} TO {role}")


def revoke_if_role(role: str, table: str) -> str:
    role, table = _ident(role), _ident(table)
    return _guarded(role, table, f"REVOKE ALL ON TABLE public.{table} FROM {role}")


def table_grants(table: str) -> list[tuple[str, str]]:
    """(role, privileges) for `table`. KeyError for a table with no WRITERS row."""
    writers = WRITERS[table]
    append = APPEND_ONLY.get(table, frozenset())
    out = []
    for role in APP_ROLES:
        if role in writers:
            out.append((role, DML))
        elif role in append:
            out.append((role, "SELECT, INSERT"))
        else:
            out.append((role, "SELECT"))
    if table in WATCHER_GRANTS:
        out.append((WATCHER_ROLE, WATCHER_GRANTS[table]))
    return out


def grants_sql(tables: Iterable[str]) -> str:
    """Revoke-then-grant blocks for `tables`, applied in one transaction."""
    blocks = []
    for table in sorted(tables):
        decided = table_grants(table)
        blocks.extend(revoke_if_role(role, table) for role in (*APP_ROLES, WATCHER_ROLE))
        blocks.extend(grant_if_role(role, table, privileges) for role, privileges in decided)
    return "\n".join(blocks)


def statements(sql: str) -> list[str]:
    """Split a script on top-level `;` line ends, keeping `$$` bodies whole.
    psycopg runs one statement per execute when no parameters are passed."""
    out: list[str] = []
    current: list[str] = []
    in_body = False
    for line in sql.splitlines():
        stripped = line.strip()
        if not current and (not stripped or stripped.startswith("--")):
            continue
        current.append(line)
        if line.count("$$") % 2:
            in_body = not in_body
        if not in_body and stripped.endswith(";"):
            out.append("\n".join(current))
            current = []
    if current:
        out.append("\n".join(current))
    return out
```

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_grant_matrix.py`
Expected: PASS. The file needs no database, so nothing is skipped.

Run: `python scripts/dev/complexity_gate.py`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add deploy/db/roles.sql swingbot/core/db/grants.py tests/db/test_grant_matrix.py
git commit -m "feat(v272): least-privilege database roles and the grant matrix

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-3b: Owner-run apply script, before both migrations

**Model:** opus — sets production role passwords from `.env` and runs before every migration; a printed password or a wrong ordering is a production incident.

**Files:**
- Create: `scripts/ops/apply_db_roles.py`
- Modify: `deploy/deploy.sh` (before `echo "==> Applying database migrations before start (alembic upgrade head)"` ~:201, and before `docker compose exec -T bot alembic upgrade head` ~:251)
- Create: `tests/db/test_apply_db_roles.py` (pure, no database fixture, so it runs in CI)

**Interfaces:**
- Consumes: `config.migration_database_url()` and the role URL Fields (V272-1, V272-2); `grants.ROLES_SQL_PATH`, `grants.grants_sql`, `grants.statements`, `grants.WATCHER_ROLE` (V272-3).
- Produces: `apply_db_roles.URL_ROLES: dict[str, str]` (URL key → role); `apply_db_roles.RoleUrlError(ValueError)`; `apply_db_roles.role_passwords(urls: Mapping[str, str]) -> dict[str, str]`; `apply_db_roles.apply(conn, urls: Mapping[str, str]) -> list[str]` (roles.sql + grants + passwords; returns the roles given LOGIN, sorted, then `restart_watcher`); `apply_db_roles.main(argv=None) -> int` (0 ok, 1 failed, 2 no owner URL). V272-20 runs it on production; V272-3c calls `apply` against the local test database.

**Design.**
- **Logins.** Each role whose URL is set gets `LOGIN PASSWORD <that URL's password>` as a standard-conforming literal (`'` doubled). A URL whose user is not the expected role, a URL without a password, or a bot and a refresher URL with different passwords each fail with a message naming only the key. `restart_watcher` gets `LOGIN PASSWORD NULL`: it can sign in only over the db container's local socket (`docker exec swing-db psql -U restart_watcher`, V272-11), where the postgres image's `local all all trust` applies; V272-20 verifies that line on the VM. TCP needs a password, so it is refused there.
- **No `%` processing.** SQLAlchemy's `exec_driver_sql` with no parameters calls the psycopg cursor without params, so `%` in a password or in `roles.sql`'s `format('%I')` is literal.
- **Output.** One verdict line. Any other exception prints only its class name, because a driver error can quote the `ALTER ROLE` statement.
- **Order in `deploy.sh`.** The apply runs as the owner before each `alembic upgrade head`, with bot/admin/refresher stopped at the first site. A fresh install has no role URLs, so every process still connects with the plain owner URL and the first `up` is unaffected. An image older than v272 has no script; that case is skipped with a notice, exactly as the existing pre-v201 refresher guard does.

- [ ] **Step 1: Write the failing tests**

`tests/db/test_apply_db_roles.py`:

```python
"""V272-3b: the owner-run apply script, with a recording connection (no DB)."""
import pathlib
import sys

import pytest

from swingbot.core.db import grants

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import apply_db_roles  # noqa: E402

BOT, ADMIN = grants.APP_ROLES
WATCHER = grants.WATCHER_ROLE
PW = "p'w%x"


class _Conn:
    def __init__(self):
        self.sql = []

    def exec_driver_sql(self, statement):
        self.sql.append(statement)


def _url(user, password):
    return f"postgresql+psycopg://{user}:{password}@db:5432/swingbot"


def test_the_refresher_shares_the_bot_role():
    assert apply_db_roles.URL_ROLES == {
        "DATABASE_URL_BOT": BOT, "DATABASE_URL_REFRESHER": BOT, "DATABASE_URL_ADMIN": ADMIN}


def test_role_passwords_reads_each_set_url():
    urls = {"DATABASE_URL_BOT": _url(BOT, PW), "DATABASE_URL_REFRESHER": _url(BOT, PW),
            "DATABASE_URL_ADMIN": "  "}
    assert apply_db_roles.role_passwords(urls) == {BOT: PW}


def test_no_role_urls_means_no_passwords():
    assert apply_db_roles.role_passwords({}) == {}


@pytest.mark.parametrize("urls", [
    {"DATABASE_URL_ADMIN": _url(BOT, "secret-1")},
    {"DATABASE_URL_ADMIN": "postgresql+psycopg://swingbot_admin@db:5432/swingbot"},
    {"DATABASE_URL_BOT": _url(BOT, "secret-1"), "DATABASE_URL_REFRESHER": _url(BOT, "secret-2")},
])
def test_a_wrong_role_url_fails_without_echoing_a_password(urls):
    with pytest.raises(apply_db_roles.RoleUrlError) as caught:
        apply_db_roles.role_passwords(urls)
    assert "secret" not in str(caught.value)


def test_apply_runs_roles_then_grants_then_logins():
    conn = _Conn()
    touched = apply_db_roles.apply(conn, {"DATABASE_URL_ADMIN": _url(ADMIN, PW)})
    assert touched == [ADMIN, WATCHER]
    first_grant = next(i for i, s in enumerate(conn.sql) if "ON TABLE public." in s)
    assert any("CREATE ROLE" in s for s in conn.sql[:first_grant])
    assert conn.sql[-2] == "ALTER ROLE swingbot_admin LOGIN PASSWORD 'p''w%x'"
    assert conn.sql[-1] == "ALTER ROLE restart_watcher LOGIN PASSWORD NULL"


def test_apply_refuses_before_touching_the_database():
    conn = _Conn()
    with pytest.raises(apply_db_roles.RoleUrlError):
        apply_db_roles.apply(conn, {"DATABASE_URL_ADMIN": _url(BOT, PW)})
    assert conn.sql == []


def test_a_nul_in_a_password_is_refused():
    with pytest.raises(apply_db_roles.RoleUrlError):
        apply_db_roles._sql_literal("a\x00b")


def test_main_refuses_without_an_owner_url(monkeypatch, capsys):
    monkeypatch.setattr(apply_db_roles.config, "migration_database_url", lambda: "")
    assert apply_db_roles.main([]) == 2
    assert "FAILED" in capsys.readouterr().err


def test_main_prints_only_the_error_class(monkeypatch, capsys):
    monkeypatch.setattr(apply_db_roles.config, "migration_database_url",
                        lambda: _url("swingbot", "owner-secret"))

    def _boom(conn, urls):
        raise RuntimeError("ALTER ROLE swingbot_bot LOGIN PASSWORD 'owner-secret'")

    monkeypatch.setattr(apply_db_roles, "apply", _boom)

    class _Engine:
        def begin(self):
            return self

        def __enter__(self):
            return object()

        def __exit__(self, *exc):
            return False

        def dispose(self):
            pass

    monkeypatch.setattr(apply_db_roles.sa, "create_engine", lambda *a, **k: _Engine())
    assert apply_db_roles.main([]) == 1
    out = capsys.readouterr()
    assert "owner-secret" not in out.out + out.err
    assert "FAILED (RuntimeError)" in out.err


def test_deploy_applies_roles_before_each_migration():
    lines = (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8").splitlines()
    commands = [line.strip() for line in lines if not line.lstrip().startswith("#")]
    migrations = [i for i, c in enumerate(commands)
                  if "alembic upgrade head" in c and c.startswith(("if ! docker compose", "docker compose"))]
    applies = [i for i, c in enumerate(commands) if c.startswith("apply_db_roles docker compose")]
    assert len(migrations) == 2 and len(applies) == 2
    assert all(a < m for a, m in zip(applies, migrations))
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_apply_db_roles.py`
Expected: FAIL at import: no module `apply_db_roles`.

- [ ] **Step 3: Write `scripts/ops/apply_db_roles.py`**

```python
"""v272 A3: create the least-privilege roles and apply the grant matrix (owner only).

Runs as the schema owner before every `alembic upgrade head`; deploy/deploy.sh
calls it at both migration sites:

    docker compose run --rm --no-deps -T bot python scripts/ops/apply_db_roles.py

Connects with MIGRATE_DATABASE_URL (else the plain DATABASE_URL), runs
deploy/db/roles.sql, re-applies the grant matrix to every table that exists,
and gives each role whose URL is set LOGIN with that URL's password. Prints one
verdict line: never a URL, a password, or a database error's text."""
from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from swingbot import config  # noqa: E402
from swingbot.core.db import grants  # noqa: E402
from swingbot.core.db.schema import METADATA  # noqa: E402

# URL key -> the role that URL must log in as (the refresher shares the bot's role).
URL_ROLES = {
    "DATABASE_URL_BOT": "swingbot_bot",
    "DATABASE_URL_REFRESHER": "swingbot_bot",
    "DATABASE_URL_ADMIN": "swingbot_admin",
}


class RoleUrlError(ValueError):
    """A role URL names the wrong user, lacks a password, or disagrees with another."""


def _sql_literal(value: str) -> str:
    """A standard_conforming_strings literal (Postgres' default since 9.1)."""
    if "\x00" in value:
        raise RoleUrlError("a role password may not contain NUL")
    return "'" + value.replace("'", "''") + "'"


def role_passwords(urls: Mapping[str, str]) -> dict[str, str]:
    """{role: password} from the role URLs that are set. Errors name keys only."""
    out: dict[str, str] = {}
    for key, role in URL_ROLES.items():
        raw = str(urls.get(key) or "").strip()
        if not raw:
            continue
        url = make_url(raw)
        if url.username != role:
            raise RoleUrlError(f"{key} must log in as {role}")
        if not url.password:
            raise RoleUrlError(f"{key} carries no password")
        password = str(url.password)
        if out.get(role, password) != password:
            raise RoleUrlError(f"{key} disagrees with another URL for {role}")
        out[role] = password
    return out


def apply(conn, urls: Mapping[str, str]) -> list[str]:
    """roles.sql, the grant matrix, then logins. Returns the roles given LOGIN."""
    passwords = role_passwords(urls)
    script = grants.ROLES_SQL_PATH.read_text(encoding="utf-8") + "\n" + grants.grants_sql(METADATA.tables)
    for statement in grants.statements(script):
        conn.exec_driver_sql(statement)
    for role, password in sorted(passwords.items()):
        conn.exec_driver_sql(f"ALTER ROLE {role} LOGIN PASSWORD {_sql_literal(password)}")
    # Local-socket only (docker exec swing-db psql): no password, so TCP refuses it.
    conn.exec_driver_sql(f"ALTER ROLE {grants.WATCHER_ROLE} LOGIN PASSWORD NULL")
    return sorted(passwords) + [grants.WATCHER_ROLE]


def main(argv=None) -> int:
    owner = config.migration_database_url()
    if not owner.strip():
        print("apply_db_roles: FAILED (no owner URL: set MIGRATE_DATABASE_URL or DATABASE_URL)",
              file=sys.stderr)
        return 2
    urls = {key: getattr(config, key, "") for key in URL_ROLES}
    engine = sa.create_engine(owner, poolclass=NullPool, future=True)
    try:
        with engine.begin() as conn:
            touched = apply(conn, urls)
    except RoleUrlError as exc:
        print(f"apply_db_roles: FAILED ({exc})", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - a driver error may quote the ALTER ROLE
        print(f"apply_db_roles: FAILED ({type(exc).__name__})", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"apply_db_roles: ok ({', '.join(touched)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 4: Call it before both migrations in `deploy/deploy.sh`**

Immediately before `echo "==> Applying database migrations before start (alembic upgrade head)"`:

```bash
# v272 A3: roles and the grant matrix, as the schema owner, before every
# migration. An image older than v272 has no apply_db_roles.py: skip, as the
# refresher guard below does for pre-v201 images.
apply_db_roles() {
  if docker run --rm --entrypoint test "$IMAGE" -f /app/scripts/ops/apply_db_roles.py </dev/null >/dev/null 2>&1; then
    "$@" python scripts/ops/apply_db_roles.py
  else
    echo "NOTICE: image $IMAGE predates v272 -- database roles not applied." >&2
  fi
}
echo "==> Applying database roles and grants (owner)"
apply_db_roles docker compose run --rm --no-deps -T bot
```

Immediately before the later `docker compose exec -T bot alembic upgrade head`:

```bash
apply_db_roles docker compose exec -T bot
```

Under `set -e`, a non-zero apply fails the deploy before alembic runs.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_apply_db_roles.py`
Expected: PASS. No database is needed, so nothing is skipped.

Run: `bash -n deploy/deploy.sh`, then `python scripts/dev/complexity_gate.py`
Expected: no output from `bash -n`; the gate is clean.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/apply_db_roles.py deploy/deploy.sh tests/db/test_apply_db_roles.py
git commit -m "feat(v272): owner-run apply_db_roles.py before both deploy migrations

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-3c: Roles in the test database and the role-run proof

**Model:** opus — the only evidence the grant matrix holds; reading a permission failure as test seeding or as a missing production grant is a judgement call.

**Files:**
- Modify: `tests/db/conftest.py` (`db_engine` ~:122-135 gains two calls; `db_committed` teardown ~:149-160; two new helpers above `db_engine`)
- Create: `tests/db/test_role_grants.py`
- Modify (only on evidence from Step 6): `swingbot/core/db/grants.py` (`WRITERS` rows)

**Interfaces:**
- Consumes: `grants.*` (V272-3); `apply_db_roles.apply` (V272-3b); `tests/db/conftest.py::db_engine`, `db_conn`, `db_committed` (`os`, `sa`, `METADATA` already imported there).
- Produces: every test session's `db_engine` database carries `roles.sql` and the matrix, applied as the owner. That is the spec's "test-DB setup" call site; deploy.sh's two sites are V272-3b's. Env `SWINGBOT_TEST_DB_ROLE` (`swingbot_bot` | `swingbot_admin` | `restart_watcher`) makes every `db_engine` checkout `SET ROLE` to it. Later DB tasks (V272-8, V272-26) add their table rows to `test_role_grants.py`'s expectations simply by adding `grants` rows, because the test walks `grants.table_grants`.

**Notes.**
- **Roles are cluster-wide**, shared by every checkout's databases in the one `swing-db` container. `roles.sql` tolerates a concurrent creator, and its conditional `ALTER ROLE` never fires on a clean role. Default privileges, `GRANT CONNECT` and the table grants are per database. CI has no test database, so all of this runs locally only (spec: DB tests are skipped in CI).
- **The role is set on checkout and committed.** The pool's reset-on-return rollback would undo an uncommitted `SET ROLE`. `db_committed`'s teardown `RESET ROLE`s before `TRUNCATE`, which only the owner may run. The next checkout sets the role again.
- **What the env var does not cover:** `store_db` points `config.DATABASE_URL` at the same database through the app's own engine, so those tests still run as the owner. Out of scope here; the admin and bot suites reach the database through `db_engine`.
- **Reading a proof failure.** A `permission denied for table X` reached from production code of the process under test (an admin route, a bot loop, a refresher cycle) is evidence: widen `WRITERS[X]` with a dated comment. Some denials come from a fixture or seeding helper writing a table the process never writes (for example an admin test seeding `alert_posts`). Those are not evidence: leave the row and list the test in the commit message.

- [ ] **Step 1: Write the failing tests**

`tests/db/test_role_grants.py`:

```python
"""V272-3c: the grant matrix on a live Postgres. DB tests: skipped in CI.

Runs against this checkout's test database in the shared swing-db container,
after tests/db/conftest.py applied deploy/db/roles.sql and the matrix as the
owner. Run /replicate-prod-db first (the session rule for DB tasks)."""
import os
import pathlib
import sys

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from swingbot.core.db import grants
from swingbot.core.db.schema import METADATA

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import apply_db_roles  # noqa: E402

ROLES = (*grants.APP_ROLES, grants.WATCHER_ROLE)
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")


@pytest.fixture
def owner(db_engine):
    """The session (owner) user whatever SWINGBOT_TEST_DB_ROLE says, in a
    transaction rolled back after the test."""
    engine = sa.create_engine(db_engine.url.render_as_string(hide_password=False), poolclass=NullPool)
    connection = engine.connect()
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()
        engine.dispose()


def _has(conn, role, table, privilege) -> bool:
    return conn.execute(sa.text("SELECT has_table_privilege(:r, :t, :p)"),
                        {"r": role, "t": f"public.{table}", "p": privilege}).scalar()


def test_the_roles_exist_without_power(owner):
    rows = owner.execute(sa.text(
        "SELECT rolname, rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls "
        "FROM pg_roles WHERE rolname = ANY(:names)"), {"names": list(ROLES)}).all()
    assert dict(rows) == {role: False for role in ROLES}


def test_no_role_owns_a_table_or_may_create(owner):
    owned = owner.execute(sa.text(
        "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = ANY(:names)"),
        {"names": list(ROLES)}).scalar()
    assert owned == 0
    for role in ROLES:
        params = {"r": role}
        assert not owner.execute(sa.text("SELECT has_schema_privilege(:r, 'public', 'CREATE')"), params).scalar()
        assert not owner.execute(
            sa.text("SELECT has_database_privilege(:r, current_database(), 'CREATE')"), params).scalar()


@pytest.mark.parametrize("table", sorted(METADATA.tables))
def test_table_privileges_follow_the_matrix(owner, table):
    decided = dict(grants.table_grants(table))
    for role in ROLES:
        allowed = {p.strip() for p in decided.get(role, "").split(",") if p.strip()}
        assert {p for p in PRIVILEGES if _has(owner, role, table, p)} == allowed, (role, table)
        assert not _has(owner, role, table, "TRUNCATE"), (role, table)


@pytest.mark.parametrize("statement", [
    "ALTER TABLE public.trades ADD COLUMN v272_probe integer",
    "DROP TABLE public.trades",
    "CREATE TABLE public.v272_probe (id integer)",
    "TRUNCATE public.trades",
])
@pytest.mark.parametrize("role", ROLES)
def test_no_role_can_change_the_schema(owner, role, statement):
    owner.exec_driver_sql(f"SET LOCAL ROLE {role}")
    with pytest.raises(sa.exc.ProgrammingError, match="must be owner|permission denied"):
        with owner.begin_nested():
            owner.exec_driver_sql(statement)


def test_default_privileges_cover_a_table_created_later(owner):
    """Proves ALTER DEFAULT PRIVILEGES: SELECT and sequence USAGE only."""
    owner.exec_driver_sql("CREATE TABLE public.v272_probe (id bigserial PRIMARY KEY)")
    for role in grants.APP_ROLES:
        assert _has(owner, role, "v272_probe", "SELECT")
        assert not _has(owner, role, "v272_probe", "INSERT")
        assert owner.execute(sa.text(
            "SELECT has_sequence_privilege(:r, 'public.v272_probe_id_seq', 'USAGE')"), {"r": role}).scalar()
    assert not _has(owner, grants.WATCHER_ROLE, "v272_probe", "SELECT")


def test_roles_sql_and_the_matrix_apply_twice(owner):
    script = grants.ROLES_SQL_PATH.read_text(encoding="utf-8") + "\n" + grants.grants_sql(METADATA.tables)
    for _ in range(2):
        for statement in grants.statements(script):
            owner.exec_driver_sql(statement)
    assert _has(owner, "swingbot_admin", "admin_users", "INSERT")
    assert not _has(owner, "swingbot_bot", "admin_users", "INSERT")


def test_apply_gives_a_configured_role_login_and_the_watcher_no_password(owner):
    url = "postgresql+psycopg://swingbot_admin:v272-test-only@localhost:5432/x"
    assert apply_db_roles.apply(owner, {"DATABASE_URL_ADMIN": url}) == ["swingbot_admin", "restart_watcher"]
    admin = owner.execute(sa.text(
        "SELECT rolcanlogin, rolpassword IS NOT NULL FROM pg_authid WHERE rolname = 'swingbot_admin'")).one()
    watcher = owner.execute(sa.text(
        "SELECT rolcanlogin, rolpassword IS NULL FROM pg_authid WHERE rolname = 'restart_watcher'")).one()
    assert tuple(admin) == (True, True) and tuple(watcher) == (True, True)


def test_the_test_engine_runs_as_the_requested_role(db_conn):
    session_user = db_conn.execute(sa.text("SELECT session_user")).scalar()
    expected = os.getenv("SWINGBOT_TEST_DB_ROLE", "").strip() or session_user
    assert db_conn.execute(sa.text("SELECT current_user")).scalar() == expected
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (shared `swing-db`, port 56789; `.env` credentials, never printed).

Run: `python scripts/dev/testrun.py file tests/db/test_role_grants.py`
Expected: FAIL. `test_the_roles_exist_without_power` finds no rows (roles.sql never ran on this cluster), and the matrix tests find no `SELECT` for the app roles. If every test reports SKIPPED, the database is unreachable: start `swing-db` (`/replicate-prod-db` names the command) and rerun. A skip is not a pass.

- [ ] **Step 3: Apply roles and the matrix in `tests/db/conftest.py`**

Above `def db_engine():`:

```python
def _apply_roles(engine) -> None:
    """v272 A3: roles.sql and the grant matrix on the fresh test schema, as the
    owner, in deploy.sh's order. Roles are cluster-wide and shared by every
    checkout's databases; roles.sql tolerates a concurrent creator."""
    from swingbot.core.db import grants
    script = grants.ROLES_SQL_PATH.read_text(encoding="utf-8") + "\n" + grants.grants_sql(METADATA.tables)
    with engine.begin() as connection:
        for statement in grants.statements(script):
            connection.exec_driver_sql(statement)


def _as_test_role(engine) -> None:
    """SWINGBOT_TEST_DB_ROLE runs every later checkout of `engine` as that role.
    Committed, so the pool's reset-on-return rollback cannot undo it."""
    from swingbot.core.db import grants
    role = os.getenv("SWINGBOT_TEST_DB_ROLE", "").strip()
    if not role:
        return
    if role not in (*grants.APP_ROLES, grants.WATCHER_ROLE):
        raise pytest.UsageError(f"SWINGBOT_TEST_DB_ROLE={role!r} is not a v272 role")
    engine.dispose()  # no pooled connection may keep the owner

    @sa.event.listens_for(engine, "checkout")
    def _set_role(dbapi_connection, _record, _proxy):
        with dbapi_connection.cursor() as cursor:
            cursor.execute(f"SET ROLE {role}")
        dbapi_connection.commit()
```

In `db_engine`, after the trigger loop's `with` block and before `yield engine`:

```python
    _apply_roles(engine)
    _as_test_role(engine)
```

In `db_committed`'s teardown, make the truncation run as the owner:

```python
        if names:
            with connection.begin():
                connection.execute(sa.text("RESET ROLE"))  # TRUNCATE is the owner's
                connection.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
```

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_role_grants.py`
Expected: PASS, with no skips.

Run: `python scripts/dev/testrun.py file tests/db/test_admin_users_repository.py`, then `python scripts/dev/testrun.py file tests/db/test_migrations.py`, then `python scripts/dev/testrun.py file tests/db/test_notify_ddl.py`
Expected: PASS. The owner path is unchanged.

- [ ] **Step 5: Prove the role switch itself**

Run: `SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py file tests/db/test_role_grants.py`
Expected: PASS. `test_the_test_engine_runs_as_the_requested_role` now asserts `current_user == swingbot_admin`; the `owner` fixture tests still run as the owner.

- [ ] **Step 6: The role-run proof (spec A3: "proven by running each suite under its role")**

Run each suite under the role of the process it tests. They are separate runs, one at a time:

```bash
SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py suite admin
SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py suite admin-core
SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py suite admin-security
SWINGBOT_TEST_DB_ROLE=swingbot_admin python scripts/dev/testrun.py suite live-api
SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py suite scanning
SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py suite planning-plans
SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py suite refresher
SWINGBOT_TEST_DB_ROLE=swingbot_bot python scripts/dev/testrun.py suite discord
```

For every failure, read the traceback for `InsufficientPrivilege` / `permission denied for table X`:
- **Production code of that process** made the denied write: add the role to `WRITERS[X]` in `swingbot/core/db/grants.py` with a trailing comment `# proof 2026-12-<dd>: <test id>`. Then rerun `python scripts/dev/testrun.py file tests/db/test_grant_matrix.py` and that failing test file under the same role.
- **A fixture or seeding helper** made it: no matrix change; note `<test id> -> seeding <table>` for the commit message.
- **Any other failure:** check that it also fails without the env var. A failure that does is pre-existing and goes in the commit message; one that does not is a role effect, so classify it again.

Done when every remaining failure under a role is a seeding denial, or one that also fails without the env var.

- [ ] **Step 7: Commit**

```bash
git add tests/db/conftest.py tests/db/test_role_grants.py swingbot/core/db/grants.py
git commit -m "test(v272): roles in the test database, live grant checks and the role-run proof

Proof run: <suite -> verdict, widened rows, seeding-only denials>

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Replace the `Proof run:` line with the Step 6 results before committing. If no `WRITERS` row changed, leave `swingbot/core/db/grants.py` out of `git add`.

