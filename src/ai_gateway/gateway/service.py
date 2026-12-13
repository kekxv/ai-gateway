from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.message import Message
from email.parser import BytesHeaderParser
from hashlib import sha256
from time import monotonic
from typing import Any, Literal
from typing import Protocol as TypingProtocol
from urllib.parse import quote, urlsplit, urlunsplit
from uuid import UUID, uuid4

import httpx
import orjson
from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from ai_gateway.audit.service import (
    AuditService,
    RequestContext,
    RequestFailure,
    RequestResult,
)
from ai_gateway.auth.api_key import ApiKeyPrincipal, authenticate_api_key, extract_api_key
from ai_gateway.billing.service import (
    BalanceReservation,
    BillingService,
    IdempotencyConflict,
    ReservationRecovery,
    SettlementResult,
    _settlement_costs,
)
from ai_gateway.billing.usage import (
    UsageResult,
    estimate_request_tokens,
    estimate_request_tokens_async,
    extract_native_openai_usage,
    resolve_usage_async,
)
from ai_gateway.catalog.repository import CatalogRepository
from ai_gateway.catalog.schemas import ResolvedModel
from ai_gateway.core.config import Settings
from ai_gateway.core.enums import Protocol, RouteRuntimeState, SessionAffinityStatus, UsageSource
from ai_gateway.core.errors import GatewayError
from ai_gateway.core.limits import MODEL_SELECTOR_MAX_LENGTH
from ai_gateway.core.logging import current_request_id
from ai_gateway.db.models import Model, Provider
from ai_gateway.protocols.base import (
    UnsupportedFeatureError,
    is_object,
    rewrite_passthrough_request,
)
from ai_gateway.protocols.registry import get_adapter
from ai_gateway.protocols.types import (
    CanonicalMessage,
    CanonicalRequest,
    CanonicalResponse,
    CanonicalUsage,
    TextPart,
)
from ai_gateway.routing.affinity import SessionAffinityStore, client_session_affinity_hash
from ai_gateway.routing.service import router_for_settings
from ai_gateway.routing.types import NoRouteAvailable, RouteCandidate, RouteFailure
from ai_gateway.transport.sse import GatewayContext, stream_gateway_response
from ai_gateway.transport.upstream import build_upstream_request, merge_upstream_query

logger = logging.getLogger(__name__)

_SAFE_NATIVE_ERROR_HEADERS = frozenset({"retry-after", "www-authenticate"})
_STREAM_RECOVERY_CHECKPOINT_SECONDS = 5.0

type OpenAIOperation = Literal[
    "chat_completions",
    "responses",
    "embeddings",
    "completions",
    "audio_speech",
    "audio_transcriptions",
    "audio_translations",
    "images_generations",
    "images_edits",
    "images_variations",
]

_NATIVE_OPENAI_OPERATIONS = frozenset(
    {
        "embeddings",
        "completions",
        "audio_speech",
        "audio_transcriptions",
        "audio_translations",
        "images_generations",
        "images_edits",
        "images_variations",
    }
)


class HttpClientProvider(TypingProtocol):
    async def client_for(
        self,
        url: str | httpx.URL,
        *,
        provider_id: int | None = None,
        proxy_config_encrypted: bytes | None = None,
    ) -> httpx.AsyncClient: ...


class RouteSelector(TypingProtocol):
    async def select_route(
        self,
        model: ResolvedModel | int,
        principal: ApiKeyPrincipal,
        required_protocol: Protocol | str | None = None,
        *,
        preferred_protocol: Protocol | str | None = None,
        requested_model: str | None = None,
        excluded_route_ids: frozenset[int] | set[int] = frozenset(),
        preferred_provider_id: int | None = None,
    ) -> RouteCandidate: ...

    async def record_success(self, route_id: int) -> bool: ...

    async def record_failure(self, route_id: int, failure: object) -> bool: ...

    async def release_half_open(self, route_id: int) -> bool: ...

    async def has_eligible_route(
        self,
        model: ResolvedModel | int,
        principal: ApiKeyPrincipal,
        required_protocol: Protocol | str | None = None,
    ) -> bool: ...

    async def maximum_eligible_public_multiplier(
        self,
        model_id: int,
        principal: ApiKeyPrincipal,
        required_protocol: Protocol | str | None = None,
        *,
        require_websocket: bool = False,
    ) -> Decimal | None: ...


class AffinityStore(TypingProtocol):
    async def resolve(self, api_key_id: int, affinity_hash: bytes) -> int | None: ...

    async def bind(
        self,
        api_key_id: int,
        affinity_hash: bytes,
        provider_id: int,
    ) -> None: ...


class InvalidRequestError(GatewayError):
    code = "invalid_request"
    status_code = 400


class UpstreamError(GatewayError):
    code = "upstream_error"
    status_code = 502

    def __init__(
        self,
        message: str,
        *,
        route: RouteCandidate | None = None,
        attempts: tuple[dict[str, Any], ...] = (),
        upstream_headers: Mapping[str, str] | None = None,
        upstream_body: bytes | None = None,
    ) -> None:
        self.route = route
        self.attempts = attempts
        self.upstream_headers = dict(upstream_headers or {})
        self.upstream_body = upstream_body
        super().__init__(message)


class UpstreamTimeout(GatewayError):
    code = "upstream_timeout"
    status_code = 504

    def __init__(
        self,
        message: str,
        *,
        route: RouteCandidate | None = None,
        attempts: tuple[dict[str, Any], ...] = (),
    ) -> None:
        self.route = route
        self.attempts = attempts
        super().__init__(message)


class _RoutedGatewayError(GatewayError):
    def __init__(
        self,
        source: GatewayError,
        route: RouteCandidate,
        attempts: tuple[dict[str, Any], ...],
    ) -> None:
        self.code = source.code
        self.status_code = source.status_code
        self.route = route
        self.attempts = attempts
        super().__init__(source.message)


@dataclass(frozen=True, slots=True)
class GatewayOutput:
    body: bytes
    status_code: int
    content_type: str | None

    def response(self) -> Response:
        headers = {"content-type": self.content_type} if self.content_type is not None else None
        return Response(
            content=self.body,
            status_code=self.status_code,
            headers=headers,
        )


@dataclass(frozen=True, slots=True)
class _ConvertedResponse:
    output: GatewayOutput
    payload: dict[str, Any]
    canonical: CanonicalResponse | None


@dataclass(frozen=True, slots=True)
class GatewayStreamOutput:
    lifecycle: _StreamLifecycle
    status_code: int
    content_type: str = "text/event-stream"

    def response(self) -> StreamingResponse:
        return _GatewayStreamingResponse(
            self.lifecycle,
            status_code=self.status_code,
            headers={"content-type": self.content_type},
        )


@dataclass(frozen=True, slots=True)
class _PreparedRequest:
    raw_body: bytes
    payload: dict[str, Any]
    canonical: CanonicalRequest
    requested_model: str
    inbound_protocol: Protocol
    endpoint_path: str = "/v1/chat/completions"
    openai_operation: OpenAIOperation = "chat_completions"
    required_protocol: Protocol | None = None
    content_type: str | None = None


@dataclass(frozen=True, slots=True)
class _AttemptResponse:
    route: RouteCandidate
    response: httpx.Response
    attempts: tuple[dict[str, Any], ...]
    router: RouteSelector
    converted: _ConvertedResponse | None = None


