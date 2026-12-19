from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    field_validator,
    model_validator,
)

from ai_gateway.catalog.credentials import validate_provider_credential
from ai_gateway.core.datetime import UtcDatetime
from ai_gateway.core.enums import (
    BalanceQueryType,
    ModelType,
    Protocol,
    RouteRuntimeState,
    RouteSource,
)
from ai_gateway.core.limits import MODEL_SELECTOR_MAX_LENGTH
from ai_gateway.transport.provider_proxy import (
    ProviderProxyConfig,
    ProviderProxyInherit,
    ProviderProxySummary,
)

CatalogName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=MODEL_SELECTOR_MAX_LENGTH,
    ),
]
BaseUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=512),
]


def validate_homepage_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
        raise ValueError("homepage_url must be an HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("homepage_url must not contain credentials")
    return value


HomepageUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=512),
    AfterValidator(validate_homepage_url),
]


def validate_responses_websocket_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"ws", "wss"} or not parsed.hostname:
        raise ValueError("Responses WebSocket URL must use ws:// or wss://")
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise ValueError("Responses WebSocket URL cannot contain credentials or fragments")
    return value


WebsocketUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2048),
]
ResponsesWebsocketUrl = Annotated[WebsocketUrl, AfterValidator(validate_responses_websocket_url)]
JsonObject = dict[str, JsonValue]
ProviderCredentialObject = Annotated[JsonObject, AfterValidator(validate_provider_credential)]
Price = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=8)]
PriceMultiplier = Annotated[
    Decimal, Field(ge=Decimal("0.10"), le=Decimal("10.00"), max_digits=20, decimal_places=8)
]
ProviderCostMultiplier = Annotated[
    Decimal, Field(ge=Decimal("0.00"), le=Decimal("10.00"), max_digits=20, decimal_places=8)
]
RoutingStrategy = Literal["weighted_random"]
BalancePath = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
BalanceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
BalanceSecret = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
]
BalanceDivisor = Annotated[Decimal, Field(gt=0, max_digits=30, decimal_places=8)]
BalanceHeaders = dict[str, str]


def normalized_model_types(values: list[ModelType]) -> list[ModelType]:
    if not values or len(values) != len(set(values)):
        raise ValueError("model_types must contain unique values")
    return values


@dataclass(frozen=True, slots=True)
class ResolvedModel:
    model_id: int
    requested_name: str
    canonical_name: str | None
    model_ids: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not self.model_ids:
            object.__setattr__(self, "model_ids", (self.model_id,))


class ProviderProtocolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, ge=1)
    protocol: Protocol
    base_url: BaseUrl
    websocket_url: WebsocketUrl | None = None
    responses_websocket_url: ResponsesWebsocketUrl | None = None
    extra_headers: JsonObject | None = None
    supports_responses: bool = True
    enabled: bool = True

    @model_validator(mode="after")
    def validate_responses_protocol(self) -> ProviderProtocolInput:
        if self.responses_websocket_url is not None and self.protocol is not Protocol.OPENAI:
            raise ValueError("Responses WebSocket URL is only available for OpenAI protocols")
        return self


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CatalogName
    homepage_url: HomepageUrl | None = None
    credential: ProviderCredentialObject = Field(default_factory=dict)
    proxy: ProviderProxyConfig = Field(default_factory=ProviderProxyInherit, discriminator="mode")
    enabled: bool = True
    auto_load_models: bool = False
    model_sync_interval_seconds: int | None = Field(default=None, ge=1)
    protocols: list[ProviderProtocolInput] = Field(default_factory=list)
    cost_multiplier: ProviderCostMultiplier = Decimal("1.00")
    public_multiplier: PriceMultiplier = Decimal("1.00")
    balance_query_type: BalanceQueryType | None = None
    balance_config: ProviderBalanceConfigInput | None = None
    balance_auto_sync: bool = False
    balance_sync_interval_seconds: int | None = Field(default=None, ge=1)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_price_multiplier(cls, value: Any) -> Any:
        return _provider_multiplier_fields(value)


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CatalogName | None = None
    homepage_url: HomepageUrl | None = None
    credential: ProviderCredentialObject | None = None
    proxy: ProviderProxyConfig | None = Field(default=None, discriminator="mode")
    enabled: bool | None = None
    auto_load_models: bool | None = None
    model_sync_interval_seconds: int | None = Field(default=None, ge=1)
    protocols: list[ProviderProtocolInput] | None = None
    cost_multiplier: ProviderCostMultiplier | None = None
    public_multiplier: PriceMultiplier | None = None
    balance_query_type: BalanceQueryType | None = None
    balance_config: ProviderBalanceConfigInput | None = None
    balance_auto_sync: bool | None = None
    balance_sync_interval_seconds: int | None = Field(default=None, ge=1)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_price_multiplier(cls, value: Any) -> Any:
        return _provider_multiplier_fields(value)


