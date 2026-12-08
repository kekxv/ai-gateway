"""add Responses WebSocket URLs and cache write lifetime pricing"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels = None
depends_on = None

_PRICE_TABLES = ("models", "model_price_tiers", "model_time_price_rules")


def upgrade() -> None:
    op.add_column(
        "provider_protocols",
        sa.Column("responses_websocket_url", sa.String(2048), nullable=True),
    )
    for table in _PRICE_TABLES:
        for lifetime in ("30m", "12h"):
            op.add_column(
                table,
                sa.Column(f"cache_write_{lifetime}_price_per_million", sa.Numeric(20, 8)),
            )
    for lifetime in ("30m", "12h"):
        op.add_column(
            "request_logs",
            sa.Column(
                f"cache_write_tokens_{lifetime}",
                sa.Integer(),
                server_default=sa.text("0"),
                nullable=False,
            ),
        )


def downgrade() -> None:
    for lifetime in ("12h", "30m"):
        op.drop_column("request_logs", f"cache_write_tokens_{lifetime}")
    for table in reversed(_PRICE_TABLES):
        for lifetime in ("12h", "30m"):
            op.drop_column(table, f"cache_write_{lifetime}_price_per_million")
    op.drop_column("provider_protocols", "responses_websocket_url")
