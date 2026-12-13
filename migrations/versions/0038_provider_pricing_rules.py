"""Add provider pricing schedules, context tiers and additional billing units."""

import sqlalchemy as sa
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

_PRICE_FIELDS = (
    "long_context_peak_input_price_per_million",
    "long_context_peak_output_price_per_million",
    "long_context_peak_cache_read_price_per_million",
    "long_context_peak_cache_write_price_per_million",
    "long_context_peak_cache_write_30m_price_per_million",
    "long_context_peak_cache_write_12h_price_per_million",
    "long_context_off_peak_input_price_per_million",
    "long_context_off_peak_output_price_per_million",
    "long_context_off_peak_cache_read_price_per_million",
    "long_context_off_peak_cache_write_price_per_million",
    "long_context_off_peak_cache_write_30m_price_per_million",
    "long_context_off_peak_cache_write_12h_price_per_million",
)


def upgrade() -> None:
    for name in _PRICE_FIELDS:
        op.add_column("provider_models", sa.Column(name, sa.Numeric(20, 8), nullable=True))
    for name in ("short_context_max_tokens", "peak_start_hour", "peak_end_hour"):
        op.add_column("provider_models", sa.Column(name, sa.Integer(), nullable=True))
    op.add_column(
        "provider_models",
        sa.Column(
            "pricing_timezone", sa.String(64), nullable=False, server_default="Asia/Shanghai"
        ),
    )
    op.add_column("provider_models", sa.Column("additional_rates", sa.JSON(), nullable=True))


def downgrade() -> None:
    for name in (
        "additional_rates",
        "pricing_timezone",
        "peak_end_hour",
        "peak_start_hour",
        "short_context_max_tokens",
        *reversed(_PRICE_FIELDS),
    ):
        op.drop_column("provider_models", name)
