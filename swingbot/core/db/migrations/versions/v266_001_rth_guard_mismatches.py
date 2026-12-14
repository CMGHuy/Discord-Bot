"""refresher_heartbeat.rth_guard_mismatches / rth_guard_unexplained: the RTH guard's counters

v266 V266-11. The write-path RTH guard (V266-12) counts, on the refresher's
one heartbeat row and from whichever container writes daily bars, the daily
bars it held (rth_guard_mismatches) and the daily bars with a field it could
not explain (rth_guard_unexplained). Both are cumulative since this revision:
the refresher's beat() upsert names neither column, so it never resets them.

Additive: older code never reads the columns, and its heartbeat upsert leaves
them to the server default. Rollback is this revision's downgrade (drop both
columns); leaving them after a code rollback is also safe.

Revision ID: v266_001
Revises: v255_001
"""
import sqlalchemy as sa
from alembic import op

revision = "v266_001"
down_revision = "v255_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
depends_on = None
ROLLBACK_SAFE = ("Older code does not read rth_guard_mismatches or rth_guard_unexplained; "
                 "its heartbeat upsert leaves both to the server default 0.")

COLUMNS = ("rth_guard_mismatches", "rth_guard_unexplained")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("refresher_heartbeat",
                      sa.Column(name, sa.Integer, nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("refresher_heartbeat", name)
