import pytest
from pydantic import ValidationError

from ai_gateway.catalog.schemas import ModelCreate, ModelResponse


def test_public_model_payload_rejects_alias_field() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ModelCreate.model_validate(
            {
                "canonical_name": "parent-model",
                "display_name": "Parent",
                "aliases": ["legacy-name"],
            }
        )


def test_public_model_response_has_no_alias_collection() -> None:
    assert "aliases" not in ModelResponse.model_fields
