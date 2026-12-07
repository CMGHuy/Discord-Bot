"""v259: revision v259_001 -- intraday_trend_flips and intraday_trend_holds, write-once."""
import pathlib

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db import events, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
PREVIOUS = "v239_001"   # = python -m alembic heads before this revision
FLIPS, HOLDS = "intraday_trend_flips", "intraday_trend_holds"
PROMOTED = {
    FLIPS: ("session_date", "flipped_at", "from_state", "to_state", "spy_close", "vwap",
            "ema_fast", "ema_slow", "computed_at"),
    HOLDS: ("session_date", "held_at", "ticker", "direction", "strategy", "horizon", "reason",
            "mode", "sector", "entry", "stop", "computed_at"),
}
KEYS = {FLIPS: ["session_date", "flipped_at"],
        HOLDS: ["session_date", "ticker", "direction", "strategy", "horizon", "held_at"]}
NULLABLE = {FLIPS: {"vwap"}, HOLDS: {"sector"}}
CHECKS = {
    FLIPS: {"intraday_trend_flips_from_state": "from_state IN ('UP', 'DOWN', 'NEUTRAL')",
            "intraday_trend_flips_to_state": "to_state IN ('UP', 'DOWN', 'NEUTRAL')"},
    HOLDS: {"intraday_trend_holds_reason":
            "reason IN ('intraday_trend_down', 'intraday_trend_up', 'released')",
            "intraday_trend_holds_mode": "mode IN ('shadow', 'on')",
            "intraday_trend_holds_direction": "direction IN ('bullish', 'bearish')"},
}


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_registered_with_reasons_contract_and_no_sse(name):
    table = schema.METADATA.tables[name]
    assert schema.promoted_for(name) == PROMOTED[name]
    assert set(schema.PROMOTION_REASONS[name]) == set(PROMOTED[name])
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[name].values())
    assert schema.contract_violations(table) == []
    assert name not in events.TABLE_CHANNELS


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_key_nullability_and_no_indexes(name):
    table = schema.METADATA.tables[name]
    assert [c.name for c in table.primary_key.columns] == KEYS[name]
    for column in PROMOTED[name]:
        assert table.c[column].nullable is (column in NULLABLE[name]), column
    assert list(table.indexes) == []


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_check_constraints(name):
    table = schema.METADATA.tables[name]
    checks = {c.name: str(c.sqltext) for c in table.constraints
              if isinstance(c, sa.CheckConstraint)}
    assert checks == CHECKS[name]


def test_column_types():
    flips, holds = schema.intraday_trend_flips, schema.intraday_trend_holds
    assert isinstance(flips.c.session_date.type, sa.Date)
    assert isinstance(holds.c.session_date.type, sa.Date)
    for column in (flips.c.flipped_at, flips.c.computed_at, holds.c.held_at, holds.c.computed_at):
        assert isinstance(column.type, sa.TIMESTAMP) and column.type.timezone is True, column.name
    for column in ("spy_close", "vwap", "ema_fast", "ema_slow"):
        assert isinstance(flips.c[column].type, sa.Float), column
    for column in ("entry", "stop"):
        assert isinstance(holds.c[column].type, sa.Float), column
    for column in ("ticker", "direction", "strategy", "horizon", "reason", "mode", "sector"):
        assert isinstance(holds.c[column].type, sa.Text), column


def test_v259_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v259_001")
    assert revision.down_revision == PREVIOUS
    assert revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v259_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_downgrade_drops_both_tables_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert not {FLIPS, HOLDS} & remaining
        assert "market_regime_days" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert {FLIPS, HOLDS} <= set(sa.inspect(connection).get_table_names())


def test_the_database_enforces_the_checks(db_conn):
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            db_conn.execute(sa.text(
                "INSERT INTO intraday_trend_flips (session_date, flipped_at, from_state, to_state, "
                "spy_close, ema_fast, ema_slow, computed_at) VALUES ('2026-11-27', "
                "'2026-11-27T16:15:00+00:00', 'NEUTRAL', 'OFF_HOURS', 1, 1, 1, now())"))
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            db_conn.execute(sa.text(
                "INSERT INTO intraday_trend_holds (session_date, held_at, ticker, direction, "
                "strategy, horizon, reason, mode, entry, stop, computed_at) VALUES ('2026-11-27', "
                "now(), 'AAPL', 'bullish', 'Confluence', '4w', 'intraday_trend_down', 'off', 1, 1, now())"))
