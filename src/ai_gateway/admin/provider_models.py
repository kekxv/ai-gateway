"""Provider-scoped upstream models and internal pricing configuration."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai_gateway.auth.dependencies import admin_user
from ai_gateway.auth.service import raise_auth_error
from ai_gateway.catalog.schemas import (
    ModelResponse,
    ProviderModelCreate,
    ProviderModelPublicCreate,
    ProviderModelResponse,
    ProviderModelUpdate,
)
from ai_gateway.core.enums import RouteSource
from ai_gateway.db.models import Model, ModelRoute, Provider, ProviderModel, User
from ai_gateway.db.session import get_session

router = APIRouter(tags=["admin-provider-models"])
Session = Annotated[AsyncSession, Depends(get_session)]
AdminUser = Annotated[User, Depends(admin_user)]


async def get_provider_model(session: AsyncSession, model_id: int) -> ProviderModel:
    model = await session.scalar(
        select(ProviderModel)
        .join(Provider, Provider.id == ProviderModel.provider_id)
        .where(ProviderModel.id == model_id, Provider.archived_at.is_(None))
    )
    if model is None:
        raise_auth_error(404, "provider_model_not_found", "Provider model not found")
    return model


async def _provider(session: AsyncSession, provider_id: int) -> None:
    if (
        await session.scalar(
            select(Provider.id).where(
                Provider.id == provider_id,
                Provider.archived_at.is_(None),
            )
        )
        is None
    ):
        raise_auth_error(404, "provider_not_found", "Provider not found")


@router.get("/admin/providers/{provider_id}/models", response_model=list[ProviderModelResponse])
async def list_provider_models(
    provider_id: int, session: Session, _: AdminUser
) -> list[ProviderModelResponse]:
    await _provider(session, provider_id)
    models = (
        await session.scalars(
            select(ProviderModel)
            .where(
                ProviderModel.provider_id == provider_id,
            )
            .order_by(ProviderModel.upstream_name)
        )
    ).all()
    return [ProviderModelResponse.model_validate(model) for model in models]


@router.post(
    "/admin/providers/{provider_id}/models",
    response_model=ProviderModelResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_provider_model(
    provider_id: int, payload: ProviderModelCreate, session: Session, _: AdminUser
) -> ProviderModelResponse:
    await _provider(session, provider_id)
    model = ProviderModel(provider_id=provider_id, **payload.model_dump())
    session.add(model)
    try:
        await session.flush()
        response = ProviderModelResponse.model_validate(model)
        await session.commit()
        return response
    except IntegrityError:
        await session.rollback()
        raise_auth_error(
            409, "provider_model_conflict", "Upstream model already exists for provider"
        )


@router.patch("/admin/provider-models/{model_id}", response_model=ProviderModelResponse)
async def update_provider_model(
    model_id: int, payload: ProviderModelUpdate, session: Session, _: AdminUser
) -> ProviderModelResponse:
    model = await get_provider_model(session, model_id)
    changes = payload.model_dump(exclude_unset=True)
    try:
        ProviderModelCreate.model_validate(
            {**{key: getattr(model, key) for key in ProviderModelCreate.model_fields}, **changes}
        )
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    for key, value in changes.items():
        setattr(model, key, value)
    await session.flush()
    response = ProviderModelResponse.model_validate(model)
    await session.commit()
    return response


@router.post(
    "/admin/provider-models/{model_id}/public-model",
    response_model=ModelResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_public_model_for_provider_model(
    model_id: int,
    payload: ProviderModelPublicCreate,
    session: Session,
    _: AdminUser,
) -> ModelResponse:
    provider_model = await get_provider_model(session, model_id)
    from ai_gateway.admin.models import _model_response

    duplicate = await session.scalar(
        select(Model.id).where(Model.canonical_name == payload.canonical_name)
    )
    if duplicate is not None:
        raise_auth_error(409, "model_conflict", "A model with this canonical name already exists")
    model = Model(
        canonical_name=payload.canonical_name,
        display_name=payload.display_name,
        category=payload.category,
        model_type=payload.model_type,
        model_types=[payload.model_type],
        input_price_per_million=payload.input_price_per_million,
        output_price_per_million=payload.output_price_per_million,
        cache_read_price_per_million=0,
        cache_write_price_per_million=0,
        enabled=True,
        routing_strategy="weighted_random",
        price_multiplier=1,
    )
    route = ModelRoute(
        model=model,
        provider_id=provider_model.provider_id,
        provider_model_id=provider_model.id,
        upstream_model=provider_model.upstream_name,
        weight=100,
        source=RouteSource.MANUAL,
    )
    session.add_all([model, route])
    try:
        await session.flush()
        loaded_model = await session.scalar(
            select(Model)
            .options(
                selectinload(Model.price_tiers),
                selectinload(Model.time_price_rules),
            )
            .where(Model.id == model.id)
        )
        if loaded_model is None:
            raise_auth_error(500, "model_create_failed", "Created model could not be loaded")
        await session.refresh(
            loaded_model, attribute_names=["input_price_per_million", "output_price_per_million"]
        )
        response = _model_response(loaded_model)
        await session.commit()
        return response
    except IntegrityError:
        await session.rollback()
        raise_auth_error(409, "model_conflict", "A model with this canonical name already exists")
    except Exception:
        await session.rollback()
        raise


async def ensure_provider_model(
    session: AsyncSession, provider_id: int, upstream_name: str
) -> ProviderModel:
    model = await session.scalar(
        select(ProviderModel).where(
            ProviderModel.provider_id == provider_id,
            ProviderModel.upstream_name == upstream_name,
        )
    )
    if model is None:
        model = ProviderModel(provider_id=provider_id, upstream_name=upstream_name)
        session.add(model)
        await session.flush()
    return model
