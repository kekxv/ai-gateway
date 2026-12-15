"""Allow a public model to use multiple models from one provider."""

import sqlalchemy as sa
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_model_routes_model_provider", "model_routes", type_="unique")
    op.create_unique_constraint(
        "uq_model_routes_model_provider_model",
        "model_routes",
        ["model_id", "provider_model_id"],
    )


def downgrade() -> None:
    duplicate = op.get_bind().scalar(
        sa.text(
            "SELECT 1 FROM model_routes GROUP BY model_id, provider_id HAVING COUNT(*) > 1 LIMIT 1"
        )
    )
    if duplicate:
        raise RuntimeError(
            "Remove additional provider model routes before downgrading migration 0042"
        )
    op.drop_constraint(
        "uq_model_routes_model_provider_model",
        "model_routes",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_model_routes_model_provider",
        "model_routes",
        ["model_id", "provider_id"],
    )
