"""Add provider model long-context pricing.

Revision ID: 0037
Revises: 0036
"""

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

_PRICE_FIELDS = (
    "input_price_per_million",
    "output_price_per_million",
    "cache_read_price_per_million",
    "cache_write_price_per_million",
    "cache_write_30m_price_per_million",
    "cache_write_12h_price_per_million",
)


def upgrade() -> None:
    for field in _PRICE_FIELDS:
        op.add_column(
            "provider_models",
            sa.Column(f"long_context_{field}", sa.Numeric(20, 8), nullable=True),
        )


def downgrade() -> None:
    for field in reversed(_PRICE_FIELDS):
        op.drop_column("provider_models", f"long_context_{field}")
