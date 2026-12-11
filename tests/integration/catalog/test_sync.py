from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

import httpx
import orjson
import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import selectinload

from ai_gateway.admin.model_sync import (
    _apply_discovered_models,
    discover_provider_models,
    sync_provider_models,
)
from ai_gateway.core.config import Settings, get_settings
from ai_gateway.core.enums import Protocol, RouteRuntimeState, RouteSource
from ai_gateway.core.security import encrypt_secret, hash_password, issue_access_token
from ai_gateway.db.models import (
    Account,
    ApiKey,
    Model,
    ModelAlias,
    ModelRoute,
    Provider,
    ProviderModel,
    ProviderProtocol,
    SessionRouteAffinity,
    User,
)
from ai_gateway.db.session import get_session
from ai_gateway.main import create_app


class FakeHttpClientFactory:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.urls: list[str] = []

    async def client_for(
        self,
        url: str | httpx.URL,
        *,
        provider_id: int | None = None,
        proxy_config_encrypted: bytes | None = None,
    ) -> httpx.AsyncClient:
        self.urls.append(str(url))
        return self.client


@pytest.mark.parametrize("code", [1205, 1213, 2006])
async def test_sync_retries_only_transient_database_write_errors(
    test_engine: AsyncEngine,
    sync_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    code: int,
) -> None:
    from ai_gateway.admin import model_sync

    provider = _provider(sync_settings, name=f"sync-write-retry-{code}")
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    async with sessions() as setup:
        setup.add(provider)
        await setup.commit()
        provider_id = provider.id
    original = model_sync._apply_discovered_models
    attempts = 0

    async def apply_with_failure(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("write", {}, Exception(code, "injected DB failure"))
        return await original(*args, **kwargs)

    monkeypatch.setattr(model_sync, "_apply_discovered_models", apply_with_failure)

    def handler(request):
        if request.url.path == "/api/pricing":
            return httpx.Response(404, request=request)
        return httpx.Response(
            200, request=request, json={"data": [{"id": "retry-native"}], "has_more": False}
        )

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            async with sessions() as working:
                if code == 2006:
                    with pytest.raises(OperationalError):
                        await sync_provider_models(
                            provider_id,
                            session=working,
                            settings=sync_settings,
                            http_client_factory=FakeHttpClientFactory(client),
                        )
                    assert attempts == 1
                else:
                    result = await sync_provider_models(
                        provider_id,
                        session=working,
                        settings=sync_settings,
                        http_client_factory=FakeHttpClientFactory(client),
                    )
                    assert result.created_provider_models == 1
                    assert attempts == 2
    finally:
        async with sessions() as cleanup:
            await cleanup.execute(delete(ModelRoute).where(ModelRoute.provider_id == provider_id))
            await cleanup.execute(
                delete(ProviderModel).where(ProviderModel.provider_id == provider_id)
            )
            await cleanup.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id == provider_id)
            )
            await cleanup.execute(delete(Provider).where(Provider.id == provider_id))
            await cleanup.commit()


@pytest.fixture
def sync_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        jwt_secret="model-sync-integration-jwt-secret",
        encryption_key=Fernet.generate_key().decode(),
    )


def _encrypted_json(value: dict[str, str], settings: Settings) -> bytes:
    return encrypt_secret(orjson.dumps(value).decode(), settings=settings)


def _provider(
    settings: Settings,
    *,
    name: str,
    protocols: tuple[Protocol, ...] = (Protocol.OPENAI,),
    enabled: bool = True,
    auto_load_models: bool = True,
) -> Provider:
    return Provider(
        name=name,
        credential_encrypted=_encrypted_json({"api_key": "sync-secret"}, settings),
        enabled=enabled,
        auto_load_models=auto_load_models,
        model_sync_interval_seconds=60,
        protocols=[
            ProviderProtocol(
                protocol=protocol,
                base_url=f"https://{protocol.value}.example/v1"
                if protocol is Protocol.OPENAI
                else f"https://{protocol.value}.example",
                enabled=True,
            )
            for protocol in protocols
        ],
    )


