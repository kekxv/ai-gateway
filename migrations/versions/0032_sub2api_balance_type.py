"""add sub2api provider balance query type

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-09 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("providers") as batch_op:
        batch_op.alter_column(
            "balance_query_type",
            existing_type=sa.Enum(
                "new_api", "deepseek", "openrouter", "custom", name="balance_query_type"
            ),
            type_=sa.Enum(
                "new_api", "sub2api", "deepseek", "openrouter", "custom",
                name="balance_query_type",
            ),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("providers") as batch_op:
        batch_op.alter_column(
            "balance_query_type",
            existing_type=sa.Enum(
                "new_api", "sub2api", "deepseek", "openrouter", "custom",
                name="balance_query_type",
            ),
            type_=sa.Enum(
                "new_api", "deepseek", "openrouter", "custom", name="balance_query_type"
            ),
            existing_nullable=True,
        )