class GatewayService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        billing_service: BillingService,
        audit_service: AuditService,
        http_client_factory: HttpClientProvider,
        router_factory: Callable[[AsyncSession], RouteSelector] | None = None,
        affinity_store: AffinityStore | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._billing = billing_service
        self._audit = audit_service
        self._http_clients = http_client_factory
        self._router_factory = router_factory or (
            lambda active_session: router_for_settings(active_session, settings)
        )
        self._affinity_store = affinity_store

    async def count_claude_tokens(self, request: Request) -> GatewayOutput:
        principal = await authenticate_api_key(extract_api_key(request), self._session)
        raw_body = await request.body()
        payload, requested_model = _request_payload(
            raw_body,
            Protocol.CLAUDE,
            None,
            content_encoding=request.headers.get("content-encoding"),
        )
        _ensure_model_selector_length(requested_model)
        resolved = await CatalogRepository(self._session).resolve_model(requested_model)
        router = self._router_factory(self._session)
        if not await router.has_eligible_route(resolved, principal):
            raise NoRouteAvailable(requested_model)
        try:
            canonical = get_adapter(Protocol.CLAUDE).decode_request(payload)
        except (GatewayError, ValueError) as exc:
            raise InvalidRequestError(str(exc)) from exc
        return GatewayOutput(
            orjson.dumps({"input_tokens": await estimate_request_tokens_async(canonical)}),
            status.HTTP_200_OK,
            "application/json",
        )

    async def handle(
        self,
        request: Request,
        inbound_protocol: Protocol,
        *,
        path_model: str | None = None,
        force_stream: bool = False,
        endpoint_path: str = "/v1/chat/completions",
        openai_operation: OpenAIOperation = "chat_completions",
        required_protocol: Protocol | None = None,
    ) -> GatewayOutput | GatewayStreamOutput:
        started_at = monotonic()

        # Authentication deliberately precedes parsing or catalog/database work.
        principal = await authenticate_api_key(extract_api_key(request), self._session)
        raw_body = await request.body()
        content_type = request.headers.get("content-type")
        payload, requested_model = _request_payload(
            raw_body,
            inbound_protocol,
            path_model,
            content_type=content_type,
            content_encoding=request.headers.get("content-encoding"),
        )
        if force_stream:
            payload["stream"] = True

        resolved: ResolvedModel | None = None
        try:
            _ensure_model_selector_length(requested_model)
            resolved = await CatalogRepository(self._session).resolve_model(requested_model)
            canonical = _decode_gateway_request(payload, inbound_protocol, openai_operation)
        except GatewayError as exc:
            await _release_read_session(self._session)
            correlation_id = _audit_correlation_id(request)
            resolved_model = resolved.canonical_name if resolved is not None else None
            audit_requested_model = _audit_model_selector_identity(requested_model)
            preflight_audit_metadata: dict[str, str | None] = {
                "requested_model": audit_requested_model,
                "canonical_model": resolved_model,
            }
            if correlation_id is not None:
                preflight_audit_metadata["client_request_id"] = correlation_id
            audit_id = await self._audit.start_request(
                RequestContext(
                    user_id=principal.user_id,
                    api_key_id=principal.api_key_id,
                    model_id=resolved.model_id if resolved is not None else None,
                    requested_model=audit_requested_model,
                    resolved_model=resolved_model,
                    inbound_protocol=inbound_protocol,
                    transport="http",
                    stream=payload.get("stream") is True,
                    headers=_audit_headers(request, correlation_id),
                    metadata=preflight_audit_metadata,
                ),
                raw_body,
                request_id=uuid4(),
            )
            await self._audit.fail_request(
                audit_id,
                RequestFailure(
                    error_code=exc.code,
                    http_status=exc.status_code,
                    latency_ms=_elapsed_ms(started_at),
                ),
            )
            raise
        prepared = _PreparedRequest(
            raw_body,
            payload,
            canonical,
            requested_model,
            inbound_protocol,
            endpoint_path,
            openai_operation,
            required_protocol,
            content_type,
        )

        await _release_read_session(self._session)
        affinity_hash = client_session_affinity_hash(request.headers, payload)
        affinity_store = self._affinity_store
        preferred_provider_id: int | None = None
        affinity_lookup_failed = False
        if affinity_hash is not None:
            try:
                if affinity_store is None:
                    affinity_store = SessionAffinityStore(
                        self._session,
                        ttl=timedelta(seconds=self._settings.route_affinity_ttl_seconds),
                    )
                preferred_provider_id = await affinity_store.resolve(
                    principal.api_key_id,
                    affinity_hash,
                )
            except Exception:
                affinity_lookup_failed = True
                logger.warning("session affinity lookup failed", exc_info=True)

        route_router = self._router_factory(self._session)
        try:
            route_kwargs: dict[str, Any] = {
                "required_protocol": required_protocol,
                "preferred_protocol": inbound_protocol,
                "requested_model": requested_model,
            }
            if preferred_provider_id is not None:
                route_kwargs["preferred_provider_id"] = preferred_provider_id
            initial_route = await route_router.select_route(resolved, principal, **route_kwargs)
        except NoRouteAvailable as exc:
            await _release_read_session(self._session)
            correlation_id = _audit_correlation_id(request)
            audit_metadata: dict[str, str | None] = {
                "requested_model": requested_model,
                "canonical_model": resolved.canonical_name,
            }
            if correlation_id is not None:
                audit_metadata["client_request_id"] = correlation_id
            audit_id = await self._audit.start_request(
                RequestContext(
                    user_id=principal.user_id,
                    api_key_id=principal.api_key_id,
                    model_id=resolved.model_id,
                    requested_model=requested_model,
                    resolved_model=resolved.canonical_name,
                    inbound_protocol=inbound_protocol,
                    transport="http",
                    stream=canonical.stream,
                    headers=_audit_headers(request, correlation_id),
                    metadata=audit_metadata,
                ),
                raw_body,
                request_id=uuid4(),
            )
            await self._audit.fail_request(
                audit_id,
                RequestFailure(
                    error_code=exc.code,
                    http_status=exc.status_code,
                    latency_ms=_elapsed_ms(started_at),
                ),
            )
            raise
        selected_model_id = initial_route.model_id

        priced_model: Model | None = None
        try:
            if isinstance(self._session, AsyncSession):
                priced_model = await self._session.scalar(
                    select(Model)
                    .where(Model.id == selected_model_id)
                    .options(
                        selectinload(Model.price_tiers),
                        selectinload(Model.time_price_rules),
                    )
                )
            else:
                priced_model = await self._session.get(Model, selected_model_id)
            if priced_model is None:
                raise RuntimeError("resolved catalog model disappeared")
            maximum_public_multiplier = getattr(
                route_router,
                "maximum_eligible_public_multiplier",
                None,
            )
            maximum_retry_public_multiplier = (
                await maximum_public_multiplier(
                    selected_model_id,
                    principal,
                    required_protocol,
                )
                if maximum_public_multiplier is not None
                else None
            )
            reservation_public_multiplier = max(
                initial_route.provider_public_multiplier,
                maximum_retry_public_multiplier or Decimal("0"),
            )
            await _release_read_session(self._session)
            request_id = uuid4()
            billing_key = _billing_key(principal, request_id)
            estimated_input_tokens = await estimate_request_tokens_async(canonical)
            reservation = await self._billing.reserve_balance(
                user_id=principal.user_id,
                model=priced_model,
                estimated_input_tokens=estimated_input_tokens,
                max_output_tokens=canonical.max_output_tokens,
                idempotency_key=billing_key,
                request_id=request_id,
                recovery=self._recovery_snapshot(
                    billing_key,
                    CanonicalUsage(0, 0),
                    UsageSource.ESTIMATED,
                    cost=Decimal("0"),
                    cost_amount=Decimal("0"),
                ),
                provider_public_multiplier=reservation_public_multiplier,
            )
        except GatewayError as exc:
            await _release_read_session(self._session)
            await _run_cleanup_shielded(_release_unstarted_half_open(route_router, initial_route))
            correlation_id = _audit_correlation_id(request)
            selected_canonical_model = (
                priced_model.canonical_name if priced_model is not None else resolved.canonical_name
            )
            billing_failure_metadata: dict[str, str | None] = {
                "requested_model": requested_model,
                "canonical_model": selected_canonical_model,
            }
            if correlation_id is not None:
                billing_failure_metadata["client_request_id"] = correlation_id
            audit_id = await self._audit.start_request(
                RequestContext(
                    user_id=principal.user_id,
                    api_key_id=principal.api_key_id,
                    model_id=selected_model_id,
                    requested_model=requested_model,
                    resolved_model=selected_canonical_model,
                    inbound_protocol=inbound_protocol,
                    transport="http",
                    stream=canonical.stream,
                    headers=_audit_headers(request, correlation_id),
                    metadata=billing_failure_metadata,
                ),
                raw_body,
                request_id=uuid4(),
            )
            await self._audit.fail_request(
                audit_id,
                RequestFailure(
                    error_code=exc.code,
                    http_status=exc.status_code,
                    latency_ms=_elapsed_ms(started_at),
                ),
            )
            raise
        except BaseException:
            await _run_cleanup_shielded(_release_unstarted_half_open(route_router, initial_route))
            raise

        audit_id = uuid4()
        attempt_response: _AttemptResponse | None = None
        settled = False
        settled_cost = Decimal("0")
        settled_cost_amount = Decimal("0")
        pending_usage_result: UsageResult | None = None
        settled_usage_result: UsageResult | None = None
        audit_terminal = False
        provider: Provider | None = None
        try:
            correlation_id = _audit_correlation_id(request)
            affinity_status = SessionAffinityStatus(
                _session_affinity_status(
                    affinity_hash=affinity_hash,
                    preferred_provider_id=preferred_provider_id,
                    selected_provider_id=initial_route.provider_id,
                    lookup_failed=affinity_lookup_failed,
                )
            )
            audit_metadata = {
                "requested_model": requested_model,
                "canonical_model": priced_model.canonical_name,
                "session_affinity": affinity_status.value,
            }
            if correlation_id is not None:
                audit_metadata["client_request_id"] = correlation_id
            audit_id = await self._audit.start_request(
                RequestContext(
                    user_id=principal.user_id,
                    api_key_id=principal.api_key_id,
                    model_id=selected_model_id,
                    requested_model=requested_model,
                    resolved_model=priced_model.canonical_name,
                    inbound_protocol=inbound_protocol,
                    transport="http",
                    stream=canonical.stream,
                    headers=_audit_headers(request, correlation_id),
                    metadata=audit_metadata,
                    session_affinity_status=affinity_status,
                ),
                raw_body,
                request_id=audit_id,
            )
            stream_context: GatewayContext | None = None
            stream_iterator: AsyncIterator[bytes] | None = None
            prefetched_frame: bytes | None = None
            if canonical.stream:
                (
                    attempt_response,
                    stream_context,
                    stream_iterator,
                    prefetched_frame,
                ) = await self._open_stream_with_prefetch(
                    request=request,
                    prepared=prepared,
                    principal=principal,
                    model_id=selected_model_id,
                    router=route_router,
                    initial_route=initial_route,
                    inbound_protocol=inbound_protocol,
                    estimated_input_tokens=estimated_input_tokens,
                    started_at=started_at,
                    preferred_provider_id=preferred_provider_id,
                )
                if stream_context is not None:
                    prefetched_usage = _stream_usage_result(
                        stream_context,
                        replace(canonical, model=attempt_response.route.upstream_model),
                    )
                    prefetched_provider = await self._session.get(
                        Provider, attempt_response.route.provider_id
                    )
                    await _release_read_session(self._session)
                    prefetched_cost, prefetched_cost_amount = _settlement_costs(
                        model=priced_model,
                        usage=prefetched_usage.usage,
                        cost=None,
                        cost_amount=None,
                        provider=prefetched_provider,
                        pricing_at=reservation.pricing_at,
                        **_provider_pricing_kwargs(attempt_response.route),
                    )
                    await self._persist_recovery(
                        reservation,
                        self._recovery_snapshot(
                            billing_key,
                            prefetched_usage.usage,
                            prefetched_usage.usage_source,
                            cost=prefetched_cost,
                            cost_amount=prefetched_cost_amount,
                        ),
                    )
            else:
                attempt_response = await self._send_with_failover(
                    request=request,
                    prepared=prepared,
                    principal=principal,
                    model_id=selected_model_id,
                    router=route_router,
                    initial_route=initial_route,
                    preferred_provider_id=preferred_provider_id,
                )
            route = attempt_response.route
            upstream = attempt_response.response

            # Load the provider for billing multiplier application
            provider = await self._session.get(Provider, route.provider_id)
            await _release_read_session(self._session)

            if upstream.status_code >= 400:
                if canonical.stream:
                    await upstream.aread()
                settlement = await self._settle_zero(reservation, billing_key)
                settled = True
                settled_cost = settlement.actual_cost
                settled_cost_amount = settlement.cost_amount
                output = _same_protocol_error_output(inbound_protocol, route, upstream)
                await self._audit.fail_request(
                    audit_id,
                    RequestFailure(
                        error_code="upstream_error",
                        provider_id=route.provider_id,
                        model_route_id=route.route_id,
                        outbound_protocol=route.protocol,
                        http_status=upstream.status_code,
                        cost=settlement.actual_cost,
                        cost_amount=settlement.cost_amount,
                        latency_ms=_elapsed_ms(started_at),
                        headers=dict(upstream.headers),
                        body=upstream.content,
                        metadata={"attempts": attempt_response.attempts},
                    ),
                )
                audit_terminal = True
                if output is not None:
                    await upstream.aclose()
                    return output
                await upstream.aclose()
                raise UpstreamError("The upstream provider rejected the request")

            if affinity_hash is not None and affinity_store is not None:
                try:
                    await affinity_store.bind(
                        principal.api_key_id,
                        affinity_hash,
                        route.provider_id,
                    )
                except Exception:
                    logger.warning("session affinity update failed", exc_info=True)

            if canonical.stream:
                if stream_context is None or stream_iterator is None or prefetched_frame is None:
                    raise UpstreamError("The upstream provider returned an empty stream")
                lifecycle = _StreamLifecycle(
                    service=self,
                    context=stream_context,
                    upstream=upstream,
                    source=stream_iterator,
                    prefetched_frame=prefetched_frame,
                    request=replace(canonical, model=route.upstream_model),
                    reservation=reservation,
                    billing_key=billing_key,
                    audit_id=audit_id,
                    route=route,
                    attempts=attempt_response.attempts,
                    router=attempt_response.router,
                    priced_model=priced_model,
                    provider=provider,
                    started_at=started_at,
                )
                return GatewayStreamOutput(
                    lifecycle=lifecycle,
                    status_code=upstream.status_code,
                    content_type=upstream.headers.get("content-type", "text/event-stream"),
                )

            converted = attempt_response.converted
            if converted is None:
                raise RuntimeError("non-streaming response was not converted")
            output = converted.output
            response_payload = converted.payload
            canonical_response = converted.canonical
            usage_result = await _resolve_response_usage(
                route=route,
                response_payload=response_payload,
                request=replace(canonical, model=route.upstream_model),
                canonical_response=canonical_response,
                response_body=upstream.content,
                openai_operation=prepared.openai_operation,
                native_openai_operation=_route_uses_native_openai_operation(prepared, route),
            )
            pending_usage_result = usage_result
            pending_cost, pending_cost_amount = _settlement_costs(
                model=priced_model,
                usage=usage_result.usage,
                cost=None,
                cost_amount=None,
                pricing_at=reservation.pricing_at,
                provider=provider,
                **_provider_pricing_kwargs(route),
            )
            await self._persist_recovery(
                reservation,
                self._recovery_snapshot(
                    billing_key,
                    usage_result.usage,
                    usage_result.usage_source,
                    cost=pending_cost,
                    cost_amount=pending_cost_amount,
                ),
            )
            settlement = await self._billing.settle_request(
                reservation_id=reservation.ledger_entry_id,
                idempotency_key=billing_key,
                model=priced_model,
                usage=usage_result.usage,
                usage_source=usage_result.usage_source,
                provider=provider,
                **_provider_pricing_kwargs(route),
            )
            settled = True
            settled_cost = settlement.actual_cost
            settled_cost_amount = settlement.cost_amount
            settled_usage_result = usage_result
            await self._audit.complete_request(
                audit_id,
                RequestResult(
                    provider_id=route.provider_id,
                    model_route_id=route.route_id,
                    outbound_protocol=route.protocol,
                    http_status=output.status_code,
                    prompt_tokens=usage_result.usage.input_tokens,
                    completion_tokens=usage_result.usage.output_tokens,
                    cache_read_tokens=usage_result.usage.cache_read_tokens,
                    cache_write_tokens=usage_result.usage.cache_write_tokens,
                    cache_write_tokens_30m=usage_result.usage.cache_write_tokens_30m,
                    cache_write_tokens_12h=usage_result.usage.cache_write_tokens_12h,
                    usage_source=usage_result.usage_source,
                    cost=settlement.actual_cost,
                    cost_amount=settlement.cost_amount,
                    latency_ms=_elapsed_ms(started_at),
                    headers=dict(upstream.headers),
                    body=output.body,
                    metadata={"attempts": attempt_response.attempts},
                ),
            )
            audit_terminal = True
            return output
        except BaseException as exc:
            if attempt_response is not None:
                await _close_response_auxiliary(
                    attempt_response.response,
                    attempt_response.route,
                    attempt_response.attempts,
                )
            final_route = (
                attempt_response.route
                if attempt_response is not None
                else getattr(exc, "route", None)
            )
            attempts = (
                attempt_response.attempts
                if attempt_response is not None
                else getattr(exc, "attempts", ())
            )
            await _run_cleanup_shielded(
                self._cleanup_after_failure(
                    reservation=reservation,
                    billing_key=billing_key,
                    audit_id=audit_id,
                    exc=exc,
                    final_route=final_route,
                    attempts=attempts,
                    settled=settled,
                    settled_cost=settled_cost,
                    settled_cost_amount=settled_cost_amount,
                    priced_model=priced_model,
                    pending_usage_result=pending_usage_result,
                    settled_usage_result=settled_usage_result,
                    audit_terminal=audit_terminal,
                    started_at=started_at,
                )
            )
            if final_route is not None:
                await _run_cleanup_shielded(_release_unstarted_half_open(route_router, final_route))
            await _run_cleanup_shielded(_release_unstarted_half_open(route_router, initial_route))
            raise

    async def _open_stream_with_prefetch(
        self,
        *,
        request: Request,
        prepared: _PreparedRequest,
        principal: ApiKeyPrincipal,
        model_id: int,
        router: RouteSelector,
        initial_route: RouteCandidate | None,
        inbound_protocol: Protocol,
        estimated_input_tokens: int,
        started_at: float,
        preferred_provider_id: int | None = None,
    ) -> tuple[
        _AttemptResponse,
        GatewayContext | None,
        AsyncIterator[bytes] | None,
        bytes | None,
    ]:
        attempted_route_ids: set[int] = set()
        attempts: list[dict[str, Any]] = []
        last_attempt: _AttemptResponse | None = None
        last_prefetch_failure: BaseException | None = None
        while True:
            selected_route = initial_route
            initial_route = None
            try:
                attempt = await self._send_with_failover(
                    request=request,
                    prepared=prepared,
                    principal=principal,
                    model_id=model_id,
                    router=router,
                    initial_route=selected_route,
                    attempted_route_ids=attempted_route_ids,
                    attempts=attempts,
                    preferred_provider_id=preferred_provider_id,
                )
            except (UpstreamError, UpstreamTimeout) as exc:
                if last_attempt is not None:
                    if isinstance(last_prefetch_failure, httpx.TimeoutException):
                        raise UpstreamTimeout(
                            "The upstream provider timed out",
                            route=last_attempt.route,
                            attempts=tuple(attempts),
                        ) from last_prefetch_failure
                    exc.route = last_attempt.route
                    exc.attempts = tuple(attempts)
                raise
            if attempt.response.status_code >= 400:
                return attempt, None, None, None
            context = GatewayContext(
                source_protocol=attempt.route.protocol,
                target_protocol=inbound_protocol,
                endpoint_path=prepared.endpoint_path,
                openai_operation=prepared.openai_operation,
                native_openai_passthrough=_route_uses_native_openai_operation(
                    prepared, attempt.route
                ),
                initial_input_tokens=estimated_input_tokens,
                audit_body_limit_bytes=self._settings.audit_body_limit_bytes,
                started_at=started_at,
            )
            iterator = stream_gateway_response(context, attempt.response)
            try:
                first_frame = await anext(iterator)
            except asyncio.CancelledError as exc:
                _annotate_failure(exc, attempt.route, attempt.attempts)
                await _close_stream_iterator(iterator)
                raise
            except StopAsyncIteration:
                failure: BaseException = UpstreamError(
                    "The upstream provider returned an empty stream"
                )
            except BaseException as exc:
                failure = exc
            else:
                attempts[-1]["outcome"] = "success"
                return (
                    replace(attempt, attempts=tuple(attempts)),
                    context,
                    iterator,
                    first_frame,
                )

            retryable = is_retryable_failure(exception=failure) or isinstance(
                failure,
                (GatewayError, ValueError),
            )
            attempts[-1]["outcome"] = "failure"
            attempts[-1]["error_code"] = (
                "upstream_timeout"
                if isinstance(failure, httpx.TimeoutException)
                else "upstream_error"
            )
            attempt = replace(attempt, attempts=tuple(attempts))
            last_attempt = attempt
            last_prefetch_failure = failure
            await _close_stream_iterator(iterator)
            if not retryable:
                raise UpstreamError(
                    "The upstream provider returned an invalid stream",
                    route=attempt.route,
                    attempts=attempt.attempts,
                ) from failure
            health_failure = await _record_health_auxiliary(
                "record_failure",
                router.record_failure(
                    attempt.route.route_id,
                    RouteFailure(exception=failure),
                ),
                attempt.route,
                attempt.attempts,
            )
            if health_failure is not None:
                raise health_failure

    async def _finalize_stream(
        self,
        *,
        context: GatewayContext,
        upstream: httpx.Response,
        request: CanonicalRequest,
        reservation: BalanceReservation,
        billing_key: str,
        audit_id: UUID,
        route: RouteCandidate,
        attempts: tuple[dict[str, Any], ...],
        router: RouteSelector,
        priced_model: Model,
        started_at: float,
        completed: bool,
        terminal_error: BaseException | None,
        downstream_failed: bool = False,
    ) -> None:
        try:
            await upstream.aclose()
        except BaseException as cleanup_exc:
            _log_cleanup_failure("stream_response_close", cleanup_exc)

        # Load provider for billing multiplier application
        provider = await self._session.get(Provider, route.provider_id)
        await _release_read_session(self._session)

        usage_result = _stream_usage_result(context, request)
        settlement_cost = Decimal("0")
        settlement_cost_amount = Decimal("0")
        billing_recovery_pending = False
        try:
            pending_cost, pending_cost_amount = _settlement_costs(
                model=priced_model,
                usage=usage_result.usage,
                cost=None,
                cost_amount=None,
                pricing_at=reservation.pricing_at,
                provider=provider,
                **_provider_pricing_kwargs(route),
            )
            await self._persist_recovery(
                reservation,
                self._recovery_snapshot(
                    billing_key,
                    usage_result.usage,
                    usage_result.usage_source,
                    cost=pending_cost,
                    cost_amount=pending_cost_amount,
                ),
            )
            settlement = await self._billing.settle_request(
                reservation_id=reservation.ledger_entry_id,
                idempotency_key=billing_key,
                model=priced_model,
                usage=usage_result.usage,
                usage_source=usage_result.usage_source,
                provider=provider,
                **_provider_pricing_kwargs(route),
            )
            settlement_cost = settlement.actual_cost
            settlement_cost_amount = settlement.cost_amount
        except BaseException as cleanup_exc:
            billing_recovery_pending = True
            _log_cleanup_failure("stream_settlement", cleanup_exc)

        disconnected = isinstance(
            terminal_error,
            (asyncio.CancelledError, GeneratorExit, ClientDisconnect, BrokenPipeError),
        )
        successful = completed and not context.error_observed
        effective_error = terminal_error
        if context.error_observed and effective_error is None:
            effective_error = UpstreamError("The upstream provider returned a stream error")
        try:
            if successful:
                await self._audit.complete_request(
                    audit_id,
                    RequestResult(
                        provider_id=route.provider_id,
                        model_route_id=route.route_id,
                        outbound_protocol=route.protocol,
                        http_status=upstream.status_code,
                        prompt_tokens=usage_result.usage.input_tokens,
                        completion_tokens=usage_result.usage.output_tokens,
                        cache_read_tokens=usage_result.usage.cache_read_tokens,
                        cache_write_tokens=usage_result.usage.cache_write_tokens,
                        cache_write_tokens_30m=usage_result.usage.cache_write_tokens_30m,
                        cache_write_tokens_12h=usage_result.usage.cache_write_tokens_12h,
                        usage_source=usage_result.usage_source,
                        cost=settlement_cost,
                        cost_amount=settlement_cost_amount,
                        latency_ms=_elapsed_ms(started_at),
                        first_token_ms=context.first_token_ms,
                        headers=dict(upstream.headers),
                        body=context.audit_preview,
                        tool_risk=context.tool_risk.summary(),
                        metadata={
                            "attempts": attempts,
                            "billing_recovery_pending": billing_recovery_pending,
                        },
                    ),
                )
            else:
                await self._audit.fail_request(
                    audit_id,
                    RequestFailure(
                        error_code=(
                            "client_disconnected"
                            if disconnected
                            else _public_error_code(
                                effective_error or UpstreamError("stream failed")
                            )
                        ),
                        client_disconnected=disconnected,
                        provider_id=route.provider_id,
                        model_route_id=route.route_id,
                        outbound_protocol=route.protocol,
                        http_status=upstream.status_code,
                        prompt_tokens=usage_result.usage.input_tokens,
                        completion_tokens=usage_result.usage.output_tokens,
                        cache_read_tokens=usage_result.usage.cache_read_tokens,
                        cache_write_tokens=usage_result.usage.cache_write_tokens,
                        cache_write_tokens_30m=usage_result.usage.cache_write_tokens_30m,
                        cache_write_tokens_12h=usage_result.usage.cache_write_tokens_12h,
                        usage_source=usage_result.usage_source,
                        cost=settlement_cost,
                        cost_amount=settlement_cost_amount,
                        latency_ms=_elapsed_ms(started_at),
                        first_token_ms=context.first_token_ms,
                        headers=dict(upstream.headers),
                        body=context.audit_preview,
                        tool_risk=context.tool_risk.summary(),
                        metadata={
                            "attempts": attempts,
                            "billing_recovery_pending": billing_recovery_pending,
                        },
                    ),
                )
        except BaseException as cleanup_exc:
            _log_cleanup_failure("stream_audit", cleanup_exc)

        if disconnected or downstream_failed:
            await _release_unstarted_half_open(router, route)
            return
        health_operation = (
            router.record_success(route.route_id)
            if successful
            else router.record_failure(
                route.route_id,
                RouteFailure(exception=effective_error or RuntimeError("stream failed")),
            )
        )
        try:
            await health_operation
        except BaseException as cleanup_exc:
            _log_cleanup_failure("stream_health", cleanup_exc)

    async def _cleanup_after_failure(
        self,
        *,
        reservation: BalanceReservation,
        billing_key: str,
        audit_id: UUID,
        exc: BaseException,
        final_route: RouteCandidate | None,
        attempts: tuple[dict[str, Any], ...],
        settled: bool,
        settled_cost: Decimal,
        settled_cost_amount: Decimal,
        priced_model: Model,
        pending_usage_result: UsageResult | None,
        settled_usage_result: UsageResult | None,
        audit_terminal: bool,
        started_at: float,
    ) -> None:
        # Load provider for billing multiplier application (if route is known)
        provider: Provider | None = None
        if final_route is not None:
            provider = await self._session.get(Provider, final_route.provider_id)
            await _release_read_session(self._session)

        cleanup_cost = settled_cost
        cleanup_cost_amount = settled_cost_amount
        charged_usage_result = settled_usage_result
        if not settled:
            try:
                if pending_usage_result is None:
                    zero_settlement = await self._settle_zero(reservation, billing_key)
                    cleanup_cost = zero_settlement.actual_cost
                    cleanup_cost_amount = zero_settlement.cost_amount
                else:
                    recovered = await self._billing.settle_request(
                        reservation_id=reservation.ledger_entry_id,
                        idempotency_key=billing_key,
                        model=priced_model,
                        usage=pending_usage_result.usage,
                        usage_source=pending_usage_result.usage_source,
                        provider=provider,
                        **_provider_pricing_kwargs(final_route),
                    )
                    cleanup_cost = recovered.actual_cost
                    cleanup_cost_amount = recovered.cost_amount
                    charged_usage_result = pending_usage_result
            except IdempotencyConflict:
                pass
            except BaseException as cleanup_exc:
                _log_cleanup_failure("settlement", cleanup_exc)
        if audit_terminal:
            return
        try:
            await self._audit.fail_request(
                audit_id,
                RequestFailure(
                    error_code=_public_error_code(exc),
                    client_disconnected=isinstance(exc, asyncio.CancelledError),
                    provider_id=(final_route.provider_id if final_route is not None else None),
                    model_route_id=(final_route.route_id if final_route is not None else None),
                    outbound_protocol=(final_route.protocol if final_route is not None else None),
                    http_status=getattr(exc, "status_code", None),
                    prompt_tokens=(
                        charged_usage_result.usage.input_tokens
                        if charged_usage_result is not None
                        else 0
                    ),
                    completion_tokens=(
                        charged_usage_result.usage.output_tokens
                        if charged_usage_result is not None
                        else 0
                    ),
                    cache_read_tokens=(
                        charged_usage_result.usage.cache_read_tokens
                        if charged_usage_result is not None
                        else 0
                    ),
                    cache_write_tokens=(
                        charged_usage_result.usage.cache_write_tokens
                        if charged_usage_result is not None
                        else 0
                    ),
                    cache_write_tokens_30m=(
                        charged_usage_result.usage.cache_write_tokens_30m
                        if charged_usage_result is not None
                        else 0
                    ),
                    cache_write_tokens_12h=(
                        charged_usage_result.usage.cache_write_tokens_12h
                        if charged_usage_result is not None
                        else 0
                    ),
                    usage_source=(
                        charged_usage_result.usage_source
                        if charged_usage_result is not None
                        else None
                    ),
                    cost=cleanup_cost,
                    cost_amount=cleanup_cost_amount,
                    latency_ms=_elapsed_ms(started_at),
                    headers=getattr(exc, "upstream_headers", {}),
                    body=getattr(exc, "upstream_body", None),
                    metadata={
                        "attempts": attempts,
                        "billing_recovery_pending": (
                            pending_usage_result is not None and charged_usage_result is None
                        ),
                    },
                ),
            )
        except BaseException as cleanup_exc:
            _log_cleanup_failure("audit", cleanup_exc)

    async def _send_with_failover(
        self,
        *,
        request: Request,
        prepared: _PreparedRequest,
        principal: ApiKeyPrincipal,
        model_id: int,
        router: RouteSelector | None = None,
        initial_route: RouteCandidate | None = None,
        attempted_route_ids: set[int] | None = None,
        attempts: list[dict[str, Any]] | None = None,
        preferred_provider_id: int | None = None,
    ) -> _AttemptResponse:
        router = router or self._router_factory(self._session)
        attempted_route_ids = attempted_route_ids if attempted_route_ids is not None else set()
        attempts = attempts if attempts is not None else []
        last_failure: BaseException | httpx.Response | None = None
        last_route: RouteCandidate | None = None

        while True:
            if initial_route is not None:
                route = initial_route
                initial_route = None
            else:
                try:
                    route_kwargs: dict[str, Any] = {
                        "required_protocol": prepared.required_protocol,
                        "preferred_protocol": prepared.inbound_protocol,
                        "requested_model": prepared.requested_model,
                        "excluded_route_ids": attempted_route_ids,
                    }
                    if preferred_provider_id is not None:
                        route_kwargs["preferred_provider_id"] = preferred_provider_id
                    route = await router.select_route(model_id, principal, **route_kwargs)
                except NoRouteAvailable:
                    await _release_read_session(self._session)
                    if not attempts:
                        raise
                    if isinstance(last_failure, httpx.TimeoutException):
                        raise UpstreamTimeout(
                            "The upstream provider timed out",
                            route=last_route,
                            attempts=tuple(attempts),
                        ) from last_failure
                    if isinstance(last_failure, UpstreamError):
                        raise UpstreamError(
                            last_failure.message,
                            route=last_route,
                            attempts=tuple(attempts),
                            upstream_headers=last_failure.upstream_headers,
                            upstream_body=last_failure.upstream_body,
                        ) from last_failure
                    raise UpstreamError(
                        "No upstream provider completed the request",
                        route=last_route,
                        attempts=tuple(attempts),
                    )

            try:
                await _release_read_session(self._session)
            except asyncio.CancelledError as exc:
                _annotate_failure(exc, route, tuple(attempts))
                raise

            attempted_route_ids.add(route.route_id)
            last_route = route
            try:
                body = _upstream_body(
                    prepared,
                    route,
                    default_max_output_tokens=self._settings.billing_default_max_output_tokens,
                )
                url = upstream_url(
                    route.protocol,
                    route.base_url,
                    route.upstream_model,
                    stream=prepared.canonical.stream,
                    openai_operation=_outbound_openai_operation(prepared, route),
                )
                if route.protocol is prepared.inbound_protocol and request.query_params:
                    url = merge_upstream_query(url, tuple(request.query_params.multi_items()))
                upstream_request = build_upstream_request(
                    route,
                    request.headers,
                    body,
                    settings=self._settings,
                    url=url,
                )
            except UnsupportedFeatureError as exc:
                raise _RoutedGatewayError(exc, route, tuple(attempts)) from exc
            except Exception as exc:
                raise UpstreamError(
                    "The upstream request could not be prepared",
                    route=route,
                    attempts=tuple(attempts),
                ) from exc
            try:
                client = await self._http_clients.client_for(
                    url,
                    provider_id=route.provider_id,
                    proxy_config_encrypted=route.proxy_config_encrypted,
                )
                upstream = await client.send(
                    upstream_request,
                    stream=prepared.canonical.stream,
                )
            except asyncio.CancelledError as exc:
                _annotate_failure(exc, route, tuple(attempts))
                raise
            except Exception as exc:
                if not is_retryable_failure(exception=exc):
                    raise UpstreamError(
                        "The upstream request failed",
                        route=route,
                        attempts=tuple(attempts),
                    ) from exc
                attempts.append(_attempt_summary(route, len(attempts) + 1, exception=exc))
                last_failure = exc
                health_failure = await _record_health_auxiliary(
                    "record_failure",
                    router.record_failure(route.route_id, RouteFailure(exception=exc)),
                    route,
                    tuple(attempts),
                )
                if health_failure is not None:
                    raise health_failure
                continue

            if upstream.status_code == 403:
                await upstream.aread()
            if is_provider_quota_exhausted_response(upstream):
                attempts.append(
                    _attempt_summary(
                        route,
                        len(attempts) + 1,
                        status_code=upstream.status_code,
                    )
                )
                last_failure = upstream
                health_failure = await _record_health_auxiliary(
                    "record_failure",
                    router.record_failure(
                        route.route_id,
                        RouteFailure(
                            status_code=upstream.status_code,
                            error_code="insufficient_user_quota",
                        ),
                    ),
                    route,
                    tuple(attempts),
                )
                close_failure = await _close_response_auxiliary(
                    upstream,
                    route,
                    tuple(attempts),
                )
                if health_failure is not None:
                    raise health_failure
                if close_failure is not None:
                    raise close_failure
                continue

            if is_retryable_failure(status_code=upstream.status_code):
                attempts.append(
                    _attempt_summary(
                        route,
                        len(attempts) + 1,
                        status_code=upstream.status_code,
                    )
                )
                last_failure = upstream
                health_failure = await _record_health_auxiliary(
                    "record_failure",
                    router.record_failure(route.route_id, upstream.status_code),
                    route,
                    tuple(attempts),
                )
                close_failure = await _close_response_auxiliary(
                    upstream,
                    route,
                    tuple(attempts),
                )
                if health_failure is not None:
                    raise health_failure
                if close_failure is not None:
                    raise close_failure
                continue

            summary = _attempt_summary(
                route,
                len(attempts) + 1,
                status_code=upstream.status_code,
                succeeded=upstream.status_code < 400,
            )
            if prepared.canonical.stream and upstream.status_code < 400:
                summary["outcome"] = "pending"
            attempts.append(summary)
            if prepared.canonical.stream and upstream.status_code < 400:
                return _AttemptResponse(route, upstream, tuple(attempts), router)
            if upstream.status_code >= 400:
                health_failure = await _record_health_auxiliary(
                    "record_failure",
                    router.record_failure(route.route_id, upstream.status_code),
                    route,
                    tuple(attempts),
                )
                if health_failure is not None:
                    await _close_response_auxiliary(upstream, route, tuple(attempts))
                    raise health_failure
                return _AttemptResponse(route, upstream, tuple(attempts), router)

            try:
                output, response_payload, canonical_response = _convert_response(
                    inbound_protocol=prepared.inbound_protocol,
                    endpoint_path=prepared.endpoint_path,
                    openai_operation=prepared.openai_operation,
                    route=route,
                    upstream=upstream,
                )
            except UpstreamError as exc:
                summary["outcome"] = "failure"
                summary["error_code"] = "invalid_response"
                last_failure = UpstreamError(
                    exc.message,
                    route=route,
                    attempts=tuple(attempts),
                    upstream_headers=dict(upstream.headers),
                    upstream_body=upstream.content,
                )
                health_failure = await _record_health_auxiliary(
                    "record_failure",
                    router.record_failure(
                        route.route_id,
                        RouteFailure(status_code=502, error_code="invalid_response"),
                    ),
                    route,
                    tuple(attempts),
                )
                close_failure = await _close_response_auxiliary(
                    upstream,
                    route,
                    tuple(attempts),
                )
                if health_failure is not None:
                    raise health_failure
                if close_failure is not None:
                    raise close_failure
                continue

            health_failure = await _record_health_auxiliary(
                "record_success",
                router.record_success(route.route_id),
                route,
                tuple(attempts),
            )
            if health_failure is not None:
                await _close_response_auxiliary(upstream, route, tuple(attempts))
                raise health_failure
            return _AttemptResponse(
                route,
                upstream,
                tuple(attempts),
                router,
                _ConvertedResponse(output, response_payload, canonical_response),
            )

    async def _settle_zero(
        self,
        reservation: BalanceReservation,
        billing_key: str,
    ) -> SettlementResult:
        return await self._billing.settle_request(
            reservation_id=reservation.ledger_entry_id,
            idempotency_key=billing_key,
            cost=Decimal("0"),
        )

    def _recovery_snapshot(
        self,
        billing_key: str,
        usage: CanonicalUsage,
        usage_source: UsageSource,
        *,
        cost: Decimal,
        cost_amount: Decimal,
    ) -> ReservationRecovery:
        return ReservationRecovery(
            settlement_key=billing_key,
            usage=usage,
            usage_source=usage_source,
            expires_at=datetime.now(UTC).replace(tzinfo=None)
            + timedelta(seconds=self._settings.billing_reservation_ttl_seconds),
            cost=cost,
            cost_amount=cost_amount,
        )

    async def _persist_recovery(
        self,
        reservation: BalanceReservation | None,
        recovery: ReservationRecovery | None,
    ) -> None:
        if reservation is None or recovery is None:
            return
        updater = getattr(self._billing, "update_reservation_recovery", None)
        if updater is None:
            return
        try:
            await updater(
                reservation_id=reservation.ledger_entry_id,
                recovery=recovery,
            )
        except asyncio.CancelledError:
            raise
        except BaseException as exc:
            _log_cleanup_failure("reservation_recovery_update", exc)