class ProviderProtocolResponse(BaseModel):
    id: int
    protocol: Protocol
    base_url: str
    websocket_url: str | None
    responses_websocket_url: str | None
    has_extra_headers: bool
    supports_responses: bool
    enabled: bool


class ProviderBalanceConfigInput(BaseModel):
    """Optional overrides for reading the upstream account balance."""

    model_config = ConfigDict(extra="forbid")

    base_url: BaseUrl | None = None
    api_key: BalanceSecret | None = None
    user_id: BalanceText | None = None
    headers: BalanceHeaders | None = None
    path: BalancePath | None = None
    method: Literal["GET", "POST"] = "GET"
    amount_path: BalancePath | None = None
    used_path: BalancePath | None = None
    available_path: BalancePath | None = None
    currency: BalanceText | None = None
    divisor: BalanceDivisor | None = None


class ProviderBalanceConfigResponse(BaseModel):
    base_url: str | None = None
    has_api_key: bool = False
    user_id: str | None = None
    has_headers: bool = False
    path: str | None = None
    method: str = "GET"
    amount_path: str | None = None
    used_path: str | None = None
    available_path: str | None = None
    currency: str | None = None
    divisor: Decimal | None = None


class ProviderBalanceResponse(BaseModel):
    query_type: BalanceQueryType | None = None
    auto_sync: bool = False
    sync_interval_seconds: int = 3600
    config: ProviderBalanceConfigResponse = Field(default_factory=ProviderBalanceConfigResponse)
    amount: Decimal | None = None
    currency: str | None = None
    used: Decimal | None = None
    is_available: bool | None = None
    updated_at: UtcDatetime | None = None
    last_sync_at: UtcDatetime | None = None
    error: str | None = None


class ProviderBalanceSyncResult(BaseModel):
    provider_id: int
    query_type: BalanceQueryType
    amount: Decimal
    currency: str
    used: Decimal | None = None
    is_available: bool | None = None
    synced_at: datetime


class ProviderBalanceBatchEntry(BaseModel):
    provider_id: int
    name: str
    enabled: bool
    query_type: BalanceQueryType
    status: Literal["synced", "failed"]
    amount: Decimal | None = None
    currency: str | None = None
    used: Decimal | None = None
    is_available: bool | None = None
    synced_at: UtcDatetime | None = None
    error: str | None = None


class ProviderBalanceBatchResult(BaseModel):
    results: list[ProviderBalanceBatchEntry]
    synced: int
    failed: int
    skipped: int


ModelPriceSyncStatus = Literal["updated", "priced", "fixed_price", "unlisted"]


class ProviderModelPriceRow(BaseModel):
    provider_model_id: int
    model_name: str
    upstream_model: str
    status: ModelPriceSyncStatus
    model_ratio: Decimal | None = None
    completion_ratio: Decimal | None = None
    upstream_input_price_per_million: Decimal | None = None
    upstream_output_price_per_million: Decimal | None = None
    upstream_fixed_price: Decimal | None = None
    current_input_price_per_million: Decimal
    current_output_price_per_million: Decimal


class ProviderModelPriceSyncRequest(BaseModel):
    """Optional upstream group whose ratio becomes the provider cost multiplier."""

    model_config = ConfigDict(extra="forbid")

    group: str | None = None


class ProviderModelPriceSyncResult(BaseModel):
    provider_id: int
    #: The group that was applied to the cost multiplier; ``None`` when none was selected.
    group: str | None = None
    group_ratio: Decimal | None = None
    cost_multiplier: Decimal | None = None
    cost_multiplier_updated: bool = False
    upstream_models: int = 0
    updated: int = 0
    priced: int = 0
    fixed_price: int = 0
    unlisted: int = 0
    rows: list[ProviderModelPriceRow] = Field(default_factory=list)


