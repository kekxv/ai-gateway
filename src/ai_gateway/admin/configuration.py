from __future__ import annotations

import json
from decimal import Decimal
from typing import Annotated, Any, Literal, cast

import orjson
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    ValidationError,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai_gateway.admin.provider_balance import (
    balance_config_from_mapping,
    encrypt_balance_mapping,
    stored_balance_mapping,
    validate_balance_mapping,
)
from ai_gateway.admin.provider_models import ensure_provider_model
from ai_gateway.auth.dependencies import admin_user
from ai_gateway.auth.service import raise_auth_error
from ai_gateway.catalog.balance import BalanceConfigError
from ai_gateway.catalog.schemas import (
    BaseUrl,
    CatalogName,
    ModelPriceTierInput,
    ModelTimePriceRuleInput,
    Price,
    PriceMultiplier,
    ProviderBalanceConfigInput,
    ProviderCostMultiplier,
    ProviderCredentialObject,
    ProviderModelCreate,
    ResponsesWebsocketUrl,
    RoutingStrategy,
    WebsocketUrl,
    _provider_multiplier_fields,
    _validate_price_tiers,
    normalized_model_types,
)
from ai_gateway.core.config import Settings, get_settings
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
    ModelPriceTier,
    ModelRoute,
    ModelTimePriceRule,
    Provider,
    ProviderModel,
    ProviderProtocol,
    User,
)
from ai_gateway.db.session import get_session
from ai_gateway.transport.provider_proxy import (
    ProviderProxyConfig,
    decrypt_provider_proxy,
    encrypt_provider_proxy,
    validate_proxy_websocket_compatibility,
)

router = APIRouter(prefix="/admin/configuration", tags=["admin-configuration"])

Session = Annotated[AsyncSession, Depends(get_session)]
AdminUser = Annotated[User, Depends(admin_user)]
AppSettings = Annotated[Settings, Depends(get_settings)]
JsonObject = dict[str, JsonValue]


