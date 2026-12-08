"""track consumed refresh tokens per login session"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_token_uses",
        sa.Column("token_hash", mysql.BINARY(32), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Index("ix_refresh_token_uses_expires_at", "expires_at"),
    )


def downgrade() -> None:
    op.drop_table("refresh_token_uses")
