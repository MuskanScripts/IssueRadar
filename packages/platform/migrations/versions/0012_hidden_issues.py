"""Issues a user dismissed or snoozed in Explore.

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hidden_issues",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "card_id",
            sa.BigInteger(),
            sa.ForeignKey("issue_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "card_id", name="uq_hidden_issues_user_card"),
    )
    op.create_index("ix_hidden_issues_user_id", "hidden_issues", ["user_id"])


def downgrade() -> None:
    op.drop_table("hidden_issues")