class ProviderUpstreamPricingPreview(BaseModel):
    """What a price sync would change, before anything is written."""

    provider_id: int
    #: Account group reported by /api/user/self, shown as a hint only.
    detected_group: str | None = None
    detected_group_ratio: Decimal | None = None
    group_ratios: dict[str, Decimal] = Field(default_factory=dict)
    upstream_models: int = 0
    fillable: int = 0
    priced: int = 0
    fixed_price: int = 0
    unlisted: int = 0


class ProviderBalanceCandidate(BaseModel):
    query_type: BalanceQueryType
    amount: Decimal
    currency: str
    used: Decimal | None = None
    is_available: bool | None = None


class ProviderBalanceDetectionResult(BaseModel):
    provider_id: int
    candidates: list[ProviderBalanceCandidate]
    applied: BalanceQueryType | None = None


class ProviderResponse(BaseModel):
    id: int
    name: str
    archived_at: UtcDatetime | None = None
    homepage_url: str | None = None
    has_credential: bool
    proxy: ProviderProxySummary = Field(
        default_factory=lambda: ProviderProxySummary(mode="inherit")
    )
    enabled: bool
    auto_load_models: bool
    model_sync_interval_seconds: int
    last_model_sync_at: UtcDatetime | None
    protocols: list[ProviderProtocolResponse]
    cost_multiplier: Decimal
    public_multiplier: Decimal
    balance: ProviderBalanceResponse = Field(default_factory=ProviderBalanceResponse)


class ModelPriceTierInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_input_tokens: int | None = Field(default=None, ge=1)
    input_price_per_million: Price
    output_price_per_million: Price
    cache_read_price_per_million: Price = Decimal("0")
    cache_write_price_per_million: Price = Decimal("0")
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None


class ModelPriceTierResponse(ModelPriceTierInput):
    id: int


class ModelTimePriceRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekdays: set[int] = Field(min_length=1)
    start_time: time
    end_time: time
    effective_at: datetime | None = None
    max_input_tokens: int | None = Field(default=None, ge=1)
    input_price_per_million: Price
    output_price_per_million: Price
    cache_read_price_per_million: Price = Decimal("0")
    cache_write_price_per_million: Price = Decimal("0")
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None

    @model_validator(mode="after")
    def validate_time_range_and_weekdays(self) -> ModelTimePriceRuleInput:
        if self.start_time >= self.end_time:
            raise ValueError("end_time must be later than start_time")
        if any(day < 0 or day > 6 for day in self.weekdays):
            raise ValueError("weekdays must contain values from 0 (Monday) to 6 (Sunday)")
        return self


class ModelTimePriceRuleResponse(ModelTimePriceRuleInput):
    id: int
    effective_at: UtcDatetime | None = None


class PublicModelPriceTierResponse(BaseModel):
    max_input_tokens: int | None
    input_price_per_million_min: Decimal
    input_price_per_million_max: Decimal
    output_price_per_million_min: Decimal
    output_price_per_million_max: Decimal
    cache_read_price_per_million_min: Decimal
    cache_read_price_per_million_max: Decimal
    cache_write_price_per_million_min: Decimal
    cache_write_price_per_million_max: Decimal
    cache_write_30m_price_per_million_min: Decimal
    cache_write_30m_price_per_million_max: Decimal
    cache_write_12h_price_per_million_min: Decimal
    cache_write_12h_price_per_million_max: Decimal


class ModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_name: CatalogName
    display_name: CatalogName
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ] = "custom"
    model_type: ModelType = ModelType.TEXT
    model_types: list[ModelType] = Field(default_factory=list)
    pi_context_window: int | None = Field(default=None, ge=1)
    pi_max_tokens: int | None = Field(default=None, ge=1)
    pi_reasoning: bool | None = None
    input_price_per_million: Price = Decimal("0")
    output_price_per_million: Price = Decimal("0")
    cache_read_price_per_million: Price = Decimal("0")
    cache_write_price_per_million: Price = Decimal("0")
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None
    enabled: bool = True
    routing_strategy: RoutingStrategy = "weighted_random"
    price_multiplier: PriceMultiplier = Decimal("1.00")
    price_tiers: list[ModelPriceTierInput] = Field(default_factory=list)
    time_price_rules: list[ModelTimePriceRuleInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_model(self) -> ModelCreate:
        if "model_types" in self.model_fields_set:
            self.model_types = normalized_model_types(self.model_types)
            self.model_type = self.model_types[0]
        else:
            self.model_types = [self.model_type]
        _validate_price_tiers(self.price_tiers)
        return self


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_name: CatalogName | None = None
    display_name: CatalogName | None = None
    category: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] | None
    ) = None
    model_type: ModelType | None = None
    model_types: list[ModelType] | None = None
    pi_context_window: int | None = Field(default=None, ge=1)
    pi_max_tokens: int | None = Field(default=None, ge=1)
    pi_reasoning: bool | None = None
    input_price_per_million: Price | None = None
    output_price_per_million: Price | None = None
    cache_read_price_per_million: Price | None = None
    cache_write_price_per_million: Price | None = None
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None
    enabled: bool | None = None
    routing_strategy: RoutingStrategy | None = None
    price_multiplier: PriceMultiplier | None = None
    price_tiers: list[ModelPriceTierInput] | None = None
    time_price_rules: list[ModelTimePriceRuleInput] | None = None

    @model_validator(mode="after")
    def validate_model(self) -> ModelUpdate:
        if self.model_types is not None:
            self.model_types = normalized_model_types(self.model_types)
            self.model_type = self.model_types[0]
        elif self.model_type is not None:
            self.model_types = [self.model_type]
        if self.price_tiers is not None:
            _validate_price_tiers(self.price_tiers)
        return self


class ModelResponse(BaseModel):
    id: int
    archived_at: UtcDatetime | None = None
    canonical_name: str
    display_name: str
    category: str = "custom"
    model_type: ModelType = ModelType.TEXT
    model_types: list[ModelType] = Field(default_factory=lambda: [ModelType.TEXT])
    pi_context_window: int | None = None
    pi_max_tokens: int | None = None
    pi_reasoning: bool | None = None
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    cache_read_price_per_million: Decimal
    cache_write_price_per_million: Decimal
    cache_write_30m_price_per_million: Decimal | None = None
    cache_write_12h_price_per_million: Decimal | None = None
    enabled: bool
    routing_strategy: RoutingStrategy
    created_at: UtcDatetime
    updated_at: UtcDatetime
    price_multiplier: Decimal
    price_tiers: list[ModelPriceTierResponse]
    time_price_rules: list[ModelTimePriceRuleResponse] = Field(default_factory=list)


class UserModelResponse(BaseModel):
    id: int
    canonical_name: str
    display_name: str
    category: str = "custom"
    model_type: ModelType
    model_types: list[ModelType]
    pi_context_window: int | None = None
    pi_max_tokens: int | None = None
    pi_reasoning: bool | None = None
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    cache_read_price_per_million: Decimal
    cache_write_price_per_million: Decimal
    cache_write_30m_price_per_million: Decimal
    cache_write_12h_price_per_million: Decimal
    price_multiplier: Decimal
    enabled: bool
    routing_strategy: RoutingStrategy
    created_at: UtcDatetime
    updated_at: UtcDatetime
    public_price_tiers: list[PublicModelPriceTierResponse]


class AdditionalModelRate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: CatalogName
    unit: Literal["million_tokens", "minute", "million_characters", "call", "image"]
    modality: Literal["text", "audio", "image", "general"] = "general"
    mode: Literal["standard", "fast", "ultrafast", "batch", "flex", "standby"] = "standard"
    price: Price


