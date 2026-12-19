from decimal import Decimal

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.dialects.mysql import BINARY, CHAR, DECIMAL, LONGBLOB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_gateway.core.enums import (
    ApiKeyScope,
    LedgerKind,
    ModelType,
    Protocol,
    RequestStatus,
    RouteRuntimeState,
    UsageSource,
)
from ai_gateway.db.base import Base
from ai_gateway.db.models import (
    Account,
    ApiKey,
    ApiKeyModel,
    ApiKeyModelProviderScope,
    ApiKeyProvider,
    ConfigAuditLog,
    LedgerEntry,
    Model,
    ModelRoute,
    Provider,
    ProviderModel,
    ProviderProtocol,
    RequestLog,
    RequestLogDetail,
    SessionRouteAffinity,
    User,
)


def test_schema_contains_exact_tables_and_columns() -> None:
    expected = {
        "registration_locks": {"id", "enabled", "updated_at"},
        "auth_rate_limits": {"client_key", "window_started_at", "request_count"},
        "refresh_token_uses": {"token_hash", "user_id", "expires_at"},
        "users": {
            "id",
            "email",
            "password_hash",
            "role",
            "is_active",
            "totp_secret_encrypted",
            "pending_totp_secret_encrypted",
            "totp_enabled",
            "tokens_invalidated_before",
            "created_at",
            "updated_at",
        },
        "accounts": {"id", "user_id", "balance", "total_spent", "version"},
        "api_keys": {
            "id",
            "user_id",
            "name",
            "key_prefix",
            "key_hash",
            "scope",
            "is_active",
            "expires_at",
            "last_used_at",
            "created_at",
            "archived_at",
        },
        "api_key_providers": {"api_key_id", "provider_id"},
        "api_key_models": {"api_key_id", "model_id"},
        "session_route_affinities": {
            "api_key_id",
            "affinity_hash",
            "provider_id",
            "expires_at",
            "updated_at",
        },
        "providers": {
            "id",
            "name",
            "homepage_url",
            "credential_encrypted",
            "proxy_config_encrypted",
            "enabled",
            "auto_load_models",
            "model_sync_interval_seconds",
            "last_model_sync_at",
            "cost_multiplier",
            "public_multiplier",
            "balance_query_type",
            "balance_query_config_encrypted",
            "balance_auto_sync",
            "balance_sync_interval_seconds",
            "balance_amount",
            "balance_currency",
            "balance_used",
            "balance_is_available",
            "last_balance_sync_at",
            "balance_updated_at",
            "balance_error",
            "archived_at",
        },
        "provider_protocols": {
            "id",
            "provider_id",
            "protocol",
            "base_url",
            "websocket_url",
            "responses_websocket_url",
            "extra_headers_encrypted",
            "supports_responses",
            "enabled",
        },
        "models": {
            "id",
            "canonical_name",
            "display_name",
            "category",
            "model_type",
            "model_types",
            "pi_context_window",
            "pi_max_tokens",
            "pi_reasoning",
            "enabled",
            "input_price_per_million",
            "output_price_per_million",
            "cache_read_price_per_million",
            "cache_write_price_per_million",
            "cache_write_30m_price_per_million",
            "cache_write_12h_price_per_million",
            "price_multiplier",
            "routing_strategy",
            "created_at",
            "updated_at",
            "archived_at",
        },
        "api_key_model_provider_scopes": {"api_key_id", "model_id", "provider_id"},
        "model_price_tiers": {
            "id",
            "model_id",
            "max_input_tokens",
            "input_price_per_million",
            "output_price_per_million",
            "cache_read_price_per_million",
            "cache_write_price_per_million",
            "cache_write_30m_price_per_million",
            "cache_write_12h_price_per_million",
        },
        "model_time_price_rules": {
            "id",
            "model_id",
            "weekdays",
            "start_time",
            "end_time",
            "effective_at",
            "max_input_tokens",
            "input_price_per_million",
            "output_price_per_million",
            "cache_read_price_per_million",
            "cache_write_price_per_million",
            "cache_write_30m_price_per_million",
            "cache_write_12h_price_per_million",
        },
        "model_routes": {
            "id",
            "model_id",
            "provider_id",
            "provider_model_id",
            "upstream_model",
            "weight",
            "enabled",
            "manually_disabled",
            "source",
            "runtime_state",
            "consecutive_failures",
            "disabled_until",
            "last_error_code",
            "last_error_at",
        },
        "provider_models": {
            "id",
            "provider_id",
            "upstream_name",
            "display_name",
            "pricing_unit",
            "model_types",
            "pi_context_window",
            "pi_max_tokens",
            "pi_reasoning",
            "pricing_multiplier",
            "short_context_max_tokens",
            "peak_start_hour",
            "peak_end_hour",
            "pricing_timezone",
            "additional_rates",
            "long_context_peak_input_price_per_million",
            "long_context_peak_output_price_per_million",
            "long_context_peak_cache_read_price_per_million",
            "long_context_peak_cache_write_price_per_million",
            "long_context_peak_cache_write_30m_price_per_million",
            "long_context_peak_cache_write_12h_price_per_million",
            "long_context_off_peak_input_price_per_million",
            "long_context_off_peak_output_price_per_million",
            "long_context_off_peak_cache_read_price_per_million",
            "long_context_off_peak_cache_write_price_per_million",
            "long_context_off_peak_cache_write_30m_price_per_million",
            "long_context_off_peak_cache_write_12h_price_per_million",
            "long_context_input_price_per_million",
            "long_context_output_price_per_million",
            "long_context_cache_read_price_per_million",
            "long_context_cache_write_price_per_million",
            "long_context_cache_write_30m_price_per_million",
            "long_context_cache_write_12h_price_per_million",
            "input_price_per_million",
            "output_price_per_million",
            "cache_read_price_per_million",
            "cache_write_price_per_million",
            "cache_write_30m_price_per_million",
            "cache_write_12h_price_per_million",
            "peak_input_price_per_million",
            "peak_output_price_per_million",
            "peak_cache_read_price_per_million",
            "peak_cache_write_price_per_million",
            "peak_cache_write_30m_price_per_million",
            "peak_cache_write_12h_price_per_million",
            "off_peak_input_price_per_million",
            "off_peak_output_price_per_million",
            "off_peak_cache_read_price_per_million",
            "off_peak_cache_write_price_per_million",
            "off_peak_cache_write_30m_price_per_million",
            "off_peak_cache_write_12h_price_per_million",
        },
        "ledger_entries": {
            "id",
            "account_id",
            "request_id",
            "idempotency_key",
            "kind",
            "amount",
            "balance_after",
            "metadata",
            "created_at",
        },
        "request_logs": {
            "id",
            "user_id",
            "api_key_id",
            "model_id",
            "requested_model",
            "resolved_model",
            "provider_id",
            "model_route_id",
            "inbound_protocol",
            "outbound_protocol",
            "transport",
            "stream",
            "session_affinity_status",
            "status",
            "http_status",
            "prompt_tokens",
            "completion_tokens",
            "cache_read_tokens",
            "cache_write_tokens",
            "cache_write_tokens_30m",
            "cache_write_tokens_12h",
            "usage_source",
            "cost",
            "cost_amount",
            "latency_ms",
            "first_token_ms",
            "error_code",
            "tool_risk_level",
            "tool_risk",
            "created_at",
            "completed_at",
        },
        "request_log_details": {
            "id",
            "request_detail_gzip",
            "response_detail_gzip",
            "created_at",
        },
        "config_audit_logs": {
            "id",
            "user_id",
            "action",
            "resource_type",
            "resource_id",
            "old_value",
            "new_value",
            "created_at",
        },
    }

    assert set(Base.metadata.tables) == set(expected)
    for table_name, column_names in expected.items():
        assert set(Base.metadata.tables[table_name].columns.keys()) == column_names