def _json_response(request: httpx.Request, payload: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, json=payload, request=request)


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["discover", "sync"])
async def test_model_discovery_releases_orm_connection_during_upstream_io(
    test_engine: AsyncEngine,
    sync_settings: Settings,
    operation: str,
) -> None:
    database_url = test_engine.url.render_as_string(hide_password=False)
    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.1,
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    provider_name = f"pool-discovery-{operation}-{uuid4().hex}"
    async with sessions() as setup_session:
        provider = _provider(sync_settings, name=provider_name)
        setup_session.add(provider)
        await setup_session.commit()
        provider_id = provider.id

    def handler(request: httpx.Request) -> httpx.Response:
        checked_out = engine.sync_engine.pool.checkedout()  # type: ignore[attr-defined]
        assert checked_out == 0, "ORM connection was retained across upstream discovery I/O"
        return _json_response(request, {"data": [], "has_more": False})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        async with sessions() as discovery_session:
            if operation == "discover":
                await discover_provider_models(
                    provider_id,
                    session=discovery_session,
                    http_client_factory=FakeHttpClientFactory(upstream_client),
                    settings=sync_settings,
                    release_connection_before_discovery=True,
                )
            else:
                await sync_provider_models(
                    provider_id,
                    session=discovery_session,
                    http_client_factory=FakeHttpClientFactory(upstream_client),
                    settings=sync_settings,
                    release_connection_before_discovery=True,
                )
    finally:
        await upstream_client.aclose()
        async with sessions() as cleanup_session:
            await cleanup_session.execute(
                delete(ModelRoute).where(ModelRoute.provider_id == provider_id)
            )
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id == provider_id)
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id == provider_id))
            await cleanup_session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_scheduler_retains_only_advisory_lock_connection_during_discovery(
    test_engine: AsyncEngine,
    sync_settings: Settings,
) -> None:
    from ai_gateway.catalog.scheduler import ModelSyncScheduler

    database_url = test_engine.url.render_as_string(hide_password=False)
    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=0,
        pool_timeout=0.1,
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    provider_name = f"scheduler-pool-discovery-{uuid4().hex}"
    async with sessions() as setup_session:
        provider = _provider(sync_settings, name=provider_name)
        setup_session.add(provider)
        await setup_session.commit()
        provider_id = provider.id

    def handler(request: httpx.Request) -> httpx.Response:
        checked_out = engine.sync_engine.pool.checkedout()  # type: ignore[attr-defined]
        assert checked_out == 1, "scheduler retained an ORM connection in addition to GET_LOCK"
        return _json_response(request, {"data": [], "has_more": False})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    scheduler = ModelSyncScheduler(
        engine=engine,
        session_factory=sessions,
        http_client_factory=FakeHttpClientFactory(upstream_client),
        settings=sync_settings,
    )
    try:
        await scheduler.run_once()
    finally:
        await upstream_client.aclose()
        async with sessions() as cleanup_session:
            await cleanup_session.execute(
                delete(ModelRoute).where(ModelRoute.provider_id == provider_id)
            )
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id == provider_id)
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id == provider_id))
            await cleanup_session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_sync_does_not_resolve_discovered_model_ids_through_aliases(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-idempotent")
    alias_model = Model(
        canonical_name="alias-target",
        display_name="Alias Target",
        aliases=[ModelAlias(alias="alias-native")],
    )
    found_model = Model(canonical_name="native-found", display_name="Found")
    missing_model = Model(canonical_name="native-missing", display_name="Missing")
    manual_model = Model(canonical_name="manual-model", display_name="Manual")
    provider.routes.extend(
        [
            ModelRoute(
                model=found_model,
                upstream_model="stale-upstream-name",
                enabled=False,
                source=RouteSource.DISCOVERED,
            ),
            ModelRoute(
                model=missing_model,
                upstream_model="native-missing",
                enabled=True,
                source=RouteSource.DISCOVERED,
            ),
            ModelRoute(
                model=manual_model,
                upstream_model="manual-upstream",
                enabled=True,
                source=RouteSource.MANUAL,
            ),
        ]
    )
    session.add_all([provider, alias_model])
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/pricing":
            # Providers without a new-api style price list simply skip the price fill.
            return httpx.Response(404, json={"success": False}, request=request)
        assert request.url.path == "/v1/models"
        return _json_response(
            request,
            {
                "data": [
                    {"id": "native-found"},
                    {"id": "alias-native"},
                    {"id": "native-new"},
                ],
                "has_more": False,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        factory = FakeHttpClientFactory(client)
        first = await sync_provider_models(
            provider.id,
            session=session,
            http_client_factory=factory,
            settings=sync_settings,
        )
        second = await sync_provider_models(
            provider.id,
            session=session,
            http_client_factory=factory,
            settings=sync_settings,
        )

    models = list(
        await session.scalars(
            select(Model).options(selectinload(Model.aliases)).order_by(Model.canonical_name)
        )
    )
    routes = list(
        await session.scalars(
            select(ModelRoute)
            .where(ModelRoute.provider_id == provider.id)
            .order_by(ModelRoute.upstream_model)
        )
    )
    model_names = [model.canonical_name for model in models]
    routes_by_model = {route.model.canonical_name: route for route in routes}
    provider_models = list(
        await session.scalars(
            select(ProviderModel).where(
                ProviderModel.provider_id == provider.id,
            )
        )
    )

    assert first.discovered_models == 3
    assert second.discovered_models == 3
    assert model_names.count("alias-native") == 0
    assert model_names.count("native-new") == 0
    assert first.created_provider_models == 3
    assert second.created_provider_models == 0
    assert {item.upstream_name for item in provider_models} == {
        "native-found",
        "alias-native",
        "native-new",
    }
    assert [alias.alias for alias in alias_model.aliases] == ["alias-native"]
    assert set(routes_by_model) == {"native-found", "native-missing", "manual-model"}
    assert routes_by_model["native-found"].upstream_model == "native-found"
    assert routes_by_model["native-found"].enabled is True
    assert routes_by_model["native-missing"].enabled is False
    assert routes_by_model["manual-model"].upstream_model == "manual-upstream"
    assert routes_by_model["manual-model"].enabled is True
    assert routes_by_model["manual-model"].source is RouteSource.MANUAL
    assert provider.last_model_sync_at is not None
    discovery_urls = [url for url in factory.urls if url.endswith("/v1/models")]
    assert discovery_urls == ["https://openai.example/v1/models"] * 2


@pytest.mark.asyncio
async def test_sync_does_not_reenable_an_administrator_disabled_discovered_route(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-manual-route-disable")
    model = Model(canonical_name="sync-manual-disabled", display_name="Manual disable")
    route = ModelRoute(
        model=model,
        provider=provider,
        upstream_model="sync-manual-disabled",
        enabled=False,
        manually_disabled=True,
        source=RouteSource.DISCOVERED,
    )
    session.add_all((provider, route))
    await session.flush()

    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: [model.canonical_name]},
        session=session,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
    )
    await session.refresh(route)

    assert route.enabled is False
    assert route.manually_disabled is True


@pytest.mark.asyncio
async def test_sync_without_enabled_protocol_does_not_treat_routes_as_disappeared(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-disabled-protocol")
    provider.protocols[0].enabled = False
    public = Model(canonical_name="offline-protocol-model", display_name="Offline")
    route = ModelRoute(
        model=public,
        provider=provider,
        upstream_model="offline-native",
        source=RouteSource.DISCOVERED,
    )
    session.add(route)
    await session.flush()
    async with httpx.AsyncClient(trust_env=False) as client:
        result = await sync_provider_models(
            provider.id,
            session=session,
            settings=sync_settings,
            http_client_factory=FakeHttpClientFactory(client),
        )
    await session.refresh(route)
    assert result.discovered_models == 0
    assert route.enabled is True


@pytest.mark.asyncio
async def test_sync_updates_discovered_routes_disables_missing_and_restores_without_touching_manual(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-route-lifecycle")
    public = Model(canonical_name="discovered-name", display_name="Discovered")
    missing = Model(canonical_name="missing-name", display_name="Missing")
    manual = Model(canonical_name="manual-name", display_name="Manual")
    discovered = ModelRoute(
        model=public,
        provider=provider,
        upstream_model="stale-name",
        weight=321,
        source=RouteSource.DISCOVERED,
        enabled=True,
        consecutive_failures=4,
    )
    disappeared = ModelRoute(
        model=missing,
        provider=provider,
        upstream_model="missing-name",
        weight=222,
        source=RouteSource.DISCOVERED,
        enabled=True,
        consecutive_failures=7,
    )
    manual_route = ModelRoute(
        model=manual,
        provider=provider,
        upstream_model="manual-name",
        weight=111,
        source=RouteSource.MANUAL,
        enabled=True,
    )
    session.add_all([provider, discovered, disappeared, manual_route])
    await session.flush()
    route_ids = {"discovered": discovered.id, "missing": disappeared.id, "manual": manual_route.id}

    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["discovered-name"]},
        session=session,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
    )
    await session.refresh(discovered)
    await session.refresh(disappeared)
    await session.refresh(manual_route)
    assert discovered.id == route_ids["discovered"]
    assert discovered.upstream_model == "discovered-name"
    assert discovered.provider_model_id is not None
    assert discovered.weight == 321
    assert discovered.consecutive_failures == 4
    assert disappeared.enabled is False
    assert disappeared.weight == 222
    assert disappeared.consecutive_failures == 7
    assert manual_route.enabled is True
    assert manual_route.upstream_model == "manual-name"

    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["discovered-name", "missing-name"]},
        session=session,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
    )
    await session.refresh(disappeared)
    assert disappeared.enabled is True

    disappeared.manually_disabled = True
    disappeared.enabled = False
    await session.flush()
    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["missing-name"]},
        session=session,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
    )
    await session.refresh(disappeared)
    assert disappeared.enabled is False