def _provider_pricing_kwargs(route: RouteCandidate | None) -> dict[str, Any]:
    if route is None or route.provider_model_pricing is None:
        return {}
    return {"provider_model": route.provider_model_pricing}


class _StreamLifecycle:
    def __init__(
        self,
        *,
        service: GatewayService,
        context: GatewayContext,
        upstream: httpx.Response,
        source: AsyncIterator[bytes],
        prefetched_frame: bytes,
        request: CanonicalRequest,
        reservation: BalanceReservation,
        billing_key: str,
        audit_id: UUID,
        route: RouteCandidate,
        attempts: tuple[dict[str, Any], ...],
        router: RouteSelector,
        priced_model: Model,
        provider: Provider | None,
        started_at: float,
    ) -> None:
        self.context = context
        self._service = service
        self._upstream = upstream
        self._source = source
        self._prefetched_frame = prefetched_frame
        self._request = request
        self._reservation = reservation
        self._billing_key = billing_key
        self._audit_id = audit_id
        self._route = route
        self._attempts = attempts
        self._router = router
        self._priced_model = priced_model
        self._provider = provider
        self._started_at = started_at
        self._completed = False
        self._terminal_error: BaseException | None = None
        self._downstream_failed = False
        self._finalize_lock = asyncio.Lock()
        self._finalize_task: asyncio.Task[None] | None = None
        self._last_recovery_checkpoint_at = monotonic()

    def iterator(self) -> _StreamLifecycleIterator:
        return _StreamLifecycleIterator(self)

    def mark_completed(self) -> None:
        self._completed = True

    def note_error(self, exc: BaseException, *, downstream: bool = False) -> None:
        if self._terminal_error is None:
            self._terminal_error = exc
        self._downstream_failed = self._downstream_failed or downstream

    async def next_source(self) -> bytes:
        if self._prefetched_frame:
            frame = self._prefetched_frame
            self._prefetched_frame = b""
            return frame
        frame = await anext(self._source)
        checkpoint_at = monotonic()
        if checkpoint_at - self._last_recovery_checkpoint_at < _STREAM_RECOVERY_CHECKPOINT_SECONDS:
            return frame
        self._last_recovery_checkpoint_at = checkpoint_at
        usage_result = _stream_usage_result(self.context, self._request)
        pending_cost, pending_cost_amount = _settlement_costs(
            model=self._priced_model,
            usage=usage_result.usage,
            cost=None,
            cost_amount=None,
            provider=self._provider,
            pricing_at=self._reservation.pricing_at,
            **_provider_pricing_kwargs(self._route),
        )
        await self._service._persist_recovery(
            self._reservation,
            self._service._recovery_snapshot(
                self._billing_key,
                usage_result.usage,
                usage_result.usage_source,
                cost=pending_cost,
                cost_amount=pending_cost_amount,
            ),
        )
        return frame

    async def finalize_once(self) -> None:
        async with self._finalize_lock:
            if self._finalize_task is None:
                if not self._completed and self._terminal_error is None:
                    self._terminal_error = GeneratorExit()
                self._finalize_task = asyncio.create_task(self._finalize())
            task = self._finalize_task
        while True:
            try:
                await asyncio.shield(task)
                return
            except asyncio.CancelledError:
                if task.done():
                    return

    async def _finalize(self) -> None:
        await _close_stream_iterator(self._source)
        await self._service._finalize_stream(
            context=self.context,
            upstream=self._upstream,
            request=self._request,
            reservation=self._reservation,
            billing_key=self._billing_key,
            audit_id=self._audit_id,
            route=self._route,
            attempts=self._attempts,
            router=self._router,
            priced_model=self._priced_model,
            started_at=self._started_at,
            completed=self._completed,
            terminal_error=self._terminal_error,
            downstream_failed=self._downstream_failed,
        )


