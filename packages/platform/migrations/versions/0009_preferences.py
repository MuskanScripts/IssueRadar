"""Per-user weights and filters, and the trending score's parts.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

PARTS = ("stars_part", "forks_part", "commits_part", "good_issues_part")


def upgrade() -> None:
    op.add_column(
        "profiles", sa.Column("prefs", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
    )
    for name in PARTS:
        op.add_column(
            "trending_ranks",
            sa.Column(name, sa.Float(), nullable=False, server_default=sa.text("0")),
        )


def downgrade() -> None:
    for name in reversed(PARTS):
        op.drop_column("trending_ranks", name)
    op.drop_column("profiles", "prefs")