@pytest.mark.asyncio
async def test_selective_sync_does_not_disable_unselected_discovered_route(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-selective-route")
    first = Model(canonical_name="selected-name", display_name="Selected")
    second = Model(canonical_name="unselected-name", display_name="Unselected")
    selected_route = ModelRoute(
        model=first,
        provider=provider,
        upstream_model="selected-name",
        source=RouteSource.DISCOVERED,
    )
    unselected_route = ModelRoute(
        model=second,
        provider=provider,
        upstream_model="unselected-name",
        source=RouteSource.DISCOVERED,
    )
    session.add_all([provider, selected_route, unselected_route])
    await session.flush()
    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["selected-name"]},
        session=session,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
        selected_models=["selected-name"],
    )
    await session.refresh(unselected_route)
    assert unselected_route.enabled is True
    assert unselected_route.provider_model_id is None


@pytest.mark.asyncio
async def test_linked_discovered_route_uses_upstream_identity_not_public_name(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="linked-route-sync")
    internal = ProviderModel(provider=provider, upstream_name="native-live")
    public = Model(canonical_name="public-selector", display_name="Public")
    failure_at = datetime(2026, 12, 1)
    route = ModelRoute(
        model=public,
        provider=provider,
        provider_model=internal,
        upstream_model="stale-upstream",
        source=RouteSource.DISCOVERED,
        weight=321,
        runtime_state=RouteRuntimeState.OPEN,
        consecutive_failures=7,
        disabled_until=failure_at,
        last_error_code="upstream_timeout",
        last_error_at=failure_at,
    )
    session.add(route)
    await session.flush()
    route_id, internal_id = route.id, internal.id
    user = User(email="sync-affinity@example.test", password_hash="unused")
    key = ApiKey(user=user, name="sync", key_prefix="sync", key_hash=sha256(b"sync-key").digest())
    session.add(key)
    await session.flush()
    binding = SessionRouteAffinity(
        api_key_id=key.id,
        affinity_hash=sha256(b"session").digest(),
        provider_id=provider.id,
        expires_at=failure_at + timedelta(days=1),
        updated_at=failure_at,
    )
    session.add(binding)
    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["native-live"]},
        session=session,
        clock=lambda: failure_at,
    )
    await session.refresh(route)
    assert (route.id, route.weight, route.provider_model_id, route.upstream_model) == (
        route_id,
        321,
        internal_id,
        "native-live",
    )
    assert (
        route.runtime_state,
        route.consecutive_failures,
        route.disabled_until,
        route.last_error_code,
        route.last_error_at,
    ) == (RouteRuntimeState.OPEN, 7, failure_at, "upstream_timeout", failure_at)
    # The same public selector on a different upstream must not rebind this existing identity.
    await _apply_discovered_models(
        provider.id,
        discovered_by_protocol={provider.protocols[0].id: ["public-selector"]},
        session=session,
        clock=lambda: failure_at,
    )
    await session.refresh(route)
    assert route.enabled is False
    assert (route.provider_model_id, route.upstream_model) == (internal_id, "native-live")
    await session.refresh(binding)
    assert (binding.provider_id, binding.expires_at, binding.updated_at) == (
        provider.id,
        failure_at + timedelta(days=1),
        failure_at,
    )