class _StreamLifecycleIterator:
    def __init__(self, lifecycle: _StreamLifecycle) -> None:
        self._lifecycle = lifecycle

    def __aiter__(self) -> _StreamLifecycleIterator:
        return self

    async def __anext__(self) -> bytes:
        try:
            return await self._lifecycle.next_source()
        except StopAsyncIteration:
            self._lifecycle.mark_completed()
            await self._lifecycle.finalize_once()
            raise
        except BaseException as exc:
            self._lifecycle.note_error(exc)
            await self._lifecycle.finalize_once()
            raise

    async def aclose(self) -> None:
        self._lifecycle.note_error(GeneratorExit())
        await self._lifecycle.finalize_once()


class _GatewayStreamingResponse(StreamingResponse):
    def __init__(self, lifecycle: _StreamLifecycle, **kwargs: Any) -> None:
        self._lifecycle = lifecycle
        super().__init__(lifecycle.iterator(), **kwargs)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except BaseException as exc:
            self._lifecycle.note_error(exc, downstream=True)
            raise
        finally:
            await self._lifecycle.finalize_once()


def upstream_url(
    protocol: Protocol | str,
    base_url: str,
    upstream_model: str,
    *,
    stream: bool = False,
    openai_operation: OpenAIOperation = "chat_completions",
) -> str:
    selected = Protocol(protocol)
    parsed_base = urlsplit(base_url)
    base_path = parsed_base.path.rstrip("/")
    if selected is Protocol.OPENAI:
        suffix = {
            "chat_completions": "chat/completions",
            "responses": "responses",
            "embeddings": "embeddings",
            "completions": "completions",
            "audio_speech": "audio/speech",
            "audio_transcriptions": "audio/transcriptions",
            "audio_translations": "audio/translations",
            "images_generations": "images/generations",
            "images_edits": "images/edits",
            "images_variations": "images/variations",
        }[openai_operation]
        path = f"{base_path}/{suffix}" if base_path.endswith("/v1") else f"{base_path}/v1/{suffix}"
        return urlunsplit(
            (parsed_base.scheme, parsed_base.netloc, path, parsed_base.query, parsed_base.fragment)
        )
    if selected is Protocol.CLAUDE:
        path = f"{base_path}/messages" if base_path.endswith("/v1") else f"{base_path}/v1/messages"
        return urlunsplit(
            (parsed_base.scheme, parsed_base.netloc, path, parsed_base.query, parsed_base.fragment)
        )
    if selected is Protocol.SYSTEMONE:
        path = (
            f"{base_path}/systemone" if base_path.endswith("/v1") else f"{base_path}/v1/systemone"
        )
        return urlunsplit(
            (parsed_base.scheme, parsed_base.netloc, path, parsed_base.query, parsed_base.fragment)
        )
    encoded_model = quote(upstream_model.removeprefix("models/"), safe="")
    prefix = base_path if base_path.endswith("/v1beta") else f"{base_path}/v1beta"
    method = "streamGenerateContent?alt=sse" if stream else "generateContent"
    path, generated_query = (
        f"{prefix}/models/{encoded_model}:{method}".split("?", 1)
        if "?" in method
        else (f"{prefix}/models/{encoded_model}:{method}", "")
    )
    query = parsed_base.query
    if generated_query:
        query = f"{query}&{generated_query}" if query else generated_query
    return urlunsplit((parsed_base.scheme, parsed_base.netloc, path, query, parsed_base.fragment))


