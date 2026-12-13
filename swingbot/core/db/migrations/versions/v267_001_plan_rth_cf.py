"""v267: plan_rth_cf -- the RTH counterfactual arm, one write-once row per plan.

Additive: rollback is this revision's downgrade (drop the table); leaving it
after a code rollback is also safe (older code never reads it). An image-only
rollback to an older image must run `alembic downgrade v266_001` from this image
first.

Revision ID: v267_001
Revises: v266_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v267_001"
down_revision = "v266_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
ROLLBACK_SAFE = "Older code does not read or write plan_rth_cf."
depends_on = None

_TS = sa.TIMESTAMP(timezone=True)


def _standard():
    return [sa.Column("doc", postgresql.JSONB(), nullable=False,
                      server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.create_table("plan_rth_cf",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("plan_id", sa.Text, nullable=False, unique=True),
        sa.Column("rth_cf_filled", sa.Boolean, nullable=False),
        sa.Column("rth_cf_outcome", sa.Text, nullable=False),
        sa.Column("rth_cf_net_r", sa.Float(53), nullable=False),
        sa.Column("terminated_at", _TS, nullable=False),
        sa.Column("replay_version", sa.Text, nullable=False),
        *_standard())


def downgrade() -> None:
    op.drop_table("plan_rth_cf")