@pytest.mark.asyncio
async def test_sync_prefers_openai_discovery_when_multiple_protocols_are_enabled(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(
        sync_settings,
        name="sync-openai-preferred",
        protocols=(Protocol.OPENAI, Protocol.CLAUDE),
    )
    session.add(provider)
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/pricing":
            return httpx.Response(404, json={"success": False}, request=request)
        assert request.url == "https://openai.example/v1/models"
        return _json_response(
            request,
            {"data": [{"id": "openai-discovered"}], "has_more": False},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        factory = FakeHttpClientFactory(client)
        result = await sync_provider_models(
            provider.id,
            session=session,
            http_client_factory=factory,
            settings=sync_settings,
        )

    routes = list(
        await session.scalars(select(ModelRoute).where(ModelRoute.provider_id == provider.id))
    )
    assert result.discovered_models == 1
    assert factory.urls == [
        "https://openai.example/v1/models",
        "https://openai.example/v1",
    ]
    assert routes == []
    assert result.created_provider_models == 1
    provider_model = await session.scalar(
        select(ProviderModel).where(
            ProviderModel.provider_id == provider.id,
            ProviderModel.upstream_name == "openai-discovered",
        )
    )
    assert provider_model is not None


@pytest.mark.asyncio
async def test_discovery_endpoint_logic_prefers_openai_when_multiple_protocols_are_enabled(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(
        sync_settings,
        name="discover-openai-preferred",
        protocols=(Protocol.OPENAI, Protocol.CLAUDE),
    )
    session.add(provider)
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://openai.example/v1/models"
        return _json_response(
            request,
            {"data": [{"id": "openai-discovered"}], "has_more": False},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        factory = FakeHttpClientFactory(client)
        result = await discover_provider_models(
            provider.id,
            session=session,
            http_client_factory=factory,
            settings=sync_settings,
        )

    assert result == {"openai": ["openai-discovered"]}
    assert factory.urls == ["https://openai.example/v1/models"]


@pytest.mark.asyncio
async def test_failed_discovery_does_not_apply_catalog_changes(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-atomic-failure")
    stale_model = Model(canonical_name="stale-discovered", display_name="Stale")
    provider.routes.append(
        ModelRoute(
            model=stale_model,
            upstream_model="stale-discovered",
            source=RouteSource.DISCOVERED,
            enabled=True,
        )
    )
    session.add(provider)
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "temporary"}, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await sync_provider_models(
                provider.id,
                session=session,
                http_client_factory=FakeHttpClientFactory(client),
                settings=sync_settings,
            )

    assert provider.routes[0].enabled is True
    assert provider.last_model_sync_at is None


@pytest.mark.asyncio
async def test_concurrent_providers_share_one_new_canonical_model(
    test_engine: AsyncEngine,
    sync_settings: Settings,
) -> None:
    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    suffix = str(datetime.now(UTC).timestamp()).replace(".", "-")
    upstream_name = f"shared-upstream-model-{suffix}"
    providers = [
        _provider(sync_settings, name=f"concurrent-provider-a-{suffix}"),
        _provider(sync_settings, name=f"concurrent-provider-b-{suffix}"),
    ]
    async with session_factory() as setup_session:
        setup_session.add_all(providers)
        await setup_session.commit()
        provider_ids = [provider.id for provider in providers]

    def handler(request: httpx.Request) -> httpx.Response:
        return _json_response(
            request,
            {"data": [{"id": upstream_name}], "has_more": False},
        )

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            factory = FakeHttpClientFactory(client)
            async with session_factory() as first_session, session_factory() as second_session:
                results = await asyncio.gather(
                    sync_provider_models(
                        provider_ids[0],
                        session=first_session,
                        http_client_factory=factory,
                        settings=sync_settings,
                    ),
                    sync_provider_models(
                        provider_ids[1],
                        session=second_session,
                        http_client_factory=factory,
                        settings=sync_settings,
                    ),
                )

        async with session_factory() as verification_session:
            models = list(
                await verification_session.scalars(
                    select(ProviderModel).where(
                        ProviderModel.provider_id.in_(provider_ids),
                        ProviderModel.upstream_name == upstream_name,
                    )
                )
            )
            routes = list(
                await verification_session.scalars(
                    select(ModelRoute).where(ModelRoute.provider_id.in_(provider_ids))
                )
            )

        assert [result.provider_id for result in results] == provider_ids
        assert len(models) == 2
        assert {model.provider_id for model in models} == set(provider_ids)
        assert routes == []
    finally:
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(
                delete(ModelRoute).where(ModelRoute.provider_id.in_(provider_ids))
            )
            await cleanup_session.execute(
                delete(ProviderModel).where(ProviderModel.provider_id.in_(provider_ids))
            )
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id.in_(provider_ids))
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id.in_(provider_ids)))
            await cleanup_session.commit()


@pytest.mark.asyncio
async def test_sync_endpoint_uses_app_owned_http_factory(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="sync-endpoint")
    admin = User(
        email="sync-admin@example.com",
        password_hash=hash_password("sync-admin-password"),
        role="admin",
        account=Account(),
    )
    session.add_all([provider, admin])
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        return _json_response(
            request,
            {"data": [{"id": "endpoint-model"}], "has_more": False},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream_client:
        factory = FakeHttpClientFactory(upstream_client)
        app = create_app(sync_settings)
        app.state.http_client_factory = factory

        async def override_session() -> AsyncIterator[AsyncSession]:
            yield session

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_settings] = lambda: sync_settings
        token = issue_access_token(user_id=admin.id, settings=sync_settings)
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"authorization": f"Bearer {token}"},
        ) as client:
            response = await client.post(f"/admin/providers/{provider.id}/sync-models")

    assert response.status_code == 200, response.text
    assert response.json()["provider_id"] == provider.id
    assert response.json()["discovered_models"] == 1
    assert factory.urls == [
        "https://openai.example/v1/models",
        "https://openai.example/v1",
    ]
    assert response.json()["created_provider_models"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "endpoint"),
    [("GET", "discover-models"), ("POST", "sync-models")],
)
async def test_model_sync_endpoints_log_upstream_failure_at_warning_level(
    session: AsyncSession,
    sync_settings: Settings,
    caplog: pytest.LogCaptureFixture,
    method: str,
    endpoint: str,
) -> None:
    provider = _provider(sync_settings, name="discovery-warning")
    admin = User(
        email="discovery-warning-admin@example.com",
        password_hash=hash_password("discovery-warning-admin-password"),
        role="admin",
        account=Account(),
    )
    session.add_all([provider, admin])
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "temporary"}, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream_client:
        app = create_app(sync_settings)
        app.state.http_client_factory = FakeHttpClientFactory(upstream_client)

        async def override_session() -> AsyncIterator[AsyncSession]:
            yield session

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_settings] = lambda: sync_settings
        token = issue_access_token(user_id=admin.id, settings=sync_settings)
        caplog.set_level(logging.WARNING, logger="uvicorn")
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"authorization": f"Bearer {token}"},
        ) as client:
            response = await client.request(
                method,
                f"/admin/providers/{provider.id}/{endpoint}",
            )

    records = [record for record in caplog.records if record.name == "uvicorn"]
    assert response.status_code == 502
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert f"provider_id={provider.id}" in records[0].getMessage()
    assert "HTTPStatusError" in records[0].getMessage()
    assert "503 Service Unavailable" in records[0].getMessage()
    assert "https://openai.example/v1/models" in records[0].getMessage()


