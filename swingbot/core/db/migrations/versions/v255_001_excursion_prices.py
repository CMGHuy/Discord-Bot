"""journal_entries.doc.mfe_price / mae_price: backfill once from the stored excursion R

v255 V255-2 (partner ruling 2026-11-29). From v255, mfe_mae.excursion_prices
writes `mfe_price`/`mae_price` beside `mfe_r`/`mae_r` on every new journal
entry and the excursion upgrade pass rewrites them. This revision gives every
older row both keys once, so the trade chart can draw MFE/MAE boxes for
closed trades from before v255 and no reader treats a missing key as anything
(docs/claude/schema-evolution.md: no read-time upcasting).

Priced: a row with neither key whose `mfe_r` or `mae_r` is a JSON number,
joined by trade_id to a trade with an entry and a stop at a non-zero distance.
price = round(entry +/- R x |entry - stop_loss|, 4), + for MFE on a long and
- for MAE on a long, mirrored for anything not `bullish` -- the same entry,
stop and direction rule mfe_mae._inputs measured the R on, and the same
arithmetic as mfe_mae.excursion_prices. A key whose R is not a number gets
JSON null.

Nulled: every row still missing either key gets it as JSON null (no stored R,
no trade, no entry or stop, zero risk). A key already present always wins.

Rows that already carry `mfe_price` (written by v255 code before this ran)
are never re-priced.

The downgrade is a no-op: stripping the keys would also strip the prices v255
code writes after this revision. Older code keeps unknown doc fields
(ROLLBACK_SAFE below).

Revision ID: v255_001
Revises: v259_001
"""
from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

revision = "v255_001"
down_revision = "v259_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
depends_on = None

ROLLBACK_SAFE = (
    "older code never reads the journal doc fields mfe_price and mae_price and "
    "keeps unknown doc fields on read and patch (v116 unknown-field round-trip); "
    "the one loss is that older code re-journaling or upgrading an entry leaves "
    "stale prices beside new R values until v255 code rewrites them"
)

log = logging.getLogger("alembic.runtime.migration")

_SIGN = "(CASE WHEN t.direction = 'bullish' THEN 1 ELSE -1 END)"
_RISK = "abs(t.entry - t.stop_loss)::numeric"


def _price(r_key: str, op_sign: str) -> str:
    """SQL for one price: entry <op> sign x R x risk, null when R is not a number."""
    return (f"CASE WHEN jsonb_typeof(j.doc->'{r_key}') = 'number' "
            f"THEN round(t.entry::numeric {op_sign} {_SIGN} * (j.doc->>'{r_key}')::numeric * {_RISK}, 4) "
            f"END")


_PRICE = sa.text(
    "UPDATE journal_entries AS j "
    "SET doc = j.doc || jsonb_build_object("
    f"'mfe_price', {_price('mfe_r', '+')}, "
    f"'mae_price', {_price('mae_r', '-')}) "
    "FROM trades AS t "
    "WHERE t.trade_id = j.trade_id "
    "AND j.doc->'mfe_price' IS NULL AND j.doc->'mae_price' IS NULL "
    "AND t.entry IS NOT NULL AND t.stop_loss IS NOT NULL AND t.entry <> t.stop_loss "
    "AND (jsonb_typeof(j.doc->'mfe_r') = 'number' OR jsonb_typeof(j.doc->'mae_r') = 'number')")

_NULL = sa.text(
    "UPDATE journal_entries "
    "SET doc = jsonb_build_object('mfe_price', NULL::text, 'mae_price', NULL::text) || doc "
    "WHERE doc->'mfe_price' IS NULL OR doc->'mae_price' IS NULL")


def backfill(conn) -> tuple[int, int]:
    """Price every priceable row, then null the rest; (priced, nulled) row counts."""
    priced = conn.execute(_PRICE).rowcount
    nulled = conn.execute(_NULL).rowcount
    return priced, nulled


def upgrade() -> None:
    priced, nulled = backfill(op.get_bind())
    log.info("v255_001: priced %d journal row(s), nulled %d", priced, nulled)


def downgrade() -> None:
    """No-op by design: see the module docstring and ROLLBACK_SAFE."""
