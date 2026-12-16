"""v275: credit_profile and credit_cv -- the Credit page's profile and CV, one row each.

Additive tables, deliberately WITHOUT ROLLBACK_SAFE (spec v274 "Brief-time
corrections"); there is nothing to override, since create_table scans safe and
the code-only `/rollback` leaves both tables in place for older code to ignore.
The downgrade itself drops the partner's profile and CV bytes, so pg_dump both
tables before any `alembic downgrade`. The procedure is DEPLOY_HETZNER.md
"Rolling back past v275": pg_dump both tables, `alembic downgrade v267_001`
from this image, then deploy the older image.

No grants: v275 ships ahead of v272 (spec v274 B6, reorder branch). v272
adds both tables to its grant matrix (swingbot_admin only) when it lands.

Revision ID: v275_001
Revises: v267_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v275_001"
down_revision = "v267_001"  # = python -m alembic heads on main when implemented (2026-12-16)
branch_labels = None
depends_on = None

TABLES = ("credit_profile", "credit_cv")
_TS = sa.TIMESTAMP(timezone=True)


def _standard() -> list[sa.Column]:
    return [
        sa.Column("doc", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table("credit_profile",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        *_standard(),
        sa.CheckConstraint("id = 1", name="credit_profile_single_row"))
    op.create_table("credit_cv",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        *_standard(),
        sa.CheckConstraint("id = 1", name="credit_cv_single_row"))


def downgrade() -> None:
    op.drop_table("credit_cv")
    op.drop_table("credit_profile")
