"""Issue cards keep how to install and test their repo, for "Work on my computer".

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Filled after the repo's next health refresh; until then the page says check CONTRIBUTING.
    op.add_column("issue_cards", sa.Column("repo_tooling", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("issue_cards", "repo_tooling")
