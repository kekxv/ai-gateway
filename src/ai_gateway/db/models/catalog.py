from __future__ import annotations

from datetime import datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    event,
    func,
    inspect,
    text,
)
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ai_gateway.core.enums import (
    BalanceQueryType,
    ModelType,
    Protocol,
    RouteRuntimeState,
    RouteSource,
    enum_values,
)
from ai_gateway.db.base import Base

if TYPE_CHECKING:
    from ai_gateway.db.models.identity import ApiKeyModel, ApiKeyProvider


class Provider(Base):
    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    homepage_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    credential_encrypted: Mapped[bytes] = mapped_column(LONGBLOB)
    proxy_config_encrypted: Mapped[bytes | None] = mapped_column(LONGBLOB, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))
    auto_load_models: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
    )
    model_sync_interval_seconds: Mapped[int] = mapped_column(
        Integer,
        default=3600,
        server_default=text("3600"),
    )
    last_model_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cost_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(4, 2),
        default=Decimal("1.00"),
        server_default=text("1.00"),
        nullable=False,
    )
    public_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(4, 2),
        default=Decimal("1.00"),
        server_default=text("1.00"),
        nullable=False,
    )
    balance_query_type: Mapped[BalanceQueryType | None] = mapped_column(
        Enum(BalanceQueryType, name="balance_query_type", values_callable=enum_values),
        nullable=True,
    )
    balance_query_config_encrypted: Mapped[bytes | None] = mapped_column(
        LONGBLOB,
        nullable=True,
    )
    balance_auto_sync: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        nullable=False,
    )
    balance_sync_interval_seconds: Mapped[int] = mapped_column(
        Integer,
        default=3600,
        server_default=text("3600"),
        nullable=False,
    )
    balance_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    balance_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    balance_used: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    balance_is_available: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_balance_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    balance_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    balance_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)

    protocols: Mapped[list[ProviderProtocol]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
    )
    routes: Mapped[list[ModelRoute]] = relationship(back_populates="provider")
    provider_models: Mapped[list[ProviderModel]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    api_key_links: Mapped[list[ApiKeyProvider]] = relationship(back_populates="provider")


class ProviderProtocol(Base):
    __tablename__ = "provider_protocols"
    __table_args__ = (
        UniqueConstraint(
            "provider_id",
            "protocol",
            "base_url",
            name="uq_provider_protocols_provider_protocol_base_url",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id"))
    protocol: Mapped[Protocol] = mapped_column(
        Enum(Protocol, name="protocol", values_callable=enum_values)
    )
    base_url: Mapped[str] = mapped_column(String(512))
    websocket_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    responses_websocket_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    extra_headers_encrypted: Mapped[bytes | None] = mapped_column(LONGBLOB, nullable=True)
    supports_responses: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("1"),
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))

    provider: Mapped[Provider] = relationship(back_populates="protocols")


class ProviderModel(Base):
    __tablename__ = "provider_models"
    __table_args__ = (
        UniqueConstraint("provider_id", "upstream_name", name="uq_provider_models_provider_name"),
        Index("ix_provider_models_provider", "provider_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    upstream_name: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pricing_unit: Mapped[str] = mapped_column(
        Enum("money", "points", name="provider_model_pricing_unit"),
        default="money",
        server_default="money",
    )
    model_types: Mapped[list[ModelType] | None] = mapped_column(JSON, nullable=True)
    pi_context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pi_max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pi_reasoning: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pricing_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(4, 2),
        default=Decimal("1.00"),
        server_default=text("1.00"),
        nullable=False,
    )
    short_context_max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    peak_start_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    peak_end_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pricing_timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Shanghai", server_default="Asia/Shanghai"
    )
    additional_rates: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    long_context_peak_input_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_peak_output_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_peak_cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_peak_cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_peak_cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_peak_cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_input_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_output_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_off_peak_cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )

    long_context_input_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_output_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    long_context_cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    input_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    output_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_input_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_output_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    peak_cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_input_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_output_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_cache_read_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_cache_write_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    off_peak_cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )

    provider: Mapped[Provider] = relationship(back_populates="provider_models")
    routes: Mapped[list[ModelRoute]] = relationship(back_populates="provider_model")


