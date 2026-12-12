import asyncio
import logging.config
from datetime import datetime, timedelta
from decimal import Decimal
from functools import partial

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_gateway.db.base import Base
from ai_gateway.db.test_safety import clean_test_database
from ai_gateway.main import REQUIRED_MIGRATION_HEAD


def _upgrade(revision: str) -> None:
    command.upgrade(Config("alembic.ini"), revision)


def _downgrade(revision: str) -> None:
    command.downgrade(Config("alembic.ini"), revision)


@pytest_asyncio.fixture(autouse=True)
async def restore_current_schema(test_engine: AsyncEngine, monkeypatch):
    monkeypatch.setattr(
        logging.config,
        "fileConfig",
        partial(logging.config.fileConfig, disable_existing_loggers=False),
    )
    yield
    async with test_engine.begin() as connection:
        await connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        tables = (await connection.execute(text("SHOW TABLES"))).scalars().all()
        for name in tables:
            await connection.execute(text(f"DROP TABLE `{name}`"))
        await connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        await connection.run_sync(Base.metadata.create_all)
        await connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        )
        await connection.execute(
            text("INSERT INTO alembic_version VALUES (:head)"), {"head": REQUIRED_MIGRATION_HEAD}
        )


async def test_0035_enabling_an_alias_target_does_not_activate_its_old_aliases(
    test_engine: AsyncEngine,
    monkeypatch,
) -> None:
    await clean_test_database(test_engine)
    monkeypatch.setenv(
        "GATEWAY_DATABASE_URL", test_engine.url.render_as_string(hide_password=False)
    )
    await asyncio.to_thread(_upgrade, "0034")
    async with test_engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO models (id, canonical_name, display_name, enabled) VALUES "
                "(1, 'source', 'Source', 1), (2, 'middle', 'Middle', 0), "
                "(3, 'target', 'Target', 1)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO model_aliases (model_id, alias, enabled) VALUES "
                "(1, 'middle', 1), (2, 'target', 1)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO providers (id, name, credential_encrypted) VALUES (1, 'provider', '')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO model_routes (model_id, provider_id, upstream_model) "
                "VALUES (2, 1, 'disabled-source-upstream')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash) VALUES (1, 'chain@example.test', '')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO api_keys (id, user_id, name, key_prefix, key_hash, scope) "
                "VALUES (1, 1, 'restricted', 'chain', UNHEX(REPEAT('04', 32)), 'models')"
            )
        )
        await connection.execute(
            text("INSERT INTO api_key_models (api_key_id, model_id) VALUES (1, 2)")
        )

    await asyncio.to_thread(_upgrade, "0035")
    async with test_engine.connect() as connection:
        assert await connection.scalar(text("SELECT enabled FROM models WHERE id = 2")) == 1
        route = (
            await connection.execute(
                text("SELECT enabled, manually_disabled FROM model_routes WHERE model_id = 3")
            )
        ).one()
        assert (route.enabled, route.manually_disabled) == (0, 1)
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM api_key_models WHERE api_key_id = 1 AND model_id = 3")
            )
            == 0
        )