class CatalogProtocol(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Protocol
    base_url: BaseUrl
    websocket_url: WebsocketUrl | None = None
    responses_websocket_url: ResponsesWebsocketUrl | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    extra_headers: JsonObject | None = None
    supports_responses: bool = True
    enabled: bool = True

    @model_validator(mode="after")
    def validate_responses_protocol(self) -> CatalogProtocol:
        if self.responses_websocket_url is not None and self.protocol is not Protocol.OPENAI:
            raise ValueError("Responses WebSocket URL is only available for OpenAI protocols")
        return self


class CatalogProviderModel(ProviderModelCreate):
    pass


class CatalogProvider(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CatalogName
    credential: ProviderCredentialObject | None = None
    proxy: ProviderProxyConfig | None = Field(
        default=None,
        discriminator="mode",
        exclude_if=lambda value: value is None,
    )
    enabled: bool = True
    auto_load_models: bool = False
    model_sync_interval_seconds: int = Field(ge=1)
    cost_multiplier: ProviderCostMultiplier = Decimal("1.00")
    public_multiplier: PriceMultiplier = Decimal("1.00")
    balance_query_type: BalanceQueryType | None = None
    balance_config: ProviderBalanceConfigInput | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    balance_auto_sync: bool = False
    balance_sync_interval_seconds: int | None = Field(default=None, ge=1)
    protocols: list[CatalogProtocol] = Field(default_factory=list)
    provider_models: list[CatalogProviderModel] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_price_multiplier(cls, value: Any) -> Any:
        return _provider_multiplier_fields(value)


class CatalogRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: CatalogName
    protocol: Protocol | None = Field(default=None, exclude=True)
    base_url: BaseUrl | None = Field(default=None, exclude=True)
    upstream_model: CatalogName
    weight: int = Field(ge=1, le=10000)
    enabled: bool = True
    manually_disabled: bool | None = None


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_name: CatalogName
    display_name: CatalogName
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ] = "custom"
    model_type: ModelType = ModelType.TEXT
    model_types: list[ModelType] = Field(default_factory=list)
    input_price_per_million: Price = Decimal("0")
    output_price_per_million: Price = Decimal("0")
    cache_read_price_per_million: Price = Decimal("0")
    cache_write_price_per_million: Price = Decimal("0")
    cache_write_30m_price_per_million: Price | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    cache_write_12h_price_per_million: Price | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    price_multiplier: PriceMultiplier = Decimal("1.00")
    enabled: bool = True
    routing_strategy: RoutingStrategy = "weighted_random"
    routes: list[CatalogRoute] = Field(default_factory=list)
    price_tiers: list[ModelPriceTierInput] = Field(default_factory=list)
    time_price_rules: list[ModelTimePriceRuleInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_price_tiers(self) -> CatalogModel:
        if "model_types" in self.model_fields_set:
            self.model_types = normalized_model_types(self.model_types)
            self.model_type = self.model_types[0]
        else:
            self.model_types = [self.model_type]
        _validate_price_tiers(self.price_tiers)
        return self


class CatalogBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["ai-gateway.catalog"]
    version: Literal[1, 2]
    providers: list[CatalogProvider] = Field(default_factory=list)
    models: list[CatalogModel] = Field(default_factory=list)


class CatalogImportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers_created: int
    providers_updated: int
    models_created: int
    models_updated: int
    routes_created: int
    routes_updated: int


async def export_catalog_bundle(
    session: AsyncSession,
    settings: Settings,
    include_secrets: bool,
) -> CatalogBundle:
    providers = (
        await session.scalars(
            select(Provider)
            .where(Provider.archived_at.is_(None))
            .options(selectinload(Provider.protocols))
            .order_by(Provider.name)
        )
    ).all()
    models = (
        await session.scalars(
            select(Model)
            .options(
                selectinload(Model.routes).selectinload(ModelRoute.provider),
                selectinload(Model.price_tiers),
                selectinload(Model.time_price_rules),
            )
            .where(Model.archived_at.is_(None))
            .order_by(Model.canonical_name)
        )
    ).all()
    provider_ids = [provider.id for provider in providers]
    provider_models = (
        list(
            await session.scalars(
                select(ProviderModel)
                .where(ProviderModel.provider_id.in_(provider_ids))
                .order_by(ProviderModel.id)
            )
        )
        if provider_ids
        else []
    )
    exported_providers = [
        _catalog_provider(provider, settings, include_secrets) for provider in providers
    ]
    for item, provider in zip(exported_providers, providers):
        item.provider_models = [
            CatalogProviderModel.model_validate(
                {key: getattr(model, key) for key in ProviderModelCreate.model_fields}
            )
            for model in provider_models
            if model.provider_id == provider.id
        ]
    return CatalogBundle(
        format="ai-gateway.catalog",
        version=2,
        providers=exported_providers,
        models=[_catalog_model(model) for model in models],
    )


@router.get("/export")
async def export_configuration(
    session: Session,
    _: AdminUser,
    settings: AppSettings,
    include_secrets: bool = False,
) -> Response:
    bundle = await export_catalog_bundle(session, settings, include_secrets)
    return Response(
        content=orjson.dumps(_exact_json_numbers(bundle.model_dump())),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="ai-gateway-catalog-v2.json"'},
    )


@router.post("/import", response_model=CatalogImportResult)
async def import_configuration(
    request: Request,
    session: Session,
    _: AdminUser,
    settings: AppSettings,
) -> CatalogImportResult:
    bundle = await _catalog_bundle_from_request(request)
    return await import_catalog_bundle(session, settings, bundle)


async def import_catalog_bundle(
    session: AsyncSession,
    settings: Settings,
    bundle: CatalogBundle,
) -> CatalogImportResult:
    try:
        async with session.begin_nested():
            await _validate_import_bundle(session, bundle)
            result = await _merge_catalog_bundle(session, settings, bundle)
            await session.flush()
        await session.commit()
    except IntegrityError:
        await session.rollback()
        _raise_catalog_import_conflict()
    return result


async def _validate_import_bundle(session: AsyncSession, bundle: CatalogBundle) -> None:
    provider_names = [provider.name for provider in bundle.providers]
    model_names = [model.canonical_name for model in bundle.models]
    if len(provider_names) != len(set(provider_names)) or len(model_names) != len(set(model_names)):
        _raise_catalog_import_validation(
            "Provider and model names must be unique in a catalog bundle"
        )

    protocol_keys: set[tuple[str, Protocol, str]] = set()
    for provider in bundle.providers:
        for protocol in provider.protocols:
            key = (provider.name, protocol.protocol, protocol.base_url)
            if key in protocol_keys:
                _raise_catalog_import_validation("Provider protocol references must be unique")
            protocol_keys.add(key)

    route_provider_names = {route.provider for model in bundle.models for route in model.routes}
    providers_with_protocols = set(
        provider.name
        for provider in (
            await session.scalars(
                select(Provider)
                .options(selectinload(Provider.protocols))
                .where(Provider.name.in_(route_provider_names), Provider.archived_at.is_(None))
            )
        ).all()
        if provider.protocols
    )
    providers_with_protocols.update(
        provider.name for provider in bundle.providers if provider.protocols
    )
    for provider in bundle.providers:
        if provider.proxy is None:
            continue
        try:
            validate_proxy_websocket_compatibility(
                provider.proxy,
                [
                    url
                    for protocol in provider.protocols
                    for url in (protocol.websocket_url, protocol.responses_websocket_url)
                ],
            )
        except ValueError:
            _raise_catalog_import_validation(
                "Proxy authentication is not compatible with WebSocket endpoints"
            )
    for provider in bundle.providers:
        if provider.balance_query_type is None and provider.balance_config is None:
            continue
        try:
            validate_balance_mapping(
                provider.balance_query_type,
                _balance_payload_mapping(provider.balance_config),
            )
        except (BalanceConfigError, ValueError):
            _raise_catalog_import_validation("Provider balance query configuration is incomplete")
    for model in bundle.models:
        route_keys: set[tuple[str, str]] = set()
        for route in model.routes:
            route_key = (route.provider, route.upstream_model)
            if route_key in route_keys:
                _raise_catalog_import_conflict()
            route_keys.add(route_key)
            if route.provider not in providers_with_protocols:
                _raise_catalog_import_validation(
                    "Each imported route must reference a provider with a protocol"
                )


async def _merge_catalog_bundle(
    session: AsyncSession,
    settings: Settings,
    bundle: CatalogBundle,
) -> CatalogImportResult:
    providers = {
        provider.name: provider
        for provider in (
            await session.scalars(
                select(Provider)
                .options(selectinload(Provider.protocols))
                .where(
                    Provider.name.in_([item.name for item in bundle.providers]),
                    Provider.archived_at.is_(None),
                )
            )
        ).all()
    }
    providers_created = 0
    providers_updated = 0
    for provider_payload in bundle.providers:
        provider = providers.get(provider_payload.name)
        if provider is None:
            provider = Provider(
                name=provider_payload.name,
                credential_encrypted=_encrypt_json(provider_payload.credential or {}, settings),
                proxy_config_encrypted=(
                    encrypt_provider_proxy(provider_payload.proxy, settings=settings)
                    if provider_payload.proxy is not None
                    else None
                ),
            )
            session.add(provider)
            providers[provider_payload.name] = provider
            providers_created += 1
        else:
            providers_updated += 1
            if provider_payload.credential is not None:
                provider.credential_encrypted = _encrypt_json(provider_payload.credential, settings)
            if provider_payload.proxy is not None:
                provider.proxy_config_encrypted = encrypt_provider_proxy(
                    provider_payload.proxy,
                    settings=settings,
                )
        provider.enabled = provider_payload.enabled
        provider.auto_load_models = provider_payload.auto_load_models
        provider.model_sync_interval_seconds = provider_payload.model_sync_interval_seconds
        provider.cost_multiplier = provider_payload.cost_multiplier
        provider.public_multiplier = provider_payload.public_multiplier
        _merge_catalog_balance(provider, provider_payload, settings)
        known_protocols = {(item.protocol, item.base_url): item for item in provider.protocols}
        for protocol_payload in provider_payload.protocols:
            key = (protocol_payload.protocol, protocol_payload.base_url)
            protocol = known_protocols.get(key)
            if protocol is None:
                protocol = ProviderProtocol(
                    protocol=protocol_payload.protocol,
                    base_url=protocol_payload.base_url,
                    extra_headers_encrypted=(
                        _encrypt_json(protocol_payload.extra_headers, settings)
                        if protocol_payload.extra_headers is not None
                        else None
                    ),
                )
                provider.protocols.append(protocol)
                known_protocols[key] = protocol
            elif protocol_payload.extra_headers is not None:
                protocol.extra_headers_encrypted = _encrypt_json(
                    protocol_payload.extra_headers,
                    settings,
                )
            protocol.websocket_url = protocol_payload.websocket_url
            protocol.responses_websocket_url = protocol_payload.responses_websocket_url
            protocol.supports_responses = protocol_payload.supports_responses
            protocol.enabled = protocol_payload.enabled
    await session.flush()

    for provider_payload in bundle.providers:
        provider = providers[provider_payload.name]
        for item in provider_payload.provider_models:
            target = await ensure_provider_model(session, provider.id, item.upstream_name)
            for field_name, value in item.model_dump().items():
                setattr(target, field_name, value)

    referenced_provider_names = {
        route.provider for model in bundle.models for route in model.routes
    }
    missing_provider_names = referenced_provider_names - set(providers)
    if missing_provider_names:
        providers.update(
            {
                provider.name: provider
                for provider in (
                    await session.scalars(
                        select(Provider).where(
                            Provider.name.in_(missing_provider_names),
                            Provider.archived_at.is_(None),
                        )
                    )
                ).all()
            }
        )

    models = {
        model.canonical_name: model
        for model in (
            await session.scalars(
                select(Model)
                .options(
                    selectinload(Model.price_tiers),
                    selectinload(Model.time_price_rules),
                )
                .where(Model.canonical_name.in_([item.canonical_name for item in bundle.models]))
            )
        ).all()
    }
    models_created = 0
    models_updated = 0
    for model_payload in bundle.models:
        model = models.get(model_payload.canonical_name)
        if model is None:
            model = Model(
                canonical_name=model_payload.canonical_name,
                display_name=model_payload.display_name,
                category=model_payload.category,
            )
            session.add(model)
            models[model_payload.canonical_name] = model
            models_created += 1
        else:
            models_updated += 1
        model.display_name = model_payload.display_name
        model.category = model_payload.category
        model.model_types = model_payload.model_types
        model.model_type = model_payload.model_types[0]
        model.input_price_per_million = model_payload.input_price_per_million
        model.output_price_per_million = model_payload.output_price_per_million
        model.cache_read_price_per_million = model_payload.cache_read_price_per_million
        model.cache_write_price_per_million = model_payload.cache_write_price_per_million
        model.cache_write_30m_price_per_million = model_payload.cache_write_30m_price_per_million
        model.cache_write_12h_price_per_million = model_payload.cache_write_12h_price_per_million
        model.price_multiplier = model_payload.price_multiplier
        model.enabled = model_payload.enabled
        model.routing_strategy = model_payload.routing_strategy
        model.price_tiers = [
            ModelPriceTier(
                max_input_tokens=tier.max_input_tokens,
                input_price_per_million=tier.input_price_per_million,
                output_price_per_million=tier.output_price_per_million,
                cache_read_price_per_million=tier.cache_read_price_per_million,
                cache_write_price_per_million=tier.cache_write_price_per_million,
                cache_write_30m_price_per_million=tier.cache_write_30m_price_per_million,
                cache_write_12h_price_per_million=tier.cache_write_12h_price_per_million,
            )
            for tier in model_payload.price_tiers
        ]
        model.time_price_rules = [
            ModelTimePriceRule(
                weekdays=sum(1 << day for day in rule.weekdays),
                start_time=rule.start_time,
                end_time=rule.end_time,
                effective_at=rule.effective_at,
                input_price_per_million=rule.input_price_per_million,
                output_price_per_million=rule.output_price_per_million,
                cache_read_price_per_million=rule.cache_read_price_per_million,
                cache_write_price_per_million=rule.cache_write_price_per_million,
                cache_write_30m_price_per_million=rule.cache_write_30m_price_per_million,
                cache_write_12h_price_per_million=rule.cache_write_12h_price_per_million,
            )
            for rule in model_payload.time_price_rules
        ]
        if model_payload.price_tiers:
            first_tier = model_payload.price_tiers[0]
            model.input_price_per_million = first_tier.input_price_per_million
            model.output_price_per_million = first_tier.output_price_per_million
            model.cache_read_price_per_million = first_tier.cache_read_price_per_million
            model.cache_write_price_per_million = first_tier.cache_write_price_per_million
            model.cache_write_30m_price_per_million = first_tier.cache_write_30m_price_per_million
            model.cache_write_12h_price_per_million = first_tier.cache_write_12h_price_per_million
    await session.flush()

    routes_created = 0
    routes_updated = 0
    for model_payload in bundle.models:
        model = models[model_payload.canonical_name]
        incoming_routes_per_provider: dict[str, int] = {}
        for route_payload in model_payload.routes:
            incoming_routes_per_provider[route_payload.provider] = (
                incoming_routes_per_provider.get(route_payload.provider, 0) + 1
            )
        for route_payload in model_payload.routes:
            provider = providers[route_payload.provider]
            provider_model = await ensure_provider_model(
                session,
                provider.id,
                route_payload.upstream_model,
            )
            route = await session.scalar(
                select(ModelRoute).where(
                    ModelRoute.model_id == model.id,
                    ModelRoute.provider_model_id == provider_model.id,
                )
            )
            if route is None and incoming_routes_per_provider[route_payload.provider] == 1:
                existing_provider_routes = list(
                    await session.scalars(
                        select(ModelRoute).where(
                            ModelRoute.model_id == model.id,
                            ModelRoute.provider_id == provider.id,
                        )
                    )
                )
                if len(existing_provider_routes) == 1:
                    route = existing_provider_routes[0]
            if route is None:
                route = ModelRoute(
                    model_id=model.id,
                    provider_id=provider.id,
                    upstream_model=route_payload.upstream_model,
                    provider_model_id=provider_model.id,
                    weight=route_payload.weight,
                    enabled=route_payload.enabled,
                    manually_disabled=(
                        route_payload.manually_disabled
                        if route_payload.manually_disabled is not None
                        else not route_payload.enabled
                    ),
                    source=RouteSource.MANUAL,
                    runtime_state=RouteRuntimeState.CLOSED,
                    consecutive_failures=0,
                    disabled_until=None,
                    last_error_code=None,
                    last_error_at=None,
                )
                session.add(route)
                routes_created += 1
            else:
                routes_updated += 1
                route.upstream_model = route_payload.upstream_model
                route.provider_model_id = provider_model.id
                route.weight = route_payload.weight
                route.enabled = route_payload.enabled
                route.manually_disabled = (
                    route_payload.manually_disabled
                    if route_payload.manually_disabled is not None
                    else not route_payload.enabled
                )
                route.source = RouteSource.MANUAL

    return CatalogImportResult(
        providers_created=providers_created,
        providers_updated=providers_updated,
        models_created=models_created,
        models_updated=models_updated,
        routes_created=routes_created,
        routes_updated=routes_updated,
    )


async def _catalog_bundle_from_request(request: Request) -> CatalogBundle:
    try:
        payload = json.loads(await request.body(), parse_float=Decimal)
        if isinstance(payload, dict) and payload.get("version") == 1:
            payload["version"] = 2
        return CatalogBundle.model_validate(payload)
    except (json.JSONDecodeError, ValidationError) as exc:
        errors = exc.errors() if isinstance(exc, ValidationError) else []
        raise RequestValidationError(errors) from exc


def _exact_json_numbers(value: object) -> object:
    if isinstance(value, Decimal):
        return orjson.Fragment(format(value, "f"))
    if isinstance(value, dict):
        return {key: _exact_json_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_exact_json_numbers(item) for item in value]
    return value


def _encrypt_json(value: object, settings: Settings) -> bytes:
    return encrypt_secret(
        orjson.dumps(value, option=orjson.OPT_SORT_KEYS).decode(),
        settings=settings,
    )


def _catalog_balance_config(
    provider: Provider,
    settings: Settings,
    include_secrets: bool,
) -> ProviderBalanceConfigInput | None:
    if not include_secrets or provider.balance_query_config_encrypted is None:
        return None
    mapping = stored_balance_mapping(provider, settings)
    if not mapping:
        return None
    return ProviderBalanceConfigInput.model_validate(mapping)


def _balance_payload_mapping(config: ProviderBalanceConfigInput | None) -> dict[str, object]:
    if config is None:
        return {}
    return balance_config_from_mapping(
        config.model_dump(exclude_unset=True, mode="json")
    ).to_mapping()


def _clear_catalog_balance_snapshot(provider: Provider) -> None:
    provider.balance_amount = None
    provider.balance_currency = None
    provider.balance_used = None
    provider.balance_is_available = None
    provider.balance_updated_at = None
    provider.last_balance_sync_at = None
    provider.balance_error = None


def _merge_catalog_balance(
    provider: Provider,
    payload: CatalogProvider,
    settings: Settings,
) -> None:
    """Apply bundle balance settings, keeping stored secrets a redacted export omits."""

    type_provided = "balance_query_type" in payload.model_fields_set
    previous_type = provider.balance_query_type
    if type_provided:
        provider.balance_query_type = payload.balance_query_type
    if payload.balance_config is not None:
        provider.balance_query_config_encrypted = encrypt_balance_mapping(
            _balance_payload_mapping(payload.balance_config),
            settings,
        )
    elif type_provided and payload.balance_query_type != previous_type:
        provider.balance_query_config_encrypted = None
    if type_provided and payload.balance_query_type != previous_type:
        _clear_catalog_balance_snapshot(provider)
    provider.balance_auto_sync = payload.balance_auto_sync
    if payload.balance_sync_interval_seconds is not None:
        provider.balance_sync_interval_seconds = payload.balance_sync_interval_seconds
    elif "balance_sync_interval_seconds" in payload.model_fields_set:
        provider.balance_sync_interval_seconds = settings.balance_sync_interval_seconds
    current = provider.balance_query_type
    if current is None:
        return
    stored = stored_balance_mapping(provider, settings)
    try:
        validate_balance_mapping(current, stored)
    except (BalanceConfigError, ValueError):
        _raise_catalog_import_validation("Provider balance query configuration is incomplete")


def _raise_catalog_import_validation(message: str) -> None:
    raise_auth_error(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "catalog_import_invalid",
        message,
    )


def _raise_catalog_import_conflict() -> None:
    raise_auth_error(
        status.HTTP_409_CONFLICT,
        "catalog_import_conflict",
        "The catalog bundle conflicts with existing provider, model, alias, or route names",
    )


def _catalog_provider(
    provider: Provider,
    settings: Settings,
    include_secrets: bool,
) -> CatalogProvider:
    return CatalogProvider(
        name=provider.name,
        credential=(
            orjson.loads(decrypt_secret(provider.credential_encrypted, settings=settings))
            if include_secrets
            else None
        ),
        proxy=(
            decrypt_provider_proxy(provider.proxy_config_encrypted, settings=settings)
            if include_secrets and provider.proxy_config_encrypted is not None
            else None
        ),
        enabled=provider.enabled,
        auto_load_models=provider.auto_load_models,
        model_sync_interval_seconds=provider.model_sync_interval_seconds,
        cost_multiplier=provider.cost_multiplier,
        public_multiplier=provider.public_multiplier,
        balance_query_type=provider.balance_query_type,
        balance_config=_catalog_balance_config(provider, settings, include_secrets),
        balance_auto_sync=provider.balance_auto_sync,
        balance_sync_interval_seconds=provider.balance_sync_interval_seconds,
        protocols=[
            CatalogProtocol(
                protocol=protocol.protocol,
                base_url=protocol.base_url,
                websocket_url=protocol.websocket_url,
                responses_websocket_url=protocol.responses_websocket_url,
                extra_headers=(
                    orjson.loads(
                        decrypt_secret(protocol.extra_headers_encrypted, settings=settings)
                    )
                    if include_secrets and protocol.extra_headers_encrypted is not None
                    else None
                ),
                supports_responses=protocol.supports_responses,
                enabled=protocol.enabled,
            )
            for protocol in sorted(
                provider.protocols,
                key=lambda item: (item.protocol.value, item.base_url),
            )
        ],
    )


def _catalog_model(model: Model) -> CatalogModel:
    return CatalogModel(
        canonical_name=model.canonical_name,
        display_name=model.display_name,
        category=model.category,
        model_type=model.model_type,
        model_types=model.model_types,
        input_price_per_million=model.input_price_per_million,
        output_price_per_million=model.output_price_per_million,
        cache_read_price_per_million=model.cache_read_price_per_million,
        cache_write_price_per_million=model.cache_write_price_per_million,
        cache_write_30m_price_per_million=model.cache_write_30m_price_per_million,
        cache_write_12h_price_per_million=model.cache_write_12h_price_per_million,
        price_multiplier=model.price_multiplier,
        enabled=model.enabled,
        routing_strategy=cast(RoutingStrategy, model.routing_strategy),
        routes=[
            CatalogRoute(
                provider=route.provider.name,
                upstream_model=route.upstream_model,
                weight=route.weight,
                enabled=route.enabled,
                manually_disabled=route.manually_disabled,
            )
            for route in sorted(
                model.routes,
                key=lambda item: (item.provider.name, item.upstream_model),
            )
            if route.provider.archived_at is None
        ],
        price_tiers=[
            ModelPriceTierInput(
                max_input_tokens=tier.max_input_tokens,
                input_price_per_million=tier.input_price_per_million,
                output_price_per_million=tier.output_price_per_million,
                cache_read_price_per_million=tier.cache_read_price_per_million,
                cache_write_price_per_million=tier.cache_write_price_per_million,
                cache_write_30m_price_per_million=tier.cache_write_30m_price_per_million,
                cache_write_12h_price_per_million=tier.cache_write_12h_price_per_million,
            )
            for tier in sorted(
                model.price_tiers,
                key=lambda item: (
                    item.max_input_tokens is None,
                    item.max_input_tokens or 0,
                ),
            )
        ],
        time_price_rules=[
            ModelTimePriceRuleInput(
                weekdays={day for day in range(7) if rule.weekdays & (1 << day)},
                start_time=rule.start_time,
                end_time=rule.end_time,
                effective_at=rule.effective_at,
                input_price_per_million=rule.input_price_per_million,
                output_price_per_million=rule.output_price_per_million,
                cache_read_price_per_million=rule.cache_read_price_per_million,
                cache_write_price_per_million=rule.cache_write_price_per_million,
                cache_write_30m_price_per_million=rule.cache_write_30m_price_per_million,
                cache_write_12h_price_per_million=rule.cache_write_12h_price_per_million,
            )
            for rule in model.time_price_rules
        ],
    )
