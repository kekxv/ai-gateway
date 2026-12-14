from datetime import UTC, datetime, time
from decimal import Decimal

from ai_gateway.billing.pricing import calculate_cost, select_price_tier
from ai_gateway.billing.service import DEFAULT_MAX_OUTPUT_TOKENS
from ai_gateway.core.config import Settings
from ai_gateway.db.models import Model, ModelPriceTier, ModelTimePriceRule
from ai_gateway.protocols.types import CanonicalUsage


def test_cost_uses_decimal_without_float_rounding() -> None:
    usage = CanonicalUsage(input_tokens=1_250, output_tokens=375)

    cost = calculate_cost(
        input_price=Decimal("0.15000000"),
        output_price=Decimal("0.60000000"),
        usage=usage,
    )

    assert cost == Decimal("0.00041250")


def test_cost_accepts_catalog_model_prices() -> None:
    model = Model(
        canonical_name="priced-model",
        display_name="Priced model",
        input_price_per_million=Decimal("2.50000000"),
        output_price_per_million=Decimal("10.00000000"),
    )

    cost = calculate_cost(model, CanonicalUsage(input_tokens=2_000, output_tokens=300))

    assert cost == Decimal("0.00800000")


def test_cost_prices_cache_read_and_write_tokens_independently() -> None:
    model = Model(
        canonical_name="cache-priced-model",
        display_name="Cache priced model",
        input_price_per_million=Decimal("2.00000000"),
        output_price_per_million=Decimal("20.00000000"),
    )
    model.cache_read_price_per_million = Decimal("5.00000000")
    model.cache_write_price_per_million = Decimal("10.00000000")

    cost = calculate_cost(
        model,
        CanonicalUsage(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            cache_read_tokens=1_000_000,
            cache_write_tokens=1_000_000,
        ),
    )

    assert cost == Decimal("37.00000000")


def test_cost_prices_30m_and_12h_cache_writes_independently() -> None:
    model = Model(
        canonical_name="ttl-cache-model",
        display_name="TTL cache model",
        input_price_per_million=Decimal("2"),
        output_price_per_million=Decimal("0"),
        cache_write_30m_price_per_million=Decimal("2.5"),
        cache_write_12h_price_per_million=Decimal("5"),
    )

    cost = calculate_cost(model, CanonicalUsage(0, 0, 0, 2_000_000, 1_000_000, 1_000_000))

    assert cost == Decimal("7.50000000")


def test_unconfigured_lifetime_prices_use_openai_input_multipliers() -> None:
    model = Model(
        canonical_name="default-ttl-model",
        display_name="Default TTL model",
        input_price_per_million=Decimal("2"),
        output_price_per_million=Decimal("0"),
    )

    cost = calculate_cost(model, CanonicalUsage(0, 0, 0, 2_000_000, 1_000_000, 1_000_000))

    assert cost == Decimal("7.50000000")


def test_cost_accepts_explicit_cache_prices() -> None:
    cost = calculate_cost(
        input_price=Decimal("2.00000000"),
        output_price=Decimal("20.00000000"),
        cache_read_price=Decimal("5.00000000"),
        cache_write_price=Decimal("10.00000000"),
        usage=CanonicalUsage(1_000_000, 1_000_000, 1_000_000, 1_000_000),
    )

    assert cost == Decimal("37.00000000")


def test_cost_quantizes_half_up_to_eight_decimal_places() -> None:
    cost = calculate_cost(
        input_price=Decimal("0.00500000"),
        output_price=Decimal("0"),
        usage=CanonicalUsage(input_tokens=1, output_tokens=0),
    )

    assert cost == Decimal("0.00000001")


def test_missing_max_output_default_is_configurable_and_starts_at_4096() -> None:
    settings = Settings(
        jwt_secret="billing-unit-test-secret-at-least-32-bytes",
        encryption_key="billing-unit-test-encryption-key",
        billing_default_max_output_tokens=512,
    )

    assert DEFAULT_MAX_OUTPUT_TOKENS == 4096
    assert settings.billing_default_max_output_tokens == 512


def _tiered_model() -> Model:
    return Model(
        canonical_name="tiered-model",
        display_name="Tiered model",
        input_price_per_million=Decimal("99"),
        output_price_per_million=Decimal("99"),
        price_tiers=[
            ModelPriceTier(
                max_input_tokens=272_000,
                input_price_per_million=Decimal("1"),
                output_price_per_million=Decimal("2"),
                cache_read_price_per_million=Decimal("0.5"),
                cache_write_price_per_million=Decimal("0.75"),
            ),
            ModelPriceTier(
                max_input_tokens=None,
                input_price_per_million=Decimal("10"),
                output_price_per_million=Decimal("20"),
                cache_read_price_per_million=Decimal("5"),
                cache_write_price_per_million=Decimal("7.5"),
            ),
        ],
    )


def test_tier_boundary_is_inclusive_and_counts_all_input_context_buckets() -> None:
    model = _tiered_model()
    at_limit = CanonicalUsage(200_000, 1_000_000, 72_000, 0)
    over_limit = CanonicalUsage(200_001, 1_000_000, 72_000, 0)

    assert select_price_tier(model, at_limit).max_input_tokens == 272_000
    assert calculate_cost(model, at_limit) == Decimal("2.23600000")
    assert select_price_tier(model, over_limit).max_input_tokens is None
    assert calculate_cost(model, over_limit) == Decimal("22.36001000")


