"""v255_001: backfill journal_entries.doc.mfe_price / mae_price once, from the
stored excursion R and the trade's entry and stop (the basis mfe_mae used).
Every row ends with both keys present; the downgrade is a deliberate no-op."""
from __future__ import annotations

import importlib.util
import logging
import pathlib
import sys

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from swingbot.core.analytics.mfe_mae import excursion_prices
from swingbot.core.db.repositories.journal import JournalRepository
from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.tracking.performance import _db_record

REPO = pathlib.Path(__file__).resolve().parents[2]
REVISION_FILE = (REPO / "swingbot" / "core" / "db" / "migrations" / "versions"
                 / "v255_001_excursion_prices.py")
PREVIOUS_HEAD = "v259_001"   # `python -m alembic heads` when V255-2 ran

sys.path.insert(0, str(REPO / "scripts" / "ops"))
import rollback_migrations as rm  # noqa: E402


def _load_revision():
    spec = importlib.util.spec_from_file_location("v255_001_excursion_prices", REVISION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIG = _load_revision()


@pytest.fixture
def book(db_conn):
    db_conn.execute(sa.text("DELETE FROM journal_entries"))   # rolled back with the fixture
    db_conn.execute(sa.text("DELETE FROM trades"))
    return db_conn


def _trade(conn, trade_id, *, direction="bullish", entry=100.0, stop_loss=96.0):
    record = {"id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon_key": "2w",
              "direction": direction, "status": "loss",
              "opened_at": "2026-10-14T14:00:00+00:00", "closed_at": "2026-10-14T15:00:00+00:00",
              "entry": entry, "stop_loss": stop_loss, "exit_price": stop_loss}
    TradeRepository().insert(_db_record(record), conn=conn)


def _entry(conn, trade_id, **doc):
    record = {"trade_id": trade_id, "strategy": "RSI", "outcome": "loss",
              "closed_at": "2026-10-14T15:00:00+00:00",
              "created_at": "2026-10-14T15:00:01+00:00",
              "mfe_r": 1.25, "mae_r": 0.5, "exit_efficiency": -0.8,
              "excursion_source": "daily", "tags": [], "note": "", "holding_days": 0.04}
    record.update(doc)
    JournalRepository().upsert(record, conn=conn)


def _row(conn, trade_id):
    return JournalRepository().get(trade_id, conn=conn)


def test_a_long_row_is_priced_from_entry_and_stop(book):
    _trade(book, "L1")                       # entry 100, stop 96: risk 4
    _entry(book, "L1")                       # 1.25R / 0.5R
    assert MIG.backfill(book) == (1, 0)
    row = _row(book, "L1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, 98.0)


def test_a_short_row_is_priced_as_the_mirror(book):
    _trade(book, "S1", direction="bearish", entry=100.0, stop_loss=104.0)
    _entry(book, "S1")
    MIG.backfill(book)
    row = _row(book, "S1")
    assert (row["mfe_price"], row["mae_price"]) == (95.0, 102.0)


def test_the_sql_matches_excursion_prices_on_an_untidy_trade(book):
    _trade(book, "U1", entry=142.37, stop_loss=137.81)
    _entry(book, "U1", mfe_r=1.4123, mae_r=0.3071)
    MIG.backfill(book)
    row = _row(book, "U1")
    want = excursion_prices(142.37, abs(142.37 - 137.81), True, 1.4123, 0.3071)
    assert row["mfe_price"] == pytest.approx(want[0], abs=1e-4)
    assert row["mae_price"] == pytest.approx(want[1], abs=1e-4)


def test_a_zero_r_is_priced_at_the_entry(book):
    _trade(book, "Z1")
    _entry(book, "Z1", mfe_r=0.0, mae_r=0.0)
    MIG.backfill(book)
    row = _row(book, "Z1")
    assert (row["mfe_price"], row["mae_price"]) == (100.0, 100.0)


def test_null_r_gives_explicit_null_prices(book):
    _trade(book, "N1")
    _entry(book, "N1", mfe_r=None, mae_r=None, exit_efficiency=None, excursion_source=None)
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "N1")
    assert "mfe_price" in row and "mae_price" in row
    assert row["mfe_price"] is None and row["mae_price"] is None


def test_one_null_r_prices_the_other_side_only(book):
    _trade(book, "H1")
    _entry(book, "H1", mae_r=None)
    assert MIG.backfill(book) == (1, 0)
    row = _row(book, "H1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, None)


@pytest.mark.parametrize("entry,stop", [(None, 96.0), (100.0, None), (100.0, 100.0)])
def test_an_unpriceable_trade_gives_null_prices(book, entry, stop):
    _trade(book, "X1", entry=entry, stop_loss=stop)
    _entry(book, "X1")
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "X1")
    assert row["mfe_price"] is None and row["mae_price"] is None


def test_a_row_without_its_trade_gives_null_prices(book):
    _entry(book, "ORPHAN")
    assert MIG.backfill(book) == (0, 1)
    assert _row(book, "ORPHAN")["mfe_price"] is None


def test_a_row_written_by_v255_code_is_left_alone(book):
    _trade(book, "W1")
    _entry(book, "W1", mfe_r=0.125, mae_r=1.0, excursion_source="5min",
           mfe_price=100.5, mae_price=96.0)
    assert MIG.backfill(book) == (0, 0)
    row = _row(book, "W1")
    assert (row["mfe_price"], row["mae_price"]) == (100.5, 96.0)


def test_a_half_written_row_keeps_its_value_and_gains_the_missing_key(book):
    _trade(book, "P1")
    _entry(book, "P1", mfe_price=105.0)
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "P1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, None)


def test_the_backfill_touches_no_other_field(book):
    _trade(book, "L1")
    _entry(book, "L1", note="Should have trailed further.", tags=["near_miss_tp"])
    before = _row(book, "L1")
    MIG.backfill(book)
    after = _row(book, "L1")
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed <= {"mfe_price", "mae_price", "updated_at"}
    assert after["note"] == "Should have trailed further." and after["tags"] == ["near_miss_tp"]


def test_the_backfill_is_idempotent_and_an_empty_journal_is_fine(book):
    assert MIG.backfill(book) == (0, 0)
    _trade(book, "L1")
    _entry(book, "L1")
    _entry(book, "N1", mfe_r=None, mae_r=None)
    assert MIG.backfill(book) == (1, 1)
    assert MIG.backfill(book) == (0, 0)


def test_upgrade_logs_the_counts_and_downgrade_leaves_the_prices(book, caplog):
    _trade(book, "L1")
    _entry(book, "L1")
    _entry(book, "N1", mfe_r=None, mae_r=None)
    with Operations.context(MigrationContext.configure(book)):
        with caplog.at_level(logging.INFO, logger="alembic.runtime.migration"):
            MIG.upgrade()
        MIG.downgrade()
    assert _row(book, "L1")["mfe_price"] == 105.0
    assert "v255_001: priced 1 journal row(s), nulled 1" in caplog.text


def test_the_revision_is_rollback_safe_by_its_stated_reason():
    verdict = rm.scan_upgrade(REVISION_FILE.read_text(encoding="utf-8"),
                              revision="v255_001", path=str(REVISION_FILE))
    assert verdict.safe is True
    assert verdict.override is not None and "mfe_price" in verdict.override
    assert "reviewed" not in verdict.override.lower()


def test_v255_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    assert MIG.revision == "v255_001"
    assert scripts.get_revision("v255_001").down_revision == PREVIOUS_HEAD
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v255_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_the_revision_runs_up_down_and_up_again(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, MIG.down_revision)
        upgrade(cfg, "head")
