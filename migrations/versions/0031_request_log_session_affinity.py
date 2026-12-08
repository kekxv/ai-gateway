"""record session affinity outcome on request logs"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "request_logs",
        sa.Column(
            "session_affinity_status",
            sa.Enum(
                "no_affinity_key",
                "lookup_failed",
                "no_binding_or_expired",
                "matched",
                "bound_provider_unavailable",
                name="session_affinity_status",
            ),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("request_logs", "session_affinity_status")
