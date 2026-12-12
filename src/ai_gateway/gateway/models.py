from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import and_, false, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ai_gateway.auth.api_key import (
    ApiKeyPrincipal,
    authenticate_api_key,
    extract_api_key,
    model_provider_scope_condition,
)
from ai_gateway.catalog.repository import ModelNotFound
from ai_gateway.core.enums import ApiKeyScope, ModelType, Protocol
from ai_gateway.db.models import Model, ModelRoute, Provider, ProviderProtocol
from ai_gateway.db.session import get_session
from ai_gateway.gateway.service import native_error_response

router = APIRouter(tags=["models"])

Session = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True, slots=True)
class SelectableModel:
    selectable_id: str
    display_name: str
    model_types: list[ModelType] | None = None
    model_type: ModelType | None = None

    @property
    def metadata(self) -> dict[str, str]:
        return {}


@router.get("/v1/models")
async def list_models(request: Request, session: Session) -> Response:
    """List models - dispatches to OpenAI or Claude format based on request headers."""
    try:
        principal = await authenticate_api_key(extract_api_key(request), session)

        # Check if this is a Claude-style request (has anthropic-version header)
        is_claude_request = bool(request.headers.get("anthropic-version"))

        if is_claude_request:
            models = await _list_selectable_models(session, principal, Protocol.CLAUDE)
            return JSONResponse(
                content={
                    "data": [_claude_model(model) for model in models],
                }
            )
        else:
            # Default to OpenAI format
            openai_models = await _list_selectable_models(session, principal, Protocol.OPENAI)
            systemone_models = await _list_selectable_models(session, principal, Protocol.SYSTEMONE)
            content: dict[str, Any] = {
                "object": "list",
                "data": [_openai_model(model) for model in openai_models],
            }
            # TypeSafe's official SDK reads this collection from the same
            # `/v1/models` resource. Both collections are filtered by the
            # authenticated API key's provider/model scope above.
            if systemone_models:
                content["models"] = [_systemone_model(model) for model in systemone_models]
            return JSONResponse(content=content)
    except Exception as exc:
        # Determine which error format to use
        is_claude_request = bool(request.headers.get("anthropic-version"))
        protocol = Protocol.CLAUDE if is_claude_request else Protocol.OPENAI
        return native_error_response(protocol, exc)


@router.get("/anthropic/v1/models")
async def list_anthropic_models(request: Request, session: Session) -> Response:
    try:
        principal = await authenticate_api_key(extract_api_key(request), session)
        models = await _list_selectable_models(session, principal, Protocol.CLAUDE)
        return JSONResponse(content={"data": [_claude_model(model) for model in models]})
    except Exception as exc:
        return native_error_response(Protocol.CLAUDE, exc)


@router.get("/anthropic/v1/models/{model_id:path}")
async def get_anthropic_model(model_id: str, request: Request, session: Session) -> Response:
    try:
        principal = await authenticate_api_key(extract_api_key(request), session)
        models = await _list_selectable_models(session, principal, Protocol.CLAUDE)
        requested_key = _selector_key(model_id)
        model = next(
            (item for item in models if _selector_key(item.selectable_id) == requested_key),
            None,
        )
        if model is None:
            raise ModelNotFound(model_id)
        return JSONResponse(content=_claude_model(model))
    except Exception as exc:
        return native_error_response(Protocol.CLAUDE, exc)


@router.get("/v1/models/{model_id:path}")
async def get_openai_model(model_id: str, request: Request, session: Session) -> Response:
    try:
        principal = await authenticate_api_key(extract_api_key(request), session)
        models = await _list_selectable_models(session, principal, Protocol.OPENAI)
        requested_key = _selector_key(model_id)
        model = next(
            (item for item in models if _selector_key(item.selectable_id) == requested_key),
            None,
        )
        if model is not None:
            return JSONResponse(content=_openai_model(model))
        systemone_models = await _list_selectable_models(session, principal, Protocol.SYSTEMONE)
        model = next(
            (
                item
                for item in systemone_models
                if _selector_key(item.selectable_id) == requested_key
            ),
            None,
        )
        if model is None:
            raise ModelNotFound(model_id)
        return JSONResponse(content=_systemone_model(model))
    except Exception as exc:
        return native_error_response(Protocol.OPENAI, exc)


