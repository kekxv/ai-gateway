from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text


def migrate(connection, operation):
    spec = spec_from_file_location(
        "risk_migration", Path("migrations/versions/0039_tool_call_risk.py")
    )
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.op = Operations(MigrationContext.configure(connection))
    getattr(module, operation)()


async def test_risk_migration_preserves_legacy_rows_and_restores_nullable_columns(test_engine):
    async with test_engine.begin() as connection:
        await connection.run_sync(migrate, "downgrade")
        await connection.execute(
            text(
                "INSERT INTO users (email, password_hash, role) "
                "VALUES ('risk-migration@example.test', 'unused', 'user')"
            )
        )
        user_id = await connection.scalar(
            text("SELECT id FROM users WHERE email='risk-migration@example.test'")
        )
        request_id = "b0975a7a-6cce-48b4-b581-6fdc0b74e2ac"
        await connection.execute(
            text(
                "INSERT INTO request_logs (id,user_id,inbound_protocol,transport) "
                "VALUES (:id,:user,'openai','http')"
            ),
            {"id": request_id, "user": user_id},
        )
        try:
            await connection.run_sync(migrate, "upgrade")
            row = (
                await connection.execute(
                    text("SELECT tool_risk_level, tool_risk FROM request_logs WHERE id=:id"),
                    {"id": request_id},
                )
            ).one()
            assert tuple(row) == (None, None)  # Historical rows are unscanned, never labelled safe.
            indexes = await connection.run_sync(lambda c: inspect(c).get_indexes("request_logs"))
            assert any(i["name"] == "ix_request_logs_tool_risk_created_at" for i in indexes)
            await connection.run_sync(migrate, "downgrade")
            assert (
                await connection.scalar(
                    text("SELECT COUNT(*) FROM request_logs WHERE id=:id"), {"id": request_id}
                )
                == 1
            )
        finally:
            await connection.run_sync(migrate, "upgrade")
            await connection.execute(
                text("DELETE FROM request_logs WHERE id=:id"), {"id": request_id}
            )
            await connection.execute(text("DELETE FROM users WHERE id=:id"), {"id": user_id})
