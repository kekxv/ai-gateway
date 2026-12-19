from datetime import datetime
from decimal import Decimal

import httpx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai_gateway.admin.model_sync import sync_provider_models
from ai_gateway.admin.provider_balance import stored_balance_mapping
from ai_gateway.core.enums import (
    BalanceQueryType,
    ModelType,
    Protocol,
    RouteRuntimeState,
    RouteSource,
)
from ai_gateway.core.security import decrypt_secret, encrypt_secret
from ai_gateway.db.models import (
    Model,
    ModelRoute,
    Provider,
    ProviderModel,
    ProviderProtocol,
)
from ai_gateway.transport.provider_proxy import (
    ProviderProxyBasicAuth,
    ProviderProxyCustom,
    encrypt_provider_proxy,
)


async def test_admin_exports_deterministic_redacted_catalog_bundle(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    provider_a = Provider(
        name="provider-a",
        credential_encrypted=encrypt_secret(
            '{"api_key":"upstream-secret"}', settings=admin_settings
        ),
        enabled=False,
        auto_load_models=True,
        model_sync_interval_seconds=17,
        cost_multiplier=Decimal("1.25"),
        public_multiplier=Decimal("1.75"),
    )
    provider_a.protocols = [
        ProviderProtocol(
            protocol=Protocol.OPENAI,
            base_url="https://provider-a.example/v1",
            websocket_url="wss://provider-a.example/v1",
            extra_headers_encrypted=encrypt_secret(
                '{"X-Tenant":"secret-tenant"}', settings=admin_settings
            ),
            supports_responses=False,
            enabled=False,
        )
    ]
    provider_z = Provider(
        name="provider-z",
        credential_encrypted=encrypt_secret("{}", settings=admin_settings),
    )
    provider_z.protocols = [
        ProviderProtocol(
            protocol=Protocol.CLAUDE,
            base_url="https://provider-z.example",
        )
    ]
    archived_provider = Provider(
        name="archived-provider",
        credential_encrypted=encrypt_secret("{}", settings=admin_settings),
        enabled=False,
        archived_at=datetime.now(),
    )
    model_a = Model(
        canonical_name="model-a",
        display_name="Model A",
        model_types=[ModelType.TEXT, ModelType.IMAGE],
        input_price_per_million=Decimal("0.12345678"),
        output_price_per_million=Decimal("1.23456789"),
        cache_read_price_per_million=Decimal("0.01234567"),
        cache_write_price_per_million=Decimal("0.12345678"),
        price_multiplier=Decimal("1.50"),
        enabled=False,
        routing_strategy="weighted_random",
    )
    model_z = Model(canonical_name="model-z", display_name="Model Z")
    internal_model = ProviderModel(
        provider=provider_a,
        upstream_name="internal-native",
        pricing_unit="points",
        pricing_multiplier=Decimal("1.25"),
        input_price_per_million=Decimal("0.12500000"),
        peak_input_price_per_million=Decimal("0.25"),
        off_peak_input_price_per_million=Decimal("0.15"),
    )
    archived_internal_model = ProviderModel(
        provider=archived_provider,
        upstream_name="archived-native",
    )
    session.add_all(
        [
            provider_z,
            provider_a,
            archived_provider,
            model_z,
            model_a,
            internal_model,
            archived_internal_model,
        ]
    )
    await session.flush()
    session.add(
        ModelRoute(
            model_id=model_a.id,
            provider_id=provider_a.id,
            upstream_model="upstream-model-a",
            weight=321,
            enabled=False,
        )
    )
    session.add(
        ModelRoute(
            model_id=model_a.id,
            provider_id=archived_provider.id,
            provider_model_id=archived_internal_model.id,
            upstream_model="archived-upstream",
            enabled=False,
        )
    )
    await session.flush()

    response = await admin_client.get("/admin/configuration/export")

    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        'attachment; filename="ai-gateway-catalog-v2.json"'
    )
    assert response.json() == {
        "format": "ai-gateway.catalog",
        "version": 2,
        "providers": [
            {
                "name": "provider-a",
                "credential": None,
                "enabled": False,
                "auto_load_models": True,
                "model_sync_interval_seconds": 17,
                "cost_multiplier": 1.25,
                "public_multiplier": 1.75,
                "balance_query_type": None,
                "balance_auto_sync": False,
                "balance_sync_interval_seconds": 3600,
                "protocols": [
                    {
                        "protocol": "openai",
                        "base_url": "https://provider-a.example/v1",
                        "websocket_url": "wss://provider-a.example/v1",
                        "extra_headers": None,
                        "supports_responses": False,
                        "enabled": False,
                    }
                ],
                "provider_models": [
                    {
                        "upstream_name": "internal-native",
                        "display_name": None,
                        "pricing_unit": "points",
                        "model_types": None,
                        "pi_context_window": None,
                        "pi_max_tokens": None,
                        "pi_reasoning": None,
                        "pricing_multiplier": 1.25,
                        "short_context_max_tokens": None,
                        "peak_start_hour": None,
                        "peak_end_hour": None,
                        "pricing_timezone": "Asia/Shanghai",
                        "additional_rates": None,
                        "long_context_peak_input_price_per_million": None,
                        "long_context_peak_output_price_per_million": None,
                        "long_context_peak_cache_read_price_per_million": None,
                        "long_context_peak_cache_write_price_per_million": None,
                        "long_context_peak_cache_write_30m_price_per_million": None,
                        "long_context_peak_cache_write_12h_price_per_million": None,
                        "long_context_off_peak_input_price_per_million": None,
                        "long_context_off_peak_output_price_per_million": None,
                        "long_context_off_peak_cache_read_price_per_million": None,
                        "long_context_off_peak_cache_write_price_per_million": None,
                        "long_context_off_peak_cache_write_30m_price_per_million": None,
                        "long_context_off_peak_cache_write_12h_price_per_million": None,
                        "long_context_input_price_per_million": None,
                        "long_context_output_price_per_million": None,
                        "long_context_cache_read_price_per_million": None,
                        "long_context_cache_write_price_per_million": None,
                        "long_context_cache_write_30m_price_per_million": None,
                        "long_context_cache_write_12h_price_per_million": None,
                        "input_price_per_million": 0.125,
                        "output_price_per_million": None,
                        "cache_read_price_per_million": None,
                        "cache_write_price_per_million": None,
                        "cache_write_30m_price_per_million": None,
                        "cache_write_12h_price_per_million": None,
                        "peak_input_price_per_million": 0.25,
                        "peak_output_price_per_million": None,
                        "peak_cache_read_price_per_million": None,
                        "peak_cache_write_price_per_million": None,
                        "peak_cache_write_30m_price_per_million": None,
                        "peak_cache_write_12h_price_per_million": None,
                        "off_peak_input_price_per_million": 0.15,
                        "off_peak_output_price_per_million": None,
                        "off_peak_cache_read_price_per_million": None,
                        "off_peak_cache_write_price_per_million": None,
                        "off_peak_cache_write_30m_price_per_million": None,
                        "off_peak_cache_write_12h_price_per_million": None,
                    }
                ],
            },
            {
                "name": "provider-z",
                "credential": None,
                "enabled": True,
                "auto_load_models": False,
                "model_sync_interval_seconds": 3600,
                "cost_multiplier": 1.0,
                "public_multiplier": 1.0,
                "balance_query_type": None,
                "balance_auto_sync": False,
                "balance_sync_interval_seconds": 3600,
                "protocols": [
                    {
                        "protocol": "claude",
                        "base_url": "https://provider-z.example",
                        "websocket_url": None,
                        "extra_headers": None,
                        "supports_responses": True,
                        "enabled": True,
                    }
                ],
                "provider_models": [],
            },
        ],
        "models": [
            {
                "canonical_name": "model-a",
                "display_name": "Model A",
                "category": "custom",
                "model_type": "text",
                "model_types": ["text", "image"],
                "input_price_per_million": 0.12345678,
                "output_price_per_million": 1.23456789,
                "cache_read_price_per_million": 0.01234567,
                "cache_write_price_per_million": 0.12345678,
                "price_multiplier": 1.5,
                "enabled": False,
                "routing_strategy": "weighted_random",
                "routes": [
                    {
                        "provider": "provider-a",
                        "upstream_model": "upstream-model-a",
                        "weight": 321,
                        "enabled": False,
                        "manually_disabled": False,
                    }
                ],
                "price_tiers": [],
                "time_price_rules": [],
            },
            {
                "canonical_name": "model-z",
                "display_name": "Model Z",
                "category": "custom",
                "model_type": "text",
                "model_types": ["text"],
                "input_price_per_million": 0.0,
                "output_price_per_million": 0.0,
                "cache_read_price_per_million": 0.0,
                "cache_write_price_per_million": 0.0,
                "price_multiplier": 1.0,
                "enabled": True,
                "routing_strategy": "weighted_random",
                "routes": [],
                "price_tiers": [],
                "time_price_rules": [],
            },
        ],
    }
    assert b"upstream-secret" not in response.content
    assert b"secret-tenant" not in response.content