class Model(Base):
    __tablename__ = "models"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    canonical_name: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(
        String(64), default="custom", server_default="custom", nullable=False
    )
    model_type: Mapped[ModelType] = mapped_column(
        Enum(ModelType, name="model_type", values_callable=enum_values),
        default=ModelType.TEXT,
        server_default=ModelType.TEXT.value,
    )
    model_types: Mapped[list[ModelType]] = mapped_column(
        JSON,
        default=lambda: [ModelType.TEXT],
        server_default=text("(JSON_ARRAY(model_type))"),
    )
    pi_context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pi_max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pi_reasoning: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))
    input_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        default=Decimal("0"),
        server_default=text("0.00000000"),
    )
    output_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        default=Decimal("0"),
        server_default=text("0.00000000"),
    )
    cache_read_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        default=Decimal("0"),
        server_default=text("0.00000000"),
    )
    cache_write_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        default=Decimal("0"),
        server_default=text("0.00000000"),
    )
    cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    price_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(4, 2),
        default=Decimal("1.00"),
        server_default=text("1.00"),
        nullable=False,
    )
    routing_strategy: Mapped[str] = mapped_column(
        Enum("weighted_random", name="routing_strategy"),
        default="weighted_random",
        server_default="weighted_random",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)

    routes: Mapped[list[ModelRoute]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
    )
    api_key_links: Mapped[list[ApiKeyModel]] = relationship(back_populates="model")
    price_tiers: Mapped[list[ModelPriceTier]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    time_price_rules: Mapped[list[ModelTimePriceRule]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


def _normalized_model_types(values: list[ModelType] | None) -> list[ModelType]:
    if not values or len(values) != len(set(values)):
        raise ValueError("model_types must contain unique values")
    return [ModelType(value) for value in values]


@event.listens_for(Model, "before_insert")
def synchronize_new_model_types(_mapper: object, _connection: object, target: Model) -> None:
    model_types_history = inspect(target).attrs.model_types.history
    if model_types_history.added:
        target.model_types = _normalized_model_types(target.model_types)
        target.model_type = target.model_types[0]
    else:
        target.model_types = [target.model_type or ModelType.TEXT]


@event.listens_for(Model, "before_update")
def synchronize_updated_model_types(_mapper: object, _connection: object, target: Model) -> None:
    state = inspect(target)
    model_types_history = state.attrs.model_types.history
    if model_types_history.has_changes():
        target.model_types = _normalized_model_types(target.model_types)
        target.model_type = target.model_types[0]
    elif state.attrs.model_type.history.has_changes():
        target.model_types = [target.model_type]
    else:
        target.model_types = _normalized_model_types(target.model_types)


class ModelPriceTier(Base):
    __tablename__ = "model_price_tiers"
    __table_args__ = (
        Index(
            "ix_model_price_tiers_model_max_input",
            "model_id",
            "max_input_tokens",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    max_input_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    input_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    output_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_read_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_write_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))

    model: Mapped[Model] = relationship(back_populates="price_tiers")


class ModelTimePriceRule(Base):
    __tablename__ = "model_time_price_rules"
    __table_args__ = (Index("ix_model_time_price_rules_model", "model_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    weekdays: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[time] = mapped_column()
    end_time: Mapped[time] = mapped_column()
    effective_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    max_input_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    input_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    output_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_read_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_write_price_per_million: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cache_write_30m_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_12h_price_per_million: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))

    model: Mapped[Model] = relationship(back_populates="time_price_rules")


class ModelRoute(Base):
    __tablename__ = "model_routes"
    __table_args__ = (
        UniqueConstraint(
            "model_id",
            "provider_model_id",
            name="uq_model_routes_model_provider_model",
        ),
        Index(
            "ix_model_routes_model_enabled_runtime_state",
            "model_id",
            "enabled",
            "runtime_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id"))
    provider_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("provider_models.id", ondelete="RESTRICT"), nullable=True
    )
    upstream_model: Mapped[str] = mapped_column(String(255))
    weight: Mapped[int] = mapped_column(Integer, default=100, server_default=text("100"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))
    manually_disabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("0"), nullable=False
    )
    source: Mapped[RouteSource] = mapped_column(
        Enum(RouteSource, name="route_source", values_callable=enum_values),
        default=RouteSource.MANUAL,
        server_default=RouteSource.MANUAL.value,
    )
    runtime_state: Mapped[RouteRuntimeState] = mapped_column(
        Enum(RouteRuntimeState, name="route_runtime_state", values_callable=enum_values),
        default=RouteRuntimeState.CLOSED,
        server_default=RouteRuntimeState.CLOSED.value,
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    disabled_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    model: Mapped[Model] = relationship(back_populates="routes")
    provider: Mapped[Provider] = relationship(back_populates="routes")
    provider_model: Mapped[ProviderModel | None] = relationship(back_populates="routes")
