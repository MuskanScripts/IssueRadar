"""Three daily picks: each hold says which slot it fills.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Holds made before this were the one daily pick, which is now the best match.
    op.add_column(
        "issue_reservations",
        sa.Column("slot", sa.String(20), nullable=False, server_default="best"),
    )


def downgrade() -> None:
    op.drop_column("issue_reservations", "slot")
