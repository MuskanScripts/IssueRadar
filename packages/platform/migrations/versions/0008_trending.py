"""Global Trending: repos found on GitHub, their star history and the rankings.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

ts = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "trending_repos",
        sa.Column("github_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("node_id", sa.String(100), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("language", sa.String(100)),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("forks", sa.Integer(), nullable=False),
        sa.Column("open_issues", sa.Integer(), nullable=False),
        sa.Column("good_first_issues", sa.Integer()),
        sa.Column("help_wanted", sa.Integer()),
        sa.Column("commits_week", sa.Integer()),
        sa.Column("html_url", sa.String(500)),
        sa.Column("avatar_url", sa.String(500)),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("fork", sa.Boolean(), nullable=False),
        sa.Column("repo_created_at", ts),
        sa.Column("pushed_at", ts),
        sa.Column("first_seen_at", ts, nullable=False),
        sa.Column("last_found_at", ts, nullable=False),
        sa.Column("refreshed_at", ts),
    )
    op.create_index("ix_trending_repos_full_name", "trending_repos", ["full_name"])
    op.create_table(
        "trending_hourly",
        sa.Column("github_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("taken_at", ts, primary_key=True),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("forks", sa.Integer(), nullable=False),
    )
    op.create_table(
        "trending_daily",
        sa.Column("github_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("forks", sa.Integer(), nullable=False),
    )
    op.create_table(
        "trending_ranks",
        sa.Column("window", sa.String(10), primary_key=True),
        sa.Column("language", sa.String(100), primary_key=True),
        sa.Column("rank", sa.Integer(), primary_key=True),
        sa.Column("github_id", sa.BigInteger(), nullable=False),
        sa.Column("stars_gained", sa.Integer(), nullable=False),
        sa.Column("forks_gained", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("since", ts, nullable=False),
        sa.Column("computed_at", ts, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("trending_ranks")
    op.drop_table("trending_daily")
    op.drop_table("trending_hourly")
    op.drop_index("ix_trending_repos_full_name", table_name="trending_repos")
    op.drop_table("trending_repos")
