"""Allow time pricing rules to target a context-length tier."""

import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_time_price_rules",
        sa.Column("max_input_tokens", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("model_time_price_rules", "max_input_tokens")
