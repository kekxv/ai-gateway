from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractAsyncContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import Enum
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ai_gateway.audit.codec import DEFAULT_AUDIT_BODY_LIMIT_BYTES, gzip_json
from ai_gateway.audit.redaction import redact_headers, redact_json
from ai_gateway.audit.tool_risk import ToolRiskCollector
from ai_gateway.core.config import get_settings
from ai_gateway.core.enums import Protocol, RequestStatus, SessionAffinityStatus, UsageSource
from ai_gateway.db.models import RequestLog, RequestLogDetail
from ai_gateway.db.session import get_session_factory
from ai_gateway.transport.sse import SSEDecoder

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
Clock = Callable[[], datetime]
_current_audit_service: ContextVar[AuditService | None] = ContextVar(
    "current_audit_service",
    default=None,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True, slots=True)
class RequestContext:
    user_id: int
    inbound_protocol: Protocol
    transport: str
    stream: bool
    api_key_id: int | None = None
    model_id: int | None = None
    requested_model: str | None = None
    resolved_model: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    session_affinity_status: SessionAffinityStatus | None = None


@dataclass(frozen=True, slots=True)
class RequestResult:
    provider_id: int | None = None
    model_route_id: int | None = None
    outbound_protocol: Protocol | None = None
    http_status: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    usage_source: UsageSource | None = None
    cost: Decimal = Decimal("0")
    cost_amount: Decimal = Decimal("0")
    latency_ms: int | None = None
    first_token_ms: int | None = None
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    cache_write_tokens_30m: int = 0
    cache_write_tokens_12h: int = 0
    tool_risk: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class RequestFailure:
    error_code: str
    client_disconnected: bool = False
    provider_id: int | None = None
    model_route_id: int | None = None
    outbound_protocol: Protocol | None = None
    http_status: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    usage_source: UsageSource | None = None
    cost: Decimal = Decimal("0")
    cost_amount: Decimal = Decimal("0")
    latency_ms: int | None = None
    first_token_ms: int | None = None
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    cache_write_tokens_30m: int = 0
    cache_write_tokens_12h: int = 0
    tool_risk: dict[str, Any] | None = None