@router.get("/v1beta/models")
async def list_gemini_models(request: Request, session: Session) -> Response:
    try:
        principal = await authenticate_api_key(extract_api_key(request), session)
        models = await _list_selectable_models(session, principal, Protocol.GEMINI)
        return JSONResponse(content={"models": [_gemini_model(model) for model in models]})
    except Exception as exc:
        return native_error_response(Protocol.GEMINI, exc)


async def _list_selectable_models(
    session: AsyncSession,
    principal: ApiKeyPrincipal,
    protocol: Protocol,
) -> list[SelectableModel]:
    query = (
        select(Model)
        .join(ModelRoute, ModelRoute.model_id == Model.id)
        .join(Provider, Provider.id == ModelRoute.provider_id)
        .join(ProviderProtocol, ProviderProtocol.provider_id == ModelRoute.provider_id)
        .where(
            Model.enabled.is_(True),
            ModelRoute.enabled.is_(True),
            ModelRoute.weight > 0,
            Provider.enabled.is_(True),
            ProviderProtocol.enabled.is_(True),
            ProviderProtocol.protocol == protocol,
            _scope_condition(principal),
        )
        .distinct()
        .order_by(Model.id)
    )
    models = (await session.scalars(query)).all()
    return sorted(
        (
            SelectableModel(
                selectable_id=model.canonical_name,
                display_name=model.display_name,
                model_types=model.model_types,
                model_type=model.model_type,
            )
            for model in models
        ),
        key=lambda item: item.selectable_id,
    )


def _selector_key(name: str) -> str:
    return name.casefold()


def _scope_condition(principal: ApiKeyPrincipal) -> Any:
    if principal.scope is ApiKeyScope.ALL:
        return true()
    provider_allowed = (
        ModelRoute.provider_id.in_(principal.provider_ids) if principal.provider_ids else false()
    )
    model_allowed = Model.id.in_(principal.model_ids) if principal.model_ids else false()
    if principal.scope is ApiKeyScope.PROVIDERS:
        return provider_allowed
    provider_model_scope = model_provider_scope_condition(ModelRoute, principal)
    if principal.scope is ApiKeyScope.MODELS:
        return and_(model_allowed, provider_model_scope)
    return and_(provider_allowed, model_allowed, provider_model_scope)


def _openai_model(model: SelectableModel) -> dict[str, Any]:
    response: dict[str, Any] = {
        "id": model.selectable_id,
        "object": "model",
        "owned_by": "gateway",
        "metadata": model.metadata,
    }
    if model.model_types is not None:
        response["model_types"] = [
            _model_type_value(model_type) for model_type in model.model_types
        ]
    if model.model_type is not None:
        response["model_type"] = _model_type_value(model.model_type)
    return response


def _model_type_value(model_type: ModelType | str) -> str:
    return model_type.value if isinstance(model_type, ModelType) else model_type


def _gemini_model(model: SelectableModel) -> dict[str, Any]:
    return {
        "name": f"models/{model.selectable_id}",
        "displayName": model.display_name,
        "supportedGenerationMethods": ["generateContent", "streamGenerateContent"],
        "gatewayMetadata": model.metadata,
    }


def _claude_model(model: SelectableModel) -> dict[str, Any]:
    return {
        "id": model.selectable_id,
        "display_name": model.display_name,
        # Placeholder; gateway doesn't track creation time per model.
        "created_at": "2024-01-01T00:00:00Z",
    }


def _systemone_model(model: SelectableModel) -> dict[str, Any]:
    return {
        "name": model.selectable_id,
        "description": model.display_name,
        "release_date": "2026-09-15",
    }
