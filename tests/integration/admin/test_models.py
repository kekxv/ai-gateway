"""Comprehensive integration tests for Model API endpoints."""

from __future__ import annotations

from decimal import Decimal

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_admin_model_category_round_trip(admin_client: AsyncClient) -> None:
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "categorized-model",
            "display_name": "Categorized",
            "category": "ollama",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["category"] == "ollama"
    updated = await admin_client.patch(
        f"/admin/models/{created.json()['id']}", json={"category": "gemini"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["category"] == "gemini"


@pytest.mark.asyncio
async def test_admin_models_can_share_an_alias(admin_client: AsyncClient) -> None:
    """A shared alias must be assignable to more than one model."""
    model_a = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "shared-alias-model-a",
            "display_name": "Shared Alias Model A",
            "aliases": [{"alias": "shared-chat", "enabled": True}],
        },
    )
    model_b = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "shared-alias-model-b",
            "display_name": "Shared Alias Model B",
            "aliases": [{"alias": "shared-chat", "enabled": True}],
        },
    )

    assert model_a.status_code == 201, model_a.text
    assert model_b.status_code == 201, model_b.text


@pytest.mark.asyncio
async def test_admin_model_conflict_describes_shared_alias_rules(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "per-model-alias-conflict",
            "display_name": "Per-model Alias Conflict",
            "aliases": [
                {"alias": "duplicate-case-alias", "enabled": True},
                {"alias": "DUPLICATE-CASE-ALIAS", "enabled": True},
            ],
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "model_conflict",
        "message": (
            "Canonical model names must be unique; aliases must be unique within each model"
        ),
    }


@pytest.mark.asyncio
async def test_admin_model_canonical_name_may_match_an_existing_alias(
    admin_client: AsyncClient,
) -> None:
    """A canonical model joins the weighted selector already exposed by an alias."""
    alias_owner = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "canonical-conflict-owner",
            "display_name": "Canonical Conflict Owner",
            "aliases": [{"alias": "canonical-conflict", "enabled": True}],
        },
    )
    matching_model = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "canonical-conflict",
            "display_name": "Matching Canonical Model",
        },
    )

    assert alias_owner.status_code == 201, alias_owner.text
    assert matching_model.status_code == 201, matching_model.text


@pytest.mark.asyncio
async def test_admin_model_alias_may_match_an_existing_canonical_name(
    admin_client: AsyncClient,
) -> None:
    canonical_owner = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "existing-canonical-selector",
            "display_name": "Existing Canonical Selector",
        },
    )
    alias_target = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "canonical-alias-target",
            "display_name": "Canonical Alias Target",
            "aliases": [{"alias": "existing-canonical-selector", "enabled": True}],
        },
    )

    assert canonical_owner.status_code == 201, canonical_owner.text
    assert alias_target.status_code == 201, alias_target.text


@pytest.mark.asyncio
async def test_admin_model_may_use_its_canonical_name_as_an_alias(
    admin_client: AsyncClient,
) -> None:
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "self-alias-model",
            "display_name": "Self Alias Model",
            "aliases": [{"alias": "self-alias-model", "enabled": True}],
        },
    )

    assert created.status_code == 201, created.text
    assert [alias["alias"] for alias in created.json()["aliases"]] == ["self-alias-model"]


