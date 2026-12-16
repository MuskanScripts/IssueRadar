"""The theme each user picked: light or dark. Empty follows their system.

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("profiles", sa.Column("theme", sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "theme")
