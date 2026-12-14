from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from ai_gateway.billing.provider_pricing import calculate_provider_cost
from ai_gateway.billing.service import _settlement_costs
from ai_gateway.catalog.schemas import ProviderModelCreate, ProviderModelUpdate
from ai_gateway.protocols.types import CanonicalUsage


def pricing(**changes) -> ProviderModelCreate:
    return ProviderModelCreate.model_validate(
        {
            "upstream_name": "upstream",
            "pricing_multiplier": "1.5",
            "input_price_per_million": "2",
            "output_price_per_million": "4",
            "short_context_max_tokens": 100,
            "long_context_input_price_per_million": "6",
            "long_context_output_price_per_million": "8",
            **changes,
        }
    )


@pytest.mark.parametrize("tokens, expected", [(100, "0.00030000"), (101, "0.00090900")])
def test_context_boundary_is_inclusive_and_cost_multiplies_both_factors(tokens, expected):
    assert calculate_provider_cost(pricing(), CanonicalUsage(tokens, 0), Decimal("1")) == Decimal(
        expected
    )


def test_cached_input_counts_toward_context_length_and_zero_is_not_missing():
    model = pricing(cache_read_price_per_million="1", long_context_cache_read_price_per_million="0")
    assert calculate_provider_cost(
        model, CanonicalUsage(51, 0, cache_read_tokens=50), Decimal("2")
    ) == Decimal("0.00091800")


def test_separated_claude_cache_creation_lifetimes_use_their_own_rates():
    model = pricing(
        input_price_per_million="1",
        short_context_max_tokens=8,
        long_context_input_price_per_million="1",
        cache_write_price_per_million="0.125",
        cache_write_30m_price_per_million="0.125",
        cache_write_12h_price_per_million="0.2",
        long_context_cache_write_price_per_million="0.625",
        long_context_cache_write_30m_price_per_million="0.625",
        long_context_cache_write_12h_price_per_million="1",
    )

    assert calculate_provider_cost(
        model,
        CanonicalUsage(
            0, 0, cache_write_tokens=9, cache_write_tokens_30m=4, cache_write_tokens_12h=5
        ),
        Decimal("1"),
    ) == Decimal("0.00001125")


@pytest.mark.parametrize(
    "hour, expected", [(8, "0.00003000"), (9, "0.00004500"), (17, "0.00004500"), (18, "0.00003000")]
)
def test_schedule_hours_use_timezone_and_half_open_boundaries(hour, expected):
    model = pricing(
        peak_start_hour=9,
        peak_end_hour=18,
        pricing_timezone="UTC",
        peak_input_price_per_million="3",
    )
    assert calculate_provider_cost(
        model, CanonicalUsage(10, 0), Decimal("1"), datetime(2026, 12, 13, hour, tzinfo=UTC)
    ) == Decimal(expected)


def test_long_context_peak_rate_precedes_long_standard_and_cross_midnight_works():
    model = pricing(
        peak_start_hour=22,
        peak_end_hour=6,
        pricing_timezone="UTC",
        long_context_peak_input_price_per_million="10",
    )
    assert calculate_provider_cost(
        model, CanonicalUsage(200, 0), Decimal("2"), datetime(2026, 12, 13, 23, tzinfo=UTC)
    ) == Decimal("0.00600000")
    assert calculate_provider_cost(
        model, CanonicalUsage(200, 0), Decimal("2"), datetime(2026, 12, 13, 7, tzinfo=UTC)
    ) == Decimal("0.00360000")


@pytest.mark.parametrize("multiplier, expected", [("0.5", "0.00004500"), ("0", "0")])
def test_actual_supplier_cost_does_not_use_public_model_multiplier(multiplier, expected):
    public = SimpleNamespace(
        input_price_per_million=Decimal("10"),
        output_price_per_million=Decimal("20"),
        cache_read_price_per_million=Decimal("0"),
        cache_write_price_per_million=Decimal("0"),
        price_multiplier=Decimal("3"),
    )
    provider = SimpleNamespace(public_multiplier=Decimal("2"), cost_multiplier=Decimal(multiplier))
    customer, supplier = _settlement_costs(
        model=public,
        usage=CanonicalUsage(10, 10),
        cost=None,
        cost_amount=None,
        provider=provider,
        provider_model=pricing(),
    )
    assert customer == Decimal("0.00180000")
    assert supplier == Decimal(expected)


def test_zero_supplier_multiplier_keeps_legacy_fallback_cost_zero():
    public = SimpleNamespace(
        input_price_per_million=Decimal("10"),
        output_price_per_million=Decimal("20"),
        cache_read_price_per_million=Decimal("0"),
        cache_write_price_per_million=Decimal("0"),
        price_multiplier=Decimal("3"),
    )
    customer, supplier = _settlement_costs(
        model=public,
        usage=CanonicalUsage(10, 10),
        cost=None,
        cost_amount=None,
        provider=SimpleNamespace(public_multiplier=Decimal("2"), cost_multiplier=Decimal("0")),
    )
    assert customer == Decimal("0.00180000")
    assert supplier == Decimal("0")


@pytest.mark.parametrize("changes", [{"pricing_unit": "points"}, {"input_price_per_million": None}])
def test_unavailable_monetary_quote_keeps_legacy_fallback_explicit(changes):
    assert calculate_provider_cost(pricing(**changes), CanonicalUsage(10, 0), Decimal("1")) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"pricing_timezone": "unknown/timezone"},
        {"peak_start_hour": 25},
        {"peak_start_hour": 9},
        {"peak_start_hour": 9, "peak_end_hour": 9},
        {"short_context_max_tokens": 0},
        {"additional_rates": [{"label": "audio", "price": "-1", "unit": "minute"}]},
    ],
)
def test_invalid_rules_are_rejected(changes):
    with pytest.raises(ValidationError):
        pricing(**changes)


def test_additional_units_preserve_precision_and_patch_does_not_reset_omitted_rules():
    model = pricing(
        additional_rates=[
            {"label": "speech", "price": "0.0045", "unit": "minute", "modality": "audio"}
        ]
    )
    assert model.additional_rates[0]["price"] == "0.0045"
    assert ProviderModelUpdate(pi_reasoning=False).model_dump(exclude_unset=True) == {
        "pi_reasoning": False
    }