@pytest.mark.asyncio
async def test_discovery_endpoint_returns_sanitized_upstream_error_detail(
    session: AsyncSession,
    sync_settings: Settings,
) -> None:
    provider = _provider(sync_settings, name="discovery-error-detail")
    admin = User(
        email="discovery-error-detail-admin@example.com",
        password_hash=hash_password("discovery-error-detail-admin-password"),
        role="admin",
        account=Account(),
    )
    session.add_all([provider, admin])
    await session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": {
                    "message": "Incorrect API key",
                    "type": "authentication_error",
                    "api_key": "sk-upstream-secret-value",
                }
            },
            request=request,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream_client:
        app = create_app(sync_settings)
        app.state.http_client_factory = FakeHttpClientFactory(upstream_client)

        async def override_session() -> AsyncIterator[AsyncSession]:
            yield session

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_settings] = lambda: sync_settings
        token = issue_access_token(user_id=admin.id, settings=sync_settings)
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"authorization": f"Bearer {token}"},
        ) as client:
            response = await client.get(f"/admin/providers/{provider.id}/discover-models")

    assert response.status_code == 502
    assert response.json() == {
        "detail": {
            "code": "model_discovery_failed",
            "message": (
                "Upstream provider returned 401 Unauthorized: "
                '{"error":{"message":"Incorrect API key","type":"authentication_error",'
                '"api_key":"[REDACTED]"}}'
            ),
        }
    }
    assert "sk-upstream-secret-value" not in response.text