def is_retryable_failure(
    *,
    status_code: int | None = None,
    exception: BaseException | None = None,
) -> bool:
    if status_code is not None:
        return status_code in {408, 429} or 500 <= status_code <= 599
    return isinstance(exception, (httpx.NetworkError, httpx.TimeoutException, ConnectionError))


def is_provider_quota_exhausted_response(response: httpx.Response) -> bool:
    if response.status_code != 403:
        return False
    try:
        payload = orjson.loads(response.content)
    except orjson.JSONDecodeError:
        return False
    if not is_object(payload):
        return False
    error = payload.get("error")
    if not is_object(error):
        return False
    return error.get("code") == "insufficient_user_quota" or (
        error.get("type") == "billing_error" and error.get("message") == "insufficient balance"
    )


def _request_payload(
    raw_body: bytes,
    protocol: Protocol,
    path_model: str | None,
    *,
    content_type: str | None = None,
    content_encoding: str | None = None,
) -> tuple[dict[str, Any], str]:
    if content_encoding is not None and content_encoding.strip().lower() not in {"", "identity"}:
        raise InvalidRequestError("Compressed request bodies (Content-Encoding) are not supported")
    if (
        protocol is Protocol.OPENAI
        and content_type is not None
        and _is_multipart_form_data(content_type)
    ):
        multipart_model = _multipart_model_value(raw_body, content_type)
        normalized_model = _normalize_requested_model(multipart_model, protocol)
        return {"model": normalized_model}, normalized_model
    try:
        payload = orjson.loads(raw_body)
    except (UnicodeDecodeError, orjson.JSONDecodeError):
        raise InvalidRequestError("Request body must contain valid JSON") from None
    if not is_object(payload):
        raise InvalidRequestError("Request body must be a JSON object")
    model: Any = path_model if protocol is Protocol.GEMINI else payload.get("model")
    if not isinstance(model, str):
        raise InvalidRequestError("A non-empty model is required")
    normalized_model = _normalize_requested_model(model, protocol)
    payload = payload.copy()
    payload["model"] = normalized_model
    return payload, normalized_model