async def test_mysql_reflection_preserves_security_and_decimal_column_types(
    test_engine: AsyncEngine,
) -> None:
    async with test_engine.connect() as connection:
        reflected = await connection.run_sync(
            lambda sync: {
                table: {
                    column["name"]: column["type"] for column in inspect(sync).get_columns(table)
                }
                for table in (
                    "accounts",
                    "api_keys",
                    "ledger_entries",
                    "models",
                    "providers",
                    "provider_protocols",
                    "request_log_details",
                    "request_logs",
                )
            }
        )

    for table, column in (
        ("accounts", "balance"),
        ("accounts", "total_spent"),
        ("ledger_entries", "amount"),
        ("ledger_entries", "balance_after"),
        ("models", "input_price_per_million"),
        ("models", "output_price_per_million"),
        ("models", "cache_read_price_per_million"),
        ("models", "cache_write_price_per_million"),
        ("request_logs", "cost"),
    ):
        column_type = reflected[table][column]
        assert isinstance(column_type, DECIMAL)
        assert (column_type.precision, column_type.scale) == (20, 8)

    for table, column in (
        ("providers", "credential_encrypted"),
        ("provider_protocols", "extra_headers_encrypted"),
        ("request_log_details", "request_detail_gzip"),
        ("request_log_details", "response_detail_gzip"),
    ):
        assert isinstance(reflected[table][column], LONGBLOB)

    api_key_hash = reflected["api_keys"]["key_hash"]
    assert isinstance(api_key_hash, BINARY)
    assert api_key_hash.length == 32
    for table, column in (("ledger_entries", "request_id"), ("request_logs", "id")):
        uuid_type = reflected[table][column]
        assert isinstance(uuid_type, CHAR)
        assert uuid_type.length == 36