async def test_0035_alias_upgrade_and_downgrade_round_trip(
    test_engine: AsyncEngine,
    monkeypatch,
) -> None:
    await clean_test_database(test_engine)
    monkeypatch.setenv(
        "GATEWAY_DATABASE_URL",
        test_engine.url.render_as_string(hide_password=False),
    )
    await asyncio.to_thread(_upgrade, "0034")

    async with test_engine.connect() as connection:
        await connection.begin()
        await connection.execute(
            text(
                "INSERT INTO models (canonical_name, display_name, input_price_per_million, "
                "output_price_per_million, cache_read_price_per_million, "
                "cache_write_price_per_million, cache_write_30m_price_per_million, "
                "cache_write_12h_price_per_million) VALUES "
                "('alias-0035-parent-a', 'Parent A', 0, 1.25, 0, 2.5, NULL, NULL), "
                "('alias-0035-parent-b', 'Parent B', 3, 4, 5, 6, 7, 8), "
                "('shared-chat', 'Existing shared target', 9, 10, 11, 12, 13, 14)"
            )
        )
        await connection.execute(
            text("UPDATE models SET enabled = 0 WHERE canonical_name = 'shared-chat'")
        )
        model_rows = (
            await connection.execute(
                text(
                    "SELECT id, canonical_name FROM models WHERE canonical_name IN "
                    "('alias-0035-parent-a', 'alias-0035-parent-b', 'shared-chat')"
                )
            )
        ).all()
        model_ids = {name: model_id for model_id, name in model_rows}
        parent_a = model_ids["alias-0035-parent-a"]
        parent_b = model_ids["alias-0035-parent-b"]
        target_existing = model_ids["shared-chat"]

        await connection.execute(
            text(
                "INSERT INTO providers (name, credential_encrypted) "
                "VALUES ('alias-0035-provider-a', ''), ('alias-0035-provider-b', '')"
            )
        )
        provider_rows = (
            await connection.execute(
                text("SELECT id, name FROM providers WHERE name LIKE 'alias-0035-provider-%'")
            )
        ).all()
        providers = {name: provider_id for provider_id, name in provider_rows}
        provider_a = providers["alias-0035-provider-a"]
        provider_b = providers["alias-0035-provider-b"]

        await connection.execute(
            text(
                "INSERT INTO model_aliases (model_id, alias, enabled) VALUES "
                "(:parent_a, 'Shared-Chat', 0), (:parent_b, 'shared-chat', 1), "
                "(:parent_a, 'Standalone-0035', 1), (:parent_b, 'standalone-0035', 0), "
                "(:parent_a, 'alias-0035-parent-a', 0)"
            ),
            {"parent_a": parent_a, "parent_b": parent_b},
        )
        await connection.execute(
            text(
                "INSERT INTO model_price_tiers (model_id, max_input_tokens, "
                "input_price_per_million, output_price_per_million, "
                "cache_read_price_per_million, cache_write_price_per_million, "
                "cache_write_30m_price_per_million, cache_write_12h_price_per_million) "
                "VALUES (:parent, 1000, 0, 0.25, 0, 0.5, NULL, NULL)"
            ),
            {"parent": parent_a},
        )
        await connection.execute(
            text(
                "INSERT INTO model_time_price_rules (model_id, weekdays, start_time, end_time, "
                "input_price_per_million, output_price_per_million, cache_read_price_per_million, "
                "cache_write_price_per_million, cache_write_30m_price_per_million, "
                "cache_write_12h_price_per_million) "
                "VALUES (:parent, 127, '00:00:00', '23:59:59', 0, 0.75, 0, 1.5, NULL, NULL)"
            ),
            {"parent": parent_a},
        )

        await connection.execute(
            text(
                "INSERT INTO model_routes (model_id, provider_id, upstream_model, weight, "
                "enabled, manually_disabled, source, runtime_state, consecutive_failures, "
                "disabled_until, last_error_code, last_error_at) VALUES "
                "(:parent_a, :provider_a, 'parent-a-shared', 17, 0, 1, 'discovered', 'open', "
                "4, '2030-01-02 03:04:05', 'upstream_error', '2030-01-01 02:03:04'), "
                "(:parent_b, :provider_a, 'parent-b-shared', 19, 1, 0, 'manual', 'closed', "
                "0, NULL, NULL, NULL), "
                "(:target, :provider_a, 'existing-target-route', 23, 1, 0, 'manual', 'closed', "
                "0, NULL, NULL, NULL), "
                "(:parent_a, :provider_b, 'parent-a-only', 31, 1, 0, 'manual', 'half_open', "
                "2, NULL, 'timeout', '2030-02-03 04:05:06')"
            ),
            {
                "parent_a": parent_a,
                "parent_b": parent_b,
                "target": target_existing,
                "provider_a": provider_a,
                "provider_b": provider_b,
            },
        )
        route_ids = (
            await connection.execute(
                text(
                    "SELECT id, model_id, provider_id FROM model_routes "
                    "WHERE model_id IN (:parent_a, :parent_b, :target)"
                ),
                {"parent_a": parent_a, "parent_b": parent_b, "target": target_existing},
            )
        ).all()
        original_routes = {
            (model_id, provider_id): route_id for route_id, model_id, provider_id in route_ids
        }

        await connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES ('alias-0035@example.test', 'unused')"
            )
        )
        user_id = await connection.scalar(
            text("SELECT id FROM users WHERE email = 'alias-0035@example.test'")
        )
        await connection.execute(
            text(
                "INSERT INTO api_keys (user_id, name, key_prefix, key_hash) "
                "VALUES (:user_id, 'alias migration key', 'alias0035', "
                "UNHEX(REPEAT('01', 32)))"
            ),
            {"user_id": user_id},
        )
        key_id = await connection.scalar(
            text("SELECT id FROM api_keys WHERE name = 'alias migration key'")
        )
        await connection.execute(
            text("INSERT INTO api_key_models (api_key_id, model_id) VALUES (:key, :model)"),
            [{"key": key_id, "model": parent_a}, {"key": key_id, "model": parent_b}],
        )

        await connection.execute(
            text(
                "INSERT INTO api_keys (user_id, name, key_prefix, key_hash, scope) "
                "VALUES (:user_id, 'restricted migration key', 'restricted', "
                "UNHEX(REPEAT('02', 32)), 'models')"
            ),
            {"user_id": user_id},
        )
        restricted_key_id = await connection.scalar(
            text("SELECT id FROM api_keys WHERE name = 'restricted migration key'")
        )
        await connection.execute(
            text("INSERT INTO api_key_models (api_key_id, model_id) VALUES (:key, :model)"),
            {"key": restricted_key_id, "model": parent_b},
        )
        await connection.execute(
            text(
                "INSERT INTO api_keys (user_id, name, key_prefix, key_hash, scope) "
                "VALUES (:user_id, 'existing canonical key', 'existing', "
                "UNHEX(REPEAT('03', 32)), 'models')"
            ),
            {"user_id": user_id},
        )
        existing_key_id = await connection.scalar(
            text("SELECT id FROM api_keys WHERE name = 'existing canonical key'")
        )
        await connection.execute(
            text("INSERT INTO api_key_models (api_key_id, model_id) VALUES (:key, :model)"),
            {"key": existing_key_id, "model": target_existing},
        )
        affinity_hash = b"a" * 32
        affinity_expiry = datetime(2030, 1, 1, 0, 0, 0) + timedelta(days=1)
        await connection.execute(
            text(
                "INSERT INTO session_route_affinities "
                "(api_key_id, affinity_hash, provider_id, expires_at, updated_at) "
                "VALUES (:key, :hash, :provider, :expires, :updated)"
            ),
            {
                "key": key_id,
                "hash": affinity_hash,
                "provider": provider_a,
                "expires": affinity_expiry,
                "updated": datetime(2030, 1, 1),
            },
        )

        await connection.commit()

        await asyncio.to_thread(_upgrade, "head")
        await connection.begin()

        standalone = (
            await connection.execute(
                text(
                    "SELECT id, enabled, input_price_per_million, output_price_per_million, "
                    "cache_read_price_per_million, cache_write_price_per_million, "
                    "cache_write_30m_price_per_million, cache_write_12h_price_per_million "
                    "FROM models WHERE canonical_name = 'Standalone-0035'"
                )
            )
        ).one()
        assert standalone.enabled == 1
        assert standalone.input_price_per_million == Decimal("0E-8")
        assert standalone.output_price_per_million == Decimal("1.25000000")
        assert standalone.cache_read_price_per_million == Decimal("0E-8")
        assert standalone.cache_write_price_per_million == Decimal("2.50000000")
        assert standalone.cache_write_30m_price_per_million is None
        assert standalone.cache_write_12h_price_per_million is None

        shared_count = await connection.scalar(
            text("SELECT COUNT(*) FROM models WHERE canonical_name = 'shared-chat'")
        )
        shared_enabled = await connection.scalar(
            text("SELECT enabled FROM models WHERE canonical_name = 'shared-chat'")
        )
        self_alias_count = await connection.scalar(
            text("SELECT COUNT(*) FROM models WHERE canonical_name = 'alias-0035-parent-a'")
        )
        assert shared_count == 1
        assert shared_enabled == 1
        assert self_alias_count == 1

        copied_tier = (
            await connection.execute(
                text(
                    "SELECT max_input_tokens, input_price_per_million, output_price_per_million "
                    "FROM model_price_tiers WHERE model_id = :model"
                ),
                {"model": standalone.id},
            )
        ).one()
        assert copied_tier.max_input_tokens == 1000
        assert copied_tier.input_price_per_million == Decimal("0E-8")
        assert copied_tier.output_price_per_million == Decimal("0.25000000")
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM model_time_price_rules WHERE model_id = :model"),
                {"model": standalone.id},
            )
            == 1
        )

        migrated_routes = (
            await connection.execute(
                text(
                    "SELECT id, provider_id, upstream_model, weight, enabled, manually_disabled, "
                    "source, runtime_state, consecutive_failures, disabled_until, "
                    "last_error_code, last_error_at FROM model_routes WHERE model_id = :model"
                ),
                {"model": standalone.id},
            )
        ).all()
        routes_by_provider = {route.provider_id: route for route in migrated_routes}
        assert routes_by_provider[provider_a].upstream_model == "parent-a-shared"
        assert routes_by_provider[provider_a].id != original_routes[(parent_a, provider_a)]
        assert routes_by_provider[provider_a].weight == 17
        assert routes_by_provider[provider_a].enabled == 0
        assert routes_by_provider[provider_a].manually_disabled == 1
        assert routes_by_provider[provider_a].source == "discovered"
        assert routes_by_provider[provider_a].runtime_state == "open"
        assert routes_by_provider[provider_a].consecutive_failures == 4
        assert routes_by_provider[provider_a].disabled_until == datetime(2030, 1, 2, 3, 4, 5)
        assert routes_by_provider[provider_a].last_error_code == "upstream_error"
        assert routes_by_provider[provider_a].last_error_at == datetime(2030, 1, 1, 2, 3, 4)
        assert routes_by_provider[provider_b].upstream_model == "parent-a-only"

        target_route = await connection.scalar(
            text(
                "SELECT upstream_model FROM model_routes "
                "WHERE model_id = :model AND provider_id = :provider"
            ),
            {"model": target_existing, "provider": provider_a},
        )
        assert target_route == "existing-target-route"

        grants = (
            (
                await connection.execute(
                    text("SELECT model_id FROM api_key_models WHERE api_key_id = :key"),
                    {"key": key_id},
                )
            )
            .scalars()
            .all()
        )
        assert set(grants) == {parent_a, parent_b, target_existing, standalone.id}

        restricted_scopes = (
            await connection.execute(
                text(
                    "SELECT model_id, provider_id FROM api_key_model_provider_scopes "
                    "WHERE api_key_id = :key"
                ),
                {"key": restricted_key_id},
            )
        ).all()
        assert set(restricted_scopes) == {
            (target_existing, provider_a),
        }
        existing_scopes = (
            (
                await connection.execute(
                    text(
                        "SELECT provider_id FROM api_key_model_provider_scopes "
                        "WHERE api_key_id = :key"
                    ),
                    {"key": existing_key_id},
                )
            )
            .scalars()
            .all()
        )
        assert existing_scopes == [provider_a]
        affinity = (
            await connection.execute(
                text(
                    "SELECT affinity_hash, provider_id, expires_at, updated_at "
                    "FROM session_route_affinities WHERE api_key_id = :key"
                ),
                {"key": key_id},
            )
        ).one()
        assert affinity.affinity_hash == affinity_hash
        assert affinity.provider_id == provider_a
        assert affinity.expires_at == affinity_expiry

        current_revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert current_revision == "0035"
        await connection.commit()
        await asyncio.to_thread(_upgrade, "head")
        await connection.begin()
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM models WHERE canonical_name = 'Standalone-0035'")
            )
            == 1
        )
        await connection.commit()
        for logged_model_id in (standalone.id, target_existing):
            await connection.execute(
                text(
                    "INSERT INTO request_logs (id, user_id, api_key_id, model_id, "
                    "model_route_id, inbound_protocol, transport) "
                    "SELECT 'alias-migration-history', :user_id, :key_id, route.model_id, "
                    "route.id, 'openai', 'http' FROM model_routes route "
                    "JOIN model_alias_route_backup backup ON backup.route_id = route.id "
                    "WHERE route.model_id = :model_id LIMIT 1"
                ),
                {"user_id": user_id, "key_id": key_id, "model_id": logged_model_id},
            )
            await connection.commit()
            with pytest.raises(RuntimeError, match="request history"):
                await asyncio.to_thread(_downgrade, "0034")
            assert (
                await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0035"
            )
            await connection.execute(
                text("DELETE FROM request_logs WHERE id = 'alias-migration-history'")
            )
            await connection.commit()
        await asyncio.to_thread(_downgrade, "0034")
        await connection.begin()

        restored_aliases = (
            await connection.execute(
                text(
                    "SELECT model_id, alias, enabled FROM model_aliases "
                    "WHERE model_id IN (:parent_a, :parent_b) ORDER BY alias, model_id"
                ),
                {"parent_a": parent_a, "parent_b": parent_b},
            )
        ).all()
        assert {(row.model_id, row.alias, row.enabled) for row in restored_aliases} == {
            (parent_a, "Shared-Chat", False),
            (parent_b, "shared-chat", True),
            (parent_a, "Standalone-0035", True),
            (parent_b, "standalone-0035", False),
            (parent_a, "alias-0035-parent-a", False),
        }
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM models WHERE canonical_name = 'Standalone-0035'")
            )
            == 0
        )
        assert (
            await connection.scalar(
                text("SELECT enabled FROM models WHERE canonical_name = 'shared-chat'")
            )
            == 0
        )
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM model_routes WHERE model_id = :model"),
                {"model": standalone.id},
            )
            == 0
        )
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM api_key_models WHERE api_key_id = :key"),
                {"key": key_id},
            )
            == 2
        )


