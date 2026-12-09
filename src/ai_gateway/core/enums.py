from enum import StrEnum


class Protocol(StrEnum):
    OPENAI = "openai"
    CLAUDE = "claude"
    GEMINI = "gemini"
    SYSTEMONE = "systemone"


class ModelType(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    TEXT_TO_IMAGE = "text_to_image"
    AUDIO = "audio"
    VIDEO = "video"
    EMBEDDING = "embedding"


class ApiKeyScope(StrEnum):
    ALL = "all"
    PROVIDERS = "providers"
    MODELS = "models"
    PROVIDERS_AND_MODELS = "providers_and_models"


class RouteRuntimeState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class RouteSource(StrEnum):
    MANUAL = "manual"
    DISCOVERED = "discovered"


class BalanceQueryType(StrEnum):
    NEW_API = "new_api"
    SUB2API = "sub2api"
    DEEPSEEK = "deepseek"
    OPENROUTER = "openrouter"
    CUSTOM = "custom"


class LedgerKind(StrEnum):
    RESERVATION = "reservation"
    RESERVATION_RELEASE = "reservation_release"
    USAGE = "usage"
    ADJUSTMENT = "adjustment"


class RequestStatus(StrEnum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    CLIENT_DISCONNECTED = "client_disconnected"


class SessionAffinityStatus(StrEnum):
    NO_AFFINITY_KEY = "no_affinity_key"
    LOOKUP_FAILED = "lookup_failed"
    NO_BINDING_OR_EXPIRED = "no_binding_or_expired"
    MATCHED = "matched"
    BOUND_PROVIDER_UNAVAILABLE = "bound_provider_unavailable"


class UsageSource(StrEnum):
    PROVIDER = "provider"
    ESTIMATED = "estimated"


def enum_values[EnumType: StrEnum](enum_type: type[EnumType]) -> list[str]:
    return [member.value for member in enum_type]
