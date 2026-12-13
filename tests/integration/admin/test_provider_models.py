"""Provider-owned pricing must remain independent of public model prices."""

from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from ai_gateway.db.models import ModelRoute


async def provider(client: AsyncClient, name: str = "internal-provider") -> int:
    result = await client.post(
        "/admin/providers",
        json={
            "name": name,
            "protocols": [{"protocol": "openai", "base_url": "https://provider.example/v1"}],
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


async def public_model(client: AsyncClient, name: str = "public-chat") -> int:
    result = await client.post(
        "/admin/models",
        json={
            "canonical_name": name,
            "display_name": name,
            "input_price_per_million": "20",
            "output_price_per_million": "40",
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


async def test_provider_model_prices_and_points_are_independent(admin_client: AsyncClient) -> None:
    pid = await provider(admin_client)
    mid = await public_model(admin_client)
    result = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
            "display_name": "内部模型",
            "pricing_unit": "points",
            "input_price_per_million": "1.12345678",
            "output_price_per_million": "2",
            "cache_read_price_per_million": "0",
        },
    )
    assert result.status_code == 201, result.text
    upstream = result.json()
    assert upstream["pricing_unit"] == "points"
    assert Decimal(upstream["input_price_per_million"]) == Decimal("1.12345678")
    listed = await admin_client.get(f"/admin/providers/{pid}/models")
    assert [m["id"] for m in listed.json()] == [upstream["id"]]
    update = await admin_client.patch(
        f"/admin/provider-models/{upstream['id']}",
        json={
            "input_price_per_million": "3",
            "output_price_per_million": None,
        },
    )
    assert update.status_code == 200, update.text
    assert update.json()["output_price_per_million"] is None
    public = await admin_client.get(f"/admin/models/{mid}")
    assert Decimal(public.json()["input_price_per_million"]) == 20


async def test_provider_model_peak_off_peak_prices_and_multiplier_are_saved(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client, "peak-provider")
    created = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "deepseek-v4-flash",
            "pricing_multiplier": "1.25",
            "input_price_per_million": "0.15",
            "peak_input_price_per_million": "0.30",
            "peak_output_price_per_million": "1.20",
            "peak_cache_read_price_per_million": "0.006",
            "off_peak_input_price_per_million": "0.15",
            "off_peak_output_price_per_million": "0.60",
            "off_peak_cache_read_price_per_million": "0.003",
        },
    )
    assert created.status_code == 201, created.text
    assert Decimal(created.json()["pricing_multiplier"]) == Decimal("1.25")
    assert Decimal(created.json()["peak_input_price_per_million"]) == Decimal("0.30")
    assert Decimal(created.json()["off_peak_cache_read_price_per_million"]) == Decimal("0.003")

    updated = await admin_client.patch(
        f"/admin/provider-models/{created.json()['id']}",
        json={"pricing_multiplier": "0.80", "off_peak_output_price_per_million": "0.50"},
    )
    assert updated.status_code == 200, updated.text
    assert Decimal(updated.json()["pricing_multiplier"]) == Decimal("0.80")
    assert Decimal(updated.json()["off_peak_output_price_per_million"]) == Decimal("0.50")


async def test_provider_model_short_and_long_context_prices_are_saved(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client, "context-provider")
    created = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "gpt-6.3-astra",
            "input_price_per_million": "8",
            "output_price_per_million": "40",
            "long_context_input_price_per_million": "16",
            "long_context_output_price_per_million": "60",
            "long_context_cache_read_price_per_million": "0.8",
            "long_context_cache_write_30m_price_per_million": "20",
        },
    )
    assert created.status_code == 201, created.text
    assert Decimal(created.json()["input_price_per_million"]) == Decimal("8")
    assert Decimal(created.json()["long_context_input_price_per_million"]) == Decimal("16")
    assert Decimal(created.json()["long_context_cache_write_30m_price_per_million"]) == 20

    updated = await admin_client.patch(
        f"/admin/provider-models/{created.json()['id']}",
        json={"long_context_input_price_per_million": "18"},
    )
    assert updated.status_code == 200, updated.text
    assert Decimal(updated.json()["long_context_input_price_per_million"]) == Decimal("18")
    assert Decimal(updated.json()["input_price_per_million"]) == Decimal("8")


@pytest.mark.parametrize(
    "payload",
    [
        {"input_price_per_million": "-1"},
        {"input_price_per_million": "1.123456789"},
        {"pricing_unit": "invalid"},
        {"upstream_name": " "},
        {"input_price_per_million": "NaN"},
        {"pricing_multiplier": "0.09"},
        {"pricing_multiplier": "10.01"},
        {"public_price": "10"},
    ],
)
async def test_provider_model_rejects_invalid_internal_config(
    admin_client: AsyncClient,
    payload: dict,
) -> None:
    pid = await provider(admin_client)
    result = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
            **payload,
        },
    )
    assert result.status_code == 422, result.text


