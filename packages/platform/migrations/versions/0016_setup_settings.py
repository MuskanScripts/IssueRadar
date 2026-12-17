"""The one-time setup form: commit identity, computer and Start working defaults.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "setup_settings",
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("commit_name", sa.String(100), nullable=False),
        sa.Column("commit_email", sa.String(254), nullable=False),
        sa.Column("system", sa.String(10), nullable=False),
        sa.Column("clone_method", sa.String(10), nullable=False),
        sa.Column("projects_folder", sa.String(300), nullable=False),
        sa.Column("editor", sa.String(20), nullable=False),
        sa.Column("start_default", sa.String(10), nullable=False),
        sa.Column("branch_pattern", sa.String(100), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("setup_settings")