async def test_admin_exports_catalog_secrets_only_when_explicitly_requested(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    provider = Provider(
        name="secret-provider",
        credential_encrypted=encrypt_secret(
            '{"api_key":"literal-upstream-secret"}', settings=admin_settings
        ),
        proxy_config_encrypted=encrypt_provider_proxy(
            ProviderProxyCustom(
                mode="custom",
                url="http://proxy.internal:8080",
                auth=ProviderProxyBasicAuth(
                    type="basic",
                    username="literal-proxy-user",
                    password="literal-proxy-password",
                ),
            ),
            settings=admin_settings,
        ),
    )
    provider.protocols = [
        ProviderProtocol(
            protocol=Protocol.OPENAI,
            base_url="https://secret-provider.example/v1",
            extra_headers_encrypted=encrypt_secret(
                '{"X-Literal-Tenant":"literal-header-secret"}', settings=admin_settings
            ),
        )
    ]
    session.add(provider)
    await session.flush()

    response = await admin_client.get("/admin/configuration/export?include_secrets=true")

    assert response.status_code == 200, response.text
    assert response.json()["providers"] == [
        {
            "name": "secret-provider",
            "credential": {"api_key": "literal-upstream-secret"},
            "proxy": {
                "mode": "custom",
                "url": "http://proxy.internal:8080",
                "auth": {
                    "type": "basic",
                    "username": "literal-proxy-user",
                    "password": "literal-proxy-password",
                },
            },
            "enabled": True,
            "auto_load_models": False,
            "model_sync_interval_seconds": 3600,
            "cost_multiplier": 1.0,
            "public_multiplier": 1.0,
            "balance_query_type": None,
            "balance_auto_sync": False,
            "balance_sync_interval_seconds": 3600,
            "protocols": [
                {
                    "protocol": "openai",
                    "base_url": "https://secret-provider.example/v1",
                    "websocket_url": None,
                    "extra_headers": {"X-Literal-Tenant": "literal-header-secret"},
                    "supports_responses": True,
                    "enabled": True,
                }
            ],
            "provider_models": [],
        }
    ]


async def test_catalog_configuration_requires_admin(
    non_admin_client: AsyncClient,
) -> None:
    export_response = await non_admin_client.get("/admin/configuration/export")
    import_response = await non_admin_client.post(
        "/admin/configuration/import",
        json={"format": "ai-gateway.catalog", "version": 1, "providers": [], "models": []},
    )

    assert export_response.status_code == import_response.status_code == 403
    assert export_response.json()["detail"]["code"] == "admin_required"
    assert import_response.json()["detail"]["code"] == "admin_required"


def _import_bundle(
    *,
    credential: dict[str, object] | None = None,
    extra_headers: dict[str, object] | None = None,
    provider_enabled: bool = True,
    model_enabled: bool = True,
    provider_multiplier: float = 1.25,
    input_price: float = 0.11,
    output_price: float = 0.22,
    cache_read_price: float = 0.03,
    cache_write_price: float = 0.04,
    model_multiplier: float = 1.5,
    route_upstream_model: str = "imported-upstream-model",
    route_weight: int = 100,
) -> dict[str, object]:
    return {
        "format": "ai-gateway.catalog",
        "version": 1,
        "providers": [
            {
                "name": "import-provider",
                "credential": credential,
                "enabled": provider_enabled,
                "auto_load_models": True,
                "model_sync_interval_seconds": 91,
                "price_multiplier": provider_multiplier,
                "protocols": [
                    {
                        "protocol": "openai",
                        "base_url": "https://import-provider.example/v1",
                        "websocket_url": "wss://import-provider.example/v1",
                        "extra_headers": extra_headers,
                        "supports_responses": False,
                        "enabled": provider_enabled,
                    }
                ],
            }
        ],
        "models": [
            {
                "canonical_name": "import-model",
                "display_name": "Imported Model",
                "model_types": ["text", "image"],
                "input_price_per_million": input_price,
                "output_price_per_million": output_price,
                "cache_read_price_per_million": cache_read_price,
                "cache_write_price_per_million": cache_write_price,
                "price_multiplier": model_multiplier,
                "enabled": model_enabled,
                "routing_strategy": "weighted_random",
                "routes": [
                    {
                        "provider": "import-provider",
                        "upstream_model": route_upstream_model,
                        "weight": route_weight,
                        "enabled": model_enabled,
                    }
                ],
            }
        ],
    }


async def test_admin_import_creates_catalog_resources_and_redacted_secrets_use_empty_values(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    response = await admin_client.post("/admin/configuration/import", json=_import_bundle())

    assert response.status_code == 200, response.text
    assert response.json() == {
        "providers_created": 1,
        "providers_updated": 0,
        "models_created": 1,
        "models_updated": 0,
        "routes_created": 1,
        "routes_updated": 0,
    }
    provider = await session.scalar(
        select(Provider)
        .where(Provider.name == "import-provider")
        .options(selectinload(Provider.protocols))
    )
    model = await session.scalar(
        select(Model)
        .where(Model.canonical_name == "import-model")
        .options(selectinload(Model.routes))
    )
    assert provider is not None
    assert decrypt_secret(provider.credential_encrypted, settings=admin_settings) == "{}"
    assert provider.enabled is True
    assert provider.auto_load_models is True
    assert provider.model_sync_interval_seconds == 91
    assert provider.cost_multiplier == Decimal("1.25")
    assert provider.public_multiplier == Decimal("1.00")
    assert len(provider.protocols) == 1
    assert provider.protocols[0].extra_headers_encrypted is None
    assert model is not None
    assert model.model_types == [ModelType.TEXT, ModelType.IMAGE]
    assert model.model_type is ModelType.TEXT
    assert model.input_price_per_million == Decimal("0.11000000")
    assert model.output_price_per_million == Decimal("0.22000000")
    assert model.cache_read_price_per_million == Decimal("0.03000000")
    assert model.cache_write_price_per_million == Decimal("0.04000000")
    assert model.price_multiplier == Decimal("1.50")
    assert len(model.routes) == 1
    route = model.routes[0]
    assert route.provider_model_id is not None
    provider_model = await session.get(ProviderModel, route.provider_model_id)
    assert provider_model is not None
    assert provider_model.provider_id == provider.id
    assert provider_model.upstream_name == "imported-upstream-model"
    assert route.source is RouteSource.MANUAL
    imported_provider_model = await session.scalar(
        select(ProviderModel).where(
            ProviderModel.provider_id == provider.id,
            ProviderModel.upstream_name == "imported-upstream-model",
        )
    )
    assert imported_provider_model is not None
    assert imported_provider_model.pricing_unit == "money"
    assert imported_provider_model.input_price_per_million is None
    assert route.runtime_state is RouteRuntimeState.CLOSED
    assert route.consecutive_failures == 0
    assert route.disabled_until is None
    assert route.last_error_code is None
    assert route.last_error_at is None


async def test_catalog_import_export_preserves_multiple_provider_models_for_one_model(
    admin_client: AsyncClient,
    session: AsyncSession,
) -> None:
    bundle = _import_bundle()
    bundle["models"][0]["routes"].append(
        {
            "provider": "import-provider",
            "upstream_model": "imported-upstream-model-alternate",
            "weight": 200,
            "enabled": True,
        }
    )

    imported = await admin_client.post("/admin/configuration/import", json=bundle)
    assert imported.status_code == 200, imported.text
    assert imported.json()["routes_created"] == 2

    exported = await admin_client.get("/admin/configuration/export")
    assert exported.status_code == 200, exported.text
    exported_model = next(
        item for item in exported.json()["models"] if item["canonical_name"] == "import-model"
    )
    assert {route["upstream_model"] for route in exported_model["routes"]} == {
        "imported-upstream-model",
        "imported-upstream-model-alternate",
    }

    merged = await admin_client.post("/admin/configuration/import", json=exported.json())
    assert merged.status_code == 200, merged.text
    assert merged.json()["routes_created"] == 0
    assert merged.json()["routes_updated"] == 2
    imported_model = await session.scalar(
        select(Model).where(Model.canonical_name == "import-model")
    )
    assert imported_model is not None
    routes = await session.scalars(
        select(ModelRoute).where(ModelRoute.model_id == imported_model.id)
    )
    assert len(list(routes)) == 2


async def test_admin_import_merges_without_duplicates_and_preserves_redacted_existing_secrets(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    created = await admin_client.post(
        "/admin/configuration/import",
        json=_import_bundle(
            credential={"api_key": "preserved-credential"},
            extra_headers={"X-Imported": "preserved-header"},
        ),
    )
    assert created.status_code == 200, created.text
    provider = await session.scalar(
        select(Provider)
        .where(Provider.name == "import-provider")
        .options(selectinload(Provider.protocols))
    )
    model = await session.scalar(
        select(Model)
        .where(Model.canonical_name == "import-model")
        .options(selectinload(Model.routes))
    )
    assert provider is not None
    assert model is not None
    protocol = provider.protocols[0]
    route = model.routes[0]
    credential_before = provider.credential_encrypted
    headers_before = protocol.extra_headers_encrypted
    route.runtime_state = RouteRuntimeState.OPEN
    route.consecutive_failures = 7
    route.last_error_code = "upstream_failure"
    await session.flush()
    session.add(
        Provider(
            name="untouched-provider",
            credential_encrypted=credential_before,
            enabled=False,
        )
    )
    session.add(Model(canonical_name="untouched-model", display_name="Untouched", enabled=False))
    await session.flush()

    updated = await admin_client.post(
        "/admin/configuration/import",
        json=_import_bundle(
            credential=None,
            extra_headers=None,
            provider_enabled=False,
            model_enabled=False,
            provider_multiplier=2.25,
            input_price=1.11,
            output_price=2.22,
            cache_read_price=0.13,
            cache_write_price=0.14,
            model_multiplier=2.5,
            route_upstream_model="updated-upstream-model",
            route_weight=777,
        ),
    )

    assert updated.status_code == 200, updated.text
    assert updated.json() == {
        "providers_created": 0,
        "providers_updated": 1,
        "models_created": 0,
        "models_updated": 1,
        "routes_created": 0,
        "routes_updated": 1,
    }
    await session.refresh(provider)
    await session.refresh(protocol)
    await session.refresh(model, attribute_names=["routes"])
    await session.refresh(route)
    assert provider.credential_encrypted == credential_before
    assert protocol.extra_headers_encrypted == headers_before
    assert decrypt_secret(provider.credential_encrypted, settings=admin_settings) == (
        '{"api_key":"preserved-credential"}'
    )
    assert decrypt_secret(protocol.extra_headers_encrypted, settings=admin_settings) == (
        '{"X-Imported":"preserved-header"}'
    )
    assert provider.enabled is False
    assert protocol.enabled is False
    assert model.enabled is False
    assert provider.cost_multiplier == Decimal("2.25")
    assert provider.public_multiplier == Decimal("1.00")
    assert model.input_price_per_million == Decimal("1.11000000")
    assert model.output_price_per_million == Decimal("2.22000000")
    assert model.cache_read_price_per_million == Decimal("0.13000000")
    assert model.cache_write_price_per_million == Decimal("0.14000000")
    assert model.price_multiplier == Decimal("2.50")
    assert len(model.routes) == 1
    assert route.upstream_model == "updated-upstream-model"
    assert route.weight == 777
    assert route.enabled is False
    assert route.runtime_state is RouteRuntimeState.OPEN
    assert route.consecutive_failures == 7
    assert route.last_error_code == "upstream_failure"
    untouched_provider = await session.scalar(
        select(Provider).where(Provider.name == "untouched-provider")
    )
    untouched_model = await session.scalar(
        select(Model).where(Model.canonical_name == "untouched-model")
    )
    assert untouched_provider is not None and untouched_provider.enabled is False
    assert untouched_model is not None and untouched_model.enabled is False


async def test_admin_import_claims_discovered_route_and_preserves_health_through_model_sync(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    disabled_until = datetime(2026, 7, 27, 14, 0, 0)
    last_error_at = datetime(2026, 7, 27, 13, 0, 0)
    provider = Provider(
        name="import-provider",
        credential_encrypted=encrypt_secret("{}", settings=admin_settings),
        protocols=[
            ProviderProtocol(
                protocol=Protocol.OPENAI,
                base_url="https://import-provider.example/v1",
            )
        ],
    )
    model = Model(canonical_name="import-model", display_name="Discovered Model")
    route = ModelRoute(
        model=model,
        provider=provider,
        upstream_model="discovered-upstream-model",
        weight=25,
        enabled=True,
        source=RouteSource.DISCOVERED,
        runtime_state=RouteRuntimeState.OPEN,
        consecutive_failures=7,
        disabled_until=disabled_until,
        last_error_code="upstream_failure",
        last_error_at=last_error_at,
    )
    session.add_all([provider, model])
    await session.flush()

    imported = await admin_client.post(
        "/admin/configuration/import",
        json=_import_bundle(
            model_enabled=False,
            route_upstream_model="import-owned-upstream-model",
            route_weight=777,
        ),
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["routes_updated"] == 1

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/pricing":
            # Providers without a new-api style price list simply skip the price fill.
            return httpx.Response(404, json={"success": False}, request=request)
        assert request.url.path == "/v1/models"
        return httpx.Response(
            200,
            json={"data": [{"id": "import-model"}], "has_more": False},
            request=request,
        )

    class HttpClientFactory:
        def __init__(self, client: httpx.AsyncClient) -> None:
            self.client = client

        async def client_for(
            self,
            url: str | httpx.URL,
            *,
            provider_id: int | None = None,
            proxy_config_encrypted: bytes | None = None,
        ) -> httpx.AsyncClient:
            return self.client

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream_client:
        sync_result = await sync_provider_models(
            provider.id,
            session=session,
            http_client_factory=HttpClientFactory(upstream_client),
            settings=admin_settings,
        )

    await session.refresh(route)
    assert sync_result.updated_routes == 0
    assert route.source is RouteSource.MANUAL
    assert route.upstream_model == "import-owned-upstream-model"
    assert route.weight == 777
    assert route.enabled is False
    assert route.runtime_state is RouteRuntimeState.OPEN
    assert route.consecutive_failures == 7
    assert route.disabled_until == disabled_until
    assert route.last_error_code == "upstream_failure"
    assert route.last_error_at == last_error_at


async def test_admin_import_rejects_invalid_bundle_and_dangling_route_references(
    admin_client: AsyncClient,
) -> None:
    invalid_format = await admin_client.post(
        "/admin/configuration/import",
        json={"format": "wrong-format", "version": 1, "providers": [], "models": []},
    )
    invalid_version = await admin_client.post(
        "/admin/configuration/import",
        json={"format": "ai-gateway.catalog", "version": 3, "providers": [], "models": []},
    )
    dangling_route = await admin_client.post(
        "/admin/configuration/import",
        json={
            "format": "ai-gateway.catalog",
            "version": 1,
            "providers": [],
            "models": [
                {
                    "canonical_name": "dangling-model",
                    "display_name": "Dangling Model",
                    "routes": [
                        {
                            "provider": "missing-provider",
                            "upstream_model": "missing-upstream-model",
                            "weight": 1,
                            "enabled": True,
                        }
                    ],
                }
            ],
        },
    )

    assert invalid_format.status_code == 422
    assert invalid_version.status_code == 422
    assert dangling_route.status_code == 422


async def test_catalog_export_and_import_preserve_max_precision_prices(
    admin_client: AsyncClient,
    session: AsyncSession,
) -> None:
    exact_price = Decimal("999999999999.12345678")
    model = Model(
        canonical_name="max-precision-model",
        display_name="Max Precision Model",
        input_price_per_million=exact_price,
        output_price_per_million=exact_price,
        cache_read_price_per_million=exact_price,
        cache_write_price_per_million=exact_price,
    )
    session.add(model)
    await session.flush()

    exported = await admin_client.get("/admin/configuration/export")

    assert exported.status_code == 200, exported.text
    assert b"999999999999.12345678" in exported.content
    imported = await admin_client.post(
        "/admin/configuration/import",
        content=exported.content,
        headers={"Content-Type": "application/json"},
    )
    assert imported.status_code == 200, imported.text
    await session.refresh(model)
    assert model.input_price_per_million == exact_price
    assert model.output_price_per_million == exact_price
    assert model.cache_read_price_per_million == exact_price
    assert model.cache_write_price_per_million == exact_price


async def test_admin_import_requires_explicit_format_and_version(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post(
        "/admin/configuration/import",
        json={"providers": [], "models": []},
    )

    assert response.status_code == 422


async def test_admin_import_rejects_obsolete_alias_field(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post(
        "/admin/configuration/import",
        json={
            "format": "ai-gateway.catalog",
            "version": 1,
            "providers": [],
            "models": [
                {
                    "canonical_name": "duplicate-alias-model",
                    "display_name": "Duplicate Alias Model",
                    "aliases": [
                        {"alias": "same-alias", "enabled": True},
                        {"alias": "same-alias", "enabled": False},
                    ],
                }
            ],
        },
    )

    assert response.status_code == 422
    assert any(
        error["loc"][-1] == "aliases" and error["type"] == "extra_forbidden"
        for error in response.json()["detail"]
    )


async def test_catalog_export_and_import_round_trip_balance_configuration(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    provider = Provider(
        name="balance-provider",
        credential_encrypted=encrypt_secret('{"api_key":"upstream"}', settings=admin_settings),
        balance_query_type=BalanceQueryType.CUSTOM,
        balance_query_config_encrypted=encrypt_secret(
            '{"path":"/api/balance","amount_path":"data.quota","api_key":"balance-secret"}',
            settings=admin_settings,
        ),
        balance_auto_sync=True,
        balance_sync_interval_seconds=600,
        balance_amount=Decimal("4.50000000"),
        balance_currency="USD",
        last_balance_sync_at=datetime(2026, 9, 22, 10, 0, 0),
    )
    session.add(provider)
    await session.flush()

    exported = await admin_client.get(
        "/admin/configuration/export", params={"include_secrets": "true"}
    )

    assert exported.status_code == 200, exported.text
    exported_provider = exported.json()["providers"][0]
    assert exported_provider["balance_query_type"] == "custom"
    assert exported_provider["balance_auto_sync"] is True
    assert exported_provider["balance_sync_interval_seconds"] == 600
    assert exported_provider["balance_config"]["api_key"] == "balance-secret"
    assert "balance_amount" not in exported_provider

    await session.delete(provider)
    await session.flush()
    imported = await admin_client.post(
        "/admin/configuration/import",
        content=exported.content,
        headers={"Content-Type": "application/json"},
    )

    assert imported.status_code == 200, imported.text
    assert imported.json()["providers_created"] == 1
    assert imported.json()["providers_updated"] == 0
    restored = await session.scalar(select(Provider).where(Provider.name == "balance-provider"))
    assert restored is not None
    assert restored.balance_query_type is BalanceQueryType.CUSTOM
    assert restored.balance_auto_sync is True
    assert restored.balance_sync_interval_seconds == 600
    assert stored_balance_mapping(restored, admin_settings)["api_key"] == "balance-secret"
    assert restored.balance_amount is None
    assert restored.last_balance_sync_at is None


async def test_catalog_import_keeps_stored_balance_secrets_when_redacted(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    provider = Provider(
        name="redacted-balance-provider",
        credential_encrypted=encrypt_secret("{}", settings=admin_settings),
        balance_query_type=BalanceQueryType.NEW_API,
        balance_query_config_encrypted=encrypt_secret(
            '{"api_key":"stored-balance-secret","user_id":"9"}',
            settings=admin_settings,
        ),
    )
    session.add(provider)
    await session.flush()

    exported = await admin_client.get("/admin/configuration/export")

    assert exported.status_code == 200, exported.text
    exported_provider = exported.json()["providers"][0]
    assert "balance_config" not in exported_provider
    bundle = exported.json()
    bundle["providers"][0]["balance_auto_sync"] = True
    imported = await admin_client.post("/admin/configuration/import", json=bundle)

    assert imported.status_code == 200, imported.text
    await session.refresh(provider)
    assert provider.balance_auto_sync is True
    mapping = stored_balance_mapping(provider, admin_settings)
    assert mapping["api_key"] == "stored-balance-secret"
    assert mapping["user_id"] == "9"


async def test_catalog_import_rejects_incomplete_balance_configuration(
    admin_client: AsyncClient,
    admin_settings,
    session: AsyncSession,
) -> None:
    provider = Provider(
        name="incomplete-balance-provider",
        credential_encrypted=encrypt_secret("{}", settings=admin_settings),
    )
    session.add(provider)
    await session.flush()
    bundle = {
        "format": "ai-gateway.catalog",
        "version": 1,
        "providers": [
            {
                "name": "incomplete-balance-provider",
                "model_sync_interval_seconds": 3600,
                "balance_query_type": "custom",
                "balance_config": {"path": "/api/balance"},
                "protocols": [],
            }
        ],
        "models": [],
    }

    rejected = await admin_client.post("/admin/configuration/import", json=bundle)

    assert rejected.status_code == 422, rejected.json()
    assert rejected.json()["detail"]["code"] == "catalog_import_invalid"


async def test_responses_url_and_lifetime_prices_survive_catalog_import_export(
    admin_client: AsyncClient,
) -> None:
    bundle = _import_bundle()
    protocol = bundle["providers"][0]["protocols"][0]
    protocol["responses_websocket_url"] = "wss://import-provider.example/v1/responses"
    protocol["supports_responses"] = True
    model = bundle["models"][0]
    model["routes"][0]["enabled"] = False
    model["category"] = "自定义分类"
    model["routes"][0]["manually_disabled"] = True
    model["cache_write_30m_price_per_million"] = 0
    model["cache_write_12h_price_per_million"] = 5
    model["price_tiers"] = [
        {
            "max_input_tokens": None,
            "input_price_per_million": 2,
            "output_price_per_million": 3,
            "cache_write_30m_price_per_million": 0,
            "cache_write_12h_price_per_million": 5,
        }
    ]
    imported = await admin_client.post("/admin/configuration/import", json=bundle)
    assert imported.status_code == 200, imported.text
    exported = (await admin_client.get("/admin/configuration/export")).json()
    actual_model = next(
        item for item in exported["models"] if item["canonical_name"] == model["canonical_name"]
    )
    assert actual_model["cache_write_30m_price_per_million"] == 0
    assert actual_model["category"] == "自定义分类"
    assert actual_model["cache_write_12h_price_per_million"] == 5
    assert actual_model["routes"][0]["enabled"] is False
    assert actual_model["routes"][0]["manually_disabled"] is True
    assert actual_model["price_tiers"][0]["cache_write_30m_price_per_million"] == 0
    actual_provider = next(
        item for item in exported["providers"] if item["name"] == "import-provider"
    )
    actual_protocol = next(
        item for item in actual_provider["protocols"] if item["protocol"] == "openai"
    )
    assert actual_protocol["responses_websocket_url"] == protocol["responses_websocket_url"]
    second = await admin_client.post("/admin/configuration/import", json=exported)
    assert second.status_code == 200, second.text
    assert (await admin_client.get("/admin/configuration/export")).json() == exported
