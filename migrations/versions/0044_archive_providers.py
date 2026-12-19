"""Archive providers referenced by request history."""

import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("providers", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_providers_archived_at", "providers", ["archived_at"])


def downgrade() -> None:
    op.drop_index("ix_providers_archived_at", table_name="providers")
    op.drop_column("providers", "archived_at")
