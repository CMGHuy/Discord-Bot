"""v259: intraday_trend_flips and intraday_trend_holds -- the intraday trend gate's records.

Additive: rollback is this revision's downgrade (drop both tables); leaving them
after a code rollback is also safe (older code never reads them). An image-only
rollback to an older image must run `alembic downgrade v239_001` from this image
first (docs/deploy/DEPLOY_HETZNER.md § v259).

Revision ID: v259_001
Revises: v239_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v259_001"
down_revision = "v239_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
ROLLBACK_SAFE = "Older code does not read or write intraday_trend_flips or intraday_trend_holds."
depends_on = None

_TS = sa.TIMESTAMP(timezone=True)
_STATES = "('UP', 'DOWN', 'NEUTRAL')"


def _standard():
    return [sa.Column("doc", postgresql.JSONB(), nullable=False,
                      server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.create_table("intraday_trend_flips",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("flipped_at", _TS, primary_key=True),
        sa.Column("from_state", sa.Text, nullable=False),
        sa.Column("to_state", sa.Text, nullable=False),
        sa.Column("spy_close", sa.Float(53), nullable=False),
        sa.Column("vwap", sa.Float(53)),
        sa.Column("ema_fast", sa.Float(53), nullable=False),
        sa.Column("ema_slow", sa.Float(53), nullable=False),
        sa.Column("computed_at", _TS, nullable=False),
        *_standard(),
        sa.CheckConstraint(f"from_state IN {_STATES}", name="intraday_trend_flips_from_state"),
        sa.CheckConstraint(f"to_state IN {_STATES}", name="intraday_trend_flips_to_state"))
    op.create_table("intraday_trend_holds",
        sa.Column("session_date", sa.Date, nullable=False),
        sa.Column("held_at", _TS, nullable=False),
        sa.Column("ticker", sa.Text, nullable=False),
        sa.Column("direction", sa.Text, nullable=False),
        sa.Column("strategy", sa.Text, nullable=False),
        sa.Column("horizon", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("sector", sa.Text),
        sa.Column("entry", sa.Float(53), nullable=False),
        sa.Column("stop", sa.Float(53), nullable=False),
        sa.Column("computed_at", _TS, nullable=False),
        *_standard(),
        sa.PrimaryKeyConstraint("session_date", "ticker", "direction", "strategy", "horizon",
                                "held_at", name="intraday_trend_holds_pkey"),
        sa.CheckConstraint("reason IN ('intraday_trend_down', 'intraday_trend_up', 'released')",
                           name="intraday_trend_holds_reason"),
        sa.CheckConstraint("mode IN ('shadow', 'on')", name="intraday_trend_holds_mode"),
        sa.CheckConstraint("direction IN ('bullish', 'bearish')",
                           name="intraday_trend_holds_direction"))


def downgrade() -> None:
    op.drop_table("intraday_trend_holds")
    op.drop_table("intraday_trend_flips")