@pytest.mark.asyncio
async def test_admin_model_update_may_promote_its_previous_alias_to_canonical_name(
    admin_client: AsyncClient,
) -> None:
    """Renaming a model to one of its aliases preserves that alias."""
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "alias-promotion-owner",
            "display_name": "Alias Promotion Owner",
            "aliases": [{"alias": "alias-promotion-target", "enabled": True}],
        },
    )
    assert created.status_code == 201, created.text

    updated = await admin_client.patch(
        f"/admin/models/{created.json()['id']}",
        json={"canonical_name": "alias-promotion-target"},
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["canonical_name"] == "alias-promotion-target"
    assert [alias["alias"] for alias in updated.json()["aliases"]] == ["alias-promotion-target"]


@pytest.mark.asyncio
async def test_model_price_multiplier_comprehensive_flow(
    admin_client: AsyncClient,
) -> None:
    """Comprehensive test of price_multiplier in Model API."""

    # 1. Create without price_multiplier (should default to 1.00)
    create_response = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "test-model",
            "display_name": "Test Model",
            "enabled": True,
            "input_price_per_million": "10.00",
            "output_price_per_million": "20.00",
        },
    )
    assert create_response.status_code == 201, create_response.text
    model = create_response.json()
    assert model["price_multiplier"] == "1.00"
    model_id = model["id"]

    # 2. Get model returns price_multiplier
    get_response = await admin_client.get(f"/admin/models/{model_id}")
    assert get_response.status_code == 200
    assert get_response.json()["price_multiplier"] == "1.00"

    # 3. Update to 1.50
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"price_multiplier": "1.50"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["price_multiplier"] == "1.50"

    # 4. Update to boundary value 0.10
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"price_multiplier": "0.10"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["price_multiplier"] == "0.10"

    # 5. Update to boundary value 10.00
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"price_multiplier": "10.00"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["price_multiplier"] == "10.00"

    # 6. Validation rejects 0.09
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"price_multiplier": "0.09"},
    )
    assert update_response.status_code == 422

    # 7. Validation rejects 10.01
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"price_multiplier": "10.01"},
    )
    assert update_response.status_code == 422

    # 8. Update other fields doesn't change price_multiplier
    update_response = await admin_client.patch(
        f"/admin/models/{model_id}",
        json={"display_name": "Updated Model"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["price_multiplier"] == "10.00"  # Should remain unchanged

    # 9. List models returns price_multiplier
    list_response = await admin_client.get("/admin/models")
    assert list_response.status_code == 200
    models = list_response.json()
    model_in_list = next(m for m in models if m["id"] == model_id)
    assert model_in_list["price_multiplier"] == "10.00"


async def test_model_price_tiers_round_trip_and_sync_legacy_prices(
    admin_client: AsyncClient,
) -> None:
    tiers = [
        {
            "max_input_tokens": 272000,
            "input_price_per_million": "1.00",
            "output_price_per_million": "2.00",
            "cache_read_price_per_million": "0.50",
            "cache_write_price_per_million": "0.75",
        },
        {
            "max_input_tokens": None,
            "input_price_per_million": "10.00",
            "output_price_per_million": "20.00",
            "cache_read_price_per_million": "5.00",
            "cache_write_price_per_million": "7.50",
        },
    ]

    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "tiered-admin-model",
            "display_name": "Tiered Admin Model",
            "input_price_per_million": "99.00",
            "output_price_per_million": "99.00",
            "price_tiers": tiers,
        },
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["input_price_per_million"] == "1.00"
    assert body["output_price_per_million"] == "2.00"
    assert [tier["max_input_tokens"] for tier in body["price_tiers"]] == [272000, None]

    fetched = await admin_client.get(f"/admin/models/{body['id']}")
    assert fetched.status_code == 200, fetched.text
    fetched_tiers = fetched.json()["price_tiers"]
    assert [tier["id"] for tier in fetched_tiers] == [tier["id"] for tier in body["price_tiers"]]
    assert [tier["max_input_tokens"] for tier in fetched_tiers] == [272000, None]
    assert Decimal(fetched_tiers[0]["input_price_per_million"]) == Decimal("1.00")


async def test_model_type_and_time_price_rules_round_trip_and_partial_updates(
    admin_client: AsyncClient,
) -> None:
    rules = [
        {
            "weekdays": [0, 1, 2, 3, 4],
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "effective_at": "2026-08-17T00:00:00+08:00",
            "input_price_per_million": "3.00",
            "output_price_per_million": "9.00",
            "cache_read_price_per_million": "1.00",
            "cache_write_price_per_million": "2.00",
        }
    ]
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "image-generation-model",
            "display_name": "Image Generation Model",
            "model_type": "text_to_image",
            "time_price_rules": rules,
        },
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["model_type"] == "text_to_image"
    assert body["model_types"] == ["text_to_image"]
    expected_rules = [
        {
            **rules[0],
            "cache_write_30m_price_per_million": None,
            "cache_write_12h_price_per_million": None,
            "effective_at": "2026-08-16T16:00:00+00:00",
        }
    ]
    assert [
        {key: value for key, value in rule.items() if key != "id"}
        for rule in body["time_price_rules"]
    ] == expected_rules

    unchanged = await admin_client.patch(
        f"/admin/models/{body['id']}",
        json={"display_name": "Updated Image Generation Model"},
    )
    assert unchanged.status_code == 200, unchanged.text
    assert unchanged.json()["model_type"] == "text_to_image"
    assert unchanged.json()["model_types"] == ["text_to_image"]
    assert len(unchanged.json()["time_price_rules"]) == 1

    updated = await admin_client.patch(
        f"/admin/models/{body['id']}",
        json={"model_type": "image", "time_price_rules": []},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["model_type"] == "image"
    assert updated.json()["model_types"] == ["image"]
    assert updated.json()["time_price_rules"] == []


@pytest.mark.asyncio
async def test_model_types_round_trip_and_keep_legacy_model_type_synchronized(
    admin_client: AsyncClient,
) -> None:
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "vision-chat",
            "display_name": "Vision Chat",
            "model_types": ["text", "image"],
        },
    )

    assert created.status_code == 201, created.text
    assert created.json()["model_types"] == ["text", "image"]
    assert created.json()["model_type"] == "text"

    updated = await admin_client.patch(
        f"/admin/models/{created.json()['id']}",
        json={"model_types": ["image"]},
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["model_types"] == ["image"]
    assert updated.json()["model_type"] == "image"


@pytest.mark.asyncio
@pytest.mark.parametrize("model_types", [[], ["text", "text"]])
async def test_model_types_must_be_nonempty_and_unique(
    admin_client: AsyncClient,
    model_types: list[str],
) -> None:
    response = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": f"invalid-model-types-{'-'.join(model_types) or 'empty'}",
            "display_name": "Invalid Model Types",
            "model_types": model_types,
        },
    )

    assert response.status_code == 422


