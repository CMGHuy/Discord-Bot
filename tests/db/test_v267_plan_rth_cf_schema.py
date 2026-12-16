"""v267: revision v267_001 -- plan_rth_cf, one write-once RTH counterfactual row per plan."""
import pathlib

import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db import events, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
NAME = "plan_rth_cf"
PREVIOUS = "v266_001"   # = python -m alembic heads before this revision
PROMOTED = ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r", "terminated_at",
            "replay_version")


def test_registered_with_reasons_contract_and_no_sse():
    table = schema.METADATA.tables[NAME]
    assert schema.promoted_for(NAME) == PROMOTED
    assert set(schema.PROMOTION_REASONS[NAME]) == set(PROMOTED)
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[NAME].values())
    assert schema.contract_violations(table) == []
    assert NAME not in events.TABLE_CHANNELS


def test_columns_all_not_null_and_plan_id_unique():
    t = schema.plan_rth_cf
    assert [c.name for c in t.primary_key.columns] == ["id"]
    assert isinstance(t.c.id.type, sa.BigInteger)
    for name in PROMOTED:
        assert t.c[name].nullable is False, name
    assert t.c.plan_id.unique is True and isinstance(t.c.plan_id.type, sa.Text)
    assert isinstance(t.c.rth_cf_filled.type, sa.Boolean)
    assert isinstance(t.c.rth_cf_net_r.type, sa.Float) and t.c.rth_cf_net_r.type.precision == 53
    assert t.c.terminated_at.type.timezone is True
    assert list(t.indexes) == []


def test_v267_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v267_001")
    assert revision.down_revision == PREVIOUS
    assert "plan_rth_cf" in revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v267_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_downgrade_drops_the_table_and_upgrade_restores_it(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert NAME not in remaining and "market_regime_days" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert NAME in set(sa.inspect(connection).get_table_names())
