"""Full-text search indexes for issues, repos and people (PostgreSQL only).

Each index is built on the same expression as ISSUE_DOCUMENT, REPO_DOCUMENT and
PERSON_DOCUMENT in firstpr_platform.db, so the search queries can use it.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

INDEXES = {
    "ix_issue_cards_search": (
        "issue_cards",
        "to_tsvector('simple', (title || ' ') || translate(repo_full_name, '/-_.', '    '))",
    ),
    "ix_issue_cards_repo_search": (
        "issue_cards",
        "to_tsvector('simple', (translate(repo_full_name, '/-_.', '    ') || ' ')"
        " || coalesce(repo_description, ''))",
    ),
    "ix_users_search": (
        "users",
        "to_tsvector('simple', (translate(handle, '/-_.', '    ') || ' ') || coalesce(name, ''))",
    ),
}


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    for name, (table, expression) in INDEXES.items():
        op.execute(f"CREATE INDEX {name} ON {table} USING gin ({expression})")


def downgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    for name in reversed(INDEXES):
        op.execute(f"DROP INDEX {name}")
