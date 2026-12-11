"""Separate provider-owned model configuration from public models.

Revision ID: 0033
Revises: 0032
"""

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_models",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column(
            "provider_id",
            sa.Integer(),
            sa.ForeignKey("providers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("upstream_name", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column(
            "pricing_unit",
            sa.Enum("money", "points", name="provider_model_pricing_unit"),
            nullable=False,
            server_default="money",
        ),
        sa.Column("model_types", sa.JSON(), nullable=True),
        sa.Column("pi_context_window", sa.Integer(), nullable=True),
        sa.Column("pi_max_tokens", sa.Integer(), nullable=True),
        sa.Column("pi_reasoning", sa.Boolean(), nullable=True),
        *(
            sa.Column(name, sa.Numeric(20, 8), nullable=True)
            for name in (
                "input_price_per_million",
                "output_price_per_million",
                "cache_read_price_per_million",
                "cache_write_price_per_million",
                "cache_write_30m_price_per_million",
                "cache_write_12h_price_per_million",
            )
        ),
        sa.UniqueConstraint(
            "provider_id", "upstream_name", name="uq_provider_models_provider_name"
        ),
    )
    op.create_index("ix_provider_models_provider", "provider_models", ["provider_id"])
    op.add_column("model_routes", sa.Column("provider_model_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_model_routes_provider_model",
        "model_routes",
        "provider_models",
        ["provider_model_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        sa.text(
            "INSERT INTO provider_models (provider_id, upstream_name) "
            "SELECT DISTINCT provider_id, upstream_model FROM model_routes"
        )
    )
    op.execute(
        sa.text(
            "UPDATE model_routes r JOIN provider_models p "
            "ON p.provider_id = r.provider_id AND p.upstream_name = r.upstream_model "
            "SET r.provider_model_id = p.id"
        )
    )


def downgrade() -> None:
    op.drop_constraint("fk_model_routes_provider_model", "model_routes", type_="foreignkey")
    op.drop_column("model_routes", "provider_model_id")
    op.drop_index("ix_provider_models_provider", table_name="provider_models")
    op.drop_table("provider_models")
