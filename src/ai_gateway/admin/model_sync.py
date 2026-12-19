from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Annotated
from typing import Protocol as TypingProtocol

import httpx
import orjson
from fastapi import APIRouter, Body, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai_gateway.admin.provider_pricing import fill_missing_model_prices
from ai_gateway.audit.redaction import redact_json
from ai_gateway.auth.dependencies import admin_user
from ai_gateway.auth.service import raise_auth_error
from ai_gateway.catalog.discovery import discover_models, discovery_url
from ai_gateway.core.config import Settings, get_settings
from ai_gateway.core.enums import Protocol, RouteSource
from ai_gateway.core.logging import sanitize_log_event
from ai_gateway.db.models import ModelRoute, Provider, ProviderModel, ProviderProtocol, User
from ai_gateway.db.session import get_session

router = APIRouter(prefix="/admin/providers", tags=["admin-providers"])
logger = logging.getLogger("uvicorn")

Session = Annotated[AsyncSession, Depends(get_session)]
AdminUser = Annotated[User, Depends(admin_user)]
AppSettings = Annotated[Settings, Depends(get_settings)]
Clock = Callable[[], datetime]
_SYNC_WRITE_ATTEMPTS = 3
_MAX_UPSTREAM_ERROR_CHARS = 2048


class HttpClientProvider(TypingProtocol):
    async def client_for(
        self,
        url: str | httpx.URL,
        *,
        provider_id: int | None = None,
        proxy_config_encrypted: bytes | None = None,
    ) -> httpx.AsyncClient: ...


@dataclass(frozen=True, slots=True)
class ModelSyncResult:
    provider_id: int
    discovered_models: int
    created_models: int
    created_routes: int
    updated_routes: int
    disabled_routes: int
    prices_filled: int = 0
    created_provider_models: int = 0


@dataclass(frozen=True, slots=True)
class _DiscoveryProviderSnapshot:
    credential_encrypted: bytes
    proxy_config_encrypted: bytes | None


@dataclass(frozen=True, slots=True)
class _DiscoveryProtocolSnapshot:
    id: int
    protocol: Protocol
    base_url: str
    extra_headers_encrypted: bytes | None
    provider: _DiscoveryProviderSnapshot


class SyncProviderNotFoundError(LookupError):
    pass