@pytest.mark.asyncio
async def test_custom_app_scopes_endpoint_and_scheduler_dependencies(
    test_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ai_gateway import main as main_module
    from ai_gateway.db import session as db_session_module

    database_url = test_engine.url.render_as_string(hide_password=False)
    custom_settings = Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret="custom-app-jwt-secret-at-least-32-bytes",
        encryption_key=Fernet.generate_key().decode(),
    )
    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    suffix = str(datetime.now(UTC).timestamp()).replace(".", "-")
    async with session_factory() as setup_session:
        provider = _provider(custom_settings, name=f"custom-app-provider-{suffix}")
        admin = User(
            email=f"custom-app-admin-{suffix}@example.com",
            password_hash=hash_password("custom-app-password"),
            role="admin",
            account=Account(),
        )
        setup_session.add_all([provider, admin])
        await setup_session.commit()
        provider_id = provider.id
        admin_id = admin.id

    factory_instances: list[AppHttpClientFactory] = []
    scheduler_instances: list[CapturingScheduler] = []

    class AppHttpClientFactory:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings
            self.urls: list[str] = []
            self.client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: _json_response(
                        request,
                        {"data": [{"id": f"custom-app-model-{suffix}"}], "has_more": False},
                    )
                )
            )
            factory_instances.append(self)

        async def client_for(
            self,
            url: str | httpx.URL,
            *,
            provider_id: int | None = None,
            proxy_config_encrypted: bytes | None = None,
        ) -> httpx.AsyncClient:
            self.urls.append(str(url))
            return self.client

        async def aclose(self) -> None:
            await self.client.aclose()

    class CapturingScheduler:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs
            self.stopped = asyncio.Event()
            scheduler_instances.append(self)

        async def run(self) -> None:
            await self.stopped.wait()

        def stop(self) -> None:
            self.stopped.set()

    def forbidden_global_session_factory() -> object:
        pytest.fail("custom app endpoint must not use the global session factory")

    monkeypatch.setattr(main_module, "HttpClientFactory", AppHttpClientFactory)
    monkeypatch.setattr(main_module, "ModelSyncScheduler", CapturingScheduler)
    monkeypatch.setattr(
        db_session_module,
        "get_session_factory",
        forbidden_global_session_factory,
    )
    app = create_app(custom_settings)
    token = issue_access_token(user_id=admin_id, settings=custom_settings)

    try:
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                headers={"authorization": f"Bearer {token}"},
            ) as client:
                response = await client.post(f"/admin/providers/{provider_id}/sync-models")

            assert response.status_code == 200, response.text
            assert response.json()["discovered_models"] == 1
            assert app.state.settings is custom_settings
            assert app.state.session_factory is not session_factory
            assert factory_instances[0].settings is custom_settings
            assert scheduler_instances[0].kwargs["settings"] is custom_settings
            assert scheduler_instances[0].kwargs["session_factory"] is app.state.session_factory
            assert scheduler_instances[0].kwargs["http_client_factory"] is factory_instances[0]
    finally:
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(
                delete(ModelRoute).where(ModelRoute.provider_id == provider_id)
            )
            await cleanup_session.execute(
                delete(Model).where(Model.canonical_name == f"custom-app-model-{suffix}")
            )
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id == provider_id)
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id == provider_id))
            await cleanup_session.execute(delete(Account).where(Account.user_id == admin_id))
            await cleanup_session.execute(delete(User).where(User.id == admin_id))
            await cleanup_session.commit()


