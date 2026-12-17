"""Repo profiles: what each repo page shows, saved by the worker after a sync.

Revision ID: 0018
Revises: 0017
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repo_profiles",
        sa.Column("full_name", sa.String(200), primary_key=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("html_url", sa.String(500), nullable=True),
        sa.Column("language", sa.String(100), nullable=True),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("forks", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("health", sa.Integer(), nullable=True),
        sa.Column("health_parts", sa.JSON(), nullable=False),
        sa.Column("health_reasons", sa.JSON(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("tooling", sa.JSON(), nullable=False),
        sa.Column("weekly_commits", sa.JSON(), nullable=True),
        sa.Column("health_computed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("repo_profiles")