@dataclass(frozen=True, slots=True)
class _MultipartPart:
    name: str | None
    filename: str | None
    content_start: int
    content_end: int


def _is_multipart_form_data(content_type: str | None) -> bool:
    return content_type is not None and content_type.split(";", 1)[0].strip().lower() == (
        "multipart/form-data"
    )


def _multipart_model_value(raw_body: bytes, content_type: str) -> str:
    for part in _multipart_parts(raw_body, content_type):
        if part.name == "model" and part.filename is None:
            try:
                return raw_body[part.content_start : part.content_end].decode("utf-8")
            except UnicodeDecodeError:
                raise InvalidRequestError("A non-empty model is required") from None
    raise InvalidRequestError("A non-empty model is required")


def _rewrite_multipart_model(raw_body: bytes, content_type: str, upstream_model: str) -> bytes:
    for part in _multipart_parts(raw_body, content_type):
        if part.name == "model" and part.filename is None:
            return (
                raw_body[: part.content_start]
                + upstream_model.encode("utf-8")
                + raw_body[part.content_end :]
            )
    raise InvalidRequestError("A non-empty model is required")


def _multipart_parts(raw_body: bytes, content_type: str) -> tuple[_MultipartPart, ...]:
    boundary = _multipart_boundary(content_type)
    delimiter = b"--" + boundary
    if not raw_body.startswith(delimiter):
        raise InvalidRequestError("Request body must contain valid multipart form data")

    parts: list[_MultipartPart] = []
    position = len(delimiter)
    while True:
        if raw_body[position : position + 2] == b"--":
            return tuple(parts)
        if raw_body[position : position + 2] != b"\r\n":
            raise InvalidRequestError("Request body must contain valid multipart form data")
        headers_start = position + 2
        headers_end = raw_body.find(b"\r\n\r\n", headers_start)
        if headers_end == -1:
            raise InvalidRequestError("Request body must contain valid multipart form data")
        headers = BytesHeaderParser().parsebytes(raw_body[headers_start:headers_end] + b"\r\n")
        next_delimiter = raw_body.find(b"\r\n" + delimiter, headers_end + 4)
        if next_delimiter == -1:
            raise InvalidRequestError("Request body must contain valid multipart form data")
        name = headers.get_param("name", header="content-disposition")
        filename = headers.get_param("filename", header="content-disposition")
        parts.append(
            _MultipartPart(
                name=name if isinstance(name, str) else None,
                filename=filename if isinstance(filename, str) else None,
                content_start=headers_end + 4,
                content_end=next_delimiter,
            )
        )
        position = next_delimiter + 2 + len(delimiter)


def _multipart_boundary(content_type: str) -> bytes:
    message = Message()
    message["content-type"] = content_type
    boundary = message.get_param("boundary", header="content-type")
    if message.get_content_type().lower() != "multipart/form-data" or not isinstance(boundary, str):
        raise InvalidRequestError("Request body must contain valid multipart form data")
    try:
        return boundary.encode("ascii")
    except UnicodeEncodeError:
        raise InvalidRequestError("Request body must contain valid multipart form data") from None


def _normalize_requested_model(model: str, protocol: Protocol) -> str:
    normalized = model.strip()
    if protocol is Protocol.GEMINI:
        normalized = normalized.removeprefix("models/")
    if not normalized:
        raise InvalidRequestError("A non-empty model is required")
    return normalized


def _ensure_model_selector_length(model: str) -> None:
    if len(model) > MODEL_SELECTOR_MAX_LENGTH:
        raise InvalidRequestError(
            f"Model selector must be at most {MODEL_SELECTOR_MAX_LENGTH} characters"
        )


def _audit_model_selector_identity(model: str) -> str:
    """Represent rejected overlong selectors unambiguously within the audit column."""
    if len(model) <= MODEL_SELECTOR_MAX_LENGTH:
        return model
    digest_marker = f"...[sha256:{sha256(model.encode()).hexdigest()}]"
    prefix_length = MODEL_SELECTOR_MAX_LENGTH - len(digest_marker)
    return f"{model[:prefix_length]}{digest_marker}"


def _decode_gateway_request(
    payload: Mapping[str, Any],
    inbound_protocol: Protocol,
    openai_operation: OpenAIOperation,
) -> CanonicalRequest:
    if inbound_protocol is Protocol.OPENAI and openai_operation in {"embeddings", "completions"}:
        return _native_openai_billing_request(payload, openai_operation)
    if inbound_protocol is Protocol.OPENAI and openai_operation in _NATIVE_OPENAI_OPERATIONS:
        return _native_passthrough_billing_request(payload)
    if inbound_protocol is Protocol.OPENAI and openai_operation == "responses":
        return _native_responses_billing_request(payload)
    try:
        return get_adapter(inbound_protocol).decode_request(payload)
    except (GatewayError, ValueError):
        return _native_passthrough_billing_request(payload)


