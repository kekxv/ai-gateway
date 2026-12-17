from __future__ import annotations

import gzip
from collections.abc import Mapping
from typing import Any, cast

import orjson

DEFAULT_AUDIT_BODY_LIMIT_BYTES = 1_048_576


def gzip_json(
    value: Mapping[str, Any],
    *,
    limit_bytes: int | None = None,
) -> bytes:
    """Serialize the complete canonical JSON as deterministic level-six GZIP bytes.

    ``limit_bytes`` remains accepted for compatibility with older callers, but
    audit details are no longer truncated before storage.
    """

    payload = orjson.dumps(value, option=orjson.OPT_SORT_KEYS)
    del limit_bytes
    return gzip.compress(payload, compresslevel=6, mtime=0)


def gunzip_json(value: bytes) -> dict[str, Any]:
    """Decompress one stored audit detail object."""

    decoded = orjson.loads(gzip.decompress(value))
    if not isinstance(decoded, dict):
        raise ValueError("audit detail must contain a JSON object")
    return cast(dict[str, Any], decoded)