async def test_0035_archive_does_not_block_source_deletion_and_guards_downgrade(
    test_engine: AsyncEngine,
    monkeypatch,
) -> None:
    await clean_test_database(test_engine)
    monkeypatch.setenv(
        "GATEWAY_DATABASE_URL",
        test_engine.url.render_as_string(hide_password=False),
    )
    await asyncio.to_thread(_upgrade, "0034")

    async with test_engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO models (canonical_name, display_name) "
                "VALUES ('alias-source-delete-0035', 'Source model')"
            )
        )
        source_id = await connection.scalar(
            text("SELECT id FROM models WHERE canonical_name = 'alias-source-delete-0035'")
        )
        await connection.execute(
            text(
                "INSERT INTO model_aliases (model_id, alias, enabled) "
                "VALUES (:model_id, 'alias-target-delete-0035', 1)"
            ),
            {"model_id": source_id},
        )

    await asyncio.to_thread(_upgrade, "head")
    async with test_engine.begin() as connection:
        await connection.execute(
            text("DELETE FROM models WHERE id = :model_id"), {"model_id": source_id}
        )
        assert (
            await connection.scalar(
                text("SELECT COUNT(*) FROM model_aliases_archive WHERE model_id = :model_id"),
                {"model_id": source_id},
            )
            == 1
        )

    with pytest.raises(RuntimeError, match="source models are missing"):
        await asyncio.to_thread(_downgrade, "0034")

    async with test_engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0035"
        assert (
            await connection.scalar(
                text(
                    "SELECT COUNT(*) FROM models WHERE canonical_name = 'alias-target-delete-0035'"
                )
            )
            == 1
        )