class AuditService:
    """Write request audit state in isolated, failure-tolerant transactions."""

    def __init__(
        self,
        session_factory: SessionFactory,
        *,
        body_limit_bytes: int = DEFAULT_AUDIT_BODY_LIMIT_BYTES,
        clock: Clock = _utcnow,
    ) -> None:
        if body_limit_bytes < 1:
            raise ValueError("body_limit_bytes must be positive")
        self._session_factory = session_factory
        self._body_limit_bytes = body_limit_bytes
        self._clock = clock

    async def start_request(
        self,
        context: RequestContext,
        body: bytes,
        *,
        request_id: UUID | None = None,
    ) -> UUID:
        request_id = request_id or uuid4()
        try:
            request_tool_risk = ToolRiskCollector()
            request_tool_risk.safe_observe_request(body)
            request_tool_risk_summary_value = request_tool_risk.summary()
            request_tool_risk_summary: dict[str, Any] | None = (
                request_tool_risk_summary_value
                if request_tool_risk_summary_value["level"] != "none"
                else None
            )
            detail = _detail(headers=context.headers, body=body, metadata=context.metadata)
            request_detail_gzip = gzip_json(detail, limit_bytes=self._body_limit_bytes)
            now = self._clock()
            async with self._session_factory() as session:
                session.add(
                    RequestLog(
                        id=str(request_id),
                        user_id=context.user_id,
                        api_key_id=context.api_key_id,
                        model_id=context.model_id,
                        requested_model=context.requested_model,
                        resolved_model=context.resolved_model,
                        inbound_protocol=context.inbound_protocol,
                        transport=context.transport,
                        stream=context.stream,
                        session_affinity_status=context.session_affinity_status,
                        status=RequestStatus.STARTED,
                        tool_risk_level=(
                            request_tool_risk_summary["level"]
                            if request_tool_risk_summary is not None
                            else None
                        ),
                        tool_risk=request_tool_risk_summary,
                    )
                )
                session.add(
                    RequestLogDetail(
                        id=str(request_id),
                        request_detail_gzip=request_detail_gzip,
                        created_at=now,
                    )
                )
                await session.commit()
        except Exception as exc:
            _log_write_failure("start", request_id, exc)
        return request_id

    async def complete_request(self, request_id: UUID, result: RequestResult) -> None:
        await self._finish_request(
            request_id,
            status=RequestStatus.COMPLETED,
            provider_id=result.provider_id,
            model_route_id=result.model_route_id,
            outbound_protocol=result.outbound_protocol,
            http_status=result.http_status,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cache_read_tokens=result.cache_read_tokens,
            cache_write_tokens=result.cache_write_tokens,
            cache_write_tokens_30m=result.cache_write_tokens_30m,
            cache_write_tokens_12h=result.cache_write_tokens_12h,
            usage_source=result.usage_source,
            cost=result.cost,
            cost_amount=result.cost_amount,
            latency_ms=result.latency_ms,
            first_token_ms=result.first_token_ms,
            error_code=None,
            headers=result.headers,
            body=result.body,
            metadata=result.metadata,
            tool_risk=result.tool_risk,
        )

    async def fail_request(self, request_id: UUID, failure: RequestFailure) -> None:
        status = (
            RequestStatus.CLIENT_DISCONNECTED
            if failure.client_disconnected
            else RequestStatus.FAILED
        )
        await self._finish_request(
            request_id,
            status=status,
            provider_id=failure.provider_id,
            model_route_id=failure.model_route_id,
            outbound_protocol=failure.outbound_protocol,
            http_status=failure.http_status,
            prompt_tokens=failure.prompt_tokens,
            completion_tokens=failure.completion_tokens,
            cache_read_tokens=failure.cache_read_tokens,
            cache_write_tokens=failure.cache_write_tokens,
            cache_write_tokens_30m=failure.cache_write_tokens_30m,
            cache_write_tokens_12h=failure.cache_write_tokens_12h,
            usage_source=failure.usage_source,
            cost=failure.cost,
            cost_amount=failure.cost_amount,
            latency_ms=failure.latency_ms,
            first_token_ms=failure.first_token_ms,
            error_code=failure.error_code,
            headers=failure.headers,
            body=failure.body,
            metadata=failure.metadata,
            tool_risk=failure.tool_risk,
        )

    async def _finish_request(
        self,
        request_id: UUID,
        *,
        status: RequestStatus,
        provider_id: int | None,
        model_route_id: int | None,
        outbound_protocol: Protocol | None,
        http_status: int | None,
        prompt_tokens: int,
        completion_tokens: int,
        cache_read_tokens: int,
        cache_write_tokens: int,
        cache_write_tokens_30m: int,
        cache_write_tokens_12h: int,
        usage_source: UsageSource | None,
        cost: Decimal,
        cost_amount: Decimal,
        latency_ms: int | None,
        first_token_ms: int | None,
        error_code: str | None,
        headers: Mapping[str, str],
        body: Any | None,
        metadata: Mapping[str, Any],
        tool_risk: dict[str, Any] | None,
    ) -> None:
        try:
            if tool_risk is None:
                collector = ToolRiskCollector()
                decoded = _redacted_body(body, content_type=_content_type(headers))
                if isinstance(decoded, dict) and decoded.get("format") == "sse":
                    for event in decoded["events"]:
                        if isinstance(event.get("data"), dict):
                            collector.safe_observe(event["data"])
                else:
                    collector.safe_observe(decoded)
                tool_risk = collector.summary()
            response_metadata = dict(metadata)
            response_metadata["usage"] = {
                "input_tokens": prompt_tokens,
                "output_tokens": completion_tokens,
                "cache_read_tokens": cache_read_tokens,
                "cache_write_tokens": cache_write_tokens,
                "cache_write_tokens_30m": cache_write_tokens_30m,
                "cache_write_tokens_12h": cache_write_tokens_12h,
                "source": usage_source.value if usage_source is not None else None,
            }
            response_detail_gzip = None
            if headers or body is not None or response_metadata:
                response_detail_gzip = gzip_json(
                    _response_detail(headers=headers, body=body, metadata=response_metadata),
                    limit_bytes=self._body_limit_bytes,
                )
            async with self._session_factory() as session:
                existing_risk = await session.scalar(
                    select(RequestLog.tool_risk).where(RequestLog.id == str(request_id))
                )
                tool_risk = _merge_tool_risk(existing_risk, tool_risk)
                await session.execute(
                    update(RequestLog)
                    .where(RequestLog.id == str(request_id))
                    .values(
                        provider_id=provider_id,
                        model_route_id=model_route_id,
                        outbound_protocol=outbound_protocol,
                        status=status,
                        http_status=http_status,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        cache_read_tokens=cache_read_tokens,
                        cache_write_tokens=cache_write_tokens,
                        cache_write_tokens_30m=cache_write_tokens_30m,
                        cache_write_tokens_12h=cache_write_tokens_12h,
                        usage_source=usage_source,
                        cost=cost,
                        cost_amount=cost_amount,
                        latency_ms=latency_ms,
                        first_token_ms=first_token_ms,
                        error_code=error_code,
                        tool_risk_level=tool_risk["level"],
                        tool_risk=tool_risk,
                        completed_at=self._clock(),
                    )
                )
                if response_detail_gzip is not None:
                    await session.execute(
                        update(RequestLogDetail)
                        .where(RequestLogDetail.id == str(request_id))
                        .values(response_detail_gzip=response_detail_gzip)
                    )
                await session.commit()
        except Exception as exc:
            _log_write_failure("finish", request_id, exc, status=status)


