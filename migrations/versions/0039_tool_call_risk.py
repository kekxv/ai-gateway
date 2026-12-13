"""Store advisory tool-call risk findings independently of retained payloads."""

import sqlalchemy as sa
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("request_logs", sa.Column("tool_risk_level", sa.String(16), nullable=True))
    op.add_column("request_logs", sa.Column("tool_risk", sa.JSON(), nullable=True))
    op.create_index(
        "ix_request_logs_tool_risk_created_at", "request_logs", ["tool_risk_level", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_request_logs_tool_risk_created_at", table_name="request_logs")
    op.drop_column("request_logs", "tool_risk")
    op.drop_column("request_logs", "tool_risk_level")