class ProviderPricingRules(BaseModel):
    short_context_max_tokens: int | None = Field(default=None, ge=1)
    peak_start_hour: int | None = Field(default=None, ge=0, le=23)
    peak_end_hour: int | None = Field(default=None, ge=0, le=23)
    pricing_timezone: str = "Asia/Shanghai"
    additional_rates: list[dict[str, str]] | None = None

    @field_validator("pricing_timezone")
    @classmethod
    def validate_pricing_timezone(cls, value: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Invalid pricing timezone") from exc
        return value

    @field_validator("additional_rates")
    @classmethod
    def validate_additional_rates(
        cls, value: list[dict[str, str]] | None
    ) -> list[dict[str, str]] | None:
        if value is None:
            return None
        return [AdditionalModelRate.model_validate(rate).model_dump(mode="json") for rate in value]

    @model_validator(mode="after")
    def validate_peak_schedule(self) -> ProviderPricingRules:
        if isinstance(self, ProviderModelCreate) and (
            (self.peak_start_hour is None) != (self.peak_end_hour is None)
        ):
            raise ValueError("Both peak hours must be configured together")
        if self.peak_start_hour is not None and self.peak_start_hour == self.peak_end_hour:
            raise ValueError("Peak start and end hours must differ")
        return self


class ProviderModelCreate(ProviderPricingRules):
    model_config = ConfigDict(extra="forbid")

    upstream_name: CatalogName
    display_name: CatalogName | None = None
    pricing_unit: Literal["money", "points"] = "money"
    model_types: list[ModelType] | None = None
    pi_context_window: int | None = Field(default=None, ge=1)
    pi_max_tokens: int | None = Field(default=None, ge=1)
    pi_reasoning: bool | None = None
    pricing_multiplier: PriceMultiplier = Decimal("1.00")
    long_context_peak_input_price_per_million: Price | None = None
    long_context_peak_output_price_per_million: Price | None = None
    long_context_peak_cache_read_price_per_million: Price | None = None
    long_context_peak_cache_write_price_per_million: Price | None = None
    long_context_peak_cache_write_30m_price_per_million: Price | None = None
    long_context_peak_cache_write_12h_price_per_million: Price | None = None
    long_context_off_peak_input_price_per_million: Price | None = None
    long_context_off_peak_output_price_per_million: Price | None = None
    long_context_off_peak_cache_read_price_per_million: Price | None = None
    long_context_off_peak_cache_write_price_per_million: Price | None = None
    long_context_off_peak_cache_write_30m_price_per_million: Price | None = None
    long_context_off_peak_cache_write_12h_price_per_million: Price | None = None
    long_context_input_price_per_million: Price | None = None
    long_context_output_price_per_million: Price | None = None
    long_context_cache_read_price_per_million: Price | None = None
    long_context_cache_write_price_per_million: Price | None = None
    long_context_cache_write_30m_price_per_million: Price | None = None
    long_context_cache_write_12h_price_per_million: Price | None = None
    input_price_per_million: Price | None = None
    output_price_per_million: Price | None = None
    cache_read_price_per_million: Price | None = None
    cache_write_price_per_million: Price | None = None
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None
    peak_input_price_per_million: Price | None = None
    peak_output_price_per_million: Price | None = None
    peak_cache_read_price_per_million: Price | None = None
    peak_cache_write_price_per_million: Price | None = None
    peak_cache_write_30m_price_per_million: Price | None = None
    peak_cache_write_12h_price_per_million: Price | None = None
    off_peak_input_price_per_million: Price | None = None
    off_peak_output_price_per_million: Price | None = None
    off_peak_cache_read_price_per_million: Price | None = None
    off_peak_cache_write_price_per_million: Price | None = None
    off_peak_cache_write_30m_price_per_million: Price | None = None
    off_peak_cache_write_12h_price_per_million: Price | None = None

    @model_validator(mode="after")
    def validate_types(self) -> ProviderModelCreate:
        if self.model_types is not None:
            self.model_types = normalized_model_types(self.model_types)
        return self


class ProviderModelUpdate(ProviderPricingRules):
    model_config = ConfigDict(extra="forbid")

    display_name: CatalogName | None = None
    pricing_unit: Literal["money", "points"] | None = None
    model_types: list[ModelType] | None = None
    pi_context_window: int | None = Field(default=None, ge=1)
    pi_max_tokens: int | None = Field(default=None, ge=1)
    pi_reasoning: bool | None = None
    pricing_multiplier: PriceMultiplier | None = None
    long_context_peak_input_price_per_million: Price | None = None
    long_context_peak_output_price_per_million: Price | None = None
    long_context_peak_cache_read_price_per_million: Price | None = None
    long_context_peak_cache_write_price_per_million: Price | None = None
    long_context_peak_cache_write_30m_price_per_million: Price | None = None
    long_context_peak_cache_write_12h_price_per_million: Price | None = None
    long_context_off_peak_input_price_per_million: Price | None = None
    long_context_off_peak_output_price_per_million: Price | None = None
    long_context_off_peak_cache_read_price_per_million: Price | None = None
    long_context_off_peak_cache_write_price_per_million: Price | None = None
    long_context_off_peak_cache_write_30m_price_per_million: Price | None = None
    long_context_off_peak_cache_write_12h_price_per_million: Price | None = None
    long_context_input_price_per_million: Price | None = None
    long_context_output_price_per_million: Price | None = None
    long_context_cache_read_price_per_million: Price | None = None
    long_context_cache_write_price_per_million: Price | None = None
    long_context_cache_write_30m_price_per_million: Price | None = None
    long_context_cache_write_12h_price_per_million: Price | None = None
    input_price_per_million: Price | None = None
    output_price_per_million: Price | None = None
    cache_read_price_per_million: Price | None = None
    cache_write_price_per_million: Price | None = None
    cache_write_30m_price_per_million: Price | None = None
    cache_write_12h_price_per_million: Price | None = None
    peak_input_price_per_million: Price | None = None
    peak_output_price_per_million: Price | None = None
    peak_cache_read_price_per_million: Price | None = None
    peak_cache_write_price_per_million: Price | None = None
    peak_cache_write_30m_price_per_million: Price | None = None
    peak_cache_write_12h_price_per_million: Price | None = None
    off_peak_input_price_per_million: Price | None = None
    off_peak_output_price_per_million: Price | None = None
    off_peak_cache_read_price_per_million: Price | None = None
    off_peak_cache_write_price_per_million: Price | None = None
    off_peak_cache_write_30m_price_per_million: Price | None = None
    off_peak_cache_write_12h_price_per_million: Price | None = None

    @model_validator(mode="after")
    def validate_types(self) -> ProviderModelUpdate:
        if self.model_types is not None:
            self.model_types = normalized_model_types(self.model_types)
        if "pricing_unit" in self.model_fields_set and self.pricing_unit is None:
            raise ValueError("pricing_unit cannot be null")
        if "pricing_multiplier" in self.model_fields_set and self.pricing_multiplier is None:
            raise ValueError("pricing_multiplier cannot be null")
        return self


class ProviderModelResponse(ProviderModelCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    provider_id: int


class ProviderModelPublicCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_name: CatalogName
    display_name: CatalogName
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ] = "custom"
    input_price_per_million: Price = Field(ge=0)
    output_price_per_million: Price = Field(ge=0)
    model_type: ModelType = ModelType.TEXT


class ModelRouteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: int = Field(ge=1)
    provider_model_id: int | None = Field(default=None, ge=1)
    provider_id: int | None = Field(default=None, ge=1)
    upstream_model: CatalogName | None = None
    weight: int = Field(default=100, ge=1, le=10000)
    enabled: bool = True


class ModelRouteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_model_id: int | None = Field(default=None, ge=1)

    model_id: int | None = Field(default=None, ge=1)
    provider_id: int | None = Field(default=None, ge=1)
    upstream_model: CatalogName | None = None
    weight: int | None = Field(default=None, ge=1, le=10000)
    enabled: bool | None = None


class ModelRouteResponse(BaseModel):
    provider_model_id: int | None = None
    id: int
    model_id: int
    provider_id: int
    upstream_model: str
    weight: int
    enabled: bool
    source: RouteSource
    runtime_state: RouteRuntimeState
    consecutive_failures: int
    disabled_until: UtcDatetime | None
    last_error_code: str | None
    last_error_at: UtcDatetime | None


def _validate_price_tiers(tiers: list[ModelPriceTierInput]) -> None:
    if not tiers:
        return
    if tiers[-1].max_input_tokens is not None:
        raise ValueError("the final model price tier must be unbounded")
    bounded = [tier.max_input_tokens for tier in tiers[:-1]]
    if any(limit is None for limit in bounded):
        raise ValueError("only the final model price tier may be unbounded")
    numeric = [limit for limit in bounded if limit is not None]
    if any(current <= previous for previous, current in zip(numeric, numeric[1:])):
        raise ValueError("model price tier limits must be strictly increasing")


def _provider_multiplier_fields(value: Any) -> Any:
    if not isinstance(value, dict) or "price_multiplier" not in value:
        return value
    normalized = dict(value)
    legacy = normalized.pop("price_multiplier")
    if "cost_multiplier" in normalized:
        raise ValueError("provide cost_multiplier or legacy price_multiplier, not both")
    normalized["cost_multiplier"] = legacy
    return normalized
