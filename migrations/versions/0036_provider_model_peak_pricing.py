"""Add provider model peak/off-peak pricing and model multiplier.

Revision ID: 0036
Revises: 0035
"""

import sqlalchemy as sa
from alembic import op

revision = "0036"
down_revision = "0035"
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
    op.add_column(
        "provider_models",
        sa.Column(
            "pricing_multiplier",
            sa.Numeric(4, 2),
            nullable=False,
            server_default=sa.text("1.00"),
        ),
    )
    for period in ("peak", "off_peak"):
        for field in _PRICE_FIELDS:
            op.add_column(
                "provider_models",
                sa.Column(f"{period}_{field}", sa.Numeric(20, 8), nullable=True),
            )


def downgrade() -> None:
    for period in ("peak", "off_peak"):
        for field in _PRICE_FIELDS:
            op.drop_column("provider_models", f"{period}_{field}")
    op.drop_column("provider_models", "pricing_multiplier")
