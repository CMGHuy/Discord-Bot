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