class DiscoverModelsRequest(BaseModel):
    models: list[str] | None = Field(
        default=None,
        description="Only sync these models. If null/empty, sync all discovered models.",
    )


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@router.get("/{provider_id}/discover-models")
async def discover_provider_models_endpoint(
    provider_id: int,
    request: Request,
    session: Session,
    _: AdminUser,
    settings: AppSettings,
) -> dict[str, list[str]]:
    """Discover available models from the provider without writing to the database."""
    http_client_factory = getattr(request.app.state, "http_client_factory", None)
    if http_client_factory is None:
        raise_auth_error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "model_discovery_unavailable",
            "Model discovery is unavailable",
        )
    try:
        models_by_protocol = await discover_provider_models(
            provider_id,
            session=session,
            http_client_factory=http_client_factory,
            settings=settings,
            release_connection_before_discovery=True,
        )
        return models_by_protocol
    except SyncProviderNotFoundError:
        raise_auth_error(
            status.HTTP_404_NOT_FOUND,
            "provider_not_found",
            "Provider not found",
        )
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        logger.warning(
            "Provider model discovery failed for provider_id=%d: %s: %s",
            provider_id,
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        raise_auth_error(
            status.HTTP_502_BAD_GATEWAY,
            "model_discovery_failed",
            _model_discovery_error_message(exc),
        )


@router.post("/{provider_id}/sync-models", response_model=ModelSyncResult)
async def sync_provider_models_endpoint(
    provider_id: int,
    request: Request,
    session: Session,
    _: AdminUser,
    settings: AppSettings,
    body: DiscoverModelsRequest = Body(default=None),
) -> ModelSyncResult:
    http_client_factory = getattr(request.app.state, "http_client_factory", None)
    if http_client_factory is None:
        raise_auth_error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "model_discovery_unavailable",
            "Model discovery is unavailable",
        )
    selected_models = body.models if body is not None else None
    try:
        return await sync_provider_models(
            provider_id,
            session=session,
            http_client_factory=http_client_factory,
            settings=settings,
            selected_models=selected_models,
            release_connection_before_discovery=True,
        )
    except SyncProviderNotFoundError:
        raise_auth_error(
            status.HTTP_404_NOT_FOUND,
            "provider_not_found",
            "Provider not found",
        )
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        logger.warning(
            "Provider model sync failed for provider_id=%d: %s: %s",
            provider_id,
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        raise_auth_error(
            status.HTTP_502_BAD_GATEWAY,
            "model_discovery_failed",
            _model_discovery_error_message(exc),
        )


async def discover_provider_models(
    provider_id: int,
    *,
    session: AsyncSession,
    http_client_factory: HttpClientProvider,
    settings: Settings,
    release_connection_before_discovery: bool = False,
) -> dict[str, list[str]]:
    """Discover models through the preferred enabled provider protocol."""
    provider = await session.scalar(
        select(Provider)
        .where(Provider.id == provider_id, Provider.archived_at.is_(None))
        .options(selectinload(Provider.protocols))
    )
    if provider is None:
        raise SyncProviderNotFoundError(provider_id)

    provider_protocol = _preferred_discovery_protocol(provider.protocols)
    if provider_protocol is None:
        return {}
    discovery_protocol = _discovery_snapshot(provider_protocol)
    if release_connection_before_discovery:
        await session.commit()
    url = discovery_url(discovery_protocol)
    client = await http_client_factory.client_for(
        url,
        provider_id=provider_id,
        proxy_config_encrypted=discovery_protocol.provider.proxy_config_encrypted,
    )
    models = await discover_models(
        discovery_protocol,
        client=client,
        settings=settings,
    )
    return {discovery_protocol.protocol.value: models}


async def sync_provider_models(
    provider_id: int,
    *,
    session: AsyncSession,
    http_client_factory: HttpClientProvider,
    settings: Settings,
    clock: Clock = _utcnow,
    selected_models: list[str] | None = None,
    release_connection_before_discovery: bool = False,
) -> ModelSyncResult:
    """Synchronize one provider through its preferred discovery protocol.

    If selected_models is provided, only sync those specific models.
    """

    provider = await session.scalar(
        select(Provider)
        .where(Provider.id == provider_id, Provider.archived_at.is_(None))
        .options(selectinload(Provider.protocols))
    )
    if provider is None:
        raise SyncProviderNotFoundError(provider_id)

    discovered_by_protocol: dict[int, list[str]] = {}
    provider_protocol = _preferred_discovery_protocol(provider.protocols)
    if provider_protocol is None:
        return ModelSyncResult(
            provider_id=provider_id,
            discovered_models=0,
            created_models=0,
            created_routes=0,
            updated_routes=0,
            disabled_routes=0,
        )
    discovery_protocol = _discovery_snapshot(provider_protocol)
    if release_connection_before_discovery:
        await session.commit()
    url = discovery_url(discovery_protocol)
    client = await http_client_factory.client_for(
        url,
        provider_id=provider_id,
        proxy_config_encrypted=discovery_protocol.provider.proxy_config_encrypted,
    )
    discovered = await discover_models(
        discovery_protocol,
        client=client,
        settings=settings,
    )
    # Filter to selected models if specified
    if selected_models:
        discovered = [m for m in discovered if m in selected_models]
    discovered_by_protocol[discovery_protocol.id] = discovered

    synced: ModelSyncResult | None = None
    for attempt in range(_SYNC_WRITE_ATTEMPTS):
        try:
            synced = await _apply_discovered_models(
                provider_id,
                discovered_by_protocol=discovered_by_protocol,
                session=session,
                clock=clock,
                selected_models=selected_models,
            )
            break
        except (IntegrityError, OperationalError) as exc:
            await session.rollback()
            original = exc.orig
            retryable = isinstance(exc, IntegrityError) or (
                original is not None
                and bool(getattr(original, "args", ()))
                and original.args[0] in (1205, 1213)
            )
            if not retryable or attempt == _SYNC_WRITE_ATTEMPTS - 1:
                raise
    if synced is None:
        raise AssertionError("unreachable")

    filled = await fill_missing_model_prices(
        provider_id,
        session=session,
        http_client_factory=http_client_factory,
        settings=settings,
    )
    return replace(synced, prices_filled=filled.updated if filled is not None else 0)


def _preferred_discovery_protocol(
    provider_protocols: list[ProviderProtocol],
) -> ProviderProtocol | None:
    enabled_protocols = [protocol for protocol in provider_protocols if protocol.enabled]
    if not enabled_protocols:
        return None
    return min(
        enabled_protocols,
        key=lambda protocol: (protocol.protocol is not Protocol.OPENAI, protocol.id),
    )


def _discovery_snapshot(provider_protocol: ProviderProtocol) -> _DiscoveryProtocolSnapshot:
    return _DiscoveryProtocolSnapshot(
        id=provider_protocol.id,
        protocol=provider_protocol.protocol,
        base_url=provider_protocol.base_url,
        extra_headers_encrypted=provider_protocol.extra_headers_encrypted,
        provider=_DiscoveryProviderSnapshot(
            credential_encrypted=bytes(provider_protocol.provider.credential_encrypted),
            proxy_config_encrypted=(
                bytes(provider_protocol.provider.proxy_config_encrypted)
                if provider_protocol.provider.proxy_config_encrypted is not None
                else None
            ),
        ),
    )


def _model_discovery_error_message(exc: httpx.HTTPError | ValueError | RuntimeError) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        status_label = f"{response.status_code} {response.reason_phrase}".strip()
        message = f"Upstream provider returned {status_label}"
        detail = _upstream_error_detail(response)
        if detail:
            message = f"{message}: {detail}"
    else:
        detail = sanitize_log_event(exc).strip()
        message = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return _truncate_upstream_error(message)


def _upstream_error_detail(response: httpx.Response) -> str:
    try:
        detail = orjson.dumps(redact_json(response.json())).decode()
    except ValueError:
        detail = response.text.strip()
    return sanitize_log_event(detail)


def _truncate_upstream_error(message: str) -> str:
    if len(message) <= _MAX_UPSTREAM_ERROR_CHARS:
        return message
    return f"{message[: _MAX_UPSTREAM_ERROR_CHARS - 1]}…"


async def _apply_discovered_models(
    provider_id: int,
    *,
    discovered_by_protocol: dict[int, list[str]],
    session: AsyncSession,
    clock: Clock,
    selected_models: list[str] | None = None,
) -> ModelSyncResult:
    provider = await session.scalar(
        select(Provider).where(
            Provider.id == provider_id,
            Provider.archived_at.is_(None),
        )
    )
    if provider is None:
        raise SyncProviderNotFoundError(provider_id)

    all_names = {
        name for discovered_names in discovered_by_protocol.values() for name in discovered_names
    }
    existing = {
        model.upstream_name: model
        for model in await session.scalars(
            select(ProviderModel).where(ProviderModel.provider_id == provider_id)
        )
    }
    created = 0
    for name in sorted(all_names):
        if name not in existing:
            session.add(ProviderModel(provider_id=provider_id, upstream_name=name))
            created += 1

    await session.flush()
    provider_models = {
        model.upstream_name: model
        for model in await session.scalars(
            select(ProviderModel).where(ProviderModel.provider_id == provider_id)
        )
    }
    routes = list(
        await session.scalars(
            select(ModelRoute)
            .options(selectinload(ModelRoute.model))
            .where(
                ModelRoute.provider_id == provider_id,
                ModelRoute.source == RouteSource.DISCOVERED,
            )
        )
    )
    selected = set(selected_models) if selected_models else None
    disabled_routes = 0
    updated_routes = 0
    for route in routes:
        route_name = route.upstream_model
        if route.provider_model_id is not None:
            linked = await session.get(ProviderModel, route.provider_model_id)
            if linked is not None and linked.provider_id == provider_id:
                route_name = linked.upstream_name
        # Canonical names identify only legacy discovered routes without a provider-model link.
        # Linked routes keep upstream identity even if another upstream shares the public name.
        if route.provider_model_id is None and route.model.canonical_name in all_names:
            route_name = route.model.canonical_name
        if (
            selected is not None
            and route_name not in selected
            and route.upstream_model not in selected
        ):
            continue
        if route_name in all_names:
            target = provider_models[route_name]
            changed = route.provider_model_id != target.id or route.upstream_model != route_name
            route.provider_model_id = target.id
            route.upstream_model = route_name
            if not route.manually_disabled and not route.enabled:
                route.enabled = True
                changed = True
            if changed:
                updated_routes += 1
        elif selected is None and not route.manually_disabled and route.enabled:
            route.enabled = False
            disabled_routes += 1

    provider.last_model_sync_at = clock()
    await session.commit()
    return ModelSyncResult(
        provider_id=provider_id,
        discovered_models=len(all_names),
        created_models=0,
        created_routes=0,
        updated_routes=updated_routes,
        disabled_routes=disabled_routes,
        created_provider_models=created,
    )