def test_output_tokens_do_not_select_the_length_tier() -> None:
    model = _tiered_model()
    usage = CanonicalUsage(input_tokens=1, output_tokens=1_000_000)

    assert select_price_tier(model, usage).max_input_tokens == 272_000
    assert calculate_cost(model, usage) == Decimal("2.00000100")


def test_model_without_tiers_uses_legacy_prices() -> None:
    model = Model(
        canonical_name="legacy-model",
        display_name="Legacy model",
        input_price_per_million=Decimal("3"),
        output_price_per_million=Decimal("4"),
    )

    assert select_price_tier(model, CanonicalUsage(1_000_000, 1_000_000)) is model
    assert calculate_cost(model, CanonicalUsage(1_000_000, 1_000_000)) == Decimal("7.00000000")


def test_cost_uses_matching_configured_weekday_time_rule() -> None:
    model = Model(
        canonical_name="time-priced-model",
        display_name="Time priced model",
        input_price_per_million=Decimal("10"),
        output_price_per_million=Decimal("25"),
        time_price_rules=[
            ModelTimePriceRule(
                weekdays=31,  # Monday through Friday
                start_time=time(9),
                end_time=time(12),
                input_price_per_million=Decimal("3"),
                output_price_per_million=Decimal("9"),
                cache_read_price_per_million=Decimal("1"),
                cache_write_price_per_million=Decimal("2"),
            )
        ],
    )

    assert calculate_cost(
        model,
        CanonicalUsage(1_000_000, 1_000_000),
        at=datetime(2026, 8, 17, 1, 0, tzinfo=UTC),  # Monday 09:00 Beijing
    ) == Decimal("12.00000000")


def test_context_and_time_prices_are_selected_together_for_costs() -> None:
    model = _tiered_model()
    model.time_price_rules = [
        ModelTimePriceRule(
            weekdays=127,
            start_time=time(9),
            end_time=time(21),
            max_input_tokens=272_000,
            input_price_per_million=Decimal("2"),
            output_price_per_million=Decimal("0"),
            cache_read_price_per_million=Decimal("0"),
            cache_write_price_per_million=Decimal("0"),
        ),
        ModelTimePriceRule(
            weekdays=127,
            start_time=time(9),
            end_time=time(21),
            max_input_tokens=None,
            input_price_per_million=Decimal("8"),
            output_price_per_million=Decimal("0"),
            cache_read_price_per_million=Decimal("0"),
            cache_write_price_per_million=Decimal("0"),
        ),
        ModelTimePriceRule(
            weekdays=127,
            start_time=time(21),
            end_time=time(23, 59, 59),
            max_input_tokens=272_000,
            input_price_per_million=Decimal("1"),
            output_price_per_million=Decimal("0"),
            cache_read_price_per_million=Decimal("0"),
            cache_write_price_per_million=Decimal("0"),
        ),
        ModelTimePriceRule(
            weekdays=127,
            start_time=time(21),
            end_time=time(23, 59, 59),
            max_input_tokens=None,
            input_price_per_million=Decimal("4"),
            output_price_per_million=Decimal("0"),
            cache_read_price_per_million=Decimal("0"),
            cache_write_price_per_million=Decimal("0"),
        ),
    ]
    model.time_price_rules.reverse()

    short_context = CanonicalUsage(272_000, 0, 0)
    long_context = CanonicalUsage(272_001, 0, 0)
    assert calculate_cost(
        model, short_context, at=datetime(2026, 8, 17, 1, tzinfo=UTC)
    ) == Decimal("0.54400000")
    assert calculate_cost(
        model, long_context, at=datetime(2026, 8, 17, 1, tzinfo=UTC)
    ) == Decimal("2.17600800")
    assert calculate_cost(
        model, short_context, at=datetime(2026, 8, 17, 15, tzinfo=UTC)
    ) == Decimal("0.27200000")
    assert calculate_cost(
        model, long_context, at=datetime(2026, 8, 17, 15, tzinfo=UTC)
    ) == Decimal("1.08800400")


def test_lifetime_zero_prices_and_legacy_remainder_are_not_double_charged() -> None:
    assert calculate_cost(
        input_price=Decimal(2),
        output_price=Decimal(0),
        cache_write_price=Decimal(9),
        cache_write_30m_price=Decimal(0),
        cache_write_12h_price=Decimal(0),
        usage=CanonicalUsage(0, 0, 0, 3_000_000, 1_000_000, 1_000_000),
    ) == Decimal("9.00000000")


def test_lifetime_default_rates_follow_selected_tier_and_time_rule() -> None:
    model = _tiered_model()
    usage = CanonicalUsage(0, 0, 0, 2_000_000, 1_000_000, 1_000_000)
    selected = select_price_tier(model, usage)
    assert calculate_cost(model, usage) == (
        selected.input_price_per_million * Decimal("3.75")
    ).quantize(Decimal("0.00000001"))
    model.time_price_rules = [
        ModelTimePriceRule(
            weekdays=31,
            start_time=time(9),
            end_time=time(12),
            input_price_per_million=Decimal(4),
            output_price_per_million=Decimal(0),
            cache_write_30m_price_per_million=Decimal(0),
            cache_write_12h_price_per_million=None,
        )
    ]
    assert calculate_cost(model, usage, at=datetime(2026, 8, 17, 1, 0, tzinfo=UTC)) == Decimal(
        "10.00000000"
    )
