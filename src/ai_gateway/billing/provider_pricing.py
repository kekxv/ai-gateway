"""Select supplier costs independently of customer-facing catalog prices."""

from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ai_gateway.billing.pricing import calculate_cost, total_input_tokens
from ai_gateway.catalog.schemas import ProviderModelCreate
from ai_gateway.protocols.types import CanonicalUsage

PRICE_FIELDS = (
    "input_price_per_million",
    "output_price_per_million",
    "cache_read_price_per_million",
    "cache_write_price_per_million",
    "cache_write_30m_price_per_million",
    "cache_write_12h_price_per_million",
)


def calculate_provider_cost(
    model: ProviderModelCreate,
    usage: CanonicalUsage,
    provider_multiplier: Decimal,
    at: datetime | None = None,
) -> Decimal | None:
    """Return None when no monetary token quote exists; zero remains a valid quote.

    Unconfigured fields inherit the less-specific context/period rate, never a
    different model's cache rate. Token prices are monetary only: points and
    per-minute/character quotes cannot be converted without an explicit exchange.
    """
    if model.pricing_unit != "money":
        return None
    at = at or datetime.now(UTC)
    if at.tzinfo is None:
        raise ValueError("pricing timestamp must be timezone-aware")
    period = ""
    if model.peak_start_hour is not None and model.peak_end_hour is not None:
        hour = at.astimezone(ZoneInfo(model.pricing_timezone)).hour
        start, end = model.peak_start_hour, model.peak_end_hour
        peak = start <= hour < end if start < end else hour >= start or hour < end
        period = "peak_" if peak else "off_peak_"
    long = (
        model.short_context_max_tokens is not None
        and total_input_tokens(usage) > model.short_context_max_tokens
    )
    rates = {}
    for field in PRICE_FIELDS:
        prefixes = ["long_context_" + period, "long_context_", period, ""] if long else [period, ""]
        rates[field] = next(
            (value for prefix in prefixes if (value := getattr(model, prefix + field)) is not None),
            None,
        )
    if rates["input_price_per_million"] is None or rates["output_price_per_million"] is None:
        return None
    return calculate_cost(
        input_price=rates["input_price_per_million"],
        output_price=rates["output_price_per_million"],
        cache_read_price=rates["cache_read_price_per_million"] or Decimal("0"),
        cache_write_price=rates["cache_write_price_per_million"] or Decimal("0"),
        cache_write_30m_price=rates["cache_write_30m_price_per_million"],
        cache_write_12h_price=rates["cache_write_12h_price_per_million"],
        usage=usage,
        model_multiplier=model.pricing_multiplier,
        provider_multiplier=provider_multiplier,
    )