def test_schema_exposes_required_enums() -> None:
    assert {item.value for item in Protocol} == {"openai", "claude", "gemini", "systemone"}
    assert {item.value for item in ApiKeyScope} == {
        "all",
        "providers",
        "models",
        "providers_and_models",
    }
    assert {item.value for item in RouteRuntimeState} == {"closed", "open", "half_open"}
    assert {item.value for item in LedgerKind} >= {
        "reservation",
        "reservation_release",
        "usage",
        "adjustment",
    }
    assert {item.value for item in RequestStatus} == {
        "started",
        "completed",
        "failed",
        "client_disconnected",
    }
    assert {item.value for item in UsageSource} == {"provider", "estimated"}


def test_required_unique_constraints_and_indexes_are_declared() -> None:
    def unique_column_sets(table_name: str) -> set[tuple[str, ...]]:
        table = Base.metadata.tables[table_name]
        return {
            tuple(column.name for column in constraint.columns)
            for constraint in table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }

    assert ("email",) in unique_column_sets("users")
    assert ("user_id",) in unique_column_sets("accounts")
    assert ("key_hash",) in unique_column_sets("api_keys")
    assert ("name",) in unique_column_sets("providers")
    assert ("provider_id", "protocol", "base_url") in unique_column_sets("provider_protocols")
    assert ("canonical_name",) in unique_column_sets("models")
    assert ("model_id", "provider_model_id") in unique_column_sets("model_routes")
    assert ("idempotency_key",) in unique_column_sets("ledger_entries")

    route_indexes = {
        tuple(column.name for column in index.columns)
        for index in Base.metadata.tables["model_routes"].indexes
    }
    assert ("model_id", "enabled", "runtime_state") in route_indexes

    api_key_indexes = {
        tuple(column.name for column in index.columns)
        for index in Base.metadata.tables["api_keys"].indexes
    }
    assert ("key_prefix",) in api_key_indexes

    request_log_indexes = {
        tuple(column.name for column in index.columns)
        for index in Base.metadata.tables["request_logs"].indexes
    }
    assert request_log_indexes >= {
        ("user_id", "created_at"),
        ("api_key_id", "created_at"),
        ("provider_id", "created_at"),
        ("status", "created_at"),
    }

    assert {column.name for column in inspect(ApiKeyProvider).primary_key} == {
        "api_key_id",
        "provider_id",
    }
    assert {column.name for column in inspect(ApiKeyModel).primary_key} == {
        "api_key_id",
        "model_id",
    }
    assert {column.name for column in inspect(SessionRouteAffinity).primary_key} == {
        "api_key_id",
        "affinity_hash",
    }