async def test_model_time_price_rules_reject_invalid_weekdays_and_time_ranges(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "invalid-time-rule-model",
            "display_name": "Invalid Time Rule Model",
            "time_price_rules": [
                {
                    "weekdays": [],
                    "start_time": "12:00:00",
                    "end_time": "09:00:00",
                    "input_price_per_million": "3.00",
                    "output_price_per_million": "9.00",
                }
            ],
        },
    )

    assert response.status_code == 422


async def test_cache_lifetime_prices_roundtrip_zero_null_and_nested_rules(
    admin_client: AsyncClient,
) -> None:
    tier = {
        "max_input_tokens": None,
        "input_price_per_million": "2",
        "output_price_per_million": "3",
        "cache_read_price_per_million": "0.1",
        "cache_write_price_per_million": "1",
        "cache_write_30m_price_per_million": "0",
        "cache_write_12h_price_per_million": "5",
    }
    created = await admin_client.post(
        "/admin/models",
        json={
            "canonical_name": "ttl-roundtrip",
            "display_name": "TTL",
            "cache_write_30m_price_per_million": "0",
            "cache_write_12h_price_per_million": "7",
            "price_tiers": [tier],
        },
    )
    assert created.status_code == 201, created.text
    model = created.json()
    assert Decimal(model["cache_write_30m_price_per_million"]) == 0
    assert Decimal(model["price_tiers"][0]["cache_write_12h_price_per_million"]) == 5
    updated = await admin_client.patch(
        f"/admin/models/{model['id']}",
        json={"cache_write_30m_price_per_million": None, "cache_write_12h_price_per_million": None},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["cache_write_30m_price_per_million"] is None
    assert updated.json()["cache_write_12h_price_per_million"] is None
    assert Decimal(updated.json()["price_tiers"][0]["cache_write_30m_price_per_million"]) == 0