@pytest.mark.asyncio
async def test_two_schedulers_use_mysql_lock_to_run_only_one_sync(
    test_engine: AsyncEngine,
    sync_settings: Settings,
) -> None:
    from ai_gateway.catalog.scheduler import ModelSyncScheduler

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    unique_name = f"scheduler-lock-{datetime.now(UTC).timestamp()}"
    async with session_factory() as setup_session:
        provider = _provider(sync_settings, name=unique_name)
        provider.last_model_sync_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)
        setup_session.add(provider)
        await setup_session.commit()
        provider_id = provider.id

    entered = asyncio.Event()
    release = asyncio.Event()
    sync_calls: list[int] = []

    async def fake_sync(provider_id: int, **_: Any) -> object:
        sync_calls.append(provider_id)
        entered.set()
        await release.wait()
        return object()

    factory = FakeHttpClientFactory(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    )
    scheduler_a = ModelSyncScheduler(
        engine=test_engine,
        session_factory=session_factory,
        http_client_factory=factory,
        settings=sync_settings,
        sync_provider=fake_sync,
    )
    scheduler_b = ModelSyncScheduler(
        engine=test_engine,
        session_factory=session_factory,
        http_client_factory=factory,
        settings=sync_settings,
        sync_provider=fake_sync,
    )
    first_task = asyncio.create_task(scheduler_a.run_once())
    await asyncio.wait_for(entered.wait(), timeout=2)
    await scheduler_b.run_once()
    release.set()
    await first_task
    await factory.client.aclose()

    try:
        assert sync_calls == [provider_id]
    finally:
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id == provider_id)
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id == provider_id))
            await cleanup_session.commit()