async def test_provider_model_association_retains_route_identity(admin_client: AsyncClient) -> None:
    pid = await provider(admin_client)
    mid = await public_model(admin_client)
    upstream = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
        },
    )
    assert upstream.status_code == 201, upstream.text
    pmid = upstream.json()["id"]
    route = await admin_client.post(
        "/admin/model-routes",
        json={
            "model_id": mid,
            "provider_model_id": pmid,
            "weight": 350,
            "enabled": False,
        },
    )
    assert route.status_code == 201, route.text
    rid = route.json()["id"]
    assert route.json()["provider_id"] == pid
    assert route.json()["upstream_model"] == "native-chat"
    update = await admin_client.patch(
        f"/admin/provider-models/{pmid}",
        json={
            "display_name": "新内部展示名",
            "input_price_per_million": "3",
        },
    )
    assert update.status_code == 200, update.text
    stored = (await admin_client.get(f"/admin/model-routes/{rid}")).json()
    assert stored["id"] == rid
    assert stored["provider_model_id"] == pmid
    assert stored["weight"] == 350
    assert stored["enabled"] is False
    assert stored["runtime_state"] == "closed"
    duplicate = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
        },
    )
    assert duplicate.status_code == 409
    another = await public_model(admin_client, "second-public")
    association = await admin_client.post(
        "/admin/model-routes",
        json={
            "model_id": another,
            "provider_model_id": pmid,
        },
    )
    assert association.status_code == 201, association.text


async def test_provider_model_scope_and_authorization(
    admin_client: AsyncClient,
    non_admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client)
    other = await provider(admin_client, "other-provider")
    mid = await public_model(admin_client)
    upstream = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
        },
    )
    assert upstream.status_code == 201, upstream.text
    assert (await admin_client.get(f"/admin/providers/{other}/models")).json() == []
    denied = await non_admin_client.get(f"/admin/providers/{pid}/models")
    assert denied.status_code == 403
    invalid = await admin_client.post(
        "/admin/model-routes",
        json={
            "model_id": mid,
            "provider_model_id": upstream.json()["id"],
            "provider_id": other,
            "upstream_model": "native-chat",
        },
    )
    assert invalid.status_code == 422
    missing = await admin_client.post(
        "/admin/model-routes",
        json={
            "model_id": mid,
            "provider_model_id": 999999,
        },
    )
    assert missing.status_code == 404


async def test_provider_delete_cleans_unreferenced_internal_models(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client)
    created = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "native-chat",
        },
    )
    assert created.status_code == 201
    deleted = await admin_client.delete(f"/admin/providers/{pid}")
    assert deleted.status_code == 204, deleted.text


async def test_provider_model_can_create_public_model_and_route_transactionally(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client, "public-model-provider")
    created = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={"upstream_name": "native-public"},
    )
    provider_model_id = created.json()["id"]
    response = await admin_client.post(
        f"/admin/provider-models/{provider_model_id}/public-model",
        json={
            "canonical_name": "public-created-model",
            "display_name": "Public Created Model",
            "input_price_per_million": "1.25",
            "output_price_per_million": "2.5",
            "category": "openai",
        },
    )
    assert response.status_code == 201, response.text
    assert Decimal(response.json()["input_price_per_million"]) == Decimal("1.25")
    assert response.json()["category"] == "openai"
    models = (await admin_client.get("/admin/models")).json()
    created_model = next(
        item for item in models if item["canonical_name"] == "public-created-model"
    )
    routes = (
        await admin_client.get("/admin/model-routes", params={"model_id": created_model["id"]})
    ).json()
    assert routes == [
        {
            **routes[0],
            "model_id": created_model["id"],
            "provider_model_id": provider_model_id,
            "upstream_model": "native-public",
            "weight": 100,
            "source": "manual",
        }
    ]


async def test_provider_model_public_create_rejects_duplicate_without_partial_route(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client, "public-model-duplicate-provider")
    first = await admin_client.post(
        f"/admin/providers/{pid}/models", json={"upstream_name": "native-duplicate"}
    )
    second = await admin_client.post(
        f"/admin/providers/{pid}/models", json={"upstream_name": "native-duplicate-2"}
    )
    payload = {
        "canonical_name": "same-public-name",
        "display_name": "Same Public Name",
        "input_price_per_million": "1",
        "output_price_per_million": "2",
    }
    assert (
        await admin_client.post(
            f"/admin/provider-models/{first.json()['id']}/public-model", json=payload
        )
    ).status_code == 201
    duplicate = await admin_client.post(
        f"/admin/provider-models/{second.json()['id']}/public-model", json=payload
    )
    assert duplicate.status_code == 409
    models = [
        item
        for item in (await admin_client.get("/admin/models")).json()
        if item["canonical_name"] == "same-public-name"
    ]
    assert len(models) == 1
    routes = (await admin_client.get("/admin/model-routes", params={"provider_id": pid})).json()
    assert len(routes) == 1
    assert routes[0]["provider_model_id"] == first.json()["id"]