async def test_model_route_is_unique_per_model_provider_model(session) -> None:
    model = Model(
        canonical_name="gateway-model",
        display_name="Gateway Model",
        input_price_per_million=Decimal("0"),
        output_price_per_million=Decimal("0"),
    )
    provider = Provider(name="vendor", credential_encrypted=b"secret")
    provider_model = ProviderModel(provider=provider, upstream_name="gpt-4.1-mini")
    alternate_provider_model = ProviderModel(provider=provider, upstream_name="gpt-4.1")
    protocol = ProviderProtocol(
        provider=provider,
        protocol=Protocol.OPENAI,
        base_url="https://api.example.com/v1",
    )
    session.add_all([model, provider, protocol, provider_model, alternate_provider_model])
    await session.flush()

    session.add_all(
        [
            ModelRoute(
                model_id=model.id,
                provider_id=provider.id,
                provider_model_id=provider_model.id,
                upstream_model="gpt-4.1-mini",
                weight=100,
            ),
            ModelRoute(
                model_id=model.id,
                provider_id=provider.id,
                provider_model_id=alternate_provider_model.id,
                upstream_model="gpt-4.1",
                weight=100,
            ),
        ]
    )

    await session.commit()

    session.add(
        ModelRoute(
            model_id=model.id,
            provider_id=provider.id,
            provider_model_id=provider_model.id,
            upstream_model="gpt-4.1-mini",
            weight=100,
        )
    )
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_scalar_model_type_persists_as_a_single_model_type(session) -> None:
    model = Model(
        canonical_name="scalar-image-model",
        display_name="Scalar Image Model",
        model_type=ModelType.IMAGE,
    )
    session.add(model)

    await session.flush()

    assert model.model_type is ModelType.IMAGE
    assert model.model_types == [ModelType.IMAGE]


async def test_raw_scalar_model_type_uses_matching_model_types_server_default(session) -> None:
    await session.execute(
        text(
            "INSERT INTO models (canonical_name, display_name, model_type) "
            "VALUES ('raw-scalar-image-model', 'Raw Scalar Image Model', 'image')"
        )
    )

    model = await session.scalar(
        select(Model).where(Model.canonical_name == "raw-scalar-image-model")
    )

    assert model is not None
    assert model.model_type is ModelType.IMAGE
    assert model.model_types == [ModelType.IMAGE]


@pytest.mark.parametrize("model_types", [[], [ModelType.TEXT, ModelType.TEXT]])
async def test_model_types_reject_empty_or_duplicate_direct_persistence(
    session,
    model_types: list[ModelType],
) -> None:
    session.add(
        Model(
            canonical_name=f"invalid-direct-model-types-{'-'.join(model_types) or 'empty'}",
            display_name="Invalid Direct Model Types",
            model_types=model_types,
        )
    )

    with pytest.raises(ValueError, match="model_types must contain unique values"):
        await session.flush()


async def test_money_columns_are_decimal(session) -> None:
    user = User(email="a@example.com", password_hash="x", role="user")
    user.account = Account(balance=Decimal("10.00000000"), total_spent=Decimal("0"))
    session.add(user)

    await session.commit()

    assert isinstance(user.account.balance, Decimal)
    assert user.account.balance == Decimal("10.00000000")
    assert isinstance(user.account.total_spent, Decimal)


# Keep imports above explicit: these assertions ensure all public ORM classes remain exported.
assert all(
    model is not None
    for model in (
        User,
        ApiKey,
        ApiKeyProvider,
        ApiKeyModel,
        Provider,
        ProviderProtocol,
        Model,
        ApiKeyModelProviderScope,
        ModelRoute,
        Account,
        LedgerEntry,
        RequestLog,
        RequestLogDetail,
        ConfigAuditLog,
    )
)


def test_registration_lock_model_is_publicly_exported() -> None:
    models = __import__("ai_gateway.db.models", fromlist=["RegistrationLock"])

    assert getattr(models, "RegistrationLock", None) is not None