@pytest.mark.asyncio
async def test_scheduler_selects_only_enabled_auto_load_and_due_providers(
    test_engine: AsyncEngine,
    sync_settings: Settings,
) -> None:
    from ai_gateway.catalog.scheduler import ModelSyncScheduler

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    prefix = f"scheduler-due-{datetime.now(UTC).timestamp()}"
    now = datetime.now(UTC).replace(tzinfo=None)
    providers = [
        _provider(sync_settings, name=f"{prefix}-due"),
        _provider(sync_settings, name=f"{prefix}-disabled", enabled=False),
        _provider(sync_settings, name=f"{prefix}-manual", auto_load_models=False),
        _provider(sync_settings, name=f"{prefix}-recent"),
    ]
    providers[-1].last_model_sync_at = now
    async with session_factory() as setup_session:
        setup_session.add_all(providers)
        await setup_session.commit()
        provider_ids = [provider.id for provider in providers]

    sync_calls: list[int] = []

    async def fake_sync(provider_id: int, **_: Any) -> object:
        sync_calls.append(provider_id)
        return object()

    factory = FakeHttpClientFactory(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    )
    scheduler = ModelSyncScheduler(
        engine=test_engine,
        session_factory=session_factory,
        http_client_factory=factory,
        settings=sync_settings,
        sync_provider=fake_sync,
        clock=lambda: now,
    )
    await scheduler.run_once()
    await factory.client.aclose()

    try:
        assert sync_calls == [providers[0].id]
    finally:
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(
                delete(ProviderProtocol).where(ProviderProtocol.provider_id.in_(provider_ids))
            )
            await cleanup_session.execute(delete(Provider).where(Provider.id.in_(provider_ids)))
            await cleanup_session.commit()