async def test_public_create_rolls_back_model_when_route_insert_fails(
    admin_client: AsyncClient,
) -> None:
    pid = await provider(admin_client, "rollback-provider")
    internal = (
        await admin_client.post(
            f"/admin/providers/{pid}/models", json={"upstream_name": "rollback-native"}
        )
    ).json()

    def reject_route(mapper, connection, target):
        raise IntegrityError("injected route failure", {}, Exception("route rejected"))

    event.listen(ModelRoute, "before_insert", reject_route)
    try:
        response = await admin_client.post(
            f"/admin/provider-models/{internal['id']}/public-model",
            json={
                "canonical_name": "rollback-public",
                "display_name": "Rollback",
                "input_price_per_million": "4",
                "output_price_per_million": "8",
            },
        )
    finally:
        event.remove(ModelRoute, "before_insert", reject_route)
    assert response.status_code == 409, response.text
    assert not any(
        m["canonical_name"] == "rollback-public"
        for m in (await admin_client.get("/admin/models")).json()
    )
    assert (await admin_client.get("/admin/model-routes", params={"provider_id": pid})).json() == []


async def test_public_create_rolls_back_before_response_serialization_failure(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ai_gateway.admin import models

    pid = await provider(admin_client, "serialization-failure-provider")
    internal = (
        await admin_client.post(
            f"/admin/providers/{pid}/models", json={"upstream_name": "response-native"}
        )
    ).json()

    def fail_response(*args, **kwargs):
        raise ValueError("injected serialization failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(models, "_model_response", fail_response)
        response = await admin_client.post(
            f"/admin/provider-models/{internal['id']}/public-model",
            json={
                "canonical_name": "response-public",
                "display_name": "Response",
                "input_price_per_million": "1",
                "output_price_per_million": "2",
            },
        )
        assert response.status_code == 500, response.text
    assert not any(
        m["canonical_name"] == "response-public"
        for m in (await admin_client.get("/admin/models")).json()
    )
    assert (await admin_client.get("/admin/model-routes", params={"provider_id": pid})).json() == []


@pytest.mark.parametrize(
    "payload",
    [
        {
            "canonical_name": " ",
            "display_name": "Display",
            "input_price_per_million": "1",
            "output_price_per_million": "2",
        },
        {
            "canonical_name": "bad-price",
            "display_name": "Display",
            "input_price_per_million": "-1",
            "output_price_per_million": "2",
        },
    ],
)
async def test_provider_model_public_create_validates_name_and_prices(
    admin_client: AsyncClient,
    payload: dict,
) -> None:
    pid = await provider(admin_client, "public-model-validation-provider")
    created = await admin_client.post(
        f"/admin/providers/{pid}/models", json={"upstream_name": "native-validation"}
    )
    response = await admin_client.post(
        f"/admin/provider-models/{created.json()['id']}/public-model", json=payload
    )
    assert response.status_code == 422


async def test_pricing_rules_and_extra_units_round_trip(admin_client: AsyncClient):
    pid = await provider(admin_client, "rules")
    created = await admin_client.post(
        f"/admin/providers/{pid}/models",
        json={
            "upstream_name": "speech",
            "short_context_max_tokens": 272000,
            "peak_start_hour": 22,
            "peak_end_hour": 6,
            "pricing_timezone": "UTC",
            "long_context_peak_input_price_per_million": "1.23456789",
            "additional_rates": [
                {"label": "audio", "price": "0.0045", "unit": "minute", "modality": "audio"}
            ],
        },
    )
    assert created.status_code == 201, created.text
    mid = created.json()["id"]
    changed = await admin_client.patch(
        f"/admin/provider-models/{mid}", json={"peak_start_hour": 21}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["peak_end_hour"] == 6
    rejected = await admin_client.patch(
        f"/admin/provider-models/{mid}", json={"peak_end_hour": None}
    )
    assert rejected.status_code == 422, rejected.text
    exported = await admin_client.get("/admin/configuration/export")
    assert exported.status_code == 200
    imported = await admin_client.post("/admin/configuration/import", json=exported.json())
    assert imported.status_code == 200, imported.text
    actual = (await admin_client.get(f"/admin/providers/{pid}/models")).json()[0]
    assert actual["short_context_max_tokens"] == 272000
    assert Decimal(actual["long_context_peak_input_price_per_million"]) == Decimal("1.23456789")
    assert actual["additional_rates"][0]["unit"] == "minute"
    assert actual["additional_rates"][0]["price"] == "0.0045"
