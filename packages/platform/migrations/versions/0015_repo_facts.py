"""Issue cards keep the numbers behind repo health, for the issue page's Facts.

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Filled by the next card rebuild; until then the page says the facts are not known yet.
    op.add_column("issue_cards", sa.Column("repo_facts", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("issue_cards", "repo_facts")
