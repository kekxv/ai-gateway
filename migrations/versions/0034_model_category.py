"""Add a catalog category to public models.

Revision ID: 0034
Revises: 0033
"""

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "models",
        sa.Column("category", sa.String(64), nullable=False, server_default="custom"),
    )


def downgrade() -> None:
    op.drop_column("models", "category")