def _native_passthrough_billing_request(payload: Mapping[str, Any]) -> CanonicalRequest:
    model = payload.get("model")
    if not isinstance(model, str):
        raise InvalidRequestError("A non-empty model is required")
    prompt_texts = tuple(
        text
        for field in ("system", "instructions", "input", "messages", "contents")
        for text in _native_prompt_texts(payload.get(field))
    )
    max_output_tokens = _native_max_output_tokens(payload)
    return CanonicalRequest(
        model=model,
        messages=(
            (CanonicalMessage(role="user", content=tuple(TextPart(text) for text in prompt_texts)),)
            if prompt_texts
            else ()
        ),
        system=(),
        tools=(),
        tool_choice=None,
        temperature=None,
        top_p=None,
        max_output_tokens=max_output_tokens,
        stop_sequences=(),
        stream=payload.get("stream") is True,
        metadata={},
    )


def _native_prompt_texts(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list):
        return tuple(text for item in value for text in _native_prompt_texts(item))
    if not isinstance(value, Mapping):
        return ()
    return tuple(
        text
        for field in ("text", "content", "parts")
        for text in _native_prompt_texts(value.get(field))
    )


def _native_max_output_tokens(payload: Mapping[str, Any]) -> int | None:
    for value in (payload.get("max_tokens"), payload.get("max_output_tokens")):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    generation_config = payload.get("generationConfig")
    if isinstance(generation_config, Mapping):
        value = generation_config.get("maxOutputTokens")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _native_openai_billing_request(
    payload: Mapping[str, Any],
    operation: Literal["embeddings", "completions"],
) -> CanonicalRequest:
    model = payload.get("model")
    if not isinstance(model, str):
        raise InvalidRequestError("A non-empty model is required")
    source = payload.get("input") if operation == "embeddings" else payload.get("prompt")
    texts = _native_text_values(source)
    messages = (
        (CanonicalMessage(role="user", content=tuple(TextPart(value) for value in texts)),)
        if texts
        else ()
    )
    max_tokens = payload.get("max_tokens")
    max_output_tokens = (
        max_tokens if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) else None
    )
    stop = payload.get("stop")
    stop_sequences = (
        (stop,)
        if isinstance(stop, str)
        else tuple(value for value in stop if isinstance(value, str))
        if isinstance(stop, list)
        else ()
    )
    temperature = payload.get("temperature")
    top_p = payload.get("top_p")
    return CanonicalRequest(
        model=model,
        messages=messages,
        system=(),
        tools=(),
        tool_choice=None,
        temperature=(
            float(temperature)
            if isinstance(temperature, (int, float)) and not isinstance(temperature, bool)
            else None
        ),
        top_p=(
            float(top_p)
            if isinstance(top_p, (int, float)) and not isinstance(top_p, bool)
            else None
        ),
        max_output_tokens=max_output_tokens,
        stop_sequences=stop_sequences,
        stream=payload.get("stream") is True,
        metadata={},
    )


def _native_text_values(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list):
        return tuple(item for item in value if isinstance(item, str))
    return ()


def _native_responses_billing_request(payload: Mapping[str, Any]) -> CanonicalRequest:
    model = payload.get("model")
    if not isinstance(model, str):
        raise InvalidRequestError("A non-empty model is required")
    texts = _native_text_values(payload.get("input"))
    instructions = payload.get("instructions")
    max_tokens = payload.get("max_output_tokens")
    return CanonicalRequest(
        model=model,
        messages=(
            (CanonicalMessage(role="user", content=tuple(TextPart(value) for value in texts)),)
            if texts
            else ()
        ),
        system=(TextPart(instructions),) if isinstance(instructions, str) else (),
        tools=(),
        tool_choice=None,
        temperature=None,
        top_p=None,
        max_output_tokens=(
            max_tokens if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) else None
        ),
        stop_sequences=(),
        stream=payload.get("stream") is True,
        metadata={},
    )


def _upstream_body(
    prepared: _PreparedRequest,
    route: RouteCandidate,
    *,
    default_max_output_tokens: int = 4096,
) -> bytes:
    if prepared.content_type is not None and _is_multipart_form_data(prepared.content_type):
        if (
            route.protocol is not Protocol.OPENAI
            or prepared.inbound_protocol is not Protocol.OPENAI
        ):
            raise UnsupportedFeatureError(
                "multipart/form-data", "requires an OpenAI provider protocol"
            )
        return _rewrite_multipart_model(
            prepared.raw_body,
            prepared.content_type,
            route.upstream_model,
        )
    if route.protocol is prepared.inbound_protocol and not (
        prepared.openai_operation == "responses"
        and route.protocol is Protocol.OPENAI
        and not route.supports_responses
    ):
        if route.protocol is Protocol.GEMINI:
            payload = prepared.payload.copy()
            payload.pop("model", None)
            payload.pop("stream", None)
            return orjson.dumps(payload)
        rewritten = rewrite_passthrough_request(
            route.protocol,
            orjson.dumps(prepared.payload),
            route.upstream_model,
        )
        return rewritten
    canonical = prepared.canonical
    if route.protocol is not prepared.inbound_protocol:
        canonical = get_adapter(prepared.inbound_protocol).decode_request(prepared.payload)
    if prepared.openai_operation == "responses":
        from ai_gateway.protocols.openai import OpenAIAdapter

        canonical = OpenAIAdapter().decode_responses_request(prepared.payload)
    canonical = replace(canonical, model=route.upstream_model)
    if route.protocol is Protocol.CLAUDE:
        from ai_gateway.protocols.claude import ClaudeAdapter

        payload = ClaudeAdapter(default_max_output_tokens).encode_request(canonical)
    else:
        payload = get_adapter(route.protocol).encode_request(canonical)
    if route.protocol is Protocol.GEMINI:
        payload.pop("model", None)
        payload.pop("stream", None)
    elif route.protocol is Protocol.OPENAI and prepared.canonical.stream:
        stream_options = payload.get("stream_options")
        if not isinstance(stream_options, dict):
            stream_options = {}
            payload["stream_options"] = stream_options
        stream_options["include_usage"] = True
    return orjson.dumps(payload)


def _convert_response(
    *,
    inbound_protocol: Protocol,
    endpoint_path: str,
    openai_operation: OpenAIOperation,
    route: RouteCandidate,
    upstream: httpx.Response,
) -> tuple[GatewayOutput, dict[str, Any], CanonicalResponse | None]:
    content_type = upstream.headers.get("content-type")
    payload = _json_object_or_empty(upstream.content)
    source_adapter = get_adapter(route.protocol)
    canonical_response: CanonicalResponse | None = None
    if route.protocol is inbound_protocol:
        if inbound_protocol is Protocol.OPENAI and (
            openai_operation in _NATIVE_OPENAI_OPERATIONS
            or (openai_operation == "responses" and route.supports_responses)
        ):
            return (
                GatewayOutput(upstream.content, upstream.status_code, content_type),
                payload,
                None,
            )
        try:
            canonical_response = source_adapter.decode_response(payload)
        except (GatewayError, ValueError):
            canonical_response = None
        # For Responses API, we need to re-encode even for same-protocol requests
        if inbound_protocol is Protocol.OPENAI and endpoint_path == "/v1/responses":
            if canonical_response is not None:
                from ai_gateway.protocols.openai import OpenAIAdapter

                encoded = OpenAIAdapter().encode_responses_api_response(canonical_response)
                return (
                    GatewayOutput(orjson.dumps(encoded), upstream.status_code, "application/json"),
                    payload,
                    canonical_response,
                )
        return (
            GatewayOutput(upstream.content, upstream.status_code, content_type),
            payload,
            canonical_response,
        )

    try:
        canonical_response = source_adapter.decode_response(payload)
    except (GatewayError, ValueError) as exc:
        raise UpstreamError("The upstream provider returned an invalid response") from exc
    try:
        # Use Responses API encoding if endpoint is /v1/responses
        if inbound_protocol is Protocol.OPENAI and endpoint_path == "/v1/responses":
            from ai_gateway.protocols.openai import OpenAIAdapter

            encoded = OpenAIAdapter().encode_responses_api_response(canonical_response)
        else:
            encoded = get_adapter(inbound_protocol).encode_response(canonical_response)
    except UnsupportedFeatureError:
        raise
    return (
        GatewayOutput(orjson.dumps(encoded), upstream.status_code, "application/json"),
        payload,
        canonical_response,
    )


async def _resolve_response_usage(
    *,
    route: RouteCandidate,
    response_payload: Mapping[str, Any],
    request: CanonicalRequest,
    canonical_response: CanonicalResponse | None,
    response_body: bytes,
    openai_operation: OpenAIOperation,
    native_openai_operation: bool,
) -> UsageResult:
    if route.protocol is Protocol.OPENAI and native_openai_operation:
        native_usage = extract_native_openai_usage(openai_operation, response_payload)
        if native_usage is not None:
            return UsageResult(native_usage, UsageSource.PROVIDER)
    response_text = _canonical_response_text(canonical_response)
    if not response_text:
        response_text = response_body.decode("utf-8", errors="replace")
    try:
        return await resolve_usage_async(
            protocol=route.protocol,
            payload=response_payload,
            request=request,
            response_text=response_text,
        )
    except (GatewayError, ValueError):
        return await resolve_usage_async(
            protocol=route.protocol,
            payload={},
            request=request,
            response_text=response_text,
        )


def route_uses_native_responses(prepared: _PreparedRequest, route: RouteCandidate) -> bool:
    return (
        prepared.inbound_protocol is Protocol.OPENAI
        and prepared.openai_operation == "responses"
        and route.protocol is Protocol.OPENAI
        and route.supports_responses
    )


def _route_uses_native_openai_operation(
    prepared: _PreparedRequest,
    route: RouteCandidate,
) -> bool:
    if route.protocol is not Protocol.OPENAI or prepared.inbound_protocol is not Protocol.OPENAI:
        return False
    if prepared.openai_operation == "responses":
        return route_uses_native_responses(prepared, route)
    return prepared.openai_operation in _NATIVE_OPENAI_OPERATIONS


def _outbound_openai_operation(
    prepared: _PreparedRequest,
    route: RouteCandidate,
) -> OpenAIOperation:
    if route.protocol is not Protocol.OPENAI:
        return "chat_completions"
    if prepared.openai_operation == "responses" and not route.supports_responses:
        return "chat_completions"
    return prepared.openai_operation


