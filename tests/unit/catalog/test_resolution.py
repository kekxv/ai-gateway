import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from ai_gateway.catalog.repository import CatalogRepository, ModelNotFound
from ai_gateway.db.models import Model


@pytest_asyncio.fixture
async def catalog(session: AsyncSession) -> CatalogRepository:
    model = Model(
        id=41,
        canonical_name="gpt-4.1-mini",
        display_name="GPT 4.1 Mini",
        enabled=True,
    )
    session.add(model)
    await session.flush()
    return CatalogRepository(session)


async def test_canonical_name_resolves_to_model(
    catalog: CatalogRepository,
) -> None:
    resolved = await catalog.resolve_model("gpt-4.1-mini")

    assert resolved.model_id == 41
    assert resolved.canonical_name == "gpt-4.1-mini"
    assert resolved.requested_name == "gpt-4.1-mini"


async def test_alias_does_not_resolve_to_model(catalog: CatalogRepository) -> None:
    with pytest.raises(ModelNotFound) as error:
        await catalog.resolve_model("fast-chat")

    assert error.value.requested_name == "fast-chat"


async def test_disabled_models_do_not_resolve(
    session: AsyncSession,
) -> None:
    disabled_model = Model(
        canonical_name="disabled-model",
        display_name="Disabled Model",
        enabled=False,
    )
    session.add(disabled_model)
    await session.flush()
    catalog = CatalogRepository(session)

    with pytest.raises(ModelNotFound) as error:
        await catalog.resolve_model("disabled-model")
    assert error.value.requested_name == "disabled-model"
