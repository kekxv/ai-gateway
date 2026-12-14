"""allow zero provider cost multiplier

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_providers_cost_multiplier_range", "providers", type_="check")
    op.create_check_constraint(
        "ck_providers_cost_multiplier_range",
        "providers",
        "cost_multiplier >= 0.00 AND cost_multiplier <= 10.00",
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT 1 FROM providers WHERE cost_multiplier < 0.10 LIMIT 1")
    ):
        raise RuntimeError("Set provider cost multipliers to at least 0.10 before downgrading")
    op.drop_constraint("ck_providers_cost_multiplier_range", "providers", type_="check")
    op.create_check_constraint(
        "ck_providers_cost_multiplier_range",
        "providers",
        "cost_multiplier >= 0.10 AND cost_multiplier <= 10.00",
    )
