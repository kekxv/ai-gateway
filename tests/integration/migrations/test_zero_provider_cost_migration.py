from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

CONSTRAINT = "ck_providers_cost_multiplier_range"


def run_migration(connection: Connection, operation: str) -> None:
    spec = spec_from_file_location(
        "zero_cost_migration", Path("migrations/versions/0041_zero_provider_cost_multiplier.py")
    )
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    migration.op = Operations(MigrationContext.configure(connection))
    getattr(migration, operation)()


async def test_zero_cost_migration_enforces_range_and_preserves_data_on_downgrade(
    test_engine: AsyncEngine,
) -> None:
    async with test_engine.begin() as connection:
        checks = await connection.run_sync(
            lambda sync: inspect(sync).get_check_constraints("providers")
        )
        original = next((item["sqltext"] for item in checks if item["name"] == CONSTRAINT), None)
        if original is not None:
            await connection.execute(text(f"ALTER TABLE providers DROP CHECK {CONSTRAINT}"))
        await connection.execute(
            text(
                f"ALTER TABLE providers ADD CONSTRAINT {CONSTRAINT} CHECK "
                "(cost_multiplier >= 0.10 AND cost_multiplier <= 10.00)"
            )
        )
        try:
            await connection.run_sync(run_migration, "upgrade")
            await connection.execute(
                text(
                    "INSERT INTO providers (name, credential_encrypted, cost_multiplier) "
                    "VALUES ('zero-cost-migration', '', 0)"
                )
            )
            update = text(
                "UPDATE providers SET cost_multiplier = :value WHERE name = 'zero-cost-migration'"
            )
            for invalid in ("-0.01", "10.01"):
                with pytest.raises(DBAPIError, match=CONSTRAINT):
                    await connection.execute(update, {"value": invalid})

            with pytest.raises(RuntimeError, match="before downgrading"):
                await connection.run_sync(run_migration, "downgrade")
            assert (
                await connection.scalar(
                    text("SELECT cost_multiplier FROM providers WHERE name = 'zero-cost-migration'")
                )
                == 0
            )
            with pytest.raises(DBAPIError, match=CONSTRAINT):
                await connection.execute(update, {"value": "-0.01"})

            await connection.execute(update, {"value": "0.10"})
            await connection.run_sync(run_migration, "downgrade")
            with pytest.raises(DBAPIError, match=CONSTRAINT):
                await connection.execute(update, {"value": "0"})
        finally:
            await connection.execute(
                text("DELETE FROM providers WHERE name = 'zero-cost-migration'")
            )
            await connection.execute(text(f"ALTER TABLE providers DROP CHECK {CONSTRAINT}"))
            if original is not None:
                await connection.execute(
                    text(f"ALTER TABLE providers ADD CONSTRAINT {CONSTRAINT} CHECK ({original})")
                )
