"""Keep audit references when models or API keys are deleted."""

import sqlalchemy as sa
from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("models", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_models_archived_at", "models", ["archived_at"])
    op.add_column("api_keys", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_api_keys_archived_at", "api_keys", ["archived_at"])


def downgrade() -> None:
    op.drop_index("ix_api_keys_archived_at", table_name="api_keys")
    op.drop_column("api_keys", "archived_at")
    op.drop_index("ix_models_archived_at", table_name="models")
    op.drop_column("models", "archived_at")
