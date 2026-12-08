"""persist manually disabled discovered model routes"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_routes",
        sa.Column(
            "manually_disabled",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    # Existing disabled discovered routes cannot be distinguished from
    # automatically unavailable routes. Preserve their current disabled state
    # across future syncs as the safer migration behavior.
    op.execute(
        sa.text(
            "UPDATE model_routes SET manually_disabled = 1 "
            "WHERE enabled = 0 AND source = 'discovered'"
        )
    )


def downgrade() -> None:
    op.drop_column("model_routes", "manually_disabled")