def _stream_usage_result(context: GatewayContext, request: CanonicalRequest) -> UsageResult:
    if context.provider_usage_complete and context.observed_usage is not None:
        return UsageResult(context.observed_usage, UsageSource.PROVIDER)
    return UsageResult(
        usage=(
            context.estimated_usage()
            if context.initial_input_tokens is not None or context.observed_usage is not None
            else CanonicalUsage(
                input_tokens=estimate_request_tokens(request),
                output_tokens=context.estimated_output_tokens,
            )
        ),
        usage_source=UsageSource.ESTIMATED,
    )


def _canonical_response_text(response: CanonicalResponse | None) -> str:
    if response is None:
        return ""
    return "".join(part.text for part in response.message.content if isinstance(part, TextPart))


def _json_object_or_empty(body: bytes) -> dict[str, Any]:
    try:
        payload = orjson.loads(body)
    except (UnicodeDecodeError, orjson.JSONDecodeError):
        return {}
    return payload if is_object(payload) else {}


def _same_protocol_error_output(
    inbound_protocol: Protocol,
    route: RouteCandidate,
    response: httpx.Response,
) -> GatewayOutput | None:
    if route.protocol is not inbound_protocol:
        return None
    return GatewayOutput(
        response.content,
        response.status_code,
        response.headers.get("content-type"),
    )


def _attempt_summary(
    route: RouteCandidate,
    attempt: int,
    *,
    status_code: int | None = None,
    exception: BaseException | None = None,
    succeeded: bool = False,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "attempt": attempt,
        "route_id": route.route_id,
        "provider_id": route.provider_id,
        "protocol": route.protocol.value,
        "outcome": "success" if succeeded else "failure",
    }
    if status_code is not None:
        summary["http_status"] = status_code
    if exception is not None:
        summary["error_code"] = (
            "upstream_timeout"
            if isinstance(exception, httpx.TimeoutException)
            else "upstream_error"
        )
    return summary


def _billing_key(principal: ApiKeyPrincipal, request_id: UUID) -> str:
    return f"gateway:{principal.user_id}:{principal.api_key_id}:{request_id}"


def _audit_correlation_id(request: Request) -> str | None:
    value = request.headers.get("x-request-id")
    if value is None:
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 128:
        return None
    if any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        return None
    return normalized


def _audit_headers(request: Request, correlation_id: str | None) -> dict[str, str]:
    headers = dict(request.headers)
    headers.pop("idempotency-key", None)
    headers.pop("x-request-id", None)
    if correlation_id is not None:
        headers["x-request-id"] = correlation_id
    return headers


async def _run_cleanup_shielded(cleanup: Coroutine[Any, Any, None]) -> None:
    cleanup_task = asyncio.create_task(cleanup)
    while True:
        try:
            await asyncio.shield(cleanup_task)
            return
        except asyncio.CancelledError:
            if cleanup_task.done():
                return


async def _release_unstarted_half_open(
    router: object,
    route: RouteCandidate,
) -> None:
    if route.runtime_state is not RouteRuntimeState.HALF_OPEN:
        return
    release = getattr(router, "release_half_open", None)
    if release is None:
        return
    try:
        await release(route.route_id)
    except BaseException as exc:
        _log_cleanup_failure("half_open_release", exc)


async def _record_health_auxiliary(
    operation: str,
    mutation: Awaitable[bool],
    route: RouteCandidate,
    attempts: tuple[dict[str, Any], ...],
) -> BaseException | None:
    try:
        await mutation
    except asyncio.CancelledError as exc:
        _annotate_failure(exc, route, attempts)
        return exc
    except Exception as exc:
        _log_auxiliary_failure(operation, exc)
    except BaseException as exc:
        _annotate_failure(exc, route, attempts)
        return exc
    return None


async def _close_response_auxiliary(
    response: httpx.Response,
    route: RouteCandidate,
    attempts: tuple[dict[str, Any], ...],
) -> BaseException | None:
    close_task = asyncio.create_task(response.aclose())
    pending_cancellation: asyncio.CancelledError | None = None
    while True:
        try:
            await asyncio.shield(close_task)
            break
        except asyncio.CancelledError as exc:
            pending_cancellation = pending_cancellation or exc
            if close_task.done():
                break
        except Exception as exc:
            _log_auxiliary_failure("response_close", exc)
            return pending_cancellation
        except BaseException as exc:
            _annotate_failure(exc, route, attempts)
            return pending_cancellation or exc
    if pending_cancellation is not None:
        _annotate_failure(pending_cancellation, route, attempts)
    return pending_cancellation


async def _close_stream_iterator(iterator: AsyncIterator[bytes]) -> None:
    close = getattr(iterator, "aclose", None)
    if close is None:
        return
    try:
        await close()
    except BaseException as exc:
        _log_cleanup_failure("stream_iterator_close", exc)


def _annotate_failure(
    exc: BaseException,
    route: RouteCandidate,
    attempts: tuple[dict[str, Any], ...],
) -> None:
    setattr(exc, "route", route)
    setattr(exc, "attempts", attempts)


def _log_cleanup_failure(operation: str, exc: BaseException) -> None:
    logger.error(
        "Gateway cleanup failed operation=%s exception_type=%s",
        operation,
        type(exc).__name__,
    )


def _log_auxiliary_failure(operation: str, exc: BaseException) -> None:
    logger.warning(
        "Gateway auxiliary operation failed operation=%s exception_type=%s",
        operation,
        type(exc).__name__,
    )


async def _release_read_session(session: object) -> None:
    """Release a gateway read connection before billing or upstream I/O."""

    if isinstance(session, AsyncSession):
        await session.close()


def _session_affinity_status(
    *,
    affinity_hash: bytes | None,
    preferred_provider_id: int | None,
    selected_provider_id: int,
    lookup_failed: bool,
) -> str:
    """Describe provider affinity without exposing or logging a session identifier."""

    if affinity_hash is None:
        return SessionAffinityStatus.NO_AFFINITY_KEY.value
    if lookup_failed:
        return SessionAffinityStatus.LOOKUP_FAILED.value
    if preferred_provider_id is None:
        return SessionAffinityStatus.NO_BINDING_OR_EXPIRED.value
    if preferred_provider_id == selected_provider_id:
        return SessionAffinityStatus.MATCHED.value
    return SessionAffinityStatus.BOUND_PROVIDER_UNAVAILABLE.value


def _elapsed_ms(started_at: float) -> int:
    return max(0, round((monotonic() - started_at) * 1000))


def _public_error_code(exc: BaseException) -> str:
    code = getattr(exc, "code", None)
    return code if isinstance(code, str) else "upstream_error"


def native_error_response(protocol: Protocol, exc: BaseException) -> JSONResponse:
    status_code, code, message, include_request_id = _native_error_detail(exc)
    request_id = current_request_id() or ""
    if protocol in {Protocol.OPENAI, Protocol.SYSTEMONE}:
        error_type = (
            "authentication_error"
            if code == "invalid_api_key"
            else ("server_error" if status_code >= 500 else "invalid_request_error")
        )
        error: dict[str, Any] = {"message": message, "type": error_type, "code": code}
        if include_request_id:
            error["request_id"] = request_id
        content: dict[str, Any] = {"error": error}
    elif protocol is Protocol.CLAUDE:
        content = {"type": "error", "error": {"type": code, "message": message}}
        if include_request_id:
            content["request_id"] = request_id
    else:
        error = {
            "code": status_code,
            "message": message,
            "status": _gemini_status(status_code, code),
        }
        if include_request_id:
            error["request_id"] = request_id
        content = {"error": error}
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers=_safe_native_error_headers(exc),
    )


def _native_error_detail(exc: BaseException) -> tuple[int, str, str, bool]:
    if isinstance(exc, (GatewayError, HTTPException)):
        status_code, code, message = _error_detail(exc)
        return status_code, code, message, False
    if isinstance(exc, SQLAlchemyError):
        _log_native_exception("Database gateway request failed", exc)
        return (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "database_unavailable",
            "Database unavailable",
            True,
        )
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        _log_native_exception("Gateway request timed out", exc)
        return status.HTTP_504_GATEWAY_TIMEOUT, "timeout", "Request timed out", True
    _log_native_exception("Unhandled gateway exception", exc)
    return status.HTTP_500_INTERNAL_SERVER_ERROR, "internal_error", "Internal server error", True


def _log_native_exception(event: str, exc: BaseException) -> None:
    logger.exception(
        event,
        exc_info=(type(exc), exc, exc.__traceback__),
        extra={"exception_class": type(exc).__name__},
    )


def _safe_native_error_headers(exc: BaseException) -> dict[str, str] | None:
    if not isinstance(exc, HTTPException) or exc.headers is None:
        return None
    headers = {
        name: value
        for name, value in exc.headers.items()
        if name.lower() in _SAFE_NATIVE_ERROR_HEADERS
    }
    return headers or None


def _error_detail(exc: BaseException) -> tuple[int, str, str]:
    if isinstance(exc, HTTPException):
        detail = exc.detail
        raw_code = detail.get("code") if isinstance(detail, Mapping) else None
        raw_message = detail.get("message") if isinstance(detail, Mapping) else None
        code = raw_code if isinstance(raw_code, str) else "invalid_api_key"
        if code in {"authentication_required", "ambiguous_credentials", "user_disabled"}:
            code = "invalid_api_key"
        message = raw_message if isinstance(raw_message, str) else "Invalid API key"
        return exc.status_code, code, message
    if isinstance(exc, GatewayError):
        return exc.status_code, exc.code, exc.message
    return status.HTTP_500_INTERNAL_SERVER_ERROR, "upstream_error", "The gateway request failed"


def _gemini_status(status_code: int, code: str) -> str:
    if code in {"timeout", "upstream_timeout"}:
        return "DEADLINE_EXCEEDED"
    if status_code == 400:
        return "INVALID_ARGUMENT"
    if status_code == 401:
        return "UNAUTHENTICATED"
    if status_code == 402 or status_code == 429:
        return "RESOURCE_EXHAUSTED"
    if status_code == 403:
        return "PERMISSION_DENIED"
    if status_code == 404:
        return "NOT_FOUND"
    if status_code == 422:
        return "FAILED_PRECONDITION"
    if status_code == 503:
        return "UNAVAILABLE"
    return "INTERNAL"