def _merge_tool_risk(
    existing: Any,
    current: dict[str, Any] | None,
) -> dict[str, Any]:
    """Merge request and response findings for this one log row only."""
    left = existing if isinstance(existing, Mapping) else None
    right = current if isinstance(current, Mapping) else None
    if left is None and right is None:
        return {"version": 1, "level": "none", "incomplete": False, "findings": [], "calls": []}
    findings: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    incomplete = False
    for source in (left, right):
        if source is None:
            continue
        incomplete = incomplete or bool(source.get("incomplete"))
        for finding in source.get("findings", []):
            if isinstance(finding, Mapping) and dict(finding) not in findings:
                findings.append(dict(finding))
        for call in source.get("calls", []):
            if isinstance(call, Mapping) and dict(call) not in calls:
                calls.append(dict(call))
    level = (
        "critical"
        if any(item.get("level") == "critical" for item in findings)
        else "high"
        if findings
        else "none"
    )
    return {
        "version": 1,
        "level": level,
        "incomplete": incomplete,
        "findings": findings[:32],
        "calls": calls[:32],
    }


def _response_detail(
    *,
    headers: Mapping[str, str],
    body: Any | None,
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    # Response bodies are decoded, converted, redacted, or truncated before
    # storage; upstream wire encoding and lengths no longer describe them.
    normalized_headers = {
        name: value
        for name, value in headers.items()
        if name.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
    }
    return _detail(headers=normalized_headers, body=body, metadata=metadata)


def _detail(
    *,
    headers: Mapping[str, str],
    body: Any | None,
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    detail = dict(redact_json(_normalize_json(metadata)))
    if headers:
        detail["headers"] = redact_headers(headers)
    if body is not None:
        detail["body"] = _redacted_body(body, content_type=_content_type(headers))
    return detail


def _redacted_body(body: Any, *, content_type: str | None = None) -> Any:
    if isinstance(body, bytes):
        decoded = _decode_sse_bytes(body) if _is_sse(content_type) else _decode_json_bytes(body)
    elif isinstance(body, str):
        raw = body.encode("utf-8")
        if _is_sse(content_type):
            decoded = _decode_sse_bytes(raw)
        else:
            try:
                decoded = orjson.loads(body)
            except orjson.JSONDecodeError:
                decoded = _unparseable_metadata(raw)
    else:
        decoded = body
    return redact_json(_normalize_json(decoded))


def _content_type(headers: Mapping[str, str]) -> str | None:
    return next(
        (str(value) for key, value in headers.items() if str(key).lower() == "content-type"),
        None,
    )


def _is_sse(content_type: str | None) -> bool:
    return content_type is not None and content_type.split(";", 1)[0].strip().lower() == (
        "text/event-stream"
    )


def _decode_sse_bytes(body: bytes) -> dict[str, Any]:
    decoder = SSEDecoder()
    events = [*decoder.feed(body), *decoder.finish()]
    decoded_events: list[dict[str, Any]] = []
    for event in events:
        decoded_event: dict[str, Any] = {}
        if event.event is not None:
            decoded_event["event"] = event.event
        if event.event_id is not None:
            decoded_event["id"] = event.event_id
        if event.comment is not None:
            decoded_event["comment"] = event.comment.decode("utf-8", errors="replace")
        if event.data:
            if event.data == b"[DONE]":
                decoded_event["data"] = "[DONE]"
            else:
                try:
                    decoded_event["data"] = orjson.loads(event.data)
                except (UnicodeDecodeError, orjson.JSONDecodeError):
                    decoded_event["data"] = _unparseable_metadata(event.data)
        decoded_events.append(decoded_event)
    return {
        "format": "sse",
        "events": decoded_events,
        "event_count": len(decoded_events),
        "byte_length": len(body),
    }


def _decode_json_bytes(body: bytes) -> Any:
    try:
        return orjson.loads(body)
    except (UnicodeDecodeError, orjson.JSONDecodeError):
        return _unparseable_metadata(body)


def _unparseable_metadata(body: bytes) -> dict[str, Any]:
    return {
        "unparseable": True,
        "byte_length": len(body),
        "sha256": sha256(body).hexdigest(),
    }


def _normalize_json(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _normalize_json(value.model_dump(mode="python"))
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: _normalize_json(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, Mapping):
        return {str(key): _normalize_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_normalize_json(item) for item in value]
    if isinstance(value, bytes):
        return _normalize_json(_decode_json_bytes(value))
    if isinstance(value, Enum):
        return _normalize_json(value.value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return {"unserializable": True, "type": type(value).__name__}


def _log_write_failure(
    operation: str,
    request_id: UUID,
    exception: Exception,
    *,
    status: RequestStatus | None = None,
) -> None:
    logger.error(
        "Audit write failed operation=%s request_id=%s status=%s exception_type=%s",
        operation,
        request_id,
        status.value if status is not None else "none",
        type(exception).__name__,
    )


def _default_service() -> AuditService:
    return AuditService(
        get_session_factory(),
        body_limit_bytes=get_settings().audit_body_limit_bytes,
    )


def current_audit_service() -> AuditService:
    return _current_audit_service.get() or _default_service()


@contextmanager
def use_audit_service(service: AuditService) -> Iterator[None]:
    """Bind one app-owned audit service to the current async request context."""

    token = _current_audit_service.set(service)
    try:
        yield
    finally:
        _current_audit_service.reset(token)


async def start_request(
    context: RequestContext,
    body: bytes,
    *,
    request_id: UUID | None = None,
) -> UUID:
    try:
        service = current_audit_service()
    except Exception as exc:
        fallback_id = request_id or uuid4()
        _log_write_failure("start", fallback_id, exc)
        return fallback_id
    return await service.start_request(context, body, request_id=request_id)


async def complete_request(request_id: UUID, result: RequestResult) -> None:
    try:
        service = current_audit_service()
    except Exception as exc:
        _log_write_failure("finish", request_id, exc, status=RequestStatus.COMPLETED)
        return
    await service.complete_request(request_id, result)


async def fail_request(request_id: UUID, failure: RequestFailure) -> None:
    try:
        service = current_audit_service()
    except Exception as exc:
        failure_status = (
            RequestStatus.CLIENT_DISCONNECTED
            if failure.client_disconnected
            else RequestStatus.FAILED
        )
        _log_write_failure("finish", request_id, exc, status=failure_status)
        return
    await service.fail_request(request_id, failure)
